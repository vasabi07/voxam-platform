"""Retrieval alone, with NO document attached: does search find the right chunk among all of a student's documents?

The 154 original questions were scored with the question's own document attached (search is limited to it). Here the
same hybrid search runs over every document the user owns (21 now: the 8 original documents, 8 physics chapters,
5 neighbour chapters), so a physics question competes with nine physics chapters, a twin copy of one of them, and
neighbouring-class chapters on the same topic. No model is involved: gold is (document, pages) written by hand.

For each question it records where the first gold block sits in the fused ranking, hit@1/3/5/10, and, for questions
whose answer is in two documents (the twin copies), how many of the top 5 slots are taken by the twin of a block
already shown. It also reports where the top 5 went (right document, a sibling chapter of the same book, or elsewhere).

  docker exec -e EVAL_USER_ID=... -w /app python-api-1 /app/.venv/bin/python -m evals.chat.general_retrieval_eval \\
      [--questions data/questions_general.json | data/questions.json] [--out general_retrieval_new.json]

Cost: one query embedding per question, about $0.00002 each (cached on disk).
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[1]))

from evals.chat import metrics as M  # noqa: E402
from evals.chat import retrieval_eval as RE  # noqa: E402

NEW_TWIN = "ncert_xii_physics_current_electricity"
OLD_TWIN = "8b9d0d67-0f55-47e1-83f9-f95d0ae35d4a"
TWIN_IDS = {NEW_TWIN, OLD_TWIN}
PHYSICS_PREFIX = "ncert_xii_physics_"


def gold_of(q: dict) -> list[dict]:
    if q.get("gold"):
        return q["gold"]
    if not q.get("gold_pages"):
        return []
    gold = [{"doc_id": q["doc_id"], "pages": q["gold_pages"]}]
    if q["doc_id"] == OLD_TWIN:        # the same chapter is in the account twice; either copy answers the question
        gold.append({"doc_id": NEW_TWIN, "pages": q["gold_pages"]})
    return gold


def is_gold(block: dict, gold: list[dict]) -> int:
    """2 = block holds a gold page of a gold document, 1 = within one page, 0 = no."""
    best = 0
    lo, hi = block["page_start"], block["page_end"] or block["page_start"]
    if lo is None:
        return 0
    for g in gold:
        if block["doc_id"] != g["doc_id"]:
            continue
        if any(lo <= p <= hi for p in g["pages"]):
            return 2
        if any(lo - 1 <= p <= hi + 1 for p in g["pages"]):
            best = 1
    return best


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--questions", default=str(RE.DATA / "questions_general.json"))
    ap.add_argument("--out", default="general_retrieval_new.json")
    args = ap.parse_args()
    qs = json.load(open(args.questions))
    qs = qs["questions"] if isinstance(qs, dict) else qs
    from neo4j import GraphDatabase
    import os
    driver = GraphDatabase.driver(os.environ["NEO4J_URI"], auth=(os.environ.get("NEO4J_USER") or os.environ.get("NEO4J_USERNAME"),
                                                                 os.environ["NEO4J_PASSWORD"]))
    cat = RE.load_catalogue(driver)
    emb = RE.Embedder()
    rows = []
    for q in qs:
        gold = gold_of(q)
        legs = RE.run_legs(driver, q["q"], emb(q["q"]), "")           # "" = no document attached
        ranking = legs["hybrid"]
        rel = {b: is_gold(cat[b], gold) for b in ranking if b in cat}
        first = next((i + 1 for i, b in enumerate(ranking) if rel.get(b) == 2), None)
        top5 = ranking[:5]
        strict = {b: int(g == 2) for b, g in rel.items()}
        row = {"id": q["id"], "kind": q["kind"], "answerable": bool(gold), "first_gold_rank": first,
               "precision@5": M.precision_at_k(ranking, strict, 5, min_grade=1), "ndcg@5": M.ndcg_at_k(ranking, strict, 5),
               "top_cosine": round(legs["top_cosine"], 3),
               **{f"hit@{k}": int(any(rel.get(b) == 2 for b in ranking[:k])) for k in (1, 3, 5, 10)},
               "top5_docs": [cat[b]["title"] for b in top5 if b in cat],
               "top5_pages": [[cat[b]["page_start"], cat[b]["page_end"]] for b in top5 if b in cat]}
        gold_docs = {g["doc_id"] for g in gold}
        if gold:
            top5_ids = [cat[b]["doc_id"] for b in top5 if b in cat]
            row["top5_in_gold_doc"] = sum(d in gold_docs for d in top5_ids)
            row["top5_other_physics"] = sum(1 for d in top5_ids if d.startswith(PHYSICS_PREFIX) and d not in gold_docs)
            if gold_docs & TWIN_IDS:
                # twin slot waste: top-5 blocks that are the second copy of a section already shown
                secs = [(cat[b]["section"] or "").strip().lower() for b in top5 if b in cat and cat[b]["doc_id"] in TWIN_IDS]
                row["twin_blocks_in_top5"] = len(secs)
                row["twin_duplicate_sections"] = len(secs) - len(set(secs))
        rows.append(row)
    emb.save()

    ans = [r for r in rows if r["answerable"]]
    summary = {"n": len(rows), "answerable": len(ans)}
    for k in (1, 3, 5, 10):
        summary[f"hit@{k}"] = round(sum(r[f"hit@{k}"] for r in ans) / len(ans), 4) if ans else None
    summary["precision@5"] = round(sum(r["precision@5"] for r in ans) / len(ans), 4) if ans else None
    summary["ndcg@5"] = round(sum(r["ndcg@5"] for r in ans) / len(ans), 4) if ans else None
    summary["median_first_gold_rank"] = sorted(r["first_gold_rank"] or 99 for r in ans)[len(ans) // 2] if ans else None
    by_kind: dict = {}
    for r in ans:
        by_kind.setdefault(r["kind"], []).append(r)
    summary["by_kind"] = {k: {"n": len(v), "hit@1": round(sum(x["hit@1"] for x in v) / len(v), 3),
                              "ndcg@5": round(sum(x["ndcg@5"] for x in v) / len(v), 3), "hit@5": round(sum(x["hit@5"] for x in v) / len(v), 3)} for k, v in sorted(by_kind.items())}
    twins = [r for r in ans if "twin_blocks_in_top5" in r]
    if twins:
        summary["twin"] = {"n": len(twins),
                           "mean_twin_blocks_in_top5": round(sum(r["twin_blocks_in_top5"] for r in twins) / len(twins), 2),
                           "mean_duplicate_sections_in_top5": round(sum(r["twin_duplicate_sections"] for r in twins) / len(twins), 2)}
    summary["top5_share_in_gold_doc"] = round(sum(r["top5_in_gold_doc"] for r in ans) / (5 * len(ans)), 3) if ans else None
    summary["top5_share_other_physics_chapter"] = round(sum(r["top5_other_physics"] for r in ans) / (5 * len(ans)), 3) if ans else None
    out = {"summary": summary, "rows": rows}
    RE.RESULTS.mkdir(exist_ok=True)
    json.dump(out, open(RE.RESULTS / args.out, "w"), indent=1)
    print(json.dumps(summary, indent=1))
    print(f"wrote results/{args.out}")


if __name__ == "__main__":
    main()
