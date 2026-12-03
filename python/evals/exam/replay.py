"""Replay every examiner turn of the live exams from its saved state, with today's code. No student is played.

For each turn Claude graded (grades.json), take the checkpoint the live exam had just before that turn, copy its state
into a fresh thread (moving the exam clock so the time left is what it was), and run the same student words through
the same turn logic as live.py. The reply is what the examiner would say now at that exact point. Compare it with the
original reply and grade it by reading (Claude, no judge model).

  python -m evals.exam.replay --label baseline           # all graded turns of all five exams
  python -m evals.exam.replay --label v2 --sessions bio_strong --turns 2,4,5

Writes results/replay_<label>.jsonl. Runs inside the API container (Redis checkpoints, OpenAI). About $0.15 per pass.
The CLAT strategy examples are drawn at random each turn; the seed is fixed per turn so passes stay comparable.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import random
import time

from langchain_core.messages import HumanMessage

from evals.exam import live
from evals.exam.live import HERE, RESULTS, ea

SESSIONS = ["bio_strong", "phys_misconception", "phys_evasive", "clat_hint", "clat_letters"]
_NO_GRAPH = {"first_passage", "reading_question"}
GRADES = "grades.json"   # --grades: which read grades pick the turns (a rubric-2 file works too)
PLAN = False   # --planner: run the background planner on the restored state first   # pre-filters that never add the student's words to the state


async def history(graph, thread_id):
    """Completed checkpoints of a thread, newest first, with their count of student (Human) messages."""
    out = []
    async for snap in graph.aget_state_history({"configurable": {"thread_id": thread_id}}):
        if snap.next:
            continue
        humans = sum(isinstance(m, HumanMessage) for m in snap.values.get("messages", []))
        out.append((humans, snap))
    return out


async def replay_session(graph, session, label, only_turns, out):
    meta = json.load(open(RESULTS / f"{session}.meta.json"))
    turns = [json.loads(x) for x in open(RESULTS / f"{session}.jsonl")]
    grades = {k: (v if isinstance(v, list) else [v, ""]) for k, v in json.load(open(HERE / GRADES)).get(session, {}).items()}
    hist = await history(graph, meta["thread_id"])
    humans_before = 1                                  # the [SESSION_START] marker
    for t in turns[1:]:
        n = t["n"]
        target = str(n) in grades and (not only_turns or n in only_turns)
        if target:
            snap = next((s for h, s in hist if h == humans_before), None)   # newest checkpoint with that many
            if snap is None:
                print(f"{session} turn {n}: no checkpoint with {humans_before} student messages; skipped")
            else:
                vals = dict(snap.values)
                shift = time.time() - t["at"]
                for k in ("exam_start_time", "question_start_time"):
                    if vals.get(k):
                        vals[k] = vals[k] + shift
                fid = f"replay_{label}_{session}_{n}_{int(time.time() * 1000) % 10**8}"
                cfg = {"configurable": {"thread_id": fid}}
                await graph.aupdate_state(cfg, vals, as_node="summary_update")
                plan_ms, plan = None, None
                if PLAN:
                    # the plan the planner would have written after the previous reply
                    tp = time.time()
                    plan = await ea.plan_after_reply(graph, cfg)
                    plan_ms = round((time.time() - tp) * 1000)
                random.seed(int(hashlib.sha1(f"{session}:{n}".encode()).hexdigest()[:8], 16))
                rec = await live.run_turn(graph, cfg, t["student"], meta["total"], n, summary_after=False, plan_after=False)
                row = {"label": label, "session": session, "n": n, "student": t["student"],
                       "orig_spoken": t["spoken"], "orig_grade": grades[str(n)][0], "orig_note": grades[str(n)][1],
                       "spoken": rec["spoken"], "raw_reply": rec["raw_reply"], "violation": rec.get("violation"),
                       "graph_ms": rec["graph_ms"], "calls": rec["calls"], "index_before": rec["index_before"],
                       "index_after": rec["index_after"], "probes_before": rec["probes_before"],
                       "probes_after": rec["probes_after"], "data": rec["data"], "plan_ms": plan_ms, "plan": plan}
                out.write(json.dumps(row, default=str) + "\n")
                out.flush()
                print(f"{session:18s} {n:3d} {rec['graph_ms']:5d} ms  [{grades[str(n)][0]}] {rec['spoken'][:110]!r}")
        if t.get("prefilter") not in _NO_GRAPH:
            humans_before += 1


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", required=True)
    ap.add_argument("--sessions", default=",".join(SESSIONS))
    ap.add_argument("--turns", default="")
    ap.add_argument("--planner", action="store_true")
    ap.add_argument("--grades", default="grades.json")
    a = ap.parse_args()
    global PLAN, GRADES
    PLAN, GRADES = a.planner, a.grades
    only = {int(x) for x in a.turns.split(",") if x}
    graph = await ea.get_graph()
    with open(RESULTS / f"replay_{a.label}.jsonl", "a") as out:
        for s in a.sessions.split(","):
            await replay_session(graph, s, a.label, only, out)


if __name__ == "__main__":
    asyncio.run(main())
