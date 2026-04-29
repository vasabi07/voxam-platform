"""
Interactive phone agent test - type instead of calling.

Usage:
    uv run python scripts/test_phone_interactive.py
"""

import asyncio
import time
import os
import sys

from dotenv import load_dotenv
load_dotenv()

from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage, AIMessage
from langgraph.checkpoint.memory import MemorySaver
from agents.inquiry_agent import (
    workflow, InquiryState, tools, get_inquiry_prompt,
    ainvoke_with_fallback,
)

CALLER_PHONE = "+919876543210"


async def main():
    print("\n  Setting up...", flush=True)

    # Build Groq Llama 70B as primary
    groq_key = os.getenv("GROQ_API_KEY")
    groq_llm = ChatOpenAI(
        model="llama-3.3-70b-versatile",
        api_key=groq_key,
        base_url="https://api.groq.com/openai/v1",
        temperature=0.3,
        max_tokens=2048,
    )
    groq_provider = {"name": "llama-3.3-70b (groq)", "tools": groq_llm.bind_tools(tools)}

    # Swap providers: Groq first, then existing as fallback
    import agents.inquiry_agent as mod
    existing = list(mod._PROVIDERS)
    mod._PROVIDERS.clear()
    mod._PROVIDERS.insert(0, groq_provider)
    mod._PROVIDERS.extend(existing)

    provider_names = " -> ".join(p["name"] for p in mod._PROVIDERS)
    print(f"  LLM order: {provider_names}")
    print(f"  Caller phone: {CALLER_PHONE}")

    # Use in-memory checkpointer (no Redis needed for testing)
    graph = workflow.compile(checkpointer=MemorySaver())
    call_id = f"test-{int(time.time())}"
    config = {"configurable": {"thread_id": f"phone:{call_id}"}}

    # Greeting
    print("  Generating greeting...", flush=True)
    greeting_state = InquiryState(
        messages=[HumanMessage(content="[CALL_START]")],
        thread_id=f"phone:{call_id}",
        call_sid=call_id,
        caller_phone=CALLER_PHONE,
    )

    t0 = time.time()
    greeting_response = None
    async for event in graph.astream(greeting_state, config=config):
        for node_name, state_update in event.items():
            if "messages" in state_update:
                for msg in state_update["messages"]:
                    if isinstance(msg, AIMessage) and msg.content:
                        greeting_response = msg.content
    elapsed = (time.time() - t0) * 1000

    print(f"\n  AGENT: {greeting_response}")
    print(f"  [{elapsed:.0f}ms]")
    print(f"\n  Type your messages. 'quit' to exit.\n" + "-" * 60, flush=True)

    # Interactive loop
    turn = 0
    while True:
        try:
            user_input = input("\n  YOU: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n  Goodbye!")
            break

        if not user_input:
            continue
        if user_input.lower() in ("quit", "exit", "bye"):
            print("  Goodbye!")
            break

        turn += 1
        state = {"messages": [HumanMessage(content=user_input)]}

        t0 = time.time()
        t_first = None
        final_response = None
        tool_calls_seen = []

        async for event in graph.astream(state, config=config):
            if t_first is None:
                t_first = time.time()
            for node_name, state_update in event.items():
                if "messages" in state_update:
                    for msg in state_update["messages"]:
                        if isinstance(msg, AIMessage) and msg.content:
                            final_response = msg.content
                        if hasattr(msg, "tool_calls") and msg.tool_calls:
                            for tc in msg.tool_calls:
                                tool_calls_seen.append(tc["name"])

        elapsed = (time.time() - t0) * 1000
        ttfe = (t_first - t0) * 1000 if t_first else 0

        if tool_calls_seen:
            print(f"  [tools: {', '.join(tool_calls_seen)}]")

        if final_response:
            print(f"\n  AGENT: {final_response}")
        else:
            print(f"\n  AGENT: (no response)")

        print(f"  [Turn {turn} | Total={elapsed:.0f}ms | TTFE={ttfe:.0f}ms]")


if __name__ == "__main__":
    asyncio.run(main())
