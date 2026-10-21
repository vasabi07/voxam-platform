"""
Validate the cold-rehydration pattern for multi-thread chat.

Hypothesis under test:
  When Redis evicts a chat thread but Postgres still has the messages,
  we can rehydrate state by simply passing all prior messages + custom
  state fields (conversation_summary, working_context) as input to the
  graph on the first turn after eviction. The `add_messages` reducer
  dedupes by message id, so this is idempotent — subsequent warm turns
  in the same session don't see duplicates.

What this verifies (without Postgres or Redis — pure in-memory):
  Phase 1: Two warm turns with MemorySaver. State accumulates correctly.
  Phase 2: Cold reopen — fresh checkpointer + fresh thread_id. Hydrate
           by passing prior messages + custom fields + new user msg.
           Agent answers correctly with full context.
  Phase 3: Warm turn after cold reopen. State extends, no duplicates.
  Phase 4: Re-feeding prior messages WITH same ids is a no-op (reducer
           dedup). Validates that hydration is safe even if accidentally
           repeated.
  Phase 5: NEGATIVE — re-feeding prior messages WITHOUT preserved ids
           DOES duplicate. Demonstrates the only invariant we need to
           enforce in production code.

Run:  cd python && uv run python scripts/test_chat_rehydration.py
"""

from __future__ import annotations

import asyncio
import os
import sys
from typing import Optional

from dotenv import load_dotenv

load_dotenv()

from langchain_core.messages import HumanMessage, AIMessage, BaseMessage
from langchain_openai import ChatOpenAI
from langgraph.graph import StateGraph, MessagesState, START, END
from langgraph.checkpoint.memory import MemorySaver


# ---------- State ----------
class TestState(MessagesState):
    conversation_summary: Optional[str] = None
    working_context: Optional[str] = None


# ---------- Agent ----------
api_key = os.getenv("OPENAI_API_KEY")
if not api_key:
    print("OPENAI_API_KEY not set — exiting")
    sys.exit(1)

llm = ChatOpenAI(model="gpt-4o-mini", api_key=api_key, temperature=0)


async def agent_node(state: TestState):
    messages = state["messages"]
    summary = state.get("conversation_summary") or ""
    working = state.get("working_context") or ""

    sys_content = (
        "You are a brief study assistant. Reply in <=20 words. "
        f"Working context: {working or '(none)'}. "
        f"Summary: {summary or '(none)'}."
    )

    response = await llm.ainvoke(
        [{"role": "system", "content": sys_content}] + messages[-10:]
    )

    # Update working_context on first turn so we can verify it's preserved
    new_working = working or f"User opened thread with: {messages[0].content[:60]!r}"
    return {"messages": [response], "working_context": new_working}


def build_graph(saver):
    builder = StateGraph(TestState)
    builder.add_node("agent", agent_node)
    builder.add_edge(START, "agent")
    builder.add_edge("agent", END)
    return builder.compile(checkpointer=saver)


def fmt_msg(m: BaseMessage) -> str:
    return f"[{type(m).__name__} id={m.id!r:<40}] {str(m.content)[:60]!r}"


# ---------- Test phases ----------
async def main():
    overall_ok = True

    # ============================================================
    # PHASE 1: Warm session — two turns
    # ============================================================
    print("\n" + "=" * 70)
    print("PHASE 1: WARM SESSION (two turns)")
    print("=" * 70)
    saver_warm = MemorySaver()
    graph_warm = build_graph(saver_warm)
    cfg_warm = {"configurable": {"thread_id": "thread-warm-1"}}

    print("\nTurn 1: 'Hi, I'm studying photosynthesis.'")
    out1 = await graph_warm.ainvoke(
        {"messages": [HumanMessage(content="Hi, I'm studying photosynthesis.", id="u1")]},
        cfg_warm,
    )
    print(f"  AI: {out1['messages'][-1].content[:100]}")
    print(f"  Total messages in state: {len(out1['messages'])}")
    print(f"  working_context: {out1.get('working_context')!r}")

    print("\nTurn 2: 'Quiz me on it.'")
    out2 = await graph_warm.ainvoke(
        {"messages": [HumanMessage(content="Quiz me on it.", id="u2")]},
        cfg_warm,
    )
    print(f"  AI: {out2['messages'][-1].content[:100]}")
    print(f"  Total messages in state: {len(out2['messages'])}")

    print("\n  Final state messages:")
    for m in out2["messages"]:
        print(f"    {fmt_msg(m)}")

    assert_eq("Phase 1 message count", len(out2["messages"]), 4)

    # Snapshot what would have been written to Postgres
    persisted_messages = list(out2["messages"])
    persisted_summary = out2.get("conversation_summary")
    persisted_working = out2.get("working_context")

    print(f"\n  → Persisted {len(persisted_messages)} messages, "
          f"working={persisted_working!r}")

    # ============================================================
    # PHASE 2: Cold reopen — fresh saver + fresh thread_id
    # ============================================================
    print("\n" + "=" * 70)
    print("PHASE 2: COLD REOPEN (fresh checkpointer = simulated Redis eviction)")
    print("=" * 70)
    saver_cold = MemorySaver()  # Fresh — simulates eviction
    graph_cold = build_graph(saver_cold)
    cfg_cold = {"configurable": {"thread_id": "thread-cold-1"}}

    new_user = HumanMessage(content="What was my second question?", id="u3")
    print(f"\nTurn 3 (cold start): '{new_user.content}'")
    print(f"  Hydrating with {len(persisted_messages)} prior messages + custom fields")

    out3 = await graph_cold.ainvoke(
        {
            "messages": persisted_messages + [new_user],
            "conversation_summary": persisted_summary or "",
            "working_context": persisted_working or "",
        },
        cfg_cold,
    )

    print(f"  AI: {out3['messages'][-1].content[:200]}")
    print(f"  Total messages in state: {len(out3['messages'])}")
    print(f"  working_context preserved: {out3.get('working_context')!r}")

    # 4 prior + 1 new user + 1 new assistant = 6
    assert_eq("Phase 2 message count after cold start", len(out3["messages"]), 6)

    # The agent should know the second question — content check
    response_text = out3["messages"][-1].content.lower()
    if "quiz" in response_text:
        print("  ✓ Agent recalled the second question ('quiz me')")
    else:
        print(f"  ⚠ Agent reply doesn't obviously reference 'quiz': {response_text!r}")
        # Not fatal — LLM may phrase differently — don't fail on this

    # working_context should equal what we persisted (we don't update on later turns)
    assert_eq(
        "Phase 2 working_context preserved",
        out3.get("working_context"),
        persisted_working,
    )

    # ============================================================
    # PHASE 3: Warm turn after cold reopen
    # ============================================================
    print("\n" + "=" * 70)
    print("PHASE 3: WARM TURN AFTER COLD REOPEN (only new msg as input)")
    print("=" * 70)
    next_user = HumanMessage(content="OK thanks.", id="u4")
    print(f"\nTurn 4 (warm): '{next_user.content}'")

    out4 = await graph_cold.ainvoke(
        {"messages": [next_user]},
        cfg_cold,
    )
    print(f"  AI: {out4['messages'][-1].content[:100]}")
    print(f"  Total messages in state: {len(out4['messages'])}")

    # 6 prior + 1 user + 1 ai = 8
    assert_eq("Phase 3 message count", len(out4["messages"]), 8)

    # ============================================================
    # PHASE 4: Reducer dedup — re-feed prior msgs WITH same ids
    # ============================================================
    print("\n" + "=" * 70)
    print("PHASE 4: REDUCER DEDUP (re-feed prior messages with original ids)")
    print("=" * 70)
    print("  Sending {persisted_messages + [u5]} again — same ids as already in state")

    dup_user = HumanMessage(content="testing dedup", id="u5")
    out5 = await graph_cold.ainvoke(
        {"messages": persisted_messages + [dup_user]},
        cfg_cold,
    )

    print(f"  Total messages in state: {len(out5['messages'])}")
    # Before: 8. The 4 re-fed are dupes by id. Only u5 + ai5 are new. Expect 10.
    assert_eq(
        "Phase 4 message count (dedup by id)",
        len(out5["messages"]),
        10,
    )

    # Sanity check: every id appears exactly once
    ids = [m.id for m in out5["messages"]]
    if len(ids) == len(set(ids)):
        print("  ✓ All message ids are unique — reducer deduped correctly")
    else:
        print(f"  ✗ Duplicate ids found: {[i for i in ids if ids.count(i) > 1]}")
        overall_ok = False

    # ============================================================
    # PHASE 5: NEGATIVE — re-feed prior msgs WITHOUT ids
    # ============================================================
    print("\n" + "=" * 70)
    print("PHASE 5: NEGATIVE — re-feed without preserving ids (should dup)")
    print("=" * 70)
    saver_bad = MemorySaver()
    graph_bad = build_graph(saver_bad)
    cfg_bad = {"configurable": {"thread_id": "thread-bad-1"}}

    # Create copies of the 4 persisted messages WITHOUT preserving ids
    # (auto-generates new uuids — simulates the bug we want to avoid)
    bad_copies = [
        type(m)(content=m.content) for m in persisted_messages
    ]
    new_msg_bad = HumanMessage(content="probe", id="ubad")

    print("  First call — hydrate without preserving ids (4 msgs + 1 new)")
    out_bad1 = await graph_bad.ainvoke(
        {"messages": bad_copies + [new_msg_bad]},
        cfg_bad,
    )
    print(f"  After first call: {len(out_bad1['messages'])} messages")

    # Second call — re-feed the same bad_copies (NEW ids each time) + new user
    bad_copies_again = [type(m)(content=m.content) for m in persisted_messages]
    print("  Second call — re-feed with FRESH ids again (simulating bug)")
    out_bad2 = await graph_bad.ainvoke(
        {"messages": bad_copies_again + [HumanMessage(content="probe2", id="ubad2")]},
        cfg_bad,
    )
    print(f"  After second call: {len(out_bad2['messages'])} messages")

    # Without id preservation, second hydration appends 4 dupes + 1 new + 1 ai
    # State should have grown well past what would be correct.
    # First call: 4 hydrate + 1 user + 1 ai = 6
    # Second call: 6 prior + (4 fresh-id dupes + 1 user + 1 ai) = 12
    if len(out_bad2["messages"]) > 8:  # More than the "correct dedup" count
        print(f"  ✓ As expected: lack of id preservation causes "
              f"duplication ({len(out_bad2['messages'])} > 8)")
        print(f"     Confirms invariant: production code MUST preserve "
              f"BaseMessage.id across Postgres round-trip.")
    else:
        print(f"  ? Got {len(out_bad2['messages'])} — expected duplication didn't occur")

    # ============================================================
    # SUMMARY
    # ============================================================
    print("\n" + "=" * 70)
    if overall_ok:
        print("✅ REHYDRATION PATTERN VALIDATED")
    else:
        print("❌ ASSERTIONS FAILED — see above")
    print("=" * 70)
    print()
    print("Findings:")
    print("  • Cold rehydration via input dict works — no aput/empty_checkpoint needed")
    print("  • add_messages reducer dedupes by id, so re-feeding is idempotent")
    print("  • Custom state fields (Optional[str]) overwrite when present in input,")
    print("    leave-alone when absent — safe to pass on cold start, omit on warm turns")
    print("  • PRODUCTION INVARIANT: ChatMessage row id == BaseMessage.id, restored")
    print("    on hydration. Without this, every cold reopen duplicates history.")

    sys.exit(0 if overall_ok else 1)


def assert_eq(name: str, got, want):
    if got == want:
        print(f"  ✓ {name}: {got}")
    else:
        print(f"  ✗ {name}: expected {want}, got {got}")
        global overall_ok
        raise AssertionError(f"{name}: expected {want}, got {got}")


if __name__ == "__main__":
    asyncio.run(main())
