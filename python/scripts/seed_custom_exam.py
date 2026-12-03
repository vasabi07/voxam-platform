#!/usr/bin/env python3
"""Load a hand-written question paper so it can be taken as a voice exam.

Creates (or updates) three rows for one user, all with ids derived from the paper's
slug so a re-run updates instead of duplicating:

  Document      a placeholder "document" the paper hangs off (QuestionPaper.documentId is required)
  QuestionPaper status READY, the questions as JSON (same shape qp_agent.py writes)
  ExamSession   status SCHEDULED, so the paper shows up under Workspace > Exams with a Start button

It does not call any model. The QP agent is bypassed on purpose: the questions are authored.

Run inside the API container (it has the Supabase and Redis settings):

    docker exec -i -e PAPER_B64="$(base64 < docs/demo/mock_exam_ai_engineering.json)" \\
        python-api-1 /app/.venv/bin/python - --user-id <uuid> --dry-run < python/scripts/seed_custom_exam.py

Drop --dry-run to write. --new-session adds another SCHEDULED session for a second take.
--delete removes the three rows (sessions first) and the Redis cache key.

The paper JSON is {"slug", "title", "duration_minutes", "questions": [...]}.
"""
import argparse
import base64
import json
import os
import sys
import time
import uuid
from pathlib import Path

NAMESPACE = uuid.UUID("6f1f6a52-4c0a-4b9e-9a55-0d1b2c3e4f50")  # fixed, so ids are stable across runs


def stable_id(slug: str, kind: str) -> str:
    return str(uuid.uuid5(NAMESPACE, f"{slug}:{kind}"))


def load_paper(path: str | None) -> dict:
    b64 = os.environ.get("PAPER_B64")
    if b64:
        return json.loads(base64.b64decode(b64))
    if path:
        return json.loads(Path(path).read_text())
    sys.exit("Give --paper PATH or set PAPER_B64.")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--user-id", required=True)
    ap.add_argument("--paper")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--delete", action="store_true")
    ap.add_argument("--new-session", action="store_true")
    args = ap.parse_args()

    paper = load_paper(args.paper)
    slug, title, questions = paper["slug"], paper["title"], paper["questions"]
    doc_id, qp_id = stable_id(slug, "document"), stable_id(slug, "question-paper")

    from supabase import create_client
    from redis import Redis
    from lib.supabase_client import with_updated_at

    sb = create_client(os.environ["NEXT_PUBLIC_SUPABASE_URL"], os.environ["SUPABASE_SERVICE_ROLE_KEY"])
    redis = Redis.from_url(os.getenv("REDIS_URI", "redis://localhost:6379"), decode_responses=True)

    user = sb.table("User").select("id").eq("id", args.user_id).execute().data
    if not user:
        sys.exit(f"No user {args.user_id}")

    if args.delete:
        sessions = sb.table("ExamSession").select("id").eq("questionPaperId", qp_id).execute().data
        print(f"delete: {len(sessions)} session(s), paper {qp_id[:8]}, document {doc_id[:8]}")
        if not args.dry_run:
            sb.table("ExamSession").delete().eq("questionPaperId", qp_id).execute()
            sb.table("QuestionPaper").delete().eq("id", qp_id).execute()
            sb.table("Document").delete().eq("id", doc_id).execute()
            redis.delete(f"qp:{qp_id}:questions", f"qp:{qp_id}:duration")
        return

    bloom = sorted({q["bloom_level"] for q in questions})
    difficulty = sorted({q["difficulty"] for q in questions})
    qtypes = sorted({q["question_type"] for q in questions})
    duration = int(paper.get("duration_minutes", 15))

    document = with_updated_at({
        "id": doc_id, "title": title, "fileKey": f"seed/{slug}.json", "fileName": f"{slug}.json",
        "mimeType": "application/json", "pageCount": 1, "status": "READY", "userId": args.user_id,
    })
    question_paper = with_updated_at({
        "id": qp_id, "status": "READY", "kind": "LEARN", "duration": duration, "numQuestions": len(questions),
        "typeOfQp": slug, "difficulty": difficulty, "bloomLevel": bloom, "questionTypes": qtypes,
        "questions": questions, "documentId": doc_id, "userId": args.user_id,
    })

    existing = sb.table("ExamSession").select("id,status,threadId").eq("questionPaperId", qp_id).execute().data
    scheduled = [s for s in existing if s["status"] == "SCHEDULED"]
    make_session = args.new_session or not scheduled
    session = None
    if make_session:
        session_id = str(uuid.uuid4())
        session = with_updated_at({
            "id": session_id, "threadId": f"thread_seed_{int(time.time())}_{session_id[:6]}", "mode": "EXAM",
            "status": "SCHEDULED", "interface": "VOICE", "language": "en", "product": "WORKSPACE",
            "userId": args.user_id, "documentId": doc_id, "questionPaperId": qp_id,
            "correctionStatus": "PENDING", "creditsDeducted": False, "totalConnectedSeconds": 0,
        })

    print(f"user {args.user_id[:8]}..., paper {qp_id[:8]}, document {doc_id[:8]}")
    print(f"{len(questions)} questions ({', '.join(qtypes)}), bloom {bloom}, duration {duration} min")
    print(f"sessions already there: {len(existing)} ({len(scheduled)} scheduled); creating a new one: {make_session}")
    if args.dry_run:
        print("dry run: nothing written")
        return

    sb.table("Document").upsert(document, on_conflict="id").execute()
    sb.table("QuestionPaper").upsert(question_paper, on_conflict="id").execute()
    redis.delete(f"qp:{qp_id}:questions", f"qp:{qp_id}:duration")  # stale cache would hide an edited paper
    if session:
        sb.table("ExamSession").insert(session).execute()
        print(f"session {session['id'][:8]} ready, thread {session['threadId']}")
    print("done")


if __name__ == "__main__":
    main()
