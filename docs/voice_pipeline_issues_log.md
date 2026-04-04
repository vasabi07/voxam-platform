# Voice Pipeline Issues Log

Issues encountered during CLAT beta testing of the exam voice pipeline.

---

## Phase 2: First Production Beta Test (April 2, 2026)

Issues discovered during the first live beta test on production.

### 13. Passage Transition - Q6 Text Spoken Before Passage Intro
**When**: Production beta test, April 2
**Symptom**: Q6 text was spoken BEFORE "here is the next passage, let me know when you're ready". Then "yes"/"I'm ready" was ignored. Saying "we can move on" skipped Q6 entirely.
**Root cause (3 sub-bugs)**:
- **Bug A - `_is_passage_transition` flag lost during checkpointing**: The leading underscore caused the field to be dropped during Redis checkpoint serialization between advance -> summarization -> agent nodes. Agent node saw `is_passage_transition=False`, output full Q6 text instead of just the transition comment. In `realtime_exam.py`, passage transition WAS detected via passage_id comparison, so passage intro was queued to TTS - but `final_response` already contained Q6 text, which got enqueued FIRST.
- **Bug B - "Yes"/"I'm ready" classified as filler**: The interruption classifier in `tts_queue.py` treated "yes", "okay", "I'm ready" as `ACKNOWLEDGMENT` (filler). When TTS was still playing the passage intro and student said "ready", it was classified as ACKNOWLEDGMENT and returned early. The passage ack never reached the graph.
- **Bug C - `waiting_for_passage_ack` not surviving checkpoint**: The advance node set `waiting_for_passage_ack=True`, but the flag showed as `False` in the final state after the graph invocation, so the realtime handler's ack check never fired.
**Fix**:
- Renamed `_is_passage_transition` to `is_passage_transition` (removed underscore) so it survives Redis serialization.
- Added override in `realtime_exam.py`: when `waiting_for_passage_ack=True` in graph state, ACKNOWLEDGMENT classification is overridden to process as real input.
- Ensured `waiting_for_passage_ack` persists through the checkpoint chain.
**Files**: `python/agents/exam_agent.py`, `python/agents/realtime_exam.py`
**Status**: Fixed

### 14. Option Text Recital Counts as Key Point Coverage
**When**: Production beta test, April 2
**Symptom**: Student said "B, The classification must be based on an intelligible differentia, and the differentia must have a rational nexus to the object of the legislation" (reading back the option text verbatim). Agent advanced immediately to next question without probing "Why did you choose that?"
**Root cause**: Two-part failure. (1) `_check_key_point_coverage` had an option recital filter that correctly excluded the verbatim text from key point matching, resulting in `is_covered=False`. But (2) when `is_covered=False`, no system signal was injected at all - neither advance nor probe. The LLM saw what looked like a complete, correct answer and called `advance_to_next_question` on its own.
**Fix**: Added a new return value `has_option_recital` from `_check_key_point_coverage`. When option recital is detected and key points are not genuinely covered, a counter-signal is injected: "Student just recited the option text verbatim. This is NOT reasoning. Ask them to explain in their own words. Do NOT advance."
**Files**: `python/agents/exam_agent.py`
**Status**: Fixed

### 15. Results Page Text Unreadable in CLAT Dark Mode
**When**: Production beta test, April 2
**Symptom**: Text on the correction report page appears black on dark background, making it unreadable.
**Root cause**: Many text elements don't use the `isClat` conditional styling. The page has a `mutedText` variable (`isClat ? "text-white/50" : "text-muted-foreground"`) but it's inconsistently applied. Affected: question text in QuestionCard, strengths/weaknesses list items, study recommendations, "Exam Results" heading, multiple CardTitle elements.
**Fix**: Add `isClat` conditional text colors to all affected elements.
**Files**: `nextjs/app/authenticated/exam/[sessionId]/results/page.tsx`
**Status**: Pending

### 16. Login Redirect Lost After OAuth
**When**: Production beta test, April 2
**Symptom**: After Google OAuth, user lands on `/coming-soon` instead of `/clat/pre-exam`.
**Root cause**: Supabase drops query params during OAuth redirect. The `?next=/clat/pre-exam` param never reaches `/auth/callback`. The callback defaults to `/coming-soon`.
**Fix**: Store `next` destination in a cookie before OAuth redirect, read cookie in callback, redirect there, delete cookie.
**Files**: `nextjs/app/login/page.tsx`, `nextjs/app/auth/callback/route.ts`
**Status**: Pending

### 17. No LangSmith Tracing for Beta Sessions
**When**: Production beta test, April 2
**Symptom**: No observability into beta tester exam sessions. Can't trace LLM calls, tool invocations, or state transitions.
**Root cause**: No LangSmith/LangChain tracing env vars configured.
**Fix**: Add `LANGCHAIN_TRACING_V2=true`, `LANGCHAIN_API_KEY`, `LANGCHAIN_PROJECT=voxam-clat-beta` to `.env` on VM. LangGraph auto-detects these.
**Files**: VM `.env` only (no code changes)
**Status**: Pending

### 18. Agent Skips Probing When Student Gives Option + Reasoning Together
**When**: Production beta test, April 2; confirmed via local replay April 4
**Symptom**: When student gives answer and reasoning in one message (e.g., "B, because the Anwar Ali Sarkar test requires intelligible differentia and rational nexus"), the agent advances immediately to the next question without any follow-up probing. 8/10 questions had zero probing in the beta test.
**Root cause**: Two compounding issues:
- **Conflicting prompt instructions**: The CLAT prompt had "ADVANCE DECISIVELY: One good explanation = advance" (line 441) directly contradicting "If they've been probed at least twice, advance" (line 484). The general prompt also had "If the student's EXPLANATION covers ALL key_points, you MUST call advance. Do NOT ask another follow-up" (line 355). The LLM followed the "advance immediately" rules because they were labeled MANDATORY and DECISIVELY.
- **No code-level enforcement**: The advance_signal system only injected guidance when `is_covered=True` (telling the LLM to probe more), but the LLM ignored these signals and called `advance_to_next_question` directly. No code prevented the tool from executing.
**Fix (three layers)**:
1. **Prompt alignment**: Replaced "ADVANCE DECISIVELY / One good explanation = advance" with "ALWAYS PROBE BEFORE ADVANCING: Even if the student gives a perfect answer, you MUST ask at least one follow-up before advancing." Updated both general and CLAT prompts to be consistent.
2. **Hard guard in advance node**: Added code check in `advance_question()` that rejects the tool call when `follow_up_count < 1` and `reason="answered"`. Returns a ToolMessage error telling the LLM to probe first. The error message is context-aware: bare option gets "ask WHY", option+reasoning gets "probe deeper" (e.g., counterarguments, passage evidence, specific legal elements).
3. **Option recital detection**: When student reads back the option text verbatim, a counter-signal is injected telling the LLM this is NOT genuine reasoning.
**Testing**: Local replay test confirmed 10/10 questions probed (vs 2/10 before fix). Probes are contextual - "What's the strongest counterargument?", "Which specific facts in the passage?" - not generic "why did you choose that?" when reasoning was already given.
**Files**: `python/agents/exam_agent.py`
**Status**: Fixed

### 19. Correction Report Question Numbers Off-by-One
**When**: Production beta test, April 2
**Symptom**: Correction report shows Q2-Q11 instead of Q1-Q10. No Q1 exists.
**Root cause**: The correction prompt doesn't specify that `question_index` in `QuestionResult` must be 0-based. The LLM naturally outputs 1-based indices (first question = 1). Frontend at `results/page.tsx:154` does `Q{question.question_index + 1}` expecting 0-based input. So LLM outputs 1 → frontend shows Q2, etc.
**Fix**: Pending - add explicit 0-based instruction to prompt and pre-index questions in the data passed to the LLM.
**Files**: `python/agents/correction_agent.py`, `nextjs/app/authenticated/exam/[sessionId]/results/page.tsx`
**Status**: Pending

### 20. Correction Report Slow on DeepInfra
**When**: Production beta test, April 2
**Symptom**: Correction report generation takes too long via DeepInfra Kimi-K2-Thinking.
**Root cause**: DeepInfra latency for reasoning model.
**Fix**: Switch to Groq which now offers Kimi K2 on their LPU infrastructure. Change `base_url` and `api_key` in correction agent.
**Files**: `python/agents/correction_agent.py`
**Status**: Pending

---

## Phase 1: Local Testing (March 26-28, 2026)

Issues encountered during initial local CLAT beta testing.

---

## 1. Task GC - Agent Destroyed Mid-Execution
**When**: Docker testing, March 26
**Symptom**: TTS worker started then immediately stopped. `RuntimeError: coroutine ignored GeneratorExit`. Agent greeting never played.
**Root cause**: `asyncio.create_task()` in `api.py` without saving the task reference. Python's garbage collector destroyed the agent task mid-execution.
**Fix**: Store task references in a global `_background_tasks` set with `add_done_callback(discard)`.
**Files**: `python/api.py`

## 2. RedisSaver API Changed - Correction Reports Failed
**When**: Docker testing, March 26
**Symptom**: Correction task failed with `'_GeneratorContextManager' object has no attribute 'get'`. Reports never saved.
**Root cause**: `langgraph-checkpoint-redis` v0.1.1 changed `RedisSaver.from_conn_string()` to return a context manager. Also needed `get_tuple()` instead of `get()`, and data lives in `checkpoint["channel_values"]`.
**Fix**: Wrap in `with` statement, use `get_tuple()`, access `channel_values`.
**Files**: `python/tasks/correction.py`

## 3. CorrectionReport Insert Missing UUID
**When**: Docker testing, March 26
**Symptom**: Correction report generated successfully but Postgres insert failed: `null value in column "id" violates not-null constraint`.
**Root cause**: Prisma schema requires explicit UUID for `id` field. Insert didn't include one.
**Fix**: Added `"id": str(uuid.uuid4())` to the insert.
**Files**: `python/tasks/correction.py`

## 4. Passage Read Aloud via TTS (60-90s of reading)
**When**: First local test, March 26
**Symptom**: Agent read every sentence of the legal passage aloud through TTS, queueing 15-18 TTS chunks. Took 60-90 seconds per passage while student already had it on screen.
**Root cause**: `realtime_exam.py` lines 1009-1012 intentionally queued passage text to TTS sentence-by-sentence. Designed for voice-only mode, not for visual exam with on-screen passages.
**Fix**: Removed passage TTS loop. Agent now says "Take a look at the passage on your screen and let me know when you're ready."
**Files**: `python/agents/realtime_exam.py`

## 5. Deepgram TTS WebSocket Stale Events After Interruption
**When**: Local test, March 26-27
**Symptom**: After student interrupted mid-TTS, the next TTS call blocked for 30 seconds. Logs showed `TTS WS: drained 1 stale event(s)` when TTS finally started.
**Root cause**: When TTS is cancelled mid-stream via `cancel_event`, the persistent Deepgram WebSocket retains stale events (Flushed/Cleared) from the cancelled stream. The next TTS call blocks waiting for these stale events to clear.
**Fix**: The existing stale event drain logic in `_generate_tts_deepgram_ws()` handles this, but it takes up to 30 seconds. The real fix was removing `wait_for_playout()` which compounded the delay. Drain logic works on its own when not blocked by `wait_for_playout`.
**Files**: `python/agents/realtime_base.py`

## 6. wait_for_playout() Causing Dead Silence
**When**: Multiple tests, March 27-28
**Symptom**: 5-30 seconds of dead silence between TTS messages. Student hears nothing, says "Hello?". Greeting plays but then silence before passage intro.
**Root cause**: `audio_source.wait_for_playout()` from LiveKit SDK blocks until all queued audio has been played. But `_q_size` tracking in AudioSource accumulates across rapid frame captures. When frames arrive faster than real-time (Deepgram generates faster), `_q_size` grows and `wait_for_playout` waits longer than actual playback. Combined with the stale event issue (#5), this created 30s+ hangs.
**Investigation**: LiveKit SDK source showed `wait_for_playout` uses `_join_fut` future that resolves when `_q_size` timer fires. `clear_queue()` properly resets it. But per-message `wait_for_playout` in a queue loop doesn't work well because `_q_size` doesn't fully reset between messages.
**Fix**: Reverted to duration-based timing (calculate remaining playback from bytes, sleep). Less precise but doesn't cause dead silence.
**Files**: `python/lib/tts_queue.py`

## 7. Cascading Interrupts Kill TTS
**When**: Local test, March 26-27
**Symptom**: Student interrupted, then said "Hello?" (163ms utterance). The "Hello?" triggered another interrupt that cancelled the agent's just-queued response. Student heard nothing.
**Root cause**: `on_partial_speech()` fires on every partial transcript. During a 5-second utterance, it fired 17 times, each calling `interrupt_on_speech()` + `clear_queue()`. The repeated `clear_queue()` calls churned the Deepgram WS state. Then "Hello?" triggered yet another interrupt before the agent started speaking.
**Fix**: The `is_speaking` guard in `interrupt_on_speech()` prevents interrupting when nothing is playing. Combined with reverting `wait_for_playout` (which was causing the silence that prompted "Hello?" in the first place), the cascading issue resolves.
**Files**: `python/lib/tts_queue.py`, `python/agents/realtime_exam.py`

## 8. Track Subscription Race Condition - STT Never Connected
**When**: Multiple tests, March 27-28
**Symptom**: Agent connected, greeting played (agent-to-student audio works), but student's voice was never heard. STT never started. `on_track_subscribed` event never fired.
**Root cause**: Pre-exam page prefetches the exam session (creates LiveKit room + spawns agent). Student joins the room quickly. By the time the agent's event handlers are registered, the student's audio track is already published. `on_track_subscribed` only fires for NEW tracks, not already-existing ones.
**Fix**: After registering all event handlers, check `room.remote_participants` for already-joined participants and their already-published tracks. Manually call `on_track_subscribed` for existing audio tracks.
**Important**: This check must run AFTER all function definitions (`on_track_subscribed`, `on_participant_connected`, `trigger_greeting`) are defined, not before. Initial placement before these definitions caused `NameError: cannot access local variable 'on_track_subscribed'`.
**Files**: `python/agents/realtime_exam.py`

## 9. with_updated_at Import Scope - Multiple Handlers
**When**: Docker + local testing, March 26-28
**Symptom**: `NameError: cannot access local variable 'with_updated_at'` in disconnect handler, join timeout handler, and reconnect timeout handler.
**Root cause**: `from lib.supabase_client import with_updated_at` was imported inside the `if connected:` branch of `update_connected_time()`, but used in the `else:` branch too. Same import missing in `handle_initial_join_timeout()` and `handle_reconnect_timeout()`.
**Fix**: Moved import before the if/else branch. Added separate imports in timeout handlers.
**Files**: `python/agents/realtime_exam.py`

## 10. LiveKit Connection Drop (Ping Timeout)
**When**: Local test over WiFi, March 27
**Symptom**: Mid-exam, audio cut off permanently. Logs: `received session close: "signal client closed: "ping timeout""`. Hundreds of `Error processing frame: no close frame received or sent`.
**Root cause**: LiveKit WebRTC connection to LiveKit Cloud dropped due to WiFi network hiccup. Not a code issue.
**Resolution**: Will not occur on Azure (stable datacenter connection). No code fix needed.

## 11. Data Channel Not Updating Frontend (Passage 2 Not Shown)
**When**: Local test, March 28
**Symptom**: Agent advanced to Q6 (different passage), sent passage data via data channel, but frontend still showed passage 1. Student said "I can only see the Article 14 passage."
**Root cause**: `activePassage` in React prioritizes `currentQuestion.passageText` over `currentPassage`. When new passage arrives, `currentQuestion` is still Q5 (with passage 1 text), so `activePassage` still shows passage 1.
**Fix**: Added `setCurrentQuestion(null)` in the "passage" data channel handler, so old question is cleared when new passage arrives.
**Files**: `nextjs/app/authenticated/exam/page.tsx`

## 12. First Question Not Sent via Data Channel
**When**: Local test, March 28
**Symptom**: Greeting played, student said "Yes", but no passage or question appeared on screen. Agent was speaking Q1 via TTS but nothing on screen.
**Root cause**: Data channel sends (passage/question) are triggered by `pending_question_data` which is set during `advance_to_next_question`. For Q1 after greeting, there's no advance (question was preloaded at index 0 during greeting). So `pending_question_data` was never set, and data channel never fired.
**Fix**: Added special handling for first turn after greeting (`exam_started=False`). Sends passage data, TTS passage intro, sets `waiting_for_passage_ack=True` in graph state, then returns. Student says "Ready", passage ack check fires, question data sent.
**Files**: `python/agents/realtime_exam.py`

---

## Architecture Notes

### Latency Breakdown (Local Testing)
- **STT→LLM**: 250-460ms (local processing, fine)
- **LLM TTFE**: 260-2000ms (Groq is 220-400ms alone; extra 600-1600ms is LangGraph + Redis Cloud round-trips from Mac to Mumbai)
- **TTS TTFB**: 300-410ms (Deepgram Aura 2, consistent)
- **STT→Speech** (what student feels): 1.5-3.2s locally, expected 0.8-1.5s on Azure

### Redis Cloud Latency Impact
- Redis ping from Mac to Mumbai: 70-590ms (avg 186ms)
- LangGraph does 3-5 Redis operations per turn
- This adds ~600-1600ms per turn
- On Azure Central India (Pune), Redis ping will be 2-5ms
- Expected saving: ~1-1.5s per turn

### Key Files
- `python/agents/realtime_exam.py` - Main exam agent, TTS/STT orchestration, data channel sends
- `python/agents/realtime_base.py` - Deepgram TTS streaming, LiveKit audio source, STT handlers
- `python/lib/tts_queue.py` - TTS message queue, interruption handling, playback timing
- `python/agents/exam_agent.py` - LangGraph exam graph, system prompts, tool definitions
- `nextjs/app/authenticated/exam/page.tsx` - Exam UI, data channel handler, timer, state management
