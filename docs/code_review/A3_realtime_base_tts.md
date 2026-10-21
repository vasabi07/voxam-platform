# A3 - `agents/realtime_base.py` (1,130) + `lib/tts_queue.py` (470)

Reviewed 2026-10-21. Voice plumbing shared by the exam and learn agents:
Deepgram Flux / Sarvam STT, Deepgram WS/REST and Sarvam TTS, LiveKit
helpers, and the TTS queue with interruption handling. The Deepgram SDK 7
upgrade landed in May (`fe29bc2`). `TTSQueue` has its own race-condition
tests (`tests/test_tts_race_conditions.py`), which is the healthiest part
of the voice stack.

Related fix today in the caller: turns are now serialized
(`2a52253`); each `EndOfTurn` used to spawn a concurrent graph run.

| # | Tag | Where | Issue | Suggested fix |
|---|---|---|---|---|
| 1 | **risk** | `:761-933` | **No STT reconnect.** If the Flux WebSocket closes mid-exam (network blip, server timeout), `async for audio_stream` keeps calling `send_media` on a dead connection. Every frame raises and is printed (about 50 log lines a second), and the student is never heard again while the agent sits silent. A likely contributor to beta "agent stopped responding" reports. | Detect close (`EventType.CLOSE` / send failure), reconnect with backoff, and re-send the current keyterms. Tell the student "one second, reconnecting" via the data channel and TTS. |
| 2 | stale | `:762-767`, `:798-806`, `tts_queue.py:167-176` | **The prosody signals are never produced.** `EagerEndOfTurn` / `TurnResumed` only fire when `eager_eot_threshold` is set on the Flux connection, and it isn't. So `had_eager_eot` / `had_turn_resumed` are always `False`, and the "prosody" branches of `classify_with_prosody` are dead. | Either set `eager_eot_threshold` (and handle #3), or drop the prosody plumbing and say so. |
| 3 | latent bug | `:798-811` | If eager EOT is enabled, the eager transcript is appended to the buffer and the `EndOfTurn` transcript (which repeats the same turn) is appended again, so the text is duplicated ("B B because..."). | On `EndOfTurn`, replace the buffer with the final transcript. |
| 4 | smell | `:566`, `:723`, `:945` | Three STT handler factories (Flux without prosody, Flux with prosody, Sarvam), about 530 lines with large copy-paste overlap. The plain `create_stt_handler` is used by `realtime_learn.py` and as the Sarvam fallback. | One `STTProvider` protocol, two implementations (D3). |
| 5 | perf | `:242-251` | Every TTS call starts by draining the WS with a 50 ms receive timeout. Sentence-split speech pays it per sentence, so a 4-sentence reply loses about 200 ms. | Drain only after a cancel (the only time stale events exist), or track Flushed/Cleared acks. |
| 6 | fixed | `:837` and the other handlers | `asyncio.create_task(on_end_of_turn(...))` kept no reference, so a turn task could be garbage-collected mid-flight. Fixed on this branch: `_spawn()` keeps a strong reference until done. | - |
| 7 | smell | `:446-507` | `convert_to_tanglish` makes an LLM call before every Tamil TTS sentence, on the critical path. | Ask the main LLM for Tanglish directly in Tamil sessions, or cache per sentence. |
| 8 | smell | whole file | `print` everywhere, including per-frame prints in error paths. | `logging` with rate limiting on hot paths. |

## Priority
**1** is the one that matters for a live demo. **2** + **3** are a decision:
keep prosody (and make it real) or delete it. **6** is fixed.
