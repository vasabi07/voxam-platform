# VOXAM architecture

A map for getting back into the codebase. Read this first, then follow the
"start reading here" list. Updated 2026-10-21 on `portfolio/backend-fixes`.
How to run everything locally is in `docs/local_setup.md`.
Why things are built this way (options tried, numbers, trade-offs):
`docs/decisions/`.
How each agent got here (v0, what broke, what was measured):
`docs/evolution/`.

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

    subgraph API["FastAPI process (python/api.py + routers/)"]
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
    AI["AI APIs<br/>OpenAI · DeepInfra (Kimi) · Deepgram<br/>Mistral OCR · Sarvam"]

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
  (`routers/exam.py` → `agents/realtime_exam.main`). Restarting the API, including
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
(the exam room), `python/routers/exam.py` (`/start-clat-beta-exam`, `/end-exam`),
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
`python/mock_qp_agent.py`, `python/routers/text_exam.py` (`/text-exam/*`).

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
1. `python/api.py` then `python/routers/`: app assembly, then one router per area (exam, text exam, learn, chat, documents, mastery, GK, phone).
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
| API | `api.py`, `routers/*.py` | App assembly; REST endpoints split by area, agent spawning; shared helpers in `routers/common.py` |
| Auth / money | `security.py`, `credits.py` | ES256 JWT via JWKS; per-product entitlements and deductions |
| Voice exam | `agents/realtime_exam.py`, `agents/exam_agent.py`, `agents/guardrails.py`, `services/exam_keyterms.py` | Live session; LangGraph examiner; output guardrails; STT keyterm boosting per question |
| Voice plumbing | `agents/realtime_base.py`, `lib/tts_queue.py`, `lib/math_to_speech.py`, `lib/voice_optimizer.py` | Deepgram Flux / Sarvam STT, Deepgram Aura / Sarvam TTS, LiveKit helpers, interruption handling |
| Learn (voice tutor) | `agents/realtime_learn_streaming.py`, `agents/learn_agent.py`, `agents/learn_session_summary.py`, `lp_agent.py` | Conversational tutor over your documents; session summary |
| Question papers | `mock_qp_agent.py` (CLAT mock), `qp_agent.py` (workspace/voice) | Two separate generators on purpose |
| Correction | `agents/correction_agent.py`, `tasks/correction.py` | Report generation (Celery) |
| Student graph | `services/mastery_service.py` | Mastery writes after correction; persona reads for the examiner and QP |
| Chat | `agents/chat_agent.py`, `agents/chat_tools.py`, `retrieval.py`, `services/chat_thread_service.py` | Agentic RAG; hybrid vector + keyword search; thread persistence |
| Ingestion | `ingestion_workflow.py` (the pipeline class), `ingest/` (clients, OCR, images, hierarchy, models), `tasks/ingestion.py`, `r2.py`, `lib/content_detector.py`, `lib/encoding_check.py`, `lib/text_chunker.py` | Upload → Neo4j pipeline via `IngestionPipeline.ingest_document_fast` (the legacy Unstructured path was archived) |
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

## 6. Archived code (`python/archive/`)

On 2026-10-22 everything not on the live path was moved to
`python/archive/` (88 files plus 8 dead definitions cut from
`ingestion_workflow.py`), keeping relative paths. `python/archive/README.md`
lists what each group was and how the cut was verified. Two tests keep it
that way:
- `tests/test_live_imports.py`: every live module imports, and nothing
  outside `archive/` imports from it.
- `tests/test_static_scope.py`: no function reads a local before
  assigning it.

The main groups:
- old ingestion pipelines (`gemini_ingestion.py`, `llama_ingestion.py`,
  `tasks/gemini_ingestion.py`, and the legacy `ingest_document` path);
- `agents/realtime_learn.py` and the CopilotKit-era chat agent;
- `services/sarvam.py`;
- about 30 root-level `test_*.py` provider probes, the `agents/test_*.py`
  harnesses and `evaluation/`;
- one-off scripts.

Still in place but outdated (moved to `docs/notes/`): `COPILOTKIT_CORRECT_SETUP.md`,
`GRAPHRAG_IMPLEMENTATION.md`, `INGESTION_REMAINING_ISSUES.md`, `ISSUES.md`,
`SCHEMA_REFERENCE.md` and `agents/*_ARCHITECTURE.md`. This file and
`CLAUDE.md` supersede them for orientation.

## 7. Running and testing
- Local stack: `docs/local_setup.md` (Docker services + local Supabase +
  `scripts/bootstrap_local.sh`, then `scripts/dev_processes.sh` and `pnpm dev`).
- Tests:
  - `cd python && uv run --extra dev pytest` runs unit tests, offline (about 800; 156 more need the stack).
  - `--run-integration` needs the stack; `--run-live` makes real LLM calls.
  - `cd nextjs && pnpm exec vitest run` runs the frontend tests.
- Known issues and the plan: `docs/task_board_2026-10.md`,
  `docs/code_review/`, `docs/design/`.

## 8. Evidence, limits and planned work, by agent
As of 2 December 2026. First the evidence behind the numbers and how big each sample was, then what is known to be limited and
what is planned. "Planned" means written down, not started. Decisions are in `docs/decisions/`; the numbers are in the study
notes in `docs/topics/`. Ranges are 95% (Wilson) and show how little a small sample proves.

### What was measured, and on how many
| Area | Sample | Result | Caveat |
|---|---|---|---|
| Chat: answers over documents (ADR 0027) | 154 questions (145 answerable, 9 not covered) over 8 documents, 37 paraphrases, 12 two-turn chats; one run each | Right page first 82.8%, in the top 5 98.6%; 142 of 145 answers right (94% to 99%); 8 of 9 not-covered questions declined (56% to 98%); median first word 2.14 s, $0.0032 a turn | Written and graded by its builder. **Run before the prompt changes of 2 December (prompt order, memory rule): rerun to confirm no regression** |
| Chat: no document attached, 21 documents (9 physics chapters, a duplicated chapter, 5 neighbour-class chapters; report `chat_general_eval_report.html`) | 95 new hand-labelled questions (89 answerable), the original 154 asked with nothing attached, 8 chats of 25 turns; one run each | Search alone: right block first 87.6%, top 5 96.6% on the new questions; first 80.7%, top 5 95.9% on the original 154 (82.8% and 98.6% with one document attached). Answers right: 86 of 89 new, 137 of 145 original | One run, one grader (Claude, reading); gold pages for some older documents are loose; latency in that run was measured on a busy, flaky connection and is not quoted |
| Chat: prompt order and history window (ADR 0029) | 3 settings x 10 turns, one run each | Cached input tokens 25% to 54%, cost per turn down 24%; no first-word gain | Latency cannot be resolved at 8 turns a setting; window budget not shown |
| Chat: recall across chats (ADR 0030) | 12 synthetic chats, 12 questions (11 answerable, 1 never discussed), run twice; 6 questions through the whole agent under 2 prompt versions | 12 of 12 answers right with the whole scan and with the two-stage search; model called the tool 2 of 6, then 3 of 6 | Synthetic, tidy chats; the agent-level sample is tiny |
| Chat: memory in one thread (ADR 0031) | 1 chat, 43 turns, 15 different probes (12, then the same 12 plus 3) | 14 of 15 counting the first miss (70% to 99%) | One chat, one topic, probes written by the chat's author; run 2 was measured after fixing run 1's miss |
| Voice: wait after the student stops (ADR 0025) | 3 runs of 26 to 28 turns, one exam each, a bot student, gpt-4.1-mini | Median 4.5 s to 3.2 s; p90 8.0 s to 4.0 s | Synthetic voice, one exam per setting; one turn dropped for an invalid timestamp; the harness is not in git |
| Voice: examiner models (ADR 0024) | 16 scenarios and one 10-question exam per model; rule breaks counted over about 100 replies each | gpt-oss leaked tool text in 2 of 100 replies; gpt-4.1-mini in none | One scripted student |
| Voice: Qwen2.5-14B fine-tune (ADR 0015) | 216 held-out examples from the same generator as the training data | 6 of 8 targets; 81.5% skip-when-asked, 87.8% no early advance | Same generator as training; single turn; no latency measured |
| Correction grading | 3 transcripts, 3 Kimi runs | Kimi 64, 65, 64 against Claude's reading about 63 | Three transcripts |

### Chat agent (`agents/chat_agent.py`, notes: `chat_agent_eval_notes.html`, `chat_sse_streaming_notes.html`)
| Known limits | Planned |
|---|---|
| Memory in one thread: 15 of 15 probes right on a 43-turn script after a fix (11 of 12 before; the miss was a claim a friend made, now recorded with who said it). The second run repeats the first run's 12 probes and adds 3: 15 different probes, 14 right counting the first miss (range about 70% to 99%). One chat, one topic; hundreds of turns, facts that change and details the memory drops are untested (ADR 0031) | A broader run: about 6 chats and 70 probes, including facts that change and things never said |
| The model calls the recall tool for about half the questions that need it (3 of 6 across chats) | Same recall-first step |
| Recall across chats is two-stage (chat summaries first, then their messages); only 12 synthetic chats were tested for accuracy (ADR 0030) | Test on more and messier chats; GIN and HNSW indexes if a student passes tens of thousands of messages |
| The history window is the last 8 turns. A token budget with anchoring was built, not adopted: 10-turn runs cannot show its value (ADR 0029) | 30-turn run to decide the budget and anchoring |
| No stop button, no keep-alive during a slow tool, and a closed tab mid-answer probably loses that turn's save and credit (read from code, untested) | AbortController and a stop button; save the turn in a `finally` |
| Search-first skip list misses "last week", so that question wastes about a second on a document search | Add the phrase to the list |
| With no document attached, a question the documents do not cover is answered from outside knowledge with no warning in 5 of 6 test cases (with a document attached, 4 of 9 now, 1 of 9 in November). Twice the agent made no search and said the documents did not cover a topic they do (Technology Services report, 2 of 154) | Search before answering in general chat; say when an answer is not from the documents |
| Two copies of one chapter in an account take about 3.9 of the 5 search slots on questions about it, and the agent could not say there were two copies (conversation C07). Nothing deduplicates uploads | Hash uploaded files; collapse near-identical blocks across documents; not built |
| gpt-4.1-mini retires on 2027-01-14. Hybrid search is not proven better than vector alone (p = 0.14). The eval corpus is small and labelled by its builder | Pick and re-evaluate the replacement; second labeller; similarity threshold for "not covered" |

### Voice exam agent (`agents/exam_agent.py`, `agents/realtime_exam.py`, notes: `voice_exam_correction_notes.html`, `voice_latency_guardrails_finetune_notes.html`, `voice_livekit_audio_notes.html`)
| Known limits | Planned |
|---|---|
| Median wait 3.2 s, of which about 1.1 s is Flux deciding the student has stopped. Flux 0.7 is tested with a bot voice only; the code default is still 0.85 | Test 0.7 with a real voice; try eager end-of-turn; explain the 0.4 s of return path |
| Latency numbers come from a bot student, one exam per setting; the harness and results are not in git | Commit the harness and a trimmed result set |
| Guardrails match exact text: a paraphrased leak passes. Probe caps and the advance guard are code, but the model can still misjudge "covered" | Sentence-level leak check; more scenarios in the harness |
| English only (Sarvam off). Voice agents run inside the API process, so blocking calls stall other sessions and a restart ends live exams. A dropped Flux socket is reopened in about 5 s (Dec 2026) but the answer said into it is lost | `ExamVoiceSession` class and a separate worker (ADR 0012, 0013) |
| The Qwen2.5-14B fine-tune met 6 of 8 targets and is not deployed: it missed skip-when-asked (81.5%) and no early advance (87.8%) (ADR 0015) | Fix the two misses only if a self-hosted fallback is wanted |
| gpt-4.1-mini retires on 2027-01-14; the replacement has not been chosen (ADR 0024, 0026) | Compare candidates on the 16-scenario harness |

### Correction agent (`agents/correction_agent.py`)
| Known limits | Planned |
|---|---|
| Kimi-K2.6 takes 94 to 236 s and about $0.055 per report. The DeepInfra balance ran out on 2026-11-27, so correction is down until it is topped up | Top up, or choose a faster model |
| Agrees with Claude's reading on 3 transcripts (64, 65, 64 against about 63): too few to say how well it grades in general | Grade more transcripts by reading |
| Scores the student's option and reasoning across the probing dialogue. It does not score the examiner's own probe quality | Decide whether to score probes |

### Question paper generators (`qp_agent.py`, `mock_qp_agent.py`)
| Known limits | Planned |
|---|---|
| `qp_agent.py` is a workflow with one model step (the planner, gpt-4.1, deprecated with the same date). It can return fewer questions than asked and has no eval | An eval; fix the shortfall (review A7) |
| The CLAT mock generator has no model. It does not exclude passages a student has seen, and its blueprint totals 122 rather than 120 | Exclude seen passages; fix the total (ADR 0010) |

### Daily GK scraper (`agents/gk_scraper_agent.py`, notes: `docs/demo/gk_scraper_architecture.html`)
| Known limits | Planned |
|---|---|
| Some feeds are dead; The Hindu's Premium teasers pass the length check; the judge model fails closed and could empty a day's cards | Honour the Premium flag; repair or drop dead feeds; choose a fast non-thinking judge; one full run on a fresh date |

### Ingestion (`ingestion_workflow.py`)
| Known limits | Planned |
|---|---|
| `IngestionPipeline` is still one large class (about 2,600 lines); the OCR path depends on Mistral and falls back to an older, weaker path; no eval of extraction quality | Split the class by stage (extract, enrich, persist); an extraction check on the 8 eval documents |

### Across the system
- **Observability:** LangSmith tracing through environment variables only. About 1,200 `print` calls and about 240 broad `except Exception` blocks, no structured logging, metrics or alerts. Plan: structured logs with session and thread ids, then metrics for first-word and turn time.
- **Deployment:** the API image has the code baked in (no bind mount), so edits need a rebuild; the first CI run on GitHub has not been checked; the history scan for secrets covered key patterns only.

