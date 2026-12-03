"""The current search against a lean one, on the same questions, taking turns. No paid API.

current  what retrieval.py does today: vector leg and keyword leg, each sending back 15 whole blocks (about 300 KB
         each), fused in Python, then one query per matched section for the sibling text
lean     one query runs both legs inside Neo4j and sends back only block ids and scores (a few KB); Python fuses them
         with the same RRF; a second query fetches the text of the top 5 blocks and their section siblings

The ranking is the same (same legs, same RRF); only what travels over the network and the number of round trips change.
Query vectors come from the saved cache; uncached questions are skipped.

  python -m evals.chat.search_shape_bench [--rounds 2] [--gap 10] [--label docker]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import statistics as st
import sys
import time
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[1]))
try:
    from dotenv import load_dotenv
    load_dotenv(HERE.parents[1] / ".env")
except Exception:
    pass
from neo4j import GraphDatabase  # noqa: E402

import retrieval as R  # noqa: E402

U = os.environ.get("EVAL_USER_ID") or "00000000-0000-4000-8000-000000000008"
SCOPE = {"user_id": U, "doc_id": "", "chapter": "", "section": "", "content_type": ""}
K, DEPTH = 5, 15

LEAN_LEGS = """
CALL {
  MATCH (u:User {id: $user_id})-[:UPLOADED]->(d:Document)-[:HAS_CONTENT_BLOCK]->(cb:ContentBlock)
  WHERE ($doc_id = '' OR d.documentId = $doc_id)
  WITH cb, vector.similarity.cosine(cb.embedding, $qvec) AS s
  WHERE s >= $min_vector_score
  RETURN collect(cb.block_id)[..$depth] AS vec_ids, collect(s)[..$depth] AS vec_scores
  ORDER BY 1
}
CALL {
  CALL db.index.fulltext.queryNodes('contentBlockFulltextIdx', $kw_query, {limit: $overfetch}) YIELD node AS cb, score
  MATCH (u:User {id: $user_id})-[:UPLOADED]->(d:Document)-[:HAS_CONTENT_BLOCK]->(cb)
  WHERE ($doc_id = '' OR d.documentId = $doc_id)
  WITH cb, score ORDER BY score DESC LIMIT $depth
  RETURN collect(cb.block_id) AS kw_ids
}
RETURN vec_ids, kw_ids
"""
# collect() keeps input order, so sort the vector candidates first
LEAN_LEGS = LEAN_LEGS.replace("WITH cb, vector.similarity.cosine(cb.embedding, $qvec) AS s\n  WHERE s >= $min_vector_score\n",
                              "WITH cb, vector.similarity.cosine(cb.embedding, $qvec) AS s\n  WHERE s >= $min_vector_score\n  WITH cb, s ORDER BY s DESC\n").replace("\n  ORDER BY 1", "")

LEAN_FETCH = """
UNWIND $ids AS bid
MATCH (d:Document)-[:HAS_CONTENT_BLOCK]->(cb:ContentBlock {block_id: bid})
OPTIONAL MATCH (s:Section {doc_id: d.documentId, title: cb.section_title})-[:CONTAINS]->(sib:ContentBlock)
WITH bid, cb, d, sib ORDER BY sib.chunk_index
RETURN bid, cb {.block_id, .page_start, .page_end, .section_title, .chapter_title, .content_type, .combined_context, .text_content} AS node,
       d.documentId AS doc_id, d.title AS doc_title, collect(sib.text_content) AS siblings
"""


def vectors(limit):
    cache = json.load(open(HERE / ".cache" / "query_embeddings.json"))
    qs = json.load(open(HERE / "data" / "questions_general.json"))["questions"]
    out = [(q["q"], cache[h]) for q in qs if (h := hashlib.sha1(q["q"].encode()).hexdigest()) in cache]
    return out[:limit]


def size(obj):
    return len(json.dumps(obj, default=str).encode())


def current(d, q, v):
    t = time.perf_counter(); nbytes = 0; trips = 0
    with d.session() as s:
        vec = [r.data() for r in s.run(R.VECTOR_LEG_QUERY, qvec=v, min_vector_score=0.6, depth=DEPTH, **SCOPE)]
        kw = [r.data() for r in s.run(R.KEYWORD_LEG_QUERY, kw_query=R.sanitize_keyword_query(q), overfetch=200, depth=DEPTH, **SCOPE)]
    trips += 2; nbytes += size(vec) + size(kw)
    fused = R.fuse_rrf(R._rows_to_hits([_rec(x) for x in vec]), R._rows_to_hits([_rec(x) for x in kw]))[:K]
    sections = {(h["doc_id"], h["node"].get("section_title")) for h in fused if h["node"].get("section_title")}
    with d.session() as s:
        for doc_id, title in sections:
            rows = [r.data() for r in s.run("MATCH (s:Section {doc_id: $doc_id, title: $t})-[:CONTAINS]->(cb:ContentBlock) "
                                            "RETURN cb.text_content AS text ORDER BY cb.chunk_index", doc_id=doc_id, t=title)]
            trips += 1; nbytes += size(rows)
    return (time.perf_counter() - t) * 1000, nbytes, trips, [h["node"]["block_id"] for h in fused]


class _rec(dict):
    """Lets fuse_rrf's helper read a plain dict like a record."""
    def __getitem__(self, k):
        return dict.get(self, k)


def lean(d, q, v):
    t = time.perf_counter()
    with d.session() as s:
        r = s.run(LEAN_LEGS, qvec=v, min_vector_score=0.6, depth=DEPTH, kw_query=R.sanitize_keyword_query(q) or "x", overfetch=200, **SCOPE).single()
        vec_ids, kw_ids = r["vec_ids"], r["kw_ids"]
        fused = R.fuse_rrf([{"node": {"block_id": b}} for b in vec_ids], [{"node": {"block_id": b}} for b in kw_ids])[:K]
        ids = [h["node"]["block_id"] for h in fused]
        rows = [x.data() for x in s.run(LEAN_FETCH, ids=ids)]
    nbytes = size(vec_ids) + size(kw_ids) + size(rows)
    return (time.perf_counter() - t) * 1000, nbytes, 2, ids


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rounds", type=int, default=2)
    ap.add_argument("--gap", type=float, default=10.0)
    ap.add_argument("--n", type=int, default=10)
    ap.add_argument("--label", default=os.uname().nodename)
    ap.add_argument("--out", default=str(HERE / "results" / "search_shape_bench.jsonl"))
    a = ap.parse_args()
    d = GraphDatabase.driver(os.environ["NEO4J_URI"].strip(), auth=((os.environ.get("NEO4J_USER") or "").strip(), os.environ["NEO4J_PASSWORD"].strip()))
    with d.session() as s:
        s.run("RETURN 1").consume()
    out = open(a.out, "a")
    res = {"current": [], "lean": []}
    same = 0
    n = 0
    for rnd in range(a.rounds):
        for i, (q, v) in enumerate(vectors(a.n)):
            order = ["current", "lean"] if (i + rnd) % 2 == 0 else ["lean", "current"]
            got = {}
            for name in order:
                time.sleep(a.gap)
                ms, nbytes, trips, ids = (current if name == "current" else lean)(d, q, v)
                got[name] = ids
                res[name].append(ms)
                out.write(json.dumps({"at": time.time(), "label": a.label, "shape": name, "q": q, "ms": round(ms), "bytes": nbytes, "trips": trips}) + "\n")
                out.flush()
                print(f"{a.label:7s} round {rnd + 1} {name:7s} {ms:7.0f} ms  {nbytes // 1024:4d} KB  {trips} round trips  {q[:40]}", flush=True)
            n += 1
            same += set(got["current"]) == set(got["lean"])
    for name, v in res.items():
        print(f"{a.label}: {name:7s} median {st.median(v):.0f} ms, p90 {sorted(v)[int(.9 * len(v))]:.0f} ms, max {max(v):.0f} ms over {len(v)} searches")
    print(f"same top-{K} blocks in both shapes: {same} of {n}")


if __name__ == "__main__":
    main()
