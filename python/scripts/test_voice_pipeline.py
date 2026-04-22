"""
Voice Pipeline Test Script
==========================
Bypasses the full UI flow (auth, credits, Supabase) and directly:
1. Stores a mock QP in Redis
2. Creates a LiveKit room + tokens
3. Spawns the exam agent (uses AsyncRedisSaver natively)
4. Prints a join URL for LiveKit Playground

Usage:
    cd python
    source .venv/bin/activate
    python scripts/test_voice_pipeline.py
"""

import asyncio
import os
import sys
import json

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv
load_dotenv()

from redis import Redis
from livekit import api


# ── Config ──────────────────────────────────────────────────────────────
TEST_QP_ID = "test-voice-pipeline"
TEST_THREAD_ID = "test-user:test-doc"
TEST_SESSION_ID = None   # None skips credit monitor
TEST_USER_ID = None      # None skips credit monitor
TEST_MODE = "exam"  # strict exam mode
TEST_LANGUAGE = "en-IN"  # Sarvam TTS (amelia) + Deepgram STT
TEST_REGION = "global"

LIVEKIT_URL = os.getenv("LIVEKIT_URL")
LIVEKIT_API_KEY = os.getenv("LIVEKIT_API_KEY")
LIVEKIT_API_SECRET = os.getenv("LIVEKIT_API_SECRET")

# ── Mock Question Paper ─────────────────────────────────────────────────
MOCK_QUESTIONS = [
    {
        "text": "What is photosynthesis and why is it important for life on Earth?",
        "question_type": "long_answer",
        "options": [],
        "context": "Biology - Plant Processes",
        "expected_time": 3,
        "difficulty": "basic",
        "bloom_level": "understand",
        "correct_answer": "Photosynthesis is the process by which green plants convert sunlight, water, and carbon dioxide into glucose and oxygen. It is important because it produces oxygen for respiration and forms the base of most food chains.",
        "key_points": ["converts sunlight to glucose", "produces oxygen", "base of food chains"],
        "image_url": None,
        "image_description": None,
    },
    {
        "text": "Which of the following is NOT a greenhouse gas?",
        "question_type": "mcq",
        "options": ["Carbon Dioxide", "Methane", "Nitrogen", "Nitrous Oxide"],
        "context": "Environmental Science",
        "expected_time": 2,
        "difficulty": "basic",
        "bloom_level": "remember",
        "correct_answer": "Nitrogen",
        "key_points": ["Nitrogen makes up 78% of atmosphere", "not a greenhouse gas"],
        "image_url": None,
        "image_description": None,
    },
    {
        "text": "Explain the difference between speed and velocity with an example.",
        "question_type": "long_answer",
        "options": [],
        "context": "Physics - Motion",
        "expected_time": 3,
        "difficulty": "moderate",
        "bloom_level": "understand",
        "correct_answer": "Speed is a scalar quantity that measures how fast an object moves, while velocity is a vector quantity that includes both speed and direction. For example, a car traveling at 60 km/h has a speed of 60 km/h, but its velocity would be 60 km/h north.",
        "key_points": ["speed is scalar", "velocity is vector (speed + direction)", "example with direction"],
        "image_url": None,
        "image_description": None,
    },
]

MOCK_DURATION = 10  # minutes


def store_mock_qp():
    """Store mock question paper in Redis and flush stale checkpoints."""
    r = Redis.from_url("redis://localhost:6379", decode_responses=True)

    # Flush stale checkpoint for test thread so we always start fresh
    flushed = 0
    for key in r.keys(f"*{TEST_THREAD_ID}*"):
        r.delete(key)
        flushed += 1
    if flushed:
        print(f"Flushed {flushed} stale checkpoint keys for thread: {TEST_THREAD_ID}")

    # Store questions as Redis JSON
    r.json().set(f"qp:{TEST_QP_ID}:questions", "$", MOCK_QUESTIONS)
    r.expire(f"qp:{TEST_QP_ID}:questions", 4 * 60 * 60)

    # Store duration
    r.set(f"qp:{TEST_QP_ID}:duration", str(MOCK_DURATION))
    r.expire(f"qp:{TEST_QP_ID}:duration", 4 * 60 * 60)

    # Verify
    stored = r.json().get(f"qp:{TEST_QP_ID}:questions")
    print(f"Stored {len(stored)} questions in Redis (qp:{TEST_QP_ID}:questions)")
    print(f"Duration: {MOCK_DURATION} minutes")
    return r


def create_tokens(room_name: str):
    """Create LiveKit tokens for agent and student."""
    agent_token = (
        api.AccessToken(LIVEKIT_API_KEY, LIVEKIT_API_SECRET)
        .with_identity("exam-agent")
        .with_grants(
            api.VideoGrants(
                room=room_name,
                room_join=True,
                can_publish=True,
                can_subscribe=True,
            )
        )
    ).to_jwt()

    student_token = (
        api.AccessToken(LIVEKIT_API_KEY, LIVEKIT_API_SECRET)
        .with_identity("test-student")
        .with_grants(
            api.VideoGrants(
                room=room_name,
                room_join=True,
                can_publish=True,
                can_subscribe=True,
            )
        )
    ).to_jwt()

    return agent_token, student_token


async def run():
    print("=" * 60)
    print("VOXAM Voice Pipeline Test")
    print("=" * 60)

    # Step 1: Store mock QP
    print("\n[1/4] Storing mock QP in Redis...")
    store_mock_qp()

    # Step 2: Create room name
    room_name = f"exam-test-{os.urandom(4).hex()}"
    print(f"\n[2/4] Room: {room_name}")

    # Step 3: Create tokens
    print("\n[3/4] Creating LiveKit tokens...")
    agent_token, student_token = create_tokens(room_name)

    # Step 4: Print join instructions BEFORE starting agent
    print(f"\n{'=' * 60}")
    print("JOIN THE EXAM")
    print(f"{'=' * 60}")
    print(f"\nLiveKit URL: {LIVEKIT_URL}")
    print(f"Room: {room_name}")
    print(f"\nLiveKit Playground:")
    print(f"  1. Go to: https://agents-playground.livekit.io")
    print(f"  2. Click 'Connect' (gear icon)")
    print(f"  3. Enter:")
    print(f"     URL: {LIVEKIT_URL}")
    print(f"     Token: {student_token}")
    print(f"\nQuestions: {len(MOCK_QUESTIONS)} ({TEST_MODE} mode)")
    print(f"Language: {TEST_LANGUAGE}")
    print(f"{'=' * 60}")

    # Step 5: Start the exam agent
    print("\n[4/4] Starting exam agent (Ctrl+C to stop)...\n")

    from agents.realtime_exam import main as start_exam_agent

    await start_exam_agent(
        room_name=room_name,
        token=agent_token,
        qp_id=TEST_QP_ID,
        thread_id=TEST_THREAD_ID,
        region=TEST_REGION,
        session_id=TEST_SESSION_ID,
        user_id=TEST_USER_ID,
        language=TEST_LANGUAGE,
    )


def print_latency_summary():
    """Print pipeline latency summary from collected metrics."""
    try:
        from agents.realtime_exam import get_pipeline_metrics
        metrics = get_pipeline_metrics()
        if not metrics:
            print("\n  No pipeline metrics collected (no turns processed).")
            return

        print(f"\n{'='*80}")
        print(f"  VOICE PIPELINE LATENCY REPORT — {len(metrics)} turns")
        print(f"{'='*80}")

        # Per-turn table
        print(f"\n  {'Turn':>4}  {'STT→LLM':>8}  {'LLM TTFE':>9}  {'LLM Total':>10}  {'TTS':>8}  {'STT→Spk':>8}  {'E2E':>8}  Transcript")
        print(f"  {'─'*4}  {'─'*8}  {'─'*9}  {'─'*10}  {'─'*8}  {'─'*8}  {'─'*8}  {'─'*30}")
        for m in metrics:
            print(f"  {m['turn']:>4}  "
                  f"{m.get('state_fetch_ms',0):>7.0f}  "
                  f"{m.get('llm_ttfe_ms',0):>8.0f}  "
                  f"{m.get('llm_total_ms',0):>9.0f}  "
                  f"{m.get('tts_total_ms',0):>7.0f}  "
                  f"{m.get('stt_to_speech_ms',0):>7.0f}  "
                  f"{m.get('e2e_ms',0):>7.0f}  "
                  f"{m['transcript'][:40]}")

        # Aggregate stats
        def _stats(key):
            vals = [m[key] for m in metrics if key in m]
            if not vals:
                return 0, 0, 0, 0
            vals.sort()
            avg = sum(vals) / len(vals)
            p50 = vals[len(vals) // 2]
            p95 = vals[int(len(vals) * 0.95)]
            mx = vals[-1]
            return avg, p50, p95, mx

        print(f"\n  {'Metric':>15}  {'Avg':>8}  {'P50':>8}  {'P95':>8}  {'Max':>8}")
        print(f"  {'─'*15}  {'─'*8}  {'─'*8}  {'─'*8}  {'─'*8}")
        for label, key in [
            ("STT→LLM", "state_fetch_ms"),
            ("LLM TTFE", "llm_ttfe_ms"),
            ("LLM Total", "llm_total_ms"),
            ("TTS Total", "tts_total_ms"),
            ("STT→Speech", "stt_to_speech_ms"),
            ("E2E", "e2e_ms"),
        ]:
            avg, p50, p95, mx = _stats(key)
            print(f"  {label:>15}  {avg:>7.0f}  {p50:>7.0f}  {p95:>7.0f}  {mx:>7.0f}")

        # Response size stats
        chars = [m.get("response_chars", 0) for m in metrics]
        print(f"\n  Response chars: avg={sum(chars)/len(chars):.0f}, max={max(chars)}")
        words = [m.get("word_count", 0) for m in metrics]
        print(f"  Student words:  avg={sum(words)/len(words):.0f}, max={max(words)}")
        print(f"{'='*80}\n")

    except Exception as e:
        print(f"\n  Could not print latency summary: {e}")


if __name__ == "__main__":
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        print("\n\nTest stopped.")
    finally:
        print_latency_summary()
