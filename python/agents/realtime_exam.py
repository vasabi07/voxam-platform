"""
Exam-specific realtime voice handler.
Uses exam_agent graph for exam/assessment sessions.
Includes voice minute tracking and credit monitoring.

Key features:
- Streaming response architecture with TTSQueue
- Two-step response pattern (emit_thinking → tools → response)
- Interruption handling with prosody classification
"""
import asyncio
import logging
import os
import time as time_module
from datetime import datetime, timezone
from typing import Optional
from langchain_core.messages import HumanMessage, AIMessage, ToolMessage

logger = logging.getLogger(__name__)

import json as _json

from agents.realtime_base import (
    connect_to_room,
    publish_audio_track,
    create_stt_handler_with_prosody,
    create_stt_handler_sarvam,
    stream_tts_sentences,
    send_data_message,
    convert_to_tanglish,
)


async def send_question_data(room, question: dict, index: int, total: int):
    """Send structured question data via data channel."""
    payload = {
        "type": "question",
        "question_number": index + 1,
        "total_questions": total,
        "text": question.get("text", ""),
        "question_type": question.get("question_type", "long_answer"),
        "options": question.get("options") or None,
        "difficulty": question.get("difficulty"),
        "image_url": question.get("image_url") or None,
    }
    await room.local_participant.publish_data(
        _json.dumps(payload).encode(), reliable=True
    )
    print(f"📤 Sent question {index + 1}/{total} data to frontend")
from agents.exam_agent import graph as exam_agent_graph, State as ExamState, preload_first_question
from agents.guardrails import check_violations, truncate_for_voice, get_fallback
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
    """
    Update session connected time in database.

    On connect: Set lastConnectedAt
    On disconnect: Add elapsed time to totalConnectedSeconds
    """
    try:
        supabase = get_supabase_client()

        if connected:
            # User connected - record the time
            supabase.table("ExamSession").update({
                "lastConnectedAt": datetime.now(timezone.utc).isoformat(),
                "lastDisconnectedAt": None,  # Clear disconnect time
            }).eq("id", session_id).execute()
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
                elapsed_seconds = int((datetime.now(timezone.utc) - last_connected).total_seconds())
                new_total = session.data.get("totalConnectedSeconds", 0) + elapsed_seconds

                supabase.table("ExamSession").update({
                    "totalConnectedSeconds": new_total,
                    "lastConnectedAt": None,  # Clear - user no longer connected
                    "lastDisconnectedAt": datetime.now(timezone.utc).isoformat(),
                }).eq("id", session_id).execute()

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
):
    """
    Background task to monitor user's remaining voice minutes.
    Warns at 2 minutes remaining, force-ends at 0.
    Uses local ConnectedTimeTracker to avoid DB reads every cycle.
    """
    from credits import check_voice_minutes, calculate_session_minutes

    warned = False

    while not shutdown_event.is_set():
        try:
            await asyncio.sleep(60)  # Check every minute

            if shutdown_event.is_set():
                break

            # Get user's remaining minutes (1 DB query)
            has_credits, remaining_minutes = check_voice_minutes(user_id)

            # Get current session time from local tracker (no DB query)
            total_seconds = tracker.get_total_seconds() if tracker else 0

            current_session_minutes = calculate_session_minutes(total_seconds)
            effective_remaining = remaining_minutes - current_session_minutes

            print(f"📊 Credit check: {remaining_minutes} mins available, {current_session_minutes} mins used this session, {effective_remaining} mins remaining")

            if effective_remaining <= 2 and not warned:
                # Warn user
                warning_msg = "Warning: You have approximately 2 minutes of voice time remaining. The session will end automatically after that."
                await stream_tts_sentences(warning_msg, audio_source, region)
                await send_data_message(room, "warning", warning_msg)
                warned = True
                print(f"⚠️ Credit warning sent to user {user_id}")

            elif effective_remaining <= 0:
                # Force end
                force_end_msg = "Your voice minutes have been exhausted. The exam will now end. Your progress has been saved."
                await stream_tts_sentences(force_end_msg, audio_source, region)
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
):
    """
    Exam agent that joins a LiveKit room, listens to student audio,
    processes with LangGraph exam agent, and responds with TTS.

    Features:
    - Streaming response architecture with TTSQueue
    - Two-step response pattern (emit_thinking → tools → response)
    - Interruption handling with prosody classification
    - Tamil/Indic language support via Sarvam

    Args:
        room_name: LiveKit room name
        token: LiveKit access token
        qp_id: Question paper ID
        thread_id: Thread ID for conversation persistence
        region: Geo region (kept for backward compat, not used for TTS routing)
        session_id: ExamSession database ID for tracking
        user_id: User ID for credit tracking
        language: Language code ("en", "ta", "hi", etc.) — drives TTS provider selection
    """
    # Connect to LiveKit room
    room = await connect_to_room(room_name, token)
    print(f"📝 QP ID: {qp_id}, Thread ID: {thread_id}")
    print(f"🎯 Region: {region.upper()}, Language: {language.upper()}")
    print(f"📋 Session ID: {session_id}, User ID: {user_id}")

    # Publish audio track for TTS
    audio_source, audio_track = await publish_audio_track(room)

    # Create TTS queue for handling multi-step responses
    async def speak_with_duration(text: str) -> float:
        """Speak text and return estimated duration.

        For Tamil sessions: converts English LLM response to Tanglish before TTS.
        """
        # Convert to Tanglish for Tamil sessions
        if language in ["ta", "ta-IN"]:
            print(f"🇮🇳 Converting to Tanglish: '{text[:50]}...'")
            text = await convert_to_tanglish(text)
            print(f"   → '{text[:50]}...'")

        await stream_tts_sentences(text, audio_source, region, language)
        # Estimate duration: ~2.5 words per second for TTS
        word_count = len(text.split())
        return word_count / 2.5

    tts_queue = TTSQueue(speak_with_duration, min_gap=0.3)
    await tts_queue.start()
    print("🔊 TTS Queue started for streaming responses")

    async def apply_guardrails(response: str, current_question: dict | None) -> str:
        """Check response for violations, retry once via LLM if found, fallback if retry also fails."""
        from langchain_core.messages import SystemMessage as _SysMsg
        from agents.exam_agent import llm as exam_llm

        # Length guard (always applies)
        response = truncate_for_voice(response)

        # Violation check
        violation = check_violations(response, current_question)
        if violation is None:
            return response  # Clean — vast majority of cases

        # Single LLM retry
        logger.warning(f"Guardrail violation: {violation}")
        retry_prompt = (
            f"Your previous response violated exam rules ({violation}). "
            "Respond again as a neutral exam proctor — do NOT reveal answers, hints, or key points. "
            "Keep it brief for voice."
        )
        try:
            retry_response = await exam_llm.ainvoke([_SysMsg(content=retry_prompt)])
            retry_text = truncate_for_voice(retry_response.content)
            if check_violations(retry_text, current_question) is None:
                return retry_text  # Retry succeeded
        except Exception:
            pass

        # Retry also failed — hardcoded fallback (last resort)
        logger.warning(f"Guardrail retry also failed, using fallback for {violation}")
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
            monitor_credit_limit(session_id, user_id, room, audio_source, region, shutdown_event, tracker)
        )
        print(f"📊 Credit monitor started for session {session_id}")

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
                supabase.table("ExamSession").update({
                    "status": "ABANDONED",
                    "endedAt": datetime.now(timezone.utc).isoformat(),
                }).eq("id", session_id).execute()

                # Deduct credits only if not already deducted
                if session.data and not session.data.get("creditsDeducted"):
                    from credits import deduct_voice_minutes, calculate_session_minutes
                    minutes = calculate_session_minutes(session.data.get("totalConnectedSeconds", 0))
                    if minutes > 0:
                        deduct_voice_minutes(user_id, minutes)
                        print(f"💳 Deducted {minutes} minutes for abandoned session")

                    supabase.table("ExamSession").update({
                        "creditsDeducted": True,
                    }).eq("id", session_id).execute()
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
                saved_state = exam_agent_graph.get_state(config)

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

    # Preload first question (done once)
    first_invocation = True
    cached_question = None
    cached_total = None
    greeting_sent = False  # Track if greeting has been sent
    greeting_lock = asyncio.Lock()  # Prevent race between connect and first speech

    # Local time warning state (avoids Redis get_state() after every turn)
    exam_start_ts = None  # Set when greeting completes
    exam_duration_mins = None  # Set from QP metadata
    warned_flags = {"5min": False, "2min": False, "1min": False}

    async def trigger_greeting():
        """Trigger the greeting when student connects (before they speak)."""
        nonlocal first_invocation, cached_question, cached_total, greeting_sent, exam_start_ts, exam_duration_mins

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
                    else:
                        print(f"⚠️ Failed to preload questions for QP: {qp_id}")
                    first_invocation = False

                # Read QP duration from Redis (set by /start-exam-session)
                try:
                    from redis import Redis
                    _redis = Redis.from_url("redis://localhost:6379", decode_responses=True)
                    cached_dur = _redis.get(f"qp:{qp_id}:duration")
                    exam_duration_mins = int(cached_dur) if cached_dur else 15
                except Exception:
                    exam_duration_mins = 15
                print(f"⏱️ Exam duration: {exam_duration_mins} minutes")

                # Load student persona from mastery graph (non-blocking)
                student_persona = None
                try:
                    from redis import Redis as _Redis
                    _r = _Redis.from_url("redis://localhost:6379", decode_responses=True)
                    import json as _json_mod
                    all_qs = _r.json().get(f"qp:{qp_id}:questions")
                    if all_qs and user_id:
                        qids = [q.get("question_id") for q in all_qs if q.get("question_id")]
                        if qids:
                            from services.mastery_service import get_student_persona_for_qp
                            student_persona = get_student_persona_for_qp(user_id, qids)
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

                    # Send first question data so frontend shows Q1 immediately
                    if cached_question and cached_total:
                        await send_question_data(room, cached_question, 0, cached_total)

                    # Guardrail check on greeting (LLM output)
                    ai_response = await apply_guardrails(ai_response, cached_question)

                    # Stream TTS greeting (enqueue to TTSQueue)
                    await tts_queue.enqueue(ai_response)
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

    async def process_complete_transcript(full_transcript: str):
        """
        Simple transcript processor without prosody metadata.
        Used for Sarvam STT which doesn't provide prosody info yet.
        Creates default metadata and delegates to prosody version.
        """
        default_metadata = TurnMetadata(
            duration_ms=1000,  # Assume 1 second
            had_eager_end_of_turn=False,
            had_turn_resumed=False,
            word_count=len(full_transcript.split())
        )
        await process_complete_transcript_with_prosody(full_transcript, default_metadata)

    async def process_complete_transcript_with_prosody(full_transcript: str, metadata: TurnMetadata):
        """
        Process complete user utterance with the exam agent using streaming.
        Handles two-step responses (emit_thinking → processing → response).
        """
        nonlocal first_invocation, cached_question, cached_total, greeting_sent

        try:
            if not full_transcript.strip():
                print("⚠️ Empty transcript, skipping")
                return

            # Check for interruption during TTS playback
            if tts_queue.is_speaking:
                intent = classify_with_prosody(full_transcript, metadata)
                print(f"🎯 Interruption detected! Intent: {intent.value}")

                if intent == InterruptionIntent.ACKNOWLEDGMENT:
                    # "okay", "sure" → let TTS continue
                    print("✅ Acknowledgment - continuing TTS")
                    return
                elif intent == InterruptionIntent.CANCEL:
                    # "stop", "wait" → clear queue
                    print("🛑 Cancel - clearing TTS queue")
                    await tts_queue.clear_and_interrupt()
                    return
                # NEW_INPUT → clear queue and process
                print("🆕 New input - clearing queue and processing")
                await tts_queue.clear_and_interrupt()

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

            # Configuration for checkpointer
            config = {"configurable": {"thread_id": thread_id}}

            # Capture previous index before running the graph
            prev_state = await exam_agent_graph.aget_state(config)
            prev_index = prev_state.values.get("current_index", 0) if prev_state and prev_state.values else None

            # Checkpointer automatically restores all state fields from last invocation.
            # add_messages reducer appends the new HumanMessage to existing messages.
            # No manual restoration needed for current_index, current_question, time tracking, etc.
            exam_state = {"messages": [HumanMessage(content=full_transcript)]}

            # Track the final response
            final_response = None
            question_data_sent = False  # Ensure we only send once per turn

            # Stream agent responses as they're emitted
            async for event in exam_agent_graph.astream(exam_state, config=config):
                for node_name, state_update in event.items():
                    print(f"📥 Event from node: {node_name}")

                    # Eagerly send question data as soon as process_response
                    # updates the index — arrives while LLM is still generating
                    if node_name == "process_response" and not question_data_sent:
                        new_index = state_update.get("current_index")
                        new_question = state_update.get("current_question")
                        total_q = state_update.get("total_questions") or cached_total

                        if new_question and new_index is not None and new_index != prev_index:
                            await send_question_data(room, new_question, new_index, total_q)
                            question_data_sent = True
                        elif new_question is None and new_index is not None and new_index > 0:
                            await send_data_message(room, "exam_complete", "All questions completed.")
                            question_data_sent = True

                    # Check for messages in state updates
                    if "messages" in state_update:
                        for msg in state_update["messages"]:
                            # Handle emit_thinking: Speak immediately for two-step UX
                            if isinstance(msg, ToolMessage) and "[EMIT_THINKING]" in str(msg.content):
                                thinking_text = str(msg.content).replace("[EMIT_THINKING]", "").strip()
                                if thinking_text:
                                    # Quick guardrail (no LLM retry — speed > variety for filler)
                                    current_q = prev_state.values.get("current_question") if prev_state and prev_state.values else None
                                    violation = check_violations(thinking_text, current_q)
                                    if violation:
                                        thinking_text = get_fallback(violation)
                                    print(f"💭 Speaking thinking: {thinking_text}")
                                    # Enqueue for immediate TTS (non-blocking)
                                    await tts_queue.enqueue(thinking_text)
                                continue

                            # Handle AI messages (final response)
                            if isinstance(msg, AIMessage) and msg.content:
                                final_response = msg.content

            if final_response:
                print(f"\n{'='*60}")
                print(f"✅ AGENT RESPONSE:")
                print(f"{final_response}")
                print(f"{'='*60}\n")

                # Fallback: if process_response didn't fire (e.g. no tool call),
                # check post-state for advancement we might have missed
                if not question_data_sent:
                    post_state = await exam_agent_graph.aget_state(config)
                    if post_state and post_state.values:
                        new_index = post_state.values.get("current_index", 0)
                        new_question = post_state.values.get("current_question")
                        total_q = post_state.values.get("total_questions")

                        if new_question and (prev_index is None or new_index != prev_index):
                            await send_question_data(room, new_question, new_index, total_q)

                        if new_question is None and new_index > 0:
                            await send_data_message(room, "exam_complete", "All questions completed.")

                # Guardrail check on final LLM response
                # Use prev_state's question (the one the response was generated for)
                current_q_for_guard = prev_state.values.get("current_question") if prev_state and prev_state.values else None
                final_response = await apply_guardrails(final_response, current_q_for_guard)

                # Enqueue final response to TTS queue
                await tts_queue.enqueue(final_response)

                # Wait for all TTS to complete
                try:
                    await asyncio.wait_for(tts_queue.wait_until_empty(), timeout=30.0)
                except asyncio.TimeoutError:
                    print("⚠️ TTS queue timeout - continuing anyway")
                print("✅ Agent response complete")

                # Check for time warnings locally (no Redis roundtrip)
                if exam_start_ts and exam_duration_mins:
                    elapsed = time_module.time() - exam_start_ts
                    remaining = (exam_duration_mins * 60) - elapsed

                    warning_msg = None
                    if remaining <= 60 and not warned_flags["1min"]:
                        warned_flags["1min"] = True
                        warning_msg = "One minute remaining in your exam."
                    elif remaining <= 120 and not warned_flags["2min"]:
                        warned_flags["2min"] = True
                        warning_msg = "Two minutes remaining."
                    elif remaining <= 300 and not warned_flags["5min"]:
                        warned_flags["5min"] = True
                        warning_msg = "Five minutes remaining."

                    if warning_msg:
                        print(f"⏰ Time warning: {warning_msg}")
                        await send_data_message(room, "warning", warning_msg)
                        await tts_queue.enqueue(warning_msg)
                        try:
                            await asyncio.wait_for(tts_queue.wait_until_empty(), timeout=30.0)
                        except asyncio.TimeoutError:
                            print("⚠️ TTS queue timeout on warning - continuing anyway")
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

        # Choose STT handler based on language
        # Tamil/Indic: Use Sarvam STT with translate mode (Tamil speech → English text)
        # English: Use Deepgram Flux with prosody tracking
        if language in ["ta", "ta-IN", "hi", "hi-IN", "te", "te-IN"]:
            print(f"🎙️ Using Sarvam STT for {language}")
            # Sarvam STT with translate mode - outputs English for LLM processing
            asyncio.create_task(
                create_stt_handler_sarvam(
                    track=track,
                    on_end_of_turn=process_complete_transcript,  # Use simple handler (no prosody)
                    language=language if "-IN" in language else f"{language}-IN",
                    mode="translate",  # Tamil → English for LLM
                )
            )
        else:
            # English: Use Deepgram Flux with prosody tracking
            asyncio.create_task(
                create_stt_handler_with_prosody(
                    track=track,
                    on_end_of_turn=process_complete_transcript_with_prosody,
                )
            )

    # Wait for room to close
    print("✅ Exam agent ready and listening...")
    try:
        await asyncio.Future()  # Run forever until disconnected
    finally:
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
        print(f"{'='*60}\n")

        await start_exam_agent(
            room_name, token, qp_id, thread_id, region,
            session_id=session_id, user_id=user_id, language=language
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
