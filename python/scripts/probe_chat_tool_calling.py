"""Quick smoke test: do candidate chat LLMs return a structured tool call?

Runs each candidate against three router-sensitive prompts that the chat agent
must dispatch to the right retrieval tool. We bind the same three tools the
production agent uses and check (a) is a tool call returned (b) which one.
This catches DOA models in seconds before running the full harness.
"""
from __future__ import annotations
import os, sys, time, json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv
load_dotenv()
from langchain_openai import ChatOpenAI
from langchain_core.tools import tool

# Mirror the production tool surface (descriptions only — we don't execute).
@tool
def search_documents(query: str) -> str:
    """Hybrid semantic+keyword search for FACTOID queries.
    Use for: single-concept lookups, definitions, "what is X" questions.
    Examples: "what is goitre?", "define synapse", "when did India become a republic?"
    Returns: 4-5 chunks ranked by RRF.
    """
    return ""

@tool
def search_documents_concept(query: str) -> str:
    """Concept-aware multi-hop search for COMPARISON / RELATIONSHIP queries.
    MUST be used whenever the user query contains comparison or relationship language
    (compare, vs, versus, difference, different, relate, relationship, connection),
    or when the query names two or more specific concepts.
    Examples: "compare voluntary and involuntary actions", "how does the reflex arc
    differ from the medulla", "everything this doc says about hormones".
    Returns: direct hits + sibling chunks teaching the same concepts.
    """
    return ""

@tool
def list_chapter_contents(chapter: str = None) -> str:
    """Document-structure enumeration for SUMMARIZATION / OVERVIEW queries.
    Use for: "summarize chapter X", "what's in this doc", "list all sections",
    "give me an overview".
    Returns: chapter+section titles.
    """
    return ""

TOOLS = [search_documents, search_documents_concept, list_chapter_contents]

_TOGETHER = os.getenv("TOGETHER_API_KEY") or os.getenv("TOGETHER_AI_API")
CANDIDATES = [
    ("cerebras-gpt-oss",     "gpt-oss-120b", "https://api.cerebras.ai/v1", os.getenv("CEREBRAS_API_KEY")),
    ("openai-mini",          "gpt-4.1-mini", "https://api.openai.com/v1", os.getenv("OPENAI_API_KEY")),
    # Together AI candidates (added 2026-05-03)
    ("together-minimax-2_7", "MiniMaxAI/MiniMax-M2.7", "https://api.together.xyz/v1", _TOGETHER),
    ("together-minimax-2",   "MiniMaxAI/MiniMax-M2",   "https://api.together.xyz/v1", _TOGETHER),
    ("together-kimi",        "moonshotai/Kimi-K2.6",   "https://api.together.xyz/v1", _TOGETHER),
    ("together-glm",         "zai-org/GLM-5.1",        "https://api.together.xyz/v1", _TOGETHER),
    ("together-qwen-plus",   "Qwen/Qwen3.6-Plus",      "https://api.together.xyz/v1", _TOGETHER),
    ("together-gpt-oss",     "openai/gpt-oss-120b",    "https://api.together.xyz/v1", _TOGETHER),
]

PROMPTS = [
    ("factoid",       "What is goitre and what causes it?",                                                "search_documents"),
    ("comparison",    "Compare the role of the medulla with the role of the reflex arc — how are they different?", "search_documents_concept"),
    ("summarization", "Give me an overview of what this chapter covers — what are the main sections?",   "list_chapter_contents"),
]

SYSTEM = (
    "You are an agentic RAG assistant. Pick exactly ONE retrieval tool per turn:\n"
    "- factoid / 'what is X' / 'define X'                          -> search_documents\n"
    "- comparison / 'vs' / 'difference' / multi-concept queries    -> search_documents_concept\n"
    "- summarize / overview / 'what's in this doc'                 -> list_chapter_contents\n"
    "Always call a tool. Do not answer from your own knowledge."
)

def run():
    rows = []
    for tag, model, base, key in CANDIDATES:
        if not key:
            print(f"[skip] {tag}: no API key")
            continue
        llm = ChatOpenAI(model=model, base_url=base, api_key=key, temperature=0.0).bind_tools(TOOLS)
        for kind, prompt, expected in PROMPTS:
            t0 = time.time()
            try:
                resp = llm.invoke([("system", SYSTEM), ("user", prompt)])
                lat = (time.time() - t0) * 1000
                tcs = getattr(resp, "tool_calls", []) or []
                names = [tc.get("name") for tc in tcs]
                pick = names[0] if names else "(none)"
                ok = "[ok]" if pick == expected else "[wrong]"
                rows.append((tag, kind, pick, expected, int(lat), len(tcs)))
                print(f"  {ok} {tag:22s} {kind:14s} -> {pick:30s} (expected {expected}) {int(lat)}ms")
            except Exception as e:
                lat = (time.time() - t0) * 1000
                rows.append((tag, kind, f"ERR:{type(e).__name__}", expected, int(lat), 0))
                print(f"  [err] {tag:22s} {kind:14s} -> {type(e).__name__}: {str(e)[:80]}")
    print()
    print("Summary (correct routing / 3 prompts):")
    by_tag = {}
    for tag, kind, pick, expected, lat, n in rows:
        by_tag.setdefault(tag, []).append((kind, pick == expected, lat))
    for tag, items in by_tag.items():
        correct = sum(1 for _, ok, _ in items if ok)
        avg_lat = sum(lat for _, _, lat in items) / max(1, len(items))
        print(f"  {tag:22s} {correct}/3  avg_lat={avg_lat:.0f}ms")

if __name__ == "__main__":
    run()
