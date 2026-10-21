# D2 - A fresh CLAT voice paper per session, chosen by the brain

Draft 2026-10-21, for review. Depends on D1's `get_student_brief`. It can
ship first with a cold-start policy and gain the brain inputs later.

## Problem
`/start-clat-beta-exam` (`api.py:1740+`) always serves the same seeded
paper (`CLAT_BETA_QP_ID`: 10 questions, 2 legal passages, 15 min). Every
voice session is identical, so nothing the student did before can change
what they're asked. This is the main reason the brain is invisible on CLAT
today.

## Shape of a voice paper
- One section per session (the student picks it, or "surprise me" lets the
  brain pick). Legal first, then English and logical reasoning. Quant in
  voice is awkward (numbers by ear) and stays text-only.
- **2 passages × 5 questions = 10 questions, 15 minutes.** This matches the
  beta, which testers found the right length.
- Built by a new `voice_paper.py` (pure functions + `QPRepo`), not by
  `qp_agent.py`; same reasoning as the mock/learn split.

## Selection (deterministic, explainable)
Score each eligible passage `p` in the section:

```
score(p) =  3.0 · |concepts(p) ∩ open_misconception_concepts|
          + 2.0 · |concepts(p) ∩ weak|
          + 1.5 · |concepts(p) ∩ due_for_review|
          + 0.5 · |concepts(p) ∩ unseen|          (coverage)
          - 5.0 · seen_recently(p)                 (any ATTEMPTED in last 30 days)
          + difficulty_fit(p, ewma_section)        (foundation → intermediate → advanced ramp)
```

- Take the top passage, then the best passage that adds the most new
  concepts (no two passages on the same concept unless a misconception
  needs it).
- Tie-break with a seeded RNG (seed stored on the paper, so it can be
  reproduced).
- **Record why**: each passage carries `selected_because`, e.g.
  `["open misconception: treats silence as consent (Mock 3)",
  "weak: Reasonable Classification (0.31)"]`. The exam room shows it as
  the memory chip (D1 §7), and the report repeats it.
- **Cold start** (no history): one foundation and one intermediate
  passage, random. The same function with every brain term at 0.

## Changes
| Where | Change |
|---|---|
| `python/voice_paper.py` (new) | `score_passages(brief, candidates)`, `pick_passages(...)`, `build_voice_paper(user_id, section, seed)`. Pure scoring and unit-tested; I/O through repos. |
| `api.py` | `POST /clat/voice/start {section?}` creates a `QuestionPaper` (`kind = VOICE`, new enum value), stores the questions and `duration=15` in Redis, creates the `ExamSession`, spawns the agent with `exam_type = clat_<section>`. `/start-clat-beta-exam` stays as a thin alias until the frontend switches. |
| `exam_agent.py` | `is_clat(state)` instead of `== "clat_legal_reasoning"`; a small per-section prompt addendum (legal: no teaching law; English: tone and inference; LR: assumptions and flaws). Fixes A1 #14. |
| Prisma | `QPKind.VOICE`; `QuestionPaper.selection` JSON (seed + `selected_because`). |
| Frontend | The voice exam page gets a section picker (the default is the brain's pick); the exam room shows the memory chip from `selected_because`. |
| `CLAT_BETA_QP_ID` / `CLAT_BETA_DOC_ID` | Retired after the switch. The FK anchor problem (a QP needs a `documentId`) is solved by giving each curated section a real `Document` row in Postgres at bootstrap (`clat-ug-legal-reasoning`, ...), which the mock path can use too instead of borrowing the beta doc. |

## Tests
- `score_passages`: unit tests with a hand-built brief (misconception
  beats weak beats due; seen-recently excluded; cold start).
- `build_voice_paper`: fake repo; asserts 10 questions, 2 passages, grouped
  and ordered, `selected_because` present, reproducible from the seed.
- The two-session eval (D1 §8) covers the end-to-end claim.

## Estimate
1 day backend (scorer, endpoint, prompts, Prisma), 0.5 day frontend
(picker, chip). The prompt addenda for English and LR need a short
hand-run in voice to tune.
