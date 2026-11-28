"""Chat: the thread-memory update and the credit deduction run after the reply
(chat_agent.MEMORY_AFTER_REPLY, chat_turn.after_reply), not inside the streamed turn.
Real graph wiring and an in-memory checkpointer; LLM and Supabase are stubbed."""

import asyncio

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.memory import MemorySaver

import agents.chat_agent as ca
from services import chat_turn


def _msgs(n_turns: int) -> list:
    out = []
    for i in range(n_turns):
        out += [HumanMessage(content=f"q{i}", id=f"h{i}"), AIMessage(content=f"a{i}", id=f"a{i}")]
    return out


def test_turn_ends_at_the_answer(monkeypatch):
    monkeypatch.setattr(ca, "MEMORY_AFTER_REPLY", True)
    state = {"messages": _msgs(4)}
    assert ca.should_update_summary(state)  # memory is due...
    assert ca.should_continue(state) == "end"  # ...but the turn does not wait for it
    monkeypatch.setattr(ca, "MEMORY_AFTER_REPLY", False)
    assert ca.should_continue(state) == "memory"  # old in-turn path still available


@pytest.mark.asyncio
async def test_update_memory_after_reply(monkeypatch):
    async def fake_node(state, config=None):
        return {"thread_memory": {"narrative": "n", "checks": [], "student_facts": [], "key_points": []},
                "summarized_through_id": "h3", "memory_error": None}
    monkeypatch.setattr(ca, "memory_update_node", fake_node)
    graph = ca.create_chat_workflow().compile(checkpointer=MemorySaver()) if hasattr(ca, "create_chat_workflow") \
        else ca.build_chat_graph(MemorySaver())
    cfg = {"configurable": {"thread_id": "chat-after-1"}}
    await graph.aupdate_state(cfg, {"messages": _msgs(4)}, as_node="memory")
    assert await ca.update_memory_after_reply(graph, cfg) is True
    snap = await graph.aget_state(cfg)
    assert snap.values["summarized_through_id"] == "h3"
    assert snap.next == ()


@pytest.mark.asyncio
async def test_new_message_waits_for_after_reply_work():
    lock = chat_turn.thread_lock("t-wait")
    async def background():
        async with lock:
            await asyncio.sleep(0.2)
    task = asyncio.create_task(background())
    await asyncio.sleep(0.01)
    waited = await chat_turn.wait_for_previous_turn("t-wait")
    await task
    assert waited >= 0.15


@pytest.mark.asyncio
async def test_after_reply_deducts_once_and_skips_when_credits_failed(monkeypatch):
    deducted = []
    import credits
    monkeypatch.setattr(credits, "deduct_chat_message", lambda uid, n=1, product=None: deducted.append((uid, n)))

    async def no_memory(graph, cfg):
        return False

    async def fake_finish(cfg, thread, user_msg, **kw):
        return None
    monkeypatch.setattr(ca, "update_memory_after_reply", no_memory)
    monkeypatch.setattr(chat_turn, "finish_turn", fake_finish)

    class G:
        def __init__(self, passed): self.passed = passed
        async def aget_state(self, cfg):
            return type("S", (), {"values": {"credit_check_passed": self.passed}})()

    msg = HumanMessage(content="hi", id="h0")
    await chat_turn.after_reply(G(True), {}, {"id": "t1"}, msg, is_first_turn=False, user_text="hi", user_id="u1")
    await chat_turn.after_reply(G(False), {}, {"id": "t1"}, msg, is_first_turn=False, user_text="hi", user_id="u1")
    assert deducted == [("u1", 1)]
