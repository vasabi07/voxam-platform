# 0003 - Examiner LLM: gpt-4.1-mini, with Cerebras as backup

- **Status:** Accepted
- **Date:** 2026-04-20 (current); history from 2025-11
- **Area:** voice exam agent

## Context
The examiner runs once or twice per student turn in a live voice call. It
needs low time-to-first-token, reliable tool calling (`advance`,
`get_time_remaining`), short spoken-style output, and must never leak
answers.

## Options considered (in the order we tried them)
| Model / provider | What we saw | Verdict |
|---|---|---|
| gpt-4.1-mini (v0, Nov 2025) | The first examiner was a "strict conductor" that only recorded answers, so there was no probing yet to stress the model | Moved to faster/cheaper models in Dec 2025 |
| gpt-oss-120b on Cerebras (Dec 2025), then Groq (Jan 2026) | Chosen for latency and cost | See next row |
| gpt-oss-120b on Groq (Jan-Apr 2026) | about 200 ms TTFT and about $0.03 per 10-question exam, but hallucinated tool calls (0002); full-session avg superstep 1.27 s, P95 4.7 s | Replaced |
| gpt-oss-120b on Cerebras | Neck and neck with Groq (avg 1.23 s, P95 3.5 s, partial run) | Kept as backup |
| Gemini 2.5 Flash Lite | Strict message ordering broke our windowing; after fixes, an infinite tool loop; skipped probing and questions | Rejected: too weak for agentic flow |
| Qwen3-32B on Groq (2026-04-04) | Better tool discipline: tool-call retries per exam fell from 8 to 3, with a 40% smaller prompt | Superseded a week later |
| **gpt-4.1-mini (OpenAI)** | Reliable tool calls and instruction following; prompt restructured for caching (static prefix first, cache-hit telemetry) | **Chosen** (2026-04-20) |

## Decision
Full circle: back to `gpt-4.1-mini` as primary, Cerebras `gpt-oss-120b` as fallback
(`invoke_with_fallback`). The deterministic guards (0002) stay regardless
of model.

## Consequences
- Costs more per token than Groq/Cerebras; offset by the cache-friendly
  prompt (large static prefix).
- A provider "ping" picks the order at session start; that ping is
  blocking and global (review A1 #9, A2 #2). Replace with per-session config.
- The fine-tuned open model (0015) was explored as a self-hosted backup
  and not adopted.

## Evidence
`docs/exam-agent-optimization-log.md` (provider comparison),
`python/agents/exam_agent.py` (`_PROVIDERS`, `select_exam_llm`),
commits `6863b0d` (Qwen3-32B), `900ff46` (Cerebras primary), `576cced`
(gpt-4.1-mini), `284003f` (cache-friendly prompt).
