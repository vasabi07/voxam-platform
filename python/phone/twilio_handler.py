"""
Twilio Media Streams handler - WebSocket orchestration.

Flow:
1. User calls Twilio number -> TwiML Bin (in Twilio Console) opens a Media Stream
2. Twilio connects WebSocket to /ws/phone-agent on our server
3. WebSocket receives mulaw audio -> Deepgram STT -> LLM -> Deepgram TTS -> back to Twilio
"""

import asyncio
import base64
import json
import os
import time

from fastapi import WebSocket
from langchain_core.messages import HumanMessage, AIMessage

from phone.deepgram_phone import PhoneSTT, open_tts_ws_phone, generate_phone_tts_ws, generate_phone_tts_rest
from agents.inquiry_agent import get_inquiry_graph, InquiryState
from lib.tts_queue import TTSQueue, classify_with_prosody, TurnMetadata, InterruptionIntent

import re
import time as time_module
import httpx

_phone_pipeline_metrics: list[dict] = []

# Chunk boundary: sentence-end punctuation OR a comma followed by whitespace + an
# alphabetic character. The (?=[a-zA-Z]) lookahead avoids splitting numeric values
# like "1,000" or "9 AM, 9:30 AM" mid-list (those have spaces but the next token is
# usually a digit). Comma-level splitting cuts time-to-first-TTS by ~250ms with a
# small prosody cost (Aura synthesizes each chunk independently).
_SENTENCE_END = re.compile(r'[.!?]\s|,\s(?=[a-zA-Z])')

# Don't split if first chunk is shorter than this (avoids "Great!" [pause] "Which date...")
_MIN_FIRST_SENTENCE_CHARS = 30
# Don't split downstream chunks shorter than this (avoids tiny "and ten." fragments)
_MIN_CHUNK_CHARS = 20


def get_phone_pipeline_metrics() -> list[dict]:
    """Return collected pipeline metrics (for test scripts)."""
    return _phone_pipeline_metrics


def _extract_sentence(buffer: str, min_chars: int = 0) -> tuple[str | None, str]:
    """Extract the first chunk that's at least min_chars long, splitting on the
    earliest acceptable sentence/comma boundary.

    If a boundary produces a chunk shorter than min_chars (e.g. "Great!" = 6),
    we skip past it and look for the next boundary - so "Great! Today is..."
    yields "Great! Today is..." rather than "Great!" alone.

    Returns (chunk, remaining) or (None, buffer) if no acceptable boundary yet.
    """
    pos = 0
    while True:
        match = _SENTENCE_END.search(buffer, pos)
        if not match:
            return None, buffer
        end = match.end()
        chunk = buffer[:end].strip()
        if len(chunk) >= min_chars:
            return chunk, buffer[end:]
        pos = end  # too-short chunk, try next boundary


# ============================================================
# WEBSOCKET HANDLER
# ============================================================

async def phone_agent_websocket(websocket: WebSocket):
    """Handle Twilio Media Stream WebSocket connection.

    Orchestrates: Twilio audio -> Deepgram STT -> LLM -> Deepgram TTS -> Twilio audio
    """
    await websocket.accept()

    # State
    stream_sid = None
    call_sid = None
    stt = None
    tts_queue = None
    inquiry_graph = None
    greeting_sent = False
    processing_lock = asyncio.Lock()
    call_ended = False

    # Persistent Deepgram TTS WebSocket (low latency)
    dg_ws = None
    dg_ws_cleanup = None

    async def hang_up_call():
        """End the Twilio call via REST API. Closing WebSocket alone doesn't hang up."""
        if not call_sid:
            return
        account_sid = os.getenv("TWILIO_ACCOUNT_SID", "")
        auth_token = os.getenv("TWILIO_AUTH_TOKEN", "")
        if not account_sid or not auth_token:
            print("Phone: cannot hang up - missing TWILIO_ACCOUNT_SID or TWILIO_AUTH_TOKEN")
            return
        try:
            async with httpx.AsyncClient() as client:
                resp = await client.post(
                    f"https://api.twilio.com/2010-04-01/Accounts/{account_sid}/Calls/{call_sid}.json",
                    auth=(account_sid, auth_token),
                    data={"Status": "completed"},
                )
                print(f"Phone: hang up call {call_sid} -> {resp.status_code}")
        except Exception as e:
            print(f"Phone: hang up failed: {e}")

    async def speak_fn(text: str) -> float:
        """TTS speak function for TTSQueue - streams mulaw audio to Twilio.

        Uses persistent WebSocket for low latency (~20-50ms TTFB).
        Falls back to REST on WS failure with auto-reconnect.
        """
        nonlocal dg_ws, dg_ws_cleanup

        if call_ended or stream_sid is None:
            return 0.0

        if tts_queue and tts_queue.cancel_event.is_set():
            return 0.0

        if dg_ws is not None:
            try:
                duration = await generate_phone_tts_ws(
                    text, stream_sid, websocket, dg_ws,
                    cancel_event=tts_queue.cancel_event if tts_queue else None,
                )
                # Reconnect WS after cancellation
                if tts_queue and tts_queue.cancel_event.is_set() and dg_ws is not None:
                    try:
                        if dg_ws_cleanup:
                            await dg_ws_cleanup()
                    except Exception:
                        pass
                    try:
                        dg_ws, dg_ws_cleanup = await open_tts_ws_phone()
                    except Exception:
                        dg_ws, dg_ws_cleanup = None, None
                return duration
            except Exception as e:
                # WS failed - reconnect once
                print(f"Phone TTS WS error: {e}, reconnecting...")
                try:
                    if dg_ws_cleanup:
                        await dg_ws_cleanup()
                except Exception:
                    pass
                try:
                    dg_ws, dg_ws_cleanup = await open_tts_ws_phone()
                    print("Phone TTS WS reconnected")
                    return await generate_phone_tts_ws(
                        text, stream_sid, websocket, dg_ws,
                        cancel_event=tts_queue.cancel_event if tts_queue else None,
                    )
                except Exception as retry_err:
                    print(f"Phone TTS WS reconnect failed, falling back to REST: {retry_err}")
                    dg_ws, dg_ws_cleanup = None, None

        # Fallback to REST
        try:
            return await generate_phone_tts_rest(
                text, stream_sid, websocket,
                cancel_event=tts_queue.cancel_event if tts_queue else None,
            )
        except Exception as e:
            print(f"Phone TTS REST error: {e}")
            return 0.0

    async def on_end_of_turn(transcript: str, metadata: TurnMetadata):
        """Called by Deepgram STT when user finishes speaking."""
        nonlocal greeting_sent, call_ended

        if not transcript.strip() or call_ended:
            return

        if not greeting_sent:
            print(f"Phone: ignoring STT during greeting: '{transcript[:40]}...'")
            return

        # Handle interruption during TTS
        was_interrupted = tts_queue.speech_interrupted
        if tts_queue.is_speaking or was_interrupted:
            tts_queue.speech_interrupted = False
            intent = classify_with_prosody(transcript, metadata)
            print(f"Phone: interruption intent: {intent.value} (duration={metadata.duration_ms:.0f}ms)")

            if intent == InterruptionIntent.ACKNOWLEDGMENT:
                return
            elif intent == InterruptionIntent.CANCEL:
                await tts_queue.clear_and_interrupt()
                return
            # NEW_INPUT - clear and process
            await tts_queue.clear_and_interrupt()

        async with processing_lock:
            await process_with_agent(transcript, metadata)

    async def process_with_agent(transcript: str, metadata: TurnMetadata = None):
        """Send transcript to inquiry agent, stream tokens to TTS sentence-by-sentence."""
        nonlocal call_ended

        t_stt_done = time_module.time()
        turn_metrics = {
            "turn": len(_phone_pipeline_metrics) + 1,
            "transcript": transcript[:80],
            "word_count": len(transcript.split()),
        }
        if metadata:
            turn_metrics["stt_turn_ms"] = round(metadata.duration_ms, 1)

        print(f"\nPhone Agent processing: '{transcript}'")

        config = {"configurable": {"thread_id": f"phone:{call_sid or 'unknown'}"}}

        try:
            messages_input = [HumanMessage(content=transcript)]
            state = {"messages": messages_input}

            t_llm_start = time_module.time()
            t_first_token = None
            t_first_sentence = None
            sentence_buffer = ""
            full_response = ""
            sentences_sent = 0

            async for event in inquiry_graph.astream_events(
                state, config=config, version="v2"
            ):
                event_type = event.get("event")
                node_name = event.get("metadata", {}).get("langgraph_node", "")

                # Stream LLM tokens from the agent node only
                if event_type == "on_chat_model_stream" and node_name == "agent":
                    chunk = event.get("data", {}).get("chunk")
                    if chunk:
                        content = getattr(chunk, "content", None)
                        if content:
                            if t_first_token is None:
                                t_first_token = time_module.time()
                            sentence_buffer += content
                            full_response += content

                            # Check for complete chunk and send to TTS immediately.
                            # _extract_sentence handles the min-chars check internally
                            # by skipping past too-short boundaries.
                            while True:
                                min_chars = _MIN_FIRST_SENTENCE_CHARS if sentences_sent == 0 else _MIN_CHUNK_CHARS
                                sentence, sentence_buffer = _extract_sentence(sentence_buffer, min_chars=min_chars)
                                if sentence is None:
                                    break
                                if t_first_sentence is None:
                                    t_first_sentence = time_module.time()
                                sentences_sent += 1
                                print(f"Phone TTS stream [{sentences_sent}]: '{sentence[:60]}'")
                                await tts_queue.enqueue(sentence)

                # Bridging phrases during tool execution
                elif event_type == "on_tool_start":
                    tool_name = event.get("name", "")
                    if tool_name == "check_availability":
                        await tts_queue.enqueue("Checking availability, one moment.")
                    elif tool_name == "book_appointment":
                        await tts_queue.enqueue("Booking your appointment now, just a moment.")

                # Detect tool results with [CALL_END:]
                elif event_type == "on_chain_end":
                    output = event.get("data", {}).get("output")
                    if isinstance(output, dict):
                        for msg in output.get("messages", []):
                            if hasattr(msg, "content") and isinstance(msg.content, str):
                                if "[CALL_END:" in msg.content:
                                    call_ended = True

            # Flush remaining buffer (e.g. "Sure!" with no sentence boundary)
            if sentence_buffer.strip():
                if t_first_sentence is None:
                    t_first_sentence = time_module.time()
                sentences_sent += 1
                print(f"Phone TTS stream [{sentences_sent}] (flush): '{sentence_buffer.strip()[:60]}'")
                await tts_queue.enqueue(sentence_buffer.strip())

            t_llm_done = time_module.time()
            turn_metrics["llm_total_ms"] = round((t_llm_done - t_llm_start) * 1000, 1)
            if t_first_token:
                turn_metrics["llm_ttft_ms"] = round((t_first_token - t_llm_start) * 1000, 1)
            if t_first_sentence:
                turn_metrics["first_sentence_ms"] = round((t_first_sentence - t_stt_done) * 1000, 1)
            turn_metrics["response_chars"] = len(full_response)
            turn_metrics["sentences_streamed"] = sentences_sent

            if full_response:
                print(f"Phone Agent response: '{full_response}'")

                if call_ended:
                    await tts_queue.wait_until_empty()
                    print("Phone: call ended by agent, hanging up")
                    await hang_up_call()
                    return

                turn_metrics["e2e_ms"] = round((time_module.time() - t_stt_done) * 1000, 1)
                _phone_pipeline_metrics.append(turn_metrics)
                print(f"\nLATENCY Turn {turn_metrics['turn']}: "
                      f"LLM={turn_metrics['llm_total_ms']:.0f}ms "
                      f"(TTFT={turn_metrics.get('llm_ttft_ms', 0):.0f}ms) | "
                      f"1st sentence={turn_metrics.get('first_sentence_ms', 0):.0f}ms | "
                      f"Sentences={sentences_sent} | "
                      f"E2E={turn_metrics.get('e2e_ms', 0):.0f}ms")

            elif call_ended:
                await tts_queue.enqueue("Thanks for calling VOXAM! Goodbye.")
                await tts_queue.wait_until_empty()
                print("Phone: call ended (fallback goodbye), hanging up")
                await hang_up_call()
                return
            else:
                print("Phone Agent: no response generated")

        except Exception as e:
            turn_metrics["error"] = str(e)[:100]
            _phone_pipeline_metrics.append(turn_metrics)
            print(f"Phone Agent error: {e}")
            import traceback
            traceback.print_exc()
            await tts_queue.enqueue("Sorry, I'm having a bit of trouble. Could you repeat that?")

    def on_partial(transcript: str):
        """Called by STT for partial transcripts - handles barge-in."""
        if not greeting_sent:
            return
        if tts_queue and tts_queue.is_speaking:
            print(f"Phone: barge-in detected: '{transcript[:40]}...'")
            tts_queue.interrupt_on_speech()

    try:
        while True:
            raw = await websocket.receive_text()
            data = json.loads(raw)
            event_type = data.get("event")

            if event_type == "connected":
                print("Phone: Twilio WebSocket connected")

            elif event_type == "start":
                start_data = data.get("start", {})
                stream_sid = start_data.get("streamSid")
                call_sid = start_data.get("callSid")
                custom_params = start_data.get("customParameters", {})
                caller_phone = custom_params.get("From", "unknown")

                print(f"Phone: stream started - SID={stream_sid}, call={call_sid}")

                # Initialize inquiry graph
                inquiry_graph = await get_inquiry_graph()

                # Open persistent TTS WebSocket (low latency)
                try:
                    dg_ws, dg_ws_cleanup = await open_tts_ws_phone()
                    print("Phone TTS WebSocket opened (mulaw 8kHz)")
                except Exception as e:
                    print(f"Phone TTS WS failed, will use REST: {e}")

                # Initialize TTS queue
                tts_queue = TTSQueue(speak_fn, min_gap=0.15)
                await tts_queue.start()

                # Initialize STT
                stt = PhoneSTT(
                    on_end_of_turn=on_end_of_turn,
                    on_partial=on_partial,
                )
                await stt.connect()

                # Hardcoded greeting + parallel LLM state init
                config = {"configurable": {"thread_id": f"phone:{call_sid or 'unknown'}"}}
                greeting_text = "Hi, thanks for calling VOXAM! I'm the VOXAM assistant. How can I help you today?"

                # Init LLM state in background (so checkpointer is ready when user speaks)
                async def init_llm_state():
                    greeting_state = InquiryState(
                        messages=[HumanMessage(content="[CALL_START]")],
                        thread_id=f"phone:{call_sid or 'unknown'}",
                        call_sid=call_sid,
                        caller_phone=caller_phone,
                    )
                    async for _ in inquiry_graph.astream(greeting_state, config=config):
                        pass

                init_task = asyncio.create_task(init_llm_state())

                # TTS plays greeting immediately (no LLM wait)
                print(f"Phone greeting (hardcoded): '{greeting_text}'")
                await tts_queue.enqueue(greeting_text)
                await tts_queue.wait_until_empty()

                # Ensure LLM state is ready before processing user input
                await init_task

                greeting_sent = True
                print("Phone: greeting complete, listening...")

            elif event_type == "media":
                if stt and not call_ended:
                    payload = data.get("media", {}).get("payload", "")
                    if payload:
                        audio_bytes = base64.b64decode(payload)
                        await stt.feed_audio(audio_bytes)

            elif event_type == "stop":
                print("Phone: Twilio stream stopped")
                break

    except Exception as e:
        if "disconnect" not in str(e).lower():
            print(f"Phone WebSocket error: {e}")
            import traceback
            traceback.print_exc()

    finally:
        print("Phone: cleaning up...")
        if tts_queue:
            await tts_queue.stop()
        if stt:
            await stt.close()
        if dg_ws_cleanup:
            try:
                await dg_ws_cleanup()
            except Exception:
                pass
        print("Phone: session ended")


# ============================================================
# UTILITIES
# ============================================================

def _split_sentences(text: str) -> list[str]:
    """Split text into sentences for greeting TTS."""
    import re
    raw = re.split(r'(?<=[.!?])\s+', text.strip())

    sentences = []
    buffer = ""
    for s in raw:
        s = s.strip()
        if not s:
            continue
        if buffer:
            buffer += " " + s
        else:
            buffer = s
        if len(buffer) >= 20:
            sentences.append(buffer)
            buffer = ""

    if buffer:
        if sentences:
            sentences[-1] += " " + buffer
        else:
            sentences.append(buffer)

    return sentences if sentences else [text]
