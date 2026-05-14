"""
Verifies that `send_question_data` and `send_passage_data` in
realtime_exam.py put the right fields on the LiveKit data channel for the
passage-highlight Stage 1 feature.

No LiveKit, no LLM, no network — mocks `room.local_participant.publish_data`
with an asyncio.Queue and decodes the JSON payloads.

Run:
    cd python
    uv run pytest tests/test_passage_highlight_data_channel.py -v
"""

import asyncio
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agents.realtime_exam import send_question_data, send_passage_data


# ── Mock LiveKit room ────────────────────────────────────────────────

class _MockParticipant:
    def __init__(self):
        self.sent: list[dict] = []

    async def publish_data(self, data: bytes, reliable: bool = True):
        self.sent.append(json.loads(data.decode()))


class MockRoom:
    """Captures every publish_data call so tests can assert on payloads."""
    def __init__(self):
        self.local_participant = _MockParticipant()

    @property
    def payloads(self) -> list[dict]:
        return self.local_participant.sent


# ── Mock passage + 5 questions ───────────────────────────────────────
# Mirrors the shape produced by seed_clat_beta.py from JSON.

MOCK_PASSAGE_TEXT = (
    "Article 14 of the Constitution of India guarantees equality before the law. "
    "The Supreme Court in Anwar Ali Sarkar established the 'reasonable classification' "
    "test: a classification is permissible if it satisfies two conditions — first, "
    "the classification must be based on an intelligible differentia; second, the "
    "differentia must have a rational nexus to the object sought to be achieved by "
    "the statute in question. In E.P. Royappa, the Court held that Article 14 "
    "strikes at arbitrariness in State action."
)

MOCK_QUESTIONS = [
    {
        "text": "Which two conditions does the Anwar Ali Sarkar test require?",
        "question_type": "multiple_choice",
        "options": ["A) X", "B) intelligible differentia + rational nexus", "C) Y", "D) Z"],
        "correct_answer": "B",
        "key_points": ["intelligible differentia", "rational nexus"],
        "bloom_level": "remember",
        "difficulty": "foundation",
        "passage_id": "P_MOCK",
        "passage_text": MOCK_PASSAGE_TEXT,
        "passage_chapter": "Constitutional Law",
        "passage_section": "Fundamental Rights",
        "passage_highlight": "the classification must be based on an intelligible differentia",
        "tested_concepts": ["Reasonable Classification Test"],
        "image_url": None,
        "image_description": None,
    },
    {
        "text": "How did E.P. Royappa expand Article 14?",
        "question_type": "multiple_choice",
        "options": ["A) X", "B) Y", "C) arbitrariness principle", "D) Z"],
        "correct_answer": "C",
        "key_points": ["arbitrariness", "beyond classification"],
        "bloom_level": "understand",
        "difficulty": "foundation",
        "passage_id": "P_MOCK",
        "passage_text": MOCK_PASSAGE_TEXT,
        "passage_chapter": "Constitutional Law",
        "passage_section": "Fundamental Rights",
        "passage_highlight": "strikes at arbitrariness in State action",
        "tested_concepts": ["Right to Equality"],
        "image_url": None,
        "image_description": None,
    },
    {
        "text": "What is the role of the rational nexus requirement?",
        "question_type": "multiple_choice",
        "options": ["A) X", "B) connects differentia to object", "C) Y", "D) Z"],
        "correct_answer": "B",
        "key_points": ["differentia connects to object"],
        "bloom_level": "apply",
        "difficulty": "foundation",
        "passage_id": "P_MOCK",
        "passage_text": MOCK_PASSAGE_TEXT,
        "passage_chapter": "Constitutional Law",
        "passage_section": "Fundamental Rights",
        "passage_highlight": "rational nexus to the object sought to be achieved",
        "tested_concepts": ["Reasonable Classification Test"],
        "image_url": None,
        "image_description": None,
    },
    # Question with NO highlight — verifies the null path
    {
        "text": "Generic question on the passage without a curated highlight.",
        "question_type": "multiple_choice",
        "options": ["A) X", "B) Y", "C) Z", "D) W"],
        "correct_answer": "A",
        "key_points": ["something"],
        "bloom_level": "remember",
        "difficulty": "foundation",
        "passage_id": "P_MOCK",
        "passage_text": MOCK_PASSAGE_TEXT,
        "passage_chapter": "Constitutional Law",
        "passage_section": "Fundamental Rights",
        # passage_highlight intentionally omitted
        "tested_concepts": [],
        "image_url": None,
        "image_description": None,
    },
    # Question where highlight is explicitly None
    {
        "text": "Another question on the same passage.",
        "question_type": "multiple_choice",
        "options": ["A) X", "B) Y", "C) Z", "D) W"],
        "correct_answer": "B",
        "key_points": ["something else"],
        "bloom_level": "evaluate",
        "difficulty": "foundation",
        "passage_id": "P_MOCK",
        "passage_text": MOCK_PASSAGE_TEXT,
        "passage_chapter": "Constitutional Law",
        "passage_section": "Fundamental Rights",
        "passage_highlight": None,
        "tested_concepts": [],
        "image_url": None,
        "image_description": None,
    },
]


# ── Tests ─────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_question_payload_includes_highlight():
    """send_question_data must include passage_highlight in the payload."""
    room = MockRoom()
    q = MOCK_QUESTIONS[0]
    await send_question_data(room, q, index=0, total=5)

    assert len(room.payloads) == 1
    payload = room.payloads[0]
    assert payload["type"] == "question"
    assert payload["question_number"] == 1
    assert payload["total_questions"] == 5
    assert payload["passage_highlight"] == q["passage_highlight"]


@pytest.mark.asyncio
async def test_question_payload_includes_passage_metadata():
    """The full passage context should ride along with the highlight."""
    room = MockRoom()
    q = MOCK_QUESTIONS[0]
    await send_question_data(room, q, index=0, total=5)

    payload = room.payloads[0]
    assert payload["passage_id"] == "P_MOCK"
    assert payload["passage_text"] == MOCK_PASSAGE_TEXT
    assert payload["passage_chapter"] == "Constitutional Law"
    assert payload["passage_section"] == "Fundamental Rights"


@pytest.mark.asyncio
async def test_question_payload_highlight_is_null_when_unset():
    """Question without a passage_highlight key → field present, value None."""
    room = MockRoom()
    q = MOCK_QUESTIONS[3]  # no passage_highlight key
    await send_question_data(room, q, index=3, total=5)

    payload = room.payloads[0]
    assert "passage_highlight" in payload
    assert payload["passage_highlight"] is None


@pytest.mark.asyncio
async def test_question_payload_highlight_is_null_when_explicit_none():
    """Question with passage_highlight=None → null on the wire."""
    room = MockRoom()
    q = MOCK_QUESTIONS[4]
    await send_question_data(room, q, index=4, total=5)

    payload = room.payloads[0]
    assert payload["passage_highlight"] is None


@pytest.mark.asyncio
async def test_all_five_questions_round_trip_correctly():
    """Iterate all five mock questions through send_question_data."""
    room = MockRoom()
    for idx, q in enumerate(MOCK_QUESTIONS):
        await send_question_data(room, q, index=idx, total=len(MOCK_QUESTIONS))

    assert len(room.payloads) == 5

    # Q1, Q2, Q3 have curated highlights; Q4, Q5 are null
    expected_highlights = [
        "the classification must be based on an intelligible differentia",
        "strikes at arbitrariness in State action",
        "rational nexus to the object sought to be achieved",
        None,
        None,
    ]
    for payload, expected in zip(room.payloads, expected_highlights):
        assert payload["type"] == "question"
        assert payload["passage_highlight"] == expected


@pytest.mark.asyncio
async def test_highlight_phrases_actually_appear_in_passage():
    """
    Sanity check: every authored highlight in the mock fixture must be
    fuzzy-findable in the passage. Mirrors the frontend findSnippetRange
    normalization (lowercase, drop non-alphanum, collapse whitespace).
    This catches authoring errors at fixture-write time.
    """
    import re

    def normalize(s: str) -> str:
        s = s.lower()
        s = re.sub(r"[^a-z0-9\s]", " ", s)
        s = re.sub(r"\s+", " ", s).strip()
        return s

    norm_passage = normalize(MOCK_PASSAGE_TEXT)
    for q in MOCK_QUESTIONS:
        hl = q.get("passage_highlight")
        if hl is None:
            continue
        assert normalize(hl) in norm_passage, (
            f"Authored highlight {hl!r} does not appear in the mock passage. "
            f"Frontend would silently fall back to plain text."
        )


@pytest.mark.asyncio
async def test_passage_only_payload_does_not_carry_highlight():
    """
    send_passage_data is used when a NEW passage is being read aloud — it
    intentionally omits the highlight because the question hasn't been
    presented yet. Highlight rides on the subsequent `question` payload.
    """
    room = MockRoom()
    q = MOCK_QUESTIONS[0]
    await send_passage_data(room, q, index=0, total=5)

    payload = room.payloads[0]
    assert payload["type"] == "passage"
    # The field is not included in passage-only payloads (by design).
    assert "passage_highlight" not in payload


@pytest.mark.asyncio
async def test_payload_is_json_serializable():
    """publish_data is called with bytes — must be valid UTF-8 JSON."""
    room = MockRoom()
    await send_question_data(room, MOCK_QUESTIONS[0], index=0, total=5)
    # The mock already json.loads()'d it; if that succeeded, we're good.
    assert room.payloads[0]["passage_highlight"]


@pytest.mark.asyncio
async def test_falsy_highlight_string_becomes_none():
    """
    send_question_data uses `or None` — an empty string highlight becomes
    None on the wire. Frontend treats null and empty the same (no <mark>).
    """
    room = MockRoom()
    q = {**MOCK_QUESTIONS[0], "passage_highlight": ""}
    await send_question_data(room, q, index=0, total=5)
    assert room.payloads[0]["passage_highlight"] is None
