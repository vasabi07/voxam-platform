"""
CLAT GK Curriculum — Seed Neo4j with GKCurriculum, GKDomain, GKSubtopic nodes.

Run once before the GK scraper agent starts. Idempotent (uses MERGE).

Usage:
    uv run python scripts/seed_gk_curriculum.py
    uv run python scripts/seed_gk_curriculum.py --delete   # Remove all GK curriculum nodes
"""

import argparse
import os

from dotenv import load_dotenv
from neo4j import GraphDatabase

load_dotenv()

NEO4J_URI = os.getenv("NEO4J_URI")
NEO4J_USER = os.getenv("NEO4J_USER")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD")

CURRICULUM_ID = "clat-gk-2027"

# Foundational, evergreen knowledge - the daily scraper adds current events on top.
# Verified against CLAT 2024-2026 papers. Weighted by actual testing frequency.
GK_CURRICULUM = {
    "Indian Polity & Constitution": [
        {"name": "Preamble, Structure & Salient Features", "difficulty": "basic", "priority": 1},
        {"name": "Fundamental Rights: Right to Equality (Art 14), Freedom (Art 19), Life & Liberty (Art 21)", "difficulty": "basic", "priority": 2},
        {"name": "Right to Constitutional Remedies (Art 32) & Writs", "difficulty": "intermediate", "priority": 3},
        {"name": "DPSPs, Fundamental Duties & FR-DPSP Conflict", "difficulty": "intermediate", "priority": 4},
        {"name": "Amendment Power (Art 368) & Basic Structure Doctrine", "difficulty": "advanced", "priority": 5},
        {"name": "President, Governor & Executive Powers", "difficulty": "intermediate", "priority": 6},
        {"name": "Parliament: Lok Sabha, Rajya Sabha, Legislative Process", "difficulty": "intermediate", "priority": 7},
        {"name": "Judiciary: Supreme Court, High Courts, Judicial Review", "difficulty": "intermediate", "priority": 8},
        {"name": "Federalism, Centre-State Relations & 7th Schedule", "difficulty": "advanced", "priority": 9},
        {"name": "Constitutional Bodies: Election Commission, CAG, UPSC, Finance Commission", "difficulty": "intermediate", "priority": 10},
        {"name": "Emergency Provisions (Art 352, 356, 360)", "difficulty": "intermediate", "priority": 11},
        {"name": "Local Governance: Panchayati Raj (73rd) & Municipalities (74th Amendment)", "difficulty": "basic", "priority": 12},
    ],
    "International Organizations & Frameworks": [
        {"name": "United Nations: Structure, UNSC, General Assembly, Veto Power", "difficulty": "basic", "priority": 1},
        {"name": "ICJ vs ICC: Jurisdiction, Functions, Key Differences", "difficulty": "intermediate", "priority": 2},
        {"name": "WTO: Functions, Dispute Settlement, Trade Rounds", "difficulty": "intermediate", "priority": 3},
        {"name": "IMF & World Bank: Roles, SDR, Voting Structure", "difficulty": "intermediate", "priority": 4},
        {"name": "BRICS: Origin, Members, New Development Bank", "difficulty": "basic", "priority": 5},
        {"name": "SCO, G20, G7: Structure & India's Role", "difficulty": "intermediate", "priority": 6},
        {"name": "ASEAN, SAARC, Quad, AUKUS: Regional Groupings", "difficulty": "intermediate", "priority": 7},
        {"name": "Climate Framework: UNFCCC, Paris Agreement, NDCs, COP Process", "difficulty": "intermediate", "priority": 8},
    ],
    "Indian History & Culture": [
        {"name": "Freedom Movement: Key Phases (1857, 1905, 1919, 1920, 1930, 1942)", "difficulty": "basic", "priority": 1},
        {"name": "Key Leaders & Their Contributions (Gandhi, Nehru, Ambedkar, Subhas Bose, Patel)", "difficulty": "basic", "priority": 2},
        {"name": "Constituent Assembly & Making of the Constitution", "difficulty": "intermediate", "priority": 3},
        {"name": "Post-Independence India: Major Events & Policy Shifts", "difficulty": "intermediate", "priority": 4},
        {"name": "Art, Architecture & UNESCO World Heritage Sites in India", "difficulty": "basic", "priority": 5},
        {"name": "Ancient & Medieval India: Key Dynasties, Empires, Culture", "difficulty": "basic", "priority": 6},
    ],
    "Indian Economy": [
        {"name": "RBI: Functions, Monetary Policy Tools (Repo, CRR, SLR, OMO)", "difficulty": "intermediate", "priority": 1},
        {"name": "Union Budget: Structure, Revenue vs Capital, Deficit Types", "difficulty": "intermediate", "priority": 2},
        {"name": "Key Economic Indicators: GDP, CPI, WPI, PMI, IIP", "difficulty": "basic", "priority": 3},
        {"name": "Planning in India: Five Year Plans to NITI Aayog Transition", "difficulty": "intermediate", "priority": 4},
        {"name": "Banking System: Commercial Banks, NBFCs, Payment Banks, NABARD", "difficulty": "intermediate", "priority": 5},
        {"name": "Taxation: GST, Direct vs Indirect, Finance Commission", "difficulty": "intermediate", "priority": 6},
        {"name": "India's External Trade: BOP, Forex Reserves, Trade Agreements", "difficulty": "advanced", "priority": 7},
    ],
    "Legal Framework & Governance": [
        {"name": "Criminal Justice System: IPC to BNS, CrPC to BNSS, Evidence Act to BSA", "difficulty": "intermediate", "priority": 1},
        {"name": "How a Law is Made: Bill Types, Assent, Ordinances", "difficulty": "basic", "priority": 2},
        {"name": "PIL & Judicial Activism: Origin, Scope, Landmark Doctrines", "difficulty": "intermediate", "priority": 3},
        {"name": "Tribunals: Types, Functions, Constitutional Status", "difficulty": "intermediate", "priority": 4},
        {"name": "Data Protection & Privacy: Legal Framework in India", "difficulty": "intermediate", "priority": 5},
        {"name": "Anti-Defection Law (10th Schedule)", "difficulty": "intermediate", "priority": 6},
        {"name": "RTI Act, Lokpal & Anti-Corruption Framework", "difficulty": "intermediate", "priority": 7},
        {"name": "Common Legal Maxims & Doctrines (audi alteram partem, ultra vires, etc.)", "difficulty": "basic", "priority": 8},
    ],
    "Science, Technology & Environment": [
        {"name": "ISRO: Structure, Key Missions, Launch Vehicles (PSLV, GSLV)", "difficulty": "basic", "priority": 1},
        {"name": "India's Defense Technology: DRDO, Key Systems, Nuclear Program", "difficulty": "intermediate", "priority": 2},
        {"name": "Digital India & IT Infrastructure: UPI, Aadhaar, DigiLocker", "difficulty": "basic", "priority": 3},
        {"name": "Climate Change: Greenhouse Effect, Global Warming, India's Commitments", "difficulty": "basic", "priority": 4},
        {"name": "Biodiversity & Conservation: National Parks, Tiger Reserves, Wildlife Laws", "difficulty": "basic", "priority": 5},
        {"name": "Nuclear Energy & Space Law: Treaties, NPT, India's Position", "difficulty": "advanced", "priority": 6},
    ],
    "Sports & Awards": [
        {"name": "Olympics: History, India's Participation, Key Sports Bodies (IOC, IOA)", "difficulty": "basic", "priority": 1},
        {"name": "Cricket Governance: ICC, BCCI, Major Tournaments", "difficulty": "basic", "priority": 2},
        {"name": "National Awards System: Padma, Bharat Ratna, Gallantry Awards, Eligibility", "difficulty": "basic", "priority": 3},
        {"name": "Nobel Prize: Categories, History, Notable Indian Winners", "difficulty": "basic", "priority": 4},
        {"name": "Sports Awards in India: Khel Ratna, Arjuna, Dronacharya", "difficulty": "basic", "priority": 5},
    ],
}


def get_neo4j_driver():
    if not all([NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD]):
        raise ValueError("Missing Neo4j env vars: NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD")
    driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))
    with driver.session() as session:
        session.run("RETURN 1")
    print("Connected to Neo4j")
    return driver


def seed_curriculum():
    driver = get_neo4j_driver()
    total_subtopics = sum(len(subs) for subs in GK_CURRICULUM.values())

    with driver.session() as session:
        # Create curriculum root node
        session.run(
            """
            MERGE (c:GKCurriculum {id: $id})
            ON CREATE SET
                c.total_domains = $total_domains,
                c.total_subtopics = $total_subtopics,
                c.created_at = datetime()
            ON MATCH SET
                c.total_domains = $total_domains,
                c.total_subtopics = $total_subtopics
            """,
            id=CURRICULUM_ID,
            total_domains=len(GK_CURRICULUM),
            total_subtopics=total_subtopics,
        )
        print(f"Curriculum root: {CURRICULUM_ID} ({len(GK_CURRICULUM)} domains, {total_subtopics} subtopics)")

        for domain_name, subtopics in GK_CURRICULUM.items():
            # Create domain node
            session.run(
                """
                MATCH (c:GKCurriculum {id: $curriculum_id})
                MERGE (d:GKDomain {name: $name, curriculum_id: $curriculum_id})
                ON CREATE SET
                    d.subtopic_count = $subtopic_count,
                    d.covered_count = 0,
                    d.created_at = datetime()
                ON MATCH SET
                    d.subtopic_count = $subtopic_count
                MERGE (c)-[:HAS_DOMAIN]->(d)
                """,
                curriculum_id=CURRICULUM_ID,
                name=domain_name,
                subtopic_count=len(subtopics),
            )

            for st in subtopics:
                # Create subtopic node
                session.run(
                    """
                    MATCH (d:GKDomain {name: $domain_name, curriculum_id: $curriculum_id})
                    MERGE (st:GKSubtopic {name: $name, domain: $domain_name, curriculum_id: $curriculum_id})
                    ON CREATE SET
                        st.difficulty = $difficulty,
                        st.priority = $priority,
                        st.covered = false,
                        st.last_covered_date = null,
                        st.nugget_count = 0,
                        st.question_count = 0,
                        st.created_at = datetime()
                    MERGE (d)-[:HAS_SUBTOPIC]->(st)
                    """,
                    curriculum_id=CURRICULUM_ID,
                    domain_name=domain_name,
                    name=st["name"],
                    difficulty=st["difficulty"],
                    priority=st["priority"],
                )

            print(f"  {domain_name}: {len(subtopics)} subtopics")

    driver.close()
    print(f"\nDone. Seeded {total_subtopics} subtopics across {len(GK_CURRICULUM)} domains.")


def delete_curriculum():
    driver = get_neo4j_driver()
    with driver.session() as session:
        result = session.run(
            """
            MATCH (c:GKCurriculum {id: $id})
            OPTIONAL MATCH (c)-[:HAS_DOMAIN]->(d:GKDomain)
            OPTIONAL MATCH (d)-[:HAS_SUBTOPIC]->(st:GKSubtopic)
            DETACH DELETE st, d, c
            """,
            id=CURRICULUM_ID,
        )
        summary = result.consume()
        print(f"Deleted curriculum: {summary.counters.nodes_deleted} nodes, {summary.counters.relationships_deleted} relationships")
    driver.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed CLAT GK curriculum in Neo4j")
    parser.add_argument("--delete", action="store_true", help="Delete all curriculum nodes")
    args = parser.parse_args()

    if args.delete:
        delete_curriculum()
    else:
        seed_curriculum()
