"""Compare ways of building the chat model's history: cost, cache use, latency, and whether it still recalls.

One scripted 10-turn conversation on one document, run through the real chat graph under three settings:

  A  current       the last 8 earlier turns; system prompt first (date, memory, working context inside it)
  B  budget        newest turns that fit 2,500 tokens (2 to 12 turns), start moves in steps of 3 turns
  C  budget+order  B, and the changing part of the prompt moved after the history so the history
                   can sit inside the cached prefix

Like agent_eval.py: the production model, nothing judged by a model (the two recall answers are read and
graded by a person, here Claude), one turn at a time, and a hard stop when the estimated spend passes --budget.
The thread-memory update runs after every turn the way /chat/stream runs it after the reply; its own cost
(a few cents at most, the same in every setting) is not counted.

  docker cp python/agents python-api-1:/app/agents        # the code under test
  docker cp python/services python-api-1:/app/services
  docker cp python/evals python-api-1:/app/evals
  docker exec -e EVAL_USER_ID=$EVAL_USER_ID -w /app python-api-1 /app/.venv/bin/python -m evals.chat.history_eval
  python -m evals.chat.history_eval --summarize            # the table, from results/history_eval.jsonl
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics as st
import sys
import time
import uuid
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[1]))

from evals.chat.agent_eval import Timer, ask  # noqa: E402  (also turns off billing and turns on usage counts)
from evals.chat.retrieval_eval import USER_ID, load_questions  # noqa: E402
from agents import chat_agent as ca  # noqa: E402
from agents.chat_history import estimate_tokens  # noqa: E402
from langchain_core.messages import HumanMessage, SystemMessage  # noqa: E402

OUT = HERE / "results" / "history_eval.jsonl"

CONFIGS = {
    "A current": dict(HISTORY_TOKEN_BUDGET=0, HISTORY_ANCHOR_TURNS=0, DYNAMIC_AFTER_HISTORY=False),
    "B budget": dict(HISTORY_TOKEN_BUDGET=2500, HISTORY_ANCHOR_TURNS=3, DYNAMIC_AFTER_HISTORY=False),
    "C budget+order": dict(HISTORY_TOKEN_BUDGET=2500, HISTORY_ANCHOR_TURNS=3, DYNAMIC_AFTER_HISTORY=True),
}

# One biology chapter (control and coordination). Turns 2 and 5 ask for long answers so the budget has
# something to bite on; turns 9 and 10 ask about earlier turns, which the history or the thread memory must answer.
SCRIPT = [
    "What is a reflex action?",
    "Explain in detail, step by step with an example, how a reflex arc works.",
    "Which part of the brain maintains posture and balance?",
    "What is the role of adrenaline in the body?",
    "Explain in detail how plants respond to light and to gravity, naming the hormones involved.",
    "What does auxin do?",
    "Why is the pituitary gland called the master gland?",
    "What happens to the body if there is a lack of iodine?",
    "Which of my questions so far was about the brain, and what did you answer?",
    "Remind me of the steps of the reflex arc you gave me earlier, in one line.",
]


class HistoryTimer(Timer):
    """Timer that also records how big the prompt was and how many earlier turns it held."""

    def __init__(self, t0):
        super().__init__(t0)
        self.prompt = None

    async def on_chat_model_start(self, serialized, messages, *, run_id, metadata=None, **kw):
        await super().on_chat_model_start(serialized, messages, run_id=run_id, metadata=metadata, **kw)
        if (metadata or {}).get("langgraph_node") == "agent" and self.prompt is None:
            msgs = messages[0]
            text = lambda m: m.content if isinstance(m.content, str) else str(m.content)  # noqa: E731
            self.prompt = {
                "est_tokens": sum(estimate_tokens(text(m)) for m in msgs),
                "est_system_tokens": sum(estimate_tokens(text(m)) for m in msgs if isinstance(m, SystemMessage)),
                "human_messages": sum(isinstance(m, HumanMessage) for m in msgs),
            }


def apply(config: dict) -> None:
    for k, v in config.items():
        setattr(ca, k, v)


async def run_config(graph, name: str, doc_id: str, script: list, spent: float, cap: float) -> float:
    apply(CONFIGS[name])
    thread = f"hist-{uuid.uuid4().hex[:10]}"
    cfg = {"configurable": {"thread_id": thread, "chat_thread_id": None, "user_id": USER_ID, "doc_id": doc_id}}
    for i, text in enumerate(script, 1):
        if spent >= cap:
            print(f"STOP: estimated spend ${spent:.3f} reached the ${cap:.2f} cap")
            return spent
        r = await ask(graph, thread, doc_id, text, timer_cls=HistoryTimer)
        t0 = time.time()
        folded = await ca.update_memory_after_reply(graph, cfg)
        mem_s = round(time.time() - t0, 2)
        rec = {"config": name, "turn": i, "q": text, **{k: r[k] for k in (
            "first_word_s", "total_s", "llm_calls", "tool_names", "tokens_in", "tokens_cached", "tokens_out",
            "cost_usd", "answer")}, "prompt": r.get("prompt"), "memory_updated": bool(folded), "memory_update_s": mem_s}
        spent += rec["cost_usd"]
        with open(OUT, "a") as f:
            f.write(json.dumps(rec) + "\n")
        share = rec["tokens_cached"] / rec["tokens_in"] if rec["tokens_in"] else 0
        print(f"[{name}] turn {i:2d} first_word {rec['first_word_s']}s in {rec['tokens_in']} cached {share:.0%} "
              f"cost ${rec['cost_usd']:.4f} tools {rec['tool_names']} spend ${spent:.3f}", flush=True)
    return spent


def summarize() -> None:
    rows = [json.loads(l) for l in open(OUT)]
    print(f"{'config':16s} {'turns':>5s} {'cost $':>8s} {'$/turn':>8s} {'tokens in':>10s} {'cached':>7s} "
          f"{'first word p50':>15s} {'p90':>6s} {'total p50':>10s}")
    for name in CONFIGS:
        r = [x for x in rows if x["config"] == name]
        if not r:
            continue
        fw = sorted(x["first_word_s"] for x in r if x["first_word_s"])
        tot = sorted(x["total_s"] for x in r)
        tin, cached = sum(x["tokens_in"] for x in r), sum(x["tokens_cached"] for x in r)
        cost = sum(x["cost_usd"] for x in r)
        shown = [x["prompt"]["human_messages"] - 1 for x in r if x.get("prompt")]
        print(f"{name:16s} {len(r):5d} {cost:8.4f} {cost / len(r):8.4f} {tin:10d} {cached / tin:7.1%} "
              f"{st.median(fw):15.2f} {fw[int(.9 * (len(fw) - 1))]:6.2f} {st.median(tot):10.2f}"
              + (f"   earlier turns shown: mean {st.mean(shown):.1f}" if shown else ""))


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--budget", type=float, default=0.50, help="stop when the estimated spend passes this many dollars")
    ap.add_argument("--summarize", action="store_true")
    args = ap.parse_args()
    if args.summarize:
        summarize()
        return
    OUT.parent.mkdir(exist_ok=True)
    doc_id = {q["id"]: q for q in load_questions()}["B03"]["doc_id"]     # the biology chapter
    graph = ca.get_chat_graph()
    await ca.get_user_documents_list(USER_ID)
    apply(CONFIGS["A current"])
    await ask(graph, f"hist-warm-{uuid.uuid4().hex[:8]}", doc_id, "What is a reflex arc?")   # warm connections and the cache
    spent = 0.0
    for name in CONFIGS:
        spent = await run_config(graph, name, doc_id, SCRIPT, spent, args.budget)
    print(f"DONE. estimated spend: ${spent:.3f}")
    summarize()


if __name__ == "__main__":
    asyncio.run(main())
