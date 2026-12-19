"""Uploads, document lifecycle, ingestion and credits."""
import os
from typing import Optional

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from security import verify_token
from routers.common import (
    IS_PROD,
)

router = APIRouter(tags=["documents"])


class PresignRequest(BaseModel):
    filename: str
    content_type: str


class IngestRequest(BaseModel):
    file_key: str
    document_id: str  # Add document_id from frontend
    page_count: int = 0  # Page count from frontend (pdf.js extraction)


# ============================================================
# R2 UPLOAD ENDPOINTS
# ============================================================

@router.post("/upload/presign")
def get_presigned_upload_url(request_data: PresignRequest, user: dict = Depends(verify_token)):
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


@router.delete("/documents/{document_id}")
def delete_document(document_id: str, user: dict = Depends(verify_token)):
    """
    Delete a document and clean up associated data from Neo4j and R2.
    Postgres deletion is handled by the Next.js server action.
    Requires authentication AND ownership of the document.
    """
    import boto3
    from botocore.client import Config
    from neo4j import GraphDatabase
    from supabase import create_client

    user_id = user.get("sub")

    # SECURITY: Verify the caller owns the document. Without this, any
    # authenticated user can wipe any other user's Neo4j content + R2 images.
    try:
        sb = create_client(os.getenv("NEXT_PUBLIC_SUPABASE_URL"), os.getenv("SUPABASE_SERVICE_ROLE_KEY"))
        owner_res = sb.table("Document").select("userId").eq("id", document_id).execute()
        if not owner_res.data:
            return JSONResponse(status_code=404, content={"error": "Document not found"})
        if owner_res.data[0].get("userId") != user_id:
            return JSONResponse(status_code=403, content={"error": "Unauthorized"})
    except Exception as e:
        print(f"❌ Ownership check failed: {e}")
        return JSONResponse(status_code=500, content={"error": "Ownership verification failed"})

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
                # Defense-in-depth: scope Neo4j delete by UPLOADED edge so even if
                # the Postgres ownership check is somehow stale, we don't wipe a
                # document the caller doesn't own at the graph layer.
                result = session.run("""
                    MATCH (u:User {id: $user_id})-[:UPLOADED]->(d:Document {documentId: $doc_id})
                    OPTIONAL MATCH (d)-[:HAS_CONTENT_BLOCK]->(cb:ContentBlock)
                    OPTIONAL MATCH (cb)-[:HAS_QUESTIONS]->(qs)
                    OPTIONAL MATCH (cb)-[:TEACHES]->(c:Concept {doc_id: $doc_id})
                    OPTIONAL MATCH (q:Question {doc_id: $doc_id})
                    OPTIONAL MATCH (d)-[:HAS_CHAPTER]->(ch:Chapter)
                    OPTIONAL MATCH (ch)-[:HAS_SECTION]->(s:Section)
                    DETACH DELETE qs, q, c, s, ch, cb, d
                    RETURN count(d) as deleted_docs
                """, doc_id=document_id, user_id=user_id)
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


@router.get("/documents/{document_id}/url")
def get_document_url(document_id: str, user: dict = Depends(verify_token)):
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


@router.post("/documents/{document_id}/retry")
def retry_document_ingestion(document_id: str, user: dict = Depends(verify_token)):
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

@router.get("/system-documents")
def list_system_documents(user: dict = Depends(verify_token)):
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

@router.get("/credits")
def get_credits(user: dict = Depends(verify_token)):
    """
    Get user's current credit balance.
    Returns voice minutes, chat messages, and pages - each with used, limit, and remaining.
    `planState` is "paid" if the user has any SUCCESS Transaction for product=WORKSPACE,
    else "trial". Drives upsell-vs-restock copy on the chat exhaustion modal.
    """
    from credits import get_user_credits, get_supabase_client

    user_id = user.get("sub")
    credits = get_user_credits(user_id)

    if not credits:
        return {"error": "User not found"}

    sb = get_supabase_client()
    tx = (
        sb.table("Transaction")
        .select("id")
        .eq("userId", user_id)
        .eq("product", "WORKSPACE")
        .eq("status", "SUCCESS")
        .limit(1)
        .execute()
    )
    plan_state = "paid" if tx.data else "trial"

    return {
        "success": True,
        "credits": credits,
        "planState": plan_state,
    }


@router.post("/ingest")
def ingest(request_data: IngestRequest, user: dict = Depends(verify_token)):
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

    # Verify caller owns the document AND the file_key matches what's on the row.
    # Without this, a malicious user could submit another user's document_id, and
    # the celery worker would do MERGE (User {id: their_id})-[:UPLOADED]->(Document {id: doc_a}),
    # forging an UPLOADED edge that grants retrieval access to user A's content.
    from supabase import create_client
    sb = create_client(os.getenv("NEXT_PUBLIC_SUPABASE_URL"), os.getenv("SUPABASE_SERVICE_ROLE_KEY"))
    doc_res = sb.table("Document").select("userId, fileKey").eq("id", document_id).execute()
    if not doc_res.data:
        return {"error": "Document not found"}
    doc_row = doc_res.data[0]
    if doc_row.get("userId") != user_id:
        return {"error": "Unauthorized"}
    if doc_row.get("fileKey") != file_key:
        # The file_key column is set by the BFF when the document row is created.
        # If the request body's file_key disagrees, treat as forged.
        return {"error": "file_key does not match document"}

    # Queue the task
    task = ingest_document.delay(document_id, user_id, file_key)
    
    return {
        "success": True,
        "task_id": task.id,
        "document_id": document_id,
        "status": "queued",
        "message": "Ingestion started. Poll /task/{task_id}/status for progress."
    }


@router.get("/task/{task_id}/status")
def get_task_status(task_id: str, user: dict = Depends(verify_token)):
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


async def ingest_local(request_data: IngestLocalRequest):
    """
    Ingest a local file synchronously (for testing).
    Bypasses R2 and Celery for quick local testing.

    Route registration is gated on `IS_PROD` below — in production this
    function exists but is never reachable via HTTP.
    """
    import time
    from pathlib import Path

    file_path = request_data.file_path
    document_id = request_data.document_id
    user_id = request_data.user_id
    title = request_data.title or Path(file_path).stem
    
    print(f"\n{'='*60}")
    print("📄 Starting local ingestion")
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
            from datetime import datetime, timezone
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
            print("✅ Document status updated to READY")
        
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


# Dev-only: register /ingest-local only when not in production. The endpoint
# trusts `user_id` from the request body and has no auth — fine for local
# testing, dangerous if exposed.
if not IS_PROD:
    router.post("/ingest-local")(ingest_local)
