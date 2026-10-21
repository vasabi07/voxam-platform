# D1 - The brain: an examiner that remembers

Draft 2026-10-21, for review. Nothing here is built yet. It builds on the
A5 review (`docs/code_review/A5_mastery_service.md`), whose fixes 1-4 and 15
are prerequisites.

## 1. The claim we want to demo
> "Take a second exam and the examiner already knows you. It picks
> passages on what you got wrong, it remembers *how* you got it wrong, and
> it checks whether you've fixed it."

That needs three things the code doesn't do today:
1. **Remember the kind of mistake**, not just a score per concept.
2. **Use the memory in front of the student**: different questions and a
   targeted probe, visible on screen.
3. **Close the loop**: mark a mistake fixed when later evidence says so,
   and show what changed.

## 2. Where we are
| | Today |
|---|---|
| Stored | `HAS_MASTERY` per concept (lifetime average, time decay) and `ATTEMPTED` per question. Exams only. |
| Read | The voice examiner gets ≤5 weak and ≤3 strong concept names. Workspace QP selection puts 40% of picks on weak concepts. |
| Not connected | Mock corrections (no persona in the payload), CLAT voice (one fixed paper), learn sessions (summary goes to Postgres only), chat, and `retrieve_with_concept_boost` (dead). |
| Lost | Misconceptions (free text inside `feedback`), timing, answer changes, flags, `[DETECTED: X]` picks, probe counts. |

## 3. Principles
- **Deterministic where possible, LLM where necessary.** The runtime write
  path from MCQs needs no LLM call (see 4.2). The LLM labels content once,
  offline, and summarises free-form conversations.
- **Every memory has evidence.** Each item links to the session and
  question that produced it. The UI and the examiner quote the evidence,
  not a vague label.
- **Evidence has weight.** Exam answer > voice probe > learn session >
  chat. Weaker sources can raise a flag but not by themselves mark a
  concept mastered.
- **Bounded reads.** One function returns a compact brief (about 300
  tokens) that every agent uses. No agent queries the graph ad hoc.
- **Explainable over clever.** EWMA plus a review interval, not a black-box
  model. A reviewer can read the update rule in one screen.

## 4. Graph model

### 4.1 Nodes and edges (new in bold)
```
(:User)-[:HAS_MASTERY {ewma, n, last_seen, last_correct, review_due}]->(:Concept)
(:User)-[:ATTEMPTED {session_id, score, selected, time_secs, skipped, changed}]->(:Question)
**(:User)-[:TOOK]->(:Session {id, kind, product, section, started_at, score, marks})**
**(:Session)-[:COVERED]->(:Concept)**
**(:User)-[:HOLDS {status, count, first_seen, last_seen, weight}]->(:Misconception)**
**(:Misconception {id, label, description})-[:ABOUT]->(:Concept)**
**(:Session)-[:EVIDENCED {question_id, quote}]->(:Misconception)**
**(:User)-[:SHOWS {count, last_seen, weight}]->(:Habit {code})**
**(:Question)-[:DISTRACTOR {option}]->(:Misconception)**
```

- **Misconception nodes are shared** across users and keyed by
  `(concept_id, slug)`, e.g. `reasonable-classification::treats-any-
  difference-as-intelligible`. One node per idea; per-student state lives
  on `HOLDS`. Shared nodes also give "most common mistakes on this concept"
  for free.
- **Habits** are a small closed vocabulary from timing and behaviour, not
  from the LLM: `rushes_long_passages`, `second_guesses_correct`,
  `skips_under_time_pressure`, `strong_but_slow`, `keyword_matches_options`
  (wrong answers that share the most words with the passage). Each has a
  rule in code.
- **`skill_type`** (inference, assumption, tone...) already exists on
  English, logical reasoning and quant questions. Track it as a second
  mastery axis, as `HAS_SKILL` edges shaped like `HAS_MASTERY`.

### 4.2 Content enrichment, one-time
`scripts/enrich_distractors.py`: for each curated MCQ, ask an LLM which
misconception each wrong option represents, constrained to the question's
`tested_concepts`. It writes `DISTRACTOR` edges and canonicalises labels
per concept (an embedding pass merges near-duplicates).
- About 1,960 questions × 3 distractors, a few dollars with gpt-4.1-mini.
- Output goes to a reviewable JSON next to each batch (`*_distractors.json`)
  and is checked into git, so it's curated content like the rest. The
  `verify_clat_content.py` pattern applies.
- User-uploaded docs get the same labelling at question-generation time.

## 5. Write paths

| Source | Trigger | What it writes | Weight |
|---|---|---|---|
| Text mock | correction task (after the report saves) | `ATTEMPTED` with selected option, time, change count; mastery EWMA; wrong pick → `HOLDS` on that distractor's misconception (**no LLM**); habits from timing/flags/changes; `Session` + `COVERED` | 1.0 |
| Voice exam | correction task | Same, plus a structured `misconception` field per question in the correction output (closed to the question's concepts, quoted evidence from the transcript). Voice probes show reasoning a letter pick can't. | 1.0 (pick), 0.7 (probe) |
| Learn session | session end (`generate_session_summary` already exists) | `concepts_student_struggled_with` → concept match (name, then `conceptEmbeddingIdx`) → `HOLDS` on a "struggled with" misconception; a soft mastery nudge | 0.3 |
| Chat | thread idle or every N turns, background | "Asked about X repeatedly" / "said they don't get X" → a low-weight flag only | 0.15 (flag only) |

**Update rules (all code, unit-tested):**
- Mastery: `ewma = ewma + α(score - ewma)` with α = 0.4 (recent answers
  count more), `review_due = last_correct + interval(n_correct_streak)`
  (1, 3, 7, 14, 30 days). This replaces the lifetime average and the
  single decay factor.
- Misconception: `HOLDS.weight += source_weight`. Status becomes
  `resolved` after 2 correct answers on questions that test the same
  concept *and* offer that misconception as a distractor. A correct answer
  elsewhere on the concept lowers weight but doesn't resolve it.
- Idempotent per session: everything is `MERGE`d on `session_id`, so a
  correction rerun changes nothing.

## 6. Read path: one brief, used everywhere
`get_student_brief(user_id, scope)` returns:
```json
{
  "weak": [{"concept": "Reasonable Classification", "ewma": 0.31, "trend": "down"}],
  "due_for_review": [{"concept": "Strict Liability", "last_correct": "2026-10-02"}],
  "open_misconceptions": [{
    "concept": "Consent (BNS S.25)",
    "label": "treats silence as consent",
    "evidence": "Mock 3 · Q41 · picked C",
    "times": 2}],
  "habits": ["rushes_long_passages"],
  "since_last_session": {"improved": ["Contract: Offer"], "new_mistakes": 1, "resolved": 1}
}
```

| Consumer | How it uses the brief |
|---|---|
| Voice examiner | Replaces the persona block. When the current question's concepts match an open misconception: `[MEMORY] Last time on Consent the student treated silence as consent (Mock 3, Q41). If they reason that way again, probe it once.` |
| Correction agent | Feedback can say "second time this has come up" or "you've fixed this since Mock 2". Also supplies the mock persona that's missing today (A5 #15). |
| QP selection | D2. Voice CLAT papers pick passages covering `weak ∪ due_for_review`, at least one passage aimed at an open misconception, and exclude seen passages. Mocks stay blueprint-exact but skip seen passages. |
| Learn agent | Opens with "Last time you were working on X" and offers the misconception topic first. |
| Chat | Short profile in the system prompt; switch on `retrieve_with_concept_boost` for weak concepts. |

## 7. Make it visible (the demo moment)
- **"What your examiner remembers" panel**, on the new CLAT home and at the
  bottom of each report: mastery per section, then per concept, with
  trend; open misconceptions, each with its evidence link; habits; and
  "since last time" (resolved, new, improved).
- **In-session memory chip**: when the examiner uses a memory line, the
  exam room shows a small "Remembering: Consent, Mock 3" chip. It makes the
  behaviour visible in a screen recording without narration.
- **Resolved moment**: the report after a fixed mistake shows "Fixed:
  treats silence as consent (held since Mock 3)".

## 8. Proof
`tests/evals/brain_two_session.py`, offline, with a stubbed LLM:
1. Session 1: scripted mock, wrong on Q41 (option C → "silence as consent").
2. Assert `HOLDS` exists with evidence; the brief lists it.
3. Build the session 2 voice paper: assert a passage testing Consent is
   included and the examiner prompt contains the `[MEMORY]` line.
4. Session 2: answer two consent questions correctly. Assert the
   misconception is `resolved`, and that the report and brief say so.

A seeded demo account (Phase 5 of the plan) replays three or four sessions
so the panel has history on camera.

## 9. Build order
| Step | Work | Size |
|---|---|---|
| 0 | A5 fixes 1-4, 15 (truthful numbers first) | 0.5 day |
| 1 | `MasteryRepo` (one driver, `UNWIND` writes), new schema, EWMA and review rules, `Session` nodes, idempotency; unit tests with a fake repo | 1 day |
| 2 | `enrich_distractors.py` + review JSON + `DISTRACTOR` edges; mock write path for misconceptions and habits | 1 day |
| 3 | `get_student_brief`; examiner, correction and mock-persona read paths | 1 day |
| 4 | D2 dynamic voice paper using the brief | 1 day |
| 5 | Panel API + UI, memory chip (with the UI redesign) | 1-1.5 days |
| 6 | Voice structured misconception field; learn write path; chat flag (optional) | 1 day |
| 7 | Two-session eval + seeded demo account | 0.5 day |

## 10. Decisions for you
1. **Shared misconception nodes vs per-student labels.** I recommend shared
   (dedupe, "common mistakes" view, cleaner graph).
2. **Mastery model.** I recommend EWMA plus a review interval: simple,
   explainable, good enough for a demo. BKT or Elo are better on paper
   but harder to explain in an interview than to defend.
3. **Should chat write to the brain at all?** I recommend flags only, low
   weight, off by default for workspace documents.
4. **Distractor enrichment cost and review.** About 2k questions; I'd
   spot-check about 10% by hand. OK to spend roughly $5 of OpenAI credit?
