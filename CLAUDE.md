# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

> **Start with `docs/ARCHITECTURE.md`**: system diagram, the four main flows,
> where the live code is, and which files are stale. Current status and plan:
> `docs/task_board_2026-10.md`. Local stack: `docs/local_setup.md`.
> Legacy and experimental code lives in `python/archive/` (not on the live
> path, not imported; see its README). Don't build on it.
>
> **Decisions are recorded in `docs/decisions/`** (one file per decision,
> index in its README). Whenever a technical or product decision is made
> (a model or provider picked, an approach rejected, a design accepted),
> add a record from `docs/decisions/TEMPLATE.md` with the options and the
> evidence, and add it to the index. Never rewrite an accepted record;
> supersede it with a new one.
> Agent histories (v0 → now, incidents, measured progress) live in
> `docs/evolution/`; extend the relevant one when an agent changes materially.

VOXAM is an AI-powered educational examination platform that enables students to upload study materials, automatically generate question papers, take interactive voice-based exams with AI proctoring, and receive instant AI-driven feedback.

## Paid APIs: production only, never for Claude Code's own work

OpenAI (and other metered model APIs) are for **production only**: the live
agents (chat, exam, learn, correction, QP, GK scraper) and the ingestion
pipeline. They are **never** used for the work done in a Claude Code session
itself. The Claude plan already pays for that, and OpenAI credits are real
money (the account ran dry mid-evaluation on 2026-11-25).

**Judging is always done by Claude, by reading. Never use any API to judge or
grade anything** (no LLM-as-judge on OpenAI, DeepInfra, Cerebras or any other
provider, and not a cheaper "mini" model either). This covers the behaviour of
every agent: chat, exam, learn, correction, QP, GK scraper.

In a Claude Code session, Claude does all of the following itself, by reading
and reasoning, not through an API call:
- grading or judging answers and agent behaviour,
- drafting test questions, expected answers, fixtures, labels or summaries,
- classifying, rewriting or reviewing text and code.

Running a live agent or the ingestion pipeline in order to test it is fine,
because that is the thing under test. Before a large run (many questions, many
documents), say roughly what it will cost and wait for a yes. Do not add
new scripts or harnesses that call a model API for judging or generation.

## In-Progress Initiatives (CLAT go-live)

Read these before touching CLAT exam, QP, correction, or payment code.
Parallel sessions should consult these to avoid stepping on each other.

- **`docs/clat_audit_2026-05-15.md`** — Full end-to-end audit + go-live
  punch list (auth, exam, data, Razorpay). Source-of-record for "what's
  broken vs missing vs working" as of 2026-05-15.
- **`docs/clat_mock_qp_plan.md`** — **Issue 1 (active).** CLAT mock QP
  generator. Separate `mock_qp_agent.py` for text-exam mocks; existing
  `qp_agent.py` stays for voice/learn mode. Sections-and-passages first,
  not chunk-balanced. Has open questions on GK content + phasing.
- **`docs/clat_text_exam_plan_2026-05-15.md`** — Issues 2 + 3 design
  notes. Text-exam runner for CLAT (`/clat/mock/[sessionId]`, landed)
  and correction agent context-switch (text_attempts payload + deterministic
  scoring, landed). Tier-1 behavioural signal capture deferred.
- **`docs/clat_pending_actions.md`** — **Action checklist for the human
  before CLAT goes live.** Razorpay key rotation, webhook event
  subscriptions in dashboard, fresh-signup smoke test, end-to-end mock
  smoke test, Vercel region-header verification. Read this when
  resuming the CLAT push.

Operating principle for the CLAT push: **mock = exact CLAT replica,
voice = topic-wise learning.** Two separate QP generators, not one with
a flag.

## Architecture

### Monorepo Structure
```
voxam/
├── nextjs/          # Frontend - Next.js 15, React 19, TypeScript
├── python/          # Backend - FastAPI, LangGraph agents
├── marketing/       # Marketing content & Remotion videos
└── supabase/        # Database migrations (Postgres via Supabase)
```

### Data Flow
1. **Document Ingestion**: Upload → R2 Storage → Celery task → OCR (Gemini/olmOCR) → Embeddings → Neo4j
2. **Question Paper Generation**:
   - **Learn / voice path** (`qp_agent.py`): Query Neo4j → LLM ranking → mastery-aware selection → Group by chunk → Store in Postgres + Redis
   - **Mock / text path** (`mock_qp_agent.py`, in-progress): blueprint-driven, section quotas, whole-passage sampling — see `docs/clat_mock_qp_plan.md`
3. **Exam Session**: Start → LiveKit room (voice) or text runner → LangGraph exam agent (voice only) → Redis conversation cache / text payload → Correction
4. **Chat**: Query rewriting → Hybrid search (Neo4j) → RAG generation → LangGraph checkpointing (Redis). **Workspace-only — CLAT does not expose chat.**

### Key Services
- **Postgres (Supabase)**: Users, documents, exam sessions, subscriptions, correction reports
- **Neo4j**: Document content blocks with embeddings, generated questions (graph structure)
- **Redis**: LangGraph checkpointer, QP cache during exams, Celery task queue, progress tracking
- **LiveKit**: WebRTC voice/video for real-time exam sessions
- **R2 (Cloudflare)**: Document file storage

### Python Agents (`python/agents/`)
- `realtime_exam.py` / `realtime_base.py` - LiveKit voice agent (Deepgram Flux STT + Aura TTS for English, Sarvam for Indic; see docs/decisions/0006)
- `exam_agent.py` - LangGraph exam proctor (EXAM mode strict, LEARN mode interactive)
- `chat_agent.py` - Agentic RAG with query rewriting and hybrid search. LLM is
  swappable via `CHAT_LLM_PROVIDER` env (presets: `openai-mini` (default),
  `cerebras-gpt-oss`, `deepinfra-minimax`, `deepinfra-glm`, `deepinfra-kimi`,
  `together-minimax-2_7`, `together-kimi`, `together-glm`, etc.). Default =
  OpenAI gpt-4.1-mini; fallback = MiniMax-M2.5 via DeepInfra. Picked after
  TTFB harness (`tests/eval/chat_agent_ttfb_harness.py`):
  - Targets: 3-5s factoid TTFB, 5-6s conceptual TTFB
  - Cerebras gpt-oss is fastest but mis-routes comparison queries (2/3 routing)
  - DeepInfra and Together both run too slow on long-context answer composition
    (7-18s TTFB) — Together is slower than DeepInfra for our workload despite
    its TTFT marketing claims
  - gpt-4.1-mini hits 3.1s/4.5s/4.8s TTFB across summary/conceptual/factoid
    with 3/3 correct routing
  See `python/archive/scripts/probe_chat_tool_calling.py` for routing smoke test (archived 2026-10-22).
- `correction_agent.py` - Post-exam evaluation and report generation

### Key Python Modules
- `api.py` - FastAPI app assembly; endpoints live in `routers/` (one module per area, shared helpers in `routers/common.py`)
- `ingestion_workflow.py` - Document processing pipeline (OCR, embeddings, Neo4j persistence)
- `qp_agent.py` - **Learn-mode / voice-exam QP generation.** Topic/section
  focused, smaller (5-15 Q), LLM-planned, mastery-biased. CLAT mocks use
  a SEPARATE generator (`mock_qp_agent.py`, in-progress per
  `docs/clat_mock_qp_plan.md`) — do not extend this file for the mock path.
  **Mastery-aware selection (Track 3)**: when `QPInputState.user_id` is set, the planner queries
  the user's mastery graph via `services.mastery_service.get_student_persona_for_qp`
  and enforces a 40% quota (`MASTERY_QUOTA_FRACTION`) of questions whose
  `tested_concepts` overlap the user's weak concepts. Post-hoc enforcement
  (`_enforce_quota`) swaps in priority questions if the LLM under-selects.
  Cold path (no user_id, or no prior history) preserves the original
  content-coverage-only selection. `/create-qp` plumbs `user_id` from the
  verified JWT into the state before invoking the workflow. Smoke test:
  `archive/scripts/smoke_qp_mastery_bias.py` (archived).
- `services/mastery_service.py` - Per-user mastery graph. `HAS_MASTERY.last_seen`
  is stored as **date-only `YYYY-MM-DD`** (read paths pass it through Neo4j's
  `date()` function which rejects full ISO timestamps). All read-path Cypher
  uses `date(substring(m.last_seen, 0, 10))` so legacy rows written with full
  timestamps still work without a migration. `weak_concepts` in the persona
  output **requires `attempts > 0`** — unseen concepts are NOT weak. Surfacing
  unseen material is `get_suggestions().unexplored`'s job.
- `retrieval.py` - Hybrid search implementation (vector + keyword + RRF)
- `tasks/ingestion.py` - Celery background task for document processing

## Knowledge Base / RAG Architecture

VOXAM has THREE distinct content subgraphs in Neo4j. Don't conflate them.

### CLAT GK (current affairs / news)
- Source: GK scraper agent + `routers/gk.py` (GK feed endpoints)
- Schema: `GKCurriculum → GKDomain → GKSubtopic → GKStory`. Each scraped article also gets
  a `system_document=true` `Document` + `ContentBlock` for vector retrieval.
- Never goes through `ingest_document_fast`. Never has `Concept`/`TEACHES`/`REQUIRES`.

### CLAT UG curated knowledge base (4 main sections)
All four UG sections are curated as JSON batch files in `python/scripts/`,
each section with its own generator script. Same schema, same shape, but
**different generator per section** (different QA gates: legal cites case
law, English checks word counts + genre, etc.).

| Section | Generator | JSON batches | Passages | Questions | doc_id |
|---|---|---|---|---|---|
| Legal Reasoning | `clat_content_generator.py` | `clat_legal_reasoning_batch{1-9}.json` | 80 | 400 | `clat-ug-legal-reasoning` |
| English Language | `clat_english_content_generator.py` | `clat_english_batch{1-10}.json` | 80 | 400 | `clat-ug-english` |
| Logical Reasoning | `clat_lr_content_generator.py` | `clat_lr_batch{1-10}.json` | 80 | 400 | `clat-ug-logical-reasoning` |
| Quantitative Techniques | `clat_qt_content_generator.py` | `clat_qt_batch{1-10}.json` | 60 | 360 | `clat-ug-quantitative-techniques` |

**`clat_lr_*` = LOGICAL reasoning (not legal). Easy to misread.**

- Schema: `Document → Chapter → Section → ContentBlock → Concept → Question` with
  `TEACHES`, `REQUIRES`, `TESTS`. **Concepts and prerequisites are HAND-CURATED from
  the JSON — never auto-extracted.**
- Each `ContentBlock` is ONE passage. Questions link to a passage via `q.block_id = cb.block_id` (property match, not an edge). Multiple `(Question)` nodes share one `block_id`.
- All have `system_document=true`.
- Per-passage JSON keys vary: legal_reasoning has `passage_highlight` per question; lr/english/qt have `skill_type` per question + `genre`/`topics` per passage.
- Legal reference DB: `python/scripts/clat_legal_reference.json` (verified statute text + case law for legal_reasoning only).
- To ingest a batch: `uv run python scripts/clat_<sec>_content_generator.py --batch scripts/clat_<sec>_batchN.json`. Idempotent (Cypher `MERGE`).
- **Neo4j ingestion status drifts from JSON pool — check before assuming.** Verify with: `MATCH (q:Question) WHERE q.doc_id = 'clat-ug-<section>' RETURN count(q)`.
- **`block_id` gotcha — patched 2026-05-15 for english/lr/qt; legal_reasoning untouched.**
  English/Logical/Quant batch JSONs reset passage IDs (P01-P08) every batch. The original generator built `block_id = "{DOC_ID}::block::{passage_id}"` — so batch2's P01 MERGEd onto batch1's P01, overwriting. 10-batch ingest collapsed to 1 batch's worth. Symptom: `count(ContentBlock) == passages_per_batch` regardless of how many batches you ran.
  Fix: those 3 generators now build `block_id = "{DOC_ID}::block::b{batch_num}::{passage_id}"` (and `question_id` derives from `block_id`, so it's fixed transitively).
  Legal Reasoning was unaffected because its JSON uses globally unique passage IDs (P01-P80 spread across 9 batches). Its generator still uses the un-tagged format — **do not** re-ingest a legal batch with reset IDs without patching its generator first.

### User-uploaded documents
- Source: user upload → R2 → Celery → `tasks/ingestion.py` → `ingest_document_fast()` in
  `ingestion_workflow.py`.
- **Vision-first ingestion path (DEFAULT for PDFs whenever `MISTRAL_API_KEY`
  is set)**: Mistral OCR 3 (`mistral-ocr-latest`) renders each PDF page
  server-side and returns markdown with proper `# / ## / ###` heading levels,
  LaTeX equations inside `$...$` / `$$...$$`, and per-page image bboxes +
  base64. Replaces the legacy PyMuPDF-text → LLM-hierarchy → Gemini-image-
  classifier → gpt-4o-mini-caption stack with a single API call (~3s for 13
  pages, $0.001-0.002/page). Auto-falls back to legacy path on Mistral API
  errors. See `_build_blocks_from_mistral_pages()` and the Mistral branch at
  the top of `ingest_document_fast()`. Fixes were proven on chapter1.pdf:
  - Hierarchy: 9 real sections vs 14 noisy (legacy hallucinated 6.4/6.5,
    promoted "Activity 6.2" to section, missed 6.1, 6.1.4, 6.2, 6.2.1, 6.3)
  - Math: clean LaTeX (`$\Delta t \rightarrow 0$`) vs PyMuPDF garbage
    (`Dt → 0`, dropped digits in `1.90 × 10⁻⁴`)
  - Images: 10 figures attached to correct sections (was 0 due to silent
    Gemini 403 bug in `classify_and_describe_image` — also now fixed).
- Schema: **SAME as CLAT-LR** (`Document → Chapter → Section → ContentBlock → Concept →
  Question`). The alignment is intentional — both are pedagogical content with hierarchy.
- `system_document=false`, owned by `(User)-[:UPLOADED]->(Document)`.
- Differentiator from CLAT-LR is **content authoring, not schema**:
  - Concepts: auto-extracted via LLM (`_extract_concepts` in `ingestion_workflow.py`),
    gated on `generate_questions=True`.
  - **DO NOT auto-generate `REQUIRES` for user-docs.** Hand-curated prerequisite chains
    are CLAT-LR-only — auto-extraction over arbitrary uploads hallucinates.
  - **DO NOT add cross-doc `RELATED_TO`** between user docs (typically unrelated subjects).

### Subgraph isolation
- User-scoped retrieval (`retrieval.py` `RETRIEVAL_QUERY`) starts with
  `(u:User)-[:UPLOADED]->(d:Document)` — CLAT system_documents have no `UPLOADED` edge
  from any user, so they're invisible to user-doc chat queries.
- All three subgraphs share the `ContentBlock` label and the vector index
  (`contentBlockEmbeddingIdx`) but are otherwise disjoint.
- When touching CLAT-GK: only `GK*` labels + scraper + `routers/gk.py`.
- When touching CLAT-LR: only `clat_content_generator.py` + the JSON blueprints + the
  hierarchy markdown.
- When touching user-doc ingestion: only `ingestion_workflow.py` / `tasks/ingestion.py`.
  Never write code that auto-extracts `REQUIRES` or cross-doc `RELATED_TO` for user-docs.

## Common Commands

### Frontend (Next.js)
```bash
cd nextjs
pnpm install          # Install dependencies
pnpm dev              # Start dev server (localhost:3000)
pnpm build            # Build for production (runs prisma generate first)
pnpm lint             # Run ESLint
```

### Backend (Python)
```bash
cd python
uv sync               # Install dependencies with uv
source .venv/bin/activate

# Run API server
uvicorn api:app --reload --port 8000

# Run Celery workers (queues: correction, ingestion; see celery_app.task_routes)
celery -A celery_app worker -Q correction,celery --loglevel=info
celery -A celery_app worker -Q ingestion --concurrency=1 --loglevel=info
# or everything locally: scripts/dev_processes.sh (see docs/local_setup.md)
```

### Database
```bash
cd nextjs
npx prisma generate   # Generate Prisma client
npx prisma db push    # Push schema to database
npx prisma studio     # Open Prisma Studio GUI
```

### Required Services
```bash
redis-server          # Redis for caching and Celery
# Neo4j - use AuraDB cloud or local instance
# LiveKit - use LiveKit Cloud or local: livekit-server --dev
```

## Environment Variables

### Python (`python/.env`)
- `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` - LiveKit credentials
- `DEEPGRAM_API_KEY` - Speech-to-text
- `GOOGLE_APPLICATION_CREDENTIALS` - not used by the live voice path (Google TTS was removed 2026-02-17); only `tests/test_intermediate_livekit.py` needs it
- `NEO4J_URI`, `NEO4J_USER`, `NEO4J_PASSWORD` - Graph database
- `REDIS_URI` - Redis connection
- `OPENAI_API_KEY` - Embeddings and LLM
- `DEEPINFRA_API_KEY` - Alternative LLM provider (Nemotron)
- `NEXT_PUBLIC_SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY` - Supabase access

### Next.js (`nextjs/.env.local`)
- `NEXT_PUBLIC_LIVEKIT_URL` - LiveKit WebSocket URL (client-side)
- `NEXT_PUBLIC_API_URL` - Python backend URL
- `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY` - Supabase client
- `DATABASE_URL` - Postgres connection for Prisma

## Key Patterns

### Authentication
- Supabase Auth with JWT (ES256 algorithm)
- Token verification in `python/security.py` using JWKS
- `require_jwt_for_chat` middleware (in `security.py`) protects `/chat/*`; other routes use `Depends(verify_token)`

### LangGraph State Persistence
- Uses `AsyncRedisSaver` for conversation checkpointing
- Thread IDs follow pattern: `{user_id}:{doc_id}` for scoped retrieval

### Exam Modes
- `EXAM` - Strict proctoring, no hints, timed
- `LEARN` - Interactive, hints allowed, exploratory

### TTS routing
TTS is routed by **language**, not region: English uses Deepgram Aura (WebSocket, REST fallback); Tamil/Hindi/Telugu use Sarvam Bulbul. The `region` argument is kept for backward compatibility only. See `docs/decisions/0006-speech-stack.md`.

## Prisma Schema Notes

Located at `nextjs/prisma/schema.prisma`. Key models:
- `User` - **Identity only.** No quota columns (dropped 2026-05-12).
- `Plan` - Catalog of paid SKUs, keyed by (product, code, region). Seeded from `nextjs/prisma/seed.ts`.
- `Entitlement(userId, product)` - Per-product stacking quotas (`voiceMinutesGranted/Used`, `pagesGranted/Used`, `chatMessagesGranted/Used`, `validUntil`). One row per (user, product).
- `Transaction` - Razorpay payment ledger, attributed by `product` column.
- `Document` - Status: PENDING → PROCESSING → READY/FAILED.
- `QuestionPaper` - Generated QP with `questions` JSON. (Planned: `kind` enum for MOCK vs LEARN per `docs/clat_mock_qp_plan.md`.)
- `ExamSession` - `product` (CLAT/WORKSPACE) + `interface` (VOICE/TEXT). Has `CorrectionReport`.
- `CorrectionReport` - Per-session report; `reportJson` carries the full `CorrectionReport` Pydantic shape (passage breakdowns, concept results, Bloom, etc.).

## Marketing

### Structure
```
marketing/
├── context/           # Brand knowledge base
│   ├── brand-voice.md     # Voice, tone, messaging
│   ├── icp.md             # Ideal customer profiles
│   ├── product-features.md # Features and benefits
│   ├── positioning.md     # Market positioning
│   └── writing-core.md    # Writing principles
├── output/            # Generated content
│   ├── blogs/
│   ├── social/
│   ├── emails/
│   ├── visuals/
│   ├── research/
│   └── publish-ready/
└── remotion/          # Video production
```

### Marketing Commands
Use these slash commands for marketing tasks:
- `/blog-write [topic]` - Write a blog post
- `/social-carousel [topic]` - Create Instagram carousel spec
- `/social-thread [topic]` - Create Twitter/X thread
- `/email-write [type] [topic]` - Write marketing email
- `/content-research [topic]` - Research content opportunities

### Marketing Skills
Located in `.claude/skills/`:
- `write/` - Content writing (blogs, social, email)
- `research/` - SEO and competitor research
- `visual/` - Visual content specs (carousels, images)
- `publish/` - Publishing preparation

### Key Marketing Principles
1. **Value First**: 80% helpful content, 20% product mention
2. **Voice Focus**: Emphasize that voice tests understanding, not just format
3. **No AI Slop**: Avoid cliché phrases like "In today's fast-paced world"
4. **The Shift**: Frame as cursive → calculators → AI exams (natural evolution)

### Remotion Videos
```bash
cd marketing/remotion
npm install
npm run dev      # Preview at localhost:3000
npm run build    # Render final video
```
