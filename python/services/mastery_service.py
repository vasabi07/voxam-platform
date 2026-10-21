"""
Student Mastery Service — Graph-native long-term memory.

Core operations:
- update_student_mastery(): After exam correction, update HAS_MASTERY + ATTEMPTED relationships
- get_student_persona_for_qp(): QP-scoped persona for exam agent (with forgetting curve)
- build_history_context(): Text summary for correction agent prompt
- get_mastery_overview(): Overall stats for API endpoint
- get_suggestions(): Prerequisite gaps + decay alerts + weak concepts
- get_mental_map(): Graph data for frontend visualization
- get_mastery_history(): Exam history with concept-level scores
"""
import os
import json
from datetime import datetime
from typing import Optional
from dotenv import load_dotenv
from neo4j import GraphDatabase

load_dotenv()

NEO4J_URI = os.getenv("NEO4J_URI")
NEO4J_USER = os.getenv("NEO4J_USER")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD")


def _get_driver():
    return GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))


# ──────────────────────────────────────────────
# 1. Mastery Update (called after correction)
# ──────────────────────────────────────────────

def build_score_map(questions: list, question_results: list) -> dict:
    """Map question_id -> result, matching each result to its question by
    the 0-based `question_index`. Voice reports can skip or reorder
    questions, so list position is not a safe key. Results without a usable
    index fall back to their list position."""
    score_map = {}
    for pos, qr in enumerate(question_results):
        idx = qr.get("question_index")
        if not isinstance(idx, int) or not 0 <= idx < len(questions):
            idx = pos
        if idx >= len(questions):
            continue
        qid = questions[idx].get("question_id")
        if qid and qid not in score_map:
            score_map[qid] = {
                "score": qr.get("score", 0.0),
                "time_taken": qr.get("time_taken", 0),
                "was_skipped": qr.get("was_skipped", False),
            }
    return score_map


def update_student_mastery(user_id: str, session_id: str, questions: list, report: dict):
    """
    Update HAS_MASTERY and ATTEMPTED relationships after exam correction.

    Args:
        user_id: Supabase user ID
        session_id: Exam session ID
        questions: List of question dicts from QP (with question_id)
        report: CorrectionReport dict (with question_results)
    """
    driver = _get_driver()
    question_results = report.get("question_results", [])

    score_map = build_score_map(questions, question_results)

    # `ts` is a full ISO timestamp (used on ATTEMPTED.date and inside history
    # entries for ordering). `today` is a date-only string used on
    # HAS_MASTERY.last_seen because all read-path Cypher passes it through
    # Neo4j's `date()` function, which requires YYYY-MM-DD. Mixing the two
    # used to cause every persona lookup to crash silently — see commit
    # touching Track 3.
    ts = datetime.utcnow().isoformat()
    today = datetime.utcnow().date().isoformat()

    with driver.session() as session:
        # Ensure User node exists
        session.run(
            "MERGE (u:User {id: $uid})",
            uid=user_id
        )

        for q in questions:
            qid = q.get("question_id")
            if not qid or qid not in score_map:
                continue

            result = score_map[qid]
            score = result["score"]

            # Create ATTEMPTED relationship
            session.run(
                """
                MATCH (u:User {id: $uid})
                MATCH (q:Question {question_id: $qid})
                CREATE (u)-[:ATTEMPTED {
                    score: $score,
                    time_taken: $time_taken,
                    session_id: $session_id,
                    date: $date,
                    was_skipped: $was_skipped
                }]->(q)
                """,
                uid=user_id,
                qid=qid,
                score=score,
                time_taken=result["time_taken"],
                session_id=session_id,
                date=ts,
                was_skipped=result["was_skipped"]
            )

            # Update HAS_MASTERY for each concept tested by this question
            history_entry = json.dumps({"score": score, "date": ts, "session_id": session_id})
            session.run(
                """
                MATCH (u:User {id: $uid})
                MATCH (q:Question {question_id: $qid})-[:TESTS]->(c:Concept)
                MERGE (u)-[m:HAS_MASTERY]->(c)
                ON CREATE SET m.score = $score,
                              m.raw_score = $score,
                              m.attempts = 1,
                              m.trend = 'stable',
                              m.last_seen = $today,
                              m.decay_factor = coalesce(c.decay_factor, 0.05),
                              m.history = '[' + $history + ']'
                ON MATCH SET m.raw_score = (m.raw_score * m.attempts + $score) / (m.attempts + 1),
                             m.score = (m.raw_score * m.attempts + $score) / (m.attempts + 1),
                             m.attempts = m.attempts + 1,
                             m.trend = CASE
                                 WHEN $score > m.raw_score THEN 'improving'
                                 WHEN $score < m.raw_score - 0.1 THEN 'declining'
                                 ELSE 'stable'
                             END,
                             m.last_seen = $today,
                             m.history = left(m.history, size(m.history) - 1) + ',' + $history + ']'
                """,
                uid=user_id,
                qid=qid,
                score=score,
                today=today,
                history=history_entry
            )

    driver.close()


# ──────────────────────────────────────────────
# 2. Student Persona (for exam agent)
# ──────────────────────────────────────────────

def get_student_persona_for_qp(user_id: str, question_ids: list) -> Optional[dict]:
    """
    Build QP-scoped persona from the exact concepts being tested.
    Returns mastery profile with forgetting curve applied.
    """
    if not question_ids:
        return None

    driver = _get_driver()
    try:
        with driver.session() as session:
            result = session.run(
                """
                // Find concepts tested by this QP's questions
                MATCH (q:Question)-[:TESTS]->(c:Concept)
                WHERE q.question_id IN $question_ids
                WITH DISTINCT c

                // Get student's mastery for those concepts (with decay)
                OPTIONAL MATCH (u:User {id: $uid})-[m:HAS_MASTERY]->(c)
                WITH c, m,
                     CASE WHEN m IS NULL OR m.last_seen IS NULL THEN 0.0
                          ELSE m.raw_score * exp(-coalesce(m.decay_factor, 0.05)
                               * duration.inDays(date(substring(m.last_seen, 0, 10)), date()).days)
                     END AS effective_score,
                     m.trend AS trend,
                     m.attempts AS attempts

                // Find prerequisite gaps
                OPTIONAL MATCH (c)-[:REQUIRES]->(prereq:Concept)
                OPTIONAL MATCH (u2:User {id: $uid})-[pm:HAS_MASTERY]->(prereq)
                WITH c, effective_score, trend, attempts,
                     CASE WHEN prereq IS NOT NULL AND (pm IS NULL OR pm.raw_score < 0.5)
                          THEN {concept: prereq.name, needed_for: c.name}
                          ELSE NULL
                     END AS prereq_gap

                RETURN c.name AS concept_name,
                       c.difficulty_level AS difficulty,
                       effective_score,
                       trend,
                       coalesce(attempts, 0) AS attempts,
                       collect(prereq_gap) AS prereq_gaps
                """,
                uid=user_id,
                question_ids=question_ids
            )

            weak_concepts = []
            strong_concepts = []
            all_prereq_gaps = []
            total_score = 0.0
            concept_count = 0
            total_attempts = 0

            for record in result:
                name = record["concept_name"]
                score = record["effective_score"]
                trend = record["trend"]
                attempts = record["attempts"]
                concept_count += 1
                total_score += score
                total_attempts += attempts

                # `weak` means the student has ACTUALLY attempted this concept
                # and scored poorly. We deliberately exclude unseen concepts
                # (attempts == 0) because the QP-bias quota is meant to
                # re-test failed material — not to push the student into
                # fresh ground they've never seen. Unseen coverage is the
                # job of `get_suggestions().unexplored`, not weak_concepts.
                if score < 0.5 and (attempts or 0) > 0:
                    weak_concepts.append({"name": name, "score": round(score, 2), "trend": trend or "new"})
                elif score >= 0.7:
                    strong_concepts.append({"name": name, "score": round(score, 2)})

                for gap in record["prereq_gaps"]:
                    if gap is not None:
                        all_prereq_gaps.append(gap)

            if concept_count == 0:
                return None

            # Deduplicate prereq gaps
            seen_gaps = set()
            unique_gaps = []
            for g in all_prereq_gaps:
                key = f"{g['concept']}::{g['needed_for']}"
                if key not in seen_gaps:
                    seen_gaps.add(key)
                    unique_gaps.append(g)

            return {
                "weak_concepts": sorted(weak_concepts, key=lambda x: x["score"])[:5],
                "strong_concepts": sorted(strong_concepts, key=lambda x: -x["score"])[:3],
                "overall_mastery": round(total_score / concept_count, 2),
                "exams_taken": total_attempts,
                "prerequisite_gaps": unique_gaps[:5],
            }
    finally:
        driver.close()


# ──────────────────────────────────────────────
# 3. History Context (for correction agent)
# ──────────────────────────────────────────────

def build_history_context(user_id: str, doc_id: str) -> str:
    """
    Build text summary of student's past performance on this document.
    Used in the correction agent prompt for contextual evaluation.
    """
    driver = _get_driver()
    try:
        with driver.session() as session:
            result = session.run(
                """
                MATCH (u:User {id: $uid})-[m:HAS_MASTERY]->(c:Concept {doc_id: $doc_id})
                OPTIONAL MATCH (c)-[:REQUIRES]->(prereq:Concept)
                OPTIONAL MATCH (u)-[pm:HAS_MASTERY]->(prereq)
                WITH c, m,
                     collect(CASE WHEN prereq IS NOT NULL AND (pm IS NULL OR pm.raw_score < 0.5)
                                  THEN prereq.name + ' (' + toString(toInteger(coalesce(pm.raw_score, 0) * 100)) + '%)'
                                  ELSE NULL END) AS weak_prereqs
                RETURN c.name AS concept,
                       m.attempts AS attempts,
                       toInteger(m.raw_score * 100) AS avg_pct,
                       m.trend AS trend,
                       weak_prereqs
                ORDER BY m.raw_score ASC
                """,
                uid=user_id,
                doc_id=doc_id
            )

            records = list(result)
            if not records:
                return "This is the student's first exam on this document. No prior history."

            lines = [f"This student has prior performance data on this document:"]
            for r in records:
                line = f"- {r['concept']}: {r['attempts']} attempt(s), avg {r['avg_pct']}%, trend: {r['trend']}"
                weak = [p for p in r["weak_prereqs"] if p]
                if weak:
                    line += f". Prerequisites weak: {', '.join(weak)}"
                lines.append(line)

            return "\n".join(lines)
    finally:
        driver.close()


# ──────────────────────────────────────────────
# 4. API: Mastery Overview
# ──────────────────────────────────────────────

def get_mastery_overview(user_id: str, doc_id: str) -> dict:
    """Overall mastery stats for a document: mastered/learning/weak/unseen counts."""
    driver = _get_driver()
    try:
        with driver.session() as session:
            result = session.run(
                """
                // All concepts in this document
                MATCH (d:Document {documentId: $doc_id})-[:HAS_CONTENT_BLOCK]->(cb)-[:TEACHES]->(c:Concept)
                WITH collect(DISTINCT c) AS all_concepts

                UNWIND all_concepts AS c
                OPTIONAL MATCH (u:User {id: $uid})-[m:HAS_MASTERY]->(c)
                WITH c, m,
                     CASE WHEN m IS NULL OR m.last_seen IS NULL THEN 0.0
                          ELSE m.raw_score * exp(-coalesce(m.decay_factor, 0.05)
                               * duration.inDays(date(substring(m.last_seen, 0, 10)), date()).days)
                     END AS effective_score

                RETURN
                    count(c) AS total_concepts,
                    count(CASE WHEN effective_score >= 0.8 THEN 1 END) AS mastered,
                    count(CASE WHEN effective_score >= 0.5 AND effective_score < 0.8 THEN 1 END) AS learning,
                    count(CASE WHEN effective_score > 0.0 AND effective_score < 0.5 THEN 1 END) AS weak,
                    count(CASE WHEN effective_score = 0.0 THEN 1 END) AS unseen,
                    CASE WHEN count(c) > 0
                         THEN toFloat(sum(effective_score)) / count(c)
                         ELSE 0.0 END AS overall_mastery
                """,
                uid=user_id,
                doc_id=doc_id
            )

            record = result.single()
            if not record:
                return {"total_concepts": 0, "mastered": 0, "learning": 0, "weak": 0, "unseen": 0, "overall_mastery": 0.0}

            return {
                "total_concepts": record["total_concepts"],
                "mastered": record["mastered"],
                "learning": record["learning"],
                "weak": record["weak"],
                "unseen": record["unseen"],
                "overall_mastery": round(record["overall_mastery"], 2),
            }
    finally:
        driver.close()


# ──────────────────────────────────────────────
# 5. API: All Concepts with Mastery
# ──────────────────────────────────────────────

def get_concepts_with_mastery(user_id: str, doc_id: str) -> list:
    """All concepts for a document with the student's mastery scores."""
    driver = _get_driver()
    try:
        with driver.session() as session:
            result = session.run(
                """
                MATCH (d:Document {documentId: $doc_id})-[:HAS_CONTENT_BLOCK]->(cb)-[:TEACHES]->(c:Concept)
                WITH DISTINCT c
                OPTIONAL MATCH (u:User {id: $uid})-[m:HAS_MASTERY]->(c)
                WITH c, m,
                     CASE WHEN m IS NULL OR m.last_seen IS NULL THEN 0.0
                          ELSE m.raw_score * exp(-coalesce(m.decay_factor, 0.05)
                               * duration.inDays(date(substring(m.last_seen, 0, 10)), date()).days)
                     END AS effective_score
                RETURN c.name AS name,
                       c.type AS type,
                       c.difficulty_level AS difficulty,
                       c.description AS description,
                       effective_score AS mastery,
                       coalesce(m.trend, 'unseen') AS trend,
                       coalesce(m.attempts, 0) AS attempts,
                       m.last_seen AS last_seen
                ORDER BY effective_score ASC
                """,
                uid=user_id,
                doc_id=doc_id
            )

            return [
                {
                    "name": r["name"],
                    "type": r["type"],
                    "difficulty": r["difficulty"],
                    "description": r["description"],
                    "mastery": round(r["mastery"], 2),
                    "trend": r["trend"],
                    "attempts": r["attempts"],
                    "last_seen": r["last_seen"],
                }
                for r in result
            ]
    finally:
        driver.close()


# ──────────────────────────────────────────────
# 6. API: Suggestions
# ──────────────────────────────────────────────

def get_suggestions(user_id: str, doc_id: str) -> dict:
    """Prerequisite gaps, decay alerts, weak concepts, unexplored topics."""
    driver = _get_driver()
    try:
        with driver.session() as session:
            # Prerequisite gaps: weak concepts whose prerequisites are also weak/missing
            prereq_gaps = list(session.run(
                """
                MATCH (u:User {id: $uid})-[m:HAS_MASTERY]->(weak:Concept {doc_id: $doc_id})
                WHERE m.last_seen IS NULL OR
                      m.raw_score * exp(-coalesce(m.decay_factor, 0.05)
                      * duration.inDays(date(substring(m.last_seen, 0, 10)), date()).days) < 0.5
                MATCH (weak)-[:REQUIRES]->(prereq:Concept)
                OPTIONAL MATCH (u)-[pm:HAS_MASTERY]->(prereq)
                WHERE pm IS NULL OR pm.raw_score < 0.5
                RETURN DISTINCT prereq.name AS concept,
                       weak.name AS needed_for,
                       coalesce(pm.raw_score, 0.0) AS current_score
                LIMIT 10
                """,
                uid=user_id, doc_id=doc_id
            ))

            # Decay alerts: concepts that were strong but are now fading
            decay_alerts = list(session.run(
                """
                MATCH (u:User {id: $uid})-[m:HAS_MASTERY]->(c:Concept {doc_id: $doc_id})
                WHERE m.raw_score >= 0.7
                  AND (m.last_seen IS NULL OR
                       m.raw_score * exp(-coalesce(m.decay_factor, 0.05)
                       * duration.inDays(date(substring(m.last_seen, 0, 10)), date()).days) < 0.5)
                RETURN c.name AS concept,
                       toInteger(m.raw_score * 100) AS original_score,
                       m.last_seen AS last_seen
                LIMIT 10
                """,
                uid=user_id, doc_id=doc_id
            ))

            # Unexplored topics
            unexplored = list(session.run(
                """
                MATCH (d:Document {documentId: $doc_id})-[:HAS_CONTENT_BLOCK]->(cb)-[:TEACHES]->(c:Concept)
                WHERE NOT EXISTS { MATCH (:User {id: $uid})-[:HAS_MASTERY]->(c) }
                RETURN DISTINCT c.name AS concept,
                       c.type AS type,
                       c.difficulty_level AS difficulty
                LIMIT 15
                """,
                uid=user_id, doc_id=doc_id
            ))

            return {
                "prerequisite_gaps": [
                    {"concept": r["concept"], "needed_for": r["needed_for"],
                     "current_score": round(r["current_score"], 2)}
                    for r in prereq_gaps
                ],
                "decay_alerts": [
                    {"concept": r["concept"], "original_score": r["original_score"],
                     "last_seen": r["last_seen"]}
                    for r in decay_alerts
                ],
                "unexplored": [
                    {"concept": r["concept"], "type": r["type"], "difficulty": r["difficulty"]}
                    for r in unexplored
                ],
            }
    finally:
        driver.close()


# ──────────────────────────────────────────────
# 7. API: Mental Map (graph visualization)
# ──────────────────────────────────────────────

def get_mental_map(user_id: str, doc_id: str) -> dict:
    """Graph data (nodes + edges) for concept visualization."""
    driver = _get_driver()
    try:
        with driver.session() as session:
            result = session.run(
                """
                MATCH (d:Document {documentId: $doc_id})-[:HAS_CONTENT_BLOCK]->(cb)-[:TEACHES]->(c:Concept)
                WITH DISTINCT c
                OPTIONAL MATCH (u:User {id: $uid})-[m:HAS_MASTERY]->(c)
                OPTIONAL MATCH (c)-[:REQUIRES]->(prereq:Concept {doc_id: $doc_id})
                OPTIONAL MATCH (c)-[:RELATED_TO]->(related:Concept {doc_id: $doc_id})
                WITH c, m,
                     CASE WHEN m IS NULL OR m.last_seen IS NULL THEN 0.0
                          ELSE m.raw_score * exp(-coalesce(m.decay_factor, 0.05)
                               * duration.inDays(date(substring(m.last_seen, 0, 10)), date()).days)
                     END AS mastery,
                     collect(DISTINCT prereq.concept_id) AS prerequisites,
                     collect(DISTINCT related.concept_id) AS related_ids
                RETURN c.concept_id AS id,
                       c.name AS label,
                       c.type AS type,
                       c.difficulty_level AS difficulty,
                       mastery,
                       coalesce(m.trend, 'unseen') AS trend,
                       coalesce(m.attempts, 0) AS attempts,
                       prerequisites,
                       related_ids
                """,
                uid=user_id,
                doc_id=doc_id
            )

            nodes = []
            edges = []
            seen_edges = set()

            for r in result:
                nodes.append({
                    "id": r["id"],
                    "label": r["label"],
                    "type": r["type"],
                    "difficulty": r["difficulty"],
                    "mastery": round(r["mastery"], 2),
                    "trend": r["trend"],
                    "attempts": r["attempts"],
                })

                for prereq_id in r["prerequisites"]:
                    if prereq_id:
                        edge_key = f"{r['id']}->requires->{prereq_id}"
                        if edge_key not in seen_edges:
                            seen_edges.add(edge_key)
                            edges.append({"source": r["id"], "target": prereq_id, "type": "requires"})

                for rel_id in r["related_ids"]:
                    if rel_id:
                        edge_key = f"{min(r['id'], rel_id)}->related->{max(r['id'], rel_id)}"
                        if edge_key not in seen_edges:
                            seen_edges.add(edge_key)
                            edges.append({"source": r["id"], "target": rel_id, "type": "related"})

            return {"nodes": nodes, "edges": edges}
    finally:
        driver.close()


# ──────────────────────────────────────────────
# 8. API: Exam History with Concept Scores
# ──────────────────────────────────────────────

def get_mastery_history(user_id: str, doc_id: str) -> list:
    """Exam history: all ATTEMPTED relationships for this user on this document's questions."""
    driver = _get_driver()
    try:
        with driver.session() as session:
            result = session.run(
                """
                MATCH (u:User {id: $uid})-[a:ATTEMPTED]->(q:Question {doc_id: $doc_id})
                OPTIONAL MATCH (q)-[:TESTS]->(c:Concept)
                RETURN a.session_id AS session_id,
                       a.date AS date,
                       a.score AS score,
                       q.question_id AS question_id,
                       q.text AS question_text,
                       q.bloom_level AS bloom_level,
                       q.difficulty AS difficulty,
                       collect(c.name) AS concepts_tested
                ORDER BY a.date DESC
                """,
                uid=user_id,
                doc_id=doc_id
            )

            return [
                {
                    "session_id": r["session_id"],
                    "date": r["date"],
                    "score": round(r["score"], 2),
                    "question_id": r["question_id"],
                    "question_text": r["question_text"][:200],
                    "bloom_level": r["bloom_level"],
                    "difficulty": r["difficulty"],
                    "concepts_tested": r["concepts_tested"],
                }
                for r in result
            ]
    finally:
        driver.close()
