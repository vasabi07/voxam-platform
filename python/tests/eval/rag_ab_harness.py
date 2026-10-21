"""
RAG A/B Harness
===============

Runs a fixed golden query set against `retrieve_context_with_sources()` under
multiple variants and emits a markdown + JSON report. The report is meant to be
read by a strong analyst LLM (you) directly — there is no in-harness LLM judge.
Each query gets a side-by-side block showing what each variant retrieved at
positions 1-3, with enough excerpt text to spot ranking and content
differences without re-running anything.

Variants:
  baseline   - plain-text embedding (contentBlockEmbeddingBaselineIdx),
               RRF-only ordering, no rerank
  reranked   - plain-text embedding + Cohere rerank-v3.5 (no-op if
               COHERE_API_KEY missing — falls back to RRF order)
  ctx_only   - context-prefixed embedding (contentBlockEmbeddingIdx),
               RRF-only ordering, no rerank
  both       - context-prefixed embedding + Cohere rerank

Usage:
    cd python
    uv run python tests/eval/rag_ab_harness.py --variant all
    uv run python tests/eval/rag_ab_harness.py --variant baseline

Reports land in python/tests/eval/reports/rag_ab_<timestamp>.{md,json}.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO_ROOT))

import logging
import warnings
logging.getLogger("neo4j").setLevel(logging.ERROR)
warnings.filterwarnings("ignore", category=DeprecationWarning)

from dotenv import load_dotenv
load_dotenv()

from retrieval import retrieve_context_with_sources  # noqa: E402

# ---- Config ------------------------------------------------------------------

GOLDEN_PATH = Path(__file__).parent / "golden_queries_clat_gk.json"
REPORTS_DIR = Path(__file__).parent / "reports"

CTX_INDEX = "contentBlockEmbeddingIdx"           # populated with prefix+text
BASELINE_INDEX = "contentBlockEmbeddingBaselineIdx"  # populated with plain text only

VARIANTS: dict[str, dict[str, Any]] = {
    "baseline": {"rerank": False, "ctx_prefix": False, "index_name": BASELINE_INDEX},
    "reranked": {"rerank": True,  "ctx_prefix": False, "index_name": BASELINE_INDEX},
    "ctx_only": {"rerank": False, "ctx_prefix": True,  "index_name": CTX_INDEX},
    "both":     {"rerank": True,  "ctx_prefix": True,  "index_name": CTX_INDEX},
}

# Loosened thresholds compared to production defaults so the harness sees the
# raw retrieval surface, not the strict gate. Production keeps min_score=0.018
# which requires both vector AND keyword overlap; harness wants to probe the
# whole top-K so we can attribute precision changes to rerank vs. RRF order.
HARNESS_K = 8
# 8000 was too small once section-sibling expansion kicked in: a single section
# with 2-3 children easily exceeds 8000 chars, and the budget loop would break
# before adding anything. 20000 leaves room for ~2 full sections worth of
# expanded text plus headers.
HARNESS_MAX_CHARS = 20000
HARNESS_MIN_SCORE = 0.0
HARNESS_MIN_VECTOR_SCORE = 0.40

# How much of each retrieved block to dump in the report so the analyst LLM
# can score relevance without re-running anything.
EXCERPT_CHARS_PER_SOURCE = 600
TOP_SOURCES_IN_DIFF = 3


# ---- Data structures ---------------------------------------------------------


@dataclass
class QueryResult:
    query_id: str
    query: str
    variant: str
    context: str
    sources: list[dict[str, Any]]
    latency_ms: float
    deterministic: dict[str, Any] = field(default_factory=dict)
    error: str | None = None


# ---- Retrieval wrapper -------------------------------------------------------


def run_retrieval(query: str, variant_name: str, doc_id: str | None, user_id: str | None) -> tuple[str, list[dict], float]:
    """Run a single retrieval with the variant-appropriate env flags set."""
    variant = VARIANTS[variant_name]

    # Stage 3 hook: retrieval.py reads RAG_RERANK_ENABLED at call time.
    prior_flag = os.environ.get("RAG_RERANK_ENABLED")
    os.environ["RAG_RERANK_ENABLED"] = "1" if variant["rerank"] else "0"

    t0 = time.time()
    try:
        ctx, sources = retrieve_context_with_sources(
            query_text=query,
            user_id=user_id,
            doc_id=doc_id,
            index_name=variant["index_name"],
            k=HARNESS_K,
            max_chars=HARNESS_MAX_CHARS,
            min_score=HARNESS_MIN_SCORE,
            min_vector_score=HARNESS_MIN_VECTOR_SCORE,
        )
    finally:
        if prior_flag is None:
            os.environ.pop("RAG_RERANK_ENABLED", None)
        else:
            os.environ["RAG_RERANK_ENABLED"] = prior_flag

    elapsed_ms = (time.time() - t0) * 1000.0
    return ctx, sources, elapsed_ms


# ---- Scoring ----------------------------------------------------------------


def score_deterministic(context: str, sources: list[dict], expected: dict) -> dict[str, Any]:
    haystack = (context or "").lower()
    keywords: list[str] = expected.get("must_contain_keywords", [])
    found_keywords = [k for k in keywords if k.lower() in haystack]
    keyword_recall = len(found_keywords) / len(keywords) if keywords else 1.0

    expected_sections: list[str] = expected.get("must_cite_sections", [])
    retrieved_sections = [
        ((s.get("section") or "") + " " + (s.get("chapter") or "") + " " + (s.get("title") or "")).lower()
        for s in sources
    ]
    section_hits = []
    for sec in expected_sections:
        for cand in retrieved_sections:
            if sec.lower() in cand:
                section_hits.append(sec)
                break
    section_recall = len(section_hits) / len(expected_sections) if expected_sections else 1.0

    return {
        "keyword_recall": round(keyword_recall, 3),
        "found_keywords": found_keywords,
        "missing_keywords": [k for k in keywords if k not in found_keywords],
        "section_recall": round(section_recall, 3),
        "section_hits": section_hits,
        "missing_sections": [s for s in expected_sections if s not in section_hits],
        "n_sources": len(sources),
    }


# ---- Variant runner ----------------------------------------------------------


def run_variant(variant_name: str, golden: dict) -> list[QueryResult]:
    corpus = golden["corpus"]
    queries = golden["queries"]
    out: list[QueryResult] = []

    print(f"\n{'='*70}\nVARIANT: {variant_name}\n{'='*70}")
    for q in queries:
        qid = q["id"]
        query_text = q["query"]
        print(f"\n[{variant_name}] {qid}: {query_text[:80]}")

        try:
            ctx, sources, latency = run_retrieval(
                query=query_text,
                variant_name=variant_name,
                doc_id=corpus.get("doc_id"),
                user_id=corpus.get("user_id"),
            )
            det = score_deterministic(ctx, sources, q)
            print(f"   recall_kw={det['keyword_recall']:.2f}  recall_sec={det['section_recall']:.2f}  n_src={det['n_sources']}  {latency:.0f}ms")
            out.append(QueryResult(
                query_id=qid, query=query_text, variant=variant_name,
                context=ctx, sources=sources, latency_ms=latency,
                deterministic=det,
            ))
        except Exception as e:
            print(f"   ❌ error: {e}")
            out.append(QueryResult(
                query_id=qid, query=query_text, variant=variant_name,
                context="", sources=[], latency_ms=0.0, error=str(e),
            ))
    return out


# ---- Reporting ---------------------------------------------------------------


def aggregate(results: list[QueryResult]) -> dict[str, Any]:
    valid = [r for r in results if not r.error]
    if not valid:
        return {"n": 0}
    kw = [r.deterministic["keyword_recall"] for r in valid]
    sec = [r.deterministic["section_recall"] for r in valid]
    lat = [r.latency_ms for r in valid]

    return {
        "n": len(valid),
        "keyword_recall_mean": round(statistics.mean(kw), 3),
        "section_recall_mean": round(statistics.mean(sec), 3),
        "latency_p50_ms": round(statistics.median(lat), 1),
        "latency_p95_ms": round(sorted(lat)[max(0, int(len(lat) * 0.95) - 1)], 1),
        "latency_mean_ms": round(statistics.mean(lat), 1),
    }


def _full_excerpt(source: dict[str, Any], max_chars: int) -> str:
    """Use whatever the deepest text on the source is (excerpt, then fallback)."""
    text = source.get("excerpt") or ""
    return (text[:max_chars]).strip()


def write_reports(all_results: dict[str, list[QueryResult]], out_dir: Path) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    json_path = out_dir / f"rag_ab_{ts}.json"
    md_path = out_dir / f"rag_ab_{ts}.md"

    # ---- JSON: keep raw, structured, and verbose enough to re-analyze ----
    json_payload = {
        "timestamp": ts,
        "variants_summary": {v: aggregate(results) for v, results in all_results.items()},
        "by_query": {},
    }
    # Pivot: one entry per query_id with per-variant retrieval results.
    all_query_ids: list[str] = []
    seen = set()
    for results in all_results.values():
        for r in results:
            if r.query_id not in seen:
                seen.add(r.query_id)
                all_query_ids.append(r.query_id)

    for qid in all_query_ids:
        entry: dict[str, Any] = {"query": None, "by_variant": {}}
        for variant, results in all_results.items():
            r = next((x for x in results if x.query_id == qid), None)
            if r is None:
                continue
            entry["query"] = r.query
            entry["by_variant"][variant] = {
                "latency_ms": round(r.latency_ms, 1),
                "deterministic": r.deterministic,
                "n_sources": len(r.sources),
                "sources": [
                    {
                        "rank": i + 1,
                        "doc_id": s.get("doc_id"),
                        "section": s.get("section"),
                        "chapter": s.get("chapter"),
                        "page": s.get("page"),
                        "title": s.get("title"),
                        "excerpt": _full_excerpt(s, EXCERPT_CHARS_PER_SOURCE),
                    }
                    for i, s in enumerate(r.sources)
                ],
                "error": r.error,
            }
        json_payload["by_query"][qid] = entry
    json_path.write_text(json.dumps(json_payload, indent=2, default=str))

    # ---- Markdown: the analyst-friendly view ----
    lines: list[str] = []
    lines.append(f"# RAG A/B Harness — {ts}")
    lines.append("")
    lines.append("> No LLM judge: read the per-query side-by-side blocks below and score directly.")
    lines.append("")
    lines.append("## Summary")
    lines.append("")
    lines.append("| Variant | n | keyword_recall | section_recall | p50 ms | p95 ms |")
    lines.append("|---|---|---|---|---|---|")
    for variant, results in all_results.items():
        s = aggregate(results)
        lines.append(
            f"| {variant} | {s.get('n', 0)} | {s.get('keyword_recall_mean','-')} | "
            f"{s.get('section_recall_mean','-')} | "
            f"{s.get('latency_p50_ms','-')} | {s.get('latency_p95_ms','-')} |"
        )
    lines.append("")

    # Per-query deterministic-score grid (compact)
    variants = list(all_results.keys())
    lines.append("## Per-query scoreboard")
    lines.append("")
    header = "| query | " + " | ".join(f"{v} kw/sec/lat" for v in variants) + " |"
    sep = "|---|" + "|".join(["---"] * len(variants)) + "|"
    lines.append(header)
    lines.append(sep)
    for qid in all_query_ids:
        cells = [f"`{qid}`"]
        for v in variants:
            r = next((x for x in all_results[v] if x.query_id == qid), None)
            if r is None or r.error:
                cells.append("ERR")
                continue
            kw = r.deterministic.get("keyword_recall", "-")
            sec = r.deterministic.get("section_recall", "-")
            cells.append(f"{kw}/{sec}/{r.latency_ms:.0f}ms")
        lines.append("| " + " | ".join(cells) + " |")
    lines.append("")

    # Per-query side-by-side: query + each variant's top sources with excerpts.
    lines.append("## Per-query side-by-side")
    lines.append("")
    for qid in all_query_ids:
        first = next(
            (x for results in all_results.values() for x in results if x.query_id == qid),
            None,
        )
        if first is None:
            continue
        lines.append(f"### {qid}")
        lines.append(f"**Query:** `{first.query}`")
        lines.append("")
        for variant in variants:
            r = next((x for x in all_results[variant] if x.query_id == qid), None)
            if r is None:
                continue
            if r.error:
                lines.append(f"- **{variant}**: ERROR — {r.error[:120]}")
                continue
            kw = r.deterministic.get("keyword_recall", "-")
            sec = r.deterministic.get("section_recall", "-")
            missing_kw = r.deterministic.get("missing_keywords") or []
            missing_sec = r.deterministic.get("missing_sections") or []
            tag = []
            if missing_kw:
                tag.append(f"missing_kw={missing_kw}")
            if missing_sec:
                tag.append(f"missing_sec={missing_sec}")
            tag_str = f" ({', '.join(tag)})" if tag else ""
            lines.append(f"- **{variant}** — kw={kw} sec={sec} {r.latency_ms:.0f}ms{tag_str}")
            for i, s in enumerate(r.sources[:TOP_SOURCES_IN_DIFF], 1):
                section = s.get("section") or s.get("chapter") or s.get("title") or "?"
                excerpt = _full_excerpt(s, EXCERPT_CHARS_PER_SOURCE).replace("\n", " ")
                lines.append(f"   {i}. `{s.get('doc_id','?')}` p{s.get('page','?')} — **{section}**")
                if excerpt:
                    lines.append(f"      > {excerpt}")
        lines.append("")

    md_path.write_text("\n".join(lines))
    return json_path, md_path


# ---- Main --------------------------------------------------------------------


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--variant", default="baseline",
                        choices=list(VARIANTS.keys()) + ["all"])
    parser.add_argument("--out-dir", default=str(REPORTS_DIR))
    parser.add_argument("--golden", default=str(GOLDEN_PATH))
    args = parser.parse_args()

    golden = json.loads(Path(args.golden).read_text())

    variants = list(VARIANTS.keys()) if args.variant == "all" else [args.variant]

    all_results: dict[str, list[QueryResult]] = {}
    for v in variants:
        all_results[v] = run_variant(v, golden)

    json_path, md_path = write_reports(all_results, Path(args.out_dir))
    print("\n" + "=" * 70)
    print(f"Reports written:\n  - {md_path}\n  - {json_path}")
    print("=" * 70)


if __name__ == "__main__":
    main()
