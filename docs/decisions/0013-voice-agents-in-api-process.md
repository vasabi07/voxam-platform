# 0013 - Voice agents run inside the API process (for now)

- **Status:** Accepted, revisit before any multi-user deployment
- **Date:** 2025-11 (first LiveKit integration)
- **Area:** infra, voice

## Context
A voice session needs a process that joins the LiveKit room, holds the STT
and TTS streams, and runs the LangGraph examiner for the whole exam.

## Options considered
| Option | Trade-off | Verdict |
|---|---|---|
| **Spawn the agent as an asyncio task inside the FastAPI process** | Simplest; no extra service or dispatch; shares config and clients | **Chosen** for the beta and the portfolio demo |
| A separate agent worker (LiveKit Agents worker, or a small dispatcher) | Isolation, independent scaling and deploys; more moving parts | Deferred |

## Decision
`/start-exam-session`, `/start-clat-beta-exam` and `/start-learn-session`
create the session and tokens, then `asyncio.create_task(main(...))` the
agent in the API's event loop.

## Consequences (accepted knowingly)
- **Any blocking call in the API stalls every live session's audio.**
  Mitigated on 2026-10-21: 29 endpoints with only blocking I/O became plain
  `def`, so they run in the threadpool (`e16878a`). Remaining blocking calls
  inside the voice code are listed in review A2 #1.
- **An API restart kills all live sessions**, including `uvicorn --reload`
  on save in dev. Don't edit backend files while recording a voice demo.
- The agent entry point's signature has to match its callers by hand. A
  mismatch broke every voice start from May to October; now guarded by
  `tests/test_agent_entrypoints.py`.
- Revisit when there's more than one concurrent user to protect, or when
  deploying behind a load balancer.

## Evidence
`python/api.py` (agent spawning), `python/agents/realtime_exam.py`,
`docs/code_review/A6_api.md` #6, commits `e16878a`, `7dd40b5`.
