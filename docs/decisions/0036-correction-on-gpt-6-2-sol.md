# 0036 - Correction reports on gpt-6.2-sol (OpenAI), not Kimi-K2.6

- **Status:** Accepted
- **Date:** 2026-12-05
- **Area:** correction, models
- **Supersedes:** the correction-model part of 0024

## Context
A real 3-question voice exam on 4 Dec took **477 s** to get its report (Kimi-K2.6 on DeepInfra). Students wait on
the results page; the user wants a report in about a minute. Kimi-K2.6 is a reasoning model that writes
4,000 to 10,000 thinking tokens before the JSON (ADR 0024: 94 to 236 s per report on the eval transcripts).
gpt-6-luna was ruled out by the user before testing: it is OpenAI's small, instant tier.

## Options considered
Same three saved 10-question Biology transcripts (`exam_quality/results/run1_*`, scripted student), production
correction agent and prompt, only the model changed. Prices from OpenAI's pricing page, 5 Dec 2026.

| Option | Time per report | Total scores | Cost per report | Verdict |
|---|---|---|---|---|
| Kimi-K2.6 (DeepInfra) | 236, 141, 130 s (477 s live) | 64, 65, 64 | ~$0.055 | rejected: slow; ignores the rubric's "after a cue counts half" rule |
| **gpt-6.2-sol, reasoning effort low** | **48, 65, 53 s** | 61.3, 55.0, 51.9 | **~$0.07** (17k in, 3.7k out) | **chosen** |
| gpt-6.2-astra | not run | | ~$0.40 | not needed: Sol already grades by the rubric |
| gpt-6-luna | not run | | | rejected by the user (small model) |

Grading checked by Claude reading the transcripts against each question's key points (no API judge), on the
four questions where the two models differed most:
- Nervous impulse (gpt-oss session): synapse and next neuron given only after "What occurs when the impulse
  reaches the axon terminal?". Rubric: half credit. Sol 0.75 (right), Kimi 1.0.
- Blocked nose and taste: unprompted answer was only "the food tastes bland"; every key point followed the
  examiner's "how taste and smell work together". Sol 0.5 (right), Kimi 0.9.
- Mimosa vs phototropism: two points unprompted, mechanism after a cue, figures never named:
  (1 + 1 + 0.5 + 0) / 4 = 0.625. Sol 0.625 (exact), Kimi 0.9.
- Receptors: all four points unprompted (detect, send to brain, no pain, could get hurt). Sol 1.0 (right),
  Kimi 0.75 (missed that "could get hurt" is the survival consequence).

## Decision
`CORRECTION_MODEL` defaults to `gpt-6.2-sol` with `reasoning_effort="low"` (`CORRECTION_REASONING_EFFORT`).
Ids starting `gpt-` go to the OpenAI API; any other id goes to DeepInfra, so Kimi can be restored by setting
`CORRECTION_MODEL=moonshotai/Kimi-K2.6` with no code change.

## Consequences
- Reports in about a minute instead of 2 to 8 minutes; the results page's 15-minute polling limit is now generous.
- Scores are stricter than Kimi's by roughly 5 to 12 points on the same answers, because the hint rule is now
  applied. Reports from before 5 Dec are not comparable one-to-one.
- About $0.07 per report on the OpenAI account (Kimi ~$0.055 on DeepInfra); DeepInfra is no longer needed for
  correction.
- Not yet measured on CLAT text-mode mocks (120 questions, 24,000-token cap); check one before relying on it there.

## Evidence
`exam_quality/correct_sessions.py` (git-excluded harness), results `run1_*_correction.json` (Sol) and
`run1_*_correction_kimi.json` (Kimi, 3 Dec); live report time from `CorrectionReport.reportJson.processing_time`
(477.47 s, 4 Dec 14:21 UTC); `python/agents/correction_agent.py`.
