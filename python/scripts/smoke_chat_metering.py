"""
Smoke test for chat message metering.

Verifies that the chat-graph's `credit_check_node` correctly gates and
deducts against the user's Entitlement (product=WORKSPACE) row. Does NOT
hit the LLM — invokes the node function directly with a synthetic config.

Flow:
  1. Pick a real user from the User table (defaults to CLAT_BETA_ADMIN_USER_ID
     if set, else the first user found).
  2. Snapshot their original Entitlement(WORKSPACE) chat counters.
  3. Set chatMessagesGranted=2, chatMessagesUsed=0.
  4. Call credit_check_node three times and assert:
     - call 1: passes, used becomes 1
     - call 2: passes, used becomes 2
     - call 3: gate trips, returns the limit-reached AIMessage, used stays 2
  5. Restore the snapshot, no matter what.

Run:
  cd python && uv run python scripts/smoke_chat_metering.py
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from dotenv import load_dotenv
load_dotenv(Path(__file__).parent.parent / ".env")

from credits import get_supabase_client, get_user_credits, Product  # noqa: E402
from agents.chat_agent import credit_check_node  # noqa: E402
from langchain_core.messages import AIMessage  # noqa: E402


PRODUCT = Product.WORKSPACE.value


def pick_user() -> dict:
    """Find a user with a WORKSPACE entitlement to run the smoke test against."""
    sb = get_supabase_client()
    admin_id = os.getenv("CLAT_BETA_ADMIN_USER_ID") or os.getenv("ADMIN_USER_ID")
    if admin_id:
        result = (
            sb.table("Entitlement")
            .select("id, userId, chatMessagesUsed, chatMessagesGranted")
            .eq("userId", admin_id)
            .eq("product", PRODUCT)
            .maybe_single()
            .execute()
        )
        if result and result.data:
            return result.data
        print(f"WARN: admin user {admin_id} has no WORKSPACE entitlement, falling back")

    result = (
        sb.table("Entitlement")
        .select("id, userId, chatMessagesUsed, chatMessagesGranted")
        .eq("product", PRODUCT)
        .limit(1)
        .execute()
    )
    if not result.data:
        raise RuntimeError(
            "No WORKSPACE Entitlement rows found. Create one via signup or seed first."
        )
    return result.data[0]


def set_chat_quota(entitlement_id: str, used: int, granted: int) -> None:
    sb = get_supabase_client()
    sb.table("Entitlement").update(
        {"chatMessagesUsed": used, "chatMessagesGranted": granted}
    ).eq("id", entitlement_id).execute()


def fetch_used(user_id: str) -> int:
    return get_user_credits(user_id, PRODUCT)["chatMessages"]["used"]


def main() -> int:
    ent = pick_user()
    user_id = ent["userId"]
    ent_id = ent["id"]
    original_used = ent["chatMessagesUsed"]
    original_granted = ent["chatMessagesGranted"]

    print(f"== Chat metering smoke test (product={PRODUCT}) ==")
    print(f"Test user: {user_id}")
    print(f"Original: used={original_used} granted={original_granted}")
    print()

    config = {"configurable": {"user_id": user_id}}
    failures: list[str] = []

    try:
        set_chat_quota(ent_id, used=0, granted=2)
        assert fetch_used(user_id) == 0, "Reset failed: chatMessagesUsed != 0"

        result1 = credit_check_node({}, config)
        used_after_1 = fetch_used(user_id)
        print(f"Call 1: result={result1}  used_after={used_after_1}")
        if result1.get("credit_check_passed") is not True:
            failures.append(f"Call 1 should pass, got {result1}")
        if used_after_1 != 1:
            failures.append(f"After call 1, used should be 1, got {used_after_1}")

        result2 = credit_check_node({}, config)
        used_after_2 = fetch_used(user_id)
        print(f"Call 2: result={result2}  used_after={used_after_2}")
        if result2.get("credit_check_passed") is not True:
            failures.append(f"Call 2 should pass, got {result2}")
        if used_after_2 != 2:
            failures.append(f"After call 2, used should be 2, got {used_after_2}")

        result3 = credit_check_node({}, config)
        used_after_3 = fetch_used(user_id)
        print(f"Call 3: result_keys={list(result3.keys())}  used_after={used_after_3}")
        if result3.get("credit_check_passed") is not False:
            failures.append(f"Call 3 should fail-closed, got {result3}")
        msgs = result3.get("messages") or []
        if not msgs or not isinstance(msgs[0], AIMessage):
            failures.append(f"Call 3 should return one AIMessage, got {msgs!r}")
        else:
            content = msgs[0].content
            print(f"        gate-message: {content!r}")
            if "limit" not in content.lower():
                failures.append(
                    f"Call 3 message should mention 'limit', got {content!r}"
                )
        if used_after_3 != 2:
            failures.append(
                f"Gate-tripped call should NOT increment used; expected 2, got {used_after_3}"
            )

    finally:
        set_chat_quota(ent_id, used=original_used, granted=original_granted)
        restored = fetch_used(user_id)
        print()
        print(f"Restored: used={restored} granted={original_granted}")
        if restored != original_used:
            failures.append(
                f"Restore failed! Expected used={original_used}, got {restored}"
            )

    print()
    if failures:
        print("FAIL")
        for f in failures:
            print(f"  - {f}")
        return 1
    print("PASS — chat metering gate + deduction working end-to-end against Supabase.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
