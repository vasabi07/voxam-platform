"""
CLAT UG Legal Reasoning — Content Generator + Verification + Neo4j Persistence

Usage:
    # Verify only (no Neo4j writes)
    uv run python scripts/clat_content_generator.py --verify-only

    # Full run: verify + generate embeddings + persist to Neo4j
    uv run python scripts/clat_content_generator.py

    # Delete all CLAT content from Neo4j (clean slate)
    uv run python scripts/clat_content_generator.py --delete
"""

import json
import os
import re
import sys
import argparse
from datetime import datetime
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

from dotenv import load_dotenv
from neo4j import GraphDatabase
from openai import OpenAI

load_dotenv()

# ─── Config ───────────────────────────────────────────────────────────────────

SCRIPT_DIR = Path(__file__).parent
REFERENCE_DB_PATH = SCRIPT_DIR / "clat_legal_reference.json"
BATCH_PATH = SCRIPT_DIR / "clat_legal_reasoning_batch1.json"

EMBED_MODEL = "text-embedding-3-small"  # 1536 dims, matches existing pipeline

NEO4J_URI = os.getenv("NEO4J_URI")
NEO4J_USER = os.getenv("NEO4J_USER")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD")

openai_client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))


# ─── Reference DB Loading ─────────────────────────────────────────────────────

def load_reference_db() -> dict:
    with open(REFERENCE_DB_PATH) as f:
        return json.load(f)


def build_citation_index(ref_db: dict) -> dict:
    """Build a lookup index for verification: case names, article numbers, section numbers."""
    index = {
        "cases": {},       # normalized name -> case dict
        "articles": set(), # "article 14", "article 19", etc.
        "sections": set(), # "section 299", "section 15", etc.
    }

    # Index cases
    for case in ref_db.get("cases", []):
        # Normalize: lowercase, strip punctuation
        name = case["name"].lower().strip()
        index["cases"][name] = case
        # Also index short forms (e.g., "Anwar Ali Sarkar" from "State of West Bengal v Anwar Ali Sarkar")
        if " v " in name:
            parts = name.split(" v ", 1)
            for part in parts:
                part = part.strip()
                if len(part) > 5:  # Skip very short fragments
                    index["cases"][part] = case

    # Index statutes
    for statute_key, statute in ref_db.get("statutes", {}).items():
        for provision_key, provision in statute.items():
            # Extract "article 14" from "article_14", "section 299" from "section_299"
            match = re.match(r"(article|section|clause)_(\w+)", provision_key)
            if match:
                kind, num = match.groups()
                key = f"{kind}s" if kind != "clause" else "articles"
                index[key].add(f"{kind} {num}".lower())
                # Also add base number (e.g., "section 2" for "section_2_a")
                base_num = re.match(r"(\d+)", num)
                if base_num:
                    index[key].add(f"{kind} {base_num.group(1)}".lower())

            # Also index old section numbers from "old_ipc", "old_crpc", "old_iea" fields
            if isinstance(provision, dict):
                for old_field in ("old_ipc", "old_crpc", "old_iea"):
                    if old_field in provision:
                        old_ref = provision[old_field]
                        old_match = re.match(r"Section\s+(\d+[A-Z]?)", old_ref, re.IGNORECASE)
                        if old_match:
                            index["sections"].add(f"section {old_match.group(1)}".lower())

    return index


# ─── Citation Extraction ──────────────────────────────────────────────────────

def extract_citations(text: str) -> list[dict]:
    """Extract case names, article references, and section references from passage text."""
    citations = []

    # Extract case names: "X v Y" or "X v. Y" patterns
    # Look for patterns like "Name v Name (year)" or "Name v Name [year]"
    case_pattern = r"([A-Z][a-zA-Z\.\s]+?)\s+v\.?\s+([A-Z][a-zA-Z\.\s]+?)(?:\s*[\(\[]|\s*,)"
    for match in re.finditer(case_pattern, text):
        full = f"{match.group(1).strip()} v {match.group(2).strip()}"
        citations.append({"type": "case", "text": full, "raw": match.group(0)})

    # Extract Article references: "Article 14", "Art. 19", "Art 21"
    art_pattern = r"(?:Article|Art\.?)\s+(\d+[A-Z]?)"
    for match in re.finditer(art_pattern, text, re.IGNORECASE):
        citations.append({"type": "article", "text": f"article {match.group(1).lower()}", "raw": match.group(0)})

    # Extract Section references: "Section 299", "S. 300", "S.96"
    # Negative lookbehind to avoid matching "Rs. 25,000" (currency) as "S. 25"
    sec_pattern = r"(?<!R)(?:Section|S\.)\s*(\d+[A-Z]?)"
    for match in re.finditer(sec_pattern, text, re.IGNORECASE):
        citations.append({"type": "section", "text": f"section {match.group(1).lower()}", "raw": match.group(0)})

    return citations


# ─── Verification ─────────────────────────────────────────────────────────────

def verify_passage(passage: dict, citation_index: dict) -> tuple[bool, list[str]]:
    """Verify all citations in a passage against the reference DB.
    Returns (is_valid, list_of_issues).
    """
    text = passage["passage"]
    citations = extract_citations(text)
    issues = []

    for cit in citations:
        if cit["type"] == "case":
            name_lower = cit["text"].lower()
            # Check if any indexed case name is a substring match
            found = False
            for indexed_name in citation_index["cases"]:
                if indexed_name in name_lower or name_lower in indexed_name:
                    found = True
                    break
            if not found:
                issues.append(f"[{passage['id']}] Unverified case: \"{cit['text']}\" (raw: {cit['raw']})")

        elif cit["type"] == "article":
            if cit["text"] not in citation_index["articles"]:
                issues.append(f"[{passage['id']}] Unverified article: \"{cit['text']}\" (raw: {cit['raw']})")

        elif cit["type"] == "section":
            if cit["text"] not in citation_index["sections"]:
                issues.append(f"[{passage['id']}] Unverified section: \"{cit['text']}\" (raw: {cit['raw']})")

    return (len(issues) == 0, issues)


def verify_batch(batch: dict, citation_index: dict) -> tuple[bool, list[str]]:
    """Verify all passages in a batch. Returns (all_valid, all_issues)."""
    all_issues = []
    for passage in batch["passages"]:
        valid, issues = verify_passage(passage, citation_index)
        all_issues.extend(issues)
    return (len(all_issues) == 0, all_issues)


# ─── Embedding Generation ────────────────────────────────────────────────────

def embed_text(text: str) -> list[float]:
    response = openai_client.embeddings.create(model=EMBED_MODEL, input=text)
    return response.data[0].embedding


def generate_embeddings(batch: dict) -> dict:
    """Generate embeddings for all passages (ContentBlocks) and concepts.
    Returns dict of {id: embedding} for blocks and {concept_name: embedding} for concepts.
    """
    embeddings = {"blocks": {}, "concepts": {}}

    # Collect all texts to embed
    tasks = []
    for passage in batch["passages"]:
        block_id = f"{batch['metadata']['document_id']}::block::{passage['id']}"
        tasks.append(("block", block_id, passage["passage"]))

        for concept_name in passage["concepts_taught"]:
            concept_key = concept_name.lower().replace(" ", "_")
            if concept_key not in embeddings["concepts"]:
                # Use concept name as embedding text (matching existing pipeline: "{name}: {description}")
                tasks.append(("concept", concept_key, concept_name))

    print(f"  Generating {len(tasks)} embeddings...")

    with ThreadPoolExecutor(max_workers=8) as executor:
        futures = {}
        for kind, key, text in tasks:
            futures[executor.submit(embed_text, text)] = (kind, key)

        for future in as_completed(futures):
            kind, key = futures[future]
            embedding = future.result()
            if kind == "block":
                embeddings["blocks"][key] = embedding
            else:
                embeddings["concepts"][key] = embedding

    print(f"  Done: {len(embeddings['blocks'])} block embeddings, {len(embeddings['concepts'])} concept embeddings")
    return embeddings


# ─── Neo4j Persistence ────────────────────────────────────────────────────────

def get_neo4j_driver():
    driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))
    with driver.session() as session:
        session.run("RETURN 1")
    return driver


def persist_to_neo4j(batch: dict, embeddings: dict):
    """Persist all CLAT content to Neo4j, following existing schema patterns."""
    driver = get_neo4j_driver()
    doc_id = batch["metadata"]["document_id"]
    doc_title = batch["metadata"]["document_title"]

    with driver.session() as session:
        # 1. Create Document node (system-owned, no user)
        session.run(
            """
            MERGE (d:Document {documentId: $doc_id})
            ON CREATE SET
                d.title = $title,
                d.source = 'system-generated',
                d.created_at = datetime(),
                d.system_document = true
            """,
            doc_id=doc_id,
            title=doc_title,
        )
        print(f"  Created Document: {doc_id}")

        # 2. Process each passage
        for passage in batch["passages"]:
            block_id = f"{doc_id}::block::{passage['id']}"
            block_embedding = embeddings["blocks"].get(block_id, [])

            # Create ContentBlock
            session.run(
                """
                MATCH (d:Document {documentId: $doc_id})
                MERGE (cb:ContentBlock {block_id: $block_id})
                ON CREATE SET
                    cb.chunk_index = $chunk_index,
                    cb.text_content = $text_content,
                    cb.combined_context = $combined_context,
                    cb.page_from = 0,
                    cb.page_to = 0,
                    cb.page_start = 0,
                    cb.page_end = 0,
                    cb.has_images = false,
                    cb.has_tables = false,
                    cb.image_count = 0,
                    cb.table_count = 0,
                    cb.embedding = $embedding,
                    cb.page_number = 0,
                    cb.bbox = [],
                    cb.chapter_title = $chapter_title,
                    cb.section_title = $section_title,
                    cb.heading_level = 2,
                    cb.image_urls = [],
                    cb.image_descriptions = [],
                    cb.image_types = [],
                    cb.content_type = 'narrative',
                    cb.definitions = '[]',
                    cb.procedure_steps = '[]',
                    cb.equations = '[]',
                    cb.code_blocks = '[]',
                    cb.tables = '[]'
                MERGE (d)-[:HAS_CONTENT_BLOCK]->(cb)
                SET cb.stt_keyterms = $stt_keyterms
                """,
                doc_id=doc_id,
                block_id=block_id,
                chunk_index=int(passage["id"].replace("P", "")) - 1,
                text_content=passage["passage"][:5000],
                combined_context=passage["passage"][:5000],
                embedding=block_embedding,
                chapter_title=passage["chapter"],
                section_title=passage["section"],
                stt_keyterms=passage.get("stt_keyterms", []),
            )

            # Create Chapter + Section hierarchy
            session.run(
                """
                MATCH (d:Document {documentId: $doc_id})
                MERGE (c:Chapter {doc_id: $doc_id, title: $chapter_title})
                MERGE (d)-[:HAS_CHAPTER]->(c)
                MERGE (cb:ContentBlock {block_id: $block_id})
                MERGE (c)-[:CONTAINS]->(cb)
                """,
                doc_id=doc_id,
                chapter_title=passage["chapter"],
                block_id=block_id,
            )

            session.run(
                """
                MATCH (c:Chapter {doc_id: $doc_id, title: $chapter_title})
                MERGE (s:Section {doc_id: $doc_id, title: $section_title, chapter: $chapter_title})
                MERGE (c)-[:HAS_SECTION]->(s)
                MERGE (cb:ContentBlock {block_id: $block_id})
                MERGE (s)-[:CONTAINS]->(cb)
                """,
                doc_id=doc_id,
                chapter_title=passage["chapter"],
                section_title=passage["section"],
                block_id=block_id,
            )

            # Create Concept nodes + TEACHES relationships
            decay_map = {"basic": 0.03, "intermediate": 0.05, "advanced": 0.07}
            difficulty_rank_map = {"basic": 1, "intermediate": 2, "advanced": 3}

            for concept_name in passage["concepts_taught"]:
                concept_key = concept_name.lower().replace(" ", "_")
                concept_id = f"{doc_id}::concept::{concept_key}"
                concept_embedding = embeddings["concepts"].get(concept_key, [])
                diff_level = passage["difficulty"]
                if diff_level == "foundation":
                    diff_level = "basic"

                session.run(
                    """
                    MERGE (c:Concept {concept_id: $concept_id})
                    ON CREATE SET c.name = $name,
                                  c.doc_id = $doc_id,
                                  c.type = 'principle',
                                  c.description = $description,
                                  c.difficulty_level = $difficulty_level,
                                  c.difficulty_rank = $difficulty_rank,
                                  c.embedding = $embedding,
                                  c.decay_factor = $decay_factor,
                                  c.created_at = $created_at
                    ON MATCH SET c.difficulty_level = CASE
                                     WHEN $difficulty_rank > coalesce(c.difficulty_rank, 0)
                                     THEN $difficulty_level ELSE c.difficulty_level END,
                                 c.difficulty_rank = CASE
                                     WHEN $difficulty_rank > coalesce(c.difficulty_rank, 0)
                                     THEN $difficulty_rank ELSE coalesce(c.difficulty_rank, 0) END,
                                 c.embedding = CASE
                                     WHEN size(c.embedding) = 0 THEN $embedding ELSE c.embedding END
                    WITH c
                    MATCH (cb:ContentBlock {block_id: $block_id})
                    MERGE (cb)-[:TEACHES]->(c)
                    """,
                    concept_id=concept_id,
                    name=concept_name,
                    doc_id=doc_id,
                    description=f"Legal concept: {concept_name}",
                    difficulty_level=diff_level,
                    difficulty_rank=difficulty_rank_map.get(diff_level, 2),
                    embedding=concept_embedding,
                    decay_factor=decay_map.get(diff_level, 0.05),
                    block_id=block_id,
                    created_at=datetime.utcnow().isoformat(),
                )

            # Create REQUIRES relationships for concepts
            for concept_name, prereqs in passage.get("concepts_prerequisites", {}).items():
                for prereq_name in prereqs:
                    session.run(
                        """
                        MATCH (c1:Concept {name: $name, doc_id: $doc_id})
                        MATCH (c2:Concept {name: $prereq_name, doc_id: $doc_id})
                        WHERE c1 <> c2
                        MERGE (c1)-[:REQUIRES]->(c2)
                        """,
                        name=concept_name,
                        prereq_name=prereq_name,
                        doc_id=doc_id,
                    )

            # Create Question nodes + TESTS relationships
            for q_idx, question in enumerate(passage["questions"]):
                question_id = f"{block_id}::q::{q_idx}"

                session.run(
                    """
                    MERGE (q:Question {question_id: $question_id})
                    ON CREATE SET q.text = $text,
                                  q.bloom_level = $bloom_level,
                                  q.difficulty = $difficulty,
                                  q.question_type = 'multiple_choice',
                                  q.expected_time = $expected_time,
                                  q.key_points = $key_points,
                                  q.options = $options,
                                  q.correct_answer = $correct_answer,
                                  q.tested_concepts = $tested_concepts,
                                  q.passage_highlight = $passage_highlight,
                                  q.doc_id = $doc_id,
                                  q.block_id = $block_id
                    """,
                    question_id=question_id,
                    text=question["text"],
                    bloom_level=question["bloom_level"],
                    difficulty=question["difficulty"] if question["difficulty"] != "foundation" else "basic",
                    expected_time=90,  # CLAT MCQs: ~90 seconds each
                    key_points=question["key_points"],
                    options=question["options"],
                    correct_answer=question["correct_answer"],
                    tested_concepts=question.get("tested_concepts", []),
                    passage_highlight=question.get("passage_highlight"),
                    doc_id=doc_id,
                    block_id=block_id,
                )

                # Link question to concepts via TESTS
                for concept_name in question.get("tested_concepts", []):
                    concept_id = f"{doc_id}::concept::{concept_name.lower().replace(' ', '_')}"
                    session.run(
                        """
                        MATCH (q:Question {question_id: $question_id})
                        MATCH (c:Concept {concept_id: $concept_id})
                        MERGE (q)-[:TESTS]->(c)
                        """,
                        question_id=question_id,
                        concept_id=concept_id,
                    )

            print(f"  Persisted {passage['id']}: {passage['chapter']} / {passage['section']} ({len(passage['questions'])}Q)")

    driver.close()
    print(f"\n  All content persisted to Neo4j under document '{doc_id}'")


def delete_clat_content():
    """Delete all CLAT content from Neo4j."""
    driver = get_neo4j_driver()
    doc_id = "clat-ug-legal-reasoning"

    with driver.session() as session:
        result = session.run(
            """
            MATCH (d:Document {documentId: $doc_id})
            OPTIONAL MATCH (d)-[:HAS_CONTENT_BLOCK]->(cb:ContentBlock)
            OPTIONAL MATCH (cb)-[:TEACHES]->(c:Concept {doc_id: $doc_id})
            OPTIONAL MATCH (q:Question {doc_id: $doc_id})
            OPTIONAL MATCH (d)-[:HAS_CHAPTER]->(ch:Chapter)
            OPTIONAL MATCH (ch)-[:HAS_SECTION]->(s:Section)
            DETACH DELETE q, c, s, ch, cb, d
            """,
            doc_id=doc_id,
        )
        summary = result.consume()
        print(f"Deleted CLAT content: {summary.counters.nodes_deleted} nodes, {summary.counters.relationships_deleted} relationships")

    driver.close()


# ─── Main ─────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="CLAT UG Legal Reasoning content pipeline")
    parser.add_argument("--verify-only", action="store_true", help="Only verify citations, no Neo4j writes")
    parser.add_argument("--delete", action="store_true", help="Delete all CLAT content from Neo4j")
    parser.add_argument("--skip-embeddings", action="store_true", help="Skip embedding generation (for testing)")
    parser.add_argument("--batch", type=str, default=str(BATCH_PATH), help="Path to batch JSON file")
    args = parser.parse_args()

    if args.delete:
        delete_clat_content()
        return

    # Load data
    print("Loading reference DB...")
    ref_db = load_reference_db()
    citation_index = build_citation_index(ref_db)
    print(f"  {len(citation_index['cases'])} case entries, {len(citation_index['articles'])} articles, {len(citation_index['sections'])} sections")

    print("\nLoading batch data...")
    with open(args.batch) as f:
        batch = json.load(f)
    print(f"  {len(batch['passages'])} passages, {sum(len(p['questions']) for p in batch['passages'])} questions")

    # Verify
    print("\nVerifying citations...")
    all_valid, issues = verify_batch(batch, citation_index)
    if all_valid:
        print("  ALL CITATIONS VERIFIED")
    else:
        print(f"  {len(issues)} ISSUES FOUND:")
        for issue in issues:
            print(f"    - {issue}")
        if not args.verify_only:
            print("\n  Aborting: fix citation issues before persisting.")
            sys.exit(1)

    if args.verify_only:
        return

    # Generate embeddings
    if args.skip_embeddings:
        print("\nSkipping embeddings (--skip-embeddings)")
        embeddings = {"blocks": {}, "concepts": {}}
    else:
        print("\nGenerating embeddings...")
        embeddings = generate_embeddings(batch)

    # Persist to Neo4j
    print("\nPersisting to Neo4j...")
    persist_to_neo4j(batch, embeddings)

    print("\nDone!")


if __name__ == "__main__":
    main()
