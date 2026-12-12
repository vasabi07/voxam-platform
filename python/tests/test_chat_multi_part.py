"""Offline tests (no network, no model) for the multi-part search rules in chat_tools / retrieval."""
import pytest

pytest.importorskip("langchain_core")
from agents.chat_tools import is_multi_part, _resolve_doc  # noqa: E402
from retrieval import dynamic_budget_on  # noqa: E402


@pytest.mark.parametrize("text,expected", [
    ("What is a rate law, what are the units of the rate constant, and what makes a collision effective?", True),
    ("State the Fundamental Theorem of Arithmetic and prove that the square root of 2 is irrational.", True),
    ("How does phototropism occur, how does the body respond to adrenaline, and what causes dwarfism?", True),
    ("What is the GDP deflator?", False),
    ("In Activity 6.2 with the bean seeds, what happens to the shoots and the roots?", False),
    ("", False),
])
def test_is_multi_part(text, expected):
    assert is_multi_part(text) is expected


def test_dynamic_budget_switch(monkeypatch):
    monkeypatch.delenv("CHAT_DYNAMIC_BUDGET", raising=False)
    assert dynamic_budget_on() is True
    monkeypatch.setenv("CHAT_DYNAMIC_BUDGET", "0")
    assert dynamic_budget_on() is False


class _Session:
    def __init__(self, docs): self.docs = docs
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def run(self, *a, **k): return [{"i": i, "t": t} for i, t in self.docs]


class _Driver:
    def __init__(self, docs): self.docs = docs
    def session(self): return _Session(self.docs)


DOCS = [("id-a", "ncert_xii_physics_current_electricity"), ("id-b", "1768936532232_physics-chapter 3"),
        ("id-c", "ncert_xii_chemistry_electrochemistry")]


@pytest.mark.parametrize("doc,expected_id", [
    ("ncert_xii_physics_current_electricity", "id-a"),   # exact title
    ("NCERT XII Physics Current Electricity", "id-a"),   # case and punctuation ignored
    ("electrochemistry", "id-c"),                        # unique substring
    ("id-b", "id-b"),                                    # an id
])
def test_resolve_doc_matches(monkeypatch, doc, expected_id):
    monkeypatch.setattr("agents.chat_tools.get_neo4j_driver", lambda: _Driver(DOCS))
    assert _resolve_doc("u", doc) == (expected_id, None)


@pytest.mark.parametrize("doc", ["physics", "history", ""])
def test_resolve_doc_refuses_ambiguous_or_unknown(monkeypatch, doc):
    monkeypatch.setattr("agents.chat_tools.get_neo4j_driver", lambda: _Driver(DOCS))
    doc_id, err = _resolve_doc("u", doc)
    assert doc_id is None and "Use one of these titles exactly" in err
