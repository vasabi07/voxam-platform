"""
Phone agent WebSocket security.

Two layers:
1. TwiML webhook validates X-Twilio-Signature (proves request is from Twilio)
2. Webhook returns TwiML with a short-lived JWT in the WebSocket URL
3. WebSocket validates the JWT before accepting the connection

Token flow:
  Call arrives → Twilio POST /twilio/voice → validate signature → generate JWT
  → return TwiML with wss://server/ws/phone-agent/{jwt}
  → Twilio opens WebSocket → validate JWT → accept or reject
"""

import os
import time
import hmac
import hashlib
from urllib.parse import urlencode

import jwt
from dotenv import load_dotenv

load_dotenv()

TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN", "")
PHONE_AGENT_JWT_SECRET = os.getenv("PHONE_AGENT_JWT_SECRET", "")

# JWT valid for 5 minutes - enough for Twilio to open the WebSocket
TOKEN_EXPIRY_SECONDS = 300


def generate_ws_token(call_sid: str, caller_phone: str) -> str:
    """Generate a short-lived JWT for WebSocket authentication.

    Args:
        call_sid: Twilio Call SID (embedded in token for binding)
        caller_phone: Caller's phone number (passed through to the agent)

    Returns:
        Signed JWT string
    """
    now = int(time.time())
    payload = {
        "call_sid": call_sid,
        "phone": caller_phone,
        "iat": now,
        "exp": now + TOKEN_EXPIRY_SECONDS,
    }
    return jwt.encode(payload, PHONE_AGENT_JWT_SECRET, algorithm="HS256")


def verify_ws_token(token: str) -> dict:
    """Verify and decode the WebSocket JWT.

    Returns:
        Decoded payload with call_sid and phone

    Raises:
        jwt.ExpiredSignatureError: Token has expired
        jwt.InvalidTokenError: Token is invalid
    """
    return jwt.decode(token, PHONE_AGENT_JWT_SECRET, algorithms=["HS256"])


def validate_twilio_signature(url: str, params: dict, signature: str) -> bool:
    """Validate X-Twilio-Signature to prove request is from Twilio.

    Twilio signs every webhook request with your Auth Token using HMAC-SHA1.
    See: https://www.twilio.com/docs/usage/security#validating-requests

    Args:
        url: The full URL Twilio sent the request to
        params: The POST parameters
        signature: The X-Twilio-Signature header value

    Returns:
        True if signature is valid
    """
    if not TWILIO_AUTH_TOKEN:
        print("WARNING: TWILIO_AUTH_TOKEN not set, cannot validate signature")
        return False

    # Sort params by key and append key=value to URL
    data = url
    for key in sorted(params.keys()):
        data += key + params[key]

    # HMAC-SHA1 with auth token
    expected = hmac.new(
        TWILIO_AUTH_TOKEN.encode("utf-8"),
        data.encode("utf-8"),
        hashlib.sha1,
    ).digest()

    import base64
    expected_b64 = base64.b64encode(expected).decode("utf-8")

    return hmac.compare_digest(expected_b64, signature)
