# The correction agent: Dec 2025 → Oct 2026

How the end-of-exam report went from "ask an LLM to grade everything" to
"compute every number in code, let the LLM explain". Sources: 16 commits on
`correction_agent.py` and `tasks/correction.py`, the voice issues log
(#2, #3, #19, #20), two saved reports (the Mar 13 local test, the Apr 7
beta rerun), the May text-exam plan and the October fixes. Decision:
`docs/decisions/0011-deterministic-scoring-llm-feedback.md`.

## TL;DR
- **v0 (Dec 2025):** one prompt to Kimi-K2-Thinking (DeepInfra). The LLM
  extracted answers from the transcript, scored them, *and* computed every
  aggregate (total, Bloom, difficulty). Untested levels showed as **0%**. A
  parse failure saved a **fake 0% report** as if real, and that behaviour
  survived **ten months**.
- **April beta:** the first real session scored **100/100**. It didn't
  deserve it. Rescored with blended rubric + code-recomputed totals:
  **57.5/100**. The rerun file itself still showed three more bugs
  (1-based numbering, a hidden foundation score, "4 correct" when 8 were).
- **May:** text mocks stopped faking a voice transcript. MCQs are scored
  in code; the LLM only writes feedback.
- **Oct 21:** CLAT −0.25 marks, real sections, passages sent once, explicit
  FAILED status, numbering and mastery attribution fixed, 17 unit tests.

## What it is today
A Celery task loads the paper and one of three payloads (structured text
attempts, a legacy synthesized transcript, or the voice checkpoint).
- **Text path:** MCQs scored in code (+1 / −0.25 / 0 for CLAT); all
  aggregates in code; the LLM writes qualitative feedback over a
  deterministic skeleton, and numbers from code always win.
- **Voice path:** the LLM grades each answer from the transcript (reasoning
  matters); totals, correct count, Bloom and difficulty are then
  recomputed in code.

The report is saved to Postgres (`CorrectionReport.reportJson`), then the
mastery graph is updated. On repeated failure, `ExamSession.correctionStatus = FAILED`
and the results page stops polling.

---

## 1. Timeline

### Phase 0: The LLM does everything (Dec 2025)
`c61596e`. `CORRECTION_PROMPT`: "Identify the student's answer from the
conversation, score 0.0-1.0, list key points covered/missed, calculate
the Bloom breakdown, calculate the difficulty breakdown, write strengths,
weaknesses, recommendations." Output was parsed by stripping code fences.
- `BloomBreakdown` and difficulty scores **defaulted to 0.0**, so an
  untested level rendered as a real 0%.
- On `JSONDecodeError` it returned a report with `total_score=0` and
  "Failed to generate report. Please try again." That report was then
  **saved as the student's result.**
- Before Feb 20 it had **two triggers**: `/end-exam` ran the correction
  inline (10-30 s of blocking the request), and the exam agent's cleanup
  node *also* queued one on Celery. A finished exam could be corrected
  twice.

### Phase 1: Async and connected (Feb 2026)
- `358921c` (Feb 20): **one trigger, on Celery.** `/end-exam` became the
  only entry point and idempotent (`creditsDeducted` + existing-report
  check); the exam agent only marks the session completed. No more
  blocking, double corrections or double charges.
- `148f718` (Feb 25): after the report is saved, **`update_student_mastery`**
  writes `HAS_MASTERY` / `ATTEMPTED` to Neo4j. The report became the
  student graph's only input.

### Phase 2: CLAT reports (Mar 2026)
- `2107aae` (Mar 26), for the beta:
  - a CLAT-specific prompt;
  - **per-passage breakdowns** and **per-concept results**;
  - the **student persona** (mastery snapshot from exam start) in the prompt;
  - timing per question;
  - **untested Bloom/difficulty levels nulled** ("Not tested" instead of 0%).

  But the null check looked for `basic`, while CLAT labels questions
  `foundation`, so **every CLAT report from here hid its foundation
  score** until Oct 21.
- Mar 13 local test report (`tests/exam_session_reports/clat_correction_20260313_*.json`):
  total 75, 6 of 10 correct, and `advanced_score: 0.0` with no advanced
  question in the paper (the pre-null behaviour).
- Mar 26-28 deployment bugs (issues log):
  - **#2:** the LangGraph Redis saver API changed (context manager,
    `get_tuple`, `channel_values`), so corrections failed;
  - **#3:** the report insert lacked an `id` (Prisma generates UUIDs
    client-side), so reports never saved. The **same bug class** returned
    for learn summaries and was fixed on 2026-10-22.
- The results page stopped racing the async task: a polling loop replaced
  a single fetch.

### Phase 3: The 100/100 beta report (Apr 2026)
- **April 2 beta:** the report gave the first real session **100/100**.
  The examiner had probed little (8/10 questions unprobed, see
  `01-exam-agent-and-voice.md`), and several answers were bare letters or
  speech-to-text garble ("Option eight").
- `545f933` (Apr 7):
  - a **blended rubric**: option correctness up to 0.5 plus reasoning
    quality up to 0.5 from key-point coverage. A bare correct letter caps
    at 0.5;
  - rules for garbled STT (infer the intended option from context), filler
    ("Mhmm"), skips and answer changes;
  - **totals and breakdowns recomputed in code** from per-question scores
    ("don't trust LLM aggregation").
  - **Rerun of the same session: 57.5/100** (`docs/notes/beta_correction_rerun.json`,
    `archive/scripts/rerun_beta_correction.py`).
- That rerun file still showed:
  - **`question_index` 1-10, not 0-9.** The UI rendered Q2-Q11 (issue #19).
    Fixed 2026-10-21 (`8860e89`).
  - **`basic_score: null`** on an all-foundation paper (the Mar 26 label
    bug). Fixed 2026-10-21 (`c588215`).
  - **`questions_correct: 4`** while 8 answers had the right option: the
    threshold was 0.75 (letter *and* reasoning). Fixed the same day
    (`b0d98da`, ≥ 0.5 = right option), because "4 of 10" was the headline
    number students saw.
- `d6eee48` (Apr 21): **Kimi-K2-Thinking → Kimi-K2.5** (the former was
  deprecated; issue #20 had also flagged it as slow on DeepInfra).

### Phase 4: Text mocks get their own path (May 2026, committed Oct 21)
The first CLAT text runner (May 14 bundle) reused the voice path by
**synthesizing a fake transcript** ("AGENT: Question 1 ...", "STUDENT:
Option B ..."). The May plan (`docs/clat_text_exam_plan_2026-05-15.md`,
Issue 3) named the three costs: the LLM redid trivial letter grading, the
voice prompt talked about "probing" that never happened, and the timing
and flag signals went unused. The rebuild (`d806742`):
- **`TextAttempt` records** (selected option, time, flags; optional
  behavioural fields for later);
- **deterministic MCQ scoring and aggregates before the LLM call**;
- a dedicated `CLAT_TEXT_CORRECTION_PROMPT` that asks only for qualitative output;
- a merge where code-computed numbers win.

### Phase 5: Review and hardening (Oct 21, 2026)
| Commit | Fix |
|---|---|
| `c588215` | `foundation` and `basic` share the basic bucket on both paths; CLAT **−0.25 marks** (`marks_obtained`, `max_marks`, `questions_wrong`), the penalty the mock page had always promised; marks shown on results |
| `8860e89` | 1-based indexes from the LLM normalised (both paths); mastery matched by `question_index` instead of list position (skipped questions used to credit the wrong concepts) |
| `d38f48f` | Mocks labelled `clat_mock` with a real `section` per result (they were all "legal reasoning"); **each passage sent once** instead of twice per question (about 10× per passage on a 120-question mock) |
| `be490f3` | **No more fake 0% reports**: unparseable output raises, Celery retries, then `correctionStatus = FAILED`; a failed save fails the task instead of letting cleanup delete the inputs; the results page stops polling on FAILED |
| `3d82a79`, `6939354` | Cleanup no longer deletes the shared CLAT question paper (it ended other students' exams); the right progress key is deleted |

17 offline unit tests (`tests/agents/test_correction_scoring.py`, LLM stubbed).

---

## 2. v0 vs now

| | v0 (Dec 2025) | Now (Oct 2026) |
|---|---|---|
| Who computes numbers | LLM | Code (text: everything; voice: aggregates from per-question scores) |
| Voice scoring | 0-1, LLM's judgement | Blended rubric: option ≤ 0.5 + reasoning ≤ 0.5; garble and filler rules |
| Text mocks | n/a (later: fake transcript) | Structured attempts; +1 / −0.25 / 0 in code; LLM writes feedback only |
| Untested levels | 0% | `null` ("Not tested"), with foundation = basic |
| Numbering | LLM's choice (1-based) | Normalised to 0-based on both paths |
| CLAT structure | none | Passage and concept breakdowns, sections, marks |
| Context | full questions JSON + transcript | + student persona, timing; passages sent once |
| Failure | Fake 0% report saved | Raise → retry → `FAILED` status shown to the student |
| Runs | Inline in `/end-exam` *and* queued by the agent (possible double run) | One idempotent trigger; Celery task with retries |
| Feeds | Nothing | Mastery graph (`HAS_MASTERY`, `ATTEMPTED`) |
| Model | Kimi-K2-Thinking (DeepInfra) | Kimi-K2.5 (DeepInfra) |
| Tests | `__main__` example | 17 unit tests + beta rerun script |

## 3. Measured
| Measurement | Value | Source |
|---|---|---|
| First beta session, original report | **100/100** | `545f933` message |
| Same session, blended rubric + recomputed totals | **57.5/100** | `docs/notes/beta_correction_rerun.json` |
| "Correct" count shown, before / after the threshold fix | **4 → 8** of 10 (8 answers had the right option) | rerun file, `b0d98da` |
| Prompt size on a 120-question mock | each passage about 10× → 1× | `d38f48f` |
| Correction latency | **not measured.** Only "slow on DeepInfra" (#20) and "10-30 s blocking" before Celery. `processing_time` is recorded in every report now, so it can be measured from saved reports once the stack runs | - |

## 4. Patterns worth remembering
1. **LLMs are bad accountants.** The 100/100 came from trusting the model's
   own aggregate; the fix was to never ask for numbers you can compute.
2. **A failure that looks like a result is worse than an error.** The fake
   0% report lived ten months because nothing distinguished it from a bad
   exam.
3. **Label vocabularies drift.** `basic` vs `foundation` silently hid a
   score for seven months; one mapping function and a test fixed it.
4. **The headline number is product, not just data.** "4 of 10 correct"
   was arithmetically consistent with the rubric and still wrong for
   students. The threshold change was a product decision.
5. **Don't fake one interface to reuse another.** The synthesized
   transcript made text mocks look like voice exams to the LLM, costing
   tokens and throwing away the signals the text runner had.

## 5. Still weak
- The voice path still lets the LLM grade MCQ picks; they could be scored
  in code from `answer_registered` (review A4 #9).
- Misconceptions are free text inside `feedback`, not a structured field
  (A4 #10; needed for the brain, decision 0018).
- Mock reports never see the student's history (no persona in the text
  payload; A5 #15).
- JSON is parsed by stripping code fences, not structured output (A4 #2).

## 6. Interview talking points
- "The first beta report said 100/100. The real number was 57.5. Here's
  why LLMs shouldn't do your arithmetic."
- "The same rerun file exposed three more bugs: numbering, a hidden score,
  and a 'correct' count that was right by the rubric but wrong for users."
- "For text mocks I stopped faking a transcript and scored in code; the
  LLM only explains."
- "A parse failure used to save a fake 0% report for ten months. Now it's
  an explicit FAILED state the student sees."
