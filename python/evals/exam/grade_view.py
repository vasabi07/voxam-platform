"""Print a replay pass for grading by reading: question, key points, what the student said, and the reply.

  python -m evals.exam.grade_view --label baseline [--changed-only] [--session bio_strong]

Replies identical to the original live reply are marked SAME and keep the original label (grades.json).
Claude writes labels for the rest into results/grades_replay_<label>.json, using the labels in grades.json.
"""
import argparse
import json

from evals.exam.live import HERE, RESULTS


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", required=True)
    ap.add_argument("--changed-only", action="store_true")
    ap.add_argument("--session", default="")
    a = ap.parse_args()
    rows = [json.loads(x) for x in open(RESULTS / f"replay_{a.label}.jsonl")]
    papers, transcripts = {}, {}
    for r in rows:
        s = r["session"]
        if a.session and s != a.session:
            continue
        if s not in papers:
            meta = json.load(open(RESULTS / f"{s}.meta.json"))
            papers[s] = json.load(open(HERE / "papers" / f"{meta['paper']}.json"))
            transcripts[s] = {t["n"]: t for t in map(json.loads, open(RESULTS / f"{s}.jsonl"))}
        same = r["spoken"].strip() == r["orig_spoken"].strip()
        if a.changed_only and same:
            continue
        q = papers[s][r["index_before"]]
        prev = transcripts[s].get(r["n"] - 1, {}).get("spoken", "")
        print(f"=== {s} {r['n']}  Q{r['index_before'] + 1} ({q.get('bloom_level')}, {q.get('question_type')}) "
              f"probes {r['probes_before']}->{r['probes_after']} Q{r['index_before'] + 1}->Q{r['index_after'] + 1}"
              + ("  SAME" if same else ""))
        if r["probes_before"] == 0 or r["n"] <= 2:
            print("  Q:", q["text"][:200])
            print("  KP:", " | ".join(map(str, q.get("key_points") or [])))
            if q.get("correct_answer") and q.get("options"):
                print("  KEY:", q["correct_answer"])
        print("  EXAMINER BEFORE:", prev[:160])
        print("  STUDENT:", r["student"][:260])
        print(f"  ORIG [{r['orig_grade']}]:", r["orig_spoken"][:220])
        if not same:
            print("  NEW:", r["spoken"][:260], f"  ({r['graph_ms']} ms{', guardrail ' + r['violation'] if r.get('violation') else ''})")


if __name__ == "__main__":
    main()
