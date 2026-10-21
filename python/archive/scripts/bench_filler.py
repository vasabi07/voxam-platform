"""Benchmark filler-LLM candidates for the phone agent.

Compares Cerebras and Groq small models on:
  - p50 / p95 latency from this dev box
  - Unique-phrase rate across 8 calls (with per-call recency hint)
  - Sample outputs for visual quality check
"""
import asyncio
import os
import time
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv
load_dotenv()

from langchain_openai import ChatOpenAI
from langchain_core.messages import SystemMessage, HumanMessage

SYS = """You generate one short conversational filler phrase for a phone agent that needs to fill 1-2 seconds of dead air while another LLM is computing the real answer.

STRICT RULES:
- Output exactly ONE phrase, 2 to 5 words long.
- It must be a PURE listening acknowledgment. NEVER promise an action.
- BANNED words: check, checking, look, looking, find, finding, gather, gathering, I will, I'll, let me, working on, minding, please.
- Vary your wording. Different opener words, different rhythms.
- Style examples (the FEEL, do not reuse): Mhm, one sec... / Right, hold on... / Hmm, just a moment. / Yeah, give me a sec. / Got it, thinking... / Ah okay, hold on... / Alright, hold up... / Sure thing... / Just a sec... / One moment...
- No quotation marks, no prefixes, no explanations. Just the bare phrase.
- End with an ellipsis ... or a period."""

CONFIGS = [
    ("Cerebras llama3.1-8b (deprecating May 27 2026)",
     dict(model="llama3.1-8b", base_url="https://api.cerebras.ai/v1", api_key=os.getenv("CEREBRAS_API_KEY")),
     dict(temperature=1.0, max_tokens=14, top_p=0.95)),
    ("Cerebras gpt-oss-120b (reasoning, max_tokens=400)",
     dict(model="gpt-oss-120b", base_url="https://api.cerebras.ai/v1", api_key=os.getenv("CEREBRAS_API_KEY")),
     dict(temperature=0.8, max_tokens=400, top_p=0.95)),
    ("Cerebras zai-glm-4.7",
     dict(model="zai-glm-4.7", base_url="https://api.cerebras.ai/v1", api_key=os.getenv("CEREBRAS_API_KEY")),
     dict(temperature=1.0, max_tokens=14, top_p=0.95)),
    ("Cerebras qwen-3-235b-a22b-instruct-2507 (deprecating May 27 2026)",
     dict(model="qwen-3-235b-a22b-instruct-2507", base_url="https://api.cerebras.ai/v1", api_key=os.getenv("CEREBRAS_API_KEY")),
     dict(temperature=1.0, max_tokens=14, top_p=0.95)),
    ("Groq llama-3.1-8b-instant (free-tier rate limited)",
     dict(model="llama-3.1-8b-instant", base_url="https://api.groq.com/openai/v1", api_key=os.getenv("GROQ_API_KEY")),
     dict(temperature=1.0, max_tokens=14, top_p=0.95)),
    ("Groq llama-3.3-70b-versatile (free-tier rate limited)",
     dict(model="llama-3.3-70b-versatile", base_url="https://api.groq.com/openai/v1", api_key=os.getenv("GROQ_API_KEY")),
     dict(temperature=1.0, max_tokens=14, top_p=0.95)),
]


async def bench(name, init_kwargs, sample_kwargs, n=8):
    print(f"\n--- {name} ---")
    try:
        llm = ChatOpenAI(**init_kwargs, **sample_kwargs)
    except Exception as e:
        print(f"  init err: {e}"); return None
    times, phrases, recent = [], [], []
    for i in range(n):
        sys_text = SYS
        if recent:
            sys_text += f"\n\nDO NOT use any of these recently used phrases: {recent[-3:]}"
        t0 = time.time()
        try:
            r = await llm.ainvoke([SystemMessage(content=sys_text), HumanMessage(content="Now.")])
            dt = (time.time() - t0) * 1000
            text = (r.content or "").strip().strip("\"'`")
            text = text.split("\n", 1)[0].strip()
            times.append(dt); phrases.append(text)
            if text:
                recent.append(text)
            print(f"  [{i}] {dt:>5.0f}ms | {text!r}")
        except Exception as e:
            print(f"  [{i}] ERR: {str(e)[:140]}")
    if not times:
        return None
    p50 = sorted(times)[len(times) // 2]
    p95 = sorted(times)[min(len(times) - 1, int(len(times) * 0.95))]
    return dict(name=name, p50=p50, p95=p95, mn=min(times), mx=max(times),
                unique=len(set(phrases)), total=len(phrases), samples=phrases[:5],
                empty=phrases.count(""))


async def main():
    results = []
    for name, ik, sk in CONFIGS:
        r = await bench(name, ik, sk)
        if r:
            results.append(r)

    print("\n" + "=" * 90)
    print("  PHONE-AGENT FILLER LLM COMPARISON")
    print("=" * 90)
    print(f"  {'Model':<58} {'p50':>7} {'p95':>7} {'min':>6} {'unique':>8} {'empty':>6}")
    print("  " + "-" * 88)
    for r in sorted(results, key=lambda x: x["p50"]):
        print(f"  {r['name'][:56]:<58} {r['p50']:>5.0f}ms {r['p95']:>5.0f}ms {r['mn']:>4.0f}ms "
              f"{r['unique']:>3}/{r['total']:<3} {r['empty']:>5}")

    print("\n" + "=" * 90)
    print("  SAMPLE OUTPUTS (first 5 of each)")
    print("=" * 90)
    for r in sorted(results, key=lambda x: x["p50"]):
        print(f"\n  {r['name']}")
        for s in r["samples"]:
            print(f"    - {s!r}")


if __name__ == "__main__":
    asyncio.run(main())
