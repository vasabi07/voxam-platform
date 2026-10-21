# 0005 - Phone agent LLM: gpt-4.1-mini (Sarvam, gpt-oss, nano rejected)

- **Status:** Accepted (one swap pending, see Consequences)
- **Date:** 2026-05-01
- **Area:** phone inquiry agent (side project: Twilio line that answers questions and books demos)

## Context
A phone caller hears every extra 500 ms as dead air, but a wrong price,
feature or booking is worse than a slow answer. The flow needs reliable
multi-step tool calls (`check_availability` → slot → name spell-back →
`book_appointment`) and voice-safe output (1-2 sentences, no markdown).
Harness: `tests/phone_compare_harness.py` (14 checks incl. the booking flow).

## Options considered
| Model | Result | Verdict |
|---|---|---|
| gpt-4.1-mini | 14/14; about 596 ms TTFB p50 (India dev box), 1.5-2.5 s per turn | **Chosen** |
| gpt-5.4-mini | 14/14; 502 ms TTFB p50; about 30% more cost | Pending (see below) |
| gpt-4.1-nano | 504 ms (fastest) but failed booking 2/4: skipped spell-back, booked before confirming, invented plans | Rejected: unsafe |
| gpt-4o | 867 ms and 6.25x cost | Rejected |
| Gemini 2.5 Flash | 1,144 ms; got the booking date wrong | Rejected |
| Cerebras zai-glm-4.7 | 14/14 but 902 ms p50 and reasoning-token bloat, about 17x cost | Rejected on cost |
| Cerebras gpt-oss-120b, Groq Llama 70B | Fast, but hallucinated product details and leaked JSON reasoning into spoken text | Rejected |
| Sarvam-M | API returns 400: no tool calling | Rejected |
| Sarvam-30B | Booking 1/4; markdown leaks, multi-paragraph answers, invented features, two 8-second silent turns | Rejected |

## Decision
gpt-4.1-mini, with prompt caching (95% input cache hits after restructuring)
and sentence-level streaming to TTS. Sarvam stays for Indic **speech** (0006),
not as the LLM.

## Consequences
- Re-test from a US-region server: India → OpenAI TTFT was 1.5-1.7 s from
  the old Azure VM. If gpt-4.1-mini stays around 500 ms there, swap to
  gpt-5.4-mini (a one-line change in `inquiry_agent.py`).
- Pending prompt tweak: "lead with the answer in the first 5 words".
- Don't revisit Sarvam LLMs without new tool-calling support, re-tested on
  the same harness.

## Evidence
`python/agents/inquiry_agent.py`, `python/tests/phone_compare_harness.py`,
`python/tests/phone_streaming_harness.py`, `python/archive/scripts/probe_ttfb.py`.
