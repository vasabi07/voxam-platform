"""
Unified Agentic Chat Agent for Voxam.

Architecture: Agentic RAG (loop, not pipeline)
- LLM has autonomy to self-correct, ask clarifying questions, and chain tools
- No router - LLM decides which tools to use based on query
- Multi-step reasoning: Cypher for structure → RAG for content → Response

Flow:
  START → credit_check → agent_node (LLM with ALL tools)
                              ↓
                 ┌────────────┴────────────┐
                 ↓                         ↓
           tool_calls?              no tools / form tool
                 ↓                         ↓
            tool_node              [memory update?] → END
            (execute)              (every 2 turns, after the answer)
                 ↓
            agent_node ← loop back for follow-up

Memory (agents/chat_history.py, agents/thread_memory.py, services/chat_recall.py):
  - the model sees the last 8 earlier turns as conversation only + the current turn in full
  - THREAD MEMORY (structured: facts, checked answers, lists given, open items, summary) is
    always in the prompt and mirrored to ChatThread.memory
  - recall_history searches all of the student's saved messages on demand

Tools:
  - search_documents: Hybrid search (vector + keyword) for content retrieval
  - query_structure: Text2Cypher for structural queries (chapters, sections, counts)
  - get_questions: Retrieve generated questions from QuestionSet nodes
  - request_qp_form, request_upload_ui, request_learn_form: UI tools
  - web_search: Fallback web search (with user confirmation)
  - recall_history: search the student's saved chats (this one or all)
"""

import os
import re
from pathlib import Path
import time
import uuid
from datetime import datetime, timezone
from typing import Optional, List, Literal
from langchain_core.callbacks.manager import adispatch_custom_event
from langchain_core.runnables import RunnableConfig
from pydantic import BaseModel, Field
from langgraph.graph import StateGraph, END, START, MessagesState
from langgraph.prebuilt import ToolNode
from langgraph.types import interrupt
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage, ToolMessage, RemoveMessage
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.redis import AsyncRedisSaver
import asyncio
from dotenv import load_dotenv

load_dotenv()

# Import retrieval function and knowledge tools
from retrieval import retrieve_context, retrieve_context_with_sources, dynamic_budget_on
from agents.chat_tools import (
    knowledge_tools,
    search_documents,
    search_documents_concept,
    list_chapter_contents,
    query_structure,
    get_questions,
    get_rules,
)
from agents.chat_history import build_llm_history, build_llm_history_parts, split_turns
from agents import thread_memory as tm

GROQ_API_KEY = os.getenv("GROQ_API_KEY")
CEREBRAS_API_KEY = os.getenv("CEREBRAS_API_KEY")
DEEPINFRA_API_KEY = os.getenv("DEEPINFRA_API_KEY")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
TOGETHER_API_KEY = os.getenv("TOGETHER_API_KEY") or os.getenv("TOGETHER_AI_API")

# Provider preset map: name -> (model_id, base_url, api_key).
# Pick Together over DeepInfra when both available — Together has shown ~5-6×
# lower TTFT on the same model family in 2026 benchmarks.
_PROVIDER_PRESETS = {
    "cerebras-gpt-oss":    ("gpt-oss-120b", "https://api.cerebras.ai/v1", CEREBRAS_API_KEY),
    # DeepInfra (slower, cheaper)
    "deepinfra-kimi":      ("moonshotai/Kimi-K2.6", "https://api.deepinfra.com/v1/openai", DEEPINFRA_API_KEY),
    "deepinfra-glm":       ("zai-org/GLM-5.1", "https://api.deepinfra.com/v1/openai", DEEPINFRA_API_KEY),
    "deepinfra-minimax":   ("MiniMaxAI/MiniMax-M2.5", "https://api.deepinfra.com/v1/openai", DEEPINFRA_API_KEY),
    "deepinfra-qwen":      ("Qwen/Qwen3.6-35B-A3B", "https://api.deepinfra.com/v1/openai", DEEPINFRA_API_KEY),
    # Together AI (faster TTFT than DeepInfra — IDs verified via /v1/models)
    "together-minimax-2_7":("MiniMaxAI/MiniMax-M2.7", "https://api.together.xyz/v1", TOGETHER_API_KEY),
    "together-minimax-2":  ("MiniMaxAI/MiniMax-M2", "https://api.together.xyz/v1", TOGETHER_API_KEY),
    "together-kimi":       ("moonshotai/Kimi-K2.6", "https://api.together.xyz/v1", TOGETHER_API_KEY),
    "together-glm":        ("zai-org/GLM-5.1", "https://api.together.xyz/v1", TOGETHER_API_KEY),
    "together-qwen-plus":  ("Qwen/Qwen3.6-Plus", "https://api.together.xyz/v1", TOGETHER_API_KEY),
    "together-qwen-35b":   ("Qwen/Qwen3.6-35B-A3B-FP8", "https://api.together.xyz/v1", TOGETHER_API_KEY),
    "together-gpt-oss":    ("openai/gpt-oss-120b", "https://api.together.xyz/v1", TOGETHER_API_KEY),
    "together-deepseek-v4":("deepseek-ai/DeepSeek-V4-Pro", "https://api.together.xyz/v1", TOGETHER_API_KEY),
    "openai-mini":         ("gpt-4.1-mini", "https://api.openai.com/v1", OPENAI_API_KEY),
    "groq-gpt-oss":        ("openai/gpt-oss-120b", "https://api.groq.com/openai/v1", GROQ_API_KEY),
}

# Default: OpenAI gpt-4.1-mini. Picked after head-to-head TTFB harness across
# Cerebras (fast but mis-routes comparison queries), DeepInfra (slow tool
# decision ~2.7s), Together AI (slow long-context composition), and OpenAI.
# gpt-4.1-mini was the only candidate within the 3-5s factoid TTFB / 5-6s
# conceptual TTFB targets while also achieving 3/3 correct routing on the
# router-sensitive harness scenarios (s04, s12, s11). Override with
# CHAT_LLM_PROVIDER env var; presets in _PROVIDER_PRESETS above.
_default_provider = (
    "openai-mini" if OPENAI_API_KEY
    else ("deepinfra-minimax" if DEEPINFRA_API_KEY
          else ("cerebras-gpt-oss" if CEREBRAS_API_KEY else "groq-gpt-oss"))
)
_provider = os.getenv("CHAT_LLM_PROVIDER", _default_provider)
if _provider not in _PROVIDER_PRESETS:
    raise ValueError(f"Unknown CHAT_LLM_PROVIDER={_provider}. Valid: {list(_PROVIDER_PRESETS)}")
CHAT_MODEL_ID, CHAT_BASE_URL, CHAT_API_KEY = _PROVIDER_PRESETS[_provider]
if not CHAT_API_KEY:
    raise ValueError(f"CHAT_LLM_PROVIDER={_provider} but its API key env var is not set")
print(f"[chat_agent] LLM provider={_provider} model={CHAT_MODEL_ID}")

# Legacy aliases (some downstream code may still read these)
LLM_API_KEY = CHAT_API_KEY
LLM_BASE_URL = CHAT_BASE_URL

# Helper class to handle Redis serialization issues and async loop binding
# SafeAsyncRedisSaver removed for stability revert



# ============================================================
# STATE DEFINITION
# ============================================================
# Memory (docs/topics/chat_memory_and_fixes_plan.html). The model sees the last
# CONTEXT_TURNS_TO_LLM earlier turns as conversation only (user message + final answer + a
# one-line note of the tools used), plus the current turn in full. Before this change it saw
# the last 16 raw messages, about three search turns. Older turns reach it through the thread
# memory (always in the prompt) and the recall_history tool (on demand).
CONTEXT_TURNS_TO_LLM = 8
# Optional rules for which earlier turns the model sees (agents/chat_history.select_earlier_turns).
# All off by default, which is the rule above. See docs/decisions/0029-chat-history-window.md.
HISTORY_TOKEN_BUDGET = int(os.getenv("CHAT_HISTORY_TOKEN_BUDGET", "0"))   # >0: newest turns that fit, max HISTORY_MAX_TURNS
HISTORY_MAX_TURNS = int(os.getenv("CHAT_HISTORY_MAX_TURNS", "12"))        # cap when a token budget is set
HISTORY_ANCHOR_TURNS = int(os.getenv("CHAT_HISTORY_ANCHOR_TURNS", "0"))   # >1: window start moves in steps of this many turns
# On by default for OpenAI models (measured: 25% -> 54% of input tokens served from the cache, about 24% lower cost
# per turn; ADR 0029). Off for other providers, which may not accept a system message after the history.
DYNAMIC_AFTER_HISTORY = os.getenv("CHAT_DYNAMIC_AFTER_HISTORY", "1" if _provider.startswith("openai") else "0") == "1"
MAX_TURNS_IN_REDIS = 30                # older turns already folded into memory are removed from the checkpoint


class ChatState(MessagesState):
    """
    Unified agent state for agentic RAG.
    Using MessagesState for LangGraph compatibility.
    Context (user_id, doc_id) is extracted from threadId.
    """
    # Credit check field
    credit_check_passed: Optional[bool] = None      # True if user has credits, False if exhausted
    # Context fields (extracted from thread_id)
    doc_id: Optional[str] = None                # Active document ID (for scoped retrieval)
    user_id: Optional[str] = None               # User ID for document isolation
    # Summarization fields
    conversation_summary: Optional[str] = None      # Running summary (= thread_memory["narrative"])
    summary_message_index: Optional[int] = None     # legacy, no longer used (positions differ between Redis and Postgres)
    # Structured thread memory (agents/thread_memory.py) and the id of the last folded user message
    thread_memory: Optional[dict] = None
    summarized_through_id: Optional[str] = None
    memory_error: Optional[str] = None              # last memory-update failure, kept visible for the logs/tests
    # Working memory - tracks current task/intent across clarifying questions
    working_context: Optional[str] = None           # e.g., "User wants sections for document X"


# ============================================================
# LLM INSTANCES
# ============================================================
# Main agent model - selected via CHAT_LLM_PROVIDER (see preset map above)
_base_llm = ChatOpenAI(
    model=CHAT_MODEL_ID,
    api_key=CHAT_API_KEY,
    base_url=CHAT_BASE_URL,
    temperature=0.7,
    streaming=True,
)

# Optional fallback. Default: deepinfra-minimax when primary is openai-mini
# (in case OpenAI rate-limits), or openai-mini for any other primary.
if _provider == "openai-mini":
    _default_fallback = "deepinfra-minimax" if DEEPINFRA_API_KEY else None
else:
    _default_fallback = "openai-mini" if OPENAI_API_KEY else None
_fallback_provider = os.getenv("CHAT_LLM_FALLBACK_PROVIDER", _default_fallback)
if _fallback_provider and _fallback_provider in _PROVIDER_PRESETS:
    _fb_model, _fb_url, _fb_key = _PROVIDER_PRESETS[_fallback_provider]
    if _fb_key and _fallback_provider != _provider:
        _fallback_llm = ChatOpenAI(
            model=_fb_model, api_key=_fb_key, base_url=_fb_url,
            temperature=0.7, streaming=True,
        )
        _base_llm = _base_llm.with_fallbacks([_fallback_llm])
        print(f"[chat_agent] fallback provider={_fallback_provider} model={_fb_model}")

# Summarization + thread-title LLM. Was Cerebras llama3.1-8b, which Cerebras retired: every call
# returned 404, the summary node swallowed the error, and long chats lost their early turns
# (docs/decisions/0022). Now gpt-4.1-mini, the model used everywhere for the demo (0026), overridable
# with CHAT_SUMMARY_MODEL. If a gpt-6 model is set there, it gets reasoning_effort "none" and no
# temperature (gpt-6 models are reasoning models).
_summary_model = os.getenv("CHAT_SUMMARY_MODEL", "gpt-4.1-mini")  # docs/decisions/0026
_summary_kwargs = (
    {"model_kwargs": {"reasoning_effort": "none"}} if _summary_model.startswith("gpt-6")
    else {"temperature": 0}
)
summarization_llm = ChatOpenAI(
    model=_summary_model,
    api_key=OPENAI_API_KEY,
    base_url="https://api.openai.com/v1",
    **_summary_kwargs,
)


# Title generation — fire-and-forget after the first turn. Reuses summarization_llm
# (cheap, fast, already configured) so no extra deps.
async def generate_thread_title(user_message: str, assistant_message: str) -> str:
    """Generate a 3-5 word title for a chat thread. Returns 'New chat' on any failure."""
    try:
        prompt = (
            "Give a 3-5 word title summarizing this chat. Just the title, no quotes, "
            "no punctuation at the end. Examples: 'Photosynthesis equation', "
            "'Quadratic formula help', 'Causes of WWII'.\n\n"
            f"User: {user_message[:300]}\n"
            f"Assistant: {assistant_message[:300]}\n\n"
            "Title:"
        )
        response = await summarization_llm.ainvoke([HumanMessage(content=prompt)])
        title = (response.content or "").strip().strip('"').strip("'")
        # Trim runaway responses
        if len(title) > 60:
            title = title[:60].rsplit(" ", 1)[0]
        return title or "New chat"
    except Exception as e:
        print(f"[title-gen] failed: {e}")
        return "New chat"


# ============================================================
# CREDIT CHECK NODE
# ============================================================
# Checks user's chat message credits before processing.
# Deducts 1 message on each user query.

# ============================================================
# SEARCH FIRST
# ============================================================
# A content question used to take two LLM calls in a row: one that only decided "call
# search_documents", then the answer. With SEARCH_FIRST (default on) the search runs on the
# student's message before the first LLM call and is added as an already-made tool call, so the
# model can answer in one call (and can still call another tool if the result does not fit).
# Measured on gpt-4.1-mini: first word 4.3 s -> 2.0 s median (chat report section 13).
# Skipped when the message is not a document question, so the model routes those itself.
SEARCH_FIRST = os.getenv("CHAT_SEARCH_FIRST", "1") == "1"
_SKIP_SEARCH_FIRST = re.compile(
    r"\b(hi|hello|hey|thanks|thank you|bye|ok|okay|quiz|test me|practice|upload|exam|question paper|"
    r"voice|session|my name|earlier|before|yesterday|ago|you said|i said|remember|recap|"
    r"summari[sz]e|summary|overview|outline|chapters?|sections?|web|internet|online)\b", re.I)
_PRONOUN = re.compile(r"\b(it|its|that|this|they|them|those|these|he|she|there|more)\b", re.I)
_COMPARISON = re.compile(r"\b(compare|comparison|vs|versus|difference|differ|different|relate|"
                         r"relationship|connection|contrast)\b", re.I)


def search_first_query(state: "ChatState", config: RunnableConfig = None) -> Optional[str]:
    """The query to search before the first LLM call, or None to let the model route."""
    if not SEARCH_FIRST:
        return None
    _, doc_id = get_user_context_from_config(config)
    messages = state.get("messages", [])
    # With no document attached (general chat) the model decides whether to search, unless CHAT_SEARCH_FIRST_GENERAL=1
    # (read on every call so a test can switch it). Off by default until its latency and answers are measured.
    if (not doc_id and os.getenv("CHAT_SEARCH_FIRST_GENERAL", "0") != "1") or not messages or not isinstance(messages[-1], HumanMessage):
        return None
    last = messages[-1]
    text = last.content if isinstance(last.content, str) else ""
    words = text.split()
    if last.additional_kwargs.get("quote") or len(words) < 3 or _SKIP_SEARCH_FIRST.search(text):
        return None
    has_history = any(isinstance(m, AIMessage) for m in messages[:-1])
    if has_history and _PRONOUN.search(text) and len(words) < 10:
        return None  # a short follow-up ("tell me more about it") needs the model to resolve it
    return text.strip()


def search_first_tool(query: str):
    """The tool the search-first step runs: comparisons use the concept search, the rest the hybrid search."""
    return search_documents_concept if _COMPARISON.search(query) else search_documents


async def search_first_node(state: "ChatState", config: RunnableConfig = None) -> dict:
    query = search_first_query(state, config)
    if not query:
        return {}
    tool_fn = search_first_tool(query)
    # Tell the stream what is happening: this search is code, so no tool_call event announces it.
    # The status is cosmetic, so a failure to send it must never stop the answer.
    try:
        await adispatch_custom_event("status", {"name": tool_fn.name}, config=config)
    except Exception:
        pass
    t0 = time.time()
    try:
        result = await tool_fn.ainvoke({"query": query}, config=config)
    except Exception as e:  # never block the answer: the model can still search itself
        print(f"⚠️ search-first failed, model will route: {e}")
        return {}
    call_id = f"search_first_{uuid.uuid4().hex[:8]}"
    print(f"🔎 search-first {tool_fn.name}({query[:60]!r}) in {time.time() - t0:.2f}s")
    return {"messages": [
        AIMessage(content="", id=str(uuid.uuid4()),
                  tool_calls=[{"id": call_id, "name": tool_fn.name, "args": {"query": query}}]),
        ToolMessage(content=str(result), tool_call_id=call_id, name=tool_fn.name, id=str(uuid.uuid4())),
    ]}


def credit_check_node(state: ChatState, config: RunnableConfig = None) -> dict:
    """
    Check chat message credits before processing (the deduction runs after the reply).
    Returns error message if user has no credits remaining.
    """
    from credits import check_chat_messages

    # Get user_id from config (reuse helper function)
    user_id, _ = get_user_context_from_config(config)

    # If no user_id, skip credit check (for testing)
    if not user_id:
        print("⚠️ No user_id in thread_id, skipping credit check")
        return {"credit_check_passed": True}

    # Check credits. /chat/stream starts this Supabase read in parallel with the thread lookup and
    # passes the result in config; otherwise read it here.
    pre = (config or {}).get("configurable", {}).get("credits_precheck")
    has_credits, remaining = pre if pre is not None else check_chat_messages(user_id)

    if not has_credits:
        print(f"❌ User {user_id} has no chat credits remaining")
        return {
            "credit_check_passed": False,
            "messages": [AIMessage(
                content="You've reached your chat message limit for this billing cycle. "
                       "Please upgrade your plan or wait for your credits to reset to continue chatting."
            )]
        }

    # The deduction (another Supabase round trip, 0.3 to 0.9 s from the test machine) happens after
    # the reply, in services/chat_turn.after_reply, so it is no longer on the way to the first token.
    print(f"💬 Chat credits ok for user {user_id}: {remaining} remaining before this message")

    return {"credit_check_passed": True}


# ============================================================
# GENERATIVE UI TOOLS (A2UI)
# ============================================================
# These tools render UI components in the chat.
# The tool call IS the response - no follow-up text generation needed.
# Frontend uses useRenderToolCall() to handle these.

@tool
def request_qp_form(doc_id: Optional[str] = None) -> str:
    """
    Show the form that creates a timed voice exam (question paper) from a document.
    Use ONLY when the student asks to create or take an exam, test or question paper.
    Do NOT use for "quiz me", "ask me questions", "help me revise" or "test my
    understanding" in the chat: ask the questions yourself in the conversation instead.
    """
    return f"Displaying QP Form for document: {doc_id or 'user will select'}"


@tool
def request_upload_ui() -> str:
    """
    Show the document upload form.
    Use ONLY when the student asks to upload or add a new document or file.
    """
    return "Displaying Upload UI"


@tool
def request_learn_form(doc_id: Optional[str] = None) -> str:
    """
    Show the form that starts a separate spoken (voice) tutoring session.
    Use ONLY when the student explicitly asks for a voice session, a learning session or
    a learn pack. Do NOT use for "help me revise", "let's study X", "explain X", "go
    through this chapter" or any other request you can handle by answering in the chat:
    answer those in the chat (search the document and teach).
    """
    return f"Displaying Learn Pack Form for document: {doc_id or 'user will select'}"


@tool
def show_sources(sources: list[dict]) -> str:
    """
    Display source citations from the user's documents.
    Use this at the END of your response when you've referenced specific pages or sections.

    Args:
        sources: List of source objects with 'page', 'title', and optional 'excerpt' keys.
                 Example: [{"page": 5, "title": "Chapter 2", "excerpt": "key concept..."}]

    Call this AFTER providing your explanation to show where the information came from.
    """
    if not sources:
        return "No sources to display"
    return f"Displaying {len(sources)} source citations"


# Gen UI tools - render UI, no follow-up needed
# NOTE: show_sources removed - sources are now embedded in response text
ui_tools = [request_qp_form, request_upload_ui, request_learn_form]


# ============================================================
# RESPONSE TOOLS
# ============================================================
# These tools return data that the LLM uses to generate a response.
# After calling these, the LLM should generate a text message using the result.
# Frontend uses useRenderToolCall() to show loading/status during execution.

@tool
def web_search(query: str) -> str:
    """
    Search the web for information not found in the user's documents.
    Use this ONLY when:
    1. You couldn't find relevant information in the user's course materials
    2. You asked the user if they want to search the web
    3. The user explicitly confirmed they want web search (said yes, sure, ok, etc.)

    DO NOT use this tool unless the user has confirmed.
    After calling this, generate a helpful response using the search results.
    """
    print(f"🌐 Web search requested for: {query}")

    tavily_api_key = os.getenv("TAVILY_API_KEY")
    if not tavily_api_key:
        print("⚠️ TAVILY_API_KEY not configured, using fallback")
        return f"""Web search results for '{query}':
[Web search not configured - using general knowledge instead]
Please provide a clear, educational response about this topic."""

    try:
        from tavily import TavilyClient

        client = TavilyClient(api_key=tavily_api_key)

        # Search with educational focus
        response = client.search(
            query=query,
            search_depth="advanced",  # More thorough search
            max_results=5,
            include_answer=True,  # Get a direct answer if available
            include_raw_content=False,
        )

        # Format results
        results = []

        # Include direct answer if available
        if response.get("answer"):
            results.append(f"**Summary:** {response['answer']}\n")

        # Include top search results
        for i, result in enumerate(response.get("results", [])[:5], 1):
            title = result.get("title", "Untitled")
            content = result.get("content", "")[:500]  # Limit content length
            url = result.get("url", "")

            results.append(f"**{i}. {title}**\n{content}\nSource: {url}\n")

        if results:
            formatted_results = "\n".join(results)
            print(f"✅ Tavily returned {len(response.get('results', []))} results")
            return f"""Web search results for '{query}':\n\n{formatted_results}

Use these results to provide a comprehensive, educational response. Cite sources where appropriate."""
        else:
            return f"""Web search for '{query}' returned no results.
Please provide a response based on your general knowledge."""

    except Exception as e:
        print(f"❌ Tavily search failed: {e}")
        return f"""Web search for '{query}' encountered an error: {str(e)}
Please provide a response based on your general knowledge."""


def _chat_thread_pk(config) -> Optional[str]:
    """The ChatThread id of this conversation (Postgres), from the graph config."""
    conf = (config or {}).get("configurable", {})
    if conf.get("chat_thread_id"):
        return conf["chat_thread_id"]
    tid = conf.get("thread_id") or ""
    return tid[len("chat-"):] if tid.startswith("chat-") else None


@tool
async def recall_history(
    question: str,
    config: RunnableConfig,
    scope: Literal["auto", "this_chat", "all_chats"] = "auto",
    after: Optional[str] = None,
    before: Optional[str] = None,
) -> str:
    """
    Search the student's saved chat history and answer a question about it.
    Use when the student refers to something said earlier that is NOT in the recent
    messages or in THREAD MEMORY: "what did I get wrong last week", "the list you gave
    me at the start", "what did we discuss 4 days ago", "in my other chat".

    Args:
        question: what to find, self-contained (no pronouns), e.g. "what the student got wrong about the medulla".
        scope: leave as "auto": it searches this chat plus the chats most related to the question,
            so one call covers "earlier in this chat", "last week" and "in my other chat".
            Use "this_chat" only to restrict it to the current conversation.
        after: optional start date YYYY-MM-DD (inclusive), computed from TODAY in the prompt.
        before: optional end date YYYY-MM-DD (exclusive).
    """
    from services.chat_recall import recall
    user_id, _ = get_user_context_from_config(config)
    if not user_id:
        return "Recall is not available (no signed-in user)."
    try:
        res = await recall(summarization_llm, user_id=user_id, question=question,
                           current_thread_id=_chat_thread_pk(config), scope=scope,
                           after=after, before=before)
    except Exception as e:
        print(f"❌ recall_history failed: {type(e).__name__}: {e}")
        return "Recall failed; the saved history could not be searched right now."
    print(f"🧠 recall_history scope={res['scope']} threads={len(res.get('threads') or [])} hits={len(res['hits'])} found={res['found']}")
    if not res["found"]:
        where = "this chat" if scope == "this_chat" else "this chat or the student's other saved chats"
        return f"Nothing in {where} answers that."
    return f"From the student's saved chats: {res['answer']}"


# Response tools - return data, LLM generates follow-up response
response_tools = [web_search, recall_history]

# ============================================================
# UNIFIED AGENT LLM (All Tools)
# ============================================================
# Agentic RAG: LLM has all tools and decides which to use.
# No router - the LLM is intelligent enough to pick the right tool.

# Formatting rules (citations, math, style). They used to be fetched with the get_rules tool, which
# the prompt told the model to call before every search: one extra LLM round trip per turn on models
# that obey it. With RULES_INLINE (default on) they are part of the system prompt instead, placed in
# its static part so OpenAI's prompt cache covers them, and get_rules is not offered
# (docs/topics/chat_memory_and_fixes_plan.html section 13).
RULES_INLINE = os.getenv("CHAT_RULES_INLINE", "1") == "1"

# All tools available to the agent
all_agent_tools = knowledge_tools + ui_tools + response_tools
if RULES_INLINE:
    all_agent_tools = [t for t in all_agent_tools if t.name != "get_rules"]

# Unified agent LLM with all tools bound
agent_llm = _base_llm.bind_tools(all_agent_tools)

# ToolNode for executing tools (knowledge tools + web_search)
# UI tools are handled by frontend, but included for LLM awareness
agent_tool_node = ToolNode(knowledge_tools + response_tools)


# ============================================================
# HELPER: EXTRACT USER CONTEXT FROM CONFIG
# ============================================================
def get_user_context_from_config(config: dict) -> tuple[Optional[str], Optional[str]]:
    """
    Read user_id and doc_id from config["configurable"]. The caller
    (api.py /chat/stream handler) puts them there explicitly when
    invoking the graph — derived from the ChatThread row.

    thread_id is now just `chat-{thread_uuid}` and carries no scope
    information; that lives on the ChatThread row in Postgres.
    """
    configurable = config.get("configurable", {}) if config else {}
    return configurable.get("user_id"), configurable.get("doc_id")


# ============================================================
# UNIFIED AGENT PROMPT
# ============================================================
AGENT_PROMPT = """You are Voxam, an intelligent study assistant with access to the user's documents.

TOOLS:
- search_documents(query): FACTOID retrieval — single-concept lookups, definitions,
  "what is X" questions. Vanilla hybrid search, fastest path.
- search_documents_concept(query): MULTI-CONCEPT retrieval — comparisons, relationship
  queries, "how does X relate to Y", "everything this doc says about X". Adds a
  graph traversal hop via concept edges; slower but richer for these queries.
- list_chapter_contents(chapter?): SUMMARIZATION / OVERVIEW — outline of chapters
  and sections, no vector search. Use when the user wants the document's structure
  rather than specific content.
- query_structure(question): Free-form structure queries via Cypher (counts,
  lists of definitions, etc.).
- get_questions(chapter?, difficulty?, count?): Retrieve practice questions
- get_rules(topics): Get formatting rules - call with ["math"], ["sources"], ["style"], or ["tools"]
- request_qp_form(): Show form to create an exam/quiz/test
- request_upload_ui(): Show form to upload a new document
- request_learn_form(): Show form to start a separate voice learning session (only when asked for one)
- web_search(query): Search web (only after user confirms)
- recall_history(question, scope, after?, before?): Search the student's saved chats (this one or all)

WORKFLOW:
1. If query involves math/equations → call get_rules(["math"]) first
2. If you'll use any search tool → call get_rules(["sources"]) first to learn citation format
3. Use the appropriate tool for the task
4. Follow the retrieved rules exactly

DECISION PROCESS — pick the retrieval tool by query intent (a request with several independent parts makes several calls: see PARALLEL SEARCHES):
- "What is X?", "Define X", single-fact lookup           → search_documents
- ANY query with "compare", "vs", "versus", "difference",
  "different", "relate", "relationship", "connection", OR
  any query naming 2+ specific concepts                  → search_documents_concept
  (examples: "compare X and Y", "how does X relate to Y",
   "X vs Y", "what's the connection between X and Y")
- "Summarize the chapter", "What's in this doc?",
  "Outline the document", "list all sections"            → list_chapter_contents
- "How many chapters?", "List definitions", count/list   → query_structure
- "Quiz me" / practice                                   → get_questions
- "Upload a file" / "create an exam" / "start a voice
  learning session" (explicit requests only)             → request_*_form tools
- "Help me revise X", "let's go through X"               → answer in the chat (search, then teach)
- Something from earlier that is not in the recent
  messages or THREAD MEMORY                              → recall_history

ROUTING DISCIPLINE: a comparison or relationship query must not be searched with ONE combined
query: it retrieves blocks for one side only and misses the other. Search each side separately
(see PARALLEL SEARCHES). search_documents_concept may be used for a side that needs the related
concepts of its document.

PARALLEL SEARCHES: when a request has several independent parts, make ALL the search calls in
the SAME turn, one call per part, and answer only after they return. A part is a document,
a chapter, a topic or a concept the student asks about: comparing documents (one call per
document, with doc set to that document's exact title from USER'S DOCUMENTS), two different
topics inside one document, or a report or summary over many subjects (one call per subject).
Write each call's query about its own part only: NEVER put two parts in one query and never repeat
the whole question in every call (for "capacitor versus coil", the queries are "energy stored in a
capacitor" and "energy stored in an inductor coil"). Do not search the parts one after another over
several rounds. Set doc whenever the student names or clearly means a document; leave it empty
to search all documents.

ALWAYS-SEARCH RULE (do not skip): for ANY content-related question (factoid,
conceptual, comparison, definition, "why", "how", "what is"), you MUST call
ONE of search_documents / search_documents_concept / list_chapter_contents
BEFORE composing an answer. Only fall back to general knowledge with the
"*This answer is from general knowledge*" disclaimer AFTER a search has
returned 0 sources or only irrelevant content. Skipping the search and
guessing at "this isn't in the document" is wrong — let the retrieval
prove it.

QUERY CONSTRUCTION (CRITICAL for both search tools):
- Neither tool has memory of prior turns. Always pass a self-contained query that
  re-states the topic explicitly. Never pass pronouns ("it", "that", "they",
  "the other") — resolve them from the conversation history first.
- Example: if the user just discussed the ICJ and now asks "what about its
  jurisdiction?", pass "ICJ jurisdiction" — not "its jurisdiction".

TODAY: {today}

{user_documents_section}
{active_document_section}
{summary_section}

WORKING CONTEXT:
{working_context}

CORE RULES:
1. When search_documents returns SOURCES_FOR_CITATION, embed it at the END of your response as: <!-- SOURCES: [...] -->
2. If multiple documents exist and the question names or implies none, search all of them (doc empty); ask only if the answer truly depends on picking one
3. When user answers a clarifying question, USE that answer to complete the task
4. GENERAL CHAT: When no document selected, respond neutrally. Don't assume study intent.
5. SOURCE TRANSPARENCY:
   - If answering from search_documents results → include the sources marker (<!-- SOURCES: [...] -->)
   - If answering from general knowledge (topic not found in documents or no document selected) → end response with:
     "*This answer is from general knowledge, not your documents.*"
6. GROUNDING: when you answer from retrieved passages, state only what those passages
   support. Do not add facts, examples, numbers or explanations that are not in the
   retrieved text, even if you know them to be true. If the passages answer only part
   of the question, answer that part and say plainly which part the document does not
   cover. If they do not answer it at all, say so in your first sentence instead of
   presenting general knowledge as if it came from the document.
7. MEMORY: THREAD MEMORY (when present) holds what was established earlier in this chat:
   facts the student told you, their answers you checked, lists you gave. For a question about
   something the student said, asked or was told earlier, look in the recent messages and in
   THREAD MEMORY first, and answer directly if it is there. If it is in neither, you MUST call
   recall_history before answering: the student's saved chats are searchable, and scope "auto"
   (the default) covers this chat and the most related other chats in one call. Never tell the
   student they "haven't mentioned" something, or that you "can't see" earlier messages,
   without calling recall_history first. For other days ("yesterday", "4 days ago", "last
   week") compute after/before from TODAY.
8. Earlier assistant messages end with a line "[turn note: ...]" recording the tools used and
   pages cited in that turn. It is a note for you; never write such a line yourself.
9. QUOTES: a student message may start with "[The student highlighted this part of ...]".
   That highlighted text is exactly what the question is about: answer about it, and if you need
   the document passage behind it, search using its key terms.

Respond based on the conversation history and working context above."""


def _with_inline_rules(prompt: str) -> str:
    """AGENT_PROMPT with the rule files inlined and the per-turn sections moved to the end.

    Static text first (tool guide, routing, core rules, the rules themselves) and the parts that
    change per user or per turn (date, documents, memory, working context) last, so the long
    static prefix is identical on every call and OpenAI caches it."""
    rules_dir = Path(__file__).parent / "rules"
    rules = "\n\n".join(
        f"## Rules for: {topic}\n\n{(rules_dir / name).read_text()}"
        for topic, name in [("sources", "source_citation.md"), ("math", "math_formatting.md"),
                            ("style", "response_style.md")])
    rules = rules.replace("{", "{{").replace("}", "}}")  # the prompt is a str.format template
    p = prompt.replace('- get_rules(topics): Get formatting rules - call with ["math"], ["sources"], ["style"], or ["tools"]\n', "")
    p = re.sub(r"1\. If query involves math/equations.*?\n2\. If you'll use any search tool.*?\n"
               r"3\. Use the appropriate tool for the task\n4\. Follow the retrieved rules exactly",
               "1. Use the appropriate tool for the task\n2. Follow the RULES section below exactly "
               "(citation format, math, style)", p, flags=re.S)
    dynamic = re.search(r"TODAY: \{today\}.*?WORKING CONTEXT:\n\{working_context\}\n", p, flags=re.S)
    if not dynamic:
        raise RuntimeError("AGENT_PROMPT layout changed; update _with_inline_rules")
    p = p.replace(dynamic.group(0), "").replace(
        "Respond based on the conversation history and working context above.", "")
    return (p.rstrip() + "\n\nRULES:\n" + rules + "\n\n" + dynamic.group(0)
            + "\nRespond based on the conversation history and working context above.")


if RULES_INLINE:
    AGENT_PROMPT = _with_inline_rules(AGENT_PROMPT)

# The prompt is a long static part followed by the parts that change per user or per turn. They are
# split so DYNAMIC_AFTER_HISTORY can send the static part, then the history, then the changing part:
# the history can then sit inside the cached prefix. The static part has no placeholders, so
# AGENT_PROMPT_STATIC.format() only unescapes braces.
_DYNAMIC_AT = AGENT_PROMPT.index("TODAY: {today}")
AGENT_PROMPT_STATIC = AGENT_PROMPT[:_DYNAMIC_AT]
AGENT_PROMPT_DYNAMIC = AGENT_PROMPT[_DYNAMIC_AT:]


# Per-user TTL cache. The docs list rarely changes within a chat session and
# is read 2× per turn (once at first agent_node, again on the loop-back after
# tool execution). Caching for 60s eliminates redundant Neo4j round trips.
_USER_DOCS_CACHE: dict[str, tuple[float, str]] = {}
_USER_DOCS_TTL_SEC = 60


def invalidate_user_documents_cache(user_id: str | None = None) -> None:
    """Clear the docs cache for a specific user, or all users if None.
    Call this after a new document upload completes so the agent picks it up
    on the next turn instead of waiting for TTL."""
    if user_id is None:
        _USER_DOCS_CACHE.clear()
    else:
        _USER_DOCS_CACHE.pop(user_id, None)


async def get_user_documents_list(user_id: str) -> str:
    """Get list of user's documents from Neo4j for context awareness.
    Cached per user_id with 60s TTL to avoid duplicate queries within a turn."""
    if not user_id:
        return "No documents available (user not authenticated)"

    import time as _time
    cached = _USER_DOCS_CACHE.get(user_id)
    now = _time.time()
    if cached and (now - cached[0]) < _USER_DOCS_TTL_SEC:
        return cached[1]

    from ingestion_workflow import get_neo4j_driver

    def _query():  # sync Neo4j driver: run in a thread so it never stalls the event loop
        with get_neo4j_driver().session() as session:
            result = session.run("""
                MATCH (u:User {id: $user_id})-[:UPLOADED]->(d:Document)
                RETURN d.title AS title, d.documentId AS doc_id
                ORDER BY d.title
                LIMIT 100
            """, user_id=user_id)
            return [{"title": r["title"], "doc_id": r["doc_id"]} for r in result]

    try:
        docs = await asyncio.to_thread(_query)

        if not docs:
            payload = "No documents uploaded yet."
        else:
            payload = "USER'S DOCUMENTS:\n" + "\n".join(
                f"- {d['title']} (id: {d['doc_id']})" for d in docs
            )
        _USER_DOCS_CACHE[user_id] = (now, payload)
        return payload
    except Exception as e:
        print(f"⚠️ Failed to get user documents: {e}")
        return "Documents list unavailable."


def build_working_context(messages: list) -> str:
    """
    Build working context from recent messages.
    Detects clarifying question → answer patterns and preserves intent.

    This helps the agent understand when a short user response (UUID, number, "yes")
    is answering a previous clarifying question, not a new standalone query.
    """
    if not messages:
        return ""

    # Get the current user message
    current_msg = ""
    for msg in reversed(messages):
        if isinstance(msg, HumanMessage) and msg.content:
            current_msg = msg.content.strip()
            break

    if not current_msg:
        return ""

    # If user's message is substantial (> 5 words), it's probably a complete query
    if len(current_msg.split()) > 5:
        return current_msg

    # Check for patterns suggesting this is a response to a clarifying question
    is_short_response = (
        re.match(r'^[a-f0-9\-]{36}$', current_msg.lower()) or  # UUID
        re.match(r'^\d+$', current_msg) or  # Number
        current_msg.lower() in ['yes', 'no', 'ok', 'sure', 'yeah', 'yep', 'nope'] or
        len(current_msg.split()) <= 3
    )

    if not is_short_response:
        return current_msg

    # Look for the last AI message that asked a question
    for msg in reversed(messages[:-1]):
        if isinstance(msg, AIMessage) and msg.content and '?' in msg.content:
            ai_content = msg.content.strip()
            # Truncate long questions
            if len(ai_content) > 200:
                ai_content = ai_content[:200] + "..."
            return f"[Answering: {ai_content}] User response: {current_msg}"

    return current_msg


# Answer length is most of the time a student waits (about 75 tokens a second once the answer starts), so an answer of 350
# tokens streams for about 5 s. Off by default (CHAT_CONCISE=1 turns it on) until its effect on answers is measured.
CONCISE_NOTE = (
    "\n\nANSWER LENGTH (this turn): give the direct answer in the first sentence. Definitions and one-fact questions: at most "
    "80 words. Explanations and comparisons: at most 180 words. No closing summary and no offer to say more; the student "
    "will ask if they want more. Keep the sources marker and any equations."
)


def assemble_llm_messages(messages: list, prompt_values: dict) -> list:
    """What the agent model is sent: the system prompt, the earlier turns as conversation only
    (user message + final answer + a one-line tool note), and the current turn in full; unanswered
    form calls get a synthetic reply (agents/chat_history.py). The window rule and the prompt
    order follow the HISTORY_* and DYNAMIC_AFTER_HISTORY settings above."""
    if HISTORY_TOKEN_BUDGET > 0:
        window = dict(max_turns=HISTORY_MAX_TURNS, token_budget=HISTORY_TOKEN_BUDGET,
                      anchor_turns=HISTORY_ANCHOR_TURNS)
    else:
        window = dict(max_turns=CONTEXT_TURNS_TO_LLM, anchor_turns=HISTORY_ANCHOR_TURNS)
    note = CONCISE_NOTE if os.getenv("CHAT_CONCISE", "0") == "1" else ""   # read per call so a test can switch it
    if DYNAMIC_AFTER_HISTORY:
        earlier_view, current_view = build_llm_history_parts(messages, **window)
        return ([SystemMessage(content=AGENT_PROMPT_STATIC.format().rstrip())] + earlier_view
                + [SystemMessage(content=AGENT_PROMPT_DYNAMIC.format(**prompt_values) + note)] + current_view)
    return [SystemMessage(content=AGENT_PROMPT.format(**prompt_values) + note)] + build_llm_history(messages, **window)


async def agent_node(state: ChatState, config: RunnableConfig = None) -> dict:
    """
    Unified agent node that can use any tool based on query needs.
    Loops until no more tool calls (handled by graph structure).

    The agent decides:
    - Structure questions → query_structure tool
    - Content questions → search_documents tool
    - Practice questions → get_questions tool
    - Actions → request_*_form tools
    - Ambiguous → asks clarifying question in response
    """
    messages = state.get("messages", [])
    thread_memory = state.get("thread_memory") or tm.legacy_memory(state.get("conversation_summary"))

    # Get user_id and doc_id from config's thread_id
    user_id, doc_id = get_user_context_from_config(config)

    # Build working context (captures intent across clarifying questions)
    working_context = build_working_context(messages)

    print(f"🤖 Agent processing: '{working_context[:80]}...' (user: {user_id}, doc: {doc_id})")

    # Build context sections for the prompt
    user_documents_section = await get_user_documents_list(user_id) if user_id else ""

    if doc_id:
        active_document_section = f"ACTIVE DOCUMENT: Currently viewing document with ID: {doc_id}"
    else:
        active_document_section = "ACTIVE DOCUMENT: None selected (general chat mode)"

    memory_block = tm.render_memory(thread_memory)
    if memory_block:
        summary_section = f"""
THREAD MEMORY (established earlier in this chat; background, do NOT repeat unprompted):
{memory_block}
"""
    else:
        summary_section = ""

    now = datetime.now(timezone.utc)
    prompt_values = dict(
        today=f"{now.date().isoformat()} ({now.strftime('%A')})",
        user_documents_section=user_documents_section,
        active_document_section=active_document_section,
        summary_section=summary_section,
        working_context=working_context,
    )

    llm_messages = assemble_llm_messages(messages, prompt_values)

    # Stream response using unified agent_llm (has all tools)
    full_response = None
    async for chunk in agent_llm.astream(llm_messages, config=config):
        if full_response is None:
            full_response = chunk
        else:
            full_response = full_response + chunk

    # Check for tool calls
    if full_response.tool_calls:
        if dynamic_budget_on():
            n_search = sum(1 for tc in full_response.tool_calls if tc["name"] in ("search_documents", "search_documents_concept"))
            for tc in full_response.tool_calls:
                if tc["name"] in ("search_documents", "search_documents_concept"):
                    tc["args"]["parts"] = n_search
        tool_names = [tc['name'] for tc in full_response.tool_calls]
        print(f"🔧 Agent tool calls: {tool_names}")
        return {"messages": [full_response], "user_id": user_id, "doc_id": doc_id}
    else:
        print(f"✅ Agent response ({len(full_response.content)} chars)")
        return {"messages": [AIMessage(content=full_response.content)], "user_id": user_id, "doc_id": doc_id}


# ============================================================
# THREAD MEMORY UPDATE (after the answer)
# ============================================================
# Replaces the old summarization node, which ran before the agent (adding its latency to the
# turn), only after 20 conversation messages, cut its input to the last 4000 characters, kept
# 3-5 sentences about topics, failed silently, and "trimmed" by assigning a shorter list to a
# reducer field (a no-op). See agents/thread_memory.py.

# The thread-memory update (about 2.5 s, every second turn) used to run as a graph node
# after the answer. The answer was already streamed, but the HTTP stream only closed after it, and
# the chat page keeps the input disabled until the stream closes. With MEMORY_AFTER_REPLY (default
# on) the turn ends at the answer and /chat/stream runs update_memory_after_reply() in the
# background (services/chat_turn.after_reply), with persistence, embedding and the credit deduction.
MEMORY_AFTER_REPLY = os.getenv("CHAT_MEMORY_AFTER_REPLY", "1") == "1"


async def update_memory_after_reply(graph, config) -> bool:
    """Run the memory update for a finished turn if one is due. Returns True if memory changed.
    Written as the `memory` node (its only edge is to END), so no step is left pending.
    Must not run concurrently with a turn on the same thread (chat_turn.thread_lock)."""
    snap = await graph.aget_state(config)
    state = snap.values if snap else None
    if not state or not should_update_summary(state):
        return False
    update = await memory_update_node(state, config)
    await graph.aupdate_state(config, update, as_node="memory")
    return "thread_memory" in update


def should_update_summary(state: ChatState) -> bool:
    """Kept for callers/tests of the old name: True when enough turns wait to be folded."""
    return tm.should_update_memory(state.get("messages", []), state.get("summarized_through_id"))


async def memory_update_node(state: ChatState, config: RunnableConfig = None) -> dict:
    """Fold completed turns into the structured thread memory; trim the checkpoint."""
    import time as _time
    messages = state.get("messages", [])
    memory = state.get("thread_memory") or tm.legacy_memory(state.get("conversation_summary"))
    boundary = state.get("summarized_through_id")
    turns = tm.pending_turns(messages, boundary)
    t0 = _time.time()
    new_mem, new_boundary, err = await tm.update_memory(summarization_llm, memory, turns)
    if err:
        # Loud, and the boundary stays put so these turns are retried next time.
        return {"memory_error": err}
    print(f"🧠 Thread memory updated: {len(turns[:tm.MAX_TURNS_PER_UPDATE])} turn(s) folded in "
          f"{_time.time() - t0:.1f}s; checks={len(new_mem['checks'])} facts={len(new_mem['student_facts'])} "
          f"points={len(new_mem['key_points'])}")
    result = {
        "thread_memory": new_mem,
        "conversation_summary": new_mem.get("narrative") or state.get("conversation_summary"),
        "summarized_through_id": new_boundary,
        "memory_error": None,
    }
    # Trim: remove whole turns that are both folded into memory and older than MAX_TURNS_IN_REDIS.
    # Postgres keeps every message, so recall_history can still find them. RemoveMessage is
    # needed because `messages` uses the add_messages reducer (assigning a shorter list is a no-op).
    all_turns = split_turns(messages)
    boundary_idx = next((i for i, t in enumerate(all_turns)
                         if isinstance(t[0], HumanMessage) and t[0].id == new_boundary), None)
    if boundary_idx is not None and len(all_turns) > MAX_TURNS_IN_REDIS:
        cut = min(boundary_idx, len(all_turns) - MAX_TURNS_IN_REDIS)
        removals = [RemoveMessage(id=m.id) for t in all_turns[:cut] for m in t if m.id]
        if removals:
            result["messages"] = removals
            print(f"🗑️ Removed {len(removals)} folded messages ({cut} turns) from the checkpoint")
    return result


# ============================================================
# GRAPH CONSTRUCTION - UNIFIED AGENT LOOP
# ============================================================
def should_continue(state: ChatState) -> str:
    """
    Check if we should execute tools or end.

    - Knowledge tools (search_documents, query_structure, get_questions, get_rules) → execute → loop back
    - Response tools (web_search, recall_history) → execute → loop back
    - UI tools (request_*_form) → END (frontend handles)
    - No tools → END
    The turn is over in the last two cases; "memory" runs the thread-memory update first when
    enough turns are waiting.
    """
    messages = state.get("messages", [])
    if not messages:
        return "end"

    def _finish() -> str:
        return "memory" if (not MEMORY_AFTER_REPLY and should_update_summary(state)) else "end"

    last_message = messages[-1]
    if not hasattr(last_message, 'tool_calls') or not last_message.tool_calls:
        return _finish()

    # UI tools that frontend handles (no execution needed)
    # NOTE: show_sources removed - sources are now embedded in response text
    ui_tool_names = {"request_qp_form", "request_upload_ui", "request_learn_form"}

    # Knowledge/response tools that need execution
    execute_tool_names = {
        "search_documents",
        "search_documents_concept",
        "list_chapter_contents",
        "query_structure",
        "get_questions",
        "get_rules",
        "web_search",
        "recall_history",
    }

    for tc in last_message.tool_calls:
        tool_name = tc.get("name")
        if tool_name in execute_tool_names:
            print(f"🔄 Tool needs execution: {tool_name}")
            return "tools"

    # All tool calls are UI tools - frontend handles them
    print(f"🎨 UI tools detected: {[tc.get('name') for tc in last_message.tool_calls]} - ending")
    return _finish()


def create_chat_workflow():
    """
    Create the Unified Agent chat workflow (uncompiled).

    Flow:
      START → credit_check → agent ⇄ tools → [memory] → END
      (memory = thread-memory update after the answer, every 2 completed turns)

    Unified agent LLM has ALL tools:
      - Knowledge tools: search_documents, query_structure, get_questions, get_rules
      - UI tools: request_qp_form, request_upload_ui, request_learn_form
      - Response tools: web_search, recall_history
    """
    workflow = StateGraph(ChatState)

    # Add nodes
    workflow.add_node("credit_check", credit_check_node)
    workflow.add_node("search_first", search_first_node)
    workflow.add_node("memory", memory_update_node)
    workflow.add_node("agent", agent_node)
    workflow.add_node("tools", agent_tool_node)

    # Routing after credit check
    def route_after_credit_check(state: ChatState) -> str:
        if not state.get("credit_check_passed", True):
            return "end"
        return "search_first"

    # START → Credit check
    workflow.add_edge(START, "credit_check")

    # Credit check → Conditional: summarization (if needed) OR agent OR END (no credits)
    workflow.add_conditional_edges(
        "credit_check",
        route_after_credit_check,
        {
            "search_first": "search_first",
            "end": END,
        }
    )
    workflow.add_edge("search_first", "agent")

    # Agent → Conditional: tools (if tool calls) OR END (no tools / UI tools)
    workflow.add_conditional_edges(
        "agent",
        should_continue,
        {
            "tools": "tools",
            "memory": "memory",
            "end": END,
        }
    )
    workflow.add_edge("memory", END)

    # Tools → Agent (loop back for follow-up after tool execution)
    workflow.add_edge("tools", "agent")

    return workflow


# ============================================================
# LAZY GRAPH INITIALIZATION
# ============================================================
# Graph must be created lazily because:
# 1. AsyncRedisSaver requires an event loop (doesn't exist at module import)
# 2. AG-UI/CopilotKit uses async methods that need async-compatible checkpointer

_chat_graph_cache = None

def get_chat_graph():
    """
    Lazy factory for chat graph with AsyncRedisSaver.
    Creates the graph on first call and caches it.
    Must be called within an async context (e.g., FastAPI request handler).
    """
    global _chat_graph_cache
    
    if _chat_graph_cache is not None:
        return _chat_graph_cache
    
    workflow = create_chat_workflow()
    REDIS_URI = os.getenv("REDIS_URI", "redis://localhost:6379")
    
    try:
        # 24h sliding TTL — refresh_on_read keeps active threads warm; cold
        # threads evict naturally and rehydrate from Postgres on next access.
        checkpointer = AsyncRedisSaver(
            redis_url=REDIS_URI,
            ttl={"default_ttl": 1440, "refresh_on_read": True},
        )
        print(f"✅ Using AsyncRedisSaver (TTL=24h, refresh-on-read) ({REDIS_URI})")
        _chat_graph_cache = workflow.compile(checkpointer=checkpointer)
    except Exception as e:
        print(f"⚠️ Redis connection failed: {e}")
        print("⚠️ Falling back to MemorySaver (no persistence)")
        from langgraph.checkpoint.memory import MemorySaver
        checkpointer = MemorySaver()
        _chat_graph_cache = workflow.compile(checkpointer=checkpointer)
    
    return _chat_graph_cache


# For backwards compatibility - create sync version for CLI testing
def create_chat_graph():
    """Create graph with MemorySaver for sync contexts (CLI testing)."""
    workflow = create_chat_workflow()
    from langgraph.checkpoint.memory import MemorySaver
    return workflow.compile(checkpointer=MemorySaver())


# Backwards compatibility export (uses MemorySaver, for CLI only)
chat_graph = create_chat_graph()


# ============================================================
# CLI TEST
# ============================================================
if __name__ == "__main__":
    print("🧪 Testing Unified Agent Chat...\n")

    # Test conversation
    test_messages = [
        "Hello!",  # Simple greeting
        "What chapters does my document have?",  # Should use query_structure
        "Explain the main concept",  # Should use search_documents
    ]

    config = {"configurable": {"thread_id": "test-thread-1"}}

    for i, query in enumerate(test_messages, 1):
        print(f"\n{'='*60}")
        print(f"Turn {i}: {query}")
        print('='*60)

        result = chat_graph.invoke(
            {"messages": [HumanMessage(content=query)]},
            config=config
        )

        # Print response
        last_msg = result["messages"][-1]
        if hasattr(last_msg, 'tool_calls') and last_msg.tool_calls:
            print(f"\n🔧 Tool calls: {[tc['name'] for tc in last_msg.tool_calls]}")
        if last_msg.content:
            print(f"\n🤖 Response:\n{last_msg.content[:500]}...")
