"""Vision-first OCR POC — page-level rendering through a vision LLM.

Target: replace the current pipeline (PyMuPDF text + LLM hierarchy + Gemini
image filter + gpt-4o-mini caption) with one vision call per page that
returns clean markdown including proper heading levels, LaTeX math, and
figure descriptions.

Usage:
    cd python && uv run python scripts/vision_ocr_poc.py [pdf_path]
    Default pdf: chapter1.pdf

Outputs to scripts/vision_ocr_out/<pdf_name>/
  - page_NN.md    each page's markdown rendering
  - combined.md   all pages concatenated
  - meta.json     timing + token-cost estimates
"""
from __future__ import annotations
import os, sys, time, json, base64
from pathlib import Path
from io import BytesIO
from concurrent.futures import ThreadPoolExecutor, as_completed

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from dotenv import load_dotenv
load_dotenv()

from ingestion_workflow import _get_gemini_model, GEMINI_VISION_MODEL  # noqa: E402

PROMPT = """You are converting a single page of an educational document (textbook, paper, lecture notes) into clean markdown.

OUTPUT RULES:
1. Detect the document's heading hierarchy from VISUAL layout (font size, weight, indentation, numbering).
   - Top-level chapter/section title → `# `
   - Numbered subsections like "6.1", "6.2" → `## `
   - Sub-subsections like "6.1.1", "6.1.2" → `### `
   - Smaller boxed labels like "Activity 6.1" or "Do You Know?" → use a regular `**Activity 6.1**` bold paragraph, NOT a heading
2. Preserve math/equations as LaTeX inside `$...$` (inline) or `$$...$$` (display). Subscripts, superscripts, Greek letters, fractions, integrals, summations — all in proper LaTeX. Do NOT flatten `10⁻⁴` to `10-4`.
3. For each figure or diagram, emit a markdown line:
   `![FIGURE: <one-line caption>](page_<N>_fig_<idx>) — <2-3 sentences describing what the figure shows: type (diagram/photo/chart), all visible labels, spatial relationships, what concepts it illustrates>`
4. Preserve tables as markdown tables.
5. Preserve question/exercise blocks verbatim — students need them. Mark them with a heading like `### Questions` or `### Exercises` if visible.
6. Skip page numbers, running headers/footers, copyright watermarks ("Reprint 2025-26", "not to be republished"), and decorative QR codes (ignore them entirely).
7. Output only the markdown content — no preamble, no commentary.

Begin the markdown output now:
"""


def render_pdf_pages(pdf_path: str, dpi: int = 200):
    """Yield (page_num, PIL.Image) tuples."""
    from pdf2image import convert_from_path
    images = convert_from_path(pdf_path, dpi=dpi)
    for i, img in enumerate(images, 1):
        yield i, img


def _extract_text_robust(resp) -> tuple[str, str | None]:
    """Walk candidates/parts directly so we don't choke on multi-part or
    safety-blocked responses. Returns (text, error_or_none)."""
    candidates = getattr(resp, "candidates", None) or []
    if not candidates:
        feedback = getattr(resp, "prompt_feedback", None)
        return "", f"no candidates (prompt_feedback={feedback})"
    cand = candidates[0]
    finish_reason = getattr(cand, "finish_reason", None)
    content = getattr(cand, "content", None)
    parts = getattr(content, "parts", None) or []
    text_chunks = []
    for p in parts:
        t = getattr(p, "text", None)
        if t:
            text_chunks.append(t)
    if not text_chunks:
        return "", f"no text parts (finish_reason={finish_reason}, parts={len(parts)})"
    return "".join(text_chunks), None


def ocr_one_page(model, page_num: int, img, max_retries: int = 2) -> dict:
    t0 = time.time()
    last_err = None
    for attempt in range(max_retries + 1):
        try:
            resp = model.generate_content([PROMPT, img])
            text, err = _extract_text_robust(resp)
            if err:
                last_err = err
                if attempt < max_retries:
                    time.sleep(2 ** attempt)
                    continue
                break
            text = text.strip()
            if text.startswith("```markdown"):
                text = text[len("```markdown"):].lstrip("\n")
            elif text.startswith("```"):
                text = text[3:].lstrip("\n")
            if text.endswith("```"):
                text = text[:-3].rstrip()
            return {
                "page": page_num,
                "markdown": text,
                "chars": len(text),
                "elapsed_ms": int((time.time() - t0) * 1000),
                "error": None,
                "attempts": attempt + 1,
            }
        except Exception as e:
            last_err = f"{type(e).__name__}: {e}"
            if attempt < max_retries:
                time.sleep(2 ** attempt)
                continue
    return {
        "page": page_num,
        "markdown": "",
        "chars": 0,
        "elapsed_ms": int((time.time() - t0) * 1000),
        "error": last_err,
        "attempts": max_retries + 1,
    }


def main():
    pdf_path = sys.argv[1] if len(sys.argv) > 1 else "/Users/vasanth/voxam/python/chapter1.pdf"
    pdf_name = Path(pdf_path).stem
    out_dir = REPO_ROOT / "scripts" / "vision_ocr_out" / pdf_name
    out_dir.mkdir(parents=True, exist_ok=True)
    print(f"=== Vision-first POC ===  model={GEMINI_VISION_MODEL}  pdf={pdf_path}")

    model = _get_gemini_model()
    pages = list(render_pdf_pages(pdf_path, dpi=200))
    print(f"Rendered {len(pages)} pages at 200 DPI")

    t0 = time.time()
    # Process pages in parallel (cap at 4 concurrent so we don't trip rate limits)
    results = [None] * len(pages)
    with ThreadPoolExecutor(max_workers=4) as ex:
        futs = {ex.submit(ocr_one_page, model, num, img): i for i, (num, img) in enumerate(pages)}
        for fut in as_completed(futs):
            i = futs[fut]
            results[i] = fut.result()
            r = results[i]
            status = "✓" if r["error"] is None else f"✗ {r['error'][:60]}"
            print(f"  Page {r['page']:2d}: {r['chars']:5d} chars  {r['elapsed_ms']:5d}ms  {status}")
    total_elapsed = int((time.time() - t0) * 1000)

    # Persist
    combined_lines = []
    for r in results:
        page_md_path = out_dir / f"page_{r['page']:02d}.md"
        page_md_path.write_text(r["markdown"])
        combined_lines.append(f"<!-- ===== Page {r['page']} ===== -->")
        combined_lines.append(r["markdown"])
        combined_lines.append("")
    (out_dir / "combined.md").write_text("\n".join(combined_lines))
    (out_dir / "meta.json").write_text(json.dumps({
        "model": GEMINI_VISION_MODEL,
        "pdf": pdf_path,
        "pages": len(pages),
        "total_elapsed_ms": total_elapsed,
        "per_page_ms": [r["elapsed_ms"] for r in results],
        "per_page_chars": [r["chars"] for r in results],
        "errors": [r["error"] for r in results if r["error"]],
    }, indent=2))

    total_chars = sum(r["chars"] for r in results)
    print(f"\nTotal: {total_chars} chars across {len(pages)} pages in {total_elapsed/1000:.1f}s")
    print(f"Output: {out_dir}")


if __name__ == "__main__":
    main()
