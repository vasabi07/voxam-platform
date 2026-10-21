"""
End-to-end test for the image pipeline rework (Bundles 1-3).

Runs the production-default ingestion path on chapter1.pdf, then queries
Neo4j directly to verify Question nodes have image_key, image_description,
and figure_ref. Then exercises the signing helper to confirm a real signed
URL fetches the image.

Usage:
    cd python && uv run python scripts/e2e_image_pipeline_test.py [--keep]

--keep: don't delete the test document from Neo4j at the end (useful for
manual inspection).
"""

import os
import sys
import time
import argparse

# Ensure repo root on path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# .env must be loaded before we import things that read it at module scope.
from dotenv import load_dotenv
load_dotenv()

# The repo's .env doesn't set R2_BUCKET (only R2_PUBLIC_BUCKET=voxam-clat),
# but the upload + signing code reads R2_BUCKET. Mirror it for this run so
# the new signed-URL path has a target.
os.environ.setdefault("R2_BUCKET", os.environ.get("R2_PUBLIC_BUCKET", "voxam-clat"))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--keep", action="store_true",
                        help="Don't delete the test doc from Neo4j after")
    parser.add_argument("--pdf", default="chapter1.pdf")
    args = parser.parse_args()

    pdf_path = args.pdf
    if not os.path.exists(pdf_path):
        print(f"❌ PDF not found at {pdf_path}")
        sys.exit(1)

    # Unique doc_id keyed on the wall clock so reruns don't collide.
    doc_id = f"e2e_test_{int(time.time())}"
    user_id = "e2e_test_user"

    print(f"\n{'='*60}")
    print(f"🧪 E2E image pipeline test")
    print(f"PDF: {pdf_path}")
    print(f"doc_id: {doc_id}")
    print(f"{'='*60}\n")

    # === Phase A: ingest ===
    from ingestion_workflow import IngestionPipeline
    pipeline = IngestionPipeline(config={
        "vision_llm": "gpt-4o-mini",
        "text_llm": "gpt-4.1",
    })
    t0 = time.time()
    summary = pipeline.ingest_document_fast(
        file_path=pdf_path,
        doc_id=doc_id,
        user_id=user_id,
        title="E2E test document",
        generate_questions=True,
    )
    elapsed_ingest = time.time() - t0
    print(f"\n⏱️  Ingestion completed in {elapsed_ingest:.1f}s")
    print(f"📊 Summary: {summary}")

    # === Phase B: inspect Neo4j ===
    from neo4j import GraphDatabase
    driver = GraphDatabase.driver(
        os.environ["NEO4J_URI"],
        auth=(os.environ["NEO4J_USER"], os.environ["NEO4J_PASSWORD"]),
    )
    print(f"\n🔍 Inspecting Neo4j for doc_id={doc_id}...")

    with driver.session() as sess:
        # Count questions, count those with image_key
        rec = sess.run(
            """
            MATCH (q:Question {doc_id: $doc_id})
            RETURN count(q) AS total,
                   count(q.image_key) AS with_key,
                   count(q.image_description) AS with_desc,
                   count(q.figure_ref) AS with_ref
            """,
            doc_id=doc_id,
        ).single()
        total, with_key, with_desc, with_ref = (
            rec["total"], rec["with_key"], rec["with_desc"], rec["with_ref"]
        )
        print(f"  Total Question nodes: {total}")
        print(f"  ...with image_key:         {with_key}")
        print(f"  ...with image_description: {with_desc}")
        print(f"  ...with figure_ref:        {with_ref}")

        # Sample 3 image-bearing questions
        rows = list(sess.run(
            """
            MATCH (q:Question {doc_id: $doc_id})
            WHERE q.image_key IS NOT NULL
            RETURN q.question_id AS id, q.text AS text, q.image_key AS key,
                   q.image_description AS desc, q.figure_ref AS ref
            LIMIT 3
            """,
            doc_id=doc_id,
        ))
        if rows:
            print(f"\n📋 Sample image-bearing questions:")
            for r in rows:
                print(f"  - {r['id']}")
                print(f"    text: {r['text'][:120]}...")
                print(f"    image_key: {r['key']}")
                print(f"    figure_ref: {r['ref']}")
                print(f"    description: {(r['desc'] or '')[:100]}...")

        # Sanity: ContentBlocks should still carry image_urls (chat retrieval needs them)
        cb_imgs = sess.run(
            """
            MATCH (d:Document {documentId: $doc_id})-[:HAS_CONTENT_BLOCK]->(cb:ContentBlock)
            WHERE size(cb.image_urls) > 0
            RETURN count(cb) AS blocks_with_images,
                   sum(size(cb.image_urls)) AS total_image_urls
            """,
            doc_id=doc_id,
        ).single()
        print(f"\n🖼️  ContentBlocks with image_urls: {cb_imgs['blocks_with_images']}"
              f" (total {cb_imgs['total_image_urls']} URLs)")

    # === Phase C: sign a key and fetch ===
    if rows:
        sample_key = rows[0]["key"]
        print(f"\n🔐 Signing image_key: {sample_key}")
        # Import here to avoid pulling in the FastAPI app at module load
        from api import _sign_image_keys
        signed_map = _sign_image_keys([sample_key], expires_in=3600)
        if not signed_map:
            print("  ❌ Signing failed (no signed_map entry)")
        else:
            url = signed_map[sample_key]
            print(f"  ✅ Signed URL: {url[:120]}...")
            assert "X-Amz-Signature" in url, "Signed URL missing AWS signature"
            # Fetch it to confirm it actually retrieves the image
            import httpx
            r = httpx.get(url, timeout=10.0)
            print(f"  HTTP {r.status_code} | bytes: {len(r.content)}"
                  f" | content-type: {r.headers.get('content-type')}")
            assert r.status_code == 200, f"Expected 200, got {r.status_code}"
            assert len(r.content) > 1000, "Response too small to be a real image"

    # === Phase D: cleanup ===
    if not args.keep:
        with driver.session() as sess:
            sess.run(
                """
                MATCH (d:Document {documentId: $doc_id})
                OPTIONAL MATCH (d)-[:HAS_CONTENT_BLOCK]->(cb:ContentBlock)
                OPTIONAL MATCH (q:Question {doc_id: $doc_id})
                OPTIONAL MATCH (c:Concept {doc_id: $doc_id})
                OPTIONAL MATCH (d)-[:HAS_CHAPTER]->(ch:Chapter)
                OPTIONAL MATCH (ch)-[:HAS_SECTION]->(s:Section)
                DETACH DELETE q, c, s, ch, cb, d
                """,
                doc_id=doc_id,
            )
        print(f"\n🧹 Cleaned up test doc {doc_id} from Neo4j")
    else:
        print(f"\n💾 Kept doc {doc_id} in Neo4j (--keep)")

    driver.close()
    print(f"\n✅ E2E test complete (total {time.time() - t0:.1f}s)")


if __name__ == "__main__":
    main()
