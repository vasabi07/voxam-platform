"""Turn the raw agent runs plus the hand grades into the numbers for the report.

  python -m evals.chat.agent_report            # reads results/agent_runs.jsonl, results/agent_followups.jsonl, data/grades.json
                                               # writes results/agent_summary.json and prints it

All grades come from data/grades.json (made by reading the answers). Nothing here calls a model.
"""

from __future__ import annotations

import json
import statistics
from collections import Counter, defaultdict
from pathlib import Path

from evals.chat import metrics as M

HERE = Path(__file__).parent
R = HERE / "results"


def lat(vals):
    vals = [v for v in vals if v is not None]
    return {"n": len(vals), "p50": round(M.percentile(vals, 50), 2), "p90": round(M.percentile(vals, 90), 2),
            "p95": round(M.percentile(vals, 95), 2), "max": round(max(vals), 2), "mean": round(statistics.mean(vals), 2)}


def rate(flags):
    mean, lo, hi = M.bootstrap_ci([1.0 if f else 0.0 for f in flags])
    return {"n": len(flags), "k": int(sum(flags)), "rate": round(mean, 4), "ci95": [round(lo, 4), round(hi, 4)]}


def main() -> None:
    runs = [json.loads(l) for l in open(R / "agent_runs.jsonl")]
    grades = json.load(open(HERE / "data" / "grades.json")) if (HERE / "data" / "grades.json").exists() else {}
    g = {k: v for k, v in grades.items() if not k.startswith("_")}
    ans = [r for r in runs if r["gold_pages"]]
    neg = [r for r in runs if not r["gold_pages"]]
    out: dict = {"n_runs": len(runs), "answerable": len(ans), "not_covered": len(neg)}

    # --- answer quality (hand graded)
    graded = [r for r in ans if r["id"] in g]
    if graded:
        out["answer_quality"] = {
            "graded": len(graded),
            "correct": rate([g[r["id"]] == "C" for r in graded]),
            "partial": sum(g[r["id"]] == "P" for r in graded),
            "wrong": sum(g[r["id"]] == "W" for r in graded),
            "wrong_ids": sorted(r["id"] for r in graded if g[r["id"]] == "W"),
            "partial_ids": sorted(r["id"] for r in graded if g[r["id"]] == "P"),
        }
        by_doc = defaultdict(list)
        by_kind = defaultdict(list)
        for r in graded:
            by_doc[r["doc"]].append(g[r["id"]] == "C")
            by_kind[r["kind"]].append(g[r["id"]] == "C")
        out["answer_quality"]["by_doc"] = {k: rate(v) for k, v in sorted(by_doc.items())}
        out["answer_quality"]["by_kind"] = {k: rate(v) for k, v in sorted(by_kind.items())}
    gneg = [r for r in neg if r["id"] in g]
    if gneg:
        out["abstention"] = {**rate([g[r["id"]] == "A" for r in gneg]), "answered_anyway": sorted(r["id"] for r in gneg if g[r["id"]] != "A")}

    # --- citations (mechanical, from the pages the agent was handed and cited)
    cit = []
    for r in ans:
        gold = set(r["gold_pages"])
        pages = [tuple(p) for p in r["cited_pages"] if p and p[0] is not None]
        got = M.page_coverage(pages, gold)
        prec = (sum(1 for p in pages if any(p[0] <= x <= (p[1] or p[0]) for x in gold)) / len(pages)) if pages else 0.0
        cit.append({"cov": got, "hit": got > 0, "prec": prec, "n": len(pages)})
    out["citations"] = {
        "gold_page_in_sources": rate([c["hit"] for c in cit]),
        "gold_pages_covered_mean": round(statistics.mean(c["cov"] for c in cit), 4),
        "source_precision_mean": round(statistics.mean(c["prec"] for c in cit), 4),
        "sources_per_answer_mean": round(statistics.mean(c["n"] for c in cit), 2),
    }

    # --- routing and call count
    out["llm_calls_per_turn"] = dict(sorted(Counter(r["llm_calls"] for r in runs).items()))
    out["tool_use"] = dict(Counter(tuple(r["tool_names"]) and ",".join(r["tool_names"]) or "none" for r in runs))
    comp = [r for r in ans if r["kind"] == "compare"]
    out["compare_used_concept_search"] = {"n": len(comp), "k": sum("search_documents_concept" in r["tool_names"] for r in comp)}
    out["found_nothing_turns"] = sum(r["found_nothing"] for r in runs)

    # --- latency
    out["latency_s"] = {
        "first_word": lat([r["first_word_s"] for r in runs]),
        "total": lat([r["total_s"] for r in runs]),
        "first_search_tool": lat([r["tools"][0]["end"] - r["tools"][0]["start"] for r in runs if r["tools"] and r["tools"][0].get("end") is not None]),
        "first_word_by_llm_calls": {str(k): lat([r["first_word_s"] for r in runs if r["llm_calls"] == k]) for k in sorted({r["llm_calls"] for r in runs})},
        "first_word_by_kind": {k: lat([r["first_word_s"] for r in runs if r["kind"] == k]) for k in sorted({r["kind"] for r in runs}) if sum(1 for r in runs if r["kind"] == k) >= 5},
        "first_word_by_doc": {k: lat([r["first_word_s"] for r in runs if r["doc"] == k]) for k in sorted({r["doc"] for r in runs})},
    }
    out["latency_s"]["first_word_under_3s"] = rate([(r["first_word_s"] or 99) <= 3.0 for r in runs])
    out["latency_s"]["first_word_over_5s"] = sum((r["first_word_s"] or 99) > 5.0 for r in runs)

    # --- cost and cache
    tin = sum(r["tokens_in"] for r in runs)
    out["cost"] = {
        "total_usd": round(sum(r["cost_usd"] for r in runs), 4),
        "per_turn_usd": round(statistics.mean(r["cost_usd"] for r in runs), 5),
        "per_turn_p95_usd": round(M.percentile([r["cost_usd"] for r in runs], 95), 5),
        "input_tokens_per_turn": round(tin / len(runs)),
        "output_tokens_per_turn": round(sum(r["tokens_out"] for r in runs) / len(runs)),
        "prompt_cache_hit_share": round(sum(r["tokens_cached"] for r in runs) / tin, 3) if tin else None,
    }

    # --- follow-up conversations
    fp = R / "agent_followups.jsonl"
    if fp.exists():
        fu = [json.loads(l) for l in open(fp)]
        out["followups"] = {
            "n": len(fu),
            "turn1_first_word": lat([f["turn1"]["first_word_s"] for f in fu]),
            "turn2_first_word": lat([f["turn2"]["first_word_s"] for f in fu]),
            "turn2_llm_calls": dict(Counter(f["turn2"]["llm_calls"] for f in fu)),
            "turn2_searched": sum(bool(f["turn2"]["tool_names"]) for f in fu),
            "turn2_graded": rate([g.get(f"{f['id']}") == "C" for f in fu if f["id"] in g]) if any(f["id"] in g for f in fu) else None,
            "cost_usd": round(sum(f["cost_usd"] for f in fu), 4),
        }
    json.dump(out, open(R / "agent_summary.json", "w"), indent=1)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
