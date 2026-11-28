"""
Celery task for the CLAT GK daily scraper agent.

Triggered by:
  - Celery Beat at 4:00 AM IST daily
  - Manual trigger via /admin/trigger-gk-scrape endpoint
"""

import json
import os
import traceback
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import redis
from celery import shared_task
from dotenv import load_dotenv

load_dotenv()

REDIS_URI = os.getenv("REDIS_URI", "redis://localhost:6379/0")


def _update_progress(task_id: str, status: str, progress: int, details: str = ""):
    """Update task progress in Redis (matches tasks/ingestion.py pattern)."""
    try:
        r = redis.from_url(REDIS_URI)
        r.hset(f"task:{task_id}", mapping={
            "status": status,
            "progress": str(progress),
            "details": details,
            "updated_at": datetime.utcnow().isoformat(),
        })
        r.expire(f"task:{task_id}", 86400)  # 24h TTL
    except Exception:
        pass


@shared_task(
    name="tasks.gk_scraper.run_daily_gk_scrape",
    bind=True,
    max_retries=2,
    default_retry_delay=300,
    soft_time_limit=1500,
    time_limit=1800,
)
def run_daily_gk_scrape(self, scrape_date: str | None = None):
    """Run the daily GK scraper agent."""
    if not scrape_date:
        # The digest is dated by the Indian calendar day. At 04:00 IST the UTC date is still yesterday.
        scrape_date = datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%Y-%m-%d")

    task_id = self.request.id or "manual"
    _update_progress(task_id, "started", 0, f"Starting GK scrape for {scrape_date}")

    try:
        _update_progress(task_id, "running", 10, "Loading history from Neo4j")

        from agents.gk_scraper_agent import run_gk_scraper
        result = run_gk_scraper(scrape_date)

        if result is None:
            _update_progress(task_id, "completed", 100, f"Already ran for {scrape_date} (idempotent)")
            return {"status": "skipped", "date": scrape_date, "reason": "already_exists"}

        persisted = result.get("persisted_count", 0)
        errors = result.get("errors", [])

        # Render cards + upload to R2 via renderer service
        _update_progress(task_id, "running", 70, "Rendering cards")
        render_result = _render_and_upload(scrape_date)
        image_urls = render_result.get("urls", [])
        if render_result.get("error"):
            errors.append(f"Render: {render_result['error']}")

        # Post carousel to Instagram
        _update_progress(task_id, "running", 85, "Posting to Instagram")
        ig_result = _post_to_instagram(scrape_date, image_urls)
        if ig_result.get("error"):
            errors.append(f"Instagram: {ig_result['error']}")

        _update_progress(task_id, "completed", 100, f"Persisted {persisted} nuggets, IG: {ig_result.get('status', 'unknown')}")

        return {
            "status": "completed",
            "date": scrape_date,
            "persisted_count": persisted,
            "doc_id": result.get("doc_id", ""),
            "instagram": ig_result,
            "errors": errors,
        }

    except self.MaxRetriesExceededError:
        _update_progress(task_id, "failed", 0, "Max retries exceeded")
        raise

    except Exception as e:
        _update_progress(task_id, "failed", 0, str(e)[:500])
        print(f"GK scraper failed: {e}\n{traceback.format_exc()}")
        raise self.retry(exc=e)


RENDERER_URL = os.getenv("RENDERER_URL", "http://localhost:3100")


def _render_and_upload(scrape_date: str) -> dict:
    """Call renderer service to render cards and upload to R2."""
    try:
        resp = httpx.post(
            f"{RENDERER_URL}/render",
            json={"date": scrape_date},
            timeout=300,
        )
        result = resp.json()
        if resp.status_code != 200:
            return {"error": result.get("error", f"HTTP {resp.status_code}")}
        print(f"Renderer: {result.get('card_count', 0)} cards rendered and uploaded")
        return result
    except Exception as e:
        return {"error": str(e)}


def _post_to_instagram(scrape_date: str, image_urls: list[str] | None = None) -> dict:
    """Post rendered cards to Instagram. Non-fatal if it fails."""
    try:
        from services.instagram import post_to_instagram
        return post_to_instagram(scrape_date, image_urls=image_urls)
    except Exception as e:
        print(f"Instagram posting error: {e}")
        return {"status": "failed", "error": str(e)}
