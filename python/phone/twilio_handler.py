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
from lib.tts_queue import TTSQueue, classify_interruption, InterruptionIntent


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

    async def on_end_of_turn(transcript: str):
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
            intent = classify_interruption(transcript)
            print(f"Phone: interruption intent: {intent.value}")

            if intent == InterruptionIntent.ACKNOWLEDGMENT:
                return
            elif intent == InterruptionIntent.CANCEL:
                await tts_queue.clear_and_interrupt()
                return
            # NEW_INPUT - clear and process
            await tts_queue.clear_and_interrupt()

        async with processing_lock:
            await process_with_agent(transcript)

    async def process_with_agent(transcript: str):
        """Send transcript to inquiry agent and queue TTS response."""
        nonlocal call_ended

        print(f"\nPhone Agent processing: '{transcript}'")

        config = {"configurable": {"thread_id": f"phone:{call_sid or 'unknown'}"}}

        try:
            messages_input = [HumanMessage(content=transcript)]
            state = {"messages": messages_input}

            final_response = None
            async for event in inquiry_graph.astream(state, config=config):
                for node_name, state_update in event.items():
                    if "messages" in state_update:
                        for msg in state_update["messages"]:
                            if isinstance(msg, AIMessage) and msg.content:
                                final_response = msg.content
                            # Check for end_call tool result
                            if hasattr(msg, "content") and isinstance(msg.content, str) and "[CALL_END:" in msg.content:
                                call_ended = True

            if final_response:
                print(f"Phone Agent response: '{final_response}'")
                await tts_queue.enqueue(final_response)

                if call_ended:
                    await tts_queue.wait_until_empty()
                    print("Phone: call ended by agent")
            elif call_ended:
                # end_call tool fired but no spoken goodbye - send fallback
                await tts_queue.enqueue("Thanks for calling VOXAM! Goodbye.")
                await tts_queue.wait_until_empty()
                print("Phone: call ended (fallback goodbye)")
            else:
                print("Phone Agent: no response generated")

        except Exception as e:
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
                tts_queue = TTSQueue(speak_fn, min_gap=0.3)
                await tts_queue.start()

                # Initialize STT
                stt = PhoneSTT(
                    on_end_of_turn=on_end_of_turn,
                    on_partial=on_partial,
                )
                await stt.connect()

                # Send greeting
                config = {"configurable": {"thread_id": f"phone:{call_sid or 'unknown'}"}}
                greeting_state = InquiryState(
                    messages=[HumanMessage(content="[CALL_START] A caller just dialed in. Greet them warmly and briefly - ask how you can help.")],
                    thread_id=f"phone:{call_sid or 'unknown'}",
                    call_sid=call_sid,
                    caller_phone=caller_phone,
                )

                greeting_response = None
                async for event in inquiry_graph.astream(greeting_state, config=config):
                    for node_name, state_update in event.items():
                        if "messages" in state_update:
                            for msg in state_update["messages"]:
                                if isinstance(msg, AIMessage) and msg.content:
                                    greeting_response = msg.content

                if greeting_response:
                    print(f"Phone greeting: '{greeting_response}'")
                    sentences = _split_sentences(greeting_response)
                    for sentence in sentences:
                        await tts_queue.enqueue(sentence)
                    await tts_queue.wait_until_empty()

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
