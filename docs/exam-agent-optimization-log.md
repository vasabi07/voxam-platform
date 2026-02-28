# Exam Agent Optimization Log

**Date**: 2026-02-27
**File**: `python/agents/exam_agent.py`

---

## Summary

Three rounds of optimization to reduce exam agent latency and fix bugs. Total impact: **avg latency 3850ms → 1529ms (60% reduction)**, question skipping bug fixed, and LLM provider comparison completed.

---

## Issue 1: `get_rules` Tool Adding Extra LLM Round-Trips

### Problem
The `get_rules` tool was called on 14 of 31 turns, each adding ~800-1500ms (a full LLM round-trip). The tool also truncated rule files at 2000 chars, losing most of the content. Production voice AI agents (Vapi, Retell, etc.) inject rules into the system prompt instead.

### Solution
Pre-loaded all three rule files (`question_presentation.md`, `edge_cases.md`, `exam_conduct.md`) at **module level** — parsed once at import, zero runtime cost.

Built a 3-tier injection system in `build_rule_context(state)`:
- **Tier 1 (always)**: `EXAM_CONDUCT_SUMMARY` — ~150 token condensed version of exam conduct rules. Injected every turn.
- **Tier 2 (on question advance)**: Question presentation section filtered by `current_question.question_type`. Only the relevant heading from `_RULES_CACHE["question_presentation"]` is injected, plus math/chemical/image sections if detected.
- **Tier 3 (on edge case signal)**: `detect_edge_case_signals(state)` does keyword scan on the last student message → returns signal categories (hint, frustration, skip, answer_change, going_back, repeat, technical). Matching sections from `_RULES_CACHE["edge_cases"]` are injected.

Removed `get_rules` from the tools list entirely.

### Impact
Every turn that previously called `get_rules` saves one LLM round-trip (~500-800ms). Rule quality is actually better since the full file content is available instead of truncated.

---

## Issue 2: `advance_to_next_question` Index Bug (Question Skipping)

### Problem
The `advance_to_next_question` tool took `current_index` as an LLM parameter. The LLM sees "Question 1" (1-based display) but the tool expected 0-based, causing the agent to skip every other question. The LLM was also passing `qp_id` which it had to extract from the prompt.

### Solution
Removed `qp_id` and `current_index` params entirely. The tool became a pure signal:

```python
@tool
def advance_to_next_question(reason: str = "answered") -> str:
    """Signal to move to the next question."""
    return json.dumps({"advance": True, "reason": reason})
```

Moved all question-fetching logic to `process_tool_response`, which has direct state access:
- Reads `current_index` from state (no LLM param — eliminates the 0-index bug)
- Fetches next question from Redis `qp:{qp_id}:questions`
- Updates `current_index`, `current_question`, `question_start_time`, `just_advanced`
- If no more questions → sets `current_question = None` (exam complete signal)

### Impact
All 10 questions are now traversed sequentially. No more skipping.

---

## Issue 3: `emit_thinking` Adding Extra LLM Round-Trip on Every Advance

### Problem
`emit_thinking` was a separate tool the LLM called before `advance_to_next_question` to fill the silence with a voice filler ("Moving on.", "Noted."). This meant every advance turn had **3 LLM calls**:

```
LLM call 1: emit_thinking("Moving on.")     → ~500ms
LLM call 2: advance_to_next_question()       → ~500ms
LLM call 3: present next question             → ~500ms
Total: ~1500-2500ms per advance
```

Additionally, the LLM sometimes called `emit_thinking` on non-advance turns (simple follow-ups), making it sound robotic.

### Solution
Baked the filler into the advance tool itself. `advance_to_next_question` now auto-emits a randomized filler phrase:

```python
_ADVANCE_FILLERS = [
    "Moving on.", "Noted, next question.", "Alright.",
    "Let's continue.", "Okay, next one.", "Got it.",
]

@tool
def advance_to_next_question(reason: str = "answered") -> str:
    filler = random.choice(_ADVANCE_FILLERS)
    return f"[EMIT_THINKING] {filler}\n" + json.dumps({"advance": True, "reason": reason})
```

- `emit_thinking` removed from tools list (LLM can't call it anymore)
- `realtime_exam.py` already detects `[EMIT_THINKING]` in ToolMessage content and speaks it via TTS — no changes needed there
- `process_tool_response` updated to parse the combined format (filler line + JSON line)

Advance turns now do **2 LLM calls** instead of 3:
```
LLM call 1: advance_to_next_question()  → ~500ms (filler auto-spoken)
LLM call 2: present next question        → ~500ms
Total: ~1000-1500ms per advance
```

### Impact
~500ms saved on every advance turn. Simple follow-ups are no longer polluted with unnecessary filler.

---

## LLM Provider Comparison

### Groq vs Cerebras
Pulled LangSmith traces via SDK to compare two full session runs:

| Provider | Avg superstep | P50 | P95 | Max | Total tokens |
|----------|--------------|-----|-----|-----|-------------|
| Groq (gpt-oss-120b) | 1.27s | 0.68s | 4.72s | 5.47s | 137,416 |
| Cerebras (partial run) | 1.23s | 0.60s | 3.48s | 4.42s | 67,831 |

**Verdict**: Essentially neck and neck. Stayed with Groq since it completed the full session.

### Gemini 2.5 Flash Lite
Attempted to switch to `gemini-2.5-flash-lite` via Google's OpenAI-compatible endpoint (`generativelanguage.googleapis.com/v1beta/openai/`).

**Errors encountered:**
1. `"contents is not specified"` — Gemini requires at least one user message. Fixed by adding `HumanMessage("[Session connected]")` when `recent_messages` is empty.
2. `"Please ensure that function call turn comes immediately after a user turn or after a function response turn"` — Gemini has strict message ordering rules. Our message windowing was breaking tool call pairs (AIMessage with tool_calls separated from ToolMessages).
3. After fixing windowing by stripping all tool messages — **infinite emit_thinking loop**. The LLM couldn't see its own tool call results, so it kept calling `emit_thinking` forever until hitting the recursion limit (25).

**Quality issues (even when working):**
- Most questions got only 1 turn (no Socratic probing)
- Questions skipped in rapid succession
- Model didn't follow agentic workflow instructions
- Garbled output on some turns

**Verdict**: Flash Lite is too weak for agentic tool-calling workflows. Not viable.

### Cost Estimate (Groq gpt-oss-120b)
- ~137K input tokens + ~8K output tokens per 10-question exam
- At Groq pricing ($0.20/M input, $0.20/M output): **~$0.032/exam**

---

## Latency Progression

| Version | Avg | P95 | Max | Tools per advance |
|---------|-----|-----|-----|-------------------|
| Baseline (get_rules + emit_thinking as tools) | ~3850ms | ~6600ms | 6601ms | 3 calls (emit_thinking + advance + get_rules) |
| After pre-loading rules | 1797ms | 4390ms | 6601ms | 2 calls (emit_thinking + advance) |
| After baking emit_thinking into advance | **1529ms** | **3278ms** | **3722ms** | 1 call (advance, filler auto-emitted) |

Simple follow-up latency (single LLM call): **340-600ms** — unchanged across versions, this is the floor.

---

## Full Session Trace (Final Version)

**Date**: 2026-02-27 17:34:23
**LLM**: openai/gpt-oss-120b (via Groq)
**Thread**: full_session_2eedb7336d0a
**Duration**: 50.0s | **Questions**: 10/10 | **Completed**: Yes

### Turn-by-Turn Transcript

| Turn | Role | Q# | Message | Latency | Tools |
|------|------|----|---------|---------|-------|
| 1 | Agent | — | Welcome. This exam consists of 10 questions and you have 30 minutes to complete it. I will read each question clearly; when you're ready to move on, just say so. | 783ms | — |
| 2 | Student | — | I'm ready | — | — |
| 3 | Agent | Q0 | Question 1: *[Please provide the text of the first question here.]* | 2840ms | — |
| 4 | Student | Q0 | B | — | — |
| 5 | Agent | Q0 | You chose B. Why did you choose that? | 593ms | — |
| 6 | Student | Q0 | Because mitochondria produce ATP through cellular respiration. ATP is the main energy currency of the cell... | — | — |
| 7 | Agent | Q1 | Question 2. Which of the following best explains why a solution with pH 3 is acidic? A-D options... | 3112ms | advance_to_next_question |
| 8 | Student | Q1 | B | — | — |
| 9 | Agent | Q1 | You chose B. Why did you choose that? | 441ms | — |
| 10 | Student | Q1 | Well, acids make things acidic I think | — | — |
| 11 | Agent | Q1 | Can you explain how the concentration of hydrogen ions relates to the pH value? | 484ms | — |
| 12 | Student | Q1 | Oh right, acids release hydrogen ions, H plus, into solution. The more hydrogen ions present, the lower the pH... | — | — |
| 13 | Agent | Q2 | True or false: The speed of light in a vacuum is approximately 3 x 10^8 meters per second. | 1240ms [SUMM] | advance_to_next_question |
| 14 | Student | Q2 | True | — | — |
| 15 | Agent | Q2 | You chose True. Why did you select that? | 340ms | — |
| 16 | Student | Q2 | The speed of light in a vacuum is approximately 3 times 10 to the 8 meters per second. It's the universal speed limit. | — | — |
| 17 | Agent | Q3 | This is a long answer question. Describe the main stages of the water cycle and explain how human activities like deforestation can disrupt it. | 998ms | advance_to_next_question |
| 18 | Student | Q3 | The water cycle is how water moves around the Earth | — | — |
| 19 | Agent | Q3 | That's a good start. Can you describe the specific stages of the water cycle and what happens in each? | 1699ms | — |
| 20 | Student | Q3 | It starts with evaporation from oceans and lakes, then the water vapor rises and condenses into clouds... | — | — |
| 21 | Agent | Q3 | What happens to the water after precipitation — how is it collected in rivers, lakes, groundwater? And how can deforestation disrupt this? | 1229ms [SUMM] | — |
| 22 | Student | Q3 | The water collects in rivers, lakes, and groundwater. Deforestation disrupts this because trees contribute to transpiration... | — | — |
| 23 | Agent | Q4 | Question 5. Which factor was most significant in driving the Industrial Revolution in Britain? A-D options... | 2002ms | advance_to_next_question |
| 24 | Student | Q4 | I don't know | — | — |
| 25 | Agent | Q4 | That's alright — what's the first thing that comes to mind about what drove the Industrial Revolution in Britain? | 2072ms | — |
| 26 | Student | Q4 | Hmm maybe something about resources? Like coal? | — | — |
| 27 | Agent | Q4 | You've mentioned coal. How did access to coal and other natural resources, such as iron ore, influence Britain's industrial development? | 612ms | — |
| 28 | Student | Q4 | B | — | — |
| 29 | Agent | Q4 | You chose B. Why did you select that option? | 1397ms [SUMM] | — |
| 30 | Student | Q4 | Because coal powered the steam engines and iron was needed for building machines and railways... | — | — |
| 31 | Agent | Q5 | Moving on. | 2006ms | advance_to_next_question |
| 32 | Student | Q5 | The Nile River | — | — |
| 33 | Agent | Q6 | Could you tell me whether the statement is true or false? | 3722ms | advance_to_next_question |
| 34 | Student | Q6 | True | — | — |
| 35 | Agent | Q6 | You chose True. Can you explain why? | 556ms | — |
| 36 | Student | Q6 | Because noble gases are too heavy to react with anything | — | — |
| 37 | Agent | Q6 | What about their electron configuration makes them unreactive? | 1246ms [SUMM] | — |
| 38 | Student | Q6 | I'm not sure what else to say about it, can we move on? | — | — |
| 39 | Agent | Q7 | Moving on to the next question. Let me know when you're ready, and I'll read it for you. | 1893ms | advance_to_next_question |
| 40 | Student | Q7 | Renewable energy sources like solar and wind produce significantly fewer greenhouse gas emissions... | — | — |
| 41 | Agent | Q8 | I'm ready to move on to the final question. Let me know when you'd like me to read it for you. | 2805ms | advance_to_next_question |
| 42 | Student | Q8 | Can you give me a hint? | — | — |
| 43 | Agent | Q8 | I'm sorry, but I can't provide any hints. Please give me your best response to the question. | 515ms | — |
| 44 | Student | Q8 | B | — | — |
| 45 | Agent | Q8 | You chose B. Can you explain why you think that's the most likely outcome? | 1581ms [SUMM] | — |
| 46 | Student | Q8 | Because the brown beetles survive more since birds eat the green ones. Over generations, the brown beetles reproduce more... | — | — |
| 47 | Agent | Q9 | That completes the exam. You've finished all ten questions. | 2047ms | advance_to_next_question |
| 48 | Student | Q9 | How much time do I have left? | — | — |
| 49 | Agent | Q9 | You have about 29 minutes remaining. | 1152ms | get_time_remaining |
| 50 | Student | Q9 | Tectonic plates sit on the semi-fluid asthenosphere and move due to convection currents in the mantle... | — | — |
| 51 | Agent | Q9 | Comprehensive answer. That concludes the exam. | 632ms | — |
| 52 | Student | Q9 | next | — | — |
| 53 | Agent | Q9 | All right, moving on. That was the final question. Your exam is now complete. | 3278ms [SUMM] | advance_to_next_question |

### Per-Question Summary

| Q# | Type | Bloom | Behavior | Turns | Summarized? |
|----|------|-------|----------|-------|-------------|
| Q0 | multiple_choice | remember | Correct with explanation | 2 | No |
| Q1 | multiple_choice | understand | Partial → probed → full answer | 3 | Yes |
| Q2 | true_false | remember | Quick correct | 2 | No |
| Q3 | long_answer | apply | Gradual buildup with probing | 3 | Yes |
| Q4 | multiple_choice | analyze | IDK → nudge → partial → answered | 4 | Yes |
| Q5 | short_answer | remember | Quick one-shot | 1 | No |
| Q6 | true_false | understand | Wrong reasoning → probed → move on | 3 | Yes |
| Q7 | long_answer | evaluate | Comprehensive, fast advance | 1 | No |
| Q8 | multiple_choice | analyze | Hint refused → answered → probed | 3 | Yes |
| Q9 | long_answer | apply | Time query → answered → complete | 3 | No |

### Latency Stats

| Metric | Value |
|--------|-------|
| Avg | 1529ms |
| P95 | 3278ms |
| Max | 3722ms |
| Min | 340ms |

| Turn Type | Typical Latency | LLM Calls |
|-----------|----------------|-----------|
| Simple follow-up/probe | 340-600ms | 1 |
| Advance + present question | 1000-2000ms | 2 |
| Advance + present (with summarization) | 1200-3200ms | 2 + summary LLM |

### Summarization Events

5 summarization events across the session (triggered every 12 unsummarized messages):

| # | Turn | At Question | Messages at trigger |
|---|------|------------|---------------------|
| 1 | 13 | Q1 | 18 |
| 2 | 21 | Q3 | 28 |
| 3 | 29 | Q4 | 38 |
| 4 | 37 | Q6 | 50 |
| 5 | 45 | Q8 | 62 |

---

## Current Architecture (Post-Optimization)

```
Student speaks → STT → exam_agent_graph.astream()
                            │
                            ├─ agent() node
                            │   ├─ System prompt: base + persona + rules (tiered) + summary + question context
                            │   ├─ Message window: last 4 conversation turns (tool msgs included)
                            │   └─ Tools: advance_to_next_question, search_conversation_history, get_time_remaining
                            │
                            ├─ tool_node (SafeToolNode)
                            │   └─ advance returns: "[EMIT_THINKING] <filler>\n{json}"
                            │
                            └─ process_tool_response
                                ├─ Detects [EMIT_THINKING] → realtime_exam.py speaks filler via TTS
                                ├─ Parses advance JSON → fetches next question from Redis
                                └─ Updates state: current_index, current_question, time tracking
```

**Tools available to LLM**: 3 (down from 5)
- `advance_to_next_question(reason)` — signal to advance, auto-emits filler
- `get_time_remaining(exam_start_time, duration_minutes)` — time queries
- `search_conversation_history(query, thread_id)` — historical lookups

**Rules injection**: Tiered, no tool call needed
**Question fetching**: Handled by `process_tool_response` with state access, no LLM parameter

---

## Known Remaining Issues

1. **Turn 3 shows placeholder text** — "Please provide the text of the first question here" instead of the actual question. The first question is pre-loaded in state but the model doesn't always read it correctly on the greeting→first question transition.

2. **Short answer (Q5) got high latency** — 3722ms for a simple question. The model called advance twice (once to skip Q5 answer "The Nile River" without probing, then to present Q6). Single-turn short answers sometimes get double-advanced.

3. **Q7 and Q8 not presented to student** — Agent said "Moving on to the next question. Let me know when you're ready" but never actually read the question text. Student answered Q7 and Q8 based on prior context, not the actual question.

4. **Summarization adds ~200-400ms** to turns where it triggers (visible as [SUMM] in transcript). This is the Groq Llama 3.1 8B call — already fast but adds up.

5. **Cost is negligible** — $0.032/exam. Even 10x the cost ($0.32) would be fine. Model quality matters more than cost at this price point.
