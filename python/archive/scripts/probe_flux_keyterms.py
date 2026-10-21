"""
Probe: Deepgram Flux v2 keyterm prompting + mid-stream Configure.

Goal: confirm what works before re-enabling keyterm prompting in production.
Prior attempts broke prod -- root cause was the SDK's stale Pydantic schema
choking on `ConfigureSuccess` and `keyterms`/`thresholds` echo fields, which
killed the SDK's listen task while audio kept flowing into a dead receive
loop. This probe bypasses the SDK entirely and talks to the v2 endpoint
over raw `websockets`.

Modes tested (same audio, fresh connection each):
  A. baseline    -- no keyterms
  B. url_kw      -- keyterms via repeated `keyterm=` query params
  C. cfg_wrapped -- Configure pre-audio, shape `{type, config: {keyterms}}`
  D. cfg_flat    -- Configure pre-audio, shape `{type, keyterms}`
  E. cfg_midair  -- Configure 1s into audio (flat shape)
  F. cfg_swap    -- two clips; Configure replaces keyterms between them

Output: docs/flux_keyterm_probe_report.md
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import time
import urllib.parse
import wave
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import websockets
from dotenv import load_dotenv

PYTHON_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PYTHON_ROOT))
load_dotenv(PYTHON_ROOT / ".env")

if not os.getenv("GOOGLE_APPLICATION_CREDENTIALS"):
    _gcp = PYTHON_ROOT / "voxam-480211-c5034f412c2c.json"
    if _gcp.exists():
        os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = str(_gcp)

DEEPGRAM_API_KEY = os.getenv("DEEPGRAM_API_KEY")
if not DEEPGRAM_API_KEY:
    raise SystemExit("DEEPGRAM_API_KEY missing from python/.env")

AUDIO_DIR = PYTHON_ROOT / "scripts" / "flux_probe_audio"
AUDIO_DIR.mkdir(parents=True, exist_ok=True)
REPORT_PATH = PYTHON_ROOT.parent / "docs" / "flux_keyterm_probe_report.md"

DEEPGRAM_WS = "wss://api.deepgram.com/v2/listen"

# Two CLAT-style answers packed with vocab Deepgram tends to mangle.
CLIP_1_TEXT = (
    "In Kesavananda Bharati versus State of Kerala, the Supreme Court held that "
    "Parliament cannot amend the basic structure of the Constitution. "
    "Article 21 guarantees the right to life and personal liberty, "
    "as expanded in Maneka Gandhi versus Union of India. "
    "The Directive Principles of State Policy, or DPSP, are non-justiciable but fundamental "
    "to governance. A writ of habeas corpus protects against unlawful detention."
)
CLIP_1_KEYTERMS = [
    "Kesavananda Bharati",
    "Maneka Gandhi",
    "Article 21",
    "DPSP",
    "Directive Principles",
    "habeas corpus",
    "basic structure",
]

CLIP_2_TEXT = (
    "Under the Bharatiya Nyaya Sanhita, or BNS, Section 103 corresponds to "
    "the old IPC Section 302 on murder. To establish criminal liability, "
    "the prosecution must prove both actus reus and mens rea beyond reasonable doubt. "
    "Culpable homicide not amounting to murder falls under BNS Section 105. "
    "A cognizable offence permits arrest without warrant under BNSS."
)
CLIP_2_KEYTERMS = [
    "Bharatiya Nyaya Sanhita",
    "BNS",
    "BNSS",
    "actus reus",
    "mens rea",
    "culpable homicide",
    "cognizable offence",
]

TTS_VOICE = "en-IN-Neural2-B"
TTS_SAMPLE_RATE = 24000


# ---------------------------------------------------------------------------
# Audio
# ---------------------------------------------------------------------------


def synth_clip(text: str, slug: str) -> bytes:
    wav_path = AUDIO_DIR / f"{slug}.wav"
    if wav_path.exists():
        with wave.open(str(wav_path), "rb") as wf:
            assert wf.getframerate() == TTS_SAMPLE_RATE
            return wf.readframes(wf.getnframes())

    from google.cloud import texttospeech

    client = texttospeech.TextToSpeechClient()
    resp = client.synthesize_speech(
        input=texttospeech.SynthesisInput(text=text),
        voice=texttospeech.VoiceSelectionParams(name=TTS_VOICE, language_code="en-IN"),
        audio_config=texttospeech.AudioConfig(
            audio_encoding=texttospeech.AudioEncoding.LINEAR16,
            sample_rate_hertz=TTS_SAMPLE_RATE,
            speaking_rate=1.1,
        ),
    )
    pcm = resp.audio_content
    if pcm[:4] == b"RIFF":
        idx = pcm.find(b"data")
        if idx >= 0:
            pcm = pcm[idx + 8:]
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(TTS_SAMPLE_RATE)
        wf.writeframes(pcm)
    print(f"  synthesized {slug}: {len(pcm)/2/TTS_SAMPLE_RATE:.1f}s -> {wav_path.name}")
    return pcm


# ---------------------------------------------------------------------------
# Raw WebSocket probe
# ---------------------------------------------------------------------------


@dataclass
class ServerEvent:
    t_ms: float
    type: str
    detail: str = ""


@dataclass
class ModeResult:
    name: str
    description: str
    transcript_parts: list[str] = field(default_factory=list)
    # Per-clip "best" transcript -- last Update text we saw before clip end,
    # used as a stand-in for EndOfTurn (which won't fire on continuous TTS).
    final_updates: list[str] = field(default_factory=list)
    events: list[ServerEvent] = field(default_factory=list)
    configure_success: bool = False
    configure_failure: bool = False
    error: Optional[str] = None


def build_url(extra_params: list[tuple[str, str]] = ()) -> str:
    # Lower eot_threshold + eager threshold so TTS audio (which has no breath
    # pauses) still produces turn boundaries. We send Finalize at end too.
    base_params = [
        ("model", "flux-general-en"),
        ("encoding", "linear16"),
        ("sample_rate", str(TTS_SAMPLE_RATE)),
        ("eot_threshold", "0.5"),
        ("eager_eot_threshold", "0.3"),
        ("eot_timeout_ms", "3000"),
    ]
    params = base_params + list(extra_params)
    return f"{DEEPGRAM_WS}?{urllib.parse.urlencode(params)}"


async def stream_clip_realtime(ws, pcm: bytes, chunk_ms: int = 100) -> None:
    bytes_per_ms = TTS_SAMPLE_RATE * 2 / 1000
    chunk_bytes = int(bytes_per_ms * chunk_ms)
    chunk_bytes -= chunk_bytes % 2
    for i in range(0, len(pcm), chunk_bytes):
        await ws.send(pcm[i:i + chunk_bytes])
        await asyncio.sleep(chunk_ms / 1000)


async def run_mode(
    name: str,
    description: str,
    clips: list[bytes],
    *,
    url_extra_params: list[tuple[str, str]] = (),
    pre_audio_configure: Optional[dict] = None,
    mid_audio_configure_at_ms: Optional[int] = None,
    mid_audio_configure_msg: Optional[dict] = None,
    between_clips_configure: Optional[dict] = None,
) -> ModeResult:
    result = ModeResult(name=name, description=description)
    t0 = time.time()
    # Track the latest partial transcript so we can snapshot it at clip end.
    latest_partial = {"text": ""}

    def log(ev_type: str, detail: str = ""):
        result.events.append(ServerEvent(
            t_ms=(time.time() - t0) * 1000, type=ev_type, detail=detail
        ))

    url = build_url(url_extra_params)
    headers = {"Authorization": f"Token {DEEPGRAM_API_KEY}"}

    async def receive_loop(ws):
        async for raw in ws:
            if isinstance(raw, bytes):
                # Flux v2 has no binary server messages today; ignore.
                continue
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                log("BadJSON", raw[:120])
                continue
            mtype = msg.get("type", "?")
            if mtype == "Connected":
                log("Connected", json.dumps(msg)[:200])
            elif mtype == "ConfigureSuccess":
                result.configure_success = True
                log("ConfigureSuccess",
                    f"keyterms={msg.get('keyterms')} thresholds={msg.get('thresholds')} "
                    f"config={msg.get('config')}")
            elif mtype == "ConfigureFailure":
                result.configure_failure = True
                log("ConfigureFailure", json.dumps(msg)[:400])
            elif mtype == "Error":
                log("Error", f"{msg.get('code')}: {msg.get('description')}")
            elif mtype == "TurnInfo":
                event = msg.get("event")
                tx = (msg.get("transcript") or "").strip()
                if event == "EndOfTurn":
                    if tx:
                        result.transcript_parts.append(tx)
                    log("EndOfTurn", tx[:200] or "(empty)")
                elif event == "EagerEndOfTurn" and tx:
                    log("EagerEndOfTurn", tx[:120])
                elif event == "StartOfTurn":
                    log("StartOfTurn", "")
                elif event == "Update" and tx:
                    latest_partial["text"] = tx
                    log("Update", tx[:160])
                elif event == "TurnResumed":
                    log("TurnResumed", "")
            else:
                log(mtype, json.dumps(msg)[:160])

    try:
        async with websockets.connect(
            url, additional_headers=headers, max_size=10 * 1024 * 1024
        ) as ws:
            log("WS_Open", url[len(DEEPGRAM_WS):][:200])
            recv_task = asyncio.create_task(receive_loop(ws))

            # Brief beat for Connected handshake
            await asyncio.sleep(0.4)

            if pre_audio_configure:
                log("Send_Configure_PreAudio", json.dumps(pre_audio_configure)[:300])
                await ws.send(json.dumps(pre_audio_configure))
                await asyncio.sleep(0.6)

            for idx, clip in enumerate(clips):
                if idx > 0 and between_clips_configure:
                    log("Send_Configure_BetweenClips",
                        json.dumps(between_clips_configure)[:300])
                    await ws.send(json.dumps(between_clips_configure))
                    await asyncio.sleep(0.6)

                if (mid_audio_configure_at_ms and mid_audio_configure_msg
                        and idx == 0):
                    async def mid_send():
                        await asyncio.sleep(mid_audio_configure_at_ms / 1000)
                        log("Send_Configure_MidStream",
                            json.dumps(mid_audio_configure_msg)[:300])
                        await ws.send(json.dumps(mid_audio_configure_msg))

                    asyncio.create_task(mid_send())

                await stream_clip_realtime(ws, clip)
                # TTS has no breath pauses so EndOfTurn rarely fires. Wait
                # for Updates to settle, then snapshot the latest partial.
                await asyncio.sleep(2.0)
                snapshot = latest_partial["text"]
                result.final_updates.append(snapshot)
                log("Snapshot_FinalUpdate", snapshot[:240])
                # Clear so next clip starts fresh
                latest_partial["text"] = ""

            # Polite close
            try:
                await ws.send(json.dumps({"type": "CloseStream"}))
                await asyncio.sleep(0.5)
            except Exception:
                pass
            recv_task.cancel()

    except Exception as exc:
        result.error = f"{type(exc).__name__}: {exc}"
        log("Exception", result.error)

    return result


# ---------------------------------------------------------------------------
# Scoring + report
# ---------------------------------------------------------------------------


def score(transcript: str, expected: list[str]) -> dict:
    low = transcript.lower()
    hits = [t for t in expected if t.lower() in low]
    misses = [t for t in expected if t.lower() not in low]
    return {"hits": hits, "misses": misses, "score": f"{len(hits)}/{len(expected)}"}


def write_report(results: list[ModeResult], c1_len: int, c2_len: int):
    out = []
    out.append("# Deepgram Flux v2 Keyterm Probe Report\n")
    out.append(f"_Generated: {time.strftime('%Y-%m-%d %H:%M:%S')}_\n")
    out.append(f"- Model: `flux-general-en`")
    out.append(f"- Transport: raw `websockets` (SDK bypassed -- see notes)")
    out.append(f"- TTS: Google `{TTS_VOICE}` @ {TTS_SAMPLE_RATE} Hz, LINEAR16")
    out.append(f"- Clip 1: {c1_len/2/TTS_SAMPLE_RATE:.1f}s (constitutional law)")
    out.append(f"- Clip 2: {c2_len/2/TTS_SAMPLE_RATE:.1f}s (criminal law / BNS)\n")

    out.append("> Score = number of expected vocab terms transcribed correctly")
    out.append("> (case-insensitive substring match) out of total expected.\n")
    out.append("## Summary\n")
    out.append("| Mode | CfgSuccess | CfgFail | Error | Clip 1 score | Clip 2 score |")
    out.append("|------|------------|---------|-------|--------------|--------------|")
    for r in results:
        c1 = c2 = "-"
        if r.final_updates:
            c1 = score(r.final_updates[0], CLIP_1_KEYTERMS)["score"]
        if len(r.final_updates) > 1:
            expected = CLIP_2_KEYTERMS if r.name.startswith("F") else CLIP_1_KEYTERMS
            c2 = score(r.final_updates[1], expected)["score"]
        out.append(
            f"| **{r.name}** | {r.configure_success} | {r.configure_failure} | "
            f"`{r.error or '-'}` | {c1} | {c2} |"
        )
    out.append("")

    for r in results:
        out.append(f"## {r.name} -- {r.description}\n")
        if r.error:
            out.append(f"**ERROR:** `{r.error}`\n")
        out.append("**Final transcripts (snapshot of last Update before clip end):**\n")
        for i, tx in enumerate(r.final_updates):
            if r.name.startswith("F") and i == 1:
                expected = CLIP_2_KEYTERMS
            else:
                expected = CLIP_1_KEYTERMS
            s = score(tx, expected)
            out.append(f"- Clip {i+1} ({s['score']}): `{tx}`")
            out.append(f"  - Hits: {', '.join(s['hits']) or 'none'}")
            out.append(f"  - Misses: {', '.join(s['misses']) or 'none'}")
        if not r.final_updates:
            out.append("- (no transcript captured)")
        out.append("\n**Server event timeline (last 12 events):**\n")
        out.append("```")
        for ev in r.events[-12:]:
            out.append(f"  +{ev.t_ms:7.0f}ms  {ev.type:30s}  {ev.detail}")
        out.append("```\n")

    REPORT_PATH.write_text("\n".join(out))
    print(f"\nReport: {REPORT_PATH}")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


async def main():
    print("\n=== Flux v2 keyterm probe (raw WebSocket) ===\n")
    print("Synthesizing audio...")
    clip1 = synth_clip(CLIP_1_TEXT, "clip1_constitutional")
    clip2 = synth_clip(CLIP_2_TEXT, "clip2_criminal_bns")

    results: list[ModeResult] = []

    print("\n[A] baseline...")
    results.append(await run_mode(
        "A_baseline", "No keyterms, plain Flux.", [clip1]
    ))

    print("\n[B] url_kw (repeated keyterm= query params)...")
    results.append(await run_mode(
        "B_url_kw", "Keyterms via repeated `?keyterm=...` URL params.", [clip1],
        url_extra_params=[("keyterm", kt) for kt in CLIP_1_KEYTERMS],
    ))

    print("\n[C] cfg_wrapped (Configure {type, config: {keyterms}}, pre-audio)...")
    results.append(await run_mode(
        "C_cfg_wrapped",
        "Configure pre-audio, blog-post shape `{type, config: {keyterms}}`.",
        [clip1],
        pre_audio_configure={"type": "Configure", "config": {"keyterms": CLIP_1_KEYTERMS}},
    ))

    print("\n[D] cfg_flat (Configure {type, keyterms}, pre-audio)...")
    results.append(await run_mode(
        "D_cfg_flat",
        "Configure pre-audio, flat shape `{type, keyterms}` per API reference.",
        [clip1],
        pre_audio_configure={"type": "Configure", "keyterms": CLIP_1_KEYTERMS},
    ))

    print("\n[E] cfg_midair (Configure 1s mid-stream, flat shape)...")
    results.append(await run_mode(
        "E_cfg_midair",
        "Configure sent 1000ms after audio starts (flat shape).",
        [clip1],
        mid_audio_configure_at_ms=1000,
        mid_audio_configure_msg={"type": "Configure", "keyterms": CLIP_1_KEYTERMS},
    ))

    print("\n[F] cfg_swap (dynamic per-question swap, flat shape)...")
    results.append(await run_mode(
        "F_cfg_swap",
        "Clip 1 with set-1 keyterms; Configure between clips replaces with set-2 for clip 2.",
        [clip1, clip2],
        pre_audio_configure={"type": "Configure", "keyterms": CLIP_1_KEYTERMS},
        between_clips_configure={"type": "Configure", "keyterms": CLIP_2_KEYTERMS},
    ))

    write_report(results, len(clip1), len(clip2))

    print("\n=== Done ===")
    for r in results:
        print(f"\n  {r.name}: cfg_ok={r.configure_success} cfg_fail={r.configure_failure} "
              f"err={r.error or '-'}")
        for i, t in enumerate(r.final_updates):
            expected = (CLIP_2_KEYTERMS if r.name.startswith("F") and i == 1
                        else CLIP_1_KEYTERMS)
            s = score(t, expected)
            print(f"    clip{i+1} [{s['score']}]: {t}")


if __name__ == "__main__":
    asyncio.run(main())
