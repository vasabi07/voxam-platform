"""Offline retrieval eval for the chat agent.

Question: when a student asks something about a document, does search put the page that holds the
answer near the top? This measures the retrieval step alone, with no answer model involved.

What it needs: the 8 evaluation documents already ingested in Neo4j under one user (see README),
OPENAI_API_KEY for query embeddings (text-embedding-3-small, about $0.00002 per query).

Run (from the python/ directory, with Neo4j reachable):
    uv run python -m evals.chat.retrieval_eval            # writes evals/chat/results/retrieval.json

Judging is by gold labels, not by a model: each question has gold pages written by a person who read
the source page. A retrieved block is relevant when its page range contains a gold page (grade 2) or
sits within one page of it (grade 1). Nothing here calls an LLM to grade anything.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import statistics
import sys
import time
import warnings
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional

warnings.filterwarnings("ignore")
import logging  # noqa: E402

logging.getLogger("neo4j").setLevel(logging.ERROR)   # Aura prints a deprecation notice for every fulltext query

from evals.chat import metrics as M  # noqa: E402

HERE = Path(__file__).parent
DATA = HERE / "data"
RESULTS = HERE / "results"
CACHE = HERE / ".cache"
USER_ID = os.environ.get("EVAL_USER_ID", "")
if not USER_ID:
    raise SystemExit("Set EVAL_USER_ID to the id of the test user that owns the eval documents (see README).")
AGENT_K, AGENT_MAX_CHARS = 5, 16000     # what agents/chat_tools.py passes to retrieve_context_with_sources
DEPTH = 30                              # candidates per leg: enough for a top 10 with the shipped factor of 3
KS = (1, 3, 5, 10)


# ---------------------------------------------------------------- data

def load_questions() -> List[dict]:
    return json.load(open(DATA / "questions.json"))


def load_paraphrases() -> Dict[str, str]:
    p = json.load(open(DATA / "paraphrases.json"))
    return {k: v for k, v in p.items() if not k.startswith("_")}


def add_typos(text: str, rng: random.Random, rate: float = 0.3) -> str:
    """Corrupt some longer words the way a fast typist would: swap two neighbours or drop a letter."""
    out = []
    for w in text.split(" "):
        core = [c for c in w if c.isalpha()]
        if len(core) >= 5 and rng.random() < rate:
            i = rng.randrange(1, len(w) - 2)
            if rng.random() < 0.5 and w[i].isalpha() and w[i + 1].isalpha():
                w = w[:i] + w[i + 1] + w[i] + w[i + 2:]
            elif w[i].isalpha():
                w = w[:i] + w[i + 1:]
        out.append(w)
    return " ".join(out)


# ---------------------------------------------------------------- neo4j access

def _pages(node: dict):
    ps = node.get("page_start") or node.get("page_number") or node.get("page_from")
    pe = node.get("page_end") or ps
    return ps, pe


def load_catalogue(driver) -> Dict[str, dict]:
    """block_id -> {doc_id, page_start, page_end, section, chars} for every block the user owns."""
    cat: Dict[str, dict] = {}
    with driver.session() as s:
        rows = s.run(
            "MATCH (u:User {id:$u})-[:UPLOADED]->(d:Document)-[:HAS_CONTENT_BLOCK]->(cb:ContentBlock) "
            "RETURN d.documentId AS doc_id, d.title AS title, cb {.*, embedding: null} AS node",
            u=USER_ID,
        )
        for r in rows:
            node = dict(r["node"])
            ps, pe = _pages(node)
            cat[node["block_id"]] = {
                "doc_id": r["doc_id"], "title": r["title"], "page_start": ps, "page_end": pe,
                "section": node.get("section_title"), "chars": len(node.get("text_content") or ""),
            }
    return cat


def grade_blocks(cat: Dict[str, dict], gold_doc: str, gold_pages: List[int]) -> Dict[str, int]:
    """Graded relevance of every block for one question (2 = holds a gold page, 1 = within one page)."""
    rel: Dict[str, int] = {}
    for bid, b in cat.items():
        g = 0
        if b["doc_id"] == gold_doc and b["page_start"] is not None:
            lo, hi = b["page_start"], b["page_end"] or b["page_start"]
            if any(lo <= p <= hi for p in gold_pages):
                g = 2
            elif any(lo - 1 <= p <= hi + 1 for p in gold_pages):
                g = 1
        rel[bid] = g
    return rel


class Embedder:
    """OpenAI query embeddings with a small on-disk cache, so reruns and the 3 search variants cost nothing."""

    def __init__(self):
        from ingestion_workflow import embed_text
        self._embed = embed_text
        CACHE.mkdir(exist_ok=True)
        self.path = CACHE / "query_embeddings.json"
        self.cache: Dict[str, List[float]] = json.load(open(self.path)) if self.path.exists() else {}
        self.live_ms: List[float] = []
        self.calls = 0

    def __call__(self, text: str) -> List[float]:
        key = hashlib.sha1(text.encode()).hexdigest()
        if key not in self.cache:
            t = time.perf_counter()
            self.cache[key] = self._embed(text)
            self.live_ms.append((time.perf_counter() - t) * 1000)
            self.calls += 1
        return self.cache[key]

    def save(self):
        json.dump(self.cache, open(self.path, "w"))


def run_legs(driver, query: str, qvec: List[float], doc_id: str) -> dict:
    """Run the vector leg and the keyword leg exactly as retrieval._search_user_blocks does, but keep both
    ranked lists so they can be scored alone and fused. Returns timings too."""
    import retrieval as R

    scope = {"user_id": USER_ID, "doc_id": doc_id or "", "chapter": "", "section": "", "content_type": ""}
    out: Dict[str, Any] = {}
    with driver.session() as s:
        t = time.perf_counter()
        vec = R._rows_to_hits(s.run(R.VECTOR_LEG_QUERY, qvec=qvec, min_vector_score=0.0, depth=DEPTH, **scope))
        out["vector_ms"] = (time.perf_counter() - t) * 1000
        # similarity of the best block, with no minimum score, to study "is there anything good here at all"
        raw = s.run(R.VECTOR_LEG_QUERY.replace("WHERE leg_score >= $min_vector_score", ""), qvec=qvec,
                    min_vector_score=0.0, depth=1, **scope).single()
        out["top_cosine"] = raw["leg_score"] if raw else 0.0
        kw: List[dict] = []
        t = time.perf_counter()
        kwq = R.sanitize_keyword_query(query)
        if kwq:
            try:
                kw = R._rows_to_hits(s.run(R.KEYWORD_LEG_QUERY, kw_query=kwq, overfetch=R.KEYWORD_OVERFETCH,
                                           depth=DEPTH, **scope))
            except Exception:
                kw = []
        out["keyword_ms"] = (time.perf_counter() - t) * 1000
    fused = R.fuse_rrf(vec, kw)
    out["vector"] = [h["node"]["block_id"] for h in vec]
    out["keyword"] = [h["node"]["block_id"] for h in kw]
    out["hybrid"] = [h["node"]["block_id"] for h in fused]
    out["top_rrf"] = fused[0]["score"] if fused else 0.0
    return out


# ---------------------------------------------------------------- scoring

def score_ranking(ranking: List[str], rel: Dict[str, int], cat: Dict[str, dict], gold_pages: List[int]) -> dict:
    row = {}
    strict = {b: (1 if g == 2 else 0) for b, g in rel.items()}
    for k in KS:
        row[f"hit@{k}"] = M.hit_at_k(ranking, rel, k)
        row[f"recall@{k}"] = M.recall_at_k(ranking, rel, k)
        row[f"precision@{k}"] = M.precision_at_k(ranking, rel, k)
        row[f"ndcg@{k}"] = M.ndcg_at_k(ranking, rel, k)
        row[f"ndcg_strict@{k}"] = M.ndcg_at_k(ranking, strict, k)   # only blocks holding a gold page count
        pages = [(cat[b]["page_start"], cat[b]["page_end"]) for b in ranking[:k] if b in cat]
        row[f"pagecov@{k}"] = M.page_coverage(pages, gold_pages)
    row["mrr"] = M.reciprocal_rank(ranking, rel)
    row["map"] = M.average_precision(ranking, rel)
    row["lenient_hit@5"] = M.hit_at_k(ranking, rel, 5, min_grade=1)
    return row


def summarise(rows: List[dict], keys: List[str]) -> dict:
    out = {"n": len(rows)}
    for k in keys:
        vals = [r[k] for r in rows if k in r]
        if not vals:
            continue
        mean, lo, hi = M.bootstrap_ci(vals)
        out[k] = {"mean": round(mean, 4), "ci95": [round(lo, 4), round(hi, 4)]}
    return out


METRIC_KEYS = ["hit@1", "hit@3", "hit@5", "hit@10", "recall@5", "precision@5", "mrr", "map", "ndcg@5", "ndcg@10",
               "ndcg_strict@5", "pagecov@5", "lenient_hit@5"]


# ---------------------------------------------------------------- main

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-context", action="store_true", help="skip the agent-parameter context run")
    args = ap.parse_args()

    sys.path.insert(0, str(HERE.parents[1]))
    from ingestion_workflow import get_neo4j_driver

    RESULTS.mkdir(exist_ok=True)
    driver = get_neo4j_driver()
    embed = Embedder()
    cat = load_catalogue(driver)
    docs = sorted({b["doc_id"] for b in cat.values()})
    print(f"catalogue: {len(cat)} blocks in {len(docs)} documents")

    questions = load_questions()
    answerable = [q for q in questions if q["gold_pages"]]
    refusals = [q for q in questions if not q["gold_pages"]]
    paraphrases = load_paraphrases()
    rng = random.Random(11)
    noisy = {q["id"]: add_typos(q["q"], rng) for q in answerable}

    # conditions: (name, text per question id, doc scope)
    conditions = {
        "original": ({q["id"]: q["q"] for q in answerable}, "doc"),
        "paraphrase": ({k: v for k, v in paraphrases.items()}, "doc"),
        "typos": (noisy, "doc"),
        "original_all_docs": ({q["id"]: q["q"] for q in answerable}, "all"),
    }
    qmap = {q["id"]: q for q in questions}
    raw_runs: Dict[str, Dict[str, dict]] = {}
    scored: Dict[str, Dict[str, List[dict]]] = {}      # condition -> variant -> rows
    per_question: Dict[str, Dict[str, dict]] = defaultdict(dict)

    for cname, (texts, scope) in conditions.items():
        raw_runs[cname] = {}
        scored[cname] = {"vector": [], "keyword": [], "hybrid": [], "random": []}
        for qid, text in texts.items():
            q = qmap[qid]
            qvec = embed(text)
            legs = run_legs(driver, text, qvec, q["doc_id"] if scope == "doc" else "")
            raw_runs[cname][qid] = legs
            rel = grade_blocks(cat, q["doc_id"], q["gold_pages"])
            for variant in ("vector", "keyword", "hybrid", "random"):
                if variant == "random":
                    # chance level: average over 100 shuffles of the blocks in scope (documents have only 7-41 blocks)
                    pool = [b for b, v in cat.items() if scope == "all" or v["doc_id"] == q["doc_id"]]
                    shuffles = []
                    for _ in range(100):
                        rng.shuffle(pool)
                        shuffles.append(score_ranking(list(pool), rel, cat, q["gold_pages"]))
                    row = {k: sum(x[k] for x in shuffles) / len(shuffles) for k in shuffles[0]}
                    ranking = []
                else:
                    ranking = legs[variant]
                    row = score_ranking(ranking, rel, cat, q["gold_pages"])
                row.update(id=qid, kind=q["kind"], doc=q["doc"])
                if scope == "all" and ranking and variant != "random":
                    row["doc_top1_ok"] = 1.0 if cat[ranking[0]]["doc_id"] == q["doc_id"] else 0.0
                    row["doc_top5_ok"] = sum(cat[b]["doc_id"] == q["doc_id"] for b in ranking[:5]) / min(5, len(ranking))
                scored[cname][variant].append(row)
                per_question[cname].setdefault(qid, {})[variant] = {
                    "hit@5": row["hit@5"], "mrr": row["mrr"], "ndcg@5": row["ndcg@5"]}
        print(f"  {cname}: {len(texts)} queries done")
    embed.save()

    # answerability: does the best score separate answerable from not-covered questions?
    ans_scores = {"top_cosine": [], "top_rrf": []}
    neg_scores = {"top_cosine": [], "top_rrf": []}
    for q in answerable + refusals:
        legs = run_legs(driver, q["q"], embed(q["q"]), q["doc_id"])
        bucket = ans_scores if q["gold_pages"] else neg_scores
        bucket["top_cosine"].append(legs["top_cosine"])
        bucket["top_rrf"].append(legs["top_rrf"])
    embed.save()
    answerability = {
        k: {"auc": round(M.auc(ans_scores[k], neg_scores[k]), 3),
            "answerable_median": round(statistics.median(ans_scores[k]), 4),
            "not_covered_median": round(statistics.median(neg_scores[k]), 4),
            "n_answerable": len(ans_scores[k]), "n_not_covered": len(neg_scores[k])}
        for k in ans_scores
    }

    # breakdowns for the shipped (hybrid) variant on the original questions
    by_kind, by_doc = defaultdict(list), defaultdict(list)
    for row in scored["original"]["hybrid"]:
        by_kind[row["kind"]].append(row)
        by_doc[row["doc"]].append(row)

    results: Dict[str, Any] = {
        "meta": {"blocks": len(cat), "documents": len(docs), "answerable_questions": len(answerable),
                 "not_covered_questions": len(refusals), "paraphrases": len(paraphrases),
                 "embedding_calls_live": embed.calls, "user_id_hash": hashlib.sha1(USER_ID.encode()).hexdigest()[:8],
                 "relevance": "grade 2 = block page range contains a gold page; grade 1 = within one page",
                 "ndcg_ideal": "computed over every block in the corpus for that question"},
        "conditions": {c: {v: summarise(rows, METRIC_KEYS + (["doc_top1_ok", "doc_top5_ok"] if c.endswith("all_docs") else []))
                           for v, rows in vs.items()} for c, vs in scored.items()},
        "by_kind_hybrid": {k: summarise(v, ["hit@5", "mrr", "ndcg@5", "pagecov@5"]) for k, v in sorted(by_kind.items())},
        "by_doc_hybrid": {k: summarise(v, ["hit@5", "mrr", "ndcg@5", "pagecov@5"]) for k, v in sorted(by_doc.items())},
        "answerability": answerability,
        "per_question": per_question,
    }

    # paired comparison hybrid vs the better single leg on the original questions
    hy = {r["id"]: r for r in scored["original"]["hybrid"]}
    for other in ("vector", "keyword"):
        ot = {r["id"]: r for r in scored["original"][other]}
        wins = sum(hy[i]["ndcg@5"] > ot[i]["ndcg@5"] for i in hy)
        losses = sum(hy[i]["ndcg@5"] < ot[i]["ndcg@5"] for i in hy)
        results.setdefault("hybrid_vs", {})[other] = {"hybrid_better": wins, "hybrid_worse": losses, "same": len(hy) - wins - losses}

    # misses of the shipped variant: which questions fail to put a gold page in the top 5
    results["misses_hybrid_hit@5"] = [
        {"id": r["id"], "kind": r["kind"], "mrr": round(r["mrr"], 3)} for r in scored["original"]["hybrid"] if r["hit@5"] == 0.0]

    # ---- the real function the agent calls, with the agent's parameters: what the answer model is given
    if not args.no_context:
        import retrieval as R
        ctx_rows, lat = [], []
        import contextlib
        import io
        for q in answerable:
            t = time.perf_counter()
            with contextlib.redirect_stdout(io.StringIO()):
                context, sources = R.retrieve_context_with_sources(
                    q["q"], user_id=USER_ID, doc_id=q["doc_id"], k=AGENT_K, max_chars=AGENT_MAX_CHARS)
            ms = (time.perf_counter() - t) * 1000
            pages = [(s["page"], s["page_end"]) for s in sources]
            gold = set(q["gold_pages"])
            lat.append(ms)
            ctx_rows.append({
                "id": q["id"], "kind": q["kind"], "ms": ms, "n_sources": len(sources), "chars": len(context),
                "gold_in_context": 1.0 if M.page_coverage(pages, gold) > 0 else 0.0,
                "gold_pages_covered": M.page_coverage(pages, gold),
                "source_precision": (sum(1 for p in pages if p[0] is not None and any(p[0] <= g <= (p[1] or p[0]) for g in gold)) / len(pages)) if pages else 0.0,
            })
        results["agent_context"] = {
            "params": {"k": AGENT_K, "max_chars": AGENT_MAX_CHARS},
            "summary": summarise(ctx_rows, ["gold_in_context", "gold_pages_covered", "source_precision", "n_sources", "chars"]),
            "latency_ms": {"p50": round(M.percentile(lat, 50)), "p90": round(M.percentile(lat, 90)),
                           "p95": round(M.percentile(lat, 95)), "max": round(max(lat)), "n": len(lat)},
            "not_found": [r["id"] for r in ctx_rows if r["gold_in_context"] == 0.0],
        }
        # not-covered questions: how much the agent is handed anyway (it must then decide to abstain)
        neg = []
        for q in refusals:
            with contextlib.redirect_stdout(io.StringIO()):
                context, sources = R.retrieve_context_with_sources(q["q"], user_id=USER_ID, doc_id=q["doc_id"],
                                                                   k=AGENT_K, max_chars=AGENT_MAX_CHARS)
            neg.append({"id": q["id"], "n_sources": len(sources), "chars": len(context)})
        results["agent_context"]["not_covered_context"] = neg

    live = embed.live_ms
    results["embedding_latency_ms"] = ({"p50": round(M.percentile(live, 50)), "p95": round(M.percentile(live, 95)), "n": len(live)}
                                       if live else "all embeddings were cached")
    stage = [(r["vector_ms"], r["keyword_ms"]) for r in raw_runs["original"].values()]
    results["neo4j_leg_latency_ms"] = {
        "vector_p50": round(M.percentile([a for a, _ in stage], 50)), "vector_p95": round(M.percentile([a for a, _ in stage], 95)),
        "keyword_p50": round(M.percentile([b for _, b in stage], 50)), "keyword_p95": round(M.percentile([b for _, b in stage], 95)),
    }

    out = RESULTS / "retrieval.json"
    json.dump(results, open(out, "w"), indent=1, default=str)
    print_report(results)
    print(f"\nwrote {out}")


def print_report(r: dict) -> None:
    def line(label, s):
        cells = " ".join(f"{s[k]['mean']:.3f}" if k in s else "  -  " for k in METRIC_KEYS)
        print(f"{label:<34} n={s['n']:<4} {cells}")
    print("\n" + " " * 43 + " ".join(f"{k:<5}"[:5] for k in METRIC_KEYS))
    for cname, variants in r["conditions"].items():
        for v, s in variants.items():
            line(f"{cname} / {v}", s)
    print("\nanswerability:", json.dumps(r["answerability"]))
    if "agent_context" in r:
        print("agent context:", json.dumps(r["agent_context"]["summary"]), json.dumps(r["agent_context"]["latency_ms"]))


if __name__ == "__main__":
    main()
