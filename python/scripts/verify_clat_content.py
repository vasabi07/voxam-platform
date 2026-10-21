"""
CLAT content health check.

Reads Neo4j and prints per-section counts: ContentBlocks, Questions,
distinct passages (block_ids), Q-per-block distribution.

Use after a bulk ingest to verify the expected number of passages
landed, and that no batch-collision bug has collapsed multiple batches
onto one node (see CLAUDE.md "block_id gotcha").

Usage:
    uv run python scripts/verify_clat_content.py

Exit code 0 if all sections meet their floor pool sizes (see EXPECTED
below); 1 otherwise.
"""

import os
import sys
from collections import Counter

from dotenv import load_dotenv
from neo4j import GraphDatabase

load_dotenv()

NEO4J_URI = (os.getenv("NEO4J_URI") or "").strip()
NEO4J_USER = (os.getenv("NEO4J_USER") or "").strip()
NEO4J_PASSWORD = (os.getenv("NEO4J_PASSWORD") or "").strip()

# Floors below which we consider a section "under-populated" — exit non-zero.
# These match the JSON pool sizes as of 2026-05-15. Bump when more content
# is curated.
EXPECTED = {
    "clat-ug-english":                {"min_passages": 80, "min_questions": 400},
    "clat-ug-legal-reasoning":        {"min_passages": 80, "min_questions": 400},
    "clat-ug-logical-reasoning":      {"min_passages": 80, "min_questions": 400},
    "clat-ug-quantitative-techniques":{"min_passages": 60, "min_questions": 360},
}


def main() -> int:
    if not NEO4J_URI:
        print("error: NEO4J_URI not set")
        return 2

    driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))
    bad = []
    try:
        with driver.session() as s:
            print(f"{'doc_id':<40} {'passages':>10} {'questions':>10} {'Q/passage histogram':>30}")
            print("-" * 95)
            for doc_id, want in EXPECTED.items():
                rows = list(s.run(
                    """
                    MATCH (q:Question {doc_id: $doc_id}), (cb:ContentBlock)
                    WHERE q.block_id = cb.block_id
                    RETURN cb.block_id AS block_id, count(q) AS qs
                    """,
                    doc_id=doc_id,
                ))
                passages = len(rows)
                questions = sum(r["qs"] for r in rows)
                hist = Counter(r["qs"] for r in rows)
                hist_str = ", ".join(f"{k}Q×{v}" for k, v in sorted(hist.items()))
                status = " " if passages >= want["min_passages"] and questions >= want["min_questions"] else "✗"
                print(f"{status} {doc_id:<38} {passages:>10} {questions:>10} {hist_str:>30}")
                if status == "✗":
                    bad.append(doc_id)

            # GK is unbounded (grows daily) — just report.
            gk = s.run(
                """
                MATCH (q:Question), (cb:ContentBlock)
                WHERE q.doc_id STARTS WITH 'clat-gk-daily-'
                  AND q.block_id = cb.block_id
                RETURN count(DISTINCT cb) AS passages,
                       count(q) AS questions,
                       count(DISTINCT q.doc_id) AS daily_docs
                """
            ).single()
            print(f"  {'clat-gk-daily-*':<38} {gk['passages']:>10} {gk['questions']:>10}  ({gk['daily_docs']} daily docs)")

            total = s.run("MATCH (n) RETURN count(n) AS t").single()["t"]
            print(f"\nTotal nodes in graph: {total}")

    finally:
        driver.close()

    if bad:
        print(f"\n✗ Under-populated sections: {bad}")
        print("  Run the matching ingest:")
        print("    uv run python scripts/clat_<sec>_content_generator.py --batch scripts/clat_<sec>_batchN.json")
        return 1

    print("\n✓ All curated sections meet expected pool sizes.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
