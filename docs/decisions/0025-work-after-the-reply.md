# 0025 - Voice and chat: do bookkeeping after the reply, never on the way to it

- **Status:** Accepted (sprint); the Flux threshold change is Proposed (needs a test with a real voice); code is in the worktree, not committed
- **Date:** 2026-11-27
- **Area:** voice exam, chat, latency

## Context
Measured on 2026-11-27 with a bot student in a real LiveKit Cloud room (production `realtime_exam.main()`, `exam_quality/voice_bot.py`) and per-hop benchmarks (`exam_quality/hop_bench.py`). A normal voice turn on gpt-4.1-mini took 4.3 s from the student's last word to the agent's voice: Flux end of turn 1.6 s, LLM 1.4 s, Aura first audio 0.4 s, back to the ear 0.6 s. On 1 turn in 5 the running summary (gpt-6-luna) ran first, inside the turn, and those turns took about 8 s. So every fourth or fifth reply came at about twice the normal wait.

Chat had the same shape. The thread-memory update (about 3 s, every second turn) and the Postgres persist ran after the answer streamed, but before the HTTP stream closed. The chat page keeps the input disabled until the stream closes. The credit deduction (a Supabase round trip, 0.3 to 0.9 s from the test machine) ran before the first token.

The voice agent runs inside the API process (`asyncio.create_task(main(...))`). So every synchronous network call in it (Supabase, Neo4j, the start-of-session LLM ping) stalled the whole server's event loop: other chats, other exams, and its own audio to Flux and TTS.

## Options considered
| Option | What we saw | Verdict |
|---|---|---|
| Keep the summary inside the turn | 6 of 28 voice turns at about 8 s | rejected |
| Run the summary in parallel with the agent | reply still waits for the slower of the two (Luna 2.5 s vs LLM 1.4 s) | rejected |
| Run it after the reply, under the per-session turn lock | reply never waits; the next turn waits only if the student answers before it finishes | chosen |
| Flux `eot_threshold` 0.85 vs 0.7 (isolated, same audio) | median 2.6 s vs 1.5 s from the last word; 0.7 cut nothing short in the bot's utterances | 0.7 proposed; needs a real-voice check, since a student who pauses mid-thought may be cut off |

## Decision
- Voice: `exam_agent.SUMMARY_AFTER_REPLY` (env `EXAM_SUMMARY_AFTER_REPLY`, default on). The graph goes straight to the agent. `realtime_exam` calls `update_summary_after_reply()` in a background task once the turn is done, holding `turn_lock`. The update is written as the `summary_update` node (edge to END), so no step is left pending.
- Voice: the 60 s credit check, the connect/disconnect writes, the student-persona load (Neo4j) and the start-of-session LLM ping run in threads (`asyncio.to_thread`), not on the event loop.
- Voice: `FLUX_EOT_THRESHOLD` env (default stays 0.85 until a real-voice test).
- Chat: `chat_agent.MEMORY_AFTER_REPLY` (env `CHAT_MEMORY_AFTER_REPLY`, default on). The turn ends at the answer. `/chat/stream` sends `done` and starts `chat_turn.after_reply()` in the background: credit deduction, memory update, persistence (+ embedding, first-turn title). Then the stream closes. A per-thread lock makes the next message on that thread wait for it. The credit check stays before the answer, because it decides whether to answer.

## Measured after the change
- Voice, gpt-4.1-mini, clean runs. Before (0.85, summary in turn): median 4.5 s, p90 8.0 s, worst 12.2 s, 11 of 28 turns over 5 s. Flux 0.7 only: 3.9 / 6.3 / 8.4 s, 7 of 27. Flux 0.7 + summary after reply: **3.2 / 4.0 / 4.9 s, 0 of 26**. The summary ran 6 times after the reply (1.5 to 2.2 s each); no turn waited for the lock.
- Chat, 6 turns on the new code: the stream closed when the answer was done on every turn. Memory update (2.5 to 3.3 s) and saving (2.1 to 2.8 s) ran after it.
- A first voice run with the deferred summary crashed the background task (`_spawn` not imported in `realtime_exam.py`); fixed, and a test guards it.

## Consequences
- The voice summary is now one turn later than before. The agent sees the previous turn's summary plus the last 4 messages, which covers the gap.
- The per-thread chat lock is in-process: fine for one API process. Several workers would need a Redis lock.
- A failed background step is logged, not shown to the student. The reply is already out.
- If the student answers within about 2.5 s of a summary turn's reply, that next turn waits for the summary. Watch "waited ... for the previous turn" in the logs.

## Evidence
`docs/topics/voice_exam_correction_notes.html` section 7 and `docs/topics/chat_memory_and_fixes_plan.html` (after-reply section); `exam_quality/results/voice*_*`, `v3A_*`, `v4C_*`, `hop_bench.json`; tests `python/tests/agents/test_exam_summary_after_reply.py`, `python/tests/agents/test_chat_after_reply.py`.
