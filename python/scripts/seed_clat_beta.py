"""
Seed script for CLAT Legal Reasoning Beta.

Creates:
1. A dummy Document record (title: "CLAT Legal Reasoning - Beta", status: READY)
2. A QuestionPaper with 10 questions (2 passages x 5 questions) from batch1 JSON
3. Prints the document_id and qp_id for use in the beta endpoint

Usage:
    cd python
    uv run python scripts/seed_clat_beta.py
"""

import json
import os
import uuid
from datetime import datetime, timezone
from dotenv import load_dotenv

load_dotenv()

SUPABASE_URL = os.getenv("NEXT_PUBLIC_SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY")

# Beta admin user ID — set this to your own Supabase user ID
BETA_ADMIN_USER_ID = os.getenv("CLAT_BETA_ADMIN_USER_ID")

if not SUPABASE_URL or not SUPABASE_KEY:
    raise RuntimeError("Set NEXT_PUBLIC_SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY in .env")

if not BETA_ADMIN_USER_ID:
    raise RuntimeError("Set CLAT_BETA_ADMIN_USER_ID in .env (your Supabase auth user ID)")

from supabase import create_client

supabase = create_client(SUPABASE_URL, SUPABASE_KEY)

# ── Load batch1 JSON ─────────────────────────────────────────────────
BATCH_PATH = os.path.join(os.path.dirname(__file__), "clat_legal_reasoning_batch1.json")
with open(BATCH_PATH) as f:
    batch = json.load(f)

passages = batch["passages"]

# ── Pick 2 passages (P01 Constitutional Law + P04 Criminal Law) ──────
# These cover a good spread of topics and bloom levels
selected_passage_ids = ["P01", "P04"]
selected_passages = [p for p in passages if p["id"] in selected_passage_ids]

if len(selected_passages) != 2:
    print(f"Warning: expected 2 passages, got {len(selected_passages)}")
    # Fallback: just take first 2
    selected_passages = passages[:2]

# ── Flatten into QP format ───────────────────────────────────────────
# The exam_agent expects a flat list of question dicts in Redis
questions = []
for passage in selected_passages:
    pid = passage["id"]
    passage_text = passage["passage"]
    chapter = passage["chapter"]
    section = passage["section"]

    for q in passage["questions"]:
        questions.append({
            "text": q["text"],
            "question_type": "multiple_choice",
            "options": q["options"],
            "correct_answer": q["correct_answer"],
            "key_points": q["key_points"],
            "bloom_level": q["bloom_level"],
            "difficulty": q["difficulty"],
            "expected_time": 90,
            "context": f"{chapter} — {section}",
            "image_url": None,
            "image_description": None,
            # CLAT passage fields
            "passage_id": pid,
            "passage_text": passage_text,
            "passage_chapter": chapter,
            "passage_section": section,
            "passage_highlight": q.get("passage_highlight"),
            "tested_concepts": q.get("tested_concepts", []),
        })

print(f"Total questions flattened: {len(questions)}")

# ── Create Document record ───────────────────────────────────────────
doc_id = str(uuid.uuid4())
doc_result = supabase.table("Document").insert({
    "id": doc_id,
    "title": "CLAT Legal Reasoning - Beta",
    "fileKey": "clat-beta/placeholder",  # No actual file
    "fileName": "clat_legal_reasoning_beta.pdf",
    "fileSize": 0,
    "mimeType": "application/pdf",
    "pageCount": 0,
    "status": "READY",
    "userId": BETA_ADMIN_USER_ID,
    "updatedAt": datetime.now(timezone.utc).isoformat(),
}).execute()

print(f"Document created: {doc_id}")

# ── Create QuestionPaper record ──────────────────────────────────────
qp_id = str(uuid.uuid4())
qp_result = supabase.table("QuestionPaper").insert({
    "id": qp_id,
    "status": "READY",
    "duration": 15,
    "numQuestions": len(questions),
    "typeOfQp": "clat_legal_reasoning",
    "difficulty": ["foundation"],
    "bloomLevel": ["remember", "apply", "analyze", "evaluate"],
    "questionTypes": ["multiple_choice"],
    "questions": questions,
    "userId": BETA_ADMIN_USER_ID,
    "documentId": doc_id,
    "updatedAt": datetime.now(timezone.utc).isoformat(),
}).execute()

print(f"QuestionPaper created: {qp_id}")

# ── Print results ────────────────────────────────────────────────────
print(f"\n{'='*60}")
print(f"CLAT Beta Seeding Complete!")
print(f"{'='*60}")
print(f"Document ID:      {doc_id}")
print(f"QuestionPaper ID: {qp_id}")
print(f"Questions:        {len(questions)}")
print(f"Passages:         {', '.join(p['id'] for p in selected_passages)}")
print(f"\nAdd to python/.env:")
print(f"  CLAT_BETA_QP_ID={qp_id}")
print(f"  CLAT_BETA_DOC_ID={doc_id}")
print(f"{'='*60}")
