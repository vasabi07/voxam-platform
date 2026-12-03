"""Play a voice exam as text, one student turn per call, against the production exam graph.

The student is played live (by Claude, reading each examiner turn and replying in character), so the probes are the
real ones, not a script written in advance. Each call is one turn:

  python -m evals.exam.live start  SESSION --paper physics --exam-type general [--minutes 40]
  python -m evals.exam.live say    SESSION "the student's words"
  python -m evals.exam.live show   SESSION            # the transcript so far

What runs is what the voice agent runs between Flux's end of turn and Aura's first word (agents/realtime_exam.py):
the async graph on the Redis checkpointer (`get_graph()`, so the session survives between calls), the same
pre-filters (first-passage hand-off, passage "ready", reading the question aloud), the same guardrails on the reply,
the [DETECTED: X] strip, and the same decisions about which data-channel message goes to the screen. Only audio is
missing. The running summary is brought up to date after the reply, as production does, and timed separately.

Per turn it records: graph time (agent only, no STT/TTS), every model call (ms, tokens, tools), the index and probe
count before and after, the data-channel messages the voice loop would send, and the raw and spoken reply.
Judging is not done here: Claude reads the transcripts.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
import time
import uuid
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[1]))

from langchain_core.messages import AIMessage, HumanMessage  # noqa: E402

from agents import exam_agent as ea  # noqa: E402
from agents.guardrails import check_violations, get_fallback, strip_internal_notes, truncate_for_voice  # noqa: E402

try:
    from agents.realtime_exam import is_reading_question  # same pre-filter as voice
except Exception:  # livekit missing outside the container
    def is_reading_question(transcript, q):
        return False

PAPERS = HERE / "papers"
RESULTS = HERE / "results"
RESULTS.mkdir(exist_ok=True)

# ── record every model call ─────────────────────────────────────────────────
CALLS: list[dict] = []
_orig_invoke = ea.invoke_with_fallback
_orig_summary = ea._summary_llm


def _usage(resp) -> dict:
    u = getattr(resp, "usage_metadata", None) or {}
    return {"in": u.get("input_tokens", 0), "out": u.get("output_tokens", 0),
            "cached": (u.get("input_token_details") or {}).get("cache_read", 0) or 0}


def rec_invoke(messages, provider_order):
    errors = []
    for p in provider_order:
        t = time.time()
        try:
            resp = p["tools"].invoke(messages)
            CALLS.append({"kind": "exam", "provider": p["name"], "ms": round((time.time() - t) * 1000), **_usage(resp),
                          "tools": [c["name"] for c in (resp.tool_calls or [])], "errors": errors})
            return resp
        except Exception as e:
            errors.append(f"{p['name']}: {str(e)[:160]}")
    CALLS.append({"kind": "exam", "provider": None, "ms": 0, "errors": errors})
    raise RuntimeError("; ".join(errors))


class _RecSummary:
    def __init__(self, inner):
        self.inner = inner

    def invoke(self, msgs):
        t = time.time()
        resp = self.inner.invoke(msgs)
        CALLS.append({"kind": "summary", "provider": ea.EXAM_SUMMARY_MODEL, "ms": round((time.time() - t) * 1000),
                      **_usage(resp)})
        return resp


ea.invoke_with_fallback = rec_invoke
ea._summary_llm = lambda: _RecSummary(_orig_summary())


# ── helpers ─────────────────────────────────────────────────────────────────
def meta_path(session):
    return RESULTS / f"{session}.meta.json"


def log_path(session):
    return RESULTS / f"{session}.jsonl"


def q_brief(q):
    return None if not q else {"question_id": q.get("question_id"), "passage_id": q.get("passage_id"),
                               "text": (q.get("text") or "")[:90]}


def guard(response, q):
    """apply_guardrails() from realtime_exam, which is a closure there."""
    response = strip_internal_notes(response)
    response = truncate_for_voice(response)
    violation = check_violations(response, q)
    return (response, None) if violation is None else (get_fallback(violation), violation)


def passage_lines(q, first):
    chapter, section = q.get("passage_chapter", ""), q.get("passage_section", "")
    if chapter or section:
        intro = f"Here's a passage from {chapter}, {section}." if first else f"Here's a new passage from {chapter}, {section}."
    else:
        intro = "Here's the first passage." if first else "Here's the next passage."
    return [intro, "Take a look at the passage on your screen and let me know when you're ready."]


def write(session, rec):
    with open(log_path(session), "a") as f:
        f.write(json.dumps(rec, default=str) + "\n")


def show_turn(rec):
    print(f"--- turn {rec['n']}  graph {rec['graph_ms']} ms"
          + (f"  summary {rec['summary_ms']} ms" if rec.get("summary_ms") else "")
          + f"  | Q{(rec['index_before'] or 0) + 1}->Q{(rec['index_after'] or 0) + 1}  probes {rec['probes_before']}->{rec['probes_after']}"
          + f"  | calls {[(c['kind'], c['ms'], c.get('tools')) for c in rec['calls']]}")
    for d in rec["data"]:
        print(f"    [data] {d['type']}: {str(d.get('detail', ''))[:110]}")
    if rec.get("violation"):
        print(f"    [guardrail] {rec['violation']}  raw: {rec['raw_reply'][:200]}")
    print("EXAMINER:", rec["spoken"])


# ── commands ────────────────────────────────────────────────────────────────
async def cmd_start(a):
    questions = json.load(open(PAPERS / f"{a.paper}.json"))
    qp_id = f"eval_exam_{a.paper}"
    ea.r.json().set(f"qp:{qp_id}:questions", "$", questions)
    thread_id = f"evalexam_{a.session}_{uuid.uuid4().hex[:6]}"
    meta = {"session": a.session, "paper": a.paper, "qp_id": qp_id, "thread_id": thread_id, "exam_type": a.exam_type,
            "minutes": a.minutes, "persona": a.persona, "total": len(questions), "started_at": time.time()}
    json.dump(meta, open(meta_path(a.session), "w"), indent=1)
    log_path(a.session).unlink(missing_ok=True)
    graph = await ea.get_graph()
    config = {"configurable": {"thread_id": thread_id}}
    now = time.time()
    state = ea.State(messages=[HumanMessage(content="[SESSION_START]")], thread_id=thread_id, qp_id=qp_id,
                     current_index=0, current_question=questions[0], total_questions=len(questions),
                     exam_started=False, exam_start_time=now, question_start_time=now, student_persona=None,
                     exam_type=a.exam_type, duration_minutes=a.minutes)
    t = time.perf_counter()
    reply = None
    async for event in graph.astream(state, config=config):
        for _node, upd in event.items():
            for m in (upd or {}).get("messages", []) or []:
                if isinstance(m, AIMessage) and m.content:
                    reply = m.content
    ms = round((time.perf_counter() - t) * 1000)
    rec = {"n": 0, "student": "[SESSION_START]", "raw_reply": reply, "spoken": reply, "graph_ms": ms, "calls": list(CALLS),
           "index_before": 0, "index_after": 0, "probes_before": 0, "probes_after": 0,
           "data": [{"type": "instruction", "detail": reply}], "at": time.time()}
    write(a.session, rec)
    show_turn(rec)


async def cmd_say(a):
    meta = json.load(open(meta_path(a.session)))
    graph = await ea.get_graph()
    config = {"configurable": {"thread_id": meta["thread_id"]}}
    n = sum(1 for _ in open(log_path(a.session)))
    rec = await run_turn(graph, config, a.text, meta["total"], n)
    write(a.session, rec)
    show_turn(rec)


async def run_turn(graph, config, text, total, n, summary_after=True, plan_after=True):
    """One student turn, as the voice loop runs it. Returns the turn record (also used by replay.py)."""
    CALLS.clear()
    prev = await graph.aget_state(config)
    pv = prev.values
    prev_index, prev_q = pv.get("current_index", 0), pv.get("current_question")
    rec = {"n": n, "student": text, "index_before": prev_index, "probes_before": pv.get("follow_up_count", 0),
           "q_before": q_brief(prev_q), "data": [], "at": time.time(), "prefilter": None}
    t = time.perf_counter()

    async def finish(spoken, raw=None, violation=None, summary=True):
        summary = summary and summary_after
        rec["graph_ms"] = round((time.perf_counter() - t) * 1000)
        rec["calls"] = list(CALLS)
        rec["spoken"], rec["raw_reply"], rec["violation"] = spoken, raw if raw is not None else spoken, violation
        post = (await graph.aget_state(config)).values
        rec["index_after"], rec["probes_after"] = post.get("current_index", 0), post.get("follow_up_count", 0)
        rec["q_after"] = q_brief(post.get("current_question"))
        if summary:
            n0 = len(CALLS)
            ts = time.perf_counter()
            if await ea.update_summary_after_reply(graph, config):
                rec["summary_ms"] = round((time.perf_counter() - ts) * 1000)
                rec["calls"] = rec["calls"] + CALLS[n0:]
        if plan_after and ea.PLANNER_ENABLED:
            # as the voice loop does: plan the next turn once the reply is out; record how long it takes, because the
            # next turn only waits EXAM_PLAN_WAIT_S for it
            tp = time.perf_counter()
            plan = await ea.plan_after_reply(graph, config)
            rec["plan_ms"] = round((time.perf_counter() - tp) * 1000)
            rec["plan"] = plan
        return rec

    # Pre-filter 1: first turn of a passage exam: show the passage, no model call
    if not pv.get("exam_started", True) and prev_q and prev_q.get("passage_id"):
        rec["prefilter"] = "first_passage"
        rec["data"].append({"type": "passage", "detail": f"{prev_q['passage_id']} (Q1 of {total})"})
        await graph.aupdate_state(config, {"waiting_for_passage_ack": True, "exam_started": True})
        return await finish(" ".join(passage_lines(prev_q, True)), summary=False)

    # Pre-filter 2: student said ready after a passage: the question card goes up, then the graph runs
    if pv.get("waiting_for_passage_ack") and prev_q:
        rec["prefilter"] = "passage_ack"
        rec["data"].append({"type": "question", "detail": f"Q{prev_index + 1} {prev_q.get('question_id')}"})

    # Pre-filter 3: student reading the question aloud
    if is_reading_question(text, prev_q):
        rec["prefilter"] = "reading_question"
        return await finish("Please don't read the question out loud. Take your time and tell me your answer when you're ready.",
                            summary=False)

    final, final_id, pending, events = None, None, None, []
    async for event in graph.astream({"messages": [HumanMessage(content=text)]}, config=config):
        for node, upd in event.items():
            events.append(node)
            upd = upd or {}
            if node == "advance" and pending is None:
                ni, nq = upd.get("current_index"), upd.get("current_question")
                if nq and ni is not None and ni != prev_index:
                    pending = (nq, ni)
                elif nq is None and ni is not None and ni > 0:
                    rec["data"].append({"type": "exam_complete", "detail": "All questions completed."})
                    pending = "done"
            for m in upd.get("messages", []) or []:
                if isinstance(m, AIMessage) and m.content:
                    final, final_id = m.content, m.id
    rec["nodes"] = events

    if not final:
        return await finish("", raw="")
    if pending is None:  # fallback in the voice loop: advance happened without the advance node
        post = (await graph.aget_state(config)).values
        started_now = not pv.get("exam_started", True) and post.get("exam_started")
        if post.get("current_question") and (post.get("current_index", 0) != prev_index or started_now):
            rec["data"].append({"type": "question", "detail": f"Q{post['current_index'] + 1} (fallback path)"})
        if post.get("current_question") is None and post.get("current_index", 0) > 0:
            rec["data"].append({"type": "exam_complete", "detail": "fallback path"})
    raw = final
    spoken, violation = guard(final, prev_q)
    if spoken != raw and final_id:
        await graph.aupdate_state(config, {"messages": [AIMessage(content=spoken, id=final_id)]})
    spoken = spoken.strip()
    det = re.match(r"\[DETECTED:\s*([A-D])\]\s*", spoken)
    if det:
        spoken = re.sub(r"\[DETECTED:\s*[A-D]\]\s*", "", spoken)
        rec["data"].append({"type": "answer_registered", "detail": f"option {det.group(1)} for Q{prev_index + 1}"})
    if isinstance(pending, tuple):
        nq, ni = pending
        if nq.get("passage_id") and nq.get("passage_id") != pv.get("current_passage_id"):
            rec["data"].append({"type": "passage", "detail": f"{nq['passage_id']} (Q{ni + 1})"})
            spoken = " ".join([spoken] + passage_lines(nq, pv.get("current_passage_id") is None))
        else:
            rec["data"].append({"type": "question", "detail": f"Q{ni + 1} {nq.get('question_id')}"})
    elif pending is None:
        rec["data"].append({"type": "probe", "detail": spoken})
    return await finish(spoken, raw=raw, violation=violation)


def cmd_show(a):
    for line in open(log_path(a.session)):
        r = json.loads(line)
        if r["n"]:
            print(f"STUDENT: {r['student']}")
        show_turn(r)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("start")
    s.add_argument("session")
    s.add_argument("--paper", required=True)
    s.add_argument("--exam-type", default="general", choices=["general", "clat_legal_reasoning"])
    s.add_argument("--minutes", type=int, default=40)
    s.add_argument("--persona", default="")
    s2 = sub.add_parser("say")
    s2.add_argument("session")
    s2.add_argument("text")
    s3 = sub.add_parser("show")
    s3.add_argument("session")
    a = ap.parse_args()
    if a.cmd == "show":
        return cmd_show(a)
    asyncio.run(cmd_start(a) if a.cmd == "start" else cmd_say(a))


if __name__ == "__main__":
    main()
