# 0012 - LangGraph nodes stay functions; classes for sessions and clients

- **Status:** Accepted
- **Date:** 2026-10-16
- **Area:** code structure

## Context
All agents are LangGraph graphs whose nodes are plain functions. PyTorch
code is class-heavy (`nn.Module`), so the question was whether VOXAM's
agents should be classes too.

## Options considered
| Option | Verdict |
|---|---|
| Wrap agents and nodes in classes | Rejected: LangGraph keeps state in the graph's state object, persisted by the checkpointer. Instance state on a node class is invisible to the checkpointer, the same class of bug as beta #13 (a field lost at checkpoint). |
| **Functions for nodes, routers, tools, pure transforms; classes where something owns state or a resource over time** | **Chosen** |

PyTorch uses classes because a module *owns* parameters, buffers,
submodules and train/eval mode. The test here is the same: **does it own
state or a resource across calls?**

## Decision
Functions: graph nodes, prompt builders, scorers, Celery task bodies.
Classes, as refactor targets:
- `ExamVoiceSession` for the live voice session. Today it's a 930-line
  function with 14 nested closures sharing state via `nonlocal`. Two of
  the bugs fixed on 2026-10-21 were closure bugs (a variable used before
  assignment, a helper visible in one closure but not another), and a
  third was its hand-copied entry-point signature. See `docs/design/D3_exam_voice_session.md`.
- An `STTProvider` / `TTSProvider` interface with implementations.
- Long-lived clients (`infra/clients.py`) plus repositories (`MasteryRepo`,
  `ExamSessionRepo`, `QPRepo`) in place of about 60 ad-hoc client creations.
- `Settings` (pydantic-settings) in place of about 200 scattered `os.getenv` calls.

## Consequences
The graph code stays idiomatic for LangGraph reviewers, and the stateful
parts become testable with fakes. The voice-session refactor waits until
the local stack runs, so each step can be checked in a real call.

## Evidence
`docs/engineering_standards.md` §1, `docs/design/D3_exam_voice_session.md`,
`docs/code_review/A2_realtime_exam.md`.
