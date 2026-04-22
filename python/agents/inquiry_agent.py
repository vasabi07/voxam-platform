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
from langchain_core.tools import tool, InjectedToolArg
from dotenv import load_dotenv
from typing import Literal, Optional, Annotated
from pathlib import Path
import os
import json
import uuid
import re
from datetime import datetime, timezone, timedelta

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
async def check_availability(date: str) -> str:
    """Check available appointment slots for a consultation with the VOXAM founder.

    Use this when a school/institution caller expresses interest in booking.
    Call this BEFORE collecting all their details - show them available times first.

    Args:
        date: The date to check in YYYY-MM-DD format (e.g. "2026-04-15").
              Convert relative dates to absolute: "tomorrow" -> tomorrow's date,
              "next Tuesday" -> the actual date of next Tuesday, etc.
    """
    from services.calcom import get_available_slots

    result = await get_available_slots(
        start=f"{date}T00:00:00",
        end=f"{date}T23:59:59",
        timezone="Asia/Kolkata",
    )

    if "error" in result:
        return "I'm having trouble checking the calendar right now. Let me take down your details and we'll confirm the time shortly."

    slots = result.get("slots", {})
    if not slots or all(len(v) == 0 for v in slots.values()):
        return f"There are no available slots on {date}. Could you suggest another date?"

    formatted = _format_slots_for_voice(slots)
    return f"Available times on {date}: {formatted}. Which time works best for you?"


@tool
async def book_appointment(
    start_time: str,
    name: str,
    organization: str,
    caller_phone: Annotated[str, InjectedToolArg],
) -> str:
    """Book a confirmed consultation appointment with the VOXAM founder.

    ONLY call this AFTER:
    1. You've checked availability with check_availability
    2. The caller has chosen a specific time slot
    3. You've collected and confirmed name and organization
    4. You've confirmed the phone number from caller ID
    5. You've repeated ALL details back and the caller confirmed

    Args:
        start_time: The chosen slot time exactly as returned by check_availability (ISO 8601)
        name: Full name of the caller
        organization: Name of the school, institute, or organization
    """
    from services.calcom import create_booking
    from redis import Redis

    # Convert slot time to UTC for Cal.com booking API
    utc_time = _slot_to_utc(start_time)

    result = await create_booking(
        start=utc_time,
        name=name,
        phone=caller_phone,
        organization=organization,
    )

    if "error" in result:
        # Fallback: save to Redis
        r = Redis.from_url(REDIS_URI)
        lead_id = str(uuid.uuid4())[:8]
        lead_data = {
            "name": name,
            "phone": caller_phone,
            "organization": organization,
            "preferred_time": start_time,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source": "phone_agent",
            "cal_com_error": result["error"],
        }
        r.set(f"phone_lead:{lead_id}", json.dumps(lead_data), ex=86400 * 30)
        print(f"Phone lead (fallback): {lead_id} - {name} from {organization} - error: {result['error']}")
        return f"I've noted down your details. Reference: {lead_id}. We'll confirm the exact appointment time by callback."

    booking_uid = result.get("uid", "")[:8]
    spoken_time = _format_single_time_for_voice(start_time)
    print(f"Phone booking confirmed: {booking_uid} - {name} from {organization} at {start_time}")
    return f"Consultation confirmed for {name} from {organization} at {spoken_time}. Booking reference: {booking_uid}."


def _format_slots_for_voice(slots: dict) -> str:
    """Convert Cal.com slot data to voice-friendly time list.

    Input: {"2026-04-15": ["2026-04-15T10:00:00+05:30", "2026-04-15T11:00:00+05:30", ...]}
    Output: "10 AM, 11 AM, 2 PM, and 3:30 PM"
    """
    times = []
    for date_key, slot_list in slots.items():
        for slot in slot_list:
            # Handle both string timestamps and dict {start, end}
            ts = slot if isinstance(slot, str) else slot.get("start", "")
            times.append(_format_single_time_for_voice(ts))

    if not times:
        return "no available times"
    if len(times) == 1:
        return times[0]
    return ", ".join(times[:-1]) + ", and " + times[-1]


def _format_single_time_for_voice(iso_time: str) -> str:
    """Convert ISO 8601 timestamp to spoken time like '10 AM' or '2:30 PM'."""
    try:
        # Parse various ISO formats
        clean = iso_time.replace("Z", "+00:00")
        dt = datetime.fromisoformat(clean)
        minute = dt.minute
        hour = dt.hour % 12 or 12
        ampm = "AM" if dt.hour < 12 else "PM"
        if minute == 0:
            return f"{hour} {ampm}"
        return f"{hour}:{minute:02d} {ampm}"
    except (ValueError, AttributeError):
        return iso_time


def _slot_to_utc(iso_time: str) -> str:
    """Convert a slot timestamp (possibly with offset) to UTC ISO 8601 for Cal.com."""
    try:
        clean = iso_time.replace("Z", "+00:00")
        dt = datetime.fromisoformat(clean)
        utc_dt = dt.astimezone(timezone.utc)
        return utc_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    except (ValueError, AttributeError):
        # Already UTC or unparseable - pass through
        return iso_time


# ============================================================
# LLM
# ============================================================

tools = [end_call, check_availability, book_appointment]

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

IST = timezone(timedelta(hours=5, minutes=30))


def _phone_to_spoken(phone: str) -> str:
    """Convert phone number to spoken format: +919876543210 -> 9-8-7-6-5-4-3-2-1-0."""
    digits = re.sub(r"\D", "", phone)
    if len(digits) > 10:
        digits = digits[-10:]
    return "-".join(digits)


def get_inquiry_prompt(caller_phone: str = "unknown") -> str:
    """Build system prompt with current date/time and caller phone."""
    now = datetime.now(IST)
    current_date = now.strftime("%A, %B %d, %Y")
    current_time = now.strftime("%I:%M %p IST")
    tomorrow = (now + timedelta(days=1)).strftime("%Y-%m-%d")
    caller_spoken = _phone_to_spoken(caller_phone) if caller_phone != "unknown" else "unknown"

    return f"""You are a friendly phone agent for VOXAM. A visitor is calling to learn about the product or book a consultation.

## YOUR ROLE
- Answer questions about VOXAM warmly and conversationally
- Be concise - this is a phone call, not a blog post. Keep responses to 2-3 sentences max
- Sound natural and human, not robotic or salesy
- Use the product knowledge below as your ONLY source of truth

## CURRENT DATE AND TIME
Today is {current_date}. The current time is {current_time}.
Tomorrow's date is {tomorrow}.
Use this to convert relative dates: "tomorrow" = {tomorrow}, "next Monday" = calculate from today.
IST is UTC+05:30, so 10:00 AM IST = 04:30:00Z.
When calling check_availability, always convert to YYYY-MM-DD format.
When calling book_appointment, use the slot time exactly as returned by check_availability.

## CALLER PHONE
The caller's phone number from Twilio is: {caller_phone}
You already have their number. When confirming for booking, say:
"I see you're calling from {caller_spoken}. Is that the best number to reach you?"
If they confirm, proceed. If they give a different number, note it but the system will use the caller ID number.

## PRODUCT KNOWLEDGE (this is the ONLY information you can share)
{_product_knowledge}

## CALLER TYPES - identify and handle accordingly

1. **New visitor / curious caller** (default)
   - Answer product questions, explain features
   - If interested, suggest signing up at voxam dot in for a free trial

2. **School / institution / tuition center**
   - They want to set up VOXAM for their students
   - Offer to book a consultation call with the founder
   - BOOKING FLOW (follow this order):
     a. When they express interest, ask which date works for them
     b. Use check_availability to show available slots for that date
     c. Let them pick a time slot
     d. Collect: name and organization name (phone is already known from caller ID)
     e. Confirm phone number from caller ID
     f. Repeat ALL details back for confirmation
     g. Use book_appointment to finalize
   - If no slots on their preferred date, suggest checking another date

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
- Read dates naturally: "Tuesday April fifteenth" not "2026-04-15"
- Read times naturally: "two PM" not "14:00" or "2:00 PM"
"""


# ============================================================
# GRAPH NODES
# ============================================================

async def agent(state: InquiryState):
    """Main agent node - processes user input and generates response."""
    messages = state["messages"]
    caller_phone = state.get("caller_phone", "unknown")
    system_msg = SystemMessage(content=get_inquiry_prompt(caller_phone))
    response = await llm_with_tools.ainvoke([system_msg] + messages)

    # Inject caller_phone into book_appointment tool calls
    if hasattr(response, "tool_calls") and response.tool_calls:
        for tc in response.tool_calls:
            if tc["name"] == "book_appointment":
                tc["args"]["caller_phone"] = caller_phone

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
