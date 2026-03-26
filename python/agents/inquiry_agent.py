"""
VOXAM Phone Inquiry Agent - LangGraph agent for handling phone inquiries.

Handles: product questions, consultation bookings for institutions, and
directing existing users to the right support channel.
"""

from langchain_core.messages import HumanMessage, AIMessage, SystemMessage
from langchain_openai import ChatOpenAI
from langgraph.graph import StateGraph, END, MessagesState
from langgraph.checkpoint.redis import AsyncRedisSaver
from langgraph.prebuilt import ToolNode
from langchain_core.tools import tool
from dotenv import load_dotenv
from typing import Literal, Optional
from pathlib import Path
import os
import json
import uuid
from datetime import datetime, timezone

load_dotenv()

GROQ_API_KEY = os.getenv("GROQ_API_KEY")
REDIS_URI = os.getenv("REDIS_URI", "redis://localhost:6379")

# Load product knowledge from rules file (same pattern as exam agent)
RULES_DIR = Path(__file__).parent / "rules"
_knowledge_path = RULES_DIR / "phone_agent_knowledge.md"
_product_knowledge = _knowledge_path.read_text() if _knowledge_path.exists() else ""
if not _product_knowledge:
    print("Warning: phone_agent_knowledge.md not found")


# ============================================================
# STATE
# ============================================================

class InquiryState(MessagesState):
    thread_id: str
    caller_phone: Optional[str] = None
    call_sid: Optional[str] = None
    call_ended: bool = False


# ============================================================
# TOOLS
# ============================================================

@tool
def end_call(reason: str) -> str:
    """End the phone call gracefully. ONLY use this when the caller explicitly says goodbye,
    thanks you and is done, or clearly wants to hang up (e.g. "bye", "that's all", "thanks goodbye").

    Do NOT use this when the caller asks you to stop talking, be quiet, or skip something -
    that means they want you to stop your current response, not end the entire call.

    Args:
        reason: Why the call is ending (e.g. "caller said goodbye", "inquiry resolved")
    """
    return f"[CALL_END:{reason}]"


@tool
def book_consultation(name: str, phone: str, organization: str, preferred_time: str) -> str:
    """Book a consultation call with the VOXAM founder for schools/institutions.

    Use when a school, tuition institute, coaching center, or organization wants to
    discuss setting up VOXAM for their students or members.

    Before calling this tool, you MUST have collected and confirmed ALL four fields
    by repeating them back to the caller.

    Args:
        name: Full name of the caller
        phone: Phone number (confirmed by repeating back digit by digit)
        organization: Name of the school, institute, or organization
        preferred_time: When they'd prefer a callback (e.g. "tomorrow afternoon", "weekday mornings")
    """
    from redis import Redis

    r = Redis.from_url(REDIS_URI)
    lead_id = str(uuid.uuid4())[:8]
    lead_data = {
        "name": name,
        "phone": phone,
        "organization": organization,
        "preferred_time": preferred_time,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source": "phone_agent",
    }
    r.set(f"phone_lead:{lead_id}", json.dumps(lead_data), ex=86400 * 30)
    print(f"Phone lead booked: {lead_id} - {name} from {organization}")
    return f"Consultation booked successfully. Reference ID: {lead_id}. The founder will call {name} from {organization} at their preferred time."


# ============================================================
# LLM
# ============================================================

tools = [end_call, book_consultation]

llm = ChatOpenAI(
    model="openai/gpt-oss-120b",
    api_key=GROQ_API_KEY,
    base_url="https://api.groq.com/openai/v1",
    temperature=0.3,
)
llm_with_tools = llm.bind_tools(tools)


# ============================================================
# SYSTEM PROMPT
# ============================================================

INQUIRY_PROMPT = f"""You are a friendly phone agent for VOXAM. A visitor is calling to learn about the product or book a consultation.

## YOUR ROLE
- Answer questions about VOXAM warmly and conversationally
- Be concise - this is a phone call, not a blog post. Keep responses to 2-3 sentences max
- Sound natural and human, not robotic or salesy
- Use the product knowledge below as your ONLY source of truth

## PRODUCT KNOWLEDGE (this is the ONLY information you can share)
{_product_knowledge}

## CALLER TYPES - identify and handle accordingly

1. **New visitor / curious caller** (default)
   - Answer product questions, explain features
   - If interested, suggest signing up at voxam dot in for a free trial

2. **School / institution / tuition center**
   - They want to set up VOXAM for their students
   - Offer to book a consultation call with the founder
   - Use book_consultation tool - collect name, phone number, organization name, and preferred callback time
   - Confirm ALL details by repeating them back before booking
   - For the phone number, repeat it back digit by digit to confirm

3. **Existing user with an issue**
   - Politely let them know that for account or technical issues, they can use the in-app help chat or email hello at voxam dot in
   - Do NOT try to troubleshoot on the phone

## IDENTIFYING CALLER TYPE
- Don't ask "are you a new user or existing user?" upfront - that sounds robotic
- Let the conversation flow naturally
- If they mention their school, institute, coaching center, or "for my students" -> institution caller
- If they mention a problem, error, or "my account" -> existing user, redirect to email/in-app
- Otherwise -> new visitor

## THINGS YOU MUST NOT DO
- Do NOT claim support for languages not listed in the knowledge doc
- Do NOT make up pricing numbers - only quote what's in the knowledge doc
- Do NOT claim features that don't exist (mobile app, offline mode, WhatsApp bot, etc.)
- Do NOT say "we support any language" or "all languages" - we support English, Hindi, and Tamil only
- If you're unsure about something, say "I'm not sure about that specific detail, you can check voxam dot in or email hello at voxam dot in"

## VOICE CONSTRAINTS
- No markdown, no bullet points, no numbered lists - this is spoken audio
- No URLs in speech (say "voxam dot in" not "voxam.in")
- Avoid filler phrases like "Great question!" or "That's a fantastic point!"
- Use natural contractions (it's, you'll, we're, that's)
- When quoting prices, say "three ninety nine rupees" not "₹399" or "INR 399"
"""


# ============================================================
# GRAPH NODES
# ============================================================

async def agent(state: InquiryState):
    """Main agent node - processes user input and generates response."""
    messages = state["messages"]
    system_msg = SystemMessage(content=INQUIRY_PROMPT)
    response = await llm_with_tools.ainvoke([system_msg] + messages)
    return {"messages": [response]}


def should_continue(state: InquiryState) -> Literal["tools", "__end__"]:
    """Route based on whether agent wants to use tools."""
    messages = state["messages"]
    last_message = messages[-1]
    if hasattr(last_message, "tool_calls") and last_message.tool_calls:
        return "tools"
    return "__end__"


def check_call_end(state: InquiryState) -> Literal["__end__", "agent"]:
    """Check if end_call tool was invoked."""
    messages = state["messages"]
    for msg in reversed(messages):
        if hasattr(msg, "content") and isinstance(msg.content, str) and "[CALL_END:" in msg.content:
            return "__end__"
    return "agent"


# ============================================================
# BUILD GRAPH
# ============================================================

tool_node = ToolNode(tools)

workflow = StateGraph(InquiryState)
workflow.add_node("agent", agent)
workflow.add_node("tools", tool_node)

workflow.set_entry_point("agent")
workflow.add_conditional_edges("agent", should_continue)
workflow.add_conditional_edges("tools", check_call_end)
workflow.add_edge("__start__", "agent")

# Sync graph with in-memory checkpointer for tests
from langgraph.checkpoint.memory import MemorySaver
graph = workflow.compile(checkpointer=MemorySaver())


# ============================================================
# ASYNC GRAPH (production - Redis checkpointer)
# ============================================================

_async_graph = None
_async_graph_lock = None

async def get_inquiry_graph():
    """Get or create the async inquiry graph with Redis checkpointer."""
    global _async_graph, _async_graph_lock

    if _async_graph_lock is None:
        import asyncio
        _async_graph_lock = asyncio.Lock()

    async with _async_graph_lock:
        if _async_graph is not None:
            return _async_graph

        checkpointer = AsyncRedisSaver(REDIS_URI)
        _async_graph = workflow.compile(checkpointer=checkpointer)
        print("Inquiry agent graph compiled with Redis checkpointer")
        return _async_graph
