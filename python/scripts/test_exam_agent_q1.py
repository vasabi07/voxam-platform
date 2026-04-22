"""Test exam agent probing behavior across Q1-Q3 with correct answers.

Uses production Redis + Cerebras gpt-oss-120b.
Tests: correct answer + reasoning should advance without "No worries".
"""
import asyncio
import json
import time
import os
import sys
sys.path.insert(0, ".")

from dotenv import load_dotenv
load_dotenv()

from langchain_core.messages import HumanMessage, AIMessage
from agents.exam_agent import get_graph, State, preload_first_question


STUDENT_RESPONSES = {
    # Q1 (remember): bare option then reasoning in own words
    0: [
        ("Option B.", None),
        ("There are two conditions. First, you need a real distinguishable difference between the groups being classified. Second, that difference has to be logically connected to what the law is trying to achieve. Both must be met.", "correct reasoning"),
    ],
    # Q2 (apply): option then reasoning in own words
    1: [
        ("Option C.", None),
        ("Rahul and the restaurants both serve food to the same school children. The hygiene risk is the same for both, so singling out only street vendors has no logical connection to the goal of keeping kids safe from bad food.", "correct reasoning"),
    ],
    # Q3 (analyze): bare option then reasoning
    2: [
        ("Option B.", None),
        ("If 85 percent of food illness cases come from street vendors and only 5 percent from restaurants, then there is a real statistical basis for treating them differently. The data creates a connection between the classification and preventing illness.", "correct reasoning"),
    ],
}


async def run_test():
    qp_id = os.getenv("TEST_QP_ID", "clat_test_harness")
    thread_id = f"test_full_{int(time.time())}"

    first_question, total_questions = preload_first_question(qp_id)
    if not first_question:
        print("ERROR: Could not load QP from Redis. Check REDIS_URI in .env")
        return

    print(f"QP: {qp_id} ({total_questions} questions)")
    print(f"LLM: Cerebras gpt-oss-120b")
    print()

    graph = await get_graph()
    config = {"configurable": {"thread_id": thread_id}}
    transcript = []

    # Greeting
    state = State(
        messages=[HumanMessage(content="[SESSION_START]")],
        thread_id=thread_id, qp_id=qp_id, current_index=0,
        current_question=first_question, total_questions=total_questions,
        exam_started=False, duration_minutes=30, exam_type="clat_legal_reasoning",
    )
    result = await graph.ainvoke(state, config=config)
    greeting = next((m.content for m in result["messages"] if isinstance(m, AIMessage) and m.content), "")
    print(f"AGENT: {greeting}")
    transcript.append(f"AGENT: {greeting}")

    # "Ready"
    result = await graph.ainvoke({"messages": [HumanMessage(content="Yes, ready.")]}, config=config)
    transcript.append("STUDENT: Yes, ready.")

    current_q = 0
    issues = []

    for q_idx in range(3):  # Test Q1-Q3
        # Get latest agent message (question presentation)
        ai_msgs = [m for m in result["messages"] if isinstance(m, AIMessage) and m.content]
        if ai_msgs:
            last = ai_msgs[-1].content
            print(f"\nAGENT: {last[:120]}...")
            transcript.append(f"AGENT: {last}")

        current_idx = result.get("current_index", 0)
        follow_ups = result.get("follow_up_count", 0)
        print(f"  [Q{current_idx+1}, follow_ups={follow_ups}]")

        if q_idx not in STUDENT_RESPONSES:
            break

        for response_text, label in STUDENT_RESPONSES[q_idx]:
            print(f"\nSTUDENT: {response_text[:100]}...")
            transcript.append(f"STUDENT: {response_text}")

            result = await graph.ainvoke(
                {"messages": [HumanMessage(content=response_text)]},
                config=config,
            )

            ai_msgs = [m for m in result["messages"] if isinstance(m, AIMessage) and m.content]
            last_agent = ai_msgs[-1].content if ai_msgs else ""
            print(f"AGENT: {last_agent[:150]}...")
            transcript.append(f"AGENT: {last_agent}")

            new_idx = result.get("current_index", 0)
            follow_ups = result.get("follow_up_count", 0)
            print(f"  [Q{new_idx+1}, follow_ups={follow_ups}]")

            # Check for "No worries" on correct reasoning
            if label == "correct reasoning":
                if "no worries" in last_agent.lower() or "correction report" in last_agent.lower():
                    issues.append(f"Q{q_idx+1}: ❌ 'No worries' after correct reasoning")
                    print(f"  ❌ BUG: 'No worries' after correct reasoning!")
                elif new_idx > q_idx:
                    print(f"  ✅ Advanced to Q{new_idx+1}")
                else:
                    print(f"  ⚠️ Still on Q{q_idx+1}")

            # If advanced, break inner loop
            if new_idx > q_idx:
                break

    print("\n" + "=" * 60)
    print("RESULTS")
    print("=" * 60)
    if issues:
        for issue in issues:
            print(f"  {issue}")
    else:
        print("  ✅ All questions handled correctly - no false 'No worries'")

    print("\n" + "=" * 60)
    print("FULL TRANSCRIPT")
    print("=" * 60)
    for line in transcript:
        print(line)

    with open("test_q1_transcript.txt", "w") as f:
        f.write("\n".join(transcript))
    print("\nSaved to test_q1_transcript.txt")


if __name__ == "__main__":
    asyncio.run(run_test())
