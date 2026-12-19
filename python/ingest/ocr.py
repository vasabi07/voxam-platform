"""OCR: Mistral OCR 3 (default for PDFs), Gemini and olmOCR fallbacks, markdown splitting."""
from typing import List, Dict, Any
import os
import time
from ingest.clients import DEEPINFRA_API_KEY, DEEPINFRA_URL, GEMINI_VISION_MODEL, GOOGLE_API_KEY, _get_gemini_model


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
    # Worked-example boxes ("Example 3.1", "EXAMPLE 3.5", "Solution") are content
    # of the section they sit in, not structure of their own.
    if re.match(r"^(solved\s+)?example\s+[\d.]+", text_norm) or text_norm.rstrip(":. ") in ("solution", "answer"):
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


def ocr_with_gemini(file_path: str) -> str:
    """
    Use Gemini Flash for OCR — excellent for handwriting and printed scans.
    Falls back to olmOCR if Gemini fails.
    """
    from pdf2image import convert_from_path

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
    from pdf2image import convert_from_path
    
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
