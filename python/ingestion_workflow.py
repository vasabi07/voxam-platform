"""Document ingestion pipeline: extract, enrich, persist to Neo4j.

`IngestionPipeline.ingest_document_fast()` is the entry point (called by the
Celery task in tasks/ingestion.py). The building blocks live in `ingest/`:
clients (OpenAI, Gemini, Neo4j, R2), OCR, images, hierarchy and data models.

Unstructured is optional and only used by the legacy `_extract_auto` fallback;
the main path uses PyMuPDF, python-docx and python-pptx.
"""
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Optional, Tuple

from dotenv import load_dotenv
from langchain.chat_models import init_chat_model

from ingest.clients import (
    CEREBRAS_API_KEY,
    CEREBRAS_URL,
    CHUNK_COMBINE_UNDER,
    CHUNK_MAX_CHARS,
    CHUNK_NEW_AFTER,
    CHUNK_OVERLAP,
    GROQ_API_KEY,
    GROQ_URL,
    embed_text,
    get_neo4j_driver,
    upload_to_r2,
)
from ingest.hierarchy import (
    build_combined_context_with_figures,
    create_hierarchy_with_llm,
    create_topic_content_blocks,
    match_images_to_chunks,
)
from ingest.images import (
    _r2_key_from_url,
    extract_images_from_pdf,
    filter_and_describe_images,
    upload_images_to_r2,
)
from ingest.models import BloomLevel, ContentBlock, Difficulty, Question, QuestionType
from ingest.ocr import (
    MISTRAL_API_KEY,
    _split_markdown_by_headings,
    mistral_ocr_extract_pdf,
    ocr_with_gemini,
)

load_dotenv()

# Re-exported for callers that import these from here.
__all__ = [
    "IngestionPipeline", "ContentBlock", "Question", "BloomLevel", "Difficulty", "QuestionType",
    "embed_text", "get_neo4j_driver", "create_hierarchy_with_llm", "create_topic_content_blocks",
    "_r2_key_from_url",
]


class IngestionPipeline:
    def __init__(self, config):
        self.config = config
        self.vision_llm = init_chat_model(model=config.get("vision_llm", "gpt-4o-mini"), temperature=0)
        self.text_llm = init_chat_model(model=config.get("text_llm", "gpt-4.1"), temperature=0)
        self.neo4j_driver = None
        
        # Initialize Neo4j if credentials available
        try:
            self.neo4j_driver = get_neo4j_driver()
        except Exception as e:
            print(f"⚠️  Neo4j not available: {e}")
            print("Continuing without graph database persistence...")


    def extract_document(self, file_path: str) -> List[ContentBlock]:
        """Extract content from any supported document format (PDF, DOCX, PPTX, MD, images)"""
        import os
        ext = os.path.splitext(file_path)[1].lower()

        # Image formats (OCR required)
        image_formats = ['.png', '.jpg', '.jpeg', '.tiff', '.tif', '.bmp', '.webp']
        # Document formats
        doc_formats = ['.pdf', '.docx', '.doc', '.pptx', '.ppt', '.md', '.markdown']
        supported_formats = doc_formats + image_formats

        if ext not in supported_formats:
            raise ValueError(f"Unsupported file format: {ext}. Supported: {supported_formats}")

        print(f"📄 Detected format: {ext}")

        # Image files → OCR extraction
        if ext in image_formats:
            return self._extract_image(file_path)
        # Use format-specific partitioner for best results, fallback to auto
        elif ext == '.pdf':
            return self._extract_pdf(file_path)
        elif ext in ['.docx', '.doc']:
            return self._extract_docx(file_path)
        elif ext in ['.pptx', '.ppt']:
            return self._extract_pptx(file_path)
        elif ext in ['.md', '.markdown']:
            return self._extract_markdown(file_path)
        else:
            return self._extract_auto(file_path)
    
    def _process_text_to_blocks(
        self,
        pages_text: List[str],
        format_name: str = "Document",
        start_time: float = None
    ) -> List[ContentBlock]:
        """
        UNIFIED PIPELINE: Convert extracted text pages into topic-level ContentBlocks.

        This is the common path for ALL document formats after initial text extraction:
        1. Chunking with smart boundaries
        2. LLM hierarchy creation (chapters/sections)
        3. Topic-level content block grouping
        4. Content type detection and enrichment

        Args:
            pages_text: List of text strings (one per page/slide)
            format_name: Format name for logging (PDF, DOCX, PPTX, Image, etc.)
            start_time: Start time for elapsed calculation

        Returns:
            List of enriched, topic-level ContentBlocks
        """
        from lib.text_chunker import chunk_pages
        from lib.content_detector import (
            detect_content_type,
            extract_definitions,
            extract_procedure_steps,
        )
        from lib.math_to_speech import extract_equations

        if start_time is None:
            start_time = time.time()

        # Step 1: Chunking
        print(f"📄 Step 1: Chunking {len(pages_text)} pages...")
        raw_chunks = chunk_pages(pages_text, max_chars=4000, min_chars=500, overlap=200)
        print(f"   ✅ Created {len(raw_chunks)} chunks")

        if not raw_chunks:
            print("   ⚠️ No chunks created")
            return []

        # Step 2: LLM Hierarchy Creation
        print("🏗️  Step 2: Creating hierarchy with LLM...")
        temp_blocks = []
        for chunk in raw_chunks:
            temp = ContentBlock()
            temp.text_content = chunk["text"]
            temp.page_number = chunk["page_start"]
            temp.page_start = chunk["page_start"]
            temp.page_end = chunk["page_end"]
            temp_blocks.append(temp)

        hierarchy = create_hierarchy_with_llm(temp_blocks)

        # Step 3: Topic-level Content Blocks
        print("📦 Step 3: Creating topic-level ContentBlocks...")
        content_blocks, block_metrics = create_topic_content_blocks(raw_chunks, hierarchy)
        self._block_metrics = block_metrics

        # Step 4: Content Detection and Enrichment
        print("🔍 Step 4: Content analysis and enrichment...")
        for block in content_blocks:
            # Content type classification
            block.content_type = detect_content_type(block.text_content).value

            # Extract definitions
            if block.content_type == "definition" or "definition" in block.text_content.lower():
                block.definitions = extract_definitions(block.text_content)

            # Extract procedure steps
            if block.content_type == "procedure":
                block.procedure_steps = extract_procedure_steps(block.text_content)

            # Extract equations with spoken forms
            block.equations = extract_equations(block.text_content)

            # Extract code blocks
            block.code_blocks = self._extract_code_blocks(block.text_content)

        # Build combined context
        for block in content_blocks:
            block.combined_context = self._combine_context(block)

        elapsed = time.time() - start_time
        print(f"✅ {format_name} processing completed in {elapsed:.2f}s ({len(content_blocks)} topic blocks)")
        return content_blocks

    def _extract_pdf(self, pdf_path: str) -> List[ContentBlock]:
        """
        Extract PDF content using fast PyMuPDF + OCR fallback, organized into topic-level ContentBlocks.

        Pipeline:
        1. PyMuPDF text extraction
        2. Encoding check + OCR fallback for problem pages
        3. → Unified pipeline (chunking, hierarchy, topic blocks, enrichment)
        """
        from lib.encoding_check import extract_pdf_with_fallback

        print("⏳ Starting PDF extraction (fast PyMuPDF mode)...")
        start_time = time.time()

        # Step 1: Fast extraction with OCR fallback for problem pages
        print("📄 PyMuPDF extraction with encoding check + OCR fallback...")
        pages_text = extract_pdf_with_fallback(pdf_path, doc_id=None)
        extract_time = time.time() - start_time
        print(f"   ✅ Extracted {len(pages_text)} pages in {extract_time:.2f}s")

        if not pages_text or all(not p.strip() for p in pages_text):
            print("   ⚠️ No text extracted, falling back to full OCR")
            return self._extract_scanned_pdf(pdf_path, start_time)

        # Step 2: Unified pipeline
        return self._process_text_to_blocks(pages_text, "PDF", start_time)


    def _extract_scanned_pdf(self, pdf_path: str, start_time: float) -> List[ContentBlock]:
        """
        Extract scanned PDF content using OCR.
        Uses Gemini for handwriting, olmOCR for printed scans.
        """
        from unstructured.partition.text import partition_text
        
        # Try Gemini first (better for handwriting), falls back to olmOCR
        ocr_text = ocr_with_gemini(pdf_path)
        
        if not ocr_text:
            print("   ⚠️ OCR returned no text")
            return []
        
        print(f"   ✅ OCR extracted {len(ocr_text)} chars")
        
        # Chunk the OCR text using unstructured
        chunks = partition_text(
            text=ocr_text,
            chunking_strategy="by_title",
            max_characters=CHUNK_MAX_CHARS,
            combine_text_under_n_chars=CHUNK_COMBINE_UNDER,
            new_after_n_chars=CHUNK_NEW_AFTER,
            overlap=CHUNK_OVERLAP,
        )
        
        # Convert to ContentBlocks
        from lib.content_detector import (
            detect_content_type,
            extract_definitions,
            extract_procedure_steps,
        )
        from lib.math_to_speech import extract_equations
        import re

        content_blocks = []
        for idx, chunk in enumerate(chunks):
            block = ContentBlock()
            block.chunk_index = idx
            block.text_content = str(chunk)

            # Try to extract page number from text markers (=== PAGE X ===)
            page_match = re.search(r'=== PAGE (\d+) ===', block.text_content)
            if page_match:
                block.page_number = int(page_match.group(1))
            else:
                block.page_number = idx + 1

            # Content type classification
            block.content_type = detect_content_type(block.text_content).value

            # Extract definitions
            if block.content_type == "definition" or "definition" in block.text_content.lower():
                block.definitions = extract_definitions(block.text_content)

            # Extract procedure steps
            if block.content_type == "procedure":
                block.procedure_steps = extract_procedure_steps(block.text_content)

            # Extract equations with spoken forms
            block.equations = extract_equations(block.text_content)

            # Extract code blocks
            block.code_blocks = self._extract_code_blocks(block.text_content)

            block.combined_context = block.text_content
            content_blocks.append(block)

        elapsed = time.time() - start_time
        print(f"✅ Scanned PDF extraction completed in {elapsed:.2f}s ({len(content_blocks)} blocks)")
        return content_blocks
    
    def _extract_docx(self, docx_path: str) -> List[ContentBlock]:
        """
        Extract DOCX content using python-docx (lightweight, no Tesseract).

        Pipeline:
        1. python-docx for text extraction (paragraphs + tables)
        2. → Unified pipeline (chunking, hierarchy, topic blocks, enrichment)
        """
        from docx import Document

        print("⏳ Starting DOCX extraction (python-docx)...")
        start_time = time.time()

        # Step 1: Extract text with python-docx
        doc = Document(docx_path)

        # Extract paragraphs and tables
        elements = []
        for para in doc.paragraphs:
            text = para.text.strip()
            if text:
                # Check if it's a heading
                if para.style.name.startswith('Heading'):
                    elements.append(f"\n## {text}\n")
                else:
                    elements.append(text)

        # Extract tables
        for table in doc.tables:
            table_text = []
            for row in table.rows:
                row_text = " | ".join(cell.text.strip() for cell in row.cells)
                table_text.append(row_text)
            if table_text:
                elements.append("\n" + "\n".join(table_text) + "\n")

        # Group into ~4000 char "pages" for consistent chunking
        pages_text = []
        current_page = []
        current_length = 0

        for text in elements:
            if current_length + len(text) > 4000 and current_page:
                pages_text.append("\n\n".join(current_page))
                current_page = [text]
                current_length = len(text)
            else:
                current_page.append(text)
                current_length += len(text)

        if current_page:
            pages_text.append("\n\n".join(current_page))

        print(f"   ✅ Extracted {len(pages_text)} text segments")

        # Step 2: Unified pipeline
        return self._process_text_to_blocks(pages_text, "DOCX", start_time)

    def _extract_pptx(self, pptx_path: str) -> List[ContentBlock]:
        """
        Extract PPTX content using python-pptx (lightweight, no Tesseract).

        Pipeline:
        1. python-pptx for text extraction (slide-by-slide)
        2. → Unified pipeline (chunking, hierarchy, topic blocks, enrichment)
        """
        from pptx import Presentation

        print("⏳ Starting PPTX extraction (python-pptx)...")
        start_time = time.time()

        # Step 1: Extract text with python-pptx
        prs = Presentation(pptx_path)

        pages_text = []
        for slide_num, slide in enumerate(prs.slides, 1):
            slide_texts = []

            for shape in slide.shapes:
                # Extract text from text frames
                if hasattr(shape, "text_frame"):
                    for para in shape.text_frame.paragraphs:
                        text = para.text.strip()
                        if text:
                            slide_texts.append(text)

                # Extract text from tables
                if shape.has_table:
                    table = shape.table
                    for row in table.rows:
                        row_text = " | ".join(cell.text.strip() for cell in row.cells)
                        if row_text.strip():
                            slide_texts.append(row_text)

            # Combine slide text
            if slide_texts:
                slide_text = f"## Slide {slide_num}\n\n" + "\n\n".join(slide_texts)
                pages_text.append(slide_text)

        print(f"   ✅ Extracted {len(pages_text)} slides")

        # Step 2: Unified pipeline
        return self._process_text_to_blocks(pages_text, "PPTX", start_time)

    def _extract_markdown(self, md_path: str) -> List[ContentBlock]:
        """
        Extract Markdown content, then unified pipeline.

        Pipeline:
        1. Read markdown file
        2. → Unified pipeline (chunking, hierarchy, topic blocks, enrichment)
        """
        print("⏳ Starting Markdown extraction...")
        start_time = time.time()

        # Step 1: Read markdown file directly
        with open(md_path, 'r', encoding='utf-8') as f:
            content = f.read()

        # Split by major headers (##) to create "pages"
        import re
        sections = re.split(r'\n(?=#{1,2}\s)', content)
        pages_text = [s.strip() for s in sections if s.strip()]

        if not pages_text:
            pages_text = [content]

        print(f"   ✅ Extracted {len(pages_text)} sections")

        # Step 2: Unified pipeline
        return self._process_text_to_blocks(pages_text, "Markdown", start_time)

    def _extract_image(self, image_path: str) -> List[ContentBlock]:
        """
        Extract text from image using OCR, then unified pipeline.

        Pipeline:
        1. OCR extraction (auto-detects handwritten vs printed)
        2. → Unified pipeline (chunking, hierarchy, topic blocks, enrichment)

        Supports: PNG, JPEG, TIFF, BMP, WEBP
        """
        from lib.encoding_check import extract_image_with_ocr

        print("⏳ Starting image OCR extraction...")
        start_time = time.time()

        # Step 1: Extract text using OCR (auto-detects handwriting)
        pages_text = extract_image_with_ocr(image_path, ocr_provider="auto")

        if not pages_text or not pages_text[0]:
            print("⚠️ No text extracted from image")
            return []

        print(f"   ✅ OCR extracted {len(pages_text[0])} characters")

        # Step 2: Unified pipeline (even for single image, gives consistent structure)
        return self._process_text_to_blocks(pages_text, "Image", start_time)

    def _extract_auto(self, file_path: str) -> List[ContentBlock]:
        """
        Auto-detect format and extract content using Unstructured.

        NOTE: This is a fallback method. Requires Unstructured + Tesseract.
        Prefer using format-specific extractors (PDF, DOCX, PPTX, MD, Image).
        """
        # Import Unstructured locally (optional dependency)
        try:
            from unstructured.partition.auto import partition
        except ImportError:
            raise ImportError(
                "Unstructured is required for auto-detect extraction. "
                "Install with: pip install unstructured"
            )

        print("⏳ Starting auto-detect extraction (Unstructured)...")
        start_time = time.time()

        chunks = partition(
            filename=file_path,
            chunking_strategy="by_title",
            max_characters=CHUNK_MAX_CHARS,
            combine_text_under_n_chars=CHUNK_COMBINE_UNDER,
            new_after_n_chars=CHUNK_NEW_AFTER,
            overlap=CHUNK_OVERLAP,
        )

        return self._chunks_to_content_blocks(chunks, start_time, "Auto")
    
    def _chunks_to_content_blocks(self, chunks, start_time: float, format_name: str) -> List[ContentBlock]:
        """Convert unstructured chunks to ContentBlocks with rich metadata extraction."""
        from lib.content_detector import (
            detect_content_type,
            extract_definitions,
            extract_procedure_steps,
        )
        from lib.math_to_speech import extract_equations

        parse_time = time.time() - start_time
        print(f"   ✅ {format_name} parsed in {parse_time:.2f}s")

        content_blocks = []
        for idx, chunk in enumerate(chunks):
            block = ContentBlock()
            block.chunk_index = idx
            block.text_content = str(chunk)

            # Extract page/slide number if available
            if hasattr(chunk, "metadata"):
                if hasattr(chunk.metadata, "page_number") and chunk.metadata.page_number:
                    block.page_number = chunk.metadata.page_number
                elif hasattr(chunk.metadata, "slide_number") and chunk.metadata.slide_number:
                    block.page_number = chunk.metadata.slide_number

            # Extract structured tables
            if "Table" in str(type(chunk)):
                block.related_tables = [chunk]
                table_data = self._extract_table_structured(chunk)
                if table_data:
                    block.tables.append(table_data)
                    block.table_descriptions.append(table_data.get("description", ""))

            # Content type classification
            block.content_type = detect_content_type(block.text_content).value

            # Extract definitions (if content is definition-type or contains definition patterns)
            if block.content_type == "definition" or "definition" in block.text_content.lower():
                block.definitions = extract_definitions(block.text_content)

            # Extract procedure steps
            if block.content_type == "procedure":
                block.procedure_steps = extract_procedure_steps(block.text_content)

            # Extract equations with spoken forms
            block.equations = extract_equations(block.text_content)

            # Extract code blocks
            block.code_blocks = self._extract_code_blocks(block.text_content)

            content_blocks.append(block)

        # Build combined context for all blocks
        for block in content_blocks:
            block.combined_context = self._combine_context(block)

        elapsed = time.time() - start_time
        print(f"✅ {format_name} extraction completed in {elapsed:.2f}s ({len(content_blocks)} blocks)")
        return content_blocks

    def _extract_table_structured(self, table_element) -> Optional[Dict]:
        """Extract table as structured data (headers, rows, spoken form)."""
        from lib.voice_optimizer import table_to_speech

        try:
            rows = []
            headers = []

            if hasattr(table_element, 'metadata') and hasattr(table_element.metadata, 'text_as_html'):
                html = table_element.metadata.text_as_html
                if html:
                    from bs4 import BeautifulSoup
                    soup = BeautifulSoup(html, 'html.parser')

                    # Get headers from first row
                    header_row = soup.find('tr')
                    if header_row:
                        headers = [th.get_text(strip=True) for th in header_row.find_all(['th', 'td'])]

                    # Get data rows
                    for tr in soup.find_all('tr')[1:]:
                        row = [td.get_text(strip=True) for td in tr.find_all('td')]
                        if row:
                            rows.append(row)

            # Fallback: try to parse from text
            if not headers and not rows:
                text = str(table_element)
                lines = [l.strip() for l in text.split('\n') if l.strip()]
                if len(lines) >= 2:
                    headers = lines[0].split('\t') if '\t' in lines[0] else lines[0].split('|')
                    headers = [h.strip() for h in headers if h.strip()]
                    for line in lines[1:]:
                        cells = line.split('\t') if '\t' in line else line.split('|')
                        cells = [c.strip() for c in cells if c.strip()]
                        if cells:
                            rows.append(cells)

            if headers or rows:
                spoken = table_to_speech(headers, rows) if headers else ""
                return {
                    "headers": headers,
                    "rows": rows,
                    "row_count": len(rows),
                    "col_count": len(headers),
                    "description": f"Table with {len(headers)} columns and {len(rows)} rows",
                    "spoken": spoken,
                }
        except Exception as e:
            print(f"   ⚠️ Table extraction error: {e}")

        return None

    def _build_blocks_from_mistral_pages(
        self,
        pages: List[Dict[str, Any]],
        doc_id: str,
        doc_title: Optional[str] = None,
    ) -> tuple[List[ContentBlock], Dict[str, str]]:
        """Build ContentBlock list from Mistral OCR pages.

        Walks per-page markdown, groups content under `# / ## / ###` headings
        into ContentBlocks, threads chapter/section context across pages, and
        resolves inline `![img-N.jpeg]` references to images that come back in
        each page's `images` array. Each image is uploaded to R2 inside this
        method, so the resulting blocks already have `image_urls` populated.

        Returns (blocks, image_index) where image_index maps Mistral image_id
        → R2 URL (kept for parity with the legacy pipeline's summary metrics).
        """

        blocks: List[ContentBlock] = []
        image_index: Dict[str, str] = {}  # image_id → R2 URL
        image_meta: Dict[str, Dict[str, Any]] = {}  # image_id → {bbox, page, base64}

        # Collect images globally first so we can upload them all in one pass
        for p in pages:
            page_num = p["index"] + 1
            for img in p.get("images", []) or []:
                img_id = img["id"]
                image_meta[img_id] = {
                    "page": page_num,
                    "bbox": [img.get("top_left_x", 0), img.get("top_left_y", 0),
                             img.get("bottom_right_x", 0), img.get("bottom_right_y", 0)],
                    "base64": img.get("image_base64"),
                }

        # Upload images to R2 (uses the existing upload_to_r2 helper)
        if image_meta:
            print(f"📤 Uploading {len(image_meta)} Mistral-extracted images to R2...")
            import base64 as _b64
            for img_id, meta in image_meta.items():
                b64 = meta.get("base64") or ""
                if not b64:
                    continue
                # Mistral returns "data:image/jpeg;base64,..." prefixed string
                if b64.startswith("data:"):
                    b64 = b64.split(",", 1)[1] if "," in b64 else b64
                try:
                    raw = _b64.b64decode(b64)
                except Exception as e:
                    print(f"   ⚠️ Could not decode {img_id}: {e}")
                    continue
                ext = img_id.rsplit(".", 1)[-1].lower() if "." in img_id else "jpeg"
                content_type = "image/jpeg" if ext in ("jpg", "jpeg") else f"image/{ext}"
                file_key = f"documents/{doc_id}/images/{img_id}"
                url = upload_to_r2(raw, file_key, content_type)
                if url:
                    image_index[img_id] = url
                # Stash bytes for captioning later
                image_meta[img_id]["bytes"] = raw
            print(f"   ✅ {len(image_index)}/{len(image_meta)} images uploaded")

        # Caption images via _batch_caption_images. The captioner now also
        # returns is_educational; non-educational images stay uploaded to R2
        # (so the original PDF view still renders) but are excluded from
        # figure_map below so QP gen never sees logos/headers/watermarks.
        caption_results: Dict[str, tuple] = {}
        non_educational_ids: set = set()
        if image_meta:
            print(f"🤖 Captioning {len(image_meta)} images via gpt-4o-mini (parallel)...")
            import base64 as _b64
            ids_with_bytes = [(iid, meta["bytes"]) for iid, meta in image_meta.items() if "bytes" in meta]
            b64_inputs = [_b64.b64encode(b).decode("utf-8") for _, b in ids_with_bytes]
            try:
                results = self._batch_caption_images(b64_inputs)
                for (iid, _), result in zip(ids_with_bytes, results):
                    if len(result) == 3:
                        desc, itype, is_educational = result
                    else:
                        desc, itype = result
                        is_educational = True
                    caption_results[iid] = (desc, itype, is_educational)
                    if not is_educational:
                        non_educational_ids.add(iid)
                if non_educational_ids:
                    print(f"   🧹 {len(non_educational_ids)}/{len(ids_with_bytes)} images flagged non-educational; excluded from figure_map")
            except Exception as e:
                print(f"   ⚠️ Batch caption failed: {e}; using placeholder captions")
                for iid, _ in ids_with_bytes:
                    caption_results[iid] = (f"Image from page {image_meta[iid]['page']}", "other", True)

        # Walk markdown across all pages, threading chapter/section context.
        active_chapter: Optional[str] = None
        active_section: Optional[str] = None
        active_subsection: Optional[str] = None

        chunk_idx = 0

        # Buffer for content under a single (chapter/section/subsection)
        # heading combo. We flush the buffer into a ContentBlock when the
        # heading combo changes OR when the doc ends.
        buffer = {
            "chapter": None, "section": None, "subsection": None,
            "lines": [], "image_refs": [], "page_start": None, "page_end": None,
            "heading_level": 0,
        }

        def flush_buffer():
            """Emit the current buffer as a ContentBlock and clear lines.
            Caller is responsible for updating buffer's chapter/section/sub
            fields AFTER calling this if the heading context is changing."""
            nonlocal chunk_idx
            text = "\n".join(buffer["lines"]).strip()
            if not text and not buffer["image_refs"]:
                # Still clear the lines so we don't accumulate cross-section noise
                buffer["lines"] = []
                buffer["image_refs"] = []
                buffer["page_start"] = None
                buffer["page_end"] = None
                return
            block = ContentBlock()
            block.chunk_index = chunk_idx
            block.text_content = text
            block.page_start = buffer["page_start"] or 1
            block.page_end = buffer["page_end"] or block.page_start
            block.page_number = block.page_start
            block.chapter_title = buffer["chapter"]
            # Use the most specific heading available as section_title
            block.section_title = buffer["subsection"] or buffer["section"]
            block.heading_level = buffer["heading_level"] or 0
            for img_id in buffer["image_refs"]:
                url = image_index.get(img_id)
                if url:
                    block.image_urls.append(url)
                cap = caption_results.get(img_id, (None, "other", True))
                # Backward compat: tolerate old 2-tuple shape if a caller hasn't migrated.
                if len(cap) == 3:
                    desc, itype, is_educational = cap
                else:
                    desc, itype = cap
                    is_educational = True
                if desc:
                    block.image_descriptions.append(desc)
                    block.image_types.append(itype)
                # Skip non-educational images for figure_map. They remain in
                # image_urls/captions for chat retrieval context but are not
                # candidates for question generation.
                if img_id in image_meta and is_educational:
                    fig_num = len(block.figure_map) + 1
                    block.figure_map[fig_num] = {
                        "url": url,
                        "description": desc,
                        "page": image_meta[img_id]["page"],
                        "image_id": img_id,
                        "bbox": image_meta[img_id]["bbox"],
                    }
            blocks.append(block)
            chunk_idx += 1
            # Clear the content portion only; caller will set heading context
            buffer["lines"] = []
            buffer["image_refs"] = []
            buffer["page_start"] = None
            buffer["page_end"] = None

        # Process each page in order
        for p in pages:
            page_num = p["index"] + 1
            md = p.get("markdown", "")
            if not md.strip():
                continue
            segments = _split_markdown_by_headings(md)
            for seg in segments:
                role = seg.get("role")  # chapter | section | subsection | subsubsection | structural | None
                heading = seg.get("heading_text")
                # Update active heading context based on semantic role
                # (the role classifier already filtered out callouts upstream).
                if role == "chapter":
                    flush_buffer()
                    active_chapter = heading
                    active_section = None
                    active_subsection = None
                    buffer["chapter"] = active_chapter
                    buffer["section"] = None
                    buffer["subsection"] = None
                    buffer["heading_level"] = 1
                elif role == "section":
                    flush_buffer()
                    active_section = heading
                    active_subsection = None
                    buffer["chapter"] = active_chapter
                    buffer["section"] = active_section
                    buffer["subsection"] = None
                    buffer["heading_level"] = 2
                elif role in ("subsection", "subsubsection"):
                    flush_buffer()
                    active_subsection = heading
                    buffer["chapter"] = active_chapter
                    buffer["section"] = active_section
                    buffer["subsection"] = active_subsection
                    buffer["heading_level"] = 3 if role == "subsection" else 4
                elif role == "structural":
                    # Unrecognized real heading — start a new section conservatively
                    flush_buffer()
                    active_section = heading
                    active_subsection = None
                    buffer["chapter"] = active_chapter
                    buffer["section"] = active_section
                    buffer["subsection"] = None
                    buffer["heading_level"] = 2
                # role None / lead-in or continuation under current heading
                buffer["lines"].extend(seg["lines"])
                buffer["image_refs"].extend(seg["image_refs"])
                if buffer["page_start"] is None:
                    buffer["page_start"] = page_num
                buffer["page_end"] = page_num

        # Flush whatever's left
        flush_buffer()

        # Chapter title normalization. Three cases:
        # 1. No chapter heading detected → use doc_title (the caller's title).
        # 2. Detected heading is just a generic marker like "Unit 3" or
        #    "Chapter 6" (no descriptive text) → upgrade to doc_title so the
        #    chapter name is meaningful to users and to list_chapter_contents.
        # 3. Detected heading already has descriptive text → keep as-is.
        import re as _re
        GENERIC_MARKER_RE = _re.compile(
            r"^(unit|chapter|module|part|lesson)\s+\w+$", _re.IGNORECASE
        )

        def _is_generic_marker(s: str) -> bool:
            return bool(s and GENERIC_MARKER_RE.match(s.strip()))

        if blocks:
            distinct_chapters = {b.chapter_title for b in blocks if b.chapter_title}
            # Case 1: nothing detected
            if not distinct_chapters:
                fallback = doc_title or next(
                    (b.section_title for b in blocks if b.section_title), None
                ) or "Document"
                for b in blocks:
                    if not b.chapter_title:
                        b.chapter_title = fallback
            # Case 2: single generic marker — upgrade to doc_title
            elif (
                doc_title
                and len(distinct_chapters) == 1
                and _is_generic_marker(next(iter(distinct_chapters)))
            ):
                for b in blocks:
                    b.chapter_title = doc_title

        return blocks, image_index

    def _extract_code_blocks(self, text: str) -> List[Dict]:
        """Extract code blocks with language detection and descriptions."""
        from lib.voice_optimizer import code_to_speech
        import re

        code_blocks = []

        # Markdown code blocks: ```language\ncode\n```
        pattern = r'```(\w*)\n(.*?)```'
        matches = re.findall(pattern, text, re.DOTALL)

        for language, code in matches:
            if not language:
                language = self._detect_code_language(code)

            code = code.strip()
            if code:
                code_blocks.append({
                    "language": language or "unknown",
                    "code": code,
                    "line_count": len(code.split('\n')),
                    "description": f"{language.capitalize() if language else 'Code'} block with {len(code.split(chr(10)))} lines",
                    "spoken": code_to_speech(code, language or "unknown"),
                })

        return code_blocks

    def _detect_code_language(self, code: str) -> str:
        """Detect programming language from code heuristics."""
        code_lower = code.lower()

        # Python indicators
        if 'def ' in code or 'import ' in code or 'from ' in code or '__name__' in code:
            return 'python'
        # JavaScript indicators
        if 'function ' in code or 'const ' in code or 'let ' in code or '=>' in code:
            return 'javascript'
        # Java/C++ indicators
        if 'public ' in code or 'private ' in code or 'class ' in code and 'def' not in code:
            return 'java'
        # SQL indicators
        if 'SELECT ' in code.upper() or 'FROM ' in code.upper() or 'WHERE ' in code.upper():
            return 'sql'
        # Shell indicators
        if code.startswith('#!') or 'echo ' in code_lower or 'export ' in code_lower:
            return 'bash'

        return 'unknown'
    
    # Backward compatibility alias

    def enrich_content_blocks(
        self,
        content_blocks: List[ContentBlock],
        parallel_questions: bool = True,
        max_workers: int = 4,
        extract_concepts: bool = True,
        generate_questions: bool = True,
    ) -> List[ContentBlock]:
        """
        Enrich content blocks with embeddings, concepts, and questions.

        The three steps are independently gated:
          - Embeddings: always run (required for retrieval)
          - Concepts: gated by `extract_concepts` (default True). Populates
            `block.concepts` with name + type + description + prerequisites.
            Prerequisites are extracted but only WRITTEN to Neo4j when persist
            is called with `write_prerequisites=True` (CLAT-LR-only setting).
          - Questions: gated by `generate_questions` (default True). Skip when
            you only want a searchable corpus and not exam questions.

        Args:
            content_blocks: List of ContentBlocks to enrich
            parallel_questions: Whether to use ThreadPoolExecutor (parallel) vs
                sequential. Misleading legacy name — applies to concepts too.
            max_workers: Max concurrent worker threads
            extract_concepts: Whether to extract concepts via LLM (default True)
            generate_questions: Whether to generate exam questions (default True)
        """
        from concurrent.futures import ThreadPoolExecutor, as_completed

        total_start = time.time()
        print(f"\n⏳ Enriching {len(content_blocks)} content blocks...")

        # Step 1: Build combined context for all blocks (fast, sequential)
        # Skip if already set (e.g. figure-enriched context from build_combined_context_with_figures)
        for block in content_blocks:
            if not block.combined_context:
                block.combined_context = self._combine_context(block)

        # Step 2: Generate embeddings in parallel (fast, ~1s each)
        print(f"🔢 Generating embeddings for {len(content_blocks)} blocks in parallel...")
        embed_start = time.time()

        def generate_embedding(block_idx: int) -> tuple:
            block = content_blocks[block_idx]
            if block.combined_context:
                embedding = embed_text(block.combined_context)
                return block_idx, embedding
            return block_idx, []

        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = [executor.submit(generate_embedding, i) for i in range(len(content_blocks))]
            for future in as_completed(futures):
                idx, embedding = future.result()
                content_blocks[idx].embeddings = embedding

        print(f"   ✅ All embeddings done in {time.time() - embed_start:.2f}s")

        # Step 3a: Concept extraction — independent of question generation.
        if extract_concepts:
            print(f"🧠 Extracting concepts for {len(content_blocks)} blocks ({'parallel' if parallel_questions else 'sequential'}, max {max_workers} workers)...")
            concept_start = time.time()

            def extract_for_block(block_idx: int) -> tuple:
                block = content_blocks[block_idx]
                concepts, stt_keyterms = self._extract_concepts(block)
                print(f"   ✅ Block {block_idx + 1}: {len(concepts)} concepts, {len(stt_keyterms)} stt_keyterms")
                return block_idx, concepts, stt_keyterms

            if parallel_questions:
                with ThreadPoolExecutor(max_workers=max_workers) as executor:
                    futures = [executor.submit(extract_for_block, i) for i in range(len(content_blocks))]
                    for future in as_completed(futures):
                        idx, concepts, stt_keyterms = future.result()
                        content_blocks[idx].concepts = concepts
                        content_blocks[idx].stt_keyterms = stt_keyterms
            else:
                for i in range(len(content_blocks)):
                    _, concepts, stt_keyterms = extract_for_block(i)
                    content_blocks[i].concepts = concepts
                    content_blocks[i].stt_keyterms = stt_keyterms

            print(f"   ✅ All concepts extracted in {time.time() - concept_start:.2f}s")
        else:
            print("🧠 Concept extraction skipped (extract_concepts=False)")

        # Step 3b: Question generation — independent of concept extraction.
        if generate_questions:
            print(f"❓ Generating questions for {len(content_blocks)} blocks ({'parallel' if parallel_questions else 'sequential'}, max {max_workers} workers)...")
            question_start = time.time()

            def gen_for_block(block_idx: int) -> tuple:
                block = content_blocks[block_idx]
                start = time.time()
                concept_names = [c["name"] for c in block.concepts] if block.concepts else []
                questions = self._generate_questions(block, concept_names=concept_names)
                elapsed = time.time() - start
                print(f"   ✅ Block {block_idx + 1}: {len(questions)} questions in {elapsed:.1f}s")
                return block_idx, questions

            if parallel_questions:
                with ThreadPoolExecutor(max_workers=max_workers) as executor:
                    futures = [executor.submit(gen_for_block, i) for i in range(len(content_blocks))]
                    for future in as_completed(futures):
                        idx, questions = future.result()
                        content_blocks[idx].questions = questions
            else:
                for i in range(len(content_blocks)):
                    _, questions = gen_for_block(i)
                    content_blocks[i].questions = questions

            print(f"   ✅ All questions done in {time.time() - question_start:.2f}s")
        else:
            print("❓ Question generation skipped (generate_questions=False)")

        # Step 4: Pre-compute concept embeddings (outside Neo4j transactions)
        all_concepts = [(i, c) for i, b in enumerate(content_blocks) for c in b.concepts]
        if all_concepts:
            print(f"🔢 Pre-computing embeddings for {len(all_concepts)} concepts...")
            concept_embed_start = time.time()

            def generate_concept_embedding(args: tuple) -> tuple:
                block_idx, concept = args
                embed_input = f"{concept['name']}: {concept.get('description', '')}"
                concept["embedding"] = embed_text(embed_input)
                return block_idx, concept

            with ThreadPoolExecutor(max_workers=max_workers) as executor:
                futures = [executor.submit(generate_concept_embedding, (bi, c)) for bi, c in all_concepts]
                for future in as_completed(futures):
                    future.result()  # Embeddings are set in-place on concept dicts

            print(f"   ✅ Concept embeddings done in {time.time() - concept_embed_start:.2f}s")

        total_elapsed = time.time() - total_start
        total_questions = sum(len(b.questions) for b in content_blocks)
        total_concepts = sum(len(b.concepts) for b in content_blocks)
        print(f"✅ All {len(content_blocks)} blocks enriched in {total_elapsed:.2f}s ({total_questions} questions, {total_concepts} concepts)")
        return content_blocks

    def _combine_context(self, block: ContentBlock) -> str:
        """Combine text, image captions, and table descriptions into a single context string"""
        components = [block.text_content]
        if block.image_captions:
            components.append("\n".join(block.image_captions))
        if block.table_descriptions:
            components.append("\n".join(block.table_descriptions))
        return "\n\n".join(components)

    def _generate_context_prefix(self, block: ContentBlock, doc_title: str = "", max_retries: int = 1) -> str:
        """Generate a 2-3 sentence situating context for a chunk (Anthropic Contextual Retrieval).

        The prefix is prepended to combined_context before embedding so the
        embedding captures the chunk's place in the document. Empty string on
        failure — caller falls back to plain text embedding.

        Gated by RAG_INGEST_CONTEXT_PREFIX (default '1' = on).
        """
        if os.getenv("RAG_INGEST_CONTEXT_PREFIX", "1") != "1":
            return ""

        import httpx

        prompt = f"""You are writing a short retrieval hint that situates a chunk inside a larger document.

DOCUMENT: {doc_title or 'Untitled'}
CHAPTER: {block.chapter_title or 'Unknown'}
SECTION: {block.section_title or 'Unknown'}
CONTENT TYPE: {getattr(block, 'content_type', 'narrative')}

CHUNK:
{(block.text_content or '')[:1500]}

In 2-3 plain sentences (max 60 words), describe:
1. What this chunk is about in plain language
2. Where it sits in the document (chapter/section)
3. The key concept(s) or entities it discusses

Output ONLY the hint, no preamble, no markdown, no quotes."""

        # Cerebras llama-3.3-70b first (much higher RPM than Groq), Groq fallback,
        # OpenAI as final backstop. Groq's free tier silently empties responses on
        # the 13th-ish concurrent call which gave us 12/194 stragglers earlier.
        for attempt in range(max_retries + 1):
            try:
                if os.getenv("OPENAI_API_KEY"):
                    # Same provider the hierarchy and concept steps use. The
                    # Cerebras/Groq model names below no longer exist (404), which
                    # made every prefix silently empty (found 2026-11-24).
                    api_url = "https://api.openai.com/v1/chat/completions"
                    api_key = os.getenv("OPENAI_API_KEY")
                    model = "gpt-4.1-mini"
                elif CEREBRAS_API_KEY:
                    api_url = CEREBRAS_URL
                    api_key = CEREBRAS_API_KEY
                    # Use the *Instruct* variant — gpt-oss-120b is a reasoning model
                    # and burns max_tokens on internal reasoning before emitting content.
                    model = "qwen-3-235b-a22b-instruct-2507"
                elif GROQ_API_KEY:
                    api_url = GROQ_URL
                    api_key = GROQ_API_KEY
                    model = "llama-3.3-70b-versatile"
                else:
                    api_url = "https://api.openai.com/v1/chat/completions"
                    api_key = os.getenv("OPENAI_API_KEY")
                    model = "gpt-4.1-mini"

                response = httpx.post(
                    api_url,
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": model,
                        "messages": [
                            {"role": "system", "content": "You write concise retrieval hints. Output plain text only — no markdown, no preamble, no quotes."},
                            {"role": "user", "content": prompt},
                        ],
                        "max_tokens": 200,
                        "temperature": 0.2,
                    },
                    timeout=30.0,
                )
                if response.status_code == 429:
                    time.sleep(2 ** attempt)
                    continue
                if response.status_code != 200:
                    # Said out loud: a silent empty prefix once left a whole document without them
                    print(f"   ⚠️ context prefix: HTTP {response.status_code} for chunk {block.chunk_index}: {response.text[:200]}")
                    return ""
                text = response.json()["choices"][0]["message"]["content"]
                # Strip Qwen3 thinking tags. Handle both fully-closed `<think>..</think>`
                # and the unclosed-when-truncated case (drop everything before the close
                # if any, otherwise drop the whole thing if it's still inside <think>).
                import re as _re
                text = _re.sub(r"<think>.*?</think>", "", text, flags=_re.DOTALL)
                if "<think>" in text:
                    # Unclosed thinking block — fall back: keep nothing of the think,
                    # take whatever came after the close-tag if it leaked.
                    after = text.split("</think>", 1)
                    text = after[1] if len(after) > 1 else ""
                text = text.strip()
                # Strip wrapping quotes / markdown if any
                text = text.strip().strip('"').strip("'").strip()
                # Hard cap: keep prefix tight to avoid blowing the chunk budget
                if len(text) > 600:
                    text = text[:600].rsplit(".", 1)[0] + "."
                return text
            except Exception as e:
                if attempt < max_retries:
                    time.sleep(1)
                    continue
                print(f"   ⚠️ context prefix failed for chunk {block.chunk_index}: {e}")
        return ""

    def _generate_context_prefixes_parallel(self, blocks: List[ContentBlock], doc_title: str = "", workers: int = 6) -> None:
        """Populate block.context_prefix in parallel for a batch of chunks."""
        if os.getenv("RAG_INGEST_CONTEXT_PREFIX", "1") != "1":
            return
        from concurrent.futures import ThreadPoolExecutor, as_completed
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futures = {ex.submit(self._generate_context_prefix, b, doc_title): b for b in blocks}
            done = 0
            for fut in as_completed(futures):
                block = futures[fut]
                try:
                    block.context_prefix = fut.result() or ""
                except Exception as e:
                    block.context_prefix = ""
                    print(f"   ⚠️ prefix worker error on chunk {block.chunk_index}: {e}")
                done += 1
                if done % 10 == 0:
                    print(f"   ...{done}/{len(blocks)} prefixes generated")

    def _extract_concepts(self, block: ContentBlock, max_retries: int = 1) -> tuple[List[dict], List[str]]:
        """
        Extract atomic knowledge concepts AND STT keyterms from a content block
        in a single LLM call.

        Returns:
            (concepts, stt_keyterms)
              - concepts: [{name, type, description, difficulty_level, prerequisites}]
              - stt_keyterms: list of proper nouns / jargon / foreign terms to
                boost Deepgram Flux during voice exams. Heuristic: things a
                speech-to-text engine would mis-transcribe (people's names,
                place names, Latin/Sanskrit terms, technical jargon,
                abbreviations). Skip common English.
        """
        import httpx

        topic_info = ""
        if block.section_title:
            topic_info = f"TOPIC: {block.section_title}"
            if block.chapter_title:
                topic_info += f" (from {block.chapter_title})"

        prompt = f"""Extract two things from this educational content in ONE response:
  (a) atomic knowledge concepts, and
  (b) STT keyterms — proper nouns / jargon a speech-to-text engine would
      mis-transcribe (people, places, foreign/Latin terms, technical
      abbreviations). SKIP common English words.

{topic_info}
CONTENT:
{block.combined_context[:6000]}

(a) CONCEPTS — extract 3-8. Each concept should be:
- Atomic: One testable idea, not a whole chapter
- Named clearly: A student would recognize the term
- Typed: definition | theorem | procedure | formula | principle | term

DIFFICULTY CALIBRATION:
- basic: Single, standalone facts or definitions (e.g., "Neuron", "Hormone")
- intermediate: Concepts requiring understanding of 1-2 prerequisites (e.g., "Synapse" requires knowing neurons)
- advanced: Concepts requiring synthesis of multiple simpler concepts OR involving multi-step processes (e.g., "Feedback mechanism" requires hormone + target organ + regulation loop)

Aim for roughly 30% basic, 50% intermediate, 20% advanced distribution.

For each concept, identify prerequisites (other concepts a student must know first).
Prerequisites should be concept names that appear in this same document (or foundational knowledge).

(b) STT KEYTERMS — 0 to 15 short terms (under 95 chars each). Examples of GOOD keyterms:
  scientist/author names ("Heisenberg", "Boltzmann"), place/region names
  ("Andamans", "Coromandel"), Latin/Sanskrit/foreign terms ("res ipsa loquitur",
  "ahimsa"), domain abbreviations ("DPSP", "ATP"), technical compound nouns
  not in general English ("citric acid cycle"). DO NOT include: common
  English words, numbers, article references (e.g. "Article 21"), or
  sentence-length phrases.

Output ONLY valid JSON with both keys:
{{"concepts": [{{"name": "...", "type": "definition|theorem|procedure|formula|principle|term", "description": "1-2 sentence summary", "difficulty_level": "basic|intermediate|advanced", "prerequisites": ["concept name", ...]}}], "stt_keyterms": ["term1", "term2"]}}"""

        # Concept extraction is on the ingestion-critical path (downstream
        # retrieval depends on Concept + TEACHES). Use OpenAI gpt-4.1-mini as
        # primary — JSON-mode support, no reasoning tokens, reliable. Fall
        # back to Cerebras (non-reasoning Qwen instruct) then Groq llama.
        # Don't downgrade this back to qwen/qwen3-32b — it's a reasoning
        # model that silently empties responses on the 2nd parallel call.
        OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
        if OPENAI_API_KEY:
            api_url = "https://api.openai.com/v1/chat/completions"
            api_key = OPENAI_API_KEY
            model = "gpt-4.1-mini"
            use_json_mode = True
        elif CEREBRAS_API_KEY:
            api_url = CEREBRAS_URL
            api_key = CEREBRAS_API_KEY
            model = "qwen-3-235b-a22b-instruct-2507"
            use_json_mode = False
        else:
            api_url = GROQ_URL
            api_key = GROQ_API_KEY
            model = "llama-3.3-70b-versatile"
            use_json_mode = False

        for attempt in range(max_retries + 1):
            try:
                body = {
                    "model": model,
                    "messages": [
                        {"role": "system", "content": "You are an educational content analyst. Output valid JSON only."},
                        {"role": "user", "content": prompt}
                    ],
                    "max_tokens": 3000,
                    "temperature": 0.2,
                }
                if use_json_mode:
                    body["response_format"] = {"type": "json_object"}

                response = httpx.post(
                    api_url,
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json"
                    },
                    json=body,
                    timeout=60.0
                )

                if response.status_code == 429:
                    time.sleep(2 ** attempt)
                    continue

                if response.status_code != 200:
                    print(f"   ⚠️ Concept extraction API error: {response.status_code}")
                    continue

                text = response.json()["choices"][0]["message"]["content"]

                # Strip thinking tags if present (defensive — gpt-4.1-mini doesn't emit them)
                import re as _re
                text = _re.sub(r'<think>.*?</think>', '', text, flags=_re.DOTALL).strip()

                # Parse JSON
                start = text.find('{')
                end = text.rfind('}') + 1
                if start != -1 and end > start:
                    data = json.loads(text[start:end])
                    concepts = data.get("concepts", [])
                    # Validate and normalize
                    valid_types = {"definition", "theorem", "procedure", "formula", "principle", "term"}
                    valid_difficulties = {"basic", "intermediate", "advanced"}
                    result = []
                    for c in concepts:
                        if not c.get("name") or not c.get("description"):
                            continue
                        result.append({
                            "name": c["name"].strip(),
                            "type": c.get("type", "term").lower() if c.get("type", "").lower() in valid_types else "term",
                            "description": c["description"].strip()[:500],
                            "difficulty_level": c.get("difficulty_level", "intermediate").lower() if c.get("difficulty_level", "").lower() in valid_difficulties else "intermediate",
                            "prerequisites": [p.strip() for p in c.get("prerequisites", []) if isinstance(p, str) and p.strip()]
                        })

                    # STT keyterms — dedupe, trim, cap at 15 and 95 chars each
                    raw_terms = data.get("stt_keyterms") or []
                    seen: set[str] = set()
                    keyterms: list[str] = []
                    for t in raw_terms:
                        if not isinstance(t, str):
                            continue
                        cleaned = " ".join(t.split())
                        if not cleaned or len(cleaned) > 95:
                            continue
                        k = cleaned.lower()
                        if k in seen:
                            continue
                        seen.add(k)
                        keyterms.append(cleaned)
                        if len(keyterms) >= 15:
                            break

                    return result, keyterms

            except Exception as e:
                if attempt < max_retries:
                    print(f"   ⚠️ Concept extraction attempt {attempt+1} failed: {e}")
                    time.sleep(1)
                    continue
                print(f"   ❌ Concept extraction failed after {max_retries+1} attempts: {e}")

        return [], []

    def _generate_questions(self, block: ContentBlock, max_retries: int = 2, concept_names: List[str] = None) -> List[Question]:
        """
        Generate structured questions for a topic-level content block.

        Generates exactly 12 questions per topic:
        - 2 questions per Bloom's taxonomy level (Remember, Understand, Apply, Analyze, Evaluate, Create)
        - Mix of long-answer (4) and multiple-choice (8) questions
        - Balanced difficulty distribution

        Includes:
        - Retry logic for API failures
        - JSON parsing with error recovery
        - Figure reference validation
        - Graceful handling of invalid enum values
        - TTS-optimized versions (spoken_text, spoken_options)
        """
        import httpx
        import json
        import random
        from lib.voice_optimizer import optimize_for_tts

        # Build concept tagging instruction if concept names provided
        concept_tagging_instruction = ""
        if concept_names:
            concept_list = "\n".join(f"- {name}" for name in concept_names)
            concept_tagging_instruction = f"""
CONCEPT TAGGING (CRITICAL):
The following concepts have been extracted from this content:
{concept_list}

For EACH question, include a "tested_concepts" field listing 1-3 concept names
from the list above that this specific question tests. Be precise — only include
concepts the question directly assesses, not tangentially related ones.
"""

        # Build figure info for prompt if figures exist
        has_figures = hasattr(block, 'figure_map') and block.figure_map
        max_figure = max(block.figure_map.keys()) if has_figures else 0
        figure_instruction = ""
        if has_figures:
            # List the figures with their descriptions so the LLM can write
            # accurate orienting sentences that match what the student sees.
            figure_lines = []
            for fig_num in sorted(block.figure_map.keys()):
                fd = block.figure_map[fig_num]
                desc = (fd.get("description") or "").strip()
                figure_lines.append(f"  Figure {fig_num}: {desc[:300] if desc else '(no description)'}")
            figures_listing = "\n".join(figure_lines)
            figure_instruction = f"""
IMPORTANT - This content includes {len(block.figure_map)} figure(s):
{figures_listing}

When creating questions about a figure:
- Set "figure_ref": N in the JSON (1 to {max_figure}) to link it.
- Begin the question text with ONE orienting sentence describing what the
  figure shows, then ask the actual question. The orientation gives the
  student a moment to look at the image (which renders synchronously when
  the question lands) before processing the prompt — and reads naturally
  through TTS in the voice exam.
- Use the figure description above as your factual basis. Do NOT just say
  "Look at the figure" or "In the diagram below" — describe what is shown.
- GOOD: "The diagram shows a heart with four chambers labeled A through D.
  Which chamber receives oxygenated blood from the lungs?"
- BAD: "Which chamber receives oxygenated blood from the lungs?" (no
  orientation)
- BAD: "Look at Figure 1. Which chamber receives oxygenated blood from
  the lungs?" (vague — describe the figure instead)
- At least 1-2 questions should test understanding of the figures if they
  contain educational content.
"""

        # Topic info for context
        topic_info = ""
        if block.section_title:
            topic_info = f"\nTOPIC: {block.section_title}"
            if block.chapter_title:
                topic_info += f" (from {block.chapter_title})"

        prompt = f"""You are an expert educational assessment designer. Generate balanced questions across Bloom's taxonomy.
{topic_info}
CONTENT:
{block.combined_context[:8000]}
{figure_instruction}{concept_tagging_instruction}
REQUIREMENTS - Generate exactly 12 questions (2 per Bloom's level):

BLOOM'S TAXONOMY - Generate EXACTLY 2 questions for EACH level:
1. REMEMBER (2 questions) - Recall facts, definitions, terms
   - Question types: "What is...?", "Define...", "List...", "Name..."
   - Difficulty: basic

2. UNDERSTAND (2 questions) - Explain ideas, summarize, interpret
   - Question types: "Explain...", "Describe...", "Summarize...", "Compare..."
   - Difficulty: basic to intermediate

3. APPLY (2 questions) - Use knowledge in new situations, solve problems
   - Question types: "Calculate...", "Solve...", "Demonstrate...", "How would you use..."
   - Difficulty: intermediate

4. ANALYZE (2 questions) - Examine relationships, draw connections
   - Question types: "Why does...?", "What is the relationship...?", "Differentiate..."
   - Difficulty: intermediate to advanced

5. EVALUATE (2 questions) - Judge, critique, assess validity
   - Question types: "Assess...", "Critique...", "Justify...", "Which is better..."
   - Difficulty: advanced

6. CREATE (2 questions) - Design, construct, propose new solutions
   - Question types: "Design...", "Propose...", "What would happen if...", "Construct..."
   - Difficulty: advanced

QUESTION TYPE DISTRIBUTION:
- 4 Long-answer questions (for Analyze, Evaluate, Create levels)
- 8 Multiple-choice questions (for Remember, Understand, Apply levels)

MATH/LATEX HANDLING (CRITICAL):
- The content contains LaTeX math notation like $\\Delta Q$, $10^{{22}}$, $$E = mc^2$$
- PRESERVE LaTeX format EXACTLY in question text and options
- Use $...$ for inline math, $$...$$ for display equations
- Do NOT convert LaTeX to plain text (wrong: "delta Q", correct: "$\\Delta Q$")
- Do NOT use Unicode approximations (wrong: "ΔQ", correct: "$\\Delta Q$")
- Example question: "What is the change in charge $\\Delta Q$ when..."
- Example option: "A. $v = \\frac{{d}}{{t}}$"

FOR ALL QUESTIONS:
- text: Clear, unambiguous question text (preserve LaTeX math notation)
- bloom_level: remember/understand/apply/analyze/evaluate/create
- difficulty: basic/intermediate/advanced
- key_points: 2-4 points the answer should cover (CRITICAL FOR GRADING)

FOR LONG ANSWER:
- question_type: "long_answer"
- expected_time: 5-10 minutes
- correct_answer: A concise model answer (2-4 sentences) covering the key points

FOR MULTIPLE CHOICE:
- question_type: "multiple_choice"
- expected_time: 1-3 minutes
- options: Exactly 4 options as full text
- correct_answer: The letter (A, B, C, or D)
- DISTRACTOR REQUIREMENTS:
  * Each wrong option represents a plausible misconception
  * Base on common student errors
  * All options similar in length and structure

Output ONLY valid JSON:
{{
  "questions": [
    {{"text": "...", "bloom_level": "remember", "difficulty": "basic", "question_type": "multiple_choice", "expected_time": 2, "key_points": ["..."], "options": ["A...", "B...", "C...", "D..."], "correct_answer": "A", "tested_concepts": ["concept1"], "figure_ref": null}},
    {{"text": "...", "bloom_level": "remember", "difficulty": "basic", "question_type": "multiple_choice", "expected_time": 2, "key_points": ["..."], "options": ["A...", "B...", "C...", "D..."], "correct_answer": "B", "tested_concepts": ["concept1"], "figure_ref": null}},
    {{"text": "...", "bloom_level": "understand", "difficulty": "intermediate", "question_type": "multiple_choice", "expected_time": 2, "key_points": ["..."], "options": ["..."], "correct_answer": "C", "tested_concepts": ["concept1", "concept2"], "figure_ref": null}},
    {{"text": "...", "bloom_level": "understand", "difficulty": "intermediate", "question_type": "multiple_choice", "expected_time": 3, "key_points": ["..."], "options": ["..."], "correct_answer": "A", "tested_concepts": ["concept2"], "figure_ref": null}},
    {{"text": "...", "bloom_level": "apply", "difficulty": "intermediate", "question_type": "multiple_choice", "expected_time": 3, "key_points": ["..."], "options": ["..."], "correct_answer": "B", "tested_concepts": ["concept1"], "figure_ref": null}},
    {{"text": "...", "bloom_level": "apply", "difficulty": "intermediate", "question_type": "multiple_choice", "expected_time": 3, "key_points": ["..."], "options": ["..."], "correct_answer": "D", "tested_concepts": ["concept2", "concept3"], "figure_ref": null}},
    {{"text": "...", "bloom_level": "analyze", "difficulty": "advanced", "question_type": "multiple_choice", "expected_time": 3, "key_points": ["..."], "options": ["..."], "correct_answer": "A", "tested_concepts": ["concept1", "concept2"], "figure_ref": null}},
    {{"text": "...", "bloom_level": "analyze", "difficulty": "advanced", "question_type": "long_answer", "expected_time": 7, "key_points": ["..."], "correct_answer": "Model answer here...", "tested_concepts": ["concept3"], "figure_ref": null}},
    {{"text": "...", "bloom_level": "evaluate", "difficulty": "advanced", "question_type": "long_answer", "expected_time": 8, "key_points": ["..."], "correct_answer": "Model answer here...", "tested_concepts": ["concept1", "concept3"], "figure_ref": null}},
    {{"text": "...", "bloom_level": "evaluate", "difficulty": "advanced", "question_type": "long_answer", "expected_time": 7, "key_points": ["..."], "correct_answer": "Model answer here...", "tested_concepts": ["concept2"], "figure_ref": null}},
    {{"text": "...", "bloom_level": "create", "difficulty": "advanced", "question_type": "long_answer", "expected_time": 10, "key_points": ["..."], "correct_answer": "Model answer here...", "tested_concepts": ["concept1", "concept2", "concept3"], "figure_ref": null}},
    {{"text": "...", "bloom_level": "create", "difficulty": "advanced", "question_type": "multiple_choice", "expected_time": 3, "key_points": ["..."], "options": ["..."], "correct_answer": "C", "tested_concepts": ["concept3"], "figure_ref": null}}
  ]
}}

Note: "figure_ref" should be the figure number (1 to {max_figure if max_figure else 'N'}) if the question references a figure, or null if not.
"""

        def parse_bloom_level(value: str) -> BloomLevel:
            """Safely parse bloom level with fallback."""
            try:
                return BloomLevel(value.lower())
            except (ValueError, AttributeError):
                return BloomLevel.UNDERSTAND  # Safe default

        def parse_difficulty(value: str) -> Difficulty:
            """Safely parse difficulty with fallback."""
            try:
                return Difficulty(value.lower())
            except (ValueError, AttributeError):
                return Difficulty.INTERMEDIATE  # Safe default

        def resolve_figure_ref(figure_ref, block, has_figures, max_figure) -> tuple:
            """Resolve figure_ref to (figure_ref, image_key, description) with validation.

            image_key is the durable R2 file_key (used at session start to mint a
            signed URL). The figure_map carries the public-URL form for
            ContentBlock display/embedding; we derive the key from it here so
            Question persistence stores a key that does not leak the public
            r2.dev domain.
            """
            if not figure_ref or not has_figures:
                return None, None, None

            # Validate figure_ref is an integer
            if not isinstance(figure_ref, int):
                try:
                    figure_ref = int(figure_ref)
                except (ValueError, TypeError):
                    return None, None, None

            # Validate figure_ref is in bounds
            if figure_ref < 1 or figure_ref > max_figure:
                # Out of bounds - clear the reference
                return None, None, None

            if figure_ref in block.figure_map:
                fig_data = block.figure_map[figure_ref]
                # Prefer explicit "key" field if present (Mistral path may set
                # it directly); otherwise derive from the public URL.
                image_key = fig_data.get("key") or _r2_key_from_url(fig_data.get("url"))
                return figure_ref, image_key, fig_data.get("description")

            return None, None, None

        def parse_json_response(text: str) -> dict:
            """Parse JSON from LLM response with multiple strategies."""
            # Strategy 1: Find JSON object directly
            start = text.find('{')
            end = text.rfind('}') + 1
            if start != -1 and end > start:
                try:
                    return json.loads(text[start:end])
                except json.JSONDecodeError:
                    pass

            # Strategy 2: Try to extract from markdown code block
            if "```json" in text:
                try:
                    json_str = text.split("```json")[1].split("```")[0]
                    return json.loads(json_str.strip())
                except (IndexError, json.JSONDecodeError):
                    pass

            if "```" in text:
                try:
                    json_str = text.split("```")[1].split("```")[0]
                    return json.loads(json_str.strip())
                except (IndexError, json.JSONDecodeError):
                    pass

            raise ValueError("Could not parse JSON from response")

        # Retry loop
        last_error = None
        for attempt in range(max_retries + 1):
            try:
                # Use GPT-OSS-120B via Cerebras for question generation (fast + good quality)
                response = httpx.post(
                    CEREBRAS_URL,
                    headers={
                        "Authorization": f"Bearer {CEREBRAS_API_KEY}",
                        "Content-Type": "application/json"
                    },
                    json={
                        "model": "gpt-oss-120b",
                        "messages": [
                            {"role": "system", "content": "You are an educational question generator. Output valid JSON only."},
                            {"role": "user", "content": prompt}
                        ],
                        "max_tokens": 8000,
                        "temperature": 0.3
                    },
                    timeout=60.0
                )

                if response.status_code == 429:
                    # Rate limited - wait and retry
                    if attempt < max_retries:
                        time.sleep(2 ** attempt)
                        continue
                    print(f"   ⚠️ Rate limited after {max_retries + 1} attempts")
                    return []

                if response.status_code != 200:
                    last_error = f"API error: {response.status_code}"
                    if attempt < max_retries:
                        time.sleep(1)
                        continue
                    print(f"   ⚠️ GPT-OSS API error: {response.status_code}")
                    return []

                result = response.json()
                msg = result["choices"][0]["message"]
                # gpt-oss-120b returns 'reasoning' instead of 'content'
                text = msg.get("content") or msg.get("reasoning", "")

                # Parse JSON with multiple strategies
                data = parse_json_response(text)

                # Convert to Question objects
                questions = []

                # Handle new unified "questions" format (12 questions per topic)
                all_questions = data.get("questions", [])

                # Fallback: support old format with separate arrays
                if not all_questions:
                    all_questions = data.get("long_answer_questions", []) + data.get("multiple_choice_questions", [])

                for q in all_questions:
                    figure_ref, image_key, image_desc = resolve_figure_ref(
                        q.get("figure_ref"), block, has_figures, max_figure
                    )

                    question_text = q.get("text", "")
                    question_type_str = q.get("question_type", "multiple_choice").lower()
                    options = q.get("options", [])
                    correct_answer = q.get("correct_answer", "")

                    # Determine question type
                    if question_type_str == "long_answer":
                        q_type = QuestionType.LONG_ANSWER
                    else:
                        q_type = QuestionType.MULTIPLE_CHOICE

                    # The model writes options as "A. text"; an option's letter is its position, so drop the
                    # printed label before shuffling or it goes stale ("A. text" ends up in position C).
                    if q_type == QuestionType.MULTIPLE_CHOICE and options:
                        from lib.mcq_options import clean_options
                        options = clean_options(options)

                    # MCQ answer shuffle — fix LLM bias toward "A"
                    if q_type == QuestionType.MULTIPLE_CHOICE and options and correct_answer:
                        correct_idx = ord(correct_answer.upper()) - ord('A')
                        if 0 <= correct_idx < len(options):
                            correct_text = options[correct_idx]
                            random.shuffle(options)
                            new_idx = options.index(correct_text)
                            correct_answer = chr(ord('A') + new_idx)

                    # Parse tested_concepts from LLM response
                    tested_concepts = [
                        c.strip() for c in q.get("tested_concepts", [])
                        if isinstance(c, str) and c.strip()
                    ]

                    try:
                        # Build spoken_options after shuffle
                        spoken_opts = (
                            [optimize_for_tts(opt) for opt in options]
                            if options and q_type == QuestionType.MULTIPLE_CHOICE
                            else None
                        )

                        questions.append(Question(
                            text=question_text,
                            bloom_level=parse_bloom_level(q.get("bloom_level", "understand")),
                            difficulty=parse_difficulty(q.get("difficulty", "intermediate")),
                            question_type=q_type,
                            expected_time=q.get("expected_time", 5 if q_type == QuestionType.LONG_ANSWER else 2),
                            key_points=q.get("key_points", []),
                            options=options if q_type == QuestionType.MULTIPLE_CHOICE else None,
                            correct_answer=correct_answer or None,
                            tested_concepts=tested_concepts,
                            spoken_text=optimize_for_tts(question_text),
                            spoken_options=spoken_opts,
                            figure_ref=figure_ref,
                            image_key=image_key,
                            image_description=image_desc
                        ))
                    except Exception as e:
                        print(f"   ⚠️ Skipping malformed question: {e}")

                # Log Bloom's distribution for verification
                bloom_counts = {}
                for q in questions:
                    level = q.bloom_level.value
                    bloom_counts[level] = bloom_counts.get(level, 0) + 1
                print(f"   📊 Generated {len(questions)} questions: {bloom_counts}")

                return questions

            except json.JSONDecodeError as e:
                last_error = f"JSON parse error: {e}"
                if attempt < max_retries:
                    time.sleep(1)
                    continue
            except Exception as e:
                last_error = str(e)
                if attempt < max_retries:
                    time.sleep(1)
                    continue

        print(f"   ⚠️ Failed to generate questions after {max_retries + 1} attempts: {last_error}")
        return []


    def _batch_caption_images(self, images: List[str], max_workers: int = 5) -> List[Tuple[str, str, bool]]:
        """
        Caption multiple images in parallel, classify their type, and tag
        whether they are educationally relevant.

        The Mistral OCR path used to upload + caption + figure-map every
        image the model returned, including page footers, logos, watermarks,
        and decorative borders. Those then became candidates for question
        generation. EDUCATIONAL=no images are kept in R2 (so the original
        document still renders) but excluded from figure_map upstream so
        QP gen never sees them.

        Returns:
            List of tuples: (caption, image_type, is_educational)
            image_type ∈ {circuit, anatomy, flowchart, graph, diagram,
                          equation, map, table, photo, decorative, other}
            is_educational: True if the image teaches a concept or shows
                            data; False for logos/headers/watermarks/etc.
        """
        def caption_and_classify(img_b64: str) -> Tuple[str, str, bool]:
            messages = [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": """Analyze this image from a document and provide:
1. A description (1-2 sentences) of what is shown.
2. The image type: circuit, anatomy, flowchart, graph, diagram, equation, map, table, photo, decorative, other
3. Whether it is educationally relevant.
   - YES if it shows a concept, diagram, chart, labelled figure, scientific image, data visualisation, or anything a student would need to study.
   - NO if it is a logo, brand mark, watermark, page header/footer, decorative icon, border, background pattern, author photo, publisher mark, or clipart.

Format your response EXACTLY as:
TYPE: [one of the types above]
EDUCATIONAL: [yes/no]
DESCRIPTION: [your description]"""
                        },
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/jpeg;base64,{img_b64}"}
                        }
                    ]
                }
            ]
            try:
                response = self.vision_llm.invoke(messages)
                content = response.content

                # Parse response to extract type, educational flag, and description
                image_type = "other"
                description = content
                # Default to True so a malformed/missing EDUCATIONAL line
                # doesn't accidentally drop a legitimate educational image.
                is_educational = True

                if "TYPE:" in content:
                    lines = content.split("\n")
                    for i, line in enumerate(lines):
                        if line.strip().startswith("TYPE:"):
                            type_value = line.split(":", 1)[1].strip().lower()
                            valid_types = ["circuit", "anatomy", "flowchart", "graph", "diagram", "equation", "map", "table", "photo", "decorative", "other"]
                            if type_value in valid_types:
                                image_type = type_value
                        elif line.strip().startswith("EDUCATIONAL:"):
                            ed_value = line.split(":", 1)[1].strip().lower()
                            is_educational = ed_value.startswith("y")
                        elif line.strip().startswith("DESCRIPTION:"):
                            description = line.split(":", 1)[1].strip()
                            if i < len(lines) - 1:
                                description += " " + " ".join(lines[i+1:])
                            break

                # If the model picked the explicit "decorative" type, treat
                # it as non-educational regardless of what EDUCATIONAL: said
                # — keeps the two signals consistent.
                if image_type == "decorative":
                    is_educational = False

                return (description, image_type, is_educational)
            except Exception as e:
                print(f"Failed to caption image: {e}")
                return ("Image description unavailable", "other", True)

        # Parallel execution
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            results = list(executor.map(caption_and_classify, images))

        return results
    

    # ========== Neo4j Write Functions ==========
    
    def _upsert_document(self, tx, doc_meta: dict):
        """Create or update document node in Neo4j"""
        tx.run(
            """
            MERGE (u:User {id: $user_id})
            MERGE (d:Document {documentId: $doc_id})
            ON CREATE SET 
                d.title = $title,
                d.source = $source,
                d.created_at = datetime()
            MERGE (u)-[:UPLOADED]->(d)
            """,
            **doc_meta
        )
    
    def _create_content_block(self, tx, payload: dict):
        """Create ContentBlock node with embeddings, hierarchy, and rich metadata.

        Uses MERGE with both ON CREATE SET (full insert) and ON MATCH SET
        (re-ingest path) so re-running ingestion on an existing doc actually
        refreshes the embedding, combined_context and context_prefix.
        Without ON MATCH SET, MERGE leaves stale embeddings on existing blocks.
        """
        tx.run(
            """
            MATCH (d:Document {documentId: $doc_id})
            MERGE (cb:ContentBlock {block_id: $block_id})
            ON CREATE SET
                cb.chunk_index = $chunk_index,
                cb.text_content = $text_content,
                cb.combined_context = $combined_context,
                cb.context_prefix = $context_prefix,
                cb.page_from = $page_from,
                cb.page_to = $page_to,
                cb.page_start = $page_start,
                cb.page_end = $page_end,
                cb.has_images = $has_images,
                cb.has_tables = $has_tables,
                cb.image_count = $image_count,
                cb.table_count = $table_count,
                cb.embedding = $embedding,
                cb.page_number = $page_number,
                cb.bbox = $bbox,
                cb.chapter_title = $chapter_title,
                cb.section_title = $section_title,
                cb.heading_level = $heading_level,
                cb.image_urls = $image_urls,
                cb.image_descriptions = $image_descriptions,
                cb.image_types = $image_types,
                cb.content_type = $content_type,
                cb.definitions = $definitions,
                cb.procedure_steps = $procedure_steps,
                cb.equations = $equations,
                cb.code_blocks = $code_blocks,
                cb.tables = $tables,
                cb.stt_keyterms = $stt_keyterms,
                cb.created_at = datetime()
            ON MATCH SET
                cb.text_content = $text_content,
                cb.combined_context = $combined_context,
                cb.context_prefix = $context_prefix,
                cb.embedding = $embedding,
                cb.chapter_title = $chapter_title,
                cb.section_title = $section_title,
                cb.heading_level = $heading_level,
                cb.content_type = $content_type,
                cb.stt_keyterms = $stt_keyterms,
                cb.updated_at = datetime()
            MERGE (d)-[:HAS_CONTENT_BLOCK]->(cb)
            """,
            **payload
        )

    def _create_hierarchy_nodes(self, tx, doc_id: str, content_blocks: List[ContentBlock]):
        """
        Create Chapter and Section nodes in Neo4j for hierarchy-aware retrieval.
        Links ContentBlocks to their respective Chapter/Section.
        """
        # Collect unique chapters and sections
        chapters = {}  # {chapter_title: [block_ids]}
        sections = {}  # {(chapter_title, section_title): [block_ids]}

        for i, block in enumerate(content_blocks):
            block_id = f"{doc_id}::block::{i}"

            if block.chapter_title:
                if block.chapter_title not in chapters:
                    chapters[block.chapter_title] = []
                chapters[block.chapter_title].append(block_id)

                if block.section_title:
                    key = (block.chapter_title, block.section_title)
                    if key not in sections:
                        sections[key] = []
                    sections[key].append(block_id)

        # Create Chapter nodes
        for chapter_title, block_ids in chapters.items():
            tx.run(
                """
                MATCH (d:Document {documentId: $doc_id})
                MERGE (c:Chapter {doc_id: $doc_id, title: $chapter_title})
                MERGE (d)-[:HAS_CHAPTER]->(c)
                WITH c
                UNWIND $block_ids AS block_id
                MATCH (cb:ContentBlock {block_id: block_id})
                MERGE (c)-[:CONTAINS]->(cb)
                """,
                doc_id=doc_id,
                chapter_title=chapter_title,
                block_ids=block_ids
            )

        # Create Section nodes
        for (chapter_title, section_title), block_ids in sections.items():
            tx.run(
                """
                MATCH (c:Chapter {doc_id: $doc_id, title: $chapter_title})
                MERGE (s:Section {doc_id: $doc_id, title: $section_title, chapter: $chapter_title})
                MERGE (c)-[:HAS_SECTION]->(s)
                WITH s
                UNWIND $block_ids AS block_id
                MATCH (cb:ContentBlock {block_id: block_id})
                MERGE (s)-[:CONTAINS]->(cb)
                """,
                doc_id=doc_id,
                chapter_title=chapter_title,
                section_title=section_title,
                block_ids=block_ids
            )

    def _create_concept_nodes(self, tx, block_id: str, concepts: List[dict], doc_id: str, write_prerequisites: bool = False):
        """
        Create Concept nodes and TEACHES relationships for a ContentBlock.

        `write_prerequisites` (default False) — when True, also writes
        `Concept-[:REQUIRES]->Concept` edges from the LLM-extracted prerequisite
        names. **Default is False because LLM-extracted prerequisites over
        arbitrary user-uploaded docs hallucinate.** Hand-curated prerequisite
        chains belong to CLAT-LR (which uses its own Cypher in
        `clat_content_generator.py`, not this function).
        """
        from datetime import datetime

        for idx, concept in enumerate(concepts):
            concept_id = f"{doc_id}::concept::{concept['name'].lower().replace(' ', '_')}"

            # Use pre-computed embedding from enrich_content_blocks (avoids HTTP calls in transaction)
            embedding = concept.get("embedding", [])

            # Decay factor and difficulty rank (for ON MATCH: keep max difficulty)
            decay_map = {"basic": 0.03, "intermediate": 0.05, "advanced": 0.07}
            difficulty_rank_map = {"basic": 1, "intermediate": 2, "advanced": 3}
            decay_factor = decay_map.get(concept.get("difficulty_level", "intermediate"), 0.05)
            difficulty_rank = difficulty_rank_map.get(concept.get("difficulty_level", "intermediate"), 2)

            # Create concept node and link to ContentBlock
            tx.run(
                """
                MERGE (c:Concept {concept_id: $concept_id})
                ON CREATE SET c.name = $name,
                              c.doc_id = $doc_id,
                              c.type = $type,
                              c.description = $description,
                              c.difficulty_level = $difficulty_level,
                              c.difficulty_rank = $difficulty_rank,
                              c.embedding = $embedding,
                              c.decay_factor = $decay_factor,
                              c.created_at = $created_at
                ON MATCH SET c.difficulty_level = CASE
                                 WHEN $difficulty_rank > coalesce(c.difficulty_rank, 0)
                                 THEN $difficulty_level ELSE c.difficulty_level END,
                             c.difficulty_rank = CASE
                                 WHEN $difficulty_rank > coalesce(c.difficulty_rank, 0)
                                 THEN $difficulty_rank ELSE coalesce(c.difficulty_rank, 0) END,
                             c.embedding = CASE
                                 WHEN size(c.embedding) = 0 THEN $embedding ELSE c.embedding END
                WITH c
                MATCH (cb:ContentBlock {block_id: $block_id})
                MERGE (cb)-[:TEACHES]->(c)
                """,
                name=concept["name"],
                doc_id=doc_id,
                concept_id=concept_id,
                type=concept.get("type", "term"),
                description=concept.get("description", ""),
                difficulty_level=concept.get("difficulty_level", "intermediate"),
                difficulty_rank=difficulty_rank,
                embedding=embedding,
                decay_factor=decay_factor,
                block_id=block_id,
                created_at=datetime.utcnow().isoformat()
            )

        # Create prerequisite relationships (REQUIRES) within the same document
        # ONLY when explicitly opted in. Default off — auto-extracted prerequisites
        # over arbitrary uploads hallucinate. CLAT-LR has its own Cypher path.
        if write_prerequisites:
            for concept in concepts:
                for prereq_name in concept.get("prerequisites", []):
                    tx.run(
                        """
                        MATCH (c1:Concept {name: $name, doc_id: $doc_id})
                        MATCH (c2:Concept {name: $prereq_name, doc_id: $doc_id})
                        WHERE c1 <> c2
                        MERGE (c1)-[:REQUIRES]->(c2)
                        """,
                        name=concept["name"],
                        prereq_name=prereq_name,
                        doc_id=doc_id
                    )

    def _create_question_nodes(self, tx, block_id: str, questions: List, doc_id: str):
        """
        Create individual Question nodes from a ContentBlock's questions.
        Links each Question to specific Concepts via TESTS relationship using tested_concepts.
        Falls back to block-level linking if tested_concepts is empty.
        """
        for idx, q in enumerate(questions):
            question_id = f"{block_id}::q::{idx}"
            tested_concepts = q.tested_concepts if hasattr(q, 'tested_concepts') else []

            # Create the question node
            # image_key is the durable R2 file_key. URLs are minted per-session
            # by /start-exam-session via signed URL — never persisted here so
            # we don't pin a leaky public r2.dev URL onto the question record.
            tx.run(
                """
                MERGE (q:Question {question_id: $question_id})
                ON CREATE SET q.text = $text,
                              q.bloom_level = $bloom_level,
                              q.difficulty = $difficulty,
                              q.question_type = $question_type,
                              q.expected_time = $expected_time,
                              q.key_points = $key_points,
                              q.options = $options,
                              q.correct_answer = $correct_answer,
                              q.tested_concepts = $tested_concepts,
                              q.doc_id = $doc_id,
                              q.block_id = $block_id,
                              q.image_key = $image_key,
                              q.image_description = $image_description,
                              q.figure_ref = $figure_ref
                """,
                question_id=question_id,
                text=q.text,
                bloom_level=q.bloom_level.value,
                difficulty=q.difficulty.value,
                question_type=q.question_type.value,
                expected_time=q.expected_time,
                key_points=q.key_points or [],
                options=q.options or [],
                correct_answer=q.correct_answer or "",
                tested_concepts=tested_concepts,
                doc_id=doc_id,
                block_id=block_id,
                image_key=getattr(q, "image_key", None),
                image_description=getattr(q, "image_description", None),
                figure_ref=getattr(q, "figure_ref", None),
            )

            # Link to specific concepts via tested_concepts, or fall back to block-level
            if tested_concepts:
                # Per-question concept linking: only link to concepts this question actually tests
                for concept_name in tested_concepts:
                    concept_id = f"{doc_id}::concept::{concept_name.lower().replace(' ', '_')}"
                    tx.run(
                        """
                        MATCH (q:Question {question_id: $question_id})
                        MATCH (c:Concept {concept_id: $concept_id})
                        MERGE (q)-[:TESTS]->(c)
                        """,
                        question_id=question_id,
                        concept_id=concept_id
                    )
            else:
                # Fallback: link to all concepts from parent block (backward compat)
                tx.run(
                    """
                    MATCH (q:Question {question_id: $question_id})
                    MATCH (cb:ContentBlock {block_id: $block_id})-[:TEACHES]->(c:Concept)
                    MERGE (q)-[:TESTS]->(c)
                    """,
                    question_id=question_id,
                    block_id=block_id
                )

    def _create_cross_document_links(self, tx, doc_id: str):
        """Create RELATED_TO relationships between concepts with the same name across documents."""
        tx.run(
            """
            MATCH (c1:Concept {doc_id: $doc_id})
            MATCH (c2:Concept)
            WHERE c1.name = c2.name AND c1.doc_id <> c2.doc_id
            MERGE (c1)-[:RELATED_TO {weight: 1.0, cross_document: true}]->(c2)
            """,
            doc_id=doc_id
        )

    def persist_to_neo4j(self, doc_id: str, doc_meta: dict, content_blocks: List[ContentBlock]):
        """
        Persist document, content blocks, and questions to Neo4j.
        Creates the full graph structure with embeddings.
        """
        if not self.neo4j_driver:
            print("⚠️  Neo4j not available, skipping graph persistence")
            return
        
        persist_start = time.time()
        print("\n💾 Persisting to Neo4j...")
        
        with self.neo4j_driver.session() as session:
            # 1. Create/update document
            session.execute_write(self._upsert_document, doc_meta)
            print(f"✅ Created document: {doc_id}")
            
            # 2. Create content blocks
            block_ids = []
            skipped_blocks = 0
            for i, block in enumerate(content_blocks):
                # Validation: Skip blocks with empty text_content to prevent ghost nodes
                if not block.text_content or not block.text_content.strip():
                    print(f"⚠️  Skipping block {i} - empty text_content")
                    skipped_blocks += 1
                    continue

                block_id = f"{doc_id}::block::{i}"
                block_ids.append(block_id)

                # Extract page metadata if available
                page_from = block.meta.get("page_from")
                page_to = block.meta.get("page_to")
                
                # Use page_start/page_end if available (topic-level blocks), fallback to page_number
                block_page_start = getattr(block, 'page_start', block.page_number)
                block_page_end = getattr(block, 'page_end', block.page_number)

                payload = {
                    "doc_id": doc_id,
                    "block_id": block_id,
                    "chunk_index": i,
                    # Truncation caps. The old 5000 silently dropped second-half
                    # of any topic-merged section (e.g., section spans pages 10-13
                    # → goitre/dwarfism content sat past 5000 chars and was lost).
                    # 24000 fits typical textbook sections AND stays well under
                    # text-embedding-3-small's ~32k char limit.
                    "text_content": block.text_content[:24000],
                    "combined_context": block.combined_context[:24000],
                    "context_prefix": getattr(block, "context_prefix", "") or "",
                    "page_from": page_from,
                    "page_to": page_to,
                    "page_start": block_page_start,  # First page of topic
                    "page_end": block_page_end,      # Last page of topic
                    "has_images": len(block.image_urls) > 0 or len(block.image_captions) > 0,
                    "has_tables": len(block.related_tables) > 0,
                    "image_count": len(block.image_urls) or len(block.image_captions),
                    "table_count": len(block.related_tables),
                    "embedding": block.embeddings or [],
                    "page_number": block.page_number,
                    "bbox": block.bbox,  # Optional: [x1, y1, x2, y2] for scroll-to
                    # Hierarchy fields
                    "chapter_title": block.chapter_title,
                    "section_title": block.section_title,
                    "heading_level": block.heading_level,
                    # Image fields
                    "image_urls": block.image_urls,
                    "image_descriptions": block.image_descriptions,
                    "image_types": getattr(block, 'image_types', []),
                    # NEW: Content type classification
                    "content_type": getattr(block, 'content_type', 'narrative'),
                    # NEW: Extracted structured content (as JSON strings for Neo4j)
                    "definitions": json.dumps(getattr(block, 'definitions', [])),
                    "procedure_steps": json.dumps(getattr(block, 'procedure_steps', [])),
                    "equations": json.dumps(getattr(block, 'equations', [])),
                    "code_blocks": json.dumps(getattr(block, 'code_blocks', [])),
                    "tables": json.dumps(getattr(block, 'tables', [])),
                    "stt_keyterms": getattr(block, 'stt_keyterms', []) or [],
                }
                
                session.execute_write(self._create_content_block, payload)
                print(f"✅ Created ContentBlock {i+1}/{len(content_blocks)}")
                
                # 3. Create Concept nodes and TEACHES/REQUIRES relationships
                if block.concepts:
                    session.execute_write(
                        self._create_concept_nodes,
                        block_id,
                        block.concepts,
                        doc_id
                    )
                    print(f"  ✅ Created {len(block.concepts)} Concept nodes")

                # 4. Create individual Question nodes (linked to Concepts via TESTS if concepts exist)
                if block.questions:
                    session.execute_write(
                        self._create_question_nodes,
                        block_id,
                        block.questions,
                        doc_id
                    )
                    print(f"  ✅ Created {len(block.questions)} Question nodes")

            # 6. Create hierarchy nodes (Chapter, Section) for hierarchy-aware retrieval
            session.execute_write(self._create_hierarchy_nodes, doc_id, content_blocks)
            print("✅ Created hierarchy nodes (Chapters, Sections)")

            # 7. Create cross-document concept links
            session.execute_write(self._create_cross_document_links, doc_id)
            print("✅ Created cross-document concept links")

        persist_elapsed = time.time() - persist_start
        if skipped_blocks > 0:
            print(f"⚠️  Skipped {skipped_blocks} blocks with empty text_content")
        print(f"✅ Successfully persisted to Neo4j in {persist_elapsed:.2f}s")


    def ingest_document_fast(
        self,
        file_path: str,
        doc_id: str,
        user_id: str,
        title: str = None,
        # 6000 was too coarse: at 6k chars, multiple subsections (e.g., 6.1.1
        # and 6.1.2) often share a single raw chunk, which forces the hierarchy
        # LLM to merge them. 1800 keeps each raw chunk roughly subsection-sized
        # so the hierarchy detector can split by leaf node.
        chunk_size: int = 1800,
        generate_questions: bool = True
    ) -> dict:
        """
        Production ingestion pipeline with chunk-level embedding.

        Supports: PDF, DOCX, PPTX, Markdown, Images (PNG/JPG/TIFF/BMP/WEBP)

        Phases:
        1. Text extraction (PyMuPDF for PDF, python-docx/pptx, OCR for images)
        2. Image extraction + vision filtering (PDF only)
        3. Hierarchy creation with LLM (chapters/sections)
        3b. Empty block filtering + content enrichment (regex-based)
        4. Match images to chunks
        5. Embeddings + questions (parallel)
        6. Persist to Neo4j

        Args:
            file_path: Path to document file (any supported format)
            doc_id: Unique document identifier
            user_id: User who uploaded the document
            title: Optional document title
            chunk_size: Target characters per chunk
            generate_questions: Whether to generate questions

        Returns:
            Summary dict with counts and timing
        """
        from pathlib import Path
        from lib.text_chunker import chunk_pages
        import os as _os

        total_start = time.time()
        ext = _os.path.splitext(file_path)[1].lower()
        image_formats = ['.png', '.jpg', '.jpeg', '.tiff', '.tif', '.bmp', '.webp']

        print(f"\n{'='*60}")
        print("🚀 FAST Ingestion Pipeline")
        print(f"📄 Document: {Path(file_path).name} ({ext})")
        print(f"🆔 Doc ID: {doc_id}")
        print(f"{'='*60}\n")

        # Default title from filename
        if not title:
            title = Path(file_path).stem

        # ===== Mistral OCR (default PDF path) =====
        # Single API call replaces Phase 1 (text) + Phase 2 (images) + Phase 3
        # (LLM hierarchy) + Phase 4 (image-to-chunk matching). Auto-falls back
        # to the legacy PyMuPDF + LLM-hierarchy path if Mistral errors or if
        # MISTRAL_API_KEY isn't configured.
        # OCR_PROVIDER=vlm swaps the Mistral call for per-page VLM OCR
        # (lib/vlm_ocr.py, DeepInfra); everything downstream is shared.
        ocr_provider = os.getenv("OCR_PROVIDER", "mistral").strip().lower()
        if ocr_provider == "vlm":
            use_mistral_ocr = ext == '.pdf' and bool(os.getenv("DEEPINFRA_API_KEY"))
        else:
            use_mistral_ocr = ext == '.pdf' and bool(MISTRAL_API_KEY)
        if use_mistral_ocr:
            print(f"⏳ Phase 1-4 ({'VLM' if ocr_provider == 'vlm' else 'Mistral'} OCR fast path)...")
            try:
                t_ocr_phase = time.time()
                if ocr_provider == "vlm":
                    from lib.vlm_ocr import vlm_ocr_extract_pdf
                    ocr_data = vlm_ocr_extract_pdf(file_path, include_image_base64=True)
                else:
                    ocr_data = mistral_ocr_extract_pdf(file_path, include_image_base64=True)
                ocr_pages = ocr_data.get("pages", [])
                temp_blocks, image_index = self._build_blocks_from_mistral_pages(
                    ocr_pages, doc_id, doc_title=title,
                )
                # Build pages_text from per-page markdown for downstream metrics
                pages_text = [p.get("markdown", "") for p in ocr_pages]
                images_by_page = {}
                images_before_vision = sum(len(p.get("images", []) or []) for p in ocr_pages)
                images_after_vision = sum(len(b.image_urls) for b in temp_blocks)
                # Skip the legacy phases by jumping past them
                ocr_phase_seconds = time.time() - t_ocr_phase
                print(
                    f"✅ Mistral OCR fast path complete: "
                    f"{len(ocr_pages)} pages → {len(temp_blocks)} blocks  "
                    f"({images_before_vision} images extracted, {images_after_vision} attached)\n"
                )
                # Filter empty blocks
                pre_filter = len(temp_blocks)
                temp_blocks = [b for b in temp_blocks if b.text_content and b.text_content.strip()]
                skipped_empty = pre_filter - len(temp_blocks)
                if skipped_empty:
                    print(f"   ⚠️  Filtered {skipped_empty} empty blocks")
                # Run the same content-detector enrichment the legacy path runs
                from lib.content_detector import detect_content_type, extract_definitions, extract_procedure_steps
                from lib.math_to_speech import extract_equations
                for block in temp_blocks:
                    block.content_type = detect_content_type(block.text_content).value
                    if block.content_type == "definition" or "definition" in block.text_content.lower():
                        block.definitions = extract_definitions(block.text_content)
                    if block.content_type == "procedure":
                        block.procedure_steps = extract_procedure_steps(block.text_content)
                    # Mistral emits clean LaTeX in markdown — extract_equations will now find real math
                    block.equations = extract_equations(block.text_content)
                    block.code_blocks = self._extract_code_blocks(block.text_content)
                # Phase 5a: Contextual prefix
                if os.getenv("RAG_INGEST_CONTEXT_PREFIX", "1") == "1":
                    print("⏳ Phase 5a: Contextual prefix generation...")
                    self._generate_context_prefixes_parallel(temp_blocks, doc_title=title or "")
                    populated = sum(1 for b in temp_blocks if b.context_prefix)
                    print(f"✅ Phase 5a complete ({populated}/{len(temp_blocks)} prefixes generated)\n")
                # Phase 5: Embeddings + Concepts (+ Questions)
                print(f"⏳ Phase 5: Embeddings + Concepts{' + Questions' if generate_questions else ''} (parallel)...")
                for block in temp_blocks:
                    block.combined_context = build_combined_context_with_figures(block)
                temp_blocks = self.enrich_content_blocks(
                    temp_blocks,
                    parallel_questions=True,
                    extract_concepts=True,
                    generate_questions=generate_questions,
                )
                print("✅ Phase 5 complete\n")
                # Phase 6: persist
                print("⏳ Phase 6: Neo4j Persistence...")
                doc_meta = {
                    "user_id": user_id,
                    "doc_id": doc_id,
                    "title": title,
                    "source": Path(file_path).name,
                }
                self.persist_to_neo4j(doc_id, doc_meta, temp_blocks)
                print("✅ Phase 6 complete\n")
                # Build summary
                total_elapsed = time.time() - total_start
                total_questions = sum(len(b.questions) for b in temp_blocks)
                total_images = sum(len(b.image_urls) for b in temp_blocks)
                chapters = set(b.chapter_title for b in temp_blocks if b.chapter_title)
                sections = set(b.section_title for b in temp_blocks if b.section_title)
                summary = {
                    "doc_id": doc_id,
                    "title": title,
                    "content_blocks": len(temp_blocks),
                    "chapters": len(chapters),
                    "sections": len(sections),
                    "questions": total_questions,
                    "images_extracted": images_before_vision,
                    "images_uploaded": len(image_index),
                    "images_matched": total_images,
                    "page_count": len(pages_text),
                    "skipped_empty_blocks": skipped_empty,
                    "orphan_chunks": 0,
                    "image_description_failures": 0,
                    "elapsed_seconds": round(total_elapsed, 2),
                    "pipeline": "fast-vlm-ocr" if ocr_provider == "vlm" else "fast-mistral-ocr",
                    "ocr_provider": ocr_provider,
                    "ocr_phase_seconds": round(ocr_phase_seconds, 2),
                }
                if ocr_provider == "vlm":
                    summary["ocr_timing"] = ocr_data.get("timing", {})
                print(f"{'='*60}")
                print("✅ Mistral-OCR Ingestion Complete!")
                print(f"   📦 Blocks: {summary['content_blocks']}")
                print(f"   📖 Chapters: {summary['chapters']}, Sections: {summary['sections']}")
                print(f"   ❓ Questions: {summary['questions']}")
                print(f"   🖼️  Images: {summary['images_extracted']} extracted, {summary['images_matched']} attached")
                print(f"   ⏱️  Time: {total_elapsed:.2f}s ({total_elapsed/60:.1f} min)")
                print(f"{'='*60}\n")
                return summary
            except Exception as e:
                print(f"⚠️  Mistral OCR path failed: {type(e).__name__}: {e}")
                print("   Falling back to legacy PyMuPDF + LLM-hierarchy path...\n")

        # ===== Phase 1: Text extraction (multi-format) — legacy path =====
        print(f"⏳ Phase 1: Text Extraction ({ext})...")

        if ext == '.pdf':
            from lib.encoding_check import extract_pdf_with_fallback
            pages_text = extract_pdf_with_fallback(file_path, doc_id=doc_id)
        elif ext in ['.docx', '.doc']:
            from docx import Document as DocxDocument
            doc = DocxDocument(file_path)
            elements = []
            for para in doc.paragraphs:
                text = para.text.strip()
                if text:
                    if para.style.name.startswith('Heading'):
                        elements.append(f"\n## {text}\n")
                    else:
                        elements.append(text)
            for table in doc.tables:
                table_text = []
                for row in table.rows:
                    row_text = " | ".join(cell.text.strip() for cell in row.cells)
                    table_text.append(row_text)
                if table_text:
                    elements.append("\n" + "\n".join(table_text) + "\n")
            pages_text = []
            current_page, current_length = [], 0
            for text in elements:
                if current_length + len(text) > 4000 and current_page:
                    pages_text.append("\n\n".join(current_page))
                    current_page, current_length = [text], len(text)
                else:
                    current_page.append(text)
                    current_length += len(text)
            if current_page:
                pages_text.append("\n\n".join(current_page))
        elif ext in ['.pptx', '.ppt']:
            from pptx import Presentation
            prs = Presentation(file_path)
            pages_text = []
            for slide_num, slide in enumerate(prs.slides, 1):
                slide_texts = []
                for shape in slide.shapes:
                    if hasattr(shape, "text_frame"):
                        for para in shape.text_frame.paragraphs:
                            text = para.text.strip()
                            if text:
                                slide_texts.append(text)
                    if shape.has_table:
                        for row in shape.table.rows:
                            row_text = " | ".join(cell.text.strip() for cell in row.cells)
                            if row_text.strip():
                                slide_texts.append(row_text)
                if slide_texts:
                    pages_text.append(f"## Slide {slide_num}\n\n" + "\n\n".join(slide_texts))
        elif ext in ['.md', '.markdown']:
            import re
            with open(file_path, 'r', encoding='utf-8') as f:
                content = f.read()
            sections = re.split(r'\n(?=#{1,2}\s)', content)
            pages_text = [s.strip() for s in sections if s.strip()]
            if not pages_text:
                pages_text = [content]
        elif ext in image_formats:
            from lib.encoding_check import extract_image_with_ocr
            pages_text = extract_image_with_ocr(file_path, ocr_provider="auto")
            if not pages_text or not pages_text[0]:
                raise ValueError(f"No text extracted from image: {file_path}")
        else:
            supported = ['.pdf', '.docx', '.doc', '.pptx', '.ppt', '.md', '.markdown'] + image_formats
            raise ValueError(f"Unsupported format: {ext}. Supported: {supported}")

        if not pages_text:
            raise ValueError(f"No text extracted from document: {file_path}")

        # Chunk the pages with smart boundaries
        chunks = chunk_pages(pages_text, max_chars=chunk_size, min_chars=500, overlap=200)

        # Add chunk_index to match expected format
        for i, chunk in enumerate(chunks):
            chunk["chunk_index"] = i

        print(f"✅ Phase 1 complete: {len(chunks)} chunks from {len(pages_text)} pages\n")

        # ===== Phase 2: Image extraction + Vision filtering (PDF only) =====
        images_by_page = {}
        image_index = {}
        images_before_vision = 0

        if ext == '.pdf':
            print("⏳ Phase 2: Image Extraction (PyMuPDF)...")
            images_by_page = extract_images_from_pdf(file_path)
            images_before_vision = sum(len(imgs) for imgs in images_by_page.values()) if images_by_page else 0

            if images_by_page:
                print("⏳ Phase 2b: Vision LLM Classification...")
                images_by_page = filter_and_describe_images(images_by_page)
                images_after_vision = sum(len(imgs) for imgs in images_by_page.values())

                if images_by_page:
                    image_index = upload_images_to_r2(images_by_page, doc_id)
                    print(f"✅ Phase 2 complete: {images_after_vision}/{images_before_vision} educational images uploaded\n")
                else:
                    print(f"✅ Phase 2 complete: 0/{images_before_vision} images passed vision filter\n")
            else:
                print("✅ Phase 2 complete: No images found\n")
        else:
            print("⏳ Phase 2: Skipped (image extraction is PDF-only)\n")

        # ===== Phase 3: Hierarchy detection + topic-level ContentBlock formation =====
        # Sophisticated path: instead of just stamping section labels on the raw
        # 4000-char chunks (which lets a single chunk straddle two sections and
        # inherit just one label), we use the LLM hierarchy to MERGE chunks
        # within the same section into one topic-pure ContentBlock. This is what
        # the original ingest_document() path always did via
        # create_topic_content_blocks(); the "fast" pipeline had silently
        # dropped this step and was producing topically-mixed chunks.
        print("⏳ Phase 3: Hierarchy Creation (LLM) + topic-level block formation...")
        hierarchy = create_hierarchy_with_llm(chunks)
        temp_blocks, _block_metrics = create_topic_content_blocks(chunks, hierarchy)
        print(f"✅ Phase 3 complete: {len(chunks)} raw chunks → {len(temp_blocks)} topic-level blocks\n")

        # ===== Phase 3b: Filter empty blocks =====
        pre_filter = len(temp_blocks)
        temp_blocks = [b for b in temp_blocks if b.text_content and b.text_content.strip()]
        skipped_empty = pre_filter - len(temp_blocks)
        if skipped_empty:
            print(f"   ⚠️  Filtered {skipped_empty} empty blocks")

        # ===== Phase 3c: Content enrichment (fast regex, no LLM) =====
        from lib.content_detector import detect_content_type, extract_definitions, extract_procedure_steps
        from lib.math_to_speech import extract_equations

        for block in temp_blocks:
            block.content_type = detect_content_type(block.text_content).value
            if block.content_type == "definition" or "definition" in block.text_content.lower():
                block.definitions = extract_definitions(block.text_content)
            if block.content_type == "procedure":
                block.procedure_steps = extract_procedure_steps(block.text_content)
            block.equations = extract_equations(block.text_content)
            block.code_blocks = self._extract_code_blocks(block.text_content)

        # ===== Phase 4: Match images to chunks =====
        failed_descriptions = 0
        if images_by_page and image_index:
            print("⏳ Phase 4: Image-Chunk Matching...")
            # Images already have descriptions from vision filtering
            temp_blocks, failed_descriptions = match_images_to_chunks(
                temp_blocks,
                images_by_page,
                image_index,
                vision_llm=None  # Descriptions already in images_by_page from filter_and_describe_images
            )
            print("✅ Phase 4 complete\n")
        else:
            print("⏳ Phase 4: Skipped (no images)\n")

        # ===== Phase 5a: Contextual prefix generation (parallel) =====
        # Anthropic Contextual Retrieval — adds 2-3 sentence situating context
        # per chunk before embedding. Gated by RAG_INGEST_CONTEXT_PREFIX env.
        if os.getenv("RAG_INGEST_CONTEXT_PREFIX", "1") == "1":
            print("⏳ Phase 5a: Contextual prefix generation...")
            self._generate_context_prefixes_parallel(temp_blocks, doc_title=title or "")
            populated = sum(1 for b in temp_blocks if b.context_prefix)
            print(f"✅ Phase 5a complete ({populated}/{len(temp_blocks)} prefixes generated)\n")
        else:
            print("⏳ Phase 5a: Skipped (RAG_INGEST_CONTEXT_PREFIX=0)\n")

        # ===== Phase 5: Embeddings + Concepts (+ optional Questions) =====
        # Always: build combined_context, embed, extract concepts.
        # Questions are gated by the user-facing `generate_questions` flag,
        # but concepts are extracted regardless because they power retrieval
        # (TEACHES edges + concept-aware multi-hop in chat).
        print(f"⏳ Phase 5: Embeddings + Concepts{' + Questions' if generate_questions else ''} (parallel)...")
        for block in temp_blocks:
            block.combined_context = build_combined_context_with_figures(block)

        temp_blocks = self.enrich_content_blocks(
            temp_blocks,
            parallel_questions=True,
            extract_concepts=True,
            generate_questions=generate_questions,
        )
        print("✅ Phase 5 complete\n")

        # ===== Phase 6: Persist to Neo4j =====
        print("⏳ Phase 6: Neo4j Persistence...")
        doc_meta = {
            "user_id": user_id,
            "doc_id": doc_id,
            "title": title,
            "source": Path(file_path).name
        }
        self.persist_to_neo4j(doc_id, doc_meta, temp_blocks)
        print("✅ Phase 6 complete\n")

        # ===== Summary =====
        total_elapsed = time.time() - total_start
        total_questions = sum(len(b.questions) for b in temp_blocks)
        total_images = sum(len(b.image_urls) for b in temp_blocks)

        chapters = set(b.chapter_title for b in temp_blocks if b.chapter_title)
        sections = set(b.section_title for b in temp_blocks if b.section_title)

        summary = {
            "doc_id": doc_id,
            "title": title,
            "content_blocks": len(temp_blocks),
            "chapters": len(chapters),
            "sections": len(sections),
            "questions": total_questions,
            "images_extracted": sum(len(imgs) for imgs in images_by_page.values()) if images_by_page else 0,
            "images_uploaded": len(image_index),
            "images_matched": total_images,
            "page_count": len(pages_text),
            "skipped_empty_blocks": skipped_empty,
            "orphan_chunks": 0,
            "image_description_failures": failed_descriptions,
            "elapsed_seconds": round(total_elapsed, 2),
            "pipeline": "fast"
        }

        print(f"{'='*60}")
        print("✅ FAST Ingestion Complete!")
        print(f"   📦 Blocks: {summary['content_blocks']}")
        print(f"   📖 Chapters: {summary['chapters']}, Sections: {summary['sections']}")
        print(f"   ❓ Questions: {summary['questions']}")
        print(f"   🖼️  Images: {summary['images_extracted']} extracted, {summary['images_matched']} matched")
        if failed_descriptions:
            print(f"   ⚠️  Quality: {failed_descriptions} image desc failures")
        print(f"   ⏱️  Time: {total_elapsed:.2f}s ({total_elapsed/60:.1f} min)")
        print(f"{'='*60}\n")

        return summary


if __name__ == "__main__":
    import sys
    import uuid

    # Default test file or command line arg
    test_file = sys.argv[1] if len(sys.argv) > 1 else "chapter1.pdf"

    config = {
        "vision_llm": "gpt-4o-mini",
        "text_llm": "gpt-4.1"
    }

    pipeline = IngestionPipeline(config)

    # Generate unique doc_id
    doc_id = f"doc_{uuid.uuid4().hex[:8]}"

    # The production path (the legacy Unstructured pipeline was archived
    # 2026-10-22; see archive/ingestion_workflow_legacy.py).
    result = pipeline.ingest_document_fast(
        file_path=test_file,
        doc_id=doc_id,
        user_id="test_user",
        generate_questions=True
    )

    print(f"\n📊 Result: {json.dumps(result, indent=2)}")
