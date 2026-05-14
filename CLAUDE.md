# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

VOXAM is an AI-powered educational examination platform that enables students to upload study materials, automatically generate question papers, take interactive voice-based exams with AI proctoring, and receive instant AI-driven feedback.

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
2. **Question Paper Generation**: Query Neo4j → LLM ranking → Group by difficulty → Store in Postgres
3. **Exam Session**: Start → LiveKit room → LangGraph exam agent → Redis conversation cache → Correction
4. **Chat**: Query rewriting → Hybrid search (Neo4j) → RAG generation → LangGraph checkpointing (Redis)

### Key Services
- **Postgres (Supabase)**: Users, documents, exam sessions, subscriptions, correction reports
- **Neo4j**: Document content blocks with embeddings, generated questions (graph structure)
- **Redis**: LangGraph checkpointer, QP cache during exams, Celery task queue, progress tracking
- **LiveKit**: WebRTC voice/video for real-time exam sessions
- **R2 (Cloudflare)**: Document file storage

### Python Agents (`python/agents/`)
- `realtime.py` - LiveKit voice agent (Deepgram STT, Google/Deepgram TTS)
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
  See `python/scripts/probe_chat_tool_calling.py` for routing smoke test.
- `correction_agent.py` - Post-exam evaluation and report generation

### Key Python Modules
- `api.py` - FastAPI main application with all endpoints
- `ingestion_workflow.py` - Document processing pipeline (OCR, embeddings, Neo4j persistence)
- `qp_agent.py` - Question paper generation workflow (LangGraph). **Mastery-aware
  selection (Track 3)**: when `QPInputState.user_id` is set, the planner queries
  the user's mastery graph via `services.mastery_service.get_student_persona_for_qp`
  and enforces a 40% quota (`MASTERY_QUOTA_FRACTION`) of questions whose
  `tested_concepts` overlap the user's weak concepts. Post-hoc enforcement
  (`_enforce_quota`) swaps in priority questions if the LLM under-selects.
  Cold path (no user_id, or no prior history) preserves the original
  content-coverage-only selection. `/create-qp` plumbs `user_id` from the
  verified JWT into the state before invoking the workflow. Smoke test:
  `scripts/smoke_qp_mastery_bias.py`.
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
- Source: GK scraper agent + `api.py:2117-2331` (GK feed endpoints)
- Schema: `GKCurriculum → GKDomain → GKSubtopic → GKStory`. Each scraped article also gets
  a `system_document=true` `Document` + `ContentBlock` for vector retrieval.
- Never goes through `ingest_document_fast`. Never has `Concept`/`TEACHES`/`REQUIRES`.

### CLAT Legal Reasoning (curated knowledge base)
- Source: `python/scripts/clat_content_generator.py`, which reads:
  - `python/scripts/clat_legal_reasoning_batch1.json` (10 passages P01-P10, 50 questions)
  - `python/scripts/clat_legal_reference.json` (verified statute text + case law)
  - `docs/CLAT/legal_reasoning_concept_hierarchy.md` (concept tree + prerequisite blueprint)
- Schema: `Document → Chapter → Section → ContentBlock → Concept → Question` with
  `TEACHES`, `REQUIRES`, `TESTS`. **Concepts and prerequisites are HAND-CURATED from
  the JSON — never auto-extracted.**
- `system_document=true`, doc_id `clat-ug-legal-reasoning`.
- To ingest: `cd python && uv run python scripts/clat_content_generator.py`.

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
- When touching CLAT-GK: only `GK*` labels + scraper + `api.py` GK endpoints.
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

# Run Celery worker (for document ingestion)
celery -A celery_app worker --loglevel=info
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
- `GOOGLE_APPLICATION_CREDENTIALS` - Google Cloud TTS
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
- Middleware in `api.py` protects authenticated endpoints

### LangGraph State Persistence
- Uses `AsyncRedisSaver` for conversation checkpointing
- Thread IDs follow pattern: `{user_id}:{doc_id}` for scoped retrieval

### Exam Modes
- `EXAM` - Strict proctoring, no hints, timed
- `LEARN` - Interactive, hints allowed, exploratory

### TTS Region Support
- `india` - Google Cloud TTS (Neural2 voices)
- `global` - Deepgram Aura (faster for international users)

## Prisma Schema Notes

Located at `nextjs/prisma/schema.prisma`. Key models:
- `User` - Includes subscription and usage limits inline (no separate tables)
- `Document` - Status: PENDING → PROCESSING → READY/FAILED
- `QuestionPaper` - Generated QP with `questions` JSON field
- `ExamSession` - Links user, document, QP; has `CorrectionReport`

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
