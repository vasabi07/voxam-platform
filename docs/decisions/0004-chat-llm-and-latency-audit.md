# 0004 - Chat LLM: gpt-4.1-mini; fix the plumbing before swapping models

- **Status:** Accepted
- **Date:** 2026-05-03
- **Area:** workspace chat (agentic RAG)

## Context
The chat agent routes each question to a retrieval tool
(`search_documents`, `search_documents_concept` for comparisons via
`TEACHES` edges, `list_chapter_contents`, `query_structure`). Targets: 3-5
s time-to-first-byte for factoid questions and 5-6 s for conceptual ones,
with correct routing. Comparison routing matters most, because that's when
concept expansion pays off.

## Options considered
Routing probe, 3 golden queries (`archive/scripts/probe_chat_tool_calling.py`):

| Model | Routing | Tool-decision latency |
|---|---|---|
| Cerebras gpt-oss-120b | 2/3 (misses "compare X with Y") | 476 ms |
| DeepInfra Kimi K2.6 | 3/3 | 9,111 ms |
| DeepInfra GLM-5.1 | 3/3 | 1,481 ms |
| DeepInfra MiniMax-M2.5 | 3/3 | 1,378 ms |
| DeepInfra Qwen3.6-35B | 3/3 | 2,302 ms |
| OpenAI gpt-4.1-mini | 3/3 | 1,756 ms |

End-to-end TTFB harness (`tests/eval/chat_agent_ttfb_harness.py`):
gpt-4.1-mini was the only candidate inside target (**3.1 / 4.5 / 4.8 s**
for summary / conceptual / factoid) with correct routing. DeepInfra and
Together ran 7-18 s on long-context answer composition. Together was not
faster than DeepInfra for this workload despite its TTFT claims.

**The bigger lesson.** Hours went into model swaps before a profiling
pass found two plumbing wedges unrelated to the LLM:
- a new Neo4j driver plus a health check on *every* retrieval (475-1,060 ms);
- the user's document list fetched from Neo4j twice per turn.

Caching both cut factoid TTFB **4,664 ms → 1,996 ms (-57%) with no model change**.

## Decision
`CHAT_LLM_PROVIDER=openai-mini` (gpt-4.1-mini) by default, MiniMax-M2.5 on
DeepInfra as fallback, with presets switchable by env. Standing rule:
**profile the whole path (per-phase timings, LLM calls per turn, true TTFT)
before considering a model swap.** Ask "if the LLM did zero work, what would
latency be?"

## Consequences
- Don't move back to gpt-oss for speed without re-running the comparison
  routing cases (`s04_voluntary_vs_involuntary`, `s12_router_compare`).
- The same "clients created per call" smell exists across the backend
  (review A5 #8, A6 #8); the standards doc makes shared clients the rule.

## Evidence
`python/agents/chat_agent.py` (`_PROVIDER_PRESETS`), `python/retrieval.py`
(`_phase_timer`, `RAG_TIMING=1`), `python/tests/eval/chat_agent_ttfb_harness.py`,
`python/archive/scripts/probe_chat_tool_calling.py`, `CLAUDE.md` (chat agent section).
