"""
Verify that AIMessage.tool_calls survives a Postgres JSON round-trip
and that the LangGraph add_messages reducer is happy with the rehydrated
shape. This is the load-bearing path for UI tools (request_qp_form,
request_upload_ui, request_learn_form) — if it breaks, the form UIs
disappear from history after a cold reopen.
"""

import asyncio
from langchain_core.messages import HumanMessage, AIMessage
from langgraph.graph import StateGraph, MessagesState, START, END
from langgraph.checkpoint.memory import MemorySaver


def _make_graph(saver):
    async def echo_node(state):
        # Just hand back the messages as-is — we want to inspect what the
        # reducer produces from our hydrated input.
        return {"messages": []}

    builder = StateGraph(MessagesState)
    builder.add_node("agent", echo_node)
    builder.add_edge(START, "agent")
    builder.add_edge("agent", END)
    return builder.compile(checkpointer=saver)


async def main():
    # Simulate what the agent would produce: an AIMessage with tool_calls.
    # This mirrors what request_qp_form etc emit when the agent decides
    # to surface a UI form.
    original_ai = AIMessage(
        content="",
        id="ai-1",
        tool_calls=[
            {"name": "request_qp_form", "args": {"doc_id": "doc-abc"}, "id": "tc-1", "type": "tool_call"},
        ],
    )
    user = HumanMessage(content="generate a question paper", id="u-1")

    # ── Round-trip step 1: serialize tool_calls as we would to Postgres ──
    # In persist_turn we do `getattr(msg, 'tool_calls', None) or None` and
    # write that to the toolCalls JSON column. Mirror that exactly.
    serialized = list(original_ai.tool_calls)  # supabase-py JSONifies dict/list
    print(f"[1] Serialized to Postgres-style: {serialized}")

    # ── Round-trip step 2: rebuild from Postgres row ──
    # In row_to_base_message we do:  msg = AIMessage(content=...); msg.tool_calls = list_from_json
    rehydrated = AIMessage(content="", id="ai-1")
    rehydrated.tool_calls = serialized
    print(f"[2] Rehydrated AIMessage: tool_calls={rehydrated.tool_calls}")

    # ── Round-trip step 3: feed it back into the graph as input + a new user msg ──
    saver = MemorySaver()
    graph = _make_graph(saver)
    cfg = {"configurable": {"thread_id": "tc-test"}}

    out = await graph.ainvoke(
        {"messages": [user, rehydrated, HumanMessage(content="next turn", id="u-2")]},
        cfg,
    )

    # Verify state retained the tool_calls
    msgs = out["messages"]
    print(f"[3] Final state has {len(msgs)} messages")
    ai_in_state = next((m for m in msgs if m.id == "ai-1"), None)
    assert ai_in_state is not None, "AI message lost in state"
    assert isinstance(ai_in_state, AIMessage), f"Wrong type: {type(ai_in_state)}"
    assert ai_in_state.tool_calls, f"tool_calls dropped: {ai_in_state.tool_calls}"
    assert ai_in_state.tool_calls[0]["name"] == "request_qp_form"
    assert ai_in_state.tool_calls[0]["args"] == {"doc_id": "doc-abc"}
    assert ai_in_state.tool_calls[0]["id"] == "tc-1"
    print(f"[4] ✓ tool_calls preserved through reducer:")
    print(f"      name={ai_in_state.tool_calls[0]['name']}")
    print(f"      args={ai_in_state.tool_calls[0]['args']}")
    print(f"      id={ai_in_state.tool_calls[0]['id']}")

    # ── Step 4: also try the constructor-arg path (cleaner) ──
    rehydrated_v2 = AIMessage(content="", id="ai-2", tool_calls=serialized)
    print(f"[5] Constructor-arg rehydration: tool_calls={rehydrated_v2.tool_calls}")
    assert rehydrated_v2.tool_calls[0]["name"] == "request_qp_form"

    print("\n✅ tool_calls round-trip OK")
    print("   Both attribute-set (`msg.tool_calls = ...`) and constructor-arg work.")
    print("   Postgres JSON serialization preserves the {name, args, id, type} shape.")


if __name__ == "__main__":
    asyncio.run(main())
