#!/usr/bin/env python3
"""
Sarvam AI Latency Test Script
Tests full Tamil exam pipeline latency with CORRECT API parameters (Feb 2026).

Usage:
    cd python
    python test_sarvam_latency.py

Tests:
    1. TTS (Bulbul v3) - Text to Speech
    2. STT (Saaras v3) - Speech to Text
    3. STT & Translate - Tamil speech to English text
    4. Sarvam-M - English to Tanglish conversion
    5. Full Pipeline - End to end
"""

import os
import time
import asyncio
import httpx
import base64
from dotenv import load_dotenv

load_dotenv()

SARVAM_API_KEY = os.getenv("SARVAM_API_KEY")
BASE_URL = "https://api.sarvam.ai"

if not SARVAM_API_KEY:
    print("Set SARVAM_API_KEY in .env first")
    exit(1)

print(f"API Key loaded: {SARVAM_API_KEY[:10]}...")


async def test_tts_latency():
    """Test Bulbul v3 Text-to-Speech latency with CORRECT parameters."""
    print("\n" + "="*60)
    print("TEST 1: Bulbul v3 TTS Latency")
    print("="*60)

    # Test with Tanglish text (what we'll actually use)
    texts = [
        "Welcome to the exam. This is question number one.",
        "Consideration இல்லாம contract valid ஆகாது. Section 25 படி required.",
        "சரி, அடுத்த question-க்கு போகலாம். Ready?"
    ]

    # Valid Bulbul v3 speakers (Feb 2026)
    # Female: Ritu, Priya, Neha, Pooja, Simran, Kavya, Ishita, Shreya, Roopa, etc.
    # Male: Shubh (default), Aditya, Rahul, Rohan, Amit, Dev, etc.
    speaker = "priya"  # Using valid female speaker

    async with httpx.AsyncClient() as client:
        for text in texts:
            times = []
            print(f"\n  Text: \"{text[:50]}...\"")

            for i in range(3):
                start = time.time()

                response = await client.post(
                    f"{BASE_URL}/text-to-speech",
                    headers={
                        "api-subscription-key": SARVAM_API_KEY,
                        "Content-Type": "application/json"
                    },
                    json={
                        "text": text,  # CORRECT: Use "text" not "inputs"
                        "target_language_code": "ta-IN",
                        "speaker": speaker,  # CORRECT: Valid speaker
                        "model": "bulbul:v3",
                        "pace": 1.0,
                        "speech_sample_rate": 24000
                    },
                    timeout=30
                )

                elapsed = (time.time() - start) * 1000
                times.append(elapsed)

                if response.status_code == 200:
                    data = response.json()
                    audio_b64 = data.get("audios", [""])[0] if data.get("audios") else ""
                    audio_bytes = len(base64.b64decode(audio_b64)) if audio_b64 else 0
                    print(f"    Run {i+1}: {elapsed:.0f}ms (audio: {audio_bytes} bytes)")
                else:
                    print(f"    Run {i+1}: {elapsed:.0f}ms - {response.status_code}")
                    print(f"      Error: {response.text[:200]}")

            avg = sum(times) / len(times)
            print(f"  Avg: {avg:.0f}ms")


async def test_stt_latency():
    """Test Saaras v3 Speech-to-Text latency with CORRECT parameters."""
    print("\n" + "="*60)
    print("TEST 2: Saaras v3 STT Latency (Transcribe)")
    print("="*60)

    test_audio_path = "test_audio.wav"

    if not os.path.exists(test_audio_path):
        print(f"  No {test_audio_path} found. Creating test audio...")
        print("   Recording 5 seconds from microphone...")
        os.system('ffmpeg -f avfoundation -i ":0" -t 5 -y test_audio.wav 2>/dev/null')

        if not os.path.exists(test_audio_path):
            print("  Could not create test audio. Create manually:")
            print("   ffmpeg -f avfoundation -i ':0' -t 5 test_audio.wav")
            return None

    async with httpx.AsyncClient() as client:
        times = []
        for i in range(3):
            start = time.time()

            with open(test_audio_path, "rb") as f:
                response = await client.post(
                    f"{BASE_URL}/speech-to-text",
                    headers={
                        "api-subscription-key": SARVAM_API_KEY,
                    },
                    files={"file": ("audio.wav", f, "audio/wav")},
                    data={
                        "model": "saaras:v3",  # CORRECT: Use v3
                        "mode": "transcribe"   # CORRECT: Use mode parameter
                    },
                    timeout=30
                )

            elapsed = (time.time() - start) * 1000
            times.append(elapsed)

            if response.status_code == 200:
                result = response.json()
                transcript = result.get('transcript', 'N/A')
                lang = result.get('language_code', 'unknown')
                print(f"  Run {i+1}: {elapsed:.0f}ms")
                print(f"    Transcript: \"{transcript[:60]}...\"")
                print(f"    Detected language: {lang}")
            else:
                print(f"  Run {i+1}: {elapsed:.0f}ms - {response.status_code}")
                print(f"    Error: {response.text[:200]}")

        avg = sum(times) / len(times)
        print(f"\n  Avg STT latency: {avg:.0f}ms")
        return avg


async def test_stt_translate_latency():
    """Test STT & Translate (Tamil -> English) latency with CORRECT parameters."""
    print("\n" + "="*60)
    print("TEST 3: STT & Translate (Tamil -> English)")
    print("="*60)

    test_audio_path = "test_audio.wav"

    if not os.path.exists(test_audio_path):
        print(f"  No {test_audio_path}. Skipping.")
        return None

    async with httpx.AsyncClient() as client:
        times = []
        for i in range(3):
            start = time.time()

            with open(test_audio_path, "rb") as f:
                # CORRECT: Use /speech-to-text with mode="translate"
                # NOT the /speech-to-text-translate endpoint
                response = await client.post(
                    f"{BASE_URL}/speech-to-text",
                    headers={
                        "api-subscription-key": SARVAM_API_KEY,
                    },
                    files={"file": ("audio.wav", f, "audio/wav")},
                    data={
                        "model": "saaras:v3",  # CORRECT: Use v3
                        "mode": "translate"    # CORRECT: Use mode param for translation
                    },
                    timeout=30
                )

            elapsed = (time.time() - start) * 1000
            times.append(elapsed)

            if response.status_code == 200:
                result = response.json()
                transcript = result.get('transcript', 'N/A')
                lang = result.get('language_code', 'unknown')
                print(f"  Run {i+1}: {elapsed:.0f}ms")
                print(f"    English: \"{transcript[:60]}...\"")
                print(f"    Source language detected: {lang}")
            else:
                print(f"  Run {i+1}: {elapsed:.0f}ms - {response.status_code}")
                print(f"    Error: {response.text[:200]}")

        avg = sum(times) / len(times)
        print(f"\n  Avg STT+Translate latency: {avg:.0f}ms")
        return avg


async def test_sarvam_m_latency():
    """Test Sarvam-M English -> Tanglish conversion with CORRECT parameters."""
    print("\n" + "="*60)
    print("TEST 4: Sarvam-M (English -> Tanglish)")
    print("="*60)

    english_responses = [
        "Without consideration, a contract is not valid. This is required under Section 25 of the Indian Contract Act.",
        "Good answer. Can you explain what consideration means in contract law?",
        "Let's move to the next question. This one is about tort law."
    ]

    async with httpx.AsyncClient() as client:
        for english in english_responses:
            times = []
            print(f"\n  English: \"{english[:50]}...\"")

            for i in range(3):
                start = time.time()

                # CORRECT: Use /v1/chat/completions endpoint (note the /v1 prefix!)
                response = await client.post(
                    f"{BASE_URL}/v1/chat/completions",
                    headers={
                        "api-subscription-key": SARVAM_API_KEY,
                        "Content-Type": "application/json"
                    },
                    json={
                        "model": "sarvam-m",
                        "messages": [
                            {
                                "role": "system",
                                "content": """Convert the English text to natural Tanglish (Tamil script mixed with English terms).
Rules:
- Keep legal/technical terms in English
- Use Tamil script for common words
- Make it sound natural, like a Tamil teacher explaining
- Keep it concise

Example:
English: "A contract without consideration is void under Section 25."
Tanglish: "Section 25 படி consideration இல்லாத contract void ஆகும்." """
                            },
                            {
                                "role": "user",
                                "content": english
                            }
                        ],
                        "temperature": 0.2,
                        "max_tokens": 200
                    },
                    timeout=30
                )

                elapsed = (time.time() - start) * 1000
                times.append(elapsed)

                if response.status_code == 200:
                    result = response.json()
                    tanglish = result.get('choices', [{}])[0].get('message', {}).get('content', 'N/A')
                    print(f"    Run {i+1}: {elapsed:.0f}ms")
                    if i == 0:
                        print(f"    Tanglish: \"{tanglish[:80]}...\"")
                else:
                    print(f"    Run {i+1}: {elapsed:.0f}ms - {response.status_code}")
                    print(f"      Error: {response.text[:200]}")

            avg = sum(times) / len(times)
            print(f"  Avg: {avg:.0f}ms")


async def test_full_pipeline():
    """Simulate full Tamil exam pipeline (without actual audio)."""
    print("\n" + "="*60)
    print("TEST 5: Full Pipeline Simulation")
    print("="*60)

    print("\n  Simulating: Tamil speech -> English -> LLM -> Tanglish -> Audio")

    # Simulate STT output (as if student said this in Tamil)
    student_english = "Is a contract valid without consideration?"

    # Simulate LLM response (your GPT-OSS 120B would generate this)
    llm_english = "No, a contract without consideration is generally void under Section 25 of the Indian Contract Act. However, there are exceptions like gifts and past voluntary services."

    async with httpx.AsyncClient() as client:
        total_start = time.time()

        # Step 1: Sarvam-M converts English -> Tanglish
        print("\n  Step 1: English -> Tanglish (Sarvam-M)")
        step1_start = time.time()

        # CORRECT: Use /v1/chat/completions
        response = await client.post(
            f"{BASE_URL}/v1/chat/completions",
            headers={
                "api-subscription-key": SARVAM_API_KEY,
                "Content-Type": "application/json"
            },
            json={
                "model": "sarvam-m",
                "messages": [
                    {
                        "role": "system",
                        "content": "Convert to natural Tanglish. Keep legal terms in English. Be concise."
                    },
                    {"role": "user", "content": llm_english}
                ],
                "temperature": 0.2,
                "max_tokens": 200
            },
            timeout=30
        )

        step1_time = (time.time() - step1_start) * 1000

        if response.status_code == 200:
            tanglish = response.json()['choices'][0]['message']['content']
            print(f"    {step1_time:.0f}ms")
            print(f"    Output: \"{tanglish[:80]}...\"")
        else:
            print(f"    {step1_time:.0f}ms - {response.status_code}")
            print(f"    Error: {response.text[:200]}")
            tanglish = llm_english  # Fallback

        # Step 2: Bulbul TTS converts Tanglish -> Audio
        print("\n  Step 2: Tanglish -> Audio (Bulbul v3)")
        step2_start = time.time()

        # CORRECT: Use "text" not "inputs", valid speaker
        response = await client.post(
            f"{BASE_URL}/text-to-speech",
            headers={
                "api-subscription-key": SARVAM_API_KEY,
                "Content-Type": "application/json"
            },
            json={
                "text": tanglish,  # CORRECT parameter name
                "target_language_code": "ta-IN",
                "speaker": "priya",  # CORRECT valid speaker
                "model": "bulbul:v3",
                "pace": 1.0,
                "speech_sample_rate": 24000
            },
            timeout=30
        )

        step2_time = (time.time() - step2_start) * 1000

        if response.status_code == 200:
            audio_b64 = response.json().get("audios", [""])[0]
            audio_bytes = len(base64.b64decode(audio_b64)) if audio_b64 else 0
            print(f"    {step2_time:.0f}ms (audio: {audio_bytes} bytes)")
        else:
            print(f"    {step2_time:.0f}ms - {response.status_code}")
            print(f"    Error: {response.text[:200]}")

        total_time = (time.time() - total_start) * 1000

        print("\n" + "-"*60)
        print("  PIPELINE SUMMARY")
        print("-"*60)
        print(f"    Sarvam-M (convert):  {step1_time:>6.0f}ms")
        print(f"    Bulbul v3 (TTS):     {step2_time:>6.0f}ms")
        print(f"    ----------------------------------------")
        print(f"    TOTAL:               {total_time:>6.0f}ms")
        print()
        print(f"    With intermediate response (\"சரி...\"), perceived latency: ~{min(step1_time, 300):.0f}ms")


async def main():
    print("="*60)
    print("  SARVAM AI LATENCY TESTS FOR VOXAM TAMIL SUPPORT")
    print("="*60)
    print(f"  Time: {time.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"  API: {BASE_URL}")

    await test_tts_latency()
    await test_stt_latency()
    await test_stt_translate_latency()
    await test_sarvam_m_latency()
    await test_full_pipeline()

    print("\n" + "="*60)
    print("  COMPARISON WITH CURRENT STACK")
    print("="*60)
    print("  Current (Deepgram + Groq + Orpheus):")
    print("    STT:           ~100-150ms (Deepgram Flux)")
    print("    LLM:           ~200-400ms (Groq GPT-OSS 120B)")
    print("    TTS:           ~300-500ms (Orpheus/Deepgram)")
    print("    Total:         ~600-1050ms")
    print()
    print("  Target for Sarvam Tamil stack:")
    print("    STT+Translate: <300ms")
    print("    LLM:           ~200-400ms (same Groq)")
    print("    Sarvam-M:      <400ms")
    print("    TTS:           <400ms")
    print("    Total:         <1300ms (acceptable with filler)")
    print("="*60)


if __name__ == "__main__":
    asyncio.run(main())
