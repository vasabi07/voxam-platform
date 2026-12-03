"""Deepgram Flux against Nova-3 on the same clips, streamed in real time. Deepgram only (no OpenAI, no LiveKit).

For each clip (silence, speech, silence) and each engine, taking turns so both see the same network:
  start_lag   speech start -> the engine first says someone is talking (Flux StartOfTurn; Nova-3 first interim text)
  end_lag     speech end -> the engine says the turn is over (Flux EndOfTurn; Nova-3 speech_final, and UtteranceEnd)
  words       what it heard

Engines:
  flux-0.85   flux-general-en, eot_threshold 0.85 (the app's default)
  flux-0.7    flux-general-en, eot_threshold 0.7
  nova3       nova-3 on /v1/listen, interim_results, endpointing 300 ms, utterance_end_ms 1000, vad_events

  python -m evals.voice.stt_latency_probe [--rounds 3] [--label now]
Runs inside the API container (DEEPGRAM_API_KEY). Clips are Aura voices, cached under evals/voice/clips/.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import statistics as st
import time
from pathlib import Path
from urllib.parse import urlencode

import httpx
import numpy as np
import websockets

HERE = Path(__file__).parent
KEY = os.environ["DEEPGRAM_API_KEY"].strip()
SR, FRAME = 48000, 480
CLIPS = HERE / "clips"
CLIPS.mkdir(exist_ok=True)
OUT = HERE / "results" / "stt_latency_probe.jsonl"
OUT.parent.mkdir(exist_ok=True)

LINES = [
    ("The electrons move randomly because of heat, so their motions cancel out and there's no net flow.", "aura-2-thalia-en"),
    ("B. There has to be an intelligible differentia, and it has to have a rational nexus to the object of the law.", "aura-2-orion-en"),
    ("I'm ready.", "aura-2-thalia-en"),
    ("Two amps. The current is the emf over the total resistance, twelve over six.", "aura-2-luna-en"),
    ("Hmm, I think it's C, because the hygiene reason applies to both of them, so the classification doesn't hold.", "aura-2-orion-en"),
]

ENGINES = {
    "flux-0.85": ("wss://api.deepgram.com/v2/listen", {"model": "flux-general-en", "encoding": "linear16",
                                                         "sample_rate": str(SR), "eot_threshold": "0.85", "eot_timeout_ms": "5000"}),
    "flux-0.7": ("wss://api.deepgram.com/v2/listen", {"model": "flux-general-en", "encoding": "linear16",
                                                       "sample_rate": str(SR), "eot_threshold": "0.7", "eot_timeout_ms": "5000"}),
    "nova3": ("wss://api.deepgram.com/v1/listen", {"model": "nova-3", "encoding": "linear16", "sample_rate": str(SR),
                                                   "channels": "1", "interim_results": "true", "endpointing": "300",
                                                   "utterance_end_ms": "1000", "vad_events": "true", "smart_format": "true"}),
}


def clip(i):
    path = CLIPS / f"line{i}.pcm"
    if not path.exists():
        text, voice = LINES[i]
        r = httpx.post(f"https://api.deepgram.com/v1/speak?model={voice}&encoding=linear16&sample_rate={SR}&container=none",
                       headers={"Authorization": f"Token {KEY}"}, json={"text": text}, timeout=60)
        r.raise_for_status()
        path.write_bytes(r.content)
    return np.frombuffer(path.read_bytes(), dtype=np.int16)


async def run(engine, pcm):
    url, params = ENGINES[engine]
    lead, tail = 1.5, 6.0
    audio = np.concatenate([np.zeros(int(SR * lead), np.int16), pcm, np.zeros(int(SR * tail), np.int16)])
    speech_start, speech_end = lead, lead + len(pcm) / SR
    t_conn = time.time()
    async with websockets.connect(url + "?" + urlencode(params), additional_headers={"Authorization": f"Token {KEY}"},
                                  open_timeout=15) as ws:
        connect_ms = round((time.time() - t_conn) * 1000)
        t0 = time.time()
        res = {"engine": engine, "connect_ms": connect_ms, "start": None, "end": None, "utt_end": None, "words": ""}
        finals = []

        async def rx():
            async for m in ws:
                if not isinstance(m, str):
                    continue
                d = json.loads(m)
                now = time.time() - t0
                if engine.startswith("flux"):
                    ev = d.get("event")
                    if ev == "StartOfTurn" and res["start"] is None:
                        res["start"] = now
                    if ev == "EndOfTurn" and res["end"] is None:
                        res["end"] = now
                        res["words"] = d.get("transcript", "")
                else:
                    if d.get("type") == "Results":
                        alt = (d.get("channel", {}).get("alternatives") or [{}])[0]
                        if alt.get("transcript") and res["start"] is None:
                            res["start"] = now
                        if d.get("is_final") and alt.get("transcript"):
                            finals.append(alt["transcript"])
                        if d.get("speech_final") and res["end"] is None and finals:
                            res["end"] = now
                    if d.get("type") == "UtteranceEnd" and res["utt_end"] is None:
                        res["utt_end"] = now

        task = asyncio.create_task(rx())
        t_send = time.perf_counter()
        for k, i in enumerate(range(0, len(audio), FRAME)):
            await ws.send(audio[i:i + FRAME].tobytes())
            # real time against a fixed clock, so send overhead does not accumulate
            delay = t_send + (k + 1) * 0.01 - time.perf_counter()
            if delay > 0:
                await asyncio.sleep(delay)
        await asyncio.sleep(1.0)
        task.cancel()
        if not engine.startswith("flux"):
            res["words"] = " ".join(finals)
    out = {"engine": engine, "connect_ms": res["connect_ms"],
           "start_lag_ms": round((res["start"] - speech_start) * 1000) if res["start"] else None,
           "end_lag_ms": round((res["end"] - speech_end) * 1000) if res["end"] else None,
           "utt_end_lag_ms": round((res["utt_end"] - speech_end) * 1000) if res["utt_end"] else None,
           "words": res["words"]}
    return out


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rounds", type=int, default=3)
    ap.add_argument("--label", default=time.strftime("%H%M"))
    ap.add_argument("--engines", default=",".join(ENGINES))
    a = ap.parse_args()
    engines = a.engines.split(",")
    rows = []
    with open(OUT, "a") as f:
        for r in range(a.rounds):
            for i in range(len(LINES)):
                pcm = clip(i)
                order = engines if (r + i) % 2 == 0 else list(reversed(engines))
                for e in order:
                    try:
                        row = await run(e, pcm)
                    except Exception as ex:
                        row = {"engine": e, "error": str(ex)[:120]}
                    row.update({"label": a.label, "round": r, "clip": i, "at": time.time()})
                    rows.append(row)
                    f.write(json.dumps(row) + "\n")
                    f.flush()
                    print(f"r{r} clip{i} {e:9s} start {row.get('start_lag_ms')} end {row.get('end_lag_ms')} "
                          f"utt_end {row.get('utt_end_lag_ms')} conn {row.get('connect_ms')}  {str(row.get('words', row.get('error')))[:60]!r}", flush=True)
    for e in engines:
        ends = [x["end_lag_ms"] for x in rows if x["engine"] == e and x.get("end_lag_ms") is not None]
        starts = [x["start_lag_ms"] for x in rows if x["engine"] == e and x.get("start_lag_ms") is not None]
        if ends:
            print(f"{a.label} {e:9s} end-of-turn after speech: median {st.median(ends)} ms, max {max(ends)} | "
                  f"noticed speech after start: median {st.median(starts) if starts else None} ms | n={len(ends)}")


if __name__ == "__main__":
    asyncio.run(main())
