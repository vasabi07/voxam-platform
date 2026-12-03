"""Run the production grader (correction agent) on finished eval exams, the way tasks/correction.py does for a voice
exam: messages, time per question and exam type from the LangGraph checkpoint, the paper with options lettered by
position. Saves each report to results/report_<session>.json. Judging the reports is done by Claude, by reading.

  python -m evals.exam.grade_sessions --sessions f_bio_strong,f_clat_hint      # text exams (live.py sessions)
  python -m evals.exam.grade_sessions --voice results/voice_physics_1203_1446.json
Uses the grader's model (Kimi-K2.6 on DeepInfra), about $0.01-0.03 a report.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import time
from datetime import datetime

from agents import correction_agent as ca
from agents import exam_agent as ea
from evals.exam.live import HERE, RESULTS
from lib.mcq_options import lettered_options


def paper(name):
    qs = json.load(open(HERE / "papers" / f"{name}.json"))
    return [{**q, "options": lettered_options(q.get("options"))} if q.get("options") else q for q in qs]


async def grade(name, thread_id, paper_name, n_questions=None):
    graph = await ea.get_graph()
    snap = await graph.aget_state({"configurable": {"thread_id": thread_id}})
    st = snap.values
    msgs = [{"type": m.type, "content": m.content} for m in st.get("messages", [])]
    qs = paper(paper_name)[: n_questions or None]
    inp = ca.CorrectionInput(exam_id=f"eval-{name}", qp_id=st.get("qp_id", ""), user_id="eval", thread_id=thread_id,
                             mode="exam", exam_type=st.get("exam_type", "general"), interface="voice", questions=qs,
                             messages=msgs, total_questions=len(qs), ended_at=datetime.utcnow(),
                             time_per_question=st.get("time_per_question"), student_persona=st.get("student_persona"))
    t = time.time()
    try:
        report = await asyncio.to_thread(ca.generate_correction_report, inp)
        out, err = report.model_dump(mode="json"), None
    except Exception as e:
        out, err = None, f"{type(e).__name__}: {str(e)[:300]}"
    rec = {"session": name, "thread_id": thread_id, "seconds": round(time.time() - t, 1), "error": err, "report": out}
    json.dump(rec, open(RESULTS / f"report_{name}.json", "w"), indent=1, default=str)
    score = (out or {}).get("overall_score") or (out or {}).get("score")
    print(f"{name}: {'ERROR ' + err if err else 'report saved'} in {rec['seconds']} s, overall {score}")


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sessions", default="")
    ap.add_argument("--voice", action="append", default=[])
    a = ap.parse_args()
    for s in [x for x in a.sessions.split(",") if x]:
        meta = json.load(open(RESULTS / f"{s}.meta.json"))
        await grade(s, meta["thread_id"], meta["paper"])
    for v in a.voice:
        r = json.load(open(HERE / v if not v.startswith("/") else v))
        name = "voice_" + r["paper"]
        await grade(name, r["thread_id"], r["paper"], r.get("questions"))


if __name__ == "__main__":
    asyncio.run(main())
