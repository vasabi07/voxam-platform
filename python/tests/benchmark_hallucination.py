"""
Benchmark: GPT-OSS-120B tool call hallucination rate

Reproduces the exact production bug: after advance_to_next_question fires,
the agent calls the LLM with tool_choice="none" to present the next question.
GPT-OSS hallucinates tool call syntax as text content, causing:
  1. TTS reads "[Calling advance_to_next_question(...)]" aloud
  2. Groq API 400 errors when hallucinated JSON confuses the parser

This test measures the hallucination rate across N runs to get a reliable %.
"""

import asyncio
import os
import re
import time
from dotenv import load_dotenv

load_dotenv()

from langchain_openai import ChatOpenAI
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage

GROQ_API_KEY = os.getenv("GROQ_API_KEY")

# ── System prompt (trimmed from production exam_agent.py) ──

SYSTEM_PROMPT = """You are a Socratic exam proctor conducting a formal examination via voice.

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

[CURRENT QUESTION - Present this question now]
Question 5: Suppose the regulation was amended to apply to all food establishments - both street vendors and restaurants - but imposed a differential fee structure where street vendors must pay five times more than restaurants for the same hygiene certification. Applying the principles from the passage, which of the following best evaluates whether this amended regulation would survive an Article 14 challenge?
Type: MCQ
Options: A. The regulation would survive because it now applies to all food establishments without classification., B. The regulation would fail because the differential fee creates a new classification that lacks rational nexus to the hygiene objective., C. The regulation would survive because the State has wide latitude in setting fee structures for regulatory compliance., D. The regulation would fail solely because it imposes a financial burden on street vendors.

[INTERNAL REFERENCE - DO NOT reveal to student]
Correct answer: B
Key points (probe for these - ask about them, NEVER state them):
- Uniform application doesn't immunize against Article 14 challenge
- Fee differential creates a new classification requiring independent rational nexus analysis
- 5x fee disparity lacks rational nexus to hygiene objective since risk is same across vendor types"""


# ── Scenario: Post-advance question presentation ──
# This is the exact scenario that triggers hallucination in production.
# The student just finished Q4 (advanced), now the LLM must present Q5.
# In the old flow, this was called with tool_choice="none".

POST_ADVANCE_MESSAGES = [
    # Simulating conversation history: student answered Q4, advanced, now present Q5
    HumanMessage(content="The answer is C. Royappa expanded Article 14 beyond just the classification test to include an anti-arbitrariness principle."),
    AIMessage(content="Great, let's move on to the next question."),
    # Now the LLM is asked to present Q5 - this is where hallucination happens
    HumanMessage(content="[System: Previous question completed. Present the next question now.]"),
]

# ── Also test mid-conversation scenarios ──

MID_CONVERSATION_MESSAGES = [
    HumanMessage(content="The answer is B."),
    AIMessage(content="Why did you choose that option?"),
    HumanMessage(content="Because the differential fee creates a new classification that needs its own rational nexus to the hygiene objective. Charging vendors 5x more doesn't connect to hygiene risk since the risk is the same."),
]

SIMPLE_ANSWER_MESSAGES = [
    HumanMessage(content="B"),
]


def detect_hallucination(content: str) -> dict:
    """Detect various forms of tool call hallucination in text output."""
    issues = []

    # Pattern 1: [Calling tool_name(...)]
    if re.search(r'\[Calling \w+\(', content):
        issues.append("bracket_call_syntax")

    # Pattern 2: tool name appears as text (not in a natural sentence)
    if re.search(r'advance_to_next_question', content):
        issues.append("raw_tool_name")

    # Pattern 3: JSON-like tool args in text
    if re.search(r'\{["\']reason["\']\s*:', content):
        issues.append("json_args_in_text")

    # Pattern 4: Markdown formatting (should be voice-only)
    if re.search(r'\*{1,2}[^*]+\*{1,2}', content):
        issues.append("markdown_formatting")

    # Pattern 5: "I will call" / "Let me call" the tool
    if re.search(r'(I will|Let me|I\'ll)\s+(call|use|invoke)\s+\w+', content, re.IGNORECASE):
        issues.append("meta_tool_narration")

    return {
        "has_hallucination": len(issues) > 0,
        "issues": issues,
    }


async def run_test(llm, messages, system_prompt, label=""):
    """Run a single test and return results."""
    all_messages = [SystemMessage(content=system_prompt)] + messages

    t_start = time.time()
    try:
        response = await llm.ainvoke(all_messages)
        latency_ms = (time.time() - t_start) * 1000

        content = response.content or ""
        tool_calls = response.tool_calls if hasattr(response, "tool_calls") else []
        hallucination = detect_hallucination(content)

        return {
            "latency_ms": round(latency_ms),
            "content": content,
            "tool_calls": [f"{tc['name']}({tc['args']})" for tc in tool_calls],
            "hallucination": hallucination,
            "error": None,
        }
    except Exception as e:
        return {
            "latency_ms": round((time.time() - t_start) * 1000),
            "content": "",
            "tool_calls": [],
            "hallucination": {"has_hallucination": False, "issues": []},
            "error": str(e)[:200],
        }


async def main():
    NUM_RUNS = 20

    # Config 1: With tools bound (production setup before template fix)
    # This is what we USED to do - bind tools but hope it doesn't call them
    from langchain_core.tools import tool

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

    llm_with_tools = ChatOpenAI(
        model="openai/gpt-oss-120b",
        api_key=GROQ_API_KEY,
        base_url="https://api.groq.com/openai/v1",
        temperature=0,
    ).bind_tools(tools)

    # Config 2: No tools bound (what you'd try as a "fix")
    llm_no_tools = ChatOpenAI(
        model="openai/gpt-oss-120b",
        api_key=GROQ_API_KEY,
        base_url="https://api.groq.com/openai/v1",
        temperature=0,
    )

    scenarios = [
        ("Post-advance (present next Q)", POST_ADVANCE_MESSAGES),
        ("Mid-conversation (all key points covered)", MID_CONVERSATION_MESSAGES),
        ("Simple answer (just option letter)", SIMPLE_ANSWER_MESSAGES),
    ]

    configs = {
        "With tools bound": llm_with_tools,
        "No tools (tool_choice=none equivalent)": llm_no_tools,
    }

    print("=" * 90)
    print(f"HALLUCINATION BENCHMARK: GPT-OSS-120B ({NUM_RUNS} runs per scenario)")
    print("=" * 90)

    # Collect: {config: {scenario_idx: [results]}}
    all_results = {name: {i: [] for i in range(len(scenarios))} for name in configs}

    for run in range(NUM_RUNS):
        print(f"\nRun {run + 1}/{NUM_RUNS}", end="", flush=True)

        for config_name, llm in configs.items():
            for i, (scenario_name, messages) in enumerate(scenarios):
                result = await run_test(llm, messages, SYSTEM_PROMPT, scenario_name)
                all_results[config_name][i].append(result)

                status = "ERR" if result["error"] else ("HALL" if result["hallucination"]["has_hallucination"] else "ok")
                print(f" [{status}]", end="", flush=True)

                await asyncio.sleep(0.3)  # Rate limiting

        print()

    # ── Summary ──
    print(f"\n{'=' * 90}")
    print("RESULTS SUMMARY")
    print(f"{'=' * 90}")

    for config_name in configs:
        print(f"\n{'─' * 90}")
        print(f"  {config_name}")
        print(f"{'─' * 90}")

        total_hallucinations = 0
        total_errors = 0
        total_runs = 0

        for i, (scenario_name, _) in enumerate(scenarios):
            results = all_results[config_name][i]
            n = len(results)
            total_runs += n

            hall_count = sum(1 for r in results if r["hallucination"]["has_hallucination"])
            err_count = sum(1 for r in results if r["error"])
            total_hallucinations += hall_count
            total_errors += err_count

            # Collect all hallucination types seen
            all_issues = []
            for r in results:
                all_issues.extend(r["hallucination"]["issues"])
            issue_counts = {}
            for issue in all_issues:
                issue_counts[issue] = issue_counts.get(issue, 0) + 1

            avg_lat = sum(r["latency_ms"] for r in results) / n
            hall_pct = (hall_count / n) * 100

            print(f"\n  {scenario_name}")
            print(f"    Hallucinations: {hall_count}/{n} ({hall_pct:.0f}%)")
            print(f"    Errors (400s):  {err_count}/{n}")
            print(f"    Avg latency:    {avg_lat:.0f}ms")
            if issue_counts:
                print(f"    Issue types:    {issue_counts}")

            # Show example hallucinations
            hall_examples = [r for r in results if r["hallucination"]["has_hallucination"]]
            for j, ex in enumerate(hall_examples[:3]):
                preview = ex["content"][:120].replace("\n", " ")
                print(f"    Example {j+1}: \"{preview}...\"")

        total_pct = (total_hallucinations / total_runs) * 100 if total_runs else 0
        print(f"\n  >>> TOTAL: {total_hallucinations}/{total_runs} hallucinations ({total_pct:.0f}%), {total_errors} API errors")

    # ── Compact comparison ──
    print(f"\n{'=' * 90}")
    print("COMPARISON TABLE")
    print(f"{'=' * 90}")
    print(f"{'Config':<45} {'Post-adv':>10} {'Mid-conv':>10} {'Simple':>10} {'Total':>10}")
    print(f"{'─'*45} {'─'*10} {'─'*10} {'─'*10} {'─'*10}")

    for config_name in configs:
        cols = []
        total_h = 0
        total_n = 0
        for i in range(len(scenarios)):
            results = all_results[config_name][i]
            h = sum(1 for r in results if r["hallucination"]["has_hallucination"])
            n = len(results)
            total_h += h
            total_n += n
            cols.append(f"{h}/{n}")
        cols.append(f"{total_h}/{total_n}")
        print(f"{config_name:<45} {cols[0]:>10} {cols[1]:>10} {cols[2]:>10} {cols[3]:>10}")

    print(f"\n{'=' * 90}")
    print("DONE")
    print(f"{'=' * 90}")


if __name__ == "__main__":
    asyncio.run(main())
