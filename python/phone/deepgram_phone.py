"""
Phone-optimized Deepgram STT + TTS for Twilio Media Streams.

Audio format: mulaw (G.711 u-law), 8kHz, mono - Twilio's native format.
Deepgram accepts mulaw input for STT and outputs mulaw for TTS natively.
No codec conversion needed anywhere in the pipeline.
"""

import asyncio
import base64
import time
import os
from typing import Callable, Optional, Awaitable

from deepgram import AsyncDeepgramClient
from deepgram.core.events import EventType
from deepgram.extensions.types.sockets import SpeakV1TextMessage, SpeakV1ControlMessage
from deepgram.extensions.types.sockets.speak_v1_control_event import SpeakV1ControlEvent
from deepgram.speak.v1.socket_client import AsyncV1SocketClient
from dotenv import load_dotenv
import websockets

load_dotenv(dotenv_path=".env", override=False)
load_dotenv(dotenv_path=".env.local", override=True)

DEEPGRAM_API_KEY = os.getenv("DEEPGRAM_API_KEY")
if not DEEPGRAM_API_KEY:
    raise ValueError("Missing DEEPGRAM_API_KEY")


# ============================================================
# STT - Speech-to-Text (Deepgram Flux, mulaw 8kHz input)
# ============================================================

class PhoneSTT:
    """Deepgram Flux STT handler for phone audio (mulaw 8kHz).

    Usage:
        stt = PhoneSTT(on_end_of_turn, on_partial)
        await stt.connect()
        await stt.feed_audio(mulaw_bytes)
        await stt.close()
    """

    def __init__(
        self,
        on_end_of_turn: Callable,  # (str, TurnMetadata) -> Awaitable[None]
        on_partial: Optional[Callable[[str], None]] = None,
        on_start_of_turn: Optional[Callable[[], None]] = None,
    ):
        self.on_end_of_turn = on_end_of_turn
        self.on_partial = on_partial
        self.on_start_of_turn = on_start_of_turn
        self._connection = None
        self._listen_task = None
        self._transcript_buffer: list[str] = []
        self._client = AsyncDeepgramClient(api_key=DEEPGRAM_API_KEY)
        self._cm = None
        # Prosody tracking (same pattern as realtime_base.py)
        self._turn_start_time: float | None = None
        self._had_eager_eot: bool = False
        self._had_turn_resumed: bool = False

    async def connect(self):
        """Open Deepgram Flux v2 connection for phone audio (mulaw 8kHz)."""
        self._cm = self._client.listen.v2.connect(
            model="flux-general-en",
            encoding="mulaw",
            sample_rate="8000",
            eot_threshold="0.85",
            eot_timeout_ms="5000",
            keyterm="VOXAM",
        )
        self._connection = await self._cm.__aenter__()

        self._connection.on(EventType.OPEN, lambda _: print("Phone STT: connection opened"))
        self._connection.on(EventType.MESSAGE, self._on_message)
        self._connection.on(EventType.ERROR, lambda e: print(f"Phone STT error: {e}"))
        self._connection.on(EventType.CLOSE, lambda _: print("Phone STT: connection closed"))

        self._listen_task = asyncio.create_task(self._connection.start_listening())
        print("Phone STT: Deepgram Flux connected (mulaw 8kHz)")

    def _on_message(self, message) -> None:
        from lib.tts_queue import TurnMetadata

        msg_type = getattr(message, "type", "Unknown")

        if msg_type == "TurnInfo":
            event = getattr(message, "event", "Unknown")

            if event == "Update":
                if hasattr(message, "transcript") and message.transcript:
                    transcript = message.transcript.strip()
                    if transcript and len(transcript) > 10 and self.on_partial:
                        self.on_partial(transcript)

            elif event == "StartOfTurn":
                print("Phone STT: StartOfTurn")
                self._turn_start_time = time.time()
                self._had_eager_eot = False
                self._had_turn_resumed = False
                if self.on_start_of_turn:
                    self.on_start_of_turn()

            elif event == "EagerEndOfTurn":
                self._had_eager_eot = True
                if hasattr(message, "transcript") and message.transcript:
                    self._transcript_buffer.append(message.transcript.strip())

            elif event == "TurnResumed":
                self._had_turn_resumed = True
                print("Phone STT: TurnResumed")

            elif event == "EndOfTurn":
                if hasattr(message, "transcript") and message.transcript:
                    final_transcript = message.transcript.strip()
                    if final_transcript:
                        self._transcript_buffer.append(final_transcript)

                if self._transcript_buffer:
                    full_transcript = " ".join(self._transcript_buffer)
                    self._transcript_buffer = []

                    duration_ms = (time.time() - self._turn_start_time) * 1000 if self._turn_start_time else 0.0
                    metadata = TurnMetadata(
                        duration_ms=duration_ms,
                        had_eager_eot=self._had_eager_eot,
                        had_turn_resumed=self._had_turn_resumed,
                        word_count=len(full_transcript.split()),
                    )
                    self._turn_start_time = None
                    self._had_eager_eot = False
                    self._had_turn_resumed = False

                    print(f"Phone STT: EndOfTurn - '{full_transcript}' (duration={duration_ms:.0f}ms)")
                    asyncio.create_task(self.on_end_of_turn(full_transcript, metadata))

    async def feed_audio(self, mulaw_bytes: bytes):
        """Feed raw mulaw audio bytes from Twilio directly to Deepgram."""
        if self._connection and len(mulaw_bytes) > 0:
            await self._connection._send(mulaw_bytes)

    async def close(self):
        """Close the STT connection."""
        from lib.tts_queue import TurnMetadata

        if self._listen_task and not self._listen_task.done():
            self._listen_task.cancel()
        if self._transcript_buffer:
            remaining = " ".join(self._transcript_buffer)
            if remaining:
                metadata = TurnMetadata(duration_ms=0, word_count=len(remaining.split()))
                await self.on_end_of_turn(remaining, metadata)
            self._transcript_buffer = []
        if self._cm:
            try:
                await self._cm.__aexit__(None, None, None)
            except Exception:
                pass
        print("Phone STT: closed")


# ============================================================
# TTS - Persistent WebSocket (Deepgram Aura 2, native mulaw 8kHz)
# ============================================================

async def open_tts_ws_phone() -> tuple[AsyncV1SocketClient, Callable[[], Awaitable[None]]]:
    """Open persistent Deepgram TTS WebSocket for phone (mulaw 8kHz).

    Returns (ws, cleanup_fn). Same pattern as realtime_base.open_tts_ws().
    """
    client = AsyncDeepgramClient(api_key=DEEPGRAM_API_KEY)
    cm = client.speak.v1.connect(
        model="aura-2-orion-en",
        encoding="mulaw",
        sample_rate="8000",
    )
    ws = await cm.__aenter__()

    async def cleanup():
        await cm.__aexit__(None, None, None)

    return ws, cleanup


async def generate_phone_tts_ws(
    text: str,
    stream_sid: str,
    websocket,
    dg_ws: AsyncV1SocketClient,
    cancel_event: Optional[asyncio.Event] = None,
) -> float:
    """Generate TTS via persistent WebSocket and stream mulaw to Twilio.

    Sends Speak + Flush, receives mulaw chunks, forwards to Twilio.
    ~20-50ms TTFB vs 2-5s for REST.

    Returns estimated duration in seconds.
    """
    from lib.voice_optimizer import optimize_for_tts
    from agents.guardrails import strip_internal_notes, truncate_for_voice

    text = strip_internal_notes(text)
    text = truncate_for_voice(text)
    text = optimize_for_tts(text)

    if not text.strip():
        return 0.0

    # Drain stale events from previous cycle
    drained = 0
    while True:
        try:
            await asyncio.wait_for(dg_ws.recv(), timeout=0.05)
            drained += 1
        except (asyncio.TimeoutError, Exception):
            break
    if drained > 0:
        print(f"Phone TTS WS: drained {drained} stale event(s)")

    t_start = time.time()

    # Send text + flush
    try:
        await dg_ws.send_text(SpeakV1TextMessage(type="Speak", text=text))
        await dg_ws.send_control(SpeakV1ControlMessage(type="Flush"))
    except (websockets.exceptions.ConnectionClosedOK, websockets.exceptions.ConnectionClosedError) as e:
        raise ConnectionError(f"Phone TTS WS closed during send: {e}") from e

    total_bytes = 0
    chunk_count = 0
    send_count = 0
    audio_buffer = bytearray()
    BUFFER_SIZE = 1600  # 200ms of audio at 8kHz mulaw (1 byte per sample)

    async def flush_buffer():
        """Send accumulated audio buffer to Twilio."""
        nonlocal send_count
        if len(audio_buffer) > 0:
            payload = base64.b64encode(bytes(audio_buffer)).decode("ascii")
            await websocket.send_json({
                "event": "media",
                "streamSid": stream_sid,
                "media": {"payload": payload},
            })
            audio_buffer.clear()
            send_count += 1

    while True:
        # Check cancellation
        if cancel_event and cancel_event.is_set():
            audio_buffer.clear()
            await dg_ws.send_control(SpeakV1ControlMessage(type="Clear"))
            try:
                while True:
                    msg = await asyncio.wait_for(dg_ws.recv(), timeout=2.0)
                    if isinstance(msg, SpeakV1ControlEvent) and msg.type == "Cleared":
                        break
            except (asyncio.TimeoutError, Exception):
                pass
            print(f"Phone TTS cancelled: {chunk_count} chunks before cancel")
            return total_bytes / 8000.0

        try:
            msg = await asyncio.wait_for(dg_ws.recv(), timeout=10.0)
        except asyncio.TimeoutError:
            print(f"Phone TTS WS recv timeout after {chunk_count} chunks")
            break
        except (websockets.exceptions.ConnectionClosedOK, websockets.exceptions.ConnectionClosedError) as e:
            raise ConnectionError(f"Phone TTS WS closed during recv: {e}") from e

        if isinstance(msg, bytes):
            if chunk_count == 0:
                ttfb = (time.time() - t_start) * 1000
                print(f"Phone TTS TTFB (WS): {ttfb:.0f}ms")

            # Buffer chunks and send in larger batches to Twilio
            audio_buffer.extend(msg)
            total_bytes += len(msg)
            chunk_count += 1

            if len(audio_buffer) >= BUFFER_SIZE:
                await flush_buffer()

        elif isinstance(msg, SpeakV1ControlEvent):
            if msg.type in ("Flushed", "Cleared"):
                # Flush remaining audio
                await flush_buffer()
                break

    if chunk_count > 0:
        print(f"Phone TTS: {chunk_count} DG chunks -> {send_count} Twilio packets, {total_bytes} bytes")

    # mulaw: 8000 samples/sec, 1 byte per sample
    return total_bytes / 8000.0


# ============================================================
# TTS - REST fallback (if WebSocket fails)
# ============================================================

async def generate_phone_tts_rest(
    text: str,
    stream_sid: str,
    websocket,
    cancel_event: Optional[asyncio.Event] = None,
) -> float:
    """Fallback REST TTS - slower but reliable. Native mulaw output."""
    from lib.voice_optimizer import optimize_for_tts
    from agents.guardrails import strip_internal_notes, truncate_for_voice

    text = strip_internal_notes(text)
    text = truncate_for_voice(text)
    text = optimize_for_tts(text)

    if not text.strip():
        return 0.0

    t_start = time.time()
    total_bytes = 0

    try:
        client = AsyncDeepgramClient(api_key=DEEPGRAM_API_KEY)
        response = client.speak.v1.audio.generate(
            text=text,
            model="aura-2-orion-en",
            encoding="mulaw",
            sample_rate=8000,
        )

        chunk_count = 0
        async for chunk in response:
            if cancel_event and cancel_event.is_set():
                break
            if chunk:
                if chunk_count == 0:
                    ttfb = (time.time() - t_start) * 1000
                    print(f"Phone TTS TTFB (REST): {ttfb:.0f}ms")

                total_bytes += len(chunk)
                payload = base64.b64encode(chunk).decode("ascii")
                await websocket.send_json({
                    "event": "media",
                    "streamSid": stream_sid,
                    "media": {"payload": payload},
                })
                chunk_count += 1

        if chunk_count > 0:
            print(f"Phone TTS REST: {chunk_count} chunks, {total_bytes} bytes")

    except Exception as e:
        print(f"Phone TTS REST error: {e}")
        import traceback
        traceback.print_exc()
        return 0.0

    return total_bytes / 8000.0
