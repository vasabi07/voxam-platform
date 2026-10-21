# 0002 - Code drives the exam's state machine; the LLM only writes language

- **Status:** Accepted
- **Date:** 2026-02-27 (incident) → April 2026 (guards complete)
- **Area:** voice exam agent

## Context
Real-time voice needs sub-second turns, which forces fast, cheap models
(Groq / Cerebras class), and those models are unreliable at tool calling.
In the February 27, 2026 production test (10-question exam):

- 27 agent turns, **14 failed with HTTP 400** (52%). Phantom tool calls
  corrupted the message history, and every later call was rejected
  ("function call turn comes immediately after a user turn").
- 3 times the model emitted tool calls **as text**, and the TTS read them
  aloud to the student.
- Separately, a `get_rules` tool was called on 14 of 31 turns, each a full
  extra LLM round trip (800-1,500 ms), and it truncated the rules anyway.

## Options considered
| Option | What we saw | Verdict |
|---|---|---|
| Bigger model (frontier class) | Would fix most tool errors but adds about 800 ms per turn and costs 10-20x | Rejected for the live loop |
| Better prompts only | Improved behaviour, didn't stop hallucinated calls | Not sufficient |
| **LLM for language, code for transitions** | Errors and dead air removed; latency down 60% | **Chosen** |

## Decision
The LLM decides *what to say*; deterministic code decides *what happens*:
- **Question presentation is a template**, with no LLM call (`agent()` just-advanced path).
- `advance_to_next_question` is a **pure signal** (no index arguments). The
  `advance` node moves the index, loads the next question, strips the
  tool-call message, and returns a `Command`.
- **Probe caps per Bloom level**, key-point coverage checks, "done" signal
  detection, forced advance at the cap, and a hard block on advancing
  before at least one probe.
- **Rules are injected in tiers** into the system prompt (always, on a new
  question, on edge-case keywords) instead of fetched by a tool.
- **Output guardrails** strip stage directions, truncate for voice, and
  replace answer or key-point leaks with safe fallbacks.

## Consequences
- Latency: **avg 3,850 ms → 1,529 ms** per turn (P95 6.6 s → 3.3 s); simple
  probes 340-600 ms.
- The pacing logic now lives in heuristics that need their own tests. Some
  were found buggy in review: substring keyword matching, garble detection
  that almost never fires (`docs/code_review/A1_exam_agent.md` #2-#4).
- The pattern generalises: scoring (0011) and paper selection (0010, D2)
  follow the same split.

## Evidence
`docs/exam-agent-optimization-log.md` (latency progression, session trace),
`docs/voice_pipeline_issues_log.md`, `python/agents/exam_agent.py`
(`advance_question`, `build_rule_context`, probe caps), `python/agents/guardrails.py`,
draft write-up `marketing/output/blogs/stop-letting-llm-drive-state-machine.md` (local).
