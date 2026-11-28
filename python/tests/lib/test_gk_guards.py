"""Tests for lib/gk_guards.py: safety filter, candidate selection, question repair, judge policy."""

import pytest

from lib.gk_guards import (
    build_judge_prompt,
    is_content_safe,
    judge_decision,
    normalize_question,
    parse_judge_result,
    question_problem,
    select_for_curation,
    unsupported_numbers,
)


class TestContentSafety:
    @pytest.mark.parametrize("headline", [
        "Geographical Indication tag granted to Kerala banana",
        "India's demographic dividend and the 2026 Census",
        "Photographic evidence admitted by Supreme Court in land case",
        "Nuclear plant explicit approval from AERB",
        "Graphic designer wins National Award",
    ])
    def test_ordinary_words_that_contain_a_blocked_stem_are_allowed(self, headline):
        assert is_content_safe(headline)

    @pytest.mark.parametrize("headline", [
        "Court hears voyeurism case against accused",
        "Police probe sexual assault on campus",
        "Nude photos leak: court orders takedown",
        "Channel shows graphic violence, regulator issues notice",
        "SC on obscene content on OTT platforms",
        "Man held for beheading of neighbour",
    ])
    def test_blocked_wording_is_still_blocked(self, headline):
        assert not is_content_safe(headline)

    def test_snippet_is_checked_too(self):
        assert not is_content_safe("Court order", "details of the sexual assault were read out")


class TestSelectForCuration:
    @staticmethod
    def art(source, n):
        return {"source": source, "title": f"{source}-{n}"}

    def test_every_source_gets_a_turn(self):
        articles = [self.art("a", i) for i in range(50)] + [self.art("b", i) for i in range(3)] + [self.art("c", 0)]
        picked = select_for_curation(articles, limit=10)
        assert {a["source"] for a in picked} == {"a", "b", "c"}
        assert [a["title"] for a in picked[:3]] == ["a-0", "b-0", "c-0"]

    def test_old_behaviour_would_have_shown_one_source(self):
        articles = [self.art("a", i) for i in range(60)] + [self.art("z", 0)]
        assert "z" not in {a["source"] for a in articles[:40]}
        assert "z" in {a["source"] for a in select_for_curation(articles, limit=40)}

    def test_respects_limit_and_handles_short_input(self):
        assert len(select_for_curation([self.art("a", i) for i in range(5)], limit=80)) == 5
        assert select_for_curation([], limit=80) == []

    def test_keeps_each_sources_own_order(self):
        picked = select_for_curation([self.art("a", 0), self.art("a", 1), self.art("b", 0), self.art("b", 1)], limit=4)
        assert [a["title"] for a in picked] == ["a-0", "b-0", "a-1", "b-1"]


class TestNormalizeQuestion:
    @staticmethod
    def q(options, answer):
        return {"text": "Which instrument sets the cost of borrowing?", "options": options, "correct_answer": answer, "explanation": "Because of the repo rate."}

    def test_letter_answer_becomes_option_text_and_prefixes_go(self):
        out = normalize_question(self.q(["A. Repo Rate", "B. CRR", "C. SLR", "D. Bank Rate"], "A"), seed="x")
        assert out["correct_answer"] == "Repo Rate"
        assert sorted(out["options"]) == ["Bank Rate", "CRR", "Repo Rate", "SLR"]

    def test_text_answer_with_prefix_is_matched(self):
        out = normalize_question(self.q(["A. 20", "B. 26", "C. 30", "D. 35"], "B. 26"), seed="x")
        assert out["correct_answer"] == "26"

    def test_answer_that_matches_nothing_is_rejected(self):
        assert normalize_question(self.q(["a1", "b2", "c3", "d4"], "zzz"), seed="x") is None

    def test_wrong_number_or_duplicate_options_are_rejected(self):
        assert normalize_question(self.q(["a", "b", "c"], "a"), seed="x") is None
        assert normalize_question(self.q(["a", "a", "c", "d"], "a"), seed="x") is None

    def test_shuffle_is_deterministic_per_seed(self):
        opts = ["one", "two", "three", "four"]
        assert normalize_question(self.q(opts, "A"), seed="s1")["options"] == normalize_question(self.q(opts, "A"), seed="s1")["options"]

    def test_key_position_is_spread_out(self):
        positions = []
        for i in range(400):
            out = normalize_question(self.q(["alpha", "bravo", "charlie", "delta"], "B"), seed=f"card-{i}")
            positions.append(out["options"].index(out["correct_answer"]))
        for pos in range(4):
            share = positions.count(pos) / len(positions)
            assert 0.15 < share < 0.35, (pos, share)

    def test_options_that_refer_to_each_other_keep_their_order(self):
        opts = ["Only A", "Only B", "Both A and B", "None of the above"]
        out = normalize_question(self.q(opts, "C"), seed="x")
        assert out["options"] == opts and out["correct_answer"] == "Both A and B"


class TestQuestionProblem:
    good = {"text": "Which Article deals with the Election Commission?", "options": ["Art 324", "Art 326", "Art 368", "Art 21"],
            "correct_answer": "Art 324", "explanation": "Article 324 vests superintendence of elections."}

    def test_good_question_has_no_problem(self):
        assert question_problem(self.good) is None

    @pytest.mark.parametrize("change, expected", [
        ({"text": ""}, "question text missing"),
        ({"options": ["a", "b", "c"]}, "needs 4 different options"),
        ({"correct_answer": "Art 99"}, "correct answer is not one of the options"),
        ({"explanation": ""}, "explanation missing"),
    ])
    def test_each_defect_is_named(self, change, expected):
        assert question_problem({**self.good, **change}) == expected


class TestUnsupportedNumbers:
    def test_year_that_is_not_in_the_source_is_reported(self):
        nugget = {"content": "Polls are in 2025.", "key_facts": ["The 403-member Assembly votes in February-March 2025."]}
        assert "2025" in unsupported_numbers(nugget, "The Assembly goes to polls in February-March next year.")

    def test_numbers_in_the_source_are_not_reported(self):
        nugget = {"content": "The deal is worth 5,000 crore in 2026.", "key_facts": []}
        assert unsupported_numbers(nugget, "A 5000 crore deal was signed in 2026.") == []

    def test_article_and_section_numbers_are_ignored(self):
        nugget = {"content": "", "key_facts": [], "why_clat_relevant": "Article 324 and Section 151", "questions": [{"text": "Article 324?", "options": [], "explanation": ""}]}
        assert unsupported_numbers(nugget, "nothing relevant") == []


class TestJudge:
    nugget = {"title": "SP offers 26 seats", "content": "c", "key_facts": ["f"], "nugget_type": "current_affairs",
              "why_clat_relevant": "Article 324", "questions": [{"text": "q?", "options": ["a", "b", "c", "d"], "correct_answer": "a", "explanation": "e"}]}

    def test_prompt_carries_story_source_and_hints(self):
        prompt = build_judge_prompt({**self.nugget, "content": "Polls in 2025."}, "polls next year", "UP polls: SP offers 26 seats")
        assert "UP polls: SP offers 26 seats" in prompt and "polls next year" in prompt and "2025" in prompt

    def test_parse_requires_all_flags(self):
        assert parse_judge_result(None) is None
        assert parse_judge_result({"same_story": True, "grounded": True}) is None
        assert parse_judge_result({"same_story": "yes", "grounded": True, "question_ok": True, "legal_refs_ok": True}) is None
        ok = parse_judge_result({"same_story": True, "grounded": True, "question_ok": True, "legal_refs_ok": False, "problems": ["x"], "why_clat_fixed": " Art 14 "})
        assert ok["why_clat_fixed"] == "Art 14" and ok["problems"] == ["x"]

    @pytest.mark.parametrize("flags, verdict", [
        ((True, True, True, True), "pass"),
        ((True, True, True, False), "pass"),     # a wrong legal reference is repaired, not dropped
        ((False, True, True, True), "drop"),
        ((True, False, True, True), "drop"),
        ((True, True, False, True), "drop"),
    ])
    def test_policy(self, flags, verdict):
        result = parse_judge_result(dict(zip(("same_story", "grounded", "question_ok", "legal_refs_ok"), flags)))
        assert judge_decision(result)[0] == verdict

    def test_unusable_answer_is_unverified(self):
        assert judge_decision(None)[0] == "unverified"
