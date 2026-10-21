# 0015 - Fine-tuned Qwen2.5-14B proctor (LoRA)

- **Status:** Experiment (measured, not deployed)
- **Date:** 2026-08-25
- **Area:** voice examiner model

## Context
Two goals: a self-hosted examiner to fall back on when OpenAI is down, and
a real fine-tuning project. The model must never reveal answers, always
probe before advancing, decline hints, handle "I don't know" / "skip" /
tool errors, and keep replies under 35 words.

## Options considered
| Choice | Reason |
|---|---|
| Base model: **Qwen2.5-14B-Instruct** over Gemma 4-12B | Gemma 4 needed transformers from GitHub and Python 3.11, and its multimodal processor was overkill for text SFT. Qwen2.5 has native tool calling in Hermes format, which vLLM parses (`--tool-call-parser hermes`). |
| Method: **LoRA** over QLoRA or full SFT | Fits the GPU budget, keeps the base model reusable, fast iteration |
| Serving: vLLM | Tool-call parsing and throughput; required pinning a vLLM/torch/CUDA/triton version matrix, and dropping `--enforce-eager` (it cost 95% of throughput) |

## Results (216-example held-out eval)
| Metric | Base | Fine-tuned | Target |
|---|---|---|---|
| True advance rate | 19.4% | **91.7%** | > 90% |
| Correct advance reason | 69.0% | **97.5%** | > 85% |
| Hint decline | 11.1% | **100%** | > 95% |
| Skip compliance | 22.2% | 81.5% | > 98% ✗ |
| False advance avoided | 98.9% | 87.8% | > 95% ✗ |
| No answer leakage | 99.5% | **100%** | > 99% |
| Replies < 35 words | 93.6% | **100%** | > 80% |

6/8 targets met. The base model "avoided false advances" only because it
almost never advanced at all.

## Decision
Not deployed. gpt-4.1-mini plus the deterministic guards (0002) stays the
examiner. The most important behaviours (probe before advancing, probe caps,
forced advance) are already enforced in code, and the fine-tuned model still misses the two metrics where a mistake hurts most in a live
exam (skipping when asked, not advancing early).

## Lessons
- **Metrics can lie.** A keyword-based "probe quality" metric scored the
  base model 66.9% and the fine-tuned model 8.0%, yet the fine-tuned
  probes were better ("What makes this true in general?" against "Could you
  please elaborate on your answer?"). An LLM-judge pass and side-by-side
  reading told the real story.
- The automated leak check missed a base-model leak ("That matches option C").

## Evidence
`docs/proctor_finetuning_log.md`, `finetuning/` (training and
`evaluate_proctor.py`), commits `77b5067`, `57699aa`, `dc8d019`.
