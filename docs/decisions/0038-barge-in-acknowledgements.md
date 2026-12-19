# 0038 - Barge-in: an acknowledgement does not stop the speech

- **Status:** Accepted
- **Date:** 2026-12-14
- **Area:** voice (exam and phone agents)

## Context
Speech stops as soon as a partial transcript is longer than 10 characters. What
was said (acknowledgement, cancel, new input) was only checked after the turn
ended. "Sounds good", "that's fine" and "okay, alright" are 11 to 12 characters:
they stopped the agent, were then ignored as acknowledgements, and nothing
resumed. Found by reading the code; not reproduced in a live call.

Separately, a turn under the partial threshold ("wait", "stop") cleared the
sentence queue but not the LiveKit buffer (`queue_size_ms=5000`), so buffered
audio could keep playing.

Also, speech-to-text writes "Mm-hmm" and "Uh-huh" with a hyphen, which the
keyword match did not recognise, so they counted as a new answer.

The keyword match also counted any utterance containing "dont", "skip" or
"wait" as a cancel, so "I don't know", "skip this question" and "wait, is it
option B" were dropped. Cancel now means the whole utterance is a stop phrase.

## Options considered
| Option | What we saw | Verdict |
|---|---|---|
| Classify the partial transcript; keep talking on an acknowledgement | Uses the existing keyword classifier, under 1 ms. A longer sentence that starts "sounds good but" still stops it on a later partial | chosen |
| Raise the character threshold | Also delays real interruptions, and does not cover longer acknowledgements | rejected |
| Speak the cut reply again after ignoring the turn | Repeats words the student already heard | rejected |

## Decision
`TTSQueue.interrupt_on_speech(transcript)` does nothing for an acknowledgement and
says whether it stopped. A hyphen now counts as a word break. The exam and phone agents both pass the transcript. In
the exam agent, every stop at the end of a turn also clears the LiveKit buffer.

## Consequences
A two-word partial containing an acknowledgement word ("yes because") does not
stop the agent until the third word. To check in a live call: say "sounds good"
over the examiner (it should keep talking) and "stop" (it should go quiet at
once).

## Evidence
`python/tests/test_barge_in.py` (offline). `python/lib/tts_queue.py`,
`python/agents/realtime_exam.py`, `python/phone/twilio_handler.py`.
