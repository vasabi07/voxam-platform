#!/usr/bin/env python3
"""
Text-only phone (inquiry) agent test harness — no STT/TTS/Twilio.

Drives the inquiry_agent LangGraph directly with scripted caller messages,
forces gpt-4.1-mini, prints latency per turn including intermediate
tool-call AIMessages and the second LLM response after the tool result.

Usage:
    cd python && uv run python tests/phone_text_harness.py
"""

import sys
import time
import uuid
import asyncio
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import os
from dotenv import load_dotenv
load_dotenv()

from langchain_core.messages import HumanMessage, AIMessage, ToolMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.checkpoint.memory import MemorySaver

import agents.inquiry_agent as ia
from agents.inquiry_agent import workflow, InquiryState, tools

CALLER_PHONE = "+919876543210"
MODEL_NAME = os.getenv("PHONE_HARNESS_MODEL", "gpt-4.1-mini")


# Force a single provider for repeatable measurement
if MODEL_NAME.startswith("gpt-"):
    from langchain_openai import ChatOpenAI
    _llm = ChatOpenAI(model=MODEL_NAME, api_key=os.getenv("OPENAI_API_KEY"), temperature=0.3, max_tokens=2048)
else:
    _llm = ChatGoogleGenerativeAI(
        model=MODEL_NAME,
        google_api_key=os.getenv("GEMINI_API_KEY"),
        temperature=0.3,
        max_output_tokens=2048,
        thinking_budget=0,
    )
ia._PROVIDERS.clear()
ia._PROVIDERS.append({"name": MODEL_NAME, "tools": _llm.bind_tools(tools)})

graph = workflow.compile(checkpointer=MemorySaver())


# Scripted inbound institutional caller. Stops before book_appointment so no real
# Cal.com meeting is created.
SCRIPT = [
    "Hi, I run a coaching center in Chennai and I'd like to book a call to learn how VOXAM can help my students.",
    "Tomorrow works for me.",                  # triggers check_availability
    "Eleven AM works.",                         # picks slot
    "My name is Vasanthan, V-A-S-A-N-T-H-A-N. The organization is Apex Coaching.",
]


async def run_turn(message: str, config: dict, turn: int):
    """Send one caller message. Print intermediate + final messages with timing."""
    print(f"\n  [{turn}] CALLER: {message}")
    state_in = {"messages": [HumanMessage(content=message)]}

    start = time.time()
    state = await graph.ainvoke(state_in, config)
    total = (time.time() - start) * 1000

    # Walk only the messages added by THIS invoke (the tail of the message list).
    # graph.invoke returns the FULL accumulated state — find the tail after our HumanMessage.
    msgs = state["messages"]
    # Locate our human message (last one with the same content)
    human_idx = max(i for i, m in enumerate(msgs) if isinstance(m, HumanMessage) and m.content == message)
    new_msgs = msgs[human_idx + 1:]

    intermediate_tool_calls = []
    final_text = "[no response]"
    tool_results = []

    for m in new_msgs:
        if isinstance(m, AIMessage):
            if m.tool_calls:
                for tc in m.tool_calls:
                    intermediate_tool_calls.append((tc["name"], tc.get("args")))
            if m.content:
                final_text = m.content
        elif isinstance(m, ToolMessage):
            tool_results.append((str(m.name) if hasattr(m, "name") else "tool", str(m.content)[:140]))

    if intermediate_tool_calls:
        print(f"      [intermediate] tool_calls -> {[t[0] for t in intermediate_tool_calls]}")
        for name, args in intermediate_tool_calls:
            print(f"        {name}({args})")
    for tname, tres in tool_results:
        print(f"      [tool result {tname}] {tres}")

    print(f"  [{turn}] AGENT: {final_text}")
    n_llm = 2 if intermediate_tool_calls else 1
    print(f"      total={total:.0f}ms  llm_calls={n_llm}  avg_per_llm={total/n_llm:.0f}ms")
    return total, n_llm


async def main():
    call_id = f"latency-{uuid.uuid4().hex[:8]}"
    config = {"configurable": {"thread_id": f"phone:{call_id}"}}

    print("=" * 72)
    print("  Phone (inquiry) agent — text harness")
    print(f"  Provider: {MODEL_NAME}   Caller: {CALLER_PHONE}   Thread: {call_id}")
    print("=" * 72)

    # Greeting (CALL_START)
    greeting_in = InquiryState(
        messages=[HumanMessage(content="[CALL_START]")],
        thread_id=f"phone:{call_id}",
        call_sid=call_id,
        caller_phone=CALLER_PHONE,
    )
    start = time.time()
    state = await graph.ainvoke(greeting_in, config)
    total = (time.time() - start) * 1000
    greeting = next(
        (m.content for m in reversed(state["messages"]) if isinstance(m, AIMessage) and m.content),
        "[no greeting]",
    )
    print(f"\n  [0] AGENT (greeting): {greeting}")
    print(f"      total={total:.0f}ms  llm_calls=1")

    rows = [("greeting", total, 1)]
    for i, msg in enumerate(SCRIPT, 1):
        t, n = await run_turn(msg, config, i)
        rows.append((f"turn {i}", t, n))

    print("\n" + "=" * 72)
    print(f"  SUMMARY ({MODEL_NAME})")
    print("=" * 72)
    print(f"  {'phase':<10} {'total':>9} {'llm_calls':>10} {'avg/llm':>10}")
    for label, t, n in rows:
        print(f"  {label:<10} {t:>7.0f}ms {n:>10} {t/n:>8.0f}ms")


if __name__ == "__main__":
    asyncio.run(main())
