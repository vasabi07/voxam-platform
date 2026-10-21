# CLAT Mock QP Generator — Plan (Issue 1)

**Scope:** QP generation only. This plan does NOT cover the text-exam UI
runner, the correction agent context-switch, or behavioral signal
capture — those are issues 2 and 3 (see
`docs/clat_text_exam_plan_2026-05-15.md`).

**Pre-reads:**
- `docs/clat_workspace_architecture.md` (canonical product model)
- `docs/clat_audit_2026-05-15.md` (full go-live punch list)
- `python/qp_agent.py` (existing learn-mode generator)
- `python/scripts/clat_content_generator.py` (CLAT-LR content pipeline)

---

## Framing

Two distinct QP shapes, two distinct generators:

| | **Mock (text exam)** | **Learn (voice exam)** |
|---|---|---|
| Goal | Replicate the actual CLAT exam | Help the user understand a topic |
| Surface | `/exam/[sessionId]/text` (issue 2) | `/exam/[sessionId]` voice runner |
| Structure | Exact section quotas, whole passages, fixed count (~120 Q) | Topic/section-focused, 5-15 Q, adaptive |
| Mastery bias | Light — gentle preference for weak-concept passages, but section quotas are inviolable | Heavy — 40% quota for weak concepts (existing behavior) |
| Generator | NEW: `python/mock_qp_agent.py` | EXISTING: `python/qp_agent.py` |
| LLM-driven? | No. Deterministic blueprint + sampling. | Yes. LLM plans selection. |

**Decision: separate file, not a mode flag on `qp_agent.py`.** Almost zero
overlapping logic; merging adds complexity for no gain.

---

## CLAT UG exam blueprint (representative)

Per CLAT consortium and recent (2023-2025) papers:

| Section | Passages | Questions | Notes |
|---|---|---|---|
| English Language | 5 | 22-26 | RC-style passages, comprehension + vocab + inference |
| Current Affairs & GK | 6 | 28-32 | Passage-based on a current-affairs topic |
| Legal Reasoning | 6 | 28-32 | Principle/fact pattern + 4-6 Qs |
| Logical Reasoning | 5 | 22-26 | Argument analysis + 4-5 Qs |
| Quantitative Techniques | 2 | 10-14 | Data-driven passage (charts/tables) + 5-6 Qs |
| **Total** | **~24** | **120** | 2 hours, MCQ, –0.25 negative marking |

Representative v1 blueprint we'll target:

```python
CLAT_UG_2026_BLUEPRINT = {
    "english_language":      {"passages": 5, "questions_per_passage": 5,  "total": 24},
    "current_affairs_gk":    {"passages": 6, "questions_per_passage": 5,  "total": 30},
    "legal_reasoning":       {"passages": 6, "questions_per_passage": 5,  "total": 30},
    "logical_reasoning":     {"passages": 5, "questions_per_passage": 5,  "total": 24},
    "quantitative":          {"passages": 2, "questions_per_passage": 6,  "total": 12},
    # total: 24 passages, 120 questions, 120 minutes
}
```

Stored as a versioned constant; future variants (`CLAT_PG_2026_BLUEPRINT`,
half-mock variants, sectional tests) are new constants without code
changes.

---

## Current state of CLAT content (audited 2026-05-15)

**Original assumption (wrong):** only Legal Reasoning had content.
**Reality:** content exists for all 5 sections as JSON batch files; most
just hasn't been ingested into Neo4j yet.

### Source (local JSON in `python/scripts/`)

| Section | JSON files | Passages | Questions | Generator |
|---|---|---|---|---|
| Legal Reasoning | `clat_legal_reasoning_batch{1-9}.json` | 80 | 400 | `clat_content_generator.py` |
| English Language | `clat_english_batch{1-10}.json` | 80 | 400 | `clat_english_content_generator.py` |
| Logical Reasoning | `clat_lr_batch{1-10}.json` (NB: `lr` = logical, not legal) | 80 | 400 | `clat_lr_content_generator.py` |
| Quantitative | `clat_qt_batch{1-10}.json` | 60 | 360 | `clat_qt_content_generator.py` |
| **Subtotal (curated)** | **39 files** | **300** | **1560** | |
| GK Daily | live scrape, 21 daily docs as of 2026-05-15 | ~190 blocks | ~232 | scraper agent |
| **GRAND TOTAL** | | **~490** | **~1790** | |

### Neo4j ingestion gap (2026-05-15)

| Section | In JSON | In Neo4j | Gap |
|---|---|---|---|
| Legal Reasoning | 80 / 400 Q | **80 / 400 Q** | ✓ Fully ingested |
| English | 80 / 400 Q | 8 / 40 Q | **9 batches pending** |
| Logical Reasoning | 80 / 400 Q | 8 / 40 Q | **9 batches pending** |
| Quantitative | 60 / 360 Q | 6 / 36 Q | **9 batches pending** |
| GK | live | 21 docs ingested | ✓ Growing daily |

**Real blocker before `mock_qp_agent.py`: ingest the 27 pending batches.**
Each generator already exists with `--batch <path>` CLI; just need a
bulk-ingest loop. Idempotent (MERGE) so safe to re-run.

### Passage representation in Neo4j

- One `ContentBlock` = one passage. Each passage has 5 Q (English/LR/legal) or 6 Q (Quant).
- Question ↔ ContentBlock link is `q.block_id = cb.block_id` (property match).
- `chapter_title` + `section_title` are denormalized properties on `ContentBlock` (string values, not edges to `:Section` / `:Chapter` nodes).
- `:Section` and `:Chapter` nodes exist for the curated docs but are NOT linked to `ContentBlock` via `:HAS_CONTENT_BLOCK` — they're orphan structure nodes (likely future use).
- `q.passage_id` is **not set** in the current schema. The `block_id` IS the passage identifier.

### Pool capacity (after pending ingest lands)

| Section | Passages | Per mock | Mocks before recycling |
|---|---|---|---|
| Legal Reasoning | 80 | 6 | ~13 |
| English | 80 | 5 | ~16 |
| Logical Reasoning | 80 | 5 | ~16 |
| Quantitative | 60 | 2 | ~30 |
| GK | growing, ~50-80 | 6 | 8-13+ |

**Plenty for 10+ unique mocks per user.** Pool capacity (Q4 from prior
draft) is no longer a real constraint.

---

## Resolved + remaining decisions

### Resolved by the 2026-05-15 Neo4j+JSON audit
- ~~Q1: Does GK have questions?~~ — **YES.** 7-13 Q per daily doc, 232 total, ContentBlocks IS passages.
- ~~Q2: Phasing — partial mock?~~ — **Moot.** All 5 sections have content (300 curated + GK live). Just need to bulk-ingest 27 pending batches.
- ~~Q4: Passage retirement window?~~ — **Not tight.** Post-ingest pools support ~13-30 unique mocks per section.

### Bug found + fixed during 2026-05-15 bulk ingest
The 3 generators (`clat_english_content_generator.py`, `clat_lr_content_generator.py`, `clat_qt_content_generator.py`) built `block_id` without including the batch number. Their JSON files reset passage IDs (P01-P08) every batch, so batch2's P01 MERGEd onto batch1's P01 and overwrote it. 10 batches collapsed to 1 batch's worth. Patched to `block_id = "{DOC_ID}::block::b{batch_num}::{passage_id}"`. Legal Reasoning's generator was untouched — its JSONs use globally unique passage IDs (P01-P80) so it was never affected. See CLAUDE.md "block_id gotcha" for details.

### Still to decide
- **GK sampling window.** Pool all daily docs / last 60 days only / per-mock seed of adjacent days. Recommend "last 60 days" — current-affairs-fresh.
- **Negative marking.** Real CLAT is –0.25 per wrong answer. Include in score (gross / penalty / net), show in UI, show in correction report. Downstream of generator — doesn't affect QP code.

---

## Schema changes

### Neo4j
**No schema change needed.** The `doc_id` already identifies the CLAT
section (`clat-ug-legal-reasoning`, `clat-ug-english`,
`clat-ug-logical-reasoning`, `clat-ug-quantitative-techniques`,
`clat-gk-daily-*`). Earlier proposal to add a `clat_section` property
was unnecessary.

Similar one-shot writes for GK + future sections. Indexed via:

```cypher
CREATE INDEX clat_section_idx IF NOT EXISTS
FOR (d:Document) ON (d.clat_section)
```

Each future content pipeline (`clat_english_generator.py`, etc.) sets the
property at creation.

### Postgres

`QuestionPaper` table already has `questions` JSON — no schema change.
Add a new `kind` enum column (or repurpose `type_of_qp`) on
`QuestionPaper` to distinguish `mock` from `learn`:

```prisma
enum QPKind { MOCK LEARN }

model QuestionPaper {
  ...
  kind  QPKind  @default(LEARN)
}
```

Used by the text-exam UI (issue 2) to render section dividers and the
mock timer/blueprint, and by the correction agent (issue 3) to pick the
right prompt.

---

## `mock_qp_agent.py` — design sketch

```python
# python/mock_qp_agent.py

class MockQPInputState(BaseModel):
    qp_id: str
    user_id: str
    blueprint: str = "clat_ug_2026"   # blueprint key; future-proof
    seed: Optional[int] = None        # for deterministic regeneration

    # populated by workflow
    selected_passages: list[dict] = []
    selected_questions: list[dict] = []
    # output written to Postgres + Redis under qp_id

BLUEPRINTS = {
    "clat_ug_2026": CLAT_UG_2026_BLUEPRINT,
}

def fetch_section_passages(state, section_key, spec):
    """Query Neo4j for available passages in this section, respecting:
       - passage retirement window (Q4)
       - light mastery bias (prefer passages whose concepts overlap user's weak set)
    Returns list of N passages worth of question groups."""
    ...

def assemble_mock(state):
    """For each section in the blueprint, fetch passages, expand to questions.
    Preserve passage groupings (no chunk-balancing, no LLM planning)."""
    ...

def store_mock_qp(state):
    """Same shape as qp_agent.store_in_redis + store_in_postgres,
    plus kind=MOCK + blueprint_id on the QuestionPaper row."""
    ...
```

Workflow (no LangGraph needed — it's deterministic):

```
fetch_blueprint
  → for each section: fetch_section_passages → expand_to_questions
  → assemble (section order: english, GK, legal, logical, quant — matches real CLAT)
  → store (Redis + Postgres)
```

Output question shape mirrors what the text-exam UI already expects
(`text-exam/[sessionId]/page.tsx:33-47`):

```python
{
    "question_id": "...",
    "text": "...",
    "question_type": "multiple_choice",
    "options": ["...", "...", "...", "..."],
    "correct_answer": "B",
    "key_points": [...],
    "tested_concepts": [...],
    "bloom_level": "...",
    "difficulty": "...",
    "expected_time": 1,                 # mock pace ≈ 1min/Q
    "section": "legal_reasoning",       # NEW — UI renders divider
    "passage_id": "P03",
    "passage_text": "...",
    "passage_chapter": "Constitutional Law",
    "passage_section": "Article 14 — Equality",
    "image_url": null,
}
```

The `section` field is the only **new** field on questions. Everything
else exists today.

---

## API surface

New endpoint:

```python
@app.post("/clat/mock-qp/create")
async def create_mock_qp(request_data: MockQPRequest, user: dict = Depends(verify_token)):
    """Generate a fresh CLAT mock QP for a user.

    Idempotent on (user_id, current in-flight ExamSession): if the user already
    has an IN_PROGRESS mock session, return its QP rather than minting a new one.
    """
```

Inputs: `{ blueprint: "clat_ug_2026" }` (defaults). The endpoint:

1. Verifies the user has a CLAT entitlement that allows a mock attempt
   (separate from voice minutes — TBD: does mock burn from the same
   quota or a separate counter? Open in entitlement design.)
2. Creates a `QuestionPaper` row with `kind=MOCK`, `product=CLAT`.
3. Creates an `ExamSession` row with `product=CLAT`, `interface=TEXT`,
   `mode=EXAM`.
4. Invokes `mock_qp_agent` to populate questions.
5. Returns `{ qp_id, session_id, thread_id, duration_minutes }`.

The text-exam runner (issue 2) calls `/text-exam/start` with these IDs;
the start handler stays product-agnostic.

---

## What this plan does NOT do

- Does not build the text-exam UI for CLAT (issue 2)
- Does not modify the correction agent (issue 3)
- Does not add Tier-1 behavioral signal capture (issue 2)
- Does not curate new content for the missing sections (parallel content track)
- Does not touch voice-exam QP generation (`qp_agent.py` stays as-is)
- Does not change Razorpay anything (separate phase after issues 1-3)

---

## Suggested execution order (within issue 1)

0. **Bulk-ingest pending batches** (the real Step 0). 27 batches across
   English/Logical/Quant. Each generator has `--batch <file>` CLI;
   they're idempotent (Cypher MERGE) so safe to re-run if interrupted.
   Cost: OpenAI embeddings only (~$0.50 total at ~300 passages × ~5 Q
   each × `text-embedding-3-small` pricing). Time: ~20-30 minutes.
1. **Add `QPKind` enum + `kind` column** to `QuestionPaper` (Prisma migration)
2. **Decide GK sampling strategy** (open decision 1 above)
3. **Write `mock_qp_agent.py`**:
   - Blueprint constant (`CLAT_UG_2026_BLUEPRINT`)
   - Sample ContentBlocks per section doc_id; per block, fetch all linked Questions
   - Emit `section` (= doc_id), `passage_chapter` (= cb.chapter_title), `passage_section` (= cb.section_title), `passage_text` (= cb.combined_context) on each question
   - No LLM call needed (deterministic blueprint + sampling)
4. **Add `/clat/mock-qp/create` endpoint** in `python/api.py`
5. **Smoke test** end-to-end: create mock → load in workspace text-exam runner (temporary path) → verify section grouping
6. **Decision gate**: open issue 2 (CLAT text-exam runner)
