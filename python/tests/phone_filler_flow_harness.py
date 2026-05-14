#!/usr/bin/env python3
"""
Phone-agent FLOW harness: shows the full concatenated audio script per turn
(filler phrase + main response) so we can judge whether the parallel filler
creates awkward "Just a sec... [direct answer]" sequences on solo turns.

For each turn we show:
  CALLER: ...
  FILLER: <what the filler LLM would speak>
  MAIN:   <what the main agent says>
  STITCHED:  "<FILLER> <MAIN>"   ← what the caller actually hears
  VERDICT:   solo/tool, awkward?

Usage: cd python && uv run python tests/phone_filler_flow_harness.py
"""
import asyncio
import os
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from dotenv import load_dotenv
load_dotenv()

from langchain_core.messages import HumanMessage, AIMessage, ToolMessage
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import MemorySaver

import agents.inquiry_agent as ia
from agents.inquiry_agent import workflow, InquiryState, tools
import phone.twilio_handler as h
h._filler_llm = None  # ensure clean cache
from phone.twilio_handler import _generate_filler_phrase

CALLER_PHONE = "+919876543210"

# Force gpt-4.1-mini for main agent (matches production)
_main = ChatOpenAI(model="gpt-4.1-mini", api_key=os.getenv("OPENAI_API_KEY"), temperature=0.3, max_tokens=2048)
ia._PROVIDERS.clear()
ia._PROVIDERS.append({"name": "gpt-4.1-mini", "tools": _main.bind_tools(tools)})


# Five SOLO turns (no tool call expected) + a few TOOL turns mixed in.
# For each turn we want to expose how filler sounds when stitched.
SCENARIOS = [
    {"label": "Solo: greeting question",
     "messages": ["Hi, what is VOXAM exactly?"],
     "expect_tool": False},
    {"label": "Solo: pricing question",
     "messages": ["What's the pricing?"],
     "expect_tool": False},
    {"label": "Solo: language support",
     "messages": ["Do you support Hindi?"],
     "expect_tool": False},
    {"label": "Solo: existing-user redirect",
     "messages": ["I can't log in to my account."],
     "expect_tool": False},
    {"label": "Solo: hallucination probe",
     "messages": ["Do you have an Android app?"],
     "expect_tool": False},
    {"label": "Tool: booking date",
     "messages": [
         "I run a coaching center and want to book a consultation.",
         "What about next Monday?",  # this triggers check_availability
     ],
     "expect_tool": True},
]


async def run_turn(graph, config, message: str, recent_fillers: list[str]):
    """Run one caller turn and capture both: the filler that WOULD play, and the main response."""
    # Fire filler in parallel (just like production)
    filler_task = asyncio.create_task(_generate_filler_phrase(recent_fillers))

    # Run main agent (synchronous wait - we want full text not streaming)
    state_in = {"messages": [HumanMessage(content=message)]}
    t0 = time.time()
    state = await graph.ainvoke(state_in, config)
    main_dt = (time.time() - t0) * 1000

    # Collect filler result (with timeout)
    try:
        filler = await asyncio.wait_for(filler_task, timeout=2.5)
    except asyncio.TimeoutError:
        filler_task.cancel()
        filler = None

    # Walk new messages to find tool calls + final response
    msgs = state["messages"]
    human_idx = max(i for i, m in enumerate(msgs) if isinstance(m, HumanMessage) and m.content == message)
    new_msgs = msgs[human_idx + 1:]

    tool_calls = []
    final_text = "[no response]"
    for m in new_msgs:
        if isinstance(m, AIMessage):
            for tc in (m.tool_calls or []):
                tool_calls.append(tc["name"])
            if m.content:
                final_text = m.content

    return {
        "filler": filler,
        "main": final_text,
        "tools": tool_calls,
        "main_ms": main_dt,
    }


def assess_awkwardness(filler: str | None, main: str, was_tool_turn: bool) -> tuple[str, str]:
    """Heuristic awkwardness check. Returns (verdict, note)."""
    if filler is None:
        return ("OK", "no filler played, main response only")

    # Detect "waiting" semantics in filler
    waiting_words = ["sec", "moment", "minute", "hold on", "just a", "one ", "wait", "hang", "give me"]
    filler_implies_waiting = any(w in filler.lower() for w in waiting_words)

    # Solo turn + waiting filler = AWKWARD
    if not was_tool_turn and filler_implies_waiting:
        return ("AWKWARD", f"filler implies waiting ('{filler}'), but main answers directly without delay")

    # Tool turn + waiting filler = NATURAL
    if was_tool_turn and filler_implies_waiting:
        return ("NATURAL", "filler matches the actual tool wait")

    # Solo turn + non-waiting filler = OK (just an ack)
    if not was_tool_turn and not filler_implies_waiting:
        return ("OK-ish", "filler is a brief ack without implying delay")

    # Tool turn + non-waiting filler = NATURAL
    return ("NATURAL", "brief ack before tool call")


async def main():
    graph = workflow.compile(checkpointer=MemorySaver())
    print("=" * 80)
    print("  PHONE FILLER FLOW HARNESS  (gpt-4.1-mini main + Cerebras gpt-oss-120b filler)")
    print("=" * 80)

    n_awkward = 0
    n_natural = 0
    n_ok = 0
    n_total_filler = 0
    n_no_filler = 0

    for scenario in SCENARIOS:
        thread_id = f"flow-{uuid.uuid4().hex[:6]}"
        config = {"configurable": {"thread_id": f"phone:{thread_id}"}}
        recent_fillers: list[str] = []

        # Greeting (always)
        await graph.ainvoke(InquiryState(
            messages=[HumanMessage(content="[CALL_START]")],
            thread_id=f"phone:{thread_id}",
            call_sid=thread_id,
            caller_phone=CALLER_PHONE,
        ), config)

        print(f"\n{'─' * 80}")
        print(f"  {scenario['label']}")
        print(f"{'─' * 80}")

        for msg in scenario["messages"]:
            r = await run_turn(graph, config, msg, recent_fillers)
            if r["filler"]:
                recent_fillers.append(r["filler"])
                n_total_filler += 1
            else:
                n_no_filler += 1

            # The actual perceived turn = filler then main
            stitched = f"{r['filler']} {r['main']}" if r["filler"] else r["main"]

            # Determine if this turn was actually a tool turn (regardless of script expectation)
            was_tool = bool(r["tools"])
            verdict, note = assess_awkwardness(r["filler"], r["main"], was_tool)

            if verdict == "AWKWARD":
                n_awkward += 1
            elif verdict == "NATURAL":
                n_natural += 1
            else:
                n_ok += 1

            print(f"\n  CALLER: {msg}")
            print(f"  FILLER: {r['filler']!r}")
            if r["tools"]:
                print(f"  TOOLS:  {r['tools']}")
            print(f"  MAIN:   {r['main']}")
            print(f"\n  >>> STITCHED (what caller hears):")
            print(f"      {stitched}")
            print(f"\n  >>> [{verdict}] {note}")

    print("\n" + "=" * 80)
    print("  SUMMARY")
    print("=" * 80)
    total = n_awkward + n_natural + n_ok
    print(f"  Total turns:           {total + n_no_filler}")
    print(f"  Filler played:         {n_total_filler}")
    print(f"  Filler not played:     {n_no_filler} (race-guard or LLM failure)")
    print(f"  Awkward stitches:      {n_awkward}  (waiting filler before direct answer)")
    print(f"  Natural stitches:      {n_natural}  (waiting filler before tool/long delay)")
    print(f"  OK-ish stitches:       {n_ok}  (non-waiting ack)")


if __name__ == "__main__":
    asyncio.run(main())
