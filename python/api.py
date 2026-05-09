from fastapi import FastAPI, Request, WebSocket, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from pydantic import BaseModel
from typing import Optional
from r2 import get_file
from qp_agent import QPInputState, create_qp_workflow
from agents.chat_agent import get_chat_graph
from dotenv import load_dotenv
import os
from langchain.chat_models import init_chat_model
import asyncio
from livekit import api

# SSE streaming imports
import json
from fastapi.responses import StreamingResponse, JSONResponse
from langchain_core.messages import HumanMessage, AIMessage
# Security
from fastapi import Depends, HTTPException
from security import verify_token

app = FastAPI()

load_dotenv()
DEEPGRAM_API_KEY = os.getenv("DEEPGRAM_API_KEY")

# LiveKit credentials
LIVEKIT_URL = os.getenv("LIVEKIT_URL")
LIVEKIT_API_KEY = os.getenv("LIVEKIT_API_KEY")
LIVEKIT_API_SECRET = os.getenv("LIVEKIT_API_SECRET")

# Apply CORS middleware
CORS_ORIGINS = os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",")
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Hold references to background tasks so GC doesn't destroy them
_background_tasks: set = set()

@app.get("/health")
async def health():
    return {"status": "ok"}


import re

_GK_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_GK_FILE_RE = re.compile(r"^post_\d{2}\.(png|jpg|jpeg)$")

@app.api_route("/gk-cards/{date}/{filename}", methods=["GET", "HEAD"])
async def serve_gk_card(date: str, filename: str, request: Request):
    """Proxy GK card images from R2. Public endpoint for Instagram."""
    if not _GK_DATE_RE.match(date) or not _GK_FILE_RE.match(filename):
        raise HTTPException(status_code=404, detail="Not found")

    import boto3
    from botocore.client import Config
    from botocore.exceptions import ClientError

    r2_key = f"gk-cards/{date}/{filename}"
    bucket = os.getenv("R2_PUBLIC_BUCKET", "voxam-clat")
    ext = filename.rsplit(".", 1)[-1].lower()
    ct = "image/jpeg" if ext in ("jpg", "jpeg") else "image/png"

    try:
        s3 = boto3.client(
            "s3",
            endpoint_url=os.environ["R2_ENDPOINT"],
            aws_access_key_id=os.environ["R2_ACCESS_KEY_ID"],
            aws_secret_access_key=os.environ["R2_SECRET_ACCESS_KEY"],
            config=Config(signature_version="s3v4"),
            region_name="auto",
        )

        if request.method == "HEAD":
            meta = s3.head_object(Bucket=bucket, Key=r2_key)
            return Response(
                content=b"",
                media_type=ct,
                headers={
                    "Content-Length": str(meta.get("ContentLength", 0)),
                    "Cache-Control": "public, max-age=86400",
                },
            )

        obj = s3.get_object(Bucket=bucket, Key=r2_key)
        body = obj["Body"].read()
    except ClientError:
        raise HTTPException(status_code=404, detail="Not found")

    return Response(
        content=body,
        media_type=ct,
        headers={"Cache-Control": "public, max-age=86400"},
    )

# Chat graph initialization on startup
@app.on_event("startup")
async def initialize_chat_graph():
    """Initialize chat graph on startup (within async context)."""
    get_chat_graph()  # Lazy init with AsyncRedisSaver
    print("✅ Chat graph initialized")

# Middleware for auth on /chat/ endpoints
@app.middleware("http")
async def verify_chat_request(request: Request, call_next):
    # Protect Chat endpoints with JWT auth
    if request.url.path.startswith("/chat/"):
        # Manual check because we can't easily inject dependencies into the library function
        from security import get_jwks_client, SUPABASE_JWKS_URL
        try:
            # Manually extract token because Depends() doesn't work in middleware
            auth = request.headers.get("Authorization")
            if not auth:
                return JSONResponse(status_code=401, content={"detail": "Missing Authorization header"})
            
            import jwt
            
            scheme, _, token = auth.partition(" ")
            if scheme.lower() != "bearer":
                return JSONResponse(status_code=401, content={"detail": "Invalid authentication scheme"})
            
            if not SUPABASE_JWKS_URL:
                print("⚠️  WARNING: SUPABASE_JWKS_URL not set")
                return JSONResponse(status_code=500, content={"detail": "Server configuration error"})
            
            # Get the signing key from JWKS and verify with RS256
            jwks_client = get_jwks_client()
            signing_key = jwks_client.get_signing_key_from_jwt(token)
            
            payload = jwt.decode(
                token, 
                signing_key.key, 
                algorithms=["ES256"], 
                audience="authenticated", 
                options={"verify_exp": True}
            )
            
            # Inject user into state
            request.state.user = payload
            
        except Exception as e:
            print(f"Auth failed: {e}")
            return JSONResponse(status_code=401, content={"detail": "Invalid authentication credentials"})
            
    return await call_next(request)

llm = init_chat_model(model="gpt-4.1", temperature=0)

# Create the QP workflow once at startup for better performance
qp_workflow = create_qp_workflow()


# ============================================================
# CUSTOM HITL ENDPOINTS
# ============================================================
# These bypass AG-UI's buggy useLangGraphInterrupt

class ResumeRequest(BaseModel):
    approved: bool

@app.post("/copilotkit/resume/{thread_id}")
async def resume_interrupted_graph(thread_id: str, body: ResumeRequest, request: Request):
    """
    Resume an interrupted LangGraph with user's decision.
    Called by frontend when user responds to HITL prompt.
    """
    from langgraph.types import Command

    # SECURITY: Validate ownership - thread must belong to authenticated user
    user = getattr(request.state, "user", None)
    if not user:
        return JSONResponse(status_code=401, content={"error": "Authentication required"})

    user_id = user.get("sub")

    # Thread IDs follow patterns: "chat-{user_id}" or "chat-{user_id}-{doc_id}" or "{user_id}:{doc_id}"
    valid_prefixes = [f"chat-{user_id}", f"{user_id}:"]
    if not any(thread_id.startswith(prefix) for prefix in valid_prefixes):
        return JSONResponse(
            status_code=403,
            content={"error": "Unauthorized access to thread"}
        )

    chat_graph = get_chat_graph()
    config = {"configurable": {"thread_id": thread_id}}

    try:
        # Resume the graph with user's response
        result = await chat_graph.ainvoke(
            Command(resume={"approved": body.approved}),
            config=config
        )
        
        # Return the last message from the result
        messages = result.get("messages", [])
        if messages:
            last_msg = messages[-1]
            return {
                "success": True,
                "message": last_msg.content if hasattr(last_msg, 'content') else str(last_msg)
            }
        return {"success": True, "message": "Graph resumed successfully"}
        
    except Exception as e:
        print(f"❌ Error resuming graph: {e}")
        return {"success": False, "error": str(e)}


class PresignRequest(BaseModel):
    filename: str
    content_type: str


class IngestRequest(BaseModel):
    file_key: str
    document_id: str  # Add document_id from frontend
    page_count: int = 0  # Page count from frontend (pdf.js extraction)


@app.get("/")
async def root():
    return {"message": "Hello World"}


# ============================================================
# PHONE AGENT (Twilio Media Streams - secured)
# ============================================================
# 1. Twilio POSTs to /twilio/voice on incoming call (validated via X-Twilio-Signature)
# 2. We return TwiML with a short-lived JWT in the Stream URL
# 3. Twilio opens WebSocket to /ws/phone-agent/{token}
# 4. We validate the JWT before accepting

PHONE_WS_HOST = os.getenv("PHONE_WS_HOST", "")  # e.g. "api.voxam.in"


@app.post("/twilio/voice")
async def twilio_voice_webhook(request: Request):
    """TwiML webhook - Twilio calls this when someone dials in.

    Validates X-Twilio-Signature, generates a JWT, returns TwiML
    that tells Twilio to open a Media Stream to our secured WebSocket.
    """
    from phone.security import validate_twilio_signature, generate_ws_token

    # Parse form data (Twilio sends POST with form-encoded params)
    form = await request.form()
    params = {k: v for k, v in form.items()}

    # Validate Twilio signature
    # Twilio signs against the public URL it sent the request to, but behind
    # ngrok/nginx request.url shows the internal URL. Reconstruct from headers.
    signature = request.headers.get("X-Twilio-Signature", "")
    proto = request.headers.get("x-forwarded-proto", request.url.scheme)
    host = request.headers.get("x-forwarded-host") or request.headers.get("host", str(request.url.hostname))
    url = f"{proto}://{host}{request.url.path}"
    if not validate_twilio_signature(url, params, signature):
        print(f"Phone: invalid Twilio signature from {request.client.host}")
        return Response(status_code=403, content="Invalid signature")

    call_sid = params.get("CallSid", "unknown")
    caller_phone = params.get("From", "unknown")
    print(f"Phone: incoming call {call_sid} from {caller_phone}")

    # Generate short-lived JWT for WebSocket auth
    token = generate_ws_token(call_sid, caller_phone)

    # Build WebSocket URL
    # Production: nginx terminates SSL → X-Forwarded-Proto: https → wss://
    # Local dev: no proxy → http → ws://
    ws_host = PHONE_WS_HOST or request.headers.get("host", "localhost:8000")
    proto = request.headers.get("x-forwarded-proto", request.url.scheme)
    ws_scheme = "wss" if proto == "https" else "ws"
    ws_url = f"{ws_scheme}://{ws_host}/ws/phone-agent/{token}"

    # Return TwiML that opens a Media Stream to our secured WebSocket
    twiml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Connect>
        <Stream url="{ws_url}">
            <Parameter name="From" value="{caller_phone}" />
        </Stream>
    </Connect>
</Response>"""

    return Response(content=twiml, media_type="application/xml")


@app.websocket("/ws/phone-agent/{token}")
async def ws_phone_agent(websocket: WebSocket, token: str):
    """Secured WebSocket endpoint for Twilio Media Streams.

    Validates the JWT before accepting the connection.
    """
    from phone.security import verify_ws_token
    import jwt as pyjwt

    try:
        claims = verify_ws_token(token)
    except pyjwt.ExpiredSignatureError:
        print("Phone: WebSocket rejected - token expired")
        await websocket.close(code=4001, reason="Token expired")
        return
    except pyjwt.InvalidTokenError:
        print("Phone: WebSocket rejected - invalid token")
        await websocket.close(code=4003, reason="Invalid token")
        return

    print(f"Phone: WebSocket authenticated - call_sid={claims.get('call_sid')}")
    from phone.twilio_handler import phone_agent_websocket
    await phone_agent_websocket(websocket)


# ============================================================
# R2 UPLOAD ENDPOINTS
# ============================================================

@app.post("/upload/presign")
async def get_presigned_upload_url(request_data: PresignRequest, user: dict = Depends(verify_token)):
    """
    Generate a presigned URL for direct browser-to-R2 upload.
    Returns the upload URL and file key for subsequent ingestion.
    Requires authentication.
    """
    import boto3
    from botocore.client import Config
    import time

    user_id = user.get("sub")
    filename = os.path.basename(request_data.filename)  # Strip path traversal
    content_type = request_data.content_type

    # Generate unique file key
    timestamp = int(time.time() * 1000)
    file_key = f"uploads/{user_id}/{timestamp}_{filename}"

    # Create R2 client
    r2 = boto3.client(
        's3',
        region_name='auto',
        endpoint_url=os.environ['R2_ENDPOINT'],
        aws_access_key_id=os.environ['R2_ACCESS_KEY_ID'],
        aws_secret_access_key=os.environ['R2_SECRET_ACCESS_KEY'],
        config=Config(signature_version='s3v4'),
    )

    # Generate presigned PUT URL (5 minute expiry)
    upload_url = r2.generate_presigned_url(
        'put_object',
        Params={
            'Bucket': os.environ['R2_BUCKET'],
            'Key': file_key,
            'ContentType': content_type,
        },
        ExpiresIn=300  # 5 minutes
    )

    return {
        "success": True,
        "upload_url": upload_url,
        "file_key": file_key,
        "expires_in": 300
    }


@app.delete("/documents/{document_id}")
async def delete_document(document_id: str, user: dict = Depends(verify_token)):
    """
    Delete a document and clean up associated data from Neo4j and R2.
    Postgres deletion is handled by the Next.js server action.
    Requires authentication.
    """
    import boto3
    from botocore.client import Config
    from neo4j import GraphDatabase

    user_id = user.get("sub")

    print(f"\n{'='*60}")
    print(f"🗑️  Deleting document: {document_id}")
    print(f"User: {user_id}")
    print(f"{'='*60}\n")

    errors = []

    # 1. Delete from Neo4j
    try:
        neo4j_uri = os.getenv("NEO4J_URI")
        neo4j_user = os.getenv("NEO4J_USER")
        neo4j_password = os.getenv("NEO4J_PASSWORD")

        if neo4j_uri and neo4j_user and neo4j_password:
            driver = GraphDatabase.driver(neo4j_uri, auth=(neo4j_user, neo4j_password))
            with driver.session() as session:
                # Delete document and all related nodes (ContentBlocks, Questions)
                result = session.run("""
                    MATCH (d:Document {documentId: $doc_id})
                    OPTIONAL MATCH (d)-[:HAS_CONTENT_BLOCK]->(cb:ContentBlock)
                    OPTIONAL MATCH (cb)-[:HAS_QUESTIONS]->(qs)
                    OPTIONAL MATCH (cb)-[:TEACHES]->(c:Concept {doc_id: $doc_id})
                    OPTIONAL MATCH (q:Question {doc_id: $doc_id})
                    OPTIONAL MATCH (d)-[:HAS_CHAPTER]->(ch:Chapter)
                    OPTIONAL MATCH (ch)-[:HAS_SECTION]->(s:Section)
                    DETACH DELETE qs, q, c, s, ch, cb, d
                    RETURN count(d) as deleted_docs
                """, doc_id=document_id)
                record = result.single()
                deleted = record["deleted_docs"] if record else 0
                print(f"✅ Neo4j: Deleted document and related nodes (docs: {deleted})")
            driver.close()
        else:
            print("⚠️  Neo4j credentials not configured, skipping")
    except Exception as e:
        print(f"❌ Neo4j deletion failed: {e}")
        errors.append(f"Neo4j: {str(e)}")

    # 2. Delete from R2 (both document file and extracted images)
    try:
        r2_endpoint = os.getenv("R2_ENDPOINT")
        r2_access_key = os.getenv("R2_ACCESS_KEY_ID")
        r2_secret_key = os.getenv("R2_SECRET_ACCESS_KEY")
        r2_bucket = os.getenv("R2_BUCKET")

        if r2_endpoint and r2_access_key and r2_secret_key and r2_bucket:
            r2 = boto3.client(
                's3',
                region_name='auto',
                endpoint_url=r2_endpoint,
                aws_access_key_id=r2_access_key,
                aws_secret_access_key=r2_secret_key,
                config=Config(signature_version='s3v4'),
            )

            # List and delete all objects with this document's prefix
            # Documents are stored as: uploads/{user_id}/... and documents/{doc_id}/images/...
            prefixes_to_delete = [
                f"documents/{document_id}/",  # Extracted images
            ]

            total_deleted = 0
            for prefix in prefixes_to_delete:
                paginator = r2.get_paginator('list_objects_v2')
                for page in paginator.paginate(Bucket=r2_bucket, Prefix=prefix):
                    objects = page.get('Contents', [])
                    if objects:
                        delete_keys = [{'Key': obj['Key']} for obj in objects]
                        r2.delete_objects(Bucket=r2_bucket, Delete={'Objects': delete_keys})
                        total_deleted += len(delete_keys)

            print(f"✅ R2: Deleted {total_deleted} objects")
        else:
            print("⚠️  R2 credentials not configured, skipping")
    except Exception as e:
        print(f"❌ R2 deletion failed: {e}")
        errors.append(f"R2: {str(e)}")

    # 3. Clear any Redis cache
    try:
        from redis import Redis
        redis_uri = os.getenv("REDIS_URI", "redis://localhost:6379/0")
        redis_client = Redis.from_url(redis_uri, decode_responses=True)

        # Clear any cached data for this document
        keys_to_delete = redis_client.keys(f"*{document_id}*")
        if keys_to_delete:
            redis_client.delete(*keys_to_delete)
            print(f"✅ Redis: Cleared {len(keys_to_delete)} cached keys")
        else:
            print("✅ Redis: No cached data to clear")
    except Exception as e:
        print(f"⚠️  Redis cleanup failed (non-critical): {e}")

    print(f"{'='*60}\n")

    if errors:
        return {
            "success": False,
            "errors": errors,
            "message": "Document partially deleted with errors"
        }

    return {
        "success": True,
        "message": "Document data cleaned up from Neo4j and R2"
    }


@app.get("/documents/{document_id}/url")
async def get_document_url(document_id: str, user: dict = Depends(verify_token)):
    """
    Get a presigned URL for viewing a document.
    Requires authentication and document ownership verification.
    """
    import boto3
    from botocore.client import Config
    from supabase import create_client

    user_id = user.get("sub")

    # Get document from Postgres to verify ownership and get file_key
    supabase_url = os.getenv("NEXT_PUBLIC_SUPABASE_URL")
    supabase_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY")

    if not supabase_url or not supabase_key:
        return {"success": False, "error": "Server configuration error"}

    supabase = create_client(supabase_url, supabase_key)
    result = supabase.table("Document").select("userId, fileKey, title").eq("id", document_id).execute()

    if not result.data:
        return {"success": False, "error": "Document not found"}

    doc = result.data[0]

    # Verify ownership
    if doc["userId"] != user_id:
        return {"success": False, "error": "Unauthorized"}

    file_key = doc.get("fileKey")
    if not file_key:
        return {"success": False, "error": "Document has no file"}

    # Generate presigned URL
    try:
        r2_endpoint = os.getenv("R2_ENDPOINT")
        r2_access_key = os.getenv("R2_ACCESS_KEY_ID")
        r2_secret_key = os.getenv("R2_SECRET_ACCESS_KEY")
        r2_bucket = os.getenv("R2_BUCKET")

        if not all([r2_endpoint, r2_access_key, r2_secret_key, r2_bucket]):
            return {"success": False, "error": "R2 not configured"}

        r2 = boto3.client(
            's3',
            region_name='auto',
            endpoint_url=r2_endpoint,
            aws_access_key_id=r2_access_key,
            aws_secret_access_key=r2_secret_key,
            config=Config(signature_version='s3v4'),
        )

        # Generate presigned URL valid for 1 hour
        url = r2.generate_presigned_url(
            'get_object',
            Params={
                'Bucket': r2_bucket,
                'Key': file_key,
            },
            ExpiresIn=3600  # 1 hour
        )

        return {
            "success": True,
            "url": url,
            "title": doc.get("title", "Document"),
            "expires_in": 3600
        }

    except Exception as e:
        print(f"Failed to generate presigned URL: {e}")
        return {"success": False, "error": "Failed to generate URL"}


@app.post("/documents/{document_id}/retry")
async def retry_document_ingestion(document_id: str, user: dict = Depends(verify_token)):
    """
    Retry ingestion for a failed document.
    Resets status to PROCESSING and re-queues the Celery task.
    Requires authentication.
    """
    from tasks.ingestion import ingest_document
    from supabase import create_client

    user_id = user.get("sub")

    print(f"\n{'='*60}")
    print(f"🔄 Retrying ingestion for document: {document_id}")
    print(f"User: {user_id}")
    print(f"{'='*60}\n")

    # Get document from Postgres to verify ownership and get file_key
    supabase_url = os.getenv("NEXT_PUBLIC_SUPABASE_URL")
    supabase_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY")

    if not supabase_url or not supabase_key:
        return {"success": False, "error": "Database configuration missing"}

    try:
        supabase = create_client(supabase_url, supabase_key)

        # Get document
        result = supabase.table("Document").select("*").eq("id", document_id).single().execute()

        if not result.data:
            return {"success": False, "error": "Document not found"}

        doc = result.data

        # Verify ownership
        if doc.get("userId") != user_id:
            return {"success": False, "error": "Unauthorized"}

        # Check if document is in FAILED status
        if doc.get("status") not in ["FAILED", "PENDING"]:
            return {
                "success": False,
                "error": f"Document is in {doc.get('status')} status. Only FAILED or PENDING documents can be retried."
            }

        file_key = doc.get("fileKey")
        if not file_key:
            return {"success": False, "error": "Document has no file key - cannot retry"}

        # Reset status to PROCESSING
        from lib.supabase_client import with_updated_at
        supabase.table("Document").update(with_updated_at({
            "status": "PROCESSING"
        })).eq("id", document_id).execute()

        # Queue the ingestion task
        task = ingest_document.delay(document_id, user_id, file_key)

        print(f"✅ Ingestion re-queued with task ID: {task.id}")

        return {
            "success": True,
            "task_id": task.id,
            "document_id": document_id,
            "status": "queued",
            "message": "Ingestion retrying. Poll /task/{task_id}/status for progress."
        }

    except Exception as e:
        print(f"❌ Retry failed: {e}")
        return {"success": False, "error": str(e)}


# ============================================================
# SYSTEM DOCUMENTS (CLAT prep content)
# ============================================================

@app.get("/system-documents")
async def list_system_documents(user: dict = Depends(verify_token)):
    """
    List system-owned documents (e.g., CLAT prep content) available to subscribers.
    These are pre-loaded content packs not tied to any user's uploads.
    """
    from neo4j import GraphDatabase

    neo4j_uri = os.getenv("NEO4J_URI")
    neo4j_user = os.getenv("NEO4J_USER")
    neo4j_password = os.getenv("NEO4J_PASSWORD")

    try:
        driver = GraphDatabase.driver(neo4j_uri, auth=(neo4j_user, neo4j_password))
        with driver.session() as session:
            result = session.run(
                """
                MATCH (d:Document)
                WHERE d.system_document = true
                OPTIONAL MATCH (d)-[:HAS_CHAPTER]->(ch:Chapter)
                OPTIONAL MATCH (d)-[:HAS_CONTENT_BLOCK]->(cb:ContentBlock)
                OPTIONAL MATCH (q:Question {doc_id: d.documentId})
                WITH d,
                     collect(DISTINCT ch.title) AS chapters,
                     count(DISTINCT cb) AS block_count,
                     count(DISTINCT q) AS question_count
                RETURN d.documentId AS document_id,
                       d.title AS title,
                       d.created_at AS created_at,
                       chapters,
                       block_count,
                       question_count
                """
            )
            documents = []
            for record in result:
                documents.append({
                    "document_id": record["document_id"],
                    "title": record["title"],
                    "created_at": str(record["created_at"]) if record["created_at"] else None,
                    "chapters": record["chapters"],
                    "passage_count": record["block_count"],
                    "question_count": record["question_count"],
                })
        driver.close()

        return {
            "success": True,
            "documents": documents,
            "total": len(documents),
        }
    except Exception as e:
        print(f"Error fetching system documents: {e}")
        return {"success": False, "error": str(e)}


# ============================================================
# CREDITS ENDPOINTS
# ============================================================

@app.get("/credits")
async def get_credits(user: dict = Depends(verify_token)):
    """
    Get user's current credit balance.
    Returns voice minutes, chat messages, and pages - each with used, limit, and remaining.
    """
    from credits import get_user_credits

    user_id = user.get("sub")
    credits = get_user_credits(user_id)

    if not credits:
        return {"error": "User not found"}

    return {
        "success": True,
        "credits": credits
    }


@app.post("/ingest")
async def ingest(request_data: IngestRequest, user: dict = Depends(verify_token)):
    """
    Start document ingestion as a background task.
    Returns task_id immediately for progress tracking.
    Requires authentication - documents are linked to authenticated user.
    """
    from tasks.ingestion import ingest_document
    from credits import check_pages_for_document

    # SECURITY: User is guaranteed by verify_token dependency
    user_id = user.get("sub")

    file_key = request_data.file_key
    document_id = request_data.document_id
    page_count = request_data.page_count

    # Check page credits: exact check for PDFs (page_count known),
    # "has any remaining" check for DOCX (page_count unknown at upload time)
    if page_count > 0:
        has_enough, remaining, error_msg = check_pages_for_document(user_id, page_count)
        if not has_enough:
            return {"error": error_msg}
        print(f"✅ Page credit check passed: {remaining} pages available >= {page_count} pages needed")
    else:
        # DOCX/unknown page count: require at least 5 pages as a safety margin
        MIN_PAGES_UNKNOWN = 5
        has_enough, remaining, error_msg = check_pages_for_document(user_id, MIN_PAGES_UNKNOWN)
        if not has_enough:
            return {"error": error_msg}
        print(f"✅ Page credit check passed (unknown page count, min {MIN_PAGES_UNKNOWN}): {remaining} pages available")
    
    if not file_key:
        return {"error": "file_key is required"}
    if not document_id:
        return {"error": "document_id is required"}
    
    # Queue the task
    task = ingest_document.delay(document_id, user_id, file_key)
    
    return {
        "success": True,
        "task_id": task.id,
        "document_id": document_id,
        "status": "queued",
        "message": "Ingestion started. Poll /task/{task_id}/status for progress."
    }


@app.get("/task/{task_id}/status")
async def get_task_status(task_id: str, user: dict = Depends(verify_token)):
    """
    Get the status of a background task (ingestion or correction).
    """
    from redis import Redis
    from celery.result import AsyncResult
    from celery_app import celery_app
    
    REDIS_URI = os.getenv("REDIS_URI", "redis://localhost:6379/0")
    r = Redis.from_url(REDIS_URI, decode_responses=True)
    
    # Check Redis for progress info
    progress_info = r.hgetall(f"task:{task_id}")
    
    # Check Celery for task state
    result = AsyncResult(task_id, app=celery_app)
    
    response = {
        "task_id": task_id,
        "celery_state": result.state,
    }
    
    if progress_info:
        response["progress"] = int(progress_info.get("progress", 0))
        response["status"] = progress_info.get("status", "unknown")
        response["details"] = progress_info.get("details", "")
    
    if result.state == "SUCCESS":
        response["result"] = result.result
    elif result.state == "FAILURE":
        response["error"] = str(result.result)
    
    return response


class IngestLocalRequest(BaseModel):
    """For local testing - ingest a file from local filesystem"""
    file_path: str
    document_id: str
    user_id: str
    title: Optional[str] = None


@app.post("/ingest-local")
async def ingest_local(request_data: IngestLocalRequest):
    """
    Ingest a local file synchronously (for testing).
    Bypasses R2 and Celery for quick local testing.

    1. Creates Document in Postgres
    2. Runs ingestion pipeline synchronously
    3. Saves questions to Neo4j
    4. Updates Document status to READY

    Blocked in production (when CORS_ORIGINS is set to https://).
    """
    # Block in production - this endpoint has no auth and is for local testing only
    cors_origins = os.getenv("CORS_ORIGINS", "")
    if cors_origins.startswith("https://"):
        raise HTTPException(status_code=404, detail="Not found")

    import time
    from pathlib import Path
    
    file_path = request_data.file_path
    document_id = request_data.document_id
    user_id = request_data.user_id
    title = request_data.title or Path(file_path).stem
    
    print(f"\n{'='*60}")
    print(f"📄 Starting local ingestion")
    print(f"File: {file_path}")
    print(f"Document ID: {document_id}")
    print(f"User: {user_id}")
    print(f"{'='*60}\n")
    
    if not Path(file_path).exists():
        return {"error": f"File not found: {file_path}"}
    
    start_time = time.time()
    
    try:
        # Step 1: Create Document in Postgres
        supabase_url = os.getenv("NEXT_PUBLIC_SUPABASE_URL")
        supabase_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
        
        if supabase_url and supabase_key:
            from supabase import create_client
            from lib.supabase_client import with_updated_at
            supabase = create_client(supabase_url, supabase_key)

            # Insert document record
            doc_result = supabase.table("Document").insert({
                "id": document_id,
                "userId": user_id,
                "title": title,
                "status": "PROCESSING",
                "source": "local",
                "updatedAt": datetime.now(timezone.utc).isoformat(),
            }).execute()
            print(f"✅ Created Document in Postgres: {document_id}")
        
        # Step 2: Run ingestion pipeline
        from ingestion_workflow import IngestionPipeline
        
        config = {
            "vision_llm": "gpt-4o-mini",
            "text_llm": "gpt-4.1"
        }
        pipeline = IngestionPipeline(config)
        
        print("📖 Extracting document content...")
        content_blocks = pipeline.extract_document(file_path)
        print(f"   Found {len(content_blocks)} content blocks")
        
        print("🧠 Enriching with embeddings and generating questions...")
        enriched_blocks = pipeline.enrich_content_blocks(content_blocks)
        
        # Count questions
        total_questions = sum(len(block.questions) for block in enriched_blocks)
        print(f"   Generated {total_questions} questions")
        
        print("💾 Persisting to Neo4j...")
        doc_meta = {
            "user_id": user_id,
            "doc_id": document_id,
            "title": title,
            "source": file_path,
        }
        pipeline.persist_to_neo4j(document_id, doc_meta, enriched_blocks)
        
        # Step 3: Update Document status to READY
        if supabase_url and supabase_key:
            supabase.table("Document").update(with_updated_at({
                "status": "READY"
            })).eq("id", document_id).execute()
            print(f"✅ Document status updated to READY")
        
        elapsed = time.time() - start_time
        
        print(f"\n{'='*60}")
        print(f"✅ Ingestion complete in {elapsed:.1f}s")
        print(f"   Blocks: {len(enriched_blocks)}")
        print(f"   Questions: {total_questions}")
        print(f"{'='*60}\n")
        
        return {
            "success": True,
            "document_id": document_id,
            "title": title,
            "block_count": len(enriched_blocks),
            "question_count": total_questions,
            "elapsed_seconds": round(elapsed, 2),
            "status": "READY"
        }
        
    except Exception as e:
        print(f"❌ Ingestion failed: {e}")
        import traceback
        traceback.print_exc()
        
        # Update status to FAILED
        if supabase_url and supabase_key:
            try:
                supabase.table("Document").update(with_updated_at({
                    "status": "FAILED"
                })).eq("id", document_id).execute()
            except:
                pass
        
        return {"error": f"Ingestion failed: {str(e)}"}


def _sign_image_keys(image_keys: list, expires_in: int = 4 * 60 * 60) -> dict:
    """Mint presigned R2 GET URLs for question images.

    Question nodes persist `image_key` (durable file_key); the user-facing URL
    is signed per-session so we don't pin the public r2.dev domain into the
    DB. Default TTL = 4h, matching the qp:{qp_id}:questions Redis TTL.

    Returns dict mapping image_key -> signed URL. Failures log + drop quietly.
    """
    if not image_keys:
        return {}
    import boto3
    from botocore.client import Config
    try:
        r2 = boto3.client(
            "s3",
            region_name="auto",
            endpoint_url=os.environ["R2_ENDPOINT"],
            aws_access_key_id=os.environ["R2_ACCESS_KEY_ID"],
            aws_secret_access_key=os.environ["R2_SECRET_ACCESS_KEY"],
            config=Config(signature_version="s3v4"),
        )
        bucket = os.environ["R2_BUCKET"]
    except KeyError as e:
        print(f"⚠️ R2 env var missing: {e}; skipping image URL signing")
        return {}
    out = {}
    for key in image_keys:
        if not key:
            continue
        try:
            out[key] = r2.generate_presigned_url(
                "get_object",
                Params={"Bucket": bucket, "Key": key},
                ExpiresIn=expires_in,
            )
        except Exception as e:
            print(f"⚠️ Failed to sign image_key {key}: {e}")
    return out


def create_livekit_token(identity: str, room_name: str) -> str:
    """
    Create a LiveKit access token for a participant.
    Room is automatically created when first participant joins.
    """
    token = (
        api.AccessToken(LIVEKIT_API_KEY, LIVEKIT_API_SECRET)
        .with_identity(identity)
        .with_grants(
            api.VideoGrants(
                room=room_name,
                room_join=True,
                can_publish=True,
                can_subscribe=True,
            )
        )
    )
    return token.to_jwt()


class ExamSessionRequest(BaseModel):
    qp_id: str
    thread_id: str
    session_id: str  # ExamSession database ID for tracking
    mode: str = "exam"  # "exam" or "learn"
    region: str = "global"  # Geo region (TTS routing is driven by language, not region)
    language: str = "en"  # "en", "ta" (Tamil), "hi" (Hindi), etc. - drives TTS provider selection
    exam_type: str = "general"  # "general" or "clat_legal_reasoning"


@app.post("/start-exam-session")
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
        valid_languages = ["en", "ta", "hi", "te", "kn", "ml", "bn", "mr", "gu", "pa", "or"]
        if language not in valid_languages:
            return {"error": f"language must be one of: {', '.join(valid_languages)}"}

        # Step 0: Check user's voice minute credits
        from credits import check_voice_minutes, check_voice_minutes_for_exam

        has_credits, remaining_minutes = check_voice_minutes(user_id)
        if not has_credits:
            return {"error": "You have no voice minutes remaining. Please purchase more credits."}

        print(f"\n{'='*60}")
        print(f"🎯 Starting new exam session")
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
        import json

        redis_client = Redis.from_url(os.getenv("REDIS_URI", "redis://localhost:6379"), decode_responses=True)
        cached_qp = redis_client.json().get(f"qp:{qp_id}:questions")

        # We need QP duration for EXAM mode credit check
        qp_duration = None

        questions = None  # Populated by either branch below; needed for image-URL signing.
        if cached_qp:
            print(f"✅ QP found in Redis cache")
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
            print(f"📥 Fetching QP from Postgres...")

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
                signed_map = _sign_image_keys(unique_keys, expires_in=4 * 60 * 60)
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
            )
        )
        _background_tasks.add(task)
        task.add_done_callback(_background_tasks.discard)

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

@app.post("/create-qp")
async def create_question_paper(qp_input: QPInputState, user: dict = Depends(verify_token)):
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

        print(f"\n{'='*60}")
        print(f"📝 Generating Question Paper")
        print(f"QP ID: {qp_input.qp_id}")
        print(f"Document: {qp_input.document_id}")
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

                print(f"✅ Saved to Postgres and marked as READY")
                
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


@app.post("/start-clat-beta-exam")
async def start_clat_beta_exam(request_data: CLATBetaExamRequest, user: dict = Depends(verify_token)):
    """
    Start a CLAT Legal Reasoning beta exam session.

    Uses the pre-seeded beta QP (10 questions, 2 passages, 15 min).
    No document/QP selection needed - just auth token.
    """
    try:
        user_id = user.get("sub")
        region = request_data.region
        language = request_data.language

        if not CLAT_BETA_QP_ID or not CLAT_BETA_DOC_ID:
            return {"error": "CLAT beta not configured. Set CLAT_BETA_QP_ID and CLAT_BETA_DOC_ID env vars."}

        # Step 0: Check voice minutes (15 min needed)
        from credits import check_voice_minutes

        has_credits, remaining_minutes = check_voice_minutes(user_id)
        if not has_credits:
            return {"error": "You have no voice minutes remaining. Please purchase more credits."}

        if remaining_minutes < 15:
            return {"error": f"This exam requires 15 minutes but you only have {remaining_minutes} minutes remaining."}

        print(f"\n{'='*60}")
        print(f"🎯 Starting CLAT Beta Exam")
        print(f"User: {user_id}")
        print(f"QP: {CLAT_BETA_QP_ID}")
        print(f"Region: {region.upper()}")
        print(f"Language: {language.upper()}")
        print(f"Voice minutes remaining: {remaining_minutes}")

        # Step 1: Check if QP is cached in Redis, if not fetch from Postgres
        from redis import Redis
        import json

        redis_client = Redis.from_url(os.getenv("REDIS_URI", "redis://localhost:6379"), decode_responses=True)
        cached_qp = redis_client.json().get(f"qp:{CLAT_BETA_QP_ID}:questions")

        if cached_qp:
            print(f"✅ Beta QP found in Redis cache")
            questions = cached_qp
        else:
            # Fetch from Postgres
            print(f"📥 Fetching beta QP from Postgres...")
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
            )
        )
        _background_tasks.add(task)
        task.add_done_callback(_background_tasks.discard)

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


class EndExamRequest(BaseModel):
    session_id: str
    thread_id: str
    qp_id: str
    # user_id removed - SECURITY: must come from authenticated JWT, not request body


@app.post("/end-exam")
async def end_exam(request_data: EndExamRequest, user: dict = Depends(verify_token)):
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
        print(f"📝 Ending exam session")
        print(f"Session: {session_id}")
        print(f"Thread: {thread_id}")
        print(f"QP: {qp_id}")
        print(f"User: {user_id}")
        print(f"{'='*60}\n")

        from supabase import create_client
        from credits import deduct_voice_minutes, calculate_session_minutes
        from datetime import datetime, timezone

        supabase_url = os.getenv("NEXT_PUBLIC_SUPABASE_URL")
        supabase_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
        if not supabase_url or not supabase_key:
            return {"error": "Supabase not configured"}

        supabase = create_client(supabase_url, supabase_key)

        # Step 1: Fetch session to check idempotency flags
        session_data = supabase.table("ExamSession").select(
            "totalConnectedSeconds, lastConnectedAt, creditsDeducted, status, userId"
        ).eq("id", session_id).single().execute()

        if not session_data.data:
            return {"error": "Exam session not found"}

        # SECURITY: Verify session belongs to this user
        if session_data.data.get("userId") != user_id:
            return {"error": "Access denied"}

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
                deduct_voice_minutes(user_id, minutes_to_deduct)
                print(f"💳 Deducted {minutes_to_deduct} voice minutes (from {total_seconds} seconds connected)")

            # Mark credits as deducted and update session
            from lib.supabase_client import with_updated_at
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
            print(f"✅ ExamSession marked as COMPLETED")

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
                "score": existing_report.data.get("score"),
                "grade": existing_report.data.get("grade"),
                "minutes_deducted": minutes_to_deduct,
                "message": "Exam already completed. Report available.",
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


@app.get("/exam-report/{session_id}")
async def get_exam_report(session_id: str, user: dict = Depends(verify_token)):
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


# ============================================================
# LEARN MODE ENDPOINTS
# ============================================================

@app.get("/topics")
async def get_topics(doc_id: str, user: dict = Depends(verify_token)):
    """
    Get available topics from a document's content blocks.
    Topics are extracted from parent_header field in Neo4j.
    Requires authentication.
    """
    try:
        from lp_agent import get_available_topics

        # Note: Document ownership is enforced at Neo4j level via User->Document relationship
        # The get_available_topics function queries user's documents only
        topics = get_available_topics(doc_id)

        if not topics:
            return {"error": f"No topics found for document: {doc_id}"}

        return {
            "success": True,
            "doc_id": doc_id,
            "topics": topics,
            "total": len(topics)
        }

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


@app.post("/create-lp")
async def create_learn_pack(request_data: LPCreateRequest, user: dict = Depends(verify_token)):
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

        print(f"\n{'='*60}")
        print(f"📚 Creating Learn Pack")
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


@app.post("/start-learn-session")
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
        print(f"🎓 Starting new learn session")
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

            print(f"✅ LP found in Redis cache")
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
        _background_tasks.add(task)
        task.add_done_callback(_background_tasks.discard)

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


# ============================================================
# CHAT STREAMING ENDPOINT (SSE)
# ============================================================

class ChatStreamRequest(BaseModel):
    message: str
    doc_id: Optional[str] = None


@app.post("/chat/stream")
async def chat_stream(request: Request):
    """Stream chat via SSE using LangGraph astream_events."""
    user = getattr(request.state, "user", None)
    if not user:
        return JSONResponse(status_code=401, content={"error": "Unauthorized"})

    body = await request.json()
    message = body.get("message", "")
    doc_id = body.get("doc_id")

    if not message:
        return JSONResponse(status_code=400, content={"error": "message is required"})

    user_id = user.get("sub")
    thread_id = f"chat-{user_id}" if not doc_id else f"chat-{user_id}-{doc_id}"

    print(f"\n{'='*60}")
    print(f"💬 Chat stream started")
    print(f"User: {user_id}")
    print(f"Thread: {thread_id}")
    print(f"Doc: {doc_id or 'none'}")
    print(f"Message: {message[:50]}...")
    print(f"{'='*60}\n")

    chat_graph = get_chat_graph()
    config = {"configurable": {"thread_id": thread_id}}

    async def event_generator():
        # Track emitted tool call IDs to avoid duplicates
        emitted_tool_calls = set()
        # Only stream from these nodes (the actual response generators)
        # Unified agent architecture - only "agent" node generates responses
        GENERATOR_NODES = {"agent"}

        try:
            async for event in chat_graph.astream_events(
                {"messages": [HumanMessage(content=message)]},
                config=config,
                version="v2"
            ):
                event_type = event.get("event")
                # Get the node that produced this event
                node_name = event.get("metadata", {}).get("langgraph_node", "")

                # Stream tokens ONLY from generator nodes (not summarization, router, etc.)
                if event_type == "on_chat_model_stream":
                    if node_name not in GENERATOR_NODES:
                        continue  # Skip tokens from internal nodes

                    chunk = event.get("data", {}).get("chunk")
                    if chunk:
                        content = getattr(chunk, "content", None)
                        if content:
                            yield f"data: {json.dumps({'type': 'token', 'content': content})}\n\n"

                # Emit tool calls ONLY from generator node completions
                elif event_type == "on_chain_end":
                    # Check node name - skip non-generator nodes
                    event_name = event.get("name", "")
                    if event_name not in GENERATOR_NODES:
                        continue

                    output = event.get("data", {}).get("output")
                    if isinstance(output, dict):
                        messages = output.get("messages", [])
                        for msg in messages:
                            tool_calls = getattr(msg, "tool_calls", [])
                            for tc in tool_calls:
                                tc_id = tc.get("id", "")
                                if tc_id and tc_id not in emitted_tool_calls:
                                    emitted_tool_calls.add(tc_id)
                                    yield f"data: {json.dumps({'type': 'tool_call', 'id': tc_id, 'name': tc.get('name', ''), 'args': tc.get('args', {})})}\n\n"

            yield f"data: {json.dumps({'type': 'done'})}\n\n"
            print(f"✅ Chat stream completed for thread: {thread_id}")

        except Exception as e:
            print(f"❌ Chat stream error: {e}")
            import traceback
            traceback.print_exc()
            yield f"data: {json.dumps({'type': 'error', 'message': str(e)})}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no"
        }
    )


# ============================================================
# CHAT HISTORY ENDPOINTS (for persistence across refresh/login)
# ============================================================

@app.get("/chat/history")
async def get_chat_history(request: Request, doc_id: Optional[str] = None):
    """
    Fetch chat messages from Redis checkpoint.
    Used by frontend to restore chat state after refresh/login.

    Args:
        doc_id: Optional document ID for document-specific chat history.
                If provided, fetches from thread "chat-{user_id}-{doc_id}".
                If not, fetches from general chat thread "chat-{user_id}".
    """
    user = getattr(request.state, "user", None)
    if not user:
        return JSONResponse(status_code=401, content={"error": "Unauthorized"})

    user_id = user.get("sub")
    # Match the thread_id format used by /chat/stream endpoint
    thread_id = f"chat-{user_id}" if not doc_id else f"chat-{user_id}-{doc_id}"
    REDIS_URI = os.getenv("REDIS_URI", "redis://localhost:6379")

    try:
        from langgraph.checkpoint.redis.aio import AsyncRedisSaver

        async with AsyncRedisSaver.from_conn_string(REDIS_URI) as checkpointer:
            config = {"configurable": {"thread_id": thread_id}}
            checkpoint_tuple = await checkpointer.aget_tuple(config)

            if not checkpoint_tuple or not checkpoint_tuple.checkpoint:
                return {"messages": [], "thread_id": thread_id}

            raw_messages = checkpoint_tuple.checkpoint.get("channel_values", {}).get("messages", [])
            messages = []

            for msg in raw_messages:
                if not hasattr(msg, "content") or not hasattr(msg, "id"):
                    continue

                class_name = msg.__class__.__name__

                # Skip ToolMessage - these are raw tool outputs, not for display
                if class_name == "ToolMessage":
                    continue

                # Skip AIMessage with empty content (tool call placeholders)
                if class_name == "AIMessage" and not msg.content:
                    continue

                role = "user" if class_name == "HumanMessage" else "assistant"
                msg_data = {
                    "id": msg.id,
                    "role": role,
                    "content": msg.content,
                }
                # Extract tool_calls if present (for UI tools like request_upload_ui)
                # This ensures tool UIs are restored after page refresh
                if hasattr(msg, "tool_calls") and msg.tool_calls:
                    msg_data["toolCalls"] = [
                        {
                            "id": tc.get("id", ""),
                            "name": tc.get("name", ""),
                            "args": tc.get("args", {})
                        }
                        for tc in msg.tool_calls
                    ]
                messages.append(msg_data)

            return {"messages": messages, "thread_id": thread_id}

    except Exception as e:
        print(f"Error fetching chat history: {e}")
        return {"messages": [], "thread_id": thread_id, "error": str(e)}


@app.delete("/chat/history")
async def clear_chat_history(request: Request):
    """
    Clear chat checkpoint from Redis.
    Called when user clicks "New Conversation" button.

    Request body (optional):
        doc_id: Document ID for document-specific chat history.
                If provided, clears thread "chat-{user_id}-{doc_id}".
                If not, clears general chat thread "chat-{user_id}".
    """
    user = getattr(request.state, "user", None)
    if not user:
        return JSONResponse(status_code=401, content={"error": "Unauthorized"})

    # Parse optional doc_id from request body
    doc_id = None
    try:
        body = await request.json()
        doc_id = body.get("doc_id")
    except Exception:
        pass  # No body or invalid JSON is fine

    user_id = user.get("sub")
    # Match the thread_id format used by /chat/stream endpoint
    thread_id = f"chat-{user_id}" if not doc_id else f"chat-{user_id}-{doc_id}"
    REDIS_URI = os.getenv("REDIS_URI", "redis://localhost:6379")

    try:
        import redis.asyncio as aioredis
        client = aioredis.from_url(REDIS_URI)

        # Delete all checkpoint keys for this thread
        pattern = f"*{thread_id}*"
        keys = []
        async for key in client.scan_iter(match=pattern):
            keys.append(key)

        if keys:
            await client.delete(*keys)

        await client.aclose()
        return {"status": "cleared", "thread_id": thread_id, "keys_deleted": len(keys)}

    except Exception as e:
        print(f"Error clearing chat history: {e}")
        return JSONResponse(status_code=500, content={"error": str(e)})


# ============================================================
# MASTERY / ANALYTICS ENDPOINTS
# ============================================================

@app.get("/mastery/overview")
async def mastery_overview(doc_id: str, user: dict = Depends(verify_token)):
    """Overall mastery stats for a document: mastered/learning/weak/unseen counts."""
    try:
        from services.mastery_service import get_mastery_overview
        user_id = user.get("sub")
        data = get_mastery_overview(user_id, doc_id)
        return {"success": True, **data}
    except Exception as e:
        return {"error": f"Failed to fetch mastery overview: {str(e)}"}


@app.get("/mastery/concepts/{doc_id}")
async def mastery_concepts(doc_id: str, user: dict = Depends(verify_token)):
    """All concepts for a document with the student's mastery scores."""
    try:
        from services.mastery_service import get_concepts_with_mastery
        user_id = user.get("sub")
        concepts = get_concepts_with_mastery(user_id, doc_id)
        return {"success": True, "concepts": concepts, "total": len(concepts)}
    except Exception as e:
        return {"error": f"Failed to fetch concepts: {str(e)}"}


@app.get("/mastery/suggestions")
async def mastery_suggestions(doc_id: str, user: dict = Depends(verify_token)):
    """Study suggestions: prerequisite gaps, decay alerts, weak concepts, unexplored topics."""
    try:
        from services.mastery_service import get_suggestions
        user_id = user.get("sub")
        data = get_suggestions(user_id, doc_id)
        return {"success": True, **data}
    except Exception as e:
        return {"error": f"Failed to fetch suggestions: {str(e)}"}


@app.get("/mastery/mental-map/{doc_id}")
async def mastery_mental_map(doc_id: str, user: dict = Depends(verify_token)):
    """Graph data (nodes + edges) for concept visualization."""
    try:
        from services.mastery_service import get_mental_map
        user_id = user.get("sub")
        data = get_mental_map(user_id, doc_id)
        return {"success": True, **data}
    except Exception as e:
        return {"error": f"Failed to fetch mental map: {str(e)}"}


@app.get("/mastery/history")
async def mastery_history(doc_id: str, user: dict = Depends(verify_token)):
    """Exam history with concept-level scores for a document."""
    try:
        from services.mastery_service import get_mastery_history
        user_id = user.get("sub")
        history = get_mastery_history(user_id, doc_id)
        return {"success": True, "history": history, "total": len(history)}
    except Exception as e:
        return {"error": f"Failed to fetch mastery history: {str(e)}"}


# ============================================================
# GK / Current Affairs Endpoints
# ============================================================

GK_DOC_PREFIX = "clat-gk-daily"
GK_COLLECTION_DOC_ID = "clat-gk-collection"
GK_CURRICULUM_ID = "clat-gk-2027"


@app.get("/gk/daily")
async def get_daily_gk_nuggets(
    date: str = None,
    category: str = None,
    user: dict = Depends(verify_token),
):
    """Get daily GK nuggets. Defaults to latest available date."""
    try:
        from neo4j import GraphDatabase
        driver = GraphDatabase.driver(
            os.getenv("NEO4J_URI"),
            auth=(os.getenv("NEO4J_USER"), os.getenv("NEO4J_PASSWORD")),
        )

        with driver.session() as session:
            # Resolve date
            if not date:
                r = redis.from_url(os.getenv("REDIS_URI", "redis://localhost:6379/0"))
                date = r.get("gk:latest_date")
                if date:
                    date = date.decode() if isinstance(date, bytes) else date
                else:
                    result = session.run(
                        """MATCH (d:Document) WHERE d.documentId STARTS WITH $prefix
                        RETURN d.scrape_date AS date ORDER BY d.scrape_date DESC LIMIT 1""",
                        prefix=GK_DOC_PREFIX,
                    )
                    record = result.single()
                    date = record["date"] if record else None

            if not date:
                return {"success": True, "nuggets": [], "date": None, "message": "No GK content available yet"}

            doc_id = f"{GK_DOC_PREFIX}-{date}"

            # Fetch nuggets
            query = """
                MATCH (d:Document {documentId: $doc_id})-[:HAS_CONTENT_BLOCK]->(cb:ContentBlock)
                WHERE cb.content_type = 'gk_nugget'
            """
            params = {"doc_id": doc_id}

            if category:
                query += " AND cb.chapter_title = $category"
                params["category"] = category

            query += """
                OPTIONAL MATCH (q:Question {block_id: cb.block_id})
                WITH cb, collect(q{.question_id, .text, .options, .correct_answer, .bloom_level, .difficulty}) AS questions
                RETURN cb.block_id AS block_id, cb.section_title AS title, cb.chapter_title AS category,
                       cb.text_content AS content, cb.key_facts AS key_facts,
                       cb.why_clat_relevant AS why_clat_relevant, cb.nugget_type AS nugget_type,
                       cb.source_urls AS source_urls, questions
                ORDER BY cb.chapter_title
            """

            result = session.run(query, **params)
            nuggets = [dict(record) for record in result]

        driver.close()
        return {"success": True, "date": date, "nuggets": nuggets, "count": len(nuggets)}

    except Exception as e:
        return {"success": False, "error": str(e)}


@app.get("/gk/dates")
async def get_gk_digest_dates(limit: int = 30, user: dict = Depends(verify_token)):
    """List available GK digest dates with nugget counts."""
    try:
        from neo4j import GraphDatabase
        driver = GraphDatabase.driver(
            os.getenv("NEO4J_URI"),
            auth=(os.getenv("NEO4J_USER"), os.getenv("NEO4J_PASSWORD")),
        )

        with driver.session() as session:
            result = session.run(
                """
                MATCH (d:Document) WHERE d.documentId STARTS WITH $prefix AND d.source = 'gk-scraper-agent'
                OPTIONAL MATCH (d)-[:HAS_CONTENT_BLOCK]->(cb:ContentBlock)
                RETURN d.scrape_date AS date, d.title AS title, count(cb) AS nugget_count
                ORDER BY d.scrape_date DESC LIMIT $limit
                """,
                prefix=GK_DOC_PREFIX,
                limit=limit,
            )
            dates = [dict(record) for record in result]

        driver.close()
        return {"success": True, "dates": dates}

    except Exception as e:
        return {"success": False, "error": str(e)}


@app.get("/gk/search")
async def search_gk_content(query: str, limit: int = 10, user: dict = Depends(verify_token)):
    """Hybrid search across all GK content."""
    try:
        from retrieval import retrieve_context_with_sources
        user_id = user.get("sub")
        results = retrieve_context_with_sources(query, user_id, GK_COLLECTION_DOC_ID, k=limit)
        return {"success": True, "results": results}
    except Exception as e:
        return {"success": False, "error": str(e)}


@app.get("/gk/curriculum")
async def get_gk_curriculum(user: dict = Depends(verify_token)):
    """Get curriculum progress: domains, covered/total per domain."""
    try:
        from neo4j import GraphDatabase
        driver = GraphDatabase.driver(
            os.getenv("NEO4J_URI"),
            auth=(os.getenv("NEO4J_USER"), os.getenv("NEO4J_PASSWORD")),
        )

        with driver.session() as session:
            result = session.run(
                """
                MATCH (c:GKCurriculum {id: $cid})-[:HAS_DOMAIN]->(d:GKDomain)-[:HAS_SUBTOPIC]->(st:GKSubtopic)
                WITH d.name AS domain, d.subtopic_count AS total,
                     collect(st{.name, .covered, .last_covered_date, .difficulty, .priority, .nugget_count}) AS subtopics,
                     sum(CASE WHEN st.covered THEN 1 ELSE 0 END) AS covered
                RETURN domain, total, covered, subtopics
                ORDER BY domain
                """,
                cid=GK_CURRICULUM_ID,
            )
            domains = [dict(record) for record in result]

        driver.close()
        total_covered = sum(d["covered"] for d in domains)
        total_all = sum(d["total"] for d in domains)
        return {
            "success": True,
            "curriculum_id": GK_CURRICULUM_ID,
            "total_covered": total_covered,
            "total_subtopics": total_all,
            "progress_pct": round(total_covered / max(total_all, 1) * 100, 1),
            "domains": domains,
        }

    except Exception as e:
        return {"success": False, "error": str(e)}


@app.get("/gk/stories")
async def get_gk_stories(status: str = "active", limit: int = 20, user: dict = Depends(verify_token)):
    """Get active story arcs with update timeline."""
    try:
        from neo4j import GraphDatabase
        driver = GraphDatabase.driver(
            os.getenv("NEO4J_URI"),
            auth=(os.getenv("NEO4J_USER"), os.getenv("NEO4J_PASSWORD")),
        )

        with driver.session() as session:
            result = session.run(
                """
                MATCH (s:GKStory {status: $status})
                RETURN s.story_id AS story_id, s.title AS title, s.category AS category,
                       s.first_seen_date AS first_seen, s.last_updated_date AS last_updated,
                       s.update_count AS updates, s.summary AS summary, s.keywords AS keywords
                ORDER BY s.last_updated_date DESC LIMIT $limit
                """,
                status=status,
                limit=limit,
            )
            stories = [dict(record) for record in result]

        driver.close()
        return {"success": True, "stories": stories, "count": len(stories)}

    except Exception as e:
        return {"success": False, "error": str(e)}


@app.get("/gk/stories/{story_id}")
async def get_gk_story_detail(story_id: str, user: dict = Depends(verify_token)):
    """Get a single story with all linked nuggets."""
    try:
        from neo4j import GraphDatabase
        driver = GraphDatabase.driver(
            os.getenv("NEO4J_URI"),
            auth=(os.getenv("NEO4J_USER"), os.getenv("NEO4J_PASSWORD")),
        )

        with driver.session() as session:
            # Get story details
            story_result = session.run(
                """
                MATCH (s:GKStory {story_id: $sid})
                RETURN s{.*} AS story
                """,
                sid=story_id,
            )
            story_record = story_result.single()
            if not story_record:
                return {"success": False, "error": "Story not found"}

            story = dict(story_record["story"])
            # Remove embedding from response
            story.pop("embedding", None)

            # Get related stories
            related_result = session.run(
                """
                MATCH (s:GKStory {story_id: $sid})-[:RELATED_TO]-(r:GKStory)
                RETURN r.story_id AS story_id, r.title AS title, r.category AS category
                """,
                sid=story_id,
            )
            story["related_stories"] = [dict(r) for r in related_result]

        driver.close()
        return {"success": True, "story": story}

    except Exception as e:
        return {"success": False, "error": str(e)}


@app.post("/admin/trigger-gk-scrape")
async def trigger_gk_scrape(
    date: str = None,
    user: dict = Depends(verify_token),
):
    """Manually trigger the GK scraper. Admin only."""
    admin_id = os.getenv("ADMIN_USER_ID")
    user_id = user.get("sub")
    if admin_id and user_id != admin_id:
        return {"success": False, "error": "Admin access required"}

    try:
        from tasks.gk_scraper import run_daily_gk_scrape
        task = run_daily_gk_scrape.delay(date)
        return {"success": True, "task_id": task.id, "date": date or "today"}
    except Exception as e:
        return {"success": False, "error": str(e)}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
    