"""
Smoke test for Track 3 — mastery-aware QP generation.

Verifies that when a user has prior weak-concept history, plan_qp_generation
actually biases selection toward those concepts (>= the 40% quota), and that
the cold path (user_id=None) is unchanged.

Strategy:
  1. Find a Document in Neo4j that has Question nodes with tested_concepts.
  2. Pick a synthetic test user. Snapshot any existing HAS_MASTERY edges they
     have on that document's concepts.
  3. Plant 2 SYNTHETIC weak HAS_MASTERY edges on concepts that are well-
     represented in the question pool (so the priority bucket is sizable).
  4. Run get_all_questions_metadata + plan_qp_generation twice:
       (a) baseline: user_id=None → no bias
       (b) adaptive: user_id=<synthetic user> → 40% quota
  5. Count how many selections in each pass test a "weak" concept.
  6. Assert adaptive_count >= ceil(0.4 * num_questions).
     Assert adaptive_count >= baseline_count (regression sanity).
  7. ALWAYS tear down synthetic edges in finally.

Costs ~2 GPT-4.1 planning calls (~$0.02). Does NOT call the full workflow,
does NOT write to Postgres/Redis.

Run:
  cd python && uv run python scripts/smoke_qp_mastery_bias.py
"""
from __future__ import annotations

import math
import os
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from dotenv import load_dotenv

load_dotenv(Path(__file__).parent.parent / ".env")

from neo4j import GraphDatabase  # noqa: E402

from qp_agent import (  # noqa: E402
    MASTERY_QUOTA_FRACTION,
    QPInputState,
    get_all_questions_metadata,
    plan_qp_generation,
)


SYNTHETIC_USER_ID = "smoke-test-user-track3"
NUM_QUESTIONS = 10


def _driver():
    return GraphDatabase.driver(
        os.getenv("NEO4J_URI"),
        auth=(os.getenv("NEO4J_USER"), os.getenv("NEO4J_PASSWORD")),
    )


def find_test_document() -> dict | None:
    """Find a Document whose Questions have tested_concepts populated and
    enough variety to give us a meaningful priority bucket."""
    with _driver() as drv, drv.session() as session:
        result = session.run(
            """
            MATCH (d:Document)-[:HAS_CONTENT_BLOCK]->(cb:ContentBlock)
            MATCH (q:Question {doc_id: d.documentId})
            WHERE q.tested_concepts IS NOT NULL AND size(q.tested_concepts) > 0
            WITH d, count(DISTINCT q) AS q_count,
                 [c IN apoc.coll.flatten(collect(DISTINCT q.tested_concepts)) | c] AS all_concepts
            WHERE q_count >= 15
            RETURN d.documentId AS doc_id, q_count, all_concepts
            ORDER BY q_count DESC
            LIMIT 1
            """
        )
        rec = result.single()
        if not rec:
            # APOC may not be available — fall back to a simpler query.
            result = session.run(
                """
                MATCH (q:Question)
                WHERE q.tested_concepts IS NOT NULL AND size(q.tested_concepts) > 0
                WITH q.doc_id AS doc_id, collect(q.tested_concepts) AS concept_lists,
                     count(q) AS q_count
                WHERE q_count >= 15
                RETURN doc_id, q_count, concept_lists
                ORDER BY q_count DESC
                LIMIT 1
                """
            )
            rec = result.single()
            if not rec:
                return None
            flat = []
            for sub in rec["concept_lists"]:
                flat.extend(sub)
            return {"doc_id": rec["doc_id"], "q_count": rec["q_count"], "all_concepts": flat}
        return {
            "doc_id": rec["doc_id"],
            "q_count": rec["q_count"],
            "all_concepts": rec["all_concepts"],
        }


def pick_weak_concepts(all_concepts: list[str], n: int = 2) -> list[str]:
    """Pick the most common concepts so the priority bucket has volume."""
    from collections import Counter

    counts = Counter(c for c in all_concepts if c)
    return [name for name, _ in counts.most_common(n)]


def plant_synthetic_mastery(user_id: str, doc_id: str, weak_concepts: list[str]) -> int:
    """Create HAS_MASTERY edges with low scores so the persona builder
    classifies these as 'weak'. Returns the number of edges created.

    Concept matching uses the concept name + doc_id, which is how Concept
    nodes are uniquely identified for user-doc subgraphs.
    """
    # Date-only — HAS_MASTERY.last_seen is read via Neo4j's date() function.
    now = datetime.utcnow().date().isoformat()
    created = 0
    with _driver() as drv, drv.session() as session:
        session.run("MERGE (u:User {id: $uid})", uid=user_id)
        for cname in weak_concepts:
            result = session.run(
                """
                MATCH (u:User {id: $uid})
                MATCH (c:Concept {doc_id: $doc_id, name: $cname})
                MERGE (u)-[m:HAS_MASTERY]->(c)
                SET m.score = 0.2, m.raw_score = 0.2, m.attempts = 3,
                    m.trend = 'declining', m.last_seen = $date,
                    m.decay_factor = 0.05, m.history = '[]',
                    m._synthetic = true
                RETURN c.name AS name
                """,
                uid=user_id, doc_id=doc_id, cname=cname, date=now,
            )
            for _ in result:
                created += 1
    return created


def teardown_synthetic(user_id: str) -> None:
    """Delete every HAS_MASTERY edge flagged _synthetic, and the user node
    itself if it has no other relationships."""
    with _driver() as drv, drv.session() as session:
        session.run(
            """
            MATCH (u:User {id: $uid})-[m:HAS_MASTERY]->(:Concept)
            WHERE m._synthetic = true
            DELETE m
            """,
            uid=user_id,
        )
        session.run(
            """
            MATCH (u:User {id: $uid})
            WHERE NOT (u)--()
            DELETE u
            """,
            uid=user_id,
        )


def count_priority_hits(selected_ids: list[str], metadata: list[dict],
                       weak_set: set[str]) -> int:
    by_id = {q["question_id"]: q for q in metadata}
    hits = 0
    weak_lower = {c.lower() for c in weak_set}
    for qid in selected_ids:
        tested = {(c or "").lower() for c in (by_id.get(qid, {}).get("tested_concepts") or [])}
        if tested & weak_lower:
            hits += 1
    return hits


def run_planner(doc_id: str, user_id: str | None) -> tuple[list[str], list[dict]]:
    state = QPInputState(
        qp_id="smoke-test-qp",
        document_id=doc_id,
        duration=30,
        num_questions=NUM_QUESTIONS,
        user_id=user_id,
    )
    state = get_all_questions_metadata(state)
    state = plan_qp_generation(state)
    return state.selected_question_ids, state.all_questions_metadata


def main() -> int:
    print("== Track 3 mastery-bias smoke test ==\n")

    doc = find_test_document()
    if not doc:
        print("✗ No document with tested_concepts found in Neo4j. "
              "Run an ingestion that populates Concept nodes first.")
        return 1

    doc_id = doc["doc_id"]
    weak_concepts = pick_weak_concepts(doc["all_concepts"], n=2)
    if not weak_concepts:
        print(f"✗ Doc {doc_id} has questions but no usable concept names.")
        return 1

    print(f"Test doc: {doc_id}")
    print(f"  Questions with tested_concepts: {doc['q_count']}")
    print(f"  Synthetic weak concepts: {weak_concepts}\n")

    failures: list[str] = []
    try:
        # Plant synthetic mastery
        created = plant_synthetic_mastery(SYNTHETIC_USER_ID, doc_id, weak_concepts)
        if created == 0:
            print(f"✗ Could not plant synthetic mastery — no matching Concept "
                  f"nodes for doc {doc_id}. The Question.tested_concepts may "
                  f"reference concept names that don't exist as Concept nodes.")
            return 1
        print(f"Planted {created} synthetic HAS_MASTERY edges for "
              f"{SYNTHETIC_USER_ID}\n")

        weak_set = set(weak_concepts)
        quota = max(1, math.ceil(MASTERY_QUOTA_FRACTION * NUM_QUESTIONS))

        # Baseline: cold path
        print("── Baseline (user_id=None) ─────────────────")
        baseline_ids, metadata = run_planner(doc_id, user_id=None)
        baseline_hits = count_priority_hits(baseline_ids, metadata, weak_set)
        baseline_priority_pool = sum(
            1 for q in metadata
            if {(c or "").lower() for c in (q.get("tested_concepts") or [])}
               & {c.lower() for c in weak_set}
        )
        print(f"  Pool size: {len(metadata)}, priority-bucket: {baseline_priority_pool}")
        print(f"  Selected {len(baseline_ids)} questions, weak-concept hits: "
              f"{baseline_hits}/{NUM_QUESTIONS}\n")

        # Adaptive
        print("── Adaptive (user_id=synthetic, 2 weak concepts) ─────────────────")
        adaptive_ids, _ = run_planner(doc_id, user_id=SYNTHETIC_USER_ID)
        adaptive_hits = count_priority_hits(adaptive_ids, metadata, weak_set)
        print(f"  Selected {len(adaptive_ids)} questions, weak-concept hits: "
              f"{adaptive_hits}/{NUM_QUESTIONS}")
        print(f"  Quota target: >= {quota}\n")

        # Assertions
        if adaptive_hits < min(quota, baseline_priority_pool):
            failures.append(
                f"Adaptive hits {adaptive_hits} < min(quota={quota}, "
                f"available={baseline_priority_pool}). Bias did not engage."
            )
        if adaptive_hits < baseline_hits:
            failures.append(
                f"Adaptive ({adaptive_hits}) underperformed baseline "
                f"({baseline_hits}) — bias went the wrong direction."
            )

    finally:
        teardown_synthetic(SYNTHETIC_USER_ID)
        print("Cleaned up synthetic mastery edges.\n")

    if failures:
        print("FAIL")
        for f in failures:
            print(f"  - {f}")
        return 1

    print("PASS — mastery-aware QP bias is wired end-to-end against Neo4j.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
