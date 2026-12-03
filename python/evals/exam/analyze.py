"""Deterministic checks and latency over the live exam transcripts in evals/exam/results/. No model calls.

  python -m evals.exam.analyze [--json results/summary.json]

Per session: graph time per turn (model turns and templated turns apart), the running-summary cost (after the reply
vs inside a turn), tokens and an OpenAI cost estimate, probes used per question against the cap for its Bloom level,
how each question was left (model called the advance tool, code forced it at the cap, or a template), phrases that
tell the student whether they are right, praise, LaTeX in what would be spoken, "move on" said without advancing,
and the order of data-channel messages. Claude's read grades live in grades.json and are joined in by the report.
"""
from __future__ import annotations

import argparse
import json
import re
import statistics as st
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[1]))

CLAT_MAX = {"remember": 1, "understand": 2, "apply": 2, "analyze": 2, "evaluate": 2}
GENERAL_MAX = {"remember": 1, "understand": 2, "apply": 2, "analyze": 3, "evaluate": 3, "create": 3}
# gpt-4.1-mini list prices, USD per million tokens
PRICE_IN, PRICE_CACHED, PRICE_OUT = 0.40, 0.10, 1.60

LEAK = re.compile(r"\b(that'?s (right|correct)|correct(ly)?|exactly|good choice|not quite|that'?s wrong|incorrect|you'?re right|is key)\b", re.I)
# Correctness signals. The CLAT prompt asks for them ("not quite" / "That's right."); the workspace prompt forbids them.
PRAISE = re.compile(r"\b(great start|good start|solid (answer|point)|nice|well done|good point|great|excellent)\b", re.I)
LATEX = re.compile(r"\$|\\[a-zA-Z]+|\\\(|\\\)")
MOVE_ON = re.compile(r"\b(move on|next question|moving on)\b", re.I)


def pct(v, p):
    v = sorted(v)
    return v[min(len(v) - 1, int(p * len(v)))] if v else None


def load(session):
    meta = json.load(open(HERE / "results" / f"{session}.meta.json"))
    turns = [json.loads(x) for x in open(HERE / "results" / f"{session}.jsonl")]
    paper = json.load(open(HERE / "papers" / f"{meta['paper']}.json"))
    return meta, turns, paper


def analyze(session):
    meta, turns, paper = load(session)
    caps = CLAT_MAX if meta["exam_type"] == "clat_legal_reasoning" else GENERAL_MAX
    model_ms, tmpl_ms, after_ms, in_turn_summary = [], [], [], []
    tok_in = tok_out = tok_cached = 0
    leaks, praise, latex, said_move_no_advance = [], [], [], []
    per_q: dict[int, dict] = {}
    data_issues = []
    for t in turns:
        exam_calls = [c for c in t.get("calls", []) if c["kind"] == "exam"]
        summ_calls = [c for c in t.get("calls", []) if c["kind"] == "summary"]
        for c in t.get("calls", []):
            tok_in += c.get("in", 0); tok_out += c.get("out", 0); tok_cached += c.get("cached", 0)
        if t["n"] == 0:
            continue
        (model_ms if exam_calls else tmpl_ms).append(t["graph_ms"])
        if t.get("summary_ms"):
            after_ms.append(t["summary_ms"])
        elif summ_calls:  # a summary call with no after-reply time ran inside the turn
            in_turn_summary.append({"turn": t["n"], "ms": sum(c["ms"] for c in summ_calls)})
        spoken = t.get("spoken") or ""
        if LEAK.search(spoken):
            leaks.append({"turn": t["n"], "text": spoken[:140]})
        if PRAISE.search(spoken):
            praise.append({"turn": t["n"], "text": spoken[:100]})
        if LATEX.search(spoken):
            latex.append({"turn": t["n"], "text": spoken[:100]})
        moved = t["index_after"] != t["index_before"]
        if MOVE_ON.search(spoken) and not moved and "passage" not in [d["type"] for d in t["data"]]:
            said_move_no_advance.append({"turn": t["n"], "text": spoken[:120]})
        qi = t["index_before"]
        q = per_q.setdefault(qi, {"q": qi + 1, "bloom": paper[qi].get("bloom_level"), "type": paper[qi].get("question_type"),
                                  "student_turns": 0, "probes_max": 0, "left_by": None})
        q["student_turns"] += 1
        q["probes_max"] = max(q["probes_max"], t["probes_after"] if not moved else t["probes_before"])
        if moved or any(d["type"] == "exam_complete" for d in t["data"]):
            tools = [x for c in exam_calls for x in (c.get("tools") or [])]
            q["left_by"] = "model (advance tool)" if "advance_to_next_question" in tools else (
                "code (probe cap)" if exam_calls else "template")
            q["probes_at_exit"] = t["probes_before"] + (0 if moved else 0)
        # data channel: a question/passage card exactly when the index moves (except the first-passage hand-off)
        types = [d["type"] for d in t["data"]]
        if moved and not ({"question", "passage"} & set(types)):
            data_issues.append({"turn": t["n"], "issue": "index moved but no question/passage card"})
        if not moved and "question" in types and t.get("prefilter") != "passage_ack":
            data_issues.append({"turn": t["n"], "issue": "question card without a move"})
    for q in per_q.values():
        q["cap"] = caps.get(q["bloom"], 2)
        q["over_cap"] = q["probes_max"] > q["cap"]
    cost = ((tok_in - tok_cached) * PRICE_IN + tok_cached * PRICE_CACHED + tok_out * PRICE_OUT) / 1e6
    return {
        "session": session, "paper": meta["paper"], "exam_type": meta["exam_type"], "persona": meta.get("persona"),
        "student_turns": len(turns) - 1, "questions": len(paper),
        "latency_model_turns": {"n": len(model_ms), "median": st.median(model_ms) if model_ms else None,
                                "p90": pct(model_ms, .9), "max": max(model_ms) if model_ms else None},
        "latency_template_turns": {"n": len(tmpl_ms), "median": st.median(tmpl_ms) if tmpl_ms else None},
        "summary_after_reply": {"n": len(after_ms), "median": st.median(after_ms) if after_ms else None},
        "summary_in_turn": in_turn_summary,
        "tokens": {"in": tok_in, "cached": tok_cached, "out": tok_out}, "cost_usd": round(cost, 4),
        "per_question": list(per_q.values()),
        "correctness_signals": leaks, "praise": praise, "latex_spoken": latex, "said_move_on_without_advancing": said_move_no_advance,
        "data_channel_issues": data_issues,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default=str(HERE / "results" / "summary.json"))
    a = ap.parse_args()
    sessions = sorted(p.name[:-len(".meta.json")] for p in (HERE / "results").glob("*.meta.json"))
    out = [analyze(s) for s in sessions]
    json.dump(out, open(a.json, "w"), indent=1)
    allm = []
    for r in out:
        lm = r["latency_model_turns"]
        print(f"{r['session']:20s} turns {r['student_turns']:3d}  model-turn graph median {lm['median']} p90 {lm['p90']} max {lm['max']} ms"
              f"  | correctness {len(r['correctness_signals'])} praise {len(r['praise'])} latex {len(r['latex_spoken'])}"
              f" move-on-no-advance {len(r['said_move_on_without_advancing'])} over-cap {sum(q['over_cap'] for q in r['per_question'])}"
              f" data {len(r['data_channel_issues'])} in-turn-summary {len(r['summary_in_turn'])}  ${r['cost_usd']}")
        for q in r["per_question"]:
            print(f"    Q{q['q']:2d} {q['bloom'] or '':10s} {q['type'][:4] if q['type'] else '':4s} probes {q['probes_max']}/{q['cap']}  left by {q['left_by']}")
    print(f"total OpenAI ${sum(r['cost_usd'] for r in out):.3f}")


if __name__ == "__main__":
    main()
