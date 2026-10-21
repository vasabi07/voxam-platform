"""
CLAT mock QP generator.

Mock = full replica of the actual CLAT UG exam (section quotas, whole-passage
groupings, ~120 Q across 5 sections). Voice/learn QP generation stays in
`qp_agent.py`. These are intentionally separate.

Key differences from qp_agent.py:
- No LLM call — deterministic blueprint + random sampling.
- Section-first, passage-grouped. ContentBlock IS a passage; we sample whole
  blocks and take all linked Questions.
- Question-to-block link is via the `q.block_id = cb.block_id` property match
  (no Cypher edge between Question and ContentBlock in our schema).
- GK is special: 1 Q per block instead of 5; we sample more blocks. Restricted
  to the last `gk_window_days` to keep current affairs on-syllabus.

Entry point: `generate_mock_qp(qp_id, user_id, seed=None)`. Writes to
Redis (`qp:{qp_id}:questions`, 4h TTL) and Postgres (`QuestionPaper` row
with `kind=MOCK`, `status=READY`).

CLI: `uv run python mock_qp_agent.py` runs a self-test (no DB writes).
"""

import os
import random
from collections import Counter, defaultdict
from typing import Optional

from dotenv import load_dotenv
from neo4j import GraphDatabase

load_dotenv()

NEO4J_URI = (os.getenv("NEO4J_URI") or "").strip()
NEO4J_USER = (os.getenv("NEO4J_USER") or "").strip()
NEO4J_PASSWORD = (os.getenv("NEO4J_PASSWORD") or "").strip()


# CLAT UG 2026 blueprint. Real CLAT papers vary 22-26 Q per section; this
# targets the mid-point to match the consortium's section weight. 120 Q
# total, 120 min. Section order matches the real paper.
CLAT_UG_2026_BLUEPRINT: dict[str, dict] = {
    "english_language": {
        "doc_id": "clat-ug-english",
        "passages": 5,
        "questions_per_passage": 5,  # 25 Q
        "order": 1,
    },
    "current_affairs_gk": {
        # Assume GK will be curated with the same shape as other sections
        # (passage + 5 Qs). Until the `clat-gk-passages` doc is populated
        # via clat_gk_content_generator.py, this section sources 0 questions
        # and the mock will be 90 Q (4 sections) instead of 120 Q.
        # The `clat-gk-daily-*` daily-scrape docs are NOT used for mocks
        # because their 1-Q-per-story shape doesn't match real CLAT GK.
        "doc_id": "clat-gk-passages",
        "passages": 6,
        "questions_per_passage": 5,  # 30 Q when curated
        "order": 2,
    },
    "legal_reasoning": {
        "doc_id": "clat-ug-legal-reasoning",
        "passages": 6,
        "questions_per_passage": 5,  # 30 Q
        "order": 3,
    },
    "logical_reasoning": {
        "doc_id": "clat-ug-logical-reasoning",
        "passages": 5,
        "questions_per_passage": 5,  # 25 Q
        "order": 4,
    },
    "quantitative": {
        "doc_id": "clat-ug-quantitative-techniques",
        "passages": 2,
        "questions_per_passage": 6,  # 12 Q
        "order": 5,
    },
}
# Subtotal: 25 + 28 + 30 + 25 + 12 = 120 Q

DEFAULT_DURATION_MINUTES = 120

BLUEPRINTS = {"clat_ug_2026": CLAT_UG_2026_BLUEPRINT}


def get_driver():
    if not NEO4J_URI:
        raise RuntimeError("NEO4J_URI not set")
    return GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))


def _sample_curated_blocks(session, doc_id: str, n: int, min_qs: int, rng: random.Random) -> list[dict]:
    """Sample N ContentBlocks from a curated section doc.

    Each block must have at least `min_qs` Questions linked to it (filters
    out blocks that aren't full passages).
    """
    rows = list(session.run(
        """
        MATCH (q:Question {doc_id: $doc_id}), (cb:ContentBlock)
        WHERE q.block_id = cb.block_id
        WITH cb, count(q) AS qcount
        WHERE qcount >= $min_qs
        RETURN cb.block_id           AS block_id,
               cb.combined_context   AS passage_text,
               cb.chapter_title      AS chapter_title,
               cb.section_title      AS section_title,
               $doc_id               AS doc_id
        """,
        doc_id=doc_id, min_qs=min_qs,
    ))
    if not rows:
        return []
    if len(rows) < n:
        print(f"⚠️ {doc_id}: only {len(rows)} eligible blocks; requested {n}")
        n = len(rows)
    return [
        {
            "block_id": r["block_id"],
            "passage_text": r["passage_text"] or "",
            "passage_chapter": r["chapter_title"] or "",
            "passage_section": r["section_title"] or "",
            "doc_id": r["doc_id"],
        }
        for r in rng.sample(rows, n)
    ]


def _sample_gk_blocks(session, doc_prefix: str, n: int, window_days: int, rng: random.Random) -> list[dict]:
    """Sample N GK ContentBlocks from the union of daily docs, restricted
    to the last `window_days` to keep current-affairs fresh.

    `scrape_date` lives on the ContentBlock (string `YYYY-MM-DD`).
    """
    rows = list(session.run(
        """
        MATCH (q:Question), (cb:ContentBlock)
        WHERE q.doc_id STARTS WITH $doc_prefix
          AND q.block_id = cb.block_id
          AND cb.scrape_date IS NOT NULL
          AND date(cb.scrape_date) >= date() - duration({days: $window_days})
        WITH DISTINCT cb, q
        RETURN cb.block_id           AS block_id,
               cb.combined_context   AS passage_text,
               cb.chapter_title      AS chapter_title,
               cb.section_title      AS section_title,
               q.doc_id              AS doc_id
        """,
        doc_prefix=doc_prefix, window_days=window_days,
    ))
    if not rows:
        # Fall back to ignoring the window if nothing matches (e.g., fresh DB).
        rows = list(session.run(
            """
            MATCH (q:Question), (cb:ContentBlock)
            WHERE q.doc_id STARTS WITH $doc_prefix
              AND q.block_id = cb.block_id
            WITH DISTINCT cb, q
            RETURN cb.block_id         AS block_id,
                   cb.combined_context AS passage_text,
                   cb.chapter_title    AS chapter_title,
                   cb.section_title    AS section_title,
                   q.doc_id            AS doc_id
            """,
            doc_prefix=doc_prefix,
        ))
        if rows:
            print(f"⚠️ GK window of {window_days}d empty; falling back to full pool")
    if len(rows) < n:
        print(f"⚠️ GK: only {len(rows)} eligible blocks; requested {n}")
        n = len(rows)
    if not rows:
        return []
    return [
        {
            "block_id": r["block_id"],
            "passage_text": r["passage_text"] or "",
            "passage_chapter": r["chapter_title"] or "",
            "passage_section": r["section_title"] or "",
            "doc_id": r["doc_id"],
        }
        for r in rng.sample(rows, n)
    ]


def _fetch_questions_for_blocks(session, block_ids: list[str]) -> dict[str, list[dict]]:
    """Bulk-fetch Questions for a set of block_ids. Returns dict keyed by block_id."""
    if not block_ids:
        return {}
    rows = list(session.run(
        """
        MATCH (q:Question) WHERE q.block_id IN $block_ids
        RETURN q.block_id        AS block_id,
               q.question_id     AS question_id,
               q.text            AS text,
               q.options         AS options,
               q.correct_answer  AS correct_answer,
               q.key_points      AS key_points,
               q.tested_concepts AS tested_concepts,
               q.bloom_level     AS bloom_level,
               q.difficulty      AS difficulty,
               q.question_type   AS question_type,
               q.expected_time   AS expected_time
        """,
        block_ids=block_ids,
    ))
    by_block: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        by_block[r["block_id"]].append({
            "question_id":     r["question_id"],
            "text":            r["text"],
            "options":         r["options"] or [],
            "correct_answer":  r["correct_answer"],
            "key_points":      r["key_points"] or [],
            "tested_concepts": r["tested_concepts"] or [],
            "bloom_level":     r["bloom_level"],
            "difficulty":      r["difficulty"],
            "question_type":   r["question_type"] or "multiple_choice",
            "expected_time":   r["expected_time"] or 1,
        })
    return dict(by_block)


def assemble_mock(blueprint_key: str = "clat_ug_2026", seed: Optional[int] = None) -> list[dict]:
    """Produce the ordered question list for a CLAT mock paper.

    No DB writes — caller persists. Returns flat list of question dicts in
    real CLAT section order, with `section` + passage metadata on each.
    """
    blueprint = BLUEPRINTS[blueprint_key]
    rng = random.Random(seed)

    driver = get_driver()
    try:
        with driver.session() as s:
            # 1. Sample blocks per section
            sections_ordered = sorted(blueprint.items(), key=lambda kv: kv[1]["order"])
            section_blocks: list[tuple[str, list[dict]]] = []
            all_block_ids: list[str] = []
            for section_key, spec in sections_ordered:
                blocks = _sample_curated_blocks(
                    s, spec["doc_id"], spec["passages"],
                    spec["questions_per_passage"], rng,
                )
                section_blocks.append((section_key, blocks))
                all_block_ids.extend(b["block_id"] for b in blocks)

            # 2. Bulk-fetch all Questions for selected blocks
            qs_by_block = _fetch_questions_for_blocks(s, all_block_ids)
    finally:
        driver.close()

    # 3. Flatten in section order, preserving passage groupings
    out: list[dict] = []
    for section_key, blocks in section_blocks:
        for b in blocks:
            qs = qs_by_block.get(b["block_id"], [])
            # Stable order within a passage so renumbering is deterministic
            qs_sorted = sorted(qs, key=lambda q: (q.get("question_id") or ""))
            for q in qs_sorted:
                out.append({
                    **q,
                    "section":         section_key,
                    "context":         b["passage_text"],   # text-exam UI also reads this
                    "passage_id":      b["block_id"],
                    "passage_text":    b["passage_text"],
                    "passage_chapter": b["passage_chapter"],
                    "passage_section": b["passage_section"],
                    "image_key":       None,
                    "image_url":       None,
                })
    return out


def store_in_redis(qp_id: str, questions: list[dict]) -> None:
    from redis import Redis
    r = Redis.from_url(os.getenv("REDIS_URI", "redis://localhost:6379"), decode_responses=True)
    r.json().set(f"qp:{qp_id}:questions", "$", questions)
    r.expire(f"qp:{qp_id}:questions", 4 * 60 * 60)
    print(f"✅ Redis: stored {len(questions)} questions under qp:{qp_id}")


def store_in_postgres(qp_id: str, questions: list[dict]) -> None:
    from supabase import create_client
    from lib.supabase_client import with_updated_at

    sb = create_client(
        os.getenv("NEXT_PUBLIC_SUPABASE_URL"),
        os.getenv("SUPABASE_SERVICE_ROLE_KEY"),
    )
    sb.table("QuestionPaper").update(with_updated_at({
        "status":    "READY",
        "kind":      "MOCK",
        "questions": questions,
    })).eq("id", qp_id).execute()
    print(f"✅ Postgres: QuestionPaper {qp_id} → READY, kind=MOCK, {len(questions)} Q")


def generate_mock_qp(qp_id: str, user_id: str, seed: Optional[int] = None,
                     blueprint_key: str = "clat_ug_2026") -> list[dict]:
    """Top-level. Assemble + persist a CLAT mock QP.

    Assumes the caller has already created the QuestionPaper row (so
    `kind` gets updated in place rather than inserted).
    """
    questions = assemble_mock(blueprint_key=blueprint_key, seed=seed)
    store_in_redis(qp_id, questions)
    store_in_postgres(qp_id, questions)
    return questions


if __name__ == "__main__":
    # Self-test: assemble only (no DB writes). Verifies counts + grouping.
    questions = assemble_mock(seed=42)
    print(f"\n📊 Mock assembled: {len(questions)} questions")
    print("Section breakdown:")
    for section, count in sorted(
        Counter(q["section"] for q in questions).items(),
        key=lambda kv: CLAT_UG_2026_BLUEPRINT[kv[0]]["order"],
    ):
        passages = len({q["passage_id"] for q in questions if q["section"] == section})
        print(f"  {section:<25}  {passages:>2} passages  {count:>3} Q")
    if questions:
        print("\nFirst question sample:")
        q0 = questions[0]
        print(f"  section:         {q0['section']}")
        print(f"  passage_chapter: {q0['passage_chapter']}")
        print(f"  passage_section: {q0['passage_section']}")
        print(f"  question_id:     {q0['question_id']}")
        print(f"  text (60 chars): {(q0['text'] or '')[:60]}...")
        print(f"  correct_answer:  {q0['correct_answer']}")
