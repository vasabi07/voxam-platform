# 0028 - Chat structure queries: gpt-4.1-mini on OpenAI instead of the retired Groq llama

- **Status:** Accepted (sprint)
- **Date:** 2026-12-01
- **Area:** chat agent, tools

## Context
`query_structure` (counts and lists such as "how many chapters") asks a small model to write a Cypher query, checks it for writes, and runs it in a read-only transaction. That model was `llama-3.1-8b-instant` on Groq. Groq's deprecations page lists it as shut down on 2026-08-16 for free and developer keys, and docs/decisions/0024 records the same model returning 404 in this project. No Groq key is set in the local env file. With the key empty, `ChatOpenAI(api_key=None, base_url=groq)` makes the OpenAI client read `OPENAI_API_KEY` from the environment, so the OpenAI key would have been sent to api.groq.com (checked offline with a dummy key; no request was made). The tool fell back to a fixed structure query on every call, so answers still came back, but only the basic outline.

## Options considered
| Option | Evidence | Verdict |
|---|---|---|
| Keep the Groq model | shut down; key empty; forwards the OpenAI key | rejected |
| gpt-4.1-mini on OpenAI | the model used everywhere for the demo (0026); no new provider or key | chosen |
| A smaller OpenAI model (nano or newer) | not tested for this task; gpt-4.1-nano failed the phone-agent booking test (0005), a different task | later, after the demo |
| Replace Text2Cypher with a few fixed queries | safer (no model-written Cypher); suggested in docs/code_review/A8_chat_retrieval.md | later |

## Decision
`cypher_llm` in `python/agents/chat_tools.py` is gpt-4.1-mini on the OpenAI API. `CHAT_CYPHER_MODEL` overrides the model name, so a smaller or newer model can be tried without a code change.

## Consequences
- The Cypher step can work again, and no key is sent to a third party.
- The model retires on 2027-01-14 (0026); this moves with the other helper calls.
- Not measured: none of the 154 questions in the chat eval (0027) used this tool.
- The Cypher safety gate and the read-only transaction are unchanged.

## Evidence
`python/agents/chat_tools.py` (`cypher_llm`, `query_structure`), `python/tests/agents/test_chat_cypher_gate.py`, `docs/topics/chat_agent_eval_notes.html` section 1.9.
