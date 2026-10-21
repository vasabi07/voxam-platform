# A7 - `python/mock_qp_agent.py` (333) and `python/qp_agent.py` (780)

Reviewed 2026-10-21.

## `mock_qp_agent.py`: CLAT text mock
Deterministic: blueprint section quotas, random whole-passage sampling, one
bulk question fetch, then Redis + Postgres. Simple and right-shaped (pure
functions, no LLM). Fixed today: section labels flow into correction
(`d38f48f`), the GK batch now gets ingested (`2b75ce6`), and
`ContentBlock.block_id` has an index (this branch).

| # | Tag | Where | Issue | Suggested fix |
|---|---|---|---|---|
| 1 | gap | `:300-310` | `user_id` is accepted and ignored. Mocks never exclude passages the student has already seen, so repeats come quickly (legal has 80 passages, 6 per mock, sampled independently each time). | Exclude blocks with an `ATTEMPTED` question in the last N mocks; fall back to least-recently-seen. Part of D1/D2. |
| 2 | stale | `:130-184` | `_sample_gk_blocks` (daily-scrape GK) is unused since GK moved to curated passages. | Delete. |
| 3 | bug (minor) | `:40-80` | The comment says 120 Q (`25 + 28 + 30 + 25 + 12`), but the blueprint yields 25 + 30 + 30 + 25 + 12 = **122**, and the QP row says `numQuestions: 120`. | Decide (e.g. 5 GK passages → 25 + 25 + 30 + 25 + 12 = 117, or quant 3×5) and assert the total in a test. |
| 4 | risk | `:258-261` | Takes **all** questions linked to a passage, not `questions_per_passage`. That's correct for today's content (5 or 6 each), but a passage with 7 questions would silently change section sizes. | Slice to the quota, or assert. |
| 5 | smell | `:87-90`, `:276-297` | New driver and new Supabase/Redis clients per call. | Repos/clients (standards). |
| 6 | risk | `:220` | `expected_time` defaults to 1, and curated content has none. With the unit confusion (A1 #1), the voice path would read that as 1 second. | Seconds everywhere; a CLAT default of 72 s per question (120 min / 100 counted questions). |
| 7 | test gap | n/a | No unit test for blueprint totals, section order or passage grouping. | `assemble_mock` with a fake session that returns canned rows. |

## `qp_agent.py`: workspace / learn papers
LangGraph pipeline: fetch metadata, then an LLM picks question ids
(structured output), a 40% mastery quota is enforced afterwards, then full
content is fetched, grouped by chunk and stored.

| # | Tag | Where | Issue | Suggested fix |
|---|---|---|---|---|
| 1 | design | `:332-509` | **The LLM picks question ids** for what is a constrained-sampling problem (counts by type, Bloom, difficulty, chunk coverage, time budget, quota). That costs 2-5 s, can return invalid ids (removed, not replaced, so the paper can come out short), and isn't reproducible. | A deterministic stratified sampler (or a small ILP) that satisfies the constraints; keep the LLM only for an optional "reasoning" blurb. A reviewer is more convinced by code that guarantees the quota than by a prompt. |
| 2 | bug | `:459-486` | Invalid ids are dropped without replacement, so a "10-question" paper can have 8. | Refill from the pool after validation. |
| 3 | bug | `:64`, `:121` | The default difficulty filter is `["basic", "intermediate", "advanced"]`. Curated CLAT content uses `foundation`, so every foundation question is filtered out if this path ever runs on CLAT docs. | Normalise difficulty labels at ingest, or treat `foundation` as `basic` here (same mapping as `_DIFFICULTY_BUCKETS` in correction). |
| 4 | gap | whole file | Previously attempted questions aren't excluded, so a student re-taking a paper on the same doc gets repeats. | Exclude `ATTEMPTED` (recent) as in mock #1. |
| 5 | bug | `:325`, `:442` | The prompt labels `expected_time` as minutes (`{time}min`) while other code treats it as seconds (A1 #1). | Seconds everywhere. |
| 6 | smell | `:497-507` | The LLM-failure fallback takes the first N questions in chunk order, which covers the first chunks only. | Use the deterministic sampler from #1 as the primary path; the fallback disappears. |
| 7 | smell | `:93`, `:163` | `with driver as session` names a driver `session`, and the driver is closed after each step. | Repo with one driver. |

## Priority
Mock #3 and #6 before the demo (paper totals and timing). qp_agent #1 is the
better long-term fix and doubles as a portfolio talking point
(deterministic guarantees around an LLM).
