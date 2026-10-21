# VOXAM Engineering Standards

Draft 2026-10-16, for review. These are the rules new and touched code should
follow. Existing code moves toward them file by file, not in one big rewrite.

---

## 1. Functions or classes?

**Short answer: keep LangGraph agents as functions. Use classes where
something holds state over time or owns a resource.**

PyTorch uses classes because an `nn.Module` *owns* things: parameters,
buffers, submodules, train/eval mode, devices. The class is the container
for that state, and `forward()` is the behaviour. Classes there aren't a
style choice; the framework is built around them.

LangGraph is built the other way around. State lives in the graph's state
object (`MessagesState`, a Pydantic model, a `TypedDict`), and nodes are
**pure-ish functions** `state -> partial update`. The checkpointer persists
the state. Wrapping nodes in classes adds hidden instance state that the
checkpointer can't see, which is exactly the class of bug you hit in beta
(#13: a field dropped during checkpointing). Reviewers who know LangGraph
read function nodes as idiomatic. They'd read `class ExamAgentNode` with
`self.` state as a smell.

So the test is not "does it look like PyTorch", it's **"does this thing own
state or a resource across calls?"**

| Use a **function** | Use a **class** |
|---|---|
| LangGraph nodes, routers, tools | A live voice session (room, STT stream, TTS queue, timers, flags) |
| Prompt builders, formatters, scorers | Clients/repositories owning a connection pool (Neo4j, Supabase, Redis) |
| Pure transforms (`_compute_text_attempt_scores`) | A pluggable interface with several implementations (LLM provider, TTS provider, STT provider) |
| Celery task bodies (thin, call services) | Config (`pydantic-settings` `Settings`) |
| | Schemas (Pydantic models; already done well) |

### Where VOXAM actually needs classes (measured)

- **`realtime_exam.start_exam_agent`: 928 lines, 14 nested functions, shared
  state through `nonlocal`.** This *is* an object pretending to be a
  function. Refactor into `ExamVoiceSession` with methods
  (`on_track_subscribed`, `on_transcript`, `advance`, `shutdown`) and
  explicit attributes. Same for `realtime_learn_streaming.start_learn_agent_streaming`
  (255 lines, 6 nested) and the three `create_stt_handler*` factories in
  `realtime_base.py` (one `STTProvider` interface, three implementations).
  This is the single most valuable refactor; it's also where the beta's
  race conditions and silent-audio bugs lived.
- **Database access.** Supabase clients are created ad hoc in about 30
  places, Redis in 19, Neo4j drivers in 14 (some per call). Introduce one
  module of long-lived clients (`infra/clients.py`) and small repository
  classes (`ExamSessionRepo`, `MasteryRepo`) that take the client in their
  constructor. This makes them testable with fakes and removes
  per-request connection setup.
- **LLM providers.** The chat agent already has presets via
  `CHAT_LLM_PROVIDER`. Make one `get_llm(role)` factory used by every agent
  (correction is hardcoded to Kimi on DeepInfra today).

### Where classes would be worse
- Graph nodes in `exam_agent.py`, `chat_agent.py`, `learn_agent.py`,
  `qp_agent.py`. Keep them as functions; split the long ones
  (`exam_agent.agent`, 321 lines) into helper functions instead.
- `mock_qp_agent.py`. A small pipeline of pure functions is the right shape.

---

## 2. Project layout (target)

```
python/
  app/            FastAPI app factory + routers (exam, text_exam, chat, docs, mastery, gk)
  agents/         LangGraph graphs: state, nodes, tools, prompts (prompts in their own module)
  realtime/       Voice sessions (classes), STT/TTS providers
  services/       Business logic: credits, mastery, correction, qp (no FastAPI imports)
  infra/          Settings, clients (Neo4j, Supabase, Redis, R2), logging
  tasks/          Celery tasks (thin wrappers over services)
  scripts/        One-off and content scripts
  tests/          unit/ (no network), integration/ (needs docker stack), evals/
```

`api.py` (3,075 lines, 41 endpoints) splits into routers by area. Move in
small steps; one router per PR.

---

## 3. Rules

**Config**
- One `Settings` class (`pydantic-settings`), read once at startup. No
  `os.getenv` inside functions (201 today). Missing required config fails
  at boot, not mid-exam.

**Async**
- No blocking I/O inside `async def`. Use async clients, or
  `await asyncio.to_thread(...)`. This matters more than usual here: live
  voice agents share the API's event loop.
- Long work (QP generation, correction, ingestion) goes to Celery or a
  thread, never inline in a request.

**Errors and HTTP**
- Endpoints raise `HTTPException` with real status codes. Today 73 paths
  return `{"error": ...}` with HTTP 200, which the frontend must sniff.
- Catch specific exceptions. 210 `except Exception` blocks today; most
  should go. Where a broad catch is right (agent boundaries), log with
  `logger.exception` and re-raise or return a typed error.
- Never persist a failed result as if it succeeded (see the correction
  fallback report).

**Logging**
- `logging` with a module logger and structured fields (`session_id`,
  `user_id`, `thread_id`). No `print` (1,214 today) and no emojis in logs.
- LangSmith (or OpenTelemetry) tracing switchable by env.

**Types and schemas**
- Type hints on every public function. Pydantic models at every boundary
  (HTTP, Celery payload, Redis payload, LLM structured output).
- LLM output: use structured output / JSON mode with a Pydantic schema, not
  string-stripping of ``` fences.

**Agents and prompts**
- Prompts live in `agents/<name>/prompts.py` as constants or templates,
  versioned, never built inline in 300-line functions.
- State fields have no leading underscore (they get dropped; beta #13).
- Every agent gets a small eval set in `tests/evals/` that runs offline
  against recorded inputs.
- Deterministic logic (scoring, quotas, timing) is code, not prompt.

**Data**
- One writer per table. Schema changes go through Prisma migrations, not
  ad-hoc SQL edits; Python reads the same names.
- Neo4j queries live in repository classes, parameterised, never string-built.
- Idempotency keys on anything retried (correction, webhooks, ingestion).

**Tests**
- `tests/unit`: no network, runs in under a minute, required to pass.
- `tests/integration`: needs the docker stack; marked and skipped otherwise.
- `tests/evals`: LLM behaviour, run on demand.
- Stale tests get fixed or deleted the same day they're found.

**Frontend**
- Server components by default; client components only for interaction.
- Data access through server actions or route handlers, typed end to end.
- One design system (tokens + components); no per-page hex colours
  (the CLAT pages hardcode `#E8C547`, `#0a0a0b`, amber-400 side by side).
- No marketing claim without a code path behind it.

**Git**
- Small commits, one concern each. Feature branches. No 1,300-line
  uncommitted working trees.
