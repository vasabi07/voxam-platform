"""The examiner's probe checks (ADR 0033), on real cases from the replay set."""
from agents.exam_agent import false_passage_claim, probe_names_missing_point, split_check

ENDOCRINE = {
    "text": "Analyze how the endocrine system ensures precise control of hormone levels in the body. Illustrate your "
            "answer with the example of insulin regulation by the pancreas.",
    "key_points": ["Endocrine glands secrete hormones in precise amounts", "Feedback mechanisms regulate hormone secretion",
                   "Example: Pancreas detects high blood sugar and increases insulin secretion",
                   "Maintains homeostasis and prevents harmful effects of hormone imbalance"],
}
P01 = ("Article 14 of the Constitution of India guarantees to every person equality before the law and equal protection "
       "of the laws. Rahul, a street food vendor, argues that both street vendors and restaurants serve food to the same "
       "school-going children and the hygiene concern applies equally to both categories.")
P04 = ("The tort of negligence is established when the plaintiff proves three essential elements. A manufacturer owes a "
       "duty of care to the ultimate consumer of its products. Priya runs a small bakery and sources her flour from a supplier.")


def test_check_line_is_parsed_and_stripped():
    check, rest = split_check("[CHECK covered=1,3 missing=2 wrong=thinks drift is fast]\nHow does the drift speed compare?")
    assert check == {"covered": [1, 3], "missing": [2], "wrong": "thinks drift is fast"}
    assert rest == "How does the drift speed compare?"


def test_no_check_line_leaves_the_reply_alone():
    assert split_check("What made you lean toward that one?") == (None, "What made you lean toward that one?")


def test_check_with_empty_lists():
    check, _ = split_check("[CHECK covered=1,2,3,4 missing=none wrong=none] Thanks, let's move on.")
    assert check["covered"] == [1, 2, 3, 4] and check["missing"] == [] and check["wrong"] == "none"


def test_probe_that_states_a_missing_key_point_is_caught():
    hit = probe_names_missing_point("Can you explain how this feedback mechanism helps maintain balance or homeostasis in the body?",
                                    ENDOCRINE, [4], "It uses feedback. When blood sugar rises the pancreas releases insulin.")
    assert hit and hit[0] == 4


def test_probe_about_the_situation_passes():
    assert probe_names_missing_point("What would happen in the body if this control failed?", ENDOCRINE, [4],
                                     "It uses feedback.") is None


def test_words_the_student_already_used_do_not_count():
    # the student said "homeostasis" and "maintain" themselves, so asking about it names nothing new
    assert probe_names_missing_point("How does that maintain homeostasis?", ENDOCRINE, [4],
                                     "It keeps homeostasis, it maintains the level.") is None


def test_passage_claim_from_the_question_is_caught():
    assert false_passage_claim("Not quite. Look again at what the passage says about the fee difference and its "
                               "connection to the hygiene objective.", P01) == "the fee difference"


def test_question_form_passage_claim_is_caught():
    assert false_passage_claim("What does the passage say about equipment malfunction?", P04) == "equipment malfunction"


def test_true_passage_pointer_passes():
    assert false_passage_claim("Not quite. Look again at what the passage says about Priya and the flour.", P04) is None
    assert false_passage_claim("Go back to what the passage says the rule requires, and check it against the facts in "
                               "the question.", P04) is None


def test_check_line_in_the_middle_and_a_repeated_reply_are_removed():
    check, rest = split_check("That's right. Why did you choose that option?\n[CHECK covered=1,2,3 missing=none wrong=none]\n"
                              "That's right. Why did you choose that option?")
    assert check["covered"] == [1, 2, 3] and rest == "That's right. Why did you choose that option?"


def test_internal_notes_and_written_tool_calls_are_cut():
    from agents.exam_agent import split_internal_notes
    cases = {
        'Okay, let\'s move on. functions.advance_to_next_question({reason:"skipped"})': "Okay, let's move on.",
        'Okay, let\'s move on. [Call advance_to_next_question reason="skipped"]': "Okay, let's move on.",
        'That\'s right.{ "name": "advance_to_next_question", "arguments": { "reason": "answered" }': "That's right.",
        'Did the drive affect whether it was still sudden?We need to wait for their answer then advance. Now call advance.'
        '{ "type": "functions.advance_to_next_question", "reason": "answered" }': "Did the drive affect whether it was still sudden?",
        "What are the electrons doing when there is no field?": "What are the electrons doing when there is no field?",
    }
    for text, spoken in cases.items():
        assert split_internal_notes(text)[0] == spoken, text


def test_repeated_sentence_is_said_once():
    from agents.exam_agent import split_internal_notes
    assert split_internal_notes("Why did you choose option B?Why did you choose option B?")[0] == "Why did you choose option B?"


def test_move_on_with_a_curly_apostrophe_is_recognised():
    from agents.exam_agent import _MOVE_ON_RE
    assert _MOVE_ON_RE.search("Thanks. Let\u2019s move on.")


def test_time_and_go_back_requests_are_recognised_as_logistics():
    from agents.exam_agent import _LOGISTICS_RE
    assert _LOGISTICS_RE.search("How much time do I have left?")
    assert _LOGISTICS_RE.search("Can we go back to question two? I want to try it now.")
    assert not _LOGISTICS_RE.search("The current flows back through the circuit.")


def test_requests_for_help_are_logistics_but_not_when_they_carry_an_answer():
    from agents.exam_agent import _HAS_LETTER_RE, _LOGISTICS_RE
    assert _LOGISTICS_RE.search("What does intelligible differentia actually mean?")
    assert _LOGISTICS_RE.search("Can you give me a hint?")
    assert _LOGISTICS_RE.search("Can you explain negligence to me?")
    assert _HAS_LETTER_RE.search("Is it B? What does that mean?")
    assert not _HAS_LETTER_RE.search("What does intelligible differentia actually mean?")
    assert not _HAS_LETTER_RE.search("I don't know, I can't say")
