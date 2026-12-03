"""One real voice exam through LiveKit Cloud with a bot student, to check the whole pipeline and the data channel.

Runs inside the API container (needs LiveKit, Deepgram and Redis):
  /app/.venv/bin/python -m evals.exam.voice_run --paper physics --questions 4
  /app/.venv/bin/python -m evals.exam.voice_run --paper clat_a --questions 6 --exam-type clat_legal_reasoning

The agent is agents.realtime_exam.main() in a subprocess, as /start-exam-session spawns it (Flux STT, the exam graph,
Aura TTS). The student is this process: it joins the room, speaks lines (Aura, another voice) into a mic track, and
listens to the agent's track. The lines are fixed per question (drafted by Claude), because the point here is the
pipeline, not the probing; the probing was judged in the live text exams (evals/exam/live.py).

Recorded on one clock: every data-channel message the student's screen receives, every stretch of agent speech, when
the student spoke, and the agent's own log. The checks at the end: messages arrive in a valid order (instruction,
passage before its questions, a question card for every question, exam_complete last) and each card arrives close to
the speech it belongs to (the card is held back until the reply is ready, so it should land just before the agent
starts speaking).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
import uuid
from pathlib import Path

import httpx
import numpy as np

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[1]))
from livekit import api, rtc  # noqa: E402
from redis import Redis  # noqa: E402

E = os.environ.get
SR, FRAME = 48000, 480
VOICE_RMS = 200
LOG: list = []

LINES = {  # per question: the answer, then fillers until the agent moves on
    "physics": [
        ["The one that says V equals I times R.", "Because voltage is proportional to current, and resistance is the constant."],
        ["The electrons move randomly because of heat, so their motions cancel out and there's no net flow."],
        ["Two amps. The current is the emf over the total resistance, twelve over six."],
        ["The electrons move randomly at high speed from heat, and the field adds a small drift opposite to it. "
         "The random part cancels out, so the current comes from the drift.",
         "The drift speed is much smaller than the thermal speed."],
    ],
    "clat_a": [
        ["B. There has to be an intelligible differentia, and it has to have a rational nexus to the object of the law."],
        ["C, because vendors and restaurants serve the same children, so the classification has no rational nexus to hygiene."],
        ["B. The data would connect treating vendors differently to preventing illness."],
        ["C. Royappa said Article 14 strikes at arbitrariness, not only bad classification."],
        ["A. Charging vendors five times more needs its own reason, and hygiene doesn't explain it."],
        ["D. A manufacturer owes a duty of care to the ultimate consumer, even without a contract."],
    ],
}
FILLER = ["That's all I know about this one.", "Can we move to the next question please?"]


def tts(text):
    r = httpx.post(f"https://api.deepgram.com/v1/speak?model=aura-2-thalia-en&encoding=linear16&sample_rate={SR}&container=none",
                   headers={"Authorization": f"Token {E('DEEPGRAM_API_KEY')}"}, json={"text": text}, timeout=60)
    r.raise_for_status()
    return np.frombuffer(r.content, dtype=np.int16)


class Ear:
    """Agent speech as segments (start, end); a gap over 0.6 s starts a new segment."""

    def __init__(self):
        self.segments: list[list[float]] = []
        self.last_voice = 0.0

    def feed(self, frame):
        a = np.frombuffer(frame.data, dtype=np.int16)
        if a.size and np.sqrt(np.mean(a.astype(np.float32) ** 2)) > VOICE_RMS:
            now = time.time()
            if self.segments and now - self.segments[-1][1] < 0.6:
                self.segments[-1][1] = now
            else:
                self.segments.append([now, now])
            self.last_voice = now

    async def wait_reply(self, since, timeout=45.0):
        """Wait for speech after `since`, then for the agent to go quiet (log says done, or 3 s of silence)."""
        t0 = time.time()
        while not any(s[0] > since for s in self.segments):
            if time.time() - t0 > timeout:
                return None
            await asyncio.sleep(0.02)
        first = next(s[0] for s in self.segments if s[0] > since)
        while True:
            quiet = time.time() - self.last_voice
            done = any(ts > since and "Agent response complete" in ln for ts, ln in LOG)
            if (done and quiet > 0.8) or quiet > 3.0:
                return first
            await asyncio.sleep(0.05)


async def speak(src, pcm):
    for i in range(0, len(pcm), FRAME):
        chunk = pcm[i:i + FRAME]
        if len(chunk) < FRAME:
            chunk = np.pad(chunk, (0, FRAME - len(chunk)))
        f = rtc.AudioFrame.create(SR, 1, FRAME)
        np.frombuffer(f.data, dtype=np.int16)[:] = chunk
        await src.capture_frame(f)


async def silence_pump(src, speaking):
    f = rtc.AudioFrame.create(SR, 1, FRAME)
    while True:
        if not speaking.is_set():
            await src.capture_frame(f)
        else:
            await asyncio.sleep(0.01)


def check(data, segments, student, n_questions, exam_type):
    """Order and sync checks over the recorded timeline."""
    issues, sync = [], []
    types = [d["type"] for d in data]
    if not types or types[0] != "instruction":
        issues.append("first message is not the greeting instruction")
    if "exam_complete" not in types:
        issues.append("no exam_complete")
    elif types.index("exam_complete") != len(types) - 1 and any(t in ("question", "passage") for t in types[types.index("exam_complete"):]):
        issues.append("question/passage after exam_complete")
    q_cards = [d.get("question_number") for d in data if d["type"] == "question"]
    missing = [n for n in range(1, n_questions + 1) if n not in q_cards]
    if missing:
        issues.append(f"no question card for Q{missing}")
    if q_cards != sorted(q_cards):
        issues.append(f"question cards out of order: {q_cards}")
    if exam_type == "clat_legal_reasoning":
        seen_passages = set()
        for d in data:
            if d["type"] == "passage":
                seen_passages.add(d.get("passage_id"))
            if d["type"] == "question" and d.get("passage_id") not in seen_passages:
                issues.append(f"Q{d.get('question_number')} card before its passage {d.get('passage_id')}")
    # each card vs the agent speech that follows it
    for d in data:
        if d["type"] in ("question", "passage", "instruction", "exam_complete"):
            nxt = next((s for s in segments if s[1] > d["t"] - 0.2), None)
            lead = round((nxt[0] - d["t"]) * 1000) if nxt else None
            sync.append({"type": d["type"], "q": d.get("question_number"), "card_to_speech_ms": lead})
            if lead is not None and lead < -1500:
                issues.append(f"{d['type']} Q{d.get('question_number')} arrived {-lead} ms after the agent started speaking")
            if lead is not None and lead > 4000:
                issues.append(f"{d['type']} Q{d.get('question_number')} arrived {lead} ms before any speech")
    return issues, sync


async def run(a):
    questions = json.load(open(HERE / "papers" / f"{a.paper}.json"))[:a.questions]
    qp_id = f"eval_voice_{a.paper}_{a.questions}"
    rds = Redis.from_url(E("REDIS_URI"), decode_responses=True)
    rds.json().set(f"qp:{qp_id}:questions", "$", questions)
    rds.set(f"qp:{qp_id}:duration", 30)
    room_name, thread_id = f"evalvoice-{uuid.uuid4().hex[:8]}", f"evalvoice_{uuid.uuid4().hex[:10]}"

    def token(identity):
        return (api.AccessToken(E("LIVEKIT_API_KEY"), E("LIVEKIT_API_SECRET")).with_identity(identity)
                .with_grants(api.VideoGrants(room_join=True, room=room_name)).to_jwt())

    (HERE / "results").mkdir(exist_ok=True)
    tag = f"voice_{a.paper}_{time.strftime('%m%d_%H%M')}"
    logf = open(HERE / "results" / f"{tag}_agent.log", "w")
    code = ("import asyncio,sys; sys.path.insert(0,'/app'); from agents.realtime_exam import main; "
            f"asyncio.run(main({room_name!r}, {token('exam-agent-eval')!r}, {qp_id!r}, {thread_id!r}, 'global', "
            f"exam_type={a.exam_type!r}))")
    agent = await asyncio.create_subprocess_exec("/app/.venv/bin/python", "-c", code, cwd="/app",
                                                 env=dict(os.environ, PYTHONUNBUFFERED="1"),
                                                 stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)

    async def read_agent():
        async for raw in agent.stdout:
            line = raw.decode(errors="ignore").rstrip("\n")
            LOG.append((time.time(), line))
            logf.write(f"{time.time():.3f}\t{line}\n"); logf.flush()
    reader = asyncio.create_task(read_agent())
    await asyncio.sleep(6)

    room, ear, data = rtc.Room(), Ear(), []
    done = asyncio.Event()

    @room.on("track_subscribed")
    def _on_track(track, pub, participant):
        if track.kind == rtc.TrackKind.KIND_AUDIO:
            async def pump():
                async for ev in rtc.AudioStream(track, sample_rate=SR, num_channels=1):
                    ear.feed(ev.frame)
            asyncio.create_task(pump())

    @room.on("data_received")
    def _on_data(d):
        try:
            m = json.loads(d.data.decode())
        except Exception:
            return
        rec = {"t": time.time(), "type": m.get("type"), "question_number": m.get("question_number"),
               "passage_id": m.get("passage_id"), "text": (m.get("text") or "")[:120],
               "options": len(m.get("options") or []), "selected_option": m.get("selected_option")}
        data.append(rec)
        print(f"   [data] {rec['type']} Q{rec['question_number']} {rec['passage_id'] or ''} {rec['text'][:70]!r}")
        if rec["type"] == "exam_complete":
            done.set()

    t_join = time.time()
    await room.connect(E("LIVEKIT_URL"), token("student-bot"))
    src = rtc.AudioSource(SR, 1)
    await room.local_participant.publish_track(rtc.LocalAudioTrack.create_audio_track("mic", src),
                                               rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE))
    speaking = asyncio.Event()
    pump_task = asyncio.create_task(silence_pump(src, speaking))
    first = await ear.wait_reply(t_join, timeout=40)
    print(f"greeting after {round((first - t_join) * 1000) if first else None} ms")

    from agents.exam_agent import get_graph
    graph = await get_graph()
    plan = {i: list(LINES[a.paper][i]) + list(FILLER) for i in range(len(questions))}
    student, pending = [], ["I'm ready."]
    flux_dead = None
    for _ in range(50):
        if done.is_set():
            break
        flux_dead = next((ts for ts, ln in LOG if "Deepgram Flux error" in ln), None)
        if flux_dead:  # the agent has no Flux reconnect; nothing the student says will be heard again
            print(f"Flux connection died at +{flux_dead - t_join:.0f} s; stopping")
            break
        st = (await graph.aget_state({"configurable": {"thread_id": thread_id}})).values or {}
        idx = st.get("current_index", 0)
        if st.get("exam_started") and st.get("current_question") is None:
            break
        if not pending:
            last_card = next((d for d in reversed(data) if d["type"] in ("passage", "question")), None)
            if last_card and last_card["type"] == "passage":
                pending = ["I'm ready."]
            else:
                pending = [plan[idx].pop(0)] if plan.get(idx) else ["Next question please."]
        line = pending.pop(0)
        pcm = tts(line)
        speaking.set()
        t_s = time.time()
        await speak(src, pcm)
        await src.wait_for_playout()
        t_e = time.time()
        speaking.clear()
        first = await ear.wait_reply(t_e, timeout=30)
        eot = next((ts for ts, ln in LOG if ts > t_s and "EndOfTurn!" in ln), None)
        heard = next((ln.split("Student said: ", 1)[1] for ts, ln in LOG if ts > t_s and "Student said: " in ln), None)
        student.append({"said": line, "q": idx + 1, "t_start": t_s, "t_end": t_e, "heard": heard,
                        "eot_ms": round((eot - t_e) * 1000) if eot else None,
                        "to_voice_ms": round((first - t_e) * 1000) if first else None})
        print(f"Q{idx + 1} said {line[:50]!r} -> heard {heard!r}; eot {student[-1]['eot_ms']} voice {student[-1]['to_voice_ms']} ms")
    await asyncio.sleep(4)
    pump_task.cancel()
    await room.disconnect()
    await asyncio.sleep(2)
    if agent.returncode is None:
        agent.terminate()
    await agent.wait()
    reader.cancel()
    logf.close()

    issues, sync = check(data, ear.segments, student, len(questions), a.exam_type)
    if flux_dead:
        issues.insert(0, f"Deepgram Flux connection died at +{flux_dead - t_join:.0f} s and was not reopened")
    out = {"paper": a.paper, "exam_type": a.exam_type, "questions": len(questions), "room": room_name,
           "thread_id": thread_id, "t_join": t_join, "data": data, "speech_segments": ear.segments,
           "student": student, "sync": sync, "issues": issues,
           "finished": "exam_complete" in [d["type"] for d in data]}
    json.dump(out, open(HERE / "results" / f"{tag}.json", "w"), indent=1)
    print("\nsync (card -> agent speech):", sync)
    print("issues:", issues or "none")
    v = sorted(s["to_voice_ms"] for s in student if s["to_voice_ms"])
    print(f"done: {len(student)} student turns, finished={out['finished']}, student-stops-to-agent-voice median "
          f"{v[len(v) // 2] if v else None} ms, results/{tag}.json")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--paper", required=True, choices=list(LINES))
    ap.add_argument("--questions", type=int, default=4)
    ap.add_argument("--exam-type", default="general", choices=["general", "clat_legal_reasoning"])
    asyncio.run(run(ap.parse_args()))
