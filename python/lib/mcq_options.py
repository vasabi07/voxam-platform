"""MCQ options: one rule for their letters. An option's letter is its position (A = first), never a label in its text.

Question generation returns options like "A. Electric current". Ingestion then shuffles them (to fix the model's bias
towards A) and sets correct_answer by the new position, so a stored "A. ..." can sit in position C. The exam screen
already strips such labels and letters by position (nextjs/app/exam/page.tsx); everything a model reads must do the
same, or the examiner and the grader see "C. V = R/I" next to "Correct answer: C" when C is really V = IR.
"""
from __future__ import annotations

import re

# Same rule as the exam screen: a leading A-D (either case) followed by "." or ")" and spaces.
_LABEL = re.compile(r"^\s*\(?[A-Da-d][\.\)]\s*")


def strip_option_label(option) -> str:
    """'C. V = IR' -> 'V = IR'. Text without a label is returned unchanged."""
    return _LABEL.sub("", str(option), count=1)


def clean_options(options) -> list[str]:
    """Remove printed labels; order (and so each option's letter) is kept."""
    return [strip_option_label(o) for o in (options or [])]


def lettered_options(options) -> list[str]:
    """Label by position: ['V = R/I', 'V = IR'] -> ['A. V = R/I', 'B. V = IR'], whatever labels the text had."""
    return [f"{chr(65 + i)}. {o}" for i, o in enumerate(clean_options(options))]
