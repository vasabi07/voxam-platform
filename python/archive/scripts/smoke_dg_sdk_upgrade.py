"""
Smoke test: deepgram-sdk 5.2.0 -> 7.1.1 upgrade.

Exercises every Deepgram SDK call site we use in production:

  T1. TTS WebSocket linear16 48kHz   (realtime_base.open_tts_ws + send_text/flush/clear)
  T2. TTS REST linear16 48kHz        (realtime_base._generate_tts_deepgram_rest path)
  T3. TTS WebSocket mulaw 8kHz       (phone.open_tts_ws_phone -> phone TTS WS send/recv)
  T4. STT Flux v2 linear16 48kHz     (realtime_base.create_stt_handler_with_prosody flow)
  T5. STT Flux v2 + Configure        (NEW -- the wiring we want for keyterm prompting)

For T4/T5, we reuse the synthesized CLAT audio from the keyterm probe so we
don't need a mic. T5 verifies `send_configure(ListenV2Configure(keyterms=...))`
returns a `ListenV2ConfigureSuccess` instance via the typed `recv()` path --
this is the bug that killed the April production attempts (parse crash).
"""

from __future__ import annotations

import asyncio
import os
import sys
import time
import wave
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv

PYTHON_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PYTHON_ROOT))
load_dotenv(PYTHON_ROOT / ".env")
load_dotenv(PYTHON_ROOT / ".env.local", override=True)

from deepgram import AsyncDeepgramClient  # noqa: E402
from deepgram.core.events import EventType  # noqa: E402
from deepgram.speak.v1.types import (  # noqa: E402
    SpeakV1Text,
    SpeakV1Flush,
    SpeakV1Clear,
    SpeakV1Flushed,
    SpeakV1Cleared,
    SpeakV1Metadata,
    SpeakV1Warning,
)
from deepgram.listen.v2.types import ListenV2Configure  # noqa: E402

# Note: in deepgram-sdk 7.1.1, listen.v2.start_listening delivers parsed
# messages as plain dicts (the union type resolver does not instantiate
# concrete pydantic models). We check msg["type"] instead of isinstance.

DEEPGRAM_API_KEY = os.getenv("DEEPGRAM_API_KEY")
if not DEEPGRAM_API_KEY:
    raise SystemExit("DEEPGRAM_API_KEY missing")

AUDIO_DIR = PYTHON_ROOT / "scripts" / "flux_probe_audio"
CLIP1 = AUDIO_DIR / "clip1_constitutional.wav"


PASS = "\033[92mPASS\033[0m"
FAIL = "\033[91mFAIL\033[0m"
results: list[tuple[str, bool, str]] = []


def record(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, ok, detail))
    flag = PASS if ok else FAIL
    print(f"  [{flag}] {name} -- {detail}")


# ---------------------------------------------------------------------------
# T1. TTS WebSocket linear16 48kHz
# ---------------------------------------------------------------------------


async def test_tts_ws_linear16():
    print("\n[T1] TTS WebSocket linear16 48kHz (voice-exam path)")
    client = AsyncDeepgramClient(api_key=DEEPGRAM_API_KEY)
    cm = client.speak.v1.connect(
        model="aura-2-orion-en", encoding="linear16", sample_rate="48000",
    )
    try:
        ws = await cm.__aenter__()
        t0 = time.time()
        await ws.send_text(SpeakV1Text(text="This is a smoke test of Deepgram TTS."))
        await ws.send_flush(SpeakV1Flush(type="Flush"))

        chunk_count = 0
        total_bytes = 0
        ttfb_ms = None
        saw_flushed = False
        for _ in range(500):
            try:
                msg = await asyncio.wait_for(ws.recv(), timeout=10.0)
            except asyncio.TimeoutError:
                record("T1 TTS WS linear16", False, "timeout waiting for chunks")
                return
            if isinstance(msg, bytes):
                if chunk_count == 0:
                    ttfb_ms = (time.time() - t0) * 1000
                chunk_count += 1
                total_bytes += len(msg)
            elif isinstance(msg, (SpeakV1Flushed, SpeakV1Cleared)):
                saw_flushed = True
                break
            elif isinstance(msg, (SpeakV1Metadata, SpeakV1Warning)):
                pass
            else:
                record("T1 TTS WS linear16", False,
                       f"unexpected msg type: {type(msg).__name__}")
                return

        await cm.__aexit__(None, None, None)
        ok = saw_flushed and chunk_count > 0 and total_bytes > 0
        record("T1 TTS WS linear16", ok,
               f"chunks={chunk_count} bytes={total_bytes} ttfb={ttfb_ms:.0f}ms "
               f"flushed={saw_flushed}")
    except Exception as e:
        record("T1 TTS WS linear16", False, f"{type(e).__name__}: {e}")


# ---------------------------------------------------------------------------
# T2. TTS REST linear16 48kHz
# ---------------------------------------------------------------------------


async def test_tts_rest_linear16():
    print("\n[T2] TTS REST linear16 48kHz")
    client = AsyncDeepgramClient(api_key=DEEPGRAM_API_KEY)
    try:
        t0 = time.time()
        response = client.speak.v1.audio.generate(
            text="This is a REST smoke test.",
            model="aura-2-orion-en",
            encoding="linear16",
            sample_rate=48000,
        )
        chunk_count = 0
        total_bytes = 0
        async for chunk in response:
            if chunk:
                chunk_count += 1
                total_bytes += len(chunk)
        dt = (time.time() - t0) * 1000
        ok = chunk_count > 0 and total_bytes > 0
        record("T2 TTS REST linear16", ok,
               f"chunks={chunk_count} bytes={total_bytes} total_ms={dt:.0f}")
    except Exception as e:
        record("T2 TTS REST linear16", False, f"{type(e).__name__}: {e}")


# ---------------------------------------------------------------------------
# T3. TTS WebSocket mulaw 8kHz (phone path)
# ---------------------------------------------------------------------------


async def test_tts_ws_mulaw():
    print("\n[T3] TTS WebSocket mulaw 8kHz (phone path)")
    client = AsyncDeepgramClient(api_key=DEEPGRAM_API_KEY)
    cm = client.speak.v1.connect(
        model="aura-2-orion-en", encoding="mulaw", sample_rate="8000",
    )
    try:
        ws = await cm.__aenter__()
        t0 = time.time()
        await ws.send_text(SpeakV1Text(text="Phone TTS smoke test."))
        await ws.send_flush(SpeakV1Flush(type="Flush"))

        chunk_count = 0
        total_bytes = 0
        ttfb_ms = None
        saw_flushed = False
        for _ in range(500):
            try:
                msg = await asyncio.wait_for(ws.recv(), timeout=10.0)
            except asyncio.TimeoutError:
                record("T3 TTS WS mulaw", False, "timeout")
                return
            if isinstance(msg, bytes):
                if chunk_count == 0:
                    ttfb_ms = (time.time() - t0) * 1000
                chunk_count += 1
                total_bytes += len(msg)
            elif isinstance(msg, (SpeakV1Flushed, SpeakV1Cleared)):
                saw_flushed = True
                break
            elif isinstance(msg, (SpeakV1Metadata, SpeakV1Warning)):
                pass

        # Also exercise send_clear -> SpeakV1Cleared path
        await ws.send_text(SpeakV1Text(text="Second message to clear."))
        await ws.send_flush(SpeakV1Flush(type="Flush"))
        await asyncio.sleep(0.2)  # let some audio start streaming
        await ws.send_clear(SpeakV1Clear(type="Clear"))
        saw_cleared = False
        for _ in range(50):
            try:
                msg = await asyncio.wait_for(ws.recv(), timeout=3.0)
            except asyncio.TimeoutError:
                break
            if isinstance(msg, SpeakV1Cleared):
                saw_cleared = True
                break

        await cm.__aexit__(None, None, None)
        ok = saw_flushed and chunk_count > 0
        record("T3 TTS WS mulaw", ok,
               f"chunks={chunk_count} bytes={total_bytes} ttfb={ttfb_ms:.0f}ms "
               f"flushed={saw_flushed} cleared_ack={saw_cleared}")
    except Exception as e:
        record("T3 TTS WS mulaw", False, f"{type(e).__name__}: {e}")


# ---------------------------------------------------------------------------
# T4/T5. STT Flux v2 (with and without Configure)
# ---------------------------------------------------------------------------


def load_clip_pcm(path: Path) -> tuple[bytes, int]:
    with wave.open(str(path), "rb") as wf:
        return wf.readframes(wf.getnframes()), wf.getframerate()


async def _run_stt(label: str, send_configure: bool) -> dict:
    """Open Flux v2, stream the constitutional clip, optionally send Configure."""
    if not CLIP1.exists():
        return {"ok": False, "detail": f"audio missing: {CLIP1}. Run probe_flux_keyterms.py first."}

    pcm, sample_rate = load_clip_pcm(CLIP1)
    client = AsyncDeepgramClient(api_key=DEEPGRAM_API_KEY)
    cm = client.listen.v2.connect(
        model="flux-general-en",
        encoding="linear16",
        sample_rate=str(sample_rate),
        eot_threshold="0.5",
        eager_eot_threshold="0.3",
        eot_timeout_ms="3000",
    )

    saw_connected = False
    saw_configure_success = False
    configure_failure = False
    transcript_updates: list[str] = []
    other_errors: list[str] = []

    def on_message(msg):
        nonlocal saw_connected, saw_configure_success, configure_failure
        if not isinstance(msg, dict):
            return
        mtype = msg.get("type")
        if mtype == "Connected":
            saw_connected = True
        elif mtype == "ConfigureSuccess":
            saw_configure_success = True
        elif mtype == "ConfigureFailure":
            configure_failure = True
        elif mtype == "TurnInfo":
            if msg.get("event") == "Update":
                tx = (msg.get("transcript") or "").strip()
                if tx:
                    transcript_updates.append(tx)
        elif mtype == "Error":
            other_errors.append(f"{msg.get('code')}: {msg.get('description')}")

    def on_error(err):
        other_errors.append(f"WS_Error: {err!r}"[:200])

    try:
        conn = await cm.__aenter__()
        conn.on(EventType.MESSAGE, on_message)
        conn.on(EventType.ERROR, on_error)

        listen_task = asyncio.create_task(conn.start_listening())
        await asyncio.sleep(0.5)  # Connected

        if send_configure:
            # SDK's send_configure passes the object straight to websocket.send,
            # which only accepts str/bytes/dict. Serialize the pydantic model.
            cfg = ListenV2Configure(
                keyterms=[
                    "Kesavananda Bharati", "Maneka Gandhi", "Article 21",
                    "DPSP", "Directive Principles", "habeas corpus",
                    "basic structure",
                ]
            )
            await conn.send_configure(cfg.model_dump(exclude_none=True))
            await asyncio.sleep(0.5)  # wait for ConfigureSuccess

        # Stream audio in real-time-paced 100ms chunks
        bytes_per_ms = sample_rate * 2 / 1000
        chunk_bytes = int(bytes_per_ms * 100)
        chunk_bytes -= chunk_bytes % 2
        for i in range(0, len(pcm), chunk_bytes):
            await conn.send_media(pcm[i:i + chunk_bytes])
            await asyncio.sleep(0.1)

        await asyncio.sleep(2.0)  # let Update events flush

        try:
            listen_task.cancel()
        except Exception:
            pass
        await cm.__aexit__(None, None, None)

        return {
            "ok": saw_connected and bool(transcript_updates) and not configure_failure and not other_errors,
            "connected": saw_connected,
            "configure_success": saw_configure_success,
            "configure_failure": configure_failure,
            "final": transcript_updates[-1] if transcript_updates else "",
            "errors": other_errors,
        }
    except Exception as e:
        return {"ok": False, "detail": f"{type(e).__name__}: {e}"}


async def test_stt_baseline():
    print("\n[T4] STT Flux v2 baseline (no keyterms)")
    r = await _run_stt("baseline", send_configure=False)
    if r.get("ok"):
        record("T4 STT baseline", True,
               f"connected={r['connected']} final='{r['final'][:80]}'")
    else:
        record("T4 STT baseline", False, r.get("detail") or f"errors={r.get('errors')}")
    return r


async def test_stt_configure():
    print("\n[T5] STT Flux v2 + send_configure (typed Configure path)")
    r = await _run_stt("configured", send_configure=True)
    detail_parts = [
        f"connected={r.get('connected')}",
        f"cfg_success={r.get('configure_success')}",
        f"cfg_failure={r.get('configure_failure')}",
    ]
    if r.get("final"):
        detail_parts.append(f"final='{r['final'][:80]}'")
    ok = (r.get("ok") and r.get("configure_success") and not r.get("configure_failure")
          and "Kesavananda Bharati" in r.get("final", ""))
    detail_parts.append(f"boost={'yes' if 'Kesavananda Bharati' in r.get('final','') else 'no'}")
    record("T5 STT + Configure", ok, " ".join(detail_parts))
    return r


# ---------------------------------------------------------------------------
# T6. Queue-driven keyterm swap (the production wiring shape)
# ---------------------------------------------------------------------------


async def test_keyterm_queue():
    """Mirror the create_stt_handler_with_prosody queue consumer pattern.

    Pushes two keyterm lists onto a queue: one before audio (Q1 vocab) and
    one a few seconds in (simulating Q2 advance). Verifies both Configures
    land as ConfigureSuccess and the final transcript reflects the boost.
    """
    print("\n[T6] Queue -> send_configure wiring (per-question swap)")
    from services.exam_keyterms import keyterms_for_question

    if not CLIP1.exists():
        record("T6 keyterm queue", False, "audio missing")
        return

    pcm, sr = load_clip_pcm(CLIP1)
    keyterm_queue: "asyncio.Queue[list[str]]" = asyncio.Queue()

    # Simulate the question dict shape the exam agent produces
    q1 = {
        "tested_concepts": ["Kesavananda Bharati", "Maneka Gandhi"],
        "key_points": ["Article 21 protects life and personal liberty"],
        "passage_section": "Constitutional Law - Fundamental Rights",
    }
    q2 = {
        "tested_concepts": ["mens rea", "actus reus"],
        "key_points": ["BNS Section 103 replaces IPC 302"],
        "passage_section": "Criminal Law - Murder",
    }

    client = AsyncDeepgramClient(api_key=DEEPGRAM_API_KEY)
    cm = client.listen.v2.connect(
        model="flux-general-en", encoding="linear16", sample_rate=str(sr),
        eot_threshold="0.5", eager_eot_threshold="0.3", eot_timeout_ms="3000",
    )

    cfg_successes = 0
    updates: list[str] = []
    errors: list[str] = []

    def on_msg(m):
        nonlocal cfg_successes
        if not isinstance(m, dict):
            return
        t = m.get("type")
        if t == "ConfigureSuccess":
            cfg_successes += 1
        elif t == "ConfigureFailure":
            errors.append("ConfigureFailure")
        elif t == "TurnInfo" and m.get("event") == "Update":
            tx = (m.get("transcript") or "").strip()
            if tx:
                updates.append(tx)
        elif t == "Error":
            errors.append(f"{m.get('code')}: {m.get('description')}")

    try:
        conn = await cm.__aenter__()
        conn.on(EventType.MESSAGE, on_msg)
        listen_task = asyncio.create_task(conn.start_listening())

        # Exact pattern from create_stt_handler_with_prosody
        async def consume_keyterms():
            while True:
                try:
                    terms = await keyterm_queue.get()
                    if terms is None:
                        break
                    await conn.send_configure({"type": "Configure", "keyterms": list(terms)})
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    errors.append(f"consume: {e!r}")
        kt_task = asyncio.create_task(consume_keyterms())

        await asyncio.sleep(0.4)
        # Simulate the exam-advance hook pushing Q1 keyterms
        keyterm_queue.put_nowait(keyterms_for_question(q1))
        await asyncio.sleep(0.6)  # let ConfigureSuccess arrive

        # Stream half the audio with Q1 vocab loaded
        bytes_per_ms = sr * 2 / 1000
        chunk_bytes = int(bytes_per_ms * 100)
        chunk_bytes -= chunk_bytes % 2
        half = (len(pcm) // 2) - ((len(pcm) // 2) % chunk_bytes)
        for i in range(0, half, chunk_bytes):
            await conn.send_media(pcm[i:i + chunk_bytes])
            await asyncio.sleep(0.1)

        # Mid-session: simulate advancing to Q2 — push different keyterms
        keyterm_queue.put_nowait(keyterms_for_question(q2))
        await asyncio.sleep(0.6)

        # Stream second half
        for i in range(half, len(pcm), chunk_bytes):
            await conn.send_media(pcm[i:i + chunk_bytes])
            await asyncio.sleep(0.1)

        await asyncio.sleep(2.0)
        kt_task.cancel()
        listen_task.cancel()
        await cm.__aexit__(None, None, None)

        final = updates[-1] if updates else ""
        # Q1 vocab should appear since Configure landed before audio for those words
        boost_q1 = "Kesavananda Bharati" in final
        ok = cfg_successes == 2 and not errors and boost_q1
        record("T6 keyterm queue", ok,
               f"configures_acked={cfg_successes}/2 errors={errors} "
               f"final='{final[:80]}' q1_boost={'yes' if boost_q1 else 'no'}")
    except Exception as e:
        record("T6 keyterm queue", False, f"{type(e).__name__}: {e}")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


async def main():
    print(f"\n=== Deepgram SDK 7.1.1 smoke test ===")
    import deepgram
    print(f"  deepgram-sdk version: {getattr(deepgram, '__version__', 'unknown')}")

    await test_tts_ws_linear16()
    await test_tts_rest_linear16()
    await test_tts_ws_mulaw()
    await test_stt_baseline()
    await test_stt_configure()
    await test_keyterm_queue()

    print(f"\n=== Summary ===")
    for name, ok, detail in results:
        flag = PASS if ok else FAIL
        print(f"  [{flag}] {name}: {detail}")
    failed = [n for n, ok, _ in results if not ok]
    if failed:
        print(f"\nFAILED: {', '.join(failed)}")
        sys.exit(1)
    print("\nAll smoke tests passed.")


if __name__ == "__main__":
    asyncio.run(main())
