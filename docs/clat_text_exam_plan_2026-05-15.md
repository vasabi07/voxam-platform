# CLAT Text-Exam Plan — 2026-05-15

This is the **broader vision** for CLAT text exams that came out of the
audit in `docs/clat_audit_2026-05-15.md`. It covers three issues:

- **Issue 1 — QP generation** (later split into a focused plan in
  `docs/clat_mock_qp_plan.md` after the user's "mock replicates exam vs
  voice is for learning" framing).
- **Issue 2 — Text-exam runner for CLAT** (route topology, UI signal
  capture).
- **Issue 3 — Correction agent context-switch + long-term memory.**

Work order: 1 → 2 → 3, then Razorpay items from
`docs/clat_audit_2026-05-15.md`.

---

## Issue 1 — QP creation (superseded by `docs/clat_mock_qp_plan.md`)

### What we have today

The CLAT voice exam **does not** use the QP agent — `/start-clat-beta-exam`
(`python/api.py:1772-1920`) reads a fixed pre-seeded 10-question paper
from `python/scripts/seed_clat_beta.py` (passages P01 + P04 only).

The QP agent (`python/qp_agent.py`) is fully built and works against the
CLAT-LR Neo4j schema (queries `Document→ContentBlock→Question`, which is
exactly the shape `clat_content_generator.py` writes). Has mastery-aware
bias (40% quota for weak concepts; `MASTERY_QUOTA_FRACTION` at line 243).
Just isn't being called for CLAT.

### Original gaps identified

| Gap | Why it matters for CLAT | File ref |
|---|---|---|
| **Passage-grouped selection** | CLAT papers pick whole passages (1 passage = 4-5 questions). Current planner balances by `chunk_id` and could grab 7 Qs from one passage. | `qp_agent.py:298-327` `_format_questions_by_chunk` |
| **Passage metadata not surfaced** | UI expects `passage_id, passage_text, passage_chapter, passage_section` (text-exam page.tsx:42-46). QP agent only emits `context` = `cb.combined_context`. | `qp_agent.py:537-583` `group_questions_by_context` |
| **No CLAT section quotas** | Real CLAT papers split into Legal Reasoning / English / Logical / Quant / GK. We only have Legal Reasoning content. | n/a |

### Updated framing (from user, 2026-05-15)

> "the mock is supposed to replicate the actual exam scenario for clat.
> so exact number of passages of each section. voice exams are supposed
> to be for making the user understand...so it will have topic wise or
> section wise things... so we will need separate qp generation logic"

**Mock = text exam = exact CLAT replica** (section quotas, whole passages).
**Voice = topic/section learning** (smaller, adaptive, mastery-biased).

Two separate generators. Mock plan moves to `docs/clat_mock_qp_plan.md`.
Voice generator stays as `qp_agent.py` (or its successor).

---

## Issue 2 — Text-exam runner for CLAT

### Today
- Workspace text-exam runner: `nextjs/app/workspace/text-exam/[sessionId]/page.tsx`
- Setup: `nextjs/app/workspace/text-exam/setup/page.tsx`
- Backend: `/text-exam/start|save-progress|submit` in `python/api.py:1348-1655`
- Captures: `answers: {qid: "B" or text}`, `time_per_question: {qid: secs}` (one cumulative number), `flags: [qid]` (saved during exam, dropped at submit — see line 1604), `visited` (client-side only)
- Drops: revisits, answer-change history, first-look time, idle/blur events, confidence

### Proposed
- **Hoist the runner to `/exam/[sessionId]/text`** so it's product-themed at the route level (matches the arch-doc rule "product is a route prefix, /exam is shared and themes by product").
- Workspace setup stays at `/workspace/text-exam/setup`; CLAT gets `/clat/mock/setup` or similar that creates the ExamSession and routes to `/exam/[sessionId]/text`.
- Extend signal capture (see Tier 1 below).

### Signals to capture (ranked by signal/noise)

**Tier 1 — cheap to add, high diagnostic value**

| Signal | What it tells correction agent | UI cost |
|---|---|---|
| **Answer-change history** `[(option, t_secs), …]` | Doubt vs insight. Right→wrong changes = most teachable moment. | Trivial — append on change. |
| **First-look time** (time-to-first-answer) | Separates "didn't know it" from "second-guessed". | Trivial — store first answer timestamp. |
| **Revisits per question** | Heavy revisits → uncertainty; never-revisited-and-wrong → confident-but-wrong. | Trivial — counter in `goTo`. |
| **Flag at submit** | Self-awareness. Flagged+wrong = honest; unflagged+wrong = dangerous. | Already captured — just persist past line 1604. |
| **Idle/blur time** | Don't punish tab-switching, but flag it so timing isn't misread. | One `visibilitychange` listener. |

**Tier 2 — needs UX design, big upside**

| Signal | What it tells correction agent | UX cost |
|---|---|---|
| **Option eliminations** (long-press / right-click to strike) | "Eliminated B/D correctly but couldn't pick A vs C" → different feedback than "got it wrong". | New gesture + state. ~half day. |
| **Confidence rating** (1-5 or "Lock in / Mark uncertain") | Calibration: confident-right vs confident-wrong (dangerous) vs unsure-right vs unsure-wrong. | Risk: friction. Prefer 2-button. |
| **Scratch notes per question** | For passage-heavy CLAT especially. Feeds correction agent reasoning trail. | Toggle-able textarea. |
| **Passage read-back events** | Strong students re-read selectively; weak students re-read whole passage. | Need "view passage" affordance. |

**Tier 3 — skip for v1**: keystroke dynamics, mouse heatmaps. Privacy + noise > signal.

---

## Issue 3 — Correction agent context-switch + long-term memory

### Today (the fake-transcript problem)

`api.py:1493-1534` `_synthesize_text_transcript` builds
`[{"type":"ai","content":"Question 1: ..."}, {"type":"human","content":"Option B. ..."}]`
and writes it under `text_exam:{thread_id}:payload` so the correction
Celery task can read it (`tasks/correction.py:101-107`). The correction
agent's prompt then asks the LLM to *"extract the student's answer from
the conversation."*

Wasteful in three ways:
1. LLM redoes deterministic work (MCQ correctness, option-letter → option-text matching).
2. The CLAT prompt (`correction_agent.py:189-286`) talks about "voice turns, agent probing, self-correction" which is meaningless for text.
3. Behavioral signals get stuffed into a sidecar `time_per_question` dict the prompt body barely uses.

### Proposed

Keep one `correction_agent.py`. Add a third prompt
(`CLAT_TEXT_CORRECTION_PROMPT`) + third input branch. `CorrectionInput`
grows a structured `text_attempts` field:

```python
class TextAttempt(BaseModel):
    question_id: str
    question_index: int
    selected_option: Optional[str]      # "B" for MCQ, None if skipped
    free_text: Optional[str]            # for long_answer questions
    is_correct: Optional[bool]          # computed deterministically server-side for MCQ
    time_secs_total: int
    time_secs_first_look: int           # before first answer
    answer_changes: list[dict]          # [{"from": "A", "to": "B", "at_secs": 45}]
    revisits: int                       # # of times navigated back
    flagged_at_submit: bool
    eliminated_options: list[str]       # ["A", "D"] if UI captures it
    confidence: Optional[int]           # 1-5 if UI asks
    scratch_notes: Optional[str]

class CorrectionInput(BaseModel):
    ...
    text_attempts: Optional[list[TextAttempt]] = None
    interface: Literal["voice", "text"] = "voice"
```

Then in `correction_agent.py`:
- `interface="voice"` → existing path (extract from messages)
- `interface="text"` → new prompt where:
  - **MCQ correctness is provided, not asked.** LLM doesn't grade letters.
  - **LLM's job is qualitative**: cluster mistakes by concept, write per-passage feedback, interpret signals ("flagged Q4 and got it wrong — your instinct was right, you just second-guessed; this is calibration, not knowledge").
  - **Per-question feedback uses signals**: "answered in 8s on first look, never returned — confident but wrong, suggests misread the principle" vs "spent 4min, changed answer twice — concept is shaky, study Anwar Ali Sarkar test."

Deterministic scoring happens **before** the LLM call so `total_score`,
`questions_correct`, bloom/difficulty/concept averages — all
server-side. No recalculation loop needed
(`correction_agent.py:424-451`).

### Long-term memory (mastery graph)

Today: `(:User)-[:HAS_MASTERY {attempts, correct, avg_score, trend, last_seen}]->(:Concept)`
(per `services/mastery_service.py`, written from `report_dict` at
`tasks/correction.py:213`).

Proposed additions, written by `update_student_mastery` **directly from
structured `text_attempts`** (not the LLM report):

```
HAS_MASTERY.avg_first_look_secs        # speed-of-recognition
HAS_MASTERY.avg_revisits               # uncertainty index
HAS_MASTERY.calibration_score          # |confidence - correctness|, averaged
HAS_MASTERY.confident_wrong_count      # dangerous-pattern counter

(:User)-[:STRUGGLED_ON {timestamp, time_secs, flagged, attempts}]->(:Question)
  # so qp_agent can avoid re-serving the same q for N weeks
  # and surface "you saw this question 3 weeks ago and got it wrong"

(:User)-[:ATTEMPTED_PASSAGE {comprehension_score, read_back_count, time_total}]->(:Section)
  # CLAT-specific — passage-level proficiency separate from question-level
```

QP agent mastery bias gets **richer over time**: not just "weak on
concept X" but "weak on concept X *under time pressure*" or "got concept
X right but with low calibration — re-test under stress."

---

## Implementation order (original — now superseded for issue 1)

1. **Add `interface` column to `ExamSession`** (likely already there — verify in `prisma/schema.prisma:136`).
2. **Build CLAT text-exam route** at `/exam/[sessionId]/text` (product-themed).
3. **Extend runner UI** to capture Tier 1 signals.
4. **Add `text_attempts` to `CorrectionInput`** + new prompt + interface-switch.
5. **Wire `/create-qp` for CLAT** with passage-grouped selection. → **superseded by `docs/clat_mock_qp_plan.md`** which forks this into a separate mock generator.
6. **Extend `mastery_service.update_student_mastery`** to write Tier-1 signals.
