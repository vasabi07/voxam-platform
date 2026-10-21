# A8 - `agents/chat_agent.py` (1,027), `agents/chat_tools.py` (716), `retrieval.py` (786)

Reviewed 2026-10-21. Workspace-only (CLAT has no chat). Fixed today: chat
user-context tests updated to the `configurable` contract (`aed653b`), and
the Text2Cypher gate hardened (`4c0ba71`).

## What it is
An agentic RAG chat. A LangGraph agent with tools (`search_documents`,
`search_documents_concept`, `list_chapter_contents`, `query_structure`
(Text2Cypher), `get_questions`, plus UI tools for QP/upload/learn forms),
an LLM chosen by `CHAT_LLM_PROVIDER`, a running summary, Redis
checkpointing and a ChatThread mirror in Postgres. Retrieval is
vector + fulltext with RRF fusion and section-sibling expansion.

## Issues
| # | Tag | Where | Issue | Suggested fix |
|---|---|---|---|---|
| 1 | **bug** | `retrieval.py:129-147`, `:213-226` | **"User-filtered" search is post-filtered.** `db.index.vector.queryNodes` returns the global top `limit × 3` from one shared index (every user's uploads, about 300 CLAT passages, every scraped GK story), and *then* keeps only the user's blocks. The same goes for fulltext. As the index grows, the user's chunks fall outside the window and chat says "not in your notes" for things that are. The comment "Pre-fetches user's ContentBlocks, then runs vector/keyword search within that set" describes the intent, not the behaviour. | For per-user corpora (a few thousand blocks), score exactly: `UNWIND userBlocks AS cb ... vector.similarity.cosine(cb.embedding, $qvec)`, ordered and limited, which is fast at this size and has perfect recall. Or raise the candidate count adaptively until k user hits. Keep the index for the cross-corpus CLAT/GK paths. Add an eval: "question answerable only from the user's doc, with a large distractor corpus". |
| 2 | risk | `chat_tools.py:300-345` | Text2Cypher is now read-only (read transaction plus a word-boundary check), but the scope check only requires the scoped `MATCH` to appear *somewhere*. A prompt-injected query can add a second, unscoped `MATCH (d2:Document)` and read other users' content. | Generate parameters, not Cypher: a small set of templated structure queries (chapters, sections, counts, question filters) chosen by the LLM via a tool argument. That removes the class of bug, and the templates already exist in `fallback_structure_query`. |
| 3 | risk | `chat_agent.py:100-105` | An unset key for the selected `CHAT_LLM_PROVIDER` raises at **import**, and `api.py` imports the chat agent at module level, so the whole API (voice exams included) fails to boot if, say, `OPENAI_API_KEY` is missing. | Fail at first chat request, or start without chat and log loudly. |
| 4 | smell | `chat_agent.py:178-185` | The summary model is Cerebras/Groq Llama 8B again (same as the exam agent, A1 #11). With neither key set, summarisation silently stops. | `get_llm("summary")` with a fallback to the main provider. |
| 5 | stale | `retrieval.py:650` | `retrieve_with_concept_boost` (mastery-aware retrieval) has no callers. | Wire it in D1 (read path for chat) or delete. |
| 6 | smell | `chat_agent.py:848` | `ui_tool_names` is computed and unused (ruff F841): routing relies on a separate `execute_tool_names` set, so a new UI tool falls through silently. | One registry of tools with a kind flag. |
| 7 | smell | `chat_tools.py:46-52` | Text2Cypher uses `llama-3.1-8b-instant` on Groq with a hand-written schema string; the schema doc drifts from the real graph (e.g. `QuestionSet` no longer exists; questions are `Question` nodes). | Generate the schema snippet from the graph at startup, or retire Text2Cypher (#2). |
| 8 | test gap | `tests/behavior/test_rag_quality.py` | The only retrieval-quality tests need a live, pre-populated Neo4j and are skipped by default. | Seed a tiny fixture graph in the integration tier; add the #1 recall eval. |

## Priority
**1** first: it's the difference between "chat works" and "chat works until
the index grows", and it's an easy story in an interview. **2** is the
cleanest way to make the chat safe. **3** is one line.
