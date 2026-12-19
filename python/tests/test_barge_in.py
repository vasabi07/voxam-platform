"""Barge-in: what stops the agent mid-sentence (lib/tts_queue.py). Offline, no audio."""
import pytest

from lib.tts_queue import InterruptionIntent, TTSQueue, TurnMetadata, classify_with_prosody


async def _speak(text: str) -> float:
    return 0.0


def _speaking_queue() -> TTSQueue:
    q = TTSQueue(_speak)
    q.is_speaking = True
    return q


# All longer than the 10-character partial threshold, so they reach interrupt_on_speech.
@pytest.mark.parametrize("said", ["sounds good", "that's fine", "Okay, alright."])
def test_acknowledgement_does_not_stop_speech(said):
    q = _speaking_queue()
    assert q.interrupt_on_speech(said) is False
    assert not q.cancel_event.is_set()
    assert not q.speech_interrupted


@pytest.mark.parametrize("said", ["wait a moment", "I think the answer is B", "sounds good but why"])
def test_other_speech_stops_it(said):
    q = _speaking_queue()
    assert q.interrupt_on_speech(said) is True
    assert q.cancel_event.is_set()
    assert q.speech_interrupted


def test_nothing_to_stop_when_silent():
    q = TTSQueue(_speak)
    assert q.interrupt_on_speech("I think the answer is B") is False
    assert not q.speech_interrupted


@pytest.mark.parametrize("said", ["Mm-hmm.", "mm-hm", "Uh-huh.", "Mhmm."])
def test_hyphenated_backchannel_is_an_acknowledgement(said):
    meta = TurnMetadata(duration_ms=500, word_count=1)
    assert classify_with_prosody(said, meta) == InterruptionIntent.ACKNOWLEDGMENT


@pytest.mark.parametrize("said", ["stop", "Wait.", "hold on", "no, stop please", "wait wait wait"])
def test_a_bare_stop_is_a_cancel(said):
    meta = TurnMetadata(duration_ms=900, word_count=len(said.split()))
    assert classify_with_prosody(said, meta) == InterruptionIntent.CANCEL


@pytest.mark.parametrize("said", ["I don't know", "skip this question", "wait, is it option B",
                                  "no, I think it is C"])
def test_an_answer_with_a_stop_word_is_processed(said):
    meta = TurnMetadata(duration_ms=1400, word_count=len(said.split()))
    assert classify_with_prosody(said, meta) == InterruptionIntent.NEW_INPUT
