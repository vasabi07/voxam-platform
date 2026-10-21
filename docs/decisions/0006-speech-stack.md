# 0006 - Speech: Deepgram Flux STT + Aura TTS (English), Sarvam (Indic)

- **Status:** Accepted
- **Date:** 2026-02-17 (TTS simplified); keyterms 2026-04 → 05
- **Area:** voice pipeline

## Context
Voice exams need fast speech in both directions, reliable end-of-turn
detection (so the examiner neither interrupts nor stalls), and correct
recognition of legal vocabulary (case names, statutes). There's also
Tamil/Hindi support for workspace users.

## Options considered
**TTS.** Probes were written for OpenAI TTS-1 (incl. streaming), Kokoro and
Orpheus 3B (DeepInfra, Together), Inworld, Google Cloud TTS (Neural2
Indian voices), Gemini TTS and Sarvam Bulbul (`python/archive/test_*tts*.py`,
`test_orpheus_*`, `test_kokoro_tts.py`, `test_inworld_latency.py`,
`test_neural2_indian.py`, `test_sarvam_*`). Their numeric outputs weren't
saved; the outcome is recorded in commit `8e92843` ("Remove Google/Orpheus
TTS, simplify to Deepgram + Sarvam only") and the measured production
number: **Deepgram Aura 2 TTFB 300-410 ms, consistent** (voice pipeline log).

**STT.** Deepgram Flux (`flux-general-en`) provides model-side end-of-turn
events, which removed hand-rolled silence timers. Keyterm boosting was
probed on two legal clips (`docs/flux_keyterm_probe_report.md`):

| Mode | Clip score |
|---|---|
| No keyterms | 3/7 |
| Keyterms in URL params | 5/7 |
| `Configure` before audio (flat shape) | 5/7 |
| `Configure` mid-stream | 5/7 |
| `Configure` swapped between clips | 5/7 → **6/7** |
| `Configure` "wrapped" shape (blog-post format) | Connection closed (1005) |

## Decision
- English: **Deepgram Flux** for STT and **Deepgram Aura** for TTS over a
  persistent WebSocket, with REST fallback, streamed sentence by sentence
  through a cancellable TTS queue (barge-in stops speech on confirmed words).
- Indic: **Sarvam** Saaras STT (translate mode into English for the LLM)
  and Bulbul TTS.
- **Per-question keyterms** are sent to Flux as a flat `Configure` message
  on every question advance (passage-level `stt_keyterms` curated in the
  CLAT content).
- Google, OpenAI, Orpheus, Kokoro and Inworld TTS were removed from the code path.

## Consequences
- One vendor for English speech: simpler, but a Deepgram outage takes
  voice down. There's no STT reconnect yet (review A3 #1).
- The "prosody" signals (`EagerEndOfTurn` / `TurnResumed`) need
  `eager_eot_threshold`, which isn't set, so those branches are dead
  (A3 #2). Decide: enable or delete.
- `CLAUDE.md` still mentioned Google TTS for India; corrected on 2026-10-22.

## Evidence
`python/agents/realtime_base.py` (`generate_and_stream_tts`,
`create_stt_handler_with_prosody`), `python/lib/tts_queue.py`,
`python/services/exam_keyterms.py`, `docs/flux_keyterm_probe_report.md`,
`docs/voice_pipeline_issues_log.md` (latency breakdown), commits `8e92843`,
`44f2906`, `99d6213`, `6090e52`, `fe29bc2`.
