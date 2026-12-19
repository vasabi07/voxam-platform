"""Shared clients and config for ingestion: OpenAI embeddings, Gemini, Neo4j, R2."""
from dotenv import load_dotenv
from typing import List, Optional
from openai import OpenAI
from neo4j import GraphDatabase
import os

load_dotenv()


# OpenAI client for embeddings
openai_client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

# Embedding models
EMBED_MODEL_SMALL = "text-embedding-3-small"  # 1536 dims
EMBED_MODEL_LARGE = "text-embedding-3-large"  # 3072 dims (optional)

# Chunking parameters (optimized for educational content)
# Smaller chunks = better embedding precision, better RAG retrieval
CHUNK_MAX_CHARS = 4000           # Was 8000 - reduced for better precision
CHUNK_COMBINE_UNDER = 1500       # Was 3000 - don't over-combine small sections
CHUNK_NEW_AFTER = 3500           # Was 6000 - break earlier for better boundaries
CHUNK_OVERLAP = 500              # Was 200 - better context preservation at boundaries

# Neo4j credentials
NEO4J_URI = os.getenv("NEO4J_URI")
NEO4J_USER = os.getenv("NEO4J_USER")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD")

# Groq API for fast inference (5x faster than Cerebras)
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"

# Legacy API keys (fallback only)
DEEPINFRA_API_KEY = os.getenv("DEEPINFRA_API_KEY")
DEEPINFRA_URL = "https://api.deepinfra.com/v1/openai/chat/completions"
CEREBRAS_API_KEY = os.getenv("CEREBRAS_API_KEY")
CEREBRAS_URL = "https://api.cerebras.ai/v1/chat/completions"

# Google API for Gemini (vision: OCR, image classification, image captioning).
# Accept either GOOGLE_API_KEY or GEMINI_API_KEY env var name — different .env
# entries have used both.
GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")

# Vision model used for OCR + image classification + image captioning. The
# raw httpx ?key=... auth path stopped working on :generateContent in 2026
# ("Method doesn't allow unregistered callers"), so calls go through the
# official google-genai SDK (the `google-genai` dependency; the older
# `google.generativeai` package is not installed).
GEMINI_VISION_MODEL = os.getenv("GEMINI_VISION_MODEL", "gemini-2.5-flash")

_GEMINI_CLIENT = None


class _GeminiModel:
    """Keeps the old `model.generate_content([prompt, image])` call shape
    used below, backed by a shared google-genai client."""

    def __init__(self, client, model_name: str):
        self._client = client
        self._model_name = model_name

    def generate_content(self, contents):
        return self._client.models.generate_content(model=self._model_name, contents=contents)


def _get_gemini_model(model_name: str = None):
    """Return a Gemini model wrapper with `generate_content(contents)`.
    Raises ValueError if GOOGLE_API_KEY is missing."""
    global _GEMINI_CLIENT
    if not GOOGLE_API_KEY:
        raise ValueError("GOOGLE_API_KEY not set")
    if _GEMINI_CLIENT is None:
        from google import genai
        _GEMINI_CLIENT = genai.Client(api_key=GOOGLE_API_KEY)
    return _GeminiModel(_GEMINI_CLIENT, model_name or GEMINI_VISION_MODEL)


def embed_text(text: str, model: str = EMBED_MODEL_SMALL) -> List[float]:
    """
    Generate embeddings for text using OpenAI.
    Truncates long text to stay within token limits.
    """
    # Rough guardrail: ~8000 chars ≈ 2000 tokens (safe for text-embedding-3)
    # text = text[:8000]
    try:
        response = openai_client.embeddings.create(
            model=model,
            input=text
        )
        return response.data[0].embedding
    except Exception as e:
        print(f"❌ Failed to generate embedding: {e}")
        return []

_NEO4J_DRIVER = None  # Module-level singleton — Neo4j drivers are
# thread-safe and manage their own connection pool. Recreating on every call
# costs ~500-1000ms (TLS + health check) per retrieval, multiplied across
# every chat turn. Initialize once per process.


def _direct_uri_for(routing_uri: str, auth) -> Optional[str]:
    """The address to connect to directly when the routing table has only one server, else None.

    Aura hands out routing tables with a 10 second life. A single instance lists the same one address for the
    write, read and route roles, so routing buys nothing, but the driver still refreshes the table every 10 s over
    a brand-new TLS connection (about 0.8 s) on whichever query happens to come first after it expires, which is
    most chat turns (they are more than 10 s apart). Connecting straight to that one address with bolt+s skips the
    refresh. Measured with 12 s between queries: median 82 ms direct against 272 ms through routing.
    Off by default (NEO4J_DIRECT=1 turns it on) until it is measured on the real search queries; it was fast on a
    small query but the first real-search test was slower. Falls back to routing on any doubt."""
    if os.getenv("NEO4J_DIRECT", "0") != "1" or not (routing_uri or "").startswith("neo4j+s://"):
        return None
    probe = None
    try:
        probe = GraphDatabase.driver(routing_uri, auth=auth)
        with probe.session() as session:
            rows = session.run("CALL dbms.routing.getRoutingTable({}, null)").data()
        addresses = {a for server in rows[0]["servers"] for a in server["addresses"]}
        return "bolt+s://" + next(iter(addresses)) if len(addresses) == 1 else None
    except Exception as e:
        print(f"⚠️ Could not read the routing table, using routing: {e}")
        return None
    finally:
        if probe is not None:
            probe.close()


def get_neo4j_driver():
    """Get Neo4j database driver (cached singleton)."""
    global _NEO4J_DRIVER
    if _NEO4J_DRIVER is not None:
        return _NEO4J_DRIVER
    if not all([NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD]):
        raise ValueError("Missing Neo4j credentials in .env: NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD")
    auth = (NEO4J_USER, NEO4J_PASSWORD)
    try:
        direct = _direct_uri_for(NEO4J_URI, auth)
        driver = None
        if direct:
            try:
                driver = GraphDatabase.driver(direct, auth=auth)
                with driver.session() as session:
                    session.run("RETURN 1").consume()
                print("✅ Connected to Neo4j directly (no routing refresh)")
            except Exception as e:
                print(f"⚠️ Direct connection failed, using routing: {e}")
                if driver is not None:
                    driver.close()
                driver = None
        if driver is None:
            driver = GraphDatabase.driver(NEO4J_URI, auth=auth)
            # One-time connection sanity check on the very first call.
            with driver.session() as session:
                session.run("RETURN 1")
            print("✅ Connected to Neo4j (singleton)")
        _NEO4J_DRIVER = driver
        return driver
    except Exception as e:
        print(f"❌ Cannot connect to Neo4j: {e}")
        raise e


def reset_neo4j_driver() -> None:
    """Drop the cached driver so the next call reconnects (and re-reads the address). Used after a connection error."""
    global _NEO4J_DRIVER
    driver, _NEO4J_DRIVER = _NEO4J_DRIVER, None
    if driver is not None:
        try:
            driver.close()
        except Exception:
            pass


"""
1.get the query
2. use unstructured.partition.pdf to extract content from the PDF
3. split text, images and tables
4. for each chunk create questions (must create a class to use structured output) and put all questions in a list
5. for each list item, create cyphers in neo4j graphdb 
6. for the actual chunk create a summary and have embeddings put that in the db as well
connections should be like user-> document-> topics -> chunks(embeddings) -> questions

"""

# ============================================================
# R2 Storage Configuration
# ============================================================

R2_ENDPOINT = os.getenv("R2_ENDPOINT")
R2_ACCESS_KEY_ID = os.getenv("R2_ACCESS_KEY_ID")
R2_SECRET_ACCESS_KEY = os.getenv("R2_SECRET_ACCESS_KEY")
R2_BUCKET = os.getenv("R2_BUCKET")
R2_PUBLIC_URL = os.getenv("R2_PUBLIC_URL", "https://r2.voxam.dev")


def get_r2_client():
    """Get boto3 S3 client configured for Cloudflare R2."""
    import boto3
    from botocore.client import Config

    if not all([R2_ENDPOINT, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, R2_BUCKET]):
        print("⚠️  R2 credentials not fully configured")
        return None

    return boto3.client(
        's3',
        endpoint_url=R2_ENDPOINT,
        aws_access_key_id=R2_ACCESS_KEY_ID,
        aws_secret_access_key=R2_SECRET_ACCESS_KEY,
        config=Config(signature_version='s3v4'),
        region_name='auto'
    )


def upload_to_r2(image_bytes: bytes, file_key: str, content_type: str = "image/png") -> Optional[str]:
    """
    Upload image to R2 and return public URL.

    Args:
        image_bytes: Raw image data
        file_key: R2 key (e.g., "documents/{doc_id}/images/img_001.png")
        content_type: MIME type of the image

    Returns:
        Public URL or None if upload failed
    """
    r2_client = get_r2_client()

    if not r2_client:
        print(f"   📤 [MOCK] Would upload {len(image_bytes)} bytes to R2: {file_key}")
        return f"{R2_PUBLIC_URL}/{file_key}"

    try:
        r2_client.put_object(
            Bucket=R2_BUCKET,
            Key=file_key,
            Body=image_bytes,
            ContentType=content_type
        )
        url = f"{R2_PUBLIC_URL}/{file_key}"
        print(f"   📤 Uploaded to R2: {file_key}")
        return url
    except Exception as e:
        print(f"   ❌ R2 upload failed: {e}")
        return None
