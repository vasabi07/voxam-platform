# A6 - `python/api.py` (about 3,060 lines, 41 endpoints)

Reviewed 2026-10-21, focused on the exam, text-exam, mock and end-exam
endpoints, plus an auth sweep of every route.

## Fixed today
| Commit | Fix |
|---|---|
| `1416431` | 29 endpoints were `async def` with only blocking calls; they now run in the threadpool, so they no longer freeze live voice audio. |
| `07c9b46` | Removed the dead `/copilotkit/resume` (always 401). |
| `6276888` | `/gk/daily` (no date) and `/ingest-local` crashed on unimported names. |
| (branch) | `/admin/trigger-gk-scrape` failed open when `ADMIN_USER_ID` was unset. |
| (branch) | `/topics` and `/create-lp` now check document access (issue 1 below). |
| `9f23335` | Mocks are labelled `clat_mock`, not `clat_legal_reasoning`. |

## Auth sweep
Every route except `/health`, `/`, `/twilio/voice` (validates the Twilio
signature) and `/chat/*` (JWT middleware) uses `Depends(verify_token)`.
Exam and report routes check `ExamSession.userId` against the caller.
Gaps:

| # | Tag | Route | Issue | Suggested fix |
|---|---|---|---|---|
| 1 | fixed | `GET /topics`, `POST /create-lp` | Took any `doc_id` with no ownership check (the `/topics` comment claimed otherwise), so another user's document content could be pulled into a learn pack. Fixed on this branch: `_user_can_read_document` (system document, or a `(User)-[:UPLOADED]->(Document)` edge) returns 404 otherwise. Tests in `tests/security/test_authorization.py`. `/start-learn-session` takes no `doc_id`; the conversational agent lists only the user's own documents. | - |
| 2 | risk (IDOR) | `GET /task/{task_id}/status` | Any signed-in user can read any task's progress and result (task ids appear in client responses). | Store `userId` in the `task:{id}` hash and compare. |
| 3 | risk | `/mastery/*` | Concept lists for any `doc_id` (A5 #13). | Ownership check. |
| 4 | smell | `/chat/*` middleware (`:119-160`) | A hand-rolled copy of `verify_token`. | `Depends(verify_token)` on the chat router (A10 #9). |

## Design issues
| # | Tag | Where | Issue | Suggested fix |
|---|---|---|---|---|
| 5 | smell | 31 endpoints, about 70 returns | **Errors returned as HTTP 200** with `{"error": ...}`; the frontend sniffs `data.error`. Retries, logs and monitoring all see success. | `HTTPException` with real codes and one error schema; migrate one router at a time with the frontend calls. |
| 6 | risk | `/start-exam-session`, `/start-clat-beta-exam`, `/start-learn-session` | **Voice agents run inside the API process** (`asyncio.create_task`). Any API restart (deploy, or `uvicorn --reload` on a file save in dev) kills every live session mid-exam, and a CPU-heavy request starves them. | Short term: no `--reload` while testing voice (dev script flag). Long term: a separate agent worker process (LiveKit Agents worker, or a small dispatcher) that the API asks to join a room. |
| 7 | smell | `:162` | `llm = init_chat_model("gpt-4.1")` at import, never used. | Delete. |
| 8 | smell | whole file | 152 `print` calls; 20 import lines plus many function-local imports (`from supabase import create_client` in about 25 handlers, each creating a client). | `infra/clients.py` and routers (standards §2). |
| 9 | smell | `/start-exam-session` (206 lines, 12 error returns) | Validation, credit checks, QP loading, image URL signing, Redis caching, LiveKit tokens and agent spawning in one function. | `services/exam_start.py` with small steps; the route is about 15 lines. |
| 10 | gap | `/text-exam/*` | The text runner has a server-enforced time limit only at submit (grace window); `save-progress` keeps accepting answers after expiry. | Reject `save-progress` past `started_at + duration + grace`. |
| 11 | gap | `/clat/mock-qp/create` | Mocks are unmetered for the trial (A10 #4), and `CLAT_BETA_DOC_ID` is used as the FK anchor for every mock. | Per-section `Document` rows at bootstrap (D2); a mock allowance. |

## Router split (target, from the standards doc)
`app/routers/{health, uploads, documents, exams_voice, exams_text, mocks,
reports, learn, chat, mastery, gk, admin, phone}.py`, about 200 lines each,
with services underneath. Do it after the local stack runs, one router per
commit, with the frontend kept working at each step.

## Priority
**2** is quick and closes a real hole (**1** is fixed). **6** (no `--reload` during
voice tests) matters for the demo recording. **5** and the split are the
bigger cleanup.
