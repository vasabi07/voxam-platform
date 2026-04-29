"""
Cal.com API client for appointment booking.

Used by the phone agent to check founder availability and book consultations.
Two endpoints: GET /v2/slots (availability) and POST /v2/bookings (create).
"""

import os
import re
import httpx
from typing import Optional
from dotenv import load_dotenv

load_dotenv()

CAL_COM_API_KEY = os.getenv("CAL_COM_API_KEY")
CAL_COM_EVENT_TYPE_ID = os.getenv("CAL_COM_EVENT_TYPE_ID")
CAL_COM_BASE_URL = "https://api.cal.com"

_client: Optional[httpx.AsyncClient] = None


async def _get_client() -> httpx.AsyncClient:
    global _client
    if _client is None or _client.is_closed:
        _client = httpx.AsyncClient(timeout=10)
    return _client


async def get_available_slots(
    start: str,
    end: str,
    timezone: str = "Asia/Kolkata",
) -> dict:
    """Fetch available slots from Cal.com.

    Args:
        start: ISO 8601 date or datetime (e.g. "2026-04-15" or "2026-04-15T00:00:00")
        end: ISO 8601 date or datetime
        timezone: IANA timezone string

    Returns:
        {"slots": {"2026-04-15": ["2026-04-15T10:00:00+05:30", ...], ...}}
        or {"error": "message"} on failure.
    """
    if not CAL_COM_API_KEY or not CAL_COM_EVENT_TYPE_ID:
        return {"error": "Cal.com not configured"}

    client = await _get_client()
    try:
        resp = await client.get(
            f"{CAL_COM_BASE_URL}/v2/slots",
            headers={
                "Authorization": f"Bearer {CAL_COM_API_KEY}",
                "cal-api-version": "2024-09-04",
            },
            params={
                "start": start,
                "end": end,
                "eventTypeId": CAL_COM_EVENT_TYPE_ID,
                "timeZone": timezone,
            },
        )
        if resp.status_code != 200:
            body = resp.text[:500] if resp.text else ""
            print(f"Cal.com slots error {resp.status_code}: {body}")
            return {"error": f"Cal.com slots API returned {resp.status_code}"}

        data = resp.json()
        return {"slots": data.get("data", {})}

    except httpx.TimeoutException:
        return {"error": "Calendar check timed out"}
    except Exception as e:
        return {"error": str(e)}


async def create_booking(
    start: str,
    name: str,
    phone: str,
    organization: str,
    timezone: str = "Asia/Kolkata",
    email: Optional[str] = None,
) -> dict:
    """Create a booking on Cal.com.

    Args:
        start: ISO 8601 UTC datetime (e.g. "2026-04-15T08:30:00Z")
        name: Attendee name
        phone: Attendee phone number
        organization: Organization name (stored in metadata)
        timezone: Attendee timezone
        email: Attendee email (defaults to phone-based placeholder)

    Returns:
        {"uid": "...", "status": "...", "start": "...", "end": "..."}
        or {"error": "message"} on failure.
    """
    if not CAL_COM_API_KEY or not CAL_COM_EVENT_TYPE_ID:
        return {"error": "Cal.com not configured"}

    if not email:
        digits = re.sub(r"\D", "", phone)[-10:]
        email = f"phone-{digits}@voxam.in"

    client = await _get_client()
    try:
        resp = await client.post(
            f"{CAL_COM_BASE_URL}/v2/bookings",
            headers={
                "Authorization": f"Bearer {CAL_COM_API_KEY}",
                "cal-api-version": "2026-02-25",
                "Content-Type": "application/json",
            },
            json={
                "start": start,
                "eventTypeId": int(CAL_COM_EVENT_TYPE_ID),
                "attendee": {
                    "name": name,
                    "email": email,
                    "phoneNumber": phone,
                    "timeZone": timezone,
                },
                "metadata": {
                    "organization": organization,
                    "source": "phone_agent",
                },
            },
        )
        if resp.status_code not in (200, 201):
            body = resp.text[:500] if resp.text else ""
            print(f"Cal.com booking error {resp.status_code}: {body}")
            return {"error": f"Cal.com booking API returned {resp.status_code}: {body[:200]}"}

        data = resp.json().get("data", {})
        return {
            "uid": data.get("uid", ""),
            "status": data.get("status", ""),
            "start": data.get("start", start),
            "end": data.get("end", ""),
            "meetingUrl": data.get("meetingUrl", ""),
        }

    except httpx.TimeoutException:
        return {"error": "Booking request timed out"}
    except Exception as e:
        return {"error": str(e)}
