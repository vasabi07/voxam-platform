"""Config and helpers shared by more than one router."""
import asyncio
import os

from dotenv import load_dotenv
from livekit import api

load_dotenv()

LIVEKIT_URL = os.getenv("LIVEKIT_URL")
LIVEKIT_API_KEY = os.getenv("LIVEKIT_API_KEY")
LIVEKIT_API_SECRET = os.getenv("LIVEKIT_API_SECRET")

CORS_ORIGINS = os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",")
# Single signal for "this is a real prod deploy": the frontend won't work
# without an https CORS origin, so this is reliable.
IS_PROD = CORS_ORIGINS[0].startswith("https://")

# Hold references to background tasks so GC doesn't destroy them
_background_tasks: set = set()


def keep_task(task: asyncio.Task) -> None:
    """Keep a fire-and-forget task alive until it finishes."""
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)


def sign_image_keys(image_keys: list, expires_in: int = 4 * 60 * 60) -> dict:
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
