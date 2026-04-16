"""Quick LLM latency benchmark. Run anywhere — no Redis/LangGraph needed.

Usage (local):   uv run python scripts/bench_latency.py
Usage (prod):    docker exec -it <container> python scripts/bench_latency.py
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

MODELS = ["gpt-4.1-mini", "gpt-4.1-nano"]
RUNS = 5

for model in MODELS:
    print(f"\n{'='*50}")
    print(f"  {model}  (non-streaming latency)")
    print(f"{'='*50}")
    latencies = []
    llm = ChatOpenAI(model=model, api_key=os.getenv("OPENAI_API_KEY"), temperature=0, max_tokens=100)
    for i in range(RUNS):
        start = time.time()
        resp = llm.invoke([
            SystemMessage(content=SYSTEM),
            HumanMessage(content=STUDENT),
        ])
        elapsed = time.time() - start
        latencies.append(elapsed)
        print(f"  [{i+1}] {elapsed:.3f}s  | {resp.content[:70]}...")

    avg = sum(latencies) / len(latencies)
    mn = min(latencies)
    mx = max(latencies)
    print(f"  --- AVG={avg:.3f}s  MIN={mn:.3f}s  MAX={mx:.3f}s")

print()
