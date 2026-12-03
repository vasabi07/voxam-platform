# 0034 - Examiner context: current question only, passage every turn, no summary; gpt-6-luna; planner off

- **Status:** Proposed (implemented on the branch, measured by replay and one live eval on the NYC server; awaiting review)
- **Date:** 2026-12-03
- **Area:** voice exam agent

## Context
After ADR 0033 the probes were better (replay v5: 75% targeted), but the prompt the examiner got each turn was still
the one built up over a year: a running summary of the exam, the last N messages across questions, Tier 1 conduct rules
and a CLAT probing block that repeated the decision rules in other words, and no passage text for CLAT (the model
was told "the passage is on the student's screen" and then asked about it from memory). The context dump
(`python/evals/exam/context_dump.py`) showed the model reading earlier questions' answers as if they were about the
current one, and inventing passage content.

gpt-4.1-mini retires on 14 Jan 2027; OpenAI names gpt-6-luna as its replacement. Cerebras gpt-oss-120b is the fast
option. The product owner also asked for a background planner, provided its result is always back before the fast
model's next turn ("strict check"), and asked that the grading not be too strict: a probe that uses a word from the
question or options ("cued") is acceptable, because the grader reads the whole transcript.

## Options considered
All replays re-run the same graded turns of the five live exams from their saved checkpoints
(`python/evals/exam/replay.py`), graded by Claude by reading under rubric 2 (`python/evals/exam/rubric.md`;
good = targeted + cued).

| Option | What we saw | Verdict |
|---|---|---|
| Baseline (2 Dec code, gpt-4.1-mini) | 44% good | Replaced |
| Context rebuild, gpt-4.1-mini: base prompt + one mode part with the decision rules in order; window = the current question's messages only; CLAT passage text in every turn; no running summary in the prompt; `[EXAM STATE]` with minutes left; hidden check line; code answers time questions | 73% good, examiner call median 1.37 s | Kept (the rebuild) |
| Rebuild + gpt-6-luna (reasoning none) | 81% good, median 1.52 s | **Chosen** |
| Rebuild + Cerebras gpt-oss-120b | 69% good, median 0.83 s; leaks its reasoning ("We need to..."), writes tool calls as text, once probed and advanced in one reply | Backup only |
| CLAT window = whole passage (all its questions) instead of the current question | luna 85% against 95% for per-question on the CLAT turns | Rejected |
| Background planner (gpt-6-luna, reasoning low) writes a probe plan after each reply; the next turn waits at most 0.5 s for it, then cancels it | luna 78%, oss 67%: no gain; planner median 3.3-3.5 s, p90 4.6 s, so it would often miss a quick student reply anyway | Built, off by default (`EXAM_PLANNER=1`) |
| Running summary after the reply vs off | Nothing reads it any more (the examiner prompt dropped it; the correction agent reads the transcript) | Off (`EXAM_RUNNING_SUMMARY=1` to bring it back) |

Final check, live on the DigitalOcean NYC2 server (same region as OpenAI, LiveKit and Deepgram), gpt-6-luna, planner
off, Claude playing the same five students (`python/evals/exam/personas.md`): **34 of 42 probes good (81%)**, the same
as the replay. Examiner call median 1.12 s, p90 1.58 s; whole graph turn median 1.26 s.

## Decision
The examiner gets: the base prompt and one mode part, the current question block (with lettered options, key points,
the passage text for CLAT), the messages of the current question only, and an `[EXAM STATE]` line. No running summary.
The model is gpt-6-luna (`EXAM_LLM`), Cerebras gpt-oss-120b as the backup. The planner stays in the code, off.
The correction agent gives half credit for a point the student reached after a cue and none for a point the examiner
stated (rubric 2's view, applied to the report).

## Consequences
- luna is about 0.15 s slower per turn than gpt-4.1-mini; the gain is 8 points of good probes, and it is the model
  that will still exist after January.
- The window holds no earlier question, so the examiner cannot refer back across questions. Nothing in the rules
  needs it; the correction agent sees everything.
- Fixed during the server eval (all small, with tests): luna called the advance tool on the greeting (code drops it);
  "let's move on" on the last question became the closing line; a reply to a time question, a go-back request or a
  request for a definition or hint no longer uses up a probe (a bare "B" after "how much time is left?" was advanced
  without asking why); the running summary is really off (with `EXAM_SUMMARY_AFTER_REPLY=0` it had moved back inside
  the turn, and 4 of 105 turns waited 1.7-2.7 s for it).
- Fixed on 4 Dec: on CLAT, gpt-6-luna moved three wrong picks on in silence (reason "partial", a probe still left;
  analyze/evaluate questions with cap 2). The advance node now refuses that once per question when the student's
  current pick is not the key and no "Not quite" has been said, and tells the model to give "Not quite" and a pointer.
  Replay of the three turns: all three now get feedback; one pointer names the deciding principle (leading). Costs one
  extra model call on those turns.
- Still open: the examiner refused to repeat the passage once although the rules allow it. It asked about images on a question whose figure is not shown.
- Revisit when a faster model of luna's quality is offered, or if the planner can be made to finish in under 1 s.

## Evidence
- Code: `python/agents/exam_agent.py` (`EXAMINER_BASE`, `build_question_context`, `current_question_window`,
  `plan_after_reply`, `_LOGISTICS_RE`, `SUMMARY_ENABLED`, `student_choice`, the CLAT wrong-pick guard in `advance_question`), `python/agents/realtime_exam.py` (planner wait),
  `python/agents/correction_agent.py`.
- Harnesses: `python/evals/exam/replay.py`, `live.py`, `score.py`, `context_dump.py`, `grade_sessions.py`.
- Grades: `python/evals/exam/results/grades2_replay_{baseline,c2_mini,c2_luna,c2_oss,p_luna,p_oss,server_final}.json`;
  server transcripts in `python/evals/exam/results/server_final/`.
- Report: `docs/topics/voice_exam_agent_eval_report.html`.
