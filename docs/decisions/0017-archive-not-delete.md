# 0017 - Archive legacy code instead of deleting it

- **Status:** Accepted
- **Date:** 2026-10-22
- **Area:** repository hygiene

## Context
About 100 of roughly 150 Python files weren't on the live path: superseded
ingestion pipelines, an old learn agent, a CopilotKit-era chat agent,
provider probes, OCR/LLM evaluation harnesses and one-off scripts. They
made the codebase hard to re-enter ("which ingestion file is the real
one?"), yet they're the evidence behind several decisions here (0004, 0005,
0006, 0008).

## Options considered
| Option | Trade-off | Verdict |
|---|---|---|
| Leave them in place | No work; keeps the confusion | Rejected |
| Delete (git history keeps them) | Cleanest tree; evidence disappears from view | Rejected |
| **Move to `python/archive/` with relative paths kept, and link the evidence from these records** | Live tree is clean; experiments stay browsable and citable | **Chosen** |

## Decision
`python/archive/` holds the 88 unreachable files plus 8 dead definitions
cut from `ingestion_workflow.py` (`archive/ingestion_workflow_legacy.py`).
Before the move: a reachability walk from the real entry points and an AST
check of every remaining file (tests included) for imports or string
references. After: an import test of every live module, and a rule that
nothing outside `archive/` imports from it. The archive is excluded from
pytest and from the Docker image.

## Consequences
- Archived files are read-only history; their imports may no longer resolve.
- Anything needed again moves back out and gets a test.
- `tests/test_live_imports.py` fails fast if a later cleanup removes
  something live.

## Evidence
`python/archive/README.md`, `python/tests/test_live_imports.py`,
`docs/ARCHITECTURE.md` §6, commit `9c43372`.
