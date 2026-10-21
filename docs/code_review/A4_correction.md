# A4 - `python/agents/correction_agent.py` + `python/tasks/correction.py`

Reviewed 2026-10-21. Most of the bugs found here were fixed today, on
`portfolio/backend-fixes`.

## What it is
A Celery task loads the QP (Redis, falling back to Postgres) and one of
three payloads: structured text attempts, a legacy synthesized transcript,
or the voice checkpoint. It runs the correction agent, saves a
`CorrectionReport` row, cleans up Redis and updates the mastery graph.
- **Text path:** MCQs are scored server-side; the LLM (Kimi-K2.5 on
  DeepInfra) writes only qualitative feedback, merged over the
  deterministic numbers.
- **Voice path:** the LLM grades from the transcript; aggregates are then
  recomputed from per-question scores.

## Fixed today
| Commit | Fix |
|---|---|
| `c588215` | `foundation` vs `basic` difficulty buckets (CLAT voice always nulled `basic_score`); CLAT −0.25 marks (`marks_obtained`, `max_marks`, `questions_wrong`) shown on the results page. |
| `8860e89` | 1-based `question_index` from the LLM normalised on both paths (beta #19); mastery matched by index, not position. |
| `d38f48f` | Mocks are `clat_mock` with a real `section` per result; each passage is sent to the LLM once instead of about 10 times. |
| `be490f3` | No more fake "Failed to generate report" 0% reports: `CorrectionGenerationError` → retry → `ExamSession.correctionStatus = FAILED`. A failed Postgres save now fails the task instead of letting cleanup delete the inputs. The results page stops polling on FAILED. |

17 unit tests in `tests/agents/test_correction_scoring.py` (LLM stubbed).

## Open issues
| # | Tag | Where | Issue | Suggested fix |
|---|---|---|---|---|
| 1 | smell | `correction_agent.py:21-27` | Model and provider hardcoded (Kimi on DeepInfra); `model_used` strings are hand-typed and disagree ("Kimi-K2-Thinking" vs "Kimi-K2.5"). | `get_llm("correction")` factory; record the real model id. |
| 2 | smell | `:703-715`, `:818-826` | JSON parsed by stripping ``` fences. | Structured output / JSON mode with the Pydantic schema (`with_structured_output`). |
| 3 | risk | `:746` | Text path: when the LLM response doesn't parse, the report keeps the deterministic numbers but `overall_feedback` becomes "Report generated successfully." That looks like a real report with no feedback. | Mark `feedback_status: "unavailable"` and say so in the UI; or retry the LLM once. |
| 4 | gap | text payload (`api.py` submit) | No `student_persona` in the text payload, so mock feedback never references history (A5 #15). | Snapshot the persona at `/text-exam/start`. |
| 5 | smell | `tasks/correction.py:130-136` | Voice messages are flattened with `{"type", "content"}`. Tool messages and the advance-blocked error texts appear in the transcript as `TOOL:` lines, and tool-call AI messages as empty `AGENT:` lines. | Filter to Human + AI-with-content, as the exam summariser already does. |
| 6 | bug (minor) | `api.py` text submit | `time_per_question` is keyed 1-based for text (`enumerate(..., start=1)`) and 0-based for voice; any consumer that reads both gets it wrong. | One convention (0-based, keyed by `question_id`). |
| 7 | risk | `tasks/correction.py` | `run_correction` does five things (load, correct, save, cleanup, mastery). Mastery failures are swallowed. On retry after a mastery failure, `ATTEMPTED` edges would be duplicated (A5 #4). | Split into chained tasks: `correct` → `save` → `update_mastery` (idempotent), each retried on its own. |
| 8 | smell | `tasks/correction.py:180-195` | Grade thresholds are inline in the task; CLAT would rather grade on marks. | `grading.py` with a per-product policy. |
| 9 | design | voice path | The LLM still grades voice MCQs from the transcript. Most CLAT voice answers are an option letter (clicked, or `[DETECTED: X]`) that could be scored deterministically like text, leaving the LLM to judge the reasoning quality from the probes. | Extract the final pick per question during the exam (it's already sent as `answer_registered`) and score it in code; the LLM adds a reasoning score. |
| 10 | gap | D1 | Misconceptions are free text inside `feedback`. | A structured `misconception` field per `QuestionResult` (D1 §5). |

## Priority
**9** and **10** are the interesting ones: they make voice grading
trustworthy and feed the brain. **3**, **4** and **5** are small and worth
doing with them.
