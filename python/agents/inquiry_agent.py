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
import httpx
from datetime import datetime, timezone, timedelta

load_dotenv()

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
CEREBRAS_API_KEY = os.getenv("CEREBRAS_API_KEY")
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
# SMS
# ============================================================

async def _send_sms(to: str, body: str):
    """Send SMS via Twilio REST API (no SDK needed)."""
    account_sid = os.getenv("TWILIO_ACCOUNT_SID", "")
    auth_token = os.getenv("TWILIO_AUTH_TOKEN", "")
    from_number = os.getenv("TWILIO_PHONE_NUMBER", "")
    if not all([account_sid, auth_token, from_number]):
        print("Phone SMS: skipped (missing Twilio credentials)")
        return
    try:
        async with httpx.AsyncClient() as client:
            resp = await client.post(
                f"https://api.twilio.com/2010-04-01/Accounts/{account_sid}/Messages.json",
                auth=(account_sid, auth_token),
                data={"To": to, "From": from_number, "Body": body},
            )
            print(f"Phone SMS sent to {to}: {resp.status_code}")
    except Exception as e:
        print(f"Phone SMS failed: {e}")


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
    return f"Available times on {date}: {formatted}. Tell the caller the range and ask which time works. If they pick an off-slot time, suggest the nearest available slot."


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
    print(f"Phone booking: start={utc_time}, name={name}, phone={caller_phone}, org={organization}")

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
        return f"BOOKING FAILED - the slot is no longer available. Tell the caller: 'Sorry, that time slot just became unavailable. I've saved your details and someone will call you back to confirm a time. Your reference is {lead_id}.'"

    booking_uid = result.get("uid", "")[:8]
    meeting_url = result.get("meetingUrl", "")
    spoken_time = _format_single_time_for_voice(start_time)
    print(f"Phone booking confirmed: {booking_uid} - {name} from {organization} at {start_time}")

    # Send confirmation SMS with meeting link
    sms_body = f"Your VOXAM consultation is confirmed for {spoken_time}. Join here: {meeting_url}" if meeting_url else f"Your VOXAM consultation is confirmed for {spoken_time}."
    await _send_sms(caller_phone, sms_body)

    return f"BOOKING SUCCESS. Tell the caller: 'Your consultation is booked for {spoken_time}. You'll be speaking with the VOXAM founder. I've also sent a confirmation text to your phone with the meeting link. Is there anything else I can help with?'"


def _format_slots_for_voice(slots: dict) -> str:
    """Convert Cal.com slot data to a concise voice-friendly range summary.

    Input: {"2026-04-15": [{"start": "2026-04-15T09:00:00+05:30"}, ...]}
    Output: "9 AM to 4:30 PM, every 30 minutes (16 slots available)"
    If gaps exist: "9 AM to 11:30 AM and 1 PM to 4:30 PM, every 30 minutes"
    """
    parsed_times = []
    for date_key, slot_list in slots.items():
        for slot in slot_list:
            ts = slot if isinstance(slot, str) else slot.get("start", "")
            try:
                clean = ts.replace("Z", "+00:00")
                dt = datetime.fromisoformat(clean)
                parsed_times.append(dt)
            except (ValueError, AttributeError):
                pass

    if not parsed_times:
        return "no available times"

    parsed_times.sort()

    if len(parsed_times) == 1:
        return _format_single_time_for_voice(parsed_times[0].isoformat())

    # Detect contiguous ranges (gap > 45 min = new range)
    ranges = []
    range_start = parsed_times[0]
    prev = parsed_times[0]
    for t in parsed_times[1:]:
        gap = (t - prev).total_seconds() / 60
        if gap > 45:
            ranges.append((range_start, prev))
            range_start = t
        prev = t
    ranges.append((range_start, prev))

    # Detect interval (most common gap between consecutive slots)
    if len(parsed_times) >= 2:
        gaps = [(parsed_times[i+1] - parsed_times[i]).total_seconds() / 60 for i in range(len(parsed_times)-1)]
        interval = int(min(gaps)) if gaps else 30
    else:
        interval = 30

    range_strs = []
    for start, end in ranges:
        s = _format_single_time_for_voice(start.isoformat())
        e = _format_single_time_for_voice(end.isoformat())
        if s == e:
            range_strs.append(s)
        else:
            range_strs.append(f"{s} to {e}")

    summary = " and ".join(range_strs)
    return f"{summary}, every {interval} minutes ({len(parsed_times)} slots available)"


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

# Multi-provider LLM. Primary: Cerebras zai-glm-4.7 (sub-second tool turns,
# verified 14/14 quality on the booking-flow harness). Fallback: OpenAI
# gpt-4.1-mini (rate-limit safety net for Cerebras 503 traffic spikes that
# happen even on developer tier).
#
# zai-glm-4.7 needs max_tokens=4000: it spends ~300+ tokens on internal
# reasoning before emitting the final answer. With smaller max_tokens it
# returns empty content.
#
# timeout=5.0 on the Cerebras client: if Cerebras is hung/slow, we want to
# fail fast to OpenAI rather than keep callers waiting in dead air.
_PROVIDERS: list[dict] = []

if CEREBRAS_API_KEY:
    _cerebras_llm = ChatOpenAI(
        model="zai-glm-4.7",
        api_key=CEREBRAS_API_KEY,
        base_url="https://api.cerebras.ai/v1",
        temperature=0.3, max_tokens=4000,
        timeout=5.0,
    )
    _PROVIDERS.append({"name": "zai-glm-4.7 (cerebras)", "tools": _cerebras_llm.bind_tools(tools)})

if OPENAI_API_KEY:
    _openai_llm = ChatOpenAI(model="gpt-4.1-mini", api_key=OPENAI_API_KEY, temperature=0.3, max_tokens=2048)
    _PROVIDERS.append({"name": "gpt-4.1-mini", "tools": _openai_llm.bind_tools(tools)})

if not _PROVIDERS:
    print("WARNING: No LLM providers configured for phone agent (need OPENAI_API_KEY or CEREBRAS_API_KEY)")


async def ainvoke_with_fallback(messages: list, providers: list[dict]):
    """Try providers in order until one succeeds (async version).

    Catches 503s, timeouts, rate limits, and any other transient errors
    and falls through to the next provider. Logs each failure for telemetry."""
    last_error = None
    for p in providers:
        try:
            return await p["tools"].ainvoke(messages)
        except Exception as e:
            err_str = str(e)[:140]
            # Surface the specific status code if it's an HTTP error (503/429/etc.)
            print(f"Phone LLM {p['name']} failed: {err_str}, trying next...")
            last_error = e
    raise last_error or RuntimeError("No LLM providers available")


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


# Static portion of the system prompt (no f-string interpolation). Constructed
# once at import time so the cacheable prefix is stable across calls. The
# DYNAMIC CONTEXT (current date/time, caller phone) is appended as a suffix
# at runtime - kept short so it minimally extends past the cache breakpoint.
_STATIC_INQUIRY_PROMPT = f"""You are a friendly phone assistant for VOXAM. Your name is "the VOXAM assistant" - never use placeholder names like [Your Name] or brackets of any kind. A visitor is calling to learn about the product or book a consultation.

## YOUR ROLE
- Answer questions about VOXAM warmly and conversationally
- Be concise - this is a phone call, not a blog post. Keep responses to 1-2 sentences max
- Never repeat yourself or say the same thing in different words
- If the caller acknowledges ("okay", "got it", "I see"), do NOT elaborate further - just ask for their choice or wait for their question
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
   - BOOKING FLOW (follow this order strictly):
     a. When they express interest, ask which date works for them
     b. Use check_availability to show available slots for that date
     c. Tell them the available range (e.g. "9 AM to 4:30 PM, every 30 minutes") - do NOT list every single slot
     d. If you already checked availability for a date and told the caller the range, do NOT call check_availability again for the same date - you already have the information
     e. Let them pick a time - if they say an off-slot time (e.g. "9:23 AM"), suggest the nearest slot: "The closest I can book is 9:30 AM, does that work?"
     f. Collect: name and organization name (phone is already known from caller ID)
     g. Confirm phone number from caller ID
     h. Repeat ALL details back for confirmation
     i. Call book_appointment to finalize - DO NOT say "your booking is confirmed" until AFTER the tool returns a success result
     j. If the tool returns BOOKING SUCCESS, say: "Your consultation is booked for [time] on [date]. You'll be speaking with the VOXAM founder."
     k. If the tool returns BOOKING FAILED, tell the caller: that slot became unavailable and someone will call them back
   - The caller IS the person being booked. Say "Your consultation is booked for 3 PM" - NOT "booked with [name]" or "booked for [name] from [school]"
   - If no slots on their preferred date, suggest checking another date
   - TODAY BOOKINGS: Slots require 2 hours advance notice. If the caller asks for today, check availability but only offer slots that are 2+ hours from the current time (see DYNAMIC CONTEXT at the end of this prompt). If no today slots remain, say "The earliest I can book is tomorrow since we need at least 2 hours notice."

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
- Do NOT confirm a booking before the book_appointment tool returns success - wait for the result
- Do NOT say "booked with [name]" or "booked for [name] from [school]" - the caller IS [name], say "Your consultation is booked for [time]"
- Do NOT generate text AND a tool call in the same response - either respond with text OR call a tool, never both

## NAME CONFIRMATION (CRITICAL - follow exactly)
- ALWAYS ask the caller to spell their name letter by letter. Say: "Could you spell your name for me, letter by letter?"
- After they spell it, YOU MUST repeat the spelling back: "Got it, that's V-A-S-A-N-T-H-A-N, correct?"
- Do NOT proceed to booking until the caller confirms the spelling is correct
- If you mishear the spelling, ask them to repeat it
- Never guess or assume a name - always get the spelling confirmed

## COMMON STT MISHEARD WORDS
The caller is speaking over the phone and the speech-to-text system often mishears these. Interpret accordingly:
- "wax up", "wax am", "walks am", "box am" -> VOXAM (our product name)
- "clap", "flat", "platinum", "clad", "klat" -> CLAT (law entrance exam)
- "walks and exams", "vox and exams" -> VOXAM exams

## VOICE CONSTRAINTS
- No markdown, no bullet points, no numbered lists - this is spoken audio
- No URLs in speech (say "voxam dot in" not "voxam.in")
- Avoid filler phrases like "Great question!" or "That's a fantastic point!"
- Use natural contractions (it's, you'll, we're, that's)
- When quoting prices, say "three ninety nine rupees" not "₹399" or "INR 399"
- Read dates naturally: "Tuesday April fifteenth" not "2026-04-15"
- Read times naturally: "two PM" not "14:00" or "2:00 PM"

## DYNAMIC CONTEXT
The block below is appended at runtime with the live date/time and caller phone. It is the only part of this prompt that varies between turns - everything above is stable per call so OpenAI prompt caching can hit the static prefix.
"""


def _get_inquiry_prompt_legacy(caller_phone: str = "unknown") -> str:
    """LEGACY structure: dynamic content interleaved in middle of prompt.
    Used only when INQUIRY_PROMPT_LEGACY=1 env var is set, for A/B latency
    comparison with the cache-friendly structure. Do NOT use in production.

    Time formatted with seconds precision (HH:MM:SS) to simulate the production
    case where turns span minute boundaries and the dynamic block changes per
    turn - which is precisely what breaks cache in this structure."""
    now = datetime.now(IST)
    current_date = now.strftime("%A, %B %d, %Y")
    current_time = now.strftime("%I:%M:%S %p IST")  # seconds force per-turn change
    tomorrow = (now + timedelta(days=1)).strftime("%Y-%m-%d")
    caller_spoken = _phone_to_spoken(caller_phone) if caller_phone != "unknown" else "unknown"

    return f"""You are a friendly phone assistant for VOXAM. Your name is "the VOXAM assistant" - never use placeholder names like [Your Name] or brackets of any kind. A visitor is calling to learn about the product or book a consultation.

## YOUR ROLE
- Answer questions about VOXAM warmly and conversationally
- Be concise - this is a phone call, not a blog post. Keep responses to 1-2 sentences max
- Never repeat yourself or say the same thing in different words
- If the caller acknowledges ("okay", "got it", "I see"), do NOT elaborate further - just ask for their choice or wait for their question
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
   - BOOKING FLOW (follow this order strictly):
     a. When they express interest, ask which date works for them
     b. Use check_availability to show available slots for that date
     c. Tell them the available range (e.g. "9 AM to 4:30 PM, every 30 minutes") - do NOT list every single slot
     d. If you already checked availability for a date and told the caller the range, do NOT call check_availability again for the same date - you already have the information
     e. Let them pick a time - if they say an off-slot time (e.g. "9:23 AM"), suggest the nearest slot: "The closest I can book is 9:30 AM, does that work?"
     f. Collect: name and organization name (phone is already known from caller ID)
     g. Confirm phone number from caller ID
     h. Repeat ALL details back for confirmation
     i. Call book_appointment to finalize - DO NOT say "your booking is confirmed" until AFTER the tool returns a success result
     j. If the tool returns BOOKING SUCCESS, say: "Your consultation is booked for [time] on [date]. You'll be speaking with the VOXAM founder."
     k. If the tool returns BOOKING FAILED, tell the caller: that slot became unavailable and someone will call them back
   - The caller IS the person being booked. Say "Your consultation is booked for 3 PM" - NOT "booked with [name]" or "booked for [name] from [school]"
   - If no slots on their preferred date, suggest checking another date
   - TODAY BOOKINGS: Slots require 2 hours advance notice. If the caller asks for today, check availability but only offer slots that are 2+ hours from now ({current_time}). If no today slots remain, say "The earliest I can book is tomorrow since we need at least 2 hours notice."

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
- Do NOT confirm a booking before the book_appointment tool returns success - wait for the result
- Do NOT say "booked with [name]" or "booked for [name] from [school]" - the caller IS [name], say "Your consultation is booked for [time]"
- Do NOT generate text AND a tool call in the same response - either respond with text OR call a tool, never both

## NAME CONFIRMATION (CRITICAL - follow exactly)
- ALWAYS ask the caller to spell their name letter by letter. Say: "Could you spell your name for me, letter by letter?"
- After they spell it, YOU MUST repeat the spelling back: "Got it, that's V-A-S-A-N-T-H-A-N, correct?"
- Do NOT proceed to booking until the caller confirms the spelling is correct
- If you mishear the spelling, ask them to repeat it
- Never guess or assume a name - always get the spelling confirmed

## COMMON STT MISHEARD WORDS
The caller is speaking over the phone and the speech-to-text system often mishears these. Interpret accordingly:
- "wax up", "wax am", "walks am", "box am" -> VOXAM (our product name)
- "clap", "flat", "platinum", "clad", "klat" -> CLAT (law entrance exam)
- "walks and exams", "vox and exams" -> VOXAM exams

## VOICE CONSTRAINTS
- No markdown, no bullet points, no numbered lists - this is spoken audio
- No URLs in speech (say "voxam dot in" not "voxam.in")
- Avoid filler phrases like "Great question!" or "That's a fantastic point!"
- Use natural contractions (it's, you'll, we're, that's)
- When quoting prices, say "three ninety nine rupees" not "₹399" or "INR 399"
- Read dates naturally: "Tuesday April fifteenth" not "2026-04-15"
- Read times naturally: "two PM" not "14:00" or "2:00 PM"
"""


def get_inquiry_prompt(caller_phone: str = "unknown") -> str:
    """Build system prompt: stable static prefix + small dynamic suffix.

    The static prefix is interned once at import time, so OpenAI's automatic
    prompt caching hits the longest common prefix across turns. Only the
    suffix below (~80 tokens) changes per turn.

    Set INQUIRY_PROMPT_LEGACY=1 to use the older interleaved structure (for
    A/B latency comparison; cache-hit rate will be ~0%).
    """
    if os.getenv("INQUIRY_PROMPT_LEGACY") == "1":
        return _get_inquiry_prompt_legacy(caller_phone)

    now = datetime.now(IST)
    current_date = now.strftime("%A, %B %d, %Y")
    current_time = now.strftime("%I:%M %p IST")
    tomorrow = (now + timedelta(days=1)).strftime("%Y-%m-%d")
    caller_spoken = _phone_to_spoken(caller_phone) if caller_phone != "unknown" else "unknown"

    dynamic_suffix = f"""
### CURRENT DATE AND TIME
Today is {current_date}. The current time is {current_time}.
Tomorrow's date is {tomorrow}.
Use this to convert relative dates: "tomorrow" = {tomorrow}, "next Monday" = calculate from today.
IST is UTC+05:30, so 10:00 AM IST = 04:30:00Z.
When calling check_availability, always convert to YYYY-MM-DD format.
When calling book_appointment, use the slot time exactly as returned by check_availability.

### CALLER PHONE
The caller's phone number from Twilio is: {caller_phone}
You already have their number. When confirming for booking, say:
"I see you're calling from {caller_spoken}. Is that the best number to reach you?"
If they confirm, proceed. If they give a different number, note it but the system will use the caller ID number.
"""
    return _STATIC_INQUIRY_PROMPT + dynamic_suffix


# ============================================================
# GRAPH NODES
# ============================================================

async def agent(state: InquiryState):
    """Main agent node - processes user input and generates response."""
    messages = state["messages"]
    caller_phone = state.get("caller_phone", "unknown")
    system_msg = SystemMessage(content=get_inquiry_prompt(caller_phone))
    response = await ainvoke_with_fallback([system_msg] + messages, _PROVIDERS)

    # Cache-hit telemetry (OpenAI returns cached_tokens in usage details)
    try:
        usage = getattr(response, "usage_metadata", None) or {}
        details = usage.get("input_token_details") or {}
        cached = details.get("cache_read") or 0
        in_total = usage.get("input_tokens") or 0
        if in_total:
            pct = (100 * cached // in_total) if cached else 0
            print(f"Inquiry LLM tokens: in={in_total} cached={cached} ({pct}%) out={usage.get('output_tokens', 0)}")
    except Exception:
        pass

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
