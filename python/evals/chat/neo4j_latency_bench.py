"""Where does the time go when the chat search talks to Neo4j? A benchmark that calls no paid API.

Query vectors come from the on-disk cache of earlier query embeddings (evals/chat/.cache/query_embeddings.json); a
question whose vector is not cached is skipped, never embedded. Every query is timed twice: by the client (wall time,
what the agent waits) and by the server (Neo4j's own `result_consumed_after`). The gap between the two is network and
driver time. The size of each response is measured too.

Experiments (each repeated over several questions; run it more than once, at different times):
  payload   the two search legs as the app runs them (whole blocks back) against the same legs returning only ids and
            scores; same server work, different amount of data on the wire
  bulk      plain text downloads of about 100 KB and 500 KB, to get the bytes per second of the link
  ping      RETURN 1, the bare round trip
  routing   the same small and large queries over neo4j+s (routing) and over a direct bolt+s connection (--direct)

  python -m evals.chat.neo4j_latency_bench [--direct] [--label host] [--out results/neo4j_bench.jsonl]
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
IDS_VECTOR = R.VECTOR_LEG_QUERY.replace("RETURN cb {.*, embedding: null} AS node,", "RETURN cb.block_id AS id,")
IDS_KEYWORD = R.KEYWORD_LEG_QUERY.replace("RETURN cb {.*, embedding: null} AS node,", "RETURN cb.block_id AS id,")
BULK = ("MATCH (:User {id:$u})-[:UPLOADED]->(:Document)-[:HAS_CONTENT_BLOCK]->(cb:ContentBlock) "
        "RETURN cb.text_content AS t ORDER BY cb.block_id LIMIT $n")


def load_vectors(limit: int) -> list[tuple[str, list[float]]]:
    cache = json.load(open(HERE / ".cache" / "query_embeddings.json"))
    qs = json.load(open(HERE / "data" / "questions_general.json"))["questions"]
    out = []
    for q in qs:
        v = cache.get(hashlib.sha1(q["q"].encode()).hexdigest())
        if v:
            out.append((q["q"], v))
        if len(out) >= limit:
            break
    if not out:
        raise SystemExit("No cached query vectors found; this benchmark never calls the embedding API.")
    return out


def timed(driver, query, **params):
    t = time.perf_counter()
    with driver.session() as s:
        res = s.run(query, **params)
        rows = [r.data() for r in res]
        summ = res.consume()
    wall = (time.perf_counter() - t) * 1000
    size = len(json.dumps(rows, default=str).encode())
    return {"wall_ms": round(wall), "server_ms": summ.result_consumed_after, "bytes": size, "rows": len(rows)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--direct", default="", help="bolt+s://host:7687 to compare a direct connection")
    ap.add_argument("--label", default=os.uname().nodename)
    ap.add_argument("--n", type=int, default=8)
    ap.add_argument("--gap", type=float, default=2.0)
    ap.add_argument("--out", default=str(HERE / "results" / "neo4j_bench.jsonl"))
    args = ap.parse_args()
    auth = ((os.environ.get("NEO4J_USER") or os.environ.get("NEO4J_USERNAME") or "").strip(), os.environ["NEO4J_PASSWORD"].strip())
    targets = [("routing", os.environ["NEO4J_URI"].strip())] + ([("direct", args.direct)] if args.direct else [])
    vecs = load_vectors(args.n)
    out = open(args.out, "a")
    for name, uri in targets:
        d = GraphDatabase.driver(uri, auth=auth)
        timed(d, "RETURN 1")                                            # open the connection
        for i, (q, v) in enumerate(vecs):
            time.sleep(args.gap)
            kw = R.sanitize_keyword_query(q)
            rec = {"at": time.time(), "label": args.label, "conn": name, "q": q,
                   "ping": timed(d, "RETURN 1"),
                   "vector_full": timed(d, R.VECTOR_LEG_QUERY, qvec=v, min_vector_score=0.0, depth=15, **SCOPE),
                   "vector_ids": timed(d, IDS_VECTOR, qvec=v, min_vector_score=0.0, depth=15, **SCOPE),
                   "keyword_full": timed(d, R.KEYWORD_LEG_QUERY, kw_query=kw, overfetch=200, depth=15, **SCOPE),
                   "keyword_ids": timed(d, IDS_KEYWORD, kw_query=kw, overfetch=200, depth=15, **SCOPE)}
            if i % 4 == 0:
                rec["bulk_100k"] = timed(d, BULK, u=U, n=25)
                rec["bulk_500k"] = timed(d, BULK, u=U, n=120)
            out.write(json.dumps(rec) + "\n")
            out.flush()
            vf, vi, kf = rec["vector_full"], rec["vector_ids"], rec["keyword_full"]
            print(f"{args.label:8s} {name:7s} ping {rec['ping']['wall_ms']:5d} | vector full {vf['wall_ms']:6d} ms "
                  f"({vf['bytes'] // 1024} KB, server {vf['server_ms']} ms) ids {vi['wall_ms']:5d} ms ({vi['bytes'] // 1024} KB) | "
                  f"keyword full {kf['wall_ms']:6d} ms ({kf['bytes'] // 1024} KB) ids {rec['keyword_ids']['wall_ms']:5d} ms"
                  + (f" | bulk 100K {rec['bulk_100k']['wall_ms']} ms, 500K {rec['bulk_500k']['wall_ms']} ms ({rec['bulk_500k']['bytes'] // 1024} KB)" if "bulk_100k" in rec else ""),
                  flush=True)
        d.close()


if __name__ == "__main__":
    main()
