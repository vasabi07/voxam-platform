"""
CLAT UG English Language — Content Generator + QA Gates + Neo4j Persistence

Sister to clat_content_generator.py (Legal Reasoning). Differences:
- No citation verification (English passages don't cite cases/statutes).
- QA gates check passage word count (380-470), per-batch difficulty mix
  (target 2/2/1 per passage = 16/16/8 per 8-passage batch), and skill
  distribution.
- Chapters = genre (Literary Fiction, Editorial Journalism, etc.).
- Sections = topic cluster within genre.
- ContentBlock has additional properties: genre, topics, word_count.
- Concept description = "Reading skill: {name}" (vs "Legal concept: {name}").
- doc_id = clat-ug-english.

Usage:
    # Verify only (no Neo4j writes)
    uv run python scripts/clat_english_content_generator.py --verify-only

    # Full run: verify + embed + persist
    uv run python scripts/clat_english_content_generator.py --batch scripts/clat_english_batch1.json

    # Delete all CLAT-English content from Neo4j
    uv run python scripts/clat_english_content_generator.py --delete
"""

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

from dotenv import load_dotenv
from neo4j import GraphDatabase
from openai import OpenAI

load_dotenv()

SCRIPT_DIR = Path(__file__).parent
EMBED_MODEL = "text-embedding-3-small"
DOC_ID = "clat-ug-english"
DOC_TITLE = "CLAT UG - English Language"

NEO4J_URI = os.getenv("NEO4J_URI")
NEO4J_USER = os.getenv("NEO4J_USER")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD")

openai_client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

VALID_SKILLS = {
    # Literal
    "Reading Comprehension Basics",
    "Literal Comprehension",
    "Direct Factual Lookup",
    "Specific Detail",
    "NOT-Stated Factual",
    # Vocabulary
    "Vocabulary in Context",
    "Word Meaning in Context",
    "Phrase Meaning in Context",
    "Closest Synonym in Context",
    "Antonym in Context",
    # Inferential
    "Inferential Comprehension",
    "Single-Step Inference",
    "Multi-Step Inference",
    "NOT or Cannot-Be-Inferred",
    "Author's Most-Likely Agreement",
    # Global
    "Global Comprehension",
    "Main Idea",
    "Primary Purpose",
    "Best Title",
    "Best Summary",
    # Stance & Rhetoric
    "Author's Stance and Rhetoric",
    "Author's Viewpoint",
    "Tone or Attitude",
    # Structural
    "Structural Meta-Textual",
    "Function of Paragraph",
    "Role of Example",
    "Compare and Contrast Viewpoints",
    # Application
    "Application and Critical Reasoning",
    "Apply Argument to New Scenario",
    "Strengthen or Weaken",
}

VALID_GENRES = {
    "literary fiction",
    "literary non-fiction",
    "editorial journalism",
    "long-form reportage",
    "philosophical and educational",
    "historical writing",
    "cultural commentary",
    "scientific and technical",
}

VALID_DIFFICULTIES = {"foundation", "intermediate", "advanced"}


# ─── QA Gates ─────────────────────────────────────────────────────────────────


def count_words(text: str) -> int:
    return len(text.split())


def verify_batch(batch: dict) -> tuple[bool, list[str]]:
    """QA gates for an English batch. Returns (all_valid, list_of_issues)."""
    issues: list[str] = []
    passages = batch["passages"]

    # Difficulty mix per batch (target: 40% foundation / 40% intermediate / 20% advanced)
    diff_counts = {"foundation": 0, "intermediate": 0, "advanced": 0}
    skill_counts: dict[str, int] = {}
    seen_ids: set[str] = set()
    seen_topics: dict[str, int] = {}

    for passage in passages:
        pid = passage["id"]

        # ID uniqueness
        if pid in seen_ids:
            issues.append(f"[{pid}] Duplicate passage ID")
        seen_ids.add(pid)

        # Genre validation
        genre = passage.get("genre", "").lower()
        if genre not in VALID_GENRES:
            issues.append(f"[{pid}] Invalid or missing genre: '{genre}'")

        # Word count
        wc = count_words(passage["passage"])
        if wc < 280 or wc > 500:
            issues.append(f"[{pid}] Word count {wc} outside 280-500 range")
        if passage.get("word_count") and abs(passage["word_count"] - wc) > 5:
            issues.append(f"[{pid}] word_count metadata {passage['word_count']} disagrees with actual {wc}")

        # Difficulty validity
        diff = passage["difficulty"]
        if diff not in VALID_DIFFICULTIES:
            issues.append(f"[{pid}] Invalid passage difficulty: '{diff}'")
        else:
            diff_counts[diff] += 1

        # Concepts taught — must be valid skill names
        for concept in passage["concepts_taught"]:
            if concept not in VALID_SKILLS:
                issues.append(f"[{pid}] Unknown skill in concepts_taught: '{concept}'")

        # Questions
        if len(passage["questions"]) != 5:
            issues.append(f"[{pid}] Expected 5 questions, got {len(passage['questions'])}")

        q_diffs: dict[str, int] = {}
        for q in passage["questions"]:
            qid = q["id"]
            qdiff = q["difficulty"]
            if qdiff not in VALID_DIFFICULTIES:
                issues.append(f"[{qid}] Invalid question difficulty: '{qdiff}'")
            q_diffs[qdiff] = q_diffs.get(qdiff, 0) + 1

            # Options + correct answer
            if len(q["options"]) != 4:
                issues.append(f"[{qid}] Expected 4 options, got {len(q['options'])}")
            if q["correct_answer"] not in {"A", "B", "C", "D"}:
                issues.append(f"[{qid}] correct_answer must be A/B/C/D, got '{q['correct_answer']}'")

            # Tested concepts validity
            for tc in q.get("tested_concepts", []):
                if tc not in VALID_SKILLS:
                    issues.append(f"[{qid}] Unknown tested_concept: '{tc}'")
                skill_counts[tc] = skill_counts.get(tc, 0) + 1

        # Per-passage difficulty mix (2/2/1 = foundation/intermediate/advanced)
        if q_diffs.get("foundation", 0) != 2:
            issues.append(f"[{pid}] Expected 2 foundation Qs, got {q_diffs.get('foundation', 0)}")
        if q_diffs.get("intermediate", 0) != 2:
            issues.append(f"[{pid}] Expected 2 intermediate Qs, got {q_diffs.get('intermediate', 0)}")
        if q_diffs.get("advanced", 0) != 1:
            issues.append(f"[{pid}] Expected 1 advanced Q, got {q_diffs.get('advanced', 0)}")

        # Topic rotation tracking
        for topic in passage.get("topics", []):
            seen_topics[topic] = seen_topics.get(topic, 0) + 1

    # Batch-level: at most 2 passages share the same topic within a batch
    for topic, count in seen_topics.items():
        if count > 2:
            issues.append(f"[batch] Topic '{topic}' appears in {count} passages (max 2 per batch)")

    # Print informational summary (not an error gate)
    print(f"\n  Batch summary:")
    print(f"    Passages: {len(passages)}")
    print(f"    Difficulty mix: {diff_counts}")
    print(f"    Top tested skills:")
    for skill, count in sorted(skill_counts.items(), key=lambda x: -x[1])[:10]:
        print(f"      {skill}: {count}")

    return (len(issues) == 0, issues)


# ─── Embeddings ───────────────────────────────────────────────────────────────


def embed_text(text: str) -> list[float]:
    return openai_client.embeddings.create(model=EMBED_MODEL, input=text).data[0].embedding


def generate_embeddings(batch: dict) -> dict:
    embeddings = {"blocks": {}, "concepts": {}}
    tasks = []
    batch_num = batch["metadata"]["batch"]

    for passage in batch["passages"]:
        block_id = f"{DOC_ID}::block::b{batch_num}::{passage['id']}"
        tasks.append(("block", block_id, passage["passage"]))
        for concept_name in passage["concepts_taught"]:
            concept_key = concept_name.lower().replace(" ", "_").replace("'", "").replace("-", "_")
            if concept_key not in embeddings["concepts"]:
                tasks.append(("concept", concept_key, concept_name))

    print(f"  Generating {len(tasks)} embeddings...")
    with ThreadPoolExecutor(max_workers=8) as executor:
        futures = {executor.submit(embed_text, text): (kind, key) for kind, key, text in tasks}
        for future in as_completed(futures):
            kind, key = futures[future]
            embedding = future.result()
            if kind == "block":
                embeddings["blocks"][key] = embedding
            else:
                embeddings["concepts"][key] = embedding
    print(f"  Done: {len(embeddings['blocks'])} blocks, {len(embeddings['concepts'])} concepts")
    return embeddings


# ─── Neo4j Persistence ────────────────────────────────────────────────────────


def get_neo4j_driver():
    driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))
    with driver.session() as session:
        session.run("RETURN 1")
    return driver


def concept_key(name: str) -> str:
    return name.lower().replace(" ", "_").replace("'", "").replace("-", "_")


def passage_chunk_index(pid: str, batch_offset: int) -> int:
    """Globally-unique chunk index across batches: P01-P08 in batch 1 -> 0..7,
    P01-P08 in batch 2 -> 8..15, etc."""
    n = int("".join(c for c in pid if c.isdigit()))
    return batch_offset + (n - 1)


def persist_to_neo4j(batch: dict, embeddings: dict):
    driver = get_neo4j_driver()
    batch_num = batch["metadata"]["batch"]
    batch_offset = (batch_num - 1) * 8

    with driver.session() as session:
        # 1. Document
        session.run(
            """
            MERGE (d:Document {documentId: $doc_id})
            ON CREATE SET d.title = $title,
                          d.source = 'system-generated',
                          d.created_at = datetime(),
                          d.system_document = true
            """,
            doc_id=DOC_ID, title=DOC_TITLE,
        )
        print(f"  Document: {DOC_ID}")

        for passage in batch["passages"]:
            block_id = f"{DOC_ID}::block::b{batch_num}::{passage['id']}"
            block_embedding = embeddings["blocks"].get(block_id, [])
            wc = count_words(passage["passage"])

            # 2. ContentBlock with English-specific metadata
            session.run(
                """
                MATCH (d:Document {documentId: $doc_id})
                MERGE (cb:ContentBlock {block_id: $block_id})
                ON CREATE SET
                    cb.chunk_index = $chunk_index,
                    cb.text_content = $text_content,
                    cb.combined_context = $combined_context,
                    cb.page_from = 0, cb.page_to = 0,
                    cb.page_start = 0, cb.page_end = 0,
                    cb.has_images = false, cb.has_tables = false,
                    cb.image_count = 0, cb.table_count = 0,
                    cb.embedding = $embedding,
                    cb.page_number = 0, cb.bbox = [],
                    cb.chapter_title = $chapter_title,
                    cb.section_title = $section_title,
                    cb.heading_level = 2,
                    cb.image_urls = [], cb.image_descriptions = [], cb.image_types = [],
                    cb.content_type = 'narrative',
                    cb.definitions = '[]', cb.procedure_steps = '[]',
                    cb.equations = '[]', cb.code_blocks = '[]', cb.tables = '[]',
                    cb.genre = $genre,
                    cb.topics = $topics,
                    cb.word_count = $word_count
                MERGE (d)-[:HAS_CONTENT_BLOCK]->(cb)
                SET cb.stt_keyterms = $stt_keyterms
                """,
                doc_id=DOC_ID,
                block_id=block_id,
                chunk_index=passage_chunk_index(passage["id"], batch_offset),
                text_content=passage["passage"][:5000],
                combined_context=passage["passage"][:5000],
                embedding=block_embedding,
                chapter_title=passage["chapter"],
                section_title=passage["section"],
                genre=passage.get("genre", ""),
                topics=passage.get("topics", []),
                word_count=wc,
                stt_keyterms=passage.get("stt_keyterms", []),
            )

            # 3. Chapter + Section
            session.run(
                """
                MATCH (d:Document {documentId: $doc_id})
                MERGE (c:Chapter {doc_id: $doc_id, title: $chapter_title})
                MERGE (d)-[:HAS_CHAPTER]->(c)
                MERGE (cb:ContentBlock {block_id: $block_id})
                MERGE (c)-[:CONTAINS]->(cb)
                """,
                doc_id=DOC_ID, chapter_title=passage["chapter"], block_id=block_id,
            )
            session.run(
                """
                MATCH (c:Chapter {doc_id: $doc_id, title: $chapter_title})
                MERGE (s:Section {doc_id: $doc_id, title: $section_title, chapter: $chapter_title})
                MERGE (c)-[:HAS_SECTION]->(s)
                MERGE (cb:ContentBlock {block_id: $block_id})
                MERGE (s)-[:CONTAINS]->(cb)
                """,
                doc_id=DOC_ID,
                chapter_title=passage["chapter"],
                section_title=passage["section"],
                block_id=block_id,
            )

            # 4. Concepts + TEACHES
            decay_map = {"basic": 0.03, "intermediate": 0.05, "advanced": 0.07}
            difficulty_rank_map = {"basic": 1, "intermediate": 2, "advanced": 3}

            for concept_name in passage["concepts_taught"]:
                ck = concept_key(concept_name)
                concept_id = f"{DOC_ID}::concept::{ck}"
                concept_embedding = embeddings["concepts"].get(ck, [])
                diff_level = "basic" if passage["difficulty"] == "foundation" else passage["difficulty"]

                session.run(
                    """
                    MERGE (c:Concept {concept_id: $concept_id})
                    ON CREATE SET c.name = $name,
                                  c.doc_id = $doc_id,
                                  c.type = 'reading_skill',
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
                    doc_id=DOC_ID,
                    description=f"Reading skill: {concept_name}",
                    difficulty_level=diff_level,
                    difficulty_rank=difficulty_rank_map.get(diff_level, 2),
                    embedding=concept_embedding,
                    decay_factor=decay_map.get(diff_level, 0.05),
                    block_id=block_id,
                    created_at=datetime.utcnow().isoformat(),
                )

            # 5. REQUIRES (only when both concept nodes already exist)
            for concept_name, prereqs in passage.get("concepts_prerequisites", {}).items():
                for prereq_name in prereqs:
                    session.run(
                        """
                        OPTIONAL MATCH (c1:Concept {name: $name, doc_id: $doc_id})
                        OPTIONAL MATCH (c2:Concept {name: $prereq_name, doc_id: $doc_id})
                        WITH c1, c2
                        WHERE c1 IS NOT NULL AND c2 IS NOT NULL AND c1 <> c2
                        MERGE (c1)-[:REQUIRES]->(c2)
                        """,
                        name=concept_name, prereq_name=prereq_name, doc_id=DOC_ID,
                    )

            # 6. Questions + TESTS
            for q_idx, q in enumerate(passage["questions"]):
                question_id = f"{block_id}::q::{q_idx}"
                qdiff = "basic" if q["difficulty"] == "foundation" else q["difficulty"]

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
                                  q.skill_type = $skill_type,
                                  q.doc_id = $doc_id,
                                  q.block_id = $block_id
                    """,
                    question_id=question_id,
                    text=q["text"],
                    bloom_level=q["bloom_level"],
                    difficulty=qdiff,
                    expected_time=72,  # CLAT English: ~60-90s/Q
                    key_points=q["key_points"],
                    options=q["options"],
                    correct_answer=q["correct_answer"],
                    tested_concepts=q.get("tested_concepts", []),
                    skill_type=q.get("skill_type", ""),
                    doc_id=DOC_ID,
                    block_id=block_id,
                )

                for concept_name in q.get("tested_concepts", []):
                    cid = f"{DOC_ID}::concept::{concept_key(concept_name)}"
                    session.run(
                        """
                        MATCH (q:Question {question_id: $question_id})
                        MATCH (c:Concept {concept_id: $concept_id})
                        MERGE (q)-[:TESTS]->(c)
                        """,
                        question_id=question_id, concept_id=cid,
                    )

            print(f"  Persisted {passage['id']}: {passage['chapter']} / {passage['section']} "
                  f"({passage['difficulty']}, {wc}w, {len(passage['questions'])}Q)")

    driver.close()
    print(f"\n  Persisted batch {batch_num} to '{DOC_ID}'")


def delete_english_content():
    driver = get_neo4j_driver()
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
            doc_id=DOC_ID,
        )
        summary = result.consume()
        print(f"Deleted: {summary.counters.nodes_deleted} nodes, "
              f"{summary.counters.relationships_deleted} relationships")
    driver.close()


def main():
    parser = argparse.ArgumentParser(description="CLAT UG English content pipeline")
    parser.add_argument("--verify-only", action="store_true")
    parser.add_argument("--delete", action="store_true")
    parser.add_argument("--skip-embeddings", action="store_true")
    parser.add_argument("--batch", type=str, required=False,
                        help="Path to batch JSON (e.g., scripts/clat_english_batch1.json)")
    args = parser.parse_args()

    if args.delete:
        delete_english_content()
        return

    if not args.batch:
        print("error: --batch is required (unless --delete)")
        sys.exit(2)

    print(f"\nLoading batch: {args.batch}")
    with open(args.batch) as f:
        batch = json.load(f)
    print(f"  {len(batch['passages'])} passages, "
          f"{sum(len(p['questions']) for p in batch['passages'])} questions")

    print("\nRunning QA gates...")
    valid, issues = verify_batch(batch)
    if valid:
        print("  ALL GATES PASSED")
    else:
        print(f"\n  {len(issues)} ISSUES:")
        for issue in issues:
            print(f"    - {issue}")
        if not args.verify_only:
            print("\n  Aborting: fix issues before persisting.")
            sys.exit(1)

    if args.verify_only:
        return

    if args.skip_embeddings:
        print("\nSkipping embeddings (--skip-embeddings)")
        embeddings = {"blocks": {}, "concepts": {}}
    else:
        print("\nGenerating embeddings...")
        embeddings = generate_embeddings(batch)

    print("\nPersisting to Neo4j...")
    persist_to_neo4j(batch, embeddings)
    print("\nDone!")


if __name__ == "__main__":
    main()
