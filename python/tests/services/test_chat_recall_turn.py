"""Unit tests for the pure parts of services/chat_recall.py and services/chat_turn.py."""

from datetime import datetime

from services.chat_recall import format_excerpts, keyword_query, message_embedding_text
from services.chat_turn import clean_quote, make_user_message


def test_keyword_query_ors_content_words():
    q = keyword_query("What did I get wrong about the medulla in my other chat 4 days ago?")
    assert q == "wrong | medulla"


def test_keyword_query_sanitises():
    assert keyword_query("auxin's role; DROP TABLE x --") == "auxin | role | drop | table"
    assert keyword_query("what is it?") == ""


def test_embedding_text_strips_sources_and_adds_quote():
    t = message_embedding_text("user", 'why?\n<!-- SOURCES: [{"page": 1}] -->', {"text": "growth movements"})
    assert t == '(about: "growth movements") why?'


def test_format_excerpts_names_other_chats():
    groups = [{"thread_id": "t2", "title": "Brain regions", "date": "2026-11-23", "score": 0.1,
               "messages": [{"role": "user", "content": "medulla controls balance?", "quote": None, "created_at": datetime(2026, 11, 23)},
                            {"role": "assistant", "content": "No, the cerebellum.\n<!-- SOURCES: [] -->", "quote": None, "created_at": datetime(2026, 11, 23)}]}]
    out = format_excerpts(groups, current_thread_id="t1")
    assert 'chat "Brain regions", 2026-11-23' in out
    assert "Student: medulla controls balance?" in out
    assert "SOURCES" not in out


def test_clean_quote():
    assert clean_quote(None) is None
    assert clean_quote({"text": "   "}) is None
    q = clean_quote({"messageId": "m1", "role": "assistant", "text": "a\n\n b" + "x" * 2000})
    assert q["text"].startswith("a b") and len(q["text"]) == 1000
    assert clean_quote({"role": "system", "text": "t"})["role"] == "assistant"


def test_make_user_message_carries_quote():
    m = make_user_message("explain", {"messageId": "m1", "role": "assistant", "text": "t"})
    assert m.additional_kwargs["quote"]["text"] == "t" and m.id
    assert make_user_message("plain").additional_kwargs == {}
