"""
LoRA fine-tuning script for the VOXAM Socratic exam proctor on Gemma 4-12B.

Run on RunPod A100 40GB:
    pip install git+https://github.com/huggingface/transformers
    pip install unsloth trl datasets accelerate peft bitsandbytes
    huggingface-cli login
    python proctor_lora_training.py

Output:
    ./proctor_lora_adapter/   — LoRA adapter weights only (~250MB)
    ./proctor_merged/         — Full merged model in bf16 (~25GB)
    ./proctor_gguf/           — GGUF files for inference (q4_k_m ~7GB)
"""

import os
import torch
from datasets import load_dataset
from transformers import TrainingArguments
from trl import SFTTrainer

# ---------------------------------------------------------------------------
# CONFIG
# ---------------------------------------------------------------------------

MODEL_ID = "google/gemma-4-12B-it"
TRAIN_FILE = "training_data.jsonl"
EVAL_FILE = "eval_data.jsonl"
OUTPUT_ADAPTER = "./proctor_lora_adapter"
OUTPUT_MERGED = "./proctor_merged"
OUTPUT_GGUF = "./proctor_gguf"

MAX_SEQ_LENGTH = 2048
LORA_RANK = 32
LORA_ALPHA = 64
LORA_DROPOUT = 0.05

BATCH_SIZE = 4
GRAD_ACCUM = 4          # effective batch = 16
EPOCHS = 3
LR = 2e-4
WARMUP_RATIO = 0.05


# ---------------------------------------------------------------------------
# STEP 1: Load model with Unsloth (bf16, NO quantization — we use full LoRA)
# ---------------------------------------------------------------------------

print(f"Loading {MODEL_ID} in bf16 (no quantization)...")

from unsloth import FastLanguageModel

model, tokenizer = FastLanguageModel.from_pretrained(
    model_name=MODEL_ID,
    max_seq_length=MAX_SEQ_LENGTH,
    dtype=torch.bfloat16,
    load_in_4bit=False,          # Full LoRA — not QLoRA
)

print(f"Model loaded. Parameters: {model.num_parameters():,}")


# ---------------------------------------------------------------------------
# STEP 2: Attach LoRA adapters
# ---------------------------------------------------------------------------
# target_modules covers all attention projections + FFN gate/up/down.
# This gives the adapter maximum expressiveness for behavioral learning.
# r=32: more expressive than r=16, justified by 1,900+ training examples.
# lora_alpha=64: alpha/r = 2 (standard stable ratio).

print("Attaching LoRA adapters (r=32)...")

model = FastLanguageModel.get_peft_model(
    model,
    r=LORA_RANK,
    target_modules=[
        "q_proj", "k_proj", "v_proj", "o_proj",
        "gate_proj", "up_proj", "down_proj",
    ],
    lora_alpha=LORA_ALPHA,
    lora_dropout=LORA_DROPOUT,
    bias="none",
    use_gradient_checkpointing="unsloth",   # Unsloth's memory-optimised checkpointing
)

trainable = sum(p.numel() for p in model.parameters() if p.requires_grad)
total = sum(p.numel() for p in model.parameters())
print(f"Trainable params: {trainable:,} / {total:,} ({100*trainable/total:.2f}%)")


# ---------------------------------------------------------------------------
# STEP 3: Load and tokenise datasets
# ---------------------------------------------------------------------------
# apply_chat_template converts the OpenAI messages format into Gemma 4's
# actual token format. Loss is computed ONLY on assistant turns —
# user/system/tool turns are masked automatically.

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
    print(f"  ⚠️  Sample exceeds max_seq_length — consider reducing passage lengths")


# ---------------------------------------------------------------------------
# STEP 4: Configure trainer
# ---------------------------------------------------------------------------
# eval_strategy="steps" + eval_steps=150 means we evaluate on the held-out
# eval_data.jsonl every 150 optimizer steps. load_best_model_at_end=True
# keeps the checkpoint with the lowest eval loss.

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
    optim="adamw_8bit",             # 8-bit Adam: same quality, ~2GB less VRAM
    report_to="none",               # disable wandb/tensorboard (add "tensorboard" if wanted)
    dataloader_num_workers=0,       # set to 0 on RunPod to avoid multiprocessing issues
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
#
# If eval loss starts rising while train loss falls → overfitting.
# Use the best checkpoint (load_best_model_at_end handles this).

print("\nStarting training...")
print(f"  Effective batch size: {BATCH_SIZE * GRAD_ACCUM}")
print(f"  Steps per epoch: {len(train_ds) // (BATCH_SIZE * GRAD_ACCUM)}")
print(f"  Total steps: {len(train_ds) * EPOCHS // (BATCH_SIZE * GRAD_ACCUM)}")

trainer_stats = trainer.train()

print(f"\nTraining complete.")
print(f"  Runtime: {trainer_stats.metrics['train_runtime']:.1f}s ({trainer_stats.metrics['train_runtime']/3600:.2f}h)")
print(f"  Final train loss: {trainer_stats.metrics['train_loss']:.4f}")


# ---------------------------------------------------------------------------
# STEP 6: Save LoRA adapter (~250MB — download this)
# ---------------------------------------------------------------------------

print(f"\nSaving LoRA adapter to {OUTPUT_ADAPTER}...")
model.save_pretrained(OUTPUT_ADAPTER)
tokenizer.save_pretrained(OUTPUT_ADAPTER)
print("  Adapter saved. This is the lightweight file to download (~250MB).")


# ---------------------------------------------------------------------------
# STEP 7: Merge adapter into base and export
# ---------------------------------------------------------------------------
# Merging combines the adapter weights with the frozen base model weights.
# After merging, the model behaves as a single fine-tuned model at inference.
# We then export to GGUF format for vLLM serving on RunPod.

print(f"\nMerging adapter into base model (this takes ~5-10 min)...")
model.save_pretrained_merged(OUTPUT_MERGED, tokenizer, save_method="merged_16bit")
print(f"  Merged model saved to {OUTPUT_MERGED} (~25GB)")

print(f"\nExporting to GGUF (q4_k_m quantization for inference)...")
model.save_pretrained_gguf(OUTPUT_GGUF, tokenizer, quantization_method="q4_k_m")
print(f"  GGUF saved to {OUTPUT_GGUF} (~7GB)")
print("  NOTE: This q4_k_m quantization is for INFERENCE only, not training.")
print("  Download the .gguf file to use with vLLM on RunPod.")

print("\nAll done! Files:")
print(f"  Adapter (lightweight):  {OUTPUT_ADAPTER}/")
print(f"  Merged model (full):    {OUTPUT_MERGED}/")
print(f"  GGUF (for serving):     {OUTPUT_GGUF}/")
