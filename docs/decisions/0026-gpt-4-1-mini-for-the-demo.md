# 0026 - gpt-4.1-mini stays the model for the demo, helper calls included

- **Status:** Accepted (sprint); supersedes 0022 and the model choices of 0024 (exam LLM, exam summary model); helper-model switch done 2026-11-28
- **Date:** 2026-11-27
- **Area:** chat, voice exam, models

## Context
OpenAI has deprecated gpt-4.1-mini (notice 2026-10-14, shutdown 2027-01-14). On 2026-11-26/27 the retired summary models (Cerebras llama3.1-8b, Groq llama-3.1-8b-instant) were replaced with gpt-6-luna (0022 for chat; 0024 for the exam summary), and alternatives to gpt-4.1-mini were measured for the exam agent (0024).

VOXAM is now a portfolio project, and the near goal is the demo videos. Before the shutdown date, gpt-4.1-mini is the model that works best here:
- exam agent: clean flow, no leaked text (gpt-6-luna advanced on "I'm ready", skipped a question, and asked a probe and read the next question in one reply);
- chat: correct routing; it did not call `get_rules` on any of five questions, where gpt-6-luna called it every turn (one extra round trip).

Switching models adds risk and no value for the demo.

## Options considered
| Option | What we saw | Verdict |
|---|---|---|
| gpt-4.1-mini everywhere until the demo is done | works; exam agent the cleanest of the models tried; chat 2 LLM calls per search turn | chosen |
| gpt-6-luna for agents and helpers | exam flow breaks; chat calls `get_rules` every turn; 4x cheaper | rejected for the agents; not needed for the helpers |
| Cerebras gpt-oss / qwen for the exam | 2x faster, but leaks of its own notes (gpt-oss) or constant praise (qwen) | kept as measured options for later (report section 5) |

## Decision
gpt-4.1-mini is the model for the chat agent, the voice exam agent and the helper calls (chat thread memory, recall reader, thread titles, exam running summary). Model swaps wait until after the demo; the first candidates then are the newer OpenAI mini models (5.x).

## Consequences
- Code change (done 2026-11-28): `CHAT_SUMMARY_MODEL` and `EXAM_SUMMARY_MODEL` default to gpt-4.1-mini instead of gpt-6-luna; the `gpt-6-luna` exam preset is removed. The memory update costs about $0.0017 instead of $0.00045; it runs after the reply, so latency is unaffected.
- The chat's first-word latency (4.3 s median) is attacked structurally on this model, not by switching models: rules in the prompt and search before the first LLM call measured 2.0 s median (chat report section 13).
- Revisit before 2027-01-14.

## Evidence
`docs/topics/voice_exam_correction_notes.html` section 6; `docs/topics/chat_memory_and_fixes_plan.html` section 13; `chat_quality/results/latency_lab.jsonl`; `exam_quality/results/run1_*`.
