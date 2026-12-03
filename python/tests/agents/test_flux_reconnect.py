"""Flux reconnect: a dropped speech-to-text connection is replaced, without losing the audio that follows.

No network: the Deepgram client and the LiveKit audio stream are fakes. Covers the three ways a drop shows up
(a failed send, Flux going silent while audio flows, a close event), keyterm replay on the new connection,
the on_reconnect hook, the retry limit, and a normal end when the student's track ends.
"""
import asyncio
import types

import numpy as np
import pytest

import agents.realtime_base as rb


def frame():
    return types.SimpleNamespace(frame=types.SimpleNamespace(sample_rate=48000, num_channels=1,
                                                             data=np.zeros(480, dtype=np.int16)))


class FakeAudioStream:
    """Yields n frames, one per tick, then ends like a closed track."""

    def __init__(self, n):
        self.left = n

    async def __anext__(self):
        if self.left <= 0:
            raise StopAsyncIteration
        self.left -= 1
        await asyncio.sleep(0)
        return frame()


class FakeConnection:
    def __init__(self, plan):
        self.plan = plan            # {"fail_after": int|None, "silent": bool, "close_after": int|None}
        self.handlers = {}
        self.sent = 0
        self.configures = []

    def on(self, ev, cb):
        self.handlers[ev] = cb

    async def start_listening(self):
        if self.plan.get("silent"):
            await asyncio.Event().wait()   # never says anything
        while True:  # Flux sends an Update about every 0.25 s, even in silence
            self.handlers[rb.EventType.MESSAGE]({"type": "TurnInfo", "event": "Update", "transcript": ""})
            await asyncio.sleep(0.01)

    async def send_media(self, b):
        if self.plan.get("fail_after") is not None and self.sent >= self.plan["fail_after"]:
            raise ConnectionError("sent 1011 (internal error) keepalive ping timeout")
        if self.plan.get("close_after") is not None and self.sent == self.plan["close_after"]:
            self.handlers[rb.EventType.CLOSE](None)
        self.sent += 1

    async def send_configure(self, cfg):
        self.configures.append(cfg["keyterms"])


class FakeClient:
    """Each connect() hands out the next planned connection."""
    plans: list = []
    made: list = []

    def __init__(self, api_key=None):
        pass

    @property
    def listen(self):
        client = self

        class _Ctx:
            async def __aenter__(self_inner):
                conn = FakeConnection(FakeClient.plans.pop(0) if FakeClient.plans else {})
                FakeClient.made.append(conn)
                return conn

            async def __aexit__(self_inner, *a):
                return False

        return types.SimpleNamespace(v2=types.SimpleNamespace(connect=lambda **kw: _Ctx()))


@pytest.fixture
def fakes(monkeypatch):
    FakeClient.plans, FakeClient.made = [], []
    monkeypatch.setattr(rb, "AsyncDeepgramClient", FakeClient)
    monkeypatch.setattr(asyncio, "sleep", _fast_sleep(asyncio.sleep))
    return FakeClient


def _fast_sleep(real):
    async def sleep(t, *a, **k):  # backoff and fake Flux timing run instantly; keep the event loop turning
        return await real(0 if t >= 0.5 else t)
    return sleep


def stream_of(monkeypatch, n):
    import livekit.rtc as lk_rtc
    monkeypatch.setattr(lk_rtc, "AudioStream", lambda track: FakeAudioStream(n))


async def run(n_frames, monkeypatch, keyterms=None, **kw):
    stream_of(monkeypatch, n_frames)
    calls = []

    async def on_reconnect():
        calls.append(1)

    q = None
    if keyterms:
        q = asyncio.Queue()
        await q.put(keyterms)
    track = types.SimpleNamespace(kind="audio", sid="TR_test")

    async def eot(*a):
        pass
    await asyncio.wait_for(rb.create_stt_handler_with_prosody(track, eot, keyterm_queue=q, on_reconnect=on_reconnect, **kw),
                           timeout=10)
    return calls


async def test_failed_send_reconnects_and_keeps_sending(fakes, monkeypatch):
    fakes.plans = [{"fail_after": 50}, {}]
    calls = await run(200, monkeypatch)
    first, second = fakes.made
    assert first.sent == 50
    assert second.sent == 149          # the frame that failed is dropped; every later frame reaches Flux
    assert calls == [1]


async def test_silent_flux_is_treated_as_dead(fakes, monkeypatch):
    monkeypatch.setattr(rb, "FLUX_STALL_SECONDS", 0.05)
    fakes.plans = [{"silent": True}, {}]
    stream_of(monkeypatch, 0)

    class SlowStream(FakeAudioStream):
        async def __anext__(self):
            if self.left <= 0:
                raise StopAsyncIteration
            self.left -= 1
            await asyncio.sleep(0.002)   # real time, so the watchdog sees the silence
            return frame()

    import livekit.rtc as lk_rtc
    monkeypatch.setattr(lk_rtc, "AudioStream", lambda track: SlowStream(400))
    track = types.SimpleNamespace(kind="audio", sid="TR_test")

    async def eot(*a):
        pass
    await asyncio.wait_for(rb.create_stt_handler_with_prosody(track, eot), timeout=10)
    assert len(fakes.made) == 2
    assert fakes.made[0].sent < 400 and fakes.made[1].sent > 0


async def test_close_event_reconnects(fakes, monkeypatch):
    fakes.plans = [{"close_after": 20}, {}]
    calls = await run(100, monkeypatch)
    assert len(fakes.made) == 2 and calls == [1]


async def test_keyterms_are_replayed_on_the_new_connection(fakes, monkeypatch):
    fakes.plans = [{"fail_after": 30}, {}]
    await run(100, monkeypatch, keyterms=["drift velocity", "emf"])
    first, second = fakes.made
    assert first.configures == [["drift velocity", "emf"]]
    assert second.configures[0] == ["drift velocity", "emf"]


async def test_gives_up_after_the_limit(fakes, monkeypatch):
    monkeypatch.setattr(rb, "FLUX_MAX_RECONNECTS", 2)
    fakes.plans = [{"fail_after": 0}] * 5
    await run(100, monkeypatch)
    assert len(fakes.made) == 3        # the first connection and two reconnects, then it stops


async def test_normal_end_does_not_reconnect(fakes, monkeypatch):
    fakes.plans = [{}]
    calls = await run(60, monkeypatch)
    assert len(fakes.made) == 1 and fakes.made[0].sent == 60 and calls == []
