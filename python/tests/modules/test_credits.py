"""
Tests for the credits module — operates on the Entitlement table per
docs/clat_workspace_architecture.md.
"""
import os
import sys
from unittest.mock import MagicMock

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

from credits import (  # noqa: E402
    Product,
    calculate_session_minutes,
    check_chat_messages,
    check_pages,
    check_pages_for_document,
    check_voice_minutes,
    check_voice_minutes_for_exam,
    deduct_chat_message,
    deduct_pages,
    deduct_voice_minutes,
    get_user_credits,
)


def _set_entitlement(mock_supabase, data):
    """Wire `supabase.table("Entitlement").select(...).eq(...).eq(...).maybe_single().execute()`."""
    chain = mock_supabase.table.return_value.select.return_value.eq.return_value.eq.return_value.maybe_single.return_value
    chain.execute.return_value = MagicMock(data=data)


def _entitlement(**overrides):
    base = {
        "id": "ent-1",
        "userId": "test-user-id",
        "product": "WORKSPACE",
        "voiceMinutesGranted": 60,
        "voiceMinutesUsed": 10,
        "chatMessagesGranted": 100,
        "chatMessagesUsed": 5,
        "pagesGranted": 50,
        "pagesUsed": 10,
        "validUntil": None,
    }
    base.update(overrides)
    return base


class TestGetUserCredits:
    def test_returns_voice_minutes_structure(self, mock_supabase, test_user_id):
        _set_entitlement(mock_supabase, _entitlement(voiceMinutesUsed=10, voiceMinutesGranted=60))
        result = get_user_credits(test_user_id)
        assert result["voiceMinutes"] == {"used": 10, "limit": 60, "remaining": 50}

    def test_returns_chat_messages_structure(self, mock_supabase, test_user_id):
        _set_entitlement(mock_supabase, _entitlement(chatMessagesUsed=25, chatMessagesGranted=100))
        result = get_user_credits(test_user_id)
        assert result["chatMessages"] == {"used": 25, "limit": 100, "remaining": 75}

    def test_unlimited_chat_returns_negative_one_remaining(self, mock_supabase, test_user_id):
        _set_entitlement(mock_supabase, _entitlement(chatMessagesUsed=42, chatMessagesGranted=-1))
        result = get_user_credits(test_user_id)
        assert result["chatMessages"]["remaining"] == -1

    def test_returns_pages_structure(self, mock_supabase, test_user_id):
        _set_entitlement(mock_supabase, _entitlement(pagesUsed=30, pagesGranted=50))
        result = get_user_credits(test_user_id)
        assert result["pages"] == {"used": 30, "limit": 50, "remaining": 20}

    def test_returns_none_when_entitlement_missing(self, mock_supabase, test_user_id):
        _set_entitlement(mock_supabase, None)
        assert get_user_credits(test_user_id) is None

    def test_defaults_to_workspace_product(self, mock_supabase, test_user_id):
        _set_entitlement(mock_supabase, _entitlement())
        get_user_credits(test_user_id)
        # second .eq() filters on product enum value
        eq_chain = mock_supabase.table.return_value.select.return_value.eq.return_value
        eq_chain.eq.assert_called_with("product", "WORKSPACE")

    def test_explicit_clat_product_is_forwarded(self, mock_supabase, test_user_id):
        _set_entitlement(mock_supabase, _entitlement(product="CLAT"))
        get_user_credits(test_user_id, Product.CLAT)
        eq_chain = mock_supabase.table.return_value.select.return_value.eq.return_value
        eq_chain.eq.assert_called_with("product", "CLAT")


class TestChecks:
    def test_voice_minutes_available(self, mock_supabase, test_user_id):
        _set_entitlement(mock_supabase, _entitlement(voiceMinutesUsed=10, voiceMinutesGranted=60))
        assert check_voice_minutes(test_user_id) == (True, 50)

    def test_voice_minutes_exhausted(self, mock_supabase, test_user_id):
        _set_entitlement(mock_supabase, _entitlement(voiceMinutesUsed=60, voiceMinutesGranted=60))
        assert check_voice_minutes(test_user_id) == (False, 0)

    def test_chat_messages_available(self, mock_supabase, test_user_id):
        _set_entitlement(mock_supabase, _entitlement(chatMessagesUsed=50, chatMessagesGranted=100))
        assert check_chat_messages(test_user_id) == (True, 50)

    def test_chat_messages_unlimited(self, mock_supabase, test_user_id):
        _set_entitlement(mock_supabase, _entitlement(chatMessagesUsed=999, chatMessagesGranted=-1))
        has, remaining = check_chat_messages(test_user_id)
        assert has is True
        assert remaining == -1

    def test_pages_available(self, mock_supabase, test_user_id):
        _set_entitlement(mock_supabase, _entitlement(pagesUsed=20, pagesGranted=50))
        assert check_pages(test_user_id) == (True, 30)

    def test_missing_entitlement_fails_closed_on_all_checks(self, mock_supabase, test_user_id):
        _set_entitlement(mock_supabase, None)
        assert check_voice_minutes(test_user_id) == (False, 0)
        assert check_chat_messages(test_user_id) == (False, 0)
        assert check_pages(test_user_id) == (False, 0)

    def test_expired_validUntil_fails_closed(self, mock_supabase, test_user_id):
        # validUntil in the past — CLAT term-pass already lapsed
        _set_entitlement(mock_supabase, _entitlement(
            voiceMinutesUsed=10,
            voiceMinutesGranted=300,
            validUntil="2020-01-01T00:00:00+00:00",
        ))
        assert check_voice_minutes(test_user_id) == (False, 0)


class TestValidationHelpers:
    def test_voice_minutes_for_exam_sufficient(self, mock_supabase, test_user_id):
        _set_entitlement(mock_supabase, _entitlement(voiceMinutesUsed=10, voiceMinutesGranted=60))
        has, remaining, err = check_voice_minutes_for_exam(test_user_id, 30)
        assert (has, remaining, err) == (True, 50, "")

    def test_voice_minutes_for_exam_insufficient(self, mock_supabase, test_user_id):
        _set_entitlement(mock_supabase, _entitlement(voiceMinutesUsed=50, voiceMinutesGranted=60))
        has, remaining, err = check_voice_minutes_for_exam(test_user_id, 30)
        assert has is False
        assert remaining == 10
        assert "30 minutes" in err and "10 minutes" in err

    def test_pages_for_document_sufficient(self, mock_supabase, test_user_id):
        _set_entitlement(mock_supabase, _entitlement(pagesUsed=10, pagesGranted=50))
        has, remaining, err = check_pages_for_document(test_user_id, 20)
        assert (has, remaining, err) == (True, 40, "")

    def test_pages_for_document_insufficient(self, mock_supabase, test_user_id):
        _set_entitlement(mock_supabase, _entitlement(pagesUsed=45, pagesGranted=50))
        has, remaining, err = check_pages_for_document(test_user_id, 20)
        assert has is False
        assert remaining == 5
        assert "20 pages" in err and "5 pages" in err


class TestDeductions:
    """Deductions are atomic Postgres RPC calls — we assert the rpc payload."""

    def test_deduct_voice_minutes_calls_rpc(self, mock_supabase, test_user_id):
        mock_supabase.rpc.return_value.execute.return_value = MagicMock()
        assert deduct_voice_minutes(test_user_id, 5) is True
        mock_supabase.rpc.assert_called_with(
            "increment_voice_minutes_used",
            {"p_user_id": test_user_id, "p_product": "WORKSPACE", "p_amount": 5},
        )

    def test_deduct_voice_minutes_with_clat_product(self, mock_supabase, test_user_id):
        mock_supabase.rpc.return_value.execute.return_value = MagicMock()
        deduct_voice_minutes(test_user_id, 5, Product.CLAT)
        mock_supabase.rpc.assert_called_with(
            "increment_voice_minutes_used",
            {"p_user_id": test_user_id, "p_product": "CLAT", "p_amount": 5},
        )

    def test_deduct_chat_message_defaults_to_one(self, mock_supabase, test_user_id):
        mock_supabase.rpc.return_value.execute.return_value = MagicMock()
        deduct_chat_message(test_user_id)
        mock_supabase.rpc.assert_called_with(
            "increment_chat_messages_used",
            {"p_user_id": test_user_id, "p_product": "WORKSPACE", "p_amount": 1},
        )

    def test_deduct_pages(self, mock_supabase, test_user_id):
        mock_supabase.rpc.return_value.execute.return_value = MagicMock()
        deduct_pages(test_user_id, 10)
        mock_supabase.rpc.assert_called_with(
            "increment_pages_used",
            {"p_user_id": test_user_id, "p_product": "WORKSPACE", "p_amount": 10},
        )

    def test_zero_or_negative_amounts_short_circuit(self, mock_supabase, test_user_id):
        assert deduct_voice_minutes(test_user_id, 0) is True
        assert deduct_voice_minutes(test_user_id, -5) is True
        assert deduct_chat_message(test_user_id, 0) is True
        assert deduct_pages(test_user_id, 0) is True
        mock_supabase.rpc.assert_not_called()


class TestSessionMinutes:
    def test_calculates_session_minutes_rounds_up(self):
        assert calculate_session_minutes(0) == 0
        assert calculate_session_minutes(59) == 1
        assert calculate_session_minutes(60) == 1
        assert calculate_session_minutes(61) == 2
        assert calculate_session_minutes(120) == 2

    def test_negative_session_minutes_clamps_to_zero(self):
        assert calculate_session_minutes(-10) == 0
