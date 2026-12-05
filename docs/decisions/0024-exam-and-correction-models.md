# 0024 - Voice exam and correction models after the 2026 retirements

- **Status:** Correction model superseded by 0036 (gpt-6.2-sol). Model choices (exam LLM, summary model) superseded by 0026: gpt-4.1-mini stays. Was: Accepted (sprint) for the summary and correction models; Proposed for the main exam LLM (the user picks after reading the report); code is in the worktree, not committed
- **Date:** 2026-11-27
- **Area:** voice exam, correction

## Context
The voice exam path had not run for about five months. A probe of every model and service on it (2026-11-27) found:
- Exam running summary: Cerebras `llama3.1-8b` and its fallback Groq `llama-3.1-8b-instant` both return 404. `summarization_node` swallowed the error, so the summary was never written. It also retried on almost every turn once the threshold was passed (22 failed calls in a 28-turn session), about 300 ms each.
- Main exam LLM: `gpt-4.1-mini` still works but OpenAI has deprecated it (notice 2026-10-14, shutdown 2027-01-14, replacement `gpt-6-luna`). `gpt-4.1` (qp_agent) has the same dates.
- Correction: DeepInfra `moonshotai/Kimi-K2.5` still answered but has been deprecated since September 2026, with `Kimi-K2.6` as its replacement.
- Tanglish translation: Sarvam `sarvam-m` is deprecated (400); `sarvam-105b` is offered. Not changed here (Tamil path only).
- Deepgram Flux STT, Aura-2 TTS, Sarvam Bulbul TTS and LiveKit Cloud all work.

Latency is the main constraint for the exam LLM: each spoken turn waits for the whole graph.

## Options considered
Exam LLM: same 16 behaviour scenarios + one full 10-question Biology exam per model, scripted student, text harness (`exam_quality/compare_exam_llms.py`). Rule breaks counted over all agent replies (`exam_quality/rulecheck.py`), behaviour judged by reading.

| Option | What we saw | Verdict |
|---|---|---|
| gpt-4.1-mini (baseline) | LLM call p50 1.18 s; no leaked text; praises or confirms in 14 of 101 replies; one "you're on the right track" hint; session cost $0.027 | works until 2027-01-14 |
| gpt-6-luna, effort none | p50 1.21 s; advanced on "I'm ready" and skipped Question 1 of the session; probe and next question in one breath 9 times; repeated sentences 4 times; leaked its own notes once; session $0.005 | rejected: breaks the exam flow |
| gpt-6-luna, effort low | every call rejected: OpenAI does not allow function tools with `reasoning_effort` on chat completions | not usable without the Responses API |
| Cerebras gpt-oss-120b, effort low | p50 0.56 s (2x faster); 0 praise; concise probes; 2 of 100 replies leaked reasoning or tool JSON that would be spoken; sometimes names key points in a probe ("skull or backbone"); session $0.028 | fastest; needs a speech guard |
| Cerebras qwen-3.8-27b | p50 0.68 s; best probing (caught a causation contradiction); praises or confirms in 27 of 101 replies; every reply opens with blank lines (made `[DETECTED: X]` audible, fixed); session $0.094 | breaks the neutrality rule most |

Summary: gpt-6-luna (same as ADR 0022), 1.3 to 6.7 s per call. Correction: Kimi-K2.6 only (the user chose not to compare against K2.5).

## Decision
- `EXAM_LLM` / `EXAM_LLM_BACKUP` pick the exam primary and backup from presets in `agents/exam_agent.py` (`gpt-4.1-mini`, `gpt-6-luna`, `cerebras-gpt-oss`, `cerebras-qwen`). The default stays `gpt-4.1-mini` with Cerebras gpt-oss as backup until the user picks the replacement.
- The running summary uses `gpt-6-luna` (`EXAM_SUMMARY_MODEL` overrides).
- Correction uses `moonshotai/Kimi-K2.6` (`CORRECTION_MODEL` overrides), output cap 16000 (24000 for CLAT) because K2.6 reasons before the JSON.
- `realtime_exam.py` strips the reply before matching `[DETECTED: X]`, so a model that opens with blank lines no longer has the tag read aloud.

## Consequences
- The summary now runs, and it runs before the agent on the student's turn: those turns wait 1.3 to 6.7 s longer (6 of 28 turns in a session). Moving it after the reply is proposed, not done.
- Kimi-K2.6 grades close to Claude's reading (64, 65, 64 for the same answers in three transcripts; Claude's grade about 63) but takes 94 to 236 s and about 12,000 output tokens (about $0.055) per report. The DeepInfra balance ran out on 2026-11-27, so correction is down until it is topped up.
- Real voice latency (bot student through LiveKit Cloud, production agent, clean run): a normal gpt-4.1-mini turn takes 4.3 s median from the student's last audio to the agent's voice. Flux end of turn is 1.6 s (`eot_threshold=0.85`; isolated, 0.7 gives 1.5 s vs 2.6 s and an eager threshold of 0.5 gives 1.0 s), the LLM 1.4 s, Aura first audio 0.4 s, and the return path 0.6 s (LiveKit one way is 0.17 s; 0.45 s unexplained). Redis is 1 ms. Cerebras gpt-oss: 3.1 s. Not changed here; see the report's section 7.
- gpt-4.1-mini must be replaced before 2027-01-14. Revisit this record when the exam LLM is chosen.

## Evidence
`docs/topics/voice_exam_correction_notes.html`; harnesses and results in `exam_quality/` (git-excluded): `compare_exam_llms.py`, `voice_bot.py`, `correct_sessions.py`, `rulecheck.py`, `metrics.py`, `results/run1_*`, `results/voice1_*`.
