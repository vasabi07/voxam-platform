"""End-to-end eval of the chat agent: the real LangGraph agent, the real search, the production model.

For every question it records the answer, which tools were called, the pages that were cited, how many LLM
calls the turn took, the tokens used, the cost, and timing (time to the first word of the answer, total time,
and when each tool ran). Grading of the answers is done afterwards by a person (or by Claude) reading them:
this script never asks a model to judge anything.

  python -m evals.chat.agent_eval --n 100                 # single-turn set (all not-covered + a seeded sample)
  python -m evals.chat.agent_eval --followups             # 12 two-turn conversations
  python -m evals.chat.agent_eval --n 6 --out pilot.jsonl # small pilot

Cost control: every turn's cost is estimated from the token counts the API returns; the run stops by itself
when the running total passes --budget (default $0.70). One question at a time, so latency is not distorted by
the harness running things in parallel. Results are appended to a .jsonl file, and finished ids are skipped on
re-run, so an interrupted run can be resumed.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import random
import re
import sys
import time
import uuid
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
logging.getLogger("neo4j").setLevel(logging.ERROR)
logging.getLogger("httpx").setLevel(logging.WARNING)

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[1]))

import credits  # noqa: E402

credits.check_chat_messages = lambda user_id, product=None: (True, 9999)   # no billing in an eval
credits.deduct_chat_message = lambda user_id, count=1, product=None: None

from langchain_core.callbacks import AsyncCallbackHandler  # noqa: E402
from langchain_core.messages import HumanMessage  # noqa: E402

from agents import chat_agent as ca  # noqa: E402
from evals.chat.retrieval_eval import USER_ID, load_questions  # noqa: E402

# Streaming responses carry no token counts unless asked. Turn that on for the primary model so the eval can
# report cost; it only adds a usage chunk at the end of the stream and does not change the text.
_primary = getattr(ca._base_llm, "runnable", ca._base_llm)
_primary.stream_usage = True

# $ per 1M tokens for gpt-4.1-mini (input, cached input, output). Embeddings cost is negligible and ignored.
PRICE = (0.40, 0.10, 1.60)


class Timer(AsyncCallbackHandler):
    """Collects timing and token usage for one turn through LangChain callbacks."""

    def __init__(self, t0: float):
        self.t0 = t0
        self.calls: dict = {}
        self.tools: list = []
        self.first_word = None

    def now(self) -> float:
        return round(time.time() - self.t0, 3)

    async def on_chat_model_start(self, serialized, messages, *, run_id, metadata=None, **kw):
        if (metadata or {}).get("langgraph_node") == "agent":
            self.calls[run_id] = {"start": self.now(), "first": None, "end": None, "tools": [], "in": 0, "cached": 0, "out": 0}

    async def on_llm_new_token(self, token, *, run_id, chunk=None, **kw):
        c = self.calls.get(run_id)
        if c is not None and token:
            c["first"] = c["first"] or self.now()
            self.first_word = self.first_word or self.now()

    async def on_llm_end(self, response, *, run_id, **kw):
        c = self.calls.get(run_id)
        if c is None:
            return
        c["end"] = self.now()
        for gen in response.generations:
            for g in gen:
                m = getattr(g, "message", None)
                u = getattr(m, "usage_metadata", None) or {}
                c["in"] += u.get("input_tokens", 0)
                c["out"] += u.get("output_tokens", 0)
                c["cached"] += (u.get("input_token_details") or {}).get("cache_read", 0) or 0
                c["tools"] += [t["name"] for t in (getattr(m, "tool_calls", None) or [])]

    async def on_tool_start(self, serialized, input_str, *, run_id, **kw):
        self.tools.append({"name": serialized.get("name"), "start": self.now(), "run_id": str(run_id), "input": str(input_str)[:200]})

    async def on_tool_end(self, output, *, run_id, **kw):
        text = str(getattr(output, "content", output))
        for t in self.tools:
            if t["run_id"] == str(run_id):
                t["end"] = self.now()
                t["found_nothing"] = "No relevant content found" in text
                m = re.search(r"SOURCES_FOR_CITATION: (\[.*\])", text, re.S)
                pages, docs = [], []
                if m:
                    try:
                        srcs = json.loads(m.group(1))
                        pages = [[x.get("page"), x.get("page_end")] for x in srcs]
                        docs = [x.get("doc_title", "") for x in srcs]
                    except Exception:
                        pass
                t["pages"] = pages
                t["docs"] = docs
                t["context_chars"] = len(text)


def cost_of(calls) -> float:
    inp = sum(c["in"] for c in calls)
    cached = sum(c["cached"] for c in calls)
    out = sum(c["out"] for c in calls)
    return round((inp - cached) / 1e6 * PRICE[0] + cached / 1e6 * PRICE[1] + out / 1e6 * PRICE[2], 6)


async def ask(graph, thread_id: str, doc_id: str, text: str, timer_cls=Timer, chat_thread_id=None) -> dict:
    t0 = time.time()
    timer = timer_cls(t0)
    cfg = {"configurable": {"thread_id": thread_id, "chat_thread_id": chat_thread_id, "user_id": USER_ID, "doc_id": doc_id},
           "callbacks": [timer]}
    answer = []
    async for ev in graph.astream_events({"messages": [HumanMessage(content=text, id=str(uuid.uuid4()))]}, config=cfg, version="v2"):
        if ev["event"] == "on_chat_model_stream" and ev.get("metadata", {}).get("langgraph_node") == "agent":
            c = getattr(ev["data"].get("chunk"), "content", "") or ""
            if c:
                answer.append(c)
    total = round(time.time() - t0, 3)
    calls = sorted(timer.calls.values(), key=lambda c: c["start"])
    raw = "".join(answer)
    pages = [p for t in timer.tools for p in t.get("pages", [])]
    return {
        "first_word_s": timer.first_word, "total_s": total, "llm_calls": len(calls),
        "tools": [{k: v for k, v in t.items() if k != "run_id"} for t in timer.tools],
        "tool_names": [t["name"] for t in timer.tools],
        "cited_pages": pages, "cited_docs": sorted({d for t in timer.tools for d in t.get("docs", [])}),
        "found_nothing": any(t.get("found_nothing") for t in timer.tools),
        "tokens_in": sum(c["in"] for c in calls), "tokens_cached": sum(c["cached"] for c in calls),
        "tokens_out": sum(c["out"] for c in calls), "cost_usd": cost_of(calls),
        "llm_timeline": [{"start": c["start"], "first": c["first"], "end": c["end"], "tools": c["tools"]} for c in calls],
        "answer": raw.split("<!-- SOURCES")[0].strip(),
        "answer_raw_tail": raw[len(raw.split("<!-- SOURCES")[0]):][:400],
        **({"prompt": timer.prompt} if hasattr(timer, "prompt") else {}),   # set by a timer that measures the prompt
    }


def pick_single_turn(n: int, seed: int, qs: list | None = None) -> list:
    qs = list(qs) if qs is not None else load_questions()
    refusals = [q for q in qs if not q["gold_pages"]]
    answerable = [q for q in qs if q["gold_pages"]]
    rng = random.Random(seed)
    if n >= len(qs):                      # the whole set, in a seeded random order
        rng.shuffle(qs)
        return qs
    # proportional by document, so small documents are not drowned out
    by_doc: dict = {}
    for q in answerable:
        by_doc.setdefault(q["doc"], []).append(q)
    want = max(0, n - len(refusals))
    picked = []
    for d, items in sorted(by_doc.items()):
        rng.shuffle(items)
        picked += items[:max(1, round(len(items) * want / len(answerable)))]
    rng.shuffle(picked)
    picked = picked[:want]
    chosen = refusals + picked
    rng.shuffle(chosen)
    return chosen[:n]


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=100)
    ap.add_argument("--seed", type=int, default=5)
    ap.add_argument("--followups", action="store_true")
    ap.add_argument("--budget", type=float, default=0.70, help="stop when the estimated spend passes this many dollars")
    ap.add_argument("--out", default=None)
    ap.add_argument("--scope", choices=["doc", "all"], default="doc",
                    help="doc: the question's own document is attached to the chat (study mode). "
                         "all: no document attached, the agent searches all of the student's documents (general chat).")
    ap.add_argument("--questions", default=None, help="a questions JSON file (default data/questions.json)")
    ap.add_argument("--conversations", default=None,
                    help="a JSON file of multi-turn conversations {id, turns:[{q, expect}]}, run in one thread each")
    args = ap.parse_args()

    out_path = HERE / "results" / (args.out or ("agent_conversations.jsonl" if args.conversations else "agent_followups.jsonl" if args.followups else "agent_runs.jsonl"))
    out_path.parent.mkdir(exist_ok=True)
    done = {json.loads(l)["id"] for l in open(out_path)} if out_path.exists() else set()
    spent = sum(json.loads(l).get("cost_usd", 0) for l in open(out_path)) if out_path.exists() else 0.0

    graph = ca.get_chat_graph()
    qlist = json.load(open(args.questions)) if args.questions else load_questions()
    qlist = qlist["questions"] if isinstance(qlist, dict) else qlist
    questions = {q["id"]: q for q in qlist}
    attach = (lambda doc_id: doc_id) if args.scope == "doc" else (lambda doc_id: None)   # general chat: no document attached
    await ca.get_user_documents_list(USER_ID)    # warm the 60 s document-list cache like a live session
    await ask(graph, f"eval-warm-{uuid.uuid4().hex[:8]}", attach(next(iter(questions.values()))["doc_id"]), "What is a reflex arc?")   # warm connections

    jobs = []
    if args.conversations:
        jobs = json.load(open(args.conversations))["conversations"]
    elif args.followups:
        for conv in json.load(open(HERE / "data" / "followups.json"))["conversations"]:
            jobs.append(conv)
    else:
        jobs = pick_single_turn(args.n, args.seed, qlist)

    for i, job in enumerate(jobs, 1):
        jid = job["id"]
        if jid in done:
            continue
        if spent >= args.budget:
            print(f"STOP: estimated spend ${spent:.3f} reached the ${args.budget:.2f} budget after {i - 1} items")
            break
        thread = f"eval-{uuid.uuid4().hex[:12]}"
        if args.conversations:
            turns, line = [], ""
            for t in job["turns"]:
                r = await ask(graph, thread, None, t["q"])      # one thread, general chat, turn after turn
                turns.append({"q": t["q"], "expect": t.get("expect", ""), "note": t.get("note", ""), **r})
            rec = {"id": jid, "scope": "all", "theme": job.get("theme", ""), "turns": turns,
                   "cost_usd": round(sum(x["cost_usd"] for x in turns), 6)}
            line = " / ".join(f"{x['first_word_s']}s" for x in turns)
        elif args.followups:
            first = questions[job["first"]]
            r1 = await ask(graph, thread, attach(first["doc_id"]), first["q"])
            r2 = await ask(graph, thread, attach(first["doc_id"]), job["follow"])
            rec = {"id": jid, "first_id": job["first"], "doc": first["doc"], "q1": first["q"], "turn1": r1,
                   "q2": job["follow"], "expect2": job["expect"], "turn2": r2, "cost_usd": round(r1["cost_usd"] + r2["cost_usd"], 6)}
            line = f"first_word {r1['first_word_s']}s / {r2['first_word_s']}s, llm_calls {r1['llm_calls']}/{r2['llm_calls']}"
        else:
            r = await ask(graph, thread, attach(job["doc_id"]), job["q"])
            rec = {"id": jid, "scope": args.scope, "doc": job["doc"], "kind": job["kind"], "q": job["q"], "gold_pages": job["gold_pages"],
                   "expected": job.get("expected", ""), **r}
            line = f"first_word {r['first_word_s']}s total {r['total_s']}s llm_calls {r['llm_calls']} tools {r['tool_names']}"
        spent += rec["cost_usd"]
        with open(out_path, "a") as f:
            f.write(json.dumps(rec) + "\n")
        print(f"[{i}/{len(jobs)}] {jid} {line}  spend ${spent:.3f}", flush=True)
    print(f"DONE. estimated spend this file: ${spent:.3f}")


if __name__ == "__main__":
    asyncio.run(main())
