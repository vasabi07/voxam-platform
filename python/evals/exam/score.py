"""Count read grades for a replay pass: python -m evals.exam.score --label baseline [--label v2 ...]"""
import argparse
import json
from collections import Counter

from evals.exam.live import RESULTS

PROBE = ["targeted", "cued", "leading", "redundant", "generic", "wrong"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", action="append", required=True)
    ap.add_argument("--rubric", default="grades", help="grades (rubric 1) or grades2 (rubric 2: cued separated from leading)")
    a = ap.parse_args()
    for label in a.label:
        g = json.load(open(RESULTS / f"{a.rubric}_replay_{label}.json"))
        c = Counter(v for d in g.values() for v in d.values())
        content = sum(c[k] for k in PROBE)
        adv = {k: v for k, v in c.items() if k.startswith("advance")}
        good = c["targeted"] + c["cued"]
        print(f"{label}: GOOD {good}/{content} ({100 * good / max(content, 1):.0f}%) | " + ", ".join(f"{k} {c[k]} ({100 * c[k] / max(content, 1):.0f}%)" for k in PROBE)
              + f" | handled {c['handled']} | " + ", ".join(f"{k[8:]} {v}" for k, v in sorted(adv.items())))
        per = {s: Counter(d.values()) for s, d in g.items()}
        for s, cc in per.items():
            n = sum(cc[k] for k in PROBE)
            print(f"   {s:20s} targeted {cc['targeted']}/{n}  leading {cc['leading']}  redundant {cc['redundant']}  generic {cc['generic']}  wrong {cc['wrong']}")


if __name__ == "__main__":
    main()
