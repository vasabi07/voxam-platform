# Document ingestion: Nov 2025 → Oct 2026

How an uploaded PDF becomes a graph of chapters, sections, passages,
concepts and questions, and how the extraction stack changed five times
before landing on Mistral OCR. Sources: 13 commits (the Dec-Jan
experiments landed together in the Jan 25 bundle, the Mistral path in the
May 14 bundle), the OCR evaluation results in
`python/archive/evaluation/results/`, the February pipeline review
(`docs/notes/INGESTION_REMAINING_ISSUES.md`,
`python/agents/INGESTION_PIPELINE_ARCHITECTURE.md`), the `chapter1.pdf`
comparison recorded in `CLAUDE.md`, and the October review.
Decisions: `docs/decisions/0008`, `0009`.

## TL;DR
- **v0 (Nov 3, 2025):** Unstructured `partition_pdf` chunked "by title",
  gpt-4o-mini image captions, gpt-4.1 questions saved as one JSON blob per
  chunk.
- **Dec → Jan:** whole alternative pipelines (Gemini 2.5 Flash, then Llama-4-Scout after Gemini blocked copyrighted textbooks),
  an OCR bake-off (Granite-Docling, olmOCR-2, Llama 4 Maverick, Gemini,
  PyMuPDF), and a "fast path": PyMuPDF text, an LLM to rebuild the
  hierarchy, OCR only for pages whose text extraction looks garbled.
- **Feb 25:** quality fixes found by inspecting the output. Questions were
  linked to all 6-7 concepts of a block (now 1-3), **69% of MCQ answers were
  "A"** (now shuffled), long-answer questions had empty model answers.
- **May:** **Mistral OCR 3** does the whole PDF in one call with real
  heading levels, LaTeX and figure positions. On `chapter1.pdf`: **9 real
  sections vs 14 noisy, 10 figures attached vs 0**, about 3 s for 13 pages,
  $0.001-0.002 per page.
- **Oct:** the Gemini fallback turned out never to have worked after May
  (an SDK that was never in the lockfile); fixed. The legacy Unstructured
  path (473 lines) was archived.

## What it is today
Upload: presigned URL → R2/MinIO → `/ingest` → Celery (`ingestion` queue)
→ `IngestionPipeline.ingest_document_fast`:
1. **Extract:** Mistral OCR when `MISTRAL_API_KEY` is set (markdown with
   `#/##/###`, LaTeX, figure bboxes and images). On API errors it falls
   back to PyMuPDF with per-page OCR for garbled pages.
2. **Structure:** headings → Chapter / Section; blocks per section.
3. **Images:** upload, caption, flag non-educational ones (logos, page
   furniture) so questions never target them.
4. **Enrich:** a 2-3 sentence contextual prefix per block (Anthropic-style
   "Contextual Retrieval"), then embeddings.
5. **Concepts:** LLM-extracted (never `REQUIRES` for uploads, decision 0009).
6. **Questions:** per block, Bloom/difficulty/type mix, each tagged with
   1-3 tested concepts and an optional figure reference; options shuffled.
7. **Persist:** `Document → Chapter → Section → ContentBlock → Concept →
   Question` in Neo4j. Document status READY or FAILED in Postgres;
   pages deducted on success.

---

## 1. Timeline

### Phase 0: Unstructured (Nov 2025)
`9435a8a`. `partition_pdf(chunking_strategy="by_title")`. Composite chunks
got captions from gpt-4o-mini for embedded images; tables were kept as
objects. Questions came from gpt-4.1 as a `QuestionSet` per chunk (a JSON
blob on a node). The design note at the top of the file reads:
`user -> document -> topics -> chunks(embeddings) -> questions`.
- `8b21abc` (Nov 28): embeddings and Neo4j persistence, plus the vector and
  fulltext indexes that chat retrieval needs.

### Phase 1: The bake-off (Dec 2025 → Jan 2026, landed Jan 25 in `cb2c19e`)
Three lines of work ran in parallel:
- **Whole alternative pipelines.** `gemini_ingestion.py` replaced
  Unstructured with Gemini 2.5 Flash, for scanned and handwritten PDFs and
  hierarchical structuring. `llama_ingestion.py` then replaced Gemini with
  Llama-4-Scout on DeepInfra, because Gemini **blocked copyrighted
  educational content**, and for structured JSON output and a 320k context
  (about 120 pages). Both are now in `python/archive/`.
- **An OCR evaluation harness** (`archive/evaluation/`) over 4 test
  documents (CS, physics, chemistry, biology; 83 pages), with weighted
  criteria (text 30%, tables 20%, equations 20%, diagrams 10%, speed 10%,
  cost 10%):

  | Method | Result |
  |---|---|
  | PyMuPDF | about 0.005 s/page, full text, but garbled maths (`Dt → 0`, dropped digits in `1.90 × 10⁻⁴`) |
  | Gemini vision | about 5.5 s/page; estimated $60-80 per 1,000 pages |
  | Granite-Docling (local) | 4.2 s/page, full text on all 83 pages |
  | olmOCR-2, Llama 4 Maverick | sample runs only (12 and 6 pages), about 5.0 and 1.7 s/page |

  The scoring template was never filled in; the decision came later and
  from a different candidate (Phase 4).
- **The fast path** (`ingest_document_fast`): PyMuPDF text first;
  `lib/encoding_check.py` detects garbled pages (math symbols, scattered
  equation layouts, multi-column artifacts) and sends **only those pages**
  to OCR (olmOCR-2 / Gemini); an LLM rebuilds the chapter/section
  hierarchy from the text (`create_hierarchy_with_llm`); a Gemini classifier
  plus captioner handles images.

### Phase 2: Reliability and quality (Feb 2026)
- `48816b6` (Feb 17): chunked OCR with progress tracking; **pages deducted
  only after a successful ingest**; Neo4j relationship names fixed
  (`HAS_CONTENT_BLOCK`, `HAS_QUESTIONS`).
- `148f718` (Feb 25), fixes found by reading the generated data:
  - **`TESTS` over-linking:** each question was linked to every concept in
    its block (6-7). Concepts are now extracted first and passed to
    question generation, which tags **1-3 specific concepts**;
  - **answer bias:** **69% of MCQ correct answers were "A"**. A
    post-processing shuffle balances A/B/C/D;
  - **empty model answers** for long-answer questions;
  - clearer difficulty criteria;
  - **one `Question` node per question** replaced the `QuestionSet` JSON
    blobs (so mastery and QP selection can address single questions);
  - concept extraction moved to Qwen3-32B (Groq), questions to gpt-oss-120b (Cerebras).
- The **February review** listed open flaws: no retry on image
  descriptions, a hierarchy fallback that dumps everything into one
  "Document Content" chapter, chunk indices hallucinated out of range, no
  images from DOCX/PPTX, credits charged on partial success, hardcoded models.

### Phase 3: Images for exams (May 9, 2026)
`cf2f074`:
- questions now persist `image_key`, `image_description` and `figure_ref`.
  **The Cypher `MERGE` had been silently dropping all three**;
- `/start-exam-session` signs per-session image URLs instead of pinning a
  public bucket URL;
- generation writes an **orienting clause** for figure questions ("The
  diagram shows... Which X?") so it works when spoken;
- a captioner flags **non-educational images**, so they're shown but never examined.
- `mistralai` was **missing from the dependencies entirely**; pinned
  `>=1.0,<2.0` (v2 removed the import the OCR helper used).

### Phase 4: Mistral OCR becomes the default (May 2026, landed May 14 in `3c655b5`)
`_build_blocks_from_mistral_pages()` turns Mistral OCR 3's per-page
markdown into blocks. One API call replaces PyMuPDF + LLM hierarchy +
image classifier + captioner. On `chapter1.pdf`:

| | Legacy path | Mistral |
|---|---|---|
| Sections | 14, noisy: invented 6.4/6.5, promoted "Activity 6.2" to a section, missed 6.1, 6.1.4, 6.2, 6.2.1, 6.3 | **9 real** |
| Maths | `Dt → 0`, dropped digits | `$\Delta t \rightarrow 0$` |
| Figures attached | **0** (a silent Gemini 403 in the classifier) | **10**, to the right sections |
| Cost / time | n/a | $0.001-0.002/page, about 3 s for 13 pages |

Also in that bundle: **regex heading classification** (`_classify_heading`)
for the non-Mistral path (the review's "Flaw 2"), and **contextual
prefixes** before embedding (on by default; tied the baseline in the
retrieval A/B, see `03-chat-rag.md`).
- `6090e52` (May 17): passage-level `stt_keyterms` for the voice examiner.

### Phase 5: Review (Oct 2026)
- `aed653b`: the Gemini helper imported `google.generativeai`, which **was
  never in `uv.lock` at any point in history** (the dependency is
  `google-genai`). So the May "switch to the official SDK" could never run
  as committed, and every Gemini OCR or caption call on the fallback path
  returned "unavailable" from May 14 to Oct 21. Unnoticed, because Mistral
  handles the default path. Ported to `google-genai`, with tests.
- `201277f`: the Unstructured `ingest_document` path and its helpers (8
  definitions, 473 lines) cut to `archive/ingestion_workflow_legacy.py`;
  the Gemini and Llama pipelines and the evaluation harness archived.
- Open (review A11): `expected_time` is generated in **minutes** but treated
  as **seconds** downstream; `basic` vs CLAT's `foundation` labels.

---

### Phase 6: Vision on every page, measured (Nov to Dec 2026)
- The default OCR for the portfolio runs is Qwen3-VL-30B reading each page
  (ADR 0019); Mistral OCR stays in the code. The legacy PyMuPDF path is only
  the fallback.
- Measured on NCERT Class XII Physics chapter 3 against the PDF's own text
  layer (`evals/ingestion/`): headings recovered 5 of 12 on the legacy path,
  11 to 12 of 12 with page vision; flattened exponents 17 to 7; LaTeX
  expressions 0 to about 690; header and page-number noise 148 lines to 0;
  figures attached 0 to 12-13 of 55. Two runs of the same chapter differed
  (15 and 14 blocks), so results are quoted as ranges.
- A silent failure found on the way: a non-200 response from OpenAI left the
  whole chapter without context prefixes and logged nothing (now logged).
- Why not a rule-based hybrid (text layer for prose pages, vision for the
  rest): the workspace takes any upload, and per-page rules multiply (ADR
  0032). Not built and not measured; planned as a side comparison.

---

### Phase 7: Option labels after the shuffle (Dec 3, 2026)
The MCQ shuffle (Feb) moved options that still carried the model's printed "A." / "B." labels, and set the key
by the new position. The screen relabels by position, so students never saw it, but the examiner and the grader
read the stale labels: 1,070 of the 1,121 stored MCQs with printed letters had them out of order (found by the
voice exam eval). Ingestion now strips the label before shuffling (`lib/mcq_options.clean_options`); stored
questions are relabelled by position where models read them, so no migration was needed. Separately, one
calculated answer key was simply wrong (a Wheatstone bridge, 75 ohm for 300): question generation has no check
that a calculated key matches its own key points.

## 2. v0 vs now
| | v0 (Nov 2025) | Now |
|---|---|---|
| Extraction | Unstructured `partition_pdf` | Mistral OCR 3 (one call); PyMuPDF + targeted OCR fallback |
| Structure | "by title" chunks | Real heading levels → Chapter/Section; regex heading detection on the fallback |
| Maths | as extracted | LaTeX |
| Images | captions per composite chunk | Figures placed by bbox, captioned, non-educational flagged, signed per session |
| Concepts | none | 1-3 tested concepts per question; no auto prerequisites for uploads |
| Questions | `QuestionSet` JSON blob per chunk | One `Question` node each; shuffled options; orienting clause for figures |
| Retrieval prep | embedding | Contextual prefix + embedding; vector and fulltext indexes |
| Runs | inline | Celery `ingestion` queue; READY/FAILED; pages on success; progress in Redis |
| Formats | PDF | PDF, DOCX, PPTX, Markdown, images |

## 3. Patterns worth remembering
1. **Read your generated data.** The worst quality bugs (69% "A",
   every-concept linking, empty model answers, dropped image fields) were
   invisible to tests and obvious in a sample of the output.
2. **One good API call beat a pipeline of four.** Hierarchy, maths and
   figures improved together when extraction stopped being stitched from
   parts.
3. **Fallbacks rot.** The Gemini path broke twice (a 403 before May, a
   missing package after) because the default path never exercised it.
   Fallbacks need their own test.
4. **Finish the bake-off, or write down why not.** The OCR harness had a
   scoring rubric that was never filled in; the decision was made on a
   later, cleaner head-to-head. Fine, but it should have been recorded then.
5. **Silent `MERGE` drops are a class.** Image fields (May) and, elsewhere,
   inserts missing client-generated ids: write paths need round-trip tests.

## 4. Still weak
`expected_time` units and difficulty labels (A11 #1-#2); no images from
DOCX/PPTX; credits charged in full on partial success; hardcoded model
chains; a 4,100-line module (A11 #4); no golden-file test of the Mistral
path on a known PDF (A11 #6). No check that a calculated MCQ key agrees with its key points (Dec 2026).

## 5. Interview talking points
- "I ran an OCR bake-off across five methods and four subjects, then
  replaced a four-stage pipeline with one OCR call: 9 real sections instead
  of 14 noisy ones, and 10 figures attached instead of 0."
- "Reading the generated data found that 69% of MCQ answers were 'A'."
- "The fallback path was broken for five months because the happy path
  never touched it. Fallbacks need their own tests."
