# Harnesses and evals: how testing AI agents evolved here

VOXAM's agents are LLM-driven, voice-first and slow to test by hand, so
most of the year's progress came from building the right harness for each
question. This is the history of those tools, and of what each one could
and couldn't catch. Per-agent results are in `01`-`04` and `06`.

## TL;DR
- **No tests (Nov 2025)** → **live-LLM behaviour tests and a TTS race
  unit test** (Jan) → **scripted text-only exam sessions with per-turn
  latency** (Feb 28) → **behaviour checks per scenario, with saved reports**
  (Mar-Apr, 87 reports) → **replays of real beta transcripts** (Apr 4) →
  **per-stage timing, routing probes and retrieval A/B** (May) → **a
  fine-tuning eval with 8 behavioural metrics** (Aug) → **offline unit
  tiers and static guards** (Oct: 0 failing, 588 passing).
- The enabling idea was the **text-only harness**: drive the real
  LangGraph agent with scripted student turns and **no STT/TTS/LiveKit**.
  That made agent behaviour testable in seconds instead of a live call.
- Two failures of process: a harness that flagged a regression on Apr 20
  wasn't gating anything, and most of the eval code and reports were
  **gitignored**, so the evidence wasn't in the repo (fixed 2026-10-22).

## 1. Timeline
Dates are commit dates; for the gitignored `tests/eval/` files they're file
modification dates, marked "file date".


| When | Harness | Question it answered | What it couldn't catch |
|---|---|---|---|
| Nov 2025 | `__main__` demos in each agent | "Does it run?" | Everything |
| Jan 25 | `tests/behavior/test_llm_quality.py`, `test_chat_agent_live.py` (live LLM calls); `tests/test_tts_race_conditions.py` | Prompt behaviour on fixed inputs; TTS queue races | Multi-turn flow |
| **Feb 28** | **`tests/exam_full_session.py`, `exam_text_harness.py`**: a scripted 10-question session, single thread, per-turn latency, tools used, summarisation events, a transcript report | Latency per turn, skipped questions, tool misuse. Produced the 3,850 → 1,529 ms numbers | Whether the probing was *good* |
| Mar 9 → | **`tests/clat_text_harness.py`, `clat_full_session.py`**: passage-based CLAT scenarios with named checks (`asked_why`, `answer_leaked`, `bloom_respected`, `advanced`, `legal_probe`, `transition_announced`, `option_detected`) | Behaviour per scenario, trackable over time (`tests/exam_session_reports/`, 87 reports to Apr 21) | Real student phrasing; checks are keyword-based |
| **Apr 4** | **`tests/beta_replay_test.py`, `beta_replay_reasoning.py`**: replay the April 2 beta transcripts | Regressions on real behaviour: #18 went 2/10 → **10/10 probed** | Only the cases that happened |
| Apr 10 (file date) | `tests/eval/eval_model_comparison.py` + `exam_scenarios.py`: gpt-oss-120b vs Qwen3-32B, LLM-judged (probe relevance, naturalness, tone, difficulty for a 16-17-year-old) | Model choice for the examiner (Qwen3: retries 8 → 3 per exam) | Small n |
| Feb 26 (file date) | `tests/eval/eval_exam_agent.py` (DeepEval: Socratic quality, leak prevention, voice fit) | Graded quality with an LLM judge | Costs money; run by hand |
| (committed May 14) | `tests/benchmark_hallucination.py` | The exact Feb 27 bug: tool-call syntax emitted as text after an advance | n/a |
| Apr 22 | `tests/exam_3q_eval.py`, `test_clat_correction.py` | Exam → correction end to end | n/a |
| **May 1-3** | `tests/eval/chat_agent_ttfb_harness.py` (TTFB **per stage**: tool decision, retrieval, stream); `archive/scripts/probe_chat_tool_calling.py` (routing on 3 golden cases); `tests/eval/rag_ab_harness.py` (4 retrieval variants on 10 golden queries); `tests/eval/chat_agent_harness.py` (10 scenarios against a known chapter) | Where chat latency goes; which model routes comparisons correctly; whether rerank/context-prefix help | Answer correctness is read by a person ("analyst reads the report"), not scored |
| May | `tests/phone_compare_harness.py` (14 checks incl. the booking flow), `phone_streaming_harness.py`, `phone_filler_flow_harness.py`, `archive/scripts/probe_ttfb.py` | Phone model choice; time to first spoken word; how fillers and answers concatenate | Real phone audio |
| May 14 | `tests/test_highlight_e2e_harness.py` | Passage highlights end to end | n/a |
| **Aug 25** | `finetuning/evaluate_proctor.py`: 216 held-out examples, 8 behavioural metrics, base vs LoRA | Whether fine-tuning beats the base model | Its own keyword metric was wrong (below) |
| **Oct 21-22** | Test tiers (`--run-integration`, `--run-live`), stale tests fixed, `tests/test_agent_entrypoints.py`, `test_static_scope.py`, `test_live_imports.py`, correction scoring and Cypher-gate unit tests | Runs offline in under a minute; catches the bug classes found in review | LLM behaviour (that's the eval tier) |
| **Nov 30** | `python/evals/chat/` (decision 0027): gold page labels for 154 questions over 8 documents, retrieval metrics (hit@k, recall, MRR, MAP, nDCG) with a random baseline and bootstrap intervals, the real agent run end to end with every answer graded by reading, latency percentiles and cost per turn | Whether search ranks the right section first; whether answers are right and decline when the document is silent; first word 2.1 s median | One grader, labels by the builder, small easy corpus (7 to 41 sections per document), one run per question |

## 2. What each step taught
- **Strip the I/O to test the brain.** The text-only harnesses (Feb 28)
  run the production graph with scripted turns. That's why behaviour bugs
  could be fixed in hours instead of per live call.
- **Name the behaviours, then count them.** The CLAT checks turned
  "the agent feels off" into "asked_why 38% → 83-88%, leak-free 88% → 100%"
  (`01-exam-agent-and-voice.md` §5).
- **Real transcripts beat invented scenarios.** Scripted scenarios missed
  #18 (answer plus reasoning in one breath); the beta replay reproduced it
  and proved the fix.
- **Time each stage, not the total.** The per-stage TTFB split showed the
  plumbing wedge (retrieval 1.4 s → 0.8 s) and that "fast" models were
  slow at answering (`03-chat-rag.md`).
- **Metrics can lie.** The fine-tuning eval's keyword "probe quality"
  metric scored the base model 66.9% and the fine-tuned one 8.0%; reading
  the outputs showed the opposite (decision 0015). Keyword checks in the CLAT
  harness have the same weakness (Apr 20, below).
- **A harness that doesn't gate is a dashboard.** On Apr 20 the CLAT harness
  showed key-point leaks in about 1 in 5 checks after a redesign. Nothing
  blocked on it, and the May work went on top.

## 3. The evidence wasn't in the repo
The root `.gitignore` treated `python/tests/eval/` and
`python/tests/exam_session_reports/` as "generated outputs". That
swept in:
- the **harness source code** (`tests/eval/*.py`);
- the **golden query sets**;
- every report cited by the chat and exam docs.

**Fixed 2026-10-22:** the harness code and golden sets are tracked; new
reports stay ignored by default, and the runs cited in `docs/decisions/`
and `docs/evolution/` are let through (8 TTFB runs, the latest retrieval
A/B, 3 chat-agent runs, the model comparison, and all 87 exam session
reports). All 114 files were secret-scanned first (no hits).

## 3b. Live exam eval (2026-12-03)
The scripted student could only test the first probe, because it cannot answer a probe it has not seen. The new
runner (`python/evals/exam/live.py`) plays one turn per call against the production graph on the Redis checkpointer,
with the voice loop's pre-filters, guardrails and data-channel decisions, so a student can be played live. Claude
played five personas (strong, misconceptions, evasive, CLAT hint-seeker, CLAT bare letters) over 46 questions and
graded all 118 model turns by reading (`grades.json`, labels with reasons); `analyze.py` does the deterministic
checks. `voice_run.py` runs one real LiveKit exam per mode and checks data-channel order and timing.
Result: graph median 1.35 s, p90 2.6 s; caps held everywhere; 27 of 58 content probes targeted. Found two data bugs
(printed option letters out of order in 1,070 stored MCQs; a wrong key), two pipeline bugs (no question card for
workspace Q1; no Flux reconnect) and wording faults. Report: `docs/topics/voice_exam_agent_eval_report.html`.
Cost $0.15 of OpenAI for the text exams.

## 4. What's missing
- **A gate.** Run the CLAT and replay harnesses (text-only, about a minute
  with a live LLM) before merging changes to `agents/exam_agent.py`; fail
  on a drop in `asked_why` or any leak.
- **Re-baselined checks.** The CLAT checks still expect the pre-Apr-20 probing style.
- **Scored correctness for chat.** Golden queries have anchors, but answers
  are read by a person; an LLM judge with spot-checks would make it a number.
- **Voice-path tests without a room.** The realtime session can't be
  tested offline until the `ExamVoiceSession` refactor (D3) gives it fakes.
- **Load tests.** Capacity figures (about 20-40 voice sessions per 4 vCPU)
  are estimates.

## 5. Interview talking points
- "The breakthrough for testing a voice agent was not testing the voice:
  a text-only harness drives the real graph with scripted turns."
- "I turned vibes into counters: 'asked why' 38% → 88%, and real beta
  replays to prove fixes."
- "One of my metrics said fine-tuning made probes 8× worse. Reading the
  outputs said the opposite. Here's how I check metrics now."
- "My harness caught a regression and nothing enforced it; here's the gate."
