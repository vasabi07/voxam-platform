"""Learn mode: topics, learn packs and voice learn sessions."""
import asyncio
import os
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from security import verify_token
from routers.common import (
    LIVEKIT_URL,
    create_livekit_token,
    keep_task,
)

router = APIRouter(tags=["learn"])


# ============================================================
# LEARN MODE ENDPOINTS
# ============================================================

def _user_can_read_document(user_id: str, doc_id: str) -> bool:
    """True if the document is a system document (CLAT, NCERT) or the user
    uploaded it. Same rule as user-scoped retrieval: ownership is the
    (User)-[:UPLOADED]->(Document) edge in Neo4j."""
    from neo4j import GraphDatabase
    driver = GraphDatabase.driver(
        os.getenv("NEO4J_URI"),
        auth=(os.getenv("NEO4J_USER"), os.getenv("NEO4J_PASSWORD")),
    )
    try:
        with driver.session() as session:
            record = session.run(
                """
                MATCH (d:Document {documentId: $doc_id})
                RETURN coalesce(d.system_document, false)
                       OR EXISTS { MATCH (:User {id: $uid})-[:UPLOADED]->(d) } AS allowed
                """,
                doc_id=doc_id, uid=user_id,
            ).single()
            return bool(record and record["allowed"])
    finally:
        driver.close()


@router.get("/topics")
def get_topics(doc_id: str, user: dict = Depends(verify_token)):
    """
    Get available topics from a document's content blocks.
    Topics are extracted from parent_header field in Neo4j.
    Requires authentication.
    """
    try:
        from lp_agent import get_available_topics

        if not _user_can_read_document(user.get("sub"), doc_id):
            raise HTTPException(status_code=404, detail="Document not found")

        topics = get_available_topics(doc_id)

        if not topics:
            return {"error": f"No topics found for document: {doc_id}"}

        return {
            "success": True,
            "doc_id": doc_id,
            "topics": topics,
            "total": len(topics)
        }

    except HTTPException:
        raise
    except Exception as e:
        print(f"❌ Error fetching topics: {e}")
        import traceback
        traceback.print_exc()
        return {"error": f"Failed to fetch topics: {str(e)}"}


class LPCreateRequest(BaseModel):
    lp_id: str
    doc_id: str
    # user_id removed - SECURITY: must come from authenticated JWT
    topics: list[str]  # Selected topic names


@router.post("/create-lp")
def create_learn_pack(request_data: LPCreateRequest, user: dict = Depends(verify_token)):
    """
    Create a Learn Pack from selected topics.

    1. Fetch content blocks for each topic from Neo4j
    2. Extract key concepts via LLM
    3. Store LP in Redis with 4-hour TTL
    4. Return lp_id

    Requires authentication.
    """
    try:
        from lp_agent import create_learn_pack as create_lp, LPInputState

        lp_id = request_data.lp_id
        doc_id = request_data.doc_id
        # SECURITY: Get user_id from authenticated JWT
        user_id = user.get("sub")
        selected_topics = request_data.topics

        if not selected_topics:
            return {"error": "No topics selected"}
        if not _user_can_read_document(user_id, doc_id):
            raise HTTPException(status_code=404, detail="Document not found")

        print(f"\n{'='*60}")
        print("📚 Creating Learn Pack")
        print(f"LP ID: {lp_id}")
        print(f"Document: {doc_id}")
        print(f"Topics: {selected_topics}")
        print(f"{'='*60}\n")

        lp_input = LPInputState(
            lp_id=lp_id,
            document_id=doc_id,
            user_id=user_id,
            selected_topics=selected_topics
        )

        learn_pack = create_lp(lp_input)

        return {
            "success": True,
            "lp_id": learn_pack.id,
            "doc_id": learn_pack.doc_id,
            "topics": [t["name"] for t in learn_pack.topics],
            "total_topics": learn_pack.total_topics,
            "status": learn_pack.status,
            "message": "Learn Pack created and cached in Redis"
        }

    except HTTPException:
        raise
    except Exception as e:
        print(f"❌ Error creating Learn Pack: {e}")
        import traceback
        traceback.print_exc()
        return {"error": f"Failed to create Learn Pack: {str(e)}"}


class LearnSessionRequest(BaseModel):
    thread_id: str
    region: str = "orpheus"
    # LP-based flow (legacy) - optional
    lp_id: Optional[str] = None
    # NEW: Zero-setup conversational flow - agent discovers everything
    # If lp_id is None, agent will fetch docs/topics conversationally


@router.post("/start-learn-session")
async def start_learn_session(request_data: LearnSessionRequest, user: dict = Depends(verify_token)):
    """
    Start a new learn session.

    Supports two flows:
    1. **Conversational (NEW)**: No lp_id provided - agent greets student,
       fetches their documents, lets them pick a doc and topic conversationally.

    2. **LP-based (legacy)**: lp_id provided - uses pre-created Learn Pack
       with pre-selected topics from /create-lp.

    Flow:
    - Creates a unique LiveKit room
    - Spawns a learn agent in the background
    - Returns connection info for the student

    Requires authentication.
    """
    try:
        from redis import Redis

        # SECURITY: User is guaranteed by verify_token dependency
        user_id = user.get("sub")

        lp_id = request_data.lp_id  # Optional now
        thread_id = request_data.thread_id
        region = request_data.region

        if not thread_id:
            return {"error": "thread_id is required"}

        is_conversational = lp_id is None

        print(f"\n{'='*60}")
        print("🎓 Starting new learn session")
        print(f"User: {user_id}")
        print(f"Thread ID: {thread_id}")
        print(f"Region: {region.upper()}")
        print(f"Mode: {'Conversational (zero-setup)' if is_conversational else 'LP-based (legacy)'}")

        if not is_conversational:
            # Legacy LP flow - verify LP exists in Redis
            print(f"LP ID: {lp_id}")
            redis_client = Redis.from_url(os.getenv("REDIS_URI", "redis://localhost:6379"), decode_responses=True)
            lp_data = redis_client.json().get(f"lp:{lp_id}:topics")

            if not lp_data:
                return {"error": f"Learn Pack {lp_id} not found in cache. Create it first with /create-lp"}

            print("✅ LP found in Redis cache")
            print(f"   Topics: {[t['name'] for t in lp_data.get('topics', [])]}")
        else:
            print("✅ Conversational flow - no LP required")

        # Create unique room name
        room_name = f"learn-{user_id}-{os.urandom(4).hex()}"
        print(f"Room: {room_name}")
        print(f"{'='*60}\n")

        # Create tokens for agent and student
        agent_token = create_livekit_token("learn-agent", room_name)
        student_token = create_livekit_token(user_id, room_name)

        # Spawn the learn agent in background (streaming version)
        from agents.realtime_learn_streaming import main as start_learn_agent

        task = asyncio.create_task(
            start_learn_agent(
                room_name=room_name,
                token=agent_token,
                lp_id=lp_id,  # None for conversational, or LP ID for legacy
                thread_id=thread_id,
                region=region,
                user_id=user_id  # Required for conversational flow
            )
        )
        keep_task(task)

        print(f"✅ Learn agent spawned for room: {room_name}")

        response = {
            "success": True,
            "room_name": room_name,
            "token": student_token,
            "livekit_url": LIVEKIT_URL,
            "thread_id": thread_id,
            "mode": "conversational" if is_conversational else "lp_based",
            "message": "Learn session started. Agent is joining the room."
        }

        if lp_id:
            response["lp_id"] = lp_id

        return response

    except Exception as e:
        print(f"❌ Error starting learn session: {e}")
        import traceback
        traceback.print_exc()
        return {"error": f"Failed to start learn session: {str(e)}"}
