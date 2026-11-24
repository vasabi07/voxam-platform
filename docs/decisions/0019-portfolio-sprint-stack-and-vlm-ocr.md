# 0019 - Portfolio sprint stack: cloud data services, Docker for app processes, VLM OCR

- **Status:** Accepted for the November 2026 portfolio sprint (revisit when the Mistral key works)
- **Date:** 2026-11-24
- **Area:** infra, ingestion
- **Supersedes:** 0016 (local-first stack), 0008 (ingestion OCR choice, for this stack; the Mistral path stays in code as the default)

## Context
The sprint (23-26 Nov 2026) needs the stack running with containers and three demos
recorded (chat over an uploaded PDF, the GK scraper, the CLAT voice exam).
0016 assumed everything local (Supabase CLI, MinIO, local Neo4j and LiveKit). Free
cloud tiers for Supabase, Neo4j Aura, Cloudflare R2 and LiveKit Cloud were quicker to
bring up and match what a deployment would use. Redis is the exception: the hosted
Redis was not free, and the app needs RedisJSON and RediSearch.

Separately, the Mistral key behind decision 0008 has no API quota. Every metered
endpoint returns 429 (code 1300) with `x-ratelimit-limit-req-minute: 0`, including
after the key was rotated, so the limit belongs to the workspace, not the key.
`GET /v1/models` is not metered, which made an earlier auth check look fine. Pay-as-you-go
starts at a $10 top-up. Document ingestion therefore needed another OCR path.

## Options considered
Stack:
| Option | What we saw | Verdict |
|---|---|---|
| 0016: everything local | Most setup work; WebRTC and presigned-URL caveats | Rejected for the sprint |
| Cloud Supabase / Neo4j / R2 / LiveKit; Docker for redis (Redis Stack), api, celery, renderer; Next.js on host | All reachable from inside the containers; 588 backend and 229 frontend tests pass | **Chosen** (`python/docker-compose.demo.yml`) |

OCR, measured on `chapter1.pdf` (13 pages, biology) and `physics-chapter 3.pdf` (26 pages, maths, 55 images):
| Option | What we saw | Verdict |
|---|---|---|
| Mistral OCR | Not testable: limit 0 on the key | Blocked; stays the default in code |
| Sarvam Document AI | Free via startup credits; best layout (43 section blocks, bboxes, image descriptions on chapter 1); async job, 20-page limit, needs an adapter | Not built; the fallback option |
| olmOCR-2 (DeepInfra) | Word recall 0.996; emitted 3 heading lines against about 21 for the others; drops figures; model flagged deprecated | Rejected |
| DeepSeek-OCR (DeepInfra) | Invented an image URL; `$\quad$` junk; page timeouts on first run; flagged deprecated | Rejected |
| gemma-4-31B-turbo | Fastest (41 s / 13 pages, 69 s / 26 pages at 16 parallel); cheapest; but dropped a minus sign and invented a `/2` in equation 3.17 | Rejected on maths accuracy |
| Qwen3-VL-235B | About 67 s median per page, same quality as the 30B | Rejected |
| **Qwen3-VL-30B-A3B-Instruct (DeepInfra)** | Equation 3.17 correct (checked on the page image); same section structure as gemma after fixes; 50 s / 13 pages, 101 s / 26 pages; $0.007 / $0.018 per document | **Chosen** |

## Decision
Ingestion runs `OCR_PROVIDER=vlm` with `VLM_OCR_MODEL=Qwen/Qwen3-VL-30B-A3B-Instruct`,
set on the `celery` service in `docker-compose.demo.yml`. `python/lib/vlm_ocr.py` renders
each page, sends one request per page in parallel (16 at a time), asks for Markdown with
LaTeX and `[FIGURE bbox=...]` markers, crops figures from the returned boxes (padded),
and returns Mistral-shaped pages, so `_build_blocks_from_mistral_pages` and everything
after it are unchanged. Unset `OCR_PROVIDER` to get Mistral back.

Also changed in shared code: `Example N` and `Solution` headings are folded into their
section instead of starting one; the contextual-prefix step now uses gpt-4.1-mini (its
Cerebras and Groq model names no longer exist and every prefix came back empty).
Retrieval code is deliberately unchanged for now.

## Consequences
- The OCR step is much slower than Mistral's single server-side call: about 34 s wall
  for 13 pages in the worker (page latency 30-45 s, which does not add up across pages).
  A whole chapter 1 ingestion took 156 s on the first run and 202 s on the second
  (Neo4j writes were about 50-60 s of it).
- Figures are cropped from model-supplied boxes: some crops are clipped or include text
  (Qwen also cropped example boxes as figures). Mistral's extracted images were exact.
- Qwen drops printed equation numbers; gemma kept them.
- Re-ingesting an existing document is not fully idempotent: blocks and questions are
  `MERGE`d by id, but concepts are keyed by LLM-chosen name, so a second run left stale
  concepts (65 then 94 for `chapter1`).
- Retrieval is sensitive to the vector-score floor. With contextual prefixes on,
  `min_vector_score=0.60` dropped the right block for "Which plant hormones control
  growth?" (cosine 0.576). At 0.55 the golden set found all keywords for 9 of 10 queries
  (8 of 10 at 0.60). Not changed here.
- With prefixes on, retrieval source titles (the first line of the stored text) read
  `[CONTEXT] ...`. Fix is one line in `retrieval.py`, left for the retrieval work.
- Revisit when a Mistral key with quota exists: run the same two documents through both
  and compare, or build the Sarvam adapter.

## Evidence
`python/lib/vlm_ocr.py`, `python/tests/ingestion/test_vlm_ocr.py` (35 ingestion tests pass),
`python/docker-compose.demo.yml`, `ingestion_workflow.py` (`ingest_document_fast`,
`_classify_heading`, `_generate_context_prefix`), `retrieval.py`.
Local comparison output (git-excluded): `ocr_compare/SUMMARY.md`,
`ocr_compare/PIPELINE_COMPARE.md`, `ocr_compare/pipeline_runs*/`. Sprint log: `SPRINT_LOG.md`.
