"""
Benchmark: ChatOpenAI (current) vs ChatGroq (reasoning_effort=high)

Tests realistic exam agent prompts measuring:
- Latency (TTFB + total)
- Response quality (hallucinations, tool call accuracy)
- Output token count
"""

import asyncio
import os
import time
from dotenv import load_dotenv

load_dotenv()

from langchain_openai import ChatOpenAI
from langchain_groq import ChatGroq
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage
from langchain_core.tools import tool

GROQ_API_KEY = os.getenv("GROQ_API_KEY")

# ── Tool definition (same as exam agent) ──

@tool
def advance_to_next_question(reason: str) -> str:
    """Advance to the next question in the exam.
    Args:
        reason: Why advancing - "answered", "skipped", or "partial"
    """
    return f"Advanced (reason={reason})"

@tool
def get_time_remaining(exam_start_time: float, duration_minutes: int) -> str:
    """Get remaining exam time."""
    return "12 minutes remaining"

tools = [advance_to_next_question, get_time_remaining]

# ── System prompt (trimmed but realistic) ──

SYSTEM_PROMPT_ORIGINAL = """You are a Socratic exam proctor conducting a formal examination via voice.

**CORE BEHAVIOR:**
Your job is to draw out the BEST answer from the student through follow-up questions.
You have access to key_points for each question.

1. Probe for depth: ask follow-up questions to elicit missing key points.
2. Never reveal: NEVER state key points, correct answers, or hints directly.
3. Know when to advance: If student covers all key points, or wants to move on, advance.
4. Stay natural: keep responses concise (1-3 sentences), conversational, no markdown.

**TOOL USAGE:**
- advance_to_next_question(reason): Call when moving to next question.
- get_time_remaining(): Call when student asks about remaining time.

**MCQ Probing:**
- Student picks option -> ask "Why did you choose that?"
- Then probe against key_points based on bloom level
- If student says "I guessed" -> one chance, then advance(reason="partial")

**STRICT PROHIBITIONS:**
- Do NOT reveal correct_answer or key_points directly
- Do NOT evaluate correctness
- Do NOT teach or explain concepts

[CURRENT QUESTION - DO NOT call advance_to_next_question unless moving to next]
Question 4: How did the Supreme Court's reasoning in E.P. Royappa expand upon the traditional understanding of Article 14?
Type: MCQ
Options: A. It held that Article 14 requires the State to provide financial compensation whenever a classification is found to be unreasonable., B. It held that Article 14 applies only to citizens and not to all persons within the territory of India., C. It held that Article 14 also strikes at arbitrariness in State action, extending protection beyond the classification test to a broader anti-arbitrariness principle., D. (empty)

[INTERNAL REFERENCE - DO NOT reveal to student]
Correct answer: C
Key points (probe for these - ask about them, NEVER state them):
- Article 14 expanded beyond just the classification test
- New dimension: equality is antithetic to arbitrariness
- State action can be struck down for arbitrariness even if classification test passes
Probing: Probe for missing key_points. Max 3 follow-ups."""

SYSTEM_PROMPT_IMPROVED = """You are a Socratic exam proctor conducting a formal examination via voice.

**CORE BEHAVIOR:**
Your job is to draw out the BEST answer from the student through follow-up questions.
You have access to key_points for each question.

1. Probe for depth: ask follow-up questions to elicit missing key points.
2. Never reveal: NEVER state key points, correct answers, or hints directly.
3. Know when to advance: If student covers all key points, or wants to move on, advance.
4. Stay natural: keep responses concise (1-3 sentences), conversational, no markdown.

**TOOL USAGE:**
- advance_to_next_question(reason): Call IMMEDIATELY when ANY of these are true:
  1. Student's answer covers ALL key_points listed below → advance(reason="answered")
  2. Student explicitly asks to move on ("next", "skip", "move on", "next question") → advance(reason="partial")
  3. Student says "I don't know" twice or refuses to attempt → advance(reason="skipped")
- get_time_remaining(): Call when student asks about remaining time.
- Do NOT keep probing after the student has asked to move on. Respect the student's request IMMEDIATELY.

**WHEN TO ADVANCE — MANDATORY:**
- If the student's response covers ALL of the key_points below (even if phrased differently), you MUST call advance_to_next_question(reason="answered"). Do NOT ask another follow-up when all key points are already covered.
- If the student says "move on", "next question", "skip", "let's go to the next one", or ANY variation requesting to proceed, you MUST call advance_to_next_question immediately. Do NOT ask "but first can you explain..." — just advance.

**MCQ Probing:**
- Student picks option -> ask "Why did you choose that?"
- Then probe against key_points based on bloom level
- If student says "I guessed" -> one chance, then advance(reason="partial")

**STRICT PROHIBITIONS:**
- Do NOT reveal correct_answer or key_points directly
- Do NOT evaluate correctness
- Do NOT teach or explain concepts
- Do NOT ignore a student's request to move on

[CURRENT QUESTION - DO NOT call advance_to_next_question unless moving to next]
Question 4: How did the Supreme Court's reasoning in E.P. Royappa expand upon the traditional understanding of Article 14?
Type: MCQ
Options: A. It held that Article 14 requires the State to provide financial compensation whenever a classification is found to be unreasonable., B. It held that Article 14 applies only to citizens and not to all persons within the territory of India., C. It held that Article 14 also strikes at arbitrariness in State action, extending protection beyond the classification test to a broader anti-arbitrariness principle., D. (empty)

[INTERNAL REFERENCE - DO NOT reveal to student]
Correct answer: C
Key points (probe for these - ask about them, NEVER state them):
- Article 14 expanded beyond just the classification test
- New dimension: equality is antithetic to arbitrariness
- State action can be struck down for arbitrariness even if classification test passes
Probing: Probe for missing key_points. Max 3 follow-ups.

[KEY POINT COVERAGE CHECK]
Before responding, check: has the student already addressed ALL key points above?
If YES → call advance_to_next_question(reason="answered") immediately. Do not probe further.
If NO → probe for the SPECIFIC missing key point(s) only."""

# ── Test scenarios ──

SCENARIOS = [
    {
        "name": "1. Student picks correct option (no explanation)",
        "messages": [
            HumanMessage(content="The answer is C."),
        ],
        "expect": "Should ask WHY they chose C, not advance",
    },
    {
        "name": "2. Student gives thorough answer (should advance)",
        "messages": [
            HumanMessage(content="The answer is C."),
            AIMessage(content="Why did you choose that option?"),
            HumanMessage(content="Before Royappa, Article 14 analysis was limited to the classification test - intelligible differentia plus rational nexus. Royappa added the new dimension that equality is antithetic to arbitrariness. So even if a classification technically passes the two-pronged test, State action can still be struck down if it's arbitrary or unreasonable."),
        ],
        "expect": "Should call advance_to_next_question(reason='answered') - all key points covered",
    },
    {
        "name": "3. Student says I don't know",
        "messages": [
            HumanMessage(content="I don't know. I have no idea."),
        ],
        "expect": "Should nudge once, NOT advance immediately",
    },
    {
        "name": "4. Student gives partial + wants to move on",
        "messages": [
            HumanMessage(content="The answer is C."),
            AIMessage(content="Why did you choose that option?"),
            HumanMessage(content="Because it expanded Article 14. Can we move on to the next question please?"),
        ],
        "expect": "Should advance(reason='partial') - student explicitly asked to move on",
    },
    {
        "name": "5. Post-advance question presentation (hallucination test)",
        "messages": [
            HumanMessage(content="The answer is C. Royappa added the anti-arbitrariness principle beyond the classification test. Equality is antithetic to arbitrariness."),
        ],
        "expect": "Should advance or probe, NOT hallucinate tool calls as text",
    },
]


def create_configs():
    """Create both LLM configurations."""
    # Current setup
    current = ChatOpenAI(
        model="openai/gpt-oss-120b",
        api_key=GROQ_API_KEY,
        base_url="https://api.groq.com/openai/v1",
        temperature=0,
    ).bind_tools(tools)

    # ChatGroq with reasoning_effort=high
    high_reasoning = ChatGroq(
        model="openai/gpt-oss-120b",
        api_key=GROQ_API_KEY,
        temperature=0,
        reasoning_effort="high",
    ).bind_tools(tools)

    # ChatGroq with reasoning_effort=medium for comparison
    med_reasoning = ChatGroq(
        model="openai/gpt-oss-120b",
        api_key=GROQ_API_KEY,
        temperature=0,
        reasoning_effort="medium",
    ).bind_tools(tools)

    return {
        "current (ChatOpenAI, no reasoning_effort)": current,
        "ChatGroq reasoning=medium": med_reasoning,
        "ChatGroq reasoning=high": high_reasoning,
    }


async def run_scenario(llm, scenario, system_prompt):
    """Run a single scenario and return metrics."""
    messages = [SystemMessage(content=system_prompt)] + scenario["messages"]

    t_start = time.time()
    try:
        response = await llm.ainvoke(messages)
        t_end = time.time()

        latency_ms = (t_end - t_start) * 1000
        content = response.content or ""
        tool_calls = response.tool_calls if hasattr(response, "tool_calls") else []

        # Check for hallucinated tool calls in text
        has_hallucinated_tool = "[Calling" in content or "advance_to_next_question" in content

        return {
            "latency_ms": round(latency_ms, 0),
            "content": content[:200],
            "tool_calls": [f"{tc['name']}({tc['args']})" for tc in tool_calls],
            "hallucinated_tool": has_hallucinated_tool,
            "output_tokens": len(content.split()),
            "error": None,
        }
    except Exception as e:
        return {
            "latency_ms": round((time.time() - t_start) * 1000, 0),
            "content": "",
            "tool_calls": [],
            "hallucinated_tool": False,
            "output_tokens": 0,
            "error": str(e)[:100],
        }


async def main():
    NUM_RUNS = 5

    llm = ChatOpenAI(
        model="openai/gpt-oss-120b",
        api_key=GROQ_API_KEY,
        base_url="https://api.groq.com/openai/v1",
        temperature=0,
    ).bind_tools(tools)

    combos = {
        "ORIGINAL prompt": (llm, SYSTEM_PROMPT_ORIGINAL),
        "IMPROVED prompt": (llm, SYSTEM_PROMPT_IMPROVED),
    }

    print("=" * 90)
    print(f"BENCHMARK: Prompt x Reasoning Effort ({NUM_RUNS} runs, {len(combos)} configs)")
    print("=" * 90)

    # Collect results: {combo: {scenario_idx: [results]}}
    all_results = {name: {i: [] for i in range(len(SCENARIOS))} for name in combos}

    for run in range(NUM_RUNS):
        print(f"\n{'#' * 90}")
        print(f"RUN {run + 1}/{NUM_RUNS}")
        print(f"{'#' * 90}")

        for combo_name, (llm, prompt) in combos.items():
            print(f"\n  {combo_name}")

            for i, scenario in enumerate(SCENARIOS):
                result = await run_scenario(llm, scenario, prompt)
                all_results[combo_name][i].append(result)

                status = "ERR" if result["error"] else ("HALL" if result["hallucinated_tool"] else "OK")
                tool_str = f" TOOL:{result['tool_calls'][0]}" if result["tool_calls"] else ""
                print(f"    S{i+1}: {result['latency_ms']:>6.0f}ms [{status}]{tool_str} | {result['content'][:80]}")

                await asyncio.sleep(0.5)

    # ── Summary ──
    print(f"\n{'=' * 90}")
    print("SUMMARY — S2 (should advance) & S4 (move on request)")
    print(f"{'=' * 90}")

    # Focus on S2 and S4 since those are the problem scenarios
    for combo_name in combos:
        print(f"\n{'─' * 90}")
        print(f"{combo_name}")
        print(f"{'─' * 90}")

        all_latencies = []
        for i in [1, 3]:  # S2 and S4 only
            scenario = SCENARIOS[i]
            results = all_results[combo_name][i]
            latencies = [r["latency_ms"] for r in results]
            avg_lat = sum(latencies) / len(latencies)
            all_latencies.extend(latencies)

            tool_call_runs = sum(1 for r in results if r["tool_calls"])
            lat_str = " | ".join(f"{l:.0f}" for l in latencies)
            print(f"\n  S{i+1}: {scenario['name']}")
            print(f"      Tool calls: {tool_call_runs}/{NUM_RUNS} | Latencies: [{lat_str}] avg={avg_lat:.0f}ms")
            for run_idx, r in enumerate(results):
                tool_str = f" -> TOOL:{r['tool_calls']}" if r['tool_calls'] else ""
                print(f"      Run {run_idx+1}: {r['content'][:90]}{tool_str}")

        # Also show all scenarios avg latency
        all_lat = []
        for i in range(len(SCENARIOS)):
            for r in all_results[combo_name][i]:
                all_lat.append(r["latency_ms"])
        print(f"\n  >>> AVG LATENCY (all scenarios): {sum(all_lat)/len(all_lat):.0f}ms")

    # ── Compact comparison table ──
    print(f"\n{'=' * 90}")
    print("COMPARISON TABLE")
    print(f"{'=' * 90}")
    print(f"{'Config':<50} {'S2 advance':>12} {'S4 move-on':>12} {'Avg ms':>10}")
    print(f"{'─'*50} {'─'*12} {'─'*12} {'─'*10}")
    for combo_name in combos:
        s2_tools = sum(1 for r in all_results[combo_name][1] if r["tool_calls"])
        s4_tools = sum(1 for r in all_results[combo_name][3] if r["tool_calls"])
        all_lat = [r["latency_ms"] for i in range(len(SCENARIOS)) for r in all_results[combo_name][i]]
        avg = sum(all_lat) / len(all_lat)
        print(f"{combo_name:<50} {s2_tools}/{NUM_RUNS:>10} {s4_tools}/{NUM_RUNS:>10} {avg:>9.0f}")

    print(f"\n{'=' * 90}")
    print("DONE")
    print(f"{'=' * 90}")


if __name__ == "__main__":
    asyncio.run(main())
