"""Print a compact reading sheet for grading the agent's answers by hand.

The grader (a person, or Claude reading) sees the question, the reference facts if there are any, the gold
pages versus the pages the agent actually cited, and the start of the answer. It does not call any model.

  python -m evals.chat.grade_view results/agent_runs.jsonl 0 25     # items 0..24
Grades go in data/grades.json as {"<id>": "C" | "P" | "W" | "A" | "X"}:
  C = key facts right, nothing contradicts the source      P = a key fact is missing or an example left out
  W = wrong, or says the document lacks something it has   A = correctly says the document does not cover it
  X = not-covered question but the agent answered anyway (answered from outside the document)
"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).parent


def main() -> None:
    path = Path(sys.argv[1])
    lo, hi = int(sys.argv[2]), int(sys.argv[3])
    limit = int(sys.argv[4]) if len(sys.argv) > 4 else 750
    rows = [json.loads(l) for l in open(path)]
    rows.sort(key=lambda r: r["id"])
    for r in rows[lo:hi]:
        gold = set(r["gold_pages"])
        cited = sorted({p[0] for p in r["cited_pages"] if p and p[0] is not None})
        flag = "NOT-COVERED-Q" if not gold else ""
        print(f"=== {r['id']} [{r['kind']}] {flag}\nQ: {r['q']}")
        if r.get("expected"):
            print(f"EXPECTED: {r['expected'][:260]}")
        print(f"gold pages {sorted(gold)} | cited pages {cited} | tools {r['tool_names']} | llm_calls {r['llm_calls']} | nothing_found {r['found_nothing']}")
        print(f"A: {r['answer'][:limit]}{' [...]' if len(r['answer']) > limit else ''}\n")


if __name__ == "__main__":
    main()
