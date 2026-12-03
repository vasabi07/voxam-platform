"""Quick check: which vision model on DeepInfra reads a textbook page best? One equation-heavy page and one figure
page of a chapter PDF go to each candidate, with the same prompt the ingestion uses (lib/vlm_ocr.py). Scored against
the PDF's text layer (word recall) plus mechanical counts (formulas written as LaTeX, figure markers with a box);
the formulas themselves are then read by a person against the page image. No model judges anything.

  docker exec -w /app python-api-1 /app/.venv/bin/python -m evals.ingestion.ocr_model_probe /tmp/ncert/physics_p1/leph103.pdf
"""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[1]))

from lib import vlm_ocr as V  # noqa: E402
from evals.ingestion.ingest_eval import norm_words  # noqa: E402

CANDIDATES = [
    "Qwen/Qwen3-VL-30B-A3B-Instruct",          # what ingestion uses today
    "Qwen/Qwen3-VL-235B-A22B-Instruct",
    "google/gemma-4-31B-it",
    "google/gemma-4-31B-it-Ultra",
    "deepseek-ai/DeepSeek-V4-Flash-Vision-Exp",
    "nvidia/NVIDIA-Nemotron-3.5-Super-VL",
    "meta-llama/Llama-4-Scout-17B-16E-Instruct",
    "mistralai/Mistral-Small-3.2-24B-Instruct-2506",
]


def pick_pages(doc) -> dict[str, int]:
    eq = max(range(len(doc)), key=lambda i: doc[i].get_text().count("=") if i >= 5 else -1)
    fig = max(range(len(doc)), key=lambda i: len(re.findall(r"Fig(?:ure)?\.?\s*\d", doc[i].get_text())) if i != eq else -1)
    return {"equations": eq, "figure": fig}


def main(pdf: str, models: list[str] | None = None, page_numbers: list[int] | None = None) -> None:
    import fitz
    doc = fitz.open(pdf)
    pages = {f"page{n}": n - 1 for n in page_numbers} if page_numbers else pick_pages(doc)
    print("pages tested (1-based):", {k: v + 1 for k, v in pages.items()})
    client = V._client()
    out_dir = HERE / "results" / ("ocr_probe_pages" if page_numbers else "ocr_probe")
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    for kind, idx in pages.items():
        png, _, _ = V._render(doc[idx], V.PAGE_LONGEST_PX)
        truth = set(norm_words(doc[idx].get_text()))
        for model in (models or CANDIDATES):
            rec = {"model": model, "page": idx + 1, "kind": kind}
            try:
                r = V._ocr_page(client, model, png)
                md = r["markdown"]
                words = set(norm_words(md))
                rec.update(sec=round(r["sec"], 1), tokens_in=r["in"], tokens_out=r["out"], finish=r["finish"],
                           word_recall=round(len(truth & words) / max(1, len(truth)), 3),
                           latex_expressions=len(re.findall(r"\$[^$]+\$", md)), figure_markers=len(re.findall(r"\[FIGURE", md)),
                           figure_boxes=len(re.findall(r"\[FIGURE\s+bbox=\[", md)), headings=len(re.findall(r"^#{1,4}\s", md, re.M)),
                           chars=len(md))
                (out_dir / f"{model.replace('/', '__')}_p{idx + 1}.md").write_text(md)
            except Exception as e:
                rec["error"] = f"{type(e).__name__}: {str(e)[:120]}"
            rows.append(rec)
            print(json.dumps(rec), flush=True)
    (out_dir / "summary.json").write_text(json.dumps(rows, indent=1))


if __name__ == "__main__":
    # python -m evals.ingestion.ocr_model_probe PDF [model,model,...] [page,page,...]   (pages are 1-based)
    main(sys.argv[1], sys.argv[2].split(",") if len(sys.argv) > 2 else None,
         [int(x) for x in sys.argv[3].split(",")] if len(sys.argv) > 3 else None)
