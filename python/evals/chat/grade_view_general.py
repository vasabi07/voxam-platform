"""Reading sheet for grading general-chat answers by hand (no model is called).

Like grade_view.py, but general chat has no single attached document: each question has `gold`, a list of
(document, pages), and the agent's sources come back as (document, page) pairs. The sheet shows, for each question,
the question, the reference facts, the gold, whether a cited source overlaps the gold, the documents the answer was
built from, and the answer.

  python -m evals.chat.grade_view_general results/agent_general_new.jsonl data/questions_general.json 0 25 [chars]
Grades go in data/grades_general.json as {"<id>": "C"|"P"|"W"|"A"|"X"} (same letters as grade_view.py).
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).parent

# the eight original documents: id used by questions.json -> title shown in citations
ORIGINAL_TITLES = {
    "a9fc82eb-e79b-4ddb-97a1-5ddd8117cf49": "1795516664446_chapter1",
    "8b9d0d67-0f55-47e1-83f9-f95d0ae35d4a": "1768936532232_physics-chapter 3",
    "58103c43-939e-4570-bb4b-bcdef444b4c6": "chemistry_kinetics",
    "9616607f-1bb8-4724-b6c0-0b9f029fe388": "maths_real_numbers",
    "22d83d6d-76b8-4dd8-ae75-ac9670548af7": "cs_searching",
    "690971dc-19b2-4dbb-b6c1-d2bec4573857": "history_nationalism_europe",
    "3f0560f7-80ce-43ef-8a96-a83c7d5e1d7d": "macroeconomics_intro",
    "ab5023f1-6aa3-421e-b579-6f0d15206222": "tech_services_report",
}
TWIN_NEW = "ncert_xii_physics_current_electricity"   # the second copy of the old Current Electricity document


def pairs(r: dict) -> list[tuple[str, int, int]]:
    out = []
    for t in r.get("tools", []):
        for d, p in zip(t.get("docs", []), t.get("pages", [])):
            if p and p[0] is not None:
                out.append((d, p[0], p[1] or p[0]))
    return out


def gold_hit(r: dict, gold: list[dict]) -> str:
    src = pairs(r)
    if not gold:
        return "n/a"
    for d, a, b in src:
        for g in gold:
            if d == g["doc"] and any(a <= p <= b for p in g["pages"]):
                return "HIT"
    for d, a, b in src:
        for g in gold:
            if d == g["doc"]:
                return "right-doc-wrong-page"
    return "MISS"


def main() -> None:
    path, qpath = Path(sys.argv[1]), Path(sys.argv[2])
    lo, hi = int(sys.argv[3]), int(sys.argv[4])
    limit = int(sys.argv[5]) if len(sys.argv) > 5 else 1100
    qs = json.load(open(qpath))
    qs = {q["id"]: q for q in (qs["questions"] if isinstance(qs, dict) else qs)}
    rows = sorted((json.loads(l) for l in open(path)), key=lambda r: r["id"])
    for r in rows[lo:hi]:
        q = qs.get(r["id"], {})
        gold = q.get("gold")
        if gold is None and r.get("gold_pages"):
            title = ORIGINAL_TITLES.get(q.get("doc_id"), q.get("doc", ""))
            gold = [{"doc": title, "pages": r["gold_pages"]}]
            if "physics-chapter 3" in title:
                gold.append({"doc": TWIN_NEW, "pages": r["gold_pages"]})
        gold = gold or []
        src = pairs(r)
        docs = {}
        for d, a, b in src:
            docs.setdefault(d.replace("ncert_", "")[:30], set()).add(a if a == b else f"{a}-{b}")
        flag = "NOT-COVERED-Q" if not gold else gold_hit(r, gold)
        print(f"=== {r['id']} [{r['kind']}] retrieval:{flag}\nQ: {r['q']}")
        if r.get("expected"):
            print(f"EXPECTED: {r['expected'][:240]}")
        if gold and flag != "HIT":
            print("gold: " + "; ".join(f"{g['doc'].replace('ncert_', '')[:28]} p{g['pages']}" for g in gold))
            print("cited: " + ("; ".join(f"{d} p{sorted(v, key=str)}" for d, v in docs.items()) or "none")
                  + f" | tools {r['tool_names']} | nothing_found {r['found_nothing']}")
        elif not gold:
            print(f"cited: {len(docs)} docs | tools {r['tool_names']} | nothing_found {r['found_nothing']}")
        a = r["answer"]
        print(f"A: {a if len(a) <= limit else a[:limit - 220] + " [...] " + a[-220:]}\n")


if __name__ == "__main__":
    main()
