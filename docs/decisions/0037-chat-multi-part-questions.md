# 0037 - Chat: search each part of a multi-part question on its own

- **Status:** Accepted (document list, `doc` argument, parallel-search prompt, wider read for multi-part document chat). Proposed (search-first for single-part messages in general chat).
- **Date:** 2026-12-13
- **Area:** chat, retrieval
- **Working document:** `docs/topics/chat_agent_issues_2026-12-12.html` (findings, history, process, all tables)

## Context
Running the real chat agent on the restored 6 Dec database (22 documents) showed that single-document questions were
good and questions with several parts were not: comparisons across documents, a report over five subjects, and two
topics in one document. Causes found in code and in the tool-call logs:
1. The prompt listed only 10 of 22 documents (`ORDER BY title LIMIT 10`, unchanged since 25 Jan).
2. Both search tools took only `query`, so one global top 5 served every part; one side could take all the slots.
3. The prompt contradicted itself ("pick ONE retrieval tool per turn", "ask which document"), and the comparison tool
   stays inside one document.
4. In document chat, search-first runs one search on the whole message and the model answers in one call; a message with
   three topics blends into one vague query and a part is missed.
5. The earlier evals (30 Nov, 2 Dec) had 8 of 249 questions with two gold documents, scored a hit when one gold block
   was found, and graded "is the answer right", which a model that knows the subject passes without retrieval.

## Options considered
44 hand-written multi-part questions (26 general chat, 18 document chat), each part with gold documents or pages. Metric
read from the tool-call log: did the searches return a block of the right document (general) or pages (document chat)?
No model judged anything. Same questions, three to five variants.

| Variant | General chat, parts reached | Document chat, parts reached |
|---|---|---|
| Today's code | 52 of 57 (91%) | 29 of 35 (83%) |
| Patch: `doc` argument, parallel-search prompt, all documents listed | 56 of 57 (98%) | 29 of 35 |
| Patch plus dynamic budget | 57 of 57 (100%) | 29 of 35 |
| Prompt line "check the first search for missing parts" | not run | 29 of 35 (no effect) |
| **Wider read (10 sections, 30,000 characters) for multi-part messages** | not run | **32 of 35 (91%)** |

Free retrieval-only check for document chat: 30 of 31 parts at 10 sections against 24 of 31 at 5; splitting the message
at "and" and commas scored 24 of 31. Search-first in general chat (12 questions): median first word 4.0 s to 2.2 s,
cost lower, but 22 of 24 parts against 24 of 24, because one search on a two-part message loses the second part.

## Decision
- The prompt lists every document (limit 100). Both search tools take an optional `doc` (a title or id, resolved against
  the user's own documents; unknown or ambiguous names return the list of titles). It is ignored when a document is
  attached.
- The prompt says: split a request into independent parts (a document, a topic, a subject) and make all search calls in
  the same turn, each query about its own part only; a question that names or implies no document searches all of them.
- `CHAT_DYNAMIC_BUDGET` (default on) sets how much each search reads: general chat 5 results and 16,000 characters for one
  search, a 24,000-character total shared across parallel searches (2 to 3 results each); document chat 5 and 16,000 for
  a single topic, **10 and 30,000 when the message has two or more questions** (`is_multi_part`), 3 and 9,000 each for
  parallel searches. A section longer than its share is cut, not dropped (before, it returned nothing).
- Not adopted yet: search-first in general chat (proposal: only for single-part messages).

## Consequences
- General chat reaches 98 to 100% of parts on this set; document chat 91%. Three document-chat parts are still missed
  (a rate-law definition and a US-market question in the technology report): search quality, not budget.
- Document chat multi-part turns read up to 30,000 characters: cost per turn on the 18 questions rose from $0.053 to
  $0.072 and first word from 1.6 s to 1.75 s.
- The set is small and 3 of its 25 general questions rewrite cases the patch was developed against, so 100% is not a
  claim. A fresh set must be written before reporting a number. The dynamic budget's own effect on general chat (one part
  of 57) is within noise.
- Answers were not graded in this round, only the tool-call log. Answer quality at the wider read is unchecked.
- Rollback: `CHAT_DYNAMIC_BUDGET=0`; the other changes are prompt text and an optional tool argument.
- Production (droplet, paused) was not reachable; its notes say it was built from the 4 Dec commit, which has the same
  chat code as before this change, so it very likely has the same weaknesses.
- Open: a fast "did we cover every part?" check (a small encoder classifier) for documents the student does not name;
  per-document diversity in the top results; the duplicate Current Electricity upload in the test account.

## Held-out check before commit (13 Dec)
28 new multi-part questions and 27 old single-document questions with expected answers, on the committed code, every
answer read by Claude. Parts searched in the right document or pages: 52 of 55 (94.5%, 95% interval 85 to 98%).
Answerable answers right: held-out 26 of 27, old sample 23 of 24 (earlier grades on the same questions 22 of 24).
One wrong held-out answer (a named Class X chapter not searched, then called empty). Not-covered questions are still the
weak spot (declined 2 of 4); this change does not touch it. Grades: `python/evals/chat/data/grades_multi_part.json`.

## Evidence
`python/evals/chat/data/multi_part_general.json`, `multi_part_doc.json`, `python/evals/chat/multi_part_score.py`;
`python/tests/test_chat_multi_part.py` (offline). Spend about $0.91 of OpenAI chat tokens (estimated) for all runs on
13 Dec. Real-code smoke test (8 questions): parts reached as in the table (one known miss), first word 1.8 to 5.1 s except
one 13 s outlier measured while the machine was overloaded.
