"""CLAT: a wrong pick is not moved on without "Not quite" (server eval, 3 Dec 2026: three wrong answers advanced in
silence with a probe left). Helpers on the real phrasings from the eval, and the advance node on a state shaped like
the failing turn. No model calls."""
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.types import Command

import agents.exam_agent as ea
from agents.exam_agent import key_letter, student_choice

Q4 = {"question_id": "P30-Q4", "bloom_level": "evaluate", "correct_answer": "B",
      "options": ["Yes, any mistake voids it.", "No, both parties must be mistaken.", "Yes, he paid more.", "No, law."]}


def H(t):
    return HumanMessage(content=t)


def test_student_choice_reads_the_latest_pick():
    assert student_choice([H("A.")]) == "A"
    assert student_choice([H("B."), H("Actually, make that A. She should get full damages.")]) == "A"
    assert student_choice([H("Oh, he believed it was true, so it's not fraud. Back to B.")]) == "B"
    assert student_choice([H("Is it A then? Because it looked normal")]) == "A"
    assert student_choice([H("[Student selected option C]")]) == "C"
    assert student_choice([H("C."), H("Because he paid more than the car is worth.")]) == "C"


def test_article_a_is_not_a_pick():
    assert student_choice([H("A manufacturer owes a duty of care to the ultimate consumer.")]) is None
    assert student_choice([H("I think it was a false statement.")]) is None


def test_key_letter_from_letter_or_text():
    assert key_letter(Q4) == "B"
    assert key_letter({"correct_answer": "No, both parties must be mistaken.", "options": Q4["options"]}) == "B"
    assert key_letter({"correct_answer": "something else", "options": Q4["options"]}) is None


def _state(student_lines, examiner_lines=(), follow_ups=1, exam_type="clat_legal_reasoning", reason="answered"):
    msgs = [AIMessage(content="Question 4: Suppose Mr. Joshi believed... Take a look at the options on your screen.", id="q")]
    for i, s in enumerate(student_lines):
        msgs.append(H(s))
        if i < len(examiner_lines):
            msgs.append(AIMessage(content=examiner_lines[i], id=f"e{i}"))
    msgs.append(AIMessage(content="", id="adv", tool_calls=[{"id": "t1", "name": "advance_to_next_question",
                                                             "args": {"reason": reason}}]))
    return {"messages": msgs, "current_question": Q4, "current_index": 3, "total_questions": 10,
            "follow_up_count": follow_ups, "exam_type": exam_type, "exam_started": True, "questions": [Q4] * 10}


def _blocked(st):
    try:
        cmd = ea.advance_question(st)
    except KeyError:  # got past the guards into the real advance, which needs the exam's Redis keys
        return False
    return isinstance(cmd, Command) and cmd.goto == "agent" and "Not advanced" in str(cmd.update["messages"][0].content)


def test_wrong_pick_with_a_probe_left_is_blocked():
    st = _state(["C.", "Because he paid more than the car is worth."], ["Why did you choose C?"])
    assert _blocked(st)


def test_after_not_quite_the_advance_goes_through():
    st = _state(["C.", "Because he paid more.", "Still C."],
                ["Why did you choose C?", "Not quite. Look again at what the passage says about Mr. Sharma."], follow_ups=2)
    assert not _blocked(st)


def test_right_pick_and_workspace_are_not_touched():
    assert not _blocked((_state(["B.", "Both have to be mistaken."], ["Why did you choose B?"])))
    assert not _blocked((_state(["C.", "Because he paid more."], ["Why C?"], exam_type="general")))


def test_cap_reached_lets_it_go():
    st = _state(["C.", "Because he paid more."], ["Why did you choose C?"], follow_ups=2)
    assert not _blocked(st)


def test_partial_reason_is_blocked_too_but_a_skip_is_not():
    # the server eval's silent advances came with reason "partial"
    assert _blocked(_state(["C.", "Because he paid more."], ["Why did you choose C?"], reason="partial"))
    assert not _blocked(_state(["C.", "Skip this one."], ["Why did you choose C?"], reason="skipped"))
