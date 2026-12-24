# A1 - `python/agents/exam_agent.py` (2,016 lines)

Reviewed 2026-10-21 against `portfolio/backend-fixes`. No code changed in
this pass. Tags: **bug** (wrong behaviour), **risk** (works today, breaks
easily), **smell** (maintainability), **stale** (dead or outdated).

## What it is
The LangGraph voice examiner. Graph: `__start__ -> (summarization?) ->
agent -> advance | tools | check_completion -> cleanup`. `agent` builds a
large system prompt per turn (static base, persona, tiered rules, exam
state, running summary, current question) and calls the LLM. A set of
deterministic guards around it does most of the real control: probe caps,
key-point coverage, "done" signals, garble detection, forced advance.

**What's good:** the deterministic guards are the right idea (beta showed
the LLM can't be trusted to pace itself). `advance_question` returning a
`Command` and stripping the tool-call message keeps history clean. The
template-based question presentation (no LLM call) removes a latency and
hallucination source. Prompt ordering is deliberately cache-friendly.

## Issues

| # | Tag | Where | Issue | Suggested fix |
|---|---|---|---|---|
| 1 | bug | `:1732`, `:276`, `:1778` | **`expected_time` has no single unit.** Here it's read as seconds (default 90 at `:1732`, but `5` at `:276`/`:1778`). User-doc questions store minutes (prompt asks for "1-3 minutes", `ingestion_workflow.py:3208`, though the schema says seconds at `:1542`). The beta seed stores 90 (seconds). The text path multiplies by 60 (`api.py` text submit). A 2-minute question gets `ratio = actual / 2`, so nearly every answer is marked `struggled`. That feeds the passage-review tone and the report's timing table. | Pick seconds everywhere. Normalise at the one place questions enter Redis (QP creation) and fix the ingestion prompt. Add a unit test on the ratio. |
| 2 | bug | `:749-761` | **Garble detection almost never fires.** `all_known` includes single letters `a`/`b`/`c`/`d`, and the check is a substring test (`pattern in text`), so any message containing the letter "a" counts as "known". The same applies to `"no"` and `"what"`. | Match whole words / tokens, not substrings. Test with real garbled STT lines from the beta logs. |
| 3 | bug | `:837-842` | Math and chemistry rule injection uses substring keywords. `"log"` matches "logical", `"sin"` matches "single"/"using", and `"element"` matches every legal "elements of the test". So CLAT legal questions regularly get `[CHEMICAL FORMULAS]` / `[MATH NOTATION]` rules in the prompt. Wasted tokens and odd instructions. | Word-boundary regex. Skip math/chem entirely for `exam_type` CLAT legal. |
| 4 | bug | `:677`, `:686` | `"can't"` is a frustration keyword, so "I can't hear you" fires both `frustration` and `technical`. `"don't know"` (frustration) also overlaps the IDK flow. | Order-sensitive matching, or a tiny classifier. At least drop `"can't"` from frustration. |
| 5 | risk | `:1323-1643` | **`agent` mutates `state` in place and returns the whole state** (`state["messages"].append(...)`, `state["exam_started"] = True`, the `_stt_garble_detected` scratch key). It works because `add_messages` dedupes by id, but it's the pattern behind beta #13 (underscore field lost at checkpoint). | Build a local `updates` dict and return only that, like `advance_question` already does. Keep scratch values in locals. |
| 6 | stale | `:170-187`, `:298` | `search_conversation_history` is a stub that always returns "unavailable", yet it's bound to the LLM and advertised in both prompts (`:390`, `:468`). Each call is a full extra LLM round trip in a voice turn. | Remove it from `tools` and both prompts. |
| 7 | stale | `:192-232` | `get_rules` tool is defined but not in `tools`; rules are injected via `_RULES_CACHE` instead. | Delete. |
| 8 | stale | `:3-4`, `:1953`, f-strings | Unused imports (`ChatGoogleGenerativeAI`, `END`, `sys`) and 5 f-strings with no placeholders (ruff F401/F541). | `ruff --fix`. |
| 9 | risk | `:318-348`, `:364` | `select_exam_llm()` does a **blocking** "hi" ping to every provider at session start. The result lands in the module-global `_provider_order`, shared by every concurrent session. | Drop the ping (latency is measured per call anyway), or make it async and store the order per session (config or state). |
| 10 | smell | `:1030` | `summarization_node` constructs a new `ChatOpenAI` client on every call. | Module-level client, or the `get_llm(role)` factory from the standards. |
| 11 | risk | `:1029`, `:27-28` | The summary LLM needs `CEREBRAS_API_KEY` or `GROQ_API_KEY`. Neither is in the local `.env.example` "required" set, so general (non-CLAT) exams silently stop summarising and the context grows unbounded except for the 4-message window. | Fall back to the main provider, or list the key as required. |
| 12 | smell | `:1391` | `Exam start time: {exam_start_time or time.time()}`. The real start time is set at session init (`realtime_exam.py:809`), so the fallback only matters if that's missing. When it is, `get_time_remaining` would always report the full duration. | Omit the line when unset. |
| 13 | smell | `:1188`, `:1413` | Two different defaults for max probes (`.get(bloom, 2)` vs `.get(bloom, 3)`) for the same thing. | One helper `max_probes(state, q)`. |
| 14 | risk | `:445-512`, `:787`, `:1006`, ... | CLAT behaviour is keyed on the literal `exam_type == "clat_legal_reasoning"` in about 12 places, and the CLAT prompt is legal-only ("legal scenario", "no teaching law"). A voice exam on English or logical reasoning would get the general prompt. This matters for D2 (dynamic voice papers across sections). | `is_clat(state)` helper plus per-section prompt addenda. The section is already on each question. |
| 15 | smell | whole file | Prompts (about 600 lines), probing strategy tables, keyword lists, graph wiring and a CLI demo share one module. `agent()` alone is 321 lines. | Split into `agents/exam/{prompts,rules,signals,guards,graph}.py`. Functions stay functions (see standards doc). |
| 16 | smell | `:1093-1151` | Key-point coverage is substring matching (`w in student_text`), so "rule" matches "ruled" and "overruled". It's lenient, which is the safe direction (advances sooner), but it's the core pacing signal and has no tests. | Token match plus a small offline eval set from beta transcripts (`tests/evals/`). |
| 17 | smell | `:1948` | Module import compiles a second graph with `MemorySaver` for tests/CLI. Harmless, but the production path (`get_graph`) and the test path (`graph`) can drift. | Tests call `workflow.compile(MemorySaver())` themselves. |
| 18 | bug-ish | `:1703` | "Bare option" is `len(last_human) <= 30`, so "B because the passage says so" (30 chars) counts as bare. | Use the `[Student selected option X]` prefix and an option-only regex. |
| 19 | risk | `:1835-1860` | `cleanup_exam` creates a Supabase client and does sync HTTP inside the graph. That's fine in a thread, but it's the only DB write in the agent and it swallows failures. | Move to the realtime session's end hook, next to `/end-exam`. |

| 20 | stale (corrected 2026-10-22) | `:1059-1090` | `check_time_warnings` and `realtime_exam.py`'s `warned_flags` are dead code, **on purpose**: on 2026-04-07 the spoken time warnings were removed because they talked over students mid-answer (`797fa15`), and the CLAT timer became a count-up with no pressure (`1fa1297`). The limit is enforced only at the end of a turn (`realtime_exam.py:1211-1221`), so a silent student isn't stopped. | Delete the dead warning code. Keep the soft limit, or add a silent end at the limit (no speech over the student). |

## Brain-related observations (input for D1)
- The persona is read once (`:1363-1380`) and only names weak and strong
  concepts. Nothing about *how* the student was wrong last time reaches the
  examiner.
- `time_per_question`, `passage_performance`, follow-up counts and the
  `[DETECTED: X]` option picks are rich behavioural signals that die with
  the checkpoint. They should feed the student graph after correction.
- The examiner can't target a weak concept, because it only walks a
  pre-built paper. Targeting happens in QP selection (D2), not here.

## Priority
Fix soon: **1** (timing unit), **2** (garble), **6** (dead tool costs latency). #20 was a deliberate product decision, see the entry.
With the refactor (D3): **5**, **9**, **14**, **15**.
