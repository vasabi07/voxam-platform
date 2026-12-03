# 0033 - Examiner probes: the model writes its coverage check first; code acts on it lightly

- **Status:** Proposed (implemented on the branch, measured by replay; awaiting review)
- **Date:** 2026-12-03
- **Area:** voice exam agent

## Context
The live exam eval (3 Dec, `docs/topics/voice_exam_agent_eval_report.html`) found the examiner's follow-up questions
were the weak part: under a written rubric (`python/evals/exam/rubric.md`), only 20 of 54 probes about the answer were
targeted on the code of 2 Dec (37%); 18 handed the student the answer (leading), 6 re-asked what the student had said
(redundant), 7 referred to things that were not there. Most of these came from our own instructions: the prompt's
template "You mentioned X, what about Y?" (Y a missing key point), a guardrail that let a key point through if it was
phrased as a question, a rule that a workspace answer needs two probes before moving on, stock CLAT probes that assume
facts ("the earlier approach", "the government", "two sides"), and no record of which key points the student had given.

Constraint from the product owner: this is a voice AI examination, not a code-driven quiz. Keep the model in charge of
what to ask; do not script the conversation.

## Options considered
| Option | What we saw | Verdict |
|---|---|---|
| A. Prompt only: a "how to probe" section (situation not answer, consequence for a wrong idea, no either/or, no restating), CLAT steering by pointing at a part of the passage, rewritten CLAT examples, workspace minimum 1 probe | Replay v1: 34/64 targeted (53%); redundant unchanged; two new "let's move on" without moving | Kept, not enough alone |
| B. A + the model writes a hidden `[CHECK covered= missing= wrong=]` line first; a net asks for one rephrase when a probe contains 2+ distinctive words of a key point the model itself marked missing | v2: 32/57 (56%); v3 with C: 31/49 (63%) | Kept |
| C. B + when the model's own check says the answer is complete (and it is not a bare letter) on remember/understand/apply, move on instead of probing; analyze/evaluate get one step-further question. Workspace analyze/evaluate cap 3 → 2 | Redundant probes on complete answers stopped being asked (the check line showed the model knew they were complete) | Kept |
| D. C + a check that a "the passage says X" claim is really in the passage (rephrase once, then a neutral pointer); skip requests honoured at any time; "let's move on" without the tool becomes a real move-on; a move-on reply keeps no question | v4: 28/50 (56%), v5: 36/48 (75%); move-on decisions 54 right, 0 follow-up-plus-next-question, 0 missed | Kept |
| E. Force a structured JSON reply (fields, then the probe) | Would fight the tool-calling reply and script the turn | Rejected for now |
| F. A bigger or newer model | Not tried: gpt-4.1 and gpt-4.1-mini retire on 14 Jan 2027; luna was rejected (ADR 0024); needs a choice | Open: the next lever |

## Decision
Proposed: D. The model still decides what to ask and when to move on; it now writes down its coverage judgment first,
and code only (1) makes the action match that judgment (complete answer → move on; "move on" said → move on), (2) asks
once for a rephrase when a probe states a missing key point or invents passage content, and (3) honours skip requests.

## Consequences
- Probe quality on the replay set: 37% targeted → 56% to 75% across the last three passes (one pass varies by about
  ±5 points, and the model at temperature 0 is not deterministic). Leading 33% → 10-20%. The 80% target is not met
  reliably.
- Latency: median graph time unchanged (1.32-1.34 s); about 1 turn in 12 makes a second call (+1.2 s) for a rephrase.
- What is left: the strong student is still asked about points they gave when the model misjudges coverage (the key
  points often restate the question); stuck students still get narrowed on the second probe; one pass said "Not quite"
  to a correct bare letter. Two "wrong" probes are caused by data (a question that asks about images that are not shown,
  a wrong answer key), not the examiner.
- Revisit with option F (model comparison on the same replay set) and key-point quality at question generation.

## Evidence
- Replay harness: `python/evals/exam/replay.py` (each graded turn re-run from its saved checkpoint), grading view
  `grade_view.py`, rubric `rubric.md`, scores `score.py`; passes `results/replay_{baseline,v1..v5}.jsonl` and
  `results/grades_replay_*.json`.
- Code: `agents/exam_agent.py` (`PROBE_CRAFT`, `split_check`, `probe_names_missing_point`, `false_passage_claim`,
  `answer_complete`, the advance guard), `agents/rules/clat_legal_reasoning.md`, `agents/rules/exam_conduct.md`.
