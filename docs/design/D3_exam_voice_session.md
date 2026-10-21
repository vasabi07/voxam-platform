# D3 - Refactor: `start_exam_agent` → `ExamVoiceSession`

Draft 2026-10-21, for review. Behaviour-preserving refactor of
`agents/realtime_exam.py` (A2) and the STT factories in `realtime_base.py`
(A3). It follows the standards doc: classes for things that own state and
resources over time; LangGraph nodes stay functions.

## Why
- `start_exam_agent` is one 930-line function with 14 nested functions
  sharing about 20 variables through `nonlocal` and one-key dicts
  (`last_processed`, `pending_option`, `_last_keyterm_qid`).
- Three of today's four bugs came from that shape: a closure variable
  used before assignment, a helper name visible in one closure but not
  another, and an entry-point signature copied by hand.
- It can't be unit tested. Every behaviour needs a LiveKit room.

## Shape
```
python/realtime/
  session.py          ExamVoiceSession            (lifecycle + turn loop)
  turn.py             TurnContext, TurnResult      (per-turn data, no I/O)
  policies.py         pure functions: classify_interrupt, is_reading_question,
                      strip_detected, should_end_for_time, keyterms_for
  timers.py           CreditMonitor, ExamClock, ReconnectGrace (small classes)
  io/
    stt.py            STTProvider (Protocol) + DeepgramFlux, Sarvam
    tts.py            TTSProvider (Protocol) + DeepgramWS (with REST fallback)
    room.py           RoomIO: publish_audio, send_question, send_passage, send_event
  ports.py            SessionStore (Supabase), QPCache (Redis), Clock  (Protocols)
```

```python
class ExamVoiceSession:
    def __init__(self, cfg: SessionConfig, graph, room: RoomIO,
                 stt: STTProvider, tts: TTSProvider,
                 store: SessionStore, qp: QPCache, clock: Clock = SystemClock()):
        ...                                   # explicit attributes, no nonlocal

    async def run(self) -> None:              # connect, wait for shutdown, cleanup (one path)
    async def on_participant_connected(self, p) -> None
    async def on_participant_disconnected(self, p) -> None
    async def on_option_clicked(self, option: str, qnum: int) -> None
    async def on_partial(self, text: str) -> None
    async def on_end_of_turn(self, text: str, meta: TurnMetadata) -> None   # thin: builds TurnContext, calls handle_turn
    async def handle_turn(self, ctx: TurnContext) -> TurnResult            # the old 350-line body, split into steps
    async def end(self, reason: EndReason) -> None                          # complete | time_up | credits | abandoned
```

`handle_turn` becomes a short pipeline of named steps, each a method or a
pure function:

```
merge_pending_click -> dedup -> drop_if_greeting -> handle_interrupt
-> first_turn_passage_flow | passage_ack -> read_aloud_guard
-> run_graph -> guard_and_strip -> sync_frontend -> speak -> check_clock
```

## What this fixes by construction
| A2 / A1 item | How |
|---|---|
| Closure bugs (config, with_updated_at, signature drift) | Attributes and imports at module level; `main()` removed; api calls `ExamVoiceSession(cfg).run()`. |
| A2 #1 blocking DB in async | `SessionStore` is the only DB access and is async (wraps `to_thread`). |
| A2 #2 / A1 #9 provider ping and global | Provider order passed in `SessionConfig`; no module globals. |
| A2 #3 "detected B" spoken | `guard_and_strip` runs once, before any branch. |
| A2 #4 metrics leak | `self.metrics`, flushed in `end()`. |
| A2 #7, #8 / A1 #20 time | `ExamClock` speaks the 5/2/1 warnings and calls `end(time_up)`. |
| A2 #10 duplicate STT | `self._stt_task` cancelled before restart. |
| A2 #11 shutdown | `run()` awaits `self._shutdown`; `end()` is the only way out. |
| A3 three STT factories | One `STTProvider` protocol, two implementations. |

## Testing
- `tests/unit/realtime/test_policies.py`: pure functions (interrupt
  classes, read-aloud detection, detected-prefix stripping, clock).
- `tests/unit/realtime/test_session.py`: `ExamVoiceSession` with fakes for
  room, STT, TTS, store and QP cache, plus a stub graph. It feeds scripted
  turns and asserts on what was spoken, which data messages went out, and
  how the session ended. The beta failure cases become regression tests:
  acknowledgment during TTS, click while speaking, reconnect, credits
  exhausted, time up, passage transition.
- A replay harness in `tests/evals/`: run recorded beta transcripts
  through the real graph with a fake room; diff spoken output.

## Plan (behaviour-preserving, each step green)
1. Extract the pure functions to `policies.py` with tests (no behaviour change).
2. Introduce `RoomIO`, `SessionStore`, `QPCache` wrappers. The old function
   calls them.
3. Create `ExamVoiceSession` by moving closures to methods one at a time;
   `start_exam_agent` becomes a 5-line shim.
4. Add the fake-based session tests from the beta cases.
5. Unify STT providers (A3); delete the shim and `main()`.
6. Same pattern for `realtime_learn_streaming` (255 lines, 6 closures).

Estimate: 2 to 2.5 days, mostly steps 3 and 4. Do it **after** the local
stack runs, so each step can be smoke-tested with a real voice session.
