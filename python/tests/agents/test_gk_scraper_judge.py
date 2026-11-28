"""Tests for the judge step and the question rule of the GK scraper (a fake judge model; nothing is called)."""

import json
import os

import pytest

# The module builds model clients at import time; give them dummy keys.
for _var in ("OPENAI_API_KEY", "DEEPINFRA_API_KEY", "CEREBRAS_API_KEY"):
    os.environ.setdefault(_var, "test-key")

from agents import gk_scraper_agent as gk  # noqa: E402


class FakeLLM:
    """Stands in for llm_judge. `answers` maps a card title to the JSON it should return (or an Exception)."""

    def __init__(self, answers):
        self.answers = answers
        self.prompts = []

    def invoke(self, messages):
        prompt = messages[0]["content"]
        self.prompts.append(prompt)
        for title, answer in self.answers.items():
            if f'"title": "{title}"' in prompt:
                if isinstance(answer, Exception):
                    raise answer
                return type("Resp", (), {"content": answer if isinstance(answer, str) else json.dumps(answer)})()
        raise AssertionError("no scripted answer for this prompt")


def question(answer="26"):
    return {"text": "How many seats did the SP offer?", "options": ["20", "26", "30", "35"], "correct_answer": answer, "explanation": "The SP offered 26 seats."}


def card(title, **extra):
    return {"title": title, "headline": "h", "content": "c" * 120, "key_facts": ["a", "b"], "why_clat_relevant": "Article 324 (Election Commission)",
            "nugget_type": "current_affairs", "source_text": "SP offered 26 seats for the 2027 polls.", "source_title": f"story {title}",
            "questions": [question()], **extra}


GOOD = {"same_story": True, "grounded": True, "question_ok": True, "legal_refs_ok": True, "problems": [], "why_clat_fixed": ""}


def run(nuggets, answers, monkeypatch, fail_open=False):
    fake = FakeLLM(answers)
    monkeypatch.setattr(gk, "llm_judge", fake)
    monkeypatch.setattr(gk, "_audit_data", {})
    if fail_open:
        monkeypatch.setenv("GK_JUDGE_FAIL_OPEN", "1")
    else:
        monkeypatch.delenv("GK_JUDGE_FAIL_OPEN", raising=False)
    out = gk.judge_nuggets(gk.GKScraperState(nuggets=nuggets))
    return out.get("nuggets", []), gk._audit_data["judge"], fake


def test_passing_card_is_kept_and_marked(monkeypatch):
    kept, audit, _ = run([card("UP polls")], {"UP polls": GOOD}, monkeypatch)
    assert [n["title"] for n in kept] == ["UP polls"] and kept[0]["judge"]["verdict"] == "pass"
    assert audit["passed"] == 1 and audit["dropped"] == []


@pytest.mark.parametrize("flag, reason", [("same_story", "different story"), ("grounded", "not supported"), ("question_ok", "answer key")])
def test_each_failing_flag_drops_the_card_and_says_why(monkeypatch, flag, reason):
    bad = {**GOOD, flag: False, "problems": ["the year is wrong"]}
    kept, audit, _ = run([card("A")], {"A": bad}, monkeypatch)
    assert kept == [] and reason in audit["dropped"][0]["reasons"][0] and audit["dropped"][0]["problems"] == ["the year is wrong"]


def test_wrong_legal_reference_is_repaired_not_dropped(monkeypatch):
    fixed = "Article 324 (superintendence of elections) and the Representation of the People Act, 1951 apply here."
    kept, audit, _ = run([card("A")], {"A": {**GOOD, "legal_refs_ok": False, "why_clat_fixed": fixed}}, monkeypatch)
    assert kept[0]["why_clat_relevant"] == fixed and kept[0]["judge"]["why_clat_before"].startswith("Article 324 (Election")
    assert audit["why_clat_repaired"] == 1


def test_judge_failure_drops_the_card_unless_fail_open(monkeypatch):
    kept, audit, _ = run([card("A")], {"A": RuntimeError("DeepInfra is down")}, monkeypatch)
    assert kept == [] and audit["unverified"] == 1 and audit["dropped"][0]["reasons"] == ["judge unavailable"]
    kept, audit, _ = run([card("A")], {"A": RuntimeError("DeepInfra is down")}, monkeypatch, fail_open=True)
    assert len(kept) == 1 and kept[0]["judge"]["verdict"] == "unverified" and kept[0]["judge"]["error"].startswith("RuntimeError")


def test_unparseable_answer_is_retried_then_unverified(monkeypatch):
    kept, audit, fake = run([card("A")], {"A": "I cannot answer in JSON"}, monkeypatch)
    assert kept == [] and len(fake.prompts) == gk.JUDGE_ATTEMPTS and audit["unverified"] == 1


def test_judge_sees_the_source_text_and_the_suspicious_year(monkeypatch):
    _, _, fake = run([card("A", content="The polls are in 2025. " + "c" * 100)], {"A": GOOD}, monkeypatch)
    assert "SP offered 26 seats for the 2027 polls." in fake.prompts[0] and "2025" in fake.prompts[0]


def test_several_cards_are_judged_independently(monkeypatch):
    kept, audit, _ = run([card("A"), card("B"), card("C")], {"A": GOOD, "B": {**GOOD, "grounded": False}, "C": GOOD}, monkeypatch)
    assert [n["title"] for n in kept] == ["A", "C"] and audit["input"] == 3 and len(audit["dropped"]) == 1


def test_error_text_and_cost_are_recorded(monkeypatch):
    class Cut(Exception):
        completion = type("C", (), {"usage": {"estimated_cost": 0.0129}})()

    _, audit, _ = run([card("A")], {"A": Cut("length limit reached")}, monkeypatch)
    assert "Cut" in audit["dropped"][0]["error"] and audit["estimated_cost_usd"] == pytest.approx(0.0258)  # two attempts


def test_nothing_to_judge_is_a_no_op(monkeypatch):
    monkeypatch.setattr(gk, "llm_judge", FakeLLM({}))
    assert gk.judge_nuggets(gk.GKScraperState(nuggets=[])) == {}


class TestQualityGateQuestionRule:
    def gate(self, monkeypatch, nugget):
        monkeypatch.setattr(gk, "_audit_data", {})
        return gk.quality_gate(gk.GKScraperState(nuggets=[nugget])).get("nuggets", [])

    def test_card_with_a_good_question_passes(self, monkeypatch):
        assert len(self.gate(monkeypatch, card("A"))) == 1

    def test_card_without_a_question_is_dropped(self, monkeypatch):
        assert self.gate(monkeypatch, card("A", questions=[])) == []

    def test_answer_not_among_options_is_dropped(self, monkeypatch):
        assert self.gate(monkeypatch, card("A", questions=[question(answer="99")])) == []


def test_question_cleaning_repairs_letter_keys_and_prefixes():
    nugget = {"title": "T", "questions": [
        {"text": "Which is right?", "options": ["A. one", "B. two", "C. three", "D. four"], "correct_answer": "B", "explanation": "because two"},
        {"text": "Broken question here", "options": ["x", "y"], "correct_answer": "x", "explanation": "no"},
    ]}
    gk._clean_questions(nugget)
    assert len(nugget["questions"]) == 1 and nugget["questions"][0]["correct_answer"] == "two"
    assert sorted(nugget["questions"][0]["options"]) == ["four", "one", "three", "two"]


def test_graph_runs_the_judge_between_writing_and_the_gate():
    graph = gk.build_gk_scraper_graph().get_graph()
    edges = {(e.source, e.target) for e in graph.edges}
    assert ("generate_nuggets", "judge_nuggets") in edges and ("judge_nuggets", "quality_gate") in edges
    assert ("generate_nuggets", "quality_gate") not in edges
