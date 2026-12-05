"""
Curated `Concept-[:REQUIRES]->Concept` edges for the CLAT UG sections.

A prerequisite is often first taught by a later passage, or a later batch, than
the one that lists it. So the edges cannot be created while concepts are still
being written: every generator calls link_prerequisites() after its passage
loop, with the pairs from ALL of the section's batch files. Whichever batch is
ingested last completes the links, in any order.

Run directly to compare the curated pairs with a graph, and to backfill:

    uv run python scripts/clat_prerequisites.py            # read-only report
    uv run python scripts/clat_prerequisites.py --apply    # create missing edges

A non-local NEO4J_URI also needs --allow-remote. Only MERGEs relationships
between existing concepts: it never creates or deletes a node, and it is safe
to re-run. No model or embedding calls.
"""

import argparse
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

SCRIPTS_DIR = Path(__file__).resolve().parent

SECTION_BATCHES = {
    "clat-ug-legal-reasoning": "clat_legal_reasoning_batch*.json",
    "clat-ug-english": "clat_english_batch*.json",
    "clat-ug-logical-reasoning": "clat_lr_batch*.json",
    "clat-ug-quantitative-techniques": "clat_qt_batch*.json",
}


def load_section_batches(doc_id: str) -> list[dict]:
    paths = sorted(
        SCRIPTS_DIR.glob(SECTION_BATCHES[doc_id]),
        key=lambda p: int(re.search(r"batch(\d+)", p.name).group(1)),
    )
    if not paths:
        raise FileNotFoundError(f"No batch files for {doc_id} in {SCRIPTS_DIR}")
    return [json.loads(p.read_text()) for p in paths]


def curated_pairs(batches: list[dict]) -> list[tuple[str, str]]:
    """Distinct (concept, prerequisite) pairs, self-references dropped."""
    return sorted({
        (concept, prereq)
        for batch in batches
        for passage in batch["passages"]
        for concept, prereqs in passage.get("concepts_prerequisites", {}).items()
        for prereq in prereqs
        if concept != prereq
    })


def link_prerequisites(session, doc_id: str, batch: dict | None = None) -> int:
    """MERGE every curated pair whose two concepts exist. Returns edges created.

    `batch` is the one being ingested, in case it is not among the section's
    files. A pair with a concept not in the graph yet is left for a later run.
    """
    batches = load_section_batches(doc_id)
    if batch is not None:
        batches.append(batch)
    result = session.run(
        """
        UNWIND $pairs AS pair
        MATCH (c1:Concept {name: pair[0], doc_id: $doc_id})
        MATCH (c2:Concept {name: pair[1], doc_id: $doc_id})
        WHERE c1 <> c2
        MERGE (c1)-[:REQUIRES]->(c2)
        """,
        pairs=[list(p) for p in curated_pairs(batches)],
        doc_id=doc_id,
    )
    return result.consume().counters.relationships_created


def compare(pairs, concepts: set[str], edges: set[tuple[str, str]]) -> dict:
    """Sort curated pairs by what the graph holds.

    missing    - both concepts exist, edge absent (a backfill creates these)
    unlinkable - a concept is not in the graph, so no edge can be made
    extra      - edge in the graph that no batch file lists
    """
    pairs = set(pairs)
    linkable = {(c, p) for c, p in pairs if c in concepts and p in concepts}
    return {
        "curated": len(pairs),
        "present": sorted(pairs & edges),
        "missing": sorted(linkable - edges),
        "unlinkable": sorted(pairs - linkable - edges),
        "extra": sorted(edges - pairs),
    }


def _read_graph(tx, doc_id: str):
    concepts = {
        r["name"] for r in tx.run(
            "MATCH (c:Concept {doc_id: $doc_id}) RETURN c.name AS name", doc_id=doc_id)
    }
    edges = {
        (r["concept"], r["prereq"]) for r in tx.run(
            """
            MATCH (c:Concept {doc_id: $doc_id})-[:REQUIRES]->(p:Concept {doc_id: $doc_id})
            RETURN c.name AS concept, p.name AS prereq
            """, doc_id=doc_id)
    }
    return concepts, edges


def main():
    parser = argparse.ArgumentParser(description="Check or backfill CLAT REQUIRES edges")
    parser.add_argument("--apply", action="store_true", help="Create the missing edges")
    parser.add_argument("--allow-remote", action="store_true",
                        help="Permit a NEO4J_URI that is not on this machine")
    parser.add_argument("--verbose", action="store_true", help="List unlinkable and extra pairs too")
    args = parser.parse_args()

    from dotenv import load_dotenv
    from neo4j import GraphDatabase

    load_dotenv()
    uri = os.getenv("NEO4J_URI")
    if not uri:
        sys.exit("NEO4J_URI is not set")
    host = urlparse(uri).hostname
    print(f"Neo4j host: {host}  ({'WRITE' if args.apply else 'read-only'})")
    if host not in ("localhost", "127.0.0.1", "::1") and not args.allow_remote:
        sys.exit("Not a local database. Re-run with --allow-remote if you mean it.")

    driver = GraphDatabase.driver(uri, auth=(os.getenv("NEO4J_USER"), os.getenv("NEO4J_PASSWORD")))
    with driver, driver.session() as session:
        for doc_id in SECTION_BATCHES:
            pairs = curated_pairs(load_section_batches(doc_id))
            concepts, edges = session.execute_read(_read_graph, doc_id)
            report = compare(pairs, concepts, edges)
            print(f"\n{doc_id}: {len(concepts)} concepts in graph")
            print("  curated {curated}, present {p}, missing {m}, unlinkable {u}, extra {e}".format(
                curated=report["curated"], p=len(report["present"]), m=len(report["missing"]),
                u=len(report["unlinkable"]), e=len(report["extra"])))
            for concept, prereq in report["missing"]:
                print(f"    missing: {concept} -> {prereq}")
            if args.verbose:
                for kind in ("unlinkable", "extra"):
                    for concept, prereq in report[kind]:
                        print(f"    {kind}: {concept} -> {prereq}")
            if args.apply:
                if concepts:
                    print(f"  created {link_prerequisites(session, doc_id)} edges")
                else:
                    print("  section not ingested here; nothing to link")


if __name__ == "__main__":
    main()
