"""The SSE frames /chat/stream sends, from LangGraph events. No services: fake events, plus one tiny real
graph to prove that a status announced inside a node reaches astream_events."""

import json
import operator
from typing import Annotated, TypedDict

import pytest
from langchain_core.messages import AIMessage, AIMessageChunk
from langgraph.graph import END, START, StateGraph

import agents.chat_agent as ca
from services import chat_turn


def frames(event, emitted=None):
    """Decode the SSE frames for one event into dicts."""
    out = chat_turn.events_to_sse(event, set() if emitted is None else emitted)
    return [json.loads(f.removeprefix("data: ")) for f in out]


def test_a_frame_is_a_data_line_and_a_blank_line():
    assert chat_turn.sse({"type": "done"}) == 'data: {"type": "done"}\n\n'


def test_tokens_from_the_agent_node_are_streamed():
    ev = {"event": "on_chat_model_stream", "metadata": {"langgraph_node": "agent"},
          "data": {"chunk": AIMessageChunk(content="Hello")}}
    assert frames(ev) == [{"type": "token", "content": "Hello"}]


def test_tokens_from_other_nodes_and_empty_chunks_are_not():
    memory = {"event": "on_chat_model_stream", "metadata": {"langgraph_node": "memory"},
              "data": {"chunk": AIMessageChunk(content="secret summary")}}
    empty = {"event": "on_chat_model_stream", "metadata": {"langgraph_node": "agent"},
             "data": {"chunk": AIMessageChunk(content="")}}
    assert frames(memory) == [] and frames(empty) == []


def test_a_tool_call_is_sent_once_per_id():
    msg = AIMessage(content="", tool_calls=[{"id": "c1", "name": "recall_history",
                                              "args": {"question": "last week", "scope": "all_chats"}}])
    ev = {"event": "on_chain_end", "name": "agent", "data": {"output": {"messages": [msg]}}}
    emitted: set = set()
    first = frames(ev, emitted)
    assert first == [{"type": "tool_call", "id": "c1", "name": "recall_history",
                      "args": {"question": "last week", "scope": "all_chats"}}]
    assert frames(ev, emitted) == []  # the same event again adds nothing


def test_a_custom_status_event_becomes_a_status_frame():
    ev = {"event": "on_custom_event", "name": "status", "data": {"name": "search_documents"}}
    assert frames(ev) == [{"type": "status", "name": "search_documents"}]
    assert frames({"event": "on_custom_event", "name": "status", "data": {}}) == []
    assert frames({"event": "on_custom_event", "name": "something_else", "data": {"name": "x"}}) == []


def test_finishing_the_tools_node_says_the_answer_is_next():
    assert frames({"event": "on_chain_end", "name": "tools", "data": {}}) == [{"type": "status", "name": "compose"}]


def test_other_chain_ends_are_ignored():
    assert frames({"event": "on_chain_end", "name": "memory", "data": {"output": {}}}) == []
    assert frames({"event": "on_chain_start", "name": "agent"}) == []


def test_comparisons_use_the_concept_search_and_the_rest_the_hybrid_search():
    assert ca.search_first_tool("Compare the nervous and hormonal systems").name == "search_documents_concept"
    assert ca.search_first_tool("What does the cerebellum do?").name == "search_documents"


@pytest.mark.asyncio
async def test_a_status_sent_inside_a_node_reaches_the_stream():
    """The real mechanism: adispatch_custom_event in a graph node shows up in astream_events."""
    from langchain_core.callbacks.manager import adispatch_custom_event

    class S(TypedDict):
        log: Annotated[list, operator.add]

    async def search_first(state, config):
        await adispatch_custom_event("status", {"name": "search_documents"}, config=config)
        return {"log": ["searched"]}

    g = StateGraph(S)
    g.add_node("search_first", search_first)
    g.add_edge(START, "search_first")
    g.add_edge("search_first", END)
    graph = g.compile()

    seen: list = []
    async for ev in graph.astream_events({"log": []}, version="v2"):
        seen += frames(ev)
    assert {"type": "status", "name": "search_documents"} in seen
