# The voice exam agent and its LiveKit pipeline: Nov 2025 → Oct 2026

How the examiner went from a script that said "Answer recorded" to a
Socratic proctor that probes reasoning in real time, and what each step
cost and bought. Sources: 36 commits on the exam and voice files, the
optimisation log, the voice issues log (20 issues), 87 saved harness
reports (Feb-Apr 2026), the beta replays and the October review.
Decisions are linked to `docs/decisions/`.

## TL;DR
- **v0 (Nov 2025)** didn't examine anyone. It read questions and replied
  "Answer recorded. Ready for the next question?"; no probing, the LLM
  navigated by passing indexes to tools, and nothing advanced the index.
- **Feb 27, 2026:** the first realistic session broke on **14 of 27 turns**
  (hallucinated tool calls; TTS read them aloud). The fix was
  architectural: *code drives the state machine, the LLM writes the words*
  (decision 0002). **Avg turn latency 3,850 ms → 1,529 ms.**
- **March:** a CLAT legal-reasoning examiner on a scripted harness. "Asked
  the student why" went **38% → 83-88%**, "no key-point leak" **88% →
  100%**, "probe depth within Bloom cap" **75% → 94%**.
- **April 2 beta with lawyers:** **8 of 10 questions got no probing.** A
  three-layer fix (prompt, hard guard in code, recital detection) took a
  replay to **10/10 probed**.
- **May → October:** caching, clickable options, keyterm STT boosting.
  One bad bundle commit (May 14) left voice exams **unable to start for five
  months**, found and fixed in the Oct 21 review along with six other
  voice-path bugs, now guarded by static tests.

## Where it is today (one paragraph)
A LiveKit room per session. The agent (an asyncio task inside the API,
decision 0013) streams the student's audio to **Deepgram Flux**, which
signals the end of each turn. One turn at a time (turn lock), the
LangGraph examiner runs:
- **template** question presentation (no LLM call);
- **tiered rules** injected into a cache-friendly prompt;
- **gpt-4.1-mini** for probes, with a Cerebras fallback;
- **code-enforced** probe caps, key-point coverage, "done" detection and a
  hard block on advancing before a probe;
- **guardrails** on the output.

Replies go to **Deepgram Aura** over a persistent WebSocket, sentence by
sentence through a cancellable TTS queue (barge-in stops speech). Every
state change is mirrored to the browser over the **data channel**
(question, passage, probe text, detected answer). Details: §4.

---

## 1. Timeline

### Phase 0: "Exam conductor" (Nov 2025)
`ed80c90`. LangGraph ReAct loop with three tools: `get_current_question`,
`get_current_context`, `get_next_question`, each taking `qp_id` and
`index` **from the LLM**. A sync `RedisSaver`, exiting the process if
Redis was down. The full message history went to gpt-4.1-mini on every
turn. One agent did both "exam" and "learn" mode by swapping prompts.
- **Behaviour:** "STRICT RULES: NO DISCUSSIONS, NO HELP, NO FEEDBACK". The
  model was told to answer with "Answer recorded. Ready for the next
  question?" Nothing was assessed during the exam.
- **Navigation bug baked in:** nothing incremented `current_index`, so
  completion checks could never fire. The model had to keep its place
  itself.
- **Voice (`realtime.py`):** already Deepgram Flux for STT. **Google Cloud
  TTS called synchronously** (a whole sentence synthesised before playing)
  from async code. Each turn ran `graph.invoke` in a thread executor (a
  new pool every turn), with no streaming. No interruptions, no metering,
  no reconnect, nothing shown on screen.

### Phase 1: Plumbing for a real session (Dec 2025 → Jan 2026)
- `fd791d7` (Dec 23): first question **pre-loaded** into state (one fewer tool call);
  examiner moved to **gpt-oss-120b on Cerebras** for latency and cost.
- `acaaef0` (Jan 25), the big one:
  - `TTSQueue` (queued speech, cancel on interrupt);
  - prosody-based interruption classes (acknowledgement / cancel / new input);
  - data-channel messages to the UI;
  - credit monitor;
  - **5-minute reconnect grace**;
  - async Redis checkpointer;
  - running summary (Llama 8B) to bound context;
  - **Groq** as the provider for gpt-oss-120b;
  - learn mode split into its own agent.

### Phase 2: Making it an examiner, then making it not break (Feb 2026)
- `c85dafa` (Feb 7): response metadata for a multimodal UI; `SafeToolNode`
  (a tool exception no longer kills the turn); Orpheus TTS tried.
- `a426044` (Feb 17): **TTS simplified to Deepgram (English) + Sarvam
  (Indic), routed by language**. Google and Orpheus removed (decision 0006).
- `66a917b` (Feb 20): `/end-exam` made idempotent (`creditsDeducted` flag),
  correction moved to Celery (was 10-30 s blocking), no double charges.
- `29f73da` (Feb 25): **student persona** from the mastery graph injected
  into the examiner prompt (the first "memory").
- **Feb 27 session (`session_20260227_*`):** 27 turns, **14 HTTP 400s
  (52%)**, 3 tool calls spoken aloud as text. Diagnosis: the fast model
  hallucinated tool calls that corrupted the history.
- `c2fd35c` (Feb 28), the turning point (decision 0002):
  - rules pre-loaded and **injected in tiers** instead of a `get_rules`
    tool (it was called on 14 of 31 turns, each about 800 ms, and truncated
    the rules);
  - `advance_to_next_question` made a **pure signal** (the index bug was
    0- vs 1-based confusion in LLM-passed params);
  - filler speech baked into advance (one LLM round trip saved per advance);
  - **guardrails module**;
  - **full-session test harness** (scripted 10-question exam with reports).
  - Result: **avg 3,850 → 1,529 ms, P95 6.6 → 3.3 s**; simple probes 340-600 ms.

### Phase 3: CLAT legal reasoning and the beta build (Mar 2026)
- Scripted **CLAT harness** from Mar 9 (`tests/clat_text_harness.py`):
  passage-based scenarios with checks (`asked_why`, `bloom_respected`,
  `answer_leaked`, `advanced`, `legal_probe`, `transition_announced`, ...).
- `31dba88` (Mar 26) **beta deployment build**:
  - passage-based MCQ flow;
  - Bloom-level probing and `follow_up_count`;
  - time tracking;
  - **persistent Deepgram Aura WebSocket** for TTS;
  - `interrupt_on_speech` (barge-in);
  - Docker + nginx.
- Local testing, Mar 26-28, found 12 pipeline bugs (issues log #1-#12),
  fixed in `d67f88f`:
  - **asyncio task garbage-collected mid-exam** (no stored reference);
  - LangGraph Redis saver API change;
  - **`wait_for_playout()` causing 5-30 s of dead silence** (LiveKit's
    queue-size accounting drifts when audio is produced faster than real
    time; replaced by duration-based timing);
  - **cascading interrupts** (17 partial-transcript interrupts in one
    5-second utterance);
  - **track-subscription race**: a student who joined before the handlers
    registered was never heard; fixed by scanning existing participants;
  - passage read aloud for 60-90 s (decision 0007);
  - the first question and later passages not reaching the screen;
  - transcript de-duplication.

### Phase 4: The beta, and learning to make it probe (Apr 2026)
The **April 2 production beta** with lawyers (issues #13-#20):
- **#18:** with answer and reasoning in one breath, the examiner advanced
  at once. **8/10 questions had zero probing.** Cause: contradictory prompt
  rules ("ADVANCE DECISIVELY" vs "probe twice") and no code enforcement.
  Fix in three layers:
  1. consistent prompts;
  2. a **hard guard** in the advance node (no advance with
     `follow_up_count < 1`, with context-aware error text);
  3. option-recital detection.
  Replay: **10/10 probed**, with contextual probes ("strongest
  counterargument?") instead of "why?".
- **#13:** a state field with a leading underscore (`_is_passage_transition`)
  was **silently dropped by checkpoint serialisation**, so Q6 was spoken
  before the passage intro. Plus "yes / I'm ready" was classified as filler.
  Renamed the field; the acknowledgement classification is overridden while
  waiting for a passage.
- **#14** (reading the option text aloud counted as reasoning) was fixed
  the same day (`87554cf`). **#19** (report numbered Q2-Q11) stayed open
  until October.

Then the tuning that followed:
- `6863b0d` (Apr 4): **Qwen3-32B**, which cut tool-call retries per exam
  from **8 to 3**; prompts about 40% smaller; contradictions removed.
- `797fa15` (Apr 7):
  - "process clarifications" ("so I should explain?") no longer treated as answers;
  - keyterms for "Option A-D" (Flux heard "Option eight");
  - **the time-warning speech removed because it talked over students**.
- `1fa1297` (Apr 7): a count-up timer for CLAT (no pressure), a 30-minute
  server guardrail, and the probe text shown on screen.
- `900ff46` (Apr 12): **Cerebras** primary. The tone was softened for 16-17
  year olds, and probing anchored to the passage instead of abstract law.
- `0ac584b` → `179c199` (Apr 13): keyterm `Configure` raced the audio stream
  and broke STT; moved, then **removed** until it could be done safely (see Phase 5).
- `576cced` (Apr 20):
  - **clickable options** (the click is merged with speech at end of turn);
  - **`[DETECTED: X]`** spoken-answer detection;
  - "correctness feedback" in the CLAT prompt ("not quite", steer with passage facts);
  - **gpt-4.1-mini** primary, with Cerebras backup. Full circle from v0
    (decision 0003); see §3 for why.
- `634d664` (Apr 21): click fixes (lock after selection, no click while TTS plays).

### Phase 5: Cost, multimodal and recognition (May 2026)
- `284003f` (May 1): **cache-friendly prompt**, static templates first and
  per-turn state last, with cache-hit telemetry.
- `82ce1b4` (May 9): image questions, with images signed per session.
- `fceaa1b` (May 14): **passage highlights**, plus a large bundled WIP commit.
  **This commit also started passing `product=` to an entry point that
  didn't accept it, so voice exams could not start from here until Oct 21.**
  Nobody ran a voice session in between.
- May (committed Oct 21 as `526d878`):
  - Deepgram SDK 7;
  - **per-question keyterms** via a queue (`Configure` on every advance),
    based on the probe that scored keyterms 3/7 → 5-6/7;
  - curated `stt_keyterms` per passage (`feb9e5e`).

### Phase 6: Review and hardening (Oct 2026)
A file-by-file review (`docs/code_review/A1-A3`) and static analysis found
and fixed:
- the **voice-start TypeError** (since May 14), now guarded by
  `tests/test_agent_entrypoints.py`;
- `config` **used before assignment** in the turn handler: an "okay" during
  speech dropped the turn silently;
- an **unimported helper** on the abandon path (credits deducted, flag never
  set, room never left). The same class as March's issue #9, back on a
  different path. Now guarded by `tests/test_static_scope.py`;
- **two turns running the graph concurrently** → a per-session turn lock;
- `[DETECTED: B]` **spoken aloud** on passage transitions;
- the exam **duration hardcoded to 40 minutes**;
- STT turn tasks without strong references (the March GC bug pattern again).

### Phase 7: The live eval and three fixes (Dec 2026)
The scripted student could only test the first probe, so the examiner was played live: five full exams,
Claude as the student in five personas, every model turn graded by reading, plus a real voice run per mode
(report: `docs/topics/voice_exam_agent_eval_report.html`). Code-enforced rules held everywhere (no cap
exceeded, 1 early advance blocked); the model's wording is the weak part (27 of 58 content probes targeted).
Three bugs it found were fixed on 3 December:
- **Workspace question 1 never reached the screen.** The card was only sent when the index changed, and
  question 1 is read at index 0. Now sent when the exam has just started.
- **Option letters out of order for the examiner and the grader.** Ingestion shuffled options that still had
  printed labels; 1,070 of 1,121 stored MCQs were affected. Options are now relabelled by position
  (`lib/mcq_options.py`) in the examiner's prompt and the grader's paper, and stripped at ingestion.
- **No Flux reconnect.** A socket that died on its keepalive left the student unheard for the rest of the exam.
  A drop (failed send, close, or 5 s with no Flux message; Flux updates every ~0.25 s) now reopens Flux on the
  same audio stream with keyterms replayed, and the agent asks the student to repeat.

Then the probes themselves. A replay harness (`evals/exam/replay.py`) re-runs every graded turn from its saved
checkpoint, graded by Claude under a written rubric. Baseline 37% of probes targeted (leading 33%). Causes were in our
own instructions: the "You mentioned X, what about Y?" template, a guardrail that let key points through as
questions, two forced probes per workspace answer, stock CLAT probes that assumed facts. Five passes later: a "how to
probe" prompt section, a hidden `[CHECK covered= missing=]` line the model writes first, code that makes the action
match that check, a one-time rephrase for probes that name a missing key point or invent passage content. Result:
56-75% targeted across the last three passes, leading 10-20%, move-on decisions clean. ADR 0033 (proposed); the next
lever is a model comparison on the same replay set.

Then the context (ADR 0034). The examiner now reads one base prompt with the decision rules in order, one mode part,
the current question (options lettered by position, numbered key points, the CLAT passage text every turn), only the
current question's messages, and an `[EXAM STATE]` line; the running summary is gone. The rubric was relaxed on one
point at the product owner's request: a probe cued by a word from the question counts as good (the grader gives half
credit after a cue). Replay, good probes: baseline 44%, rebuild on gpt-4.1-mini 73%, on gpt-6-luna 81%, on Cerebras
gpt-oss 69%. A whole-passage CLAT window and a background planner (strict 0.5 s wait) did not help; the planner is
built but off. gpt-6-luna is the default (gpt-4.1-mini retires 14 Jan 2027). The final eval ran live on a
DigitalOcean droplet in New York, next to OpenAI, LiveKit and Deepgram: 81% good probes (34 of 42), examiner call
median 1.12 s. It found four small bugs, fixed the same day: luna calling the advance tool on the greeting, a "let's
move on" as the closing line, non-answers (time, go back, hint) using up probes, and the summary running inside the
turn (+1.7-2.7 s on 4 of 105 turns) for nothing.

**14 Dec: barge-in gap (decision 0038).** "Sounds good" over the examiner stopped
the speech and was then ignored, leaving silence. Acknowledgements now leave it
talking, and a short "stop" also clears the buffered audio. "I don't know" and "skip
this question" are no longer dropped as cancels. Offline tests only;
not yet tried in a live call.


---

## 2. v0 vs now

| | v0 (Nov 2025) | Now (Oct 2026) |
|---|---|---|
| Role | Read questions, record answers | Socratic examiner: probes reasoning per Bloom level, never reveals answers |
| Who controls flow | The LLM (tools with LLM-supplied indexes) | Code: advance is a signal; caps, coverage, "done", block-before-probe |
| Question presentation | LLM call via tool | Template, no LLM call |
| Rules | Two long mode prompts | Static cacheable base + tiered rule injection + per-question Bloom strategy |
| Context | Full history every turn | Window (general) / current passage (CLAT) + running summary |
| Model | gpt-4.1-mini | gpt-4.1-mini (after gpt-oss / Groq / Qwen3 / Cerebras), Cerebras fallback |
| Latency | not measured | Avg 1.5 s per turn, probes 340-600 ms (last measured Feb 28, on Groq; not re-measured since the model change) |
| STT | Deepgram Flux | Flux + per-question keyterms; Sarvam for Indic |
| TTS | Google, synchronous whole sentence | Deepgram Aura over a persistent WS, sentence streaming, cancellable |
| Interruptions | None | Barge-in on confirmed speech; intent classes; acknowledgement override |
| UI sync | None | Data channel: question, passage, probe, answer, warnings, completion |
| Input | Voice only | Voice + clickable options + detected spoken option |
| Session safety | None | Credit monitor, reconnect grace, join timeout, 30-min guardrail, idempotent end |
| Memory | None | Mastery persona at start (D1 extends it) |
| Testing | `__main__` demo | Scripted session harnesses, beta replays, unit + static guards |

## 3. Why the model went full circle
v0 used gpt-4.1-mini, and because the agent did almost nothing, no model
limits showed. Once the agent had to hold a real conversation, the
bottleneck looked like latency, so it moved to gpt-oss-120b (Cerebras, then
Groq, then Cerebras again; about 200 ms TTFT, about $0.03 per exam). Those models broke the state machine (Feb 27), and the fix
moved control into code. After that, the remaining failures were
**instruction-following** (probing, tone, feedback), not latency; Qwen3 was
better (retries 8 → 3) but not enough. With the prompt restructured for
caching, gpt-4.1-mini's cost and latency became acceptable, and its
instruction following was the deciding factor. Fast models stay as the
fallback.

## 4. The LiveKit / realtime side

**Session lifecycle**
1. `/start-*` creates the session, caches the paper and duration in Redis,
   mints two tokens (student, `exam-agent`) for a fresh room, and spawns the agent task.
2. The agent joins and publishes its audio track. It then **checks for
   participants already in the room** (the March race fix).
3. Greeting (LLM), then a fresh TTS WebSocket opens.
4. Turn loop, one at a time.
5. End: all questions done, the 30-min guardrail, credits exhausted, or the
   student leaves. The browser then calls the idempotent `/end-exam`, which
   triggers correction.

**Timers:** initial join 180 s, reconnect grace 300 s, credit check every 60 s, session guardrail 30 min.

**Data channel protocol**
| Direction | Type | Purpose |
|---|---|---|
| agent → browser | `instruction` | Greeting / instruction text on screen |
| | `passage` | Show a passage (question withheld until "ready") |
| | `question` | Question card (+ passage, highlight, image, position) |
| | `probe` | The examiner's follow-up as a caption |
| | `answer_registered` | Highlight the option (click echo or `[DETECTED: X]`) |
| | `warning`, `force_end`, `exam_complete` | Credits low, forced end, done |
| browser → agent | `option_selected` | A click; merged with the next spoken turn, or processed alone if silent |

**Hard-won lessons (all from real failures)**
| Lesson | Incident |
|---|---|
| Keep references to fire-and-forget tasks | Agent task GC'd mid-exam (Mar #1); turn tasks (Oct) |
| Don't trust SDK playout accounting; measure | `wait_for_playout()` silences of 5-30 s (Mar #6) |
| Debounce barge-in | 17 interrupts in one utterance (Mar #7) |
| Handle "already joined" | Student never heard (Mar #8) |
| UI state must follow the server, not infer it | Old passage stuck on screen (Mar #11, #12) |
| Every state field must survive serialisation | Underscore field dropped (Apr #13) |
| Send config to a stream before audio, and await it | Keyterm `Configure` race broke STT (Apr 13) |
| Silence the agent while the student speaks | Time warnings removed (Apr 7) |
| One turn at a time | Concurrent graph runs (Oct) |

**Capacity notes (planning estimates, not load-tested):** per session, 2
persistent WebSockets plus HTTP bursts. On 4 vCPU / 16 GB the estimate
was about 20-40 concurrent voice sessions, CPU-bound (`docs/scaling_architecture.md`).

## 5. How the testing evolved
| When | Harness | What it could catch |
|---|---|---|
| Nov 2025 | `__main__` demo | Nothing systematic |
| Feb 28 | Full-session harness (scripted 10-question exam, per-turn latency, tools, transcript report) | Latency, skipped questions, tool misuse |
| Mar 9 → | CLAT scripted scenarios with behaviour checks | Probing, leaks, Bloom caps, transitions |
| Apr 4 | Beta replays (`tests/beta_replay_*.py`) | Regressions on real beta transcripts |
| Apr 20 | Clickable-option scenarios (17-21), per-node latency | Click/voice merge |
| Aug | Fine-tuning eval, 216 examples, 8 metrics (decision 0015) | Behavioural rates for a candidate model |
| Oct | Offline unit and static guards | Entry-point signatures, read-before-assign, imports |

**Measured trend on checks that ran throughout** (scripted single runs,
keyword-based checks, so noisy):

| Check (pass %) | Feb 26* | Mar 9 | Mar 16-17 | Apr 2-4 | Apr 20 |
|---|---|---|---|---|---|
| asked why / probed | 38 | 83 | 81-88 | 73-85 | 21 |
| no key-point leak | 88 | 100 | 100 | 100 | 79 |
| probe depth within Bloom cap | 75 | 86 | 94 | 94 | 100 |

\* Feb 26 is the general (non-CLAT) session harness; from Mar 9 it's the
CLAT scenario harness, so the first step mixes two scenario sets.

**The Apr 20 column is a warning, not noise.** That day's redesign
(clickable options plus "correctness feedback" that steers with passage
facts) shows **key-point leaks in about 1 in 5 checks**, and the "asked
why" check collapsed. Part of that is the check still expecting the old
"why did you choose that?" style, and part looks real. The harness wasn't
re-run to green before the May work went on top. Re-baselining it is the
first step when the local stack is up.

## 6. Patterns worth remembering
1. **Don't let the LLM own state.** Every serious failure (Feb 27, #18)
   was the model deciding *what happens*. Code now decides.
2. **State that isn't in the schema doesn't exist.** An underscore field
   (#13) and closures in the realtime session hid state from the
   checkpointer, and from readers.
3. **The same bug comes back unless a test remembers it.** Scope
   NameErrors in March and October; task GC in March and October. Static
   guards exist now.
4. **A harness only helps if it gates changes.** Apr 20 regressed on the
   harness and nothing stopped it; a five-month outage followed a bundled
   commit nobody ran.
5. **Measure before swapping models.** The big wins were architectural (60%
   latency cut) or prompt-structural (caching), not model swaps (decision 0004).

## 7. Still weak (from the October review)
Flux drops are now reopened (Dec 2026; the answer said into the dead socket is lost); blocking Supabase calls in the
voice loop (A2 #1); garble detection that almost never fires (A1 #2);
`expected_time` units (A1 #1); the 930-line closure-based session awaiting
the `ExamVoiceSession` refactor (D3); the Apr 20 harness regression above.

## 8. Interview talking points
- "The first version didn't examine anyone. Here's the path to a proctor
  that probes 10/10 questions." (Phases 0 → 4)
- "52% of turns broke with a fast model. I moved control flow into code;
  latency dropped 60% as a side effect." (Feb 27 → 28)
- "A field named with an underscore was silently dropped by checkpoint
  serialisation, so the agent read the next question before the passage."
  (#13: debugging distributed state)
- "I went cheap-and-fast, then back to gpt-4.1-mini, and I can tell you
  exactly why." (§3)
- "My harness caught a regression on Apr 20 and nothing enforced it. Here's
  the gate I'd add." (§5, honesty about process)
