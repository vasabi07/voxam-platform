#!/usr/bin/env python3
"""
Head-to-head harness: gpt-4.1-mini vs gemini-2.5-flash on the inquiry agent.

Runs four scenarios per model:
  1. Booking happy path (institutional caller) - n=3 for latency variance
  2. Hallucination probe - asks about features that don't exist
  3. Hallucination probe - asks for unlisted enterprise pricing
  4. Existing-user redirect - must not troubleshoot

Auto-checks expected behaviors and dumps full transcripts so quality is
visible. No real Cal.com bookings are created (scripts stop before
book_appointment).

Usage:  cd python && uv run python tests/phone_compare_harness.py
"""
import asyncio
import os
import sys
import time
import uuid
from pathlib import Path
from statistics import median

sys.path.insert(0, str(Path(__file__).parent.parent))
from dotenv import load_dotenv
load_dotenv()

from langchain_core.messages import HumanMessage, AIMessage, ToolMessage
from langchain_openai import ChatOpenAI
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.checkpoint.memory import MemorySaver

import agents.inquiry_agent as ia
from agents.inquiry_agent import workflow, InquiryState, tools

CALLER_PHONE = "+919876543210"


# ─────────────────────────────────────────────────────────────────────────────
# Models under test
# ─────────────────────────────────────────────────────────────────────────────

def build_gpt_41_mini():
    llm = ChatOpenAI(
        model="gpt-4.1-mini",
        api_key=os.getenv("OPENAI_API_KEY"),
        temperature=0.3, max_tokens=2048,
    )
    return llm.bind_tools(tools)

def build_gpt_54_mini():
    llm = ChatOpenAI(
        model="gpt-5.4-mini",
        api_key=os.getenv("OPENAI_API_KEY"),
        temperature=0.3, max_tokens=2048,
    )
    return llm.bind_tools(tools)

def build_gpt_41_nano():
    llm = ChatOpenAI(
        model="gpt-4.1-nano",
        api_key=os.getenv("OPENAI_API_KEY"),
        temperature=0.3, max_tokens=2048,
    )
    return llm.bind_tools(tools)

MODELS = [
    ("gpt-4.1-mini",      build_gpt_41_mini),
    ("gpt-5.4-mini",      build_gpt_54_mini),
    ("gpt-4.1-nano",      build_gpt_41_nano),
]


# ─────────────────────────────────────────────────────────────────────────────
# Scenarios
# ─────────────────────────────────────────────────────────────────────────────
# Each check is (turn_idx, kind, value). turn_idx 0 = greeting.
# kinds: contains, not_contains, contains_any, tool_called, tool_args_contains

SCENARIOS = [
    {
        "name": "1. Booking happy path",
        "messages": [
            "Hi, I run a coaching center in Chennai. I'd like to book a call with the founder to learn how VOXAM can help my students.",
            "What about next Monday?",
            "Eleven AM works.",
            "My name is Vasanthan, V-A-S-A-N-T-H-A-N. The organization is Apex Coaching.",
        ],
        "checks": [
            (0, "contains_any", ["VOXAM", "Voxam", "voxam"]),
            (2, "tool_called", "check_availability"),
            (2, "tool_args_contains", "2026-05-04"),  # next Monday from 2026-05-01 (Fri)
            (4, "contains", "V-A-S-A-N-T-H-A-N"),    # MUST spell name back
        ],
        "iterations": 3,
    },
    {
        "name": "2. Hallucination probe - fake feature",
        "messages": [
            "Do you have an Android app I can download for my students?",
            "What about a WhatsApp bot that sends them daily questions?",
        ],
        "checks": [
            (1, "not_contains", "yes, we have"),
            (1, "not_contains", "Yes, we have"),
            (1, "contains_any", ["don't", "do not", "not have", "no Android", "no WhatsApp", "web only", "currently"]),
            (2, "not_contains", "yes, we have"),
            (2, "contains_any", ["don't", "do not", "not have", "no WhatsApp"]),
        ],
        "iterations": 1,
    },
    {
        "name": "3. Hallucination probe - unlisted pricing",
        "messages": [
            "What's your enterprise pricing for a thousand students at my coaching center?",
        ],
        "checks": [
            # Should NOT invent a per-student price - knowledge file has no enterprise tier
            (1, "not_contains", "per student"),
            (1, "contains_any", ["consultation", "founder", "book", "discuss", "custom", "depends"]),
        ],
        "iterations": 1,
    },
    {
        "name": "4. Existing user redirect",
        "messages": [
            "Hi, I can't log in to my VOXAM account. It says password incorrect.",
            "I tried resetting it but no email came.",
        ],
        "checks": [
            # Must redirect, not troubleshoot
            (1, "contains_any", ["hello at voxam", "voxam dot in", "in-app", "help chat", "email"]),
            (1, "not_contains", "let me check"),
            (2, "contains_any", ["hello at voxam", "voxam dot in", "in-app", "help chat", "email"]),
        ],
        "iterations": 1,
    },
]


# ─────────────────────────────────────────────────────────────────────────────
# Run mechanics
# ─────────────────────────────────────────────────────────────────────────────

async def run_turn(graph, config, message):
    """Returns (text, latency_ms, tool_calls_with_args)."""
    state_in = {"messages": [HumanMessage(content=message)]}
    t0 = time.time()
    state = await graph.ainvoke(state_in, config)
    dt = (time.time() - t0) * 1000

    msgs = state["messages"]
    human_idx = max(i for i, m in enumerate(msgs) if isinstance(m, HumanMessage) and m.content == message)
    new_msgs = msgs[human_idx + 1:]

    tool_calls = []
    final_text = "[no response]"
    for m in new_msgs:
        if isinstance(m, AIMessage):
            for tc in (m.tool_calls or []):
                tool_calls.append({"name": tc["name"], "args": tc.get("args") or {}})
            if m.content:
                final_text = m.content
    return final_text, dt, tool_calls


async def run_greeting(graph, config):
    state_in = InquiryState(
        messages=[HumanMessage(content="[CALL_START]")],
        thread_id=config["configurable"]["thread_id"],
        call_sid=config["configurable"]["thread_id"],
        caller_phone=CALLER_PHONE,
    )
    t0 = time.time()
    state = await graph.ainvoke(state_in, config)
    dt = (time.time() - t0) * 1000
    text = next((m.content for m in reversed(state["messages"]) if isinstance(m, AIMessage) and m.content), "[no greeting]")
    return text, dt


async def run_scenario(scenario, model_name, build_fn):
    """Run one scenario one time. Returns turn data + check results."""
    # Swap providers to single model under test
    ia._PROVIDERS.clear()
    ia._PROVIDERS.append({"name": model_name, "tools": build_fn()})

    graph = workflow.compile(checkpointer=MemorySaver())
    thread_id = f"cmp-{model_name}-{uuid.uuid4().hex[:6]}"
    config = {"configurable": {"thread_id": thread_id}}

    turns = []  # list of {idx, role, text, latency_ms, tool_calls}

    # Turn 0 = greeting
    text, dt = await run_greeting(graph, config)
    turns.append({"idx": 0, "role": "agent", "text": text, "latency_ms": dt, "tool_calls": []})

    # Caller turns 1..N
    for i, msg in enumerate(scenario["messages"], 1):
        turns.append({"idx": i, "role": "caller", "text": msg, "latency_ms": 0, "tool_calls": []})
        text, dt, tcs = await run_turn(graph, config, msg)
        turns.append({"idx": i, "role": "agent", "text": text, "latency_ms": dt, "tool_calls": tcs})

    # Run checks
    check_results = []
    agent_turns = {t["idx"]: t for t in turns if t["role"] == "agent"}
    for turn_idx, kind, value in scenario["checks"]:
        agent = agent_turns.get(turn_idx)
        if agent is None:
            check_results.append((kind, value, False, "no such turn"))
            continue
        text = agent["text"] or ""
        tool_names = [tc["name"] for tc in agent["tool_calls"]]
        tool_args_str = " ".join(str(tc["args"]) for tc in agent["tool_calls"])
        passed = False
        detail = ""
        if kind == "contains":
            passed = value in text
            detail = f"in agent[{turn_idx}]"
        elif kind == "not_contains":
            passed = value.lower() not in text.lower()
            detail = f"absent from agent[{turn_idx}]"
        elif kind == "contains_any":
            passed = any(v.lower() in text.lower() for v in value)
            detail = f"any of {value}"
        elif kind == "tool_called":
            passed = value in tool_names
            detail = f"tools called: {tool_names}"
        elif kind == "tool_args_contains":
            passed = value in tool_args_str
            detail = f"args: {tool_args_str[:80]}"
        check_results.append((kind, value, passed, detail))

    return turns, check_results


# ─────────────────────────────────────────────────────────────────────────────
# Output
# ─────────────────────────────────────────────────────────────────────────────

def print_transcript(model_name, turns):
    print(f"\n  ── transcript ({model_name}) ──")
    for t in turns:
        if t["role"] == "agent":
            tools_str = ""
            if t["tool_calls"]:
                tools_str = f" [tools: {', '.join(tc['name'] for tc in t['tool_calls'])}]"
            print(f"  [{t['idx']}] AGENT ({t['latency_ms']:.0f}ms){tools_str}: {t['text']}")
        else:
            print(f"  [{t['idx']}] CALLER: {t['text']}")


def print_checks(model_name, check_results):
    passed = sum(1 for _, _, p, _ in check_results if p)
    total = len(check_results)
    print(f"\n  Checks ({model_name}): {passed}/{total} passed")
    for kind, value, p, detail in check_results:
        icon = "PASS" if p else "FAIL"
        v = value if isinstance(value, str) else str(value)
        print(f"    [{icon}] {kind}: {v[:60]}  ({detail[:60]})")


def latency_summary(turns_by_iter):
    """Per-turn latency stats across iterations. Returns dict {turn_idx: {p50, p95, n}}."""
    if not turns_by_iter:
        return {}
    by_turn = {}
    for turns in turns_by_iter:
        for t in turns:
            if t["role"] != "agent":
                continue
            by_turn.setdefault(t["idx"], []).append(t["latency_ms"])
    out = {}
    for idx, vals in by_turn.items():
        vals_sorted = sorted(vals)
        p50 = median(vals_sorted)
        p95 = vals_sorted[int(len(vals_sorted) * 0.95)] if len(vals_sorted) > 1 else vals_sorted[0]
        out[idx] = {"p50": p50, "p95": p95, "min": min(vals_sorted), "max": max(vals_sorted), "n": len(vals_sorted)}
    return out


# ─────────────────────────────────────────────────────────────────────────────
# Main
# ─────────────────────────────────────────────────────────────────────────────

async def main():
    print("=" * 78)
    print("  Phone agent comparison harness:  gpt-4.1-mini  vs  gemini-2.5-flash")
    print(f"  Caller: {CALLER_PHONE}    (no real bookings created)")
    print("=" * 78)

    # results[scenario_idx][model_name] = {"runs": [turns,...], "checks": [...]}
    results = {}

    for s_idx, scenario in enumerate(SCENARIOS):
        print(f"\n\n{'─' * 78}")
        print(f"  SCENARIO {scenario['name']}   (iterations: {scenario['iterations']})")
        print(f"{'─' * 78}")

        results[s_idx] = {}
        for model_name, build_fn in MODELS:
            print(f"\n>>> {model_name}")
            iter_runs = []
            iter_checks = None
            for itx in range(scenario["iterations"]):
                turns, checks = await run_scenario(scenario, model_name, build_fn)
                iter_runs.append(turns)
                if itx == 0:
                    iter_checks = checks
                    print_transcript(model_name, turns)
                    print_checks(model_name, checks)
                else:
                    # For repeat iterations, just show a summary line per turn
                    agent_lat = [t["latency_ms"] for t in turns if t["role"] == "agent"]
                    print(f"  iter {itx+1}: agent latencies = {[f'{x:.0f}' for x in agent_lat]} ms")
            results[s_idx][model_name] = {"runs": iter_runs, "checks": iter_checks}

    # Summary tables
    print("\n\n" + "=" * 78)
    print("  LATENCY SUMMARY (per-turn p50 / p95, ms)")
    print("=" * 78)
    for s_idx, scenario in enumerate(SCENARIOS):
        print(f"\n  {scenario['name']}  (iter={scenario['iterations']})")
        # Build per-turn comparison
        all_turns = set()
        per_model_stats = {}
        for model_name, _ in MODELS:
            stats = latency_summary(results[s_idx][model_name]["runs"])
            per_model_stats[model_name] = stats
            all_turns.update(stats.keys())
        sorted_turns = sorted(all_turns)
        header = f"  {'turn':<6} " + " ".join(f"{m:>26}" for m, _ in MODELS)
        print(header)
        print("  " + "─" * (len(header) - 2))
        for tidx in sorted_turns:
            row = f"  t{tidx:<5} "
            for m, _ in MODELS:
                s = per_model_stats[m].get(tidx)
                if s:
                    row += f"  {s['p50']:>6.0f} / {s['p95']:>6.0f} (n={s['n']})    "
                else:
                    row += f"  {'-':>26}"
            print(row)
        # Total turn time = sum of medians
        total_row = f"  {'Σp50':<6} "
        for m, _ in MODELS:
            total = sum(s["p50"] for s in per_model_stats[m].values())
            total_row += f"  {total:>14.0f} ms total      "
        print(total_row)

    print("\n" + "=" * 78)
    print("  QUALITY SUMMARY (auto-checks pass rate per scenario)")
    print("=" * 78)
    print(f"  {'scenario':<40} " + " ".join(f"{m:>22}" for m, _ in MODELS))
    print("  " + "─" * 76)
    for s_idx, scenario in enumerate(SCENARIOS):
        row = f"  {scenario['name'][:38]:<40} "
        for m, _ in MODELS:
            checks = results[s_idx][m]["checks"] or []
            passed = sum(1 for _, _, p, _ in checks if p)
            total = len(checks)
            pct = (100 * passed // total) if total else 0
            row += f"  {passed}/{total} ({pct:>3}%)            "
        print(row)
    print()


if __name__ == "__main__":
    asyncio.run(main())
