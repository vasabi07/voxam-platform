"""
Integration tests for credit / entitlement flow.

Reads and writes the real Supabase Entitlement table. Deduction tests restore
the original counter values via the Entitlement row's primary key.

Run with: pytest tests/integration/test_credits_flow.py -v
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent.parent))


def _fetch_entitlement(supabase_client, user_id, product):
    return (
        supabase_client.table("Entitlement")
        .select("*")
        .eq("userId", user_id)
        .eq("product", product)
        .maybe_single()
        .execute()
    ).data


def _restore_counter(supabase_client, entitlement_id, field, value):
    supabase_client.table("Entitlement").update({field: value}).eq("id", entitlement_id).execute()


class TestGetCredits:
    def test_returns_balance(self, test_user):
        from credits import get_user_credits

        credits = get_user_credits(test_user["id"], test_user["product"])
        assert credits is not None
        for cat in ("voiceMinutes", "chatMessages", "pages"):
            assert {"used", "limit", "remaining"} <= set(credits[cat])

    def test_returns_none_for_unknown_user(self):
        from credits import get_user_credits

        assert get_user_credits("nonexistent-user-12345", "WORKSPACE") is None


class TestCheckCredits:
    def test_check_voice_minutes(self, test_user):
        from credits import check_voice_minutes

        has, remaining = check_voice_minutes(test_user["id"], test_user["product"])
        assert isinstance(has, bool)
        assert isinstance(remaining, int)

    def test_check_chat_messages(self, test_user):
        from credits import check_chat_messages

        has, remaining = check_chat_messages(test_user["id"], test_user["product"])
        assert isinstance(has, bool)
        # remaining is -1 for unlimited (CLAT term-pass)
        assert isinstance(remaining, int)

    def test_check_pages(self, test_user):
        from credits import check_pages

        has, remaining = check_pages(test_user["id"], test_user["product"])
        assert isinstance(has, bool)
        assert remaining >= 0

    def test_check_pages_for_document(self, test_user):
        from credits import check_pages_for_document

        has, remaining, error = check_pages_for_document(test_user["id"], 10, test_user["product"])
        assert isinstance(has, bool)
        assert isinstance(error, str)


class TestDeductCredits:
    """Mutate then restore."""

    def test_deduct_voice_minutes_and_restore(self, supabase_client, test_user):
        from credits import deduct_voice_minutes

        ent_before = _fetch_entitlement(supabase_client, test_user["id"], test_user["product"])
        before = ent_before["voiceMinutesUsed"]

        deduct_voice_minutes(test_user["id"], 1, test_user["product"])
        ent_after = _fetch_entitlement(supabase_client, test_user["id"], test_user["product"])
        try:
            assert ent_after["voiceMinutesUsed"] == before + 1
        finally:
            _restore_counter(supabase_client, ent_before["id"], "voiceMinutesUsed", before)

    def test_deduct_chat_message_and_restore(self, supabase_client, test_user):
        from credits import deduct_chat_message

        ent_before = _fetch_entitlement(supabase_client, test_user["id"], test_user["product"])
        before = ent_before["chatMessagesUsed"]

        deduct_chat_message(test_user["id"], 1, test_user["product"])
        ent_after = _fetch_entitlement(supabase_client, test_user["id"], test_user["product"])
        try:
            assert ent_after["chatMessagesUsed"] == before + 1
        finally:
            _restore_counter(supabase_client, ent_before["id"], "chatMessagesUsed", before)

    def test_deduct_pages_and_restore(self, supabase_client, test_user):
        from credits import deduct_pages

        ent_before = _fetch_entitlement(supabase_client, test_user["id"], test_user["product"])
        before = ent_before["pagesUsed"]

        deduct_pages(test_user["id"], 1, test_user["product"])
        ent_after = _fetch_entitlement(supabase_client, test_user["id"], test_user["product"])
        try:
            assert ent_after["pagesUsed"] == before + 1
        finally:
            _restore_counter(supabase_client, ent_before["id"], "pagesUsed", before)

    def test_deduct_zero_is_noop(self, test_user):
        from credits import deduct_chat_message, deduct_pages, deduct_voice_minutes

        assert deduct_voice_minutes(test_user["id"], 0, test_user["product"]) is True
        assert deduct_chat_message(test_user["id"], 0, test_user["product"]) is True
        assert deduct_pages(test_user["id"], 0, test_user["product"]) is True

    def test_deduct_nonexistent_entitlement_is_noop(self):
        """RPC matches the WHERE clause; missing row → no rows updated, no error."""
        from credits import deduct_voice_minutes

        # Should not raise; the SQL function returns void regardless of match count.
        deduct_voice_minutes("nonexistent-user-12345", 1, "WORKSPACE")


class TestCalculateMinutes:
    def test_calculate_session_minutes(self):
        from credits import calculate_session_minutes

        assert calculate_session_minutes(0) == 0
        assert calculate_session_minutes(1) == 1
        assert calculate_session_minutes(59) == 1
        assert calculate_session_minutes(60) == 1
        assert calculate_session_minutes(61) == 2
        assert calculate_session_minutes(1800) == 30
        assert calculate_session_minutes(1801) == 31

    def test_negative_returns_zero(self):
        from credits import calculate_session_minutes

        assert calculate_session_minutes(-1) == 0


class TestEntitlementSchema:
    def test_entitlement_has_expected_fields(self, supabase_client, test_user):
        ent = _fetch_entitlement(supabase_client, test_user["id"], test_user["product"])
        required = {
            "id", "userId", "product",
            "voiceMinutesGranted", "voiceMinutesUsed",
            "pagesGranted", "pagesUsed",
            "chatMessagesGranted", "chatMessagesUsed",
            "validUntil",
        }
        assert required <= set(ent.keys())
