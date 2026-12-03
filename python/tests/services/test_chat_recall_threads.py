"""Recall routes through chat summaries (docs/decisions/0030): the thread text, the thread chooser and the
two-stage flow. No services: the database calls are stubbed."""

import asyncio
from datetime import datetime, timedelta

import pytest

import services.chat_recall as cr

NOW = datetime(2026, 12, 2, 12, 0)


def row(tid, dist, days_ago=0):
    return {"id": tid, "dist": dist, "last": NOW - timedelta(days=days_ago), "title": tid}


# ---- the text that stands for a chat ----------------------------------------------------------------

MEM = {"goal": "revise control and coordination", "student_facts": [], "topics": ["reflex arc", "cerebellum"],
       "checks": [], "key_points": [], "pending": [], "narrative": "Covered reflexes and the brain.",
       "updated_at": None, "turns_folded": 2}


def test_signature_has_title_and_memory():
    text = cr.thread_signature("Reflex arcs", MEM)
    assert text.startswith("Chat: Reflex arcs")
    assert "reflex arc, cerebellum" in text and "Covered reflexes and the brain." in text


def test_signature_falls_back_to_the_summary_and_is_empty_when_there_is_nothing():
    assert "older summary" in cr.thread_signature("T", None, "an older summary")
    assert cr.thread_signature("T", None, None) == ""
    assert cr.thread_signature("T", {}, "  ") == ""


def test_a_default_title_is_left_out_and_long_text_is_cut():
    assert not cr.thread_signature("New chat", MEM).startswith("Chat:")
    long_mem = dict(MEM, narrative="x" * 10000)
    assert len(cr.thread_signature("T", long_mem)) == cr.THREAD_SIGNATURE_MAX_CHARS


# ---- which chats to search --------------------------------------------------------------------------

def test_the_current_chat_is_always_searched_first():
    rows = [row("a", 0.9, 5), row("b", 0.1, 4), row("cur", 0.5, 0)]
    assert cr.choose_threads(rows, "cur", top_k=1, recent=0)[0] == "cur"


def test_it_takes_the_closest_summaries_then_the_most_recent_chats():
    rows = [row("far", 0.9, 9), row("near", 0.1, 8), row("mid", 0.4, 7), row("new", 0.8, 0), row("newer", 0.7, 1)]
    assert cr.choose_threads(rows, None, top_k=2, recent=2) == ["near", "mid", "new", "newer"]


def test_a_chat_without_a_summary_is_still_reachable_through_recency():
    rows = [row("old", 0.2, 30), row("fresh", None, 0)]
    assert "fresh" in cr.choose_threads(rows, None, top_k=1, recent=1)


def test_no_chat_is_listed_twice_and_an_empty_list_is_fine():
    rows = [row("a", 0.1, 0), row("b", 0.2, 1)]
    out = cr.choose_threads(rows, "a", top_k=2, recent=2)
    assert out == ["a", "b"]
    assert cr.choose_threads([], None) == []
    assert cr.choose_threads([], "cur") == ["cur"]


def test_widening_covers_the_most_recent_chats_whatever_their_summary():
    rows = [row(f"t{i}", 0.5, i) for i in range(40)]
    wider = cr.choose_threads(rows, "cur", top_k=0, recent=cr.THREAD_WIDEN)
    assert wider[0] == "cur" and len(wider) == cr.THREAD_WIDEN + 1


# ---- the two-stage flow -----------------------------------------------------------------------------

class FakeLLM:
    def __init__(self, replies):
        self.replies, self.calls = list(replies), 0

    async def ainvoke(self, messages):
        self.calls += 1
        return type("R", (), {"content": self.replies.pop(0)})()


def hit(tid, text="a message"):
    return [{"thread_id": tid, "title": tid, "score": 1.0, "date": "2026-12-01",
             "messages": [{"id": "m", "role": "user", "content": text, "quote": None, "created_at": NOW}]}]


@pytest.fixture
def stubs(monkeypatch):
    calls = {"search": [], "list": 0}
    rows = [row("cur", None, 0), row("bio", 0.1, 5), row("physics", 0.6, 4), row("hist", 0.5, 3),
            row("econ", 0.7, 2), row("maths", 0.8, 1)] + [row(f"old{i}", 0.9, 10 + i) for i in range(30)]
    monkeypatch.setattr(cr, "embed_question", lambda q: "[0.1]")

    def fake_list(user_id, emb, after=None, before=None, conn=None):
        calls["list"] += 1
        return rows
    monkeypatch.setattr(cr, "list_threads_sync", fake_list)

    class FakeConn:                      # route_and_search_sync opens one connection for both stages
        def __enter__(self): return self
        def __exit__(self, *a): return False
    monkeypatch.setattr(cr, "_connect", lambda: FakeConn())
    return calls, monkeypatch


def run(coro):
    return asyncio.run(coro)


def test_auto_searches_only_the_chosen_chats(stubs):
    calls, mp = stubs
    mp.setattr(cr, "search_messages_sync", lambda uid, q, **kw: calls["search"].append(kw["thread_ids"]) or hit("bio"))
    llm = FakeLLM(["You asked about reflexes on 27 November."])
    res = run(cr.recall(llm, user_id="u", question="the reflex question", current_thread_id="cur"))
    assert res["found"] and res["scope"] == "auto"
    assert len(calls["search"]) == 1
    chosen = calls["search"][0]
    assert chosen[0] == "cur" and "bio" in chosen                    # the current chat, then the closest summary
    assert len(chosen) <= 1 + cr.THREAD_TOP_K + cr.THREAD_RECENT     # never the 36 chats the student has
    assert not any(t.startswith("old") for t in chosen)
    assert llm.calls == 1


def test_when_nothing_is_found_it_widens_once_then_says_so(stubs):
    calls, mp = stubs
    mp.setattr(cr, "search_messages_sync", lambda uid, q, **kw: calls["search"].append(kw["thread_ids"]) or hit("x"))
    llm = FakeLLM(["NOT_FOUND", "NOT_FOUND"])
    res = run(cr.recall(llm, user_id="u", question="q", current_thread_id="cur"))
    assert not res["found"] and res["answer"] == "NOT_FOUND"
    assert len(calls["search"]) == 2                       # first pass, then one wider pass
    assert len(calls["search"][1]) > len(calls["search"][0])
    assert llm.calls == 2


def test_widening_can_find_what_the_summaries_missed(stubs):
    calls, mp = stubs
    mp.setattr(cr, "search_messages_sync", lambda uid, q, **kw: calls["search"].append(kw["thread_ids"]) or hit("old3"))
    llm = FakeLLM(["NOT_FOUND", "It was in the chat 'old3' on 1 December."])
    res = run(cr.recall(llm, user_id="u", question="q", current_thread_id="cur"))
    assert res["found"] and "old3" in res["answer"]


def test_this_chat_scope_searches_one_chat_and_lists_nothing(stubs):
    calls, mp = stubs
    mp.setattr(cr, "search_messages_sync", lambda uid, q, **kw: calls["search"].append(kw["thread_ids"]) or hit("cur"))
    llm = FakeLLM(["You said so."])
    res = run(cr.recall(llm, user_id="u", question="q", current_thread_id="cur", scope="this_chat"))
    assert calls["search"] == [["cur"]] and calls["list"] == 0 and res["found"]
    assert run(cr.recall(llm, user_id="u", question="q", current_thread_id=None, scope="this_chat"))["found"] is False


def test_all_chats_scope_and_the_off_switch_use_the_old_whole_scan(stubs):
    calls, mp = stubs
    mp.setattr(cr, "search_messages_sync", lambda uid, q, **kw: calls["search"].append(kw["thread_ids"]) or hit("bio"))
    run(cr.recall(FakeLLM(["ok"]), user_id="u", question="q", current_thread_id="cur", scope="all_chats"))
    mp.setattr(cr, "TWO_STAGE", False)
    run(cr.recall(FakeLLM(["ok"]), user_id="u", question="q", current_thread_id="cur"))
    assert calls["search"] == [None, None] and calls["list"] == 0
