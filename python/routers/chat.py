"""Study chat: SSE streaming and thread management."""
import asyncio
import os
from typing import Optional

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel

from agents.chat_agent import get_chat_graph

router = APIRouter(tags=["chat"])


# ============================================================
# CHAT STREAMING ENDPOINT (SSE)
# ============================================================

class ChatStreamRequest(BaseModel):
    message: str
    thread_id: Optional[str] = None  # Resume an existing thread
    doc_id: Optional[str] = None     # Used only when creating a new thread
    quote: Optional[dict] = None     # Highlight-and-ask: {messageId, role, text}


@router.post("/chat/stream")
async def chat_stream(request: Request):
    """Stream chat via SSE. Multi-thread: thread_id selects the conversation;
    if absent, a new ChatThread row is created. Postgres is source of truth;
    Redis (LangGraph checkpointer) is a 24h TTL cache rehydrated on miss."""
    from services import chat_thread_service as cts
    from services import chat_turn

    user = getattr(request.state, "user", None)
    if not user:
        return JSONResponse(status_code=401, content={"error": "Unauthorized"})

    body = await request.json()
    message = body.get("message", "")
    requested_thread_id = body.get("thread_id")
    doc_id = body.get("doc_id")
    quote = chat_turn.clean_quote(body.get("quote"))

    if not message:
        return JSONResponse(status_code=400, content={"error": "message is required"})

    user_id = user.get("sub")

    # The credit check (a Supabase read) runs while the thread is looked up, not after it.
    from credits import check_chat_messages
    credits_task = asyncio.create_task(asyncio.to_thread(check_chat_messages, user_id))

    # Resolve thread row — create one on the fly if missing.
    if requested_thread_id:
        thread = await cts.get_thread_for_user(requested_thread_id, user_id)
        if not thread:
            return JSONResponse(status_code=404, content={"error": "thread not found"})
    else:
        thread = await cts.create_thread(user_id, document_id=doc_id)

    thread_pk = thread["id"]
    thread_doc_id = thread.get("documentId")
    is_first_turn = (thread.get("title") in (None, "New chat")) and not (thread.get("summary") or thread.get("workingContext"))

    lg_thread_id = f"chat-{thread_pk}"
    config = {
        "configurable": {
            "thread_id": lg_thread_id,
            "chat_thread_id": thread_pk,  # recall_history scopes "this_chat" by it
            "user_id": user_id,
            "doc_id": thread_doc_id,
        }
    }
    try:
        config["configurable"]["credits_precheck"] = await credits_task
    except Exception as e:
        print(f"⚠️ credit pre-check failed, the graph will check again: {e}")

    print(f"\n{'='*60}")
    print(f"💬 Chat stream — thread={thread_pk} doc={thread_doc_id or 'none'} user={user_id}")
    print(f"   first_turn={is_first_turn} message={message[:50]!r}")
    print(f"{'='*60}\n")

    # The user's message with a stable id (persisted later) and the optional highlighted quote.
    user_msg = chat_turn.make_user_message(message, quote)

    # If the previous reply's background work (memory, persistence) is still running on this
    # thread, wait for it so this turn reads the finished checkpoint. Normally it is long done.
    waited = await chat_turn.wait_for_previous_turn(thread_pk)
    if waited > 0.05:
        print(f"   ⏳ waited {waited:.2f}s for the previous turn's after-reply work")

    # Cold rehydrate from Postgres if Redis evicted the checkpoint, else just the new message.
    chat_graph = get_chat_graph()
    input_state, n_prior = await chat_turn.build_input_state(config, thread, user_msg, is_first_turn)
    if n_prior:
        print(f"   ↺ rehydrated {n_prior} prior messages from Postgres")

    async def event_generator():
        emitted_tool_calls = set()
        # Send thread_id back to the client so the frontend can update its URL
        # for newly-created threads.
        yield chat_turn.sse({"type": "thread", "id": thread_pk})

        try:
            async for event in chat_graph.astream_events(
                input_state, config=config, version="v2"
            ):
                for frame in chat_turn.events_to_sse(event, emitted_tool_calls):
                    yield frame

            yield chat_turn.sse({"type": "done"})

            # Credit deduction, thread-memory update, persistence (+ embedding, first-turn title)
            # run in the background, so the stream closes now and the student can type again.
            chat_turn.spawn_after_reply(chat_graph, config, thread, user_msg, is_first_turn=is_first_turn,
                                        user_text=message, user_id=user_id)

            print(f"✅ Chat stream completed: thread={thread_pk}")

        except Exception as e:
            print(f"❌ Chat stream error: {e}")
            import traceback
            traceback.print_exc()
            yield chat_turn.sse({"type": "error", "message": str(e)})

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# ============================================================
# CHAT THREAD ENDPOINTS (multi-thread, Postgres-backed)
# ============================================================

@router.get("/chat/threads")
async def list_chat_threads(request: Request):
    """List the current user's chat threads, newest first by lastMessageAt."""
    from services import chat_thread_service as cts

    user = getattr(request.state, "user", None)
    if not user:
        return JSONResponse(status_code=401, content={"error": "Unauthorized"})

    user_id = user.get("sub")
    threads = await cts.list_threads(user_id, limit=100)
    return {"threads": threads}


@router.post("/chat/threads")
async def create_chat_thread(request: Request):
    """Create a new chat thread. Optional doc_id scopes it to a document."""
    from services import chat_thread_service as cts

    user = getattr(request.state, "user", None)
    if not user:
        return JSONResponse(status_code=401, content={"error": "Unauthorized"})

    user_id = user.get("sub")
    body = {}
    try:
        body = await request.json()
    except Exception:
        pass
    doc_id = body.get("doc_id") if isinstance(body, dict) else None

    thread = await cts.create_thread(user_id, document_id=doc_id)
    return {"thread": thread}


@router.delete("/chat/threads/{thread_id}")
async def delete_chat_thread(thread_id: str, request: Request):
    """Hard-delete a chat thread (cascades to messages). Auth-scoped to owner.
    Also clears the matching Redis checkpoint so the cache doesn't serve stale state."""
    from services import chat_thread_service as cts

    user = getattr(request.state, "user", None)
    if not user:
        return JSONResponse(status_code=401, content={"error": "Unauthorized"})

    user_id = user.get("sub")
    deleted = await cts.delete_thread(thread_id, user_id)
    if not deleted:
        return JSONResponse(status_code=404, content={"error": "thread not found"})

    # Best-effort Redis cleanup (TTL would also handle it within 24h).
    try:
        import redis.asyncio as aioredis
        REDIS_URI = os.getenv("REDIS_URI", "redis://localhost:6379")
        client = aioredis.from_url(REDIS_URI)
        keys = []
        async for key in client.scan_iter(match=f"*chat-{thread_id}*"):
            keys.append(key)
        if keys:
            await client.delete(*keys)
        await client.aclose()
    except Exception as e:
        print(f"⚠️ Redis cleanup for deleted thread failed: {e}")

    return {"status": "deleted", "thread_id": thread_id}


@router.get("/chat/threads/{thread_id}/messages")
async def list_chat_thread_messages(thread_id: str, request: Request):
    """Read messages for a thread from Postgres (the source of truth)."""
    from services import chat_thread_service as cts

    user = getattr(request.state, "user", None)
    if not user:
        return JSONResponse(status_code=401, content={"error": "Unauthorized"})

    user_id = user.get("sub")
    thread = await cts.get_thread_for_user(thread_id, user_id)
    if not thread:
        return JSONResponse(status_code=404, content={"error": "thread not found"})

    rows = await cts.list_messages(thread_id)
    # Shape matches what useChatStream expects: {id, role, content, toolCalls?}
    messages = [
        {
            "id": r["id"],
            "role": r["role"],
            "content": r["content"],
            **({"toolCalls": r["toolCalls"]} if r.get("toolCalls") else {}),
            **({"quote": r["quote"]} if r.get("quote") else {}),
        }
        for r in rows
    ]
    return {"thread": thread, "messages": messages}
