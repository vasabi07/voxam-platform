"""What does the examiner model actually receive on a turn? Captures the exact messages, without calling the model.

Restores a graded turn from its saved checkpoint (as replay.py does), runs the graph up to the model call, and
captures the messages instead of sending them. Prints each part of the system prompt with its size in tokens, the
message window, and the running summary. No model is called (no cost).

  python -m evals.exam.context_dump --session bio_strong --turns 2,9 [--full]
Writes results/context_<session>_<turn>.txt with the full prompt.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import time

import tiktoken
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from evals.exam import live
from evals.exam.live import RESULTS, ea
from evals.exam.replay import _NO_GRAPH, history

ENC = tiktoken.get_encoding("o200k_base")
CAPTURED: list = []


class _Stop(Exception):
    pass


def _capture(messages, provider_order):
    CAPTURED.append(messages)
    raise _Stop()


def tok(s: str) -> int:
    return len(ENC.encode(s or ""))


def sections(prompt: str):
    """Split the system prompt on its bracketed / bold headings so each part can be sized."""
    marks = [m.start() for m in re.finditer(r"(?m)^(?:\[[A-Z][^\]\n]{2,60}\]|\*\*[A-Z][^*\n]{2,60}\*\*)", prompt)]
    marks = [0] + [m for m in marks if m > 0] + [len(prompt)]
    out = []
    for a, b in zip(marks, marks[1:]):
        chunk = prompt[a:b]
        head = chunk.strip().splitlines()[0][:70] if chunk.strip() else "(blank)"
        out.append((head, tok(chunk), chunk))
    return out


async def dump(graph, session, n, full):
    meta = json.load(open(RESULTS / f"{session}.meta.json"))
    turns = [json.loads(x) for x in open(RESULTS / f"{session}.jsonl")]
    hist = await history(graph, meta["thread_id"])
    humans = 1
    for t in turns[1:]:
        if t["n"] == n:
            break
        if t.get("prefilter") not in _NO_GRAPH:
            humans += 1
    t = next(x for x in turns if x["n"] == n)
    snap = next((s for h, s in hist if h == humans), None)
    vals = dict(snap.values)
    shift = time.time() - t["at"]
    for k in ("exam_start_time", "question_start_time"):
        if vals.get(k):
            vals[k] += shift
    cfg = {"configurable": {"thread_id": f"ctxdump_{session}_{n}_{int(time.time() * 1000) % 10**8}"}}
    await graph.aupdate_state(cfg, vals, as_node="summary_update")
    CAPTURED.clear()
    try:
        await graph.ainvoke({"messages": [HumanMessage(content=t["student"])]}, cfg)
    except _Stop:
        pass
    except Exception as e:
        if not CAPTURED:
            print(f"{session} {n}: no model call ({type(e).__name__}: {str(e)[:80]})")
            return
    if not CAPTURED:
        print(f"{session} {n}: this turn makes no model call (template or pre-filter)")
        return
    msgs = CAPTURED[0]
    system = msgs[0].content if isinstance(msgs[0], SystemMessage) else ""
    window = msgs[1:]
    state_msgs = vals.get("messages", [])
    print(f"\n===== {session} turn {n}: Q{vals.get('current_index', 0) + 1} ({(vals.get('current_question') or {}).get('bloom_level')}),"
          f" probes so far {vals.get('follow_up_count', 0)}, student: {t['student'][:70]!r}")
    print(f"system prompt {tok(system)} tokens | window {len(window)} messages, {sum(tok(str(m.content)) for m in window)} tokens"
          f" | messages in state {len(state_msgs)} | running summary {tok(vals.get('running_summary') or '')} tokens")
    for head, k, _ in sections(system):
        print(f"   {k:5d}  {head}")
    print("   window:")
    for m in window:
        kind = type(m).__name__.replace("Message", "")
        extra = f" tools={[tc['name'] for tc in m.tool_calls]}" if isinstance(m, AIMessage) and m.tool_calls else ""
        print(f"     {kind:6s} {tok(str(m.content)):4d} tok{extra}  {str(m.content)[:110]!r}")
    if vals.get("running_summary"):
        print("   running summary:", (vals["running_summary"] or "")[:600].replace("\n", " | "))
    path = RESULTS / f"context_{session}_{n}.txt"
    with open(path, "w") as f:
        f.write(system + "\n\n===== WINDOW =====\n")
        for m in window:
            f.write(f"\n--- {type(m).__name__} ---\n{m.content}\n")
            if isinstance(m, AIMessage) and m.tool_calls:
                f.write(f"(tool calls: {m.tool_calls})\n")
            if isinstance(m, ToolMessage):
                f.write(f"(tool result)\n")
    if full:
        print(system)


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--session", required=True)
    ap.add_argument("--turns", required=True)
    ap.add_argument("--full", action="store_true")
    a = ap.parse_args()
    ea.invoke_with_fallback = _capture
    graph = await ea.get_graph()
    for n in [int(x) for x in a.turns.split(",")]:
        await dump(graph, a.session, n, a.full)


if __name__ == "__main__":
    asyncio.run(main())
