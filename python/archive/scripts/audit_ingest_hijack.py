"""
Audit-only check (no actual hijack run): inspect whether the /ingest
endpoint validates that `document_id` in the request body belongs to
the authenticated user.

We don't actually run the celery job — we just inspect the code path
and confirm there's no ownership check between
  request.data.document_id  →  ingest_document.delay(document_id, user_id, file_key)

If there's no check, a malicious user can submit any document_id including
another user's, causing:
  1. Their celery worker to overwrite the doc's content blocks in Neo4j
  2. The MERGE (u:User {id: user_b})-[:UPLOADED]->(d {documentId: doc_a})
     to attach an UPLOADED edge from user B to user A's document
  3. User B's user-scoped retrieval would then return user A's content.

This script just prints the relevant code section to confirm the audit.
"""

from pathlib import Path
import re

api_path = Path(__file__).parent.parent / "api.py"
src = api_path.read_text()

# Find the /ingest handler
match = re.search(r'@app\.post\("/ingest"\).*?(?=@app\.|^\Z)', src, re.DOTALL | re.MULTILINE)
if not match:
    print("Could not find /ingest handler")
    raise SystemExit(1)

ingest_block = match.group(0)

print("==== /ingest handler — current source ====")
print(ingest_block[:2500])
print()

# Heuristic checks
checks = [
    ("Verifies document_id ownership in Postgres",
     "Document.*select.*userId" in ingest_block.replace("\n", " ") or
     "userId" in ingest_block and ".eq(\"id\", document_id)" in ingest_block),
    ("Verifies file_key starts with uploads/{user_id}/",
     f"uploads/" in ingest_block and "user_id" in ingest_block and "startswith" in ingest_block),
    ("Verifies document_id row.userId == authenticated user",
     "doc.get(\"userId\") != user_id" in ingest_block or 'doc["userId"]' in ingest_block),
]

print("==== Ownership-check heuristics ====")
for label, ok in checks:
    print(f"  [{'✓' if ok else '✗'}] {label}")

print()
print("==== Verdict ====")
if not any(ok for _, ok in checks):
    print("✗ /ingest does NOT verify that document_id and file_key belong to the")
    print("  authenticated user. Combined with ingestion_workflow's MERGE-by-doc_id,")
    print("  this allows a forged UPLOADED edge to another user's document.")
    print()
    print("Recommended fix in api.py /ingest, before the .delay() call:")
    print()
    print('  doc = sb.table("Document").select("userId, fileKey").eq("id", document_id).single().execute()')
    print('  if not doc.data or doc.data["userId"] != user_id:')
    print('      return {"error": "Unauthorized"}')
    print('  if doc.data["fileKey"] != file_key:')
    print('      return {"error": "file_key does not match document"}')
else:
    print("✓ Some ownership check appears present.")
