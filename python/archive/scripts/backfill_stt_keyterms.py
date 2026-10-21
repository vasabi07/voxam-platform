"""
Backfill `ContentBlock.stt_keyterms` from CLAT batch JSONs into Neo4j.

Additive-only — does NOT MERGE or create any nodes. For each passage in the
batch JSONs, computes the block_id (using the per-section formula that the
original generator wrote), MATCHes the existing ContentBlock, and SETs
`stt_keyterms`. If the block_id doesn't match an existing node, it's logged
and skipped (cannot create or duplicate anything).

Per-section block_id formulas (must match what the generators wrote):
  - legal_reasoning : "{doc_id}::block::{passage_id}"                 (un-tagged)
  - english         : "{doc_id}::block::b{batch_num}::{passage_id}"   (batch-tagged)
  - lr (logical)    : "{doc_id}::block::b{batch_num}::{passage_id}"
  - qt              : "{doc_id}::block::b{batch_num}::{passage_id}"

Verification gates:
  - Before/after `count(ContentBlock)` per doc_id MUST be identical. The
    script aborts on mismatch (means we accidentally created nodes).
  - Per-section count of blocks with non-empty stt_keyterms is reported.

Usage:
  uv run python scripts/backfill_stt_keyterms.py             # all sections
  uv run python scripts/backfill_stt_keyterms.py --section english
  uv run python scripts/backfill_stt_keyterms.py --dry-run   # no writes
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

from dotenv import load_dotenv
from neo4j import GraphDatabase

load_dotenv()

NEO4J_URI = os.getenv("NEO4J_URI")
NEO4J_USER = os.getenv("NEO4J_USER")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD")

if not all([NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD]):
    sys.exit("Missing NEO4J_URI / NEO4J_USER / NEO4J_PASSWORD in env")


SCRIPTS_DIR = Path(__file__).parent

# (section_key, doc_id, glob, batch_tagged)
SECTIONS: list[tuple[str, str, str, bool]] = [
    ("legal", "clat-ug-legal-reasoning",          "clat_legal_reasoning_batch*.json", False),
    ("english", "clat-ug-english",                "clat_english_batch*.json",         True),
    ("lr",     "clat-ug-logical-reasoning",       "clat_lr_batch*.json",              True),
    ("qt",     "clat-ug-quantitative-techniques", "clat_qt_batch*.json",              True),
]


def batch_num_from_filename(path: Path) -> int:
    """Extract the trailing batch number, e.g. clat_english_batch3.json -> 3."""
    m = re.search(r"batch(\d+)\.json$", path.name)
    if not m:
        raise ValueError(f"Cannot parse batch number from {path.name}")
    return int(m.group(1))


def collect_updates(section: str, doc_id: str, glob: str, batch_tagged: bool) -> list[dict]:
    """Walk the section's batch JSONs and build (block_id, stt_keyterms) updates.
    Skips passages without stt_keyterms (so a partial curation pass doesn't blank
    fields)."""
    updates: list[dict] = []
    files = sorted(SCRIPTS_DIR.glob(glob))
    if not files:
        print(f"  ⚠️  No batch files matched {glob}")
        return updates

    for path in files:
        with open(path) as f:
            batch = json.load(f)

        bnum = batch_num_from_filename(path) if batch_tagged else None
        passages_in_file = 0
        passages_with_keyterms = 0

        for passage in batch.get("passages", []):
            passages_in_file += 1
            terms = passage.get("stt_keyterms") or []
            if not terms:
                continue  # skip — don't blank existing values on partial curation

            if batch_tagged:
                block_id = f"{doc_id}::block::b{bnum}::{passage['id']}"
            else:
                block_id = f"{doc_id}::block::{passage['id']}"

            updates.append({"block_id": block_id, "stt_keyterms": terms})
            passages_with_keyterms += 1

        print(f"  {path.name}: {passages_with_keyterms}/{passages_in_file} passages have stt_keyterms")

    return updates


def count_blocks(session, doc_id: str) -> int:
    rec = session.run(
        """
        MATCH (d:Document {documentId: $doc_id})-[:HAS_CONTENT_BLOCK]->(cb:ContentBlock)
        RETURN count(cb) AS n
        """,
        doc_id=doc_id,
    ).single()
    return rec["n"] if rec else 0


def count_blocks_with_keyterms(session, doc_id: str) -> int:
    rec = session.run(
        """
        MATCH (d:Document {documentId: $doc_id})-[:HAS_CONTENT_BLOCK]->(cb:ContentBlock)
        WHERE cb.stt_keyterms IS NOT NULL AND size(cb.stt_keyterms) > 0
        RETURN count(cb) AS n
        """,
        doc_id=doc_id,
    ).single()
    return rec["n"] if rec else 0


def apply_updates(session, updates: list[dict]) -> tuple[int, list[str]]:
    """Bulk-apply with UNWIND. Returns (matched_count, missing_block_ids)."""
    if not updates:
        return 0, []

    # Find which block_ids actually exist — anything missing is logged but not failing.
    existing = session.run(
        """
        UNWIND $updates AS u
        OPTIONAL MATCH (cb:ContentBlock {block_id: u.block_id})
        RETURN u.block_id AS bid, (cb IS NOT NULL) AS exists
        """,
        updates=updates,
    )
    missing: list[str] = []
    present: list[dict] = []
    present_set: set[str] = set()
    for record in existing:
        if record["exists"]:
            present_set.add(record["bid"])
        else:
            missing.append(record["bid"])

    for u in updates:
        if u["block_id"] in present_set:
            present.append(u)

    # Now the actual SET (additive — no MERGE, no node creation).
    result = session.run(
        """
        UNWIND $updates AS u
        MATCH (cb:ContentBlock {block_id: u.block_id})
        SET cb.stt_keyterms = u.stt_keyterms
        RETURN count(cb) AS updated
        """,
        updates=present,
    ).single()
    return (result["updated"] if result else 0), missing


def run_section(driver, section: str, doc_id: str, glob: str, batch_tagged: bool, dry_run: bool) -> None:
    print(f"\n=== {section} ({doc_id}) ===")
    updates = collect_updates(section, doc_id, glob, batch_tagged)
    print(f"  Total updates queued: {len(updates)}")

    if not updates:
        return

    with driver.session() as session:
        before = count_blocks(session, doc_id)
        before_kw = count_blocks_with_keyterms(session, doc_id)
        print(f"  Pre-write:  {before} ContentBlocks total, {before_kw} with stt_keyterms")

        if dry_run:
            print("  --dry-run: skipping write")
            return

        updated, missing = apply_updates(session, updates)
        if missing:
            print(f"  ⚠️  {len(missing)} block_ids not found in Neo4j (Cypher SET skipped them):")
            for bid in missing[:5]:
                print(f"      - {bid}")
            if len(missing) > 5:
                print(f"      ... and {len(missing) - 5} more")

        after = count_blocks(session, doc_id)
        after_kw = count_blocks_with_keyterms(session, doc_id)
        print(f"  Post-write: {after} ContentBlocks total, {after_kw} with stt_keyterms")
        print(f"  Updated: {updated} blocks")

        if after != before:
            sys.exit(
                f"❌ FATAL: ContentBlock count changed ({before} -> {after}). "
                "Script must be strictly additive — aborting."
            )


def main():
    parser = argparse.ArgumentParser(description="Backfill ContentBlock.stt_keyterms from CLAT batch JSONs")
    parser.add_argument("--section", choices=[s[0] for s in SECTIONS],
                        help="Only run this section (default: all)")
    parser.add_argument("--dry-run", action="store_true",
                        help="Read JSONs and count, but do not write to Neo4j")
    args = parser.parse_args()

    sections = [s for s in SECTIONS if not args.section or s[0] == args.section]

    driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))
    try:
        for section, doc_id, glob, batch_tagged in sections:
            run_section(driver, section, doc_id, glob, batch_tagged, args.dry_run)
    finally:
        driver.close()

    print("\n✅ Done")


if __name__ == "__main__":
    main()
