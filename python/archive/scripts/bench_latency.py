"""Quick LLM latency benchmark. Run anywhere — no Redis/LangGraph needed.

Usage (local):   uv run python scripts/bench_latency.py
Usage (prod):    docker exec -it <container> /app/.venv/bin/python scripts/bench_latency.py
"""
import os, time
from langchain_openai import ChatOpenAI
from langchain_google_genai import ChatGoogleGenerativeAI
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

RUNS = 5

PROVIDERS = []

# OpenAI
if os.getenv("OPENAI_API_KEY"):
    PROVIDERS.append({"name": "gpt-4.1-mini (OpenAI)", "model": "gpt-4.1-mini", "api_key": os.getenv("OPENAI_API_KEY")})
    PROVIDERS.append({"name": "gpt-4.1-nano (OpenAI)", "model": "gpt-4.1-nano", "api_key": os.getenv("OPENAI_API_KEY")})

# Gemini via langchain-google-genai (OpenAI-compat endpoint doesn't work with new AQ. keys)

GEMINI_MODELS = []
if os.getenv("GEMINI_API_KEY"):
    GEMINI_MODELS = [
        ("gemini-2.5-flash-lite (Google)", "gemini-2.5-flash-lite"),
        ("gemini-2.5-flash (Google)", "gemini-2.5-flash"),
        ("gemini-3.1-flash-lite-preview (Google)", "gemini-3.1-flash-lite-preview"),
        ("gemini-3-flash-preview (Google)", "gemini-3-flash-preview"),
    ]

# Cerebras
if os.getenv("CEREBRAS_API_KEY"):
    PROVIDERS.append({"name": "gpt-oss-120b (Cerebras)", "model": "gpt-oss-120b", "api_key": os.getenv("CEREBRAS_API_KEY"), "base_url": "https://api.cerebras.ai/v1"})

results = []

for provider in PROVIDERS:
    name = provider.pop("name")
    print(f"\n{'='*55}")
    print(f"  {name}")
    print(f"{'='*55}")

    kwargs = {k: v for k, v in provider.items()}
    kwargs["temperature"] = 0
    kwargs["max_tokens"] = 100

    try:
        llm = ChatOpenAI(**kwargs)
    except Exception as e:
        print(f"  SKIP - init failed: {e}")
        continue

    latencies = []
    sample = ""
    for i in range(RUNS):
        start = time.time()
        try:
            resp = llm.invoke(MSGS)
            elapsed = time.time() - start
            latencies.append(elapsed)
            sample = resp.content[:80]
            print(f"  [{i+1}] {elapsed:.3f}s  | {sample}...")
        except Exception as e:
            elapsed = time.time() - start
            err = str(e)[:80]
            print(f"  [{i+1}] ERROR ({elapsed:.1f}s) | {err}")

    if latencies:
        avg = sum(latencies) / len(latencies)
        mn = min(latencies)
        mx = max(latencies)
        p50 = sorted(latencies)[len(latencies) // 2]
        errors = RUNS - len(latencies)
        print(f"  --- AVG={avg:.3f}s  P50={p50:.3f}s  MIN={mn:.3f}s  MAX={mx:.3f}s  ERRORS={errors}/{RUNS}")
        results.append({"name": name, "avg": avg, "min": mn, "p50": p50, "max": mx, "errors": errors, "sample": sample})
    else:
        print(f"  --- ALL FAILED")
        results.append({"name": name, "avg": 99, "min": 99, "p50": 99, "max": 99, "errors": RUNS, "sample": ""})

# Gemini (langchain-google-genai)
for gname, gmodel in GEMINI_MODELS:
    print(f"\n{'='*55}")
    print(f"  {gname}")
    print(f"{'='*55}")
    latencies = []
    try:
        gllm = ChatGoogleGenerativeAI(model=gmodel, google_api_key=os.getenv("GEMINI_API_KEY"), temperature=0, max_output_tokens=100)
        for i in range(RUNS):
            start = time.time()
            try:
                resp = gllm.invoke(MSGS)
                elapsed = time.time() - start
                latencies.append(elapsed)
                print(f"  [{i+1}] {elapsed:.3f}s  | {resp.content[:80]}...")
            except Exception as e:
                elapsed = time.time() - start
                print(f"  [{i+1}] ERROR ({elapsed:.1f}s) | {str(e)[:80]}")
    except Exception as e:
        print(f"  SKIP - init failed: {str(e)[:80]}")

    if latencies:
        avg = sum(latencies) / len(latencies)
        mn = min(latencies)
        mx = max(latencies)
        p50 = sorted(latencies)[len(latencies) // 2]
        errors = RUNS - len(latencies)
        print(f"  --- AVG={avg:.3f}s  P50={p50:.3f}s  MIN={mn:.3f}s  MAX={mx:.3f}s  ERRORS={errors}/{RUNS}")
        results.append({"name": gname, "avg": avg, "min": mn, "p50": p50, "max": mx, "errors": errors, "sample": ""})
    else:
        print(f"  --- ALL FAILED")
        results.append({"name": gname, "avg": 99, "min": 99, "p50": 99, "max": 99, "errors": RUNS, "sample": ""})

# Summary sorted by avg latency
print(f"\n{'='*55}")
print(f"  SUMMARY (sorted by avg latency)")
print(f"{'='*55}")
print(f"  {'Provider':<35} {'Avg':>6} {'P50':>6} {'Min':>6} {'Err':>4}")
print(f"  {'-'*35} {'-'*6} {'-'*6} {'-'*6} {'-'*4}")
for r in sorted(results, key=lambda x: x["avg"]):
    err_str = f"{r['errors']}" if r["errors"] else "0"
    print(f"  {r['name']:<35} {r['avg']:>5.2f}s {r['p50']:>5.2f}s {r['min']:>5.2f}s {err_str:>4}")
print()
