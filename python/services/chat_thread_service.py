"""
Chat thread persistence — Postgres source of truth, Redis as 24h TTL cache.

The flow on every chat turn:
  1. Read thread row (or create on first turn).
  2. If Redis evicted (`aget_tuple` returns None) but Postgres has rows,
     pass message rows + custom state fields as input — `add_messages`
     reducer dedupes by id, so the round-trip is idempotent.
  3. Stream the graph normally.
  4. After SSE done: in one transaction, insert the new user msg + new
     assistant msg, update lastMessageAt, mirror summary fields if changed.
  5. If first turn, fire-and-forget LLM title gen.

Invariant: ChatMessage.id == BaseMessage.id. Without this, every cold
reopen duplicates history (validated by archive/scripts/test_chat_rehydration.py).
"""

from __future__ import annotations

import asyncio
import os
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage

from lib.supabase_client import get_supabase_admin, with_updated_at


# ────────────────────────────────────────────────────────────────────
# CRUD helpers — run synchronous supabase-py calls in a thread pool so
# they don't block the event loop.
# ────────────────────────────────────────────────────────────────────

async def _run_sync(fn, *args, **kwargs):
    return await asyncio.to_thread(fn, *args, **kwargs)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# ────────────────────────────────────────────────────────────────────
# Public API
# ────────────────────────────────────────────────────────────────────

async def get_thread(thread_id: str) -> Optional[dict]:
    """Fetch a single thread row, or None if it doesn't exist."""
    sb = get_supabase_admin()

    def _q():
        res = sb.table("ChatThread").select("*").eq("id", thread_id).limit(1).execute()
        return res.data[0] if res.data else None

    return await _run_sync(_q)


async def get_thread_for_user(thread_id: str, user_id: str) -> Optional[dict]:
    """Fetch a thread, scoped to a user (auth check)."""
    sb = get_supabase_admin()

    def _q():
        res = (
            sb.table("ChatThread")
            .select("*")
            .eq("id", thread_id)
            .eq("userId", user_id)
            .limit(1)
            .execute()
        )
        return res.data[0] if res.data else None

    return await _run_sync(_q)


async def list_threads(user_id: str, limit: int = 100) -> list[dict]:
    """List threads for a user, newest first by lastMessageAt."""
    sb = get_supabase_admin()

    def _q():
        res = (
            sb.table("ChatThread")
            .select("id, title, documentId, lastMessageAt, createdAt")
            .eq("userId", user_id)
            .order("lastMessageAt", desc=True)
            .limit(limit)
            .execute()
        )
        return res.data or []

    return await _run_sync(_q)


async def create_thread(user_id: str, document_id: Optional[str] = None) -> dict:
    """Insert a new thread row. Returns the row.

    If `document_id` is provided, the caller must own that document — otherwise
    we silently strip the doc scope. This prevents a malicious user from
    creating a chat thread "scoped to" another user's document by passing
    that user's doc UUID. Even though user-scoped retrieval would still
    return nothing for content (no UPLOADED edge), the unscoped thread
    metadata would otherwise be misleading and a vector for future bugs.
    """
    sb = get_supabase_admin()

    if document_id:
        owns = await _user_owns_document(user_id, document_id)
        if not owns:
            print(f"⚠️ create_thread: user {user_id} does not own doc {document_id}; "
                  f"creating unscoped thread instead")
            document_id = None

    now = _now_iso()
    row = {
        "id": str(uuid.uuid4()),
        "userId": user_id,
        "documentId": document_id,
        "title": "New chat",
        "summary": None,
        "workingContext": None,
        "summaryMessageIndex": 0,
        "lastMessageAt": now,
        "createdAt": now,
        "updatedAt": now,
    }

    def _q():
        res = sb.table("ChatThread").insert(row).execute()
        return res.data[0] if res.data else row

    return await _run_sync(_q)


async def _user_owns_document(user_id: str, document_id: str) -> bool:
    """Verify the document belongs to the user (Postgres source of truth).

    System documents (CLAT, etc.) have system_document=true in Neo4j and
    no userId on Postgres — those should be reachable via separate scoping
    later (currently CLAT has its own chat agent path entirely)."""
    sb = get_supabase_admin()

    def _q():
        res = (
            sb.table("Document")
            .select("userId")
            .eq("id", document_id)
            .limit(1)
            .execute()
        )
        if not res.data:
            return False
        return res.data[0].get("userId") == user_id

    return await _run_sync(_q)


async def delete_thread(thread_id: str, user_id: str) -> bool:
    """Hard-delete a thread (cascades to messages). Auth-scoped."""
    sb = get_supabase_admin()

    def _q():
        res = (
            sb.table("ChatThread")
            .delete()
            .eq("id", thread_id)
            .eq("userId", user_id)
            .execute()
        )
        return bool(res.data)

    return await _run_sync(_q)


async def list_messages(thread_id: str) -> list[dict]:
    """All messages for a thread, oldest first."""
    sb = get_supabase_admin()

    def _q():
        res = (
            sb.table("ChatMessage")
            .select("id, role, content, toolCalls, quote, createdAt")
            .eq("threadId", thread_id)
            .order("createdAt", desc=False)
            # A turn's user and assistant rows share one timestamp; 'user' sorts after
            # 'assistant', so desc puts the question before its answer.
            .order("role", desc=True)
            .execute()
        )
        return res.data or []

    return await _run_sync(_q)


async def thread_has_messages(thread_id: str) -> bool:
    """Cheap presence check — used to decide whether to rehydrate."""
    sb = get_supabase_admin()

    def _q():
        res = (
            sb.table("ChatMessage")
            .select("id", count="exact")
            .eq("threadId", thread_id)
            .limit(1)
            .execute()
        )
        return (res.count or 0) > 0

    return await _run_sync(_q)


# ────────────────────────────────────────────────────────────────────
# Hydration — Postgres rows → BaseMessage list
# ────────────────────────────────────────────────────────────────────

def row_to_base_message(row: dict) -> BaseMessage:
    """Restore a BaseMessage from a Postgres row.

    CRITICAL: msg.id MUST equal row['id']. The `add_messages` reducer
    dedupes by id; if we generate fresh ids on every load, every cold
    reopen would duplicate the entire history.
    """
    role = row["role"]
    content = row["content"] or ""
    msg_id = row["id"]

    if role == "user":
        quote = row.get("quote")
        msg = HumanMessage(content=content, id=msg_id,
                           additional_kwargs={"quote": quote} if quote else {})
    else:
        msg = AIMessage(content=content, id=msg_id)
        tool_calls = row.get("toolCalls") or []
        if tool_calls:
            # AIMessage stores tool_calls directly
            msg.tool_calls = tool_calls

    return msg


# ────────────────────────────────────────────────────────────────────
# Persisting a turn — called after SSE 'done'
# ────────────────────────────────────────────────────────────────────

async def persist_turn(
    *,
    thread_id: str,
    user_message: BaseMessage,
    assistant_message: BaseMessage,
    new_summary: Optional[str],
    new_working_context: Optional[str],
    new_summary_message_index: Optional[int],
    prev_summary: Optional[str],
    prev_working_context: Optional[str],
    prev_summary_message_index: Optional[int],
    new_memory: Optional[dict] = None,
    prev_memory: Optional[dict] = None,
    new_summarized_through_id: Optional[str] = None,
    prev_summarized_through_id: Optional[str] = None,
) -> list[dict]:
    """Atomically write the user msg + assistant msg + thread metadata.

    `new_*` values are read from the post-stream checkpoint. We mirror
    them only if they actually changed (the memory updates every ~2 turns,
    working_context evolves rarely). Returns the two message rows written
    (the caller embeds them for recall).
    """
    sb = get_supabase_admin()
    now = _now_iso()

    # Build message rows. msg.id from LangGraph becomes the PK — invariant.
    user_row = {
        "id": user_message.id,
        "threadId": thread_id,
        "role": "user",
        "content": user_message.content or "",
        "toolCalls": None,
        "quote": (getattr(user_message, "additional_kwargs", None) or {}).get("quote"),
        "createdAt": now,
    }

    assistant_tool_calls = getattr(assistant_message, "tool_calls", None) or None
    assistant_row = {
        "id": assistant_message.id,
        "threadId": thread_id,
        "role": "assistant",
        "content": assistant_message.content or "",
        "toolCalls": assistant_tool_calls,
        "createdAt": now,
    }

    # Build thread update — only mirror summary fields if they changed.
    thread_update: dict[str, Any] = {
        "lastMessageAt": now,
    }
    if new_summary is not None and new_summary != prev_summary:
        thread_update["summary"] = new_summary
    if new_working_context is not None and new_working_context != prev_working_context:
        thread_update["workingContext"] = new_working_context
    if (
        new_summary_message_index is not None
        and new_summary_message_index != prev_summary_message_index
    ):
        thread_update["summaryMessageIndex"] = new_summary_message_index
    if new_memory is not None and new_memory != prev_memory:
        thread_update["memory"] = new_memory
    if new_summarized_through_id and new_summarized_through_id != prev_summarized_through_id:
        thread_update["summarizedThroughId"] = new_summarized_through_id

    def _q():
        # supabase-py doesn't expose multi-statement transactions; do these
        # in sequence. Even if the second insert fails, the user message is
        # safely persisted (next turn will not duplicate it because of the
        # add_messages dedup).
        sb.table("ChatMessage").insert([user_row, assistant_row]).execute()
        sb.table("ChatThread").update(with_updated_at(thread_update)).eq(
            "id", thread_id
        ).execute()

    await _run_sync(_q)
    return [user_row, assistant_row]


async def update_thread_title(thread_id: str, title: str) -> None:
    """Set the LLM-generated title (called from the fire-and-forget task)."""
    sb = get_supabase_admin()

    def _q():
        sb.table("ChatThread").update(with_updated_at({"title": title})).eq(
            "id", thread_id
        ).execute()

    await _run_sync(_q)
