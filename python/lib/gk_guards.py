"""Pure helpers for the daily GK scraper (no database, no model client), so they can be tested.

Used by agents/gk_scraper_agent.py. What is in here and why (see
docs/demo/gk_scraper_architecture.html for the evidence behind each one):

- is_content_safe        word-boundary safety filter ("graphic" used to block "geographic")
- select_for_curation    round-robin over feeds (the curator used to see only the first 40 articles)
- normalize_question     plain options, answer = option text, options shuffled (75% of keys were option B)
- question_problem       why a question is unusable, or None
- unsupported_numbers    years and numbers on a card that the source text does not contain
- build_judge_prompt / parse_judge_result / judge_decision    the fact-check step
"""

from __future__ import annotations

import hashlib
import json
import random
import re

# ---- Content safety ---------------------------------------------------------

# The audience is 16 to 17 year olds. Matched at a word start, case-insensitive, so "graphic"
# can no longer fire inside "geographic" or "demographic". Broad words were narrowed to the
# phrases they were meant to catch ("graphic" -> "graphic violence", "explicit" -> "sexually explicit").
BLOCKED_PATTERNS = [
    # Sexual content and assault details
    "voyeurism", "sexual assault", "rape detail", "molestation detail", "obscene", "pornograph",
    "sexual harassment detail", "indecent", "staring", "groping", "stalking victim",
    "sexually explicit", "explicit content", "explicit material", "explicit images", r"nud(?:e|ity)\b",
    # Graphic violence
    "murder detail", "dismember", "torture detail", "graphic violence", "graphic content",
    "graphic images", "graphic details", "mutilat", "beheading",
    # Drugs
    "drug cartel", "narco",
    # Other
    "strip search",
]
_BLOCKED = re.compile(r"\b(?:" + "|".join(BLOCKED_PATTERNS) + ")", re.I)


def is_content_safe(title: str, snippet: str = "") -> bool:
    """True when the title and snippet contain none of the blocked wording."""
    return _BLOCKED.search(f"{title or ''} {snippet or ''}") is None


# ---- Candidate selection ----------------------------------------------------


def select_for_curation(articles: list[dict], limit: int = 80) -> list[dict]:
    """Pick up to `limit` articles for the curator, taking turns across sources.

    The old code showed the curator `articles[:40]`, which are the first one or two feeds
    only. Round-robin keeps each feed's own order (newest first) and lets every feed in.
    """
    groups: dict[str, list[dict]] = {}
    for a in articles:
        groups.setdefault(a.get("source", ""), []).append(a)
    picked: list[dict] = []
    rank = 0
    while len(picked) < limit:
        took = False
        for group in groups.values():
            if rank < len(group):
                picked.append(group[rank])
                took = True
                if len(picked) >= limit:
                    break
        if not took:
            break
        rank += 1
    return picked


# ---- Questions --------------------------------------------------------------

_LETTER_PREFIX = re.compile(r"^\s*\(?([A-Da-d])[\.\):]\s+")
_ORDER_DEPENDENT = re.compile(r"(all|none) of the (above|these)|both [a-d]\b|\b[a-d] and [a-d]\b|neither|any of the above", re.I)


def strip_letter_prefix(option: str) -> str:
    return _LETTER_PREFIX.sub("", str(option)).strip()


def normalize_question(q: dict, seed: str = "") -> dict | None:
    """Return a cleaned copy of a question, or None when it cannot be repaired.

    - options lose any "A." / "B)" prefix (the page adds its own letters),
    - correct_answer becomes the text of the right option (it was a letter in some questions and text in others),
    - options are shuffled with a seed derived from the card, unless an option refers to the others
      ("all of the above"), so the key is no longer option B three times out of four.
    """
    options = q.get("options")
    if not isinstance(options, list) or len(options) != 4:
        return None
    plain = [strip_letter_prefix(o) for o in options]
    if any(not o for o in plain) or len({o.lower() for o in plain}) < 4:
        return None
    answer = str(q.get("correct_answer", "")).strip()
    index = None
    letter = re.fullmatch(r"\(?([A-Da-d])[\.\)]?", answer)
    if letter:
        index = "ABCD".index(letter.group(1).upper())
    else:
        wanted = strip_letter_prefix(answer).lower()
        index = next((i for i, o in enumerate(plain) if o.lower() == wanted), None)
    if index is None:
        return None
    correct = plain[index]
    order = list(range(4))
    if not any(_ORDER_DEPENDENT.search(o) for o in plain):
        random.Random(hashlib.md5(f"{seed}|{q.get('text', '')}".encode()).hexdigest()).shuffle(order)
    return {**q, "options": [plain[i] for i in order], "correct_answer": correct}


def question_problem(q: dict) -> str | None:
    """Why this question cannot be used, or None when it is fine."""
    if not isinstance(q, dict) or len(str(q.get("text", "")).strip()) < 10:
        return "question text missing"
    options = q.get("options")
    if not isinstance(options, list) or len(options) != 4 or len({str(o).strip().lower() for o in options}) < 4:
        return "needs 4 different options"
    if str(q.get("correct_answer", "")).strip() not in [str(o).strip() for o in options]:
        return "correct answer is not one of the options"
    if len(str(q.get("explanation", "")).strip()) < 10:
        return "explanation missing"
    return None


# ---- Numbers the source does not contain ------------------------------------

_REFERENCE = re.compile(r"\b(?:Articles?|Art\.?|Sections?|Schedule|Part|Entry)\s+\d+[A-Za-z]*(?:\(\w+\))*", re.I)
_YEAR = re.compile(r"\b(?:19|20)\d{2}\b")
_BIG_NUMBER = re.compile(r"\b\d[\d,]*\.\d+\b|\b\d{1,3}(?:,\d{3})+\b|\b\d{3,}\b")


def _card_text(nugget: dict) -> str:
    q = (nugget.get("questions") or [{}])[0]
    parts = [nugget.get("content", ""), " ".join(nugget.get("key_facts", []) or []), nugget.get("headline", ""),
             json.dumps(nugget.get("stats") or ""), q.get("text", ""), " ".join(q.get("options", []) or []), q.get("explanation", "")]
    return " ".join(str(p) for p in parts)


def unsupported_numbers(nugget: dict, source_text: str, limit: int = 12) -> list[str]:
    """Years and larger numbers that appear on the card but not in the source text.

    This is a hint for the judge, not a verdict: a card may add a well-known year from general
    knowledge ("2024 Lok Sabha polls"). Article and Section numbers are ignored.
    """
    text = _REFERENCE.sub(" ", _card_text(nugget))
    source = (source_text or "").replace(",", "")
    found: list[str] = []
    for token in _YEAR.findall(text) + _BIG_NUMBER.findall(text):
        key = token.replace(",", "")
        if key not in source and token not in found:
            found.append(token)
    return found[:limit]


# ---- The judge --------------------------------------------------------------

JUDGE_PROMPT = """/no_think
You are the fact-checker for a daily current-affairs card for 16 to 17 year old CLAT (law entrance exam) students. A writer model wrote the CARD below from the SOURCE TEXT. Check the card against the source and against your own knowledge of the Constitution, Indian statutes and basic economics. Be strict: a wrong fact on a card is worse than dropping the card.

CARD TYPE: {card_type}
STORY THE CARD IS MEANT TO COVER: {story_title}

SOURCE TEXT:
{source_text}

CARD (JSON):
{card_json}

NUMBERS AND YEARS ON THE CARD THAT DO NOT APPEAR IN THE SOURCE (check each one): {unsupported}

Answer with JSON only:
{{
  "same_story": true or false,
  "grounded": true or false,
  "question_ok": true or false,
  "legal_refs_ok": true or false,
  "problems": ["one short sentence each: name the field and what is wrong"],
  "why_clat_fixed": "a corrected one-sentence 'why this matters for CLAT' using only references you are sure of, or an empty string if no fix is needed"
}}

Rules:
- same_story (current_affairs only; always true for static_gk): false if the source text is about a different story than the one named, says it has no information about it, or is too vague to tell.
- grounded: every fact, name, number and date in content, key_facts, stats and the question comes from the source text. Well-known background (what an Article says, what an Act is) may come from general knowledge if it is correct. For static_gk the source is a set of web snippets: facts must agree with them and with standard textbook knowledge. A year that differs from the source is NOT grounded.
- question_ok: exactly one option is correct, it is the keyed answer, and the question follows from the card. Check the key yourself.
- legal_refs_ok: every Article, Section and Act named exists and matches its description. Criminal law must use BNS, BNSS or BSA (the old IPC, CrPC or Evidence Act name in brackets is fine); IPC or CrPC alone is a problem.
"""

_REQUIRED_FLAGS = ("same_story", "grounded", "question_ok", "legal_refs_ok")


def build_judge_prompt(nugget: dict, source_text: str, story_title: str, max_source_chars: int = 7000) -> str:
    card = {k: nugget.get(k) for k in ("title", "headline", "content", "key_facts", "stats", "why_clat_relevant")}
    card["question"] = (nugget.get("questions") or [None])[0]
    hints = unsupported_numbers(nugget, source_text)
    return JUDGE_PROMPT.format(
        card_type=nugget.get("nugget_type", "current_affairs"),
        story_title=story_title or nugget.get("title", ""),
        source_text=(source_text or "(no source text)")[:max_source_chars],
        card_json=json.dumps(card, ensure_ascii=False, indent=1),
        unsupported=", ".join(hints) if hints else "none",
    )


def parse_judge_result(raw: dict | None) -> dict | None:
    """Normalise the judge's JSON. None when it is unusable (missing flags)."""
    if not isinstance(raw, dict) or any(not isinstance(raw.get(k), bool) for k in _REQUIRED_FLAGS):
        return None
    problems = raw.get("problems")
    return {
        **{k: raw[k] for k in _REQUIRED_FLAGS},
        "problems": [str(p)[:200] for p in problems][:6] if isinstance(problems, list) else [],
        "why_clat_fixed": str(raw.get("why_clat_fixed") or "").strip(),
    }


def judge_decision(result: dict | None) -> tuple[str, list[str]]:
    """Turn a parsed judge result into ("pass" | "drop" | "unverified", reasons).

    The policy lives here, not in the model: a card is dropped when it is not about its story,
    is not grounded, or has a bad question. A wrong legal reference alone is repaired, not dropped.
    """
    if result is None:
        return "unverified", ["judge gave no usable answer"]
    reasons = []
    if not result["same_story"]:
        reasons.append("source text is about a different story")
    if not result["grounded"]:
        reasons.append("facts not supported by the source")
    if not result["question_ok"]:
        reasons.append("question or answer key is wrong")
    return ("drop", reasons) if reasons else ("pass", [])
