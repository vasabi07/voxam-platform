"""
Generate baseline embeddings (text_content only, no context prefix) for every
ContentBlock and store them on `embedding_baseline`. Then create a parallel
vector index `contentBlockEmbeddingBaselineIdx` so the A/B harness can query
the same corpus with both embedding variants for a clean comparison.

Run once after the context-prefix backfill so we have:
- cb.embedding           = enriched (text + context_prefix)
- cb.embedding_baseline  = plain (text_content only)

Usage:
    cd python
    uv run python scripts/generate_baseline_embeddings.py --doc-id clat-gk-collection --apply
"""

from __future__ import annotations

import argparse
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from dotenv import load_dotenv
load_dotenv()

from ingestion_workflow import embed_text, get_neo4j_driver  # noqa: E402


BASELINE_INDEX_NAME = "contentBlockEmbeddingBaselineIdx"


def fetch_blocks(driver, doc_id: str | None, limit: int | None, only_missing: bool):
    cypher = """
        MATCH (d:Document)-[:HAS_CONTENT_BLOCK]->(cb:ContentBlock)
        WHERE ($doc_id = '' OR d.documentId = $doc_id)
          AND cb.text_content IS NOT NULL AND cb.text_content <> ''
    """
    if only_missing:
        cypher += "AND (cb.embedding_baseline IS NULL OR size(cb.embedding_baseline) = 0)\n"
    cypher += """
        RETURN cb.block_id AS block_id, cb.text_content AS text_content
        ORDER BY cb.chunk_index
    """
    if limit:
        cypher += f"\nLIMIT {int(limit)}"
    with driver.session() as s:
        return [dict(r) for r in s.run(cypher, doc_id=doc_id or "")]


def update_baseline(driver, block_id: str, embedding: list[float]):
    with driver.session() as s:
        s.run(
            "MATCH (cb:ContentBlock {block_id: $block_id}) SET cb.embedding_baseline = $emb",
            block_id=block_id,
            emb=embedding,
        )


def ensure_index(driver):
    with driver.session() as s:
        existing = [r["name"] for r in s.run("SHOW INDEXES")]
        if BASELINE_INDEX_NAME in existing:
            print(f"✅ Index {BASELINE_INDEX_NAME} already exists")
            return
        s.run(
            f"""
            CREATE VECTOR INDEX {BASELINE_INDEX_NAME} IF NOT EXISTS
            FOR (cb:ContentBlock)
            ON cb.embedding_baseline
            OPTIONS {{ indexConfig: {{
                `vector.dimensions`: 1536,
                `vector.similarity_function`: 'cosine'
            }} }}
            """
        )
        print(f"✅ Created vector index: {BASELINE_INDEX_NAME}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--doc-id", default=None)
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--apply", action="store_true", help="Actually write")
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--only-missing", action="store_true",
                        help="Skip blocks that already have embedding_baseline")
    args = parser.parse_args()

    if not args.doc_id and not args.all:
        print("Pass --doc-id <id> or --all")
        sys.exit(1)

    driver = get_neo4j_driver()

    rows = fetch_blocks(driver, args.doc_id, args.limit, args.only_missing)
    print(f"Found {len(rows)} blocks to embed (apply={args.apply})")
    if not rows:
        print("Nothing to do.")
        return

    t0 = time.time()
    results: list[dict] = []
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        futures = {ex.submit(embed_text, r["text_content"]): r for r in rows}
        done = 0
        for fut in as_completed(futures):
            r = futures[fut]
            try:
                emb = fut.result() or []
            except Exception as e:
                emb = []
                print(f"   ⚠️ embed failed for {r['block_id']}: {e}")
            results.append({"block_id": r["block_id"], "embedding": emb, "ok": bool(emb)})
            done += 1
            if done % 20 == 0:
                rate = done / (time.time() - t0)
                print(f"  {done}/{len(rows)} embedded ({rate:.1f}/s)")

    ok = sum(1 for r in results if r["ok"])
    print(f"\nGenerated: {ok}/{len(results)} successful")

    if args.apply:
        print("Writing to Neo4j...")
        for r in results:
            if r["ok"]:
                update_baseline(driver, r["block_id"], r["embedding"])
        print(f"✅ Wrote {ok} baseline embeddings")
        ensure_index(driver)
    else:
        print("DRY RUN — pass --apply to write changes.")

    driver.close()


if __name__ == "__main__":
    main()
