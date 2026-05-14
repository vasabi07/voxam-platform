"""
Verify the doc_id ownership leak in /chat/threads create path.

Scenario:
  - User A uploads document D_A.
  - User B knows the UUID of D_A (e.g. leaked URL, brute force).
  - User B calls POST /chat/threads with doc_id = D_A.
  - Backend currently accepts this and creates a ChatThread for user B
    with documentId = D_A — without verifying ownership.

This script doesn't go through HTTP; it calls cts.create_thread directly.
Outcome we want post-fix: create_thread should reject if doc_id doesn't
belong to user_id.
"""

import asyncio
import uuid
from datetime import datetime, timezone

from dotenv import load_dotenv
load_dotenv()

from services import chat_thread_service as cts


def make_user(sb, prefix: str) -> str:
    uid = f"audit-{prefix}-{uuid.uuid4()}"
    now = datetime.now(timezone.utc).isoformat()
    sb.table("User").insert({
        "id": uid, "email": f"{uid}@audit.local", "updatedAt": now,
    }).execute()
    return uid


async def main():
    sb = cts.get_supabase_admin()
    user_a = make_user(sb, "A")
    user_b = make_user(sb, "B")

    # Create a Document row owned by A
    doc_a_id = str(uuid.uuid4())
    now_iso = datetime.now(timezone.utc).isoformat()
    sb.table("Document").insert({
        "id": doc_a_id,
        "userId": user_a,
        "title": "user A's secret doc",
        "fileKey": f"uploads/{user_a}/secret.pdf",
        "createdAt": now_iso,
        "updatedAt": now_iso,
    }).execute()

    print(f"User A: {user_a}")
    print(f"User B: {user_b}")
    print(f"Doc A : {doc_a_id} (owned by A)")

    try:
        print("\n[Probe] User B creates a chat thread with doc_id = A's doc")
        thread = await cts.create_thread(user_b, document_id=doc_a_id)

        if thread.get("documentId") == doc_a_id:
            print(f"  ✗ LEAK: thread {thread['id']} for user B has documentId={doc_a_id}")
            print("    The current create_thread does NOT enforce ownership.")
            print("    Recommended fix: validate doc_id belongs to user_id before insert.")
            verdict = "LEAK CONFIRMED"
        else:
            print(f"  ✓ thread does not carry the unauthorized doc_id")
            verdict = "OK"

        # Cleanup the bad thread
        sb.table("ChatThread").delete().eq("id", thread["id"]).execute()

        print(f"\nVerdict: {verdict}")
    finally:
        sb.table("Document").delete().eq("id", doc_a_id).execute()
        sb.table("User").delete().eq("id", user_a).execute()
        sb.table("User").delete().eq("id", user_b).execute()


if __name__ == "__main__":
    asyncio.run(main())
