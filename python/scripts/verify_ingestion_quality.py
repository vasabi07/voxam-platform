"""Verify ingestion quality fixes by running diagnostic Cypher queries against Neo4j.
Compares across all available documents to show before/after fix differences."""

import os
from dotenv import load_dotenv
from neo4j import GraphDatabase

load_dotenv()

NEO4J_URI = os.getenv("NEO4J_URI")
NEO4J_USER = os.getenv("NEO4J_USER")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD")
NEO4J_DATABASE = NEO4J_USER  # AuraDB uses username as database name


def run_queries():
    driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))

    with driver.session(database=NEO4J_DATABASE) as session:

        # Get all doc_ids
        result = session.run("""
            MATCH (q:Question)
            WHERE q.doc_id STARTS WITH 'doc_'
            RETURN DISTINCT q.doc_id AS doc_id
            ORDER BY doc_id DESC
        """)
        doc_ids = [r["doc_id"] for r in result]
        print("=" * 70)
        print("ALL DOCUMENTS FOUND:")
        for d in doc_ids:
            print(f"  {d}")
        print("=" * 70)

        for doc_id in doc_ids:
            print(f"\n{'#' * 70}")
            print(f"# DOCUMENT: {doc_id}")
            print(f"{'#' * 70}")

            # 1. TESTS over-linking
            print(f"\n  1. TESTS OVER-LINKING (Before fix: 83% linked to 7 concepts)")
            result = session.run("""
                MATCH (q:Question {doc_id: $doc_id})-[:TESTS]->(c:Concept)
                WITH q, count(c) AS concept_count
                RETURN concept_count, count(q) AS num_questions
                ORDER BY concept_count
            """, doc_id=doc_id)
            records = list(result)
            total_q = sum(r["num_questions"] for r in records)
            print(f"     {'Concepts':<12} {'Questions':<12} {'%':<8}")
            print(f"     {'-'*32}")
            for r in records:
                pct = (r["num_questions"] / total_q * 100) if total_q > 0 else 0
                print(f"     {r['concept_count']:<12} {r['num_questions']:<12} {pct:.1f}%")
            avg = sum(r["concept_count"] * r["num_questions"] for r in records) / total_q if total_q else 0
            print(f"     Average: {avg:.1f} concepts/question, Total: {total_q} questions")

            # 2. MCQ answer distribution
            print(f"\n  2. MCQ ANSWER DISTRIBUTION (Before fix: 69% were A)")
            result = session.run("""
                MATCH (q:Question {doc_id: $doc_id})
                WHERE q.question_type = 'multiple_choice'
                RETURN q.correct_answer AS answer, count(*) AS cnt
                ORDER BY answer
            """, doc_id=doc_id)
            records = list(result)
            total_mcq = sum(r["cnt"] for r in records)
            print(f"     {'Answer':<8} {'Count':<8} {'%':<8}")
            print(f"     {'-'*24}")
            for r in records:
                pct = (r["cnt"] / total_mcq * 100) if total_mcq > 0 else 0
                marker = " <-- BIASED" if pct > 50 else ""
                print(f"     {str(r['answer']):<8} {r['cnt']:<8} {pct:.1f}%{marker}")
            print(f"     Total MCQs: {total_mcq}")

            # 3. Long-answer correct_answer
            print(f"\n  3. LONG-ANSWER CORRECT ANSWERS (Before fix: empty)")
            result = session.run("""
                MATCH (q:Question {doc_id: $doc_id})
                WHERE q.question_type IN ['long_answer', 'short_answer']
                RETURN q.question_type AS qtype, q.text AS text,
                       q.correct_answer AS correct_answer
                LIMIT 3
            """, doc_id=doc_id)
            records = list(result)
            if not records:
                print("     No long/short answer questions found.")
            for i, r in enumerate(records, 1):
                ans = str(r.get("correct_answer") or "")
                has = "POPULATED" if ans.strip() else "EMPTY"
                q_text = str(r.get("text") or "N/A")[:100]
                print(f"     [{i}] ({r['qtype']}) {q_text}...")
                print(f"         correct_answer: {has} ({len(ans)} chars)")
                if ans.strip():
                    print(f"         Preview: {ans[:150]}...")

            # 4. Concept difficulty distribution
            print(f"\n  4. CONCEPT DIFFICULTY (Before fix: only 5% advanced)")
            result = session.run("""
                MATCH (c:Concept {doc_id: $doc_id})
                RETURN c.difficulty_level AS difficulty, count(*) AS cnt
                ORDER BY
                    CASE c.difficulty_level
                        WHEN 'basic' THEN 1
                        WHEN 'intermediate' THEN 2
                        WHEN 'advanced' THEN 3
                        ELSE 4
                    END
            """, doc_id=doc_id)
            records = list(result)
            total_c = sum(r["cnt"] for r in records)
            print(f"     {'Difficulty':<16} {'Count':<8} {'%':<8}")
            print(f"     {'-'*32}")
            for r in records:
                pct = (r["cnt"] / total_c * 100) if total_c > 0 else 0
                print(f"     {str(r['difficulty']):<16} {r['cnt']:<8} {pct:.1f}%")
            print(f"     Total concepts: {total_c}")

            # 5. tested_concepts field
            print(f"\n  5. TESTED_CONCEPTS FIELD (Should be populated)")
            result = session.run("""
                MATCH (q:Question {doc_id: $doc_id})
                WHERE q.tested_concepts IS NOT NULL
                RETURN count(q) AS with_tc
            """, doc_id=doc_id)
            with_tc = result.single()["with_tc"]
            result = session.run("""
                MATCH (q:Question {doc_id: $doc_id})
                RETURN count(q) AS total
            """, doc_id=doc_id)
            total = result.single()["total"]
            print(f"     {with_tc}/{total} questions have tested_concepts populated")

            if with_tc > 0:
                result = session.run("""
                    MATCH (q:Question {doc_id: $doc_id})
                    WHERE q.tested_concepts IS NOT NULL
                    RETURN q.text AS text, q.tested_concepts AS tc, q.question_type AS qtype
                    LIMIT 2
                """, doc_id=doc_id)
                for i, r in enumerate(result, 1):
                    q_text = str(r.get("text") or "N/A")[:100]
                    tc = r.get("tc")
                    print(f"     [{i}] ({r['qtype']}) {q_text}...")
                    print(f"         tested_concepts: {tc}")

        # Summary comparison table
        print("\n" + "=" * 70)
        print("SUMMARY COMPARISON TABLE")
        print("=" * 70)
        print(f"{'Metric':<30} ", end="")
        for d in doc_ids:
            print(f"{d[-8:]:<18} ", end="")
        print()
        print("-" * (30 + 19 * len(doc_ids)))

        # Avg concepts per question
        print(f"{'Avg concepts/question':<30} ", end="")
        for doc_id in doc_ids:
            result = session.run("""
                MATCH (q:Question {doc_id: $doc_id})-[:TESTS]->(c:Concept)
                WITH q, count(c) AS cc
                RETURN avg(cc) AS avg_cc
            """, doc_id=doc_id)
            avg = result.single()["avg_cc"] or 0
            print(f"{avg:<18.1f} ", end="")
        print()

        # MCQ top answer %
        print(f"{'MCQ most-common-answer %':<30} ", end="")
        for doc_id in doc_ids:
            result = session.run("""
                MATCH (q:Question {doc_id: $doc_id})
                WHERE q.question_type = 'multiple_choice'
                RETURN q.correct_answer AS ans, count(*) AS cnt
                ORDER BY cnt DESC
                LIMIT 1
            """, doc_id=doc_id)
            rec = result.single()
            total_result = session.run("""
                MATCH (q:Question {doc_id: $doc_id})
                WHERE q.question_type = 'multiple_choice'
                RETURN count(*) AS total
            """, doc_id=doc_id)
            total = total_result.single()["total"]
            if rec and total > 0:
                pct = rec["cnt"] / total * 100
                print(f"{rec['ans']}={pct:<14.0f}%", end="  ")
            else:
                print(f"{'N/A':<18} ", end="")
        print()

        # Long-answer with content
        print(f"{'Long-ans w/ correct_answer':<30} ", end="")
        for doc_id in doc_ids:
            result = session.run("""
                MATCH (q:Question {doc_id: $doc_id})
                WHERE q.question_type IN ['long_answer', 'short_answer']
                WITH q,
                     CASE WHEN q.correct_answer IS NOT NULL AND q.correct_answer <> '' THEN 1 ELSE 0 END AS has_ans
                RETURN sum(has_ans) AS with_ans, count(q) AS total
            """, doc_id=doc_id)
            rec = result.single()
            print(f"{rec['with_ans']}/{rec['total']:<15} ", end="")
        print()

        # Advanced concepts %
        print(f"{'Advanced concepts %':<30} ", end="")
        for doc_id in doc_ids:
            result = session.run("""
                MATCH (c:Concept {doc_id: $doc_id})
                WITH count(c) AS total,
                     sum(CASE WHEN c.difficulty_level = 'advanced' THEN 1 ELSE 0 END) AS adv
                RETURN adv, total
            """, doc_id=doc_id)
            rec = result.single()
            pct = (rec["adv"] / rec["total"] * 100) if rec["total"] > 0 else 0
            print(f"{rec['adv']}/{rec['total']} ({pct:.0f}%)     ", end="")
        print()

        # tested_concepts populated
        print(f"{'tested_concepts populated':<30} ", end="")
        for doc_id in doc_ids:
            result = session.run("""
                MATCH (q:Question {doc_id: $doc_id})
                WITH count(q) AS total,
                     sum(CASE WHEN q.tested_concepts IS NOT NULL THEN 1 ELSE 0 END) AS with_tc
                RETURN with_tc, total
            """, doc_id=doc_id)
            rec = result.single()
            print(f"{rec['with_tc']}/{rec['total']:<15} ", end="")
        print()

    driver.close()
    print("\n" + "=" * 70)
    print("VERIFICATION COMPLETE")
    print("=" * 70)


if __name__ == "__main__":
    run_queries()
