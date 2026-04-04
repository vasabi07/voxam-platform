#!/usr/bin/env python3
"""
Beta replay - student gives option + full reasoning in one message
(simulating someone using the cheat sheet answers).

Usage:
    cd python && uv run python tests/beta_replay_reasoning.py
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
from agents.exam_agent import graph, State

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
            "image_url": None, "image_description": None,
            "passage_id": pid,
            "passage_text": passage["passage"],
            "passage_chapter": passage["chapter"],
            "passage_section": passage["section"],
            "tested_concepts": q.get("tested_concepts", []),
        })

QP_ID = "beta_replay_reasoning"
r.json().set(f"qp:{QP_ID}:questions", "$", questions)
print(f"Loaded {len(questions)} questions into Redis\n")

# Student gives option + reasoning in one shot (like the cheat sheet)
ANSWERS_WITH_REASONING = {
    0: "B, because the Anwar Ali Sarkar test requires two conditions: intelligible differentia and rational nexus to the object of the legislation",
    1: "C, because the classification between street vendors and restaurants lacks a rational nexus to hygiene since both serve food to the same children",
    2: "B, because the statistical evidence would create a rational nexus between the differentia and the legislative objective",
    3: "C, because Royappa expanded Article 14 beyond the classification test to include an anti-arbitrariness principle",
    4: "A, because the differential fee structure creates a new classification that needs its own justification and charging vendors five times more lacks rational nexus to hygiene",
    5: "D, because the article uses statistical data to critique a policy which is reasoned discussion not incitement",
    6: "A, because you need to check if a reasonable strong-minded person would be incited and whether the danger is proximate and direct",
    7: "B, because the government claims unrest and protests which is a public order argument",
    8: "C, because the S. Rangarajan test judges speech from a reasonable person's standpoint not from possible misinterpretation by a few",
    9: "C, because the terms like grossly offensive and menacing were vague and overbroad covering protected speech",
}

thread_id = f"beta_reasoning_{uuid.uuid4().hex[:8]}"
config = {"configurable": {"thread_id": thread_id}}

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
print("  FULL EXAM REPLAY - Option + Full Reasoning (Cheat Sheet Style)")
print("=" * 80)

# Greeting
start = time.time()
state = graph.invoke(initial_state, config)
lat = (time.time() - start) * 1000
for msg in reversed(state["messages"]):
    if isinstance(msg, AIMessage) and msg.content:
        print(f"\n[{turn}] AGENT ({lat:.0f}ms):\n{msg.content}\n")
        break
turn += 1

# "I'm ready"
print(f"[{turn}] STUDENT: I'm ready\n")
turn += 1
start = time.time()
state = graph.invoke({"messages": [HumanMessage(content="I'm ready")]}, config)
lat = (time.time() - start) * 1000
post_state = graph.get_state(config)
msgs = post_state.values.get("messages", [])
for msg in reversed(msgs):
    if isinstance(msg, AIMessage) and msg.content:
        print(f"[{turn}] AGENT ({lat:.0f}ms):\n{msg.content}\n")
        break
turn += 1

# Loop through exam
current_q_idx = -1
max_turns = 80
answered_questions = set()

while turn < max_turns:
    post_state = graph.get_state(config)
    vals = post_state.values
    current_idx = vals.get("current_index", 0)
    current_q = vals.get("current_question")

    if current_q is None:
        print(f"\n{'='*80}")
        print("  EXAM COMPLETE")
        print(f"{'='*80}")
        break

    if vals.get("waiting_for_passage_ack"):
        student_msg = "I'm ready"
    elif current_idx not in answered_questions:
        # First time seeing this question - give full answer
        student_msg = ANSWERS_WITH_REASONING.get(current_idx, "B")
        answered_questions.add(current_idx)
    else:
        # Agent probed - give a follow-up explanation
        student_msg = "That's my reasoning based on what the passage says"

    print(f"[{turn}] STUDENT: {student_msg}\n")
    turn += 1

    pre_count = len(msgs)

    start = time.time()
    state = graph.invoke({"messages": [HumanMessage(content=student_msg)]}, config)
    lat = (time.time() - start) * 1000

    post_state = graph.get_state(config)
    msgs = post_state.values.get("messages", [])
    new_msgs = msgs[pre_count:]

    for msg in new_msgs:
        if isinstance(msg, AIMessage) and msg.content:
            print(f"[{turn}] AGENT ({lat:.0f}ms):\n{msg.content}\n")
            lat = 0
            turn += 1

    time.sleep(0.3)

print(f"\nTotal turns: {turn}")
