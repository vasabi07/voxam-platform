"""
Backfill REQUIRES edges across all CLAT-LR batches.

The original `clat_content_generator.py` persist function only creates a REQUIRES
edge when both the dependent concept and the prerequisite concept already exist
as Concept nodes. Prereqs declared in earlier batches that referenced parent
concepts (e.g., Right to Equality -> Fundamental Rights) silently failed when the
parent was not yet taught by any passage.

This script idempotently re-applies all prereq declarations across all batches,
so that once all parent concepts have been added (by later batches), the edges
form correctly.

Idempotent: re-running has no effect (MERGE on existing edges).

Usage:
    cd python && uv run python scripts/backfill_clat_prereqs.py
"""
import json
import os
from pathlib import Path

from dotenv import load_dotenv
from neo4j import GraphDatabase

load_dotenv()

SCRIPT_DIR = Path(__file__).parent
DOC_ID = "clat-ug-legal-reasoning"


def main():
    batch_files = sorted(SCRIPT_DIR.glob("clat_legal_reasoning_batch*.json"))
    print(f"Found {len(batch_files)} batch files")

    all_prereqs: list[tuple[str, str, str]] = []  # (passage_id, concept, prereq)
    for bf in batch_files:
        batch = json.loads(bf.read_text())
        for passage in batch["passages"]:
            for concept_name, prereqs in passage.get("concepts_prerequisites", {}).items():
                for prereq_name in prereqs:
                    all_prereqs.append((passage["id"], concept_name, prereq_name))

    print(f"Total prereq declarations across all batches: {len(all_prereqs)}")

    driver = GraphDatabase.driver(
        os.getenv("NEO4J_URI"),
        auth=(os.getenv("NEO4J_USER"), os.getenv("NEO4J_PASSWORD")),
    )

    created = 0
    missing = []
    with driver.session() as session:
        before = session.run(
            "MATCH (c1:Concept {doc_id:$doc_id})-[r:REQUIRES]->(c2:Concept) RETURN count(r) as c",
            doc_id=DOC_ID,
        ).single()["c"]

        for passage_id, concept_name, prereq_name in all_prereqs:
            result = session.run(
                """
                OPTIONAL MATCH (c1:Concept {name: $name, doc_id: $doc_id})
                OPTIONAL MATCH (c2:Concept {name: $prereq_name, doc_id: $doc_id})
                WITH c1, c2
                WHERE c1 IS NOT NULL AND c2 IS NOT NULL AND c1 <> c2
                MERGE (c1)-[r:REQUIRES]->(c2)
                RETURN c1.name as c1, c2.name as c2
                """,
                name=concept_name,
                prereq_name=prereq_name,
                doc_id=DOC_ID,
            ).single()
            if not result:
                missing.append((passage_id, concept_name, prereq_name))

        after = session.run(
            "MATCH (c1:Concept {doc_id:$doc_id})-[r:REQUIRES]->(c2:Concept) RETURN count(r) as c",
            doc_id=DOC_ID,
        ).single()["c"]
        created = after - before

    print(f"REQUIRES edges before: {before}")
    print(f"REQUIRES edges after:  {after}")
    print(f"New edges created:     {created}")
    if missing:
        print(f"\n{len(missing)} prereq declarations could not be created (concept node missing):")
        for pid, c, p in missing[:20]:
            print(f"  [{pid}] {c} -> {p}")
        if len(missing) > 20:
            print(f"  ... and {len(missing) - 20} more")

    driver.close()


if __name__ == "__main__":
    main()
