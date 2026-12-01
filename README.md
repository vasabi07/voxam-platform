# VOXAM

An AI exam platform. Students upload their notes (or use curated CLAT law-entrance content), chat with
them, take a **spoken exam** with an AI examiner that probes their reasoning without giving hints, and get a
graded report. A daily current-affairs scraper turns the news into study cards.

It is a full-stack system built by one person: a Next.js front end, a FastAPI back end with LangGraph agents,
real-time voice over LiveKit, three databases and background workers. This repository is also the working
record: every model choice, measurement and failure is written down (see [Evidence](#evidence)).

> **Status.** A portfolio project. The documented way to run it is locally in Docker. Anything below that has been measured says where the number comes from; anything that has not been run end
> to end says so in [Known limits](#known-limits).

## What is in it

| Part | What it does | Code |
|---|---|---|
| **Chat agent** | Answers questions about your documents. Hybrid search (vector + keyword + rank fusion) scoped to your own files, tool-using LangGraph agent, three-layer memory, citations. | `python/agents/chat_agent.py`, `python/retrieval.py` |
| **Voice exam agent** | An examiner that talks to the student in a LiveKit room: reads each question, asks short probes, never reveals the answer, moves on. Speech in with Deepgram Flux, out with Deepgram Aura. | `python/agents/exam_agent.py`, `python/agents/realtime_exam.py` |
| **Correction agent** | Reads the whole exam transcript against the answer key and writes a scored report; the code recomputes every total. | `python/agents/correction_agent.py` |
| **Daily GK scraper** | Reads news feeds, extracts the article bodies, writes study cards and a quiz question for each, fact-checks them with a second model. | `python/agents/gk_scraper_agent.py`, `python/lib/article_text.py` |
| **Ingestion** | PDF to structured sections, equations and figures, then embeddings and a concept graph in Neo4j. | `python/ingestion_workflow.py` |
| **Web app** | Next.js 15 / React 19 / TypeScript: chat, documents, exam room, reports, daily GK, payments. | `nextjs/` |

## Architecture

```mermaid
flowchart LR
    subgraph Browser
        UI["Next.js app"]
    end
    subgraph API["FastAPI process (python/api.py)"]
        EP["REST + SSE endpoints"]
        VA["voice agents<br/>(asyncio tasks)"]
        LG["LangGraph agents<br/>chat, exam, learn"]
    end
    subgraph Workers["Celery workers"]
        WC["correction"]
        WI["ingestion, GK scraper"]
    end
    PG[("Postgres + Auth<br/>Supabase")]
    NEO[("Neo4j<br/>documents, concepts,<br/>student mastery")]
    RD[("Redis<br/>checkpoints, question papers,<br/>task queue")]
    LK["LiveKit<br/>WebRTC audio"]
    AI["Model and speech APIs<br/>OpenAI, DeepInfra, Deepgram,<br/>Cerebras, Mistral OCR"]

    UI -->|"JWT"| EP
    UI <-->|"audio + data channel"| LK
    VA <--> LK
    VA --> LG
    EP --> LG
    EP -->|"enqueue"| RD
    RD --> WC & WI
    LG --> NEO & RD
    WC --> PG & NEO
    WI --> NEO & PG
    LG & WC & WI & VA --> AI
```

A longer map with the four main flows is in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Evidence

The point of this repo is not only that the code runs but that its behaviour was measured.

- **Offline chat eval** (`python/evals/chat/`, no model used as a judge): 154 questions over 8 documents with
  hand-written gold pages. The right page is first in 82.8% of searches and in the top five in 98.6%; the agent
  answered 142 of 145 answerable questions correctly and declined 8 of 9 that the documents do not cover;
  median time to first word 2.14 s. Read the report: [docs/topics/chat_agent_eval_report.html](docs/topics/chat_agent_eval_report.html).
- **Study notes with architecture diagrams** (open in a browser):
  [chat agent](docs/topics/chat_agent_eval_notes.html),
  [voice exam and correction](docs/topics/voice_exam_correction_notes.html),
  [LiveKit and the audio pipeline](docs/topics/voice_livekit_audio_notes.html),
  [daily GK scraper](docs/demo/gk_scraper_architecture.html).
- **Decision records:** [docs/decisions/](docs/decisions/), one file per decision with the options tried and the
  numbers behind the choice.
- **How each agent got here:** [docs/evolution/](docs/evolution/), including the incidents and what was measured.

## Where to start reading the code

1. `python/agents/chat_agent.py` and `python/retrieval.py`: a LangGraph agent with tools, search-first routing,
   memory, and hybrid retrieval scoped to the user.
2. `python/agents/exam_agent.py` and `python/agents/guardrails.py`: how the examiner's rules are enforced in code,
   not only in the prompt.
3. `python/lib/article_text.py` and `python/lib/gk_guards.py`: article extraction and the checks around the scraper.
4. `python/evals/chat/`: the eval harness and its tests (`python/tests/test_eval_metrics.py`).
5. `nextjs/hooks/useChatStream.ts` and `nextjs/components/Chat.tsx`: the streaming chat client.

## Repository layout

```
nextjs/      Next.js app, Prisma schema, server actions, tests (vitest)
python/      FastAPI app, LangGraph agents, Celery tasks, retrieval, evals, tests (pytest)
docs/        architecture, decision records, evolution notes, study notes and reports
supabase/    SQL for credit functions, row-level security and grants
infra/       local Supabase config
scripts/     local bootstrap and process scripts
marketing/   content and Remotion video code
```

`python/archive/` holds older experiments that nothing imports; see its README. Older working notes are in
`docs/notes/` and may be out of date.

## Run it locally

Everything runs on one machine with Docker for the services. The step-by-step guide is
[docs/local_setup.md](docs/local_setup.md) (note its own warning: written to be followed on a fresh machine,
the first boot is the test).

## Tests and checks

```bash
# Python (more than 750 tests pass with no services running; tests that need the Docker stack are skipped)
cd python && uv sync --extra dev && uv run pytest -q

# TypeScript
cd nextjs && pnpm install && npx tsc --noEmit && pnpm exec vitest run && pnpm lint
```

CI (`.github/workflows/ci.yml`) runs the same checks plus a lint for real errors (syntax errors and undefined
names) on the Python side.

## Known limits

Listed here so nobody has to find them:

- **Large files.** `python/api.py` (about 3,000 lines, 40 routes) and `python/ingestion_workflow.py` (about 4,100
  lines) should be split into routers and modules.
- **Logging.** Most diagnostics use `print`, not structured logging. There are many broad `except Exception`
  handlers; one of them hid a dead model for months (the story is in the voice exam notes).
- **Voice agents run inside the API process,** so a blocking call can stall other sessions, and restarting the API
  ends live sessions.
- **Indic-language voice is switched off.** The Sarvam pipeline is commented out, not deleted, and English is the
  only supported voice language.
- **Not evaluated:** the memory and recall layers of the chat agent, concurrent load, and the voice agent with a
  human voice (the voice measurements used a scripted bot student).
- **Model deprecation.** The default model, gpt-4.1-mini, is scheduled for shutdown on 14 January 2027. Models are
  set by environment variables.
