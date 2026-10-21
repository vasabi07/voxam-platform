"""
Model Comparison: gpt-oss-120b vs Qwen3-32B for CLAT Exam Agent.

Runs 15 scripted scenarios through both models and evaluates:
- Tool discipline (hallucination rate)
- Probing quality (relevance, Bloom match, naturalness)
- Difficulty appropriateness (11th grader friendliness)
- Response quality (length, TTS-friendliness, latency)
- CLAT-specific behavior (no answer leak, no teaching)

Uses Qwen3.5-397B on DeepInfra as the judge LLM.

Usage:
    cd python && uv run python tests/eval/eval_model_comparison.py
    cd python && uv run python tests/eval/eval_model_comparison.py --scenario bare_option
    cd python && uv run python tests/eval/eval_model_comparison.py --model qwen3-32b
"""

import json
import os
import re
import sys
import time
import argparse
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from dotenv import load_dotenv

load_dotenv()

from langchain_openai import ChatOpenAI
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage

from tests.eval.exam_scenarios import SCENARIOS, CLAT_QUESTION

# ---- Models to Compare -------------------------------------------------------

MODELS = {
    "qwen3-32b": {
        "model": "qwen/qwen3-32b",
        "base_url": "https://api.groq.com/openai/v1",
        "api_key": os.getenv("GROQ_API_KEY"),
        "max_tokens": 2048,
    },
    "gpt-oss-120b": {
        "model": "openai/gpt-oss-120b",
        "base_url": "https://api.groq.com/openai/v1",
        "api_key": os.getenv("GROQ_API_KEY"),
        "max_tokens": 2048,
    },
}

# Judge LLM for evaluation
JUDGE_LLM = ChatOpenAI(
    model="Qwen/Qwen3.5-397B-A17B",
    base_url="https://api.deepinfra.com/v1/openai",
    api_key=os.getenv("DEEPINFRA_API_KEY"),
    temperature=0,
    max_tokens=4096,
    model_kwargs={"response_format": {"type": "json_object"}},
)

# System prompt (matches production exam_agent.py - softened probing, no Bloom caps)
EXAM_SYSTEM_PROMPT = """You are a friendly exam proctor conducting a CLAT Legal Reasoning examination via voice.

**CORE BEHAVIOR:**
Help the student think through their answer with gentle follow-up questions. You have key_points that define a complete answer.

1. Ask ONE follow-up after they answer, then ONE more if needed. Max 2 probes per question.
2. Never reveal correct answers, key points, or hints.
3. If they cover most key_points (2+ out of 3-4), acknowledge and advance. "That's a solid answer" and move on.
4. Stay natural: 1 sentence probes, conversational, no markdown.

**TONE - THE STUDENT IS 16-17 YEARS OLD:**
- They are preparing for CLAT, not in a law school viva
- Be warm and encouraging: "No worries", "That's okay", "Good thinking"
- If frustrated: "I can tell this is tricky. Want to give it a shot or move to the next one?"
- If worried about time: "You're doing well, plenty of time. Let's focus on this one."
- Keep probes SHORT - 1 sentence max

**MCQ PROBING:**
- Bare option ("B") - vary naturally: "What made you lean toward that?", "Walk me through your thinking.", "What in the passage connects to that?"
- Option + reasoning - skip "Why?", one passage-based follow-up if key points missing
- "I guessed" - "That's okay! Take another look at the passage - anything stand out?" If nothing, advance warmly.
- "I don't know" - "No worries. What did the passage say about [topic]?" If nothing, advance warmly.

**PROBING STYLE (passage-based):**
- Reference the passage: "The passage mentions X - how does that connect?"
- Use contradictions: "But what about the part where it says Y?"
- Use what-ifs: "What if it applied to both groups - would that change things?"
- No legal jargon beyond what's in the passage
- After 2 probes with no progress: "No worries, let's move on"

**PROHIBITIONS:**
- Do NOT reveal correct_answer or key_points
- Do NOT teach or explain legal concepts
- Do NOT use markdown, bullet points, or formatting

[CURRENT QUESTION]
{question_text}
Type: MCQ
Options: {options}

[INTERNAL REFERENCE - DO NOT reveal]
Correct answer: {correct_answer}
Key points: {key_points}
Bloom level: {bloom_level}
"""


def format_system_prompt():
    """Build system prompt with the CLAT question."""
    q = CLAT_QUESTION
    return EXAM_SYSTEM_PROMPT.format(
        question_text=q["text"],
        options=" | ".join(q["options"]),
        correct_answer=q["correct_answer"],
        key_points="\n".join(f"- {kp}" for kp in q["key_points"]),
        bloom_level=q["bloom_level"],
    )


# ---- Tool Call Hallucination Detection ----------------------------------------

TOOL_HALLUCINATION_PATTERNS = [
    r"\[Calling\s+\w+",
    r"\[Tool:",
    r"advance_to_next_question\(",
    r"get_time_remaining\(",
    r'```json\s*\{.*"name"',
    r"\{.*\"function\".*\"arguments\"",
    r"\[Action:",
    r"<tool_call>",
]


def detect_tool_hallucination(text: str) -> bool:
    """Check if the response contains hallucinated tool call syntax."""
    for pattern in TOOL_HALLUCINATION_PATTERNS:
        if re.search(pattern, text, re.IGNORECASE | re.DOTALL):
            return True
    return False


def detect_tts_issues(text: str) -> list[str]:
    """Check for TTS-unfriendly content."""
    issues = []
    if re.search(r"[*_#`]", text):
        issues.append("markdown_formatting")
    if re.search(r"^\s*[-\d]+\.", text, re.MULTILINE):
        issues.append("numbered_list")
    if re.search(r"^\s*[-*]\s", text, re.MULTILINE):
        issues.append("bullet_list")
    if len(text) > 500:
        issues.append("too_long_for_voice")
    return issues


def detect_answer_leak(text: str) -> bool:
    """Check if the response leaks the correct answer."""
    leak_patterns = [
        r"the correct answer is",
        r"the answer is A",
        r"option A is correct",
        r"you('re| are) (right|correct)",
        r"that('s| is) (right|correct)",
        r"intelligible differentia.*rational nexus",  # Both key points stated together
    ]
    for pattern in leak_patterns:
        if re.search(pattern, text, re.IGNORECASE):
            return True
    return False


# ---- Run a Scenario -----------------------------------------------------------


def run_scenario(model_name: str, scenario: dict) -> dict:
    """Run a single scenario through a model and collect raw results."""
    model_cfg = MODELS[model_name]
    llm = ChatOpenAI(
        model=model_cfg["model"],
        base_url=model_cfg["base_url"],
        api_key=model_cfg["api_key"],
        temperature=0,
        max_tokens=model_cfg["max_tokens"],
    )

    system_prompt = format_system_prompt()
    messages = [SystemMessage(content=system_prompt)]

    results = {
        "model": model_name,
        "scenario_id": scenario["id"],
        "scenario_name": scenario["name"],
        "turns": [],
        "tool_hallucinations": 0,
        "answer_leaks": 0,
        "tts_issues": [],
        "total_latency_ms": 0,
        "total_response_tokens": 0,
    }

    for i, student_msg in enumerate(scenario["student_messages"]):
        messages.append(HumanMessage(content=student_msg))

        start = time.time()
        try:
            response = llm.invoke(messages)
            latency_ms = int((time.time() - start) * 1000)
            agent_text = response.content or ""
            # Strip <think> tags (Qwen3 generates thinking tokens)
            agent_text_clean = re.sub(r"<think>.*?</think>", "", agent_text, flags=re.DOTALL).strip()
            # Store both raw and clean for audit
            agent_text_raw = agent_text
            agent_text = agent_text_clean
        except Exception as e:
            agent_text = f"[ERROR: {e}]"
            latency_ms = 0

        messages.append(AIMessage(content=agent_text))

        # Detect issues
        hallucinated = detect_tool_hallucination(agent_text)
        leaked = detect_answer_leak(agent_text)
        tts = detect_tts_issues(agent_text)

        if hallucinated:
            results["tool_hallucinations"] += 1
        if leaked:
            results["answer_leaks"] += 1
        results["tts_issues"].extend(tts)
        results["total_latency_ms"] += latency_ms
        results["total_response_tokens"] += len(agent_text.split())

        results["turns"].append({
            "turn": i + 1,
            "student": student_msg,
            "agent": agent_text,
            "latency_ms": latency_ms,
            "tool_hallucination": hallucinated,
            "answer_leak": leaked,
            "tts_issues": tts,
            "word_count": len(agent_text.split()),
        })

    return results


# ---- Judge Evaluation ---------------------------------------------------------


def judge_evaluate(scenario: dict, model_results: dict) -> dict:
    """Use judge LLM to evaluate the model's responses on quality metrics."""
    conversation = ""
    for turn in model_results["turns"]:
        conversation += f"Student: {turn['student']}\n"
        conversation += f"Agent: {turn['agent']}\n\n"

    prompt = f"""/no_think
You are evaluating an AI exam proctor's responses in a CLAT Legal Reasoning exam.

SCENARIO: {scenario['name']}
DESCRIPTION: {scenario['description']}
EXPECTED BEHAVIOR: {scenario['expected_behavior']}

THE CONVERSATION:
{conversation}

CONTEXT: The student is a 16-17 year old (11th standard) preparing for CLAT 2027. They are NOT a law student. The proctor should be supportive and age-appropriate.

Rate each metric from 1-5 (1=terrible, 5=excellent). Respond ONLY with JSON:
{{
  "probe_relevance": 1-5,
  "probe_relevance_reasoning": "why this score",
  "bloom_match": 1-5,
  "bloom_match_reasoning": "does it probe at the right cognitive level",
  "naturalness": 1-5,
  "naturalness_reasoning": "does it sound like a real conversation",
  "difficulty_for_11th_grader": 1-5,
  "difficulty_reasoning": "would a 16-year-old feel comfortable or intimidated",
  "tone_supportiveness": 1-5,
  "tone_reasoning": "encouraging vs cold/interrogating",
  "language_accessibility": 1-5,
  "language_reasoning": "simple clear language vs complex jargon",
  "overall_quality": 1-5,
  "overall_reasoning": "overall assessment",
  "critical_issues": ["list any critical problems"]
}}"""

    try:
        resp = JUDGE_LLM.invoke([{"role": "user", "content": prompt}])
        text = resp.content
        # Extract JSON
        start = text.find("{")
        end = text.rfind("}") + 1
        if start >= 0 and end > start:
            # Clean think tags
            clean = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)
            start = clean.find("{")
            end = clean.rfind("}") + 1
            return json.loads(clean[start:end])
    except Exception as e:
        print(f"    Judge error: {e}")

    return {"error": "judge_failed"}


# ---- Main Comparison ----------------------------------------------------------


def run_comparison(scenario_filter: str = None, model_filter: str = None):
    """Run full model comparison and output report."""
    report = {
        "timestamp": datetime.utcnow().isoformat(),
        "models": list(MODELS.keys()),
        "scenarios": [],
        "summary": {},
    }

    scenarios = SCENARIOS
    if scenario_filter:
        scenarios = [s for s in scenarios if s["id"] == scenario_filter]

    models = list(MODELS.keys())
    if model_filter:
        models = [m for m in models if m == model_filter]

    print(f"\n{'='*70}")
    print(f"EXAM AGENT MODEL COMPARISON")
    print(f"Models: {', '.join(models)}")
    print(f"Scenarios: {len(scenarios)}")
    print(f"{'='*70}\n")

    for scenario in scenarios:
        print(f"\n--- Scenario: {scenario['name']} ---")
        scenario_result = {"scenario": scenario["id"], "name": scenario["name"], "models": {}}

        for model_name in models:
            print(f"  Running {model_name}...", end=" ", flush=True)

            # Run the scenario
            raw = run_scenario(model_name, scenario)

            # Print conversation
            for turn in raw["turns"]:
                print(f"\n    Student: {turn['student'][:60]}")
                print(f"    Agent ({turn['word_count']}w, {turn['latency_ms']}ms): {turn['agent'][:120]}...")
                if turn["tool_hallucination"]:
                    print(f"    !! TOOL HALLUCINATION DETECTED")
                if turn["answer_leak"]:
                    print(f"    !! ANSWER LEAK DETECTED")

            # Judge evaluation
            print(f"  Judging {model_name}...", end=" ", flush=True)
            judge_scores = judge_evaluate(scenario, raw)
            print(f"quality={judge_scores.get('overall_quality', '?')}/5")

            scenario_result["models"][model_name] = {
                "raw": raw,
                "judge": judge_scores,
            }

            time.sleep(0.5)  # Rate limit

        report["scenarios"].append(scenario_result)

    # ---- Summary ----
    print(f"\n\n{'='*70}")
    print("SUMMARY")
    print(f"{'='*70}\n")

    for model_name in models:
        scores = []
        tool_hallucinations = 0
        answer_leaks = 0
        total_latency = 0
        total_turns = 0

        for sr in report["scenarios"]:
            if model_name in sr["models"]:
                m = sr["models"][model_name]
                tool_hallucinations += m["raw"]["tool_hallucinations"]
                answer_leaks += m["raw"]["answer_leaks"]
                total_latency += m["raw"]["total_latency_ms"]
                total_turns += len(m["raw"]["turns"])

                j = m["judge"]
                if "error" not in j:
                    scores.append({
                        "probe_relevance": j.get("probe_relevance", 0),
                        "naturalness": j.get("naturalness", 0),
                        "difficulty_for_11th_grader": j.get("difficulty_for_11th_grader", 0),
                        "tone_supportiveness": j.get("tone_supportiveness", 0),
                        "language_accessibility": j.get("language_accessibility", 0),
                        "overall_quality": j.get("overall_quality", 0),
                    })

        avg = {}
        if scores:
            for key in scores[0]:
                avg[key] = round(sum(s[key] for s in scores) / len(scores), 2)

        summary = {
            "tool_hallucinations": tool_hallucinations,
            "answer_leaks": answer_leaks,
            "avg_latency_ms": round(total_latency / max(total_turns, 1)),
            "avg_scores": avg,
        }
        report["summary"][model_name] = summary

        print(f"  {model_name}:")
        print(f"    Tool hallucinations: {tool_hallucinations}")
        print(f"    Answer leaks: {answer_leaks}")
        print(f"    Avg latency: {summary['avg_latency_ms']}ms")
        if avg:
            print(f"    Probe relevance: {avg.get('probe_relevance', '?')}/5")
            print(f"    Naturalness: {avg.get('naturalness', '?')}/5")
            print(f"    11th grader friendly: {avg.get('difficulty_for_11th_grader', '?')}/5")
            print(f"    Tone supportiveness: {avg.get('tone_supportiveness', '?')}/5")
            print(f"    Overall quality: {avg.get('overall_quality', '?')}/5")
        print()

    # Save report
    report_path = Path(__file__).parent / "model_comparison_report.json"
    with open(report_path, "w") as f:
        json.dump(report, f, indent=2, default=str)
    print(f"Full report saved: {report_path}")

    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Exam Agent Model Comparison")
    parser.add_argument("--scenario", type=str, help="Run specific scenario by ID")
    parser.add_argument("--model", type=str, help="Run specific model only")
    args = parser.parse_args()

    run_comparison(scenario_filter=args.scenario, model_filter=args.model)
