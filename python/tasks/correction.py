"""
Correction report generation Celery task.

This task:
1. Fetches QP from Redis
2. Fetches conversation from LangGraph checkpointer
3. Runs correction agent (Kimi-K2.6, agents/correction_agent.CORRECTION_MODEL) to analyze answers
4. Returns detailed report with Bloom's taxonomy breakdown
5. Cleans up QP from Redis after completion

Usage:
    from tasks.correction import run_correction
    task = run_correction.delay(exam_id, qp_id, user_id, thread_id)
"""
from celery_app import celery_app
from redis import Redis
from langgraph.checkpoint.redis import RedisSaver
from dotenv import load_dotenv
import os
import time
from datetime import datetime

load_dotenv()

REDIS_URI = os.getenv("REDIS_URI", "redis://localhost:6379/0")


def update_progress(task_id: str, progress: int, status: str, message: str = ""):
    """Update task progress in Redis."""
    r = Redis.from_url(REDIS_URI, decode_responses=True)
    r.hset(f"task:{task_id}", mapping={
        "progress": progress,
        "status": status,
        "message": message,
        "updated_at": datetime.utcnow().isoformat()
    })
    r.expire(f"task:{task_id}", 3600)  # 1 hour TTL


MAX_RETRIES = 2


def set_correction_status(exam_id: str, status: str, error: str | None = None) -> None:
    """Record correction progress on ExamSession (PENDING/RUNNING/DONE/FAILED).
    Best effort: a failure here must not mask the real task outcome."""
    try:
        from supabase import create_client
        from lib.supabase_client import with_updated_at
        sb = create_client(
            os.getenv("NEXT_PUBLIC_SUPABASE_URL"),
            os.getenv("SUPABASE_SERVICE_ROLE_KEY"),
        )
        sb.table("ExamSession").update(with_updated_at({
            "correctionStatus": status,
            "correctionError": error[:1000] if error else None,
        })).eq("id", exam_id).execute()
    except Exception as e:
        print(f"⚠️ Could not set correctionStatus={status} for {exam_id}: {e}")


@celery_app.task(bind=True, name="tasks.correction.run_correction")
def run_correction(self, exam_id: str, qp_id: str, user_id: str, thread_id: str):
    """
    Generate correction report from completed exam.
    
    Args:
        exam_id: Unique exam session ID
        qp_id: Question paper ID
        user_id: User who took exam
        thread_id: LangGraph checkpointer thread ID
        
    Returns:
        dict with correction report
    """
    task_id = self.request.id
    start_time = time.time()
    set_correction_status(exam_id, "RUNNING")

    try:
        from agents.correction_agent import (
            generate_correction_report,
            CorrectionInput,
        )
        
        r = Redis.from_url(REDIS_URI, decode_responses=True)
        
        update_progress(task_id, 10, "fetching", "Fetching question paper...")
        
        # 1. Get QP from Redis
        questions = r.json().get(f"qp:{qp_id}:questions")

        # Fallback to Postgres if Redis cache expired
        if not questions:
            print(f"⚠️ QP not in Redis, falling back to Postgres for qp_id: {qp_id}")
            try:
                from supabase import create_client
                sb = create_client(
                    os.getenv("NEXT_PUBLIC_SUPABASE_URL"),
                    os.getenv("SUPABASE_SERVICE_ROLE_KEY")
                )
                qp_record = sb.table("QuestionPaper").select("questions").eq("id", qp_id).execute()
                if qp_record.data and qp_record.data[0].get("questions"):
                    questions = qp_record.data[0]["questions"]
                    print(f"✅ Fetched QP from Postgres ({len(questions)} questions)")
            except Exception as e:
                print(f"❌ Postgres QP fallback failed: {e}")

        if not questions:
            raise ValueError(f"No QP found for qp_id: {qp_id} (checked Redis + Postgres)")

        # Option letters are positions; stored option text can carry stale labels from before the
        # ingestion shuffle ("A. V = IR" in position C). Relabel by position so the grader's view
        # matches the screen and correct_answer.
        from lib.mcq_options import lettered_options
        questions = [{**q, "options": lettered_options(q.get("options"))} if q.get("options") else q for q in questions]
        
        update_progress(task_id, 25, "fetching", "Fetching exam conversation...")

        # 2. Fetch conversation + time data
        # Three possible payload shapes:
        #   (a) NEW text-mode  — `text_exam:{thread_id}:payload` with
        #       `interface == "text"` + `text_attempts`. Structured.
        #       Server-scored MCQs; LLM only writes qualitative output.
        #   (b) LEGACY text-mode — same Redis key but with `messages`
        #       (synthesized voice-style transcript). Still works via
        #       the voice path. Will phase out as old payloads expire.
        #   (c) Voice — LangGraph checkpointer at `thread_id`. Pulled
        #       as a fallback when no Redis payload exists.
        time_per_question = None
        student_persona = None
        exam_type = "general"
        messages: list[dict] = []
        text_attempts: list[dict] | None = None
        interface = "voice"

        text_payload = r.json().get(f"text_exam:{thread_id}:payload")
        if text_payload and text_payload.get("interface") == "text" and text_payload.get("text_attempts"):
            # (a) NEW structured text payload
            interface = "text"
            text_attempts = text_payload.get("text_attempts") or []
            time_per_question = text_payload.get("time_per_question")
            student_persona = text_payload.get("student_persona")
            exam_type = text_payload.get("exam_type", "general")
            print(f"✅ Loaded text-mode attempts ({len(text_attempts)} records, structured)")
        elif text_payload and text_payload.get("messages"):
            # (b) LEGACY synthesized-transcript text payload
            messages = text_payload.get("messages", [])
            time_per_question = text_payload.get("time_per_question")
            student_persona = text_payload.get("student_persona")
            exam_type = text_payload.get("exam_type", "general")
            print(f"⚠️ Loaded legacy text-mode transcript ({len(messages)} turns)")
        else:
            # (c) Voice path via LangGraph checkpointer
            try:
                with RedisSaver.from_conn_string(REDIS_URI) as checkpointer:
                    result = checkpointer.get_tuple({"configurable": {"thread_id": thread_id}})

                    if result and result.checkpoint:
                        state = result.checkpoint.get("channel_values", {})
                        raw_messages = state.get("messages", [])
                        messages = [
                            {"type": msg.type, "content": msg.content}
                            for msg in raw_messages
                        ]
                        time_per_question = state.get("time_per_question")
                        student_persona = state.get("student_persona")
                        exam_type = state.get("exam_type", "general")
                    else:
                        print(f"⚠️ No checkpoint found for thread: {thread_id}")
            except Exception as e:
                print(f"⚠️ Error fetching checkpoint: {e}")
                messages = []

        if interface == "text":
            if not text_attempts:
                raise ValueError(f"text payload empty for thread_id: {thread_id}")
        else:
            if not messages:
                raise ValueError(f"No conversation found for thread_id: {thread_id}")

        update_progress(task_id, 40, "analyzing", "Analyzing your answers...")

        # 3. Build input for correction agent
        input_data = CorrectionInput(
            exam_id=exam_id,
            qp_id=qp_id,
            user_id=user_id,
            thread_id=thread_id,
            mode="exam",
            exam_type=exam_type,
            interface=interface,
            questions=questions,
            messages=messages,
            text_attempts=text_attempts,
            total_questions=len(questions),
            ended_at=datetime.utcnow(),
            time_per_question=time_per_question,
            student_persona=student_persona,
        )
        
        # 4. Generate correction report
        report = generate_correction_report(input_data)

        update_progress(task_id, 80, "saving", "Saving report to database...")

        # 5. Save report to Postgres
        report_dict = report.model_dump(mode="json")
        report_dict["processing_time"] = round(time.time() - start_time, 2)

        try:
            from supabase import create_client
            supabase = create_client(
                os.getenv("NEXT_PUBLIC_SUPABASE_URL"),
                os.getenv("SUPABASE_SERVICE_ROLE_KEY")
            )

            # Check if report already exists (idempotent)
            existing = supabase.table("CorrectionReport").select("id").eq(
                "examSessionId", exam_id
            ).maybe_single().execute()

            if not existing or not existing.data:
                # Calculate grade from score
                score = report.total_score
                if score >= 90: grade = "A+"
                elif score >= 80: grade = "A"
                elif score >= 70: grade = "B+"
                elif score >= 60: grade = "B"
                elif score >= 50: grade = "C"
                elif score >= 40: grade = "D"
                else: grade = "F"

                import uuid
                supabase.table("CorrectionReport").insert({
                    "id": str(uuid.uuid4()),
                    "examSessionId": exam_id,
                    "score": int(score),
                    "grade": grade,
                    "strengths": report.strengths,
                    "weaknesses": report.weaknesses,
                    "recommendations": report.study_recommendations,
                    "summary": report.overall_feedback,
                    "reportJson": report_dict,
                    "taskId": task_id,
                }).execute()
                print(f"✅ Correction report saved to Postgres for session {exam_id}")
            else:
                print(f"✅ Report already exists for session {exam_id}, skipping insert")

        except Exception as e:
            # Re-raise so the task retries. Swallowing this used to let the
            # cleanup below delete the QP and payload, so the report was
            # lost with nothing left to retry from.
            print(f"❌ Failed to save report to Postgres: {e}")
            raise

        set_correction_status(exam_id, "DONE")

        # Email the student a short summary with a link to the full report. Never raises; sent once per
        # session even if this task is retried (services/report_email.py).
        from services.report_email import send_report_email
        send_report_email(exam_id=exam_id, user_id=user_id, report=report, redis_client=r)

        update_progress(task_id, 90, "cleanup", "Cleaning up...")

        # 6. Cleanup per-session Redis payloads. The QP itself is left to its
        # TTL (4h; 24h for the CLAT beta paper): QP ids can be shared across
        # sessions (the beta voice paper is one id for every student), and
        # deleting it here broke anyone else mid-exam on that paper.
        r.delete(f"text_exam:{thread_id}:payload")
        r.delete(f"text_exam:{exam_id}:progress")  # progress is keyed by session id (= exam_id)
        print(f"✅ Cleaned up session payloads for {exam_id}")

        # 7. Update student mastery graph (after report saved + cleanup)
        try:
            from services.mastery_service import update_student_mastery
            update_student_mastery(user_id, exam_id, questions, report_dict)
            print(f"✅ Student mastery updated in Neo4j for session {exam_id}")
        except Exception as e:
            print(f"⚠️ Mastery update failed (non-blocking): {e}")

        update_progress(task_id, 100, "done", "Correction complete!")

        return report_dict
        
    except Exception as e:
        update_progress(task_id, -1, "error", str(e))
        print(f"❌ Correction failed (attempt {self.request.retries + 1}): {e}")
        if self.request.retries >= MAX_RETRIES:
            set_correction_status(exam_id, "FAILED", str(e))
            raise
        raise self.retry(exc=e, countdown=30, max_retries=MAX_RETRIES)


# ============ Helper to trigger from exam agent ============

def trigger_correction(exam_id: str, qp_id: str, user_id: str, thread_id: str) -> str:
    """
    Trigger async correction task. Returns task ID for tracking.
    
    Call this from exam_agent.cleanup_exam()
    """
    task = run_correction.delay(
        exam_id=exam_id,
        qp_id=qp_id,
        user_id=user_id,
        thread_id=thread_id
    )
    print(f"📝 Correction triggered: task_id={task.id}, exam_id={exam_id}")
    return task.id
