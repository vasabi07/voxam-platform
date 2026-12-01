# Chat agent evals (offline)

An offline eval of the VOXAM chat agent: the same fixed questions and the same documents every time, so a
change to the code shows up as a change in a number. No users, no browser. It has three parts.

| Part | Script | Calls a model? | What it answers |
|---|---|---|---|
| 1. Retrieval | `retrieval_eval.py` | embeddings only (about $0.00002 a query) | Does search put the page with the answer near the top? |
| 2. End to end | `agent_eval.py`, then grading by reading, then `agent_report.py` | the production chat model (gpt-4.1-mini), about $0.004 a turn | Is the answer right, does it say "not covered" when it should, how fast is it, what does it cost? |
| 3. Unit tests of the metrics | `tests/test_eval_metrics.py` | no | The metric code is correct (hand-calculated cases). |

## Rules this eval follows
- **Nothing is judged by a model.** Retrieval is scored against gold pages written by a person. Answers are
  graded by a person (here: Claude, reading each answer against the source) and stored in `data/grades.json`.
  There is no LLM-as-judge anywhere. This is also the project rule (see `CLAUDE.md`).
- The only paid calls are the ones the product makes itself: query embeddings, and the chat model answering.
- One question at a time for latency, so the harness does not distort the timings.

## Data (`data/`)
- `questions.json`: 154 questions over 8 documents (a biology chapter, a physics chapter, chemical kinetics,
  CS searching, history, maths, macroeconomics, a business report). Each has `gold_pages` (the pages that hold
  the answer, written by reading the source), a `kind` (factoid, definition, compare, numeric, ...), and for
  106 of them an `expected` answer. 9 ask about things the document does not contain (`gold_pages` is empty);
  the right answer to those is "the document does not cover this".
- `paraphrases.json`: 37 of the questions reworded by hand, same answer, different words.
- `followups.json`: 12 two-turn conversations (the second turn is a short follow-up like "and for a zero order
  reaction?").
- `grades.json`: the hand grades for the agent run (`C` right, `P` partial, `W` wrong, `A` correct "not covered",
  `X` answered a not-covered question anyway).

## What "relevant" means in retrieval
Documents are stored as sections ("content blocks"), each with a page range. For a question, a block has grade 2
if its page range contains a gold page, grade 1 if it is within one page of one, else 0. Recall, precision, MRR,
MAP count grade 2 only. nDCG uses the grades. `ndcg_strict` counts grade 2 only. The ideal ranking for nDCG is
built from every block in the corpus.

## Running it
The documents live in the project's Neo4j under one test user (set `EVAL_USER_ID` to that user's id; find it with
`MATCH (u:User)-[:UPLOADED]->(d:Document) RETURN u.id, count(d)`). The scripts run inside the API container, which has
the dependencies and the credentials; pass the id with `docker exec -e EVAL_USER_ID=...`:

```bash
docker cp python/evals python-api-1:/app/evals
docker exec -e EVAL_USER_ID=$EVAL_USER_ID -w /app python-api-1 /app/.venv/bin/python -m evals.chat.retrieval_eval
docker exec -e EVAL_USER_ID=$EVAL_USER_ID -w /app python-api-1 /app/.venv/bin/python -m evals.chat.agent_eval --n 154
docker exec -e EVAL_USER_ID=$EVAL_USER_ID -w /app python-api-1 /app/.venv/bin/python -m evals.chat.agent_eval --followups
docker cp python-api-1:/app/evals/chat/results python/evals/chat/
python -m evals.chat.grade_view results/agent_runs.jsonl 0 25      # read, then write data/grades.json
python -m evals.chat.agent_report
```
`agent_eval.py` has a spend guard (`--budget`, default $0.70) and resumes where it stopped.

## Known limits
See the report. The short version: the documents are small (7 to 41 sections each), so top-5 hit rate is easy
and chance level is high; MRR, hit@1 and the all-documents condition are the discriminating numbers. One grader,
one question set, and the labels were written by the same person who built the system.
