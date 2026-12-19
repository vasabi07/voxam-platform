"""
Exam-specific realtime voice handler.
Uses exam_agent graph for exam/assessment sessions.
Includes voice minute tracking and credit monitoring.

Key features:
- Streaming response architecture with TTSQueue
- Interruption handling with prosody classification
"""
import asyncio
import logging
import os
import time as time_module
from datetime import datetime, timezone
from typing import Optional
from langchain_core.messages import HumanMessage, AIMessage, ToolMessage, RemoveMessage

logger = logging.getLogger(__name__)

import json as _json

# ── Pipeline Latency Metrics ─────────────────────────────────────────
# Collects per-turn timing for post-session analysis
_pipeline_metrics: list[dict] = []

def get_pipeline_metrics() -> list[dict]:
    """Return collected pipeline metrics (for test scripts)."""
    return _pipeline_metrics

from agents.realtime_base import (
    connect_to_room,
    publish_audio_track,
    create_stt_handler_with_prosody,
    # create_stt_handler_sarvam,   # [SARVAM DISABLED 2026-11-30]
    generate_and_stream_tts,
    send_data_message,
    # convert_to_tanglish,          # [SARVAM DISABLED 2026-11-30]
    open_tts_ws,
    _spawn,
)


# Stop words stripped before overlap check — these inflate the ratio
# when a student's real answer naturally shares "is", "the", "of" etc.
_STOP_WORDS = frozenset(
    "a an the is are was were am be been being do does did has have had "
    "will shall would should can could may might must it its i me my we "
    "he she they them their his her you your this that these those "
    "of in on at to for with and or but not by from as if so no yes "
    "what which who whom how when where why than into also very "
    "about between through during before after above below".split()
)

_PUNCT_TABLE = str.maketrans("", "", ".,;:!?\"'()-")


def _content_words(text: str) -> set[str]:
    """Return lowercase words minus stop words and punctuation."""
    return set(text.lower().translate(_PUNCT_TABLE).split()) - _STOP_WORDS


def is_reading_question(transcript: str, current_question: dict | None) -> bool:
    """Detect if student is reading the displayed question/options aloud.

    Uses a bidirectional overlap check on content words (stop words stripped):
    - question_coverage: fraction of question's content words in transcript
    - transcript_purity: fraction of transcript's content words from question
    Both must be high — this separates "reading aloud" (high purity) from
    "answering with natural word reuse" (low purity, student adds new words).
    """
    if not current_question or not transcript or len(transcript.split()) < 4:
        return False

    trans_words = _content_words(transcript)
    if not trans_words:
        return False

    # Check against question text
    q_text = current_question.get("text", "")
    q_words = _content_words(q_text)

    if len(q_words) >= 3:
        overlap = len(trans_words & q_words)
        question_coverage = overlap / len(q_words)
        transcript_purity = overlap / len(trans_words)
        # Student covers 60%+ of question AND 60%+ of their speech is question words
        if question_coverage > 0.6 and transcript_purity > 0.6:
            return True

    # Check against options (student reading "A carbon dioxide B methane...")
    options = current_question.get("options", [])
    if options:
        opt_words = _content_words(" ".join(str(o) for o in options))
        if opt_words:
            overlap = len(trans_words & opt_words)
            if overlap / len(opt_words) > 0.5 and overlap / len(trans_words) > 0.5:
                return True

    return False


async def send_question_data(room, question: dict, index: int, total: int,
                            passage_number: int = None, total_passages: int = None):
    """Send structured question data via data channel."""
    # Auto-read passage position from question dict if not explicitly passed
    p_num = passage_number or question.get("_passage_number")
    p_total = total_passages or question.get("_total_passages")
    payload = {
        "type": "question",
        "question_number": index + 1,
        "total_questions": total,
        "text": question.get("text", ""),
        "question_type": question.get("question_type", "long_answer"),
        "options": question.get("options") or None,
        "difficulty": question.get("difficulty"),
        "image_url": question.get("image_url") or None,
        # image_description is intentionally NOT sent to the frontend —
        # it's the LLM's multimodal context (used during ingestion to seed
        # the orienting clause that's already baked into question.text).
        # CLAT passage fields (None for non-CLAT questions)
        "passage_id": question.get("passage_id") or None,
        "passage_text": question.get("passage_text") or None,
        "passage_chapter": question.get("passage_chapter") or None,
        "passage_section": question.get("passage_section") or None,
        # Static highlight: question authors mark the passage span this
        # question is testing. Frontend wraps the match in <mark>.
        "passage_highlight": question.get("passage_highlight") or None,
    }
    if p_num is not None:
        payload["passage_number"] = p_num
        payload["total_passages"] = p_total
    await room.local_participant.publish_data(
        _json.dumps(payload).encode(), reliable=True
    )
    print(f"📤 Sent question {index + 1}/{total} data to frontend")


async def send_passage_data(room, question: dict, index: int, total: int,
                            passage_number: int = None, total_passages: int = None):
    """Send passage-only data via data channel (no question/options yet)."""
    p_num = passage_number or question.get("_passage_number")
    p_total = total_passages or question.get("_total_passages")
    payload = {
        "type": "passage",
        "question_number": index + 1,
        "total_questions": total,
        "passage_id": question.get("passage_id") or None,
        "passage_text": question.get("passage_text") or None,
        "passage_chapter": question.get("passage_chapter") or None,
        "passage_section": question.get("passage_section") or None,
    }
    if p_num is not None:
        payload["passage_number"] = p_num
        payload["total_passages"] = p_total
    await room.local_participant.publish_data(
        _json.dumps(payload).encode(), reliable=True
    )
    print(f"📤 Sent passage data for Q{index + 1}/{total} to frontend")

from agents.exam_agent import get_graph as get_exam_agent_graph, State as ExamState, preload_first_question
from agents.guardrails import check_violations, truncate_for_voice, get_fallback, strip_internal_notes
from lib.tts_queue import TTSQueue, classify_with_prosody, TurnMetadata, InterruptionIntent

# Grace period for reconnection (in seconds)
RECONNECT_GRACE_PERIOD = 300  # 5 minutes


class ConnectedTimeTracker:
    """Track connected time locally to avoid DB queries in credit monitor."""
    def __init__(self):
        self.total_seconds = 0
        self._connect_time = None

    def on_connect(self):
        self._connect_time = time_module.time()

    def on_disconnect(self):
        if self._connect_time:
            self.total_seconds += int(time_module.time() - self._connect_time)
            self._connect_time = None

    def get_total_seconds(self) -> int:
        """Get total connected seconds including current active connection."""
        total = self.total_seconds
        if self._connect_time:
            total += int(time_module.time() - self._connect_time)
        return total


_supabase_client = None

def get_supabase_client():
    """Get Supabase client for database operations (cached singleton)."""
    global _supabase_client
    if _supabase_client is None:
        from supabase import create_client
        _supabase_client = create_client(
            os.getenv("NEXT_PUBLIC_SUPABASE_URL"),
            os.getenv("SUPABASE_SERVICE_ROLE_KEY")
        )
    return _supabase_client


async def update_connected_time(session_id: str, connected: bool, user_connected_at: Optional[datetime] = None):
    """Update session connected time in the database, in a thread (sync Supabase client; on the
    event loop it held up the greeting and every other request on the API process)."""
    await asyncio.to_thread(_update_connected_time_sync, session_id, connected)


def _update_connected_time_sync(session_id: str, connected: bool):
    """
    Update session connected time in database.

    On connect: Set lastConnectedAt
    On disconnect: Add elapsed time to totalConnectedSeconds
    """
    try:
        supabase = get_supabase_client()
        from lib.supabase_client import with_updated_at

        if connected:
            # User connected - record the time
            supabase.table("ExamSession").update(with_updated_at({
                "lastConnectedAt": datetime.now(timezone.utc).isoformat(),
                "lastDisconnectedAt": None,  # Clear disconnect time
            })).eq("id", session_id).execute()
            print(f"✅ Session {session_id}: User connected at {datetime.now(timezone.utc)}")
        else:
            # User disconnected - calculate elapsed time and add to total
            session = supabase.table("ExamSession").select(
                "totalConnectedSeconds, lastConnectedAt"
            ).eq("id", session_id).single().execute()

            if session.data and session.data.get("lastConnectedAt"):
                last_connected = datetime.fromisoformat(
                    session.data["lastConnectedAt"].replace('Z', '+00:00')
                )
                if last_connected.tzinfo is None:
                    last_connected = last_connected.replace(tzinfo=timezone.utc)
                elapsed_seconds = int((datetime.now(timezone.utc) - last_connected).total_seconds())
                new_total = session.data.get("totalConnectedSeconds", 0) + elapsed_seconds

                supabase.table("ExamSession").update(with_updated_at({
                    "totalConnectedSeconds": new_total,
                    "lastConnectedAt": None,  # Clear - user no longer connected
                    "lastDisconnectedAt": datetime.now(timezone.utc).isoformat(),
                })).eq("id", session_id).execute()

                print(f"✅ Session {session_id}: User disconnected. Added {elapsed_seconds}s, total: {new_total}s")

    except Exception as e:
        print(f"❌ Error updating connected time: {e}")


async def monitor_credit_limit(
    session_id: str,
    user_id: str,
    room,
    audio_source,
    region: str,
    shutdown_event: asyncio.Event,
    tracker: ConnectedTimeTracker = None,
    dg_ws=None,
    product: str = "WORKSPACE",
):
    """
    Background task to monitor user's remaining voice minutes.
    Warns at 2 minutes remaining, force-ends at 0.
    Uses local ConnectedTimeTracker to avoid DB reads every cycle.

    `product` selects which Entitlement row to check ("CLAT" or "WORKSPACE").
    """
    from credits import check_voice_minutes, calculate_session_minutes

    warned = False

    while not shutdown_event.is_set():
        try:
            await asyncio.sleep(60)  # Check every minute

            if shutdown_event.is_set():
                break

            # Get user's remaining minutes (1 DB query)
            # Supabase query in a thread, not on the event loop: it took 0.35 to 0.9 s from the
            # test machine, and on the loop it stalls audio to Flux and TTS for that long.
            has_credits, remaining_minutes = await asyncio.to_thread(check_voice_minutes, user_id, product)

            # Get current session time from local tracker (no DB query)
            total_seconds = tracker.get_total_seconds() if tracker else 0

            current_session_minutes = calculate_session_minutes(total_seconds)
            effective_remaining = remaining_minutes - current_session_minutes

            print(f"📊 Credit check: {remaining_minutes} mins available, {current_session_minutes} mins used this session, {effective_remaining} mins remaining")

            if effective_remaining <= 2 and not warned:
                # Warn user
                warning_msg = "Warning: You have approximately 2 minutes of voice time remaining. The session will end automatically after that."
                await generate_and_stream_tts(warning_msg, audio_source, region, dg_ws=dg_ws)
                await send_data_message(room, "warning", warning_msg)
                warned = True
                print(f"⚠️ Credit warning sent to user {user_id}")

            elif effective_remaining <= 0:
                # Force end
                force_end_msg = "Your voice minutes have been exhausted. The exam will now end. Your progress has been saved."
                await generate_and_stream_tts(force_end_msg, audio_source, region, dg_ws=dg_ws)
                await send_data_message(room, "force_end", force_end_msg)
                print(f"🛑 Force ending session for user {user_id} - credits exhausted")

                # Set shutdown event to stop the monitor
                shutdown_event.set()

                # Disconnect room after a short delay for TTS to complete
                await asyncio.sleep(3)
                await room.disconnect()
                break

        except Exception as e:
            print(f"❌ Error in credit monitor: {e}")


async def handle_reconnect(
    saved_state: dict,
    room,
    tts_queue,
    send_data_fn,
):
    """
    Handle student reconnection with context.
    Provides a welcome-back message with current position and time remaining.

    Args:
        saved_state: The restored state values from checkpoint
        room: LiveKit room for data channel messages
        tts_queue: TTS queue for speaking the message
        send_data_fn: Function to send data channel messages
    """
    current_q = saved_state.get("current_index", 0) + 1
    total_q = saved_state.get("total_questions", "?")

    # Calculate time remaining if available
    time_info = ""
    exam_start = saved_state.get("exam_start_time")
    duration = saved_state.get("duration_minutes")
    if exam_start and duration:
        import time
        elapsed = time.time() - exam_start
        remaining = (duration * 60) - elapsed
        if remaining > 0:
            mins = int(remaining // 60)
            time_info = f" You have about {mins} minutes remaining."

    reconnect_msg = f"Welcome back. We were on question {current_q} of {total_q}.{time_info} Ready to continue?"

    print(f"🔄 Reconnection message: {reconnect_msg}")

    # Send via data channel
    await send_data_fn(room, "instruction", reconnect_msg)

    # Re-send current question so frontend context panel repopulates
    current_question = saved_state.get("current_question")
    total_q = saved_state.get("total_questions")
    if current_question and total_q:
        await send_question_data(room, current_question, saved_state.get("current_index", 0), total_q)

    # Speak via TTS
    await tts_queue.enqueue(reconnect_msg)
    try:
        await asyncio.wait_for(tts_queue.wait_until_empty(), timeout=30.0)
    except asyncio.TimeoutError:
        print("⚠️ TTS queue timeout during reconnect - continuing anyway")


async def start_exam_agent(
    room_name: str,
    token: str,
    qp_id: str,
    thread_id: str,
    region: str = "global",
    session_id: str = None,
    user_id: str = None,
    language: str = "en",
    exam_type: str = "general",
    product: str = "WORKSPACE",
):
    """
    Exam agent that joins a LiveKit room, listens to student audio,
    processes with LangGraph exam agent, and responds with TTS.

    Features:
    - Streaming response architecture with TTSQueue
    - Interruption handling with prosody classification
    - English only (the Sarvam Tamil/Indic pipeline is disabled, 2026-11-30)

    Args:
        room_name: LiveKit room name
        token: LiveKit access token
        qp_id: Question paper ID
        thread_id: Thread ID for conversation persistence
        region: Geo region (kept for backward compat, not used for TTS routing)
        session_id: ExamSession database ID for tracking
        user_id: User ID for credit tracking
        language: Language code. Only English is spoken; the Indic (Sarvam) routing is disabled, so this is stored but ignored.
        exam_type: Exam type ("general", "clat_legal_reasoning", etc.)
    """
    from livekit import rtc

    # Initialize async exam agent graph (lazy, first call compiles)
    exam_agent_graph = await get_exam_agent_graph()

    # Select fastest LLM provider for this session (OpenAI vs Gemini, Cerebras backup)
    from agents.exam_agent import select_exam_llm, _provider_order
    import agents.exam_agent as _ea
    # In a thread: this agent runs inside the API's event loop, so a sync call here would stall
    # every other request and session on the server while the LLM ping is in flight.
    _ea._provider_order = await asyncio.to_thread(select_exam_llm)

    # Connect to LiveKit room
    room = await connect_to_room(room_name, token)
    print(f"📝 QP ID: {qp_id}, Thread ID: {thread_id}")
    print(f"🎯 Region: {region.upper()}, Language: {language.upper()}")
    print(f"📋 Session ID: {session_id}, User ID: {user_id}")

    # Publish audio track for TTS
    audio_source, audio_track = await publish_audio_track(room)

    # Deepgram TTS WebSocket — opened lazily in trigger_greeting() so the
    # connection is fresh (no idle timeout risk while waiting for student to join)
    dg_ws, dg_ws_cleanup = None, None

    # Create TTS queue for handling multi-step responses
    async def speak_with_duration(text: str) -> float:
        """Speak text and return actual duration.

        Checks cancel_event before starting — skips stale messages after interruption.
        Uses persistent Deepgram WS when available, with auto-reconnect on failure.
        """
        nonlocal dg_ws, dg_ws_cleanup

        if tts_queue.cancel_event.is_set():
            return 0.0  # Cancelled, skip

        # [SARVAM DISABLED 2026-11-30] Convert to Tanglish for Tamil sessions
        # if language in ["ta", "ta-IN"]:
        #     print(f"🇮🇳 Converting to Tanglish: '{text[:50]}...'")
        #     text = await convert_to_tanglish(text)
        #     print(f"   → '{text[:50]}...'")

        try:
            duration = await generate_and_stream_tts(
                text, audio_source, region, language,
                cancel_event=tts_queue.cancel_event,
                dg_ws=dg_ws,
            )
            # Proactively reconnect WS after cancellation to avoid
            # stale connection on next TTS attempt
            if tts_queue.cancel_event.is_set() and dg_ws is not None:
                try:
                    if dg_ws_cleanup:
                        await dg_ws_cleanup()
                except Exception:
                    pass
                try:
                    dg_ws, dg_ws_cleanup = await open_tts_ws()
                except Exception:
                    dg_ws, dg_ws_cleanup = None, None
            return duration
        except Exception as e:
            if dg_ws is None:
                raise  # REST failed, nothing to retry
            # WS error — attempt reconnect once
            print(f"⚠️ TTS WS error: {e}, reconnecting...")
            try:
                if dg_ws_cleanup:
                    await dg_ws_cleanup()
            except Exception:
                pass
            try:
                dg_ws, dg_ws_cleanup = await open_tts_ws()
                print("✅ TTS WebSocket reconnected")
                duration = await generate_and_stream_tts(
                    text, audio_source, region, language,
                    cancel_event=tts_queue.cancel_event,
                    dg_ws=dg_ws,
                )
                return duration
            except Exception as retry_err:
                print(f"⚠️ TTS WS reconnect failed, falling back to REST: {retry_err}")
                dg_ws, dg_ws_cleanup = None, None
                duration = await generate_and_stream_tts(
                    text, audio_source, region, language,
                    cancel_event=tts_queue.cancel_event,
                )
                return duration

    tts_queue = TTSQueue(speak_with_duration, min_gap=0.3, audio_source=audio_source)
    await tts_queue.start()
    print("🔊 TTS Queue started for streaming responses")

    # Per-question keyterm queue for Deepgram Flux STT. Exam-agent advance
    # pushes a `list[str]`; the STT handler consumes and sends Configure to
    # Flux so transcription is boosted for that question's vocabulary.
    keyterm_queue: "asyncio.Queue[list[str]]" = asyncio.Queue()
    _last_keyterm_qid: dict[str, str | None] = {"qid": None}

    def push_keyterms_for_question(q: dict | None) -> None:
        """Enqueue keyterms for a new question. Dedupes by question_id."""
        if not q:
            return
        qid = q.get("question_id") or q.get("text", "")[:80]
        if qid == _last_keyterm_qid["qid"]:
            return
        _last_keyterm_qid["qid"] = qid
        try:
            from services.exam_keyterms import keyterms_for_question
            terms = keyterms_for_question(q)
            if terms:
                keyterm_queue.put_nowait(terms)
        except Exception as e:
            print(f"⚠️ keyterm push failed (non-blocking): {e}")

    def on_partial_speech(transcript: str):
        """Sync callback: stop TTS when real words detected (>10 chars, filtered by STT handler)."""
        nonlocal speech_active
        speech_active = True  # Mark that student is currently speaking
        if not greeting_sent:
            return  # Ignore STT during greeting — let it finish uninterrupted
        if tts_queue.interrupt_on_speech(transcript):
            print(f"🎤 VAD: Speech confirmed — stopping TTS: '{transcript[:40]}...'")
            audio_source.clear_queue()  # Flush LiveKit audio buffer immediately

    async def stop_speaking():
        """Drop queued sentences and the audio already buffered in LiveKit (up to 5 s).

        A short "wait" or "stop" is under the partial-transcript threshold, so
        on_partial_speech never flushed the buffer for it."""
        await tts_queue.clear_and_interrupt()
        audio_source.clear_queue()

    async def apply_guardrails(response: str, current_question: dict | None) -> str:
        """Check response for violations and return hardcoded fallback on violation.

        No LLM retry — retry lacks exam context and produces nonsensical output
        like "Good luck studying!" mid-exam. Hardcoded fallbacks are safer for voice.
        """
        response = strip_internal_notes(response)
        response = truncate_for_voice(response)
        violation = check_violations(response, current_question)
        if violation is None:
            return response
        logger.warning(f"Guardrail violation: {violation}")
        return get_fallback(violation)

    # Shutdown event for graceful termination
    shutdown_event = asyncio.Event()

    # Track student connection state for time tracking
    student_connected = False
    reconnect_timer_task = None
    tracker = ConnectedTimeTracker()

    # Start credit monitoring if session_id and user_id provided
    if session_id and user_id:
        asyncio.create_task(
            monitor_credit_limit(
                session_id, user_id, room, audio_source, region,
                shutdown_event, tracker, dg_ws=dg_ws, product=product,
            )
        )
        print(f"📊 Credit monitor started for session {session_id} ({product})")

    async def handle_reconnect_timeout():
        """Called when reconnection grace period expires."""
        nonlocal student_connected
        await asyncio.sleep(RECONNECT_GRACE_PERIOD)

        if not student_connected and session_id:
            print(f"⏰ Reconnect timeout ({RECONNECT_GRACE_PERIOD}s) - marking session as ABANDONED")
            try:
                supabase = get_supabase_client()

                # Fetch session to check creditsDeducted flag (idempotent)
                session = supabase.table("ExamSession").select(
                    "totalConnectedSeconds, creditsDeducted"
                ).eq("id", session_id).single().execute()

                # Mark session as abandoned
                from lib.supabase_client import with_updated_at as _with_updated_at2
                supabase.table("ExamSession").update(_with_updated_at2({
                    "status": "ABANDONED",
                    "endedAt": datetime.now(timezone.utc).isoformat(),
                })).eq("id", session_id).execute()

                # Deduct credits only if not already deducted
                if session.data and not session.data.get("creditsDeducted"):
                    from credits import deduct_voice_minutes, calculate_session_minutes
                    minutes = calculate_session_minutes(session.data.get("totalConnectedSeconds", 0))
                    if minutes > 0:
                        deduct_voice_minutes(user_id, minutes, product)
                        print(f"💳 Deducted {minutes} minutes for abandoned session ({product})")

                    supabase.table("ExamSession").update(_with_updated_at2({
                        "creditsDeducted": True,
                    })).eq("id", session_id).execute()
                else:
                    print(f"✅ Credits already deducted for session {session_id}, skipping")

                # Disconnect room
                shutdown_event.set()
                await room.disconnect()

            except Exception as e:
                print(f"❌ Error handling reconnect timeout: {e}")

    @room.on("participant_connected")
    def on_participant_connected(participant):
        """Handle student connecting to the room."""
        nonlocal student_connected, reconnect_timer_task, greeting_sent

        if participant.identity.startswith("exam-agent"):
            return  # Ignore agent

        print(f"👤 Participant connected: {participant.identity}")
        student_connected = True
        tracker.on_connect()

        # Cancel initial join timer if running
        if initial_join_timer and not initial_join_timer.done():
            initial_join_timer.cancel()
            print("✅ Initial join timer cancelled - student connected")

        # Cancel reconnect timer if running
        if reconnect_timer_task and not reconnect_timer_task.done():
            reconnect_timer_task.cancel()
            print("✅ Reconnect timer cancelled - student reconnected")

        # Update connected time in DB (for persistence)
        if session_id:
            asyncio.create_task(update_connected_time(session_id, connected=True))

        # Check if this is a reconnection (has saved state with exam_started=True)
        async def handle_connect():
            nonlocal greeting_sent
            try:
                config = {"configurable": {"thread_id": thread_id}}
                saved_state = await exam_agent_graph.aget_state(config)

                if saved_state and saved_state.values and saved_state.values.get("exam_started"):
                    # This is a reconnection - provide context
                    print("🔄 Detected reconnection - providing context")
                    await handle_reconnect(
                        saved_state.values,
                        room,
                        tts_queue,
                        send_data_message,
                    )
                    greeting_sent = True  # Mark as handled
                else:
                    # First connection - trigger greeting
                    await trigger_greeting()
            except Exception as e:
                print(f"⚠️ Error checking state for reconnection: {e}")
                # Fallback to greeting
                await trigger_greeting()

        asyncio.create_task(handle_connect())

    @room.on("participant_disconnected")
    def on_participant_disconnected(participant):
        """Handle student disconnecting from the room."""
        nonlocal student_connected, reconnect_timer_task

        if participant.identity.startswith("exam-agent"):
            return  # Ignore agent

        print(f"👤 Participant disconnected: {participant.identity}")
        student_connected = False
        tracker.on_disconnect()

        # Update connected time in DB (for persistence)
        if session_id:
            asyncio.create_task(update_connected_time(session_id, connected=False))

        # Start reconnect grace period timer
        print(f"⏳ Starting {RECONNECT_GRACE_PERIOD}s reconnect grace period...")
        reconnect_timer_task = asyncio.create_task(handle_reconnect_timeout())

    # Initial join timeout - clean up if user never connects (pre-fetch created the session)
    INITIAL_JOIN_TIMEOUT = 180  # 3 minutes
    initial_join_timer = None

    async def handle_initial_join_timeout():
        """Clean up if no participant joins within the timeout."""
        await asyncio.sleep(INITIAL_JOIN_TIMEOUT)
        if not student_connected and not greeting_sent:
            print(f"⏰ No participant joined within {INITIAL_JOIN_TIMEOUT}s - shutting down agent")
            if session_id:
                try:
                    supabase = get_supabase_client()
                    from lib.supabase_client import with_updated_at as _with_updated_at
                    supabase.table("ExamSession").update(_with_updated_at({
                        "status": "ABANDONED",
                        "endedAt": datetime.now(timezone.utc).isoformat(),
                    })).eq("id", session_id).execute()
                except Exception as e:
                    print(f"⚠️ Error marking session abandoned on join timeout: {e}")
            shutdown_event.set()
            await room.disconnect()

    initial_join_timer = asyncio.create_task(handle_initial_join_timeout())

    # Preload first question (done once)
    first_invocation = True
    cached_question = None
    cached_total = None

    # Transcript deduplication (prevents double-processing on interruption race)
    last_processed = {"text": "", "time": 0.0}
    greeting_sent = False  # Track if greeting has been sent
    greeting_lock = asyncio.Lock()  # Prevent race between connect and first speech
    # One turn at a time. Each STT EndOfTurn (and each option click) spawns a
    # task; without this, two quick turns ran the graph concurrently on the
    # same thread (overlapping replies, racing checkpoint writes). Barge-in
    # still works: on_partial_speech stops TTS outside the lock, which lets
    # the running turn finish and release it.
    turn_lock = asyncio.Lock()

    # Local time warning state (avoids Redis get_state() after every turn)
    exam_start_ts = None  # Set when greeting completes
    exam_duration_mins = None  # Set from QP metadata
    warned_flags = {"5min": False, "2min": False, "1min": False}

    # Clickable option state: frontend sends option_selected via data channel
    pending_option = {"option": None, "question_number": None}
    speech_active = False  # True while STT is receiving partial transcripts

    @room.on("data_received")
    def on_data_received(data):
        """Handle data channel messages from frontend (e.g. option clicks)."""
        try:
            payload = _json.loads(data.data.decode())
            if payload.get("type") == "option_selected":
                pending_option["option"] = payload.get("option")
                pending_option["question_number"] = payload.get("question_number")
                print(f"🖱️ Student clicked option {pending_option['option']} for Q{pending_option['question_number']}")
                # Echo highlight back to frontend immediately
                asyncio.create_task(send_data_message(
                    room, "answer_registered", "",
                    selected_option=pending_option["option"],
                    question_number=pending_option["question_number"] or 0,
                ))
                # Process click immediately only if student is silent AND agent is not speaking
                if not speech_active and not tts_queue.is_speaking:
                    opt = pending_option["option"]
                    pending_option["option"] = None
                    pending_option["question_number"] = None
                    click_metadata = TurnMetadata(duration_ms=0, word_count=0)
                    asyncio.create_task(
                        process_complete_transcript_with_prosody(
                            f"[Student selected option {opt}]", click_metadata
                        )
                    )
                # If speaking or TTS playing: store pending_option, merge with next turn
        except Exception as e:
            print(f"⚠️ Error handling data channel message: {e}")

    async def trigger_greeting():
        """Trigger the greeting when student connects (before they speak)."""
        nonlocal first_invocation, cached_question, cached_total, greeting_sent, exam_start_ts, exam_duration_mins, dg_ws, dg_ws_cleanup

        async with greeting_lock:
            if greeting_sent:
                return  # Already greeted

            try:
                print(f"\n{'='*60}")
                print(f"🎉 Triggering greeting for new session...")
                print(f"{'='*60}\n")

                # Preload questions
                if first_invocation:
                    cached_question, cached_total = preload_first_question(qp_id)
                    if cached_question:
                        print(f"📚 Preloaded first question ({cached_total} total)")
                        push_keyterms_for_question(cached_question)
                    else:
                        print(f"⚠️ Failed to preload questions for QP: {qp_id}")
                    first_invocation = False

                # Read QP duration from Redis (set by /start-exam-session)
                try:
                    from redis import Redis
                    _redis = Redis.from_url(os.getenv("REDIS_URI", "redis://localhost:6379"), decode_responses=True)
                    cached_dur = _redis.get(f"qp:{qp_id}:duration")
                    exam_duration_mins = int(cached_dur) if cached_dur else 40
                except Exception:
                    exam_duration_mins = 40
                print(f"⏱️ Exam duration: {exam_duration_mins} minutes")

                # Load student persona from mastery graph (non-blocking)
                student_persona = None
                try:
                    from redis import Redis as _Redis
                    _r = _Redis.from_url(os.getenv("REDIS_URI", "redis://localhost:6379"), decode_responses=True)
                    import json as _json_mod
                    all_qs = _r.json().get(f"qp:{qp_id}:questions")
                    if all_qs and user_id:
                        qids = [q.get("question_id") for q in all_qs if q.get("question_id")]
                        if qids:
                            from services.mastery_service import get_student_persona_for_qp
                            student_persona = await asyncio.to_thread(get_student_persona_for_qp, user_id, qids)
                            if student_persona:
                                print(f"🧠 Loaded student persona: mastery={student_persona.get('overall_mastery')}, "
                                      f"weak={len(student_persona.get('weak_concepts', []))}, "
                                      f"gaps={len(student_persona.get('prerequisite_gaps', []))}")
                except Exception as e:
                    print(f"⚠️ Failed to load student persona (non-blocking): {e}")

                # Create state with SESSION_START marker to trigger greeting
                now = time_module.time()
                exam_start_ts = now
                exam_state = ExamState(
                    messages=[HumanMessage(content="[SESSION_START]")],
                    thread_id=thread_id,
                    qp_id=qp_id,
                    current_index=0,
                    current_question=cached_question,
                    total_questions=cached_total,
                    exam_started=False,  # This triggers GREETING_PROMPT
                    exam_start_time=now,  # Initialize exam start time
                    question_start_time=now,  # First question starts now
                    student_persona=student_persona,  # Mastery context
                    exam_type=exam_type,  # "general" or "clat_legal_reasoning"
                    duration_minutes=exam_duration_mins,  # From qp:{qp_id}:duration (40 if unset)
                )

                # Configuration for checkpointer
                config = {"configurable": {"thread_id": thread_id}}

                # Use streaming to get greeting response
                ai_response = None
                async for event in exam_agent_graph.astream(exam_state, config=config):
                    for node_name, state_update in event.items():
                        if "messages" in state_update:
                            for msg in state_update["messages"]:
                                if isinstance(msg, AIMessage) and msg.content:
                                    ai_response = msg.content

                if ai_response:
                    print(f"\n{'='*60}")
                    print(f"👋 GREETING:")
                    print(f"{ai_response}")
                    print(f"{'='*60}\n")

                    # Send greeting via data channel
                    await send_data_message(room, "instruction", ai_response)

                    # Don't send passage/question data yet - wait for student to say "Yes"
                    # Passage + question are sent when the first question triggers passage-reading flow

                    # Open Deepgram TTS WebSocket now (fresh connection, no idle risk)
                    try:
                        dg_ws, dg_ws_cleanup = await open_tts_ws()
                        print("✅ Deepgram TTS WebSocket opened (fresh for greeting)")
                    except Exception as e:
                        print(f"⚠️ TTS WebSocket failed, using REST fallback: {e}")

                    # Stream TTS greeting sentence-by-sentence.
                    # Splitting prevents a single long TTS call (~20s) from
                    # failing silently if the Deepgram WS drops mid-stream.
                    from agents.realtime_base import split_into_sentences
                    for sentence in split_into_sentences(ai_response):
                        await tts_queue.enqueue(sentence)
                    try:
                        await asyncio.wait_for(tts_queue.wait_until_empty(), timeout=30.0)
                    except asyncio.TimeoutError:
                        print("⚠️ TTS queue timeout during greeting - continuing anyway")
                    print("✅ Greeting complete")

                greeting_sent = True

            except Exception as e:
                print(f"❌ ERROR triggering greeting: {e}")
                import traceback
                traceback.print_exc()

    # [SARVAM DISABLED 2026-11-30] Only the Sarvam STT path used this wrapper. It also built TurnMetadata with a
    # keyword that does not exist (had_eager_end_of_turn), so it would have raised a TypeError.
#     async def process_complete_transcript(full_transcript: str):
#         """
#         Simple transcript processor without prosody metadata.
#         Used for Sarvam STT which doesn't provide prosody info yet.
#         Creates default metadata and delegates to prosody version.
#         """
#         default_metadata = TurnMetadata(
#             duration_ms=1000,  # Assume 1 second
#             had_eager_end_of_turn=False,
#             had_turn_resumed=False,
#             word_count=len(full_transcript.split())
#         )
#         await process_complete_transcript_with_prosody(full_transcript, default_metadata)

    plan_holder: dict = {"task": None, "started": 0.0}

    async def _wait_for_plan():
        """Strict deadline for the background planner (ADR 0034): wait at most EXAM_PLAN_WAIT_S, then cancel it so it
        can never write into the state while this turn runs, and go ahead without its notes."""
        from agents.exam_agent import EXAM_PLAN_WAIT_S
        task = plan_holder.get("task")
        if not task or task.done():
            return
        try:
            await asyncio.wait_for(asyncio.shield(task), timeout=EXAM_PLAN_WAIT_S)
        except asyncio.TimeoutError:
            task.cancel()
            print(f"⏳ Planner not ready {time_module.time() - plan_holder['started']:.1f}s after the reply: going ahead without it")
        except Exception as e:
            print(f"⚠️ Planner failed: {e}")

    def _start_plan():
        from agents.exam_agent import PLANNER_ENABLED, plan_after_reply
        if not PLANNER_ENABLED:
            return

        async def _plan():
            t = time_module.time()
            plan = await plan_after_reply(exam_agent_graph, {"configurable": {"thread_id": thread_id}})
            if plan:
                print(f"🗺️ Probe plan ready in {(time_module.time() - t) * 1000:.0f}ms "
                      f"(missing {plan.get('missing')}, {len(plan.get('follow_ups') or [])} follow-ups)")
        plan_holder["started"] = time_module.time()
        plan_holder["task"] = _spawn(_plan())

    async def process_complete_transcript_with_prosody(full_transcript: str, metadata: TurnMetadata):
        """Serialize turns; see turn_lock."""
        async with turn_lock:
            await _wait_for_plan()
            await _process_turn(full_transcript, metadata)
        _spawn(_summary_after_turn())
        _start_plan()

    async def _summary_after_turn():
        """Update the running summary once the reply is out (exam_agent.SUMMARY_AFTER_REPLY).

        Takes turn_lock so it never runs alongside a turn on this thread; a turn that starts while
        it runs waits for it."""
        from agents.exam_agent import SUMMARY_AFTER_REPLY, update_summary_after_reply
        if not SUMMARY_AFTER_REPLY:
            return
        async with turn_lock:
            t = time_module.time()
            try:
                if await update_summary_after_reply(exam_agent_graph, {"configurable": {"thread_id": thread_id}}):
                    print(f"✂️ Summary updated after reply in {(time_module.time() - t) * 1000:.0f}ms")
            except Exception as e:
                print(f"⚠️ Summary after reply failed: {e}")

    async def _process_turn(full_transcript: str, metadata: TurnMetadata):
        """
        Process complete user utterance with the exam agent using streaming.
        """
        nonlocal first_invocation, cached_question, cached_total, greeting_sent, last_processed, speech_active

        speech_active = False  # End-of-turn: speech is done

        # Defined before any use: the interruption branch below reads state
        # with it. It used to be assigned further down, which made `config`
        # a local referenced before assignment, so an acknowledgment during
        # TTS raised UnboundLocalError and the turn was silently dropped.
        config = {"configurable": {"thread_id": thread_id}}

        try:
            if not full_transcript.strip():
                print("⚠️ Empty transcript, skipping")
                return

            # Merge pending option click with transcript
            if pending_option["option"]:
                opt = pending_option["option"]
                pending_option["option"] = None
                pending_option["question_number"] = None
                full_transcript = f"[Student selected option {opt}] {full_transcript}"
                print(f"🖱️ Merged option click '{opt}' with transcript")

            # Dedup: skip if same transcript within 2 seconds (interruption race)
            now = time_module.time()
            if full_transcript == last_processed["text"] and now - last_processed["time"] < 2.0:
                print(f"⚠️ Duplicate transcript skipped: '{full_transcript[:40]}...'")
                return
            last_processed["text"] = full_transcript
            last_processed["time"] = now

            # Drop any STT that arrives before greeting finishes
            if not greeting_sent:
                print(f"🔇 Ignoring STT during greeting: '{full_transcript[:40]}...'")
                return

            # Check for interruption during TTS playback.
            # on_partial may have already stopped TTS (speech_interrupted=True)
            # before EndOfTurn fires, so check both flags.
            was_interrupted = tts_queue.speech_interrupted
            if tts_queue.is_speaking or was_interrupted:
                tts_queue.speech_interrupted = False  # Reset flag
                intent = classify_with_prosody(full_transcript, metadata)
                print(f"🎯 Interruption detected! Intent: {intent.value}")

                if intent == InterruptionIntent.ACKNOWLEDGMENT:
                    # Check if we're waiting for passage ack — "yes"/"ready" IS the ack
                    quick_state = await exam_agent_graph.aget_state(config)
                    if quick_state and quick_state.values and quick_state.values.get("waiting_for_passage_ack"):
                        print("📖 Passage ack detected — processing as input")
                        await stop_speaking()
                        # Fall through to graph invocation
                    else:
                        # "okay", "sure" → ignore (filler during TTS)
                        print("✅ Acknowledgment — ignoring")
                        return
                elif intent == InterruptionIntent.CANCEL:
                    # "stop", "wait" → clear queue (TTS may already be stopped)
                    print("🛑 Cancel — clearing TTS queue")
                    await stop_speaking()
                    return
                # NEW_INPUT → clear queue and process
                print("🆕 New input — clearing queue and processing")
                await stop_speaking()

            # ── Latency tracking ──
            t_stt_done = time_module.time()  # STT EndOfTurn timestamp
            turn_metrics = {
                "turn": len(_pipeline_metrics) + 1,
                "transcript": full_transcript[:80],
                "stt_turn_ms": round(metadata.duration_ms, 1),
                "word_count": metadata.word_count,
            }

            print(f"\n{'='*60}")
            print(f"🤖 Processing transcript with exam agent (streaming)...")
            print(f"📝 Student said: {full_transcript}")
            print(f"⏱️  Turn duration: {metadata.duration_ms:.0f}ms")
            print(f"{'='*60}\n")

            # Preload on first invocation (if not already done by greeting)
            if first_invocation:
                cached_question, cached_total = preload_first_question(qp_id)
                if cached_question:
                    print(f"📚 Preloaded first question ({cached_total} total)")
                else:
                    print(f"⚠️ Failed to preload questions for QP: {qp_id}")
                first_invocation = False

            # Capture previous index before running the graph
            t_state_start = time_module.time()
            prev_state = await exam_agent_graph.aget_state(config)
            prev_index = prev_state.values.get("current_index", 0) if prev_state and prev_state.values else None
            turn_metrics["state_fetch_ms"] = round((time_module.time() - t_state_start) * 1000, 1)

            # First turn after greeting — show passage, ask student to read it
            was_exam_started = prev_state.values.get("exam_started", False) if prev_state and prev_state.values else True
            if not was_exam_started and cached_question and cached_total:
                q = cached_question
                if q.get("passage_id"):
                    # Send passage to frontend for reading
                    await send_passage_data(room, q, 0, cached_total)
                    print(f"📤 Sent first passage data to frontend")
                    # TTS: announce passage
                    chapter = q.get("passage_chapter", "")
                    section = q.get("passage_section", "")
                    intro = f"Here's a passage from {chapter}, {section}." if (chapter or section) else "Here's the first passage."
                    await tts_queue.enqueue(intro)
                    await tts_queue.enqueue("Take a look at the passage on your screen and let me know when you're ready.")
                    try:
                        await asyncio.wait_for(tts_queue.wait_until_empty(), timeout=30.0)
                    except asyncio.TimeoutError:
                        pass
                    # Set waiting_for_passage_ack in graph state so next turn sends question
                    await exam_agent_graph.aupdate_state(
                        config,
                        {"waiting_for_passage_ack": True, "exam_started": True},
                    )
                    _pipeline_metrics.append(turn_metrics)
                    return  # Don't run LLM - just wait for "ready"

            # Pre-filter: passage acknowledgment — student said "ready" after passage read
            if prev_state and prev_state.values and prev_state.values.get("waiting_for_passage_ack"):
                current_q_ack = prev_state.values.get("current_question")
                idx_ack = prev_state.values.get("current_index", 0)
                total_ack = prev_state.values.get("total_questions")
                if current_q_ack and total_ack:
                    await send_question_data(room, current_q_ack, idx_ack, total_ack)
                # Fall through to normal graph invocation — agent() will present the question

            # Pre-filter: detect student reading question aloud
            current_q = prev_state.values.get("current_question") if prev_state and prev_state.values else None
            if is_reading_question(full_transcript, current_q):
                print(f"🔇 Student reading question aloud — intercepted")
                await tts_queue.enqueue(
                    "Please don't read the question out loud. Take your time and tell me your answer when you're ready."
                )
                try:
                    await asyncio.wait_for(tts_queue.wait_until_empty(), timeout=15.0)
                except asyncio.TimeoutError:
                    pass
                return

            # Checkpointer automatically restores all state fields from last invocation.
            # add_messages reducer appends the new HumanMessage to existing messages.
            # No manual restoration needed for current_index, current_question, time tracking, etc.
            #
            # If student interrupted, remove the last AIMessage from state — the student
            # only heard part of it, so the LLM shouldn't reference the unheard portion.
            messages_input = []
            if was_interrupted and prev_state and prev_state.values:
                for msg in reversed(prev_state.values.get("messages", [])):
                    if isinstance(msg, AIMessage) and msg.content:
                        messages_input.append(RemoveMessage(id=msg.id))
                        print(f"🗑️ Removing interrupted AIMessage from state: '{msg.content[:50]}...'")
                        break
            messages_input.append(HumanMessage(content=full_transcript))
            exam_state = {"messages": messages_input}

            # Track the final response
            final_response = None
            final_response_id = None
            question_data_sent = False  # Ensure we only send once per turn
            pending_question_data = None  # Deferred until after LLM response

            # ── LLM timing ──
            t_llm_start = time_module.time()
            t_llm_first_event = None

            # Stream agent responses as they're emitted
            async for event in exam_agent_graph.astream(exam_state, config=config):
                if t_llm_first_event is None:
                    t_llm_first_event = time_module.time()

                for node_name, state_update in event.items():
                    print(f"📥 Event from node: {node_name}")

                    # Capture question data from advance node — don't send yet.
                    # We defer sending until after the LLM response so the
                    # frontend updates at the same moment the agent speaks.
                    if node_name == "advance" and not question_data_sent:
                        new_index = state_update.get("current_index")
                        new_question = state_update.get("current_question")
                        total_q = state_update.get("total_questions") or cached_total

                        if new_question and new_index is not None and new_index != prev_index:
                            pending_question_data = (new_question, new_index, total_q)
                            question_data_sent = True
                            # Push keyterms for the new question so Flux is
                            # boosted before the student starts answering.
                            push_keyterms_for_question(new_question)
                        elif new_question is None and new_index is not None and new_index > 0:
                            await send_data_message(room, "exam_complete", "All questions completed.")
                            question_data_sent = True

                    # Check for messages in state updates
                    if "messages" in state_update:
                        for msg in state_update["messages"]:
                            # Handle AI messages (final response)
                            if isinstance(msg, AIMessage) and msg.content:
                                final_response = msg.content
                                final_response_id = msg.id

            t_llm_done = time_module.time()
            turn_metrics["llm_total_ms"] = round((t_llm_done - t_llm_start) * 1000, 1)
            if t_llm_first_event:
                turn_metrics["llm_ttfe_ms"] = round((t_llm_first_event - t_llm_start) * 1000, 1)
            turn_metrics["response_chars"] = len(final_response) if final_response else 0

            if final_response:
                print(f"\n{'='*60}")
                print(f"✅ AGENT RESPONSE:")
                print(f"{final_response}")
                print(f"{'='*60}\n")

                # Fallback: if advance node didn't fire (e.g. no tool call),
                # check post-state for advancement we might have missed
                if not question_data_sent:
                    post_state = await exam_agent_graph.aget_state(config)
                    if post_state and post_state.values:
                        new_index = post_state.values.get("current_index", 0)
                        new_question = post_state.values.get("current_question")
                        total_q = post_state.values.get("total_questions")

                        # Question 1 of a non-passage exam is read by code on the first turn after the
                        # greeting, without the advance node, so the index stays 0. Send its card when the
                        # exam has just started, or the screen shows no options and the timer never starts.
                        started_now = not was_exam_started and post_state.values.get("exam_started")
                        if new_question and (prev_index is None or new_index != prev_index or started_now):
                            await send_question_data(room, new_question, new_index, total_q)
                            push_keyterms_for_question(new_question)

                        if new_question is None and new_index > 0:
                            await send_data_message(room, "exam_complete", "All questions completed.")

                # Guardrail check on final LLM response
                # Use prev_state's question (the one the response was generated for)
                current_q_for_guard = prev_state.values.get("current_question") if prev_state and prev_state.values else None
                original_response = final_response
                final_response = await apply_guardrails(final_response, current_q_for_guard)

                # Sync cleaned response back to LangGraph state so the LLM,
                # correction agent, and summarizer all see what was actually spoken
                if final_response != original_response and final_response_id:
                    await exam_agent_graph.aupdate_state(
                        config,
                        {"messages": [AIMessage(content=final_response, id=final_response_id)]},
                    )
                    logger.info("Guardrail patched AI message in state")

                # Speech-only fallback: if LLM detected the option from voice,
                # strip the [DETECTED: X] prefix and send answer_registered to frontend.
                # Runs before the passage-transition branch below, which speaks
                # final_response and returns early; otherwise the prefix was
                # read aloud ("detected B").
                import re as _re
                if final_response:
                    # Some models open with blank lines; match the tag after them, or it is spoken.
                    final_response = final_response.strip()
                    _det_match = _re.match(r'\[DETECTED:\s*([A-D])\]\s*', final_response)
                    if _det_match:
                        _detected_opt = _det_match.group(1)
                        final_response = _re.sub(r'\[DETECTED:\s*[A-D]\]\s*', '', final_response)
                        _q_num = prev_state.values.get("current_index", 0) + 1 if prev_state and prev_state.values else 0
                        await send_data_message(room, "answer_registered", "",
                            selected_option=_detected_opt, question_number=_q_num)
                        print(f"🖱️ LLM detected option {_detected_opt} from voice — sent to frontend")

                # Send pending question data now that LLM response is ready
                # (syncs frontend question card with agent speech)
                if pending_question_data:
                    q, idx, total = pending_question_data
                    prev_pid = prev_state.values.get("current_passage_id") if prev_state and prev_state.values else None
                    new_pid = q.get("passage_id")

                    if new_pid and new_pid != prev_pid:
                        # Passage transition — read passage deterministically via TTS
                        # 1. Send passage data to frontend (reading pane)
                        await send_passage_data(room, q, idx, total)
                        # 2. TTS the agent's transition comment (sentence-split)
                        from agents.realtime_base import split_into_sentences as _split_sentences
                        if final_response:
                            for sent in _split_sentences(final_response):
                                await tts_queue.enqueue(sent)
                        # 3. TTS passage intro + full passage text
                        chapter = q.get("passage_chapter", "")
                        section = q.get("passage_section", "")
                        is_first_passage = prev_pid is None
                        if chapter or section:
                            passage_intro = f"Here's a passage from {chapter}, {section}." if is_first_passage else f"Here's a new passage from {chapter}, {section}."
                        else:
                            passage_intro = "Here's the first passage." if is_first_passage else "Here's the next passage."
                        await tts_queue.enqueue(passage_intro)
                        await tts_queue.enqueue("Take a look at the passage on your screen and let me know when you're ready.")
                        # Wait for TTS to complete
                        try:
                            await asyncio.wait_for(tts_queue.wait_until_empty(), timeout=60.0)
                        except asyncio.TimeoutError:
                            print("⚠️ TTS queue timeout during passage read - continuing anyway")
                        # DON'T send question data yet — wait for student "ready"
                        _pipeline_metrics.append(turn_metrics)
                        return
                    else:
                        # Same passage or no passage — send question data immediately
                        await send_question_data(room, q, idx, total)

                # Send probe text to frontend for subtitle display
                # (probe = agent response that's not a question presentation)
                if not pending_question_data and final_response:
                    await send_data_message(room, "probe", final_response)

                # ── TTS timing ──
                t_tts_enqueue = time_module.time()

                # Enqueue final response to TTS queue
                await tts_queue.enqueue(final_response)

                # Wait for all TTS to complete
                try:
                    await asyncio.wait_for(tts_queue.wait_until_empty(), timeout=30.0)
                except asyncio.TimeoutError:
                    print("⚠️ TTS queue timeout - continuing anyway")

                t_tts_done = time_module.time()
                turn_metrics["tts_total_ms"] = round((t_tts_done - t_tts_enqueue) * 1000, 1)
                turn_metrics["e2e_ms"] = round((t_tts_done - t_stt_done) * 1000, 1)
                turn_metrics["stt_to_speech_ms"] = round((t_tts_enqueue - t_stt_done) * 1000, 1)

                _pipeline_metrics.append(turn_metrics)
                print(f"\n📊 LATENCY Turn {turn_metrics['turn']}: "
                      f"STT→LLM={turn_metrics.get('state_fetch_ms',0):.0f}ms | "
                      f"LLM={turn_metrics['llm_total_ms']:.0f}ms (TTFE={turn_metrics.get('llm_ttfe_ms',0):.0f}ms) | "
                      f"TTS={turn_metrics['tts_total_ms']:.0f}ms | "
                      f"E2E={turn_metrics['e2e_ms']:.0f}ms | "
                      f"STT→Speech={turn_metrics['stt_to_speech_ms']:.0f}ms")
                print("✅ Agent response complete")
                last_processed["time"] = time_module.time()  # Extend dedup window through turn

                # Backend session guardrail: force-end after duration_minutes
                if exam_start_ts and exam_duration_mins:
                    elapsed = time_module.time() - exam_start_ts
                    if elapsed > exam_duration_mins * 60:
                        print(f"⏰ Session time limit reached ({exam_duration_mins} mins)")
                        await tts_queue.enqueue("That's the end of the exam. Your report will be ready in a couple of minutes.")
                        try:
                            await asyncio.wait_for(tts_queue.wait_until_empty(), timeout=15.0)
                        except asyncio.TimeoutError:
                            pass
                        await send_data_message(room, "force_end", "Session time limit reached.")
                        return
            else:
                print("⚠️ No final AI response from agent")

        except Exception as e:
            print(f"❌ ERROR processing transcript: {e}")
            import traceback
            traceback.print_exc()

    # Subscribe to user audio tracks
    @room.on("track_subscribed")
    def on_track_subscribed(
        track,
        publication,
        participant
    ):
        from livekit import rtc
        if track.kind != rtc.TrackKind.KIND_AUDIO:
            return

        print(f"🎧 Received audio track from {participant.identity}")

        # English only: Deepgram Flux with prosody tracking.
        # [SARVAM DISABLED 2026-11-30] The Tamil/Hindi/Telugu branch (Sarvam STT, translate mode) is commented out:
        #
#         # Choose STT handler based on language
#         # Tamil/Indic: Use Sarvam STT with translate mode (Tamil speech → English text)
#         # English: Use Deepgram Flux with prosody tracking
#         if language in ["ta", "ta-IN", "hi", "hi-IN", "te", "te-IN"]:
#             print(f"🎙️ Using Sarvam STT for {language}")
#             # Sarvam STT with translate mode - outputs English for LLM processing
#             asyncio.create_task(
#                 create_stt_handler_sarvam(
#                     track=track,
#                     on_end_of_turn=process_complete_transcript,  # Use simple handler (no prosody)
#                     language=language if "-IN" in language else f"{language}-IN",
#                     mode="translate",  # Tamil → English for LLM
#                 )
#             )
#         else:
#             # English: Use Deepgram Flux with prosody tracking
#             asyncio.create_task(
#                 create_stt_handler_with_prosody(
#                     track=track,
#                     on_end_of_turn=process_complete_transcript_with_prosody,
#                     on_partial=on_partial_speech,
#                     keyterm_queue=keyterm_queue,
#                 )
#             )

        async def on_stt_reconnect():
            # The Flux connection dropped and a new one is open. Speech sent into the dead socket
            # was never heard, so ask once, unless a turn is being answered or the agent is talking.
            if turn_lock.locked() or tts_queue.is_speaking:
                return
            await tts_queue.enqueue(
                "Sorry, I lost the audio for a moment. If you were answering, could you say that again?"
            )

        asyncio.create_task(
            create_stt_handler_with_prosody(
                track=track,
                on_end_of_turn=process_complete_transcript_with_prosody,
                on_partial=on_partial_speech,
                keyterm_queue=keyterm_queue,
                on_reconnect=on_stt_reconnect,
            )
        )

    # Check for participants who joined before handlers were registered (race condition)
    for p in room.remote_participants.values():
        if not p.identity.startswith("exam-agent"):
            print(f"👤 Participant already in room: {p.identity} (detected post-handler setup)")
            on_participant_connected(p)
            # Also handle already-published audio tracks
            for pub in p.track_publications.values():
                if pub.track and pub.track.kind == rtc.TrackKind.KIND_AUDIO:
                    print(f"🎧 Found existing audio track from {p.identity}")
                    on_track_subscribed(pub.track, pub, p)
            break

    # Wait for room to close
    print("✅ Exam agent ready and listening...")
    try:
        await asyncio.Future()  # Run forever until disconnected
    finally:
        # Cleanup TTS WebSocket
        if dg_ws_cleanup:
            try:
                await dg_ws_cleanup()
                print("🔇 TTS WebSocket closed")
            except Exception as e:
                print(f"⚠️ TTS WS cleanup error: {e}")
        # Cleanup TTS queue on shutdown
        await tts_queue.stop()
        print("🔇 TTS Queue stopped")


async def main(
    room_name: str,
    token: str,
    qp_id: str,
    thread_id: str,
    region: str = "global",
    session_id: str = None,
    user_id: str = None,
    language: str = "en",
    exam_type: str = "general",
    product: str = "WORKSPACE",
):
    """
    Main entry point - called from API endpoint.
    In production, this is spawned as a background task from FastAPI.

    Example usage from api.py:
        asyncio.create_task(
            main(room_name, token, qp_id, thread_id, region, session_id, user_id, language)
        )
    """
    try:
        print(f"\n{'='*60}")
        print(f"🚀 Starting Exam Agent with Streaming + TTSQueue")
        print(f"Room: {room_name}")
        print(f"QP ID: {qp_id}")
        print(f"Thread ID: {thread_id}")
        print(f"Region: {region.upper()}")
        print(f"Language: {language.upper()}")
        print(f"Session: {session_id}")
        print(f"User: {user_id}")
        print(f"Exam Type: {exam_type.upper()}")
        print(f"Product: {product}")
        print(f"{'='*60}\n")

        await start_exam_agent(
            room_name, token, qp_id, thread_id, region,
            session_id=session_id, user_id=user_id, language=language,
            exam_type=exam_type, product=product,
        )

    except KeyboardInterrupt:
        print("\n⚠️ Interrupted by user")
    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    print("⚠️  This module is meant to be called from api.py")
    print("For testing, provide: room_name, token, qp_id, thread_id, [region]")
    import sys
    if len(sys.argv) >= 5:
        asyncio.run(main(
            sys.argv[1],
            sys.argv[2],
            sys.argv[3],
            sys.argv[4],
            sys.argv[5] if len(sys.argv) > 5 else "india"
        ))
    else:
        print("Usage: python realtime_exam.py <room_name> <token> <qp_id> <thread_id> [region]")
