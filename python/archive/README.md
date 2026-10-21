# archive/

Code that is **not on the live path**, moved here on 2026-10-22 so the rest
of `python/` contains only what the app runs. Nothing in `python/` outside
this folder imports anything in it (checked by AST over every remaining
file, tests included; see "How this was decided").

It's kept rather than deleted because some of it is useful reference
(provider benchmarks, OCR comparisons, migration scripts). **Treat it as
read-only history**: files were moved with their relative paths intact
(`archive/<old path>`), so imports and `sys.path` tricks inside them may no
longer resolve. Don't import from here; if something is needed again,
move it back out and give it a test.

Not collected by pytest (`testpaths = ["tests"]`), not copied into the
Docker image (`.dockerignore`).

## What's here
| Path | What it was |
|---|---|
| `gemini_ingestion.py`, `llama_ingestion.py`, `tasks/gemini_ingestion.py` | Earlier ingestion pipelines (Gemini, LlamaParse). Replaced by `ingestion_workflow.IngestionPipeline.ingest_document_fast` (Mistral OCR first). |
| `ingestion_workflow_legacy.py` | Eight definitions cut out of the live `ingestion_workflow.py`: the Unstructured-based `ingest_document` / `_extract_pdf_legacy` path, its helpers (`extract_pdf`, `_extract_image_base64_from_chunk`, `_extract_tables_from_chunk`, `detect_pdf_type`) and two unused PyMuPDF extractors. Verbatim, for reference. |
| `agents/realtime_learn.py` | First learn-mode voice agent; replaced by `agents/realtime_learn_streaming.py`. |
| `agents/chat_agent_backup_copilotkit.py` | CopilotKit-era chat agent; the chat is now `/chat/stream` + `agents/chat_agent.py`. |
| `agents/test_*.py` | Early exam/learn agent harnesses; real tests live in `python/tests/`. |
| `tests/test_realtime_learn_legacy.py` | Tests for the archived `realtime_learn.py`. |
| `services/sarvam.py` | Sarvam wrapper; the live code calls the `sarvamai` SDK directly in `agents/realtime_base.py`. |
| `test_*.py`, `verify_*.py` (top level) | One-off provider probes (TTS, STT, LLM, OCR latency and quality). |
| `evaluation/` | OCR and LLM provider comparison harnesses and their results. |
| `scripts/` | Migrations, backfills, audits, benchmarks, smoke tests and POCs that already ran (e.g. `backfill_stt_keyterms.py`, `audit_doc_scope_leak.py`, `smoke_dg_sdk_upgrade.py`, `mistral_ocr_poc.py`). |

## How this was decided
1. Reachability: start from the real entry points (`api.py`, `celery_app.py`
   and its Celery task modules, the bootstrap/content scripts) and follow
   every first-party import, including imports inside functions. Anything
   never reached was a candidate.
2. For every candidate, search all remaining files (code, tests, Dockerfile,
   compose, pyproject, the root `scripts/`) for: import statements (AST,
   absolute and relative), string references (Celery task names,
   `importlib`, subprocess paths), and every top-level name it defines.
   Real hits were handled; the rest were name collisions such as `Section`
   or `record`.
3. Inside the live `ingestion_workflow.py`, the same walk from
   `ingest_document_fast` found the eight unreachable definitions above.
4. After the move: every live module imports, the unit suite passes, and
   the reachability check finds nothing unreached outside this folder.
