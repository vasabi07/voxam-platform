"""Verify the actual production provider order works end-to-end.
Doesn't override _PROVIDERS - uses whatever inquiry_agent.py has configured.
"""
from dotenv import load_dotenv; load_dotenv()
import asyncio, time, uuid, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from langchain_core.messages import HumanMessage
from langgraph.checkpoint.memory import MemorySaver
from agents.inquiry_agent import workflow, InquiryState, _PROVIDERS

print(f"Provider order:")
for i, p in enumerate(_PROVIDERS):
    print(f"  [{i}] {p['name']}")
print()

CALLER = "+919876543210"
SCRIPT = [
    "Hi, I run a coaching center. I'd like to book a call with the founder.",
    "What about next Monday?",
    "Eleven AM works.",
]


async def main():
    graph = workflow.compile(checkpointer=MemorySaver())
    call_id = f"verify-{uuid.uuid4().hex[:6]}"
    config = {"configurable": {"thread_id": f"phone:{call_id}"}}

    # Greeting
    t0 = time.time()
    state = await graph.ainvoke(InquiryState(
        messages=[HumanMessage(content="[CALL_START]")],
        thread_id=f"phone:{call_id}",
        call_sid=call_id,
        caller_phone=CALLER,
    ), config)
    dt = (time.time() - t0) * 1000
    greeting = next((m.content for m in reversed(state["messages"])
                     if hasattr(m, "content") and m.content and not getattr(m, "tool_calls", None)), "[no response]")
    print(f"  [GREETING ({dt:.0f}ms)] {greeting}")

    for i, msg in enumerate(SCRIPT, 1):
        t0 = time.time()
        state = await graph.ainvoke({"messages": [HumanMessage(content=msg)]}, config)
        dt = (time.time() - t0) * 1000
        text = next((m.content for m in reversed(state["messages"])
                     if hasattr(m, "content") and m.content and not getattr(m, "tool_calls", None)), "[no response]")
        print(f"\n  [CALLER]: {msg}")
        print(f"  [AGENT  ({dt:.0f}ms)]: {text}")


asyncio.run(main())
