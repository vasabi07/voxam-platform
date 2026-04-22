#!/usr/bin/env python3
"""
Test the reading-question-aloud guardrail.

Tests:
1. is_reading_question() — word-overlap pre-filter in realtime_exam.py
2. detect_edge_case_signals() — keyword fallback in exam_agent.py

No Redis or external services needed.

Usage:
    cd python && uv run python tests/test_reading_question_guard.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from agents.realtime_exam import is_reading_question
from agents.exam_agent import detect_edge_case_signals
from langchain_core.messages import HumanMessage

# ── Test questions ──

MCQ_QUESTION = {
    "text": "Which of the following is NOT a greenhouse gas?",
    "question_type": "multiple_choice",
    "options": ["A) Carbon Dioxide", "B) Methane", "C) Nitrogen", "D) Nitrous Oxide"],
}

LONG_ANSWER_QUESTION = {
    "text": "What is photosynthesis and why is it important for life on Earth?",
    "question_type": "long_answer",
    "options": [],
}

LONG_MCQ_QUESTION = {
    "text": "In the context of constitutional law, which fundamental right allows citizens to move freely throughout the territory of India?",
    "question_type": "multiple_choice",
    "options": [
        "A) Right to Equality",
        "B) Right to Freedom",
        "C) Right against Exploitation",
        "D) Right to Constitutional Remedies",
    ],
}

SHORT_QUESTION = {
    "text": "What is the capital of France?",
    "question_type": "short_answer",
    "options": [],
}


def run_tests():
    passed = 0
    failed = 0

    def check(name: str, result: bool, expected: bool):
        nonlocal passed, failed
        if result == expected:
            passed += 1
            print(f"  PASS  {name}")
        else:
            failed += 1
            print(f"  FAIL  {name}  (got {result}, expected {expected})")

    # ═══════════════════════════════════════════════════
    print("=" * 60)
    print("  is_reading_question() — Pre-filter tests")
    print("=" * 60)

    # --- Should BLOCK (student reading question aloud) ---
    print("\n-- Should BLOCK --")

    check(
        "MCQ: reads full question text",
        is_reading_question(
            "Which of the following is not a greenhouse gas",
            MCQ_QUESTION,
        ),
        True,
    )

    check(
        "MCQ: reads question + options",
        is_reading_question(
            "Which of the following is not a greenhouse gas carbon dioxide methane nitrogen nitrous oxide",
            MCQ_QUESTION,
        ),
        True,
    )

    check(
        "MCQ: reads options only",
        is_reading_question(
            "Carbon dioxide methane nitrogen nitrous oxide",
            MCQ_QUESTION,
        ),
        True,
    )

    check(
        "Long answer: reads question verbatim",
        is_reading_question(
            "What is photosynthesis and why is it important for life on Earth",
            LONG_ANSWER_QUESTION,
        ),
        True,
    )

    check(
        "Long answer: reads most of question",
        is_reading_question(
            "What is photosynthesis and why is it important for life",
            LONG_ANSWER_QUESTION,
        ),
        True,
    )

    check(
        "Long MCQ: reads question text",
        is_reading_question(
            "In the context of constitutional law which fundamental right allows citizens to move freely throughout the territory of India",
            LONG_MCQ_QUESTION,
        ),
        True,
    )

    # --- Should PASS (normal answers) ---
    print("\n-- Should PASS (not blocked) --")

    check(
        "MCQ: short option answer 'C'",
        is_reading_question("C", MCQ_QUESTION),
        False,
    )

    check(
        "MCQ: 'option A'",
        is_reading_question("option A", MCQ_QUESTION),
        False,
    )

    check(
        "MCQ: says option text 'Carbon Dioxide'",
        is_reading_question("Carbon Dioxide", MCQ_QUESTION),
        False,
    )

    check(
        "MCQ: says option text 'Methane'",
        is_reading_question("Methane", MCQ_QUESTION),
        False,
    )

    check(
        "MCQ: says option text 'nitrogen'",
        is_reading_question("nitrogen", MCQ_QUESTION),
        False,
    )

    check(
        "MCQ: answer with reasoning",
        is_reading_question(
            "I think the answer is C because nitrogen is not a greenhouse gas",
            MCQ_QUESTION,
        ),
        False,
    )

    check(
        "MCQ: answer reasoning with option text",
        is_reading_question(
            "the answer is carbon dioxide because it traps heat",
            MCQ_QUESTION,
        ),
        False,
    )

    check(
        "Long answer: genuine response echoing keywords",
        is_reading_question(
            "Photosynthesis is important for life on Earth because it produces oxygen",
            LONG_ANSWER_QUESTION,
        ),
        False,
    )

    check(
        "Long answer: genuine response different words",
        is_reading_question(
            "Plants convert sunlight water and CO2 into glucose and oxygen through photosynthesis",
            LONG_ANSWER_QUESTION,
        ),
        False,
    )

    check(
        "Long answer: paraphrased response",
        is_reading_question(
            "It is the process where plants use sunlight and it is important for life",
            LONG_ANSWER_QUESTION,
        ),
        False,
    )

    check(
        "Short Q: legit answer 'The capital of France is Paris'",
        is_reading_question("The capital of France is Paris", SHORT_QUESTION),
        False,
    )

    check(
        "Long MCQ: says chosen option 'Right to Freedom option B'",
        is_reading_question(
            "I think it is Right to Freedom option B",
            LONG_MCQ_QUESTION,
        ),
        False,
    )

    check(
        "Long MCQ: says option text 'Right to Equality'",
        is_reading_question("Right to Equality", LONG_MCQ_QUESTION),
        False,
    )

    check(
        "Short utterance (< 4 words)",
        is_reading_question("next question please", MCQ_QUESTION),
        False,
    )

    check(
        "Empty transcript",
        is_reading_question("", MCQ_QUESTION),
        False,
    )

    check(
        "No current question",
        is_reading_question("Which of the following is not a greenhouse gas", None),
        False,
    )

    check(
        "Unrelated speech",
        is_reading_question(
            "I think the answer is related to the ozone layer and climate change",
            MCQ_QUESTION,
        ),
        False,
    )

    check(
        "Skip request",
        is_reading_question("can we skip this question and move on", MCQ_QUESTION),
        False,
    )

    check(
        "I don't know",
        is_reading_question("I dont know the answer can we skip", LONG_ANSWER_QUESTION),
        False,
    )

    # ═══════════════════════════════════════════════════
    print("\n" + "=" * 60)
    print("  detect_edge_case_signals() — Keyword fallback tests")
    print("=" * 60)

    def make_state(text: str) -> dict:
        return {"messages": [HumanMessage(content=text)]}

    print("\n-- Should detect reading_question --")

    check(
        "Keyword: 'the question says'",
        "reading_question" in detect_edge_case_signals(make_state("the question says something about greenhouse gases")),
        True,
    )

    check(
        "Keyword: 'the question is asking'",
        "reading_question" in detect_edge_case_signals(make_state("the question is asking about photosynthesis")),
        True,
    )

    check(
        "Keyword: 'it says here'",
        "reading_question" in detect_edge_case_signals(make_state("it says here which of the following")),
        True,
    )

    check(
        "Keyword: 'option a is'",
        "reading_question" in detect_edge_case_signals(make_state("option a is carbon dioxide and option b is methane")),
        True,
    )

    print("\n-- Should NOT detect reading_question --")

    check(
        "Normal answer: 'I think the answer is C'",
        "reading_question" in detect_edge_case_signals(make_state("I think the answer is C")),
        False,
    )

    check(
        "Normal answer: 'Photosynthesis converts sunlight'",
        "reading_question" in detect_edge_case_signals(make_state("Photosynthesis converts sunlight to glucose")),
        False,
    )

    check(
        "Skip request",
        "reading_question" in detect_edge_case_signals(make_state("skip this question")),
        False,
    )

    # ═══════════════════════════════════════════════════
    print("\n" + "=" * 60)
    total = passed + failed
    print(f"  RESULTS: {passed}/{total} passed, {failed} failed")
    print("=" * 60)

    return failed == 0


if __name__ == "__main__":
    success = run_tests()
    sys.exit(0 if success else 1)
