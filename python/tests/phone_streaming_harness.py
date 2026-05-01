#!/usr/bin/env python3
"""
Streaming/chunking latency harness for the phone agent.

Mirrors twilio_handler.py's astream_events flow: streams gpt-4.1-mini tokens
from the inquiry agent's LangGraph and captures the wall-clock timestamp of
each token. Then locally re-chunks the captured token stream with multiple
boundary strategies and reports time-to-first-chunk per strategy.

This isolates the chunking decision from the LLM stream itself - same scenario
runs once but is evaluated under multiple chunking policies.

Usage:
    cd python && uv run python tests/phone_streaming_harness.py
"""
import asyncio
import os
import re
import sys
import time
import uuid
from pathlib import Path
from statistics import median

sys.path.insert(0, str(Path(__file__).parent.parent))

from dotenv import load_dotenv
load_dotenv()

from langchain_core.messages import HumanMessage, AIMessage
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import MemorySaver

import agents.inquiry_agent as ia
from agents.inquiry_agent import workflow, InquiryState, tools

CALLER_PHONE = "+919876543210"

# Force gpt-4.1-mini (production model)
_llm = ChatOpenAI(model="gpt-4.1-mini", api_key=os.getenv("OPENAI_API_KEY"), temperature=0.3, max_tokens=2048)
ia._PROVIDERS.clear()
ia._PROVIDERS.append({"name": "gpt-4.1-mini", "tools": _llm.bind_tools(tools)})


# ─────────────────────────────────────────────────────────────────────────────
# Chunking strategies
# Each strategy: (name, boundary_regex, min_first_chars, min_chunk_chars).
# A strategy with regex=None == "every token is its own chunk" (token-level).
# ─────────────────────────────────────────────────────────────────────────────

STRATEGIES = [
    ("Sentence only (old)",   re.compile(r'[.!?]\s'),                    30, 30),
    ("Sentence + comma (new)", re.compile(r'[.!?]\s|,\s(?=[a-zA-Z])'),   30, 20),
    ("Comma + clause words",   re.compile(r'[.!?]\s|,\s(?=[a-zA-Z])|\s(?:and|but|because|so|however|which|that)\s', re.IGNORECASE), 30, 25),
    ("Token level (no chunk)", None,                                     0,  0),
]


def chunk_stream(tokens: list[tuple[float, str]], regex: re.Pattern | None,
                 min_first: int, min_chunk: int) -> list[tuple[float, str]]:
    """Replay a captured token stream and emit chunks per the strategy.

    Mirrors the fixed production logic: when a boundary produces a too-short
    chunk, advance past it and look for the next acceptable boundary.

    Returns list of (relative_time_ms_when_chunk_ready, chunk_text)."""
    if regex is None:
        # Token level: each token is its own chunk
        return [(t_ms, content) for t_ms, content in tokens if content.strip()]

    chunks_out = []
    buffer = ""
    chunks_sent = 0

    for t_ms, content in tokens:
        buffer += content
        # Try to extract chunks
        while True:
            min_c = min_first if chunks_sent == 0 else min_chunk
            pos = 0
            chunk = None
            new_buffer = buffer
            while True:
                m = regex.search(buffer, pos)
                if not m:
                    break
                end = m.end()
                candidate = buffer[:end].strip()
                if len(candidate) >= min_c:
                    chunk = candidate
                    new_buffer = buffer[end:]
                    break
                pos = end  # advance past too-short boundary
            if chunk is None:
                break
            buffer = new_buffer
            chunks_out.append((t_ms, chunk))
            chunks_sent += 1
    # Flush remainder
    if buffer.strip():
        last_t = tokens[-1][0] if tokens else 0
        chunks_out.append((last_t, buffer.strip()))
    return chunks_out


# ─────────────────────────────────────────────────────────────────────────────
# Streaming capture
# ─────────────────────────────────────────────────────────────────────────────

async def stream_and_capture(graph, config, message: str) -> dict:
    """Run one turn through the LangGraph stream, capture (rel_ms, content)
    for every token from the agent node, AND capture the on_tool_start
    timestamp (which is when production's static tool-bridge phrase like
    'Checking availability, one moment.' would be enqueued to TTS - the actual
    first-audible moment on tool turns)."""
    state_in = {"messages": [HumanMessage(content=message)]}
    t0 = time.time()
    tokens: list[tuple[float, str]] = []
    tool_events: list[tuple[float, str]] = []  # (rel_ms, tool_name)
    full_response = ""

    async for event in graph.astream_events(state_in, config=config, version="v2"):
        event_type = event.get("event")
        node_name = event.get("metadata", {}).get("langgraph_node", "")

        if event_type == "on_chat_model_stream" and node_name == "agent":
            chunk = event.get("data", {}).get("chunk")
            if chunk:
                content = getattr(chunk, "content", None)
                if content:
                    rel_ms = (time.time() - t0) * 1000
                    tokens.append((rel_ms, content))
                    full_response += content
        elif event_type == "on_tool_start":
            tool_name = event.get("name", "")
            if tool_name in ("check_availability", "book_appointment", "end_call"):
                rel_ms = (time.time() - t0) * 1000
                tool_events.append((rel_ms, tool_name))

    total_ms = (time.time() - t0) * 1000
    return {
        "tokens": tokens,
        "tool_events": tool_events,
        "full_response": full_response,
        "total_ms": total_ms,
    }


# ─────────────────────────────────────────────────────────────────────────────
# Scenarios
# ─────────────────────────────────────────────────────────────────────────────

SCENARIOS = [
    {"name": "1. Greeting (long-ish)",
     "messages": ["[CALL_START]"],
     "is_greeting": True},
    {"name": "2. Short Q&A (yes/no)",
     "messages": ["Do you support Hindi?"]},
    {"name": "3. Long Q&A (pricing)",
     "messages": ["What's the pricing for the main platform?"]},
    {"name": "4. Long explanation (about VOXAM)",
     "messages": ["Tell me what VOXAM is and how it works."]},
    {"name": "5. Booking date (tool turn)",
     "messages": [
         "I want to book a consultation. What about next Monday?",
     ]},
]


async def run_scenario(scenario):
    thread_id = f"stream-{uuid.uuid4().hex[:6]}"
    config = {"configurable": {"thread_id": f"phone:{thread_id}"}}
    graph = workflow.compile(checkpointer=MemorySaver())

    # Greeting state if [CALL_START]
    if scenario.get("is_greeting"):
        msg = scenario["messages"][0]
        state_in = InquiryState(
            messages=[HumanMessage(content=msg)],
            thread_id=f"phone:{thread_id}",
            call_sid=thread_id,
            caller_phone=CALLER_PHONE,
        )
        t0 = time.time()
        tokens: list[tuple[float, str]] = []
        full_response = ""
        async for event in graph.astream_events(state_in, config=config, version="v2"):
            if event.get("event") == "on_chat_model_stream" and event.get("metadata", {}).get("langgraph_node") == "agent":
                chunk = event.get("data", {}).get("chunk")
                if chunk and getattr(chunk, "content", None):
                    rel_ms = (time.time() - t0) * 1000
                    tokens.append((rel_ms, chunk.content))
                    full_response += chunk.content
        total_ms = (time.time() - t0) * 1000
        return {
            "tokens": tokens,
            "tool_events": [],
            "full_response": full_response,
            "total_ms": total_ms,
        }

    # Greeting first to warm thread (matches production)
    await graph.ainvoke(InquiryState(
        messages=[HumanMessage(content="[CALL_START]")],
        thread_id=f"phone:{thread_id}",
        call_sid=thread_id,
        caller_phone=CALLER_PHONE,
    ), config)

    # Then the test message(s)
    last_result = None
    for msg in scenario["messages"]:
        last_result = await stream_and_capture(graph, config, msg)
    return last_result


# ─────────────────────────────────────────────────────────────────────────────
# Main
# ─────────────────────────────────────────────────────────────────────────────

async def main():
    print("=" * 92)
    print("  PHONE STREAMING / CHUNKING HARNESS  (gpt-4.1-mini)")
    print("=" * 92)

    rows = []  # for summary table

    for scenario in SCENARIOS:
        print(f"\n{'─' * 92}")
        print(f"  {scenario['name']}")
        print(f"{'─' * 92}")
        result = await run_scenario(scenario)

        n_tokens = len(result["tokens"])
        ttft_ms = result["tokens"][0][0] if result["tokens"] else None
        last_tok_ms = result["tokens"][-1][0] if result["tokens"] else None
        total_ms = result["total_ms"]

        print(f"  Response (full): {result['full_response']}")
        if result["tool_events"]:
            for t_ms, tool_name in result["tool_events"]:
                print(f"  Tool fired: {tool_name} at {t_ms:.0f} ms  (production enqueues bridge phrase here -> first audible ~50ms later)")
        print(f"  Tokens streamed: {n_tokens}")
        print(f"  TTFT (first token of agent text): {ttft_ms:.0f} ms" if ttft_ms is not None else "  TTFT: n/a")
        print(f"  Last token: {last_tok_ms:.0f} ms" if last_tok_ms is not None else "")
        print(f"  Total turn: {total_ms:.0f} ms")
        # First audible (production model): min of first chunk emit time and first tool-bridge time
        first_audible = ttft_ms
        if result["tool_events"]:
            tool_first = result["tool_events"][0][0]
            if first_audible is None or tool_first < first_audible:
                first_audible = tool_first
        if first_audible is not None:
            print(f"  *** Production first-audible: {first_audible:.0f} ms  (tool bridge wins on tool turns)")

        # Re-chunk under each strategy
        print(f"\n  Chunk-emit timing per strategy:")
        print(f"    {'Strategy':<28} {'#chunks':>8} {'TTFC':>8} {'avg-size':>10} {'first chunk preview':}")
        print("    " + "─" * 86)
        scenario_row = {"scenario": scenario["name"], "ttft_ms": ttft_ms, "total_ms": total_ms, "strategies": {}}
        for sname, regex, mfirst, mchunk in STRATEGIES:
            chunks = chunk_stream(result["tokens"], regex, mfirst, mchunk)
            if not chunks:
                print(f"    {sname:<28} {'0':>8} {'-':>8} {'-':>10}")
                scenario_row["strategies"][sname] = {"n": 0, "ttfc": None, "avg_size": None}
                continue
            ttfc = chunks[0][0]
            n = len(chunks)
            avg_size = sum(len(c) for _, c in chunks) / n
            preview = chunks[0][1][:50]
            print(f"    {sname:<28} {n:>8} {ttfc:>6.0f}ms {avg_size:>8.0f}ch  '{preview}'")
            scenario_row["strategies"][sname] = {"n": n, "ttfc": ttfc, "avg_size": avg_size}
        rows.append(scenario_row)

    # Summary - TTFC delta vs baseline (sentence-only)
    print("\n" + "=" * 92)
    print("  SUMMARY: Time-to-first-chunk (TTFC) per strategy, vs sentence-only baseline")
    print("=" * 92)
    header = f"  {'Scenario':<40} " + " ".join(f"{s[0][:18]:>20}" for s in STRATEGIES)
    print(header)
    print("  " + "-" * (len(header) - 2))
    for row in rows:
        line = f"  {row['scenario'][:38]:<40} "
        for sname, _, _, _ in STRATEGIES:
            s = row["strategies"].get(sname, {})
            ttfc = s.get("ttfc")
            if ttfc is None:
                line += f"  {'-':>18}"
            else:
                line += f"  {ttfc:>14.0f} ms ({s['n']:>2})"
        print(line)
    print()
    print("  Δ vs baseline (Sentence only):")
    base = STRATEGIES[0][0]
    for row in rows:
        line = f"  {row['scenario'][:38]:<40} "
        base_ttfc = row["strategies"].get(base, {}).get("ttfc") or 0
        for sname, _, _, _ in STRATEGIES:
            ttfc = row["strategies"].get(sname, {}).get("ttfc")
            if ttfc is None or sname == base:
                line += f"  {'-':>18}"
            else:
                delta = ttfc - base_ttfc
                line += f"  {delta:+>14.0f} ms      "
        print(line)


if __name__ == "__main__":
    asyncio.run(main())
