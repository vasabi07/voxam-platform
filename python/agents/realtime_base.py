"""
Shared utilities for voice realtime agents.
Contains TTS/STT setup, LiveKit connection, and audio processing.

TTS provider: Deepgram Aura 2 (English).
[SARVAM DISABLED 2026-11-30] The Sarvam (Tamil/Hindi/Telugu) STT and TTS code is commented out below.
"""
import asyncio
import os
import time
import re
import json
# import base64   # [SARVAM DISABLED 2026-11-30] only the Sarvam code used it
from typing import Optional, Callable, Awaitable, Any
from livekit import rtc
from dotenv import load_dotenv
from deepgram import AsyncDeepgramClient
from deepgram.core.events import EventType
from deepgram.speak.v1.types import (
    SpeakV1Text,
    SpeakV1Flush,
    SpeakV1Clear,
    SpeakV1Flushed,
    SpeakV1Cleared,
)
from deepgram.speak.v1.socket_client import AsyncV1SocketClient
from deepgram.listen.v2.types import ListenV2Configure
import websockets
# import httpx   # [SARVAM DISABLED 2026-11-30] only the Sarvam code used it

# Load environment variables
load_dotenv(dotenv_path=".env", override=False)
load_dotenv(dotenv_path=".env.local", override=True)

# LiveKit configuration
LIVEKIT_URL = os.getenv("LIVEKIT_URL")
DEEPGRAM_API_KEY = os.getenv("DEEPGRAM_API_KEY")
# SARVAM_API_KEY = os.getenv("SARVAM_API_KEY")   # [SARVAM DISABLED 2026-11-30]

if not LIVEKIT_URL:
    raise ValueError("Missing LIVEKIT_URL environment variable. Please check your .env.local file.")

if not DEEPGRAM_API_KEY:
    raise ValueError("Missing DEEPGRAM_API_KEY. Please check your .env.local file.")

# Initialize TTS clients
dg_tts_client = AsyncDeepgramClient(api_key=DEEPGRAM_API_KEY)

# Flux end-of-turn confidence. Higher waits longer before deciding the student is done: in the
# 2026-11-27 tests 0.85 took 2.6 s median from the last word, 0.7 took 1.5 s (docs/decisions/0025).
# Lower risks cutting off a student who pauses mid-thought.
FLUX_EOT_THRESHOLD = os.getenv("FLUX_EOT_THRESHOLD", "0.85")
# Flux sends a TurnInfo Update about every 0.25 s even in silence (max gap 0.65 s measured 2026-12-03),
# so this long without a message while audio is being sent means the socket is dead.
FLUX_STALL_SECONDS = float(os.getenv("FLUX_STALL_SECONDS", "5"))
FLUX_MAX_RECONNECTS = int(os.getenv("FLUX_MAX_RECONNECTS", "5"))

# Strong references to fire-and-forget turn tasks. asyncio only keeps weak
# references, so an unreferenced task can be garbage-collected mid-turn.
_turn_tasks: set[asyncio.Task] = set()


def _spawn(coro) -> asyncio.Task:
    task = asyncio.create_task(coro)
    _turn_tasks.add(task)
    task.add_done_callback(_turn_tasks.discard)
    return task


async def open_tts_ws() -> tuple[AsyncV1SocketClient, "Callable[[], Awaitable[None]]"]:
    """Open persistent Deepgram TTS WebSocket. Returns (ws, cleanup_fn)."""
    client = AsyncDeepgramClient(api_key=DEEPGRAM_API_KEY)
    cm = client.speak.v1.connect(
        model="aura-2-orion-en", encoding="linear16", sample_rate="48000",
    )
    ws = await cm.__aenter__()

    async def cleanup():
        await cm.__aexit__(None, None, None)

    return ws, cleanup


# [SARVAM DISABLED 2026-11-30] Sarvam configuration for Tamil/Indic languages
# SARVAM_BASE_URL = "https://api.sarvam.ai"
# SARVAM_DEFAULT_SPEAKERS = {
#     "ta-IN": "priya",   # Tamil female
#     "hi-IN": "kavya",   # Hindi female
#     "te-IN": "shreya",  # Telugu female
#     "en-IN": "amelia",  # Indian English female
# }


# ============================================================
# TTS UTILITIES
# ============================================================

async def generate_and_stream_tts(
    text: str,
    audio_source: rtc.AudioSource,
    region: str = "global",
    language: str = "en",
    cancel_event: Optional[asyncio.Event] = None,
    dg_ws: Optional[AsyncV1SocketClient] = None,
) -> float:
    """
    Generate TTS audio and stream to LiveKit.
    Always uses Deepgram Aura. [SARVAM DISABLED 2026-11-30] The language argument is ignored.

    For Deepgram (English): streams audio chunks to LiveKit as they arrive from the API
    (true chunk streaming — no waiting for full response).

    Args:
        text: Text to convert to speech
        audio_source: LiveKit audio source to stream to
        region: Geo region (not used for TTS routing, kept for backward compat)
        language: Language code — drives TTS selection ("en", "ta", "hi", etc.)
        cancel_event: Optional event to cancel TTS mid-stream

    Returns:
        Duration in seconds of audio streamed (0.0 on failure/cancellation)
    """
    from lib.voice_optimizer import optimize_for_tts

    try:
        if cancel_event and cancel_event.is_set():
            return 0.0

        start_time = time.time()

        # Preprocess text for natural speech
        text = optimize_for_tts(text)
        lang_label = (language or "en").upper()
        print(f"🎵 Generating TTS [{lang_label}] for: '{text[:80]}...'")

        # [SARVAM DISABLED 2026-11-30] Language routing is off: every language is spoken with Deepgram Aura.
        # The original routing is kept below, commented out.
        #
#         # Route to appropriate TTS provider based on language
#         # English variants (en, en-IN, en-US) → Deepgram streaming
#         # Indic languages (ta, hi, te, etc.) → Sarvam batch
#         if language in ["ta", "ta-IN"]:
#             audio_data = await generate_tts_sarvam(text, language="ta-IN")
#         elif language in ["hi", "hi-IN"]:
#             audio_data = await generate_tts_sarvam(text, language="hi-IN")
#         elif language is not None and language != "" and not language.startswith("en"):
#             # Other Indic languages → Sarvam with language code
#             lang_code = language if "-IN" in language else f"{language}-IN"
#             audio_data = await generate_tts_sarvam(text, language=lang_code)
#         else:
#             audio_data = None  # Skip to Deepgram streaming below
#
#         # Sarvam succeeded → send batch frame
#         if audio_data:
#             if cancel_event and cancel_event.is_set():
#                 return 0.0
#
#             frame = rtc.AudioFrame(
#                 data=audio_data,
#                 sample_rate=48000,
#                 num_channels=1,
#                 samples_per_channel=len(audio_data) // 2
#             )
#             await audio_source.capture_frame(frame)
#
#             duration_seconds = len(audio_data) / (48000 * 2)
#             generation_time = time.time() - start_time
#             print(f"✅ TTS sent [Sarvam]: {duration_seconds:.2f}s (in {generation_time:.2f}s)")
#             return duration_seconds
#
#         # Sarvam returned None (English, or Sarvam fallback) → Deepgram streaming
#         if audio_data is None and language is not None and language != "" and not language.startswith("en"):
#             print(f"⚠️ Sarvam returned no audio, falling back to Deepgram streaming")
#         print(f"🎵 TTS [{(language or 'en').upper()}] via Deepgram (streaming): '{text[:80]}...'")

        print(f"🎵 TTS [EN] via Deepgram (streaming): '{text[:80]}...'")

        total_bytes = await generate_tts_deepgram(text, audio_source, cancel_event, dg_ws=dg_ws)
        if total_bytes == 0:
            return 0.0
        duration_seconds = total_bytes / (48000 * 2)
        generation_time = time.time() - start_time
        print(f"✅ TTS streamed [Deepgram]: {duration_seconds:.2f}s (in {generation_time:.2f}s)")
        return duration_seconds

    except ConnectionError:
        # Re-raise so callers with reconnect logic (e.g. speak_with_duration) can handle it
        raise
    except Exception as e:
        print(f"❌ TTS generation error: {e}")
        import traceback
        traceback.print_exc()
        return 0.0


async def generate_tts_deepgram(
    text: str,
    audio_source: rtc.AudioSource,
    cancel_event: Optional[asyncio.Event] = None,
    dg_ws: Optional[AsyncV1SocketClient] = None,
) -> int:
    """Route to WebSocket or REST TTS based on whether a WS connection is provided."""
    if dg_ws is not None:
        return await _generate_tts_deepgram_ws(text, audio_source, cancel_event, dg_ws)
    return await _generate_tts_deepgram_rest(text, audio_source, cancel_event)


async def _generate_tts_deepgram_rest(
    text: str,
    audio_source: rtc.AudioSource,
    cancel_event: Optional[asyncio.Event] = None,
) -> int:
    """Generate TTS using Deepgram Aura 2 REST and stream chunks directly to LiveKit.

    Each chunk is sent to audio_source.capture_frame() as it arrives from the API,
    so playback starts before the full response is ready.

    Returns:
        Total bytes streamed (0 on failure/cancellation)
    """
    t_api_start = time.time()
    response = dg_tts_client.speak.v1.audio.generate(
        text=text,
        model="aura-2-orion-en",
        encoding="linear16",
        sample_rate=48000,
    )

    total_bytes = 0
    chunk_count = 0
    async for chunk in response:
        if cancel_event and cancel_event.is_set():
            break
        if chunk:
            if chunk_count == 0:
                ttfb = (time.time() - t_api_start) * 1000
                print(f"🔊 TTS TTFB (REST): {ttfb:.0f}ms")
            frame = rtc.AudioFrame(
                data=chunk,
                sample_rate=48000,
                num_channels=1,
                samples_per_channel=len(chunk) // 2
            )
            await audio_source.capture_frame(frame)
            total_bytes += len(chunk)
            chunk_count += 1
    if chunk_count > 0:
        print(f"🔊 TTS chunks: {chunk_count} streamed")
    return total_bytes


async def _generate_tts_deepgram_ws(
    text: str,
    audio_source: rtc.AudioSource,
    cancel_event: Optional[asyncio.Event] = None,
    dg_ws: Optional[AsyncV1SocketClient] = None,
) -> int:
    """Generate TTS via persistent Deepgram WebSocket and stream to LiveKit.

    Sends text + Flush, then receives audio chunks until Flushed control event.
    On cancel_event: sends Clear and drains until Cleared ack.

    Returns:
        Total bytes streamed (0 on failure/cancellation)
    """
    # Drain stale events from previous Speak/Flush cycle
    drained = 0
    while True:
        try:
            stale = await asyncio.wait_for(dg_ws.recv(), timeout=0.05)
            drained += 1
        except (asyncio.TimeoutError, Exception):
            break
    if drained > 0:
        print(f"🔊 TTS WS: drained {drained} stale event(s)")

    t_api_start = time.time()

    # Send text and flush to trigger generation
    try:
        await dg_ws.send_text(SpeakV1Text(text=text))
        await dg_ws.send_flush(SpeakV1Flush(type="Flush"))
    except (websockets.exceptions.ConnectionClosedOK, websockets.exceptions.ConnectionClosedError) as e:
        raise ConnectionError(f"Deepgram TTS WS closed during send: {e}") from e

    total_bytes = 0
    chunk_count = 0

    while True:
        # Check cancellation before each recv
        if cancel_event and cancel_event.is_set():
            # Send Clear and drain until Cleared ack
            await dg_ws.send_clear(SpeakV1Clear(type="Clear"))
            try:
                while True:
                    msg = await asyncio.wait_for(dg_ws.recv(), timeout=2.0)
                    if isinstance(msg, SpeakV1Cleared):
                        break
            except (asyncio.TimeoutError, Exception):
                pass
            print(f"🔊 TTS cancelled (WS): {chunk_count} chunks, {total_bytes} bytes before cancel")
            return total_bytes

        try:
            msg = await asyncio.wait_for(dg_ws.recv(), timeout=10.0)
        except asyncio.TimeoutError:
            print(f"⚠️ TTS WS recv timeout after {chunk_count} chunks")
            break
        except (websockets.exceptions.ConnectionClosedOK, websockets.exceptions.ConnectionClosedError) as e:
            raise ConnectionError(f"Deepgram TTS WS closed during recv: {e}") from e

        if isinstance(msg, bytes):
            if chunk_count == 0:
                ttfb = (time.time() - t_api_start) * 1000
                print(f"🔊 TTS TTFB (WS): {ttfb:.0f}ms")
            frame = rtc.AudioFrame(
                data=msg,
                sample_rate=48000,
                num_channels=1,
                samples_per_channel=len(msg) // 2,
            )
            await audio_source.capture_frame(frame)
            total_bytes += len(msg)
            chunk_count += 1
        elif isinstance(msg, (SpeakV1Flushed, SpeakV1Cleared)):
            break
        # Skip Metadata and Warning events silently

    if chunk_count > 0:
        print(f"🔊 TTS chunks (WS): {chunk_count} streamed")
    return total_bytes


# [SARVAM DISABLED 2026-11-30] The Indian-language (Sarvam) voice pipeline is switched off; everything below is
# commented out and kept for reference. Voice is English only (Deepgram Flux + Aura).
# async def generate_tts_sarvam_streaming(
#     text: str,
#     language: str = "ta-IN",
#     speaker: Optional[str] = None
# ) -> Optional[bytes]:
#     """Generate TTS using Sarvam Bulbul v3 STREAMING WebSocket.

#     Uses WebSocket streaming for low TTFB (~250ms vs ~5000ms REST).
#     Collects all chunks and returns complete audio.

#     Args:
#         text: Text to convert (supports code-mixed Tanglish/Hinglish)
#         language: Language code (ta-IN, hi-IN, etc.)
#         speaker: Voice name (defaults per language)

#     Returns:
#         24kHz LINEAR16 audio bytes (needs resampling to 48kHz for LiveKit)
#     """
#     if not SARVAM_API_KEY:
#         print("⚠️ SARVAM_API_KEY not set, falling back to Deepgram")
#         return None

#     if not speaker:
#         speaker = SARVAM_DEFAULT_SPEAKERS.get(language, "priya")

#     ws_url = "wss://api.sarvam.ai/text-to-speech/ws?model=bulbul:v3-beta&send_completion_event=true"

#     try:
#         async with websockets.connect(
#             ws_url,
#             additional_headers={"Api-Subscription-Key": SARVAM_API_KEY}
#         ) as ws:
#             # Send config (max sample rate is 24000 for streaming)
#             config_msg = {
#                 "type": "config",
#                 "data": {
#                     "target_language_code": language,
#                     "speaker": speaker,
#                     "model": "bulbul:v3-beta",
#                     "pace": 1.0,
#                     "speech_sample_rate": "24000",
#                     "output_audio_codec": "linear16"
#                 }
#             }
#             await ws.send(json.dumps(config_msg))

#             # Send text
#             await ws.send(json.dumps({"type": "text", "data": {"text": text}}))
#             await ws.send(json.dumps({"type": "flush"}))

#             # Collect audio chunks
#             audio_chunks = []
#             async for msg in ws:
#                 data = json.loads(msg)

#                 if data.get("type") == "audio":
#                     audio_b64 = data.get("data", {}).get("audio", "")
#                     if audio_b64:
#                         audio_chunks.append(base64.b64decode(audio_b64))

#                 elif data.get("type") == "event":
#                     if data.get("data", {}).get("event_type") == "final":
#                         break

#                 elif data.get("type") == "error":
#                     print(f"⚠️ Sarvam streaming error: {data.get('data', {}).get('message')}")
#                     break

#             if audio_chunks:
#                 # Combine all chunks - this is 24kHz LINEAR16
#                 audio_24k = b"".join(audio_chunks)
#                 # Resample to 48kHz for LiveKit
#                 return resample_audio(audio_24k, 24000, 48000)

#             print("⚠️ Sarvam streaming returned no audio")
#             return None

#     except Exception as e:
#         print(f"⚠️ Sarvam streaming error: {e}, falling back to Deepgram")
#         return None


# def resample_audio(audio_bytes: bytes, from_rate: int, to_rate: int) -> bytes:
#     """Resample LINEAR16 audio from one sample rate to another.

#     Simple linear interpolation - good enough for 24kHz->48kHz (2x).
#     """
#     import array

#     if from_rate == to_rate:
#         return audio_bytes

#     # Convert bytes to 16-bit samples
#     samples = array.array('h')
#     samples.frombytes(audio_bytes)

#     # Calculate ratio
#     ratio = to_rate / from_rate

#     if ratio == 2.0:
#         # Fast path for 2x upsampling - duplicate each sample
#         resampled = array.array('h')
#         for sample in samples:
#             resampled.append(sample)
#             resampled.append(sample)
#         return resampled.tobytes()

#     # General case - linear interpolation
#     new_length = int(len(samples) * ratio)
#     resampled = array.array('h', [0] * new_length)

#     for i in range(new_length):
#         src_idx = i / ratio
#         idx_floor = int(src_idx)
#         idx_ceil = min(idx_floor + 1, len(samples) - 1)
#         frac = src_idx - idx_floor

#         sample = int(samples[idx_floor] * (1 - frac) + samples[idx_ceil] * frac)
#         resampled[i] = max(-32768, min(32767, sample))

#     return resampled.tobytes()


# async def generate_tts_sarvam(
#     text: str,
#     language: str = "ta-IN",
#     speaker: Optional[str] = None
# ) -> Optional[bytes]:
#     """Generate TTS using Sarvam Bulbul v3.

#     Uses streaming WebSocket for low latency (~250ms TTFB).
#     Falls back to Deepgram on error.
#     """
#     return await generate_tts_sarvam_streaming(text, language, speaker)


# async def convert_to_tanglish(english_text: str) -> str:
#     """Convert English text to Tanglish using Sarvam-M (FREE).

#     Used to convert LLM's English response to natural Tamil for TTS.
#     Falls back to original English if conversion fails.
#     """
#     if not SARVAM_API_KEY:
#         print("⚠️ SARVAM_API_KEY not set, returning English")
#         return english_text

#     system_prompt = """You are a Tamil language converter. Convert the English text to Tanglish.

# IMPORTANT: Output ONLY in Tamil script (தமிழ்) mixed with English technical terms. NOT Hindi. NOT Hinglish.

# Rules:
# - Use Tamil script (தமிழ் எழுத்துக்கள்) for all common words
# - Keep technical/legal terms in English (contract, consideration, section)
# - Sound like a Tamil teacher explaining to students
# - Be concise

# Examples:
# English: "A contract without consideration is void under Section 25."
# Tanglish: "Section 25 படி consideration இல்லாத contract void ஆகும்."

# English: "Good answer! Can you explain more?"
# Tanglish: "நல்ல answer! இன்னும் கொஞ்சம் explain பண்ணுங்க?"

# English: "Let's move to the next question."
# Tanglish: "அடுத்த question-க்கு போகலாம்."

# Output ONLY the Tanglish translation, nothing else."""

#     try:
#         async with httpx.AsyncClient(timeout=30) as client:
#             response = await client.post(
#                 f"{SARVAM_BASE_URL}/v1/chat/completions",
#                 headers={
#                     "api-subscription-key": SARVAM_API_KEY,
#                     "Content-Type": "application/json"
#                 },
#                 json={
#                     "model": "sarvam-m",
#                     "messages": [
#                         {"role": "system", "content": system_prompt},
#                         {"role": "user", "content": english_text}
#                     ],
#                     "temperature": 0.2,
#                     "max_tokens": 300
#                 }
#             )

#             if response.status_code == 200:
#                 data = response.json()
#                 content = data.get("choices", [{}])[0].get("message", {}).get("content")
#                 if content:
#                     return content.strip()
#             print(f"⚠️ Sarvam-M conversion failed, returning English")
#             return english_text

#     except Exception as e:
#         print(f"⚠️ Sarvam-M error: {e}, returning English")
#         return english_text


def split_into_sentences(text: str) -> list[str]:
    """Split text into sentences. Used by learn agents."""
    sentence_pattern = re.compile(r'([^.!?]+[.!?]+)')
    sentences = sentence_pattern.findall(text)
    remaining = sentence_pattern.sub('', text).strip()
    if remaining:
        sentences.append(remaining)
    return [s.strip() for s in sentences if s.strip()]


async def stream_tts_sentences(
    text: str,
    audio_source: rtc.AudioSource,
    region: str = "global",
    language: str = "en",
    dg_ws: Optional[AsyncV1SocketClient] = None,
) -> None:
    """Stream TTS sentence-by-sentence. Used by learn agents."""
    sentences = split_into_sentences(text)
    for sentence in sentences:
        await generate_and_stream_tts(sentence, audio_source, region, language, dg_ws=dg_ws)


# ============================================================
# LIVEKIT UTILITIES
# ============================================================

async def connect_to_room(room_name: str, token: str) -> rtc.Room:
    """Connect to a LiveKit room."""
    room = rtc.Room()

    def on_disconnected(reason: str):
        print(f"[Agent] Disconnected from room: {reason}")

    room.on("disconnected", on_disconnected)

    await room.connect(LIVEKIT_URL, token)
    print(f"🤖 Agent joined room: {room_name}")

    return room


async def publish_audio_track(room: rtc.Room) -> tuple[rtc.AudioSource, rtc.LocalAudioTrack]:
    """Create and publish audio source for TTS output."""
    audio_source = rtc.AudioSource(48000, 1, queue_size_ms=5000)  # 48kHz, mono, 5s buffer
    audio_track = rtc.LocalAudioTrack.create_audio_track("agent_voice", audio_source)
    await room.local_participant.publish_track(audio_track)
    print("🔊 Published agent audio track for TTS output")

    return audio_source, audio_track


# ============================================================
# DEEPGRAM STT UTILITIES
# ============================================================

async def create_stt_handler(
    track: rtc.Track,
    on_end_of_turn: Callable[[str], Awaitable[None]],
    on_start_of_turn: Optional[Callable[[], None]] = None,
    on_partial: Optional[Callable[[str], None]] = None,
) -> None:
    """
    Create Deepgram Flux STT handler for a LiveKit audio track.

    Args:
        track: LiveKit audio track to process
        on_end_of_turn: Async callback when user finishes speaking (receives full transcript)
        on_start_of_turn: Optional callback when user starts speaking
        on_partial: Optional callback for partial transcripts
    """
    transcript_buffer = []

    try:
        # Initialize Deepgram Flux client
        dg_client = AsyncDeepgramClient(api_key=DEEPGRAM_API_KEY)

        async with dg_client.listen.v2.connect(
            model="flux-general-en",
            encoding="linear16",
            sample_rate="48000",
            eot_threshold=FLUX_EOT_THRESHOLD,
            eot_timeout_ms="5000",
        ) as connection:

            def on_message(message) -> None:
                # SDK 7.x delivers Listen v2 messages as plain dicts (Union
                # type resolution doesn't instantiate concrete models).
                nonlocal transcript_buffer

                if not isinstance(message, dict):
                    return

                msg_type = message.get("type")

                if msg_type == "Connected":
                    print(f"✅ Connected to Deepgram Flux v2")
                    return

                if msg_type == "TurnInfo":
                    event = message.get("event")
                    transcript = (message.get("transcript") or "").strip()

                    if event == "Update":
                        if transcript and len(transcript) > 10 and on_partial:
                            on_partial(transcript)

                    elif event == "StartOfTurn":
                        print(f"🎤 StartOfTurn - user started speaking")
                        if on_start_of_turn:
                            on_start_of_turn()

                    elif event == "EagerEndOfTurn":
                        print(f"⚡ EagerEndOfTurn detected")
                        if transcript:
                            transcript_buffer.append(transcript)

                    elif event == "TurnResumed":
                        print(f"🔄 TurnResumed - user continued speaking")

                    elif event == "EndOfTurn":
                        if transcript:
                            transcript_buffer.append(transcript)

                        if transcript_buffer:
                            print(f"🎤 EndOfTurn! Processing complete utterance...")
                            full_transcript = " ".join(transcript_buffer)
                            transcript_buffer = []

                            print(f"📝 Complete transcript: '{full_transcript}'")
                            _spawn(on_end_of_turn(full_transcript))

            def on_error(error) -> None:
                print(f"❌ Deepgram Flux error: {error}")

            # Register event handlers
            connection.on(EventType.OPEN, lambda _: print("Flux connection opened"))
            connection.on(EventType.MESSAGE, on_message)
            connection.on(EventType.CLOSE, lambda _: print("Flux connection closed"))
            connection.on(EventType.ERROR, on_error)

            # Start listening task
            listen_task = asyncio.create_task(connection.start_listening())
            print("✅ Deepgram Flux v2 connection started")

            # Create audio stream from LiveKit track
            from livekit import rtc as lk_rtc
            audio_stream = lk_rtc.AudioStream(track)
            frame_count = 0
            bytes_sent = 0

            print(f"📊 Track info: kind={track.kind}, sid={track.sid}")

            try:
                async for event in audio_stream:
                    frame = event.frame

                    if frame_count == 0:
                        print(f"🔍 First frame: rate={frame.sample_rate}Hz, ch={frame.num_channels}")

                    try:
                        # Convert to 48kHz mono PCM16 for Deepgram Flux
                        if frame.sample_rate != 48000 or frame.num_channels != 1:
                            resampled = frame.remix_and_resample(48000, 1)
                        else:
                            resampled = frame

                        pcm_bytes = resampled.data.tobytes()

                        if len(pcm_bytes) > 0:
                            await connection.send_media(pcm_bytes)
                            frame_count += 1
                            bytes_sent += len(pcm_bytes)

                            if frame_count == 1:
                                print(f"✅ First frame sent to Deepgram Flux!")

                            if frame_count % 500 == 0:
                                print(f"📡 Frame {frame_count}: {bytes_sent / 1024:.1f} KB sent")

                    except Exception as e:
                        print(f"❌ Error processing frame {frame_count}: {e}")
                        if frame_count == 0:
                            break

            except Exception as e:
                print(f"❌ Audio stream error: {e}")
                import traceback
                traceback.print_exc()

            finally:
                # Process remaining transcripts
                if transcript_buffer:
                    remaining = " ".join(transcript_buffer)
                    print(f"🔄 Remaining transcript: '{remaining}'")
                    if remaining:
                        await on_end_of_turn(remaining)

                if listen_task and not listen_task.done():
                    listen_task.cancel()

                print(f"📊 Total: {frame_count} frames, {bytes_sent / 1024:.1f} KB")

    except Exception as e:
        print(f"❌ Deepgram connection error: {e}")
        import traceback
        traceback.print_exc()


# Import TurnMetadata for prosody-enhanced STT handler
from lib.tts_queue import TurnMetadata


async def create_stt_handler_with_prosody(
    track: rtc.Track,
    on_end_of_turn: Callable[[str, TurnMetadata], Awaitable[None]],
    on_start_of_turn: Optional[Callable[[], None]] = None,
    on_partial: Optional[Callable[[str], None]] = None,
    keyterm_queue: "Optional[asyncio.Queue[list[str]]]" = None,
    on_reconnect: Optional[Callable[[], Awaitable[None]]] = None,
) -> None:
    """
    Create Deepgram Flux STT handler WITH prosody/timing metadata.

    This version tracks:
    - Turn duration (time from StartOfTurn to EndOfTurn)
    - EagerEndOfTurn events (user paused briefly)
    - TurnResumed events (user continued after pause)

    Use this for intelligent interruption handling - distinguishing
    "okay" (acknowledgment) from "okay so..." (new input).

    Args:
        track: LiveKit audio track to process
        on_end_of_turn: Async callback with (transcript, TurnMetadata)
        on_start_of_turn: Optional callback when user starts speaking
        on_partial: Optional callback for partial transcripts
        keyterm_queue: Optional queue of `list[str]` keyterm updates. When a
            new list arrives, a Configure message is sent on the open Flux
            connection to swap vocabulary for the next student utterance.
            Used to boost transcription accuracy per question.
        on_reconnect: Optional async callback run after the Flux connection dropped and a new one
            is open (for example, to ask the student to repeat). A drop is a failed send, a close or
            error event, or FLUX_STALL_SECONDS without any message from Flux while audio flows.
    """
    transcript_buffer = []

    # Prosody tracking state
    turn_start_time: Optional[float] = None
    had_eager_eot = False
    had_turn_resumed = False

    # Reconnect state. One LiveKit audio stream for the whole session; the Flux connection
    # under it can be replaced. Frames that arrive while reconnecting wait in the stream's queue
    # and are sent to the new connection, so speech after the drop is not lost.
    from livekit import rtc as lk_rtc
    audio_stream = lk_rtc.AudioStream(track)
    current_keyterms: Optional[list] = None
    reconnects = 0
    frame_count = 0
    bytes_sent = 0
    stream_done = False

    print(f"📊 Track info: kind={track.kind}, sid={track.sid}")

    while not stream_done:
        last_msg = time.monotonic()   # Flux sends a TurnInfo Update about every 0.25 s, even in silence
        dead = asyncio.Event()
        listen_task: Optional[asyncio.Task] = None
        keyterm_task: Optional[asyncio.Task] = None
        try:
            dg_client = AsyncDeepgramClient(api_key=DEEPGRAM_API_KEY)
            async with dg_client.listen.v2.connect(
                model="flux-general-en",
                encoding="linear16",
                sample_rate="48000",
                eot_threshold=FLUX_EOT_THRESHOLD,
                eot_timeout_ms="5000",
            ) as connection:

                def on_message(message) -> None:
                    # SDK 7.x: Listen v2 messages arrive as plain dicts.
                    nonlocal transcript_buffer, turn_start_time, had_eager_eot, had_turn_resumed, last_msg
                    last_msg = time.monotonic()

                    if not isinstance(message, dict):
                        return

                    msg_type = message.get("type")

                    if msg_type == "Connected":
                        print(f"✅ Connected to Deepgram Flux v2 (with prosody tracking)")
                        return

                    if msg_type == "TurnInfo":
                        event = message.get("event")
                        transcript = (message.get("transcript") or "").strip()

                        if event == "Update":
                            if transcript and len(transcript) > 10 and on_partial:
                                on_partial(transcript)

                        elif event == "StartOfTurn":
                            print(f"🎤 StartOfTurn - user started speaking")
                            turn_start_time = time.time()
                            had_eager_eot = False
                            had_turn_resumed = False
                            if on_start_of_turn:
                                on_start_of_turn()

                        elif event == "EagerEndOfTurn":
                            print(f"⚡ EagerEndOfTurn detected")
                            had_eager_eot = True
                            if transcript:
                                transcript_buffer.append(transcript)

                        elif event == "TurnResumed":
                            print(f"🔄 TurnResumed - user continued speaking")
                            had_turn_resumed = True

                        elif event == "EndOfTurn":
                            if transcript:
                                transcript_buffer.append(transcript)

                            if transcript_buffer:
                                print(f"🎤 EndOfTurn! Processing with prosody data...")
                                full_transcript = " ".join(transcript_buffer)
                                transcript_buffer = []

                                # Calculate turn duration
                                duration_ms = 0.0
                                if turn_start_time:
                                    duration_ms = (time.time() - turn_start_time) * 1000

                                # Create metadata
                                metadata = TurnMetadata(
                                    duration_ms=duration_ms,
                                    had_eager_eot=had_eager_eot,
                                    had_turn_resumed=had_turn_resumed,
                                    word_count=len(full_transcript.split())
                                )

                                print(f"📝 Transcript: '{full_transcript}' | Duration: {duration_ms:.0f}ms | EagerEOT: {had_eager_eot} | Resumed: {had_turn_resumed}")

                                # Reset for next turn
                                turn_start_time = None
                                had_eager_eot = False
                                had_turn_resumed = False

                                _spawn(on_end_of_turn(full_transcript, metadata))

                def on_error(error) -> None:
                    print(f"❌ Deepgram Flux error: {error}")
                    dead.set()

                def on_close(_) -> None:
                    print("Flux connection closed")
                    dead.set()

                connection.on(EventType.OPEN, lambda _: print("Flux connection opened (prosody)"))
                connection.on(EventType.MESSAGE, on_message)
                connection.on(EventType.CLOSE, on_close)
                connection.on(EventType.ERROR, on_error)

                listen_task = asyncio.create_task(connection.start_listening())
                print("✅ Deepgram Flux v2 (with prosody) started")

                # A new connection starts without vocabulary: give it the current question's keyterms.
                if current_keyterms:
                    try:
                        await connection.send_configure({"type": "Configure", "keyterms": list(current_keyterms)})
                    except Exception as e:
                        print(f"⚠️ Keyterm Configure failed after reconnect (continuing): {e}")

                # Consumer: when the exam agent pushes a new keyterm list onto
                # the queue (per question advance), push it to Flux as Configure.
                # Server replaces the active keyterm list; effect is immediate
                # and applies retroactively to in-flight audio (verified in probe).
                if keyterm_queue is not None:
                    async def consume_keyterms():
                        nonlocal current_keyterms
                        while True:
                            try:
                                terms = await keyterm_queue.get()
                                if terms is None:
                                    break
                                current_keyterms = list(terms)
                                cfg = {"type": "Configure", "keyterms": list(terms)}
                                await connection.send_configure(cfg)
                                print(f"🔑 Flux keyterms updated: {len(terms)} terms")
                            except asyncio.CancelledError:
                                raise
                            except Exception as e:
                                print(f"⚠️ Keyterm Configure failed (continuing): {e}")
                    keyterm_task = asyncio.create_task(consume_keyterms())

                if reconnects and on_reconnect:
                    _spawn(on_reconnect())

                try:
                    while True:
                        try:
                            event = await audio_stream.__anext__()
                        except StopAsyncIteration:
                            stream_done = True   # the student's track ended: a normal exit
                            break
                        if dead.is_set():
                            break
                        frame = event.frame

                        if frame_count == 0:
                            print(f"🔍 First frame: rate={frame.sample_rate}Hz, ch={frame.num_channels}")

                        if frame.sample_rate != 48000 or frame.num_channels != 1:
                            resampled = frame.remix_and_resample(48000, 1)
                        else:
                            resampled = frame
                        pcm_bytes = resampled.data.tobytes()
                        if not pcm_bytes:
                            continue

                        try:
                            await connection.send_media(pcm_bytes)
                        except Exception as e:
                            print(f"❌ Flux send failed at frame {frame_count}: {e}")
                            dead.set()
                            break
                        frame_count += 1
                        bytes_sent += len(pcm_bytes)

                        if frame_count == 1:
                            print(f"✅ First frame sent to Deepgram Flux!")

                        if frame_count % 500 == 0:
                            print(f"📡 Frame {frame_count}: {bytes_sent / 1024:.1f} KB sent")

                        # Watchdog: audio is going out but Flux has said nothing. A half-open socket
                        # otherwise takes 20 to 40 s to fail on its keepalive ping.
                        if time.monotonic() - last_msg > FLUX_STALL_SECONDS:
                            print(f"❌ Flux silent for {time.monotonic() - last_msg:.1f} s while audio flows: treating the connection as dead")
                            dead.set()
                            break

                except Exception as e:
                    print(f"❌ Audio stream error: {e}")
                    import traceback
                    traceback.print_exc()
                    stream_done = True

                finally:
                    if listen_task and not listen_task.done():
                        listen_task.cancel()
                    if keyterm_task and not keyterm_task.done():
                        keyterm_task.cancel()

        except Exception as e:
            print(f"❌ Deepgram connection error: {e}")

        if stream_done:
            break

        # The connection dropped (or could not be opened). Whatever Flux had of a turn in progress is gone.
        reconnects += 1
        if reconnects > FLUX_MAX_RECONNECTS:
            print(f"❌ Flux dropped {reconnects} times; giving up on speech input for this session")
            break
        transcript_buffer = []
        turn_start_time = None
        had_eager_eot = False
        had_turn_resumed = False
        wait = min(0.5 * reconnects, 3.0)
        print(f"🔁 Reopening Flux in {wait:.1f} s (reconnect {reconnects}/{FLUX_MAX_RECONNECTS})")
        await asyncio.sleep(wait)

    if transcript_buffer:
        remaining = " ".join(transcript_buffer)
        print(f"🔄 Remaining transcript: '{remaining}'")
        if remaining and turn_start_time:
            duration_ms = (time.time() - turn_start_time) * 1000
            metadata = TurnMetadata(
                duration_ms=duration_ms,
                had_eager_eot=had_eager_eot,
                had_turn_resumed=had_turn_resumed,
                word_count=len(remaining.split())
            )
            await on_end_of_turn(remaining, metadata)

    print(f"📊 Total: {frame_count} frames, {bytes_sent / 1024:.1f} KB, Flux reconnects: {reconnects}")


# [SARVAM DISABLED 2026-11-30] The Indian-language (Sarvam) voice pipeline is switched off; everything below is
# commented out and kept for reference. Voice is English only (Deepgram Flux + Aura).
# # ============================================================
# # SARVAM STT UTILITIES (Tamil/Indic Languages)
# # ============================================================

# async def create_stt_handler_sarvam(
#     track: rtc.Track,
#     on_end_of_turn: Callable[[str], Awaitable[None]],
#     on_start_of_turn: Optional[Callable[[], None]] = None,
#     language: str = "ta-IN",
#     mode: str = "translate",  # "transcribe" or "translate" (to English)
# ) -> None:
#     """
#     Create Sarvam STT handler for Tamil/Indic language audio.

#     Uses the official Sarvam SDK for WebSocket streaming.

#     Args:
#         track: LiveKit audio track to process
#         on_end_of_turn: Async callback when user finishes speaking (receives transcript)
#         on_start_of_turn: Optional callback when user starts speaking
#         language: Language code (ta-IN, hi-IN, etc.)
#         mode: "transcribe" (native script) or "translate" (to English)
#     """
#     if not SARVAM_API_KEY:
#         print("⚠️ SARVAM_API_KEY not set, falling back to Deepgram")
#         return await create_stt_handler(track, on_end_of_turn, on_start_of_turn)

#     from sarvamai import AsyncSarvamAI
#     client = AsyncSarvamAI(api_subscription_key=SARVAM_API_KEY)

#     # Audio buffer for collecting frames before sending
#     audio_buffer = bytearray()
#     BUFFER_SIZE = 16000 * 2  # 1 second of 16kHz mono PCM16
#     is_speaking = False

#     try:
#         print(f"🎙️ Connecting to Sarvam STT ({language}, mode={mode})...")

#         async with client.speech_to_text_streaming.connect(
#             model="saaras:v3",
#             mode=mode,
#             language_code=language if mode != "translate" else "unknown",
#             sample_rate=16000,
#             input_audio_codec="pcm_s16le",
#             high_vad_sensitivity=True,
#             vad_signals=True,
#             flush_signal=True
#         ) as ws:
#             print(f"✅ Connected to Sarvam STT streaming")

#             # Task to handle incoming messages from Sarvam
#             async def handle_sarvam_responses():
#                 nonlocal is_speaking
#                 try:
#                     async for message in ws:
#                         msg_type = getattr(message, 'type', None)

#                         if msg_type == 'events':
#                             signal = getattr(message.data, 'signal_type', None)
#                             if signal == 'START_SPEECH':
#                                 print("🎤 Sarvam: Speech started")
#                                 is_speaking = True
#                                 if on_start_of_turn:
#                                     on_start_of_turn()
#                             elif signal == 'END_SPEECH':
#                                 print("🔇 Sarvam: Speech ended")
#                                 is_speaking = False

#                         elif msg_type == 'data':
#                             transcript = getattr(message.data, 'transcript', '')
#                             if transcript:
#                                 print(f"📝 Sarvam transcript: '{transcript}'")
#                                 await on_end_of_turn(transcript)

#                         elif msg_type == 'error':
#                             error = getattr(message.data, 'error', 'Unknown error')
#                             print(f"❌ Sarvam STT error: {error}")

#                 except Exception as e:
#                     print(f"❌ Sarvam response handler error: {e}")

#             # Start response handler task
#             response_task = asyncio.create_task(handle_sarvam_responses())

#             # Create audio stream from LiveKit track
#             from livekit import rtc as lk_rtc
#             audio_stream = lk_rtc.AudioStream(track)
#             frame_count = 0

#             print(f"📊 Track info: kind={track.kind}, sid={track.sid}")

#             try:
#                 async for event in audio_stream:
#                     frame = event.frame

#                     if frame_count == 0:
#                         print(f"🔍 First frame: rate={frame.sample_rate}Hz, ch={frame.num_channels}")

#                     try:
#                         # Resample to 16kHz mono for Sarvam
#                         if frame.sample_rate != 16000 or frame.num_channels != 1:
#                             resampled = frame.remix_and_resample(16000, 1)
#                         else:
#                             resampled = frame

#                         pcm_bytes = resampled.data.tobytes()
#                         audio_buffer.extend(pcm_bytes)

#                         # Send when buffer is full (1 second of audio)
#                         if len(audio_buffer) >= BUFFER_SIZE:
#                             audio_b64 = base64.b64encode(bytes(audio_buffer)).decode('utf-8')
#                             await ws.transcribe(
#                                 audio=audio_b64,
#                                 sample_rate=16000,
#                                 encoding="audio/wav"
#                             )
#                             audio_buffer.clear()

#                             if frame_count == 0:
#                                 print(f"✅ First audio chunk sent to Sarvam STT")

#                         frame_count += 1

#                         if frame_count % 500 == 0:
#                             print(f"📡 Sarvam STT: Frame {frame_count}")

#                     except Exception as e:
#                         print(f"❌ Error processing frame {frame_count}: {e}")

#             except Exception as e:
#                 print(f"❌ Audio stream error: {e}")
#                 import traceback
#                 traceback.print_exc()

#             finally:
#                 # Send remaining audio
#                 if audio_buffer:
#                     audio_b64 = base64.b64encode(bytes(audio_buffer)).decode('utf-8')
#                     await ws.transcribe(audio=audio_b64, sample_rate=16000, encoding="audio/wav")
#                     await ws.flush()

#                 if response_task and not response_task.done():
#                     response_task.cancel()

#                 print(f"📊 Sarvam STT: Total {frame_count} frames processed")

#     except Exception as e:
#         print(f"❌ Sarvam STT connection error: {e}")
#         import traceback
#         traceback.print_exc()
#         # Fallback to Deepgram
#         print("🔄 Falling back to Deepgram STT...")
#         return await create_stt_handler(track, on_end_of_turn, on_start_of_turn)


# ============================================================
# DATA CHANNEL UTILITIES
# ============================================================

async def send_data_message(
    room: rtc.Room,
    message_type: str,
    text: str,
    options: Optional[list[str]] = None,
    **extra_fields,
) -> None:
    """Send structured data message to frontend via LiveKit data channel."""
    import json

    data_payload = {
        "type": message_type,
        "text": text,
    }
    if options is not None:
        data_payload["options"] = options
    data_payload.update(extra_fields)

    await room.local_participant.publish_data(
        json.dumps(data_payload).encode(),
        reliable=True
    )
    print(f"📤 Sent {message_type} data to frontend via data channel")
