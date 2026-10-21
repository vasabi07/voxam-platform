# 0010 - Two question-paper generators (mock vs learn), not one with a flag

- **Status:** Accepted
- **Date:** 2026-05-15
- **Area:** question papers

## Context
The CLAT mock has to replicate the real paper: about 120 questions in 120
minutes, fixed section order and quotas, and whole passages with all their
questions. Voice/learn papers are the opposite: 5-15 questions focused on a
topic, adaptive, and biased toward what the student got wrong.

## Options considered
| | Mock (text) | Learn (voice) |
|---|---|---|
| Goal | Exact CLAT replica | Help the student understand a topic |
| Structure | Section quotas, whole passages, fixed count | Topic-focused, small, adaptive |
| Mastery bias | Light; quotas are inviolable | Heavy: 40% quota for weak concepts |
| Selection | Deterministic blueprint + seeded sampling | LLM-planned, quota enforced afterwards in code |

| Option | Verdict |
|---|---|
| Extend `qp_agent.py` with a `mode="mock"` flag | Rejected: almost no shared logic; a flag would tangle both |
| **Separate `mock_qp_agent.py`** | **Chosen** |

## Decision
`python/mock_qp_agent.py` is a small set of pure functions with no LLM:
blueprint → sample whole passages per section from Neo4j → bulk-fetch
questions → Redis + Postgres (`QuestionPaper.kind = MOCK`).
`python/qp_agent.py` stays the LangGraph learn/voice planner, with
`MASTERY_QUOTA_FRACTION = 0.4` enforced after the LLM picks
(`_enforce_quota`). Operating principle: **mock = exact CLAT replica,
voice = topic-wise learning.**

## Consequences
- Mocks are reproducible from a seed and cheap to generate.
- Gaps found later: mocks don't exclude passages a student has seen, the
  blueprint totals 122 rather than 120, and the learn planner can return
  fewer questions than asked (review A7). D2 adds a third, voice-CLAT
  selector that is deterministic and brain-driven.

## Evidence
`docs/clat_mock_qp_plan.md`, `python/mock_qp_agent.py`, `python/qp_agent.py`,
`docs/design/D2_dynamic_voice_paper.md`, `docs/code_review/A7_qp_generators.md`.
