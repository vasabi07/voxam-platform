# 0022 - Chat summary and thread titles: gpt-6-luna instead of the retired Cerebras llama3.1-8b

- **Status:** Superseded by 0026 (gpt-4.1-mini for the demo). Was: Accepted (sprint, interim); a quicker/cheaper model is to be chosen later; code is in the worktree, not committed
- **Date:** 2026-11-26
- **Area:** chat agent, memory

## Context
The chat agent keeps only the last 16 messages (about three turns, since one search turn adds six messages). Everything older reaches the model only through `conversation_summary`, written by `summarization_node` once a thread passes 20 conversation messages or 8000 characters. That node and the thread-title generator share one model, `summarization_llm`, which was Cerebras `llama3.1-8b`. Cerebras no longer serves that model: every call returned 404, the node printed one warning line and returned `{}`, and no summary was ever written. Result in the 44-turn conversation tests: after about turn 11 the agent forgot anything older than three turns, and every thread title stayed "New chat".

## Options considered
| Option | What we saw | Verdict |
|---|---|---|
| Keep Cerebras llama3.1-8b | 404 on every call, silent failure | rejected: dead |
| Groq llama-3.1-8b-instant (the code's existing fallback) | not tested; same silent-failure design | not chosen |
| gpt-6-luna on OpenAI, `reasoning_effort="none"` | 667-char summary of 39 messages, 1.1 s title, about $0.0003 per summary | chosen for now: same model as the agent, no new key or provider |

## Decision
`summarization_llm` is `gpt-6-luna` on the OpenAI API (`reasoning_effort="none"`, no temperature, as for the agent). `CHAT_SUMMARY_MODEL` overrides it, so a quicker or cheaper model can be swapped in without a code change.

## Consequences
- Summaries and titles now work (test thread `convtest-sumB`, 2026-11-26): the summary fired at 9769 characters, covered 39 messages, and the later recap of the whole session was correct.
- The summary text still loses specifics. It did not record that the user answered "medulla" to the first quiz question, so "which one did I get wrong at the beginning?" was answered wrongly ("none"). The same 39 messages summarised with one added instruction (keep quiz questions, the user's answers and corrections, and stated numbers) kept the mistake. Prompt change proposed, not applied.
- Latent issues seen while reading the node, not fixed: the trim to 50 messages assigns a shorter list to a field that uses the `add_messages` reducer, so it removes nothing; a failed summary is still silent; the input is cut to its last 4000 characters, so a long chunk loses its oldest part first.
- gpt-4.1-mini (the agent) is retired on 14 January 2027; the summary model should move together with the agent model.

## Evidence
`python/agents/chat_agent.py` (`summarization_llm`), `chat_quality/conv_turn.py`, conversation log `chat_quality/results/conversations.jsonl` (convs `sumA`, `sumB`), `docs/demo/chat_agent_architecture.html` section 10.
