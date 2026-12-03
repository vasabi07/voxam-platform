"""Which earlier turns the model sees: the original last-N rule, the token budget, anchoring, and the
optional prompt order (docs/decisions/0029-chat-history-window.md). Pure functions, no services."""

import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

import agents.chat_agent as ca
from agents.chat_history import (
    build_llm_history,
    collapse_turn,
    estimate_tokens,
    select_earlier_turns,
    split_turns,
    turn_tokens,
)


def turn(i, answer_chars=400):
    """One earlier turn: a short question and an answer of the given length."""
    return [HumanMessage(content=f"question {i}", id=f"h{i}"),
            AIMessage(content=("word " * (answer_chars // 5)).strip(), id=f"a{i}")]


def convo(n, answer_chars=400):
    return [m for i in range(n) for m in turn(i, answer_chars)]


def ids(turns):
    return [t[0].id for t in turns]


def test_estimate_is_characters_over_four():
    assert estimate_tokens("a" * 400) == 100
    assert estimate_tokens("") == 1


def test_without_a_budget_it_is_the_last_n_turns():
    earlier = split_turns(convo(12))
    assert ids(select_earlier_turns(earlier, 8)) == [f"h{i}" for i in range(4, 12)]
    assert select_earlier_turns(earlier, 0) == []
    assert select_earlier_turns([], 8) == []


def test_short_answers_fit_more_turns_and_long_answers_fewer():
    # 400-character answers are about 100 tokens: many turns fit in 2,000 tokens
    short = split_turns(convo(20, 400))
    wide = select_earlier_turns(short, 12, token_budget=2000)
    # 4,000-character answers are about 1,000 tokens each: two turns fit, and two is also the minimum
    long = split_turns(convo(20, 4000))
    narrow = select_earlier_turns(long, 12, token_budget=2000)
    assert len(wide) == 12            # capped by max_turns, not by the budget
    assert len(narrow) == 2
    assert len(wide) > len(narrow)


def test_the_budget_is_respected_when_the_minimum_allows_it():
    earlier = split_turns(convo(20, 1200))     # about 300 tokens a turn
    chosen = select_earlier_turns(earlier, 12, token_budget=1500)
    assert sum(turn_tokens(t) for t in chosen) <= 1500
    assert len(chosen) >= 2
    # one more older turn would break the budget
    older = earlier[len(earlier) - len(chosen) - 1]
    assert sum(turn_tokens(t) for t in chosen) + turn_tokens(older) > 1500


def test_it_never_shows_fewer_than_the_minimum_even_when_one_turn_is_huge():
    earlier = split_turns(convo(5, 20000))
    assert len(select_earlier_turns(earlier, 12, token_budget=500)) == 2
    assert len(select_earlier_turns(earlier, 12, token_budget=500, min_turns=3)) == 3


def test_a_short_conversation_is_shown_whole():
    assert len(select_earlier_turns(split_turns(convo(3)), 12, token_budget=2000)) == 3


def test_anchoring_keeps_the_start_of_the_window_still_for_several_turns():
    starts = []
    for n in range(8, 40):                                  # the conversation grows one turn at a time
        earlier = split_turns(convo(n, 1200))
        chosen = select_earlier_turns(earlier, 12, token_budget=1500, anchor_turns=3)
        starts.append(n - len(chosen))
    assert starts == sorted(starts)                         # the start only moves forward
    assert all(s % 3 == 0 for s in starts)                  # ... in steps of 3
    assert len(set(starts)) < len(starts) / 2               # and holds still for several turns


def test_a_sliding_window_moves_every_turn_which_is_what_anchoring_avoids():
    starts = []
    for n in range(8, 40):
        chosen = select_earlier_turns(split_turns(convo(n, 1200)), 12, token_budget=1500)
        starts.append(n - len(chosen))
    assert len(set(starts)) > len(starts) / 2


def test_anchoring_stays_inside_the_budget_and_above_the_minimum():
    for n in range(4, 40):
        earlier = split_turns(convo(n, 1200))
        chosen = select_earlier_turns(earlier, 12, token_budget=1500, anchor_turns=4)
        assert len(chosen) >= min(2, n)
        assert len(chosen) <= 12
        if len(chosen) > 2:
            assert sum(turn_tokens(t) for t in chosen) <= 1500


def test_build_llm_history_defaults_are_unchanged():
    msgs = convo(12) + [HumanMessage(content="now", id="now")]
    view = build_llm_history(msgs, max_turns=8)
    assert [m.id for m in view if isinstance(m, HumanMessage)] == [f"h{i}" for i in range(4, 12)] + ["now"]


# ---- the prompt order -----------------------------------------------------------------------

VALUES = dict(today="2026-12-02 (Wednesday)", user_documents_section="DOCS", active_document_section="ACTIVE",
              summary_section="MEMORY", working_context="CONTEXT")


def test_the_prompt_split_loses_nothing():
    whole = ca.AGENT_PROMPT.format(**VALUES)
    assert ca.AGENT_PROMPT_STATIC.format() + ca.AGENT_PROMPT_DYNAMIC.format(**VALUES) == whole
    assert "TODAY: {today}" not in ca.AGENT_PROMPT_STATIC and ca.AGENT_PROMPT_DYNAMIC.startswith("TODAY: {today}")


def test_default_order_is_one_system_message_then_the_history(monkeypatch):
    monkeypatch.setattr(ca, "DYNAMIC_AFTER_HISTORY", False)
    out = ca.assemble_llm_messages(convo(2) + [HumanMessage(content="now", id="now")], VALUES)
    assert isinstance(out[0], SystemMessage) and "CONTEXT" in out[0].content
    assert not any(isinstance(m, SystemMessage) for m in out[1:])


def test_dynamic_after_history_puts_the_changing_part_right_before_the_current_turn(monkeypatch):
    monkeypatch.setattr(ca, "DYNAMIC_AFTER_HISTORY", True)
    out = ca.assemble_llm_messages(convo(3) + [HumanMessage(content="now", id="now")], VALUES)
    systems = [i for i, m in enumerate(out) if isinstance(m, SystemMessage)]
    assert systems == [0, len(out) - 2]                      # static first, changing part just before "now"
    assert "CONTEXT" not in out[0].content and "2026-12-02" not in out[0].content
    assert "CONTEXT" in out[-2].content and out[-1].content == "now"
    assert [m.id for m in out[1:-2] if isinstance(m, HumanMessage)] == ["h0", "h1", "h2"]


def test_the_static_part_is_identical_whatever_the_turn(monkeypatch):
    """That is what lets a prefix cache reuse it."""
    monkeypatch.setattr(ca, "DYNAMIC_AFTER_HISTORY", True)
    a = ca.assemble_llm_messages(convo(2) + [HumanMessage(content="first", id="x")], VALUES)
    b = ca.assemble_llm_messages(convo(5) + [HumanMessage(content="second", id="y")],
                                 {**VALUES, "working_context": "OTHER", "summary_section": "OTHER MEMORY"})
    assert a[0].content == b[0].content


def test_the_budget_setting_changes_the_window(monkeypatch):
    msgs = convo(20, 4000) + [HumanMessage(content="now", id="now")]
    monkeypatch.setattr(ca, "HISTORY_TOKEN_BUDGET", 0)
    default_humans = [m for m in ca.assemble_llm_messages(msgs, VALUES) if isinstance(m, HumanMessage)]
    monkeypatch.setattr(ca, "HISTORY_TOKEN_BUDGET", 2000)
    budget_humans = [m for m in ca.assemble_llm_messages(msgs, VALUES) if isinstance(m, HumanMessage)]
    assert len(default_humans) == 9       # 8 earlier turns + the current one
    assert len(budget_humans) == 3        # 2 earlier turns fit + the current one
