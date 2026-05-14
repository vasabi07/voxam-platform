"""
Pen-probe the chat thread service directly (bypassing HTTP) to verify
ownership scoping holds at the data layer. Specifically:

  1. User A creates a thread.
  2. User B tries to read it via get_thread_for_user → should be None.
  3. User B tries to delete it via delete_thread → should return False.
  4. User B tries to list threads → should NOT include user A's thread.

If any of these leak, we have a bug.
"""

import asyncio
import uuid
from datetime import datetime, timezone

from dotenv import load_dotenv
load_dotenv()

from langchain_core.messages import HumanMessage, AIMessage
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

    failures = []

    try:
        print(f"User A: {user_a}")
        print(f"User B: {user_b}")

        # ── A creates a thread ──
        thread_a = await cts.create_thread(user_a, document_id=None)
        thread_a_id = thread_a["id"]
        print(f"\n[1] User A created thread {thread_a_id}")

        # Add a message
        u_id = str(uuid.uuid4())
        a_id = str(uuid.uuid4())
        await cts.persist_turn(
            thread_id=thread_a_id,
            user_message=HumanMessage(content="user A's secret question", id=u_id),
            assistant_message=AIMessage(content="user A's secret answer", id=a_id),
            new_summary=None, new_working_context=None, new_summary_message_index=0,
            prev_summary=None, prev_working_context=None, prev_summary_message_index=0,
        )
        print(f"    persisted 1 turn")

        # ── User B tries to access ──
        print(f"\n[2] User B tries get_thread_for_user(thread_a, user_b)")
        leaked = await cts.get_thread_for_user(thread_a_id, user_b)
        if leaked is not None:
            failures.append(f"LEAK: user B got user A's thread row: {leaked}")
            print(f"    ✗ LEAKED: {leaked}")
        else:
            print(f"    ✓ correctly returned None")

        # ── User B tries to list threads ──
        print(f"\n[3] User B lists threads")
        b_threads = await cts.list_threads(user_b)
        b_ids = [t["id"] for t in b_threads]
        if thread_a_id in b_ids:
            failures.append(f"LEAK: user B's thread list includes user A's thread")
            print(f"    ✗ LEAKED: A's thread in B's list")
        else:
            print(f"    ✓ B's list ({len(b_threads)} threads) does not include A's")

        # ── User B tries to delete ──
        print(f"\n[4] User B tries delete_thread(thread_a, user_b)")
        deleted = await cts.delete_thread(thread_a_id, user_b)
        # delete_thread returns False because the WHERE eq("userId", user_b) doesn't match.
        # But we also need to verify the row STILL EXISTS afterwards.
        post_thread = await cts.get_thread(thread_a_id)
        if deleted or post_thread is None:
            failures.append(f"LEAK: user B was able to delete user A's thread (deleted={deleted})")
            print(f"    ✗ LEAKED: deleted={deleted}, post_thread={post_thread}")
        else:
            print(f"    ✓ delete returned False, thread still exists")

        # ── Verify A can still see/use their own thread ──
        print(f"\n[5] User A reads their own thread (control)")
        own = await cts.get_thread_for_user(thread_a_id, user_a)
        if own is None:
            failures.append("REGRESSION: user A can't read their own thread")
            print(f"    ✗ regression — A can't read their own thread")
        else:
            print(f"    ✓ A can still access their thread")

        # ── Verify A's messages are intact ──
        print(f"\n[6] User A's messages are intact (control)")
        msgs = await cts.list_messages(thread_a_id)
        if len(msgs) != 2:
            failures.append(f"REGRESSION: user A has {len(msgs)} msgs, expected 2")
            print(f"    ✗ {len(msgs)} messages remain")
        else:
            print(f"    ✓ 2 messages remain")

        # ── Result ──
        print("\n" + "=" * 60)
        if failures:
            print("❌ AUDIT FAILED")
            for f in failures:
                print(f"  - {f}")
        else:
            print("✅ AUDIT PASSED — no cross-user leaks at data layer")
        print("=" * 60)
        return 0 if not failures else 1

    finally:
        # Clean up — delete users (cascades thread + messages)
        sb.table("User").delete().eq("id", user_a).execute()
        sb.table("User").delete().eq("id", user_b).execute()
        print(f"\nCleaned up test users")


if __name__ == "__main__":
    import sys
    sys.exit(asyncio.run(main()))
