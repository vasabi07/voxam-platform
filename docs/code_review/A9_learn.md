# A9 - `agents/learn_agent.py` (about 1,290) + `agents/realtime_learn_streaming.py` (about 470)

Reviewed 2026-10-21. Workspace learn mode: a conversational voice tutor
that greets, lets the student pick a document and topic, teaches from the
content, offers web search when the notes don't cover something, and
writes a session summary at the end.

## Fixed today
| Commit | Fix |
|---|---|
| `1a916d6` | **No `LearnSession` row was ever saved.** The insert omitted `id` (no DB default; Prisma generates it client-side) and, in the conversational flow, `lpId` (required). Every insert failed inside a `try`. |

## Open issues
| # | Tag | Where | Issue | Suggested fix |
|---|---|---|---|---|
| 1 | bug | `learn_agent.py:1094-1103` | **The summary only runs if the graph decides teaching is done** (`phase == "teaching"` and no current topic). A student who just ends the call (the normal way) never gets a summary, so even with the insert fixed, history stays mostly empty. That's the learn write path D1 needs. | Run the summary from the realtime session's end/disconnect hook (once, idempotent on `threadId`), not as a graph node. |
| 2 | gap | `realtime_learn_streaming.py` | **Learn voice sessions aren't metered**: no credit monitor, no connected-time tracking, no deduction. Voice minutes are only charged for exams. | Share the exam's `CreditMonitor` / tracker (D3 `timers.py`). |
| 3 | risk | `realtime_learn_streaming.py` | Same concurrent-turn race the exam agent had (no turn lock; fixed there in `2a52253`). | Same lock, or the shared session base class (D3 step 6). |
| 4 | smell | `learn_agent.py:964` | `emit_searching_message_node` returns `state["messages"] + [msg]` (the whole list again); same full-state pattern as A1 #5. Also an unused `query` local. | Return `{"messages": [msg]}`. |
| 5 | smell | `learn_agent.py:740` | Summary LLM built per call; Cerebras/Groq again (A1 #11). | `get_llm("summary")`. |
| 6 | stale | `learn_agent.py:71-76` | "Legacy fields for backwards compatibility" (`lp_id`, `topics`, `current_topic_index`...) next to the conversational flow, and the `/create-lp` + `lp_id` path in `/start-learn-session`. Two flows to maintain. | Pick one (the conversational flow is the newer one) and delete the other with its endpoint. |
| 7 | gap | D1 | `LearnSessionSummary.concepts_student_struggled_with` and `areas_to_review` are exactly the learn signals for the brain, but they're names, not concept ids. | Map to `Concept` nodes (name, then `conceptEmbeddingIdx`) at write time (D1 §5). |

## Priority
**1** (otherwise the learn → brain path has no data) and **3**. **2** only
matters if learn ever charges again.
