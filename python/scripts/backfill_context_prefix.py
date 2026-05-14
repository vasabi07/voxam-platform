"""
Backfill context_prefix + new embeddings on existing ContentBlocks.

Use case: the ingestion pipeline now generates an LLM-written 2-3 sentence
"situating context" per chunk and prepends it to combined_context before
embedding (Anthropic Contextual Retrieval). Existing docs ingested before this
change have plain embeddings; this script rewrites them in place.

Defaults to DRY-RUN — pass --apply to actually mutate Neo4j.

Usage:
    cd python
    # See what would change for one doc
    uv run python scripts/backfill_context_prefix.py --doc-id clat-gk-collection
    # Apply
    uv run python scripts/backfill_context_prefix.py --doc-id clat-gk-collection --apply
    # All docs
    uv run python scripts/backfill_context_prefix.py --apply --all
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from dotenv import load_dotenv
load_dotenv()

from ingestion_workflow import (  # noqa: E402
    IngestionPipeline,
    ContentBlock,
    embed_text,
    get_neo4j_driver,
    build_combined_context_with_figures,
)


def _row_to_block(row: dict) -> ContentBlock:
    """Hydrate a ContentBlock from a Neo4j row so we can reuse the pipeline helpers."""
    cb = ContentBlock()
    cb.chunk_index = row.get("chunk_index") or 0
    cb.text_content = row.get("text_content") or ""
    cb.chapter_title = row.get("chapter_title")
    cb.section_title = row.get("section_title")
    cb.heading_level = row.get("heading_level") or 0
    cb.content_type = row.get("content_type") or "narrative"
    return cb


def fetch_blocks(driver, doc_id: str | None, limit: int | None):
    cypher = """
        MATCH (d:Document)-[:HAS_CONTENT_BLOCK]->(cb:ContentBlock)
        WHERE ($doc_id = '' OR d.documentId = $doc_id)
          AND cb.text_content IS NOT NULL AND cb.text_content <> ''
        RETURN cb.block_id AS block_id,
               cb.chunk_index AS chunk_index,
               cb.text_content AS text_content,
               cb.combined_context AS combined_context,
               cb.context_prefix AS context_prefix,
               cb.chapter_title AS chapter_title,
               cb.section_title AS section_title,
               cb.heading_level AS heading_level,
               cb.content_type AS content_type,
               d.documentId AS doc_id,
               d.title AS doc_title
        ORDER BY d.documentId, cb.chunk_index
    """
    if limit:
        cypher += f"\nLIMIT {int(limit)}"
    with driver.session() as s:
        return [dict(r) for r in s.run(cypher, doc_id=doc_id or "")]


def update_block(driver, block_id: str, prefix: str, combined_context: str, embedding: list[float]):
    with driver.session() as s:
        s.run(
            """
            MATCH (cb:ContentBlock {block_id: $block_id})
            SET cb.context_prefix = $prefix,
                cb.combined_context = $combined_context,
                cb.embedding = $embedding,
                cb.updated_at = datetime()
            """,
            block_id=block_id,
            prefix=prefix,
            combined_context=combined_context,
            embedding=embedding,
        )


def process_one(pipe: IngestionPipeline, row: dict) -> dict:
    """Generate prefix + new embedding for a single row. Network-heavy."""
    block = _row_to_block(row)
    doc_title = row.get("doc_title") or ""
    prefix = ""
    fail_reason = None
    try:
        prefix = pipe._generate_context_prefix(block, doc_title=doc_title) or ""
    except Exception as e:
        fail_reason = f"prefix: {e}"
    if not prefix and not fail_reason:
        fail_reason = "prefix: empty"
    block.context_prefix = prefix
    new_combined = build_combined_context_with_figures(block)
    new_embedding = []
    if new_combined:
        try:
            new_embedding = embed_text(new_combined) or []
        except Exception as e:
            fail_reason = f"embed: {e}"
    if not new_embedding and not fail_reason:
        fail_reason = "embed: empty"
    return {
        "block_id": row["block_id"],
        "doc_id": row["doc_id"],
        "prefix": prefix,
        "combined_context": new_combined[:5000],
        "embedding": new_embedding,
        "ok": bool(prefix and new_embedding),
        "fail_reason": fail_reason,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--doc-id", default=None, help="Limit to one document")
    parser.add_argument("--all", action="store_true", help="Process all docs")
    parser.add_argument("--apply", action="store_true", help="Actually write to Neo4j (default: dry-run)")
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--limit", type=int, default=None, help="Limit number of blocks (for testing)")
    parser.add_argument("--skip-existing", action="store_true",
                        help="Skip blocks that already have a non-empty context_prefix")
    args = parser.parse_args()

    if not args.doc_id and not args.all:
        print("Pass --doc-id <id> or --all (refusing to run without scope).")
        sys.exit(1)

    # Force the prefix generator on regardless of env (the env flag controls
    # the live ingestion pipeline, but the backfill script always wants to run).
    os.environ["RAG_INGEST_CONTEXT_PREFIX"] = "1"

    driver = get_neo4j_driver()
    rows = fetch_blocks(driver, args.doc_id, args.limit)

    if args.skip_existing:
        rows = [r for r in rows if not (r.get("context_prefix") or "").strip()]

    print(f"Found {len(rows)} blocks to process (apply={args.apply}, workers={args.workers})")
    if not rows:
        print("Nothing to do.")
        return

    # Minimal pipeline init — _generate_context_prefix doesn't touch text/vision LLMs
    # so this runs even if the heavy chat-model factories error out.
    try:
        pipe = IngestionPipeline(config={})
    except Exception as e:
        print(f"⚠️ IngestionPipeline init partial-fail (ok for prefix-only run): {e}")
        pipe = IngestionPipeline.__new__(IngestionPipeline)
        pipe.config = {}
        pipe.neo4j_driver = driver

    t0 = time.time()
    results: list[dict] = []
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        futures = {ex.submit(process_one, pipe, r): r for r in rows}
        done = 0
        for fut in as_completed(futures):
            r = fut.result()
            results.append(r)
            done += 1
            if done % 10 == 0 or done == len(rows):
                elapsed = time.time() - t0
                rate = done / elapsed if elapsed > 0 else 0
                print(f"  {done}/{len(rows)} processed ({rate:.1f}/s)")

    ok = sum(1 for r in results if r["ok"])
    print(f"\nGenerated: {ok}/{len(results)} successful")
    if ok < len(results):
        from collections import Counter
        reasons = Counter(r.get("fail_reason") or "unknown" for r in results if not r["ok"])
        print("Failure reasons:")
        for reason, n in reasons.most_common(10):
            print(f"  {n} × {reason[:120]}")
    print("\nSamples (first 3):")
    for r in results[:3]:
        print(f"  - {r['block_id']}")
        print(f"    prefix: {r['prefix'][:150]}...")
        print(f"    embedding_dim: {len(r['embedding'])}")
        print()

    if args.apply:
        print("Writing to Neo4j...")
        written = 0
        for r in results:
            if r["ok"]:
                update_block(driver, r["block_id"], r["prefix"], r["combined_context"], r["embedding"])
                written += 1
                if written % 20 == 0:
                    print(f"  wrote {written}/{ok}")
        print(f"✅ Wrote {written} blocks")
    else:
        print("DRY RUN — pass --apply to write changes.")

    driver.close()


if __name__ == "__main__":
    main()
