# A10 - `credits.py`, `security.py`, `celery_app.py` (+ `supabase/increment_credits.sql`)

Reviewed 2026-10-21. Small files; the important findings are about
concurrency and queueing, not syntax.

## `credits.py`
| # | Tag | Where | Issue | Suggested fix |
|---|---|---|---|---|
| 1 | risk | `check_*` then `deduct_*` | **Check-then-act race.** Callers check the balance, do the work, then call an RPC that increments `*Used` unconditionally. Two concurrent chat messages (or a chat during a voice session) can both pass the check, overspending. The RPC itself never checks the limit. | One RPC that does `UPDATE ... SET used = used + n WHERE used + n <= granted RETURNING ...` and reports whether it succeeded: reserve first, refund on failure. |
| 2 | risk | `_is_expired` | Fails **open**: an unparseable `validUntil` counts as not expired. | Fail closed and log. |
| 3 | smell | `deduct_*` | Always return `True`; errors surface only as exceptions, and the RPC silently no-ops when no Entitlement row exists. | Return the affected row count; treat 0 as an error. |
| 4 | gap | mocks | Mocks aren't metered at all: `/clat/mock-qp/create` checks only that a CLAT entitlement exists and hasn't expired, and the trial has no expiry. | A `mocksGranted/Used` pair, or a per-day cap for the trial. |

## `supabase/increment_credits.sql`
| # | Tag | Issue | Suggested fix |
|---|---|---|---|
| 5 | risk | The functions are `SECURITY INVOKER` with default `EXECUTE` for `PUBLIC`, so any client holding the anon key can call `/rpc/increment_*` with any `p_user_id` and `p_amount`, negative included. Today RLS saves it (the `authenticated`/`anon` roles have no UPDATE policy on `Entitlement`), but that's one policy change from a free-credits bug. | `REVOKE EXECUTE ... FROM PUBLIC, anon, authenticated; GRANT ... TO service_role;` plus `CHECK p_amount > 0`. |

## `security.py`
| # | Tag | Where | Issue | Suggested fix |
|---|---|---|---|---|
| 6 | smell | `:7-9`, `:28` | Comments say RS256; the code (correctly) requires ES256. | Fix the comments. |
| 7 | risk | `:43-49` | No `iss` check. The JWKS URL pins the project's keys, so this is defence in depth only. | `issuer=f"{SUPABASE_URL}/auth/v1"`. |
| 8 | smell | `:57-59` | A JWKS fetch failure (network) becomes a 401 "Could not validate credentials", so an outage looks like a logout to the frontend. | Map `PyJWKClientError` to 503. |
| 9 | smell | `api.py:119-160` | The `/chat/*` middleware re-implements `verify_token` by hand (same JWKS, same decode). Two copies drift (see the dead `/copilotkit/resume` removed today, which relied on it). | `Depends(verify_token)` on the chat routes, delete the middleware. |

## `celery_app.py`
| # | Tag | Where | Issue | Suggested fix |
|---|---|---|---|---|
| 10 | fixed | `:22-50` | **Corrections shared the single queue with ingestion**, with `concurrency=2` and `prefetch=1`. Two uploads (up to 25 minutes each) block every correction behind them, so the results page times out. In a demo, uploading a document right before finishing an exam is enough. | Fixed on this branch: `task_routes` on (`correction`, `ingestion`; GK scrape goes to ingestion), two workers in `dev_processes.sh`, and the deploy compose worker consumes all three queues. |
| 11 | risk | `:44-46` | `task_acks_late` + `reject_on_worker_lost` re-run a task after a crash. That's fine for ingestion (MERGE), but correction's mastery write isn't idempotent yet (A5 #4). | Land A5 #4 first. |
| 12 | note | `:58-63` | Beat schedules the GK scrape daily; it needs `TAVILY_API_KEY`. Without it the job fails harmlessly. | Disable beat in local dev unless the key is set. |

## Priority
**10** is fixed. **1** and **5** are the real money bugs if this ever takes payments again.
