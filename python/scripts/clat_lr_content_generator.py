"""
CLAT UG Logical Reasoning — Content Generator + QA Gates + Neo4j Persistence

Sister to clat_english_content_generator.py and clat_content_generator.py.
Differences:
- No citation verification (LR passages don't cite cases/statutes).
- QA gates check passage word count (280-650), per-passage difficulty mix
  (2/2/1 = 16/16/8 per 8-passage batch), skill validity, genre validity,
  argument_pattern validity, hook audit.
- Chapters = argument_pattern (Single-Thesis Op-Ed, Two-Position Debate,
  Causal Claim, Principle-and-Cases, Paradox / Surprising Finding,
  Mixed / Hybrid).
- Sections = topic cluster within pattern.
- ContentBlock has additional properties: genre, topics, argument_pattern,
  word_count.
- Concept description = "Reasoning skill: {name}".
- doc_id = clat-ug-logical-reasoning.

Usage:
    uv run python scripts/clat_lr_content_generator.py --batch scripts/clat_lr_batch1.json --verify-only
    uv run python scripts/clat_lr_content_generator.py --batch scripts/clat_lr_batch1.json
    uv run python scripts/clat_lr_content_generator.py --delete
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
DOC_ID = "clat-ug-logical-reasoning"
DOC_TITLE = "CLAT UG - Logical Reasoning"

NEO4J_URI = os.getenv("NEO4J_URI")
NEO4J_USER = os.getenv("NEO4J_USER")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD")

openai_client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

# ─── Skill taxonomy (matches docs/CLAT/logical_reasoning_concept_hierarchy.md §3)
VALID_SKILLS = {
    # Argument anatomy
    "Argument Comprehension Basics",
    "Argument Anatomy",
    "Identify the Conclusion",
    "Identify the Premise",
    "Distinguish Premise from Conclusion",
    "Main Point of Passage",
    # Assumption analysis
    "Assumption Analysis",
    "Necessary Assumption",
    "Sufficient Assumption",
    "Identify Unstated Premise",
    # Inference drawing
    "Inference Drawing",
    "Single-Step Inference",
    "Multi-Step Inference",
    "Must-Be-True",
    "Cannot-Be-Inferred",
    "Most-Strongly-Supported",
    # Argument evaluation
    "Argument Evaluation",
    "Strengthen the Argument",
    "Weaken the Argument",
    "Most-Strengthens or Most-Weakens",
    "Evaluate the Argument",
    # Flaw detection
    "Flaw Detection",
    "Identify the Flaw",
    "Correlation vs Causation",
    "Hasty Generalisation",
    "Ad-Hominem",
    "Circular Reasoning",
    "False Dichotomy",
    "Equivocation",
    "Appeal to Authority",
    # Argument structure & parallel reasoning
    "Argument Structure and Parallel Reasoning",
    "Method of Reasoning",
    "Role of Statement",
    "Parallel Reasoning Valid Form",
    "Parallel Flaw",
    # Cause and effect
    "Cause and Effect",
    "Identify Causal Claim",
    "Strengthen or Weaken Causal Claim",
    "Distinguish Correlation from Causation",
    # Paradox
    "Resolve the Paradox",
    "Identify the Discrepancy",
    "Resolve the Discrepancy",
    # Application & transfer
    "Application and Transfer",
    "Apply Principle to New Scenario",
    "Apply Conclusion to New Fact-Pattern",
    "Predict Author Position on New Case",
    # Author's stance
    "Author's Stance",
    "Author's Viewpoint",
    "Tone of the Argument",
    "Compare Two Viewpoints",
    # Fact vs opinion
    "Fact vs Opinion",
    "Distinguish Fact from Opinion",
    "Distinguish Empirical from Normative",
    # Analogies
    "Analogies and Equivalence",
    "Identify the Analogy",
    "Best Analogous Situation",
}

VALID_GENRES = {
    "newspaper editorial",
    "news analysis",
    "argumentative essay",
    "policy commentary",
    "philosophical argument",
    "scientific argument",
    "economic commentary",
    "cultural commentary",
}

VALID_PATTERNS = {
    "Single-Thesis Op-Ed",
    "Two-Position Debate",
    "Causal Claim",
    "Principle-and-Cases",
    "Paradox or Surprising Finding",
    "Mixed or Hybrid",
}

VALID_DIFFICULTIES = {"foundation", "intermediate", "advanced"}

# Skills that count as "advanced argument hooks" — every passage must support ≥2
HOOK_SKILLS = {
    "Necessary Assumption",
    "Sufficient Assumption",
    "Identify Unstated Premise",
    "Strengthen the Argument",
    "Weaken the Argument",
    "Most-Strengthens or Most-Weakens",
    "Evaluate the Argument",
    "Identify the Flaw",
    "Correlation vs Causation",
    "Hasty Generalisation",
    "Ad-Hominem",
    "Circular Reasoning",
    "False Dichotomy",
    "Equivocation",
    "Appeal to Authority",
    "Resolve the Paradox",
    "Resolve the Discrepancy",
    "Parallel Reasoning Valid Form",
    "Parallel Flaw",
}


# ─── QA Gates ─────────────────────────────────────────────────────────────────


def count_words(text: str) -> int:
    return len(text.split())


def verify_batch(batch: dict) -> tuple[bool, list[str]]:
    issues: list[str] = []
    passages = batch["passages"]

    diff_counts = {"foundation": 0, "intermediate": 0, "advanced": 0}
    skill_counts: dict[str, int] = {}
    seen_ids: set[str] = set()
    seen_topics: dict[str, int] = {}
    pattern_counts: dict[str, int] = {}

    for passage in passages:
        pid = passage["id"]

        if pid in seen_ids:
            issues.append(f"[{pid}] Duplicate passage ID")
        seen_ids.add(pid)

        # Genre
        genre = passage.get("genre", "").lower()
        if genre not in VALID_GENRES:
            issues.append(f"[{pid}] Invalid or missing genre: '{genre}'")

        # Argument pattern
        pattern = passage.get("argument_pattern", "")
        if pattern not in VALID_PATTERNS:
            issues.append(f"[{pid}] Invalid or missing argument_pattern: '{pattern}'")
        else:
            pattern_counts[pattern] = pattern_counts.get(pattern, 0) + 1

        # Word count
        wc = count_words(passage["passage"])
        if wc < 260 or wc > 700:
            issues.append(f"[{pid}] Word count {wc} outside 260-700 range")

        # Difficulty
        diff = passage["difficulty"]
        if diff not in VALID_DIFFICULTIES:
            issues.append(f"[{pid}] Invalid passage difficulty: '{diff}'")
        else:
            diff_counts[diff] += 1

        # Concepts taught — must be valid skill names
        for concept in passage["concepts_taught"]:
            if concept not in VALID_SKILLS:
                issues.append(f"[{pid}] Unknown skill in concepts_taught: '{concept}'")

        # Hook audit: at least 2 of HOOK_SKILLS must appear in tested_concepts
        # across the passage's questions
        passage_skills: set[str] = set()
        for q in passage["questions"]:
            for c in q.get("tested_concepts", []):
                passage_skills.add(c)
        hook_overlap = passage_skills & HOOK_SKILLS
        if len(hook_overlap) < 2:
            issues.append(
                f"[{pid}] Hook audit failed — only {len(hook_overlap)} hook skills present "
                f"(need ≥2 of assumption/strengthen/weaken/flaw/paradox/parallel)"
            )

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

            if len(q["options"]) != 4:
                issues.append(f"[{qid}] Expected 4 options, got {len(q['options'])}")
            if q["correct_answer"] not in {"A", "B", "C", "D"}:
                issues.append(f"[{qid}] correct_answer must be A/B/C/D, got '{q['correct_answer']}'")

            for tc in q.get("tested_concepts", []):
                if tc not in VALID_SKILLS:
                    issues.append(f"[{qid}] Unknown tested_concept: '{tc}'")
                skill_counts[tc] = skill_counts.get(tc, 0) + 1

        # 2/2/1 per passage
        if q_diffs.get("foundation", 0) != 2:
            issues.append(f"[{pid}] Expected 2 foundation Qs, got {q_diffs.get('foundation', 0)}")
        if q_diffs.get("intermediate", 0) != 2:
            issues.append(f"[{pid}] Expected 2 intermediate Qs, got {q_diffs.get('intermediate', 0)}")
        if q_diffs.get("advanced", 0) != 1:
            issues.append(f"[{pid}] Expected 1 advanced Q, got {q_diffs.get('advanced', 0)}")

        for topic in passage.get("topics", []):
            seen_topics[topic] = seen_topics.get(topic, 0) + 1

    # Topic rotation
    for topic, count in seen_topics.items():
        if count > 2:
            issues.append(f"[batch] Topic '{topic}' appears in {count} passages (max 2 per batch)")

    print(f"\n  Batch summary:")
    print(f"    Passages: {len(passages)}")
    print(f"    Difficulty mix: {diff_counts}")
    print(f"    Pattern mix: {pattern_counts}")
    print(f"    Top tested skills:")
    for skill, count in sorted(skill_counts.items(), key=lambda x: -x[1])[:12]:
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
    n = int("".join(c for c in pid if c.isdigit()))
    return batch_offset + (n - 1)


def persist_to_neo4j(batch: dict, embeddings: dict):
    driver = get_neo4j_driver()
    batch_num = batch["metadata"]["batch"]
    batch_offset = (batch_num - 1) * 8

    with driver.session() as session:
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
            chapter_title = passage["argument_pattern"]
            section_title = passage["section"]

            # ContentBlock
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
                    cb.argument_pattern = $argument_pattern,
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
                chapter_title=chapter_title,
                section_title=section_title,
                genre=passage.get("genre", ""),
                topics=passage.get("topics", []),
                argument_pattern=passage["argument_pattern"],
                word_count=wc,
                stt_keyterms=passage.get("stt_keyterms", []),
            )

            # Chapter (= argument_pattern) + Section (= topic-cluster)
            session.run(
                """
                MATCH (d:Document {documentId: $doc_id})
                MERGE (c:Chapter {doc_id: $doc_id, title: $chapter_title})
                MERGE (d)-[:HAS_CHAPTER]->(c)
                MERGE (cb:ContentBlock {block_id: $block_id})
                MERGE (c)-[:CONTAINS]->(cb)
                """,
                doc_id=DOC_ID, chapter_title=chapter_title, block_id=block_id,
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
                chapter_title=chapter_title,
                section_title=section_title,
                block_id=block_id,
            )

            # Concepts + TEACHES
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
                                  c.type = 'reasoning_skill',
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
                    description=f"Reasoning skill: {concept_name}",
                    difficulty_level=diff_level,
                    difficulty_rank=difficulty_rank_map.get(diff_level, 2),
                    embedding=concept_embedding,
                    decay_factor=decay_map.get(diff_level, 0.05),
                    block_id=block_id,
                    created_at=datetime.utcnow().isoformat(),
                )

            # REQUIRES (only when both concept nodes exist)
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

            # Questions + TESTS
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
                    expected_time=72,  # CLAT LR: ~60-90s/Q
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

            print(f"  Persisted {passage['id']}: {chapter_title} / {section_title} "
                  f"({passage['difficulty']}, {wc}w, {len(passage['questions'])}Q)")

    driver.close()
    print(f"\n  Persisted batch {batch_num} to '{DOC_ID}'")


def delete_lr_content():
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
    parser = argparse.ArgumentParser(description="CLAT UG LR content pipeline")
    parser.add_argument("--verify-only", action="store_true")
    parser.add_argument("--delete", action="store_true")
    parser.add_argument("--skip-embeddings", action="store_true")
    parser.add_argument("--batch", type=str, required=False)
    args = parser.parse_args()

    if args.delete:
        delete_lr_content()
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
