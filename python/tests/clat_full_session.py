#!/usr/bin/env python3
"""
Full continuous 10-question CLAT Legal Reasoning exam session test.

Drives the exam_agent LangGraph with streaming, scripted student responses
across 2 passages (P01: 5 questions, P02: 5 questions). Observes:
- Passage reading and transition behavior
- Legal reasoning probing patterns
- Summarization triggers (context management)
- Tool call patterns per question
- Latency across a growing conversation
- Exam completion flow

Usage:
    cd python && uv run python tests/clat_full_session.py --no-interactive
    cd python && uv run python tests/clat_full_session.py
"""

import sys
import os
import time
import json
import uuid
import argparse
from datetime import datetime
from pathlib import Path
from dataclasses import dataclass, field

# ── Path setup ──
sys.path.insert(0, str(Path(__file__).parent.parent))

# ── Monkey-patch LLM before graph compiles ──
from dotenv import load_dotenv
load_dotenv()
from langchain_openai import ChatOpenAI as _ChatOpenAI
import agents.exam_agent as _ea
_model = os.getenv("TEST_LLM", "gpt-4.1-mini")

if _model.startswith("gemini"):
    from langchain_google_genai import ChatGoogleGenerativeAI as _ChatGemini
    _nano = _ChatGemini(model=_model, google_api_key=os.getenv("GEMINI_API_KEY"), temperature=0, max_output_tokens=2048)
else:
    _providers = {
        "gpt-4.1-mini": {"api_key": os.getenv("OPENAI_API_KEY")},
        "gpt-4.1-nano": {"api_key": os.getenv("OPENAI_API_KEY")},
        "gpt-oss-120b": {"api_key": os.getenv("CEREBRAS_API_KEY"), "base_url": "https://api.cerebras.ai/v1"},
    }
    _cfg = _providers.get(_model, _providers["gpt-4.1-mini"])
    _nano = _ChatOpenAI(model=_model, temperature=0, max_tokens=2048, **_cfg)
_ea.llm = _nano
_ea.llm_with_tools = _nano.bind_tools(_ea.tools)
_ea.EXAM_MODEL = _model
# Also override provider order so invoke_with_fallback uses the patched LLM
_ea._provider_order = [{"name": _model, "llm": _nano, "tools": _nano.bind_tools(_ea.tools)}]
from langgraph.checkpoint.memory import MemorySaver as _Mem
_ea.graph = _ea.workflow.compile(checkpointer=_Mem())

from redis import Redis
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage, ToolMessage
from agents.exam_agent import graph, State

REDIS_URI = os.getenv("REDIS_URI", "redis://localhost:6379")
r = Redis.from_url(REDIS_URI, decode_responses=True)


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
    passage_id: str = ""
    is_llm_call: bool = False     # True if this turn actually hit the LLM (not template)


@dataclass
class QuestionSummary:
    index: int
    question_type: str
    bloom_level: str
    student_behavior: str
    passage_id: str = ""
    is_new_passage: bool = False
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
    passage_transitions: list[dict] = field(default_factory=list)
    exam_completed: bool = False
    questions_traversed: int = 0


# ── Load CLAT questions from batch JSON ──

def load_clat_questions_from_batch() -> list[dict]:
    """Load P01 and P02 questions from clat_legal_reasoning_batch1.json."""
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


MOCK_QP_ID = "clat_full_session"
MOCK_QUESTIONS = load_clat_questions_from_batch()


# ── Student Script (per question) ──

STUDENT_SCRIPT = [
    # P01-Q1: remember — two-fold test
    # Behavior: Correct with brief reasoning
    [
        "B",
        "Because the Anwar Ali Sarkar test requires intelligible differentia and rational nexus to the legislative object",
    ],
    # P01-Q2: apply — Rahul's challenge
    # Behavior: Partial, needs probing
    [
        "C",
        "Because the classification between vendors and restaurants is unfair",
        "Both serve food to the same children near schools, so treating them differently doesn't connect to the hygiene objective — there's no rational nexus between the differentia and the legislative object",
    ],
    # P01-Q3: analyze — statistical data
    # Behavior: Wrong answer, then self-corrects
    [
        "D",
        "Because historical data doesn't matter under Royappa",
        "Actually wait, the statistical data would show that street vendors cause more illness, so the differentia now has a rational nexus to the hygiene objective",
        "So B would be the better answer",
    ],
    # P01-Q4: understand — Royappa expansion
    # Behavior: Quick correct
    [
        "C",
        "Royappa expanded Article 14 beyond the classification test to include an anti-arbitrariness principle, saying equality is a dynamic concept that cannot be confined within traditional limits",
    ],
    # P01-Q5: evaluate — amended regulation
    # Behavior: Comprehensive analysis
    [
        "A",
        "Even though the regulation now applies to both, the differential fee creates a new classification. Charging street vendors five times more than restaurants for the same certification doesn't have a rational nexus to hygiene — the hygiene risk is the same regardless of the vendor type. So the fee differential must independently satisfy the reasonable classification test.",
    ],
    # P02-Q1: apply — Kavita's blog (NEW PASSAGE)
    # Behavior: IDK then nudge works
    [
        "I'm not sure about this one",
        "Well, her article uses data to criticize policy — it's not calling for violence or inciting anything",
        "D, because it's reasoned discussion with statistics, not incitement to any imminent act under the Shreya Singhal distinction",
    ],
    # P02-Q2: analyze — Rangarajan test
    # Behavior: Correct with explanation
    [
        "A",
        "The Rangarajan test looks at whether a reasonable strong-minded person would be incited and whether the danger is proximate and direct, not remote or speculative",
    ],
    # P02-Q3: understand — Article 19(2) grounds
    # Behavior: Asks to re-read passage
    [
        "Can you read the passage again?",
        "B",
        "Because the government is citing public order as the ground for blocking — the other grounds like defamation, security of state, or decency don't apply to policy criticism backed by data",
    ],
    # P02-Q4: evaluate — misinterpretation argument
    # Behavior: Asks hint, then answers
    [
        "Can you give me a hint about which principle applies?",
        "Okay let me think. The Rangarajan test says you judge danger from a reasonable person's standpoint, not from the possibility that some people might misinterpret it. The government can't restrict speech just because a few readers might react badly.",
        "C",
    ],
    # P02-Q5: remember — Shreya Singhal reasoning
    # Behavior: Frustrated, skips
    [
        "I really don't understand this one",
        "No I can't think of anything",
        "Skip please",
    ],
]

QUESTION_BEHAVIORS = [
    "Correct with brief reasoning",
    "Partial, needs probing",
    "Wrong then self-corrects",
    "Quick correct",
    "Comprehensive analysis",
    "IDK then nudge works",
    "Correct with explanation",
    "Asks to re-read passage",
    "Asks hint, then answers",
    "Frustrated, skips",
]


# ── Core functions ──

def load_mock_qp():
    """Store mock questions in Redis as JSON."""
    key = f"qp:{MOCK_QP_ID}:questions"
    r.json().set(key, "$", MOCK_QUESTIONS)
    print(f"Loaded {len(MOCK_QUESTIONS)} CLAT questions into Redis at {key}")


def run_turn_streaming(message: str, config: dict, prev_msg_count: int = 0) -> dict:
    """Send one student message through the graph with streaming for observability."""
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
    """Run a complete 10-question CLAT exam session on a single thread."""
    thread_id = f"clat_session_{uuid.uuid4().hex[:12]}"
    config = {"configurable": {"thread_id": thread_id}}
    session_start = time.time()

    turns: list[TurnLog] = []
    metrics = SessionMetrics()
    turn_num = 1
    current_passage_id = None

    print(f"\n{'='*70}")
    print(f"  CLAT FULL SESSION TEST")
    print(f"  Thread: {thread_id}")
    print(f"  QP: {MOCK_QP_ID} ({len(MOCK_QUESTIONS)} questions, 2 passages, {duration_minutes}min)")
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
        exam_type="clat_legal_reasoning",
        current_passage_id=None,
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
        passage_id=first_q.get("passage_id", ""),
    ))
    metrics.agent_latencies.append(greeting_lat)
    print(f"  [{turn_num}] Agent ({greeting_lat:.0f}ms): {greeting_response[:120]}...")
    turn_num += 1

    # ── "I'm ready" → Agent reads first passage + Q0 ──
    turns.append(TurnLog(turn_num, "Student", "I'm ready", question_index=0))
    print(f"  [{turn_num}] Student: I'm ready")
    turn_num += 1

    result = run_turn_streaming("I'm ready", config, prev_msg_count)
    prev_msg_count = result["message_count"]

    turns.append(TurnLog(
        turn_num, "Agent", result["response"], result["latency_ms"],
        result["tool_calls"], 0, result["message_count"],
        result["summarization_triggered"],
        passage_id=first_q.get("passage_id", ""),
    ))
    metrics.agent_latencies.append(result["latency_ms"])
    tool_info = f" [{', '.join(result['tool_calls'])}]" if result["tool_calls"] else ""
    print(f"  [{turn_num}] Agent ({result['latency_ms']:.0f}ms){tool_info}: {result['response'][:120]}...")
    turn_num += 1

    # Track passage transition for first question
    current_passage_id = first_q.get("passage_id")
    metrics.passage_transitions.append({
        "turn": turn_num - 1,
        "question": 0,
        "from_passage": None,
        "to_passage": current_passage_id,
    })

    time.sleep(0.5)

    # ── Question loop (Q0 through Q9) ──
    for q_idx in range(len(MOCK_QUESTIONS)):
        q = MOCK_QUESTIONS[q_idx]
        q_passage_id = q.get("passage_id", "")
        is_new_passage = q_passage_id != current_passage_id

        q_summary = QuestionSummary(
            index=q_idx,
            question_type=q["question_type"],
            bloom_level=q["bloom_level"],
            student_behavior=QUESTION_BEHAVIORS[q_idx],
            passage_id=q_passage_id,
            is_new_passage=is_new_passage,
            entry_message_count=prev_msg_count,
        )

        passage_tag = f" [NEW PASSAGE: {q_passage_id}]" if is_new_passage else f" [{q_passage_id}]"
        print(f"\n  --- Q{q_idx}: {q['bloom_level']} / {QUESTION_BEHAVIORS[q_idx]}{passage_tag} ---")

        if is_new_passage:
            metrics.passage_transitions.append({
                "turn": turn_num,
                "question": q_idx,
                "from_passage": current_passage_id,
                "to_passage": q_passage_id,
            })
            current_passage_id = q_passage_id

        advanced = False
        last_result = None

        for student_msg in STUDENT_SCRIPT[q_idx]:
            # Log student turn
            turns.append(TurnLog(turn_num, "Student", student_msg, question_index=q_idx,
                                 passage_id=q_passage_id))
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
                passage_id=q_passage_id,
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
                turns.append(TurnLog(turn_num, "Student", "next", question_index=q_idx,
                                     passage_id=q_passage_id))
                turn_num += 1

                result = run_turn_streaming("next", config, prev_msg_count)
                prev_msg_count = result["message_count"]

                turns.append(TurnLog(
                    turn_num, "Agent", result["response"], result["latency_ms"],
                    result["tool_calls"], q_idx, result["message_count"],
                    result["summarization_triggered"],
                    passage_id=q_passage_id,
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
    return text.replace("|", "\\|").replace("\n", " ")


def compute_latency_stats(latencies: list[float]) -> dict:
    if not latencies:
        return {"min": 0, "max": 0, "avg": 0, "p50": 0, "p95": 0, "p99": 0}
    s = sorted(latencies)
    p50_idx = min(int(len(s) * 0.50), len(s) - 1)
    p95_idx = min(int(len(s) * 0.95), len(s) - 1)
    p99_idx = min(int(len(s) * 0.99), len(s) - 1)
    return {
        "min": s[0],
        "max": s[-1],
        "avg": sum(s) / len(s),
        "p50": s[p50_idx],
        "p95": s[p95_idx],
        "p99": s[p99_idx],
    }


def generate_report(turns: list[TurnLog], metrics: SessionMetrics, thread_id: str) -> str:
    lines = [
        "# CLAT Legal Reasoning — Full Session Report",
        f"**Date**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"**LLM**: {_ea.EXAM_MODEL} (monkey-patched)",
        f"**QP**: {MOCK_QP_ID} ({len(MOCK_QUESTIONS)} questions, 2 passages)",
        f"**Thread ID**: {thread_id}",
        f"**Total Duration**: {metrics.total_duration_s:.1f}s",
        f"**Exam type**: clat_legal_reasoning",
        "",
        "---",
        "",
    ]

    # ── Full Verbatim Transcript ──
    lines.append("## Transcript")
    lines.append("")
    current_q = -1
    for t in turns:
        if t.question_index != current_q and t.question_index >= 0:
            current_q = t.question_index
            q = MOCK_QUESTIONS[current_q] if current_q < len(MOCK_QUESTIONS) else None
            if q:
                lines.append(f"### Question {current_q + 1} — {q['bloom_level']} ({q.get('passage_id', 'N/A')})")
                lines.append("")

        lat = f" ({t.latency_ms:.0f}ms)" if t.latency_ms else ""
        tool_info = f" [tools: {', '.join(t.tool_calls)}]" if t.tool_calls else ""
        summ = " [SUMMARIZED]" if t.summarization_triggered else ""

        lines.append(f"**[{t.turn_number}] {t.role}{lat}{tool_info}{summ}:**")
        lines.append("")
        lines.append(t.message)
        lines.append("")

    # ── Per-Question Summary ──
    lines.append("## Per-Question Summary")
    lines.append("")
    lines.append("| Q# | Passage | New? | Bloom | Behavior | Turns | Tools | Summarized? | Msgs In/Out |")
    lines.append("|----|---------|------|-------|----------|-------|-------|-------------|-------------|")
    for qs in metrics.question_summaries:
        tools_str = ", ".join(qs.tools_used) if qs.tools_used else "---"
        summ = "Yes" if qs.summarization_triggered else "No"
        new_p = "NEW" if qs.is_new_passage else "same"
        lines.append(
            f"| Q{qs.index} | {qs.passage_id} | {new_p} | {qs.bloom_level} | "
            f"{qs.student_behavior} | {qs.num_turns} | {tools_str} | "
            f"{summ} | {qs.entry_message_count}/{qs.exit_message_count} |"
        )
    lines.append("")

    # ── Passage Transitions ──
    lines.append("## Passage Transitions")
    lines.append("")
    if metrics.passage_transitions:
        lines.append("| # | Turn | Question | From | To |")
        lines.append("|---|------|----------|------|----|")
        for i, pt in enumerate(metrics.passage_transitions, 1):
            lines.append(f"| {i} | {pt['turn']} | Q{pt['question']} | {pt['from_passage'] or '(start)'} | {pt['to_passage']} |")
        lines.append("")
    else:
        lines.append("No passage transitions recorded.")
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

    # Split LLM calls vs template (template turns < 50ms)
    llm_latencies = [t.latency_ms for t in turns if t.role == "Agent" and t.latency_ms >= 50]
    template_latencies = [t.latency_ms for t in turns if t.role == "Agent" and 0 < t.latency_ms < 50]

    stats_all = compute_latency_stats(metrics.agent_latencies)
    stats_llm = compute_latency_stats(llm_latencies)

    lines.append("### Overall (all agent turns)")
    lines.append("")
    lines.append("| Metric | Value |")
    lines.append("|--------|-------|")
    lines.append(f"| Min | {stats_all['min']:.0f}ms |")
    lines.append(f"| Max | {stats_all['max']:.0f}ms |")
    lines.append(f"| Avg | {stats_all['avg']:.0f}ms |")
    lines.append(f"| P50 | {stats_all['p50']:.0f}ms |")
    lines.append(f"| P95 | {stats_all['p95']:.0f}ms |")
    lines.append(f"| P99 | {stats_all['p99']:.0f}ms |")
    lines.append(f"| Total agent turns | {len(metrics.agent_latencies)} |")
    lines.append("")

    lines.append("### LLM-only turns (excludes template responses)")
    lines.append("")
    lines.append("| Metric | Value |")
    lines.append("|--------|-------|")
    lines.append(f"| Min | {stats_llm['min']:.0f}ms |")
    lines.append(f"| Max | {stats_llm['max']:.0f}ms |")
    lines.append(f"| Avg | {stats_llm['avg']:.0f}ms |")
    lines.append(f"| P50 | {stats_llm['p50']:.0f}ms |")
    lines.append(f"| P95 | {stats_llm['p95']:.0f}ms |")
    lines.append(f"| P99 | {stats_llm['p99']:.0f}ms |")
    lines.append(f"| LLM turns | {len(llm_latencies)} |")
    lines.append(f"| Template turns | {len(template_latencies)} |")
    lines.append("")

    # Per-question latency (sum of all agent turns for that question)
    q_latencies: dict[int, list[float]] = {}
    for t in turns:
        if t.role == "Agent" and t.latency_ms > 0 and t.question_index >= 0:
            q_latencies.setdefault(t.question_index, []).append(t.latency_ms)

    lines.append("### Per-Question Latency")
    lines.append("")
    lines.append("| Q# | Bloom | LLM Turns | Total Time | Avg/Turn | Max Turn |")
    lines.append("|----|-------|-----------|------------|----------|----------|")
    for q_idx in sorted(q_latencies.keys()):
        lats = q_latencies[q_idx]
        q = MOCK_QUESTIONS[q_idx] if q_idx < len(MOCK_QUESTIONS) else None
        bloom = q["bloom_level"] if q else "?"
        llm_only = [l for l in lats if l >= 50]
        total_ms = sum(lats)
        avg_ms = sum(llm_only) / len(llm_only) if llm_only else 0
        max_ms = max(lats)
        lines.append(f"| Q{q_idx} | {bloom} | {len(llm_only)} | {total_ms:.0f}ms | {avg_ms:.0f}ms | {max_ms:.0f}ms |")
    lines.append("")

    # Per-passage latency
    passage_latencies: dict[str, list[float]] = {}
    for t in turns:
        if t.role == "Agent" and t.latency_ms > 0 and t.passage_id:
            passage_latencies.setdefault(t.passage_id, []).append(t.latency_ms)

    if passage_latencies:
        lines.append("### By Passage")
        lines.append("")
        lines.append("| Passage | Min | Max | Avg | P50 | P95 | Count |")
        lines.append("|---------|-----|-----|-----|-----|-----|-------|")
        for pid, lats in sorted(passage_latencies.items()):
            s = compute_latency_stats(lats)
            lines.append(f"| {pid} | {s['min']:.0f}ms | {s['max']:.0f}ms | {s['avg']:.0f}ms | {s['p50']:.0f}ms | {s['p95']:.0f}ms | {len(lats)} |")
        lines.append("")

    # Latency distribution histogram
    lines.append("### Latency Distribution (LLM turns only)")
    lines.append("")
    if llm_latencies:
        buckets = {"<500ms": 0, "500-800ms": 0, "800-1200ms": 0, "1200-2000ms": 0, ">2000ms": 0}
        for l in llm_latencies:
            if l < 500: buckets["<500ms"] += 1
            elif l < 800: buckets["500-800ms"] += 1
            elif l < 1200: buckets["800-1200ms"] += 1
            elif l < 2000: buckets["1200-2000ms"] += 1
            else: buckets[">2000ms"] += 1
        lines.append("| Bucket | Count | % |")
        lines.append("|--------|-------|---|")
        for bucket, count in buckets.items():
            pct = count / len(llm_latencies) * 100
            lines.append(f"| {bucket} | {count} | {pct:.0f}% |")
    lines.append("")

    # ── Session Outcome ──
    lines.append("## Session Outcome")
    lines.append("")
    lines.append(f"- **Questions traversed**: {metrics.questions_traversed}/{len(MOCK_QUESTIONS)}")
    lines.append(f"- **Exam completed**: {'Yes' if metrics.exam_completed else 'No'}")
    lines.append(f"- **Total turns**: {metrics.total_turns}")
    lines.append(f"- **Total duration**: {metrics.total_duration_s:.1f}s")
    lines.append(f"- **Summarization events**: {len(metrics.summarization_events)}")
    lines.append(f"- **Passage transitions**: {len(metrics.passage_transitions)}")
    lines.append("")

    return "\n".join(lines)


def save_report(content: str) -> Path:
    report_dir = Path(__file__).parent / "exam_session_reports"
    report_dir.mkdir(exist_ok=True)
    filename = f"clat_session_{datetime.now().strftime('%Y%m%d_%H%M%S')}.md"
    filepath = report_dir / filename
    filepath.write_text(content)
    print(f"\nReport saved: {filepath}")
    return filepath


# ── Interactive continuation ──

def interactive_mode(config: dict):
    """Continue the same session interactively after scripted portion."""
    print(f"\n{'='*60}")
    print("  INTERACTIVE MODE (continuing same CLAT session)")
    print("  Type student messages. /quit to exit.")
    print(f"{'='*60}\n")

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
    parser = argparse.ArgumentParser(description="CLAT full session exam test")
    parser.add_argument("--no-interactive", action="store_true", help="Skip interactive mode")
    parser.add_argument("--duration", type=int, default=30, help="Exam duration in minutes")
    args = parser.parse_args()

    # Load QP into Redis
    load_mock_qp()

    # Verify
    verify = r.json().get(f"qp:{MOCK_QP_ID}:questions")
    if not verify:
        print("ERROR: Failed to load mock QP into Redis. Is RedisJSON module installed?")
        sys.exit(1)
    print(f"Verified: {len(verify)} CLAT questions in Redis\n")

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
    print("  CLAT SESSION SUMMARY")
    print(f"{'='*70}")
    print(f"  Thread:         {thread_id}")
    print(f"  Duration:       {metrics.total_duration_s:.1f}s")
    print(f"  Questions:      {metrics.questions_traversed}/{len(MOCK_QUESTIONS)}")
    print(f"  Completed:      {'Yes' if metrics.exam_completed else 'No'}")
    print(f"  Total turns:    {metrics.total_turns}")
    print(f"  Summarizations: {len(metrics.summarization_events)}")
    print(f"  Passages:       {len(metrics.passage_transitions)} transitions")

    stats = compute_latency_stats(metrics.agent_latencies)
    print(f"  Latency:        avg={stats['avg']:.0f}ms  p95={stats['p95']:.0f}ms  max={stats['max']:.0f}ms")
    print()

    for qs in metrics.question_summaries:
        tools_str = ", ".join(qs.tools_used) if qs.tools_used else "---"
        summ = " [SUMM]" if qs.summarization_triggered else ""
        delta = qs.exit_message_count - qs.entry_message_count
        new_p = " [NEW]" if qs.is_new_passage else ""
        print(f"  Q{qs.index}: {qs.passage_id:4s}{new_p:6s} {qs.bloom_level:10s} {qs.num_turns} turns  msgs +{delta:<3d} tools=[{tools_str}]{summ}")

    print(f"{'='*70}\n")


if __name__ == "__main__":
    main()
