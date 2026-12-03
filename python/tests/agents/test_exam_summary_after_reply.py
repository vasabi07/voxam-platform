"""The exam running summary runs after the reply (exam_agent.SUMMARY_AFTER_REPLY), not inside the
student's turn. Real compiled graph and checkpointer, summary LLM stubbed (no API calls)."""

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.memory import MemorySaver

import agents.exam_agent as ea


@pytest.fixture(autouse=True)
def _summary_on(monkeypatch):
    # The running summary is off by default (ADR 0034); these tests cover it when it is switched on.
    monkeypatch.setattr(ea, "SUMMARY_ENABLED", True)


def test_summary_off_never_runs_in_the_turn(monkeypatch):
    monkeypatch.setattr(ea, "SUMMARY_ENABLED", False)
    monkeypatch.setattr(ea, "SUMMARY_AFTER_REPLY", False)
    assert ea.route_summarization(_state(10)) == "agent"


def _state(n_pairs: int) -> dict:
    msgs = []
    for i in range(n_pairs):
        msgs += [HumanMessage(content=f"answer {i}", id=f"h{i}"), AIMessage(content=f"follow-up {i}", id=f"a{i}")]
    return {"messages": msgs, "thread_id": "t", "qp_id": "qp", "current_index": 0, "summary_message_index": 0}


def test_turn_routes_straight_to_agent_when_deferred(monkeypatch):
    monkeypatch.setattr(ea, "SUMMARY_AFTER_REPLY", True)
    st = _state(10)
    assert ea.should_update_summary(st)  # a summary is due...
    assert ea.route_summarization(st) == "agent"  # ...but the turn does not wait for it


def test_in_turn_mode_still_available(monkeypatch):
    monkeypatch.setattr(ea, "SUMMARY_AFTER_REPLY", False)
    assert ea.route_summarization(_state(10)) == "summarize"
    assert ea.route_summarization(_state(1)) == "agent"


@pytest.mark.asyncio
async def test_update_after_reply_writes_summary_and_leaves_no_pending_step(monkeypatch):
    calls = []

    def fake_node(state):
        calls.append(len(state["messages"]))
        return {"running_summary": "Q1 answered, partial.", "summary_message_index": 16}

    monkeypatch.setattr(ea, "summarization_node", fake_node)
    graph = ea.workflow.compile(checkpointer=MemorySaver())
    cfg = {"configurable": {"thread_id": "deferred-1"}}
    await graph.aupdate_state(cfg, _state(10), as_node="summary_update")

    assert await ea.update_summary_after_reply(graph, cfg) is True
    snap = await graph.aget_state(cfg)
    assert snap.values["running_summary"] == "Q1 answered, partial."
    assert snap.values["summary_message_index"] == 16
    assert snap.next == ()  # the next turn starts from the top, not from a leftover node
    assert len(snap.values["messages"]) == 20  # messages untouched
    assert calls == [20]


@pytest.mark.asyncio
async def test_no_update_when_not_due(monkeypatch):
    monkeypatch.setattr(ea, "summarization_node", lambda s: pytest.fail("should not summarize"))
    graph = ea.workflow.compile(checkpointer=MemorySaver())
    cfg = {"configurable": {"thread_id": "deferred-2"}}
    await graph.aupdate_state(cfg, _state(2), as_node="summary_update")
    assert await ea.update_summary_after_reply(graph, cfg) is False


@pytest.mark.asyncio
async def test_failed_summary_changes_nothing(monkeypatch):
    monkeypatch.setattr(ea, "summarization_node", lambda s: {})  # the node returns {} on LLM errors
    graph = ea.workflow.compile(checkpointer=MemorySaver())
    cfg = {"configurable": {"thread_id": "deferred-3"}}
    await graph.aupdate_state(cfg, _state(10), as_node="summary_update")
    assert await ea.update_summary_after_reply(graph, cfg) is False
    assert (await graph.aget_state(cfg)).values.get("running_summary") is None


def test_voice_loop_can_spawn_the_background_summary():
    # The first voice run with the deferred summary failed after every turn with
    # NameError: _spawn (used in realtime_exam but defined in realtime_base). Guard the import.
    import agents.realtime_exam as rx
    assert callable(rx._spawn)
