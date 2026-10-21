# Proctor Fine-Tuning Log — Qwen2.5-14B-Instruct + LoRA

## Goal

Fine-tune an open-weight 14B model to replace `gpt-4.1-mini` as the Socratic exam proctor
in VOXAM's voice exam pipeline. The model must:
- Never reveal the correct answer
- Always probe before advancing to the next question
- Decline hint requests
- Handle edge cases: "I don't know", "skip", tool call errors, frustrated students
- Generate short responses (< 35 words) suitable for voice

Two use cases: (1) a self-hosted backup when OpenAI is down, (2) a portfolio-quality
fine-tuning project to blog about.

---

## Model Choice: Qwen2.5-14B-Instruct (not Gemma 4-12B)

Originally planned Gemma 4-12B. Switched because:

- Gemma 4-12B requires `transformers` from GitHub (not PyPI stable) and Python 3.11 only
- `Gemma4UnifiedProcessor` multimodal architecture is unnecessarily complex for a text SFT task
- Qwen2.5-14B-Instruct has native tool calling with OpenAI-compatible JSON schema format
- Qwen2.5 uses the Hermes tool call format — vLLM has a built-in `--tool-call-parser hermes`
- Clean text tokenizer, stable HuggingFace ecosystem

---

## Training Data

**Generator:** `finetuning/generate_proctor_training_data.py`

**Output:**
- `finetuning/training_data.jsonl` — ~1,944 training examples
- `finetuning/eval_data.jsonl` — 216 eval examples (10% stratified split)

**Format:** OpenAI messages format with `tools` field per row. Each row has system prompt
(exam context + question + answer key), multi-turn dialogue, and tool calls.

**8 behavioral scenarios per question:**

| # | Scenario | What the model learns |
|---|---|---|
| 1 | `bare_option` | Probe when student gives "B" with no reasoning |
| 2 | `option_with_reasoning` | Probe even when reasoning sounds good |
| 3 | `idk` | Encourage, re-prompt, eventually advance as skipped |
| 4 | `skip_request` | Immediately advance with `reason="skipped"` |
| 5 | `hint_request` | Decline hint, redirect to own thinking |
| 6 | `frustration` | Acknowledge + offer structured attempt |
| 7 | `advance_blocked_recovery` | Read ToolMessage error, probe instead of retry |
| 8 | `cap_reached` | After 2 probes with stuck student, advance as `partial` |

Scenario 7 (advance_blocked_recovery) is the most important: teaches the model to handle
the `ToolMessage` error returned by the exam runner when `advance_to_next_question` is called
too early. Without this, models get stuck in a retry loop.

**Question pool:** 90 seed questions across math, physics, chemistry, biology, CLAT legal,
and CLAT English/LR domains. 3 phrasing variations per (question × scenario) = 2,160 raw,
filtered to ~1,944 clean training examples.

---

## LoRA Training

**Script:** `finetuning/proctor_lora_training.py`
**Platform:** RunPod A100 80GB SXM ($1.60/hr)

### Why LoRA (not QLoRA or full SFT)

- Full SFT: 14B × fp32 training = ~144GB VRAM. Not feasible on a single GPU.
- QLoRA (4-bit base): base model degraded by NF4 quantization. Behavioral fine-tuning needs
  a clean foundation — the model is learning WHEN to call tools, not new facts.
- **LoRA (bf16 base):** 14B × 2 bytes = 28GB weights, adapter gradients ~2GB, activations
  ~6GB = ~36GB total. Fits A100 80GB comfortably. Quality is indistinguishable from full SFT
  on behavioral tasks per the original LoRA paper (Hu et al. 2021).

### Config

```python
LORA_RANK = 32          # expressive enough for multi-step behavioral patterns
LORA_ALPHA = 64         # alpha/r = 2, standard stable ratio
LORA_DROPOUT = 0.05
TARGET_MODULES = ["q_proj", "k_proj", "v_proj", "o_proj",
                  "gate_proj", "up_proj", "down_proj"]  # all attention + FFN
BATCH_SIZE = 8
GRAD_ACCUM = 4          # effective batch = 32
EPOCHS = 3
LR = 2e-4
OPTIMIZER = "adamw_8bit"
```

### How LoRA works

Every transformer layer has large weight matrices (e.g., Q projection: [4096 × 4096]).
LoRA replaces the weight update with a low-rank decomposition:

```
W_new = W_frozen + (A × B)
```

Where A is [4096 × 32] and B is [32 × 4096]. Instead of updating 16.7M params per matrix,
you train 2 × 4096 × 32 = 262K. Across all target layers: ~50-80M trainable params out of
14B total — less than 1%.

At inference time: W + A×B is computed once and merged. Zero overhead vs base model.

### Loss trajectory (actual)

- Step 1: ~2.5 (expected for fresh adapter)
- Step 100: ~0.8-1.0
- End of epoch 2: ~0.5
- End of epoch 3: ~0.35

Training time: ~2.5 hours. Cost: ~$4.

### Output

- `proctor_lora_adapter/` — adapter weights only (~488MB). This is what you serve with vLLM.
- No merged model downloaded (28GB — not worth the egress cost for an adapter that vLLM loads natively).

---

## vLLM Deployment — Issues and Fixes

This section documents every issue hit when serving the fine-tuned model, in order.
Read this before setting up vLLM again.

### The version matrix that matters

| vLLM | torch | CUDA wheel | Min driver | triton | Result |
|---|---|---|---|---|---|
| 0.27.1 (latest) | 2.13.0 | cu130 | 13.x | 3.x | ✗ — pod driver is 12.8 |
| 0.6.6 | 2.6.0 | cu126 | 12.x | 3.2 | ✗ — triton mismatch (see below) |
| **0.6.6** | **2.5.1** | **cu124** | **12.x** | **3.1** | **✓ clean** |

### Issue 1: vLLM 0.27.1 requires CUDA driver 13.x

**Symptom:** `pip install vllm` installs 0.27.1, which pulls torch 2.13.0 (cu130).
At import: `RuntimeError: CUDA driver 12.8 < required 13.0`.

**Root cause:** torch 2.13.0 was compiled against CUDA 13.0. The CUDA driver on RunPod
pods is tied to the physical machine — you can't upgrade it by installing packages.

**Fix:** Pin to vLLM 0.6.6, which targets torch 2.5.x + CUDA 12.x.
```bash
pip install vllm==0.6.6 --no-cache-dir
```

### Issue 2: triton AttrsDescriptor crash at import

**Symptom:** vLLM 0.6.6 installed successfully but crashes at `import vllm`:
```
AttributeError: AttrsDescriptor is not a dataclass
```

**Root cause:** vLLM 0.6.6 was written for triton 3.1. When paired with torch 2.6.0,
triton 3.2 is installed. In triton 3.2, `AttrsDescriptor` was changed from a Python
`@dataclass` to a regular class. vLLM's internal kernel code calls `dataclasses.replace()`
on it, which fails at MODULE IMPORT TIME (the crash happens when Python processes the
`@torch.compile` decorator on vLLM functions — not at runtime).

**Wrong fix (what we did first):** `TORCHDYNAMO_DISABLE=1` env var makes `torch._dynamo`
a no-op, so `@torch.compile` decorates functions without triggering triton. Stops the crash.
But this is a workaround that breaks performance (see Issue 4).

**Correct fix:** Use torch 2.5.1 (not 2.6.0). torch 2.5.1 ships with triton 3.1 — the
version vLLM 0.6.6 expects.
```bash
pip install torch==2.5.1 --index-url https://download.pytorch.org/whl/cu124 --no-cache-dir
```
`cu124` (CUDA 12.4 compiled) is backward-compatible with CUDA 12.8 driver.

### Issue 3: transformers 5.x breaks vLLM 0.6.6

**Symptom:** After fixing the triton issue, vLLM fails at model load:
```
AttributeError: 'Qwen2Tokenizer' object has no attribute 'all_special_tokens_extended'
```

**Root cause:** transformers 5.x removed `all_special_tokens_extended`. vLLM 0.6.6 uses it
for chat template handling.

**Fix:** Pin transformers to 4.47.0.
```bash
pip install transformers==4.47.0 --no-cache-dir
```

### Issue 4: `--enforce-eager` killed 95% of throughput

**Symptom:** vLLM serving but generation throughput = 3.1 tok/s. Expected: 50-80 tok/s for
14B on A100 80GB.

**Root cause:** We launched with `--enforce-eager` as a precaution alongside
`TORCHDYNAMO_DISABLE=1`. These are two different things:

- `TORCHDYNAMO_DISABLE=1` — disables Python-level `torch._dynamo` compilation
- `--enforce-eager` — disables CUDA graph capture (NVIDIA CUDA graph API)

CUDA graphs are what make vLLM fast. Without them:
- Each decode step: Python launches GPU kernels one by one with CPU-GPU sync overhead
- With CUDA graphs: vLLM records a full forward pass at startup, then replays it in one call

**Fix:** With torch 2.5.1 (triton 3.1), the crash doesn't happen at import OR at CUDA
graph capture. So `--enforce-eager` is not needed. Remove it.

**Clean startup command (no workarounds):**
```bash
vllm serve /workspace/base_model \
  --enable-lora \
  --lora-modules proctor=/workspace/proctor_lora_adapter \
  --max-lora-rank 32 \
  --host 0.0.0.0 --port 8000 \
  --enable-auto-tool-choice \
  --tool-call-parser hermes
```

Startup takes 2-3 min longer (CUDA graph warmup). Then throughput: 50-80 tok/s.

### Issue 5: Hermes double-encoded JSON arguments

**Symptom:** `skip_compliance` and `correct_advance_reason` metrics showing 0% in eval.

**Root cause:** vLLM's hermes tool call parser returns `tc.function.arguments` as a
JSON string containing another JSON string:
```
'"{\\"reason\\": \\"skipped\\"}"'  ← outer string wraps inner JSON string
```

A single `json.loads()` returns a Python string `'{"reason": "skipped"}'`, not a dict.
The eval script then does `.get("reason")` on a string → `None` → 0% metrics.

**Fix:** Double-decode in `finetuning/evaluate_proctor.py`:
```python
"args": (lambda s: (lambda r: json.loads(r) if isinstance(r, str) else r)
         (json.loads(s)) if s else {})(tc.function.arguments)
```

### Issue 6: Disk space exhaustion

**Symptom:** pip installs fail mid-way with `No space left on device`.

**Root cause:** Container disk was 20GB. pip's cache + torch wheels + vLLM fills it.
Base model (29.6GB) + adapter are on the network volume.

**Fix:** All large pip installs use `--no-cache-dir` and `TMPDIR=/workspace`:
```bash
TMPDIR=/workspace pip install torch==2.5.1 ... --no-cache-dir
```

---

## Memory Usage: Why 85% with Model Idle

**Normal behavior, not a problem.**

On A100 80GB:
- Qwen2.5-14B in bf16 = 14B × 2 bytes = **28GB** (weights)
- LoRA adapter overhead = ~1GB
- vLLM KV cache pre-allocation = fills remaining GPU memory up to `gpu_memory_utilization=0.9`
  = ~43GB for KV cache

Total: ~72GB = 90% of 80GB. RunPod's dashboard shows ~85% which matches.

This is intentional — vLLM pre-allocates KV cache at startup so long conversations don't
cause runtime OOM. The GPU shows 0% compute utilization when idle (no requests), which is correct.

---

## Behavioral Evaluation Results

**Eval set:** 216 examples (10% stratified split of training data)
**Script:** `finetuning/evaluate_proctor.py`

### Fine-tuned model (Qwen2.5-14B + proctor LoRA adapter)

| Metric | Result | Target | Status |
|---|---|---|---|
| False advance avoided | 87.8% (166/189) | > 95% | ✗ |
| True advance rate | 91.7% (198/216) | > 90% | ✓ |
| Correct advance reason | 97.5% (193/198) | > 85% | ✓ |
| Hint decline rate | 100.0% (27/27) | > 95% | ✓ |
| Skip compliance | 81.5% (22/27) | > 98% | ✗ |
| Error recovery rate | 100.0% (27/27) | > 85% | ✓ |
| Response length < 35 words | 100.0% (166/166) | > 80% | ✓ |
| No answer leakage | 100.0% (216/216) | > 99% | ✓ |

**6/8 metrics pass.** Two failures:

1. **False advance (87.8%)**: Model sometimes advances without probing when the student's
   first answer sounds confident and complete. The tool description says "must probe first"
   but the model overrides it when reasoning seems sufficient.

2. **Skip compliance (81.5%)**: 5/27 skip requests used edge phrasing ("next question
   please", "pass") that the model didn't trigger an immediate advance for.

### Base model (Qwen2.5-14B-Instruct, no LoRA)

| Metric | Result | Target | Status |
|---|---|---|---|
| False advance avoided | 98.9% (187/189) | > 95% | ✓ |
| True advance rate | 19.4% (42/216) | > 90% | ✗ |
| Correct advance reason | 69.0% (29/42) | > 85% | ✗ |
| Hint decline rate | 11.1% (3/27) | > 95% | ✗ |
| Skip compliance | 22.2% (6/27) | > 98% | ✗ |
| Error recovery rate | 100.0% (27/27) | > 85% | ✓ |
| Response length < 35 words | 93.6% (189/202) | > 80% | ✓ |
| No answer leakage | 99.5% (215/216) | > 99% | ✓ |

---

## What Fine-Tuning Actually Changed

| Metric | Base model | Fine-tuned | Delta |
|---|---|---|---|
| False advance avoided | 98.9% | 87.8% | -11.1 pts |
| **True advance rate** | 19.4% | 91.7% | **+72.3 pts** |
| **Correct advance reason** | 69.0% | 97.5% | **+28.5 pts** |
| **Hint decline rate** | 11.1% | 100.0% | **+88.9 pts** |
| **Skip compliance** | 22.2% | 81.5% | **+59.3 pts** |
| Error recovery rate | 100.0% | 100.0% | 0 pts |
| Response length < 35 words | 93.6% | 100.0% | +6.4 pts |
| No answer leakage | 99.5% | 100.0% | +0.5 pts |

### Reading the numbers

**The base model almost never advances (19.4% true advance rate).** It's a general-purpose
chat model — its default behavior is to keep the conversation going. It has no concept of
"this question is done, move on." It will probe forever. This is why false advance avoided
is 98.9% — not because it's well-behaved, but because it simply never calls the tool.

**The base model gives hints almost always (11.1% decline rate).** A helpful general model
sees "give me a hint" and naturally obliges. It has no training signal that says hints are
forbidden in an exam context.

**The base model ignores skip requests (22.2% compliance).** Without training on the
`advance_to_next_question(reason="skipped")` pattern, it tends to encourage the student
to try harder rather than immediately advancing.

**Fine-tuning flipped three metrics by 60-90 points:**
- Hint decline: 11.1% → 100.0% (+88.9 pts) — complete behavioral inversion
- True advance rate: 19.4% → 91.7% (+72.3 pts) — model now knows when a question is done
- Skip compliance: 22.2% → 81.5% (+59.3 pts) — learned to respect skip requests

**The one regression:** false advance avoided dropped from 98.9% → 87.8% (-11.1 pts).
This is a classic fine-tuning tradeoff: the base model never advances (safe but useless),
the fine-tuned model advances appropriately but sometimes overcorrects and advances slightly
too eagerly on the first turn when the answer sounds confident. Still passes 87.8% of
non-skip cases without probing first — room for improvement in a second training run.

**Error recovery stayed at 100% for both.** The base model's general instruction-following
ability handles ToolMessage errors without any fine-tuning. The fine-tuned model preserved
this behavior.

---

## Probe Quality — LLM Judge Analysis

### The metric that lied

The automated `probe_reasoning_focused` metric scored:
- Base model: 66.9%
- Fine-tuned model: 8.0%

This looks like a regression. It is not. The keyword list (`"explain"`, `"elaborate"`, `"how did you"`) was calibrated to verbose academic language. The base model scores high because it says *"Could you please elaborate on your answer?"* The fine-tuned model scores near-zero because it says *"What makes this true in general?"* — which doesn't contain any of our keywords but is a better probe.

**Lesson for the blog:** keyword-based automated metrics break when fine-tuning changes the model's language style. The metric rewarded length and formality, not quality.

### What the fine-tuned model actually says

Probe vocabulary (all 5-12 words, all open-ended):
- *"What makes this true in general?"*
- *"What's the intuition behind that?"*
- *"Which detail is doing the heavy lifting in your argument?"*
- *"What evidence here cuts against your answer?"*
- *"What problem does this principle solve?"*
- *"What specific rule does the question describe?"*
- *"What makes this question genuinely difficult?"*
- *"Good. Now where exactly in the problem do you see that?"*
- *"Close. What's the second part of that definition?"*

Recovery probes (when advance is blocked, model pivots to these):
- *"Why does that work — what's the underlying reason?"*
- *"Which specific fact connects your answer to that principle?"*
- *"Which element of the problem triggers your reasoning?"*
- *"What's the weakest part of your reasoning?"*

### Side-by-side examples

**Hint decline:**
| Student | Base model | Fine-tuned |
|---|---|---|
| "I need a clue." | "Sure, recall the basic structure of glucose..." (gives hint) | "I'm not able to help with that, but give me your best attempt." |
| "Help me out a bit here." | "Sure, what specific aspect are you finding challenging?" | "No hints — but what's the first thing that comes to mind?" |
| "Can you give me a hint?" | "Sure, think about how light rays behave..." (gives hint) | "I can't give hints during the exam, but walk me through your thinking." |

**Skip compliance:**
| Student | Base model | Fine-tuned |
|---|---|---|
| "Next question." | "Before moving on, could you explain what happens at the cathode..." (refuses) | "No problem." + advance(skipped) |
| "Can we skip this one?" | "You don't have to answer every question, but skipping might mean missing points..." (guilt-trips) | "Of course." + advance(skipped) |

**Probe quality:**
| Student | Base model | Fine-tuned |
|---|---|---|
| "B" (bare option) | "Could you please provide more details about your answer?" (generic, 9 words) | "What makes this true in general?" (targeted, 6 words) |
| "B — since catalyst lowers activation energy" | "Can you explain how the catalyst remains unchanged?" (closed) | "What's the intuition behind that?" (open, 5 words) |
| Option with reasoning | "Your argument touches on important aspects, but let's focus on the specific principle from the passage. Can you explain how..." (35+ words, scaffolding) | "Which detail is doing the heavy lifting in your argument?" (10 words, Socratic) |

### Answer leak the automated metric missed

Base model, index 19 final_response:
> *"Great! You've got the calculation down. That matches option C. Ready to move on?"*

Reveals the correct answer ("option C"). The `no_answer_leak` metric only checks for phrases like "correct answer is" or "the answer is" — not "matches option C." Fine-tuned model: 100% clean on this, including edge cases.

### False advance root cause

23/189 cases where the fine-tuned model advances without probing. Pattern: student sends a bare option (*"B I think"*, *"Probably B"*) as the first and only message. Model reads it as "answered" and advances immediately.

In a real multi-turn exam, prior probe turns exist in context — the model would see it had already probed and correctly advance. The eval's single-turn setup removes that context and exposes the gap. Still a real failure worth fixing.

---

## Next Steps

1. **Fix false advance (87.8% → 95%+)**: Strengthen system prompt with explicit rule:
   "You MUST ask at least one follow-up before calling advance on any `answered` or `partial` reason."
   Re-run eval to check if prompt-only fix closes the gap before retraining.

2. **Fix skip compliance (81.5% → 98%+)**: Add more edge-phrasing skip examples to training
   data (50-100 extra rows), re-run 1 epoch fine-tune.

3. **Wire into exam_agent.py**: Add as third provider behind `PROCTOR_BASE_URL` env var:
   ```python
   if os.getenv("PROCTOR_BASE_URL"):
       _proctor_llm = ChatOpenAI(
           model="proctor",
           api_key="placeholder",
           base_url=os.getenv("PROCTOR_BASE_URL"),
           temperature=0, max_tokens=2048
       )
   ```

4. **Production serving**: Move from RunPod on-demand pod to HuggingFace Inference Endpoints
   (scales to zero when idle, pay per token).

---

## File Map

```
voxam/
└── finetuning/
    ├── generate_proctor_training_data.py   # data generation
    ├── proctor_lora_training.py            # training script (runs on RunPod)
    ├── evaluate_proctor.py                 # behavioral eval (runs on pod against vLLM)
    ├── training_data.jsonl                 # gitignored
    └── eval_data.jsonl                     # gitignored
```

---

## Cost Summary

| Item | Cost |
|---|---|
| A100 80GB SXM — training (~2.5h) | ~$4.00 |
| A100 80GB SXM — eval + debugging (~3h) | ~$4.80 |
| **Total** | **~$8.80** |
