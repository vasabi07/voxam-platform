# VOXAM architecture

A map for getting back into the codebase. Read this first, then follow the
"start reading here" list. Updated 2026-10-21 on `portfolio/backend-fixes`.
How to run everything locally is in `docs/local_setup.md`.

VOXAM is an exam platform with two products on one codebase:
- **CLAT** (law entrance prep): a **voice exam**, where an AI examiner reads
  a legal passage, asks questions and probes your reasoning; and a **text
  mock** that replicates the real 120-question, 2-hour paper. Both produce
  an AI-written report and update a per-student mastery graph.
- **Workspace** (upload your own notes): document upload and ingestion,
  RAG chat, generated question papers, voice exams and a voice tutor
  ("learn mode") on your own material.

The CLAT flows are the demo path.

---

## 1. System at a glance

```mermaid
flowchart LR
    subgraph Browser
        UI["Next.js app<br/>(nextjs/app)"]
    end

    subgraph Next["Next.js server (pnpm dev)"]
        SA["server actions + route handlers<br/>Prisma → Postgres"]
    end

    subgraph API["FastAPI process (python/api.py)"]
        EP["REST endpoints"]
        VA["voice agents<br/>(asyncio tasks in-process)<br/>realtime_exam / realtime_learn_streaming"]
        LG["LangGraph agents<br/>exam_agent · learn_agent · chat_agent"]
    end

    subgraph Workers["Celery (python/tasks)"]
        WC["correction worker<br/>queue: correction"]
        WI["ingestion worker<br/>queue: ingestion"]
    end

    PG[("Postgres + Auth<br/>Supabase")]
    NEO[("Neo4j<br/>content + student graph")]
    RD[("Redis Stack<br/>QP cache · checkpoints · Celery")]
    S3[("MinIO / R2<br/>uploaded files, figures")]
    LK["LiveKit<br/>WebRTC audio"]
    AI["AI APIs<br/>OpenAI · DeepInfra (Kimi) · Deepgram<br/>Google TTS · Mistral OCR · Sarvam"]

    UI --> SA --> PG
    UI -->|"JWT (Supabase, ES256)"| EP
    UI <-->|"audio + data channel"| LK
    VA <-->|"audio"| LK
    VA --> LG
    EP --> LG
    EP -->|"enqueue"| RD
    RD --> WC & WI
    LG --> NEO & RD
    WC --> PG & NEO
    WI --> S3 & NEO & PG
    LG & WC & WI & VA --> AI
```

Things that surprise people:
- **Voice agents run inside the API process** as asyncio tasks
  (`api.py` → `agents/realtime_exam.main`). Restarting the API, including
  `--reload` on save, kills live voice sessions. Blocking code in an
  endpoint stalls everyone's audio, which is why most endpoints are plain
  `def` (FastAPI runs those in a threadpool).
- **Two databases hold the truth.** Postgres has users, money, sessions and
  reports (schema owned by Prisma in `nextjs/prisma/schema.prisma`; Python
  writes through the Supabase client). Neo4j has content, questions and
  each student's mastery.
- **Redis is the working memory**: the live question paper, LangGraph
  checkpoints (conversation state), text-exam payloads, task progress, and
  the Celery broker.

---

## 2. The four main flows

### 2a. CLAT voice exam
```mermaid
sequenceDiagram
    participant B as Browser (clat/pre-exam → /exam)
    participant A as api.py
    participant V as realtime_exam (in API process)
    participant G as exam_agent (LangGraph)
    participant L as LiveKit
    B->>A: POST /start-clat-beta-exam
    A->>A: check CLAT voice minutes, load beta QP → Redis qp:{id}:questions
    A->>V: asyncio.create_task(main(..., product="CLAT"))
    A-->>B: room + student token
    B->>L: join room (mic on)
    V->>L: join room, publish TTS track
    V->>G: [SESSION_START] → greeting
    loop each student turn
        L->>V: audio → Deepgram Flux STT → end of turn
        V->>G: astream(HumanMessage) under turn_lock
        G-->>V: probe / next question (advance node)
        V->>B: data channel: question, passage, answer_registered, probe
        V->>L: TTS audio (Deepgram, sentence by sentence)
    end
    B->>A: POST /end-exam → deduct minutes, trigger correction
```
Files: `nextjs/app/clat/pre-exam/page.tsx`, `nextjs/app/exam/page.tsx`
(the exam room), `python/api.py` (`/start-clat-beta-exam`, `/end-exam`),
`python/agents/realtime_exam.py`, `python/agents/realtime_base.py`
(STT/TTS), `python/lib/tts_queue.py`, `python/agents/exam_agent.py`.

Today every CLAT voice session uses the same seeded 10-question paper
(`CLAT_BETA_QP_ID`). D2 replaces that with a fresh paper per session.

### 2b. CLAT text mock
```mermaid
sequenceDiagram
    participant B as Browser
    participant A as api.py
    participant M as mock_qp_agent
    B->>A: POST /clat/mock-qp/create (clat/(app)/mock)
    A->>M: assemble_mock(): blueprint, sample whole passages from Neo4j
    M-->>A: ~120 questions → Redis + Postgres QuestionPaper(kind=MOCK)
    A-->>B: session_id, qp_id, thread_id
    B->>A: POST /text-exam/start (answers stripped from the response)
    loop while answering
        B->>A: POST /text-exam/save-progress
    end
    B->>A: POST /text-exam/submit → Redis text_exam:{thread}:payload → correction
```
Files: `nextjs/app/clat/(app)/mock/page.tsx`,
`nextjs/app/clat/mock/[sessionId]/page.tsx` (the runner),
`python/mock_qp_agent.py`, `python/api.py` (`/text-exam/*`).

### 2c. Correction → report → mastery (shared by every exam)
```mermaid
flowchart LR
    T["Celery: tasks/correction.run_correction"] --> Q["load QP<br/>(Redis → Postgres fallback)"]
    Q --> P{"payload?"}
    P -->|"text mock"| D["score MCQs in code<br/>(+1 / -0.25)"] --> LLMt["LLM writes feedback only"]
    P -->|"voice"| C["transcript from LangGraph checkpoint"] --> LLMv["LLM grades + feedback<br/>(aggregates recomputed in code)"]
    LLMt & LLMv --> R["CorrectionReport row (Postgres)<br/>ExamSession.correctionStatus = DONE"]
    R --> MS["mastery_service.update_student_mastery<br/>Neo4j HAS_MASTERY / ATTEMPTED"]
    T -.->|"fails after retries"| F["correctionStatus = FAILED"]
```
The results page (`nextjs/app/exam/[sessionId]/results/page.tsx`) polls
`getExamReport` (`nextjs/app/exam/actions.ts`) until the row exists or the
status is FAILED. The LLM is Kimi-K2.5 on DeepInfra
(`python/agents/correction_agent.py`).

### 2d. Workspace: upload → ingest → chat / QP / learn
```mermaid
flowchart LR
    U["upload (workspace/documents)"] -->|presign| S3[("MinIO/R2")]
    U -->|POST /ingest| I["Celery: tasks/ingestion"]
    I --> W["ingestion_workflow.ingest_document_fast<br/>Mistral OCR → hierarchy → blocks →<br/>embeddings → concepts → questions"]
    W --> N[("Neo4j: Document→Chapter→Section→<br/>ContentBlock→Concept→Question")]
    N --> CH["chat (agents/chat_agent + chat_tools + retrieval)"]
    N --> QP["/create-qp → qp_agent → voice exam (2a flow, product=WORKSPACE)"]
    N --> LE["/start-learn-session → realtime_learn_streaming + learn_agent"]
```

---

## 3. Where things live (only the live code)

Derived from imports reachable from `api.py`, `celery_app.py` and the
bootstrap scripts. Everything else is in §6.

### Start reading here (in this order)
1. `python/api.py`: every endpoint. Skim the list of routes.
2. `python/agents/exam_agent.py`: the examiner graph (prompts, guards, advance).
3. `python/agents/realtime_exam.py`: the live voice session around it.
4. `python/agents/correction_agent.py` + `python/tasks/correction.py`: reports.
5. `python/mock_qp_agent.py`: the mock paper (short, pure functions).
6. `python/services/mastery_service.py`: the student graph (today's "brain").
7. `nextjs/app/exam/page.tsx` and `nextjs/app/exam/[sessionId]/results/page.tsx`.
8. `nextjs/prisma/schema.prisma`: all Postgres tables.

### Python backend (`python/`)
| Area | Files | What they do |
|---|---|---|
| API | `api.py` (3,060) | All REST endpoints, auth dependency, agent spawning |
| Auth / money | `security.py`, `credits.py` | ES256 JWT via JWKS; per-product entitlements and deductions |
| Voice exam | `agents/realtime_exam.py`, `agents/exam_agent.py`, `agents/guardrails.py`, `services/exam_keyterms.py` | Live session; LangGraph examiner; output guardrails; STT keyterm boosting per question |
| Voice plumbing | `agents/realtime_base.py`, `lib/tts_queue.py`, `lib/math_to_speech.py`, `lib/voice_optimizer.py` | Deepgram/Sarvam STT, Deepgram/Google/Sarvam TTS, LiveKit helpers, interruption handling |
| Learn (voice tutor) | `agents/realtime_learn_streaming.py`, `agents/learn_agent.py`, `agents/learn_session_summary.py`, `lp_agent.py` | Conversational tutor over your documents; session summary |
| Question papers | `mock_qp_agent.py` (CLAT mock), `qp_agent.py` (workspace/voice) | Two separate generators on purpose |
| Correction | `agents/correction_agent.py`, `tasks/correction.py` | Report generation (Celery) |
| Student graph | `services/mastery_service.py` | Mastery writes after correction; persona reads for the examiner and QP |
| Chat | `agents/chat_agent.py`, `agents/chat_tools.py`, `retrieval.py`, `services/chat_thread_service.py` | Agentic RAG; hybrid vector + keyword search; thread persistence |
| Ingestion | `ingestion_workflow.py` (4,600), `tasks/ingestion.py`, `r2.py`, `lib/content_detector.py`, `lib/encoding_check.py`, `lib/text_chunker.py` | Upload → Neo4j pipeline. **`ingest_document_fast` is the real path**; `ingest_document` is legacy |
| CLAT GK | `agents/gk_scraper_agent.py`, `tasks/gk_scraper.py`, `scripts/seed_gk_curriculum.py` | Daily current-affairs scrape (Celery beat) |
| CLAT content | `scripts/clat_*_content_generator.py` + `scripts/clat_*_batch*.json`, `scripts/verify_clat_content.py` | Hand-curated passages → Neo4j (legal, english, logical, quant, GK) |
| Setup | `scripts/setup_neo4j_indexes.py`, `setup_vector_index.py`, `scripts/seed_clat_beta.py` | Indexes; the CLAT beta voice paper |
| Celery | `celery_app.py` | Queues: `correction`, `ingestion` (+ default) |
| Phone agent (side project) | `phone/*`, `agents/inquiry_agent.py`, `services/calcom.py` | Twilio voice line; not part of the demo |
| Shared | `lib/supabase_client.py`, `services/instagram.py` | Supabase admin client; marketing posting |

### Frontend (`nextjs/`)
| Area | Routes / files |
|---|---|
| CLAT | `app/clat/page.tsx` (landing), `app/clat/(app)/layout.tsx` (nav: Daily GK, Mock, Voice Exam, Pass), `app/clat/(app)/daily`, `app/clat/(app)/mock`, `app/clat/(app)/pricing`, `app/clat/pre-exam` (voice start), `app/clat/mock/[sessionId]` (mock runner) |
| Exams (both products) | `app/exam/page.tsx` (voice exam room), `app/exam/[sessionId]/results` (report), `app/exam/actions.ts` |
| Workspace | `app/workspace/{documents,chat,examlist,learn,analytics,pricing,settings}`, `components/copilot/*` (upload, QP form, learn form) |
| Auth | `app/login`, `app/auth/callback`, `app/forgot-password`, `app/auth/reset-password`, `lib/supabase/*` (middleware in `proxy.ts`) |
| Payments | `app/api/payment/create-order`, `app/api/webhooks/payment` (Razorpay) |
| Data | `prisma/schema.prisma`, `prisma/seed.ts` (plans), `lib/prisma.ts` |
| Marketing / not core | `app/page.tsx` (main landing), `app/about`, `app/blog`, `app/ncert`, `app/coming-soon`, `app/*-preview` (design previews), `app/clat/beta`, `app/clat/lawyer-review*` (beta content review, public) |

---

## 4. Data model

### Postgres (Prisma)
```mermaid
erDiagram
    User ||--o{ Entitlement : "one per product"
    User ||--o{ Document : uploads
    User ||--o{ ExamSession : takes
    User ||--o{ Transaction : pays
    User ||--o{ LearnSession : learns
    User ||--o{ ChatThread : chats
    Plan ||--o{ Transaction : "bought as"
    Document ||--o{ QuestionPaper : "source of"
    QuestionPaper ||--o{ ExamSession : "used by"
    ExamSession ||--o| CorrectionReport : produces
    ChatThread ||--o{ ChatMessage : contains
```
- `Entitlement(userId, product)`: quotas `voiceMinutes*`, `pages*`,
  `chatMessages*` (granted/used) plus `validUntil`. Products: `CLAT`, `WORKSPACE`.
- `ExamSession`: `interface` VOICE/TEXT, `product`, `status`, and
  `correctionStatus` PENDING/RUNNING/DONE/FAILED.
- `QuestionPaper.kind`: LEARN (qp_agent) or MOCK (mock_qp_agent);
  `questions` JSON is the full paper.
- `CorrectionReport.reportJson`: the whole `CorrectionReport` Pydantic
  object (per-question results, sections, Bloom, marks).

### Neo4j
```mermaid
flowchart TB
    subgraph Content["Content (curated CLAT and user uploads share this shape)"]
        D[Document] -->|HAS_CHAPTER| CH[Chapter] -->|HAS_SECTION| SE[Section]
        D -->|HAS_CONTENT_BLOCK| CB[ContentBlock<br/>= one passage / chunk<br/>embedding]
        CB -->|TEACHES| CO[Concept]
        CO -->|REQUIRES| CO2[Concept]
        Q[Question] -->|TESTS| CO
        Q -.-|"q.block_id = cb.block_id (property join, no edge)"| CB
    end
    subgraph Student["Student graph"]
        U[User] -->|UPLOADED| D
        U -->|"HAS_MASTERY {raw_score, attempts, trend, last_seen}"| CO
        U -->|"ATTEMPTED {score, session_id, date}"| Q
    end
    subgraph GK["CLAT GK (separate)"]
        GC[GKCurriculum] --> GD[GKDomain] --> GS[GKSubtopic] --> ST[GKStory]
    end
```
- Curated CLAT docs: `clat-ug-legal-reasoning`, `clat-ug-english`,
  `clat-ug-logical-reasoning`, `clat-ug-quantitative-techniques`,
  `clat-gk-passages` (`system_document = true`, no `UPLOADED` edge).
- User-doc retrieval always starts from `(User)-[:UPLOADED]->(Document)`.
- Vector index `contentBlockEmbeddingIdx` (1536-d, OpenAI
  `text-embedding-3-small`) and fulltext `contentBlockFulltextIdx`.

### Redis keys
| Key | Written by | Used by | TTL |
|---|---|---|---|
| `qp:{qp_id}:questions`, `qp:{qp_id}:duration` | QP creation, start endpoints | exam agent, correction | 4h (beta 24h) |
| `text_exam:{session_id}:progress` | `/text-exam/save-progress` | `/text-exam/start` (resume) | 4h |
| `text_exam:{thread_id}:payload` | `/text-exam/submit` | correction | 4h |
| `task:{task_id}` | Celery tasks | `/task/{id}/status`, results page | 1h |
| `lp:{lp_id}:topics` | `/create-lp` | learn agent | 4h |
| LangGraph checkpoint keys | `AsyncRedisSaver` | exam / learn / chat agents | none |

---

## 5. Concepts and names
| Term | Meaning |
|---|---|
| QP | Question paper (`QuestionPaper` row + `qp:{id}` in Redis) |
| Passage / ContentBlock | One reading passage (CLAT) or one chunk (uploads) |
| `thread_id` | LangGraph conversation id; one per exam or chat |
| `exam_type` | `clat_legal_reasoning` (voice CLAT), `clat_mock` (text mock), `general` |
| `product` | `CLAT` or `WORKSPACE`; selects the entitlement to meter |
| EXAM vs LEARN mode | Strict proctor vs interactive tutor |
| Persona | The mastery snapshot handed to the examiner at session start |

---

## 6. Not on the live path (safe to ignore)

Nothing below is imported by the API, the Celery workers or the bootstrap
scripts. **Recommendation: move it all to `python/archive/` in one commit**
(nothing to rewrite; git history keeps it). Not done yet. Your call.

| Group | Files | Why it's stale |
|---|---|---|
| Old ingestion pipelines | `gemini_ingestion.py`, `llama_ingestion.py`, `tasks/gemini_ingestion.py`, and in `ingestion_workflow.py` the methods `ingest_document` / `_extract_pdf_legacy` plus two unused functions | Experiments before the Mistral fast path; the Celery task calls `ingest_document_fast` |
| Old learn voice agent | `agents/realtime_learn.py` | Replaced by `realtime_learn_streaming.py` |
| Old chat agent | `agents/chat_agent_backup_copilotkit.py` | CopilotKit era; the chat is now `/chat/stream` |
| Unused service | `services/sarvam.py` | Sarvam is called via the `sarvamai` SDK in `realtime_base.py` |
| Root-level probes | `python/test_*.py` (about 30 files: TTS/LLM/OCR latency and quality probes), `verify_*.py` | One-off provider benchmarks, not pytest tests |
| Agent-folder probes | `agents/test_*.py` (6 files) | Older harnesses; real tests are in `python/tests/` |
| Model evaluations | `python/evaluation/` | OCR and LLM provider comparisons |
| One-off scripts | `scripts/{audit_*,backfill_*,bench_*,probe_*,smoke_*,test_*,*_poc}.py`, `scripts/expand_clat_reference_db.py`, `scripts/rerun_beta_correction.py` | Migrations, audits and benchmarks already run |
| Stale docs | `python/COPILOTKIT_CORRECT_SETUP.md`, `GRAPHRAG_IMPLEMENTATION.md`, `INGESTION_REMAINING_ISSUES.md`, `ISSUES.md`, `SCHEMA_REFERENCE.md`, `agents/*_ARCHITECTURE.md` | Written before later changes; this file and `CLAUDE.md` supersede them for orientation |
| Stray files | `python/chapter1*`, `*.pdf`, `test_*.wav`, `tts_samples/`, `beta_correction_rerun.json` | Test inputs and outputs (mostly gitignored) |

---

## 7. Running and testing
- Local stack: `docs/local_setup.md` (Docker services + local Supabase +
  `scripts/bootstrap_local.sh`, then `scripts/dev_processes.sh` and `pnpm dev`).
- Tests:
  - `cd python && uv run --extra dev pytest` runs unit tests, offline (about 560).
  - `--run-integration` needs the stack; `--run-live` makes real LLM calls.
  - `cd nextjs && pnpm exec vitest run` runs the frontend tests.
- Known issues and the plan: `docs/task_board_2026-10.md`,
  `docs/code_review/`, `docs/design/`.
