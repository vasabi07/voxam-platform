"""
Setup Neo4j indexes and constraints for the Student Memory System.

Creates:
- Concept node: unique constraint + vector/fulltext/property indexes
- Question node: unique constraint + property indexes

Run once: uv run python scripts/setup_neo4j_indexes.py
"""
import os
from dotenv import load_dotenv
from neo4j import GraphDatabase

load_dotenv()

NEO4J_URI = os.getenv("NEO4J_URI")
NEO4J_USER = os.getenv("NEO4J_USER")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD")


def setup_indexes():
    driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))

    statements = [
        # Constraints
        "CREATE CONSTRAINT concept_id_unique IF NOT EXISTS FOR (c:Concept) REQUIRE c.concept_id IS UNIQUE",
        "CREATE CONSTRAINT question_id_unique IF NOT EXISTS FOR (q:Question) REQUIRE q.question_id IS UNIQUE",

        # Vector index for concept embeddings (cosine similarity, 1536-dim)
        """CREATE VECTOR INDEX conceptEmbeddingIdx IF NOT EXISTS
           FOR (c:Concept) ON (c.embedding)
           OPTIONS {indexConfig: {`vector.dimensions`: 1536, `vector.similarity_function`: 'cosine'}}""",

        # Fulltext index for concept name/description search
        "CREATE FULLTEXT INDEX conceptNameIdx IF NOT EXISTS FOR (c:Concept) ON EACH [c.name, c.description]",

        # Property indexes for fast lookups
        "CREATE INDEX concept_doc_idx IF NOT EXISTS FOR (c:Concept) ON (c.doc_id)",
        "CREATE INDEX question_doc_idx IF NOT EXISTS FOR (q:Question) ON (q.doc_id)",
        "CREATE INDEX question_block_idx IF NOT EXISTS FOR (q:Question) ON (q.block_id)",
        # Question -> passage is a property join (q.block_id = cb.block_id), used
        # by mock_qp_agent and retrieval; without this the ContentBlock side scans.
        "CREATE INDEX contentblock_block_idx IF NOT EXISTS FOR (cb:ContentBlock) ON (cb.block_id)",
        "CREATE INDEX document_id_idx IF NOT EXISTS FOR (d:Document) ON (d.documentId)",
        "CREATE INDEX user_id_idx IF NOT EXISTS FOR (u:User) ON (u.id)",
    ]

    with driver.session() as session:
        for stmt in statements:
            try:
                session.run(stmt)
                print(f"  OK: {stmt[:80]}...")
            except Exception as e:
                print(f"  SKIP: {stmt[:60]}... ({e})")

    driver.close()
    print("\nDone — Neo4j indexes/constraints configured.")


if __name__ == "__main__":
    setup_indexes()
