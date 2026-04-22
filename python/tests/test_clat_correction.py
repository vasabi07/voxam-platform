#!/usr/bin/env python3
"""
Standalone CLAT exam → correction pipeline test.

Runs a full 10-question CLAT Legal Reasoning exam with scripted student answers,
then generates a correction report using the CLAT-specific correction prompt.
No Celery, no Supabase — just Redis + LLM.

Usage:
    cd python && uv run python tests/test_clat_correction.py
    cd python && uv run python tests/test_clat_correction.py --skip-exam  # reuse last checkpoint
"""

import sys
import time
import json
import uuid
import argparse
from datetime import datetime
from pathlib import Path

# ── Path setup ──
sys.path.insert(0, str(Path(__file__).parent.parent))

from redis import Redis
from langgraph.checkpoint.redis import RedisSaver
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage
from agents.exam_agent import workflow, State
from agents.correction_agent import (
    generate_correction_report,
    CorrectionInput,
    CorrectionReport,
)
from tests.clat_full_session import (
    load_clat_questions_from_batch,
    STUDENT_SCRIPT,
    QUESTION_BEHAVIORS,
)

import os
from dotenv import load_dotenv

load_dotenv()

REDIS_URI = os.getenv("REDIS_URI", "redis://localhost:6379/0")
MOCK_QP_ID = "clat_correction_test"
REPORT_DIR = Path(__file__).parent / "exam_session_reports"

# ── Thread ID file for --skip-exam reuse ──
LAST_THREAD_FILE = Path(__file__).parent / ".last_correction_thread"


def load_qp_to_redis(questions: list[dict]) -> None:
    """Store questions in Redis as JSON."""
    r = Redis.from_url(REDIS_URI, decode_responses=True)
    key = f"qp:{MOCK_QP_ID}:questions"
    r.json().set(key, "$", questions)
    print(f"Loaded {len(questions)} CLAT questions into Redis at {key}")


def run_exam_session(questions: list[dict], checkpointer: RedisSaver) -> tuple[str, dict]:
    """Run a scripted exam session using RedisSaver. Returns (thread_id, checkpoint_data)."""
    thread_id = f"clat_correction_{uuid.uuid4().hex[:12]}"
    config = {"configurable": {"thread_id": thread_id}}

    # Compile graph with RedisSaver (matches production path)
    graph = workflow.compile(checkpointer=checkpointer)

    print(f"\n{'='*60}")
    print(f"  EXAM SESSION (RedisSaver)")
    print(f"  Thread: {thread_id}")
    print(f"  Questions: {len(questions)}")
    print(f"{'='*60}\n")

    # ── Initial state (greeting) ──
    first_q = questions[0]
    initial_state = State(
        messages=[SystemMessage(content="[SESSION_START]")],
        thread_id=thread_id,
        qp_id=MOCK_QP_ID,
        current_index=0,
        current_question=first_q,
        total_questions=len(questions),
        exam_started=False,
        duration_minutes=30,
        exam_start_time=time.time(),
        question_start_time=time.time(),
        exam_type="clat_legal_reasoning",
        current_passage_id=None,
    )

    print("  [Greeting]")
    start = time.time()
    graph.invoke(initial_state, config)
    lat = (time.time() - start) * 1000
    print(f"  Greeting done ({lat:.0f}ms)")

    # Get message count
    state = graph.get_state(config)
    prev_count = len(state.values.get("messages", [])) if state and state.values else 0

    # ── "I'm ready" ──
    print("  Student: I'm ready")
    graph.invoke({"messages": [HumanMessage(content="I'm ready")]}, config)
    state = graph.get_state(config)
    prev_count = len(state.values.get("messages", [])) if state and state.values else prev_count

    time.sleep(0.3)

    # ── Question loop ──
    for q_idx in range(len(questions)):
        q = questions[q_idx]
        behavior = QUESTION_BEHAVIORS[q_idx] if q_idx < len(QUESTION_BEHAVIORS) else "scripted"
        print(f"\n  --- Q{q_idx}: {q['bloom_level']} / {behavior} [{q.get('passage_id', '')}] ---")

        for student_msg in STUDENT_SCRIPT[q_idx]:
            print(f"  Student: {student_msg[:80]}")
            start = time.time()

            for event in graph.stream({"messages": [HumanMessage(content=student_msg)]}, config):
                pass  # consume stream

            lat = (time.time() - start) * 1000

            state = graph.get_state(config)
            sv = state.values if state and state.values else {}
            msgs = sv.get("messages", [])
            current_index = sv.get("current_index", 0)

            # Find agent response from new messages
            new_msgs = msgs[prev_count:]
            response = "[no response]"
            for msg in new_msgs:
                if isinstance(msg, AIMessage) and msg.content:
                    response = msg.content

            prev_count = len(msgs)
            print(f"  Agent ({lat:.0f}ms): {response[:120]}...")

            # Check if advanced past this question
            if current_index > q_idx:
                break

            time.sleep(0.3)

    print(f"\n  Exam session complete. Thread: {thread_id}")

    # Save thread_id for --skip-exam reuse
    LAST_THREAD_FILE.write_text(thread_id)

    # Extract state via graph.get_state() (reliable, same data as checkpointer)
    state_snapshot = graph.get_state(config)
    sv = state_snapshot.values if state_snapshot and state_snapshot.values else {}

    checkpoint_data = _extract_state_to_checkpoint_data(sv)

    return thread_id, checkpoint_data


def _extract_state_to_checkpoint_data(sv: dict) -> dict:
    """Convert a LangGraph state values dict to correction checkpoint_data."""
    raw_msgs = sv.get("messages", [])
    messages = [
        {"type": msg.type, "content": msg.content}
        for msg in raw_msgs
        if hasattr(msg, "type") and hasattr(msg, "content")
    ]
    time_per_question = sv.get("time_per_question")
    student_persona = sv.get("student_persona")
    exam_type = sv.get("exam_type", "general")

    print(f"  Extracted from state:")
    print(f"    Messages: {len(messages)}")
    print(f"    Time data: {'yes' if time_per_question else 'no'}")
    print(f"    Exam type: {exam_type}")

    return {
        "messages": messages,
        "time_per_question": time_per_question,
        "student_persona": student_persona,
        "exam_type": exam_type,
    }


def extract_checkpoint_data(thread_id: str, checkpointer: RedisSaver) -> dict:
    """Extract checkpoint data for --skip-exam path. Recompiles graph to get state."""
    graph = workflow.compile(checkpointer=checkpointer)
    config = {"configurable": {"thread_id": thread_id}}
    state_snapshot = graph.get_state(config)

    if not state_snapshot or not state_snapshot.values:
        raise ValueError(f"No checkpoint found for thread: {thread_id}")

    return _extract_state_to_checkpoint_data(state_snapshot.values)


def run_correction(questions: list[dict], thread_id: str, checkpoint_data: dict) -> CorrectionReport:
    """Run correction agent and return report."""
    input_data = CorrectionInput(
        exam_id=f"test_{thread_id}",
        qp_id=MOCK_QP_ID,
        user_id="test_user",
        thread_id=thread_id,
        mode="exam",
        exam_type=checkpoint_data.get("exam_type", "clat_legal_reasoning"),
        questions=questions,
        messages=checkpoint_data["messages"],
        total_questions=len(questions),
        ended_at=datetime.utcnow(),
        time_per_question=checkpoint_data.get("time_per_question"),
        student_persona=checkpoint_data.get("student_persona"),
    )

    print(f"\n{'='*60}")
    print(f"  CORRECTION REPORT GENERATION")
    print(f"  Exam type: {input_data.exam_type}")
    print(f"  Questions: {len(questions)}, Messages: {len(input_data.messages)}")
    print(f"{'='*60}\n")

    start = time.time()
    report = generate_correction_report(input_data)
    elapsed = time.time() - start

    print(f"\n  Correction completed in {elapsed:.1f}s")
    return report


def print_report_summary(report: CorrectionReport) -> None:
    """Print a human-readable summary of the correction report."""
    print(f"\n{'='*60}")
    print(f"  CORRECTION REPORT SUMMARY")
    print(f"{'='*60}")
    print(f"  Score: {report.total_score:.1f}/100")
    print(f"  Attempted: {report.questions_attempted}/{len(report.question_results)}")
    print(f"  Correct: {report.questions_correct}")
    print()

    # Bloom's
    bloom = report.bloom_breakdown
    print("  Bloom's Taxonomy:")
    for level in ["remember", "understand", "apply", "analyze", "evaluate", "create"]:
        score = getattr(bloom, level, 0)
        if score > 0:
            bar = "█" * int(score / 5) + "░" * (20 - int(score / 5))
            print(f"    {level:12s} {bar} {score:.0f}%")

    # Difficulty
    print(f"\n  Difficulty:")
    print(f"    Basic:        {report.basic_score:.0f}%")
    print(f"    Intermediate: {report.intermediate_score:.0f}%")
    print(f"    Advanced:     {report.advanced_score:.0f}%")

    # Per-question
    print(f"\n  Per-Question:")
    for qr in report.question_results:
        status = "✓" if qr.is_correct else ("~" if qr.is_correct is None else "✗")
        print(f"    Q{qr.question_index}: [{status}] {qr.score:.1f}  {qr.bloom_level:10s}  {qr.feedback[:60]}...")

    # Passage breakdowns (CLAT)
    if report.passage_breakdowns:
        print(f"\n  Passage Breakdowns:")
        for pb in report.passage_breakdowns:
            print(f"    {pb.passage_id} — {pb.passage_topic}")
            print(f"      Comprehension: {pb.comprehension_score:.0f}%  ({pb.questions_correct}/{pb.questions_in_passage} correct)")
            if pb.principles_demonstrated:
                print(f"      Demonstrated: {', '.join(pb.principles_demonstrated)}")
            if pb.principles_missed:
                print(f"      Missed:       {', '.join(pb.principles_missed)}")
            print(f"      {pb.feedback[:100]}...")

    # Concept results (CLAT)
    if report.concept_results:
        print(f"\n  Concept Mastery:")
        for cr in report.concept_results:
            status = "✓" if cr.demonstrated else "✗"
            print(f"    [{status}] {cr.concept}: {cr.avg_score:.0%} ({cr.questions_tested}q) — {cr.feedback[:60]}...")

    # Strengths / Weaknesses
    print(f"\n  Strengths:")
    for s in report.strengths:
        print(f"    + {s}")
    print(f"\n  Weaknesses:")
    for w in report.weaknesses:
        print(f"    - {w}")

    # Recommendations
    print(f"\n  Study Recommendations:")
    for r in report.study_recommendations:
        print(f"    → {r}")

    print(f"\n  Overall: {report.overall_feedback[:200]}...")
    print(f"{'='*60}\n")


def save_report(report: CorrectionReport) -> Path:
    """Save full report JSON to exam_session_reports/."""
    REPORT_DIR.mkdir(exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    filepath = REPORT_DIR / f"clat_correction_{ts}.json"
    filepath.write_text(report.model_dump_json(indent=2))
    print(f"  Report saved: {filepath}")
    return filepath


def main():
    parser = argparse.ArgumentParser(description="CLAT exam → correction test")
    parser.add_argument("--skip-exam", action="store_true",
                        help="Skip exam session, reuse last checkpoint")
    parser.add_argument("--thread-id", type=str, default=None,
                        help="Specific thread ID to use (implies --skip-exam)")
    args = parser.parse_args()

    questions = load_clat_questions_from_batch()

    # Initialize RedisSaver (context manager pattern from learn_agent.py)
    with RedisSaver.from_conn_string(REDIS_URI) as checkpointer:
        checkpointer.setup()

        skip_exam = args.skip_exam or args.thread_id is not None

        if skip_exam:
            # Reuse existing checkpoint
            thread_id = args.thread_id
            if not thread_id:
                if LAST_THREAD_FILE.exists():
                    thread_id = LAST_THREAD_FILE.read_text().strip()
                else:
                    print("ERROR: No --thread-id and no previous thread found. Run without --skip-exam first.")
                    sys.exit(1)
            print(f"  Reusing checkpoint: {thread_id}")
            checkpoint_data = extract_checkpoint_data(thread_id, checkpointer)
        else:
            # Load QP and run exam
            load_qp_to_redis(questions)
            thread_id, checkpoint_data = run_exam_session(questions, checkpointer)

    # Run correction (doesn't need checkpointer)
    report = run_correction(questions, thread_id, checkpoint_data)

    # Display and save
    print_report_summary(report)
    filepath = save_report(report)

    # Also print full JSON for inspection
    print(f"\n  Full JSON report at: {filepath}")


if __name__ == "__main__":
    main()
