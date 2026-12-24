# The phone agent (side project): Mar → May 2026

A Twilio phone line that answers questions about VOXAM and books
consultations for institutions. A small agent, but the hardest latency
budget in the project: a caller hears every pause. Sources: 5 commits, the
phone harnesses, and the notes behind decision `0005`.

## TL;DR
- **v0 (Mar 26):** LangGraph inquiry agent on gpt-oss-120b (Groq) with
  `book_consultation` and `end_call` tools.
- **Apr 29:** a real phone line: TwiML webhook with signature check and a
  **JWT-secured media WebSocket**, **token streaming to TTS sentence by
  sentence**, **Cal.com** availability + booking, SMS confirmation,
  programmatic hang-up, per-turn latency metrics. gpt-4.1-mini primary,
  Cerebras fallback (Groq dropped).
- **May 1:** **cache-friendly prompt** (about 2,400 static tokens first):
  **about 95% input-token cache hits, about 50% lower input cost**;
  comma-boundary chunking: first audio **200-500 ms sooner** on long answers.
- **May:** a 14-check comparison harness rejected gpt-4.1-nano, gpt-4o,
  Gemini 2.5 Flash, Cerebras GLM and gpt-oss, and both Sarvam LLMs (decision 0005).
- Paused after the Azure trial ended (2026-05-05); a gpt-5.4-mini swap
  waits on numbers from a US-region server.

## Timeline
| When | Change | Why / effect |
|---|---|---|
| Mar 26 (`31dba88`) | Inquiry agent: product Q&A, consultation booking, end call; gpt-oss-120b on Groq | First version |
| Apr 22 (`1d01a68`) | Inquiry-agent updates, first test scripts | |
| Apr 27-29 (`a7db642`) | TwiML webhook + Twilio signature validation; JWT in the WS URL; Deepgram keyterm "VOXAM"; hardcoded greeting + parallel LLM init; prosody-based interruption classes; `astream_events` → sentence TTS; bridging phrases during tool calls ("Checking availability, one moment."); Cal.com fixes (attendee phone, slot ranges instead of 16 slots); SMS with meeting link; hang-up via REST; booking-flow fixes (no premature confirmation) | Live test calls exposed auth, latency, booking and UX problems. gpt-4.1-mini about 1.5-2.5 s per turn; Groq/Cerebras faster but poor at tool calls |
| May 1 (`5426fc7`) | Static prompt prefix, dynamic suffix (date/time, caller) at the end; cache telemetry; comma-boundary chunking; `_extract_sentence` bug fix; legacy prompt kept behind `INQUIRY_PROMPT_LEGACY=1` for A/B | About 95% cache hits, about 50% input-cost cut; first audio 200-500 ms sooner |
| May 1 | `tests/phone_compare_harness.py` (14 checks incl. check availability → slot → name spell-back → book) | gpt-4.1-mini and gpt-5.4-mini both 14/14 (596 vs 502 ms TTFB p50 from India); nano fastest (504 ms) but failed booking 2/4; Sarvam-M has no tool calling; Sarvam-30B 1/4 with markdown leaks and 8-second silences |
| May 5 | Azure trial ended | India → OpenAI TTFT had been 1.5-1.7 s from that VM; decisions deferred to a US-region re-test |

## v0 vs then
| | v0 | May 2026 |
|---|---|---|
| Transport | none | Twilio media stream over a JWT-secured WS |
| Model | gpt-oss-120b (Groq) | gpt-4.1-mini, Cerebras fallback |
| Speech out | n/a | Token streaming → sentence (and comma) chunks → TTS, with bridging phrases during tools |
| Booking | a tool that recorded a request | Cal.com availability + booking, SMS confirmation |
| Cost control | none | 95% prompt-cache hits |
| Testing | none | 14-check comparison, streaming and filler-flow harnesses |

## Lessons
- **Perceived latency is a design problem.** Bridging phrases, comma
  chunking and "lead with the answer" (pending) cut dead air without a
  faster model.
- **Fast and wrong is worse than slow.** Every faster model failed the
  booking flow or invented product facts (decision 0005).
- **Prompt layout is a cost lever.** Moving dynamic values to the end
  turned 95% of input tokens into cache hits. The same change was then
  applied to the exam agent (`284003f`).

## Open
Re-test from a US server, then decide on gpt-5.4-mini; the "lead with the
answer in five words" prompt rule; the Twilio webhook points at a dead ngrok URL.
