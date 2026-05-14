"""
Credit / entitlement management for VOXAM.

Per-product entitlements live in the `Entitlement` table:
    (userId, product) → granted + used counters + validUntil

CLAT is a term-pass (one paid SKU + trial). Workspace is stacking credit packs.
Both are checked with the same helper; product is an explicit argument.

Schema: nextjs/prisma/schema.prisma `model Entitlement`
Plan:   docs/clat_workspace_architecture.md
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from enum import Enum
from typing import Optional, Tuple

from dotenv import load_dotenv
from supabase import create_client

load_dotenv()


class Product(str, Enum):
    CLAT = "CLAT"
    WORKSPACE = "WORKSPACE"


# Most callers in the Workspace path don't pass a product explicitly. Default
# to WORKSPACE so chat / pages / doc-based flows keep working. Voice exam call
# sites should always pass the product from `ExamSession.product`.
DEFAULT_PRODUCT = Product.WORKSPACE


_supabase_client = None

def get_supabase_client():
    global _supabase_client
    if _supabase_client is None:
        _supabase_client = create_client(
            os.getenv("NEXT_PUBLIC_SUPABASE_URL"),
            os.getenv("SUPABASE_SERVICE_ROLE_KEY"),
        )
    return _supabase_client


def _coerce_product(product: Product | str | None) -> Product:
    if product is None:
        return DEFAULT_PRODUCT
    if isinstance(product, Product):
        return product
    return Product(product)


def get_entitlement(user_id: str, product: Product | str | None = None) -> Optional[dict]:
    """Fetch the user's Entitlement row for a product. Returns dict or None."""
    p = _coerce_product(product)
    supabase = get_supabase_client()
    result = (
        supabase.table("Entitlement")
        .select(
            "id, product, "
            "voiceMinutesGranted, voiceMinutesUsed, "
            "pagesGranted, pagesUsed, "
            "chatMessagesGranted, chatMessagesUsed, "
            "validUntil"
        )
        .eq("userId", user_id)
        .eq("product", p.value)
        .maybe_single()
        .execute()
    )
    if result is None or not result.data:
        return None
    return result.data


def get_user_credits(user_id: str, product: Product | str | None = None) -> Optional[dict]:
    """
    Backwards-compatible shape for callers that expected the old
    ``get_user_credits`` return value. Now reads from Entitlement.

    Returns the same {voiceMinutes, chatMessages, pages} dict.
    Returns None if no Entitlement exists for (user, product).
    """
    ent = get_entitlement(user_id, product)
    if not ent:
        return None

    chat_granted = ent["chatMessagesGranted"]
    chat_used = ent["chatMessagesUsed"]
    chat_remaining = -1 if chat_granted == -1 else chat_granted - chat_used

    return {
        "voiceMinutes": {
            "used": ent["voiceMinutesUsed"],
            "limit": ent["voiceMinutesGranted"],
            "remaining": ent["voiceMinutesGranted"] - ent["voiceMinutesUsed"],
        },
        "chatMessages": {
            "used": chat_used,
            "limit": chat_granted,
            "remaining": chat_remaining,  # -1 means unlimited
        },
        "pages": {
            "used": ent["pagesUsed"],
            "limit": ent["pagesGranted"],
            "remaining": ent["pagesGranted"] - ent["pagesUsed"],
        },
        "validUntil": ent.get("validUntil"),
    }


def _is_expired(valid_until: Optional[str]) -> bool:
    if not valid_until:
        return False
    try:
        # Supabase returns ISO timestamps; handle "Z" suffix
        ts = valid_until.replace("Z", "+00:00") if isinstance(valid_until, str) else valid_until
        dt = datetime.fromisoformat(ts) if isinstance(ts, str) else ts
        return dt < datetime.now(timezone.utc)
    except (ValueError, TypeError):
        return False


# ============================================================================
# Deductions — atomic Postgres RPCs against the Entitlement row.
# ============================================================================

def deduct_voice_minutes(user_id: str, minutes: int, product: Product | str | None = None) -> bool:
    if minutes <= 0:
        return True
    p = _coerce_product(product)
    supabase = get_supabase_client()
    supabase.rpc(
        "increment_voice_minutes_used",
        {"p_user_id": user_id, "p_product": p.value, "p_amount": minutes},
    ).execute()
    print(f"[Credits] Deducted {minutes} voice min from user {user_id} ({p.value})")
    return True


def deduct_chat_message(user_id: str, count: int = 1, product: Product | str | None = None) -> bool:
    if count <= 0:
        return True
    p = _coerce_product(product)
    supabase = get_supabase_client()
    supabase.rpc(
        "increment_chat_messages_used",
        {"p_user_id": user_id, "p_product": p.value, "p_amount": count},
    ).execute()
    print(f"[Credits] Deducted {count} chat msg from user {user_id} ({p.value})")
    return True


def deduct_pages(user_id: str, page_count: int, product: Product | str | None = None) -> bool:
    if page_count <= 0:
        return True
    p = _coerce_product(product)
    supabase = get_supabase_client()
    supabase.rpc(
        "increment_pages_used",
        {"p_user_id": user_id, "p_product": p.value, "p_amount": page_count},
    ).execute()
    print(f"[Credits] Deducted {page_count} pages from user {user_id} ({p.value})")
    return True


# ============================================================================
# Checks
# ============================================================================

def check_voice_minutes(user_id: str, product: Product | str | None = None) -> Tuple[bool, int]:
    credits = get_user_credits(user_id, product)
    if not credits:
        return False, 0
    if _is_expired(credits.get("validUntil")):
        return False, 0
    remaining = credits["voiceMinutes"]["remaining"]
    return remaining > 0, remaining


def check_chat_messages(user_id: str, product: Product | str | None = None) -> Tuple[bool, int]:
    credits = get_user_credits(user_id, product)
    if not credits:
        return False, 0
    if _is_expired(credits.get("validUntil")):
        return False, 0
    remaining = credits["chatMessages"]["remaining"]
    if remaining == -1:  # unlimited
        return True, -1
    return remaining > 0, remaining


def check_pages(user_id: str, product: Product | str | None = None) -> Tuple[bool, int]:
    credits = get_user_credits(user_id, product)
    if not credits:
        return False, 0
    if _is_expired(credits.get("validUntil")):
        return False, 0
    remaining = credits["pages"]["remaining"]
    return remaining > 0, remaining


def check_voice_minutes_for_exam(
    user_id: str,
    required_minutes: int,
    product: Product | str | None = None,
) -> Tuple[bool, int, str]:
    has_credits, remaining = check_voice_minutes(user_id, product)
    if not has_credits:
        return False, 0, "You have no voice minutes remaining. Please purchase more credits."
    if remaining < required_minutes:
        return False, remaining, (
            f"This exam requires {required_minutes} minutes but you only have "
            f"{remaining} minutes remaining."
        )
    return True, remaining, ""


def check_pages_for_document(
    user_id: str,
    page_count: int,
    product: Product | str | None = None,
) -> Tuple[bool, int, str]:
    has_credits, remaining = check_pages(user_id, product)
    if not has_credits:
        return False, 0, "You have no pages remaining. Please purchase more credits."
    if remaining < page_count:
        return False, remaining, (
            f"This document has {page_count} pages but you only have "
            f"{remaining} pages remaining."
        )
    return True, remaining, ""


def calculate_session_minutes(total_connected_seconds: int) -> int:
    if total_connected_seconds <= 0:
        return 0
    return (total_connected_seconds + 59) // 60
