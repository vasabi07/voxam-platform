"""The parts of one chat turn around the graph run, shared by /chat/stream and the test harness
(chat_quality/conv_turn_v2.py), so the tests exercise the same rehydration and persistence code.

  before the graph:  make_user_message, build_input_state (rehydrate from Postgres on a Redis miss)
  after the graph:   finish_turn (persist the turn + memory, embed the two messages for recall,
                     first-turn title)
  after the reply:   after_reply runs the memory update, the credit deduction and finish_turn in
                     the background, so the stream closes as soon as the answer is out
"""

from __future__ import annotations

import asyncio
import json
import os
import time
import uuid
from typing import Optional

from langchain_core.messages import AIMessage, HumanMessage

from services import chat_thread_service as cts

QUOTE_MAX_CHARS = 1000

# The graph node whose model output is the student-facing answer; other nodes (memory, summary)
# also call models and must not leak tokens into the stream.
GENERATOR_NODES = {"agent"}


def sse(payload: dict) -> str:
    """One server-sent event frame: a `data:` line holding JSON, ended by a blank line."""
    return f"data: {json.dumps(payload)}\n\n"


def events_to_sse(event: dict, emitted_tool_calls: set) -> list[str]:
    """Turn one LangGraph `astream_events` (v2) event into zero or more SSE frames.

    token      a piece of the answer, from the agent node's model call
    tool_call  the model chose a tool (sent once per call id, as the tool starts running)
    status     a progress hint the graph itself announces: `search_documents` (the search that runs
               before the first model call), or `compose` (a tool finished, the answer is next)
    """
    kind = event.get("event")
    name = event.get("name", "")

    if kind == "on_chat_model_stream":
        if event.get("metadata", {}).get("langgraph_node", "") not in GENERATOR_NODES:
            return []
        chunk = event.get("data", {}).get("chunk")
        content = getattr(chunk, "content", None) if chunk else None
        return [sse({"type": "token", "content": content})] if content else []

    if kind == "on_custom_event" and name == "status":
        status = (event.get("data") or {}).get("name")
        return [sse({"type": "status", "name": status})] if status else []

    if kind == "on_chain_end":
        if name == "tools":
            return [sse({"type": "status", "name": "compose"})]
        if name not in GENERATOR_NODES:
            return []
        output = event.get("data", {}).get("output")
        frames = []
        if isinstance(output, dict):
            for msg in output.get("messages", []):
                for tc in getattr(msg, "tool_calls", []):
                    tc_id = tc.get("id", "")
                    if tc_id and tc_id not in emitted_tool_calls:
                        emitted_tool_calls.add(tc_id)
                        frames.append(sse({"type": "tool_call", "id": tc_id,
                                           "name": tc.get("name", ""), "args": tc.get("args", {})}))
        return frames

    return []


def clean_quote(raw) -> Optional[dict]:
    """Validate the highlight-and-ask payload from the client: {messageId, role, text}."""
    if not isinstance(raw, dict):
        return None
    text = " ".join(str(raw.get("text") or "").split())[:QUOTE_MAX_CHARS]
    if not text:
        return None
    role = raw.get("role") if raw.get("role") in ("user", "assistant") else "assistant"
    mid = raw.get("messageId")
    return {"messageId": str(mid)[:64] if mid else None, "role": role, "text": text}


def make_user_message(message: str, quote: Optional[dict] = None) -> HumanMessage:
    """The user's message with a stable id (persisted as ChatMessage.id)."""
    return HumanMessage(content=message, id=str(uuid.uuid4()),
                        additional_kwargs={"quote": quote} if quote else {})


async def build_input_state(graph_config: dict, thread: dict, user_msg: HumanMessage,
                            is_first_turn: bool) -> tuple[dict, int]:
    """Input for the graph. On a Redis miss the prior messages and the thread's memory are loaded
    from Postgres (the add_messages reducer dedupes by id, so this is idempotent).
    Returns (input_state, number_of_rehydrated_messages)."""
    from langgraph.checkpoint.redis.aio import AsyncRedisSaver
    redis_uri = os.getenv("REDIS_URI", "redis://localhost:6379")
    needs_hydration = False
    async with AsyncRedisSaver.from_conn_string(redis_uri) as probe:
        cached = await probe.aget_tuple(graph_config)
        if cached is None or not cached.checkpoint:
            if not is_first_turn or await cts.thread_has_messages(thread["id"]):
                needs_hydration = True
    if not needs_hydration:
        return {"messages": [user_msg]}, 0
    rows = await cts.list_messages(thread["id"])
    prior = [cts.row_to_base_message(r) for r in rows]
    return {
        "messages": prior + [user_msg],
        "conversation_summary": thread.get("summary") or "",
        "summary_message_index": thread.get("summaryMessageIndex") or 0,
        "working_context": thread.get("workingContext") or "",
        "thread_memory": thread.get("memory"),
        "summarized_through_id": thread.get("summarizedThroughId"),
    }, len(prior)


async def finish_turn(graph_config: dict, thread: dict, user_msg: HumanMessage, *,
                      is_first_turn: bool, user_text: str, wait_for_embedding: bool = False) -> Optional[AIMessage]:
    """Persist the turn and thread memory from the final checkpoint; embed for recall; title.
    Returns the persisted assistant message (None if the turn produced nothing)."""
    from langgraph.checkpoint.redis.aio import AsyncRedisSaver
    from agents.chat_agent import generate_thread_title
    from services.chat_recall import embed_messages

    redis_uri = os.getenv("REDIS_URI", "redis://localhost:6379")
    async with AsyncRedisSaver.from_conn_string(redis_uri) as cp:
        final = await cp.aget_tuple(graph_config)
    if not final or not final.checkpoint:
        return None
    cv = final.checkpoint.get("channel_values", {})
    all_msgs = cv.get("messages", [])

    # The last AIMessage with text OR tool_calls. Form-only turns (request_*_form) have content=""
    # but must still be saved, otherwise the user message and the form chip vanish on reload.
    assistant_msg = None
    for m in reversed(all_msgs):
        if isinstance(m, AIMessage) and (m.content or getattr(m, "tool_calls", None)):
            assistant_msg = m
            break
    if assistant_msg is None:
        return None

    rows = await cts.persist_turn(
        thread_id=thread["id"],
        user_message=user_msg,
        assistant_message=assistant_msg,
        new_summary=cv.get("conversation_summary"),
        new_working_context=cv.get("working_context"),
        new_summary_message_index=cv.get("summary_message_index"),
        prev_summary=thread.get("summary"),
        prev_working_context=thread.get("workingContext"),
        prev_summary_message_index=thread.get("summaryMessageIndex"),
        new_memory=cv.get("thread_memory"),
        prev_memory=thread.get("memory"),
        new_summarized_through_id=cv.get("summarized_through_id"),
        prev_summarized_through_id=thread.get("summarizedThroughId"),
    )

    embed = embed_messages(rows)
    if wait_for_embedding:
        await embed
    else:
        asyncio.create_task(embed)

    # The chat's summary changed, so its embedding (what recall uses to pick chats) is out of date.
    new_memory = cv.get("thread_memory")
    if new_memory and new_memory != thread.get("memory"):
        from services.chat_recall import embed_thread
        thread_embed = embed_thread({"id": thread["id"], "title": thread.get("title"), "memory": new_memory,
                                     "summary": cv.get("conversation_summary") or thread.get("summary")})
        if wait_for_embedding:
            await thread_embed
        else:
            asyncio.create_task(thread_embed)

    if is_first_turn and assistant_msg.content:
        async def _title_task():
            try:
                title = await generate_thread_title(user_text, assistant_msg.content)
                await cts.update_thread_title(thread["id"], title)
                print(f"   ✎ thread {thread['id']} titled: {title!r}")
            except Exception as e:
                print(f"[title-gen task] {e}")
        if wait_for_embedding:
            await _title_task()
        else:
            asyncio.create_task(_title_task())
    return assistant_msg


# One lock per chat thread, held by the background work after a reply. A new message on the same
# thread waits for it before reading the checkpoint, so the memory update and persistence never
# race the next turn. In-process only: fine for one API process; several workers would need a
# shared (Redis) lock.
_THREAD_LOCKS: dict[str, asyncio.Lock] = {}
_BACKGROUND: set[asyncio.Task] = set()


def thread_lock(thread_id: str) -> asyncio.Lock:
    return _THREAD_LOCKS.setdefault(thread_id, asyncio.Lock())


async def wait_for_previous_turn(thread_id: str) -> float:
    """Wait for this thread's after-reply work, if any. Returns seconds waited."""
    t = time.time()
    async with thread_lock(thread_id):
        pass
    return time.time() - t


async def after_reply(graph, graph_config: dict, thread: dict, user_msg: HumanMessage, *,
                      is_first_turn: bool, user_text: str, user_id: Optional[str],
                      wait_for_embedding: bool = False) -> Optional[AIMessage]:
    """Everything that used to hold the stream open after the answer: memory update, credit
    deduction, persistence (+ embedding, title). Run as a background task by /chat/stream."""
    from agents.chat_agent import update_memory_after_reply
    async with thread_lock(thread["id"]):
        t0 = time.time()
        snap = await graph.aget_state(graph_config)
        passed = bool(snap and snap.values and snap.values.get("credit_check_passed", True))
        if user_id and passed:
            try:
                from credits import deduct_chat_message
                await asyncio.to_thread(deduct_chat_message, user_id, 1)
            except Exception as e:
                print(f"⚠️ chat credit deduction failed: {e}")
        t1 = time.time()
        try:
            await update_memory_after_reply(graph, graph_config)
        except Exception as e:
            print(f"⚠️ thread memory update after reply failed: {e}")
        t2 = time.time()
        msg = await finish_turn(graph_config, thread, user_msg, is_first_turn=is_first_turn,
                                user_text=user_text, wait_for_embedding=wait_for_embedding)
        print(f"   ⏱ after reply: credits {t1 - t0:.2f}s, memory {t2 - t1:.2f}s, persist {time.time() - t2:.2f}s")
        return msg


def spawn_after_reply(*args, **kwargs) -> asyncio.Task:
    task = asyncio.create_task(after_reply(*args, **kwargs))
    _BACKGROUND.add(task)
    task.add_done_callback(_BACKGROUND.discard)
    return task
