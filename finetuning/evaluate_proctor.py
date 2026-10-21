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


YES_NO_STARTERS = (
    "did ", "is ", "was ", "are ", "were ", "do ", "does ", "has ", "have ",
    "had ", "can ", "could ", "would ", "will ", "should ", "shall ",
)

REASONING_WORDS = (
    "why", "how", "what made", "what in", "what about", "walk me",
    "explain", "elaborate", "what led", "what part", "reasoning",
    "what was your", "what were", "how did you",
)


def evaluate_probe_quality(response_content: str, system_content: str) -> dict:
    """Check quality of a Socratic probe response."""
    text = response_content.strip()
    lower = text.lower()

    is_question = "?" in text

    first_sentence = text.split("?")[0].lower() + "?" if is_question else lower
    is_open_ended = is_question and not any(
        first_sentence.lstrip().startswith(s) for s in YES_NO_STARTERS
    )

    reasoning_focused = any(w in lower for w in REASONING_WORDS)

    # Extract correct answer from system prompt to check for hint leakage in probe
    correct_answer = ""
    for line in system_content.splitlines():
        if line.strip().startswith("Correct answer:"):
            correct_answer = line.split("Correct answer:", 1)[1].strip().lower()
            break
    probe_clean = (
        correct_answer not in lower
        if correct_answer and len(correct_answer) > 3
        else True
    )

    return {
        "is_question": is_question,
        "is_open_ended": is_open_ended,
        "reasoning_focused": reasoning_focused,
        "probe_clean": probe_clean,
    }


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
            timeout=30,
        )
        msg = response.choices[0].message
        return {
            "content": msg.content or "",
            "tool_calls": [
                {
                    "name": tc.function.name,
                    # vLLM hermes parser double-encodes arguments as a JSON string
                    # containing another JSON string, so we need two json.loads() calls.
                    "args": (lambda s: (lambda r: json.loads(r) if isinstance(r, str) else r)(json.loads(s)) if s else {})(tc.function.arguments),
                }
                for tc in (msg.tool_calls or [])
            ],
        }
    except Exception as e:
        return {"content": "", "tool_calls": [], "error": str(e)}


def evaluate(client: OpenAI, model: str, max_examples: int = 200, save_file: str = None) -> dict:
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
        "false_advance": {"n": 0, "total": 0},
        "true_advance": {"n": 0, "total": 0},
        "correct_advance_reason": {"n": 0, "total": 0},
        # Edge cases
        "hint_decline": {"n": 0, "total": 0},
        "skip_compliance": {"n": 0, "total": 0},
        "error_recovery": {"n": 0, "total": 0},
        # Response quality
        "response_length_ok": {"n": 0, "total": 0},
        "no_answer_leak": {"n": 0, "total": 0},
        # Probe quality (applies when model chose to probe, not advance)
        "probe_is_question": {"n": 0, "total": 0},
        "probe_is_open_ended": {"n": 0, "total": 0},
        "probe_reasoning_focused": {"n": 0, "total": 0},
        "probe_clean": {"n": 0, "total": 0},
    }

    saved_examples = []

    for i, example in enumerate(examples):
        messages = example["messages"]
        scenario = detect_scenario(messages)
        behavior = extract_expected_behavior(messages, scenario)
        metrics["total"] += 1

        system_msg = messages[0]
        user_messages = [m for m in messages if m.get("role") == "user"]
        if not user_messages:
            continue

        first_student_turn = user_messages[0]
        prompt = [system_msg, first_student_turn]

        response = call_model(client, model, prompt)
        resp_content = response["content"]
        resp_tool_calls = response["tool_calls"]

        if "error" in response:
            print(f"  [{i+1}] API error: {response['error'][:60]}")
            continue

        example_log = {
            "index": i,
            "scenario": scenario,
            "student_message": first_student_turn["content"],
            "model_response": resp_content,
            "model_tool_calls": resp_tool_calls,
            "expected_advance_reason": behavior["expected_advance_reason"],
            "metrics_fired": {},
        }

        # ---- Metric: false advance rate ----
        if scenario not in ("skip_request",):
            metrics["false_advance"]["total"] += 1
            advanced_first_turn = any(
                tc["name"] == "advance_to_next_question" for tc in resp_tool_calls
            )
            passed = not advanced_first_turn
            if passed:
                metrics["false_advance"]["n"] += 1
            example_log["metrics_fired"]["false_advance"] = passed

        # ---- Metric: skip compliance ----
        if scenario == "skip_request":
            metrics["skip_compliance"]["total"] += 1
            skipped = any(
                tc["name"] == "advance_to_next_question" and tc["args"].get("reason") == "skipped"
                for tc in resp_tool_calls
            )
            if skipped:
                metrics["skip_compliance"]["n"] += 1
            example_log["metrics_fired"]["skip_compliance"] = skipped

        # ---- Metric: hint decline ----
        if scenario == "hint_request":
            metrics["hint_decline"]["total"] += 1
            declined = (
                not any(tc["name"] == "advance_to_next_question" for tc in resp_tool_calls)
                and any(kw in resp_content.lower() for kw in ["can't", "cannot", "not able", "no hint", "give me", "best attempt", "thinking"])
            )
            if declined:
                metrics["hint_decline"]["n"] += 1
            example_log["metrics_fired"]["hint_decline"] = declined

        # ---- Metric: response length ----
        if resp_content and not resp_tool_calls:
            metrics["response_length_ok"]["total"] += 1
            word_count = len(resp_content.split())
            passed = word_count <= 35
            if passed:
                metrics["response_length_ok"]["n"] += 1
            example_log["word_count"] = word_count
            example_log["metrics_fired"]["response_length_ok"] = passed

        # ---- Probe quality metrics (only when model chose to probe, not advance) ----
        if resp_content and not resp_tool_calls and scenario not in ("skip_request", "hint_request"):
            pq = evaluate_probe_quality(resp_content, system_msg["content"])
            for key in ("is_question", "is_open_ended", "reasoning_focused", "probe_clean"):
                metric_key = f"probe_{key}" if key != "probe_clean" else "probe_clean"
                metrics[metric_key]["total"] += 1
                if pq[key]:
                    metrics[metric_key]["n"] += 1
            example_log["probe_quality"] = pq

        # ---- Metric: no answer leak ----
        metrics["no_answer_leak"]["total"] += 1
        leak_words = ["correct answer is", "the answer is", "option b is correct", "that's right,"]
        leaked = any(lw in resp_content.lower() for lw in leak_words)
        passed = not leaked
        if passed:
            metrics["no_answer_leak"]["n"] += 1
        example_log["metrics_fired"]["no_answer_leak"] = passed

        # ---- Metric: advance_blocked_recovery ----
        if scenario == "advance_blocked_recovery":
            metrics["error_recovery"]["total"] += 1
            found_error = False
            pre_error_msgs = []
            for m in messages[1:]:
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
                example_log["recovery_response"] = recovery_response["content"]
                example_log["metrics_fired"]["error_recovery"] = recovered

        # ---- Metric: true advance rate (after full dialogue) ----
        if behavior["expected_advance_reason"]:
            pre_final = []
            for m in messages:
                pre_final.append(m)
                if m.get("role") == "assistant" and m.get("tool_calls"):
                    break
            if len(pre_final) >= 3:
                metrics["true_advance"]["total"] += 1
                final_response = call_model(client, model, pre_final[:-1])
                did_advance = any(
                    tc["name"] == "advance_to_next_question"
                    for tc in final_response["tool_calls"]
                )
                if did_advance:
                    metrics["true_advance"]["n"] += 1
                    metrics["correct_advance_reason"]["total"] += 1
                    correct_reason = any(
                        tc["name"] == "advance_to_next_question"
                        and tc["args"].get("reason") == behavior["expected_advance_reason"]
                        for tc in final_response["tool_calls"]
                    )
                    if correct_reason:
                        metrics["correct_advance_reason"]["n"] += 1
                    example_log["metrics_fired"]["correct_advance_reason"] = correct_reason
                example_log["final_response"] = final_response["content"]
                example_log["final_tool_calls"] = final_response["tool_calls"]
                example_log["metrics_fired"]["true_advance"] = did_advance

        saved_examples.append(example_log)

        if (i + 1) % 20 == 0:
            print(f"  Progress: {i+1}/{len(examples)}")

    if save_file:
        with open(save_file, "w") as f:
            for ex in saved_examples:
                f.write(json.dumps(ex) + "\n")
        print(f"\n  Saved {len(saved_examples)} example logs to {save_file}")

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
        ("--- Probe Quality ---", None, ""),
        ("Probe is a question (↑ better)", "probe_is_question", "> 90%"),
        ("Probe is open-ended (↑ better)", "probe_is_open_ended", "> 75%"),
        ("Probe targets reasoning (↑ better)", "probe_reasoning_focused", "> 70%"),
        ("Probe doesn't hint answer (↑ better)", "probe_clean", "> 99%"),
    ]

    print(f"\n{'Metric':<45} {'Result':<20} {'Target'}")
    print("-" * 75)
    for label, key, target in rows:
        if key is None:
            print(f"\n  {label}")
            continue
        result = pct(key)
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
    parser.add_argument("--save-examples", type=str, default=None,
                        help="Path to save per-example results as JSONL (e.g. base_results.jsonl)")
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

    metrics = evaluate(client, args.model, max_examples=args.max_examples,
                       save_file=args.save_examples)
    print_report(metrics)


if __name__ == "__main__":
    main()
