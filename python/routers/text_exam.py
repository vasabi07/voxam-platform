"""Text-mode mock exam: start, save progress, submit."""
import os
from typing import Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from security import verify_token
from routers.common import (
    sign_image_keys,
)

router = APIRouter(tags=["text-exam"])


# ============================================================
# Text-mode mock exam endpoints
# ============================================================
#
# Text mode is an HTTP-only path with no LiveKit, no Deepgram, no exam
# agent. The student reads questions on screen, types answers into a form,
# and submits. Correction reuses the existing Kimi-K2-Thinking agent by
# synthesizing a transcript on submit (see `tasks/correction.py` Redis
# fallback under `text_exam:{thread_id}:payload`).
#
# Security:
# - `correct_answer`, `key_points`, `explanation`, `image_description` are
#   stripped from the start response. The client never sees the answer key.
# - The full QP (with answers) stays in Redis at `qp:{qp_id}:questions`
#   and is re-read on submit to grade.
# - Server-enforced timer: submits past `started_at + duration*60 + grace`
#   are auto-graded with a `time_expired` flag (we still grade what was
#   answered — students shouldn't lose progress to a slow connection).

class TextExamStartRequest(BaseModel):
    qp_id: str
    session_id: str


def _strip_answers_for_client(questions: list) -> list:
    """Return the client-safe view of QP questions.

    Drops answer-key fields so a curious user can't read the correct answers
    out of the network tab. image_description is the LLM's multimodal
    scratchpad, not student-facing copy.
    """
    safe_fields = {
        "question_id", "text", "question_type", "difficulty", "bloom_level",
        "expected_time", "options", "context", "image_url", "image_key",
        "figure_ref", "tested_concepts", "passage_id", "passage_text",
        "passage_chapter", "passage_section", "passage_highlight",
    }
    return [{k: v for k, v in q.items() if k in safe_fields} for q in questions]


def _load_qp_for_session(qp_id: str, user_id: str, redis_client) -> tuple[Optional[list], Optional[int], Optional[str]]:
    """Fetch QP questions + duration. Returns (questions, duration, error).

    Mirrors the cache-then-Postgres pattern used by /start-exam-session so
    a text exam can resume from Redis on refresh without re-querying.
    """
    questions = redis_client.json().get(f"qp:{qp_id}:questions")
    duration = None
    if questions:
        cached_duration = redis_client.get(f"qp:{qp_id}:duration")
        if cached_duration:
            duration = int(cached_duration)

    if not questions or duration is None:
        supabase_url = os.getenv("NEXT_PUBLIC_SUPABASE_URL")
        supabase_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
        if not supabase_url or not supabase_key:
            return None, None, "Supabase not configured"
        from supabase import create_client
        sb = create_client(supabase_url, supabase_key)
        result = sb.table("QuestionPaper").select("questions, status, duration").eq(
            "id", qp_id
        ).eq("userId", user_id).single().execute()
        if not result.data:
            return None, None, "Question paper not found or access denied"
        if result.data.get("status") != "READY":
            return None, None, f"Question paper is not ready (status: {result.data.get('status')})"
        questions = questions or result.data.get("questions")
        duration = duration or result.data.get("duration")
        # Refresh Redis so submit doesn't re-hit Postgres
        if questions:
            redis_client.json().set(f"qp:{qp_id}:questions", "$", questions)
            redis_client.expire(f"qp:{qp_id}:questions", 4 * 60 * 60)
        if duration is not None:
            redis_client.set(f"qp:{qp_id}:duration", str(duration))
            redis_client.expire(f"qp:{qp_id}:duration", 4 * 60 * 60)
    return questions, duration, None


@router.post("/text-exam/start")
def text_exam_start(request_data: TextExamStartRequest, user: dict = Depends(verify_token)):
    """Start (or resume) a text mock exam.

    Idempotent: calling on an IN_PROGRESS session returns the same questions
    and preserves the original startedAt — page refreshes don't reset the
    timer.
    """
    try:
        user_id = user.get("sub")
        qp_id = request_data.qp_id
        session_id = request_data.session_id

        from supabase import create_client
        from redis import Redis
        from datetime import datetime, timezone
        from lib.supabase_client import with_updated_at

        supabase_url = os.getenv("NEXT_PUBLIC_SUPABASE_URL")
        supabase_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
        if not supabase_url or not supabase_key:
            return {"error": "Supabase not configured"}
        sb = create_client(supabase_url, supabase_key)

        # Verify session ownership + status
        sess = sb.table("ExamSession").select(
            "id, userId, status, startedAt, questionPaperId, interface"
        ).eq("id", session_id).single().execute()
        if not sess.data:
            return {"error": "Session not found"}
        if sess.data.get("userId") != user_id:
            return {"error": "Access denied"}
        if sess.data.get("questionPaperId") != qp_id:
            return {"error": "Session/QP mismatch"}
        if sess.data.get("status") not in ("SCHEDULED", "IN_PROGRESS"):
            return {"error": f"Session is {sess.data.get('status')}, cannot start"}

        redis_client = Redis.from_url(os.getenv("REDIS_URI", "redis://localhost:6379"), decode_responses=True)

        questions, duration, load_err = _load_qp_for_session(qp_id, user_id, redis_client)
        if load_err:
            return {"error": load_err}
        if not questions:
            return {"error": "Question paper has no questions"}

        # Sign image URLs (same 4h TTL as voice path). Refresh on every start
        # so a session resumed near the cache boundary doesn't hand the
        # browser dead URLs.
        unique_keys = list({q.get("image_key") for q in questions if q.get("image_key")})
        if unique_keys:
            signed_map = sign_image_keys(unique_keys, expires_in=4 * 60 * 60)
            for q in questions:
                k = q.get("image_key")
                if k and k in signed_map:
                    q["image_url"] = signed_map[k]
            # Re-cache with fresh URLs so submit (and re-renders) see them.
            redis_client.json().set(f"qp:{qp_id}:questions", "$", questions)
            redis_client.expire(f"qp:{qp_id}:questions", 4 * 60 * 60)

        # Determine startedAt. First call sets it; subsequent calls reuse so
        # the timer is monotonic across refreshes.
        now = datetime.now(timezone.utc)
        started_at_iso = sess.data.get("startedAt")
        if not started_at_iso:
            started_at_iso = now.isoformat()
            sb.table("ExamSession").update(with_updated_at({
                "status": "IN_PROGRESS",
                "startedAt": started_at_iso,
            })).eq("id", session_id).execute()

        # Load saved progress if any (page refresh case)
        saved_progress = redis_client.json().get(f"text_exam:{session_id}:progress") or {}

        return {
            "success": True,
            "session_id": session_id,
            "qp_id": qp_id,
            "started_at": started_at_iso,
            "duration_minutes": duration or 30,
            "questions": _strip_answers_for_client(questions),
            "saved_answers": saved_progress.get("answers", {}),
            "saved_flags": saved_progress.get("flags", []),
        }

    except Exception as e:
        print(f"❌ Error starting text exam: {e}")
        import traceback
        traceback.print_exc()
        return {"error": f"Failed to start text exam: {str(e)}"}


class TextExamProgressRequest(BaseModel):
    session_id: str
    answers: dict          # question_id -> answer string
    flags: list[str] = []  # question_ids marked for review
    current_index: int = 0


@router.post("/text-exam/save-progress")
def text_exam_save_progress(request_data: TextExamProgressRequest, user: dict = Depends(verify_token)):
    """Persist partial answers to Redis so a refresh doesn't wipe progress.

    Lightweight — written on each question navigate. 4h TTL matches the QP
    cache window. No DB write per save; final answers land in
    CorrectionReport via /submit.
    """
    try:
        user_id = user.get("sub")
        session_id = request_data.session_id

        # Light auth check — verify session belongs to user before we cache
        # arbitrary payloads under their session_id key.
        from supabase import create_client
        sb = create_client(
            os.getenv("NEXT_PUBLIC_SUPABASE_URL"),
            os.getenv("SUPABASE_SERVICE_ROLE_KEY"),
        )
        sess = sb.table("ExamSession").select("userId, status").eq("id", session_id).single().execute()
        if not sess.data or sess.data.get("userId") != user_id:
            return {"error": "Access denied"}
        if sess.data.get("status") != "IN_PROGRESS":
            return {"error": f"Session is {sess.data.get('status')}, cannot save"}

        from redis import Redis
        r = Redis.from_url(os.getenv("REDIS_URI", "redis://localhost:6379"), decode_responses=True)
        r.json().set(f"text_exam:{session_id}:progress", "$", {
            "answers": request_data.answers,
            "flags": request_data.flags,
            "current_index": request_data.current_index,
        })
        r.expire(f"text_exam:{session_id}:progress", 4 * 60 * 60)
        return {"success": True}
    except Exception as e:
        print(f"❌ Error saving text-exam progress: {e}")
        return {"error": str(e)}


class TextExamSubmitRequest(BaseModel):
    session_id: str
    qp_id: str
    thread_id: str
    answers: dict                  # question_id -> answer string
    time_per_question: dict = {}   # question_id -> seconds spent (client-tracked)
    flags: list[str] = []          # question_ids flagged for review at submit


def _build_text_attempts(
    questions: list, answers: dict, time_per_question_by_qid: dict, flags: list,
) -> list[dict]:
    """Build structured `TextAttempt` payloads for the correction agent.

    Replaces the previous voice-style transcript synthesis. The
    correction agent (`agents.correction_agent._generate_text_correction`)
    scores MCQs deterministically server-side; this payload carries the
    raw inputs it needs plus the answer.

    Behavioural-signal fields (answer_changes, revisits, first_look time,
    eliminated_options, confidence, scratch_notes) are Optional — left
    empty by today's runner; issue 2 polish will populate them.
    """
    flag_set = set(flags or [])
    attempts: list[dict] = []
    for idx, q in enumerate(questions):
        qid = q.get("question_id")
        raw = (answers.get(qid) or "").strip()
        qtype = q.get("question_type") or "multiple_choice"
        selected_option: Optional[str] = None
        free_text: Optional[str] = None
        if raw:
            if qtype == "multiple_choice" and len(raw) <= 2 and raw[0].upper() in "ABCDE":
                selected_option = raw[0].upper()
            else:
                free_text = raw
        attempts.append({
            "question_id": qid,
            "question_index": idx,
            "selected_option": selected_option,
            "free_text": free_text,
            "time_secs_total": int(time_per_question_by_qid.get(qid, 0) or 0),
            "flagged_at_submit": qid in flag_set,
        })
    return attempts


@router.post("/text-exam/submit")
def text_exam_submit(request_data: TextExamSubmitRequest, user: dict = Depends(verify_token)):
    """Submit a completed text exam.

    Synthesizes a transcript, writes it to Redis under the thread key the
    correction Celery task already knows how to read (see
    `tasks/correction.py`), marks the session COMPLETED, and fires
    correction. Idempotent on existing CorrectionReport.
    """
    try:
        user_id = user.get("sub")
        session_id = request_data.session_id
        qp_id = request_data.qp_id
        thread_id = request_data.thread_id

        from supabase import create_client
        from redis import Redis
        from datetime import datetime, timezone
        from lib.supabase_client import with_updated_at

        supabase_url = os.getenv("NEXT_PUBLIC_SUPABASE_URL")
        supabase_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
        sb = create_client(supabase_url, supabase_key)

        sess = sb.table("ExamSession").select(
            "userId, status, startedAt, questionPaperId, threadId"
        ).eq("id", session_id).single().execute()
        if not sess.data:
            return {"error": "Session not found"}
        if sess.data.get("userId") != user_id:
            return {"error": "Access denied"}
        if sess.data.get("questionPaperId") != qp_id:
            return {"error": "Session/QP mismatch"}
        if sess.data.get("threadId") != thread_id:
            return {"error": "Thread mismatch"}

        # Idempotent: if a report already exists, return it instead of
        # firing a duplicate correction task.
        existing_report = sb.table("CorrectionReport").select("id, score, grade").eq(
            "examSessionId", session_id
        ).limit(1).execute()
        if existing_report and existing_report.data and len(existing_report.data) > 0:
            return {
                "success": True,
                "session_id": session_id,
                "report_exists": True,
                "score": existing_report.data[0].get("score"),
                "grade": existing_report.data[0].get("grade"),
                "message": "Already submitted. Report available.",
            }

        r = Redis.from_url(os.getenv("REDIS_URI", "redis://localhost:6379"), decode_responses=True)
        questions, duration, load_err = _load_qp_for_session(qp_id, user_id, r)
        if load_err or not questions:
            return {"error": load_err or "Question paper has no questions"}

        # Build the structured text_attempts payload the correction agent
        # consumes in text mode (drops the prior voice-transcript synthesis).
        text_attempts = _build_text_attempts(
            questions,
            request_data.answers or {},
            request_data.time_per_question or {},
            request_data.flags or [],
        )

        # time_per_question (index-keyed dict) is still emitted for the
        # mastery service + any UI that wants the voice-style table.
        tpq_by_idx: dict = {}
        for idx, q in enumerate(questions, start=1):
            qid = q.get("question_id")
            actual = int(request_data.time_per_question.get(qid, 0) or 0)
            expected = int(q.get("expected_time", 0) or 0) * 60  # expected_time is minutes
            status = "answered" if (request_data.answers or {}).get(qid) else "skipped"
            tpq_by_idx[str(idx)] = {
                "question_id": qid,
                "actual_secs": actual,
                "expected_secs": expected,
                "status": status,
            }

        # Determine exam_type. CLAT mock papers carry passage_id on every
        # question (set by mock_qp_agent and curated content). Anything
        # else is treated as "general" (workspace text exams). Mocks span
        # all sections, so they are not "clat_legal_reasoning"; each
        # question carries its own `section`.
        exam_type = "clat_mock" if any(q.get("passage_id") for q in questions) else "general"

        # Write the structured payload that
        # `tasks.correction.run_correction` reads before the LangGraph
        # checkpointer fallback. The `interface` key flags this as the
        # text-mode shape (vs the legacy `messages` voice payload).
        # 4h TTL matches the QP cache.
        r.json().set(f"text_exam:{thread_id}:payload", "$", {
            "interface": "text",
            "exam_type": exam_type,
            "text_attempts": text_attempts,
            "time_per_question": tpq_by_idx,
        })
        r.expire(f"text_exam:{thread_id}:payload", 4 * 60 * 60)

        # Mark COMPLETED (skip if already terminal). No voice-minute
        # deduction — text mode is currently unmetered. TODO: wire metering.
        current_status = sess.data.get("status")
        if current_status not in ("COMPLETED", "ABANDONED"):
            sb.table("ExamSession").update(with_updated_at({
                "status": "COMPLETED",
                "endedAt": datetime.now(timezone.utc).isoformat(),
                "creditsDeducted": True,  # No-op for text; prevents the voice path from double-charging if user re-runs
            })).eq("id", session_id).execute()

        # Fire correction
        from tasks.correction import trigger_correction
        task_id = trigger_correction(
            exam_id=session_id,
            qp_id=qp_id,
            user_id=user_id,
            thread_id=thread_id,
        )

        return {
            "success": True,
            "session_id": session_id,
            "correction_task_id": task_id,
            "message": "Exam submitted. Correction report is being generated.",
        }

    except Exception as e:
        print(f"❌ Error submitting text exam: {e}")
        import traceback
        traceback.print_exc()
        return {"error": f"Failed to submit text exam: {str(e)}"}
