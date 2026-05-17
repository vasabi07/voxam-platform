"""
Per-question keyterm extraction for Deepgram Flux STT boost.

When the exam agent advances to a new question, we push that question's
vocabulary to the open STT WebSocket so Flux transcribes domain terms
correctly.

Priority order (matches what the Flux probe report showed actually moves
the needle — short proper nouns, not sentence-length explanations):

  1. `stt_keyterms`  -- passage-level, denormalised onto the question
                         dict by qp_agent.py from `ContentBlock.stt_keyterms`.
                         Hand-authored (CLAT) or LLM-extracted (workspace)
                         specifically as STT-hard vocab: case names, people,
                         places, statute abbreviations, Latin/Sanskrit
                         maxims, technical jargon.
  2. `tested_concepts` -- question-level. Useful when concepts ARE the
                          vocabulary (true for CLAT legal_reasoning;
                          mostly noise for english/lr/qt where these are
                          skill labels like "Main Idea").
  3. Topic fallback     -- CLAT-section-keyed baseline so newly-ingested
                          content without stt_keyterms still gets some boost.

`key_points` is intentionally NOT a source — the probe showed it's
sentence-length explanations ("The whole passage builds toward the
mother's silent acceptance") which burn the 500-token budget without
adding STT signal.

Limits (per Deepgram docs):
- 500 tokens total per Configure
- 100 chars per individual keyterm
We stay far under both.
"""

from __future__ import annotations

from typing import Iterable

MAX_KEYTERMS_PER_QUESTION = 15
MAX_KEYTERM_LENGTH = 95  # leave headroom below 100-char hard limit


# Topic-level fallbacks. Used when tested_concepts/key_points are sparse
# or to reinforce CLAT-specific vocabulary regardless of question.
# Keyed by passage_section substring (case-insensitive match).
_TOPIC_FALLBACKS: dict[str, list[str]] = {
    "constitutional": [
        "Article 14", "Article 19", "Article 21", "Article 32",
        "DPSP", "Supreme Court", "Kesavananda Bharati", "Maneka Gandhi",
    ],
    "criminal": [
        "BNS", "BNSS", "BSA", "mens rea", "actus reus",
        "culpable homicide", "cognizable", "non-cognizable",
    ],
    "contract": [
        "consideration", "void agreement", "voidable contract",
        "coercion", "undue influence", "specific performance",
    ],
    "tort": [
        "negligence", "res ipsa loquitur", "vicarious liability",
        "strict liability", "remoteness of damage",
    ],
    "evidence": [
        "BSA", "Bharatiya Sakshya Adhiniyam",
        "burden of proof", "preponderance of probability",
    ],
}


def _clean(term: str) -> str | None:
    """Trim, validate length. Returns None if invalid."""
    if not term:
        return None
    t = " ".join(term.split())  # collapse whitespace
    if not t or len(t) > MAX_KEYTERM_LENGTH:
        return None
    return t


def _dedupe(terms: Iterable[str]) -> list[str]:
    """Order-preserving case-insensitive dedupe."""
    seen: set[str] = set()
    out: list[str] = []
    for t in terms:
        cleaned = _clean(t)
        if cleaned is None:
            continue
        k = cleaned.lower()
        if k in seen:
            continue
        seen.add(k)
        out.append(cleaned)
    return out


def _topic_terms(question: dict) -> list[str]:
    """Pull topic fallbacks based on passage_section substring match."""
    section = (question.get("passage_section") or "").lower()
    if not section:
        return []
    matched: list[str] = []
    for key, terms in _TOPIC_FALLBACKS.items():
        if key in section:
            matched.extend(terms)
    return matched


def keyterms_for_question(question: dict) -> list[str]:
    """
    Pick keyterms to boost for an active question.

    Priority is preserved through the dedupe + cap, so highest-signal terms
    are guaranteed to make it under MAX_KEYTERMS_PER_QUESTION. Empty list
    if the question dict has nothing usable.
    """
    if not isinstance(question, dict):
        return []

    primary: list[str] = []
    primary.extend(question.get("stt_keyterms") or [])
    primary.extend(question.get("tested_concepts") or [])
    primary.extend(_topic_terms(question))

    deduped = _dedupe(primary)
    return deduped[:MAX_KEYTERMS_PER_QUESTION]
