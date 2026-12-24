# A5 - `python/services/mastery_service.py` (600 lines)

Reviewed 2026-10-21. The list-position bug (results matched to questions by
position) was fixed earlier today in `c612eed` (`build_score_map`).

## What it is
The per-student graph. One write path, run by Celery after correction:
`update_student_mastery` creates `(User)-[:ATTEMPTED]->(Question)` and
updates `(User)-[:HAS_MASTERY {raw_score, attempts, trend, last_seen,
decay_factor, history}]->(Concept)`. Reads apply exponential decay
(`raw_score * exp(-decay * days)`). Readers:
- `get_student_persona_for_qp`: the voice examiner (`realtime_exam.py:790`)
  and workspace QP selection (`qp_agent.py:364`).
- The five `/mastery/*` endpoints: workspace analytics page
  (`nextjs/app/workspace/analytics/actions.ts`).
- `build_history_context`: no callers (dead).

## Issues

| # | Tag | Where | Issue | Suggested fix |
|---|---|---|---|---|
| 1 | bug (verify) | `:132-139` | `ON MATCH SET` updates `m.raw_score` first, then computes `m.score` and `m.trend` from it. Neo4j applies SET items left to right, so `m.score` is computed from the already-updated average with the old attempt count. That gives a wrong number (unused today; reads use `raw_score`), and `trend` compares the new score against the new average. Verify with a two-line Cypher test on the local Neo4j. | Compute with `WITH m, (m.raw_score*m.attempts + $score)/(m.attempts+1) AS new_avg` and then SET everything from `new_avg` and the old values. Drop the unused `m.score`. |
| 2 | bug | `:49-53`, `:101-107` | `time_taken` and `was_skipped` are read from `question_results`, but `QuestionResult` has neither field. Every `ATTEMPTED` edge stores `time_taken: 0, was_skipped: false`. | Take timing from `time_per_question` (voice) or text attempts. Set `was_skipped` from `is_correct is None` / no selected option. |
| 3 | bug | `:88-148` | Skipped and unanswered questions score 0 and count as attempts, so a mock where time ran out marks every untouched concept as weak. | Don't write mastery for unanswered questions. Record the `ATTEMPTED` edge with `was_skipped: true`. |
| 4 | risk | `:101` | `ATTEMPTED` uses `CREATE`, so re-running mastery for a session (a manual rerun, or a retry once mastery errors stop being swallowed) duplicates edges and double-counts `attempts`. | `MERGE (u)-[a:ATTEMPTED {session_id: $sid}]->(q)` and guard the HAS_MASTERY update on "this session not yet applied". |
| 5 | smell | `:132` | Mastery is a lifetime running average: an attempt from six months ago weighs the same as yesterday's. Decay only lowers the whole score by time since `last_seen`. | Exponentially weighted average (or a simple Elo / BKT-style update). See D1. |
| 6 | risk | `:131`, `:141` | `history` is a JSON string property grown by string surgery, unbounded. | Keep the last N in a list property, or rely on `ATTEMPTED` edges (they already hold the history). |
| 7 | smell | `:88-148` | Two round trips per question, sequential. A 120-question mock is 240 queries. | One `UNWIND $rows` query in a single transaction. |
| 8 | smell | `:27`, every function | A new Neo4j driver per call (connection pool built and torn down each time). | One module-level driver (standards: `infra/clients.py`, `MasteryRepo`). |
| 9 | bug | `:252` | `exams_taken` is the sum of concept attempt counts, not exams. | `count(DISTINCT a.session_id)` over `ATTEMPTED`. |
| 10 | smell | `:189`, `:277`, `:429` | Prerequisite gaps use `raw_score` (no decay) while weak/strong use decayed `effective_score`, so the same concept can be "fine" as a prerequisite and "weak" in the same call. | One `effective_score` expression, defined once (a Cypher snippet constant). |
| 11 | smell | `:178-181` + 4 copies | The decay expression is duplicated five times. | Constant, as above. |
| 12 | risk | `:157-256` | With `decay_factor` 0.05/day, a concept scored 0.9 drops below 0.5 in about 12 days and is then reported as **weak**. "Due for review" and "never understood" look identical to the examiner and to QP selection. | Separate `due_for_review` (high raw, low effective) from `weak` (low raw) in the persona. |
| 13 | risk | `/mastery/*` endpoints (`api.py:2703+`) | Endpoints take any `doc_id` and list its concepts without checking that the doc is the caller's or a system doc. Mastery values are per caller, but concept names of another user's upload are readable. | Ownership check (as in `delete_document`) or allow only `system_document = true` plus owned docs. |
| 14 | stale | `:263-305` | `build_history_context` has no callers. | Delete, or use it in D1's read path. |
| 15 | gap | text mock path | The text-exam payload (`api.py` text submit) has no `student_persona`, so mock corrections always say "First exam, no prior data" even for returning students. | Snapshot the persona at `/text-exam/start` like the voice path does. |

## Priority
Before the brain work: **1**, **2**, **3**, **4**, **15**. They make the
existing numbers trustworthy, which D1 builds on. **7** and **8** come with
the repository refactor.
