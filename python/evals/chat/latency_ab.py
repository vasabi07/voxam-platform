"""Clean latency comparison for general chat: does running the search before the model's first call help?

Variant "off": today's behaviour (with no document attached the model decides whether to search). Variant "on":
CHAT_SEARCH_FIRST_GENERAL=1 (the search runs in code first, like it already does when a document is attached). Variant
"concise": "on" plus CHAT_CONCISE=1 (an answer-length instruction, because an answer streams at about 75 tokens a second).
The same questions go through every variant, the order rotated per question so a slow minute on the network hits all of them,
with nothing else running. Questions: documents questions (from the general-chat sets) and questions that need no
document (so the cost of a search nobody needed shows up too).

It records first word (question sent to the first answer token), total, the time before the model's first call (the search
step), model calls, tools, cost, the answer, and the sources. Connection probes (a trivial Neo4j query, a query embedding, a
one-token OpenAI call) run before and after. If LANGSMITH_TRACING is on, every turn is also traced (thread id starts with
latab-off- or latab-on-). Nothing here judges answers; they are read afterwards.

  docker exec --env-file <langsmith env> -e EVAL_USER_ID=... -w /app python-api-1 /app/.venv/bin/python -m evals.chat.latency_ab
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import statistics as st
import sys
import time
import uuid
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[1]))

from evals.chat.agent_eval import ask  # noqa: E402  (also bypasses billing and turns on usage counts)
from agents import chat_agent as ca  # noqa: E402

USER_ID = os.environ["EVAL_USER_ID"]
NONDOC = [
    "What is the capital of Australia?", "Write a haiku about rain.", "Explain recursion in programming in two sentences.",
    "How do vaccines train the immune system?",
]


def probes() -> dict:
    """Round trips to the three services every turn depends on, median of a few tries, in milliseconds."""
    from neo4j import GraphDatabase
    from ingestion_workflow import embed_text
    import httpx
    out = {}
    d = GraphDatabase.driver(os.environ["NEO4J_URI"], auth=(os.environ.get("NEO4J_USER") or os.environ.get("NEO4J_USERNAME"), os.environ["NEO4J_PASSWORD"]))
    ts = []
    with d.session() as s:
        for _ in range(5):
            t = time.perf_counter()
            s.run("RETURN 1").consume()
            ts.append((time.perf_counter() - t) * 1000)
    out["neo4j_return1_ms"] = round(st.median(ts))
    ts = []
    for i in range(3):
        t = time.perf_counter()
        embed_text(f"connection probe {i} {uuid.uuid4().hex[:6]}")
        ts.append((time.perf_counter() - t) * 1000)
    out["embedding_ms"] = round(st.median(ts))
    ts = []
    for _ in range(3):
        t = time.perf_counter()
        httpx.post("https://api.openai.com/v1/chat/completions", headers={"Authorization": "Bearer " + os.environ["OPENAI_API_KEY"]},
                   json={"model": "gpt-4.1-mini", "messages": [{"role": "user", "content": "hi"}], "max_tokens": 1}, timeout=30)
        ts.append((time.perf_counter() - t) * 1000)
    out["openai_1_token_ms"] = round(st.median(ts))
    return out


def pick_questions(n_doc: int, seed: int) -> list[dict]:
    rng = random.Random(seed)
    new = [q for q in json.load(open(HERE / "data" / "questions_general.json"))["questions"] if q.get("gold")]
    orig = [q for q in json.load(open(HERE / "data" / "questions.json")) if q["gold_pages"]]
    doc = rng.sample(new, n_doc // 2) + rng.sample(orig, n_doc - n_doc // 2)
    items = [{"id": f"{q['id']}", "kind": "doc", "q": q["q"]} for q in doc]
    items += [{"id": f"N{i + 1}", "kind": "nodoc", "q": t} for i, t in enumerate(NONDOC)]
    allq = {q["id"]: q for q in json.load(open(HERE / "data" / "questions_general.json"))["questions"]}
    for uid in ("U001", "U003", "U005", "U006", "U004", "U002"):
        items.append({"id": uid, "kind": "nodoc", "q": allq[uid]["q"]})
    return items


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n-doc", type=int, default=30)
    ap.add_argument("--reps", type=int, default=1)
    ap.add_argument("--variants", default="off,on,concise")
    ap.add_argument("--seed", type=int, default=11)
    ap.add_argument("--budget", type=float, default=1.0)
    ap.add_argument("--out", default="latency_ab.jsonl")
    args = ap.parse_args()
    out = HERE / "results" / args.out
    done = set()
    spent = 0.0
    if out.exists():
        for l in open(out):
            r = json.loads(l)
            if r.get("variant"):
                done.add((r["id"], r["rep"], r["variant"]))
                spent += r["cost_usd"]
    graph = ca.get_chat_graph()
    await ca.get_user_documents_list(USER_ID)

    def write(rec):
        with open(out, "a") as f:
            f.write(json.dumps(rec) + "\n")

    if not done:
        p = probes()
        print("probes before:", p, flush=True)
        write({"probe": "before", **p, "at": time.time()})
    variants = args.variants.split(",")

    def setenv(variant):
        os.environ["CHAT_SEARCH_FIRST_GENERAL"] = "1" if variant in ("on", "concise") else "0"
        os.environ["CHAT_CONCISE"] = "1" if variant == "concise" else "0"

    for variant in variants:            # warm up every path, discarded
        setenv(variant)
        await ask(graph, f"latab-{variant}-warm-{uuid.uuid4().hex[:6]}", None, "What is a reflex arc?")

    items = pick_questions(args.n_doc, args.seed)
    total = len(items) * args.reps * len(variants)
    n = 0
    for qi, it in enumerate(items):
        for rep in range(args.reps):
            k = (qi + rep) % len(variants)
            order = variants[k:] + variants[:k]
            for variant in order:
                n += 1
                if (it["id"], rep, variant) in done:
                    continue
                if spent >= args.budget:
                    print(f"STOP at {n}/{total}: spend ${spent:.3f} reached the ${args.budget:.2f} budget")
                    return
                setenv(variant)
                r = await ask(graph, f"latab-{variant}-{uuid.uuid4().hex[:10]}", None, it["q"])
                spent += r["cost_usd"]
                first_call = r["llm_timeline"][0]["start"] if r["llm_timeline"] else None
                write({"id": it["id"], "kind": it["kind"], "q": it["q"], "rep": rep, "variant": variant, "order_pos": order.index(variant),
                       "first_word_s": r["first_word_s"], "total_s": r["total_s"], "before_first_llm_call_s": first_call,
                       "llm_calls": r["llm_calls"], "tool_names": r["tool_names"], "cited_docs": r["cited_docs"],
                       "cited_pages": r["cited_pages"], "tokens_in": r["tokens_in"], "tokens_out": r["tokens_out"],
                       "cost_usd": r["cost_usd"], "answer": r["answer"], "at": time.time()})
                print(f"[{n}/{total}] {it['id']:5s} {variant:3s} rep{rep} first_word {r['first_word_s']}s total {r['total_s']}s "
                      f"calls {r['llm_calls']} tools {r['tool_names']} spend ${spent:.3f}", flush=True)
    p = probes()
    print("probes after:", p, flush=True)
    write({"probe": "after", **p, "at": time.time()})
    print(f"DONE. spend ${spent:.3f}")


if __name__ == "__main__":
    asyncio.run(main())
