# 0027 - Offline chat eval: gold page labels and hand grading, no LLM judge

- **Status:** Accepted
- **Date:** 2026-11-30
- **Area:** chat, evaluation

## Context
The chat agent had been measured in pieces (a TTFB harness, a retrieval A/B on 10 queries, a 154-question quality run in November with a gpt-4.1 judge). For the portfolio we want one repeatable offline eval that reports standard retrieval metrics (hit/recall@k, MRR, MAP, nDCG), answer quality and latency, with numbers that can be defended in an interview. The project rule (CLAUDE.md) is that paid model APIs are for production only and that no model judges anything.

## Options considered
| Option | Evidence | Verdict |
|---|---|---|
| LLM-as-judge for answer quality (RAGAS-style) | The November gpt-4.1 judge cost about $4.7 and disagreed with hand grading on 13 answers over three runs (9 too harsh, 4 too lenient); an OpenAI model grading an OpenAI agent | rejected |
| Gold page labels for retrieval, hand grading (by reading) for answers | Free, deterministic for retrieval, and the grader can read the source; slower and one grader | chosen |
| New question set for the eval | More work, no gain: 154 questions over 8 documents already had gold pages and earlier numbers to compare with | rejected; reuse |
| Graded relevance per stored section (2 = holds a gold page, 1 = within one page) | Lets nDCG mean something; ideal ranking built from every section in the corpus | chosen |
| Report only hit@5 | Documents have 7 to 41 sections, so a random ranking scores 0.50 on hit@5 | rejected; report a random baseline, hit@1, MRR, and an all-documents condition |

## Decision
The offline chat eval lives in `python/evals/chat/`: gold pages and graded section relevance for retrieval, hand grading of answers by reading, mechanical checks for citations, timestamps and token counts for latency and cost. It includes a random baseline, bootstrap intervals, paired sign tests for the hybrid-versus-single-search question, robustness conditions (typos, paraphrases, all documents), and a limits section. The agent and the embedding calls are the system under test, so running them is allowed; nothing calls a model to judge.

## Consequences
- Measured on 2026-11-30: hybrid retrieval hit@1 0.83, hit@5 0.99, MRR 0.90; 142/145 answers right; 8/9 not-covered questions declined; first word median 2.1 s; about $0.003 a turn. The whole eval cost about $0.58.
- Re-running after any change to retrieval, the prompt or the model gives a comparable table. Retrieval-only runs cost about a cent.
- Known weaknesses are written into the report: small easy corpus, labels by the builder, one grader, one run per question.
- Later: a second labeller, a messier corpus, repeat runs to measure noise, run the retrieval part in CI.

## Evidence
`python/evals/chat/results/` (retrieval.json, agent_runs.jsonl, agent_followups.jsonl, agent_summary.json), `python/evals/chat/data/grades.json`, `docs/topics/chat_agent_eval_report.html`, `docs/topics/chat_agent_eval_notes.html`, `python/tests/test_eval_metrics.py`.
