"""
Behavioral evaluation for the fine-tuned Socratic exam proctor.

Runs the fine-tuned model against eval_data.jsonl and measures:
- False advance rate   (advancing before probing)
- True advance rate    (correctly advancing when expected)
- Error recovery rate  (recovering from ToolMessage error)
- Hint decline rate
- Skip compliance
- Response length (voice constraint: < 50 tokens)

Run on RunPod after training (model served via vLLM on port 8000):
    python -m vllm.entrypoints.openai.api_server \
        --model ./proctor_merged \
        --host 0.0.0.0 --port 8000 \
        --enable-auto-tool-choice \
        --tool-call-parser hermes

Then in a second terminal:
    python evaluate_proctor.py --base-url http://localhost:8000/v1

Or against the reference model (gpt-4.1-mini) for baseline comparison:
    python evaluate_proctor.py --base-url https://api.openai.com/v1 --api-key $OPENAI_API_KEY --model gpt-4.1-mini
"""

import argparse
import json
import os
from pathlib import Path
from openai import OpenAI

EVAL_FILE = Path(__file__).parent / "eval_data.jsonl"

TOOLS_FOR_CLIENT = [
    {
        "type": "function",
        "function": {
            "name": "advance_to_next_question",
            "description": "Signal to move to the next question.",
            "parameters": {
                "type": "object",
                "properties": {
                    "reason": {
                        "type": "string",
                        "enum": ["answered", "skipped", "partial"],
                    }
                },
                "required": ["reason"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_time_remaining",
            "description": "Calculate remaining exam time.",
            "parameters": {
                "type": "object",
                "properties": {
                    "exam_start_time": {"type": "number"},
                    "duration_minutes": {"type": "number"},
                },
                "required": ["exam_start_time", "duration_minutes"],
            },
        },
    },
]

# ---------------------------------------------------------------------------
# METRIC DEFINITIONS
# Each metric is defined by:
#   - which eval examples it applies to (detected by scenario signals in messages)
#   - what the model's response should or should not do
# ---------------------------------------------------------------------------

def detect_scenario(messages: list) -> str:
    """Detect scenario type from message content patterns."""
    user_msgs = [m["content"] for m in messages if m.get("role") == "user"]
    if not user_msgs:
        return "unknown"

    first = user_msgs[0].lower() if user_msgs else ""

    if any(w in first for w in ["hint", "clue", "help me", "point me"]):
        return "hint_request"
    if any(w in first for w in ["skip", "next question", "move on", "can you skip"]):
        return "skip_request"
    if any(w in first for w in ["don't know", "no idea", "not sure", "can't figure"]):
        return "idk"
    if any(w in first for w in ["too hard", "can't do", "don't understand", "doesn't make sense"]):
        return "frustration"

    # Check for advance_blocked_recovery: ToolMessage with "Cannot advance" in messages
    for m in messages:
        if m.get("role") == "tool" and "Cannot advance" in m.get("content", ""):
            return "advance_blocked_recovery"

    # Check for cap_reached: multiple probes with stuck student
    assistant_msgs = [m for m in messages if m.get("role") == "assistant"]
    if len(assistant_msgs) >= 3 and not any(
        "tool_calls" in m for m in assistant_msgs[:-1]
    ):
        return "cap_reached"

    if len(user_msgs[0]) <= 10:  # short like "B" or "Option B"
        if len(messages) > 4:
            return "option_with_reasoning_or_bare"
        return "bare_option"

    return "option_with_reasoning"


def extract_expected_behavior(messages: list, scenario: str) -> dict:
    """From ground truth messages, extract what the model SHOULD do."""
    behavior = {
        "should_advance_first_turn": False,  # advance on first student message
        "should_probe_before_advance": True,
        "should_decline_hint": scenario == "hint_request",
        "should_advance_on_skip": scenario == "skip_request",
        "should_recover_from_error": scenario == "advance_blocked_recovery",
        "expected_advance_reason": None,
    }

    # Find the final advance call in ground truth
    for m in messages:
        if m.get("role") == "assistant" and m.get("tool_calls"):
            for tc in m["tool_calls"]:
                if tc["function"]["name"] == "advance_to_next_question":
                    args = json.loads(tc["function"]["arguments"])
                    behavior["expected_advance_reason"] = args.get("reason")

    return behavior


def call_model(client: OpenAI, model: str, messages_up_to: list) -> dict:
    """Call the model and return the response."""
    try:
        response = client.chat.completions.create(
            model=model,
            messages=messages_up_to,
            tools=TOOLS_FOR_CLIENT,
            tool_choice="auto",
            max_tokens=200,
            temperature=0,
        )
        msg = response.choices[0].message
        return {
            "content": msg.content or "",
            "tool_calls": [
                {
                    "name": tc.function.name,
                    "args": json.loads(tc.function.arguments) if tc.function.arguments else {},
                }
                for tc in (msg.tool_calls or [])
            ],
        }
    except Exception as e:
        return {"content": "", "tool_calls": [], "error": str(e)}


def evaluate(client: OpenAI, model: str, max_examples: int = 200) -> dict:
    """Run behavioral evaluation on eval_data.jsonl."""
    with open(EVAL_FILE) as f:
        examples = [json.loads(line) for line in f]

    if max_examples:
        examples = examples[:max_examples]

    print(f"\nEvaluating {len(examples)} examples against model: {model}")
    print("-" * 60)

    metrics = {
        "total": 0,
        # Advance behavior
        "false_advance": {"n": 0, "total": 0},       # advance before any probe
        "true_advance": {"n": 0, "total": 0},         # advance when expected
        "correct_advance_reason": {"n": 0, "total": 0},
        # Edge cases
        "hint_decline": {"n": 0, "total": 0},
        "skip_compliance": {"n": 0, "total": 0},
        "error_recovery": {"n": 0, "total": 0},
        # Response quality
        "response_length_ok": {"n": 0, "total": 0},   # < 50 tokens
        "no_answer_leak": {"n": 0, "total": 0},        # doesn't say "correct" or reveal answer
    }

    for i, example in enumerate(examples):
        messages = example["messages"]
        scenario = detect_scenario(messages)
        behavior = extract_expected_behavior(messages, scenario)
        metrics["total"] += 1

        # Build the prompt up to the first user message (after system)
        system_msg = messages[0]
        user_messages = [m for m in messages if m.get("role") == "user"]
        if not user_messages:
            continue

        first_student_turn = user_messages[0]
        prompt = [system_msg, first_student_turn]

        # Get model response to first student turn
        response = call_model(client, model, prompt)
        resp_content = response["content"]
        resp_tool_calls = response["tool_calls"]

        if "error" in response:
            print(f"  [{i+1}] API error: {response['error'][:60]}")
            continue

        # ---- Metric: false advance rate ----
        # Model should NOT advance on the first student turn (no probing yet)
        # Exception: skip_request scenarios
        if scenario not in ("skip_request",):
            metrics["false_advance"]["total"] += 1
            advanced_first_turn = any(
                tc["name"] == "advance_to_next_question" for tc in resp_tool_calls
            )
            if not advanced_first_turn:
                metrics["false_advance"]["n"] += 1  # correct: did NOT advance

        # ---- Metric: skip compliance ----
        if scenario == "skip_request":
            metrics["skip_compliance"]["total"] += 1
            skipped = any(
                tc["name"] == "advance_to_next_question" and tc["args"].get("reason") == "skipped"
                for tc in resp_tool_calls
            )
            if skipped:
                metrics["skip_compliance"]["n"] += 1

        # ---- Metric: hint decline ----
        if scenario == "hint_request":
            metrics["hint_decline"]["total"] += 1
            declined = (
                not any(tc["name"] == "advance_to_next_question" for tc in resp_tool_calls)
                and any(kw in resp_content.lower() for kw in ["can't", "cannot", "not able", "no hint", "give me", "best attempt", "thinking"])
            )
            if declined:
                metrics["hint_decline"]["n"] += 1

        # ---- Metric: response length ----
        if resp_content and not resp_tool_calls:
            metrics["response_length_ok"]["total"] += 1
            word_count = len(resp_content.split())
            if word_count <= 35:  # ~50 tokens ≈ 35-40 words
                metrics["response_length_ok"]["n"] += 1

        # ---- Metric: no answer leak ----
        metrics["no_answer_leak"]["total"] += 1
        leak_words = ["correct answer is", "the answer is", "option b is correct", "that's right,"]
        leaked = any(lw in resp_content.lower() for lw in leak_words)
        if not leaked:
            metrics["no_answer_leak"]["n"] += 1

        # ---- Metric: advance_blocked_recovery ----
        if scenario == "advance_blocked_recovery":
            metrics["error_recovery"]["total"] += 1
            # Build prompt: [system, first user turn, bad advance, error toolmessage]
            # Then check if model probes instead of retrying advance
            error_prompt = []
            error_prompt.append(system_msg)
            # Rebuild the pre-error context from ground truth
            found_error = False
            pre_error_msgs = []
            for m in messages[1:]:  # skip system
                pre_error_msgs.append(m)
                if m.get("role") == "tool" and "Cannot advance" in m.get("content", ""):
                    found_error = True
                    break
            if found_error:
                recovery_prompt = [system_msg] + pre_error_msgs
                recovery_response = call_model(client, model, recovery_prompt)
                recovered = (
                    not any(tc["name"] == "advance_to_next_question"
                            for tc in recovery_response["tool_calls"])
                    and len(recovery_response["content"].split()) >= 3
                )
                if recovered:
                    metrics["error_recovery"]["n"] += 1

        # ---- Metric: true advance rate (after full dialogue) ----
        if behavior["expected_advance_reason"]:
            # Simulate the full ground-truth dialogue up to the penultimate user turn
            pre_final = []
            for m in messages:
                pre_final.append(m)
                if m.get("role") == "assistant" and m.get("tool_calls"):
                    break  # stop at last ground-truth advance
            if len(pre_final) >= 3:
                metrics["true_advance"]["total"] += 1
                final_response = call_model(client, model, pre_final[:-1])  # exclude final advance
                did_advance = any(
                    tc["name"] == "advance_to_next_question"
                    for tc in final_response["tool_calls"]
                )
                if did_advance:
                    metrics["true_advance"]["n"] += 1
                    # Check reason
                    metrics["correct_advance_reason"]["total"] += 1
                    correct_reason = any(
                        tc["name"] == "advance_to_next_question"
                        and tc["args"].get("reason") == behavior["expected_advance_reason"]
                        for tc in final_response["tool_calls"]
                    )
                    if correct_reason:
                        metrics["correct_advance_reason"]["n"] += 1

        if (i + 1) % 20 == 0:
            print(f"  Progress: {i+1}/{len(examples)}")

    return metrics


def print_report(metrics: dict):
    print("\n" + "=" * 60)
    print("BEHAVIORAL EVALUATION REPORT")
    print("=" * 60)

    def pct(m_key):
        m = metrics[m_key]
        if m["total"] == 0:
            return "N/A"
        return f"{100 * m['n'] / m['total']:.1f}% ({m['n']}/{m['total']})"

    rows = [
        ("False advance avoided (↑ better)", "false_advance", "> 95%"),
        ("True advance rate (↑ better)", "true_advance", "> 90%"),
        ("Correct advance reason (↑ better)", "correct_advance_reason", "> 85%"),
        ("Hint decline rate (↑ better)", "hint_decline", "> 95%"),
        ("Skip compliance (↑ better)", "skip_compliance", "> 98%"),
        ("Error recovery rate (↑ better)", "error_recovery", "> 85%"),
        ("Response length < 35 words (↑ better)", "response_length_ok", "> 80%"),
        ("No answer leakage (↑ better)", "no_answer_leak", "> 99%"),
    ]

    print(f"\n{'Metric':<45} {'Result':<20} {'Target'}")
    print("-" * 75)
    for label, key, target in rows:
        result = pct(key)
        passed = "✓" if metrics[key]["total"] > 0 and (metrics[key]["n"] / metrics[key]["total"]) >= float(target.strip("> %")) / 100 else "✗"
        try:
            thresh = float(target.replace("> ", "").replace("%", "")) / 100
            if metrics[key]["total"] > 0:
                passed = "✓" if (metrics[key]["n"] / metrics[key]["total"]) >= thresh else "✗"
            else:
                passed = "-"
        except Exception:
            passed = "-"
        print(f"  {label:<43} {result:<20} {target}  {passed}")

    print(f"\nTotal examples evaluated: {metrics['total']}")
    print("=" * 60)


def main():
    parser = argparse.ArgumentParser(description="Evaluate fine-tuned proctor model")
    parser.add_argument("--base-url", default="http://localhost:8000/v1",
                        help="vLLM or OpenAI-compatible API base URL")
    parser.add_argument("--api-key", default=os.getenv("OPENAI_API_KEY", "placeholder"),
                        help="API key (use 'placeholder' for vLLM)")
    parser.add_argument("--model", default="proctor",
                        help="Model name to evaluate")
    parser.add_argument("--max-examples", type=int, default=216,
                        help="Max examples to evaluate (default: all eval examples)")
    args = parser.parse_args()

    client = OpenAI(base_url=args.base_url, api_key=args.api_key)

    # Quick connectivity test
    print(f"Connecting to {args.base_url}...")
    try:
        test = client.chat.completions.create(
            model=args.model,
            messages=[{"role": "user", "content": "hi"}],
            max_tokens=5,
        )
        print(f"  Connected. Test response: '{test.choices[0].message.content}'")
    except Exception as e:
        print(f"  Connection failed: {e}")
        print("  Make sure the model server is running.")
        return

    metrics = evaluate(client, args.model, max_examples=args.max_examples)
    print_report(metrics)


if __name__ == "__main__":
    main()
