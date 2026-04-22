#!/usr/bin/env python3
"""
Test that aupdate_state with a matching AIMessage ID replaces (not appends)
the message in LangGraph state — the mechanism used by realtime_exam.py
to sync guardrail-cleaned responses back to the checkpoint.

Usage:
    cd python && uv run python tests/test_guardrail_state_sync.py
"""

import sys
import asyncio
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from langchain_core.messages import HumanMessage, AIMessage, SystemMessage
from langgraph.checkpoint.memory import MemorySaver
from agents.exam_agent import workflow
from agents.guardrails import strip_internal_notes, truncate_for_voice


def test_strip_internal_notes():
    """Verify strip_internal_notes removes (Note: ...) patterns."""
    dirty = "Good attempt. (Note: student seems confused about Article 14) Can you elaborate?"
    clean = strip_internal_notes(dirty)
    assert "(Note:" not in clean, f"Notes not stripped: {clean}"
    assert "Good attempt." in clean
    assert "Can you elaborate?" in clean
    print(f"  PASS strip_internal_notes: '{dirty[:60]}...' -> '{clean}'")


def test_truncate_for_voice():
    """Verify truncation modifies long responses."""
    long_response = ". ".join([f"Sentence number {i} with some extra words to pad it out" for i in range(30)])
    truncated = truncate_for_voice(long_response, max_words=150)
    assert len(truncated.split()) <= 160, f"Too long: {len(truncated.split())} words"
    assert truncated != long_response, "Response should be truncated"
    print(f"  PASS truncate_for_voice: {len(long_response.split())} words -> {len(truncated.split())} words")


async def test_aupdate_state_replaces_message():
    """Core test: aupdate_state with matching ID replaces the message, not appends."""
    checkpointer = MemorySaver()
    g = workflow.compile(checkpointer=checkpointer)

    thread_id = "test_guardrail_sync"
    config = {"configurable": {"thread_id": thread_id}}

    # Seed minimal state so we can invoke the graph
    from agents.exam_agent import State
    from redis import Redis
    import json

    r = Redis(host="localhost", port=6379, decode_responses=True)
    mock_q = {
        "text": "What is Article 14?",
        "question_type": "multiple_choice",
        "options": ["A", "B", "C", "D"],
        "correct_answer": "B",
        "key_points": ["equality before law"],
        "bloom_level": "remember",
        "difficulty": "easy",
        "expected_time": 5,
        "context": "Constitutional Law",
        "image_url": None,
        "image_description": None,
    }
    qp_id = "test_guardrail_qp"
    r.json().set(f"qp:{qp_id}:questions", "$", [mock_q])

    initial_state = State(
        messages=[SystemMessage(content="[SESSION_START]")],
        thread_id=thread_id,
        qp_id=qp_id,
        current_index=0,
        current_question=mock_q,
        total_questions=1,
        exam_started=False,
        duration_minutes=30,
        exam_start_time=time.time(),
        question_start_time=time.time(),
        exam_type="general",
        current_passage_id=None,
    )

    # Run greeting turn
    result = await g.ainvoke(initial_state, config)

    # Find the AI message from the greeting
    ai_msgs = [m for m in result["messages"] if isinstance(m, AIMessage) and m.content]
    assert ai_msgs, "No AI message in greeting"
    original_msg = ai_msgs[-1]
    original_id = original_msg.id
    original_content = original_msg.content
    msg_count_before = len(result["messages"])

    print(f"  Original AI message (id={original_id[:12]}...): '{original_content[:80]}...'")

    # Simulate guardrail patching: replace content via aupdate_state
    patched_content = "PATCHED: " + original_content[:50]
    await g.aupdate_state(
        config,
        {"messages": [AIMessage(content=patched_content, id=original_id)]},
    )

    # Read state back
    state_after = await g.aget_state(config)
    messages_after = state_after.values["messages"]
    msg_count_after = len(messages_after)

    # Key assertions:
    # 1. Message count should NOT increase (replace, not append)
    assert msg_count_after == msg_count_before, (
        f"Message count changed: {msg_count_before} -> {msg_count_after} (should be replace, not append)"
    )

    # 2. The AI message with the same ID should have the patched content
    patched_msgs = [m for m in messages_after if isinstance(m, AIMessage) and m.id == original_id]
    assert patched_msgs, f"No AI message with id {original_id} found after patch"
    assert patched_msgs[0].content == patched_content, (
        f"Content not patched: expected '{patched_content}', got '{patched_msgs[0].content[:80]}'"
    )

    print(f"  Patched AI message (id={original_id[:12]}...): '{patched_msgs[0].content[:80]}...'")
    print(f"  Message count: {msg_count_before} -> {msg_count_after} (no change = replace worked)")
    print("  PASS aupdate_state replaces message by ID")

    # Cleanup
    r.delete(f"qp:{qp_id}:questions")


async def test_no_patch_when_unchanged():
    """When guardrails don't modify the response, no patch should be needed."""
    clean = "Why did you choose that option?"
    after_strip = strip_internal_notes(clean)
    after_truncate = truncate_for_voice(after_strip)
    assert after_truncate == clean, "Clean response should be unchanged"
    print(f"  PASS no-op: clean response unchanged through guardrails")


async def main():
    print("\n=== Guardrail State Sync Tests ===\n")

    t_start = time.time()

    test_strip_internal_notes()
    test_truncate_for_voice()
    await test_no_patch_when_unchanged()
    await test_aupdate_state_replaces_message()

    elapsed = (time.time() - t_start) * 1000
    print(f"\n  All tests passed in {elapsed:.0f}ms\n")


if __name__ == "__main__":
    asyncio.run(main())
