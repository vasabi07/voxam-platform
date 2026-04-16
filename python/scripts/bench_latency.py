"""Quick LLM latency benchmark. Run anywhere — no Redis/LangGraph needed.

Usage (local):   uv run python scripts/bench_latency.py
Usage (prod):    docker exec -it <container> /app/.venv/bin/python scripts/bench_latency.py
"""
import os, time
from langchain_openai import ChatOpenAI
from langchain_core.messages import SystemMessage, HumanMessage
from dotenv import load_dotenv
load_dotenv()

SYSTEM = """You are a Socratic exam proctor conducting a CLAT Legal Reasoning examination via voice.
Passage: Article 14 guarantees equality before the law. The Supreme Court in Anwar Ali Sarkar established the reasonable classification test requiring intelligible differentia and rational nexus.
Question 5: Would an amended regulation with differential fees survive scrutiny under Article 14?
Correct answer: A. Key points: Differential fees create new classification, must satisfy rational nexus test.
The student picked option A. Ask a 1-sentence follow-up probe. Keep it under 2 sentences."""

STUDENT = "I think option A because the fee difference is arbitrary and has no rational connection to hygiene."
MSGS = [SystemMessage(content=SYSTEM), HumanMessage(content=STUDENT)]

MODELS = ["gpt-4.1-mini", "gpt-4.1-nano"]
RUNS = 5

for model in MODELS:
    print(f"\n{'='*50}")
    print(f"  {model}")
    print(f"{'='*50}")
    llm = ChatOpenAI(model=model, api_key=os.getenv("OPENAI_API_KEY"), temperature=0, max_tokens=100)

    # Non-streaming (current LangGraph behavior)
    invoke_lats = []
    for i in range(RUNS):
        start = time.time()
        resp = llm.invoke(MSGS)
        elapsed = time.time() - start
        invoke_lats.append(elapsed)
    avg = sum(invoke_lats) / len(invoke_lats)
    print(f"  invoke:  AVG={avg:.3f}s  MIN={min(invoke_lats):.3f}s  MAX={max(invoke_lats):.3f}s")

    # Streaming TTFB (what we'd get with llm.stream())
    ttfbs, totals = [], []
    for i in range(RUNS):
        start = time.time()
        ttfb = None
        full = ""
        for chunk in llm.stream(MSGS):
            if ttfb is None and chunk.content:
                ttfb = time.time() - start
            full += chunk.content
        total = time.time() - start
        ttfbs.append(ttfb or total)
        totals.append(total)
    avg_ttfb = sum(ttfbs) / len(ttfbs)
    avg_total = sum(totals) / len(totals)
    print(f"  stream:  TTFB AVG={avg_ttfb:.3f}s  MIN={min(ttfbs):.3f}s  |  Total AVG={avg_total:.3f}s")
    print(f"  savings: {sum(invoke_lats)/len(invoke_lats) - avg_ttfb:.3f}s faster to first token")

print()
