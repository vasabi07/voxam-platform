"""
LoRA fine-tuning script for the VOXAM Socratic exam proctor on Gemma 4-12B.

Uses standard HuggingFace PEFT + TRL (no Unsloth — Gemma 4 requires unsloth 2026.x
which conflicts with pod dependencies; standard PEFT works fine on A100 80GB).

Run on RunPod A100 80GB:
    pip install "git+https://github.com/huggingface/transformers" unsloth trl datasets accelerate peft bitsandbytes
    huggingface-cli login   # accept Gemma 4 license at hf.co/google/gemma-4-12B-it first
    git clone https://github.com/vasabi07/voxam.git && cd voxam
    python finetuning/generate_proctor_training_data.py
    python finetuning/proctor_lora_training.py

Output:
    ./proctor_lora_adapter/   — LoRA adapter weights only (~250MB)
    ./proctor_merged/         — Full merged model in bf16 (~25GB)
"""

import os
import torch
from datasets import load_dataset
from transformers import (
    AutoModelForCausalLM,
    AutoTokenizer,
    TrainingArguments,
)
from peft import LoraConfig, get_peft_model, TaskType
from trl import SFTTrainer

# ---------------------------------------------------------------------------
# CONFIG
# ---------------------------------------------------------------------------

MODEL_ID = "google/gemma-4-12B-it"
TRAIN_FILE = "finetuning/training_data.jsonl"
EVAL_FILE = "finetuning/eval_data.jsonl"
OUTPUT_ADAPTER = "./proctor_lora_adapter"
OUTPUT_MERGED = "./proctor_merged"

MAX_SEQ_LENGTH = 2048
LORA_RANK = 32
LORA_ALPHA = 64
LORA_DROPOUT = 0.05

BATCH_SIZE = 8           # 80GB A100 — doubled from 40GB plan
GRAD_ACCUM = 4           # effective batch = 32
EPOCHS = 3
LR = 2e-4
WARMUP_RATIO = 0.05


# ---------------------------------------------------------------------------
# STEP 1: Load model in bf16 (no quantization — full LoRA)
# ---------------------------------------------------------------------------

print(f"Loading {MODEL_ID} in bf16...")

tokenizer = AutoTokenizer.from_pretrained(MODEL_ID)

model = AutoModelForCausalLM.from_pretrained(
    MODEL_ID,
    torch_dtype=torch.bfloat16,
    device_map="auto",       # spreads across GPU(s) automatically
    attn_implementation="eager",   # use eager attention (flash_attention_2 needs extra install)
)

print(f"Model loaded. Parameters: {model.num_parameters():,}")


# ---------------------------------------------------------------------------
# STEP 2: Attach LoRA adapters via PEFT
# ---------------------------------------------------------------------------
# r=32: expressive enough for multi-step behavioral learning with 1,900+ examples.
# target_modules: all attention + FFN projections for maximum behavioral capture.
# lora_alpha=64: alpha/r=2 — standard stable scaling ratio.

print("Attaching LoRA adapters (r=32)...")

lora_config = LoraConfig(
    r=LORA_RANK,
    lora_alpha=LORA_ALPHA,
    target_modules=[
        "q_proj", "k_proj", "v_proj", "o_proj",
        "gate_proj", "up_proj", "down_proj",
    ],
    lora_dropout=LORA_DROPOUT,
    bias="none",
    task_type=TaskType.CAUSAL_LM,
)

model = get_peft_model(model, lora_config)
model.enable_input_require_grads()
model.print_trainable_parameters()


# ---------------------------------------------------------------------------
# STEP 3: Load and tokenise datasets
# ---------------------------------------------------------------------------
# apply_chat_template converts the OpenAI messages format into Gemma 4's
# token format. Loss is computed ONLY on assistant turns — user/system/tool
# turns are masked automatically by SFTTrainer's data collator.

print("Loading datasets...")

train_ds = load_dataset("json", data_files=TRAIN_FILE, split="train")
eval_ds = load_dataset("json", data_files=EVAL_FILE, split="train")

print(f"  Train: {len(train_ds):,} examples")
print(f"  Eval:  {len(eval_ds):,} examples")


def format_example(example):
    """Apply Gemma 4 chat template with tool definitions."""
    return {
        "text": tokenizer.apply_chat_template(
            example["messages"],
            tools=example["tools"],
            tokenize=False,
            add_generation_prompt=False,
        )
    }


print("Applying chat template...")
train_ds = train_ds.map(format_example, remove_columns=train_ds.column_names)
eval_ds = eval_ds.map(format_example, remove_columns=eval_ds.column_names)

# Quick token length check
sample_tokens = tokenizer(train_ds[0]["text"], return_tensors="pt")["input_ids"].shape[1]
print(f"  Sample token count: {sample_tokens} (max_seq_length={MAX_SEQ_LENGTH})")
if sample_tokens > MAX_SEQ_LENGTH:
    print("  WARNING: Sample exceeds max_seq_length — consider reducing passage lengths")


# ---------------------------------------------------------------------------
# STEP 4: Configure trainer
# ---------------------------------------------------------------------------

print("Configuring trainer...")

training_args = TrainingArguments(
    output_dir="./proctor_lora_checkpoints",
    per_device_train_batch_size=BATCH_SIZE,
    gradient_accumulation_steps=GRAD_ACCUM,
    num_train_epochs=EPOCHS,
    warmup_ratio=WARMUP_RATIO,
    learning_rate=LR,
    bf16=True,
    fp16=False,
    logging_steps=10,
    eval_strategy="steps",
    eval_steps=150,
    save_strategy="steps",
    save_steps=150,
    save_total_limit=3,
    load_best_model_at_end=True,
    metric_for_best_model="eval_loss",
    greater_is_better=False,
    optim="adamw_8bit",
    report_to="none",
    dataloader_num_workers=0,
    gradient_checkpointing=True,      # saves ~8GB VRAM on 12B model
)

trainer = SFTTrainer(
    model=model,
    tokenizer=tokenizer,
    train_dataset=train_ds,
    eval_dataset=eval_ds,
    dataset_text_field="text",
    max_seq_length=MAX_SEQ_LENGTH,
    args=training_args,
)


# ---------------------------------------------------------------------------
# STEP 5: Train
# ---------------------------------------------------------------------------
# Expected loss trajectory:
#   Epoch 1, step 1:   ~2.5
#   Epoch 1, step 100: ~0.8-1.2
#   Epoch 2 end:       ~0.5-0.7
#   Epoch 3 end:       ~0.3-0.5

print("\nStarting training...")
print(f"  Effective batch size: {BATCH_SIZE * GRAD_ACCUM}")
print(f"  Steps per epoch: {len(train_ds) // (BATCH_SIZE * GRAD_ACCUM)}")
print(f"  Total steps: {len(train_ds) * EPOCHS // (BATCH_SIZE * GRAD_ACCUM)}")

trainer_stats = trainer.train()

print(f"\nTraining complete.")
print(f"  Runtime: {trainer_stats.metrics['train_runtime']:.1f}s ({trainer_stats.metrics['train_runtime']/3600:.2f}h)")
print(f"  Final train loss: {trainer_stats.metrics['train_loss']:.4f}")


# ---------------------------------------------------------------------------
# STEP 6: Save LoRA adapter (~250MB)
# ---------------------------------------------------------------------------

print(f"\nSaving LoRA adapter to {OUTPUT_ADAPTER}...")
model.save_pretrained(OUTPUT_ADAPTER)
tokenizer.save_pretrained(OUTPUT_ADAPTER)
print("  Adapter saved (~250MB). Download this file.")


# ---------------------------------------------------------------------------
# STEP 7: Merge adapter into base model
# ---------------------------------------------------------------------------
# merge_and_unload() folds A×B into the frozen base weights permanently.
# The result is a clean single model — no adapter overhead at inference.

print(f"\nMerging adapter into base model...")

merged = model.merge_and_unload()
merged.save_pretrained(OUTPUT_MERGED, safe_serialization=True)
tokenizer.save_pretrained(OUTPUT_MERGED)
print(f"  Merged model saved to {OUTPUT_MERGED} (~25GB in safetensors format)")
print("  Serve this directly with vLLM — no GGUF conversion needed.")

print("\nAll done!")
print(f"  Adapter (lightweight):  {OUTPUT_ADAPTER}/")
print(f"  Merged model (serving): {OUTPUT_MERGED}/")
print()
print("To serve with vLLM:")
print("  pip install vllm")
print("  python -m vllm.entrypoints.openai.api_server \\")
print("    --model ./proctor_merged \\")
print("    --host 0.0.0.0 --port 8000 \\")
print("    --enable-auto-tool-choice \\")
print("    --tool-call-parser hermes")
