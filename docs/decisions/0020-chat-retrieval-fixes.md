# 0020 - Chat retrieval: score inside the user's blocks, never drop a leg, ground the answer

- **Status:** Accepted (sprint); fixes are in the worktree, not yet committed
- **Date:** 2026-11-25
- **Area:** chat, retrieval
- **Relates to:** 0019 (which left retrieval code unchanged on purpose; this record is the change made after measuring it)

## Context
A 51-question check of the chat agent on two chapters (biology, physics) found 5 wrong
answers, most of them because retrieval returned nothing or the wrong blocks. The user then
asked for a bigger sample and for the fixes to be tried. The set grew to **154 questions on
8 documents** (95 hand-written, 59 drafted by gpt-4.1 and spot-checked, 9 that the document
does not answer), run through the real LangGraph agent scoped to one document, as the chat
page does. Each answer was graded against the source pages. A gpt-4.1 judge was tried first, then dropped: it was my choice, an OpenAI model grading
an OpenAI agent, it cost about $4.7 and the account ran out of credits. The grades used here are
mine, from reading the answers (`chat_quality/results/manual_grades.json`); the judge disagreed
with me on 13 answers, mostly marking right answers down because it only saw pages near the
gold page. "Adds facts that are not in the document" was not graded systematically. The sample is in `chat_quality/` (git-excluded, local); the summary is in
`chat_quality/REPORT.md`.

How the old `retrieve_context_with_sources` failed (one Cypher query):
1. **Raw question as Lucene syntax.** "ρ = m/(ne²τ)", "k[A]^3/2[B]^-1", "log(k2/k1)", "4^n",
   "[34, 16, 2]" are syntax errors; the exception was swallowed and the agent was told
   "No relevant content found". 5 of 154 queries.
2. **Either leg empty means zero results.** The query chains `WITH ... collect(...)` with
   grouping keys, so if the vector leg (or then the keyword leg) finds nothing, the query
   returns no rows at all. 10 of 154 agent turns got no passages back.
3. **RRF cut-off above the best single-leg score.** `min_score = 0.018` but a block found
   by one leg scores at most 1/61 = 0.0164, so every single-leg hit was dropped.
4. **Vector and keyword top-15 were taken from the whole index, then filtered to the user.**
   With 300+ CLAT passages in the same index, the user's blocks can be crowded out.

## Options considered
Retrieval replay on the first query the agent sent for each question (143 questions that
have a gold page; recall@5 = a gold block is in the top 5; read-only, no LLM calls):

| Variant | recall@5 | MRR | crashed | empty |
|---|---|---|---|---|
| current production | 131/143 = 91.6% | 0.837 | 5 | 3 |
| + sanitise the keyword query | 136/143 = 95.1% | 0.872 | 0 | 3 |
| + exact cosine over the user's blocks | 137/143 = 95.8% | 0.875 | 0 | 3 |
| + over-fetch keyword hits (200) before scoping | 138/143 = 96.5% | 0.882 | 0 | 2 |
| + fuse the two legs in Python (an empty leg no longer empties the result) | 138/143 = 96.5% | 0.882 | 0 | 2 |
| + no RRF cut-off (**chosen**) | **141/143 = 98.6%** | **0.899** | 0 | 0 |

With the chat scoped to all of the user's documents instead of one, the same final variant
gets 139/143 = 97.2%.

Agent runs on all 154 questions (same questions, graded by me). "Key facts right" = the
key facts are present and nothing contradicts the source.

| Run | key facts right (145 answerable) | not-covered handled right (9) | gold page cited | median first token |
|---|---|---|---|---|
| baseline (old code) | 137 = 94.5% | 7 | 130/145 = 90% | 3.5 s |
| retrieval fixes + grounding rule, run 1 | 141 = 97.2% | 8 | 140/145 = 97% | 3.7 s |
| the same again, run 2 | 141 = 97.2% | 8 | 138/145 = 95% | 3.7 s |
| retrieval fixes only (judge-graded, not re-read by me) | 140 = 96.6% | 5 | 138/145 = 95% | 4.7 s |

- Removing the cut-off alone made the agent answer questions the document does not cover
  (E01 GDP, T01 TCS revenue) from weakly related passages: refusals fell from 7 to 5 (the judge's reading; I did not re-read that run). A
  similarity-score gate cannot fix that: the top vector score of the not-covered questions
  (0.61 to 0.75) overlaps the answerable ones (the six lowest are 0.58 to 0.68). The grounding rule in
  the prompt is what brought refusals back to 8 of 9, in both runs.
- Against the baseline, the full change fixed 6 answers and broke 1 (run 1) or fixed 5 and broke 0
  (run 2). Sign test p = 0.12 and 0.06: suggestive, not significant. The answer gain is small
  because the model already got 94.5% right from the passages it was given; the retrieval gain
  (recall@5 91.6% to 98.6%, no crashes, no empty results) is the firm result.
- The baseline was run once; the fixed code twice. A baseline repeat could not be run (credits).
- Exact cosine over the user's blocks matched the index scores exactly (checked), and ran in
  about 0.1 s for 144 blocks. It does not scale to a user with tens of thousands of blocks.

## Decision
In `python/retrieval.py`, `retrieve_context_with_sources` for a user:
- vector leg: `vector.similarity.cosine` over the user's (and optionally one document's)
  blocks, best 3k above `min_vector_score`;
- keyword leg: the question with Lucene characters turned into spaces and AND/OR/NOT
  lower-cased, over-fetched to 200 hits and then scoped to the user, best 3k;
- fuse with RRF in Python, so a leg that finds nothing does not empty the result;
- default `min_score` is 0.0.
In `agents/chat_agent.py`, add rule 6 (GROUNDING): state only what the retrieved passages
support, say first if the document does not answer.
Not changed: block size, OCR prompt, `retrieve_context` (old function, tests only), the
global no-user query.

## Consequences
- Fixes the hard failures (crashes, empty results) and lifts recall@5 by about 7 points.
  Answer correctness on key facts moves by about 3 points (4 questions of 145).
- The cut-off removal and the prompt rule go together. Do not ship one without the other.
- Remaining wrong answers (the same four in every run): equation numbers are missing from the OCR
  text (C26, and P26 flips); the model's prior beats the passage ("is current a vector?", P25); a large
  block eats the 16,000-character budget so a relevant block is dropped (M09); a question
  the document only touches on gets an outside-knowledge answer without saying so (M13).
- Keyword over-fetch of 200 and exact cosine both assume a modest number of blocks per
  index or per user. Revisit with a per-user index or a filtered vector search if that grows.
- Known and not fixed: thread titles always read "New chat" and long-conversation
  summarisation fails, because `_summary_model` (`llama3.1-8b` on Cerebras) no longer exists.

## Evidence
- `python/retrieval.py`, `python/agents/chat_agent.py`, `python/tests/modules/test_retrieval_fusion.py` (19 tests).
- `chat_quality/` (local): `questions_v2.json`, `run_agent_v2.py`, `judge_v2.py`, `replay_variants.py`, `parity_check.py`, `results/`.
- Parity: the production function and the offline replay variant returned the same top-5 blocks on 152 of 152 queries.
- Page-credit and cost: the six extra documents were ingested straight into Neo4j (133 pages, no Supabase rows, no credits deducted).
