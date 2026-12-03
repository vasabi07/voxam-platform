# 0030 - Recall picks chats by their summary first, then searches their messages; one recall tool

- **Status:** Accepted for the two-stage recall and the single tool; Proposed for a code-side "recall first" step (the model often does not call the tool)
- **Date:** 2026-12-02
- **Area:** chat agent, memory, recall
- **Builds on:** 0023 (thread memory, recall over saved chats)

## Context
`recall_history` searched messages in Postgres with two scopes the model had to choose between: this chat, or all
chats. All chats scanned every message the student had ever written, with no index. Timed on synthetic chats in the
project's Supabase database (rolled-back temp tables, one run): 14 ms at 200 messages, 142 ms at 2,000, about 6.5 s at
20,000. The cost grew with messages, and the first step copied every 6 KB embedding.

Each chat already has a title and a structured memory (goal, topics, checked answers, lists given, summary), written
by the memory update that runs every 2 turns. The question was whether to search those summaries first.

## Options considered
| Option | What we saw | Verdict |
|---|---|---|
| Keep the whole scan, add indexes only (GIN full text, HNSW vector) | Full text 1,167 ms to 46 ms and vector 836 ms to 0.4 ms at 20,000 messages. Fixes speed, not the two-scope choice, and HNSW with a per-student filter needs care | Still useful later, not the answer now |
| **Embed each chat's title + memory; search the chats' summaries, then only the chosen chats' messages** | 36 ms at 20,000 messages (1.2 ms to pick chats, 35 ms to search 5 of them) against 6.5 s for the whole scan. 12 of 12 test questions answered correctly, same as the whole scan | **Chosen** |
| Chats and their summaries in Neo4j | Splits chat data over two stores that must stay in sync on every message, delete and privacy request. A graph helps with multi-hop questions, not with "which chat covered X" | Rejected |
| A code-side "recall first" step before the model | Not built. See the agent-level result below | Proposed |

## Decision
- `ChatThread.summaryEmbedding` (`vector(1536)`, text-embedding-3-small of the title and the rendered memory) is
  written whenever a chat's memory changes (`chat_turn.finish_turn`) and filled for old chats by
  `scripts/backfill_thread_embeddings.py`.
- `recall_history` has one default scope, `auto`: the current chat, the 3 chats whose summary is closest to the question,
  and the 2 most recently active chats (so a chat too new to have a summary is still searched), then the existing hybrid
  message search over only those chats. Both stages share one database connection. If nothing is found it widens once to
  the 20 most recent chats before answering "not found". `this_chat` and `all_chats` remain for explicit use.
- The student's id always comes from the verified token, never from the model, and every query filters on it.
- `CHAT_RECALL_TWO_STAGE` (default on) switches back to the whole scan for `auto`.
- The memory rule in the chat prompt now says the model MUST call `recall_history` before saying the student
  "hasn't mentioned" something.

## Evidence
Recall alone (`python/evals/chat/recall_eval.py`): 12 synthetic chats, each with one specific detail (a date, a number,
a wrong answer, a list), memory written by the real memory update. 11 questions with an answer and 1 about something
never discussed, asked from a 13th chat. Run twice. Both the whole scan and the two-stage recall found the right chat
and gave a correct answer on all 12, both times, graded by reading. After sharing one connection, median time was
2.89 s against 2.83 s. The first version opened a second connection and was a second slower, which is why the
stages share one.

Through the whole agent (the model chooses the tool), 6 questions about earlier chats, graded by reading:

| Memory rule in the prompt | Called `recall_history` | Answered from the earlier chat |
|---|---|---|
| Before | 2 of 6 | 1 of 6 (once it called the tool and still denied it) |
| After | 3 of 6 | 3 of 6 |

## Consequences
- Recall cost depends on the number of chats, not messages: stage 1 scans a student's chat summaries (about 300 at most),
  stage 2 scans a few chats.
- A summary can leave out a detail. The recency picks and the widening pass are the safety nets; neither is a guarantee.
  The 12-question test had a detail in every chat and routing found it every time, but the chats were few and distinct.
- **The weak link is the model deciding to call the tool.** Half the time it answered "you haven't mentioned that" without
  searching, even with the stricter rule. One sample of 6 per rule, so this is a signal, not a measurement. The fix is the
  same as search-first: detect "did I say / you mentioned / last time" in code and run recall before the model.
- The timings of the old scan are on temp tables in a small cloud instance, synthetic text, one run each: read them as
  orders of magnitude.

## Files
`python/services/chat_recall.py`, `python/services/chat_turn.py`, `python/agents/chat_agent.py`,
`python/scripts/backfill_thread_embeddings.py`, `nextjs/prisma/schema.prisma`,
`python/evals/chat/recall_eval.py`, `python/evals/chat/results/recall_eval.jsonl`,
`python/tests/services/test_chat_recall_threads.py`.
