"""Legacy code removed from ingestion_workflow.py on 2026-10-22.

Kept verbatim for reference only. Not importable as-is: the methods were
part of `IngestionPipeline` and depend on its helpers. The live pipeline
is `IngestionPipeline.ingest_document_fast` (Mistral OCR first, PyMuPDF
fallback). Only archived experiments (gemini_ingestion.py,
llama_ingestion.py, test_full_ingestion.py) called these.
"""

# ---- function detect_pdf_type (was ingestion_workflow.py:262-279) ----
def detect_pdf_type(file_path: str, threshold: int = 200) -> str:
    """
    Detect if PDF is native (has text layer) or scanned/image-based.
    
    Returns:
        "native" - Has extractable text (use unstructured directly)
        "scanned" - No text layer, needs OCR
    """
    import fitz
    
    doc = fitz.open(file_path)
    total_chars = sum(len(page.get_text()) for page in doc)
    avg_chars_per_page = total_chars / len(doc) if len(doc) > 0 else 0
    doc.close()
    
    pdf_type = "native" if avg_chars_per_page > threshold else "scanned"
    print(f"📋 PDF type: {pdf_type} ({avg_chars_per_page:.0f} chars/page avg)")
    return pdf_type


# ---- function extract_text_with_pymupdf (was ingestion_workflow.py:506-570) ----
def extract_text_with_pymupdf(
    file_path: str,
    chunk_size: int = CHUNK_MAX_CHARS,
    chunk_overlap: int = CHUNK_OVERLAP
) -> List[Dict[str, Any]]:
    """
    Extract text from PDF using PyMuPDF (fast, no Unstructured dependency).
    Creates chunks based on pages with optional size limits.

    Args:
        file_path: Path to PDF file
        chunk_size: Target characters per chunk (default: CHUNK_MAX_CHARS)
        chunk_overlap: Overlap between chunks for context continuity (default: CHUNK_OVERLAP)

    Returns:
        List of chunk dicts with text, page_start, page_end
    """
    import fitz

    print(f"📄 Extracting text with PyMuPDF (fast mode)...")
    start_time = time.time()

    doc = fitz.open(file_path)
    page_count = len(doc)
    chunks = []
    current_chunk = ""
    current_page_start = 1
    total_chars = 0

    for page_num, page in enumerate(doc):
        page_text = page.get_text("text")
        total_chars += len(page_text)

        # Add page marker for reference
        page_text_with_marker = f"\n[PAGE {page_num + 1}]\n{page_text}"

        # Check if adding this page exceeds chunk size
        if len(current_chunk) + len(page_text_with_marker) > chunk_size and current_chunk:
            # Save current chunk
            chunks.append({
                "text": current_chunk.strip(),
                "page_start": current_page_start,
                "page_end": page_num,  # Previous page
                "chunk_index": len(chunks)
            })
            # Start new chunk with overlap
            overlap_text = current_chunk[-chunk_overlap:] if len(current_chunk) > chunk_overlap else ""
            current_chunk = overlap_text + page_text_with_marker
            current_page_start = page_num + 1
        else:
            current_chunk += page_text_with_marker

    # Don't forget the last chunk
    if current_chunk.strip():
        chunks.append({
            "text": current_chunk.strip(),
            "page_start": current_page_start,
            "page_end": page_count,
            "chunk_index": len(chunks)
        })

    doc.close()
    elapsed = time.time() - start_time
    print(f"   ✅ Extracted {total_chars:,} chars from {page_count} pages into {len(chunks)} chunks in {elapsed:.2f}s")
    return chunks


# ---- function extract_text_by_page (was ingestion_workflow.py:573-603) ----
def extract_text_by_page(file_path: str) -> List[Dict[str, Any]]:
    """
    Extract text from PDF, one chunk per page (simplest approach).
    Best for documents where pages are natural boundaries.

    Returns:
        List of chunk dicts, one per page
    """
    import fitz

    print(f"📄 Extracting text by page with PyMuPDF...")
    start_time = time.time()

    doc = fitz.open(file_path)
    chunks = []

    for page_num, page in enumerate(doc):
        page_text = page.get_text("text").strip()

        if page_text:  # Skip empty pages
            chunks.append({
                "text": page_text,
                "page_start": page_num + 1,
                "page_end": page_num + 1,
                "chunk_index": len(chunks)
            })

    doc.close()
    elapsed = time.time() - start_time
    print(f"   ✅ Extracted {len(chunks)} page chunks in {elapsed:.2f}s")
    return chunks


# ---- method _extract_pdf_legacy (was ingestion_workflow.py:1802-1951) ----
    def _extract_pdf_legacy(self, pdf_path: str) -> List[ContentBlock]:
        """
        Legacy PDF extraction using Unstructured hi_res strategy.
        Kept as fallback if fast extraction produces poor results.

        NOTE: Requires Unstructured + Tesseract to be installed.
        """
        # Import Unstructured locally (optional dependency)
        try:
            from unstructured.partition.pdf import partition_pdf
        except ImportError:
            raise ImportError(
                "Unstructured is required for legacy PDF extraction. "
                "Install with: pip install unstructured[pdf]"
            )

        print("⏳ Starting PDF extraction (legacy hi_res mode)...")
        start_time = time.time()

        # Router: Check if native or scanned PDF
        pdf_type = detect_pdf_type(pdf_path)

        if pdf_type == "scanned":
            # Scanned PDF: OCR first, then partition text
            return self._extract_scanned_pdf(pdf_path, start_time)

        # Native PDF: Use unstructured directly
        chunks = partition_pdf(
            filename=pdf_path,
            infer_table_structure=True,
            strategy="hi_res",
            extract_image_block_types=["Image"],
            extract_image_block_to_payload=True,
            chunking_strategy="by_title",
            max_characters=CHUNK_MAX_CHARS,
            combine_text_under_n_chars=CHUNK_COMBINE_UNDER,
            new_after_n_chars=CHUNK_NEW_AFTER,
            overlap=CHUNK_OVERLAP,
        )


        parse_time = time.time() - start_time
        print(f"   ✅ PDF parsed in {parse_time:.2f}s")

        # Collect all images with their block indices for batch processing
        all_images: List[Tuple[int, str]] = []  # (block_idx, base64)

        content_blocks = []
        for idx, chunk in enumerate(chunks):
            block = ContentBlock()
            block.chunk_index = idx

            # All chunks get text content
            block.text_content = str(chunk)

            # Extract page number (primary) and optional bbox (nice-to-have)
            if hasattr(chunk, "metadata"):
                block.page_number = chunk.metadata.page_number if chunk.metadata.page_number else 1

                # Optional bbox for scroll-to position
                if hasattr(chunk.metadata, "coordinates") and chunk.metadata.coordinates:
                    coords = chunk.metadata.coordinates
                    if coords.points:
                        points = list(coords.points)
                        xs = [p[0] for p in points]
                        ys = [p[1] for p in points]
                        block.bbox = [min(xs), min(ys), max(xs), max(ys)]

            # Handle different chunk types - collect images but don't caption yet
            if "CompositeElement" in str(type(chunk)):
                # Extract image base64 data (don't caption yet)
                images = self._extract_image_base64_from_chunk(chunk)
                for img_b64 in images:
                    all_images.append((idx, img_b64))
                # CompositeElements might also contain tables
                block.related_tables.extend(self._extract_tables_from_chunk(chunk))

            elif "Table" in str(type(chunk)):
                block.related_tables = [chunk]

            content_blocks.append(block)

        # Batch caption all images in parallel (returns tuples of caption, image_type)
        if all_images:
            print(f"🖼️  Captioning {len(all_images)} images in parallel...")
            caption_start = time.time()
            caption_results = self._batch_caption_images([img for _, img in all_images])

            # Assign captions and image types back to their blocks. Drop
            # non-educational images (logos, watermarks, page furniture) so
            # they never become candidates for question generation.
            kept = 0
            dropped = 0
            for (block_idx, _), result in zip(all_images, caption_results):
                if len(result) == 3:
                    caption, image_type, is_educational = result
                else:
                    # Defensive: a stale 2-tuple slipped through
                    caption, image_type = result
                    is_educational = True
                if not is_educational:
                    dropped += 1
                    continue
                content_blocks[block_idx].image_captions.append(caption)
                content_blocks[block_idx].image_types.append(image_type)
                kept += 1
            if dropped:
                print(f"   🧹 Dropped {dropped}/{len(all_images)} non-educational images (kept {kept})")

            print(f"   ✅ Captions done in {time.time() - caption_start:.2f}s")

        # Content detection and extraction for each block
        from lib.content_detector import (
            detect_content_type,
            extract_definitions,
            extract_procedure_steps,
        )
        from lib.math_to_speech import extract_equations

        for block in content_blocks:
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

            # Extract structured tables
            for table in block.related_tables:
                table_data = self._extract_table_structured(table)
                if table_data:
                    block.tables.append(table_data)

        # Build combined context for all blocks
        for block in content_blocks:
            block.combined_context = self._combine_context(block)

        elapsed = time.time() - start_time
        print(f"✅ PDF extraction completed in {elapsed:.2f}s ({len(content_blocks)} blocks)")
        return content_blocks


# ---- method extract_pdf (was ingestion_workflow.py:2633-2635) ----
    def extract_pdf(self, pdf_path: str) -> List[ContentBlock]:
        """Backward compatible: Extract PDF (use extract_document for all formats)"""
        return self._extract_pdf(pdf_path)


# ---- method _extract_image_base64_from_chunk (was ingestion_workflow.py:3450-3464) ----
    def _extract_image_base64_from_chunk(self, chunk) -> List[str]:
        """Extract base64 image data from chunk without captioning"""
        images = []
        if hasattr(chunk, 'metadata') and hasattr(chunk.metadata, 'orig_elements'):
            for el in chunk.metadata.orig_elements:
                if "Image" in str(type(el)):
                    if hasattr(el.metadata, 'image_base64') and el.metadata.image_base64:
                        try:
                            import base64
                            base64.b64decode(el.metadata.image_base64)  # Validate
                            images.append(el.metadata.image_base64)
                        except Exception as e:
                            print(f"Invalid image base64: {e}")
                            continue
        return images


# ---- method _extract_tables_from_chunk (was ingestion_workflow.py:3556-3563) ----
    def _extract_tables_from_chunk(self, chunk) -> List:
        """Extract table objects from a CompositeElement chunk"""
        tables = []
        if hasattr(chunk, 'metadata') and hasattr(chunk.metadata, 'orig_elements'):
            for el in chunk.metadata.orig_elements:
                if "Table" in str(type(el)):
                    tables.append(el)
        return tables


# ---- method ingest_document (was ingestion_workflow.py:3982-4160) ----
    def ingest_document(
        self,
        file_path: str,
        doc_id: str,
        user_id: str,
        title: str = None,
        extract_images: bool = True,
        create_hierarchy: bool = True,
        generate_questions: bool = True
    ) -> dict:
        """
        Full enhanced ingestion pipeline.

        Phases:
        1. Extract text content (Unstructured for native, OCR for scanned)
        2. Extract images with PyMuPDF (for PDFs)
        3. Upload images to R2
        4. Create hierarchy with LLM
        5. Match images to content chunks
        6. Generate embeddings and questions
        7. Link images to questions
        8. Persist to Neo4j

        Args:
            file_path: Path to document file
            doc_id: Unique document identifier
            user_id: User who uploaded the document
            title: Optional document title
            extract_images: Whether to extract and upload images
            create_hierarchy: Whether to create chapter/section hierarchy
            generate_questions: Whether to generate questions

        Returns:
            Summary dict with counts and timing
        """
        import os
        from pathlib import Path

        total_start = time.time()
        print(f"\n{'='*60}")
        print(f"🚀 Enhanced Ingestion Pipeline")
        print(f"📄 Document: {Path(file_path).name}")
        print(f"🆔 Doc ID: {doc_id}")
        print(f"{'='*60}\n")

        # Default title from filename
        if not title:
            title = Path(file_path).stem

        # ===== Phase 1: Extract text content =====
        print("⏳ Phase 1: Text Extraction...")
        content_blocks = self.extract_document(file_path)
        print(f"✅ Phase 1 complete: {len(content_blocks)} content blocks\n")

        # ===== Phase 2: Extract images (PDFs only) =====
        images_by_page = {}
        image_index = {}
        ext = os.path.splitext(file_path)[1].lower()

        if extract_images and ext == '.pdf':
            print("⏳ Phase 2: Image Extraction...")
            images_by_page = extract_images_from_pdf(file_path)

            if images_by_page:
                # Filter out non-educational images using vision LLM
                total_before = sum(len(imgs) for imgs in images_by_page.values())
                images_by_page = filter_and_describe_images(
                    images_by_page,
                    vision_model="gemini",
                    max_concurrent=5
                )
                total_after = sum(len(imgs) for imgs in images_by_page.values())
                print(f"   🎯 Vision filter: {total_after} educational, {total_before - total_after} decorative removed")

                # Upload filtered images to R2
                if images_by_page:
                    image_index = upload_images_to_r2(images_by_page, doc_id)
                    print(f"✅ Phase 2 complete: {len(image_index)} images uploaded\n")
                else:
                    print("✅ Phase 2 complete: All images filtered as decorative\n")
            else:
                print("✅ Phase 2 complete: No images found\n")
        else:
            print("⏳ Phase 2: Skipped (not a PDF or images disabled)\n")

        # ===== Phase 3: Create hierarchy =====
        if create_hierarchy and len(content_blocks) > 1:
            print("⏳ Phase 3: Hierarchy Creation...")
            hierarchy = create_hierarchy_with_llm(content_blocks)
            content_blocks = apply_hierarchy_to_chunks(content_blocks, hierarchy)
            print(f"✅ Phase 3 complete: Hierarchy applied\n")
        else:
            print("⏳ Phase 3: Skipped (single block or disabled)\n")

        # ===== Phase 4: Match images to chunks =====
        failed_descriptions = 0
        if images_by_page and image_index:
            print("⏳ Phase 4: Image-Chunk Matching...")
            content_blocks, failed_descriptions = match_images_to_chunks(
                content_blocks,
                images_by_page,
                image_index,
                vision_llm=self.vision_llm  # For descriptions
            )
            print(f"✅ Phase 4 complete\n")
        else:
            print("⏳ Phase 4: Skipped (no images)\n")

        # ===== Phase 5: Enrich (embeddings + questions) =====
        if generate_questions:
            print("⏳ Phase 5: Enrichment (embeddings + questions)...")
            content_blocks = self.enrich_content_blocks(content_blocks)
            print(f"✅ Phase 5 complete\n")
        else:
            # Still generate embeddings even if no questions
            print("⏳ Phase 5: Generating embeddings only...")
            for block in content_blocks:
                block.combined_context = self._combine_context(block)
                if block.combined_context:
                    block.embeddings = embed_text(block.combined_context)
            print(f"✅ Phase 5 complete\n")

        # ===== Phase 6: Persist to Neo4j =====
        print("⏳ Phase 6: Neo4j Persistence...")
        doc_meta = {
            "user_id": user_id,
            "doc_id": doc_id,
            "title": title,
            "source": Path(file_path).name
        }
        self.persist_to_neo4j(doc_id, doc_meta, content_blocks)
        print(f"✅ Phase 6 complete\n")

        # ===== Summary =====
        total_elapsed = time.time() - total_start
        total_questions = sum(len(b.questions) for b in content_blocks)
        total_images = sum(len(b.image_urls) for b in content_blocks)

        # Count chapters and sections
        chapters = set(b.chapter_title for b in content_blocks if b.chapter_title)
        sections = set(b.section_title for b in content_blocks if b.section_title)

        # Calculate page count from content blocks
        page_count = max((b.page_number for b in content_blocks if b.page_number), default=1)

        # Collect pipeline quality metrics
        block_metrics = getattr(self, '_block_metrics', {})
        skipped_empty = block_metrics.get("skipped_empty_blocks", 0)
        orphan_chunks = block_metrics.get("orphan_chunks", 0)

        summary = {
            "doc_id": doc_id,
            "title": title,
            "content_blocks": len(content_blocks),
            "page_count": page_count,
            "chapters": len(chapters),
            "sections": len(sections),
            "questions": total_questions,
            "images_extracted": sum(len(imgs) for imgs in images_by_page.values()) if images_by_page else 0,
            "images_uploaded": len(image_index),
            "images_matched": total_images,
            "skipped_empty_blocks": skipped_empty,
            "orphan_chunks": orphan_chunks,
            "image_description_failures": failed_descriptions,
            "elapsed_seconds": round(total_elapsed, 2)
        }

        print(f"{'='*60}")
        print(f"✅ Ingestion Complete!")
        print(f"   📦 Blocks: {summary['content_blocks']}")
        print(f"   📖 Chapters: {summary['chapters']}, Sections: {summary['sections']}")
        print(f"   ❓ Questions: {summary['questions']}")
        print(f"   🖼️  Images: {summary['images_extracted']} extracted, {summary['images_matched']} matched")
        if skipped_empty or orphan_chunks or failed_descriptions:
            print(f"   ⚠️  Quality: {skipped_empty} empty blocks skipped, {orphan_chunks} orphan chunks, {failed_descriptions} image desc failures")
        print(f"   ⏱️  Time: {total_elapsed:.2f}s ({total_elapsed/60:.1f} min)")
        print(f"{'='*60}\n")

        return summary

