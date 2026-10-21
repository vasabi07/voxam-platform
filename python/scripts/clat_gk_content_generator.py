"""
CLAT UG GK / Current Affairs — Content Generator + QA Gates + Neo4j Persistence

Sister to clat_english_content_generator.py. Differences:
- doc_id = clat-gk-passages.
- No genre field (GK isn't writing-style based).
- Passage word count target 250-350 (CLAT GK is tighter than English RC).
- 6 passages per batch (matches mock blueprint's GK section quota).
- Skill set is GK-specific (factual recall, NOT-stated, cause/effect,
  authority lookup, application-to-scenario, etc.).
- ContentBlock has `topics`, `word_count` (no `genre`).
- Concept description = "Current affairs concept: {name}".

This is NOT the daily news scraper. Daily scraped stories live under
`clat-gk-daily-*` and serve the daily-feed UI. These passages are
hand-curated CLAT-style passages built on top of those stories — they
feed the **mock paper** GK section. See `docs/clat_mock_qp_plan.md`.

Usage:
    # Verify only (no Neo4j writes)
    uv run python scripts/clat_gk_content_generator.py --verify-only --batch scripts/clat_gk_batch1.json

    # Full run: verify + embed + persist
    uv run python scripts/clat_gk_content_generator.py --batch scripts/clat_gk_batch1.json

    # Delete all CLAT-GK-passages content (keeps daily scraped stories intact)
    uv run python scripts/clat_gk_content_generator.py --delete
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
DOC_ID = "clat-gk-passages"
DOC_TITLE = "CLAT UG - Current Affairs & General Knowledge"

NEO4J_URI = os.getenv("NEO4J_URI")
NEO4J_USER = os.getenv("NEO4J_USER")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD")

openai_client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

# GK-specific question skill types. These are what real CLAT GK questions
# test — not reading comprehension skills (those live in clat-ug-english).
VALID_SKILLS = {
    # Factual
    "Direct Factual Recall",
    "Specific Detail",
    "NOT-Stated Factual",
    # Authority / Source
    "Authority Identification",        # which Article/Section/body
    "Statute or Provision Lookup",
    "Court or Tribunal Identification",
    # Reasoning
    "Cause and Effect",
    "Significance of Event",
    "Chronological Sequence",
    # Synthesis
    "Cross-Reference Synthesis",       # connect facts across the passage
    "Comparison Across Items",
    # Application
    "Application to Scenario",
    "Implication of Policy",
    # Critical
    "Distinguish Fact from Opinion",
    "Identify Underlying Assumption",
}

# Canonical CLAT GK chapter set. Use these exact strings as `chapter` in JSON.
VALID_CHAPTERS = {
    "Indian Polity & Constitution",
    "Legal Affairs",
    "National Affairs",
    "Economy & Finance",
    "International Affairs",
    "Government Schemes",
    "Indian History & Culture",
    "Environment",
    "Science & Technology",
    "Sports & Awards",
}

VALID_DIFFICULTIES = {"foundation", "intermediate", "advanced"}

PASSAGES_PER_BATCH = 6
Q_PER_PASSAGE = 5


# ─── QA Gates ─────────────────────────────────────────────────────────────────


def count_words(text: str) -> int:
    return len(text.split())


def verify_batch(batch: dict) -> tuple[bool, list[str]]:
    """QA gates for a GK batch. Returns (all_valid, list_of_issues)."""
    issues: list[str] = []
    passages = batch["passages"]

    if len(passages) != PASSAGES_PER_BATCH:
        issues.append(
            f"[batch] Expected {PASSAGES_PER_BATCH} passages, got {len(passages)}"
        )

    diff_counts = {"foundation": 0, "intermediate": 0, "advanced": 0}
    skill_counts: dict[str, int] = {}
    seen_ids: set[str] = set()
    seen_chapters: dict[str, int] = {}

    for passage in passages:
        pid = passage["id"]

        # ID uniqueness
        if pid in seen_ids:
            issues.append(f"[{pid}] Duplicate passage ID")
        seen_ids.add(pid)

        # Chapter validation
        chapter = passage.get("chapter", "")
        if chapter not in VALID_CHAPTERS:
            issues.append(f"[{pid}] Invalid chapter: '{chapter}'")
        seen_chapters[chapter] = seen_chapters.get(chapter, 0) + 1

        # Word count
        wc = count_words(passage["passage"])
        if wc < 220 or wc > 380:
            issues.append(f"[{pid}] Word count {wc} outside 220-380 range")

        # Difficulty validity
        diff = passage["difficulty"]
        if diff not in VALID_DIFFICULTIES:
            issues.append(f"[{pid}] Invalid passage difficulty: '{diff}'")
        else:
            diff_counts[diff] += 1

        # Concepts taught — must be valid skill names
        for concept in passage.get("concepts_taught", []):
            if concept not in VALID_SKILLS:
                issues.append(f"[{pid}] Unknown skill in concepts_taught: '{concept}'")

        # Questions
        if len(passage["questions"]) != Q_PER_PASSAGE:
            issues.append(f"[{pid}] Expected {Q_PER_PASSAGE} questions, got {len(passage['questions'])}")

        q_diffs: dict[str, int] = {}
        seen_q_options: list[tuple[str, list[str]]] = []
        for q in passage["questions"]:
            qid = q["id"]
            qdiff = q["difficulty"]
            if qdiff not in VALID_DIFFICULTIES:
                issues.append(f"[{qid}] Invalid question difficulty: '{qdiff}'")
            q_diffs[qdiff] = q_diffs.get(qdiff, 0) + 1

            # Options + correct answer
            if len(q["options"]) != 4:
                issues.append(f"[{qid}] Expected 4 options, got {len(q['options'])}")
            if len(set(q["options"])) != len(q["options"]):
                issues.append(f"[{qid}] Duplicate option text within question")
            if q["correct_answer"] not in {"A", "B", "C", "D"}:
                issues.append(f"[{qid}] correct_answer must be A/B/C/D, got '{q['correct_answer']}'")

            # Tested concepts validity
            for tc in q.get("tested_concepts", []):
                if tc not in VALID_SKILLS:
                    issues.append(f"[{qid}] Unknown tested_concept: '{tc}'")
                skill_counts[tc] = skill_counts.get(tc, 0) + 1

            seen_q_options.append((qid, q["options"]))

        # Per-passage difficulty mix (2 foundation / 2 intermediate / 1 advanced)
        if q_diffs.get("foundation", 0) != 2:
            issues.append(f"[{pid}] Expected 2 foundation Qs, got {q_diffs.get('foundation', 0)}")
        if q_diffs.get("intermediate", 0) != 2:
            issues.append(f"[{pid}] Expected 2 intermediate Qs, got {q_diffs.get('intermediate', 0)}")
        if q_diffs.get("advanced", 0) != 1:
            issues.append(f"[{pid}] Expected 1 advanced Q, got {q_diffs.get('advanced', 0)}")

    # Batch-level: at most 2 passages per chapter (so a mock can sample diverse coverage)
    for chapter, count in seen_chapters.items():
        if count > 2:
            issues.append(f"[batch] Chapter '{chapter}' appears in {count} passages (max 2 per batch)")

    print(f"\n  Batch summary:")
    print(f"    Passages: {len(passages)}")
    print(f"    Chapter mix: {seen_chapters}")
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
        for concept_name in passage.get("concepts_taught", []):
            ck = concept_key(concept_name)
            if ck not in embeddings["concepts"]:
                tasks.append(("concept", ck, concept_name))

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
    return name.lower().replace(" ", "_").replace("'", "").replace("-", "_").replace("/", "_")


def passage_chunk_index(pid: str, batch_offset: int) -> int:
    """Globally-unique chunk index across batches: P01-P06 in batch 1 -> 0..5,
    P01-P06 in batch 2 -> 6..11, etc."""
    n = int("".join(c for c in pid if c.isdigit()))
    return batch_offset + (n - 1)


def persist_to_neo4j(batch: dict, embeddings: dict):
    driver = get_neo4j_driver()
    batch_num = batch["metadata"]["batch"]
    batch_offset = (batch_num - 1) * PASSAGES_PER_BATCH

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

            # 2. ContentBlock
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
                    cb.topics = $topics,
                    cb.word_count = $word_count
                MERGE (d)-[:HAS_CONTENT_BLOCK]->(cb)
                """,
                doc_id=DOC_ID,
                block_id=block_id,
                chunk_index=passage_chunk_index(passage["id"], batch_offset),
                text_content=passage["passage"][:5000],
                combined_context=passage["passage"][:5000],
                embedding=block_embedding,
                chapter_title=passage["chapter"],
                section_title=passage["section"],
                topics=passage.get("topics", []),
                word_count=wc,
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

            for concept_name in passage.get("concepts_taught", []):
                ck = concept_key(concept_name)
                concept_id = f"{DOC_ID}::concept::{ck}"
                concept_embedding = embeddings["concepts"].get(ck, [])
                diff_level = "basic" if passage["difficulty"] == "foundation" else passage["difficulty"]

                session.run(
                    """
                    MERGE (c:Concept {concept_id: $concept_id})
                    ON CREATE SET c.name = $name,
                                  c.doc_id = $doc_id,
                                  c.type = 'gk_concept',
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
                    description=f"Current affairs concept: {concept_name}",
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
                    expected_time=60,  # CLAT GK: ~50-70s/Q
                    key_points=q.get("key_points", []),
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


def delete_gk_passages_content():
    """Delete only the synthesized GK passage doc (clat-gk-passages).
    Does NOT touch daily scraped stories (clat-gk-daily-*).
    """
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
    parser = argparse.ArgumentParser(description="CLAT UG GK passage pipeline")
    parser.add_argument("--verify-only", action="store_true")
    parser.add_argument("--delete", action="store_true")
    parser.add_argument("--skip-embeddings", action="store_true")
    parser.add_argument("--batch", type=str, required=False,
                        help="Path to batch JSON (e.g., scripts/clat_gk_batch1.json)")
    args = parser.parse_args()

    if args.delete:
        delete_gk_passages_content()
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
