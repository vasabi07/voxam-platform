#!/usr/bin/env python3
"""Ingest a folder of chapter PDFs into the eval account, through the production pipeline.

Used to grow the chat eval corpus with chapters from neighbouring classes (so search has to tell similar material
apart). Each PDF is recognised by the title on its first pages, so file names do not matter. The documents are
stored for the eval user exactly like an upload: the same `ingest_document_fast` the Celery task calls, the same
models (gpt-4.1 for structure and concepts, gpt-4o-mini for figures, Mistral OCR for text). It writes to Neo4j only
(no Postgres row, no R2 file), like the first eight eval documents.

  # inside the API container
  docker cp eval_docs/ncert python-api-1:/tmp/ncert
  docker exec -e EVAL_USER_ID=$EVAL_USER_ID -w /app python-api-1 /app/.venv/bin/python scripts/ingest_eval_docs.py /tmp/ncert            # dry run
  docker exec -e EVAL_USER_ID=$EVAL_USER_ID -w /app python-api-1 /app/.venv/bin/python scripts/ingest_eval_docs.py /tmp/ncert --apply --only "Current Electricity"
  ... then without --only for the rest. Add --no-questions to skip question generation. Concepts are still extracted
  (they power concept search); only the practice questions are skipped, which the chat eval never reads.

Re-running a document does not replace it: it MERGEs by block id, so a re-run with fewer blocks leaves the old extra
blocks behind. Ingest each file once (use --skip for the ones done), or delete the document's nodes first.
"""
import argparse
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from dotenv import load_dotenv

load_dotenv()

# title words on the first pages -> (document id, title shown in the app, short label for the eval)
CHAPTERS = [
    (r"electric\s+charges\s+and\s+fields", "ncert_xii_physics_electric_charges_fields", "Physics XII: Electric Charges and Fields"),
    (r"electrostatic\s+potential\s+and\s+capacitance", "ncert_xii_physics_electrostatic_potential", "Physics XII: Electrostatic Potential and Capacitance"),
    (r"current\s+electricity", "ncert_xii_physics_current_electricity", "Physics XII: Current Electricity"),
    (r"moving\s+charges\s+and\s+magnetism", "ncert_xii_physics_moving_charges_magnetism", "Physics XII: Moving Charges and Magnetism"),
    (r"magnetism\s+and\s+matter", "ncert_xii_physics_magnetism_matter", "Physics XII: Magnetism and Matter"),
    (r"electromagnetic\s+induction", "ncert_xii_physics_electromagnetic_induction", "Physics XII: Electromagnetic Induction"),
    (r"alternating\s+current", "ncert_xii_physics_alternating_current", "Physics XII: Alternating Current"),
    (r"electromagnetic\s+waves", "ncert_xii_physics_electromagnetic_waves", "Physics XII: Electromagnetic Waves"),
    # neighbours of documents already in the graph: another class, same subject
    (r"number\s+systems?", "ncert_ix_maths_number_systems", "Maths IX: Number Systems"),
    (r"neural\s+control\s+and\s+coordination", "ncert_xi_biology_neural_control", "Biology XI: Neural Control and Coordination"),
    (r"electro-?\s*chemistry", "ncert_xii_chemistry_electrochemistry", "Chemistry XII: Electrochemistry"),
    (r"the\s+french\s+revolution", "ncert_ix_history_french_revolution", "History IX: The French Revolution"),
    (r"national\s+income\s+accounting", "ncert_xii_economics_national_income", "Economics XII: National Income Accounting"),
]
OCR_DOLLARS_PER_PAGE = 0.002   # Mistral OCR, upper estimate; the rest (structure, concepts, questions) is gpt-4.1


def first_pages_text(path: Path, pages: int = 3) -> tuple[str, int]:
    import fitz  # PyMuPDF
    with fitz.open(path) as doc:
        return " ".join(doc[i].get_text() for i in range(min(pages, len(doc)))), len(doc)


def identify(text: str):
    low = " ".join(text.lower().split())
    # the more specific title first, so "force and laws of motion" is not taken for "laws of motion"
    for pat, doc_id, label in sorted(CHAPTERS, key=lambda c: -len(c[0])):
        if re.search(pat, low):
            return doc_id, label
    return None, None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--only", help="ingest only the file whose label contains this text")
    ap.add_argument("--skip", action="append", default=[], help="skip files whose label contains this text (repeatable); use it for documents already ingested")
    ap.add_argument("--no-questions", action="store_true")
    args = ap.parse_args()
    user_id = os.environ.get("EVAL_USER_ID")
    if not user_id:
        sys.exit("Set EVAL_USER_ID to the eval user's id.")

    found = []
    for pdf in sorted(Path(args.folder).rglob("*.pdf")):
        if re.search(r"(an|ps|a1|dd)\.pdf$", pdf.name):      # answers, prelims, appendix: not chapters
            continue
        text, pages = first_pages_text(pdf)
        doc_id, label = identify(text)
        print(f"{pdf.name:34s} {pages:4d} pages  ->  {label or 'NOT RECOGNISED'}")
        if doc_id:
            found.append((pdf, doc_id, label, pages))
    missing = [lbl for _, _, lbl in CHAPTERS if lbl not in {f[2] for f in found}]
    print(f"\n{len(found)} recognised; missing: {missing or 'none'}")
    total_pages = sum(f[3] for f in found)
    print(f"{total_pages} pages: OCR about ${total_pages * OCR_DOLLARS_PER_PAGE:.2f} at most; structure, concepts and questions on gpt-4.1 come on top.")
    if not args.apply:
        print("Dry run. Pass --apply (and --only to start with one file).")
        return

    from ingestion_workflow import IngestionPipeline
    pipeline = IngestionPipeline({"vision_llm": "gpt-4o-mini", "text_llm": "gpt-4.1"})
    for pdf, doc_id, label, pages in found:
        if args.only and args.only.lower() not in label.lower():
            continue
        if any(x.lower() in label.lower() for x in args.skip):
            continue
        t0 = time.time()
        print(f"\n=== {label}  ({pages} pages)")
        res = pipeline.ingest_document_fast(file_path=str(pdf), doc_id=doc_id, user_id=user_id,
                                            title=doc_id, generate_questions=not args.no_questions)
        print(f"    blocks {res.get('content_blocks')}, chapters {res.get('chapters')}, sections {res.get('sections')}, "
              f"questions {res.get('questions')}, {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
