"""Stress the retrieval step alone: how does search behave when the question is not a clean textbook sentence?

Same setup as general_retrieval_eval (no document attached, 21 documents, hybrid vector + keyword search, gold =
(document, pages) written by hand). Every probe is a rewrite of a question that search already answers, so a drop in
hit rate is caused by the rewrite and nothing else. Nothing here calls a chat model; the only paid calls are the query
embeddings (about $0.00002 each, cached on disk).

Failure modes probed
  typos        letters swapped or dropped in longer words
  keywords     the question cut to its five main words, the way people type into a search box
  verbose      the question buried in chatty context
  paraphrase   a student's own words instead of the book's (hand-written for a set of questions)
  fragment     follow-up style messages with no subject ("and what about its units?") that only make sense with history
  legs         vector search alone, keyword search alone, and both fused, on the plain question
  no-answer    questions the documents do not cover: can the best cosine score tell them from covered ones?

  docker exec -e EVAL_USER_ID=... -w /app python-api-1 /app/.venv/bin/python -m evals.chat.retrieval_stress
"""
from __future__ import annotations

import json
import os
import random
import re
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[1]))

from evals.chat import retrieval_eval as RE  # noqa: E402
from evals.chat.general_retrieval_eval import gold_of, is_gold  # noqa: E402

STOP = set("""a an the is are was were be been being do does did can could should would will what which who whom whose when where why how
of in on at to for from by with about into than then that this these those it its and or but if so as i me my we you your please tell
explain describe say give some any there their them they his her he she also just only very much many more most does state define""".split())

# a student's own words. Gold is the same as the original question.
PARAPHRASE = {
    "G001": "when i charge a rod by rubbing, does the total amount of charge change or stay constant?",
    "G003": "if a pair of opposite charges is placed in a uniform field, how much twisting force does it feel?",
    "G004": "how is the total electric field going out of a closed surface connected to the charge inside?",
    "G005": "field near a huge flat charged plate - is it the same everywhere?",
    "G007": "if i know the potential everywhere how do i get the electric field?",
    "G008": "i put an insulator between the plates of a capacitor, what happens to how much charge it can hold?",
    "G009": "why doesnt a person inside a car get hurt when lightning strikes it?",
    "G010": "two capacitors connected end to end, what single capacitor could replace them?",
    "G011": "how many joules are stored in a charged capacitor?",
    "G013": "current is proportional to voltage - when is this statement true and when not?",
    "G014": "how fast do the electrons actually move along a wire when current flows?",
    "G015": "why does a bulb filament resistance go up when it glows?",
    "G016": "what two conservation based rules help me find unknown currents in a network?",
    "G017": "how do i know no current flows through the meter in a bridge circuit?",
    "G018": "my battery says 12 v but gives less when connected, why?",
    "G021": "force on a moving charge when both e and b are present",
    "G023": "relation between the b field integral around a loop and the current passing through it",
    "G024": "field in the middle of a long wound wire carrying current",
    "G025": "how is one ampere fixed using two wires placed parallel to each other",
    "G031": "which materials are repelled by a magnet and which are pulled in?",
    "G033": "how is the voltage in a coil related to how fast the field through it changes?",
    "G034": "why does the induced current always fight the change that caused it?",
    "G038": "how does a coil spinning between magnets give ac?",
    "G039": "what single number tells the heating effect of alternating current?",
    "G042": "at which frequency does current peak in an lcr circuit?",
    "G044": "how does a transformer raise the voltage and what happens to the current?",
    "G046": "maxwell's extra current that flows between capacitor plates, what is it?",
    "G047": "how are e and b arranged with respect to each other in light?",
    "N001": "how do i know if a number can not be written as a fraction",
    "N007": "who ruled france during the time when thousands were executed on the guillotine?",
    "N010": "what happens inside a neuron when it fires, with sodium and potassium?",
    "N016": "how to find cell potential when concentrations are not 1 molar",
    "N018": "how do i calculate the mass of copper deposited by passing a given current for some time",
    "N020": "ways to calculate the total income of a country",
    "N022": "index used to convert nominal gdp into real gdp",
}

# follow-up messages with no subject. The right answer needs the earlier turn, so a hit here is luck or keyword overlap.
FRAGMENTS = [
    ("and what about its units?", "unknown"), ("why is that?", "unknown"), ("can you give an example?", "unknown"),
    ("explain it more simply", "unknown"), ("what is the formula for that", "unknown"),
    ("and for a sphere?", "unknown"), ("what happens if it is doubled?", "unknown"),
    ("summarise the above", "unknown"), ("next topic please", "unknown"), ("go on", "unknown"),
]

# not covered: close to the material or far from it
NO_ANSWER = [
    "What are eddy currents and where are they used?", "What is the Curie temperature of a ferromagnet?",
    "How does a Van de Graaff generator work?", "State the photoelectric equation of Einstein.",
    "What is the Krebs cycle?", "What was the Russian Revolution of 1917 about?",
    "What is the Higgs boson?", "How do vaccines train the immune system?", "What is the capital of Australia?",
    "Write a poem about the moon.", "What is the derivative of x squared?", "Explain the rules of cricket.",
    "How does photosynthesis work?", "What is the quadratic formula?", "Who wrote the Indian constitution?",
    "What is Newton's third law?", "How does a diode work?", "What is the Bohr model of the atom?",
    "Explain the greenhouse effect on Venus.", "What is inflation and how is it measured by CPI?",
    "How do I install Python on Windows?", "What is the boiling point of ethanol?",
    "What is the structure of DNA?", "How does a refrigerator work?", "What is the Pythagorean triple 3 4 5?",
    "Who was Mahatma Gandhi?", "What is a prime number?", "How do I write a cover letter?",
]


def short(q: str) -> str:
    words = [w for w in re.findall(r"[A-Za-z0-9'+\-]+", q) if w.lower() not in STOP]
    return " ".join(words[:5])


def verbose(q: str) -> str:
    return ("Hi, I am in class 12 and my board exams are close. My teacher mentioned this in class today and I got a "
            f"bit confused, so could you please help me understand this: {q} Please keep it simple and short, thanks!")


def search(driver, emb, q: str):
    return RE.run_legs(driver, q, emb(q), "")


def rank_hits(ranking, cat, gold):
    rel = [is_gold(cat[b], gold) == 2 for b in ranking if b in cat]
    return {f"hit@{k}": int(any(rel[:k])) for k in (1, 3, 5)}


def rate(rows, k):
    return round(sum(r[k] for r in rows) / len(rows), 3) if rows else None


def main() -> None:
    from neo4j import GraphDatabase
    driver = GraphDatabase.driver(os.environ["NEO4J_URI"], auth=(os.environ.get("NEO4J_USER") or os.environ.get("NEO4J_USERNAME"),
                                                                 os.environ["NEO4J_PASSWORD"]))
    cat = RE.load_catalogue(driver)
    emb = RE.Embedder()
    new = json.load(open(RE.DATA / "questions_general.json"))["questions"]
    orig = json.load(open(RE.DATA / "questions.json"))
    qs = [q for q in new + orig if gold_of(q)]
    rng = random.Random(7)
    out = {"n_questions": len(qs), "variants": {}, "legs": {}, "no_answer": {}, "fragments": []}

    def run_variant(name, items):
        rows = []
        for q, text in items:
            legs = search(driver, emb, text)
            rows.append({"id": q["id"], "text": text, **rank_hits(legs["hybrid"], cat, gold_of(q))})
        out["variants"][name] = {"n": len(rows), "hit@1": rate(rows, "hit@1"), "hit@3": rate(rows, "hit@3"), "hit@5": rate(rows, "hit@5"),
                                 "misses_at_5": [r["id"] + ": " + r["text"][:90] for r in rows if not r["hit@5"]][:14]}

    run_variant("plain", [(q, q["q"]) for q in qs])
    run_variant("typos", [(q, RE.add_typos(q["q"], rng)) for q in qs])
    run_variant("keywords", [(q, short(q["q"])) for q in qs])
    run_variant("verbose", [(q, verbose(q["q"])) for q in qs])
    byid = {q["id"]: q for q in qs}
    run_variant("paraphrase", [(byid[i], t) for i, t in PARAPHRASE.items() if i in byid])
    # the plain version of exactly the paraphrased questions, to compare like with like
    run_variant("paraphrase_plain_same_questions", [(byid[i], byid[i]["q"]) for i in PARAPHRASE if i in byid])

    # vector alone, keyword alone, both fused, on the plain question
    legs_rows = {"vector": [], "keyword": [], "hybrid": []}
    for q in qs:
        legs = search(driver, emb, q["q"])
        for name in legs_rows:
            legs_rows[name].append(rank_hits(legs[name], cat, gold_of(q)))
    out["legs"] = {n: {k: rate(r, k) for k in ("hit@1", "hit@3", "hit@5")} for n, r in legs_rows.items()}

    # subject-less follow-ups: what comes back, and from where
    for text, _ in FRAGMENTS:
        legs = search(driver, emb, text)
        out["fragments"].append({"q": text, "top_cosine": round(legs["top_cosine"], 3),
                                 "top3": [f"{cat[b]['title'][:34]} p{cat[b]['page_start']}" for b in legs["hybrid"][:3] if b in cat]})

    # can the best cosine score tell "not covered" from "covered"?
    cov = [search(driver, emb, q["q"])["top_cosine"] for q in qs]
    unc = [search(driver, emb, t)["top_cosine"] for t in NO_ANSWER]
    best = max(((t, (sum(c >= t for c in cov) + sum(u < t for u in unc)) / (len(cov) + len(unc))) for t in [x / 100 for x in range(20, 90)]),
               key=lambda x: x[1])
    srt = lambda v: sorted(v)
    out["no_answer"] = {"covered_n": len(cov), "uncovered_n": len(unc),
                        "covered_cosine_p10_median_p90": [round(srt(cov)[len(cov) // 10], 3), round(srt(cov)[len(cov) // 2], 3), round(srt(cov)[9 * len(cov) // 10], 3)],
                        "uncovered_cosine_min_median_max": [round(min(unc), 3), round(srt(unc)[len(unc) // 2], 3), round(max(unc), 3)],
                        "best_single_threshold": best[0], "accuracy_at_that_threshold": round(best[1], 3),
                        "covered_below_threshold": sum(c < best[0] for c in cov), "uncovered_below_threshold": sum(u < best[0] for u in unc),
                        "uncovered_above_threshold": [t for t, u in zip(NO_ANSWER, unc) if u >= best[0]]}
    emb.save()
    json.dump(out, open(RE.RESULTS / "retrieval_stress.json", "w"), indent=1)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
