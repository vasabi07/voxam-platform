"""CLAT GK / current affairs feed and card images."""
import os
import re

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response

from security import verify_token

router = APIRouter(tags=["gk"])


_GK_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_GK_FILE_RE = re.compile(r"^post_\d{2}\.(png|jpg|jpeg)$")

@router.api_route("/gk-cards/{date}/{filename}", methods=["GET", "HEAD"])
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


# ============================================================
# GK / Current Affairs Endpoints
# ============================================================

GK_DOC_PREFIX = "clat-gk-daily"
GK_COLLECTION_DOC_ID = "clat-gk-collection"
GK_CURRICULUM_ID = "clat-gk-2027"


@router.get("/gk/daily")
def get_daily_gk_nuggets(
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
                from redis import Redis
                r = Redis.from_url(os.getenv("REDIS_URI", "redis://localhost:6379/0"))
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
                ORDER BY cb.chunk_index, cb.chapter_title
            """

            result = session.run(query, **params)
            nuggets = [dict(record) for record in result]

            # Attach pre-rendered card image URLs (Remotion → R2). The renderer numbers cards in
            # the order the scraper persisted the nuggets (chunk_index), so order by that.
            for i, nugget in enumerate(nuggets):
                idx = str(i + 1).zfill(2)
                nugget["card_url"] = f"/gk-cards/{date}/post_{idx}.png"

        driver.close()
        return {"success": True, "date": date, "nuggets": nuggets, "count": len(nuggets)}

    except Exception as e:
        return {"success": False, "error": str(e)}


@router.get("/gk/dates")
def get_gk_digest_dates(limit: int = 30, user: dict = Depends(verify_token)):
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


@router.get("/gk/search")
def search_gk_content(query: str, limit: int = 10, user: dict = Depends(verify_token)):
    """Hybrid search across all GK content."""
    try:
        from retrieval import retrieve_context_with_sources
        user_id = user.get("sub")
        results = retrieve_context_with_sources(query, user_id, GK_COLLECTION_DOC_ID, k=limit)
        return {"success": True, "results": results}
    except Exception as e:
        return {"success": False, "error": str(e)}


@router.get("/gk/curriculum")
def get_gk_curriculum(user: dict = Depends(verify_token)):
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


@router.get("/gk/stories")
def get_gk_stories(status: str = "active", limit: int = 20, user: dict = Depends(verify_token)):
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


@router.get("/gk/stories/{story_id}")
def get_gk_story_detail(story_id: str, user: dict = Depends(verify_token)):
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


@router.post("/admin/trigger-gk-scrape")
def trigger_gk_scrape(
    date: str = None,
    user: dict = Depends(verify_token),
):
    """Manually trigger the GK scraper. Admin only."""
    # Fail closed: with ADMIN_USER_ID unset, nobody is admin. (It used to be
    # `if admin_id and ...`, which let every signed-in user trigger the
    # paid scrape whenever the variable was missing.)
    admin_id = os.getenv("ADMIN_USER_ID")
    user_id = user.get("sub")
    if not admin_id or user_id != admin_id:
        raise HTTPException(status_code=403, detail="Admin access required")

    try:
        from tasks.gk_scraper import run_daily_gk_scrape
        task = run_daily_gk_scrape.delay(date)
        return {"success": True, "task_id": task.id, "date": date or "today"}
    except Exception as e:
        return {"success": False, "error": str(e)}
