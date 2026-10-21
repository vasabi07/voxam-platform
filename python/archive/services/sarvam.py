"""
Sarvam AI Service Module
Provides TTS, STT, and language conversion for Tamil/Indic language support.

Services:
- Bulbul v3 TTS: Native Tamil text-to-speech
- Saaras v3 STT: Speech-to-text with optional translation
- Sarvam-M: English to Tanglish conversion (FREE)

Pricing (Feb 2026):
- STT: ₹30/hr (same with or without translation)
- TTS: FREE until Feb 28, then ₹30/10K chars
- Sarvam-M: FREE
"""

import os
import base64
import asyncio
from typing import Optional, Literal
import httpx
from dotenv import load_dotenv

load_dotenv()

SARVAM_API_KEY = os.getenv("SARVAM_API_KEY")
BASE_URL = "https://api.sarvam.ai"

# Valid Bulbul v3 speakers (Feb 2026)
VALID_SPEAKERS = {
    "female": ["ritu", "priya", "neha", "pooja", "simran", "kavya", "ishita", "shreya",
               "roopa", "amelia", "sophia", "tanya", "shruti", "suhani", "kavitha", "rupali"],
    "male": ["shubh", "aditya", "rahul", "rohan", "amit", "dev", "ratan", "varun",
             "manan", "sumit", "kabir", "aayan", "ashutosh", "advait", "anand", "tarun",
             "sunny", "mani", "gokul", "vijay", "mohit", "rehan", "soham"]
}

# Default speakers per language
DEFAULT_SPEAKERS = {
    "ta-IN": "priya",   # Tamil
    "hi-IN": "kavya",   # Hindi
    "te-IN": "shreya",  # Telugu
    "kn-IN": "neha",    # Kannada
    "ml-IN": "pooja",   # Malayalam
    "bn-IN": "simran",  # Bengali
    "mr-IN": "ritu",    # Marathi
    "gu-IN": "ishita",  # Gujarati
    "pa-IN": "tanya",   # Punjabi
    "or-IN": "kavitha", # Odia
    "en-IN": "amelia",  # Indian English
}

# Tanglish conversion system prompt
TANGLISH_SYSTEM_PROMPT = """Convert the English text to natural Tanglish (Tamil script mixed with English terms).

Rules:
- Keep technical/legal/scientific terms in English (e.g., "contract", "consideration", "photosynthesis")
- Use Tamil script for common words and connectors
- Make it sound natural, like a Tamil teacher explaining to a student
- Keep the same meaning and tone
- Be concise - don't add extra content

Examples:
English: "A contract without consideration is void under Section 25."
Tanglish: "Section 25 படி consideration இல்லாத contract void ஆகும்."

English: "Good answer! Can you explain more about that?"
Tanglish: "நல்ல answer! இன்னும் கொஞ்சம் explain பண்ணுங்க?"

English: "Let's move to the next question."
Tanglish: "அடுத்த question-க்கு போகலாம்."
"""


class SarvamClient:
    """Async client for Sarvam AI APIs."""

    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or SARVAM_API_KEY
        if not self.api_key:
            raise ValueError("SARVAM_API_KEY not set")
        self.headers = {
            "api-subscription-key": self.api_key,
            "Content-Type": "application/json"
        }

    async def text_to_speech(
        self,
        text: str,
        language: str = "ta-IN",
        speaker: Optional[str] = None,
        pace: float = 1.0,
        sample_rate: int = 48000
    ) -> Optional[bytes]:
        """
        Generate speech from text using Bulbul v3.

        Args:
            text: Text to convert to speech (supports code-mixed text)
            language: Target language code (ta-IN, hi-IN, etc.)
            speaker: Voice name (defaults per language if not specified)
            pace: Speaking rate (0.5-2.0, default 1.0)
            sample_rate: Audio sample rate (8000, 16000, 24000, 48000)

        Returns:
            Raw PCM audio bytes (LINEAR16), or None on error
        """
        if not speaker:
            speaker = DEFAULT_SPEAKERS.get(language, "priya")

        try:
            async with httpx.AsyncClient(timeout=30) as client:
                response = await client.post(
                    f"{BASE_URL}/text-to-speech",
                    headers=self.headers,
                    json={
                        "text": text,
                        "target_language_code": language,
                        "speaker": speaker,
                        "model": "bulbul:v3",
                        "pace": pace,
                        "speech_sample_rate": sample_rate
                    }
                )

                if response.status_code == 200:
                    data = response.json()
                    audio_b64 = data.get("audios", [""])[0]
                    if audio_b64:
                        return base64.b64decode(audio_b64)
                    print(f"[Sarvam TTS] Empty audio returned")
                    return None
                else:
                    print(f"[Sarvam TTS] Error {response.status_code}: {response.text[:200]}")
                    return None

        except Exception as e:
            print(f"[Sarvam TTS] Exception: {e}")
            return None

    async def speech_to_text(
        self,
        audio_bytes: bytes,
        mode: Literal["transcribe", "translate"] = "transcribe",
        language_hint: Optional[str] = None
    ) -> Optional[dict]:
        """
        Transcribe speech to text using Saaras v3.

        Args:
            audio_bytes: Raw audio bytes (WAV format recommended)
            mode: "transcribe" for same-language output, "translate" for English output
            language_hint: Optional language code hint (auto-detected if not specified)

        Returns:
            Dict with 'transcript' and 'language_code', or None on error
        """
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                data = {
                    "model": "saaras:v3",
                    "mode": mode
                }
                if language_hint:
                    data["language_code"] = language_hint

                response = await client.post(
                    f"{BASE_URL}/speech-to-text",
                    headers={"api-subscription-key": self.api_key},
                    files={"file": ("audio.wav", audio_bytes, "audio/wav")},
                    data=data
                )

                if response.status_code == 200:
                    return response.json()
                else:
                    print(f"[Sarvam STT] Error {response.status_code}: {response.text[:200]}")
                    return None

        except Exception as e:
            print(f"[Sarvam STT] Exception: {e}")
            return None

    async def speech_to_text_translate(
        self,
        audio_bytes: bytes
    ) -> Optional[str]:
        """
        Transcribe and translate speech to English.
        Same price as STT alone - translation is FREE.

        Args:
            audio_bytes: Raw audio bytes (supports Tamil, Hindi, etc.)

        Returns:
            English transcript string, or None on error
        """
        result = await self.speech_to_text(audio_bytes, mode="translate")
        if result:
            return result.get("transcript")
        return None

    async def convert_to_tanglish(
        self,
        english_text: str,
        temperature: float = 0.2,
        max_tokens: int = 300
    ) -> Optional[str]:
        """
        Convert English text to natural Tanglish using Sarvam-M.
        This is FREE - no token cost.

        Args:
            english_text: English text to convert
            temperature: LLM temperature (lower = more consistent)
            max_tokens: Maximum output tokens

        Returns:
            Tanglish text, or original English on error (fallback)
        """
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                response = await client.post(
                    f"{BASE_URL}/v1/chat/completions",
                    headers=self.headers,
                    json={
                        "model": "sarvam-m",
                        "messages": [
                            {"role": "system", "content": TANGLISH_SYSTEM_PROMPT},
                            {"role": "user", "content": english_text}
                        ],
                        "temperature": temperature,
                        "max_tokens": max_tokens
                    }
                )

                if response.status_code == 200:
                    data = response.json()
                    content = data.get("choices", [{}])[0].get("message", {}).get("content")
                    if content:
                        return content.strip()
                    print(f"[Sarvam-M] Empty response")
                    return english_text  # Fallback
                else:
                    print(f"[Sarvam-M] Error {response.status_code}: {response.text[:200]}")
                    return english_text  # Fallback

        except Exception as e:
            print(f"[Sarvam-M] Exception: {e}")
            return english_text  # Fallback

    async def convert_to_indic(
        self,
        english_text: str,
        target_language: str = "ta",
        temperature: float = 0.2,
        max_tokens: int = 300
    ) -> Optional[str]:
        """
        Convert English text to any supported Indic language.
        Uses Sarvam-M with language-specific prompts.

        Args:
            english_text: English text to convert
            target_language: Language code (ta, hi, te, kn, ml, etc.)
            temperature: LLM temperature
            max_tokens: Maximum output tokens

        Returns:
            Converted text in target language, or English on error
        """
        language_prompts = {
            "ta": TANGLISH_SYSTEM_PROMPT,
            "hi": """Convert the English text to natural Hinglish (Hindi script mixed with English terms).
Keep technical terms in English. Use Hindi script for common words. Sound natural like a Hindi teacher.""",
            "te": """Convert the English text to natural Telugu mixed with English terms.
Keep technical terms in English. Use Telugu script for common words.""",
            "kn": """Convert the English text to natural Kannada mixed with English terms.
Keep technical terms in English. Use Kannada script for common words.""",
            "ml": """Convert the English text to natural Malayalam mixed with English terms.
Keep technical terms in English. Use Malayalam script for common words.""",
        }

        system_prompt = language_prompts.get(target_language, TANGLISH_SYSTEM_PROMPT)

        try:
            async with httpx.AsyncClient(timeout=30) as client:
                response = await client.post(
                    f"{BASE_URL}/v1/chat/completions",
                    headers=self.headers,
                    json={
                        "model": "sarvam-m",
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": english_text}
                        ],
                        "temperature": temperature,
                        "max_tokens": max_tokens
                    }
                )

                if response.status_code == 200:
                    data = response.json()
                    content = data.get("choices", [{}])[0].get("message", {}).get("content")
                    if content:
                        return content.strip()
                return english_text

        except Exception as e:
            print(f"[Sarvam-M] Exception: {e}")
            return english_text


# Singleton instance for convenience
_client: Optional[SarvamClient] = None

def get_sarvam_client() -> SarvamClient:
    """Get or create singleton Sarvam client."""
    global _client
    if _client is None:
        _client = SarvamClient()
    return _client


# Convenience functions for direct import
async def generate_tts_sarvam(
    text: str,
    language: str = "ta-IN",
    speaker: Optional[str] = None,
    sample_rate: int = 48000
) -> Optional[bytes]:
    """Generate TTS using Sarvam Bulbul v3."""
    client = get_sarvam_client()
    return await client.text_to_speech(text, language, speaker, sample_rate=sample_rate)


async def transcribe_sarvam(
    audio_bytes: bytes,
    translate_to_english: bool = False
) -> Optional[str]:
    """Transcribe audio using Sarvam Saaras v3."""
    client = get_sarvam_client()
    mode = "translate" if translate_to_english else "transcribe"
    result = await client.speech_to_text(audio_bytes, mode=mode)
    if result:
        return result.get("transcript")
    return None


async def convert_to_tanglish(english_text: str) -> str:
    """Convert English to Tanglish using Sarvam-M (FREE)."""
    client = get_sarvam_client()
    result = await client.convert_to_tanglish(english_text)
    return result or english_text


# Language code mappings
LANGUAGE_CODES = {
    "en": "en-IN",
    "ta": "ta-IN",
    "hi": "hi-IN",
    "te": "te-IN",
    "kn": "kn-IN",
    "ml": "ml-IN",
    "bn": "bn-IN",
    "mr": "mr-IN",
    "gu": "gu-IN",
    "pa": "pa-IN",
    "or": "or-IN",
}

def get_language_code(lang: str) -> str:
    """Convert short language code to full code."""
    return LANGUAGE_CODES.get(lang, lang)


def is_indic_language(lang: str) -> bool:
    """Check if language requires Sarvam (non-English Indic)."""
    return lang in ["ta", "hi", "te", "kn", "ml", "bn", "mr", "gu", "pa", "or"] or \
           lang in ["ta-IN", "hi-IN", "te-IN", "kn-IN", "ml-IN", "bn-IN", "mr-IN", "gu-IN", "pa-IN", "or-IN"]
