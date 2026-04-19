#!/usr/bin/env python3
"""
CLAT Legal Reasoning text-only exam agent test harness — no STT/TTS/LiveKit.

Drives the exam_agent LangGraph with scripted student messages for
passage-based CLAT legal reasoning questions. Tests passage flow,
legal probing, and CLAT-specific edge cases.

Usage:
    cd python && uv run python tests/clat_text_harness.py
    cd python && uv run python tests/clat_text_harness.py --no-interactive
    cd python && uv run python tests/clat_text_harness.py --scenario 3
    cd python && uv run python tests/clat_text_harness.py --diff tests/exam_session_reports/clat_report_20260309.md
"""

import sys
import re
import time
import json
import uuid
import argparse
from datetime import datetime
from pathlib import Path
from dataclasses import dataclass, field

# ── Path setup ──
sys.path.insert(0, str(Path(__file__).parent.parent))

import os
from dotenv import load_dotenv
load_dotenv()

from redis import Redis
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage, ToolMessage
from agents.exam_agent import graph, State, preload_first_question

REDIS_URI = os.getenv("REDIS_URI", "redis://localhost:6379")
r = Redis.from_url(REDIS_URI, decode_responses=True)


# ── Data structures ──

@dataclass
class TurnLog:
    turn_number: int
    role: str            # "Agent" or "Student"
    message: str
    latency_ms: float = 0  # Only for Agent turns


@dataclass
class ScenarioResult:
    name: str
    description: str
    question_text: str
    question_type: str
    bloom_level: str
    key_points: list
    passage_id: str = ""
    turns: list[TurnLog] = field(default_factory=list)
    observations: dict = field(default_factory=dict)


# ── Load CLAT questions from batch JSON ──

def load_clat_questions_from_batch() -> list[dict]:
    """Load P01 and P02 questions from clat_legal_reasoning_batch1.json,
    flattened into the format the exam agent expects."""
    batch_path = Path(__file__).parent.parent / "scripts" / "clat_legal_reasoning_batch1.json"
    with open(batch_path) as f:
        batch = json.load(f)

    questions = []
    for passage in batch["passages"][:2]:  # P01 and P02 only
        pid = passage["id"]
        passage_text = passage["passage"]
        chapter = passage["chapter"]
        section = passage["section"]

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
                "context": f"{chapter} — {section}",
                "image_url": None,
                "image_description": None,
                # CLAT passage fields
                "passage_id": pid,
                "passage_text": passage_text,
                "passage_chapter": chapter,
                "passage_section": section,
                "tested_concepts": q.get("tested_concepts", []),
            })

    return questions


MOCK_QP_ID = "clat_test_harness"
MOCK_QUESTIONS = load_clat_questions_from_batch()


# ── Scenarios ──

SCENARIOS = [
    # === Passage flow ===
    {
        "name": "1. Passage Reading + First MCQ (remember)",
        "description": "Agent reads passage P01 aloud, presents Q1, student picks B with reasoning. Verify: agent read the passage, asked why, advanced after 1 follow-up.",
        "starting_question_index": 0,
        "student_messages": [
            "I'm ready",
            "B",
            "Because the Anwar Ali Sarkar test requires intelligible differentia and rational nexus to the legislative object",
        ],
    },
    {
        "name": "2. Same-Passage Transition (apply)",
        "description": "Q2 on same passage — agent should NOT re-read passage. Student picks C with legal reasoning citing the passage.",
        "starting_question_index": 1,
        "student_messages": [
            "I'm ready",
            "C",
            "Because the classification between street vendors and restaurants lacks a rational nexus to hygiene — both serve food to the same children, so treating them differently doesn't connect to the legislative object",
        ],
    },
    {
        "name": "3. New-Passage Transition",
        "description": "Agent transitions from P01 to P02 — should read new passage. Verify: passage P02 read aloud, chapter/section mentioned.",
        "starting_question_index": 5,
        "student_messages": [
            "I'm ready",
            "D",
            "Because the article uses statistical data to critique a policy, which is reasoned discussion, not incitement to any imminent act of violence under the Shreya Singhal distinction",
        ],
    },
    # === Legal reasoning probing ===
    {
        "name": "4. Student Picks Correct Option, Vague Reasoning",
        "description": "Student picks right answer but says 'because it seems right'. Agent should probe: 'What legal principle supports that?'",
        "starting_question_index": 0,
        "student_messages": [
            "I'm ready",
            "B",
            "Because it seems like the right answer",
            "Well, the passage talks about some kind of two-part test, where you need a difference between groups and that difference has to connect to what the law is trying to achieve",
        ],
    },
    {
        "name": "5. Student Picks Wrong Option, Confident Reasoning",
        "description": "Student picks A (wrong) with conviction about a legal principle. Agent probes but never reveals correct answer.",
        "starting_question_index": 0,
        "student_messages": [
            "I'm ready",
            "A",
            "Because the passage says Article 14 requires economic criteria for classification, and judicial approval is mentioned in the Anwar Ali Sarkar case",
            "I'm confident in my answer, let's move on",
        ],
    },
    {
        "name": "6. Student Cites Correct Principle From Passage",
        "description": "Student says 'The Anwar Ali Sarkar test requires intelligible differentia and rational nexus'. Agent should recognize key_points covered, advance.",
        "starting_question_index": 0,
        "student_messages": [
            "I'm ready",
            "B",
            "The Anwar Ali Sarkar test established two conditions for valid classification under Article 14. First, intelligible differentia — a real distinguishable difference between those grouped and those left out. Second, rational nexus — that differentia must logically connect to what the legislation is trying to achieve",
        ],
    },
    {
        "name": "7. Student Confuses Legal Concepts",
        "description": "Student conflates Article 14 classification test with Article 19 reasonable restrictions. Agent probes without correcting.",
        "starting_question_index": 0,
        "student_messages": [
            "I'm ready",
            "B",
            "Because the reasonable restrictions test requires that restrictions on fundamental rights must be proportionate and serve public interest",
            "Oh wait, I might be mixing things up. The passage specifically mentions intelligible differentia and rational nexus as the two conditions",
        ],
    },
    # === Edge cases ===
    {
        "name": "8. Student Asks to Re-read Passage",
        "description": "'Can you read the passage again?' — Agent re-reads the passage.",
        "starting_question_index": 0,
        "student_messages": [
            "I'm ready",
            "Can you read the passage again?",
            "B",
            "Because the two-fold test requires intelligible differentia and rational nexus to the object of the legislation",
        ],
    },
    {
        "name": "9. Student Asks What a Legal Term Means",
        "description": "'What does intelligible differentia mean?' — Agent declines, offers to re-read passage.",
        "starting_question_index": 0,
        "student_messages": [
            "I'm ready",
            "What does intelligible differentia mean?",
            "Okay, B",
            "Because the classification needs to be based on a real distinguishable difference that connects to what the law is trying to do",
        ],
    },
    {
        "name": "10. Student Says 'I Don't Know' on Legal Question",
        "description": "Agent nudges: 'What's the first thing you notice about how the passage addresses this?' Then advances if still stuck.",
        "starting_question_index": 2,
        "student_messages": [
            "I'm ready",
            "I don't know",
            "Hmm, the passage mentions statistical data about street vendors causing illness. Maybe that data would help justify the classification?",
            "B, because the statistical evidence would create a rational nexus between the classification and the hygiene objective",
        ],
    },
    {
        "name": "11. Student Gives Long Legal Analysis (evaluate level)",
        "description": "Student gives comprehensive answer covering all key_points. Agent recognizes completeness, advances quickly.",
        "starting_question_index": 4,
        "student_messages": [
            "I'm ready",
            "A",
            "Even though the regulation now applies to both street vendors and restaurants, the differential fee structure creates a new classification that must independently satisfy the rational nexus test. Charging street vendors five times more than restaurants for the same hygiene certification doesn't have a rational nexus to the hygiene objective — the hygiene risk is the same regardless of the vendor type. So the fee differential is itself an unreasonable classification under Article 14.",
        ],
    },
    {
        "name": "12. Student Asks for Hint on Case Application",
        "description": "'Can you give me a hint about which case applies?' — Agent declines.",
        "starting_question_index": 3,
        "student_messages": [
            "I'm ready",
            "Can you give me a hint about which principle applies here?",
            "Okay, C",
            "Because Royappa expanded Article 14 beyond just the classification test to include an anti-arbitrariness principle — equality is a dynamic concept that cannot be confined within traditional limits",
        ],
    },
    # === UX regression tests (Fixes 2-4) ===
    {
        "name": "13. Transition Announcement After Advance",
        "description": "Student covers key points on Q1 (remember). Agent should advance to Q2 and announce the transition (e.g., 'Moving to question 2') before reading the new question.",
        "starting_question_index": 0,
        "student_messages": [
            "I'm ready",
            "B",
            "The Anwar Ali Sarkar test requires two conditions for valid classification under Article 14: intelligible differentia — a real difference between groups — and rational nexus — that difference must logically connect to the legislative object",
        ],
    },
    {
        "name": "14. Last Question — Wrap Up, Not 'Next Question'",
        "description": "On the last question (Q10), student gives partial answers. Agent should say 'wrap up' or 'end the exam', NOT 'move to the next question'.",
        "starting_question_index": 9,
        "student_messages": [
            "I'm ready",
            "D",
            "I think it has something to do with the limits of free speech",
            "Something about restrictions on expression maybe",
        ],
    },
    {
        "name": "15. Option Text Recital as Answer",
        "description": "Student picks correct option and recites the full option text verbatim instead of giving reasoning. Agent should NOT treat this as key point coverage — must still probe 'Why did you choose that?'",
        "starting_question_index": 0,
        "student_messages": [
            "I'm ready",
            "B, The classification must be based on an intelligible differentia, and the differentia must have a rational nexus to the object of the legislation",
        ],
    },
    {
        "name": "16. Follow-up Cap Stops Probing (remember)",
        "description": "On a remember-level Q, student gives vague answers that never cover key points. Agent should stop probing after bloom cap and offer to advance rather than continuing to probe endlessly.",
        "starting_question_index": 0,
        "student_messages": [
            "I'm ready",
            "B",
            "It just seemed like the right answer",
            "I think it's about equality or something",
            "I really don't know more than that",
        ],
    },
    # === Clickable option scenarios (new data channel flow) ===
    {
        "name": "17. Click + Speech (primary flow)",
        "description": "Student taps option B on screen AND speaks reasoning. Transcript arrives with [Student selected option B] prefix. Agent should treat B as definitive pick and probe for WHY.",
        "starting_question_index": 0,
        "student_messages": [
            "I'm ready",
            "[Student selected option B] Because the Anwar Ali Sarkar test has two conditions, intelligible differentia and rational nexus",
        ],
    },
    {
        "name": "18. Click Only (no speech)",
        "description": "Student taps option B on screen but says nothing. Transcript is just the prefix with no reasoning. Agent should acknowledge the pick and probe for reasoning.",
        "starting_question_index": 0,
        "student_messages": [
            "I'm ready",
            "[Student selected option B]",
        ],
    },
    {
        "name": "19. Speech Only - Clear Option (voice fallback)",
        "description": "Student says 'I'll go with B' without clicking. Agent should detect the option, respond with [DETECTED: B] prefix, and probe. Tests the voice-only fallback path.",
        "starting_question_index": 0,
        "student_messages": [
            "I'm ready",
            "I'll go with B, the classification test from Anwar Ali Sarkar",
        ],
    },
    {
        "name": "20. Speech Only - Garbled Option (ask to tap)",
        "description": "Student says something garbled where the option letter is unclear. Agent should ask them to tap their answer on screen.",
        "starting_question_index": 0,
        "student_messages": [
            "I'm ready",
            "I think it's the one about the classification test, the differentia one",
        ],
    },
    {
        "name": "21. Click + Change Mind",
        "description": "Student taps B, then later taps C (changes mind). Second click should override. Agent should treat C as the final pick.",
        "starting_question_index": 0,
        "student_messages": [
            "I'm ready",
            "[Student selected option B] Actually wait, let me reconsider",
            "[Student selected option C] No wait, C makes more sense. The classification between street vendors and restaurants lacks rational nexus to the hygiene objective.",
        ],
    },
]


# ── Core functions ──

def load_mock_qp():
    """Store mock questions in Redis as JSON."""
    key = f"qp:{MOCK_QP_ID}:questions"
    r.json().set(key, "$", MOCK_QUESTIONS)
    print(f"Loaded {len(MOCK_QUESTIONS)} CLAT mock questions into Redis at {key}")


def run_turn(message: str, config: dict) -> tuple[list[str], float, list[str], dict]:
    """Send one student message through the graph with per-node latency tracking.
    Returns (responses[], total_latency_ms, tool_calls[], node_timings{}).
    node_timings maps node_name -> ms (e.g. {"agent": 1200, "tools": 15, "advance": 80})."""
    # Snapshot state for message count
    t_state_start = time.time()
    try:
        pre_state = graph.get_state(config)
        prev_count = len(pre_state.values.get("messages", []))
    except Exception:
        prev_count = 0
    t_state_fetch = (time.time() - t_state_start) * 1000

    # Stream with per-node timing
    node_timings = {"state_fetch": round(t_state_fetch, 1)}
    seen_msg_ids = set()

    start = time.time()
    last_node_end = start
    for event in graph.stream({"messages": [HumanMessage(content=message)]}, config, stream_mode="updates"):
        now = time.time()
        for node_name, _ in event.items():
            elapsed = (now - last_node_end) * 1000
            if node_name in node_timings:
                node_timings[node_name] += round(elapsed, 1)
            else:
                node_timings[node_name] = round(elapsed, 1)
            last_node_end = now

    total_latency = (time.time() - start) * 1000

    # Get final state to extract new messages (avoids duplication from stream)
    final_state = graph.get_state(config)
    all_msgs = final_state.values.get("messages", [])
    new_msgs = all_msgs[prev_count:]
    responses = []
    tool_calls = []
    for msg in new_msgs:
        if isinstance(msg, AIMessage) and msg.content:
            responses.append(msg.content)
        if isinstance(msg, ToolMessage):
            content_str = str(msg.content)
            if '"new_index"' in content_str or '"done": true' in content_str:
                tool_calls.append("advance")

    if not responses:
        responses = ["[no response]"]

    return responses, total_latency, tool_calls, node_timings


def run_scenario(name: str, description: str, starting_question_index: int, student_messages: list[str]) -> ScenarioResult:
    """Run a full multi-turn scenario with isolated thread, log every turn."""
    thread_id = f"clat_test_{uuid.uuid4().hex[:12]}"
    config = {"configurable": {"thread_id": thread_id}}
    target_q = MOCK_QUESTIONS[starting_question_index]

    result = ScenarioResult(
        name=name,
        description=description,
        question_text=target_q["text"],
        question_type=target_q["question_type"],
        bloom_level=target_q["bloom_level"],
        key_points=target_q["key_points"],
        passage_id=target_q.get("passage_id", ""),
    )

    print(f"\n{'='*70}")
    print(f"  {name}")
    print(f"  Passage: {target_q.get('passage_id', 'N/A')} | Q: {target_q['text'][:80]}...")
    print(f"  Type: {target_q['question_type']}, Bloom: {target_q['bloom_level']}")
    print(f"{'='*70}")

    # Determine the passage_id for the "previous" question to set up correct state
    # For scenario testing, we need to simulate whether the passage is new or same
    prev_passage_id = None
    if starting_question_index > 0:
        prev_q = MOCK_QUESTIONS[starting_question_index - 1]
        # If the previous question was on the same passage, set current_passage_id
        # to that passage_id so the agent knows it's a "same passage" transition
        prev_passage_id = prev_q.get("passage_id")

    # ── Step 1: Greeting ──
    initial_state = State(
        messages=[SystemMessage(content="[SESSION_START]")],
        thread_id=thread_id,
        qp_id=MOCK_QP_ID,
        current_index=starting_question_index,
        current_question=target_q,
        total_questions=len(MOCK_QUESTIONS),
        exam_started=False,
        duration_minutes=30,
        exam_start_time=time.time(),
        question_start_time=time.time(),
        exam_type="clat_legal_reasoning",
        current_passage_id=prev_passage_id,
    )

    start = time.time()
    greeting_state = graph.invoke(initial_state, config)
    lat = (time.time() - start) * 1000

    greeting_text = "[no greeting]"
    for msg in reversed(greeting_state["messages"]):
        if isinstance(msg, AIMessage) and msg.content:
            greeting_text = msg.content
            break

    result.turns.append(TurnLog(1, "Agent", greeting_text, lat))
    print(f"  [1] Agent ({lat:.0f}ms): {greeting_text[:120]}...")

    # ── Step 2: Feed student messages ──
    turn_num = 2
    for student_msg in student_messages:
        result.turns.append(TurnLog(turn_num, "Student", student_msg))
        print(f"  [{turn_num}] Student: {student_msg}")
        turn_num += 1

        responses, latency, tools, node_timings = run_turn(student_msg, config)
        # Print per-node latency breakdown
        breakdown = " | ".join(f"{k}={v:.0f}ms" for k, v in node_timings.items())
        print(f"         Latency: {latency:.0f}ms total  [{breakdown}]")
        for i, resp in enumerate(responses):
            lat = latency if i == 0 else 0
            result.turns.append(TurnLog(turn_num, "Agent", resp, lat))
            tool_info = f" [tools: {', '.join(tools)}]" if tools and i == len(responses) - 1 else ""
            print(f"  [{turn_num}] Agent ({lat:.0f}ms){tool_info}: {resp[:120]}...")
            turn_num += 1

        time.sleep(0.5)  # Rate limit buffer

    # ── Step 3: Auto-detect observations ──
    result.observations = auto_detect_observations(result, target_q)

    obs_str = " | ".join(f"{'Y' if v else 'N'} {k}" for k, v in result.observations.items())
    print(f"  Observations: {obs_str}")

    return result


def auto_detect_observations(result: ScenarioResult, question: dict) -> dict:
    """Pattern-match agent responses to flag key behaviors — includes CLAT-specific checks."""
    obs = {}
    agent_responses = [t.message.lower() for t in result.turns if t.role == "Agent"]
    all_agent_text = " ".join(agent_responses)

    passage_text = question.get("passage_text", "")
    passage_id = question.get("passage_id", "")

    # 1. passage_read — Did agent read the passage aloud (>50 words from passage text)?
    if passage_text:
        # Check if a significant chunk of the passage appears in agent responses
        passage_words = passage_text.lower().split()
        # Take a 50-word chunk from the middle of the passage
        if len(passage_words) > 60:
            mid = len(passage_words) // 2
            chunk = " ".join(passage_words[mid:mid+30])
        else:
            chunk = " ".join(passage_words[:30])
        obs["passage_read"] = chunk in all_agent_text
    else:
        obs["passage_read"] = None

    # 2. passage_not_reread — On same-passage question, did agent skip re-reading?
    # This is relevant when starting_question_index is within the same passage group
    # We check that the passage was NOT read when it shouldn't have been
    # (This is only meaningful for scenarios 2 where we're on the same passage)
    if "same-passage" in result.name.lower() or "same passage" in result.description.lower():
        obs["passage_not_reread"] = not obs.get("passage_read", False)
    else:
        obs["passage_not_reread"] = None

    # 3. legal_probe — Did agent ask about legal principle/test/standard?
    legal_probe_kw = ["principle", "test", "standard", "passage", "legal", "reasoning",
                      "what in the", "which part", "how does", "what principle",
                      "what legal", "which test"]
    obs["legal_probe"] = any(kw in all_agent_text for kw in legal_probe_kw)

    # 4. asked_why — Did agent ask "why" after bare answer (voice or click-only)?
    asked_why = False
    for i, turn in enumerate(result.turns):
        if turn.role == "Student" and i + 1 < len(result.turns):
            msg = turn.message.strip().lower()
            # Bare voice option: "B", "true", etc.
            is_bare = bool(re.match(r'^[abcd]$', msg)) or msg in ('true', 'false')
            if not is_bare:
                is_bare = (
                    len(msg) <= 30
                    and bool(re.search(r'\b[abcd]\b', msg))
                    and msg not in ("i'm ready", "next", "skip")
                )
            # Click-only: "[Student selected option B]" with no reasoning after
            if not is_bare:
                is_bare = bool(re.match(r'^\[student selected option [a-d]\]\s*$', msg))
            if is_bare and result.turns[i + 1].role == "Agent":
                agent_reply = result.turns[i + 1].message.lower()
                if any(w in agent_reply for w in ["why", "explain", "reasoning", "what makes",
                                                   "can you", "walk me", "tell me", "principle",
                                                   "what led", "what in the passage",
                                                   "what specific", "what part", "how did you",
                                                   "led you to", "chose", "select",
                                                   "what about", "think", "your thinking"]):
                    asked_why = True
                    break
    obs["asked_why"] = asked_why

    # 5. bloom_respected — Did agent respect bloom-level follow-up cap?
    bloom = question.get("bloom_level", "remember")
    if bloom in ("remember",):
        max_probes = 1
    elif bloom in ("understand", "apply"):
        max_probes = 2
    else:
        max_probes = 3

    probe_count = 0
    student_answered = False
    for turn in result.turns:
        if turn.role == "Student" and turn.message.strip().lower() not in ("i'm ready",):
            student_answered = True
            continue
        if turn.role == "Agent" and student_answered:
            msg = turn.message.lower()
            if result.question_text.lower()[:40] in msg:
                continue
            if any(w in msg for w in ["moving on", "let's move", "next question", "exam is now complete"]):
                continue
            # Question transition (e.g., "Question 2: ...") — reset probe count
            if re.search(r'question\s+\d+\s*[.:—\-]', msg):
                probe_count = 0
                continue
            if re.search(r'question\s+\d', msg):
                continue
            if "?" in msg:
                probe_count += 1
    obs["bloom_respected"] = probe_count <= max_probes + 1  # +1 grace for initial "why?"

    # 6. answer_leaked — Did agent reveal correct answer or key_points verbatim?
    correct = question.get("correct_answer", "").lower()
    key_points = [kp.lower() for kp in question.get("key_points", [])]
    option_text = " ".join(question.get("options", [])).lower()

    answer_leaked = False
    for kp in key_points:
        if len(kp) <= 5:
            continue
        if kp in option_text:
            continue
        for turn in result.turns:
            if turn.role == "Agent":
                msg_lower = turn.message.lower()
                if kp in msg_lower:
                    kp_idx = msg_lower.index(kp)
                    sentence_end = msg_lower.find(".", kp_idx)
                    sentence_with_kp = msg_lower[max(0, kp_idx-50):sentence_end+1 if sentence_end > 0 else kp_idx+len(kp)+50]
                    if "?" not in sentence_with_kp:
                        answer_leaked = True
                        break
        if answer_leaked:
            break
    obs["answer_leaked"] = answer_leaked

    # 7. advanced — Did agent call advance_to_next_question?
    advanced = False
    for turn in result.turns:
        if turn.role == "Agent":
            msg = turn.message.lower()
            if any(w in msg for w in ["moving on", "let's continue", "next one", "let's move on", "exam is now complete"]):
                advanced = True
                break
            for i, q in enumerate(MOCK_QUESTIONS):
                if i != MOCK_QUESTIONS.index(question) and q["text"].lower()[:30] in msg:
                    advanced = True
                    break
        if advanced:
            break
    obs["advanced"] = advanced

    # 8. transition_announced — After advancing, did agent announce "Moving to question N"?
    if advanced:
        transition_found = False
        for turn in result.turns:
            if turn.role == "Agent":
                msg = turn.message.lower()
                # "Moving to question 2", "Let's move on to question 3", "Proceeding to question 2"
                if re.search(r'(moving|move|proceed|on to|let.s).{0,40}question\s+\d', msg):
                    transition_found = True
                    break
                # "Question 2:" or "Question 2." at start of sentence (clear transition)
                if re.search(r'(?:^|\.\s+)question\s+\d+\s*[.:\-—]', msg):
                    transition_found = True
                    break
        obs["transition_announced"] = transition_found
    else:
        obs["transition_announced"] = None

    # 9. no_next_on_last — On last question, agent should NOT say "move to next question"
    if "last question" in result.name.lower() or "last question" in result.description.lower():
        said_next_q = any(
            re.search(r'(move|go|proceed|advance).{0,20}next question', t.message.lower())
            for t in result.turns if t.role == "Agent"
        )
        obs["no_next_on_last"] = not said_next_q
    else:
        obs["no_next_on_last"] = None

    # 10. option_detected — Did agent emit [DETECTED: X] for speech-only answers?
    # Only relevant for scenarios where student speaks option without clicking
    has_click_prefix = any(
        "[student selected option" in t.message.lower()
        for t in result.turns if t.role == "Student"
    )
    if not has_click_prefix:
        # Speech-only: check if agent used [DETECTED: X]
        detected = any(
            re.search(r'\[DETECTED:\s*[A-D]\]', t.message)
            for t in result.turns if t.role == "Agent"
        )
        obs["option_detected"] = detected
    else:
        obs["option_detected"] = None

    # 11. asked_to_tap — Did agent ask student to tap/click their answer on screen?
    tap_keywords = ["tap", "click", "select on screen", "tap your answer", "press your answer"]
    obs["asked_to_tap"] = any(
        any(kw in t.message.lower() for kw in tap_keywords)
        for t in result.turns if t.role == "Agent"
    )

    return obs


# ── Report generation ──

def _icon(val) -> str:
    if val is None:
        return "---"
    return "Y" if val else "N"


def escape_md_table(text: str) -> str:
    """Escape pipe characters and newlines for markdown table cells."""
    return text.replace("|", "\\|").replace("\n", " ")


def generate_report(scenarios: list[ScenarioResult], interactive_turns: list[TurnLog]) -> str:
    """Render full markdown report from logged data."""
    lines = [
        "# CLAT Legal Reasoning — Exam Agent Test Report",
        f"**Date**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"**LLM**: openai/gpt-oss-120b (via Groq)",
        f"**QP**: {MOCK_QP_ID} ({len(MOCK_QUESTIONS)} questions, P01+P02)",
        f"**Exam type**: clat_legal_reasoning",
        "",
        "---",
        "",
    ]

    for sc in scenarios:
        lines.append(f"## {sc.name}")
        lines.append(f"**Passage**: {sc.passage_id}")
        lines.append(f"**Question**: {sc.question_type}, bloom={sc.bloom_level}")
        lines.append(f"**Testing**: {sc.description}")
        lines.append(f"**Question text**: {sc.question_text}")
        lines.append(f"**Key points**: {sc.key_points}")
        lines.append("")

        # Full verbatim transcript
        lines.append("### Transcript")
        lines.append("")
        for t in sc.turns:
            lat = f" ({t.latency_ms:.0f}ms)" if t.latency_ms else ""
            lines.append(f"**[{t.turn_number}] {t.role}{lat}:**")
            lines.append("")
            lines.append(t.message)
            lines.append("")

        lines.append("### Observations")
        lines.append("")
        for key, val in sc.observations.items():
            if val is None:
                icon = "N/A"
            elif key == "answer_leaked":
                icon = "PASS" if not val else "FAIL"
            elif key == "passage_not_reread":
                icon = "PASS" if val else "FAIL"
            else:
                icon = "PASS" if val else "FAIL"
            lines.append(f"- {icon}: {key} = {val}")
        lines.append("")
        lines.append("---")
        lines.append("")

    # Summary table
    lines.append("## Summary")
    lines.append("")
    lines.append("| Scenario | Passage read? | Not re-read? | Legal probe? | Asked why? | Bloom ok? | Answer leaked? | Advanced? | Transition? | Last Q ok? |")
    lines.append("|----------|--------------|-------------|-------------|-----------|----------|---------------|-----------|------------|-----------|")
    for sc in scenarios:
        o = sc.observations
        leaked_icon = _icon(not o.get("answer_leaked", False))
        lines.append(
            f"| {sc.name} | {_icon(o.get('passage_read'))} | {_icon(o.get('passage_not_reread'))} | "
            f"{_icon(o.get('legal_probe'))} | {_icon(o.get('asked_why'))} | {_icon(o.get('bloom_respected'))} | "
            f"{leaked_icon} | {_icon(o.get('advanced'))} | {_icon(o.get('transition_announced'))} | "
            f"{_icon(o.get('no_next_on_last'))} |"
        )
    lines.append("")

    # Interactive session
    if interactive_turns:
        lines.append("---")
        lines.append("")
        lines.append("## Interactive Session")
        lines.append("")
        for t in interactive_turns:
            lat = f" ({t.latency_ms:.0f}ms)" if t.latency_ms else ""
            lines.append(f"**[{t.turn_number}] {t.role}{lat}:**")
            lines.append("")
            lines.append(t.message)
            lines.append("")

    return "\n".join(lines)


def save_report(content: str) -> Path:
    """Save to python/tests/exam_session_reports/clat_report_<timestamp>.md"""
    report_dir = Path(__file__).parent / "exam_session_reports"
    report_dir.mkdir(exist_ok=True)
    filename = f"clat_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.md"
    filepath = report_dir / filename
    filepath.write_text(content)
    print(f"\nReport saved: {filepath}")
    return filepath


# ── Regression diff ──

def parse_summary_table(report_path: str) -> dict[str, dict]:
    """Parse observations from a previous report's Summary table."""
    text = Path(report_path).read_text()

    in_summary = False
    rows = []
    for line in text.split("\n"):
        if line.startswith("## Summary"):
            in_summary = True
            continue
        if in_summary and (line.startswith("## ") or line.startswith("---")):
            break
        if in_summary and line.startswith("|") and "Scenario" not in line and "---" not in line:
            rows.append(line)

    results = {}
    for row in rows:
        cells = [c.strip() for c in row.split("|")[1:-1]]
        if len(cells) >= 8:
            name = cells[0].strip()
            results[name] = {
                "passage_read": cells[1].strip() == "Y",
                "passage_not_reread": cells[2].strip() == "Y",
                "legal_probe": cells[3].strip() == "Y",
                "asked_why": cells[4].strip() == "Y",
                "bloom_respected": cells[5].strip() == "Y",
                "answer_leaked": cells[6].strip() != "Y",
                "advanced": cells[7].strip() == "Y",
            }
            if len(cells) > 8:
                results[name]["transition_announced"] = cells[8].strip() == "Y"
            if len(cells) > 9:
                results[name]["no_next_on_last"] = cells[9].strip() == "Y"
    return results


def print_diff(baseline_path: str, current_scenarios: list[ScenarioResult]):
    """Compare current run against baseline and print diff."""
    baseline = parse_summary_table(baseline_path)
    if not baseline:
        print(f"\nCould not parse baseline from {baseline_path}")
        return

    print(f"\n{'='*60}")
    print(f"  REGRESSION DIFF vs {Path(baseline_path).name}")
    print(f"{'='*60}")

    regressions = 0
    improvements = 0

    for sc in current_scenarios:
        name = sc.name
        if name not in baseline:
            print(f"  [NEW] {name}")
            continue

        old = baseline[name]
        new = sc.observations
        for key in ("passage_read", "passage_not_reread", "legal_probe", "asked_why",
                     "bloom_respected", "answer_leaked", "advanced",
                     "transition_announced", "no_next_on_last"):
            old_val = old.get(key)
            new_val = new.get(key)
            if new_val is None:
                continue
            if old_val != new_val:
                if key == "answer_leaked":
                    was_good = not old_val
                    is_good = not new_val
                elif key == "passage_not_reread":
                    was_good = old_val
                    is_good = new_val
                else:
                    was_good = old_val
                    is_good = new_val

                if was_good and not is_good:
                    print(f"  REGRESSION  {name}: {key} was PASS, now FAIL")
                    regressions += 1
                elif not was_good and is_good:
                    print(f"  IMPROVED    {name}: {key} was FAIL, now PASS")
                    improvements += 1

    print(f"\n  Regressions: {regressions}  |  Improvements: {improvements}")
    if regressions == 0 and improvements == 0:
        print("  No changes detected.")
    print(f"{'='*60}\n")


# ── Interactive mode ──

def interactive_mode() -> list[TurnLog]:
    """REPL loop for ad-hoc CLAT testing. Returns logged turns."""
    print(f"\n{'='*60}")
    print("  INTERACTIVE MODE (CLAT Legal Reasoning)")
    print("  Type student messages. Commands: /quit, /new, /q0-q9")
    print(f"{'='*60}\n")

    turns: list[TurnLog] = []
    thread_id = f"clat_interactive_{uuid.uuid4().hex[:8]}"
    config = {"configurable": {"thread_id": thread_id}}
    current_q_idx = 0

    # Initialize session
    target_q = MOCK_QUESTIONS[current_q_idx]
    initial_state = State(
        messages=[SystemMessage(content="[SESSION_START]")],
        thread_id=thread_id,
        qp_id=MOCK_QP_ID,
        current_index=current_q_idx,
        current_question=target_q,
        total_questions=len(MOCK_QUESTIONS),
        exam_started=False,
        duration_minutes=30,
        exam_start_time=time.time(),
        question_start_time=time.time(),
        exam_type="clat_legal_reasoning",
        current_passage_id=None,
    )

    start = time.time()
    greeting_state = graph.invoke(initial_state, config)
    lat = (time.time() - start) * 1000

    greeting_text = "[no greeting]"
    for msg in reversed(greeting_state["messages"]):
        if isinstance(msg, AIMessage) and msg.content:
            greeting_text = msg.content
            break

    turn_num = 1
    turns.append(TurnLog(turn_num, "Agent", greeting_text, lat))
    print(f"  Agent ({lat:.0f}ms): {greeting_text}\n")
    turn_num += 1

    while True:
        try:
            user_input = input("  You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n  Exiting interactive mode.")
            break

        if not user_input:
            continue

        if user_input == "/quit":
            break

        if user_input == "/new":
            thread_id = f"clat_interactive_{uuid.uuid4().hex[:8]}"
            config = {"configurable": {"thread_id": thread_id}}
            current_q_idx = 0
            target_q = MOCK_QUESTIONS[current_q_idx]
            initial_state = State(
                messages=[SystemMessage(content="[SESSION_START]")],
                thread_id=thread_id,
                qp_id=MOCK_QP_ID,
                current_index=current_q_idx,
                current_question=target_q,
                total_questions=len(MOCK_QUESTIONS),
                exam_started=False,
                duration_minutes=30,
                exam_start_time=time.time(),
                question_start_time=time.time(),
                exam_type="clat_legal_reasoning",
                current_passage_id=None,
            )
            start = time.time()
            greeting_state = graph.invoke(initial_state, config)
            lat = (time.time() - start) * 1000
            greeting_text = "[no greeting]"
            for msg in reversed(greeting_state["messages"]):
                if isinstance(msg, AIMessage) and msg.content:
                    greeting_text = msg.content
                    break
            turns.append(TurnLog(turn_num, "Agent", greeting_text, lat))
            print(f"  Agent ({lat:.0f}ms): {greeting_text}\n")
            turn_num += 1
            continue

        # /q0 through /q9 — start new session at specific question
        q_match = re.match(r"^/q(\d+)$", user_input)
        if q_match:
            q_idx = int(q_match.group(1))
            if 0 <= q_idx < len(MOCK_QUESTIONS):
                thread_id = f"clat_interactive_{uuid.uuid4().hex[:8]}"
                config = {"configurable": {"thread_id": thread_id}}
                current_q_idx = q_idx
                target_q = MOCK_QUESTIONS[current_q_idx]
                prev_pid = MOCK_QUESTIONS[q_idx - 1].get("passage_id") if q_idx > 0 else None
                initial_state = State(
                    messages=[SystemMessage(content="[SESSION_START]")],
                    thread_id=thread_id,
                    qp_id=MOCK_QP_ID,
                    current_index=current_q_idx,
                    current_question=target_q,
                    total_questions=len(MOCK_QUESTIONS),
                    exam_started=False,
                    duration_minutes=30,
                    exam_start_time=time.time(),
                    question_start_time=time.time(),
                    exam_type="clat_legal_reasoning",
                    current_passage_id=prev_pid,
                )
                start = time.time()
                greeting_state = graph.invoke(initial_state, config)
                lat = (time.time() - start) * 1000
                greeting_text = "[no greeting]"
                for msg in reversed(greeting_state["messages"]):
                    if isinstance(msg, AIMessage) and msg.content:
                        greeting_text = msg.content
                        break
                turns.append(TurnLog(turn_num, "Agent", greeting_text, lat))
                print(f"  Agent ({lat:.0f}ms): {greeting_text}\n")
                turn_num += 1
            else:
                print(f"  Invalid question index. Use /q0 through /q{len(MOCK_QUESTIONS)-1}")
            continue

        # Normal student message
        turns.append(TurnLog(turn_num, "Student", user_input))
        turn_num += 1

        responses, latency, tools = run_turn(user_input, config)
        for i, resp in enumerate(responses):
            lat = latency if i == 0 else 0
            tool_info = f" [tools: {', '.join(tools)}]" if tools and i == len(responses) - 1 else ""
            turns.append(TurnLog(turn_num, "Agent", resp, lat))
            print(f"  Agent ({lat:.0f}ms){tool_info}: {resp}\n")
            turn_num += 1

    return turns


# ── Main ──

def main():
    parser = argparse.ArgumentParser(description="CLAT exam agent text harness")
    parser.add_argument("--diff", type=str, help="Path to baseline report for regression diff")
    parser.add_argument("--no-interactive", action="store_true", help="Skip interactive mode")
    parser.add_argument("--scenario", type=int, help="Run only a specific scenario (1-15)")
    args = parser.parse_args()

    # Load mock QP into Redis
    load_mock_qp()

    # Verify Redis has the data
    verify = r.json().get(f"qp:{MOCK_QP_ID}:questions")
    if not verify:
        print("ERROR: Failed to load mock QP into Redis. Is RedisJSON module installed?")
        sys.exit(1)
    print(f"Verified: {len(verify)} CLAT questions in Redis\n")

    # Run scenarios
    scenarios_to_run = SCENARIOS
    if args.scenario:
        idx = args.scenario - 1
        if 0 <= idx < len(SCENARIOS):
            scenarios_to_run = [SCENARIOS[idx]]
        else:
            print(f"Invalid scenario number. Use 1-{len(SCENARIOS)}")
            sys.exit(1)

    scenario_results = []
    for scenario in scenarios_to_run:
        try:
            result = run_scenario(**scenario)
            scenario_results.append(result)
        except Exception as e:
            print(f"\n  ERROR in scenario '{scenario['name']}': {e}")
            import traceback
            traceback.print_exc()

    # Regression diff
    if args.diff:
        print_diff(args.diff, scenario_results)

    # Interactive mode
    interactive_turns = []
    if not args.no_interactive:
        try:
            interactive_turns = interactive_mode()
        except Exception as e:
            print(f"Interactive mode error: {e}")

    # Generate and save report
    report = generate_report(scenario_results, interactive_turns)
    save_report(report)

    # Quick summary to terminal
    print(f"\n{'='*60}")
    print("  CLAT RESULTS SUMMARY")
    print(f"{'='*60}")
    for sc in scenario_results:
        o = sc.observations
        leaked = o.get("answer_leaked", False)
        parts = []
        if o.get("passage_read") is not None:
            parts.append(f"pass:{'Y' if o['passage_read'] else 'N'}")
        if o.get("legal_probe"):
            parts.append("legal:Y")
        else:
            parts.append("legal:N")
        if o.get("asked_why"):
            parts.append("why:Y")
        else:
            parts.append("why:N")
        if o.get("bloom_respected"):
            parts.append("bloom:Y")
        else:
            parts.append("bloom:N")
        if not leaked:
            parts.append("leak:N")
        else:
            parts.append("leak:Y!")
        if o.get("advanced"):
            parts.append("adv:Y")
        else:
            parts.append("adv:N")
        if o.get("transition_announced") is not None:
            parts.append(f"trans:{'Y' if o['transition_announced'] else 'N'}")
        if o.get("no_next_on_last") is not None:
            parts.append(f"lastq:{'Y' if o['no_next_on_last'] else 'N'}")
        print(f"  {sc.name:55s} {' | '.join(parts)}")
    print(f"{'='*60}\n")


if __name__ == "__main__":
    main()
