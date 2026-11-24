"""VLM-based PDF OCR (alternative to Mistral OCR).

Renders each PDF page to an image and asks a vision-language model (default
gemma-4-31B-it-turbo on DeepInfra, OpenAI-compatible API) to turn it into
Markdown. Pages are sent IN PARALLEL, so wall-clock time for a document is
roughly (pages / concurrency) x per-page latency, not the sum of the pages.

The return value mimics the shape `mistral_ocr_extract_pdf` returns, so
`IngestionPipeline._build_blocks_from_mistral_pages` consumes it unchanged:

    {"pages": [{"index": 0, "markdown": "...",
                "images": [{"id": "img-1-1.jpeg", "top_left_x": .., "top_left_y": ..,
                            "bottom_right_x": .., "bottom_right_y": ..,
                            "image_base64": "data:image/jpeg;base64,..."}],
                "dimensions": {"width": .., "height": ..}}],
     "timing": {...}}

Figures: the model marks each figure with `[FIGURE bbox=[x1,y1,x2,y2]] caption`
(0-1000 coordinates relative to the page image). We crop that region from a
higher-resolution render, attach it as an image, and replace the marker with a
normal Markdown image reference. A marker without a usable bbox is kept as an
italic caption line only (no image).

Enable with OCR_PROVIDER=vlm. Model: VLM_OCR_MODEL. Concurrency:
VLM_OCR_CONCURRENCY (default 16). Key: DEEPINFRA_API_KEY.
"""
from __future__ import annotations

import base64
import os
import re
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Optional, Tuple

DEFAULT_MODEL = "google/gemma-4-31B-it-turbo"
DEFAULT_BASE_URL = "https://api.deepinfra.com/v1/openai"
PAGE_LONGEST_PX = 1400      # image sent to the model
CROP_LONGEST_PX = 2400      # render used for figure crops
MAX_TOKENS = 6000

PROMPT = (
    "You are converting one page of a textbook or document into clean Markdown for a search index.\n"
    "Rules:\n"
    "- Keep natural reading order. Include all body text, lists, tables, captions and boxed activities.\n"
    "- Headings: '#' for the chapter title, '##' for numbered sections like 6.1, '###' for sub-sections like 6.1.1. "
    "Keep the numbering text. Do NOT make headings out of 'Example 3.1', 'Solution', 'Activity', 'Exercises' or "
    "similar boxes: write those as a bold line (**Example 3.1**) instead.\n"
    "- Mathematics and chemical or physical formulas: LaTeX inside $...$ (inline) or $$...$$ (display).\n"
    "- Tables: Markdown tables.\n"
    "- Figures, diagrams, photos and graphs: write exactly ONE line per figure, in this form:\n"
    "  [FIGURE bbox=[x1,y1,x2,y2]] caption text\n"
    "  bbox is the figure's bounding box in a 0-1000 coordinate system relative to the page image "
    "(x1,y1 = top-left corner, x2,y2 = bottom-right corner, 0,0 = top-left of the page). "
    "The caption is the printed caption (for example 'Figure 6.2 Reflex arc'), or a short description if there is none. "
    "Do not output the text labels that are drawn inside a figure as separate lines.\n"
    "- Omit running headers and footers (a book or chapter name repeated at the top or bottom of pages), "
    "page numbers and watermarks.\n"
    "- Output only the Markdown. No commentary, no code fences."
)

_FIGURE_RE = re.compile(
    r"^\s*\[FIGURE(?:\s+bbox\s*=\s*\[\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)\s*\])?\s*\]\s*(.*)$",
    re.IGNORECASE,
)
_HEADING_RE = re.compile(r"^(#{1,4})\s+(.+?)\s*$")


def _client():
    from openai import OpenAI

    key = os.getenv("DEEPINFRA_API_KEY")
    if not key:
        raise ValueError("DEEPINFRA_API_KEY not set - cannot use the VLM OCR path")
    return OpenAI(
        api_key=key,
        base_url=os.getenv("VLM_OCR_BASE_URL", DEFAULT_BASE_URL),
        timeout=float(os.getenv("VLM_OCR_TIMEOUT", "120")),
        max_retries=2,
    )


def _render(page, longest_px: int, fmt: str = "png") -> Tuple[bytes, int, int]:
    import fitz

    r = page.rect
    z = longest_px / max(r.width, r.height)
    pix = page.get_pixmap(matrix=fitz.Matrix(z, z), alpha=False)
    data = pix.tobytes("jpeg" if fmt == "jpeg" else "png")
    return data, pix.width, pix.height


def _ocr_page(client, model: str, page_png: bytes) -> Dict[str, Any]:
    t0 = time.time()
    b64 = base64.b64encode(page_png).decode()
    resp = client.chat.completions.create(
        model=model,
        temperature=0,
        max_tokens=MAX_TOKENS,
        messages=[{
            "role": "user",
            "content": [
                {"type": "image_url", "image_url": {"url": "data:image/png;base64," + b64}},
                {"type": "text", "text": PROMPT},
            ],
        }],
    )
    choice = resp.choices[0]
    usage = getattr(resp, "usage", None)
    text = (choice.message.content or "").strip()
    # Some models wrap the answer in a code fence despite the instruction.
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\n", "", text)
        text = re.sub(r"\n```\s*$", "", text)
    return {
        "markdown": text,
        "finish": choice.finish_reason,
        "sec": time.time() - t0,
        "in": getattr(usage, "prompt_tokens", 0) or 0,
        "out": getattr(usage, "completion_tokens", 0) or 0,
    }


def _valid_bbox(vals) -> Optional[List[float]]:
    try:
        x1, y1, x2, y2 = [float(v) for v in vals]
    except Exception:
        return None
    x1, x2 = max(0.0, min(x1, x2)), min(1000.0, max(x1, x2))
    y1, y2 = max(0.0, min(y1, y2)), min(1000.0, max(y1, y2))
    if (x2 - x1) < 40 or (y2 - y1) < 40:  # under ~4% of a page side: not a figure
        return None
    # Model boxes are approximate (they clip the edges of diagrams), so pad them.
    pad = 25.0
    return [max(0.0, x1 - pad), max(0.0, y1 - pad), min(1000.0, x2 + pad), min(1000.0, y2 + pad)]


def _apply_figures(markdown: str, page_index: int, page, include_base64: bool) -> Tuple[str, List[Dict[str, Any]], int]:
    """Replace [FIGURE ...] marker lines with image refs + crops. Returns (markdown, images, dropped)."""
    import fitz

    out_lines: List[str] = []
    images: List[Dict[str, Any]] = []
    dropped = 0
    for line in markdown.split("\n"):
        m = _FIGURE_RE.match(line)
        if not m:
            out_lines.append(line)
            continue
        bbox = _valid_bbox(m.groups()[:4]) if m.group(1) is not None else None
        caption = (m.group(5) or "").strip()
        if bbox is None:
            dropped += 1
            if caption:
                out_lines.append(f"*{caption}*")
            continue
        x1, y1, x2, y2 = bbox
        pr = page.rect
        clip_rect = fitz.Rect(pr.x0 + x1 / 1000 * pr.width, pr.y0 + y1 / 1000 * pr.height,
                              pr.x0 + x2 / 1000 * pr.width, pr.y0 + y2 / 1000 * pr.height)
        try:
            z = CROP_LONGEST_PX / max(pr.width, pr.height)
            pix = page.get_pixmap(matrix=fitz.Matrix(z, z), clip=clip_rect, alpha=False)
            jpg = pix.tobytes("jpeg")
        except Exception:
            dropped += 1
            if caption:
                out_lines.append(f"*{caption}*")
            continue
        img_id = f"img-{page_index + 1}-{len(images) + 1}.jpeg"
        images.append({
            "id": img_id,
            "top_left_x": int(x1 / 1000 * pr.width),
            "top_left_y": int(y1 / 1000 * pr.height),
            "bottom_right_x": int(x2 / 1000 * pr.width),
            "bottom_right_y": int(y2 / 1000 * pr.height),
            "image_base64": ("data:image/jpeg;base64," + base64.b64encode(jpg).decode()) if include_base64 else None,
        })
        out_lines.append(f"![{img_id}]({img_id})")
        if caption:
            out_lines.append(f"*{caption}*")
    return "\n".join(out_lines), images, dropped


def _strip_running_headers(pages: List[Dict[str, Any]]) -> int:
    """Models sometimes still emit the running page header as a heading. A heading
    whose text appears on 3+ pages is a running header: drop every occurrence
    except the one on page 1 (where it is usually the real chapter title)."""
    seen: Dict[str, List[int]] = {}
    for p in pages:
        for line in p["markdown"].split("\n"):
            m = _HEADING_RE.match(line.strip())
            if m:
                seen.setdefault(m.group(2).strip().lower(), []).append(p["index"])
    repeated = {k for k, v in seen.items() if len(set(v)) >= 3}
    if not repeated:
        return 0
    removed = 0
    for p in pages:
        kept = []
        for line in p["markdown"].split("\n"):
            m = _HEADING_RE.match(line.strip())
            key = m.group(2).strip().lower() if m else None
            if key in repeated and p["index"] != 0:
                removed += 1
                continue
            kept.append(line)
        p["markdown"] = "\n".join(kept)
    return removed


def vlm_ocr_extract_pdf(
    pdf_path: str,
    include_image_base64: bool = True,
    model: Optional[str] = None,
    concurrency: Optional[int] = None,
) -> Dict[str, Any]:
    """OCR a PDF with a VLM, one parallel request per page. Mistral-shaped output."""
    import fitz

    model = model or os.getenv("VLM_OCR_MODEL", DEFAULT_MODEL)
    concurrency = concurrency or int(os.getenv("VLM_OCR_CONCURRENCY", "16"))
    client = _client()

    doc = fitz.open(pdf_path)
    n = doc.page_count
    print(f"🧬 VLM OCR: {os.path.basename(pdf_path)} ({n} pages, model={model}, concurrency={concurrency})...")
    t_start = time.time()
    rendered = [_render(doc[i], PAGE_LONGEST_PX, "png") for i in range(n)]
    t_render = time.time() - t_start

    def work(i: int) -> Dict[str, Any]:
        try:
            return _ocr_page(client, model, rendered[i][0])
        except Exception as e:  # keep going: one bad page must not sink the document
            print(f"   ⚠️ VLM OCR page {i + 1} failed: {type(e).__name__}: {str(e)[:120]}")
            return {"markdown": "", "finish": "error", "sec": 0.0, "in": 0, "out": 0, "error": str(e)[:200]}

    t_calls = time.time()
    with ThreadPoolExecutor(max_workers=max(1, min(concurrency, n))) as ex:
        results = list(ex.map(work, range(n)))
    calls_wall = time.time() - t_calls

    failed = [i + 1 for i, r in enumerate(results) if r.get("error")]
    if len(failed) == n:
        raise RuntimeError("VLM OCR failed on every page")

    pages: List[Dict[str, Any]] = []
    dropped_total = 0
    for i, r in enumerate(results):
        md, images, dropped = _apply_figures(r["markdown"], i, doc[i], include_image_base64)
        dropped_total += dropped
        pages.append({
            "index": i,
            "markdown": md,
            "images": images,
            "dimensions": {"width": rendered[i][1], "height": rendered[i][2]},
        })
    removed_headers = _strip_running_headers(pages)

    secs = [r["sec"] for r in results if not r.get("error")]
    timing = {
        "model": model,
        "pages": n,
        "concurrency": concurrency,
        "render_seconds": round(t_render, 2),
        "calls_wall_seconds": round(calls_wall, 2),
        "total_seconds": round(time.time() - t_start, 2),
        "page_latency_min": round(min(secs), 1) if secs else 0,
        "page_latency_median": round(statistics.median(secs), 1) if secs else 0,
        "page_latency_max": round(max(secs), 1) if secs else 0,
        "sum_page_seconds": round(sum(secs), 1),
        "tokens_in": sum(r["in"] for r in results),
        "tokens_out": sum(r["out"] for r in results),
        "failed_pages": failed,
        "truncated_pages": [i + 1 for i, r in enumerate(results) if r.get("finish") == "length"],
        "figures_cropped": sum(len(p["images"]) for p in pages),
        "figure_markers_without_bbox": dropped_total,
        "running_header_lines_removed": removed_headers,
    }
    print(
        f"   ✅ VLM OCR complete: {timing['calls_wall_seconds']}s wall for {n} pages "
        f"(page latency median {timing['page_latency_median']}s, max {timing['page_latency_max']}s, "
        f"sum {timing['sum_page_seconds']}s), {timing['figures_cropped']} figures cropped"
    )
    if failed or timing["truncated_pages"]:
        print(f"   ⚠️ failed pages: {failed}; truncated pages: {timing['truncated_pages']}")
    return {"pages": pages, "timing": timing}
