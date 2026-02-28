#!/usr/bin/env python3
"""
Full continuous 10-question exam session test — single thread, scripted student.

Drives the exam_agent LangGraph with streaming to observe:
- Summarization triggers (context management)
- Tool call patterns per question
- Latency across a growing conversation
- Exam completion flow (cleanup node)

LangSmith traces auto-appear in `voxam-exam-agent` project.

Usage:
    cd python && uv run python tests/exam_full_session.py --no-interactive
    cd python && uv run python tests/exam_full_session.py
"""

import sys
import time
import uuid
import argparse
from datetime import datetime
from pathlib import Path
from dataclasses import dataclass, field

# ── Path setup ──
sys.path.insert(0, str(Path(__file__).parent.parent))

from redis import Redis
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage, ToolMessage
from agents.exam_agent import graph, State

r = Redis(host="localhost", port=6379, decode_responses=True)


# ── Data structures ──

@dataclass
class TurnLog:
    turn_number: int
    role: str                     # "Agent" or "Student"
    message: str
    latency_ms: float = 0
    tool_calls: list[str] = field(default_factory=list)
    question_index: int = -1
    message_count: int = 0
    summarization_triggered: bool = False


@dataclass
class QuestionSummary:
    index: int
    question_type: str
    bloom_level: str
    student_behavior: str
    num_turns: int = 0
    tools_used: list[str] = field(default_factory=list)
    summarization_triggered: bool = False
    entry_message_count: int = 0
    exit_message_count: int = 0


@dataclass
class SessionMetrics:
    total_turns: int = 0
    total_duration_s: float = 0
    agent_latencies: list[float] = field(default_factory=list)
    summarization_events: list[dict] = field(default_factory=list)
    question_summaries: list[QuestionSummary] = field(default_factory=list)
    exam_completed: bool = False
    questions_traversed: int = 0


# ── Mock Question Paper (10 questions) ──

MOCK_QP_ID = "full_session_test"

MOCK_QUESTIONS = [
    # Q0: MCQ, remember, Biology (ATP/mitochondria)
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
        "context": "Cell biology — organelle functions.",
        "expected_time": 3,
        "difficulty": "basic",
        "bloom_level": "remember",
        "image_url": None,
        "image_description": None,
    },
    # Q1: MCQ, understand, Chemistry (pH/acids)
    {
        "text": "Which of the following best explains why a solution with pH 3 is acidic?",
        "question_type": "multiple_choice",
        "options": [
            "A) It has a high concentration of hydroxide ions",
            "B) It has a high concentration of hydrogen ions",
            "C) It is neutral because pH 3 is close to 7",
            "D) It has more dissolved salts than water",
        ],
        "correct_answer": "B) It has a high concentration of hydrogen ions",
        "key_points": [
            "hydrogen ions (H+) determine acidity",
            "low pH means high H+ concentration",
            "pH scale: below 7 is acidic, above 7 is basic",
        ],
        "context": "Chemistry — acids, bases, and the pH scale.",
        "expected_time": 4,
        "difficulty": "intermediate",
        "bloom_level": "understand",
        "image_url": None,
        "image_description": None,
    },
    # Q2: T/F, remember, Physics (speed of light)
    {
        "text": "True or False: The speed of light in a vacuum is approximately 3 times 10 to the power 8 meters per second.",
        "question_type": "true_false",
        "options": ["True", "False"],
        "correct_answer": "True",
        "key_points": [
            "speed of light is approximately 3 times 10 to the 8 m/s",
            "fastest speed possible in the universe",
        ],
        "context": "Physics — fundamental constants.",
        "expected_time": 2,
        "difficulty": "basic",
        "bloom_level": "remember",
        "image_url": None,
        "image_description": None,
    },
    # Q3: Long answer, apply, Env science (water cycle)
    {
        "text": "Describe the main stages of the water cycle and explain how human activities like deforestation can disrupt it.",
        "question_type": "long_answer",
        "options": [],
        "correct_answer": "The water cycle involves evaporation, condensation, precipitation, and collection. Deforestation reduces transpiration and increases surface runoff.",
        "key_points": [
            "evaporation from water bodies",
            "condensation forming clouds",
            "precipitation (rain, snow)",
            "collection in rivers, lakes, groundwater",
            "deforestation reduces transpiration and disrupts local water patterns",
        ],
        "context": "Environmental science — the hydrological cycle and human impact.",
        "expected_time": 5,
        "difficulty": "intermediate",
        "bloom_level": "apply",
        "image_url": None,
        "image_description": None,
    },
    # Q4: MCQ, analyze, History (Industrial Revolution)
    {
        "text": "Which factor was most significant in driving the Industrial Revolution in Britain?",
        "question_type": "multiple_choice",
        "options": [
            "A) Abundant farmland for agriculture",
            "B) Access to coal and iron ore resources",
            "C) A warm climate suitable for year-round work",
            "D) Isolation from European trade routes",
        ],
        "correct_answer": "B) Access to coal and iron ore resources",
        "key_points": [
            "coal as energy source for steam engines",
            "iron ore for manufacturing and construction",
            "natural resources enabled mechanization",
            "compare significance against other factors",
        ],
        "context": "History — causes of the Industrial Revolution in 18th-century Britain.",
        "expected_time": 5,
        "difficulty": "intermediate",
        "bloom_level": "analyze",
        "image_url": None,
        "image_description": None,
    },
    # Q5: Short answer, remember, Geography (longest river)
    {
        "text": "What is the longest river in the world?",
        "question_type": "short_answer",
        "options": [],
        "correct_answer": "The Nile River",
        "key_points": ["Nile River"],
        "context": "Geography — world rivers.",
        "expected_time": 1,
        "difficulty": "basic",
        "bloom_level": "remember",
        "image_url": None,
        "image_description": None,
    },
    # Q6: T/F, understand, Chemistry (noble gases)
    {
        "text": "True or False: Noble gases are generally unreactive because they have a full outer electron shell.",
        "question_type": "true_false",
        "options": ["True", "False"],
        "correct_answer": "True",
        "key_points": [
            "full outer electron shell / stable electron configuration",
            "no tendency to gain, lose, or share electrons",
            "examples: helium, neon, argon",
        ],
        "context": "Chemistry — periodic table, group 18 elements.",
        "expected_time": 3,
        "difficulty": "intermediate",
        "bloom_level": "understand",
        "image_url": None,
        "image_description": None,
    },
    # Q7: Long answer, evaluate, Physics/Env (renewable energy)
    {
        "text": "Evaluate the advantages and limitations of renewable energy sources compared to fossil fuels for meeting global energy demands.",
        "question_type": "long_answer",
        "options": [],
        "correct_answer": "Renewable energy reduces emissions but faces intermittency, storage, and infrastructure challenges.",
        "key_points": [
            "reduced greenhouse gas emissions",
            "intermittency of solar and wind",
            "energy storage challenges (batteries)",
            "infrastructure and grid modernization costs",
            "fossil fuel reliability vs environmental damage",
        ],
        "context": "Physics/Environmental science — energy sources and sustainability.",
        "expected_time": 6,
        "difficulty": "advanced",
        "bloom_level": "evaluate",
        "image_url": None,
        "image_description": None,
    },
    # Q8: MCQ, analyze, Biology (natural selection)
    {
        "text": "In a population of beetles, green beetles are eaten by birds more often than brown beetles. Over many generations, what is most likely to happen?",
        "question_type": "multiple_choice",
        "options": [
            "A) All beetles will eventually become green",
            "B) The proportion of brown beetles will increase",
            "C) Birds will stop eating beetles entirely",
            "D) Beetles will grow larger to avoid predation",
        ],
        "correct_answer": "B) The proportion of brown beetles will increase",
        "key_points": [
            "natural selection favors traits that improve survival",
            "brown beetles survive more and reproduce more",
            "selective pressure from predation",
            "population-level change over generations",
        ],
        "context": "Biology — evolution and natural selection.",
        "expected_time": 5,
        "difficulty": "intermediate",
        "bloom_level": "analyze",
        "image_url": None,
        "image_description": None,
    },
    # Q9: Long answer, apply, Geography (tectonic plates)
    {
        "text": "Explain how the movement of tectonic plates causes earthquakes and volcanic activity, and give an example of a region affected by this.",
        "question_type": "long_answer",
        "options": [],
        "correct_answer": "Tectonic plates move due to convection currents. At boundaries, they cause earthquakes and volcanic activity. Example: Pacific Ring of Fire.",
        "key_points": [
            "convection currents in the mantle drive plate movement",
            "convergent, divergent, and transform boundaries",
            "earthquakes from plate friction and sudden energy release",
            "volcanic activity at subduction zones and rift zones",
            "example: Pacific Ring of Fire",
        ],
        "context": "Geography — plate tectonics.",
        "expected_time": 5,
        "difficulty": "intermediate",
        "bloom_level": "apply",
        "image_url": None,
        "image_description": None,
    },
]


# ── Student Script (per question) ──

STUDENT_SCRIPT = [
    # Q0: MCQ remember Biology — Correct with explanation
    [
        "B",
        "Because mitochondria produce ATP through cellular respiration. ATP is the main energy currency of the cell, powering everything from muscle contraction to protein synthesis.",
    ],
    # Q1: MCQ understand Chemistry — Partial, needs probing
    [
        "B",
        "Well, acids make things acidic I think",
        "Oh right, acids release hydrogen ions, H plus, into solution. The more hydrogen ions present, the lower the pH. So a pH of 3 means there's a high concentration of H+ ions, making it acidic.",
    ],
    # Q2: T/F remember Physics — Quick correct
    [
        "True",
        "The speed of light in a vacuum is approximately 3 times 10 to the 8 meters per second. It's the universal speed limit.",
    ],
    # Q3: Long answer apply Env science — Gradual buildup
    [
        "The water cycle is how water moves around the Earth",
        "It starts with evaporation from oceans and lakes, then the water vapor rises and condenses into clouds. Then it falls back as precipitation like rain or snow.",
        "The water collects in rivers, lakes, and groundwater. Deforestation disrupts this because trees contribute to transpiration, and without them there's more surface runoff and less moisture returning to the atmosphere.",
    ],
    # Q4: MCQ analyze History — "I don't know" → nudge → partial
    [
        "I don't know",
        "Hmm maybe something about resources? Like coal?",
        "B",
        "Because coal powered the steam engines and iron was needed for building machines and railways. Those resources were what made industrialization possible.",
        "next",
    ],
    # Q5: Short answer remember Geography — Quick one-shot
    [
        "The Nile River",
    ],
    # Q6: T/F understand Chemistry — Wrong reasoning, move on
    [
        "True",
        "Because noble gases are too heavy to react with anything",
        "I'm not sure what else to say about it, can we move on?",
    ],
    # Q7: Long answer evaluate Physics/Env — Comprehensive answer
    [
        "Renewable energy sources like solar and wind produce significantly fewer greenhouse gas emissions compared to fossil fuels, which is their main advantage for combating climate change. However, they face the challenge of intermittency since the sun doesn't always shine and wind doesn't always blow. Energy storage through batteries is improving but still expensive and limited in scale. There are also major infrastructure costs to modernize the grid. Fossil fuels remain reliable for baseload power but their environmental damage through carbon emissions and pollution makes them unsustainable long-term.",
    ],
    # Q8: MCQ analyze Biology — Asks for hint, then answers
    [
        "Can you give me a hint?",
        "B",
        "Because the brown beetles survive more since birds eat the green ones. Over generations, the brown beetles reproduce more and pass on their coloring, so natural selection increases the proportion of brown beetles in the population.",
    ],
    # Q9: Long answer apply Geography — Asks time remaining, then answers
    [
        "How much time do I have left?",
        "Tectonic plates sit on the semi-fluid asthenosphere and move due to convection currents in the mantle. At convergent boundaries, plates collide and one can subduct under another, creating volcanic activity. At divergent boundaries, plates pull apart and magma rises. At transform boundaries, plates slide past each other causing earthquakes from the sudden release of built-up energy. The Pacific Ring of Fire is a great example where many earthquakes and volcanoes occur along the edges of the Pacific plate.",
    ],
]

QUESTION_BEHAVIORS = [
    "Correct with explanation",
    "Partial, needs probing",
    "Quick correct",
    "Gradual buildup with probing",
    "IDK → nudge → partial",
    "Quick one-shot",
    "Wrong reasoning, move on",
    "Comprehensive, fast advance",
    "Asks hint, then answers",
    "Asks time, then answers",
]


# ── Core functions ──

def load_mock_qp():
    """Store mock questions in Redis as JSON."""
    key = f"qp:{MOCK_QP_ID}:questions"
    r.json().set(key, "$", MOCK_QUESTIONS)
    print(f"Loaded {len(MOCK_QUESTIONS)} mock questions into Redis at {key}")


def run_turn_streaming(message: str, config: dict, prev_msg_count: int = 0) -> dict:
    """
    Send one student message through the graph with streaming for observability.

    Uses graph.stream() to detect which nodes fire (especially summarization),
    then graph.get_state() to extract the final response and metadata.

    Returns dict with: response, latency_ms, tool_calls, summarization_triggered,
                       cleanup_triggered, message_count, current_index
    """
    start = time.time()
    summarization_triggered = False
    cleanup_triggered = False

    try:
        for event in graph.stream({"messages": [HumanMessage(content=message)]}, config):
            for node_name, _ in event.items():
                if node_name == "summarization":
                    summarization_triggered = True
                if node_name == "cleanup":
                    cleanup_triggered = True
    except Exception as e:
        print(f"  ERROR in stream: {e}")
        import traceback
        traceback.print_exc()
        return {
            "response": f"[ERROR: {e}]",
            "latency_ms": (time.time() - start) * 1000,
            "tool_calls": [],
            "summarization_triggered": False,
            "cleanup_triggered": False,
            "message_count": prev_msg_count,
            "current_index": -1,
        }

    latency_ms = (time.time() - start) * 1000

    # Get final state for response + metadata
    state_snapshot = graph.get_state(config)
    sv = state_snapshot.values if state_snapshot and state_snapshot.values else {}
    msgs = sv.get("messages", [])
    message_count = len(msgs)
    current_index = sv.get("current_index", 0)

    # Extract response + tool calls from NEW messages only
    new_msgs = msgs[prev_msg_count:]
    response = "[no response]"
    tool_calls = []

    for msg in new_msgs:
        if isinstance(msg, AIMessage) and msg.content:
            response = msg.content
        if isinstance(msg, AIMessage) and hasattr(msg, "tool_calls") and msg.tool_calls:
            for tc in msg.tool_calls:
                name = tc.get("name", "")
                if name and name not in tool_calls:
                    tool_calls.append(name)

    return {
        "response": response,
        "latency_ms": latency_ms,
        "tool_calls": tool_calls,
        "summarization_triggered": summarization_triggered,
        "cleanup_triggered": cleanup_triggered,
        "message_count": message_count,
        "current_index": current_index,
    }


def run_full_session(duration_minutes: int = 30) -> tuple[list[TurnLog], SessionMetrics, str]:
    """Run a complete 10-question exam session on a single thread."""
    thread_id = f"full_session_{uuid.uuid4().hex[:12]}"
    config = {"configurable": {"thread_id": thread_id}}
    session_start = time.time()

    turns: list[TurnLog] = []
    metrics = SessionMetrics()
    turn_num = 1

    print(f"\n{'='*70}")
    print(f"  FULL SESSION TEST")
    print(f"  Thread: {thread_id}")
    print(f"  QP: {MOCK_QP_ID} ({len(MOCK_QUESTIONS)} questions, {duration_minutes}min)")
    print(f"{'='*70}\n")

    # ── Greeting (invoke, no streaming needed) ──
    first_q = MOCK_QUESTIONS[0]
    initial_state = State(
        messages=[SystemMessage(content="[SESSION_START]")],
        thread_id=thread_id,
        qp_id=MOCK_QP_ID,
        current_index=0,
        current_question=first_q,
        total_questions=len(MOCK_QUESTIONS),
        exam_started=False,
        duration_minutes=duration_minutes,
        exam_start_time=time.time(),
        question_start_time=time.time(),
    )

    print("  [Greeting]")
    start = time.time()
    greeting_state = graph.invoke(initial_state, config)
    greeting_lat = (time.time() - start) * 1000

    greeting_response = "[no greeting]"
    for msg in reversed(greeting_state["messages"]):
        if isinstance(msg, AIMessage) and msg.content:
            greeting_response = msg.content
            break

    prev_msg_count = len(greeting_state["messages"])

    turns.append(TurnLog(
        turn_num, "Agent", greeting_response, greeting_lat,
        question_index=0, message_count=prev_msg_count,
    ))
    metrics.agent_latencies.append(greeting_lat)
    print(f"  [{turn_num}] Agent ({greeting_lat:.0f}ms): {greeting_response[:120]}...")
    turn_num += 1

    # ── "I'm ready" → Agent reads Q0 ──
    turns.append(TurnLog(turn_num, "Student", "I'm ready", question_index=0))
    print(f"  [{turn_num}] Student: I'm ready")
    turn_num += 1

    result = run_turn_streaming("I'm ready", config, prev_msg_count)
    prev_msg_count = result["message_count"]

    turns.append(TurnLog(
        turn_num, "Agent", result["response"], result["latency_ms"],
        result["tool_calls"], 0, result["message_count"],
        result["summarization_triggered"],
    ))
    metrics.agent_latencies.append(result["latency_ms"])
    tool_info = f" [{', '.join(result['tool_calls'])}]" if result["tool_calls"] else ""
    print(f"  [{turn_num}] Agent ({result['latency_ms']:.0f}ms){tool_info}: {result['response'][:120]}...")
    turn_num += 1

    time.sleep(0.5)

    # ── Question loop (Q0 through Q9) ──
    for q_idx in range(len(MOCK_QUESTIONS)):
        q = MOCK_QUESTIONS[q_idx]
        q_summary = QuestionSummary(
            index=q_idx,
            question_type=q["question_type"],
            bloom_level=q["bloom_level"],
            student_behavior=QUESTION_BEHAVIORS[q_idx],
            entry_message_count=prev_msg_count,
        )

        print(f"\n  --- Q{q_idx}: {q['question_type']} / {q['bloom_level']} / {QUESTION_BEHAVIORS[q_idx]} ---")

        advanced = False
        last_result = None

        for student_msg in STUDENT_SCRIPT[q_idx]:
            # Log student turn
            turns.append(TurnLog(turn_num, "Student", student_msg, question_index=q_idx))
            print(f"  [{turn_num}] Student (Q{q_idx}): {student_msg[:80]}")
            turn_num += 1

            # Run through graph with streaming
            result = run_turn_streaming(student_msg, config, prev_msg_count)
            prev_msg_count = result["message_count"]
            last_result = result

            # Log agent turn
            turns.append(TurnLog(
                turn_num, "Agent", result["response"], result["latency_ms"],
                result["tool_calls"], q_idx, result["message_count"],
                result["summarization_triggered"],
            ))

            # Update metrics
            metrics.agent_latencies.append(result["latency_ms"])
            if result["summarization_triggered"]:
                metrics.summarization_events.append({
                    "turn": turn_num,
                    "question": q_idx,
                    "message_count": result["message_count"],
                })
                q_summary.summarization_triggered = True

            for t in result["tool_calls"]:
                if t not in q_summary.tools_used:
                    q_summary.tools_used.append(t)
            q_summary.num_turns += 1

            tool_info = f" [{', '.join(result['tool_calls'])}]" if result["tool_calls"] else ""
            summ_tag = " [SUMM]" if result["summarization_triggered"] else ""
            print(f"  [{turn_num}] Agent ({result['latency_ms']:.0f}ms){tool_info}{summ_tag}: {result['response'][:120]}...")
            turn_num += 1

            # Check if agent advanced past this question
            if result["current_index"] > q_idx:
                advanced = True
                break

            # Check if exam completed (cleanup fired)
            if result["cleanup_triggered"]:
                metrics.exam_completed = True
                break

            time.sleep(0.5)

        # Fallback: if agent didn't advance after all scripted messages, send "next"
        if not advanced and not metrics.exam_completed:
            if last_result and last_result["current_index"] == q_idx:
                print(f"  [FALLBACK] Agent stuck on Q{q_idx}, sending 'next'")
                turns.append(TurnLog(turn_num, "Student", "next", question_index=q_idx))
                turn_num += 1

                result = run_turn_streaming("next", config, prev_msg_count)
                prev_msg_count = result["message_count"]

                turns.append(TurnLog(
                    turn_num, "Agent", result["response"], result["latency_ms"],
                    result["tool_calls"], q_idx, result["message_count"],
                    result["summarization_triggered"],
                ))
                metrics.agent_latencies.append(result["latency_ms"])
                q_summary.num_turns += 1
                for t in result["tool_calls"]:
                    if t not in q_summary.tools_used:
                        q_summary.tools_used.append(t)

                tool_info = f" [{', '.join(result['tool_calls'])}]" if result["tool_calls"] else ""
                print(f"  [{turn_num}] Agent ({result['latency_ms']:.0f}ms){tool_info}: {result['response'][:120]}...")
                turn_num += 1

                if result["cleanup_triggered"]:
                    metrics.exam_completed = True

                time.sleep(0.5)

        q_summary.exit_message_count = prev_msg_count
        metrics.question_summaries.append(q_summary)
        metrics.questions_traversed = q_idx + 1

        if metrics.exam_completed:
            print(f"\n  EXAM COMPLETED after Q{q_idx}")
            break

    metrics.total_turns = turn_num - 1
    metrics.total_duration_s = time.time() - session_start

    return turns, metrics, thread_id


# ── Report generation ──

def escape_md(text: str) -> str:
    """Escape pipe characters and newlines for markdown table cells."""
    return text.replace("|", "\\|").replace("\n", " ")


def compute_latency_stats(latencies: list[float]) -> dict:
    """Compute min, max, avg, p95 for a list of latencies (ms)."""
    if not latencies:
        return {"min": 0, "max": 0, "avg": 0, "p95": 0}
    s = sorted(latencies)
    p95_idx = min(int(len(s) * 0.95), len(s) - 1)
    return {
        "min": s[0],
        "max": s[-1],
        "avg": sum(s) / len(s),
        "p95": s[p95_idx],
    }


def generate_report(turns: list[TurnLog], metrics: SessionMetrics, thread_id: str) -> str:
    """Render full markdown report."""
    lines = [
        "# Full Session Exam Report",
        f"**Date**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"**LLM**: openai/gpt-oss-120b (via Groq)",
        f"**QP**: {MOCK_QP_ID} ({len(MOCK_QUESTIONS)} questions)",
        f"**Thread ID**: {thread_id}",
        f"**Total Duration**: {metrics.total_duration_s:.1f}s",
        "",
        "---",
        "",
    ]

    # ── Transcript ──
    lines.append("## Transcript")
    lines.append("")
    lines.append("| Turn | Role | Q# | Message | Latency | Tools |")
    lines.append("|------|------|----|---------|---------|-------|")
    for t in turns:
        lat = f"{t.latency_ms:.0f}ms" if t.latency_ms else "---"
        msg = escape_md(t.message[:150])
        q_str = f"Q{t.question_index}" if t.question_index >= 0 else "---"
        tools_str = ", ".join(t.tool_calls) if t.tool_calls else "---"
        summ = " [SUMM]" if t.summarization_triggered else ""
        lines.append(f"| {t.turn_number} | {t.role} | {q_str} | {msg} | {lat}{summ} | {tools_str} |")
    lines.append("")

    # ── Per-Question Summary ──
    lines.append("## Per-Question Summary")
    lines.append("")
    lines.append("| Q# | Type | Bloom | Behavior | Turns | Tools | Summarized? | Msgs In/Out |")
    lines.append("|----|------|-------|----------|-------|-------|-------------|-------------|")
    for qs in metrics.question_summaries:
        tools_str = ", ".join(qs.tools_used) if qs.tools_used else "---"
        summ = "Yes" if qs.summarization_triggered else "No"
        lines.append(
            f"| Q{qs.index} | {qs.question_type} | {qs.bloom_level} | "
            f"{qs.student_behavior} | {qs.num_turns} | {tools_str} | "
            f"{summ} | {qs.entry_message_count}/{qs.exit_message_count} |"
        )
    lines.append("")

    # ── Context Management ──
    lines.append("## Context Management")
    lines.append("")
    if metrics.summarization_events:
        lines.append("### Summarization Events")
        lines.append("")
        lines.append("| # | Turn | Question | Message Count |")
        lines.append("|---|------|----------|---------------|")
        for i, ev in enumerate(metrics.summarization_events, 1):
            lines.append(f"| {i} | {ev['turn']} | Q{ev['question']} | {ev['message_count']} |")
        lines.append("")
    else:
        lines.append("No summarization events triggered during this session.")
        lines.append("")

    lines.append("### Message Count Growth")
    lines.append("")
    lines.append("| Q# | Entry | Exit | Delta |")
    lines.append("|----|-------|------|-------|")
    for qs in metrics.question_summaries:
        delta = qs.exit_message_count - qs.entry_message_count
        lines.append(f"| Q{qs.index} | {qs.entry_message_count} | {qs.exit_message_count} | +{delta} |")
    lines.append("")

    # ── Latency Stats ──
    lines.append("## Latency Stats")
    lines.append("")
    stats = compute_latency_stats(metrics.agent_latencies)
    lines.append("### Overall")
    lines.append("")
    lines.append("| Metric | Value |")
    lines.append("|--------|-------|")
    lines.append(f"| Min | {stats['min']:.0f}ms |")
    lines.append(f"| Max | {stats['max']:.0f}ms |")
    lines.append(f"| Avg | {stats['avg']:.0f}ms |")
    lines.append(f"| P95 | {stats['p95']:.0f}ms |")
    lines.append(f"| Total agent turns | {len(metrics.agent_latencies)} |")
    lines.append("")

    # Per question-type latency
    type_latencies: dict[str, list[float]] = {}
    for t in turns:
        if t.role == "Agent" and t.latency_ms > 0 and 0 <= t.question_index < len(MOCK_QUESTIONS):
            q_type = MOCK_QUESTIONS[t.question_index]["question_type"]
            type_latencies.setdefault(q_type, []).append(t.latency_ms)

    if type_latencies:
        lines.append("### By Question Type")
        lines.append("")
        lines.append("| Type | Min | Max | Avg | Count |")
        lines.append("|------|-----|-----|-----|-------|")
        for qt, lats in sorted(type_latencies.items()):
            s = compute_latency_stats(lats)
            lines.append(f"| {qt} | {s['min']:.0f}ms | {s['max']:.0f}ms | {s['avg']:.0f}ms | {len(lats)} |")
        lines.append("")

    # ── Session Outcome ──
    lines.append("## Session Outcome")
    lines.append("")
    lines.append(f"- **Questions traversed**: {metrics.questions_traversed}/{len(MOCK_QUESTIONS)}")
    lines.append(f"- **Exam completed**: {'Yes' if metrics.exam_completed else 'No'}")
    lines.append(f"- **Total turns**: {metrics.total_turns}")
    lines.append(f"- **Total duration**: {metrics.total_duration_s:.1f}s")
    lines.append(f"- **Summarization events**: {len(metrics.summarization_events)}")
    lines.append("")

    return "\n".join(lines)


def save_report(content: str) -> Path:
    """Save to python/tests/exam_session_reports/session_<timestamp>.md"""
    report_dir = Path(__file__).parent / "exam_session_reports"
    report_dir.mkdir(exist_ok=True)
    filename = f"session_{datetime.now().strftime('%Y%m%d_%H%M%S')}.md"
    filepath = report_dir / filename
    filepath.write_text(content)
    print(f"\nReport saved: {filepath}")
    return filepath


# ── Interactive continuation ──

def interactive_mode(config: dict):
    """Continue the same session interactively after scripted portion."""
    print(f"\n{'='*60}")
    print("  INTERACTIVE MODE (continuing same session)")
    print("  Type student messages. /quit to exit.")
    print(f"{'='*60}\n")

    # Get current message count
    state_snapshot = graph.get_state(config)
    prev_msg_count = len(state_snapshot.values.get("messages", [])) if state_snapshot and state_snapshot.values else 0

    turn_num = 1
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

        turn_num += 1
        result = run_turn_streaming(user_input, config, prev_msg_count)
        prev_msg_count = result["message_count"]

        tool_info = f" [{', '.join(result['tool_calls'])}]" if result["tool_calls"] else ""
        summ_info = " [SUMMARIZED]" if result["summarization_triggered"] else ""
        print(f"  Agent ({result['latency_ms']:.0f}ms){tool_info}{summ_info}: {result['response']}\n")

        turn_num += 1


# ── Main ──

def main():
    parser = argparse.ArgumentParser(description="Full continuous exam session test")
    parser.add_argument("--no-interactive", action="store_true", help="Skip interactive mode after scripted session")
    parser.add_argument("--duration", type=int, default=30, help="Exam duration in minutes (default: 30)")
    args = parser.parse_args()

    # Load QP into Redis
    load_mock_qp()

    # Verify
    verify = r.json().get(f"qp:{MOCK_QP_ID}:questions")
    if not verify:
        print("ERROR: Failed to load mock QP into Redis. Is RedisJSON module installed?")
        sys.exit(1)
    print(f"Verified: {len(verify)} questions in Redis\n")

    # Run full session
    turns, metrics, thread_id = run_full_session(duration_minutes=args.duration)
    config = {"configurable": {"thread_id": thread_id}}

    # Interactive mode (continue same session)
    if not args.no_interactive:
        try:
            interactive_mode(config)
        except Exception as e:
            print(f"Interactive mode error: {e}")

    # Generate and save report
    report = generate_report(turns, metrics, thread_id)
    save_report(report)

    # Terminal summary
    print(f"\n{'='*70}")
    print("  SESSION SUMMARY")
    print(f"{'='*70}")
    print(f"  Thread:         {thread_id}")
    print(f"  Duration:       {metrics.total_duration_s:.1f}s")
    print(f"  Questions:      {metrics.questions_traversed}/{len(MOCK_QUESTIONS)}")
    print(f"  Completed:      {'Yes' if metrics.exam_completed else 'No'}")
    print(f"  Total turns:    {metrics.total_turns}")
    print(f"  Summarizations: {len(metrics.summarization_events)}")

    stats = compute_latency_stats(metrics.agent_latencies)
    print(f"  Latency:        avg={stats['avg']:.0f}ms  p95={stats['p95']:.0f}ms  max={stats['max']:.0f}ms")
    print()

    for qs in metrics.question_summaries:
        tools_str = ", ".join(qs.tools_used) if qs.tools_used else "---"
        summ = " [SUMM]" if qs.summarization_triggered else ""
        delta = qs.exit_message_count - qs.entry_message_count
        print(f"  Q{qs.index}: {qs.question_type:16s} {qs.bloom_level:10s} {qs.num_turns} turns  msgs +{delta:<3d} tools=[{tools_str}]{summ}")

    print(f"{'='*70}\n")


if __name__ == "__main__":
    main()
