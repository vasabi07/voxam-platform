"""Quick LLM latency benchmark. Run anywhere — no Redis/LangGraph needed.

Usage (local):   uv run python scripts/bench_latency.py
Usage (prod):    docker exec -it <container> python scripts/bench_latency.py
"""
import os, time
from openai import OpenAI
from dotenv import load_dotenv
load_dotenv()

client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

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
    print(f"  {model}  (streaming TTFB + total)")
    print(f"{'='*50}")
    ttfbs, totals = [], []
    for i in range(RUNS):
        start = time.time()
        stream = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": STUDENT},
            ],
            max_tokens=100, temperature=0, stream=True,
        )
        ttfb = None
        full = ""
        for chunk in stream:
            if ttfb is None and chunk.choices and chunk.choices[0].delta.content:
                ttfb = time.time() - start
            if chunk.choices and chunk.choices[0].delta.content:
                full += chunk.choices[0].delta.content
        total = time.time() - start
        ttfbs.append(ttfb or total)
        totals.append(total)
        print(f"  [{i+1}] TTFB={ttfb:.3f}s  Total={total:.3f}s  | {full[:70]}...")

    avg_ttfb = sum(ttfbs) / len(ttfbs)
    avg_total = sum(totals) / len(totals)
    min_ttfb = min(ttfbs)
    print(f"  --- AVG TTFB={avg_ttfb:.3f}s  MIN TTFB={min_ttfb:.3f}s  AVG Total={avg_total:.3f}s")

print()
