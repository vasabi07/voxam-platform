# A11 - `ingestion_workflow.py` (4,860) + `tasks/ingestion.py` (259)

Reviewed 2026-10-21, lightly: user-uploaded documents are a workspace
feature and not on the CLAT demo path. The architecture is documented in
CLAUDE.md (Mistral OCR first, legacy fallback, same schema as curated
CLAT content, no auto `REQUIRES`).

## Fixed today
| Commit | Fix |
|---|---|
| `aed653b` | The Gemini helper imported `google.generativeai`, which isn't installed (the dependency is `google-genai`). Every Gemini OCR and image-description call on the non-Mistral path silently returned "unavailable". Ported to the `google-genai` client. |

## Shape
- `IngestionPipeline` is a 2,916-line class with 35 methods. The biggest
  are `ingest_document_fast` (394 lines), `_generate_questions` (376),
  `_build_blocks_from_mistral_pages` (253), `ingest_document` (legacy,
  178), `_extract_concepts` (167) and `_extract_pdf_legacy` (149).
- The Celery task (`tasks/ingestion.py`) is in good shape: PROCESSING,
  then READY or FAILED after retries, pages deducted only on success,
  progress in Redis.

## Issues
| # | Tag | Where | Issue | Suggested fix |
|---|---|---|---|---|
| 1 | bug | `:1542` vs `:3203-3221` | **`expected_time` unit**: the Pydantic field says seconds, but the generation prompt asks for "5-10 minutes" / "1-3 minutes" and the examples use `2`. Stored values are minutes; the voice path reads seconds (A1 #1). | Ask for seconds in the prompt (or convert on save) and add a validator range (30-900). |
| 2 | bug | `:1519`, `:3030` | Difficulty labels are `basic/intermediate/advanced`; curated CLAT uses `foundation`. The correction side now maps both (`c588215`), but the QP filter (A7 qp #3) and the concept decay map (`:3718`) don't. | One `Difficulty` enum shared by ingestion, QP, correction and the curated generators; migrate `foundation` → `basic` or the reverse. |
| 3 | stale | `:3982-4160`, `:1802-1950`, `extract_text_with_pymupdf`, `extract_text_by_page` | The legacy pipeline (`ingest_document`) is called only by `gemini_ingestion.py`, `llama_ingestion.py` and `test_full_ingestion.py`, all experimental files (see the memory note). Two module functions have no references at all. | Move legacy and experimental code to `archive/` (or delete it); keep the Mistral path and its fallback. |
| 4 | smell | file | Prompts, Pydantic models, PDF/DOCX/PPTX extraction, image handling, hierarchy, concepts, questions and Neo4j persistence all share one module. | Split by stage: `ingest/{extract,images,hierarchy,concepts,questions,persist}.py`, with the pipeline as a thin orchestrator. |
| 5 | risk | `:447`, `:485-494` | Figure URLs are stored as `R2_PUBLIC_URL/<key>`, i.e. a public bucket for user uploads. Exams already sign per session (`image_key`); chat retrieval still uses the public URL. | Store only keys; sign on read everywhere. |
| 6 | test gap | `tests/ingestion/` | Unit tests cover pieces (reliability, images); there's no golden-file test of the Mistral path's block/hierarchy output for a known PDF (the chapter1.pdf comparison in CLAUDE.md was done by hand). | Record Mistral output for one PDF and assert hierarchy, block count and figure attachment offline. |

## Priority
**1** and **2** feed directly into timing and difficulty data everywhere
else. **3** is the cheapest way to make the file reviewable.
