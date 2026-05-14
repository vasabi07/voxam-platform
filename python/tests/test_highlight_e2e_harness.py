#!/usr/bin/env python3
"""
End-to-end passage-highlight harness — Stage 1.

Mirrors `clat_text_harness.py`: real LLM, real LangGraph, real Redis. The
goal is to confirm that `passage_highlight` actually rides through:

    JSON/seed → Redis QP cache → preload_first_question() → graph state →
        send_question_data() payload (what the LiveKit room would emit)

For each question that the agent presents during a real exam flow, we
snapshot `state.current_question`, hand it to `send_question_data` with a
mock LiveKit room, decode the JSON payload, and assert that the
`passage_highlight` field came through unchanged.

This is the test the unit-level `test_passage_highlight_data_channel.py`
isn't — it exercises the real graph + LLM + Redis, not just the
serialization function in isolation.

Run:
    cd python
    uv run python tests/test_highlight_e2e_harness.py

Requires: REDIS_URI, OPENAI_API_KEY (or CEREBRAS_API_KEY) in .env.
"""

import asyncio
import json
import os
import sys
import time
import uuid
from pathlib import Path

from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
load_dotenv()

from redis import Redis
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage

from agents.exam_agent import graph, State, preload_first_question
from agents.realtime_exam import send_question_data


REDIS_URI = os.getenv("REDIS_URI", "redis://localhost:6379")
r = Redis.from_url(REDIS_URI, decode_responses=True)


# ── Mock passage + questions ─────────────────────────────────────────

MOCK_QP_ID = f"highlight_harness_{uuid.uuid4().hex[:8]}"

MOCK_PASSAGE = (
    "Article 14 of the Constitution of India guarantees equality before the law. "
    "The Supreme Court in Anwar Ali Sarkar established the 'reasonable classification' "
    "test: a classification is permissible if it satisfies two conditions — first, "
    "the classification must be based on an intelligible differentia; second, the "
    "differentia must have a rational nexus to the object sought to be achieved by "
    "the statute in question. In E.P. Royappa, the Court further held that Article 14 "
    "strikes at arbitrariness in State action — equality is a dynamic concept that "
    "cannot be confined to traditional limits."
)


def _base_q(text, options, correct, key_points, bloom, highlight):
    return {
        "text": text,
        "question_type": "multiple_choice",
        "options": options,
        "correct_answer": correct,
        "key_points": key_points,
        "bloom_level": bloom,
        "difficulty": "foundation",
        "expected_time": 5,
        "context": "Constitutional Law — Fundamental Rights",
        "image_url": None,
        "image_description": None,
        "passage_id": "P_TEST",
        "passage_text": MOCK_PASSAGE,
        "passage_chapter": "Constitutional Law",
        "passage_section": "Fundamental Rights",
        "passage_highlight": highlight,
        "tested_concepts": ["Reasonable Classification Test"],
    }


MOCK_QUESTIONS = [
    _base_q(
        "Which two conditions does the Anwar Ali Sarkar test require for a valid classification under Article 14?",
        [
            "A) Economic criteria and judicial approval.",
            "B) Intelligible differentia and rational nexus to the object.",
            "C) Parliamentary approval and uniform State application.",
            "D) Benefit to weaker sections and Directive Principles.",
        ],
        "B",
        ["intelligible differentia", "rational nexus to object"],
        "remember",
        "the classification must be based on an intelligible differentia",
    ),
    _base_q(
        "How did E.P. Royappa expand the understanding of Article 14?",
        [
            "A) It restricted Article 14 to economic classifications.",
            "B) It introduced an anti-arbitrariness principle beyond just classification.",
            "C) It required Parliament to approve every State classification.",
            "D) It limited equality to procedural matters.",
        ],
        "B",
        ["arbitrariness", "beyond classification", "dynamic concept"],
        "understand",
        "strikes at arbitrariness in State action",
    ),
    _base_q(
        "What is the function of the 'rational nexus' requirement?",
        [
            "A) To connect the differentia to the legislative object.",
            "B) To force Parliament to revise the law every five years.",
            "C) To limit fundamental rights to citizens only.",
            "D) To prevent judicial review of State action.",
        ],
        "A",
        ["differentia connects to object"],
        "apply",
        "rational nexus to the object sought to be achieved",
    ),
    # Q4 deliberately has NO highlight — tests the null path
    _base_q(
        "Which constitutional provision is the central focus of the passage?",
        [
            "A) Article 12.",
            "B) Article 13.",
            "C) Article 14.",
            "D) Article 15.",
        ],
        "C",
        ["Article 14"],
        "remember",
        None,
    ),
    _base_q(
        "Under the Royappa principle, equality under Article 14 is best described as:",
        [
            "A) A static rule limited to classification.",
            "B) A dynamic concept that strikes at arbitrariness.",
            "C) A privilege of citizens only.",
            "D) A procedural safeguard, not a substantive right.",
        ],
        "B",
        ["dynamic", "arbitrariness"],
        "evaluate",
        "equality is a dynamic concept",
    ),
]


# ── Mock LiveKit room — captures publish_data calls ──────────────────

class _MockParticipant:
    def __init__(self):
        self.sent: list[dict] = []

    async def publish_data(self, data: bytes, reliable: bool = True):
        self.sent.append(json.loads(data.decode()))


class MockRoom:
    def __init__(self):
        self.local_participant = _MockParticipant()

    @property
    def payloads(self) -> list[dict]:
        return self.local_participant.sent


# ── Helpers ──────────────────────────────────────────────────────────

def load_mock_qp():
    """Stash mock questions in Redis under qp:{MOCK_QP_ID}:questions."""
    key = f"qp:{MOCK_QP_ID}:questions"
    r.json().set(key, "$", MOCK_QUESTIONS)
    r.expire(key, 600)  # 10-min TTL to avoid pollution
    print(f"✅ Loaded {len(MOCK_QUESTIONS)} mock questions into Redis at {key}")


def cleanup_mock_qp():
    r.delete(f"qp:{MOCK_QP_ID}:questions")
    print(f"🧹 Cleaned up Redis key qp:{MOCK_QP_ID}:questions")


def snapshot_question(config: dict) -> dict | None:
    """Return current_question dict from graph state."""
    state = graph.get_state(config)
    return state.values.get("current_question")


def verify_payload_for(question: dict, index: int, total: int) -> dict:
    """Run send_question_data with a mock room and return the captured payload."""
    room = MockRoom()
    asyncio.run(send_question_data(room, question, index, total))
    assert len(room.payloads) == 1, "expected exactly one publish_data call"
    return room.payloads[0]


def run_one_turn(message: str, config: dict) -> tuple[list[str], float]:
    """Drive one student message through the graph; return (agent_responses, latency_ms)."""
    pre_state = graph.get_state(config)
    prev_count = len(pre_state.values.get("messages", [])) if pre_state.values else 0

    t0 = time.time()
    for _ in graph.stream({"messages": [HumanMessage(content=message)]}, config, stream_mode="updates"):
        pass
    latency = (time.time() - t0) * 1000

    final = graph.get_state(config)
    all_msgs = final.values.get("messages", [])
    new_msgs = all_msgs[prev_count:]
    responses = [m.content for m in new_msgs if isinstance(m, AIMessage) and m.content]
    return responses, latency


# ── Scenarios ────────────────────────────────────────────────────────

SCENARIOS = [
    {
        "name": "Q1 (with highlight) → answer → probe → advance to Q2",
        "starting_question_index": 0,
        "student_messages": [
            "I'm ready",
            "[Student selected option B] Because the test has two conditions: intelligible differentia and rational nexus to the object.",
        ],
        # After greeting + 2 student turns, expect to still be on Q1 OR advanced to Q2
        "expected_question_indices_seen": [0],  # at least Q1 must have been presented
    },
    {
        "name": "Q4 (NO highlight) → answer → verify null on wire",
        "starting_question_index": 3,
        "student_messages": [
            "I'm ready",
            "[Student selected option C] The passage talks about Article 14 throughout.",
        ],
        "expected_question_indices_seen": [3],
    },
]


def run_scenario(scenario: dict) -> dict:
    """Execute one scenario. Returns dict of observations + per-question payload checks."""
    name = scenario["name"]
    start_idx = scenario["starting_question_index"]
    msgs = scenario["student_messages"]

    print(f"\n{'='*70}")
    print(f"SCENARIO: {name}")
    print(f"{'='*70}")

    thread_id = f"hl_test_{uuid.uuid4().hex[:12]}"
    config = {"configurable": {"thread_id": thread_id}}
    target_q = MOCK_QUESTIONS[start_idx]
    prev_passage_id = (
        MOCK_QUESTIONS[start_idx - 1].get("passage_id") if start_idx > 0 else None
    )

    # ── Initial state — mirrors what realtime_exam.py does at session start ──
    initial_state = State(
        messages=[SystemMessage(content="[SESSION_START]")],
        thread_id=thread_id,
        qp_id=MOCK_QP_ID,
        current_index=start_idx,
        current_question=target_q,
        total_questions=len(MOCK_QUESTIONS),
        exam_started=False,
        duration_minutes=30,
        exam_start_time=time.time(),
        question_start_time=time.time(),
        exam_type="clat_legal_reasoning",
        current_passage_id=prev_passage_id,
    )

    # ── Greeting ──
    t0 = time.time()
    graph.invoke(initial_state, config)
    greet_lat = (time.time() - t0) * 1000
    print(f"  [greeting] {greet_lat:.0f}ms")

    # ── Drive student turns + verify each presented question ──
    observed = []  # list of (turn_idx, q_idx_in_state, payload_dict, source_q)
    seen_q_texts = set()

    for i, msg in enumerate(msgs, 1):
        print(f"\n  Turn {i}: Student: {msg[:80]}{'...' if len(msg) > 80 else ''}")
        responses, lat = run_one_turn(msg, config)
        for r_ in responses[:2]:
            print(f"          Agent ({lat:.0f}ms): {r_[:100]}{'...' if len(r_) > 100 else ''}")

        # Snapshot state after this turn — what is the agent currently on?
        cur_q = snapshot_question(config)
        cur_idx = graph.get_state(config).values.get("current_index", -1)

        if cur_q is None:
            print(f"          ⚠️ state has no current_question after turn {i}")
            continue

        if cur_q["text"] in seen_q_texts:
            continue  # same Q as last snapshot — no new presentation to verify
        seen_q_texts.add(cur_q["text"])

        # ── This is the critical assertion: state has passage_highlight,
        #    AND send_question_data puts it on the wire ──
        source_q = MOCK_QUESTIONS[cur_idx]
        payload = verify_payload_for(cur_q, cur_idx, len(MOCK_QUESTIONS))

        state_hl = cur_q.get("passage_highlight")
        wire_hl = payload.get("passage_highlight")
        source_hl = source_q.get("passage_highlight")

        match = (state_hl == source_hl) and (wire_hl == source_hl)
        marker = "✓" if match else "✗"
        print(f"          [Q{cur_idx + 1}] state.passage_highlight={state_hl!r}")
        print(f"          [Q{cur_idx + 1}] wire.passage_highlight ={wire_hl!r}")
        print(f"          [Q{cur_idx + 1}] source(JSON/Redis)     ={source_hl!r}  {marker}")

        observed.append({
            "turn": i,
            "q_idx": cur_idx,
            "state_highlight": state_hl,
            "wire_highlight": wire_hl,
            "source_highlight": source_hl,
            "match": match,
            "payload_keys": sorted(payload.keys()),
        })

    return {
        "scenario": name,
        "observations": observed,
        "passed": all(o["match"] for o in observed) and len(observed) > 0,
    }


# ── Main ─────────────────────────────────────────────────────────────

def main():
    if not (os.getenv("OPENAI_API_KEY") or os.getenv("CEREBRAS_API_KEY")):
        print("❌ Need OPENAI_API_KEY or CEREBRAS_API_KEY in .env")
        sys.exit(1)

    print(f"\n{'='*70}")
    print(f"Stage 1 passage-highlight E2E harness — real LLM + LangGraph + Redis")
    print(f"QP ID: {MOCK_QP_ID}")
    print(f"{'='*70}")

    # Confirm preload works first — this is the cold path on a real session
    load_mock_qp()
    try:
        preloaded, total = preload_first_question(MOCK_QP_ID)
        if preloaded is None:
            print("❌ preload_first_question returned None — Redis empty?")
            sys.exit(1)
        print(f"\n[preload_first_question]")
        print(f"  total questions: {total}")
        print(f"  Q1 passage_highlight: {preloaded.get('passage_highlight')!r}")
        assert preloaded.get("passage_highlight") == MOCK_QUESTIONS[0]["passage_highlight"], (
            f"preload dropped passage_highlight! got {preloaded.get('passage_highlight')!r}"
        )
        print("  ✓ preload propagates passage_highlight correctly")

        # Run scenarios
        results = []
        for scen in SCENARIOS:
            try:
                results.append(run_scenario(scen))
            except Exception as e:
                print(f"  ✗ scenario errored: {e}")
                results.append({"scenario": scen["name"], "error": str(e), "passed": False})

        # Summary
        print(f"\n{'='*70}")
        print("SUMMARY")
        print(f"{'='*70}")
        n_pass = sum(1 for r in results if r.get("passed"))
        n_total = len(results)
        for r in results:
            marker = "✓" if r.get("passed") else "✗"
            n_obs = len(r.get("observations", []))
            print(f"  {marker} {r['scenario']}  ({n_obs} questions verified)")
            for o in r.get("observations", []):
                inline = "match" if o["match"] else f"MISMATCH (state={o['state_highlight']!r}, wire={o['wire_highlight']!r}, src={o['source_highlight']!r})"
                print(f"      Q{o['q_idx']+1}: {inline}")
        print(f"\n  {n_pass}/{n_total} scenarios passed")
        print(f"{'='*70}\n")

        sys.exit(0 if n_pass == n_total else 1)

    finally:
        cleanup_mock_qp()


if __name__ == "__main__":
    main()
