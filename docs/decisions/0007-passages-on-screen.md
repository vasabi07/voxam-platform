# 0007 - Passages are read on screen, not spoken

- **Status:** Accepted
- **Date:** 2026-03-26
- **Area:** voice exam UX

## Context
CLAT questions hang off reading passages of 300-500 words. The first build
read each passage aloud through TTS, sentence by sentence.

## Options considered
| Option | What we saw | Verdict |
|---|---|---|
| Speak the full passage | 15-18 TTS chunks, **60-90 s per passage**, while the student already had it on screen; any interruption broke the reading | Rejected |
| **Show the passage, speak a one-line intro, wait for "ready"** | Student reads at their own pace; the examiner's voice time goes to probing | **Chosen** |

## Decision
On a new passage, the agent sends the passage over the data channel to the
reading pane, says "Here's a passage from ... Take a look and let me know
when you're ready", and waits (`waiting_for_passage_ack`). The question
follows on the student's acknowledgement. Each question carries a curated
`passage_highlight` that the UI marks in the passage.

## Consequences
- Voice is for reasoning, not dictation, which keeps the product's claim
  ("voice tests understanding") honest.
- An acknowledgement spoken while the agent was still talking used to
  crash the turn (`config` used before assignment); fixed in `6276888`.

## Evidence
`docs/voice_pipeline_issues_log.md` #4, `python/agents/realtime_exam.py`
(passage transition branch), `nextjs/app/exam/page.tsx` (reading pane),
`nextjs/app/exam/_passage-highlight.tsx`.
