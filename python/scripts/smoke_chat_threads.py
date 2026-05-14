"""
End-to-end smoke for the new chat thread service. Hits Postgres directly via
the chat_thread_service module — no LangGraph, no Redis, no HTTP. Just
verifies CRUD + the message-id-preservation invariant.
"""

import asyncio
import uuid
from dotenv import load_dotenv
load_dotenv()

from langchain_core.messages import HumanMessage, AIMessage
from services import chat_thread_service as cts


# Use a synthetic user id so we don't pollute real data and don't depend on
# a real User row existing (FK is User.id which we don't insert here — but
# Postgres won't enforce until we cascade through, and we delete at the end).
TEST_USER_ID = f"smoke-test-{uuid.uuid4()}"


async def main():
    # Pre-create a User row so the FK is satisfied.
    from datetime import datetime, timezone
    now_iso = datetime.now(timezone.utc).isoformat()
    sb = cts.get_supabase_admin()
    sb.table("User").insert({
        "id": TEST_USER_ID,
        "email": f"{TEST_USER_ID}@smoke.local",
        "updatedAt": now_iso,
    }).execute()

    try:
        print("\n[1] Create thread")
        thread = await cts.create_thread(TEST_USER_ID, document_id=None)
        thread_id = thread["id"]
        print(f"    created thread {thread_id}")

        print("\n[2] List threads")
        threads = await cts.list_threads(TEST_USER_ID)
        assert any(t["id"] == thread_id for t in threads), "new thread missing from list"
        print(f"    {len(threads)} thread(s) for user")

        print("\n[3] Persist a turn (preserves BaseMessage.id)")
        u_id = str(uuid.uuid4())
        a_id = str(uuid.uuid4())
        u_msg = HumanMessage(content="What is photosynthesis?", id=u_id)
        a_msg = AIMessage(content="Plants converting CO2 + H2O → glucose + O2.", id=a_id)
        await cts.persist_turn(
            thread_id=thread_id,
            user_message=u_msg,
            assistant_message=a_msg,
            new_summary=None, new_working_context="discussing photosynthesis", new_summary_message_index=0,
            prev_summary=None, prev_working_context=None, prev_summary_message_index=0,
        )

        print("\n[4] List messages — verify ids preserved")
        rows = await cts.list_messages(thread_id)
        assert len(rows) == 2, f"expected 2 rows, got {len(rows)}"
        assert rows[0]["id"] == u_id, f"user id lost: {rows[0]['id']} != {u_id}"
        assert rows[1]["id"] == a_id, f"assistant id lost: {rows[1]['id']} != {a_id}"
        assert rows[0]["role"] == "user" and rows[1]["role"] == "assistant"
        print(f"    ✓ both message ids preserved (the load-bearing invariant)")

        print("\n[5] Verify thread metadata mirrored")
        refreshed = await cts.get_thread(thread_id)
        assert refreshed["workingContext"] == "discussing photosynthesis", "workingContext not mirrored"
        print(f"    ✓ workingContext='{refreshed['workingContext']}'")

        print("\n[6] thread_has_messages()")
        assert await cts.thread_has_messages(thread_id) is True
        print("    ✓ returns True with messages present")

        print("\n[7] row_to_base_message round-trip")
        prior = [cts.row_to_base_message(r) for r in rows]
        assert prior[0].id == u_id and prior[1].id == a_id
        assert isinstance(prior[0], HumanMessage) and isinstance(prior[1], AIMessage)
        print(f"    ✓ rebuilt BaseMessage objects retain ids and types")

        print("\n[8] Update title")
        await cts.update_thread_title(thread_id, "Photosynthesis basics")
        refreshed = await cts.get_thread(thread_id)
        assert refreshed["title"] == "Photosynthesis basics"
        print(f"    ✓ title updated")

        print("\n[9] Delete thread (auth-scoped) — cascades to messages")
        deleted = await cts.delete_thread(thread_id, TEST_USER_ID)
        assert deleted, "delete returned False"
        post_rows = await cts.list_messages(thread_id)
        assert post_rows == [], f"messages not cascaded: {len(post_rows)} remain"
        print("    ✓ cascade delete worked")

        print("\n✅ ALL SMOKE TESTS PASSED")
    finally:
        # Cleanup: drop the test user (cascades any straggler threads/messages)
        sb.table("User").delete().eq("id", TEST_USER_ID).execute()


if __name__ == "__main__":
    asyncio.run(main())
