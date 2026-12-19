# Architecture decision records

Why VOXAM is built the way it is: the options we tried, what we measured,
what we picked, and what it cost. Each record links to the code, logs or
archived experiments (`python/archive/`) behind it.

**Adding a decision (do this every time one is made):**
1. Copy `TEMPLATE.md` to the next number, `NNNN-short-title.md`.
2. Fill in context, options with evidence, decision, consequences.
3. Add a row to the index below.
4. Never rewrite an accepted record's decision. If it changes, write a new
   record and mark the old one `Superseded by NNNN`.

Status values: `Proposed` (waiting on a decision), `Accepted`,
`Superseded`, `Experiment` (tried, measured, not adopted).

## Index

| # | Decision | Status | Date |
|---|---|---|---|
| [0001](0001-two-products-one-codebase.md) | Two products on one codebase; product is a column, not a database | Accepted | 2026-05-12 |
| [0002](0002-deterministic-exam-state-machine.md) | Code drives the exam's state machine; the LLM only writes language | Accepted | 2026-02-27 → 04 |
| [0003](0003-examiner-llm.md) | Examiner LLM: gpt-4.1-mini, Cerebras backup (after Groq, Qwen3, Gemini Flash Lite) | Accepted | 2026-04-20 |
| [0004](0004-chat-llm-and-latency-audit.md) | Chat LLM: gpt-4.1-mini; fix the plumbing before swapping models | Accepted | 2026-05-03 |
| [0005](0005-phone-agent-llm.md) | Phone agent LLM: gpt-4.1-mini; Sarvam, gpt-oss, nano rejected | Accepted | 2026-05-01 |
| [0006](0006-speech-stack.md) | Speech: Deepgram Flux STT + Aura TTS (English), Sarvam (Indic) | Accepted | 2026-02-17 |
| [0007](0007-passages-on-screen.md) | Passages are read on screen, not spoken | Accepted | 2026-03-26 |
| [0008](0008-document-ingestion-ocr.md) | Ingestion: Mistral OCR first, PyMuPDF fallback | Superseded by 0019 | 2026-05 |
| [0009](0009-one-graph-isolated-subgraphs.md) | One Neo4j graph, isolated subgraphs, one schema for curated and uploaded content | Accepted | 2026-01 → 05 |
| [0010](0010-two-question-paper-generators.md) | Two question-paper generators (mock vs learn), not one with a flag | Accepted | 2026-05-15 |
| [0011](0011-deterministic-scoring-llm-feedback.md) | Score in code, let the LLM write feedback | Accepted | 2026-04-07 → 10-21 |
| [0012](0012-langgraph-functions-classes-for-sessions.md) | LangGraph nodes stay functions; classes for sessions and clients | Accepted | 2026-10-16 |
| [0013](0013-voice-agents-in-api-process.md) | Voice agents run inside the API process (for now) | Accepted, revisit | 2025-11 |
| [0014](0014-auth-es256-jwks.md) | Supabase auth with ES256 JWTs verified via JWKS | Accepted | 2025-12 |
| [0015](0015-proctor-finetuning-experiment.md) | Fine-tuned Qwen2.5-14B proctor (LoRA) | Experiment | 2026-08-25 |
| [0016](0016-local-first-stack.md) | Local-first stack: Docker services, Supabase CLI, MinIO; backend on host | Superseded by 0019 | 2026-10-21 |
| [0017](0017-archive-not-delete.md) | Archive legacy code instead of deleting it | Accepted | 2026-10-22 |
| [0018](0018-student-memory-model.md) | Student memory ("the brain"): misconceptions + EWMA mastery | Proposed | 2026-10-21 |
| [0019](0019-portfolio-sprint-stack-and-vlm-ocr.md) | Portfolio sprint: cloud data services + Docker app processes; VLM OCR (Qwen3-VL-30B) instead of Mistral | Accepted (sprint) | 2026-11-24 |
| [0020](0020-chat-retrieval-fixes.md) | Chat retrieval: score inside the user's blocks, never drop a leg, ground the answer | Accepted (sprint) | 2026-11-25 |
| [0021](0021-gk-scraper-article-text-and-judge.md) | GK scraper: read the article body, back up stories, fact-check with a judge | Accepted (sprint); judge model open | 2026-11-25 |
| [0022](0022-chat-summary-model-luna.md) | Chat summary and titles: gpt-6-luna instead of the retired Cerebras llama3.1-8b | Superseded by 0026 | 2026-11-26 |
| [0023](0023-chat-memory-redesign.md) | Chat memory: conversation-only history, structured thread memory, recall over saved chats, highlight-and-ask | Accepted (sprint) | 2026-11-27 |
| [0024](0024-exam-and-correction-models.md) | Voice exam and correction models: Luna summary, Kimi-K2.6 correction, selectable exam LLM (replacement for gpt-4.1-mini open) | Accepted (sprint); model choices superseded by 0026 | 2026-11-27 |
| [0025](0025-work-after-the-reply.md) | Voice and chat: summaries, credit deductions and saves run after the reply, not on the way to it; Flux threshold configurable | Accepted (sprint); Flux 0.7 proposed | 2026-11-27 |
| [0026](0026-gpt-4-1-mini-for-the-demo.md) | gpt-4.1-mini stays the model for the demo, helper calls included | Accepted (sprint) | 2026-11-27 |
| [0027](0027-offline-chat-eval-gold-labels-no-judge.md) | Offline chat eval: gold page labels and hand grading, no LLM judge | Accepted | 2026-11-30 |
| [0028](0028-chat-structure-query-model.md) | Chat structure queries: gpt-4.1-mini on OpenAI instead of the retired Groq llama | Accepted (sprint) | 2026-12-01 |
| [0029](0029-chat-history-window.md) | Chat prompt: changing part after the history (adopted, 24% lower cost per turn); token-budget window not adopted yet | Accepted (prompt order); Proposed (budget) | 2026-12-02 |
| [0030](0030-recall-routes-through-thread-summaries.md) | Recall picks chats by summary first, then searches their messages; one recall tool (36 ms against 6.5 s at 20,000 messages) | Accepted; recall-first step Proposed | 2026-12-02 |
| [0031](0031-thread-memory-records-who-said-it.md) | Thread memory records who made a claim; single-thread memory measured (15 different probes; 14 right counting the first miss) | Accepted | 2026-12-02 |
| [0032](0032-ingestion-read-every-page-with-vision.md) | Ingestion: read every page with vision (not a rule-based hybrid); hybrid kept as an untested experiment | Accepted (sprint); hybrid experiment | 2026-12-02 |
| [0033](0033-examiner-probes-model-checks-coverage.md) | Examiner probes: the model writes a hidden coverage check first; code makes the action match it, asks for one rephrase when a probe gives the answer away or invents passage content (replay: 37% → 56-75% targeted) | Proposed | 2026-12-03 |
| [0034](0034-examiner-context-rebuild-luna.md) | Examiner context: current question only, CLAT passage every turn, no running summary; gpt-6-luna; background planner built but off (good probes 44% → 81%, replay and live on the NYC server) | Proposed | 2026-12-03 |
| [0035](0035-one-design-system-two-accents.md) | One design system for CLAT and the workspace (dark, Inter, light headings); only the accent differs: CLAT amber, workspace blue; no code-style labels in the UI | Accepted | 2026-12-05 |
| [0036](0036-correction-on-gpt-6-2-sol.md) | Correction reports on gpt-6.2-sol (OpenAI, effort low): 48-65 s instead of 94-477 s on Kimi-K2.6, ~$0.07 each, applies the half-credit-after-a-hint rule Kimi ignored | Accepted | 2026-12-05 |
| [0037](0037-chat-multi-part-questions.md) | Chat: search each part of a multi-part question on its own (`doc` argument, parallel searches, all documents listed, wider read for multi-part document chat); parts reached 91% to 98-100% (general), 83% to 91% (document) on 44 questions | Accepted; search-first for single-part messages Proposed | 2026-12-13 |
| [0038](0038-barge-in-acknowledgements.md) | Barge-in: an acknowledgement ("sounds good") no longer stops the speech; a short "wait" or "stop" also clears the buffered audio; only a bare stop phrase is a cancel | Accepted | 2026-12-14 |
