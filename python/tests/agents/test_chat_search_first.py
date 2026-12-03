"""Chat latency changes (chat report section 13): rules in the prompt instead of the get_rules tool,
and the search before the first LLM call. No API calls: the search tool is stubbed."""

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

import agents.chat_agent as ca

DOC_CFG = {"configurable": {"user_id": "u1", "doc_id": "doc-1"}}


def _state(text, history=True, quote=None):
    msgs = [HumanMessage(content="earlier"), AIMessage(content="earlier answer")] if history else []
    msgs.append(HumanMessage(content=text, additional_kwargs={"quote": quote} if quote else {}))
    return {"messages": msgs}


@pytest.mark.parametrize("text", [
    "What does the cerebellum do?", "Why is iodised salt advisable?",
    "Compare the nervous system and the hormonal system",
])
def test_document_questions_search_first(text):
    assert ca.search_first_query(_state(text), DOC_CFG) == text


@pytest.mark.parametrize("text", [
    "hi", "thanks a lot!", "Quiz me on this chapter", "What is my name?", "Summarize the chapter",
    "What did I get wrong earlier?", "tell me more about it", "Can you upload a file?",
])
def test_other_messages_are_left_to_the_model(text):
    assert ca.search_first_query(_state(text), DOC_CFG) is None


def test_no_document_or_quote_means_no_search_first():
    assert ca.search_first_query(_state("What does the cerebellum do?"), {"configurable": {"user_id": "u1"}}) is None
    quoted = _state("Explain this part again please", quote={"role": "assistant", "text": "x"})
    assert ca.search_first_query(quoted, DOC_CFG) is None


def test_general_chat_searches_first_only_when_the_switch_is_on(monkeypatch):
    no_doc = {"configurable": {"user_id": "u1"}}
    text = "What does the cerebellum do?"
    monkeypatch.delenv("CHAT_SEARCH_FIRST_GENERAL", raising=False)
    assert ca.search_first_query(_state(text), no_doc) is None            # default: the model routes
    monkeypatch.setenv("CHAT_SEARCH_FIRST_GENERAL", "1")
    assert ca.search_first_query(_state(text), no_doc) == text            # switch on: search before the model
    assert ca.search_first_query(_state("thanks a lot!"), no_doc) is None  # the skip list still applies


def test_first_message_with_a_pronoun_still_searches():
    text = "What is a reflex arc and how does it work?"
    assert ca.search_first_query(_state(text, history=False), DOC_CFG) == text


def test_switch_off(monkeypatch):
    monkeypatch.setattr(ca, "SEARCH_FIRST", False)
    assert ca.search_first_query(_state("What does the cerebellum do?"), DOC_CFG) is None


class _FakeTool:
    def __init__(self, name, fail=False):
        self.name, self.fail, self.calls = name, fail, []

    async def ainvoke(self, args, config=None):
        self.calls.append(args["query"])
        if self.fail:
            raise RuntimeError("neo4j down")
        return f"passages for {args['query']}"


@pytest.mark.asyncio
async def test_node_adds_a_complete_tool_call_pair(monkeypatch):
    plain, concept = _FakeTool("search_documents"), _FakeTool("search_documents_concept")
    monkeypatch.setattr(ca, "search_documents", plain)
    monkeypatch.setattr(ca, "search_documents_concept", concept)
    out = await ca.search_first_node(_state("What does the cerebellum do?"), DOC_CFG)
    call, result = out["messages"]
    assert isinstance(call, AIMessage) and call.tool_calls[0]["name"] == "search_documents"
    assert isinstance(result, ToolMessage) and result.tool_call_id == call.tool_calls[0]["id"]
    assert plain.calls == ["What does the cerebellum do?"] and concept.calls == []
    out = await ca.search_first_node(_state("Compare nerves versus hormones in animals"), DOC_CFG)
    assert out["messages"][0].tool_calls[0]["name"] == "search_documents_concept"


@pytest.mark.asyncio
async def test_failed_search_lets_the_model_route(monkeypatch):
    monkeypatch.setattr(ca, "search_documents", _FakeTool("search_documents", fail=True))
    assert await ca.search_first_node(_state("What does the cerebellum do?"), DOC_CFG) == {}


def test_rules_are_in_the_prompt_and_get_rules_is_gone():
    assert ca.RULES_INLINE
    assert "get_rules" not in [t.name for t in ca.all_agent_tools]
    prompt = ca.AGENT_PROMPT.format(today="2026-11-28 (Saturday)", user_documents_section="DOCS",
                                    active_document_section="ACTIVE", summary_section="ZZMEMBLOCK",
                                    working_context="ZZWORKCTX")
    assert "get_rules" not in prompt
    assert "## Rules for: sources" in prompt and "## Rules for: math" in prompt
    # static text first, per-turn text last (so the prefix caches)
    assert prompt.index("RULES:") < prompt.index("TODAY: 2026-11-28") < prompt.index("ZZMEMBLOCK") < prompt.index("ZZWORKCTX")
