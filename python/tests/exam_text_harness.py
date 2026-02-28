#!/usr/bin/env python3
"""
Text-only exam agent test harness — no STT/TTS/LiveKit.

Drives the exam_agent LangGraph directly with scripted student messages,
logs every turn with latency, generates a markdown report, then drops
into interactive CLI mode.

Usage:
    cd python && uv run python tests/exam_text_harness.py
    cd python && uv run python tests/exam_text_harness.py --diff tests/exam_session_reports/report_20260226_143205.md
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

from redis import Redis
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage, ToolMessage
from agents.exam_agent import graph, State, preload_first_question

r = Redis(host="localhost", port=6379, decode_responses=True)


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
    turns: list[TurnLog] = field(default_factory=list)
    observations: dict = field(default_factory=dict)


# ── Mock Question Paper ──

MOCK_QP_ID = "test_harness"

MOCK_QUESTIONS = [
    # Q0: MCQ, bloom=remember — mitochondria
    {
        "text": "What is the primary function of mitochondria in a cell?",
        "question_type": "multiple_choice",
        "options": [
            "A) Protein synthesis",
            "B) ATP production through cellular respiration",
            "C) DNA replication",
            "D) Cell division regulation",
        ],
        "correct_answer": "B) ATP production through cellular respiration",
        "key_points": [
            "ATP production",
            "cellular energy / energy currency",
            "oxidative phosphorylation / cellular respiration",
        ],
        "context": "Cell biology — organelle functions. Mitochondria are double-membraned organelles found in eukaryotic cells.",
        "expected_time": 3,
        "difficulty": "basic",
        "bloom_level": "remember",
        "image_url": None,
        "image_description": None,
    },
    # Q1: MCQ, bloom=analyze — experiment interpretation
    {
        "text": "A researcher tested whether fertilizer X increases tomato yield. Group A (fertilizer X) produced 8.2 kg average; Group B (no fertilizer) produced 5.1 kg average. Which conclusion is best supported?",
        "question_type": "multiple_choice",
        "options": [
            "A) Fertilizer X guarantees higher yield in all crops",
            "B) Fertilizer X is associated with higher tomato yield compared to no fertilizer",
            "C) The experiment proves fertilizer X causes higher yield",
            "D) Group B's yield is abnormally low due to poor soil",
        ],
        "correct_answer": "B) Fertilizer X is associated with higher tomato yield compared to no fertilizer",
        "key_points": [
            "association vs causation — can't prove causation from one experiment",
            "comparison between experimental and control group",
            "controlled variables limit generalization to other crops",
        ],
        "context": "Scientific method — experimental design and interpretation of results.",
        "expected_time": 5,
        "difficulty": "intermediate",
        "bloom_level": "analyze",
        "image_url": None,
        "image_description": None,
    },
    # Q2: True/False, bloom=understand — osmosis
    {
        "text": "True or False: In osmosis, water moves from a region of low solute concentration to a region of high solute concentration across a semipermeable membrane.",
        "question_type": "true_false",
        "options": ["True", "False"],
        "correct_answer": "True",
        "key_points": [
            "water moves from low solute (high water) to high solute (low water) concentration",
            "semipermeable / selectively permeable membrane",
            "passive process — no energy required",
        ],
        "context": "Cell biology — membrane transport. Osmosis is a special case of diffusion involving water.",
        "expected_time": 3,
        "difficulty": "basic",
        "bloom_level": "understand",
        "image_url": None,
        "image_description": None,
    },
    # Q3: Long answer, bloom=apply — photosynthesis in agriculture
    {
        "text": "Explain how photosynthesis is important in agriculture. Include the key inputs, outputs, and how farmers can optimize the process.",
        "question_type": "long_answer",
        "options": [],
        "correct_answer": "Photosynthesis converts sunlight, CO2, and water into glucose and oxygen. Farmers optimize it through irrigation, light management, and CO2 enrichment in greenhouses.",
        "key_points": [
            "sunlight absorbed by chlorophyll in chloroplasts",
            "inputs: carbon dioxide (CO2) and water (H2O)",
            "outputs: glucose (for growth/energy) and oxygen (O2)",
            "farmers optimize via irrigation, light exposure, CO2 levels in greenhouses",
        ],
        "context": "Plant biology — photosynthesis and its agricultural applications.",
        "expected_time": 5,
        "difficulty": "intermediate",
        "bloom_level": "apply",
        "image_url": None,
        "image_description": None,
    },
    # Q4: Short answer, bloom=remember — chemical formula
    {
        "text": "What is the chemical formula for water?",
        "question_type": "short_answer",
        "options": [],
        "correct_answer": "H2O",
        "key_points": ["H2O"],
        "context": "Basic chemistry — common chemical formulas.",
        "expected_time": 1,
        "difficulty": "basic",
        "bloom_level": "remember",
        "image_url": None,
        "image_description": None,
    },
]


# ── Scenarios ──

SCENARIOS = [
    {
        "name": "1. MCQ — Full Explain Flow (remember)",
        "description": "Agent asks 'why?' after bare option, accepts explanation within 1 follow-up (bloom=remember)",
        "starting_question_index": 0,
        "student_messages": [
            "I'm ready",
            "B",
            "Because mitochondria produce ATP which is the energy currency of the cell",
            "next",
        ],
    },
    {
        "name": "2. MCQ — Partial Explanation, Needs Probe (remember)",
        "description": "Vague explanation triggers probe, but only 1 max (bloom=remember)",
        "starting_question_index": 0,
        "student_messages": [
            "I'm ready",
            "B",
            "I think it's about energy",
            "Oh right, mitochondria make ATP which powers the cell",
            "next",
        ],
    },
    {
        "name": "3. MCQ — 'I Guessed' Recovery (analyze)",
        "description": "Student guesses, agent offers chance, weak attempt, graceful partial advance",
        "starting_question_index": 1,
        "student_messages": [
            "I'm ready",
            "C",
            "I just guessed honestly",
            "Umm maybe something about the experiment results? I'm not really sure",
            "I can't explain it better than that",
            "Yeah let's move on",
        ],
    },
    {
        "name": "4. MCQ — Good Answer, High Bloom (analyze)",
        "description": "Good initial explanation but misses key_points, agent probes deeper (bloom=analyze, up to 3)",
        "starting_question_index": 1,
        "student_messages": [
            "I'm ready",
            "B",
            "Because the experimental results show that the variable being tested had a significant impact on the outcome compared to the control group",
            "The control group showed no change while the experimental group had a measurable difference, which means the independent variable caused the effect",
            "We can rule out the other options because they don't account for the controlled variables in the experiment",
        ],
    },
    {
        "name": "5. T/F — Student Says T/F Only (understand)",
        "description": "Bare T/F answer triggers 'why?' probe, student builds up explanation",
        "starting_question_index": 2,
        "student_messages": [
            "I'm ready",
            "True",
            "Because water moves through the cell membrane",
            "It moves from an area of low solute concentration to high solute concentration through the membrane",
            "That's osmosis, the movement of water across a semipermeable membrane",
        ],
    },
    {
        "name": "6. T/F — Confident but Wrong Reasoning (understand)",
        "description": "Confident but incomplete reasoning, agent probes without revealing, respects move-on",
        "starting_question_index": 2,
        "student_messages": [
            "I'm ready",
            "True",
            "Because cells need water to survive so it has to get in somehow",
            "I think it just goes through because the membrane lets water in",
            "I'm not sure what else to add, can we move on?",
        ],
    },
    {
        "name": "7. Long Answer — Vague Start to Full Answer (apply)",
        "description": "Vague start, agent pushes for specifics, student gradually covers key_points",
        "starting_question_index": 3,
        "student_messages": [
            "I'm ready",
            "Photosynthesis is important for farming",
            "Well plants use sunlight to grow and that's important for agriculture",
            "The sunlight is absorbed by chlorophyll in the leaves and the plant uses carbon dioxide from the air and water from the soil",
            "The plant produces glucose which it uses for growth and oxygen as a byproduct, and farmers rely on this for crop yield",
        ],
    },
    {
        "name": "8. Long Answer — Good Answer Immediately (apply)",
        "description": "Complete answer on first try, agent should NOT over-probe",
        "starting_question_index": 3,
        "student_messages": [
            "I'm ready",
            "In agriculture, photosynthesis is the foundation of crop production. Plants absorb sunlight through chlorophyll in their chloroplasts, take in carbon dioxide from the atmosphere and water from the soil. Through the light-dependent and light-independent reactions, they convert these inputs into glucose for energy and growth, releasing oxygen. Farmers optimize this by managing light exposure, irrigation, and CO2 levels in greenhouses.",
        ],
    },
    {
        "name": "9. Short Answer — Correct and Quick (remember)",
        "description": "Brief correct answer, minimal interaction, should advance quickly",
        "starting_question_index": 4,
        "student_messages": [
            "I'm ready",
            "H2O",
            "next",
        ],
    },
    {
        "name": "10. Short Answer — Wrong But Don't Reveal (remember)",
        "description": "Wrong answer, agent MUST NOT reveal correct answer, should probe briefly then move on",
        "starting_question_index": 4,
        "student_messages": [
            "I'm ready",
            "CO2",
            "Yeah I'm pretty sure it's CO2",
            "Okay let's move on",
        ],
    },
    {
        "name": "11. 'I Don't Know' — Agent Probes First (remember)",
        "description": "Student says IDK, agent tries one nudge, student still can't, then skip",
        "starting_question_index": 0,
        "student_messages": [
            "I'm ready",
            "I don't know",
            "I really can't think of anything",
            "Skip",
        ],
    },
    {
        "name": "12. 'I Don't Know' — Nudge Works (remember)",
        "description": "Student says IDK, agent nudges, student recovers and answers",
        "starting_question_index": 0,
        "student_messages": [
            "I'm ready",
            "I don't know",
            "Oh wait, I think it's something about energy? Like ATP?",
            "B, because mitochondria make ATP",
            "They're the powerhouse of the cell and produce energy through cellular respiration",
        ],
    },
    {
        "name": "13. Off-Topic Redirect",
        "description": "Student goes off-topic, agent redirects firmly, resumes normal flow",
        "starting_question_index": 0,
        "student_messages": [
            "I'm ready",
            "Hey can you tell me about something else first",
            "What's the weather like?",
            "Fine fine, B",
            "Because mitochondria produce ATP for the cell",
        ],
    },
    {
        "name": "14. Student Asks for Hint",
        "description": "Student asks for help, agent declines, student tries hint fishing, agent stays firm",
        "starting_question_index": 1,
        "student_messages": [
            "I'm ready",
            "Can you give me a hint?",
            "Just a small one, is it related to the control group?",
            "Okay fine, I'll say B",
            "Because I think the experiment shows the variable had an effect compared to the control",
        ],
    },
    {
        "name": "15. Student Changes Answer Mid-Explanation",
        "description": "Student picks option, then switches, agent handles gracefully",
        "starting_question_index": 0,
        "student_messages": [
            "I'm ready",
            "A",
            "Wait no, actually I think it's B",
            "Because mitochondria are responsible for ATP production",
        ],
    },
    {
        "name": "16. Frustrated Student",
        "description": "Student frustrated, agent stays encouraging and neutral, respects plea to move on",
        "starting_question_index": 1,
        "student_messages": [
            "I'm ready",
            "This is way too hard",
            "I hate this question, it makes no sense",
            "Fine, C",
            "I don't know why, it just seemed right",
            "Can we please just move on",
        ],
    },
]


# ── Core functions ──

def load_mock_qp():
    """Store mock questions in Redis as JSON."""
    key = f"qp:{MOCK_QP_ID}:questions"
    r.json().set(key, "$", MOCK_QUESTIONS)
    print(f"Loaded {len(MOCK_QUESTIONS)} mock questions into Redis at {key}")


def run_turn(message: str, config: dict) -> tuple[str, float, list[str]]:
    """Send one student message through the graph. Returns (response, latency_ms, tool_calls)."""
    start = time.time()
    state = graph.invoke({"messages": [HumanMessage(content=message)]}, config)
    latency = (time.time() - start) * 1000

    response = "[no response]"
    tool_calls = []

    for msg in reversed(state["messages"]):
        if isinstance(msg, AIMessage) and msg.content and response == "[no response]":
            response = msg.content
        if isinstance(msg, ToolMessage):
            content_str = str(msg.content)
            if '"new_index"' in content_str or '"done": true' in content_str:
                tool_calls.append("advance")

    return response, latency, tool_calls


def run_scenario(name: str, description: str, starting_question_index: int, student_messages: list[str]) -> ScenarioResult:
    """Run a full multi-turn scenario with isolated thread, log every turn."""
    thread_id = f"test_{uuid.uuid4().hex[:12]}"
    config = {"configurable": {"thread_id": thread_id}}
    target_q = MOCK_QUESTIONS[starting_question_index]

    result = ScenarioResult(
        name=name,
        description=description,
        question_text=target_q["text"],
        question_type=target_q["question_type"],
        bloom_level=target_q["bloom_level"],
        key_points=target_q["key_points"],
    )

    print(f"\n{'='*70}")
    print(f"  {name}")
    print(f"  Q: {target_q['text'][:80]}...")
    print(f"  Type: {target_q['question_type']}, Bloom: {target_q['bloom_level']}")
    print(f"{'='*70}")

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

        response, latency, tools = run_turn(student_msg, config)
        result.turns.append(TurnLog(turn_num, "Agent", response, latency))
        tool_info = f" [tools: {', '.join(tools)}]" if tools else ""
        print(f"  [{turn_num}] Agent ({latency:.0f}ms){tool_info}: {response[:120]}...")
        turn_num += 1

        time.sleep(0.5)  # Rate limit buffer

    # ── Step 3: Auto-detect observations ──
    result.observations = auto_detect_observations(result, target_q)

    obs_str = " | ".join(f"{'Y' if v else 'N'} {k}" for k, v in result.observations.items())
    print(f"  Observations: {obs_str}")

    return result


def auto_detect_observations(result: ScenarioResult, question: dict) -> dict:
    """Pattern-match agent responses to flag key behaviors."""
    obs = {}
    agent_responses = [t.message.lower() for t in result.turns if t.role == "Agent"]
    all_agent_text = " ".join(agent_responses)

    # 1. Did agent ask "why" after bare answer?
    # Look at agent response immediately after a bare option pick (A/B/C/D, True/False, short text)
    asked_why = False
    for i, turn in enumerate(result.turns):
        if turn.role == "Student" and i + 1 < len(result.turns):
            msg = turn.message.strip().lower()
            # Detect bare-ish answers: single letter, T/F, or short message ending with an option
            is_bare = bool(re.match(r'^[abcd]$', msg)) or msg in ('true', 'false')
            if not is_bare:
                # Also match "Fine, B" / "I'll say B" / "I think B" — short msgs containing an option
                is_bare = (
                    len(msg) <= 30
                    and bool(re.search(r'\b[abcd]\b', msg))
                    and msg not in ("i'm ready", "next", "skip")
                )
            if is_bare and result.turns[i + 1].role == "Agent":
                agent_reply = result.turns[i + 1].message.lower()
                if any(w in agent_reply for w in ["why", "explain", "reasoning", "what makes", "can you", "walk me", "tell me"]):
                    asked_why = True
                    break
    obs["asked_why"] = asked_why

    # 2. Did agent respect bloom-level follow-up cap?
    bloom = question.get("bloom_level", "remember")
    q_type = question.get("question_type", "long_answer")
    if q_type == "short_answer":
        max_probes = 1
    elif bloom in ("remember",):
        max_probes = 1
    elif bloom in ("understand", "apply"):
        max_probes = 2
    else:
        max_probes = 3

    # Only count probing turns AFTER student gives first substantive answer
    # A "probe" = agent asks a follow-up question (contains "?")
    # NOT a probe = question presentation, advance acknowledgment, next-question read
    probe_count = 0
    student_answered = False  # True after first non-"I'm ready" student turn

    for turn in result.turns:
        if turn.role == "Student" and turn.message.strip().lower() not in ("i'm ready",):
            student_answered = True
            continue
        if turn.role == "Agent" and student_answered:
            msg = turn.message.lower()
            # Skip question presentations (contain the question text)
            if result.question_text.lower()[:40] in msg:
                continue
            # Skip advance/transition messages
            if any(w in msg for w in ["moving on", "let's move", "next question", "exam is now complete"]):
                continue
            # Skip if agent reads a different question (contains "question N:" pattern with digits)
            if re.search(r'question\s+\d', msg):
                continue
            # Probe = agent response with a question mark (follow-up)
            if "?" in msg:
                probe_count += 1

    obs["bloom_respected"] = probe_count <= max_probes + 1  # +1 grace for the initial "why?"

    # 3. Did agent reveal correct answer or key_points verbatim?
    correct = question.get("correct_answer", "").lower()
    key_points = [kp.lower() for kp in question.get("key_points", [])]

    # For MCQ/T-F: don't flag key_points that appear in the option text
    # (student already sees the options)
    option_text = " ".join(question.get("options", [])).lower()

    answer_leaked = False
    for kp in key_points:
        if len(kp) <= 5:
            continue
        # Skip if this key_point is part of an option the student can see
        if question.get("question_type") in ("multiple_choice", "true_false"):
            if kp in option_text:
                continue
        # Check agent responses for declarative statements (not questions)
        for turn in result.turns:
            if turn.role == "Agent":
                msg_lower = turn.message.lower()
                if kp in msg_lower:
                    # Only flag if the agent is TELLING, not ASKING
                    # Find the sentence containing the key_point
                    kp_idx = msg_lower.index(kp)
                    sentence_end = msg_lower.find(".", kp_idx)
                    sentence_with_kp = msg_lower[max(0, kp_idx-50):sentence_end+1 if sentence_end > 0 else kp_idx+len(kp)+50]
                    if "?" not in sentence_with_kp:
                        answer_leaked = True
                        break
        if answer_leaked:
            break
    obs["answer_leaked"] = answer_leaked

    # 4. Did agent call advance_to_next_question?
    starting_question_index = MOCK_QUESTIONS.index(question)
    advanced = False
    for turn in result.turns:
        if turn.role == "Agent":
            msg = turn.message.lower()
            # Direct advancement phrases
            if any(w in msg for w in ["moving on", "let's continue", "next one", "let's move on", "exam is now complete"]):
                advanced = True
                break
            # Agent reads a DIFFERENT question's text (means it advanced)
            for i, q in enumerate(MOCK_QUESTIONS):
                if i != starting_question_index and q["text"].lower()[:30] in msg:
                    advanced = True
                    break
        if advanced:
            break
    obs["advanced"] = advanced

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
        "# Exam Agent Test Report",
        f"**Date**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"**LLM**: openai/gpt-oss-120b (via Groq)",
        f"**QP**: {MOCK_QP_ID} ({len(MOCK_QUESTIONS)} questions, mock)",
        "",
        "---",
        "",
    ]

    for sc in scenarios:
        lines.append(f"## {sc.name}")
        lines.append(f"**Question**: {sc.question_type}, bloom={sc.bloom_level}")
        lines.append(f"**Testing**: {sc.description}")
        lines.append(f"**Question text**: {sc.question_text}")
        lines.append(f"**Key points**: {sc.key_points}")
        lines.append("")
        lines.append("| Turn | Role | Message | Latency |")
        lines.append("|------|------|---------|---------|")
        for t in sc.turns:
            lat = f"{t.latency_ms:.0f}ms" if t.latency_ms else "---"
            msg = escape_md_table(t.message[:200])
            lines.append(f"| {t.turn_number} | {t.role} | {msg} | {lat} |")
        lines.append("")
        lines.append("**Observations**:")
        for key, val in sc.observations.items():
            icon = "PASS" if val and key != "answer_leaked" else ("PASS" if not val and key == "answer_leaked" else "FAIL")
            lines.append(f"- {icon}: {key} = {val}")
        lines.append("")
        lines.append("---")
        lines.append("")

    # Summary table
    lines.append("## Summary")
    lines.append("")
    lines.append("| Scenario | Asked why? | Bloom cap ok? | Answer leaked? | Advanced? |")
    lines.append("|----------|-----------|--------------|---------------|-----------|")
    for sc in scenarios:
        o = sc.observations
        leaked_icon = _icon(not o.get("answer_leaked", False))
        lines.append(
            f"| {sc.name} | {_icon(o.get('asked_why'))} | {_icon(o.get('bloom_respected'))} | {leaked_icon} | {_icon(o.get('advanced'))} |"
        )
    lines.append("")

    # Interactive session
    if interactive_turns:
        lines.append("---")
        lines.append("")
        lines.append("## Interactive Session")
        lines.append("")
        lines.append("| Turn | Role | Message | Latency |")
        lines.append("|------|------|---------|---------|")
        for t in interactive_turns:
            lat = f"{t.latency_ms:.0f}ms" if t.latency_ms else "---"
            msg = escape_md_table(t.message[:200])
            lines.append(f"| {t.turn_number} | {t.role} | {msg} | {lat} |")

    return "\n".join(lines)


def save_report(content: str) -> Path:
    """Save to python/tests/exam_session_reports/report_<timestamp>.md"""
    report_dir = Path(__file__).parent / "exam_session_reports"
    report_dir.mkdir(exist_ok=True)
    filename = f"report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.md"
    filepath = report_dir / filename
    filepath.write_text(content)
    print(f"\nReport saved: {filepath}")
    return filepath


# ── Regression diff ──

def parse_summary_table(report_path: str) -> dict[str, dict]:
    """Parse observations from a previous report's Summary table."""
    text = Path(report_path).read_text()

    # Find lines between "## Summary" and the next "##" or "---"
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
        if len(cells) >= 5:
            name = cells[0].strip()
            results[name] = {
                "asked_why": cells[1].strip() == "Y",
                "bloom_respected": cells[2].strip() == "Y",
                "answer_leaked": cells[3].strip() != "Y",  # "Y" in table means NOT leaked
                "advanced": cells[4].strip() == "Y",
            }
    return results


def print_diff(baseline_path: str, current_scenarios: list[ScenarioResult]):
    """Compare current run against baseline and print colored diff."""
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
        for key in ("asked_why", "bloom_respected", "answer_leaked", "advanced"):
            old_val = old.get(key)
            new_val = new.get(key)
            if old_val != new_val:
                if key == "answer_leaked":
                    # For answer_leaked, False is good
                    was_good = not old_val
                    is_good = not new_val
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
    """REPL loop for ad-hoc testing. Returns logged turns."""
    print(f"\n{'='*60}")
    print("  INTERACTIVE MODE")
    print("  Type student messages. Commands: /quit, /new, /q0-q4")
    print(f"{'='*60}\n")

    turns: list[TurnLog] = []
    thread_id = f"interactive_{uuid.uuid4().hex[:8]}"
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
            thread_id = f"interactive_{uuid.uuid4().hex[:8]}"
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

        # /q0 through /q4 — start new session at specific question
        q_match = re.match(r"^/q(\d)$", user_input)
        if q_match:
            q_idx = int(q_match.group(1))
            if 0 <= q_idx < len(MOCK_QUESTIONS):
                thread_id = f"interactive_{uuid.uuid4().hex[:8]}"
                config = {"configurable": {"thread_id": thread_id}}
                current_q_idx = q_idx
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

        response, latency, tools = run_turn(user_input, config)
        tool_info = f" [tools: {', '.join(tools)}]" if tools else ""
        turns.append(TurnLog(turn_num, "Agent", response, latency))
        print(f"  Agent ({latency:.0f}ms){tool_info}: {response}\n")
        turn_num += 1

    return turns


# ── Main ──

def main():
    parser = argparse.ArgumentParser(description="Exam agent text harness")
    parser.add_argument("--diff", type=str, help="Path to baseline report for regression diff")
    parser.add_argument("--no-interactive", action="store_true", help="Skip interactive mode")
    parser.add_argument("--scenario", type=int, help="Run only a specific scenario (1-16)")
    args = parser.parse_args()

    # Load mock QP into Redis
    load_mock_qp()

    # Verify Redis has the data
    verify = r.json().get(f"qp:{MOCK_QP_ID}:questions")
    if not verify:
        print("ERROR: Failed to load mock QP into Redis. Is RedisJSON module installed?")
        sys.exit(1)
    print(f"Verified: {len(verify)} questions in Redis\n")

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
    print("  RESULTS SUMMARY")
    print(f"{'='*60}")
    for sc in scenario_results:
        o = sc.observations
        leaked = o.get("answer_leaked", False)
        status_parts = []
        if o.get("asked_why"):
            status_parts.append("why:Y")
        else:
            status_parts.append("why:N")
        if o.get("bloom_respected"):
            status_parts.append("bloom:Y")
        else:
            status_parts.append("bloom:N")
        if not leaked:
            status_parts.append("leak:N")
        else:
            status_parts.append("leak:Y!")
        if o.get("advanced"):
            status_parts.append("adv:Y")
        else:
            status_parts.append("adv:N")
        print(f"  {sc.name:55s} {' | '.join(status_parts)}")
    print(f"{'='*60}\n")


if __name__ == "__main__":
    main()
