# A2 - `python/agents/realtime_exam.py` (1,370 lines)

Reviewed 2026-10-21. Four bugs found here were **fixed today**; the rest
are listed for the D3 refactor.

## What it is
The live voice session. `start_exam_agent` (about 930 lines) joins the
LiveKit room, opens STT (Deepgram Flux, or Sarvam for Indic languages) and
TTS (Deepgram WS with REST fallback), and runs one turn per end-of-speech:
interruption classification, dedup, passage-ack flow, read-aloud
detection, graph `astream`, guardrails, `[DETECTED: X]` handling, data
channel updates, TTS, time-limit check. It also runs a credit monitor, a
reconnect grace timer and an initial-join timer. The state is shared
through about 14 closures and `nonlocal` (D3 covers the refactor).

## Fixed today
| Commit | Bug |
|---|---|
| `7dd40b5` | **Voice exams could not start at all** since 2026-05-14: `api.py` passed `product=` to `main()`, which didn't accept it, so `TypeError` fired before the agent joined. A regression test now checks every agent call site's kwargs against the entry point (`tests/test_agent_entrypoints.py`). |
| `f94d90b` | `config` was assigned after its first use in the turn handler, so an acknowledgment spoken during TTS raised `UnboundLocalError` and the turn was silently dropped. |
| `f94d90b` | The reconnect-timeout path called an unimported `with_updated_at` after deducting credits, so `creditsDeducted` was never set (a possible double charge) and the room was never disconnected. |
| (this branch) | Initial state hardcoded `duration_minutes=40`, ignoring the paper's duration read three lines earlier. |

## Open issues

| # | Tag | Where | Issue | Suggested fix |
|---|---|---|---|---|
| 1 | risk | `:203-245`, `:248-313`, `:557-598`, `:677-693` | **Blocking Supabase calls inside `async` code**: connect/disconnect bookkeeping, the per-minute credit check, abandon handling. Every voice session shares the API's event loop, so one slow Supabase call stalls audio for everyone. | `await asyncio.to_thread(...)`, or an async client in the session class. |
| 2 | risk | `:405-407` | `select_exam_llm()` does a **blocking** network ping on the event loop at every session start, then writes the module-global `_provider_order` that all sessions share (A1 #9). | Remove, or move off the loop and store per session. |
| 3 | bug | `:1136-1160` | On a passage transition, the LLM's transition text is spoken **before** the `[DETECTED: X]` prefix is stripped (`:1169`) and the function returns early. A "That's right" carrying `[DETECTED: B]` can be read aloud as "detected B". The time-limit check (`:1211`) is skipped on these turns too. | Strip the prefix right after guardrails, before any branch; run the time-limit check in a `finally`. |
| 4 | risk | `:24`, `:999`, `:1159`, `:1200` | `_pipeline_metrics` is a module-level list appended on every turn of every session, never cleared. It's a slow memory leak in a long-running API, and the `turn` numbers mix sessions. | Per-session list on the session object; flush to logs at the end. |
| 5 | bug | `:288-309` | The credit monitor warns at ≤2 minutes and ends at ≤0 in an `if/elif`. If the first check already finds ≤0 (low balance at start), it warns and waits another minute before ending. | Check ≤0 first. |
| 6 | risk | `:549-554` | The credit monitor captures `dg_ws=None` at creation (the WS opens later in the greeting), so its warnings always use REST TTS and bypass the TTS queue. They can talk over the examiner. | Route warnings through `tts_queue.enqueue`. |
| 7 | smell | `:707-710` | `warned_flags` is defined and never read: the 5/2/1-minute warnings were planned but not built (A1 #20). | Timer task in the session class. |
| 8 | risk | `:1211-1221` | The time limit only triggers at the end of a turn, and it `return`s without marking the session or triggering correction. The frontend has to react to `force_end`. | End-of-exam path shared with "all questions complete". |
| 9 | smell | `:769-796` | Two new Redis clients per greeting (`Redis.from_url` twice) plus the module-level one in `exam_agent`. | One client on the session. |
| 10 | risk | `:1252-1269` | STT handler tasks are fire-and-forget (`asyncio.create_task` without keeping a reference or cancelling on shutdown). If the student re-publishes a track, two handlers run in parallel and both feed turns. | Keep a handle and cancel the old one before starting a new one. |
| 11 | risk | `:1286` | The session ends only via `room.disconnect()` raising out of `await asyncio.Future()`. `shutdown_event` is set in places but nothing awaits it to tear down. | `await shutdown_event.wait()` with one cleanup path. |
| 12 | smell | `:1167` | `import re` inside the per-turn handler; regex compiled each turn. | Module-level compiled pattern. |
| 13 | smell | `:1300-1345` | `main()` duplicates `start_exam_agent`'s signature by hand (the cause of the `product` bug). | Remove `main()` and call the session class directly. |

## Priority
Before the demo: **3** (spoken "detected B"), **1** (event-loop blocking),
**2**. The rest belong to D3; the class design removes most of them by
construction.
