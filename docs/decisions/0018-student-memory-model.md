# 0018 - Student memory ("the brain"): misconceptions + EWMA mastery

- **Status:** Proposed (needs the four decisions in D1 §10)
- **Date:** 2026-10-21
- **Area:** personalisation

## Context
The product promises an examiner that gets better as the student takes
more exams and chats. Today the graph stores a lifetime-average score per
concept with time decay, and the voice examiner gets a short list of weak
and strong concept names. *How* the student was wrong is lost, chat and
learn sessions write nothing, and CLAT voice uses one fixed paper, so the
memory can't change what's asked.

## Options considered
| Question | Options | Proposed |
|---|---|---|
| What to remember | Scores only; scores + misconceptions + habits | Scores + **misconceptions** (with evidence) + **habits** (timing/behaviour rules in code) |
| Where misconceptions come from | LLM at runtime; distractor labels at content time | **Label each MCQ distractor once, offline** (about 2k questions); runtime writes are deterministic; LLM only for voice reasoning and learn summaries |
| Mastery update | Lifetime average + decay (today); EWMA + review interval; BKT; Elo | **EWMA (α = 0.4) + spaced review interval**: explainable on one screen |
| Misconception nodes | Per student; shared across students | **Shared nodes**, per-student state on `HOLDS` edges |
| Chat as a source | Full write; flags only; none | **Low-weight flags only** |
| How agents read it | Ad-hoc queries; one brief | **One `get_student_brief()`** (about 300 tokens) used by examiner, correction, paper selection, learn, chat |

## Decision (proposed)
As in `docs/design/D1_brain.md`, with the voice paper chosen per session
from the brief (`docs/design/D2_dynamic_voice_paper.md`), a visible "what
your examiner remembers" panel and an in-session memory chip, and an
offline two-session eval proving session 2 changes because of session 1.

## Consequences
Prerequisite fixes first (review A5 #1-#4, #15), so the numbers it builds
on are right. Estimated 6-7 days in total.

## Evidence
`docs/design/D1_brain.md`, `docs/design/D2_dynamic_voice_paper.md`,
`docs/code_review/A5_mastery_service.md`, `python/services/mastery_service.py`.
