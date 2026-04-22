#!/usr/bin/env python3
"""
3-question exam session evaluation — runs the full exam flow on the
photosynthesis / greenhouse gas / speed-velocity mock paper.

Prints every message exchanged so you can evaluate LLM behavior.

Usage:
    cd python && uv run python tests/exam_3q_eval.py
"""

import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from redis import Redis
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage, ToolMessage, RemoveMessage
from agents.exam_agent import graph, State, preload_first_question

r = Redis(host="localhost", port=6379, decode_responses=True)

QP_ID = "eval_3q"

QUESTIONS = [
    {
        "text": "What is photosynthesis and why is it important for life on Earth?",
        "question_type": "long_answer",
        "options": [],
        "context": "Biology - Plant Processes",
        "expected_time": 3,
        "difficulty": "basic",
        "bloom_level": "understand",
        "correct_answer": "Photosynthesis is the process by which green plants convert sunlight, water, and carbon dioxide into glucose and oxygen. It is important because it produces oxygen for respiration and forms the base of most food chains.",
        "key_points": ["converts sunlight to glucose", "produces oxygen", "base of food chains"],
        "image_url": None,
        "image_description": None,
    },
    {
        "text": "Which of the following is NOT a greenhouse gas?",
        "question_type": "multiple_choice",
        "options": ["A) Carbon Dioxide", "B) Methane", "C) Nitrogen", "D) Nitrous Oxide"],
        "context": "Environmental Science",
        "expected_time": 2,
        "difficulty": "basic",
        "bloom_level": "remember",
        "correct_answer": "C) Nitrogen",
        "key_points": ["Nitrogen makes up 78% of atmosphere", "not a greenhouse gas"],
        "image_url": None,
        "image_description": None,
    },
    {
        "text": "Explain the difference between speed and velocity with an example.",
        "question_type": "long_answer",
        "options": [],
        "context": "Physics - Motion",
        "expected_time": 3,
        "difficulty": "moderate",
        "bloom_level": "understand",
        "correct_answer": "Speed is a scalar quantity that measures how fast an object moves, while velocity is a vector quantity that includes both speed and direction.",
        "key_points": ["speed is scalar", "velocity is vector (speed + direction)", "example with direction"],
        "image_url": None,
        "image_description": None,
    },
]

# Simulated student script — realistic mixed responses
STUDENT_SCRIPT = [
    # Greeting
    "Yes, I'm ready to start",

    # Q1: Photosynthesis (long answer, understand) — partial then builds up
    "Photosynthesis is how plants make food using sunlight",
    "They take in carbon dioxide and water, and using sunlight they produce glucose",
    "And oxygen is released as a byproduct, which is what we breathe",

    # Q1 → Q2 transition
    "next question",

    # Q2: Greenhouse gas MCQ (remember) — picks correct answer
    "C",
    "Because nitrogen is just a regular gas in the atmosphere, it's not a greenhouse gas",

    # Q2 → Q3 transition
    "next",

    # Q3: Speed vs velocity (long answer, understand) — vague then clarifies
    "Speed is how fast something moves and velocity is similar but with direction",
    "Like if a car is going 60 km per hour that's speed, but if you say 60 km per hour towards north that's velocity",
    "next",
]


def print_divider(char="=", width=70):
    print(char * width)


def print_message(role: str, content: str, latency_ms: float = 0, turn: int = 0):
    """Pretty-print a single message."""
    lat = f"  ({latency_ms:.0f}ms)" if latency_ms else ""
    prefix = f"[{turn:>2}] {role}{lat}"
    print(f"\n{prefix}")
    print(f"    {content}")


def main():
    # Load questions into Redis
    key = f"qp:{QP_ID}:questions"
    r.json().set(key, "$", QUESTIONS)
    print(f"Loaded {len(QUESTIONS)} questions into Redis\n")

    thread_id = f"eval_{uuid.uuid4().hex[:8]}"
    config = {"configurable": {"thread_id": thread_id}}

    first_q, total = preload_first_question(QP_ID)
    if not first_q:
        print("ERROR: Failed to load questions from Redis")
        sys.exit(1)

    # ── Greeting ──
    print_divider()
    print("  EXAM SESSION — 3 Questions")
    print(f"  Thread: {thread_id}")
    print_divider()

    initial_state = State(
        messages=[HumanMessage(content="[SESSION_START]")],
        thread_id=thread_id,
        qp_id=QP_ID,
        current_index=0,
        current_question=first_q,
        total_questions=total,
        exam_started=False,
        duration_minutes=15,
        exam_start_time=time.time(),
        question_start_time=time.time(),
    )

    start = time.time()
    state = graph.invoke(initial_state, config)
    lat = (time.time() - start) * 1000

    greeting = "[no greeting]"
    for msg in reversed(state["messages"]):
        if isinstance(msg, AIMessage) and msg.content:
            greeting = msg.content
            break

    turn = 1
    print_message("AGENT", greeting, lat, turn)
    turn += 1

    # ── Student turns ──
    for student_msg in STUDENT_SCRIPT:
        print_message("STUDENT", student_msg, turn=turn)
        turn += 1

        start = time.time()
        state = graph.invoke(
            {"messages": [HumanMessage(content=student_msg)]},
            config,
        )
        lat = (time.time() - start) * 1000

        # Extract agent response
        response = "[no response]"
        for msg in reversed(state["messages"]):
            if isinstance(msg, AIMessage) and msg.content:
                response = msg.content
                break

        print_message("AGENT", response, lat, turn)
        turn += 1

        time.sleep(0.3)  # Rate limit

    # ── Print full message log from final state ──
    print("\n")
    print_divider()
    print("  FULL MESSAGE LOG (from final checkpoint state)")
    print_divider()

    final_state = graph.get_state(config)
    if final_state and final_state.values:
        msgs = final_state.values.get("messages", [])
        for i, msg in enumerate(msgs):
            kind = type(msg).__name__
            content = getattr(msg, "content", "")
            tool_calls = getattr(msg, "tool_calls", [])

            if isinstance(msg, RemoveMessage):
                print(f"\n  [{i}] RemoveMessage(id={msg.id})")
            elif isinstance(msg, SystemMessage):
                print(f"\n  [{i}] System: {content[:100]}...")
            elif isinstance(msg, HumanMessage):
                print(f"\n  [{i}] Student: {content}")
            elif isinstance(msg, AIMessage):
                if tool_calls:
                    tc_names = [tc["name"] for tc in tool_calls]
                    print(f"\n  [{i}] Agent [tool_calls: {tc_names}]: {content[:80] if content else '(no text)'}")
                elif content:
                    print(f"\n  [{i}] Agent: {content}")
                else:
                    print(f"\n  [{i}] Agent: (empty)")
            elif isinstance(msg, ToolMessage):
                print(f"\n  [{i}] Tool: {content[:100]}")
            else:
                print(f"\n  [{i}] {kind}: {content[:100] if content else '(empty)'}")

        # Print state metadata
        print("\n")
        print_divider("-")
        vals = final_state.values
        print(f"  current_index: {vals.get('current_index')}")
        print(f"  current_question: {'(set)' if vals.get('current_question') else '(None — exam complete)'}")
        print(f"  total_questions: {vals.get('total_questions')}")
        print(f"  time_per_question: {vals.get('time_per_question')}")
        print_divider("-")


if __name__ == "__main__":
    main()
