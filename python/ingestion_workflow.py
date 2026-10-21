# NOTE: Unstructured is OPTIONAL - only used in legacy fallback methods
# Main pipeline uses lightweight libraries: PyMuPDF, python-docx, python-pptx
# Unstructured imports are done locally in _extract_pdf_legacy and _extract_auto

from langchain.chat_models import init_chat_model
from dotenv import load_dotenv
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from pydantic import BaseModel, Field
from typing import List, Literal, Optional, Tuple, Dict, Any
from enum import Enum
from openai import OpenAI
from neo4j import GraphDatabase
import os
import json
import time
import asyncio
from concurrent.futures import ThreadPoolExecutor
load_dotenv()

# OpenAI client for embeddings
openai_client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

# Embedding models
EMBED_MODEL_SMALL = "text-embedding-3-small"  # 1536 dims
EMBED_MODEL_LARGE = "text-embedding-3-large"  # 3072 dims (optional)

# Chunking parameters (optimized for educational content)
# Smaller chunks = better embedding precision, better RAG retrieval
CHUNK_MAX_CHARS = 4000           # Was 8000 - reduced for better precision
CHUNK_COMBINE_UNDER = 1500       # Was 3000 - don't over-combine small sections
CHUNK_NEW_AFTER = 3500           # Was 6000 - break earlier for better boundaries
CHUNK_OVERLAP = 500              # Was 200 - better context preservation at boundaries

# Neo4j credentials
NEO4J_URI = os.getenv("NEO4J_URI")
NEO4J_USER = os.getenv("NEO4J_USER")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD")

# Groq API for fast inference (5x faster than Cerebras)
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"

# Legacy API keys (fallback only)
DEEPINFRA_API_KEY = os.getenv("DEEPINFRA_API_KEY")
DEEPINFRA_URL = "https://api.deepinfra.com/v1/openai/chat/completions"
CEREBRAS_API_KEY = os.getenv("CEREBRAS_API_KEY")
CEREBRAS_URL = "https://api.cerebras.ai/v1/chat/completions"

# Google API for Gemini (vision: OCR, image classification, image captioning).
# Accept either GOOGLE_API_KEY or GEMINI_API_KEY env var name — different .env
# entries have used both.
GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")

# Vision model used for OCR + image classification + image captioning. The
# raw httpx ?key=... auth path stopped working on :generateContent in 2026
# ("Method doesn't allow unregistered callers"), so calls go through the
# official google-genai SDK (the `google-genai` dependency; the older
# `google.generativeai` package is not installed).
GEMINI_VISION_MODEL = os.getenv("GEMINI_VISION_MODEL", "gemini-2.5-flash")

_GEMINI_CLIENT = None


class _GeminiModel:
    """Keeps the old `model.generate_content([prompt, image])` call shape
    used below, backed by a shared google-genai client."""

    def __init__(self, client, model_name: str):
        self._client = client
        self._model_name = model_name

    def generate_content(self, contents):
        return self._client.models.generate_content(model=self._model_name, contents=contents)


def _get_gemini_model(model_name: str = None):
    """Return a Gemini model wrapper with `generate_content(contents)`.
    Raises ValueError if GOOGLE_API_KEY is missing."""
    global _GEMINI_CLIENT
    if not GOOGLE_API_KEY:
        raise ValueError("GOOGLE_API_KEY not set")
    if _GEMINI_CLIENT is None:
        from google import genai
        _GEMINI_CLIENT = genai.Client(api_key=GOOGLE_API_KEY)
    return _GeminiModel(_GEMINI_CLIENT, model_name or GEMINI_VISION_MODEL)


# ============================================================
# Mistral OCR — vision-first PDF parsing
# ============================================================
# Replaces (PyMuPDF text + LLM hierarchy + image classify + image caption).
# Mistral OCR returns per-page markdown with proper heading levels detected
# from visual layout, plus images with bboxes + base64 + matching ![img-N.jpeg]
# refs in the markdown. We walk the markdown to group content under headings
# into ContentBlocks; images get attached to their containing section by
# the same walk. Replaces 4 buggy/slow steps with one API call.

MISTRAL_API_KEY = os.getenv("MISTRAL_API_KEY")
MISTRAL_OCR_MODEL = os.getenv("MISTRAL_OCR_MODEL", "mistral-ocr-latest")


def mistral_ocr_extract_pdf(pdf_path: str, include_image_base64: bool = True) -> dict:
    """Run Mistral OCR on a PDF. Returns the raw response dict with `pages`
    (each having `index`, `markdown`, `images` with bbox+base64, `dimensions`).

    Raises ValueError if MISTRAL_API_KEY isn't set; raises whatever Mistral's
    SDK raises on API failures (caller should catch and fall back).
    """
    if not MISTRAL_API_KEY:
        raise ValueError("MISTRAL_API_KEY not set — cannot use Mistral OCR")
    from mistralai import Mistral

    client = Mistral(api_key=MISTRAL_API_KEY)
    print(f"🧬 Mistral OCR: uploading {os.path.basename(pdf_path)}...")
    t_up = time.time()
    with open(pdf_path, "rb") as f:
        uploaded = client.files.upload(
            file={"file_name": os.path.basename(pdf_path), "content": f.read()},
            purpose="ocr",
        )
    signed = client.files.get_signed_url(file_id=uploaded.id, expiry=1)
    print(f"   ✅ uploaded ({int((time.time()-t_up)*1000)}ms)")

    print(f"🧬 Mistral OCR: extracting (model={MISTRAL_OCR_MODEL})...")
    t_ocr = time.time()
    resp = client.ocr.process(
        document={"type": "document_url", "document_url": signed.url},
        model=MISTRAL_OCR_MODEL,
        include_image_base64=include_image_base64,
    )
    print(f"   ✅ ocr complete ({int((time.time()-t_ocr)*1000)}ms, {len(resp.pages)} pages)")
    import json as _json
    return _json.loads(resp.model_dump_json())


def _classify_heading(heading_text: str) -> Dict[str, Any]:
    """Map a markdown heading's TEXT to its semantic role in the document.

    Mistral OCR emits all detected headings at `# ` (single hash) since it
    can't infer relative depth from visual layout alone. We need to derive
    the real hierarchy from the heading text itself.

    Returns:
      {"role": "chapter" | "section" | "subsection" | "subsubsection" |
                "callout" | "structural",
       "depth": int,
       "is_real_heading": bool}

    "callout" = Activity/Do-You-Know/Exercises/Questions/What-you-have-learnt
                These are sidebar boxes, NOT section structure. Fold into
                the parent section as bold-paragraph content.
    "structural" = unrecognized but treat as section (conservative fallback).
    """
    import re
    text = heading_text.strip()
    text_norm = text.lower()

    # Callout / sidebar boxes — never a real section heading
    callout_starts = (
        "activity ",  # "Activity 6.1", "Activity 6.2"
        "do you know",
        "exercises",
        "questions",
        "what you have learnt",
        "note:",
        "summary",
        "key terms",
        "review",
        "let us recall",
    )
    if any(text_norm.startswith(s) for s in callout_starts):
        return {"role": "callout", "depth": 0, "is_real_heading": False}

    # Explicit chapter markers — "Chapter 6", "CHAPTER 6", "Unit 3", "Module 2"
    if re.match(r"^(chapter|unit|module|part|lesson)\s+\w+", text_norm):
        return {"role": "chapter", "depth": 0, "is_real_heading": True}

    # Numbered headings: "6.1 Title", "6.1.1 Title", "6.1.1.1 Title"
    # Depth = number of dot-separated parts. depth 1 = section,
    # depth 2 = subsection, depth 3 = sub-subsection.
    m = re.match(r"^(\d+(?:\.\d+)*)\s+(.+)$", text)
    if m:
        depth = len(m.group(1).split("."))
        if depth == 1:
            # Top-level numbered like "6 Control and Coordination" — chapter
            return {"role": "chapter", "depth": 1, "is_real_heading": True}
        elif depth == 2:
            return {"role": "section", "depth": 2, "is_real_heading": True}
        elif depth == 3:
            return {"role": "subsection", "depth": 3, "is_real_heading": True}
        else:
            return {"role": "subsubsection", "depth": depth, "is_real_heading": True}

    # All-caps short title (likely a major section, e.g. "COORDINATION IN PLANTS")
    if text == text.upper() and len(text) < 60 and len(text.split()) <= 8:
        return {"role": "section", "depth": 2, "is_real_heading": True}

    # Default: treat as a section but flag it so caller can be conservative
    return {"role": "structural", "depth": 2, "is_real_heading": True}


def _split_markdown_by_headings(markdown: str) -> List[Dict[str, Any]]:
    """Walk a markdown string and return a list of segments, each tagged with
    the heading hierarchy it belongs to. A new segment starts at every `# /
    ## / ### / ####` heading line UNLESS the heading is a callout-box label
    (Activity, Do You Know, Exercises, etc.) in which case the heading is
    folded back into the buffer as a bold-paragraph line.

    Returns segments shaped like:
      {"heading_level": 1|2|3|0, "heading_text": "...",
       "role": "chapter|section|subsection|subsubsection|structural",
       "lines": ["..."], "image_refs": ["img-3.jpeg", ...]}
    """
    import re
    HEADING_RE = re.compile(r"^(#{1,4})\s+(.+?)\s*$")
    IMG_REF_RE = re.compile(r"!\[([^\]]+)\]\(([^)]+)\)")

    segments: List[Dict[str, Any]] = []
    current = {
        "heading_level": 0, "heading_text": None, "role": None,
        "lines": [], "image_refs": [],
    }

    def _emit_image_refs(line: str, sink: dict):
        for m in IMG_REF_RE.finditer(line):
            sink["image_refs"].append(m.group(2))

    for line in markdown.split("\n"):
        m = HEADING_RE.match(line.strip())
        if m:
            heading_text = m.group(2).strip()
            cls = _classify_heading(heading_text)
            if not cls["is_real_heading"]:
                # Callout / sidebar — keep its label as a bold paragraph in
                # the current segment, do NOT start a new section.
                current["lines"].append(f"**{heading_text}**")
                continue
            # Flush prior segment if it has any content
            if current["lines"] or current["image_refs"] or current["heading_text"]:
                segments.append(current)
            current = {
                "heading_level": cls["depth"],
                "heading_text": heading_text,
                "role": cls["role"],
                "lines": [],
                "image_refs": [],
            }
            continue
        _emit_image_refs(line, current)
        current["lines"].append(line)

    if current["lines"] or current["image_refs"] or current["heading_text"]:
        segments.append(current)
    return segments


# ============================================================
# Multi-Model OCR: Router & Extraction
# ============================================================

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


def ocr_with_gemini(file_path: str) -> str:
    """
    Use Gemini Flash for OCR — excellent for handwriting and printed scans.
    Falls back to olmOCR if Gemini fails.
    """
    from pdf2image import convert_from_path
    from io import BytesIO

    print(f"🖊️  Using Gemini ({GEMINI_VISION_MODEL}) for OCR...")

    if not GOOGLE_API_KEY:
        print("   ⚠️ No GOOGLE_API_KEY, falling back to olmOCR")
        return ocr_with_olmocr(file_path)

    try:
        model = _get_gemini_model()
        images = convert_from_path(file_path, dpi=150)
        all_text = []
        for page_num, img in enumerate(images, 1):
            try:
                resp = model.generate_content([
                    "Extract ALL text from this image. Preserve formatting, line breaks, and structure. Just output the text, nothing else.",
                    img,  # SDK accepts PIL Image directly
                ])
                text = (resp.text or "").strip()
                all_text.append(f"=== PAGE {page_num} ===\n{text}")
                print(f"   ✅ Page {page_num}: {len(text)} chars")
            except Exception as e:
                print(f"   ⚠️ Page {page_num} Gemini failed: {type(e).__name__}: {str(e)[:120]}")
                page_text = _ocr_single_page_olmocr(img)
                all_text.append(f"=== PAGE {page_num} ===\n{page_text}")
        return "\n\n".join(all_text)
    except Exception as e:
        print(f"   ⚠️ Gemini OCR setup failed: {type(e).__name__}: {e}, falling back to olmOCR")
        return ocr_with_olmocr(file_path)


def ocr_with_olmocr(file_path: str) -> str:
    """
    Use olmOCR via DeepInfra for OCR - good for printed scans.
    """
    import httpx
    from pdf2image import convert_from_path
    from io import BytesIO
    import base64
    
    print("📄 Using olmOCR for OCR (printed scan mode)...")
    
    if not DEEPINFRA_API_KEY:
        raise ValueError("DEEPINFRA_API_KEY not set")
    
    # Convert PDF to images
    images = convert_from_path(file_path, dpi=150)
    
    all_text = []
    for page_num, img in enumerate(images, 1):
        text = _ocr_single_page_olmocr(img)
        all_text.append(f"=== PAGE {page_num} ===\n{text}")
        print(f"   ✅ Page {page_num}: {len(text)} chars")
    
    return "\n\n".join(all_text)


def _ocr_single_page_olmocr(pil_image) -> str:
    """OCR a single PIL image using olmOCR via DeepInfra."""
    import httpx
    from io import BytesIO
    import base64
    
    # Convert to base64
    buffer = BytesIO()
    pil_image.save(buffer, format="PNG")
    b64 = base64.b64encode(buffer.getvalue()).decode("utf-8")
    
    response = httpx.post(
        DEEPINFRA_URL,
        headers={
            "Authorization": f"Bearer {DEEPINFRA_API_KEY}",
            "Content-Type": "application/json"
        },
        json={
            "model": "allenai/olmOCR-2-7B-1025",
            "messages": [{
                "role": "user",
                "content": [
                    {"type": "text", "text": "Extract all text from this image. Preserve structure and formatting."},
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}}
                ]
            }],
            "max_tokens": 4000,
            "temperature": 0
        },
        timeout=90.0
    )
    
    if response.status_code == 200:
        result = response.json()
        return result["choices"][0]["message"]["content"]
    else:
        print(f"      ⚠️ olmOCR error: {response.status_code}")
        return ""


def embed_text(text: str, model: str = EMBED_MODEL_SMALL) -> List[float]:
    """
    Generate embeddings for text using OpenAI.
    Truncates long text to stay within token limits.
    """
    # Rough guardrail: ~8000 chars ≈ 2000 tokens (safe for text-embedding-3)
    # text = text[:8000]
    try:
        response = openai_client.embeddings.create(
            model=model,
            input=text
        )
        return response.data[0].embedding
    except Exception as e:
        print(f"❌ Failed to generate embedding: {e}")
        return []

_NEO4J_DRIVER = None  # Module-level singleton — Neo4j drivers are
# thread-safe and manage their own connection pool. Recreating on every call
# costs ~500-1000ms (TLS + health check) per retrieval, multiplied across
# every chat turn. Initialize once per process.


def get_neo4j_driver():
    """Get Neo4j database driver (cached singleton)."""
    global _NEO4J_DRIVER
    if _NEO4J_DRIVER is not None:
        return _NEO4J_DRIVER
    if not all([NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD]):
        raise ValueError("Missing Neo4j credentials in .env: NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD")
    try:
        driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))
        # One-time connection sanity check on the very first call.
        with driver.session() as session:
            session.run("RETURN 1")
        print("✅ Connected to Neo4j (singleton)")
        _NEO4J_DRIVER = driver
        return driver
    except Exception as e:
        print(f"❌ Cannot connect to Neo4j: {e}")
        raise e


"""
1.get the query
2. use unstructured.partition.pdf to extract content from the PDF
3. split text, images and tables
4. for each chunk create questions (must create a class to use structured output) and put all questions in a list
5. for each list item, create cyphers in neo4j graphdb 
6. for the actual chunk create a summary and have embeddings put that in the db as well
connections should be like user-> document-> topics -> chunks(embeddings) -> questions

"""

# ============================================================
# R2 Storage Configuration
# ============================================================

R2_ENDPOINT = os.getenv("R2_ENDPOINT")
R2_ACCESS_KEY_ID = os.getenv("R2_ACCESS_KEY_ID")
R2_SECRET_ACCESS_KEY = os.getenv("R2_SECRET_ACCESS_KEY")
R2_BUCKET = os.getenv("R2_BUCKET")
R2_PUBLIC_URL = os.getenv("R2_PUBLIC_URL", "https://r2.voxam.dev")


def get_r2_client():
    """Get boto3 S3 client configured for Cloudflare R2."""
    import boto3
    from botocore.client import Config

    if not all([R2_ENDPOINT, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, R2_BUCKET]):
        print("⚠️  R2 credentials not fully configured")
        return None

    return boto3.client(
        's3',
        endpoint_url=R2_ENDPOINT,
        aws_access_key_id=R2_ACCESS_KEY_ID,
        aws_secret_access_key=R2_SECRET_ACCESS_KEY,
        config=Config(signature_version='s3v4'),
        region_name='auto'
    )


def upload_to_r2(image_bytes: bytes, file_key: str, content_type: str = "image/png") -> Optional[str]:
    """
    Upload image to R2 and return public URL.

    Args:
        image_bytes: Raw image data
        file_key: R2 key (e.g., "documents/{doc_id}/images/img_001.png")
        content_type: MIME type of the image

    Returns:
        Public URL or None if upload failed
    """
    r2_client = get_r2_client()

    if not r2_client:
        print(f"   📤 [MOCK] Would upload {len(image_bytes)} bytes to R2: {file_key}")
        return f"{R2_PUBLIC_URL}/{file_key}"

    try:
        r2_client.put_object(
            Bucket=R2_BUCKET,
            Key=file_key,
            Body=image_bytes,
            ContentType=content_type
        )
        url = f"{R2_PUBLIC_URL}/{file_key}"
        print(f"   📤 Uploaded to R2: {file_key}")
        return url
    except Exception as e:
        print(f"   ❌ R2 upload failed: {e}")
        return None


# ============================================================
# PyMuPDF Text Extraction (Fast, No Unstructured)
# ============================================================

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


# ============================================================
# PyMuPDF Image Extraction
# ============================================================

def extract_images_from_pdf(
    file_path: str,
    min_width: int = 120,
    min_height: int = 120,
    min_bytes: int = 5000,
    max_aspect_ratio: float = 5.0,
    skip_header_footer_pct: float = 0.05
) -> Dict[int, List[dict]]:
    """
    Extract images from PDF using PyMuPDF with light filtering.
    Let vision LLM do the heavy lifting for educational vs decorative classification.

    Args:
        file_path: Path to PDF file
        min_width: Minimum image width in pixels (120 - only filter tiny icons)
        min_height: Minimum image height in pixels (120 - only filter tiny icons)
        min_bytes: Minimum file size in bytes (5KB - filter only very tiny images)
        max_aspect_ratio: Max width/height ratio (5:1 - filter extreme banners)
        skip_header_footer_pct: Skip images in top/bottom X% of page (0.05 = 5%)

    Returns:
        Dict mapping page_number (1-indexed) -> list of image dicts
    """
    import fitz
    from PIL import Image
    from io import BytesIO

    print(f"🖼️  Extracting images from PDF with PyMuPDF...")

    doc = fitz.open(file_path)
    images_by_page: Dict[int, List[dict]] = {}
    total_images = 0
    filtered_count = 0
    filter_reasons = {"size": 0, "dimensions": 0, "aspect": 0, "position": 0}

    for page_num, page in enumerate(doc):
        page_images = []
        image_list = page.get_images(full=True)
        page_height = page.rect.height

        for img_idx, img in enumerate(image_list):
            try:
                xref = img[0]
                base_image = doc.extract_image(xref)
                image_bytes = base_image["image"]
                image_ext = base_image["ext"]

                # Filter 1: Minimum file size (skip tiny images)
                if len(image_bytes) < min_bytes:
                    filtered_count += 1
                    filter_reasons["size"] += 1
                    continue

                # Filter 2: Check actual dimensions
                width, height = None, None
                try:
                    pil_img = Image.open(BytesIO(image_bytes))
                    width, height = pil_img.size

                    # Skip small images (icons, bullets, small logos)
                    if width < min_width or height < min_height:
                        filtered_count += 1
                        filter_reasons["dimensions"] += 1
                        continue

                    # Skip very wide/narrow images (headers, banners, dividers)
                    aspect_ratio = max(width / height, height / width)
                    if aspect_ratio > max_aspect_ratio:
                        filtered_count += 1
                        filter_reasons["aspect"] += 1
                        continue

                except Exception:
                    # If we can't read dimensions, apply stricter size filter
                    if len(image_bytes) < 30000:
                        filtered_count += 1
                        filter_reasons["size"] += 1
                        continue

                # Get image position on page
                img_rects = page.get_image_rects(xref)
                bbox = img_rects[0] if img_rects else None
                y_pos = bbox.y0 if bbox else 0

                # Filter 3: Skip images in header/footer regions
                if bbox and page_height > 0:
                    y_center = (bbox.y0 + bbox.y1) / 2
                    relative_pos = y_center / page_height
                    # Skip if in top X% or bottom X% of page
                    if relative_pos < skip_header_footer_pct or relative_pos > (1 - skip_header_footer_pct):
                        filtered_count += 1
                        filter_reasons["position"] += 1
                        continue

                page_images.append({
                    "image_bytes": image_bytes,
                    "ext": image_ext,
                    "bbox": [bbox.x0, bbox.y0, bbox.x1, bbox.y1] if bbox else None,
                    "y_pos": y_pos,
                    "page": page_num + 1,
                    "width": width,
                    "height": height
                })
                total_images += 1

            except Exception as e:
                print(f"   ⚠️ Error extracting image {img_idx} from page {page_num + 1}: {e}")
                continue

        # Sort by y-position (reading order)
        if page_images:
            page_images.sort(key=lambda x: x["y_pos"])
            for idx, img in enumerate(page_images):
                img["index"] = idx
            images_by_page[page_num + 1] = page_images

    doc.close()
    print(f"   ✅ Extracted {total_images} images, filtered {filtered_count} (size:{filter_reasons['size']}, dim:{filter_reasons['dimensions']}, aspect:{filter_reasons['aspect']}, pos:{filter_reasons['position']})")
    return images_by_page


def classify_and_describe_image(
    image_bytes: bytes,
    page_num: int,
    vision_model: str = "gemini"  # Using Gemini Flash for higher rate limits
) -> Optional[Dict[str, Any]]:
    """
    Use vision LLM to classify image as educational or decorative, and describe if educational.
    Single API call does both filtering and description.

    Args:
        image_bytes: Raw image bytes
        page_num: Page number for context
        vision_model: Vision model to use (default: gemini)

    Returns:
        Dict with {"is_educational": bool, "description": str} or None on error
    """
    import json
    from PIL import Image
    from io import BytesIO

    prompt = f"""Analyze this image from an educational document (page {page_num}).

TASK: Determine if this is an EDUCATIONAL image or DECORATIVE/JUNK.

EDUCATIONAL images include:
- Diagrams explaining concepts or processes
- Charts, graphs showing data
- Figures illustrating scientific/technical concepts
- Flowcharts, mind maps
- Labeled illustrations (anatomy, circuits, etc.)
- Maps, timelines
- Mathematical figures, geometric shapes with labels

DECORATIVE/JUNK images include:
- Logos, brand marks, watermarks
- Page headers, footers, borders
- Decorative icons, bullet points
- Background patterns, textures
- Stock photos used for decoration
- Clipart without educational value
- Author photos, publisher logos

Respond in JSON format ONLY:
{{
    "is_educational": true or false,
    "description": "Factual description of the image content (2-3 sentences). What does it show? What concepts does it illustrate?" OR null if decorative
}}"""

    try:
        model = _get_gemini_model()
        pil_img = Image.open(BytesIO(image_bytes))
        resp = model.generate_content([prompt, pil_img])
        content = (resp.text or "").strip()

        # Strip markdown code fences if present
        if "```json" in content:
            content = content.split("```json", 1)[1].split("```", 1)[0]
        elif "```" in content:
            content = content.split("```", 1)[1].split("```", 1)[0]

        return json.loads(content.strip())
    except Exception as e:
        # Return None so filter_and_describe_images() takes its
        # fallback_on_failure path and keeps the image with a placeholder
        # caption (instead of silently dropping it as decorative).
        print(f"   ⚠️ Vision classification failed (page {page_num}): {type(e).__name__}: {str(e)[:160]}")
        return None


def filter_and_describe_images(
    images_by_page: Dict[int, List[dict]],
    vision_model: str = "gemini",
    max_concurrent: int = 5,  # Gemini has higher rate limits
    max_retries: int = 2,
    fallback_on_failure: bool = True
) -> Dict[int, List[dict]]:
    """
    Apply vision LLM filtering to extracted images.
    Removes decorative images and adds descriptions to educational ones.

    Args:
        images_by_page: Output from extract_images_from_pdf()
        vision_model: Vision model for classification
        max_concurrent: Max parallel API calls
        max_retries: Retry count for failed API calls
        fallback_on_failure: If True, keep images that fail classification (assume educational)

    Returns:
        Filtered images_by_page with 'description' field added to educational images
    """
    from concurrent.futures import ThreadPoolExecutor, as_completed

    total_images = sum(len(imgs) for imgs in images_by_page.values())
    if total_images == 0:
        return images_by_page

    print(f"🔍 Classifying {total_images} images with vision LLM...")

    # Flatten for parallel processing
    all_images = []
    for page_num, images in images_by_page.items():
        for img in images:
            all_images.append((page_num, img))

    educational_count = 0
    decorative_count = 0
    failed_count = 0

    def process_image_with_retry(page_num: int, img: dict) -> tuple:
        """Process image with retry logic."""
        last_error = None
        for attempt in range(max_retries + 1):
            try:
                result = classify_and_describe_image(
                    img["image_bytes"],
                    page_num,
                    vision_model
                )
                if result is not None:
                    return page_num, img, result, None
            except Exception as e:
                last_error = e
                if attempt < max_retries:
                    time.sleep(1 * (attempt + 1))  # Exponential backoff
        return page_num, img, None, last_error

    # Process in parallel
    with ThreadPoolExecutor(max_workers=max_concurrent) as executor:
        futures = [
            executor.submit(process_image_with_retry, page_num, img)
            for page_num, img in all_images
        ]

        for future in as_completed(futures):
            try:
                page_num, img, result, error = future.result()

                if error:
                    failed_count += 1
                    if fallback_on_failure:
                        # Assume educational if we can't classify - better to keep than lose
                        img["description"] = f"Image from page {page_num} (classification unavailable)"
                        img["is_educational"] = True
                        img["classification_failed"] = True
                        educational_count += 1
                    else:
                        img["is_educational"] = False
                elif result and result.get("is_educational"):
                    img["description"] = result.get("description", "Educational image")
                    img["is_educational"] = True
                    educational_count += 1
                else:
                    img["is_educational"] = False
                    decorative_count += 1
            except Exception as e:
                # Future itself failed
                failed_count += 1
                print(f"   ⚠️ Unexpected error processing image: {e}")

    # Filter out decorative images
    filtered_by_page = {}
    for page_num, images in images_by_page.items():
        educational = [img for img in images if img.get("is_educational", False)]
        if educational:
            # Re-index after filtering
            for idx, img in enumerate(educational):
                img["index"] = idx
            filtered_by_page[page_num] = educational

    status_parts = [f"{educational_count} educational", f"{decorative_count} decorative removed"]
    if failed_count > 0:
        status_parts.append(f"{failed_count} failed (kept as fallback)" if fallback_on_failure else f"{failed_count} failed")
    print(f"   ✅ Vision filter: {', '.join(status_parts)}")

    return filtered_by_page


def upload_images_to_r2(
    images_by_page: Dict[int, List[dict]],
    doc_id: str,
    max_concurrent: int = 10
) -> Dict[str, str]:
    """
    Upload all extracted images to R2 in parallel.

    Args:
        images_by_page: Dict mapping page_num -> list of image dicts
        doc_id: Document ID for R2 path
        max_concurrent: Max parallel uploads (default 10)

    Returns:
        Dict mapping "page_N_img_M" -> image_url
    """
    from concurrent.futures import ThreadPoolExecutor, as_completed

    print(f"📤 Uploading images to R2...")

    # Collect all upload tasks
    upload_tasks = []
    for page_num in sorted(images_by_page.keys()):
        for img in images_by_page[page_num]:
            img_idx = img["index"]
            ext = img.get("ext", "png")
            file_key = f"documents/{doc_id}/images/p{page_num}_img{img_idx}.{ext}"
            content_type = f"image/{ext}" if ext != "jpg" else "image/jpeg"
            upload_tasks.append((page_num, img_idx, img["image_bytes"], file_key, content_type))

    if not upload_tasks:
        return {}

    # Upload in parallel
    def do_upload(task):
        page_num, img_idx, image_bytes, file_key, content_type = task
        url = upload_to_r2(image_bytes, file_key, content_type)
        if url:
            print(f"   📤 Uploaded to R2: {file_key}")
            return f"page_{page_num}_img_{img_idx}", url
        return None, None

    image_index: Dict[str, str] = {}
    with ThreadPoolExecutor(max_workers=max_concurrent) as executor:
        futures = [executor.submit(do_upload, task) for task in upload_tasks]
        for future in as_completed(futures):
            key, url = future.result()
            if key and url:
                image_index[key] = url

    print(f"   ✅ Uploaded {len(image_index)} images to R2")
    return image_index


def _r2_key_from_url(url: Optional[str]) -> Optional[str]:
    """Strip the R2 public-URL prefix to recover the durable file_key.

    The image_url stored on ContentBlocks is `f"{R2_PUBLIC_URL}/{file_key}"`.
    Question nodes only need the `file_key` so we can sign per-session URLs at
    /start-exam-session time instead of leaking the public dev domain.
    """
    if not url:
        return None
    prefix = R2_PUBLIC_URL.rstrip("/") + "/"
    if url.startswith(prefix):
        return url[len(prefix):]
    return None


def describe_image(image_bytes: bytes, vision_llm=None, max_retries: int = 2) -> str:
    """
    Generate a factual description of an image using Gemini Flash.
    Focuses on WHAT is shown, not interpretation.

    Note: vision_llm parameter is kept for backward compatibility but ignored.
    We use Gemini directly via the SDK for proper auth.
    """
    from PIL import Image
    from io import BytesIO

    prompt = """Describe what this image shows factually. Include:
- Type of visual (diagram, graph, flowchart, table, photo, illustration)
- All visible labels, text, and numbers
- Spatial relationships (what connects to what)
- Data values if present

Be specific and factual. Do NOT explain concepts or summarize - just describe what is visible.

Example: "Diagram of a neuron showing: cell body labeled 'soma' in center, dendrites branching left, single axon extending right with myelin sheath segments (labeled), terminal buttons at end. Arrow indicates signal direction from dendrites to axon terminal."
"""

    try:
        model = _get_gemini_model()
    except Exception as e:
        print(f"   ⚠️ Gemini SDK setup failed: {type(e).__name__}: {e}")
        return "Image description unavailable"

    try:
        pil_img = Image.open(BytesIO(image_bytes))
    except Exception as e:
        print(f"   ⚠️ Could not open image bytes: {type(e).__name__}: {e}")
        return "Image description unavailable"

    last_error = None
    for attempt in range(max_retries + 1):
        try:
            resp = model.generate_content([prompt, pil_img])
            text = (resp.text or "").strip()
            if text:
                return text
            last_error = "Empty response"
        except Exception as e:
            last_error = f"{type(e).__name__}: {e}"
        if attempt < max_retries:
            time.sleep(2 ** attempt)
            continue
    print(f"   ⚠️ Image description failed after {max_retries + 1} attempts: {last_error}")
    return "Image description unavailable"

    # Should not reach here, but just in case
    print(f"   ⚠️ Image description failed: {last_error}")
    return "Image description unavailable"


# ============================================================
# LLM Hierarchy Creation
# ============================================================

def create_hierarchy_with_llm(
    chunks: List['ContentBlock'],
    model: str = "llama-3.3-70b"
) -> dict:
    """
    Use LLM to create chapter/section hierarchy from chunk content.
    Analyzes first lines and key content to determine document structure.

    Returns:
        {
            "chapters": [
                {
                    "title": "Chapter 1: ...",
                    "sections": [
                        {"title": "1.1 ...", "chunk_indices": [0, 1, 2]}
                    ]
                }
            ]
        }
    """
    import httpx

    print("🏗️  Creating hierarchy with LLM...")

    # Build informative input - first lines + key content hints
    chunk_summaries = []
    for i, chunk in enumerate(chunks):
        text = chunk.text_content if hasattr(chunk, 'text_content') else chunk.get('text', '')
        page = chunk.page_number if hasattr(chunk, 'page_number') else chunk.get('page_start', i+1)

        # Get first 3 meaningful lines for context
        lines = [l.strip() for l in text.split('\n') if l.strip() and len(l.strip()) > 10]
        preview = ' | '.join(lines[:3])[:200] if lines else "Empty chunk"

        chunk_summaries.append(f"Chunk {i} [Page {page}]: {preview}")

    prompt = f"""You are analyzing a document (textbook chapter, research paper, lecture notes, manual, article, etc.) to extract its FINE-GRAINED structure for retrieval.

DOCUMENT CHUNKS:
{chr(10).join(chunk_summaries)}

YOUR GOAL: Identify EVERY distinct subtopic the document discusses and emit each one as a separate "section" in the JSON output. Downstream we embed one block per section — the finer and more topic-pure each section is, the better retrieval works.

DETECT WHATEVER HEADING CONVENTION IS PRESENT:
Different docs use different markers. Use whichever the document actually uses; don't impose a convention that isn't there.

  • Decimal-numbered (textbooks, NCERT, IEEE): `6.1`, `6.1.1`, `6.1.2`, `6.2.1`...
  • Roman / alphabetic: `I.`, `II.A.`, `II.A.1.`, `(a)`, `(b)`
  • Named markers: `Chapter X`, `Section X`, `Part X`, `Unit X`, `Module X`, `Topic X`, `Lesson X`
  • Standard paper structure: `Abstract` / `1. Introduction` / `2. Methods` / `2.1 Dataset` / `3. Results` / `4. Discussion` / `References`
  • Bold / ALL-CAPS / isolated-line headings: a short line on its own, often followed by paragraphs (common in lecture notes, slides exported to PDF, web articles)
  • No headings at all: only when none of the above are visible — fall back to topic-shift detection (when chunk content clearly moves to a different concept/vocabulary, split there)

CRITICAL RULES:
1. **Emit one section per LEAF heading**, never the parent. If the doc has `6.1`, `6.1.1`, `6.1.2`, output `6.1.1` and `6.1.2` as separate sections (the intro paragraph under `6.1` itself becomes `"6.1 (Introduction)"` if it has any standalone content).
2. **Copy heading text verbatim** when it's visible in the chunks — preserve numbering, capitalization, spelling. Do NOT paraphrase or merge headings.
3. **Don't fabricate structure that isn't there**: if the doc is one chapter, output ONE chapter with many sections. Don't invent "Chapter 2" because the topic shifts.
4. **Use the document's actual top-level title** as the chapter title when present (e.g., "Chapter 6: Control and Coordination", or the paper's title). If the doc has no obvious top-level title, use `"Document"`.
5. **Preserve reading order**: chunk indices must be ascending within sections, and sections in document order.
6. **Aim for 5-15 sections per chapter** for any multi-page document. Fewer than 5 sections almost always means you under-detected — go back and look harder for subheadings.
7. Each chunk index (0 to {len(chunks)-1}) must appear exactly ONCE; section chunk_indices must be consecutive.

OUTPUT FORMAT — return ONLY valid JSON:

{{
  "chapters": [
    {{
      "title": "<top-level title from the doc, or 'Document' if none>",
      "sections": [
        {{"title": "<heading verbatim>", "chunk_indices": [0, 1]}},
        {{"title": "<heading verbatim>", "chunk_indices": [2]}}
      ]
    }}
  ]
}}

EXAMPLES OF CORRECT GRANULARITY:

Numbered textbook (NCERT, IEEE-style):
{{
  "chapters": [{{
    "title": "Chapter 6: Control and Coordination",
    "sections": [
      {{"title": "6.1 Animals — Nervous System (Introduction)", "chunk_indices": [0]}},
      {{"title": "6.1.1 What happens in Reflex Actions?", "chunk_indices": [1, 2]}},
      {{"title": "6.1.2 Human Brain", "chunk_indices": [3]}},
      {{"title": "6.2.1 Immediate response to stimulus", "chunk_indices": [4]}},
      {{"title": "6.3 Hormones in Animals", "chunk_indices": [5, 6]}}
    ]
  }}]
}}

Research paper:
{{
  "chapters": [{{
    "title": "Attention Is All You Need",
    "sections": [
      {{"title": "Abstract", "chunk_indices": [0]}},
      {{"title": "1. Introduction", "chunk_indices": [1]}},
      {{"title": "2. Background", "chunk_indices": [2]}},
      {{"title": "3.1 Encoder and Decoder Stacks", "chunk_indices": [3]}},
      {{"title": "3.2 Attention", "chunk_indices": [4, 5]}},
      {{"title": "4. Why Self-Attention", "chunk_indices": [6]}},
      {{"title": "5. Training", "chunk_indices": [7]}}
    ]
  }}]
}}

Unnumbered lecture notes (topic-shift detection — only when no headings exist):
{{
  "chapters": [{{
    "title": "Photosynthesis",
    "sections": [
      {{"title": "What is Photosynthesis", "chunk_indices": [0]}},
      {{"title": "Light-Dependent Reactions", "chunk_indices": [1, 2]}},
      {{"title": "Calvin Cycle", "chunk_indices": [3, 4]}},
      {{"title": "Factors Affecting Rate", "chunk_indices": [5]}}
    ]
  }}]
}}

IMPORTANT: Output ONLY the JSON, no explanation or markdown formatting."""

    try:
        # Hierarchy detection drives ALL downstream chunk grouping, embeddings,
        # retrieval and chat agent behavior — if it goofs, every query on this
        # doc is wrong. So we use OpenAI gpt-4.1-mini (paid, reliable, JSON-mode
        # support) as the primary, with cloud fallbacks if OPENAI_API_KEY isn't
        # set. Don't downgrade this back to llama-3.1-8b — it produces
        # hallucinated chapters and merged sections on textbook content.
        OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
        if OPENAI_API_KEY:
            api_url = "https://api.openai.com/v1/chat/completions"
            api_key = OPENAI_API_KEY
            model = "gpt-4.1-mini"
        elif CEREBRAS_API_KEY:
            api_url = CEREBRAS_URL
            api_key = CEREBRAS_API_KEY
            model = "qwen-3-235b-a22b-instruct-2507"
        elif GROQ_API_KEY:
            api_url = GROQ_URL
            api_key = GROQ_API_KEY
            model = "llama-3.3-70b-versatile"
        else:
            api_url = DEEPINFRA_URL
            api_key = DEEPINFRA_API_KEY
            model = "meta-llama/Llama-3.3-70B-Instruct"

        body = {
            "model": model,
            "messages": [
                {"role": "system", "content": "You are a document structure analyzer. Output valid JSON only."},
                {"role": "user", "content": prompt}
            ],
            "max_tokens": 2000,
            "temperature": 0,
        }
        # OpenAI supports JSON mode reliably; other providers vary so we only
        # ask for it when we know it's safe.
        if "openai.com" in api_url:
            body["response_format"] = {"type": "json_object"}

        response = httpx.post(
            api_url,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json"
            },
            json=body,
            timeout=60.0  # OpenAI can be slower than Groq; budget accordingly
        )

        if response.status_code != 200:
            print(f"   ⚠️ LLM hierarchy error: {response.status_code}")
            return _fallback_hierarchy(chunks)

        result = response.json()
        text = result["choices"][0]["message"]["content"]

        # Parse JSON
        start = text.find('{')
        end = text.rfind('}') + 1
        if start != -1 and end > start:
            hierarchy = json.loads(text[start:end])

            # Validate structure
            if "chapters" in hierarchy and len(hierarchy["chapters"]) > 0:
                total_chunks = sum(
                    len(sec.get("chunk_indices", []))
                    for ch in hierarchy["chapters"]
                    for sec in ch.get("sections", [])
                )
                print(f"   ✅ Created hierarchy: {len(hierarchy['chapters'])} chapters, {total_chunks} chunks mapped")
                return hierarchy

        print("   ⚠️ Invalid hierarchy JSON, using fallback")
        return _fallback_hierarchy(chunks)

    except Exception as e:
        print(f"   ⚠️ Hierarchy creation failed: {e}")
        return _fallback_hierarchy(chunks)


def _fallback_hierarchy(chunks: List['ContentBlock']) -> dict:
    """
    Fallback: Create simple hierarchy based on page groupings.
    Groups every 3-5 chunks into a section.
    """
    print("   📋 Using fallback page-based hierarchy")

    sections = []
    chunk_count = len(chunks)
    chunks_per_section = max(2, min(5, chunk_count // 5))

    for i in range(0, chunk_count, chunks_per_section):
        end_idx = min(i + chunks_per_section, chunk_count)
        indices = list(range(i, end_idx))

        # Use first chunk's first line as section title
        first_line = chunks[i].text_content.split('\n')[0][:60] if chunks[i].text_content else f"Section {i//chunks_per_section + 1}"

        sections.append({
            "title": first_line,
            "chunk_indices": indices
        })

    return {
        "chapters": [{
            "title": "Document Content",
            "sections": sections
        }]
    }


def apply_hierarchy_to_chunks(
    chunks: List['ContentBlock'],
    hierarchy: dict
) -> List['ContentBlock']:
    """
    Apply hierarchy metadata to chunks.
    """
    for chapter in hierarchy.get("chapters", []):
        chapter_title = chapter.get("title", "Unknown Chapter")

        for section in chapter.get("sections", []):
            section_title = section.get("title", "Unknown Section")

            for idx in section.get("chunk_indices", []):
                if 0 <= idx < len(chunks):
                    chunks[idx].chapter_title = chapter_title
                    chunks[idx].section_title = section_title
                    chunks[idx].heading_level = 2  # Section level

    return chunks


def create_topic_content_blocks(
    raw_chunks: List[Dict],
    hierarchy: dict
) -> tuple:
    """
    Combine raw chunks into topic-level ContentBlocks based on LLM hierarchy.

    Each section in the hierarchy becomes a single ContentBlock with:
    - Combined text from all chunks in that section
    - Page range spanning all included chunks
    - Chapter/section metadata

    Args:
        raw_chunks: List of chunk dicts from chunk_pages() with keys:
                   text, index, page_start, page_end
        hierarchy: LLM-generated hierarchy with chapters/sections/chunk_indices

    Returns:
        Tuple of (content_blocks, metrics) where metrics is a dict with:
        - skipped_empty_blocks: int
        - orphan_chunks: int
    """
    content_blocks = []
    block_index = 0
    skipped_empty = 0
    all_assigned_indices = set()

    for chapter in hierarchy.get("chapters", []):
        chapter_title = chapter.get("title", "Unknown Chapter")

        for section in chapter.get("sections", []):
            section_title = section.get("title", "Unknown Section")
            chunk_indices = section.get("chunk_indices", [])

            if not chunk_indices:
                continue

            # Validate indices
            valid_indices = [i for i in chunk_indices if 0 <= i < len(raw_chunks)]
            if not valid_indices:
                print(f"   ⚠️  Section '{section_title}' skipped - all chunk indices out of bounds")
                continue

            all_assigned_indices.update(valid_indices)

            # Combine text from all chunks in this section
            section_texts = []
            page_starts = []
            page_ends = []

            for idx in valid_indices:
                chunk = raw_chunks[idx]
                section_texts.append(chunk["text"])
                page_starts.append(chunk.get("page_start", 1))
                page_ends.append(chunk.get("page_end", 1))

            # Create the topic-level ContentBlock
            block = ContentBlock()
            block.chunk_index = block_index
            block.text_content = "\n\n".join(section_texts)

            # Filter empty blocks before expensive downstream processing
            if not block.text_content or not block.text_content.strip():
                print(f"   ⚠️  Skipping empty block {block_index} (section: {section_title})")
                skipped_empty += 1
                block_index += 1
                continue

            block.combined_context = block.text_content  # Will be enriched later

            # Page range spans all included chunks
            block.page_start = min(page_starts)
            block.page_end = max(page_ends)
            block.page_number = block.page_start  # Primary page reference

            # Hierarchy metadata
            block.chapter_title = chapter_title
            block.section_title = section_title
            block.heading_level = 2  # Section level

            content_blocks.append(block)
            block_index += 1

    # Track orphan chunks (assigned by LLM but indices were invalid, or never referenced)
    orphan_indices = set(range(len(raw_chunks))) - all_assigned_indices
    if orphan_indices:
        print(f"   ⚠️  {len(orphan_indices)} orphan chunks not assigned to any section: {sorted(orphan_indices)}")

    if skipped_empty:
        print(f"   ⚠️  Filtered {skipped_empty} empty blocks before embedding/question generation")

    metrics = {
        "skipped_empty_blocks": skipped_empty,
        "orphan_chunks": len(orphan_indices),
    }

    print(f"   ✅ Created {len(content_blocks)} topic-level ContentBlocks from {len(raw_chunks)} raw chunks")
    return content_blocks, metrics


def match_images_to_chunks(
    chunks: List['ContentBlock'],
    images_by_page: Dict[int, List[dict]],
    image_index: Dict[str, str],
    vision_llm=None
) -> tuple:
    """
    Match extracted images to content chunks based on page numbers.
    Uses descriptions from vision filtering if available.

    Args:
        chunks: List of ContentBlocks with page_number set
        images_by_page: Dict from extract_images_from_pdf() - may have 'description' from vision filter
        image_index: Dict from upload_images_to_r2() mapping key -> URL
        vision_llm: Optional LLM for image descriptions (legacy, prefer vision filtering)

    Returns:
        Tuple of (chunks, failed_descriptions) where failed_descriptions is the
        count of images where describe_image() failed and returned the fallback.
    """
    print("🔗 Matching images to content chunks...")

    images_matched = 0
    failed_descriptions = 0

    for chunk in chunks:
        # Get page range for this chunk
        page_start = getattr(chunk, 'page_start', chunk.page_number)
        page_end = getattr(chunk, 'page_end', chunk.page_number)

        # Initialize figure tracking for this chunk
        chunk.figure_map = {}  # Maps figure_num -> {"url": ..., "description": ...}
        figure_num = 1

        # Collect images from all pages in chunk's range
        for page_num in range(page_start, page_end + 1):
            page_images = images_by_page.get(page_num, [])

            for img in page_images:
                img_idx = img.get("index", 0)
                key = f"page_{page_num}_img_{img_idx}"

                if key in image_index:
                    url = image_index[key]
                    chunk.image_urls.append(url)

                    # Use description from vision filtering if available
                    if img.get("description"):
                        desc = img["description"]
                    elif vision_llm:
                        desc = describe_image(img["image_bytes"], vision_llm)
                        if desc == "Image description unavailable":
                            failed_descriptions += 1
                    else:
                        desc = f"Image from page {page_num}"

                    chunk.image_descriptions.append(desc)

                    # Build figure map for QP generation
                    chunk.figure_map[figure_num] = {
                        "url": url,
                        "description": desc,
                        "page": page_num
                    }
                    figure_num += 1
                    images_matched += 1

    if failed_descriptions:
        print(f"   ⚠️  {failed_descriptions} image descriptions failed (using fallback)")
    print(f"   ✅ Matched {images_matched} images to {len(chunks)} chunks")
    return chunks, failed_descriptions


def build_combined_context_with_figures(block: 'ContentBlock') -> str:
    """
    Build combined_context including text and numbered figure descriptions.
    This context is used for embeddings and QP generation.

    If block.context_prefix is populated (Contextual Retrieval per Anthropic),
    it's prepended so the embedding captures the chunk's situating context.

    Args:
        block: ContentBlock with text_content and figure_map

    Returns:
        Combined context string with optional [CONTEXT] prefix and [FIGURES] section
    """
    parts: List[str] = []

    # Prepend contextual situating prefix (if generated during ingestion).
    # This is what makes the embedding match paraphrased / cross-section queries.
    if getattr(block, 'context_prefix', None):
        parts.append(f"[CONTEXT] {block.context_prefix.strip()}")

    parts.append(block.text_content)

    # Add figure descriptions if any
    if hasattr(block, 'figure_map') and block.figure_map:
        figure_lines = ["\n[FIGURES IN THIS SECTION]"]
        for fig_num, fig_data in sorted(block.figure_map.items()):
            desc = fig_data.get("description", "")
            page = fig_data.get("page", "?")
            figure_lines.append(f"- Figure {fig_num} (p.{page}): {desc}")
        parts.append("\n".join(figure_lines))

    # Add any other captions (from Unstructured, if used)
    if block.image_captions:
        parts.append("\n[IMAGE CAPTIONS]\n" + "\n".join(block.image_captions))

    if block.table_descriptions:
        parts.append("\n[TABLES]\n" + "\n".join(block.table_descriptions))

    return "\n\n".join(parts)




class BloomLevel(str, Enum):
    REMEMBER = "remember"
    UNDERSTAND = "understand" 
    APPLY = "apply"
    ANALYZE = "analyze"
    EVALUATE = "evaluate"
    CREATE = "create"

class Difficulty(str, Enum):
    BASIC = "basic"
    INTERMEDIATE = "intermediate"
    ADVANCED = "advanced"

class QuestionType(str, Enum):
    LONG_ANSWER = "long_answer"
    MULTIPLE_CHOICE = "multiple_choice"

class Question(BaseModel):
    """
    Question model - simplified for efficiency.

    key_points is the core grading data. The correction_agent generates
    explanations, model answers, and rubrics at runtime from key_points + content_block.

    spoken_text and spoken_options are pre-computed because questions are read verbatim
    (not rephrased by LLM like content blocks).
    """
    # Core question data
    text: str = Field(description="The question text")
    bloom_level: BloomLevel = Field(description="Bloom's taxonomy level")
    difficulty: Difficulty = Field(description="Question difficulty level")
    question_type: QuestionType = Field(description="Question type (mcq or long_answer)")
    expected_time: int = Field(description="Expected time to answer in seconds")

    # THE CORE GRADING DATA - correction_agent uses this
    key_points: List[str] = Field(description="Key points the answer should cover (2-4 items)")

    # MCQ only
    options: Optional[List[str]] = Field(default=None, description="MCQ options [A, B, C, D]")
    correct_answer: Optional[str] = Field(default=None, description="Correct option letter (A/B/C/D)")

    # TTS support (questions are read verbatim, not rephrased by LLM)
    spoken_text: Optional[str] = Field(default=None, description="TTS-optimized question text (equations as words)")
    spoken_options: Optional[List[str]] = Field(default=None, description="TTS-optimized options for MCQ")

    # Concept tagging - which specific concepts this question tests
    tested_concepts: List[str] = Field(default_factory=list, description="Concept names this question specifically tests (1-3)")

    # Image/figure fields for multimodal questions
    figure_ref: Optional[int] = Field(default=None, description="Figure number referenced (1, 2, etc.) - links to figure_map")
    image_key: Optional[str] = Field(default=None, description="R2 file_key for question image — signed at session start, persisted on Question node")
    image_url: Optional[str] = Field(default=None, description="Transient runtime field — signed URL populated at /start-exam-session. NOT persisted on Question node.")
    image_description: Optional[str] = Field(default=None, description="Factual description of image for LLM context")

class QuestionSet(BaseModel):
    """Container for all questions generated from a content block"""
    long_answer_questions: List[Question] = Field(description="Long answer questions")
    multiple_choice_questions: List[Question] = Field(description="Multiple choice questions") 
    total_questions: int = Field(description="Total number of questions")

class ContentBlock:
    """
    Enhanced content block with rich metadata for educational content.

    NOTE: No spoken_content field here - TTS preprocessing happens at RUNTIME
    on LLM output in realtime_base.py (LLM rephrases content anyway).
    """
    def __init__(self):
        # Core content
        self.chunk_index: int = 0
        self.text_content: str = ""
        self.combined_context: str = ""

        # Legacy fields (still used)
        self.related_tables: List[str] = []
        self.image_captions: List[str] = []
        self.table_descriptions: List[str] = []

        # Questions and embeddings
        self.questions: List[Question] = []
        self.embeddings: List[float] = []
        self.meta: dict = {}

        # Page tracking
        self.page_number: int = 1
        self.page_start: int = 1
        self.page_end: int = 1
        self.bbox: Optional[List[float]] = None  # [x1, y1, x2, y2] for scroll-to

        # Hierarchy (populated by LLM structuring phase)
        self.chapter_title: Optional[str] = None
        self.section_title: Optional[str] = None
        self.heading_level: int = 0  # 1=chapter, 2=section, 3=subsection

        # Image fields
        self.image_urls: List[str] = []
        self.image_descriptions: List[str] = []
        self.figure_map: Dict[int, dict] = {}  # {figure_num: {"url", "description", "page"}}

        # NEW: Content type classification
        # Values: definition, example, theorem, proof, procedure, code, equation, narrative
        self.content_type: str = "narrative"

        # NEW: Extracted structured content
        self.definitions: List[Dict[str, str]] = []  # [{"term": ..., "definition": ...}]
        self.procedure_steps: List[str] = []  # ["Step 1: ...", "Step 2: ..."]
        self.equations: List[Dict[str, str]] = []  # [{"latex": ..., "spoken": ..., "context": ...}]
        self.code_blocks: List[Dict[str, str]] = []  # [{"language": ..., "code": ..., "description": ...}]

        # NEW: Enhanced tables (structured, not just descriptions)
        self.tables: List[Dict] = []  # [{"headers": [], "rows": [[]], "description": ..., "spoken": ...}]

        # NEW: Image type classification
        self.image_types: List[str] = []  # ["circuit", "anatomy", "graph", "flowchart", ...]

        # Concepts extracted for student memory graph
        self.concepts: List[dict] = []  # [{"name": ..., "type": ..., "description": ..., "difficulty_level": ..., "prerequisites": [...]}]

        # STT keyterms — proper nouns, jargon, foreign terms — to boost
        # Deepgram Flux during voice exams. Co-extracted with concepts in
        # the same LLM call; consumed at exam runtime via
        # services.exam_keyterms.keyterms_for_question (passage-level source).
        self.stt_keyterms: List[str] = []

        # Contextual Retrieval (Anthropic): a 2-3 sentence LLM-generated hint
        # that situates this chunk inside the larger document. Prepended to
        # combined_context before embedding so retrieval can match paraphrased
        # or cross-section queries.
        self.context_prefix: str = ""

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
        from lib.voice_optimizer import table_to_speech, code_to_speech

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
        import re
        from io import BytesIO
        from PIL import Image as PILImage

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
    def extract_pdf(self, pdf_path: str) -> List[ContentBlock]:
        """Backward compatible: Extract PDF (use extract_document for all formats)"""
        return self._extract_pdf(pdf_path)
    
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
                if CEREBRAS_API_KEY:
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
    
    def _extract_tables_from_chunk(self, chunk) -> List:
        """Extract table objects from a CompositeElement chunk"""
        tables = []
        if hasattr(chunk, 'metadata') and hasattr(chunk.metadata, 'orig_elements'):
            for el in chunk.metadata.orig_elements:
                if "Table" in str(type(el)):
                    tables.append(el)
        return tables
    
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
        print(f"🚀 FAST Ingestion Pipeline")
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
        use_mistral_ocr = ext == '.pdf' and bool(MISTRAL_API_KEY)
        if use_mistral_ocr:
            print(f"⏳ Phase 1-4 (Mistral OCR fast path)...")
            try:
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
                print(f"✅ Phase 6 complete\n")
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
                    "pipeline": "fast-mistral-ocr",
                }
                print(f"{'='*60}")
                print(f"✅ Mistral-OCR Ingestion Complete!")
                print(f"   📦 Blocks: {summary['content_blocks']}")
                print(f"   📖 Chapters: {summary['chapters']}, Sections: {summary['sections']}")
                print(f"   ❓ Questions: {summary['questions']}")
                print(f"   🖼️  Images: {summary['images_extracted']} extracted, {summary['images_matched']} attached")
                print(f"   ⏱️  Time: {total_elapsed:.2f}s ({total_elapsed/60:.1f} min)")
                print(f"{'='*60}\n")
                return summary
            except Exception as e:
                print(f"⚠️  Mistral OCR path failed: {type(e).__name__}: {e}")
                print(f"   Falling back to legacy PyMuPDF + LLM-hierarchy path...\n")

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
            print(f"✅ Phase 4 complete\n")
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
        print(f"✅ Phase 6 complete\n")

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
        print(f"✅ FAST Ingestion Complete!")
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
    use_fast = "--fast" in sys.argv or "-f" in sys.argv

    config = {
        "vision_llm": "gpt-4o-mini",
        "text_llm": "gpt-4.1"
    }

    pipeline = IngestionPipeline(config)

    # Generate unique doc_id
    doc_id = f"doc_{uuid.uuid4().hex[:8]}"

    if use_fast:
        # Run the FAST pipeline (PyMuPDF, no Unstructured)
        print("🏃 Using FAST pipeline (PyMuPDF)")
        result = pipeline.ingest_document_fast(
            file_path=test_file,
            doc_id=doc_id,
            user_id="test_user",
            generate_questions=True
        )
    else:
        # Run the standard pipeline (Unstructured)
        print("📚 Using STANDARD pipeline (Unstructured)")
        result = pipeline.ingest_document(
            file_path=test_file,
            doc_id=doc_id,
            user_id="test_user",
            extract_images=True,
            create_hierarchy=True,
            generate_questions=True
        )

    print(f"\n📊 Result: {json.dumps(result, indent=2)}")
