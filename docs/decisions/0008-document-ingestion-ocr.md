# 0008 - Ingestion: Mistral OCR first, PyMuPDF fallback

- **Status:** Superseded by 0019 (for the portfolio sprint; the Mistral path stays in code as the default)
- **Date:** 2026-05 (Mistral path); evaluations 2025-12 → 2026-04
- **Area:** workspace document ingestion

## Context
Students upload textbook chapters with headings, equations, tables and
figures. Everything downstream (chunking, concepts, questions, retrieval,
spoken questions) depends on getting **hierarchy, maths and figures** right.
The stack went through Unstructured, then Gemini- and Llama-based
pipelines, then PyMuPDF text with an LLM inferring the hierarchy, a Gemini
image classifier and gpt-4o-mini captions.

## Options considered
Four test documents (CS, physics, chemistry, biology; 83 pages), harnesses in
`python/archive/evaluation/`, outputs in `archive/evaluation/results/`:

| Approach | What we saw | Verdict |
|---|---|---|
| PyMuPDF text only | about 0.005 s/page, but garbled maths (`Dt → 0`, dropped digits in `1.90 × 10⁻⁴`) | Kept only as the fast fallback |
| Gemini vision OCR | about 5.5 s/page; estimated $60-80 per 1,000 pages | Replaced |
| Granite-Docling (local, 258M) | 4.2 s/page locally; complete text on all 83 pages | Not adopted: slow locally; superseded by Mistral OCR |
| olmOCR-2 (DeepInfra), Llama 4 Maverick (Groq) | Sample runs only (3 pages per document: 12 and 6 pages); about 5.0 s/page and 1.7 s/page. The weighted quality scoring in the harness was never completed | Not pursued once Mistral OCR was available |
| Full alternative pipelines: Gemini 2.5 Flash (`archive/gemini_ingestion.py`), Llama-4-Scout on DeepInfra (`archive/llama_ingestion.py`) | Built end to end as replacements for the Unstructured path | Superseded |
| Unstructured-based pipeline | The original `ingest_document` path | Archived 2026-10-22 |
| **Mistral OCR 3** (`mistral-ocr-latest`) | One call returns markdown with real heading levels, LaTeX, and figure bboxes plus images; about 3 s for 13 pages; $0.001-0.002/page | **Chosen** |

Head-to-head on `chapter1.pdf`: Mistral found **9 real sections** vs **14
noisy ones** from the legacy path (which invented 6.4/6.5, promoted
"Activity 6.2" to a section and missed 6.1, 6.1.4, 6.2, 6.2.1, 6.3). It
attached **10 figures** to the right sections, where the legacy path
attached 0 (a silent Gemini 403).

## Decision
`IngestionPipeline.ingest_document_fast`: Mistral OCR when
`MISTRAL_API_KEY` is set, falling back automatically to the PyMuPDF path on
API errors. Then blocks, concepts (LLM-extracted for uploads; **never**
auto-generated prerequisites, see 0009), questions and embeddings to Neo4j.

## Consequences
- An external OCR dependency on the critical path, but cheaper and much
  better than the alternatives.
- Open: the generated `expected_time` unit (minutes in practice vs seconds
  in the schema) and difficulty labels (`basic` vs CLAT's `foundation`);
  see review A11 #1-#2.

## Evidence
`python/ingestion_workflow.py` (`_build_blocks_from_mistral_pages`, the
Mistral branch of `ingest_document_fast`), `python/archive/evaluation/`
(README, harnesses, results), `python/archive/ingestion_workflow_legacy.py`,
`CLAUDE.md` (vision-first ingestion section).
