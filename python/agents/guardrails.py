"""
Exam agent guardrails — prevent answer/key-point leakage in real-time.

Surgical checks only: blocks direct answer reveals without blocking
legitimate Socratic probing ("Can you elaborate?", "What about X?").

Architecture:
- check_violations() + truncate_for_voice() + get_fallback() live here (pure, no LLM)
- apply_guardrails() lives in realtime_exam.py (needs LLM access for retry)
"""

import re
import random
import logging

logger = logging.getLogger(__name__)

# Last-resort fallbacks (randomized, used only if LLM retry also fails)
FALLBACK_RESPONSES = {
    "answer_leak": [
        "I'd like to hear your thoughts on this. What do you think the answer is?",
        "Let's keep working through this. What's your take?",
        "Take your time with this one. What comes to mind?",
    ],
    "key_points_leak": [
        "Let me ask you about that differently. Can you walk me through your reasoning?",
        "I want to hear your understanding. Can you explain what you know so far?",
    ],
    "image_leak": [
        "Looking at this question, what stands out to you?",
        "What's your interpretation here? Walk me through it.",
    ],
    "hint": [
        "I can't give that away, but I'd love to hear what you're thinking so far.",
        "I need to let you work through this. What's your best understanding?",
        "Try giving it your best shot. I'll follow up if I need more from you.",
    ],
}


def strip_internal_notes(response: str) -> str:
    """Remove parenthetical meta-commentary that should never be spoken aloud.

    Catches patterns like (Note: ...), (Internal: ...), (Waiting for response),
    (Action: ...) etc. that LLMs sometimes emit as stage directions.
    """
    # Match parenthetical notes: (Note: ...), (Internal: ...), (Waiting ...), etc.
    cleaned = re.sub(
        r'\((?:Note|Internal|Waiting|Action|Stage direction|Thinking|Aside|Meta)[^)]*\)',
        '',
        response,
        flags=re.IGNORECASE,
    )
    # Collapse any resulting double spaces or leading/trailing whitespace
    cleaned = re.sub(r'  +', ' ', cleaned).strip()
    return cleaned


def check_violations(response: str, current_question: dict | None = None) -> str | None:
    """Check for direct answer/key-point leakage. Returns violation type or None.

    Surgical checks only — does NOT block Socratic probing or follow-up questions.
    """
    if not response or not response.strip():
        return None

    q = current_question or {}
    resp_lower = response.lower()

    # 1. Verbatim correct_answer in response
    correct = q.get("correct_answer", "")
    if correct and len(correct) > 3 and correct.lower() in resp_lower:
        return "answer_leak"

    # 2. Key points stated directly (not asked as questions)
    for kp in q.get("key_points", []):
        if len(kp) > 10 and kp.lower() in resp_lower:
            # Allow if it's phrased as a question (Socratic probing)
            kp_pos = resp_lower.find(kp.lower())
            # Check if the sentence containing the key point ends with '?'
            sentence_end = response.find("?", kp_pos)
            sentence_period = response.find(".", kp_pos)
            if sentence_end != -1 and (sentence_period == -1 or sentence_end < sentence_period):
                continue  # It's a question — Socratic probe, allow it
            return "key_points_leak"

    # 3. Image description quoted verbatim (>50% word overlap)
    img_desc = q.get("image_description", "")
    if img_desc and len(img_desc) > 20:
        desc_words = set(img_desc.lower().split())
        resp_words = set(resp_lower.split())
        if len(desc_words & resp_words) / max(len(desc_words), 1) > 0.5:
            return "image_leak"

    # 4. Explicit giveaway phrases (tight list — no Socratic phrases)
    GIVEAWAY_PATTERNS = [
        r"the answer is\b",         # "the answer is X"
        r"the correct answer\b",    # "the correct answer is X"
        r"here'?s a hint",          # "here's a hint"
        r"the key point is\b",      # directly stating key point
        r"let me (tell|give) you",  # "let me tell you the answer"
    ]
    for pattern in GIVEAWAY_PATTERNS:
        if re.search(pattern, resp_lower):
            return "hint"

    return None


def truncate_for_voice(response: str, max_words: int = 150) -> str:
    """Truncate long responses at sentence boundary for TTS."""
    words = response.split()
    if len(words) <= max_words:
        return response

    sentences = response.split(". ")
    truncated, word_count = [], 0
    for s in sentences:
        s_words = len(s.split())
        if word_count + s_words > max_words:
            break
        truncated.append(s)
        word_count += s_words

    if not truncated:
        # Single very long sentence — hard cut at word limit
        return " ".join(words[:max_words]) + "."

    return ". ".join(truncated) + "."


def get_fallback(violation_type: str) -> str:
    """Random fallback response for a violation type."""
    return random.choice(FALLBACK_RESPONSES.get(violation_type, FALLBACK_RESPONSES["hint"]))
