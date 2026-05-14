"""Probe Cerebras zai-glm-4.7 and gpt-oss-120b with various configs."""
from dotenv import load_dotenv; load_dotenv()
import os, time
from langchain_openai import ChatOpenAI
from langchain_core.messages import SystemMessage, HumanMessage

configs = [
    ("zai-glm-4.7 max_tokens=2000",
     dict(model="zai-glm-4.7", max_tokens=2000)),
    ("zai-glm-4.7 + reasoning_effort=low",
     dict(model="zai-glm-4.7", max_tokens=2000, extra_body={"reasoning_effort": "low"})),
    ("zai-glm-4.7 + reasoning_effort=None",
     dict(model="zai-glm-4.7", max_tokens=2000, extra_body={"reasoning_effort": None})),
    ("gpt-oss-120b max_tokens=2000",
     dict(model="gpt-oss-120b", max_tokens=2000)),
    ("gpt-oss-120b + reasoning_effort=low",
     dict(model="gpt-oss-120b", max_tokens=2000, extra_body={"reasoning_effort": "low"})),
]

for name, kwargs in configs:
    print(f"=== {name} ===")
    kwargs.setdefault("api_key", os.getenv("CEREBRAS_API_KEY"))
    kwargs.setdefault("base_url", "https://api.cerebras.ai/v1")
    kwargs.setdefault("temperature", 0.3)
    llm = ChatOpenAI(**kwargs)
    for i in range(2):
        t0 = time.time()
        try:
            r = llm.invoke([
                SystemMessage(content="You are a phone agent for VOXAM, an AI voice exam platform. Be concise, 1-2 sentences."),
                HumanMessage(content="What is VOXAM in one sentence?"),
            ])
            dt = (time.time()-t0)*1000
            content = (r.content or "").strip()
            usage = getattr(r, "usage_metadata", None) or {}
            print(f"  [{i}] {dt:>5.0f}ms in={usage.get('input_tokens')} out={usage.get('output_tokens')}")
            print(f"      content: {content[:300]!r}")
        except Exception as e:
            print(f"  [{i}] ERR: {str(e)[:140]}")
