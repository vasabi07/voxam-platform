"""Voice exam sessions, question papers, end of exam and reports."""
import asyncio
import os
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from qp_agent import QPInputState, create_qp_workflow
from security import verify_token
from routers.common import (
    LIVEKIT_URL,
    create_livekit_token,
    keep_task,
    sign_image_keys,
)

router = APIRouter(tags=["exam"])

# Build the QP workflow once at import, not per request.
qp_workflow = create_qp_workflow()


class ExamSessionRequest(BaseModel):
    qp_id: str
    thread_id: str
    session_id: str  # ExamSession database ID for tracking
    mode: str = "exam"  # "exam" or "learn"
    region: str = "global"  # Geo region (TTS routing is driven by language, not region)
    language: str = "en"  # English only. [SARVAM DISABLED 2026-11-30] "ta"/"hi" etc. used to select the Sarvam pipeline
    exam_type: str = "general"  # "general" or "clat_legal_reasoning"


@router.post("/start-exam-session")
async def start_exam_session(request_data: ExamSessionRequest, user: dict = Depends(verify_token)):
    """
    Start a new exam session with LiveKit agent

    - Checks user has enough voice minutes (EXAM mode: checks QP duration)
    - Fetches QP from Postgres (source of truth)
    - Caches QP to Redis for fast access during exam
    - Creates a unique room (auto-created by LiveKit on first connect)
    - Spawns an exam agent in the background
    - Returns connection info for the student

    Requires authentication - validates user owns the QuestionPaper.
    """
    try:
        # SECURITY: User is guaranteed by verify_token dependency
        user_id = user.get("sub")

        qp_id = request_data.qp_id
        thread_id = request_data.thread_id
        session_id = request_data.session_id
        mode = request_data.mode
        region = request_data.region
        language = request_data.language

        if not qp_id or not thread_id or not session_id:
            return {"error": "qp_id, thread_id, and session_id are required"}

        # Validate mode
        if mode not in ["exam", "learn"]:
            return {"error": "mode must be 'exam' or 'learn'"}

        # Validate language
        # [SARVAM DISABLED 2026-11-30] was: ["en", "ta", "hi", "te", "kn", "ml", "bn", "mr", "gu", "pa", "or"]
        valid_languages = ["en"]
        if language not in valid_languages:
            return {"error": f"language must be one of: {', '.join(valid_languages)}"}

        # Step 0: Check user's voice minute credits
        from credits import check_voice_minutes

        has_credits, remaining_minutes = check_voice_minutes(user_id)
        if not has_credits:
            return {"error": "You have no voice minutes remaining. Please purchase more credits."}

        print(f"\n{'='*60}")
        print("🎯 Starting new exam session")
        print(f"User: {user_id}")
        print(f"Session: {session_id}")
        print(f"QP ID: {qp_id}")
        print(f"Thread ID: {thread_id}")
        print(f"Mode: {mode.upper()}")
        print(f"Region: {region.upper()}")
        print(f"Language: {language.upper()}")
        print(f"Voice minutes remaining: {remaining_minutes}")

        # Step 1: Check if QP is already cached in Redis
        from redis import Redis

        redis_client = Redis.from_url(os.getenv("REDIS_URI", "redis://localhost:6379"), decode_responses=True)
        cached_qp = redis_client.json().get(f"qp:{qp_id}:questions")

        # We need QP duration for EXAM mode credit check
        qp_duration = None

        questions = None  # Populated by either branch below; needed for image-URL signing.
        if cached_qp:
            print("✅ QP found in Redis cache")
            questions = cached_qp
            # Read duration from Redis cache (avoids Postgres query)
            cached_duration = redis_client.get(f"qp:{qp_id}:duration")
            if cached_duration:
                qp_duration = int(cached_duration)
            else:
                # Fallback: fetch from Postgres (first time after deploy)
                supabase_url = os.getenv("NEXT_PUBLIC_SUPABASE_URL")
                supabase_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
                if supabase_url and supabase_key:
                    from supabase import create_client
                    supabase = create_client(supabase_url, supabase_key)
                    qp_meta = supabase.table("QuestionPaper").select("duration").eq("id", qp_id).eq("userId", user_id).single().execute()
                    if qp_meta.data:
                        qp_duration = qp_meta.data.get("duration")
                        redis_client.set(f"qp:{qp_id}:duration", str(qp_duration or 15))
                        redis_client.expire(f"qp:{qp_id}:duration", 4 * 60 * 60)
        else:
            # Step 2: Fetch QP from Postgres via Supabase
            print("📥 Fetching QP from Postgres...")

            supabase_url = os.getenv("NEXT_PUBLIC_SUPABASE_URL")
            supabase_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY")

            if not supabase_url or not supabase_key:
                return {"error": "Supabase credentials not configured"}

            try:
                from supabase import create_client
                supabase = create_client(supabase_url, supabase_key)

                # SECURITY: Filter by userId to ensure ownership
                result = supabase.table("QuestionPaper").select("questions, status, duration").eq("id", qp_id).eq("userId", user_id).single().execute()

                if not result.data:
                    return {"error": f"Question paper {qp_id} not found or access denied"}

                if result.data.get("status") != "READY":
                    return {"error": f"Question paper is not ready (status: {result.data.get('status')})"}

                questions = result.data.get("questions")
                qp_duration = result.data.get("duration")

                if not questions:
                    return {"error": "Question paper has no questions"}

                redis_client.set(f"qp:{qp_id}:duration", str(qp_duration or 15))
                redis_client.expire(f"qp:{qp_id}:duration", 4 * 60 * 60)

            except ImportError:
                return {"error": "supabase-py not installed on server"}
            except Exception as e:
                print(f"❌ Failed to fetch QP from Postgres: {e}")
                return {"error": f"Failed to fetch question paper: {str(e)}"}

        # Step 2b: Sign R2 URLs for any image-bearing questions and refresh
        # the Redis cache. We always re-sign on session start (even on cache
        # hit) because signed URLs expire at 4h — a session that loads from a
        # 3.5h-old cache would otherwise hand the agent URLs that die mid-exam.
        if questions:
            unique_keys = list({q.get("image_key") for q in questions if q.get("image_key")})
            if unique_keys:
                signed_map = sign_image_keys(unique_keys, expires_in=4 * 60 * 60)
                for q in questions:
                    k = q.get("image_key")
                    if k and k in signed_map:
                        q["image_url"] = signed_map[k]
                print(f"🔐 Signed {len(signed_map)}/{len(unique_keys)} image URLs (4h TTL)")
            redis_client.json().set(f"qp:{qp_id}:questions", '$', questions)
            redis_client.expire(f"qp:{qp_id}:questions", 4 * 60 * 60)
            print(f"✅ Cached {len(questions)} questions to Redis (TTL: 4 hours)")

        # Step 3b: For EXAM mode, check if user has enough minutes for the QP duration
        if mode == "exam" and qp_duration:
            if remaining_minutes < qp_duration:
                return {
                    "error": f"This exam requires {qp_duration} minutes but you only have {remaining_minutes} minutes remaining. Please purchase more credits or try a shorter exam."
                }
            print(f"✅ Credit check passed: {remaining_minutes} mins available >= {qp_duration} mins required")
        
        # Step 4: Create unique room name
        room_name = f"exam-{user_id}-{os.urandom(4).hex()}"
        print(f"Room: {room_name}")
        print(f"{'='*60}\n")
        
        # Step 5: Create tokens for agent and student
        agent_token = create_livekit_token("exam-agent", room_name)
        student_token = create_livekit_token(user_id, room_name)
        
        # Step 6: Spawn the agent in background
        from agents.realtime_exam import main as start_exam_agent

        task = asyncio.create_task(
            start_exam_agent(
                room_name=room_name,
                token=agent_token,
                qp_id=qp_id,
                thread_id=thread_id,
                region=region,
                session_id=session_id,
                user_id=user_id,
                language=language,
                exam_type=request_data.exam_type if hasattr(request_data, 'exam_type') else "general",
                product="WORKSPACE",
            )
        )
        keep_task(task)

        print(f"✅ Agent spawned for room: {room_name}")

        # Extract signed image URLs for frontend pre-fetching. The browser
        # warms its cache for each via `new Image()` so render is instant when
        # the data channel `question` event lands. (The previous version
        # iterated as if questions were nested groups — they're flat.)
        image_urls = []
        for q in questions:
            url = q.get("image_url")
            if url and url not in image_urls:
                image_urls.append(url)

        # Return connection info to student
        return {
            "success": True,
            "room_name": room_name,
            "token": student_token,
            "livekit_url": LIVEKIT_URL,
            "qp_id": qp_id,
            "thread_id": thread_id,
            "mode": mode,
            "remaining_minutes": remaining_minutes,
            "image_urls": image_urls,
            "message": "Exam session started. Agent is joining the room."
        }
        
    except Exception as e:
        print(f"❌ Error starting exam session: {e}")
        import traceback
        traceback.print_exc()
        return {"error": f"Failed to start exam session: {str(e)}"}


@router.post("/create-qp")
def create_question_paper(qp_input: QPInputState, user: dict = Depends(verify_token)):
    """
    Create a question paper based on the provided input parameters.

    1. Run QP generation workflow (fetches from Neo4j, selects questions)
    2. Save questions to Postgres QuestionPaper table
    3. Update status to READY

    Requires authentication.
    """
    try:
        # SECURITY: Verify document belongs to the authenticated user
        user_id = user.get("sub")
        supabase_url = os.getenv("NEXT_PUBLIC_SUPABASE_URL")
        supabase_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
        if supabase_url and supabase_key:
            from supabase import create_client
            sb = create_client(supabase_url, supabase_key)
            doc_check = sb.table("Document").select("id").eq("id", qp_input.document_id).eq("userId", user_id).execute()
            if not doc_check.data:
                raise HTTPException(status_code=403, detail="Document not found or access denied")

        # Plumb the authenticated user_id into workflow state so the planner
        # can read this user's mastery graph and bias selection toward their
        # weak concepts (Track 3). Trusting the JWT, not anything from the body.
        qp_input.user_id = user_id

        print(f"\n{'='*60}")
        print("📝 Generating Question Paper")
        print(f"QP ID: {qp_input.qp_id}")
        print(f"Document: {qp_input.document_id}")
        print(f"User: {user_id}")
        print(f"Questions: {qp_input.num_questions}")
        print(f"Duration: {qp_input.duration} mins")
        print(f"{'='*60}\n")

        # Run the question paper generation workflow
        result = qp_workflow.invoke(qp_input)
        
        # Extract the final grouped questions from the result
        grouped_questions = result.get("grouped_questions", [])
        
        if not grouped_questions:
            return {"error": "No questions could be generated for the given criteria."}
        
        total_questions = len([q for group in grouped_questions for q in group.get("questions", [])])
        print(f"✅ Generated {total_questions} questions in {len(grouped_questions)} groups")
        
        # Save to Postgres via Supabase
        supabase_url = os.getenv("NEXT_PUBLIC_SUPABASE_URL")
        supabase_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
        
        if supabase_url and supabase_key:
            try:
                from supabase import create_client
                supabase = create_client(supabase_url, supabase_key)
                
                # Update QuestionPaper with questions and set status to READY
                from lib.supabase_client import with_updated_at
                supabase.table("QuestionPaper").update(with_updated_at({
                    "questions": grouped_questions,
                    "status": "READY",
                })).eq("id", qp_input.qp_id).execute()

                # Invalidate Redis cache if this QP was previously cached
                try:
                    from redis import Redis
                    _r = Redis.from_url(os.getenv("REDIS_URI", "redis://localhost:6379/0"), decode_responses=True)
                    _r.delete(f"qp:{qp_input.qp_id}:questions", f"qp:{qp_input.qp_id}:duration")
                except Exception:
                    pass  # Best-effort cache invalidation

                print("✅ Saved to Postgres and marked as READY")
                
            except Exception as e:
                print(f"⚠️ Failed to save to Postgres: {e}")
                # Don't fail the request, QP was generated successfully
        
        print(f"{'='*60}\n")
        
        # Return the successful result
        return {
            "success": True,
            "question_paper": {
                "id": qp_input.qp_id,
                "document_id": qp_input.document_id,
                "duration": qp_input.duration,
                "num_questions": qp_input.num_questions,
                "type_of_qp": qp_input.type_of_qp,
                "questions": grouped_questions,
                "total_questions": total_questions,
                "estimated_time": sum(group.get("estimated_time", 0) for group in grouped_questions)
            }
        }
        
    except Exception as e:
        print(f"❌ Error creating question paper: {e}")
        import traceback
        traceback.print_exc()
        return {"error": f"Failed to create question paper: {str(e)}"}


# ── CLAT Beta Exam ───────────────────────────────────────────────────

CLAT_BETA_QP_ID = os.getenv("CLAT_BETA_QP_ID")
CLAT_BETA_DOC_ID = os.getenv("CLAT_BETA_DOC_ID")


class CLATBetaExamRequest(BaseModel):
    region: str = "india"
    language: str = "en"


@router.post("/start-clat-beta-exam")
async def start_clat_beta_exam(request_data: CLATBetaExamRequest, user: dict = Depends(verify_token)):
    """
    Start a CLAT Legal Reasoning beta exam session.

    Uses the pre-seeded beta QP (10 questions, 2 passages, 15 min).
    No document/QP selection needed - just auth token.
    """
    try:
        user_id = user.get("sub")
        region = request_data.region
        language = "en"  # [SARVAM DISABLED 2026-11-30] was request_data.language; only English is spoken

        if not CLAT_BETA_QP_ID or not CLAT_BETA_DOC_ID:
            return {"error": "CLAT beta not configured. Set CLAT_BETA_QP_ID and CLAT_BETA_DOC_ID env vars."}

        # Step 0: Check voice minutes (15 min needed) — CLAT entitlement
        from credits import check_voice_minutes

        has_credits, remaining_minutes = check_voice_minutes(user_id, "CLAT")
        if not has_credits:
            return {"error": "You have no voice minutes remaining. Please purchase more credits."}

        if remaining_minutes < 15:
            return {"error": f"This exam requires 15 minutes but you only have {remaining_minutes} minutes remaining."}

        print(f"\n{'='*60}")
        print("🎯 Starting CLAT Beta Exam")
        print(f"User: {user_id}")
        print(f"QP: {CLAT_BETA_QP_ID}")
        print(f"Region: {region.upper()}")
        print(f"Language: {language.upper()}")
        print(f"Voice minutes remaining: {remaining_minutes}")

        # Step 1: Check if QP is cached in Redis, if not fetch from Postgres
        from redis import Redis

        redis_client = Redis.from_url(os.getenv("REDIS_URI", "redis://localhost:6379"), decode_responses=True)
        cached_qp = redis_client.json().get(f"qp:{CLAT_BETA_QP_ID}:questions")

        if cached_qp:
            print("✅ Beta QP found in Redis cache")
            questions = cached_qp
        else:
            # Fetch from Postgres
            print("📥 Fetching beta QP from Postgres...")
            supabase_url = os.getenv("NEXT_PUBLIC_SUPABASE_URL")
            supabase_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY")

            if not supabase_url or not supabase_key:
                return {"error": "Supabase credentials not configured"}

            from supabase import create_client as create_supabase
            supabase = create_supabase(supabase_url, supabase_key)

            result = supabase.table("QuestionPaper").select("questions, status, duration").eq("id", CLAT_BETA_QP_ID).single().execute()

            if not result.data:
                return {"error": "Beta QP not found in database. Run seed_clat_beta.py first."}

            if result.data.get("status") != "READY":
                return {"error": f"Beta QP is not ready (status: {result.data.get('status')})"}

            questions = result.data.get("questions")
            if not questions:
                return {"error": "Beta QP has no questions"}

            # Cache to Redis
            redis_client.json().set(f"qp:{CLAT_BETA_QP_ID}:questions", '$', questions)
            redis_client.expire(f"qp:{CLAT_BETA_QP_ID}:questions", 24 * 60 * 60)  # 24 hours for beta
            redis_client.set(f"qp:{CLAT_BETA_QP_ID}:duration", "15")
            redis_client.expire(f"qp:{CLAT_BETA_QP_ID}:duration", 24 * 60 * 60)
            print(f"✅ Cached {len(questions)} questions to Redis (TTL: 24h)")

        # Step 2: Create ExamSession record in Postgres
        import uuid
        from datetime import datetime, timezone

        session_id = str(uuid.uuid4())
        thread_id = f"{user_id}:{session_id}"

        supabase_url = os.getenv("NEXT_PUBLIC_SUPABASE_URL")
        supabase_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
        from supabase import create_client as create_supabase
        supabase = create_supabase(supabase_url, supabase_key)

        supabase.table("ExamSession").insert({
            "id": session_id,
            "threadId": thread_id,
            "mode": "EXAM",
            "status": "IN_PROGRESS",
            "language": language,
            "product": "CLAT",
            "startedAt": datetime.now(timezone.utc).isoformat(),
            "updatedAt": datetime.now(timezone.utc).isoformat(),
            "userId": user_id,
            "documentId": CLAT_BETA_DOC_ID,
            "questionPaperId": CLAT_BETA_QP_ID,
        }).execute()

        print(f"✅ ExamSession created: {session_id}")

        # Step 3: Create LiveKit room + tokens
        room_name = f"clat-beta-{user_id}-{os.urandom(4).hex()}"
        agent_token = create_livekit_token("exam-agent", room_name)
        student_token = create_livekit_token(user_id, room_name)

        # Step 4: Spawn exam agent with CLAT type
        from agents.realtime_exam import main as start_exam_agent

        task = asyncio.create_task(
            start_exam_agent(
                room_name=room_name,
                token=agent_token,
                qp_id=CLAT_BETA_QP_ID,
                thread_id=thread_id,
                region=region,
                session_id=session_id,
                user_id=user_id,
                language=language,
                exam_type="clat_legal_reasoning",
                product="CLAT",
            )
        )
        keep_task(task)

        print(f"✅ CLAT agent spawned for room: {room_name}")
        print(f"{'='*60}\n")

        return {
            "success": True,
            "room_name": room_name,
            "token": student_token,
            "livekit_url": LIVEKIT_URL,
            "qp_id": CLAT_BETA_QP_ID,
            "thread_id": thread_id,
            "session_id": session_id,
            "duration": 15,
            "mode": "exam",
            "message": "CLAT beta exam started. Agent is joining the room.",
        }

    except Exception as e:
        print(f"❌ Error starting CLAT beta exam: {e}")
        import traceback
        traceback.print_exc()
        return {"error": f"Failed to start CLAT beta exam: {str(e)}"}


# ── CLAT Mock QP (text exam) ─────────────────────────────────────────

class CLATMockQPRequest(BaseModel):
    blueprint: str = "clat_ug_2026"
    seed: Optional[int] = None  # deterministic regeneration in tests


@router.post("/clat/mock-qp/create")
def create_clat_mock_qp(request_data: CLATMockQPRequest, user: dict = Depends(verify_token)):
    """Create a fresh CLAT mock paper (~120 Q, ~120 min, text format).

    Idempotency: if the user has an existing IN_PROGRESS CLAT text-mock
    session, return its IDs rather than minting a new one. Stops users
    from abandoning mid-mock and starting fresh on every page load.

    CLAT entitlement check is presence-only for v1 — mock-attempt
    metering is part of issue 2. Voice minutes are NOT decremented
    (mock is text).
    """
    try:
        user_id = user.get("sub")
        from credits import get_entitlement, _is_expired

        ent = get_entitlement(user_id, "CLAT")
        if not ent:
            return {"error": "No CLAT entitlement. Purchase the term-pass to take mock exams."}
        if _is_expired(ent.get("validUntil")):
            return {"error": "CLAT entitlement expired."}

        if not CLAT_BETA_DOC_ID:
            return {"error": "CLAT_BETA_DOC_ID not configured (used as FK anchor for mock QPs)."}

        import uuid
        from datetime import datetime, timezone
        from supabase import create_client as create_supabase

        sb = create_supabase(
            os.getenv("NEXT_PUBLIC_SUPABASE_URL"),
            os.getenv("SUPABASE_SERVICE_ROLE_KEY"),
        )

        # Idempotency: resume existing in-progress CLAT mock if any
        in_prog = sb.table("ExamSession").select(
            "id, threadId, questionPaperId"
        ).eq("userId", user_id).eq("product", "CLAT").eq("interface", "TEXT").in_(
            "status", ["SCHEDULED", "IN_PROGRESS"]
        ).limit(1).execute()
        if in_prog and in_prog.data:
            r = in_prog.data[0]
            return {
                "session_id": r["id"],
                "qp_id": r["questionPaperId"],
                "thread_id": r["threadId"],
                "duration_minutes": 120,
                "resumed": True,
            }

        # 1. Create QuestionPaper shell (PENDING → READY after content lands)
        qp_id = str(uuid.uuid4())
        now_iso = datetime.now(timezone.utc).isoformat()
        sb.table("QuestionPaper").insert({
            "id": qp_id,
            "status": "PENDING",
            "kind": "MOCK",
            "duration": 120,
            "numQuestions": 120,
            "typeOfQp": "clat_mock",
            "difficulty": ["foundation", "intermediate", "advanced"],
            "bloomLevel": ["remember", "understand", "apply", "analyze", "evaluate"],
            "questionTypes": ["multiple_choice"],
            "createdAt": now_iso,
            "updatedAt": now_iso,
            "documentId": CLAT_BETA_DOC_ID,  # TODO: per-section anchors
            "userId": user_id,
        }).execute()

        # 2. Generate content (writes to Redis + flips QP to READY)
        from mock_qp_agent import generate_mock_qp
        questions = generate_mock_qp(
            qp_id=qp_id,
            user_id=user_id,
            seed=request_data.seed,
            blueprint_key=request_data.blueprint,
        )
        if not questions:
            return {"error": "Mock generator returned 0 questions (check content pool)"}

        # 3. Create ExamSession (SCHEDULED → IN_PROGRESS at /text-exam/start)
        session_id = str(uuid.uuid4())
        thread_id = f"{user_id}:mock:{session_id}"
        sb.table("ExamSession").insert({
            "id": session_id,
            "threadId": thread_id,
            "mode": "EXAM",
            "status": "SCHEDULED",
            "interface": "TEXT",
            "product": "CLAT",
            "createdAt": now_iso,
            "updatedAt": now_iso,
            "userId": user_id,
            "documentId": CLAT_BETA_DOC_ID,  # TODO: per-section anchors
            "questionPaperId": qp_id,
        }).execute()

        print(f"✅ CLAT mock created: qp={qp_id}, session={session_id}, Q={len(questions)}")
        return {
            "session_id": session_id,
            "qp_id": qp_id,
            "thread_id": thread_id,
            "duration_minutes": 120,
            "num_questions": len(questions),
            "resumed": False,
        }

    except Exception as e:
        print(f"❌ Error creating CLAT mock QP: {e}")
        import traceback
        traceback.print_exc()
        return {"error": f"Failed to create CLAT mock QP: {str(e)}"}


class EndExamRequest(BaseModel):
    session_id: str
    thread_id: str
    qp_id: str
    # user_id removed - SECURITY: must come from authenticated JWT, not request body


@router.post("/end-exam")
def end_exam(request_data: EndExamRequest, user: dict = Depends(verify_token)):
    """
    End an exam: deduct credits (idempotent) and trigger async correction.

    Idempotent design:
    - Credits: checks `creditsDeducted` flag before deducting, sets it after
    - Correction: checks if CorrectionReport already exists -> returns it instead of re-triggering
    - Status: marks COMPLETED only if not already COMPLETED/ABANDONED

    Returns immediately - frontend polls /exam-report/{session_id} for the correction report.
    """
    try:
        session_id = request_data.session_id
        thread_id = request_data.thread_id
        qp_id = request_data.qp_id
        # SECURITY: Get user_id from authenticated JWT, not request body
        user_id = user.get("sub")

        print(f"\n{'='*60}")
        print("📝 Ending exam session")
        print(f"Session: {session_id}")
        print(f"Thread: {thread_id}")
        print(f"QP: {qp_id}")
        print(f"User: {user_id}")
        print(f"{'='*60}\n")

        from supabase import create_client
        from credits import deduct_voice_minutes, calculate_session_minutes
        from datetime import datetime, timezone
        # Imported here, not inside the credits branch below: an import inside a function makes the name local
        # to the whole function, so when credits were already deducted (the voice agent does it after the
        # reconnect grace period; a retry after a failed /end-exam does it too) the status update further down
        # raised UnboundLocalError, the session stayed unfinished and no correction was ever queued.
        from lib.supabase_client import with_updated_at

        supabase_url = os.getenv("NEXT_PUBLIC_SUPABASE_URL")
        supabase_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
        if not supabase_url or not supabase_key:
            return {"error": "Supabase not configured"}

        supabase = create_client(supabase_url, supabase_key)

        # Step 1: Fetch session to check idempotency flags
        session_data = supabase.table("ExamSession").select(
            "totalConnectedSeconds, lastConnectedAt, creditsDeducted, status, userId, product"
        ).eq("id", session_id).single().execute()

        if not session_data.data:
            return {"error": "Exam session not found"}

        # SECURITY: Verify session belongs to this user
        if session_data.data.get("userId") != user_id:
            return {"error": "Access denied"}

        session_product = session_data.data.get("product") or "WORKSPACE"

        # Step 2: Deduct credits (idempotent - skip if already done)
        minutes_to_deduct = 0
        if not session_data.data.get("creditsDeducted"):
            total_seconds = session_data.data.get("totalConnectedSeconds", 0)

            # If still connected (lastConnectedAt set but not finalized), add remaining time
            last_connected = session_data.data.get("lastConnectedAt")
            if last_connected:
                last_dt = datetime.fromisoformat(last_connected.replace('Z', '+00:00'))
                if last_dt.tzinfo is None:
                    last_dt = last_dt.replace(tzinfo=timezone.utc)
                additional_seconds = int((datetime.now(timezone.utc) - last_dt).total_seconds())
                total_seconds += additional_seconds

            minutes_to_deduct = calculate_session_minutes(total_seconds)

            if minutes_to_deduct > 0:
                deduct_voice_minutes(user_id, minutes_to_deduct, session_product)
                print(f"💳 Deducted {minutes_to_deduct} voice minutes ({session_product}) from {total_seconds}s connected")

            # Mark credits as deducted and update session
            supabase.table("ExamSession").update(with_updated_at({
                "creditsDeducted": True,
                "totalConnectedSeconds": total_seconds,
            })).eq("id", session_id).execute()
        else:
            print(f"✅ Credits already deducted for session {session_id}, skipping")

        # Step 3: Update status to COMPLETED (only if not already terminal)
        current_status = session_data.data.get("status")
        if current_status not in ["COMPLETED", "ABANDONED"]:
            supabase.table("ExamSession").update(with_updated_at({
                "status": "COMPLETED",
                "endedAt": datetime.now(timezone.utc).isoformat(),
            })).eq("id", session_id).execute()
            print("✅ ExamSession marked as COMPLETED")

        # Step 4: Trigger correction (idempotent - skip if report already exists)
        existing_report = supabase.table("CorrectionReport").select("id, score, grade").eq(
            "examSessionId", session_id
        ).limit(1).execute()

        if existing_report and existing_report.data and len(existing_report.data) > 0:
            print(f"✅ Correction report already exists for session {session_id}, skipping")
            return {
                "success": True,
                "session_id": session_id,
                "report_exists": True,
                # .data is a list of rows; .data.get(...) raised AttributeError on every repeat call.
                "score": existing_report.data[0].get("score"),
                "grade": existing_report.data[0].get("grade"),
                "minutes_deducted": minutes_to_deduct,
                "message": "Exam already completed. Report available.",
            }

        # Queue the correction once per session. The page can call /end-exam more than once (End pressed again
        # after an error, a retry, a double click) and each call used to queue another paid correction run.
        # SET NX is atomic, so two calls arriving together cannot both get through; the key expires after an
        # hour so a run that died can be queued again later.
        from redis import Redis
        _r = Redis.from_url(os.getenv("REDIS_URI", "redis://localhost:6379/0"), decode_responses=True)
        if not _r.set(f"correction_queued:{session_id}", "1", nx=True, ex=3600):
            print(f"✅ Correction already queued for session {session_id}, not queuing again")
            return {
                "success": True,
                "session_id": session_id,
                "correction_queued": True,
                "minutes_deducted": minutes_to_deduct,
                "message": "Exam ended. Correction report is being generated.",
            }

        # Trigger async correction via Celery
        from tasks.correction import trigger_correction

        task_id = trigger_correction(
            exam_id=session_id,
            qp_id=qp_id,
            user_id=user_id,
            thread_id=thread_id,
        )
        print(f"📝 Correction triggered: task_id={task_id}")

        return {
            "success": True,
            "session_id": session_id,
            "correction_task_id": task_id,
            "minutes_deducted": minutes_to_deduct,
            "message": "Exam ended. Correction report is being generated.",
        }

    except Exception as e:
        print(f"❌ Error ending exam: {e}")
        import traceback
        traceback.print_exc()
        return {"error": f"Failed to end exam: {str(e)}"}


@router.get("/exam-report/{session_id}")
def get_exam_report(session_id: str, user: dict = Depends(verify_token)):
    """
    Fetch the correction report for an exam session.
    Requires authentication and validates user owns the session.
    """
    try:
        user_id = user.get("sub")

        supabase_url = os.getenv("NEXT_PUBLIC_SUPABASE_URL")
        supabase_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY")

        if not supabase_url or not supabase_key:
            return {"error": "Supabase not configured"}

        from supabase import create_client
        supabase = create_client(supabase_url, supabase_key)

        # SECURITY: First verify user owns the exam session
        session_result = supabase.table("ExamSession").select("userId").eq("id", session_id).single().execute()
        if not session_result.data:
            return {"error": "Exam session not found"}
        if session_result.data.get("userId") != user_id:
            return JSONResponse(status_code=403, content={"error": "Access denied"})

        # Fetch the report
        result = supabase.table("CorrectionReport").select("*").eq("examSessionId", session_id).single().execute()

        if not result.data:
            return {"error": "Report not found"}

        return {
            "success": True,
            "report": result.data
        }

    except Exception as e:
        return {"error": f"Failed to fetch report: {str(e)}"}
