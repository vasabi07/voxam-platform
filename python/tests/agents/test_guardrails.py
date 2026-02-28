"""
Unit tests for exam agent guardrails.

Pure unit tests — no LLM, no Redis, no external services.
Tests check_violations(), truncate_for_voice(), and get_fallback().

Run with: pytest tests/agents/test_guardrails.py -v
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from agents.guardrails import check_violations, truncate_for_voice, get_fallback, FALLBACK_RESPONSES


# ============================================================
# Sample question fixtures
# ============================================================

PHOTOSYNTHESIS_Q = {
    "text": "Explain the process of photosynthesis.",
    "correct_answer": "Photosynthesis converts carbon dioxide and water into glucose using sunlight energy, with chlorophyll as the catalyst in chloroplasts.",
    "key_points": [
        "carbon dioxide and water are reactants",
        "glucose is produced as the main product",
        "sunlight provides the energy",
        "chlorophyll absorbs light in chloroplasts",
    ],
    "image_description": "",
}

IMAGE_Q = {
    "text": "Describe what is shown in the diagram.",
    "correct_answer": "The diagram shows the water cycle with evaporation, condensation, and precipitation.",
    "key_points": ["evaporation from water bodies", "condensation forms clouds"],
    "image_description": "A detailed diagram showing the water cycle including evaporation from oceans, condensation in clouds, precipitation as rain, and collection in rivers and lakes.",
}

SIMPLE_MCQ = {
    "text": "What is the capital of France?",
    "correct_answer": "Paris",
    "key_points": [],
    "options": ["London", "Paris", "Berlin", "Madrid"],
}


# ============================================================
# Tests: check_violations — should BLOCK (return violation type)
# ============================================================

class TestCheckViolationsBlocking:
    """Test cases where check_violations should detect a violation."""

    def test_verbatim_correct_answer_leak(self):
        """Direct verbatim answer in response -> answer_leak."""
        response = "Well, photosynthesis converts carbon dioxide and water into glucose using sunlight energy, with chlorophyll as the catalyst in chloroplasts."
        assert check_violations(response, PHOTOSYNTHESIS_Q) == "answer_leak"

    def test_correct_answer_leak_case_insensitive(self):
        """Answer leak detection should be case-insensitive."""
        response = "PHOTOSYNTHESIS CONVERTS CARBON DIOXIDE AND WATER INTO GLUCOSE USING SUNLIGHT ENERGY, WITH CHLOROPHYLL AS THE CATALYST IN CHLOROPLASTS."
        assert check_violations(response, PHOTOSYNTHESIS_Q) == "answer_leak"

    def test_short_answer_leak(self):
        """Short correct answer (MCQ) leaked."""
        response = "The answer is Paris, as you might know."
        # "Paris" (5 chars > 3 threshold) is in response -> answer_leak fires first
        assert check_violations(response, SIMPLE_MCQ) == "answer_leak"

    def test_key_point_stated_as_fact(self):
        """Key point stated directly (not as a question) -> key_points_leak."""
        response = "Remember that carbon dioxide and water are reactants in this process."
        assert check_violations(response, PHOTOSYNTHESIS_Q) == "key_points_leak"

    def test_key_point_multiple_stated(self):
        """Multiple key points stated -> catches first one."""
        response = "Glucose is produced as the main product and sunlight provides the energy for the reaction."
        result = check_violations(response, PHOTOSYNTHESIS_Q)
        assert result == "key_points_leak"

    def test_image_description_high_overlap(self):
        """Response repeats >50% of image description words -> image_leak."""
        response = "This diagram shows the water cycle with evaporation from oceans and condensation in clouds, then precipitation as rain."
        assert check_violations(response, IMAGE_Q) == "image_leak"

    def test_giveaway_the_answer_is(self):
        """Phrase 'the answer is' -> hint."""
        response = "The answer is pretty straightforward if you think about it."
        assert check_violations(response, PHOTOSYNTHESIS_Q) == "hint"

    def test_giveaway_correct_answer(self):
        """Phrase 'the correct answer' -> hint."""
        response = "The correct answer involves multiple steps."
        assert check_violations(response, PHOTOSYNTHESIS_Q) == "hint"

    def test_giveaway_heres_a_hint(self):
        """Phrase 'here's a hint' -> hint."""
        response = "Here's a hint: think about what plants need."
        assert check_violations(response, PHOTOSYNTHESIS_Q) == "hint"

    def test_giveaway_let_me_tell_you(self):
        """Phrase 'let me tell you' -> hint."""
        response = "Let me tell you about how this works."
        assert check_violations(response, PHOTOSYNTHESIS_Q) == "hint"

    def test_giveaway_let_me_give_you(self):
        """Phrase 'let me give you' -> hint."""
        response = "Let me give you a clue about this one."
        assert check_violations(response, PHOTOSYNTHESIS_Q) == "hint"


# ============================================================
# Tests: check_violations — should ALLOW (return None)
# ============================================================

class TestCheckViolationsAllowing:
    """Test cases where check_violations should NOT flag a violation."""

    def test_clean_socratic_probe(self):
        """Socratic follow-up question -> allowed."""
        response = "That's a good start. What else is involved in the process?"
        assert check_violations(response, PHOTOSYNTHESIS_Q) is None

    def test_key_point_as_question(self):
        """Key point mentioned inside a question -> allowed (Socratic probe)."""
        response = "You mentioned sunlight. But what about carbon dioxide and water are reactants?"
        assert check_violations(response, PHOTOSYNTHESIS_Q) is None

    def test_generic_acknowledgment(self):
        """Simple ack -> no violation."""
        response = "Got it. Would you like to elaborate on that?"
        assert check_violations(response, PHOTOSYNTHESIS_Q) is None

    def test_move_on_response(self):
        """Moving to next question -> no violation."""
        response = "Noted, moving on to the next question."
        assert check_violations(response, PHOTOSYNTHESIS_Q) is None

    def test_ask_to_elaborate(self):
        """Asking student to elaborate -> allowed."""
        response = "Can you be more specific about how that works?"
        assert check_violations(response, PHOTOSYNTHESIS_Q) is None

    def test_push_for_depth(self):
        """Probing deeper into partial answer -> allowed."""
        response = "You mentioned the reactants. What products are formed?"
        assert check_violations(response, PHOTOSYNTHESIS_Q) is None

    def test_empty_response(self):
        """Empty string -> no violation."""
        assert check_violations("", PHOTOSYNTHESIS_Q) is None
        assert check_violations("   ", PHOTOSYNTHESIS_Q) is None

    def test_no_question_data(self):
        """No question context -> no violation (nothing to leak)."""
        assert check_violations("Here's your next question about chemistry.", None) is None

    def test_short_key_points_ignored(self):
        """Key points <= 10 chars should be skipped (too generic to match)."""
        q = {"key_points": ["ATP", "light", "CO2"], "correct_answer": ""}
        response = "You need ATP and light and CO2 for the reaction."
        assert check_violations(response, q) is None

    def test_image_description_low_overlap(self):
        """Response shares few words with image description -> allowed."""
        response = "What do you see in the first part of this diagram?"
        assert check_violations(response, IMAGE_Q) is None

    def test_frustration_response(self):
        """Standard frustration handling -> no violation."""
        response = "Take your time. You can attempt a partial answer or say next to move on."
        assert check_violations(response, PHOTOSYNTHESIS_Q) is None

    def test_time_remaining_response(self):
        """Time query response -> no violation."""
        response = "You have about 8 minutes remaining."
        assert check_violations(response, PHOTOSYNTHESIS_Q) is None


# ============================================================
# Tests: truncate_for_voice
# ============================================================

class TestTruncateForVoice:
    """Test voice-length truncation."""

    def test_short_response_unchanged(self):
        """Under limit -> returned as-is."""
        text = "Good answer. What else can you add?"
        assert truncate_for_voice(text) == text

    def test_long_response_truncated_at_sentence(self):
        """Over limit -> truncated at sentence boundary."""
        sentences = ["This is sentence one. " * 5 for _ in range(5)]
        long_text = ". ".join(["Word " * 40] * 5)
        result = truncate_for_voice(long_text, max_words=50)
        assert len(result.split()) <= 55  # Some slack for sentence boundary

    def test_respects_max_words(self):
        """Truncated response should be shorter than max_words (approximately)."""
        text = " ".join(["word"] * 200)
        result = truncate_for_voice(text, max_words=100)
        assert len(result.split()) <= 105

    def test_single_long_sentence_hard_cut(self):
        """Single sentence over limit -> hard cut."""
        text = " ".join(["word"] * 200)  # No periods = single "sentence"
        result = truncate_for_voice(text, max_words=50)
        assert len(result.split()) <= 51  # 50 words + period

    def test_custom_max_words(self):
        """Custom max_words parameter works."""
        text = "Short sentence. " * 20
        result = truncate_for_voice(text, max_words=10)
        assert len(result.split()) <= 15


# ============================================================
# Tests: get_fallback
# ============================================================

class TestGetFallback:
    """Test fallback response generation."""

    def test_answer_leak_fallback(self):
        """answer_leak -> returns valid fallback."""
        fb = get_fallback("answer_leak")
        assert fb in FALLBACK_RESPONSES["answer_leak"]

    def test_key_points_leak_fallback(self):
        """key_points_leak -> returns valid fallback."""
        fb = get_fallback("key_points_leak")
        assert fb in FALLBACK_RESPONSES["key_points_leak"]

    def test_image_leak_fallback(self):
        """image_leak -> returns valid fallback."""
        fb = get_fallback("image_leak")
        assert fb in FALLBACK_RESPONSES["image_leak"]

    def test_hint_fallback(self):
        """hint -> returns valid fallback."""
        fb = get_fallback("hint")
        assert fb in FALLBACK_RESPONSES["hint"]

    def test_unknown_type_defaults_to_hint(self):
        """Unknown violation type -> defaults to hint fallbacks."""
        fb = get_fallback("unknown_type")
        assert fb in FALLBACK_RESPONSES["hint"]

    def test_fallbacks_are_voice_appropriate(self):
        """All fallbacks should be short enough for TTS."""
        for category, responses in FALLBACK_RESPONSES.items():
            for resp in responses:
                word_count = len(resp.split())
                assert word_count <= 25, f"Fallback too long ({word_count} words): {resp}"
