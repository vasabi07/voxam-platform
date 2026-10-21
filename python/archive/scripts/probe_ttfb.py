"""TTFB probe: time from request-sent to first content token, across LLM providers.

This is the metric that actually drives voice latency. TTS can start speaking
the moment the first sentence boundary clears, which arrives shortly after the
first token. Total response time is dominated by how long the answer is, which
is irrelevant for voice perceived latency.

Uses your actual ~2700-token VOXAM system prompt + a realistic caller utterance.
"""
from dotenv import load_dotenv; load_dotenv()
import asyncio, os, sys, time, statistics
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from langchain_openai import ChatOpenAI
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.messages import SystemMessage, HumanMessage
from agents.inquiry_agent import get_inquiry_prompt

SYS = get_inquiry_prompt("+919876543210")
USER_MSG = "What's your pricing for the main platform?"

ITERATIONS = 5

MODELS = [
    ("gpt-4.1-mini", lambda: ChatOpenAI(
        model="gpt-4.1-mini", api_key=os.getenv("OPENAI_API_KEY"),
        temperature=0.3, max_tokens=200,
    )),
    ("gpt-5.4-mini", lambda: ChatOpenAI(
        model="gpt-5.4-mini", api_key=os.getenv("OPENAI_API_KEY"),
        temperature=0.3, max_tokens=200,
    )),
    ("gpt-5-mini", lambda: ChatOpenAI(
        model="gpt-5-mini", api_key=os.getenv("OPENAI_API_KEY"),
        temperature=0.3, max_tokens=200,
    )),
    ("gpt-4.1-nano", lambda: ChatOpenAI(
        model="gpt-4.1-nano", api_key=os.getenv("OPENAI_API_KEY"),
        temperature=0.3, max_tokens=200,
    )),
    ("gpt-5.4-nano", lambda: ChatOpenAI(
        model="gpt-5.4-nano", api_key=os.getenv("OPENAI_API_KEY"),
        temperature=0.3, max_tokens=200,
    )),
    ("gpt-4o", lambda: ChatOpenAI(
        model="gpt-4o", api_key=os.getenv("OPENAI_API_KEY"),
        temperature=0.3, max_tokens=200,
    )),
    ("gemini-2.5-flash", lambda: ChatGoogleGenerativeAI(
        model="gemini-2.5-flash", google_api_key=os.getenv("GEMINI_API_KEY"),
        temperature=0.3, max_output_tokens=200, thinking_budget=0,
    )),
    ("zai-glm-4.7 (cerebras)", lambda: ChatOpenAI(
        model="zai-glm-4.7", api_key=os.getenv("CEREBRAS_API_KEY"),
        base_url="https://api.cerebras.ai/v1",
        temperature=0.3, max_tokens=4000,
    )),
]


async def measure_ttfb(llm) -> tuple[float, float, str]:
    """Returns (ttfb_ms, total_ms, sample_text)."""
    messages = [SystemMessage(content=SYS), HumanMessage(content=USER_MSG)]
    t0 = time.time()
    t_first = None
    text = ""
    async for chunk in llm.astream(messages):
        content = getattr(chunk, "content", None)
        if content:
            if t_first is None:
                t_first = time.time()
            text += content
            if len(text) > 80:
                # Stop reading further - we have what we need
                break
    t_end = time.time()
    ttfb = (t_first - t0) * 1000 if t_first else None
    total = (t_end - t0) * 1000
    return ttfb, total, text


async def main():
    print(f"System prompt: ~{len(SYS) // 4} tokens   |   User: {USER_MSG!r}\n")
    print(f"{'Model':<28} " + " ".join(f"{f'TTFB {i+1}':>9}" for i in range(ITERATIONS)) + f" {'p50':>7} {'p95':>7} {'min':>6}")
    print("-" * 110)

    for name, build in MODELS:
        llm = build()
        ttfbs = []
        sample = ""
        err = None
        for i in range(ITERATIONS):
            try:
                ttfb, total, txt = await measure_ttfb(llm)
                if ttfb is not None:
                    ttfbs.append(ttfb)
                    sample = sample or txt
            except Exception as e:
                err = str(e)[:80]
                break
            await asyncio.sleep(0.3)  # avoid burst
        if err:
            print(f"{name:<28}  ERR: {err}")
            continue
        if not ttfbs:
            print(f"{name:<28}  no TTFB captured")
            continue
        ttfbs_sorted = sorted(ttfbs)
        p50 = statistics.median(ttfbs)
        p95 = ttfbs_sorted[min(len(ttfbs_sorted) - 1, int(len(ttfbs_sorted) * 0.95))]
        mn = min(ttfbs)
        ttfbs_str = " ".join(f"{t:>6.0f}ms" for t in ttfbs)
        print(f"{name:<28}  {ttfbs_str}  {p50:>5.0f}ms {p95:>5.0f}ms {mn:>4.0f}ms")
    print()
    print("TTFB = time from request sent -> first content token arrives.")
    print("This is what determines when TTS can start speaking.")


asyncio.run(main())
