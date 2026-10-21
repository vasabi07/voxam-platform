"""
Unit tests for the deterministic parts of the correction agent:
difficulty buckets and CLAT marking. No network; the LLM is stubbed.
"""
import json
from unittest.mock import MagicMock, patch

from agents import correction_agent as ca
from agents.correction_agent import CorrectionInput, TextAttempt


def _mcq(qid: str, correct: str, difficulty: str) -> dict:
    return {
        "question_id": qid,
        "text": f"Question {qid}",
        "question_type": "multiple_choice",
        "options": ["A. a", "B. b", "C. c", "D. d"],
        "correct_answer": correct,
        "difficulty": difficulty,
        "bloom_level": "apply",
        "tested_concepts": ["consent"],
    }


def _stub_llm(payload: dict) -> MagicMock:
    llm = MagicMock()
    llm.bind.return_value = llm
    llm.invoke.return_value = MagicMock(content=json.dumps(payload))
    return llm


class TestDifficultyScores:
    def test_foundation_maps_to_basic(self):
        out = ca._difficulty_scores([("foundation", 1.0), ("foundation", 0.0)])
        assert out == {"basic_score": 50.0, "intermediate_score": None, "advanced_score": None}

    def test_basic_and_foundation_share_bucket(self):
        out = ca._difficulty_scores([("basic", 1.0), ("Foundation", 0.0), ("advanced", 1.0)])
        assert out["basic_score"] == 50.0
        assert out["advanced_score"] == 100.0
        assert out["intermediate_score"] is None

    def test_unknown_labels_ignored(self):
        out = ca._difficulty_scores([("", 1.0), ("hard", 1.0)])
        assert out == {"basic_score": None, "intermediate_score": None, "advanced_score": None}


class TestTextCorrectionMarks:
    def _input(self, exam_type: str) -> CorrectionInput:
        questions = [
            _mcq("q1", "A", "foundation"),
            _mcq("q2", "B", "foundation"),
            _mcq("q3", "C", "intermediate"),
            _mcq("q4", "D", "advanced"),
        ]
        attempts = [
            TextAttempt(question_id="q1", question_index=0, selected_option="A"),  # correct
            TextAttempt(question_id="q2", question_index=1, selected_option="C"),  # wrong
            TextAttempt(question_id="q3", question_index=2, selected_option="C"),  # correct
            TextAttempt(question_id="q4", question_index=3),                       # skipped
        ]
        return CorrectionInput(
            exam_id="e1", qp_id="qp1", user_id="u1", thread_id="t1",
            exam_type=exam_type, interface="text",
            questions=questions, text_attempts=attempts, total_questions=4,
        )

    def test_clat_negative_marking(self):
        with patch.object(ca, "llm", _stub_llm({})):
            report = ca.generate_correction_report(self._input("clat_mock"))
        assert report.questions_correct == 2
        assert report.questions_wrong == 1
        assert report.questions_attempted == 3
        assert report.marks_obtained == 1.75  # 2 * 1 - 1 * 0.25
        assert report.max_marks == 4.0
        assert report.basic_score == 50.0
        assert report.intermediate_score == 100.0
        assert report.advanced_score == 0.0

    def test_non_clat_has_no_marks(self):
        with patch.object(ca, "llm", _stub_llm({})):
            report = ca.generate_correction_report(self._input("general"))
        assert report.marks_obtained is None
        assert report.max_marks is None
        assert report.questions_correct == 2

    def test_llm_cannot_override_marks(self):
        stub = _stub_llm({"marks_obtained": 99, "total_score": 100, "questions_correct": 4})
        with patch.object(ca, "llm", stub):
            report = ca.generate_correction_report(self._input("clat_mock"))
        assert report.marks_obtained == 1.75
        assert report.questions_correct == 2
        assert report.total_score == 50.0


class TestVoiceDifficulty:
    def test_foundation_not_nulled_on_voice_path(self):
        llm_report = {
            "total_score": 0, "questions_attempted": 2, "questions_correct": 0,
            "bloom_breakdown": {}, "overall_feedback": "ok",
            "question_results": [
                {"question_index": 0, "question_text": "q", "bloom_level": "apply",
                 "difficulty": "foundation", "user_answer_summary": "", "score": 1.0, "feedback": ""},
                {"question_index": 1, "question_text": "q", "bloom_level": "apply",
                 "difficulty": "advanced", "user_answer_summary": "", "score": 0.0, "feedback": ""},
            ],
        }
        inp = CorrectionInput(
            exam_id="e1", qp_id="qp1", user_id="u1", thread_id="t1",
            exam_type="clat_legal_reasoning", questions=[], messages=[], total_questions=2,
        )
        with patch.object(ca, "llm", _stub_llm(llm_report)):
            report = ca.generate_correction_report(inp)
        assert report.basic_score == 100.0
        assert report.advanced_score == 0.0
        assert report.intermediate_score is None


class TestQuestionIndexes:
    def test_one_based_shifted(self):
        assert ca._index_offset([1, 2, 3], 3) == 1

    def test_zero_based_untouched(self):
        assert ca._index_offset([0, 1, 2], 3) == 0

    def test_partial_one_based_shifted(self):
        # Student skipped Q2; LLM reported Q1 and Q3 as 1 and 3.
        assert ca._index_offset([1, 3], 3) == 1

    def test_out_of_range_untouched(self):
        assert ca._index_offset([1, 4], 3) == 0

    def test_text_path_aligns_one_based_llm_feedback(self):
        llm = {"question_results": [
            {"question_index": i + 1, "feedback": f"fb{i}"} for i in range(4)
        ]}
        inp = TestTextCorrectionMarks()._input("clat_mock")
        with patch.object(ca, "llm", _stub_llm(llm)):
            report = ca.generate_correction_report(inp)
        assert [qr.feedback for qr in report.question_results] == ["fb0", "fb1", "fb2", "fb3"]


class TestMasteryScoreMap:
    def test_matches_by_index_not_position(self):
        from services.mastery_service import build_score_map
        questions = [{"question_id": "a"}, {"question_id": "b"}, {"question_id": "c"}]
        # Report skipped question b, so positions and indexes disagree.
        results = [{"question_index": 0, "score": 1.0}, {"question_index": 2, "score": 0.0}]
        m = build_score_map(questions, results)
        assert set(m) == {"a", "c"}
        assert m["c"]["score"] == 0.0

    def test_falls_back_to_position(self):
        from services.mastery_service import build_score_map
        questions = [{"question_id": "a"}, {"question_id": "b"}]
        m = build_score_map(questions, [{"score": 0.5}, {"question_index": 9, "score": 1.0}])
        assert m["a"]["score"] == 0.5 and m["b"]["score"] == 1.0


class TestPromptQuestions:
    def test_passage_sent_once(self):
        passage = "A long passage. " * 50
        qs = [
            {**_mcq(f"q{i}", "A", "foundation"), "section": "english",
             "passage_id": "p1", "passage_text": passage, "context": passage}
            for i in range(5)
        ]
        out = ca._questions_json_for_prompt(qs)
        assert out.count("A long passage.") == 50  # one copy, not ten
        data = json.loads(out)
        assert list(data["passages"]) == ["p1"]
        assert [q["question_index"] for q in data["questions"]] == [0, 1, 2, 3, 4]
        assert "passage_text" not in data["questions"][0]

    def test_section_copied_to_results(self):
        inp = TestTextCorrectionMarks()._input("clat_mock")
        for q, sec in zip(inp.questions, ["english", "english", "legal_reasoning", "quant"]):
            q["section"] = sec
        with patch.object(ca, "llm", _stub_llm({})):
            report = ca.generate_correction_report(inp)
        assert [qr.section for qr in report.question_results] == ["english", "english", "legal_reasoning", "quant"]


class TestVoiceParseFailure:
    def test_unparseable_response_raises(self):
        import pytest
        llm = MagicMock()
        llm.bind.return_value = llm
        llm.invoke.return_value = MagicMock(content="not json at all")
        inp = CorrectionInput(
            exam_id="e1", qp_id="qp1", user_id="u1", thread_id="t1",
            questions=[], messages=[], total_questions=0,
        )
        with patch.object(ca, "llm", llm), pytest.raises(ca.CorrectionGenerationError):
            ca.generate_correction_report(inp)
