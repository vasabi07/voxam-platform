"""
Instagram carousel posting via Meta Graph API.

Uploads rendered GK cards to R2 (public URLs), generates a caption,
and publishes as a carousel to the VOXAM CLAT Instagram page.

Usage:
    from services.instagram import post_to_instagram
    result = post_to_instagram("2026-04-18")
"""

from __future__ import annotations

import json
import os
import time
from glob import glob
from pathlib import Path

import httpx
from dotenv import load_dotenv

load_dotenv()

INSTAGRAM_USER_ID = os.getenv("INSTAGRAM_USER_ID")
INSTAGRAM_ACCESS_TOKEN = os.getenv("INSTAGRAM_ACCESS_TOKEN")
GRAPH_API_BASE = "https://graph.instagram.com/v22.0"

# Public R2 bucket for GK cards (separate from private user-documents bucket)
R2_PUBLIC_BUCKET = os.getenv("R2_PUBLIC_BUCKET", "voxam-clat")
R2_PUBLIC_URL = os.getenv("R2_PUBLIC_URL", "https://pub-xxx.r2.dev")

AUDIT_DIR = Path(__file__).parent.parent / "tests" / "gk_audit"
OUTPUT_DIR = Path(__file__).parent.parent.parent / "marketing" / "output"

# Carousel limit
MAX_CAROUSEL_ITEMS = 10

# LLM for caption generation (same Cerebras worker as scraper)
CEREBRAS_API_KEY = os.getenv("CEREBRAS_API_KEY")


# ---- R2 Upload ---------------------------------------------------------------


def _get_public_r2_client():
    """Get boto3 S3 client for the public R2 bucket."""
    import boto3
    from botocore.client import Config

    endpoint = os.getenv("R2_ENDPOINT")
    access_key = os.getenv("R2_ACCESS_KEY_ID")
    secret_key = os.getenv("R2_SECRET_ACCESS_KEY")

    if not all([endpoint, access_key, secret_key]):
        return None

    return boto3.client(
        "s3",
        endpoint_url=endpoint,
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key,
        config=Config(signature_version="s3v4"),
        region_name="auto",
    )


def upload_cards_to_r2(date: str) -> list[str]:
    """Upload rendered PNGs to the public R2 bucket and return public URLs."""
    card_dir = OUTPUT_DIR / date
    pngs = sorted(glob(str(card_dir / "post_*.png")))

    if not pngs:
        print(f"  No cards found in {card_dir}")
        return []

    # Cap at carousel limit
    pngs = pngs[:MAX_CAROUSEL_ITEMS]

    r2_client = _get_public_r2_client()
    if not r2_client:
        print("  R2 not configured, returning mock URLs")
        return [f"{R2_PUBLIC_URL}/gk-cards/{date}/{Path(p).name}" for p in pngs]

    urls = []
    for png_path in pngs:
        file_key = f"gk-cards/{date}/{Path(png_path).name}"
        with open(png_path, "rb") as f:
            image_bytes = f.read()

        try:
            r2_client.put_object(
                Bucket=R2_PUBLIC_BUCKET,
                Key=file_key,
                Body=image_bytes,
                ContentType="image/png",
            )
            url = f"{R2_PUBLIC_URL}/{file_key}"
            urls.append(url)
        except Exception as e:
            print(f"  R2 upload failed ({file_key}): {e}")

    print(f"  Uploaded {len(urls)}/{len(pngs)} cards to R2")
    return urls


# ---- Caption Generation ------------------------------------------------------


def generate_caption(date: str) -> str:
    """Generate an Instagram caption from the audit JSON using LLM."""
    audit_path = AUDIT_DIR / f"audit_{date}.json"
    if not audit_path.exists():
        return _fallback_caption(date, [])

    with open(audit_path) as f:
        audit = json.load(f)

    nuggets = audit.get("final_nuggets", [])
    if not nuggets:
        return _fallback_caption(date, [])

    # Build nugget summary for LLM
    nugget_lines = []
    for n in nuggets:
        ntype = "Static GK" if n.get("nugget_type") == "static_gk" else "Current Affairs"
        nugget_lines.append(f"- [{ntype}] {n.get('category', '')}: {n.get('title', '')}")

    nugget_summary = "\n".join(nugget_lines)

    prompt = f"""/no_think
Write an Instagram carousel caption for today's CLAT GK daily cards ({date}).

Cards in this carousel:
{nugget_summary}

Rules:
- Start with a hook line (1 sentence, no emojis)
- List 3-4 highlights from today's cards (short, punchy)
- End with a CTA: "Swipe through all {len(nuggets)} cards. Save for revision."
- Add 2 blank lines, then hashtags on one line
- Hashtags: #CLAT2027 #CurrentAffairs #LegalGK #DailyGK #VoxamCLAT #CLATPrep plus 2-3 topic-specific tags
- No emojis. Keep it under 300 words.
- Use hyphens, not em dashes.

Respond with ONLY the caption text, no JSON wrapping."""

    try:
        from langchain_openai import ChatOpenAI

        llm = ChatOpenAI(
            model="gpt-oss-120b",
            base_url="https://api.cerebras.ai/v1",
            api_key=CEREBRAS_API_KEY,
            temperature=0.3,
            max_tokens=1024,
        )
        resp = llm.invoke([{"role": "user", "content": prompt}])
        caption = resp.content.strip()
        if len(caption) > 100:
            return caption
    except Exception as e:
        print(f"  Caption LLM error: {e}")

    return _fallback_caption(date, nuggets)


def _fallback_caption(date: str, nuggets: list[dict]) -> str:
    """Template caption when LLM is unavailable."""
    lines = [f"CLAT GK Daily - {date}", ""]

    if nuggets:
        lines.append("Today's cards cover:")
        for n in nuggets[:6]:
            lines.append(f"- {n.get('title', '')}")
        lines.append("")
        lines.append(f"Swipe through all {len(nuggets)} cards. Save for revision.")
    else:
        lines.append("Swipe through today's current affairs and static GK cards.")

    lines.append("")
    lines.append("")
    lines.append("#CLAT2027 #CurrentAffairs #LegalGK #DailyGK #VoxamCLAT #CLATPrep")

    return "\n".join(lines)


# ---- Meta Graph API -----------------------------------------------------------


def _graph_post(endpoint: str, data: dict) -> dict:
    """POST to Meta Graph API with error handling."""
    data["access_token"] = INSTAGRAM_ACCESS_TOKEN
    resp = httpx.post(f"{GRAPH_API_BASE}/{endpoint}", data=data, timeout=30)
    result = resp.json()
    if "error" in result:
        raise Exception(f"Graph API error: {result['error'].get('message', result['error'])}")
    return result


def _graph_get(endpoint: str, params: dict | None = None) -> dict:
    """GET from Meta Graph API."""
    params = params or {}
    params["access_token"] = INSTAGRAM_ACCESS_TOKEN
    resp = httpx.get(f"{GRAPH_API_BASE}/{endpoint}", params=params, timeout=30)
    return resp.json()


def create_carousel(image_urls: list[str], caption: str) -> str:
    """
    Create and publish an Instagram carousel post.

    Steps:
    1. Create individual media containers for each image
    2. Create carousel container with children
    3. Wait for processing
    4. Publish

    Returns the published media ID.
    """
    if not INSTAGRAM_USER_ID or not INSTAGRAM_ACCESS_TOKEN:
        raise Exception("INSTAGRAM_USER_ID and INSTAGRAM_ACCESS_TOKEN must be set")

    if not image_urls:
        raise Exception("No image URLs provided")

    if len(image_urls) < 2:
        raise Exception("Carousel requires at least 2 images")

    ig_id = INSTAGRAM_USER_ID

    # Step 1: Create item containers
    item_ids = []
    for i, url in enumerate(image_urls):
        result = _graph_post(f"{ig_id}/media", {
            "image_url": url,
            "is_carousel_item": "true",
        })
        container_id = result.get("id")
        if not container_id:
            print(f"  Failed to create container for image {i + 1}: {result}")
            continue
        item_ids.append(container_id)
        print(f"  Container {i + 1}/{len(image_urls)}: {container_id}")

    if len(item_ids) < 2:
        raise Exception(f"Need at least 2 containers, got {len(item_ids)}")

    # Step 2: Create carousel container
    carousel_result = _graph_post(f"{ig_id}/media", {
        "media_type": "CAROUSEL",
        "caption": caption,
        "children": ",".join(item_ids),
    })
    carousel_id = carousel_result.get("id")
    if not carousel_id:
        raise Exception(f"Failed to create carousel: {carousel_result}")

    print(f"  Carousel container: {carousel_id}")

    # Step 3: Poll until ready
    for attempt in range(30):
        status_result = _graph_get(carousel_id, {"fields": "status_code"})
        status = status_result.get("status_code", "")
        if status == "FINISHED":
            break
        if status == "ERROR":
            raise Exception(f"Carousel processing failed: {status_result}")
        time.sleep(2)
    else:
        raise Exception("Carousel processing timed out (60s)")

    # Step 4: Publish
    publish_result = _graph_post(f"{ig_id}/media_publish", {
        "creation_id": carousel_id,
    })
    media_id = publish_result.get("id")
    if not media_id:
        raise Exception(f"Publish failed: {publish_result}")

    print(f"  Published: {media_id}")
    return media_id


# ---- Orchestrator -------------------------------------------------------------


def post_to_instagram(date: str, image_urls: list[str] | None = None) -> dict:
    """
    Generate caption and post carousel to Instagram.

    If image_urls provided (from renderer service), uses those directly.
    Otherwise falls back to uploading cards from local disk to R2.

    Returns dict with media_id, card_count, or error.
    """
    print(f"\n  Instagram: posting cards for {date}")

    # Check credentials
    if not INSTAGRAM_USER_ID or not INSTAGRAM_ACCESS_TOKEN:
        print("  Instagram credentials not configured, skipping post")
        return {"status": "skipped", "reason": "no_credentials"}

    # Use provided URLs or fall back to local upload
    if not image_urls:
        image_urls = upload_cards_to_r2(date)
    if len(image_urls) < 2:
        print(f"  Need at least 2 cards for carousel, got {len(image_urls)}")
        return {"status": "skipped", "reason": "insufficient_cards", "card_count": len(image_urls)}

    # Generate caption
    caption = generate_caption(date)
    print(f"  Caption: {caption[:80]}...")

    # Post carousel
    try:
        media_id = create_carousel(image_urls, caption)
        return {
            "status": "posted",
            "media_id": media_id,
            "card_count": len(image_urls),
        }
    except Exception as e:
        print(f"  Instagram post failed: {e}")
        return {"status": "failed", "error": str(e)}
