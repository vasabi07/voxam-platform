"""How good is the ingestion of one document? Scored against the PDF's own text layer. No model judges anything.

Textbook PDFs from NCERT carry their text, so the PDF itself is the reference. For one ingested document the script
reads the blocks back from Neo4j and measures:

  words      share of the PDF's words (3+ letters) found in the blocks (recall) and share of the blocks' words found in
             the PDF (precision; a low value means invented or garbled text)
  headings   numbered section headings in the PDF (such as "3.4 OHM'S LAW") found among the graph's section titles,
             and graph titles that appear nowhere in the PDF (invented headings)
  pages      for every block, the pages its text really sits on against the page range stored on it; and PDF pages that
             no block covers
  maths      "=" signs kept, LaTeX markers present, and flattened exponents such as "10-8" left in the text
  noise      running headers and bare page numbers that leaked into the text
  figures    images in the PDF against images attached to blocks
  size       block count, characters per block, empty blocks, questions and concepts generated

The numbers are mechanical. What the numbers cannot say (whether a heading is sensible, whether a formula is right)
is graded by reading a sample, noted in the report.

  docker exec -e EVAL_USER_ID=... -w /app python-api-1 /app/.venv/bin/python -m evals.ingestion.ingest_eval \\
      --doc ncert_xii_physics_current_electricity --pdf /tmp/ncert/physics_p1/leph103.pdf --out ingest_leph103.json
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[1]))

WORD = re.compile(r"[a-z]{3,}")
HEADING = re.compile(r"^(\d+\.\d+(?:\.\d+)?)\s+(\S.*)$")
LATEX_CMD = re.compile(r"\\[a-zA-Z]+|[{}$^_\\]")
FLAT_EXPONENT = re.compile(r"\b10\s?[–−-]\s?\d+\b")


def norm_words(text: str) -> list[str]:
    return WORD.findall(LATEX_CMD.sub(" ", text.lower()))


def pdf_pages(path: str) -> list[str]:
    import fitz
    with fitz.open(path) as d:
        return [p.get_text() for p in d]


def pdf_images(path: str) -> int:
    import fitz
    with fitz.open(path) as d:
        return sum(len(p.get_images(full=True)) for p in d)


def pdf_headings(pages: list[str]) -> list[str]:
    """Numbered headings written mostly in capitals, e.g. '3.4 OHM'S LAW'."""
    out = []
    for text in pages:
        for line in text.splitlines():
            m = HEADING.match(line.strip())
            if m:
                rest = re.sub(r"[^A-Za-z]", "", m.group(2))
                if len(rest) >= 4 and sum(c.isupper() for c in rest) / len(rest) > 0.8:
                    out.append(f"{m.group(1)} {m.group(2).strip()}")
    return list(dict.fromkeys(out))


def squash(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def read_graph(doc_id: str) -> dict:
    from neo4j import GraphDatabase
    d = GraphDatabase.driver(os.environ["NEO4J_URI"], auth=(os.environ["NEO4J_USER"], os.environ["NEO4J_PASSWORD"]))
    with d.session() as s:
        blocks = s.run("""MATCH (d:Document {documentId:$id})-[*1..4]->(b:ContentBlock) WITH DISTINCT b
                          RETURN b.section_title AS title, b.page_start AS p0, b.page_end AS p1, b.text_content AS text,
                                 coalesce(b.image_count, 0) AS images, b.chunk_index AS ci ORDER BY ci""", id=doc_id).data()
        qs = s.run("MATCH (q:Question) WHERE q.doc_id = $id RETURN count(q) AS n", id=doc_id).single()["n"]
        cs = s.run("""MATCH (d:Document {documentId:$id})-[*1..4]->(b:ContentBlock)-[:TEACHES]->(c:Concept)
                      RETURN count(DISTINCT c) AS n""", id=doc_id).single()["n"]
    d.close()
    return {"blocks": blocks, "questions": qs, "concepts": cs}


def evaluate(doc_id: str, pdf: str) -> dict:
    pages = pdf_pages(pdf)
    g = read_graph(doc_id)
    blocks = g["blocks"]
    pdf_text = "\n".join(pages)
    block_text = "\n".join(b["text"] or "" for b in blocks)

    # words
    pw, bw = Counter(norm_words(pdf_text)), Counter(norm_words(block_text))
    pset, bset = set(pw), set(bw)
    word_recall = len(pset & bset) / max(1, len(pset))
    word_precision = len(pset & bset) / max(1, len(bset))
    token_recall = sum(min(c, bw.get(w, 0)) for w, c in pw.items()) / max(1, sum(pw.values()))

    # headings
    heads = pdf_headings(pages)
    titles = list(dict.fromkeys(b["title"] or "" for b in blocks))
    squashed_titles = [squash(t) for t in titles]
    found = [h for h in heads if any(squash(h.split(" ", 1)[1]) in st or st in squash(h) for st in squashed_titles if st)]
    pdf_squash = squash(pdf_text)
    invented = [t for t in titles if t and squash(re.sub(r"^\d+(\.\d+)*\s*", "", t)) not in pdf_squash]

    # pages: where does each block's text really sit? Find 5-word runs from the start and the end of the block in the
    # PDF's pages (a run is distinctive; single words are not). Maths markup can break a run, so several are tried.
    page_seq = [" ".join(norm_words(p)) for p in pages]

    def find_page(words: list[str], from_end: bool) -> int | None:
        starts = range(max(0, len(words) - 5), -1, -7) if from_end else range(0, max(1, len(words) - 5), 7)
        for i in list(starts)[:6]:
            run = " ".join(words[i:i + 5])
            hits = [k + 1 for k, t in enumerate(page_seq) if run in t]
            if len(hits) == 1:
                return hits[0]
        return None

    rows = []
    for b in blocks:
        ws = norm_words(b["text"] or "")
        first, last = (find_page(ws, False), find_page(ws, True)) if len(ws) >= 12 else (None, None)
        rows.append({"title": b["title"], "stored": [b["p0"], b["p1"]],
                     "true": [min(first, last), max(first, last)] if first and last else None})
    measured = [r for r in rows if r["true"] and r["stored"][0] is not None]
    # a block is "tight" if the stored range is no wider than the true range plus one page and starts within one page of it
    tight = [r for r in measured if r["stored"][1] - r["stored"][0] <= (r["true"][1] - r["true"][0]) + 1
             and abs(r["stored"][0] - r["true"][0]) <= 1]
    covered = set()
    for b in blocks:
        if b["p0"] is not None and b["p1"] is not None:
            covered |= set(range(int(b["p0"]), int(b["p1"]) + 1))
    uncovered = [i for i in range(1, len(pages) + 1) if i not in covered]

    # maths and noise
    pdf_eq, blk_eq = pdf_text.count("="), block_text.count("=")
    latex = len(re.findall(r"\$[^$]+\$", block_text))
    flat = len(FLAT_EXPONENT.findall(block_text))
    header_lines = Counter()
    for line in block_text.splitlines():
        t = line.strip()
        if re.fullmatch(r"\d{1,3}", t) or t in {"Physics", "Rationalised 2023-24", "Rationalised 2023–24"} or re.fullmatch(r"(Physics|Chemistry|Mathematics)\s*\d*", t):
            header_lines[t] += 1

    return {
        "doc_id": doc_id, "pdf": os.path.basename(pdf), "pdf_pages": len(pages), "pdf_words": sum(pw.values()),
        "words": {"vocabulary_recall": round(word_recall, 3), "vocabulary_precision": round(word_precision, 3), "token_recall": round(token_recall, 3)},
        "headings": {"in_pdf": len(heads), "recovered": len(found), "missing": [h for h in heads if h not in found],
                     "graph_titles": len(titles), "invented": invented},
        "pages": {"blocks_measured": len(measured), "tight": len(tight),
                  "mean_stored_span": round(sum(r["stored"][1] - r["stored"][0] + 1 for r in measured) / max(1, len(measured)), 1),
                  "mean_true_span": round(sum(r["true"][1] - r["true"][0] + 1 for r in measured) / max(1, len(measured)), 1),
                  "pages_uncovered": uncovered, "rows": rows},
        "maths": {"equals_in_pdf": pdf_eq, "equals_in_blocks": blk_eq, "latex_expressions": latex, "flattened_exponents": flat},
        "noise": {"header_or_page_number_lines": sum(header_lines.values()), "examples": header_lines.most_common(5)},
        "figures": {"images_in_pdf": pdf_images(pdf), "images_attached": sum(b["images"] for b in blocks)},
        "size": {"blocks": len(blocks), "chars_per_block_mean": round(sum(len(b["text"] or "") for b in blocks) / max(1, len(blocks))),
                 "chars_per_block_max": max((len(b["text"] or "") for b in blocks), default=0),
                 "empty_blocks": sum(1 for b in blocks if not (b["text"] or "").strip()),
                 "questions": g["questions"], "concepts": g["concepts"]},
    }


def show(r: dict) -> None:
    w, h, p, m, n, f, s = (r[k] for k in ("words", "headings", "pages", "maths", "noise", "figures", "size"))
    print(f"{r['doc_id']}  ({r['pdf']}, {r['pdf_pages']} pages, {r['pdf_words']} words)")
    print(f"  words     recall {w['vocabulary_recall']:.1%} of vocabulary, {w['token_recall']:.1%} of tokens; precision {w['vocabulary_precision']:.1%}")
    print(f"  headings  {h['recovered']} of {h['in_pdf']} PDF headings recovered; {len(h['invented'])} of {h['graph_titles']} graph titles not in the PDF")
    print(f"  pages     {p['tight']} of {p['blocks_measured']} blocks have a tight page range; mean stored span {p['mean_stored_span']} pages against true {p['mean_true_span']}; uncovered pages {p['pages_uncovered']}")
    print(f"  maths     '=' kept {m['equals_in_blocks']} of {m['equals_in_pdf']}; LaTeX expressions {m['latex_expressions']}; flattened exponents {m['flattened_exponents']}")
    print(f"  noise     {n['header_or_page_number_lines']} header or page-number lines in the text")
    print(f"  figures   {f['images_attached']} attached of {f['images_in_pdf']} in the PDF")
    print(f"  size      {s['blocks']} blocks, {s['chars_per_block_mean']} chars each (max {s['chars_per_block_max']}), {s['empty_blocks']} empty; {s['questions']} questions, {s['concepts']} concepts")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--doc", required=True)
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--out")
    a = ap.parse_args()
    res = evaluate(a.doc, a.pdf)
    show(res)
    if a.out:
        (HERE / "results").mkdir(exist_ok=True)
        (HERE / "results" / a.out).write_text(json.dumps(res, indent=1))
