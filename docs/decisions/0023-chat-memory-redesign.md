# 0023 - Chat memory: conversation-only history, structured thread memory, recall over saved chats, highlight-and-ask

- **Status:** Accepted (sprint); code in the worktree, not committed
- **Date:** 2026-11-27
- **Area:** chat agent, memory, data
- **Supersedes in part:** 0022 (the summary node it describes is replaced; the model choice stands)

## Context
The chat agent sent the model its last 16 raw messages. One search turn is about six messages
(question, two tool calls, two tool results, answer), so the window held about three turns,
and tool results were most of the roughly 40,000 input tokens per search turn. Older turns
reached the model only through a 3-5 sentence summary that started after 20 conversation
messages (about turn 10), so turns 4-10 were in neither place. The summary kept topics, not
the details students come back for (their wrong answers, the dates they mentioned, the list
the agent gave). There was no way to look at another chat or an older one. A form tool call
(`request_learn_form` etc.) left an unanswered tool call in the history, and every later
request in that thread failed with an OpenAI 400 until it slid out of the window.

## Options considered
| Option | What we saw | Verdict |
|---|---|---|
| Keep raw-message window, raise it to 40 | more tokens per call (tool results), still no details after the window | rejected |
| Conversation-only view of earlier turns + current turn in full | 8 turns in view; tool results only for the turn in progress; a one-line note keeps which tools and pages were used | chosen |
| Bigger free-text summary | still lossy, the model rewrites and drops items | rejected |
| Structured thread memory, model returns a delta, code merges | details are kept as typed items with message id and date; the model cannot delete them | chosen |
| Memory update before the agent (old place) | adds 1-3 s to the turn's first token | rejected |
| Memory update after the answer, every 2 turns | first token unaffected; the turn's stream stays open for the update | chosen |
| Recall in Neo4j | would mix chat history into the content graph | rejected |
| Recall in Postgres: full text + pgvector, fused with RRF, Luna reads the excerpts | one call; works per student and across chats; no new service | chosen |
| Highlight-and-ask stored in the message text | messy on reload | rejected |
| `ChatMessage.quote` JSON column | quote shows on reload and reaches the model as its own block | chosen |

## Decision
- `agents/chat_history.py` builds what the model sees: up to 8 earlier turns as user message +
  final answer + `[turn note: ...]`, then the current turn in full. Unanswered tool calls get a
  synthetic ToolMessage. The checkpoint itself is unchanged.
- `agents/thread_memory.py` keeps `ChatThread.memory` (goal, student facts, topics, checked
  answers with verdict and correction, key points such as lists, open items, narrative). A
  gpt-6-luna call with a typed schema returns only new or changed items every 2 completed
  turns, after the answer; code merges them. The boundary is a message id
  (`summarizedThroughId`), not a position.
- `services/chat_recall.py` + the `recall_history` tool: hybrid search over the student's own
  `ChatMessage` rows (this chat or all chats, optional dates), neighbours attached, Luna answers
  from the excerpts with the date and chat name. Messages are embedded when saved.
- Highlight-and-ask: the chat UI sends `{messageId, role, text}`; it is stored in
  `ChatMessage.quote` and shown to the model before the user's message.
- Form tool descriptions now say when not to open a form ("help me revise" is answered in chat).
- Schema change applied with `prisma db push` (additive: pgvector extension, two ChatThread
  columns, two ChatMessage columns). Python talks to Postgres for recall through psycopg.

## Consequences
- See the report `docs/topics/chat_memory_and_fixes_plan.html` for the before/after runs.
- Recall scans one student's messages without an index; add GIN (full text) and HNSW (pgvector)
  indexes when a student has tens of thousands of messages.
- The memory update keeps the turn's stream open for about 2 s every second turn (the answer is
  already shown); move it off the request if that matters.
- `messageId` in a quote is the client's id for messages sent in the current page session (the
  server ids arrive only on reload); the quoted text is what the model uses.
- Superseded parts of 0022: the summary node, its 20-message trigger, the 4000-character cut and
  the no-op trim are gone; gpt-6-luna remains the memory/recall/title model.

## Evidence
`python/agents/chat_history.py`, `python/agents/thread_memory.py`, `python/services/chat_recall.py`,
`python/services/chat_turn.py`, tests in `python/tests/agents/test_chat_history.py`,
`python/tests/agents/test_thread_memory.py`, `python/tests/services/test_chat_recall_turn.py`;
conversation runs `chat_quality/results/conversations.jsonl` (convs memA/memB/formA/recallA, old
vs new), harness `chat_quality/conv_turn_v2.py`, baseline code `chat_quality/baseline/`.
