# 0032 - Ingestion: read every page with vision, keep the rule-based hybrid as an experiment

- **Status:** Accepted (sprint); hybrid path Experiment, not built
- **Date:** 2026-12-02
- **Area:** ingestion

## Context
The workspace takes any document a student uploads: a physics chapter full of
equations, a history chapter with maps, a slide export, a scanned report. The
first pipeline (the legacy path) read the PDF's text layer with PyMuPDF, asked a
model to guess the heading hierarchy, and sent figures to a separate classifier
and captioner. Its fallback is still in the code (ADR 0008, 0019).

An obvious third idea is a hybrid: use the text layer for pages that are plain
prose (free, exact) and send only pages with equations, tables or figures to a
vision model.

## Options considered
| Option | What we saw | Verdict |
|---|---|---|
| A. Legacy path: PyMuPDF text, model-guessed hierarchy, separate figure steps | Chapter 3 of NCERT Class XII Physics (26 pages), scored against the PDF's own text layer: 5 of 12 headings recovered, 6 of 11 blocks with a tight page range, 17 flattened exponents (`10-8`), no LaTeX, 148 running-header and page-number lines in the text, 0 of 55 figures attached | Kept as the fallback only |
| B. Read every page with vision (Qwen3-VL-30B per page, or Mistral OCR on the whole file) | Same chapter, run twice: 11 to 12 of 12 headings, 10 to 15 of 14 to 15 blocks with a tight page range, all `=` signs kept, about 690 LaTeX expressions, 7 flattened exponents, 0 noise lines, 12 to 13 of 55 figures attached, word recall 97% (95% before). Costs more time: about 60 to 75 s of OCR for 26 pages against a few seconds for Mistral, and about $0.0007 per page | Chosen |
| C. Hybrid: text layer for prose pages, vision for pages with maths or figures | Not built, not measured. Estimate only: about 180 of the 214 physics pages look maths-heavy, so it would skip at most about 16% of the OCR calls on physics | Deferred, see below |

## Decision
Read every page with vision. The reason is generality, not a measured gap to
the hybrid. The workspace has to cope with whatever is uploaded, and a router
that decides per page ("if it has an equation, if it is a table, if it is a
scan, if the text layer is garbled, if it is two columns ...") turns into 30 or
40 rules that each need a test and keep growing with every new kind of
document. One path with no branches is simpler to run, test and explain.

The hybrid stays an experiment. It is not in the production pipeline and the
claim "full OCR is better than a hybrid" has **not** been tested. It is a
planned side comparison (legacy, full vision, hybrid on one maths-heavy and
one text-heavy chapter) after the main chat eval.

## Consequences
- Slower and a little more expensive per page than text extraction, but cheap
  in absolute terms (about $0.15 of OCR for the 214-page physics book).
- Output varies run to run: the same chapter gave 15 blocks and 14 blocks on two
  runs, with different page ranges. Quote ranges, not one run.
- A vision model can still misread a symbol. The mechanical scores compare
  words and `=` signs with the text layer; whether each formula is right has to
  be checked by reading page images (a sample, still to do).
- A silent failure was found while measuring: when OpenAI returned a non-200
  response, the context-prefix step returned an empty prefix with no log line
  and one whole chapter came out with no prefixes. It now logs the status.
- Revisit if the hybrid comparison shows a large saving with no quality loss
  on text-heavy documents.

## Evidence
- Scores: `python/evals/ingestion/results/ingest_leph103_before.json` (A),
  `ingest_leph103_vlm.json` (B, second run), scorer `python/evals/ingestion/ingest_eval.py`.
- Ingestion script: `python/scripts/ingest_eval_docs.py` (`--no-questions`, `--skip`).
- OCR model choice: ADR 0019. Earlier Mistral decision: ADR 0008.
- Study of the pipeline over time: `docs/evolution/04-document-ingestion.md`.
