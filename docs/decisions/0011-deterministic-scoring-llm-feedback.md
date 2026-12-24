# 0011 - Score in code, let the LLM write feedback

- **Status:** Accepted
- **Date:** 2026-04-07 (voice aggregates recomputed) → 2026-10-21 (text path, marks, FAILED status)
- **Area:** correction / reports

## Context
After every exam, a report gives scores (overall, per section, Bloom,
difficulty), per-question feedback and study advice. In the April beta,
the LLM grader produced **100/100 for a session that didn't deserve it**:
its aggregates didn't match its own per-question scores. Text mocks made it
worse, because the LLM was "grading" a synthesized transcript of letter
picks it could just check.

## Options considered
| Option | Verdict |
|---|---|
| LLM grades everything | Rejected: inconsistent aggregates, slow and expensive on 120-question mocks |
| **Code computes every number; the LLM writes qualitative output that is merged over a deterministic skeleton** | **Chosen** |

## Decision
- **Text mocks:** MCQs are scored server-side against `correct_answer`
  (CLAT marking: +1 / -0.25 / 0 for skipped). Aggregates, sections, Bloom
  and difficulty are computed in code. The LLM gets compact attempts
  (each passage sent once) and writes feedback, strengths, weaknesses and
  recommendations. On merge, **numbers from code always win**.
- **Voice:** the LLM grades each answer from the transcript (reasoning
  matters there), then totals, `questions_correct`, Bloom and difficulty
  are **recomputed in code** from the per-question scores.
- **Failure is explicit:** an unparseable LLM response raises, the Celery
  task retries, then `ExamSession.correctionStatus = FAILED`. No more
  saving a "Failed to generate report" row as a real 0%.
- Model: Kimi-K2.5 on DeepInfra (16k output budget for CLAT reports).

## Consequences
- Reports are consistent and testable offline (17 unit tests, LLM stubbed).
- Next steps (review A4 #9-#10): score voice MCQ picks in code too
  (the pick is already captured as `answer_registered`), and add a
  structured `misconception` field per question for the brain (0018).

## Evidence
`python/agents/correction_agent.py` (`_compute_text_attempt_scores`,
`_seed_text_report_from_attempts`, `_difficulty_scores`), `python/tasks/correction.py`,
`python/tests/agents/test_correction_scoring.py`, `docs/clat_text_exam_plan_2026-05-15.md`,
commits `797fa15`, `cf21c1d`, `4d21e21`, `9f23335`.
