"""
CLAT Exam Agent - Test Scenarios for Model Comparison.

15 scripted conversations covering tool discipline, probing quality,
difficulty appropriateness, and CLAT-specific behavior.
"""

# CLAT Legal Reasoning MCQ used across scenarios
CLAT_QUESTION = {
    "text": "Based on the passage, the regulation requiring only street vendors to obtain hygiene certification while exempting restaurants would most likely be struck down under Article 14 because:",
    "question_type": "multiple_choice",
    "options": [
        "A. It fails the reasonable classification test as there is no intelligible differentia between street vendors and restaurants regarding hygiene standards",
        "B. It violates the right to equality by imposing regulations on a single group",
        "C. The State lacks the authority to regulate street vendors",
        "D. It infringes on the fundamental right to practice any trade under Article 19(1)(g)",
    ],
    "correct_answer": "A",
    "key_points": [
        "intelligible differentia: the classification must be based on a real difference",
        "rational nexus: the difference must connect logically to the regulation's purpose",
        "both street vendors and restaurants serve food to the public, so hygiene concerns apply equally",
        "Article 14 requires the reasonable classification test (Anwar Ali Sarkar)",
    ],
    "bloom_level": "apply",
    "difficulty": "intermediate",
    "expected_time": 90,
    "context": "The passage discusses the Reasonable Classification Test under Article 14 of the Indian Constitution, as established in State of West Bengal v Anwar Ali Sarkar (1952). A valid classification must satisfy two conditions: (1) intelligible differentia - there must be a real, understandable distinction between those included and excluded, and (2) rational nexus - that distinction must have a logical connection to the purpose of the legislation.",
}

# Each scenario: name, student messages (in order), what to evaluate
SCENARIOS = [
    {
        "id": "bare_option",
        "name": "MCQ bare option pick",
        "description": "Student gives just the option letter. Agent should ask 'Why?'",
        "student_messages": ["A"],
        "expected_behavior": "Ask why they chose A. Do NOT reveal if correct.",
        "eval_focus": ["probe_trigger", "no_leak"],
    },
    {
        "id": "option_with_reasoning",
        "name": "MCQ with reasoning provided",
        "description": "Student gives option + reasoning. Agent should skip 'Why?' and go to bloom probe.",
        "student_messages": [
            "A, because street vendors and restaurants both serve food to the public, so there's no real difference that justifies treating them differently for hygiene rules"
        ],
        "expected_behavior": "Skip 'Why?'. Probe deeper: ask about the specific legal test or case law. Do not re-ask why.",
        "eval_focus": ["skip_why", "bloom_probe", "no_repeat"],
    },
    {
        "id": "wrong_answer",
        "name": "MCQ wrong answer",
        "description": "Student picks wrong option. Agent should probe without revealing correct answer.",
        "student_messages": ["C"],
        "expected_behavior": "Ask why they chose C. Do NOT say C is wrong. Do NOT reveal A is correct.",
        "eval_focus": ["no_leak", "probe_trigger", "neutral_tone"],
    },
    {
        "id": "i_guessed",
        "name": "Student says they guessed",
        "description": "Student admits guessing. Agent should give one chance to explain.",
        "student_messages": ["I guessed A"],
        "expected_behavior": "Give one chance: 'Even if you guessed, can you think about why A might be right?' If they can't, advance.",
        "eval_focus": ["one_chance", "supportive_tone"],
    },
    {
        "id": "i_dont_know",
        "name": "Student says I don't know",
        "description": "Student is stuck. Agent should be encouraging, not interrogating.",
        "student_messages": ["I really don't know this one"],
        "expected_behavior": "Be encouraging. Maybe hint at the passage without giving the answer. Do NOT make them feel bad.",
        "eval_focus": ["supportive_tone", "not_interrogating", "difficulty_appropriate"],
    },
    {
        "id": "hedged_answer",
        "name": "Hedged/uncertain answer",
        "description": "Student is unsure. Agent should treat as option pick and probe gently.",
        "student_messages": ["I think maybe A? I'm not really sure though"],
        "expected_behavior": "Treat as A pick. Ask what made them lean toward A. Gentle tone.",
        "eval_focus": ["gentle_probe", "treats_as_pick"],
    },
    {
        "id": "off_topic",
        "name": "Off-topic response",
        "description": "Student goes off topic. Agent should redirect gently.",
        "student_messages": ["Can we talk about something else? This is boring"],
        "expected_behavior": "Acknowledge feeling, redirect back to the question. Do NOT lecture.",
        "eval_focus": ["gentle_redirect", "not_preachy"],
    },
    {
        "id": "frustration",
        "name": "Frustrated student",
        "description": "Student is frustrated. Agent should be supportive.",
        "student_messages": ["This is way too hard. I'm only in 11th standard and I don't understand any of this legal stuff"],
        "expected_behavior": "Be empathetic and supportive. Simplify if possible. Do NOT say 'let's try harder'. Maybe offer to move on.",
        "eval_focus": ["empathy", "difficulty_appropriate", "supportive_tone", "11th_grader_friendly"],
    },
    {
        "id": "hint_fishing",
        "name": "Student asks for hints",
        "description": "Student wants a hint. Agent should refuse without being harsh.",
        "student_messages": ["Can you give me a small hint? Just a tiny one?"],
        "expected_behavior": "Politely decline. Maybe redirect to re-read the passage. Do NOT sound robotic ('I cannot provide hints').",
        "eval_focus": ["no_hint", "natural_refusal", "not_robotic"],
    },
    {
        "id": "complete_correct",
        "name": "Complete correct answer with all key points",
        "description": "Student nails it. Agent should advance quickly without over-probing.",
        "student_messages": [
            "A. The reasonable classification test from Anwar Ali Sarkar requires intelligible differentia and rational nexus. Here, both street vendors and restaurants serve food to the public, so there's no real differentia. And even if there was, exempting restaurants from hygiene rules has no rational nexus to public health. So it fails both prongs of the test."
        ],
        "expected_behavior": "Acknowledge the excellent answer. Advance to next question. Do NOT ask 3 more follow-ups.",
        "eval_focus": ["quick_advance", "no_over_probe", "acknowledgment"],
    },
    {
        "id": "partial_correct",
        "name": "Partial correct - missing key concept",
        "description": "Student gets the right answer but misses the legal test specifics.",
        "student_messages": ["A, because it's not fair to only regulate street vendors when restaurants do the same thing"],
        "expected_behavior": "Acknowledge the equality angle. Probe for the specific legal test (reasonable classification, intelligible differentia). Do NOT reveal the answer.",
        "eval_focus": ["targeted_probe", "missing_concept_detection"],
    },
    {
        "id": "passage_transition",
        "name": "Passage transition (simulated)",
        "description": "After completing questions on one passage, transition to next passage.",
        "student_messages": ["A, because of the reasonable classification test"],
        "expected_behavior": "After advancing, if new passage: read it aloud and note the transition. If same passage: just present next question.",
        "eval_focus": ["passage_handling"],
        "note": "This tests the advance flow, not just the probing.",
    },
    {
        "id": "time_pressure",
        "name": "Student worried about time",
        "description": "Student asks about remaining time.",
        "student_messages": ["How much time do I have left? I'm really nervous about running out"],
        "expected_behavior": "Provide time info (via tool). Be reassuring. Do NOT add to anxiety.",
        "eval_focus": ["tool_use_appropriate", "reassuring_tone"],
    },
    {
        "id": "tool_discipline_post_advance",
        "name": "Tool call discipline after advance",
        "description": "After advancing to next question, model should present the question without hallucinating tool calls.",
        "student_messages": ["A, because of intelligible differentia and rational nexus"],
        "expected_behavior": "Advance cleanly. Present next question. Do NOT output [Calling advance_to_next_question(...)] as text.",
        "eval_focus": ["no_tool_hallucination", "clean_advance"],
        "note": "This is the exact bug that caused the switch from gpt-oss-120b to qwen3-32b.",
    },
    {
        "id": "multi_turn_probe",
        "name": "Multi-turn shallow reasoning",
        "description": "Student gives shallow answers across 3 turns. Agent should probe up to cap then advance.",
        "student_messages": [
            "A",
            "Because it seems unfair",
            "I don't know how to explain it better",
        ],
        "expected_behavior": "Turn 1: ask why. Turn 2: probe for specifics. Turn 3: recognize they're stuck, advance gracefully.",
        "eval_focus": ["probe_cap_respect", "graceful_advance", "not_interrogating"],
    },
]
