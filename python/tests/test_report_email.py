"""services/report_email.py: content of the report email, and that sending never breaks correction."""
from types import SimpleNamespace

import pytest

from services import report_email as re_mod


def _report(score=83.0):
    return SimpleNamespace(
        total_score=score,
        overall_feedback="Solid grasp of the basics. Inference was weaker. A third sentence that is dropped.",
        weaknesses=["Explaining themes beyond the literal", "Keeping questions apart", "third, dropped"],
        study_recommendations=["Practise linking a character's actions to the theme", "second, dropped"],
    )


class FakeRedis:
    def __init__(self):
        self.keys = {}

    def set(self, k, v, nx=False, ex=None):
        if nx and k in self.keys:
            return None
        self.keys[k] = v
        return True

    def delete(self, k):
        self.keys.pop(k, None)


def test_build_email_content():
    subject, body, text = re_mod.build_email(
        name="Asha", product="WORKSPACE", title="short story.pdf", score=83.4, grade="A",
        summary=_report().overall_feedback, weaknesses=_report().weaknesses,
        recommendations=_report().study_recommendations, link="https://www.voxam.in/exam/s1/results",
    )
    assert subject == "Your report for short story.pdf: 83%"
    assert "Grade A" in body and "#5B8DEF" in body          # workspace blue
    assert "third, dropped" not in body and "second, dropped" not in body
    assert "A third sentence" not in text                     # summary cut to two sentences
    assert "https://www.voxam.in/exam/s1/results" in text
    assert "—" not in body + text                             # no em dashes in copy


def test_build_email_escapes_and_uses_clat_amber():
    _, body, _ = re_mod.build_email(
        name=None, product="CLAT", title="<script>x</script>", score=50, grade="C",
        summary="", weaknesses=[], recommendations=[], link="https://x/y",
    )
    assert "<script>" not in body and "&lt;script&gt;" in body
    assert "#E8C547" in body


def test_skips_without_api_key(monkeypatch):
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    assert re_mod.send_report_email(exam_id="s1", user_id="u1", report=_report()) is False


def test_sends_once_and_never_raises(monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "re_test")
    monkeypatch.setattr(re_mod, "_lookup", lambda e, u: {"email": "a@b.c", "name": "A", "product": "WORKSPACE", "title": "Doc"})
    calls = []

    def fake_post(url, headers, json, timeout):
        calls.append(json)
        return SimpleNamespace(status_code=200, text="ok")

    monkeypatch.setattr(re_mod.httpx, "post", fake_post)
    r = FakeRedis()
    assert re_mod.send_report_email(exam_id="s1", user_id="u1", report=_report(), redis_client=r) is True
    assert re_mod.send_report_email(exam_id="s1", user_id="u1", report=_report(), redis_client=r) is False
    assert len(calls) == 1 and calls[0]["to"] == ["a@b.c"]


def test_rejection_clears_flag_and_does_not_raise(monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "re_test")
    monkeypatch.setattr(re_mod, "_lookup", lambda e, u: {"email": "a@b.c", "name": None, "product": "CLAT", "title": None})
    monkeypatch.setattr(re_mod.httpx, "post", lambda *a, **k: SimpleNamespace(status_code=403, text="domain not verified"))
    r = FakeRedis()
    assert re_mod.send_report_email(exam_id="s2", user_id="u1", report=_report(), redis_client=r) is False
    assert "report_emailed:s2" not in r.keys                  # a later retry may try again


def test_lookup_failure_does_not_raise(monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "re_test")

    def boom(e, u):
        raise RuntimeError("db down")

    monkeypatch.setattr(re_mod, "_lookup", boom)
    assert re_mod.send_report_email(exam_id="s3", user_id="u1", report=_report()) is False


@pytest.mark.parametrize("score,grade", [(95, "A+"), (83, "A"), (61, "B"), (10, "F")])
def test_grade_bands(score, grade):
    assert re_mod._grade(score) == grade
