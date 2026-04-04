#!/usr/bin/env python3
"""
Beta replay test - simulates a student giving bare option answers
to all 10 questions in sequence (like the real beta test).

Runs a single continuous exam session and prints the FULL transcript.

Usage:
    cd python && uv run python tests/beta_replay_test.py
"""

import sys
import time
import json
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import os
from dotenv import load_dotenv
load_dotenv()

from redis import Redis
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage, ToolMessage
from agents.exam_agent import graph, State, preload_first_question

REDIS_URI = os.getenv("REDIS_URI", "redis://localhost:6379")
r = Redis.from_url(REDIS_URI, decode_responses=True)

# Load questions
batch_path = Path(__file__).parent.parent / "scripts" / "clat_legal_reasoning_batch1.json"
with open(batch_path) as f:
    batch = json.load(f)

questions = []
for passage in batch["passages"][:2]:
    pid = passage["id"]
    for q in passage["questions"]:
        questions.append({
            "text": q["text"],
            "question_type": "multiple_choice",
            "options": q["options"],
            "correct_answer": q["correct_answer"],
            "key_points": q["key_points"],
            "bloom_level": q["bloom_level"],
            "difficulty": q["difficulty"],
            "expected_time": 5,
            "context": f"{passage['chapter']} — {passage['section']}",
            "image_url": None,
            "image_description": None,
            "passage_id": pid,
            "passage_text": passage["passage"],
            "passage_chapter": passage["chapter"],
            "passage_section": passage["section"],
            "tested_concepts": q.get("tested_concepts", []),
        })

# Store in Redis
QP_ID = "beta_replay_test"
r.json().set(f"qp:{QP_ID}:questions", "$", questions)
print(f"Loaded {len(questions)} questions into Redis\n")

# Student answers - just the bare option letter, like a confident student would say
STUDENT_ANSWERS = {
    0: "B",   # Q1 - remember
    1: "C",   # Q2 - apply
    2: "B",   # Q3 - analyze
    3: "C",   # Q4 - understand
    4: "A",   # Q5 - evaluate
    5: "D",   # Q6 - apply
    6: "A",   # Q7 - analyze
    7: "B",   # Q8 - understand
    8: "C",   # Q9 - evaluate
    9: "C",   # Q10 - remember
}

# Create session
thread_id = f"beta_replay_{uuid.uuid4().hex[:8]}"
config = {"configurable": {"thread_id": thread_id}}

# Initialize
initial_state = State(
    messages=[SystemMessage(content="[SESSION_START]")],
    thread_id=thread_id,
    qp_id=QP_ID,
    current_index=0,
    current_question=questions[0],
    total_questions=len(questions),
    exam_started=False,
    duration_minutes=30,
    exam_start_time=time.time(),
    question_start_time=time.time(),
    exam_type="clat_legal_reasoning",
    current_passage_id=None,
)

turn = 1
print("=" * 80)
print("  FULL EXAM REPLAY - Bare Option Answers")
print("=" * 80)

# Greeting
start = time.time()
state = graph.invoke(initial_state, config)
lat = (time.time() - start) * 1000

greeting = ""
for msg in reversed(state["messages"]):
    if isinstance(msg, AIMessage) and msg.content:
        greeting = msg.content
        break

print(f"\n[{turn}] AGENT ({lat:.0f}ms):\n{greeting}\n")
turn += 1

# "I'm ready"
print(f"[{turn}] STUDENT: I'm ready\n")
turn += 1

start = time.time()
state = graph.invoke({"messages": [HumanMessage(content="I'm ready")]}, config)
lat = (time.time() - start) * 1000

for msg in state["messages"]:
    pass
# Get new messages
post_state = graph.get_state(config)
msgs = post_state.values.get("messages", [])
# Find last AI message
for msg in reversed(msgs):
    if isinstance(msg, AIMessage) and msg.content:
        print(f"[{turn}] AGENT ({lat:.0f}ms):\n{msg.content}\n")
        break
turn += 1

# Now loop: give answer, read response, repeat
current_q_idx = 0
max_turns = 80  # safety limit

while turn < max_turns:
    # Check current state
    post_state = graph.get_state(config)
    vals = post_state.values
    current_idx = vals.get("current_index", 0)
    current_q = vals.get("current_question")

    if current_q is None:
        print(f"\n{'='*80}")
        print("  EXAM COMPLETE")
        print(f"{'='*80}")
        break

    # Determine what to say
    if vals.get("waiting_for_passage_ack"):
        student_msg = "I'm ready"
    elif current_idx in STUDENT_ANSWERS and current_idx != current_q_idx:
        # New question - give bare option
        current_q_idx = current_idx
        student_msg = STUDENT_ANSWERS[current_idx]
    else:
        # Still on same question (agent probed) - give bare option again
        student_msg = STUDENT_ANSWERS.get(current_idx, "B")

    print(f"[{turn}] STUDENT: {student_msg}\n")
    turn += 1

    # Get pre-message count
    pre_count = len(msgs)

    start = time.time()
    state = graph.invoke({"messages": [HumanMessage(content=student_msg)]}, config)
    lat = (time.time() - start) * 1000

    # Get all new messages
    post_state = graph.get_state(config)
    msgs = post_state.values.get("messages", [])
    new_msgs = msgs[pre_count:]

    for msg in new_msgs:
        if isinstance(msg, AIMessage) and msg.content:
            print(f"[{turn}] AGENT ({lat:.0f}ms):\n{msg.content}\n")
            lat = 0  # only first response gets latency
            turn += 1

    time.sleep(0.3)

print(f"\nTotal turns: {turn}")
print(f"Final state: index={vals.get('current_index')}, question={'present' if vals.get('current_question') else 'None'}")
