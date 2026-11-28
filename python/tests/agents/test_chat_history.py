"""Unit tests for agents/chat_history.py: the conversation-only history view and the repair of
unanswered form tool calls (the bug that broke a thread with an OpenAI 400 after a form)."""

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from agents.chat_history import (
    HEALED_TOOL_REPLY,
    build_llm_history,
    collapse_turn,
    format_pages,
    heal_tool_calls,
    render_human,
    split_turns,
    strip_sources,
    turn_note,
)

SRC = ('<!-- SOURCES: [{"page": 3, "page_end": 4, "doc_title": "chapter1"}, '
       '{"page": 6, "page_end": null, "doc_title": "chapter1"}] -->')


def search_turn(n: int, answer: str | None = None) -> list:
    """A typical search turn: user, get_rules call, result, search call, result, answer."""
    return [
        HumanMessage(content=f"question {n}", id=f"h{n}"),
        AIMessage(content="", id=f"a{n}r", tool_calls=[{"id": f"r{n}", "name": "get_rules", "args": {"topics": ["sources"]}}]),
        ToolMessage(content="rules text", tool_call_id=f"r{n}", id=f"t{n}r"),
        AIMessage(content="", id=f"a{n}s", tool_calls=[{"id": f"s{n}", "name": "search_documents", "args": {"query": f"topic {n}"}}]),
        ToolMessage(content="long retrieved passages " * 50, tool_call_id=f"s{n}", id=f"t{n}s"),
        AIMessage(content=(answer or f"answer {n}") + "\n" + SRC, id=f"a{n}"),
    ]


def form_turn(n: int, tool: str = "request_learn_form") -> list:
    return [
        HumanMessage(content=f"help me revise {n}", id=f"h{n}"),
        AIMessage(content="", id=f"a{n}", tool_calls=[{"id": f"f{n}", "name": tool, "args": {}}]),
    ]


def assert_openai_valid(msgs: list) -> None:
    """OpenAI's rule: every assistant tool_call id is answered before the next non-tool message."""
    open_ids: set = set()
    for m in msgs:
        if isinstance(m, ToolMessage):
            open_ids.discard(m.tool_call_id)
            continue
        assert not open_ids, f"unanswered tool calls {open_ids} before {type(m).__name__}"
        if isinstance(m, AIMessage) and m.tool_calls:
            open_ids = {tc["id"] for tc in m.tool_calls}
    # Trailing open calls are fine only if the list ends on them (the model is mid-turn); the
    # history view never ends like that because the current turn is healed too.
    assert not open_ids


class TestSources:
    def test_strip_closed_marker(self):
        text, src = strip_sources("Answer.\n" + SRC)
        assert text == "Answer."
        assert [s["page"] for s in src] == [3, 6]

    def test_strip_unclosed_marker(self):
        # gpt-6-luna often omits the closing -->
        text, src = strip_sources('Answer.\n<!-- SOURCES: [{"page": 2, "doc_title": "d"}]')
        assert text == "Answer."
        assert src == [{"page": 2, "doc_title": "d"}]

    def test_no_marker(self):
        assert strip_sources("Plain") == ("Plain", [])

    def test_format_pages(self):
        _, src = strip_sources(SRC)
        assert format_pages(src) == "chapter1 p.3-4, p.6"


class TestTurns:
    def test_split_turns(self):
        msgs = search_turn(1) + form_turn(2) + search_turn(3)
        turns = split_turns(msgs)
        assert [t[0].id for t in turns] == ["h1", "h2", "h3"]
        assert len(turns[0]) == 6

    def test_collapse_search_turn_keeps_conversation_and_note(self):
        out = collapse_turn(search_turn(1))
        assert [type(m).__name__ for m in out] == ["HumanMessage", "AIMessage"]
        assert out[1].content.startswith("answer 1")
        assert "<!-- SOURCES" not in out[1].content
        assert '[turn note: search_documents("topic 1"); cited chapter1 p.3-4, p.6]' in out[1].content
        assert "get_rules" not in out[1].content  # formatting-rule lookups are not worth a note
        assert out[1].id == "a1"  # ids survive, so nothing is duplicated

    def test_collapse_form_turn_becomes_text(self):
        out = collapse_turn(form_turn(2))
        assert len(out) == 2
        assert not out[1].tool_calls
        assert "learning-session form" in out[1].content

    def test_turn_note_dedupes_repeated_search(self):
        t = search_turn(1)
        t.insert(5, AIMessage(content="", tool_calls=[{"id": "x", "name": "search_documents", "args": {"query": "topic 1"}}]))
        assert turn_note(t).count("search_documents") == 1


class TestHeal:
    def test_no_gap_unchanged(self):
        msgs = search_turn(1)
        assert heal_tool_calls(msgs) == msgs

    def test_one_gap(self):
        healed = heal_tool_calls(form_turn(1) + [HumanMessage(content="next", id="h2")])
        assert isinstance(healed[2], ToolMessage)
        assert healed[2].tool_call_id == "f1"
        assert healed[2].content == HEALED_TOOL_REPLY
        assert_openai_valid(healed)

    def test_several_calls_in_one_message(self):
        ai = AIMessage(content="", tool_calls=[{"id": "a", "name": "request_qp_form", "args": {}},
                                               {"id": "b", "name": "search_documents", "args": {"query": "q"}}])
        healed = heal_tool_calls([HumanMessage(content="x"), ai, ToolMessage(content="r", tool_call_id="b")])
        assert_openai_valid(healed)
        assert sum(isinstance(m, ToolMessage) for m in healed) == 2

    def test_gap_mid_history(self):
        msgs = search_turn(1) + form_turn(2) + search_turn(3)
        assert_openai_valid(heal_tool_calls(msgs))


class TestBuildHistory:
    def test_old_turns_are_conversation_only(self):
        msgs = search_turn(1) + search_turn(2) + [HumanMessage(content="now", id="h3")]
        view = build_llm_history(msgs, max_turns=8)
        assert not any(isinstance(m, ToolMessage) for m in view)
        assert [m.id for m in view] == ["h1", "a1", "h2", "a2", "h3"]

    def test_current_turn_kept_in_full(self):
        msgs = search_turn(1) + search_turn(2)[:5]  # turn 2 is mid-way: tool result just returned
        view = build_llm_history(msgs, max_turns=8)
        assert [m.id for m in view][-5:] == ["h2", "a2r", "t2r", "a2s", "t2s"]

    def test_window_counts_turns_not_messages(self):
        msgs = [m for n in range(1, 13) for m in search_turn(n)] + [HumanMessage(content="now", id="h13")]
        view = build_llm_history(msgs, max_turns=8)
        humans = [m.id for m in view if isinstance(m, HumanMessage)]
        assert humans == [f"h{n}" for n in range(5, 14)]  # 8 earlier turns + the current one
        # Before: the last 16 raw messages reached back only to about turn 10.

    def test_form_turn_in_history_is_valid_for_openai(self):
        # The exact failure seen in the baseline: a learn form on turn 1, then every later turn 400.
        msgs = form_turn(1) + [HumanMessage(content="What does the cerebellum do?", id="h2")]
        view = build_llm_history(msgs, max_turns=8)
        assert_openai_valid(view)
        assert "learning-session form" in view[1].content

    def test_form_call_in_current_turn_is_healed(self):
        msgs = [HumanMessage(content="x", id="h1"),
                AIMessage(content="", id="a1", tool_calls=[{"id": "f", "name": "request_upload_ui", "args": {}}])]
        assert_openai_valid(build_llm_history(msgs, max_turns=8))

    def test_rehydrated_rows_without_tool_messages(self):
        # After a Redis expiry the history is rebuilt from Postgres: user rows + final assistant rows,
        # including a form chip row that has tool_calls and no ToolMessage.
        msgs = [HumanMessage(content="help me revise", id="u1"),
                AIMessage(content="", id="a1", tool_calls=[{"id": "f1", "name": "request_learn_form", "args": {}}]),
                HumanMessage(content="what is auxin", id="u2"),
                AIMessage(content="Auxin is a plant hormone.\n" + SRC, id="a2"),
                HumanMessage(content="and gibberellin?", id="u3")]
        view = build_llm_history(msgs, max_turns=8)
        assert_openai_valid(view)
        assert view[-1].content == "and gibberellin?"


class TestQuote:
    def test_render_human_with_quote(self):
        m = HumanMessage(content="explain this more", additional_kwargs={
            "quote": {"messageId": "a5", "role": "assistant", "text": "Movements caused by growth:\n  slower"}})
        out = render_human(m)
        assert out.startswith('[The student highlighted this part of your earlier answer: "Movements caused by growth: slower"]')
        assert out.endswith("explain this more")

    def test_quote_survives_collapse(self):
        turn = search_turn(1)
        turn[0] = HumanMessage(content="why?", id="h1", additional_kwargs={"quote": {"role": "user", "text": "my claim"}})
        out = collapse_turn(turn)
        assert "the student's earlier message" in out[0].content

    def test_no_quote(self):
        assert render_human(HumanMessage(content="plain")) == "plain"
