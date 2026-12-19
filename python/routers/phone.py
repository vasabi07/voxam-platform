"""Phone agent: Twilio voice webhook and the media-stream WebSocket."""
import os

from fastapi import APIRouter, Request, WebSocket
from fastapi.responses import Response


router = APIRouter(tags=["phone"])


# ============================================================
# PHONE AGENT (Twilio Media Streams - secured)
# ============================================================
# 1. Twilio POSTs to /twilio/voice on incoming call (validated via X-Twilio-Signature)
# 2. We return TwiML with a short-lived JWT in the Stream URL
# 3. Twilio opens WebSocket to /ws/phone-agent/{token}
# 4. We validate the JWT before accepting

PHONE_WS_HOST = os.getenv("PHONE_WS_HOST", "")  # e.g. "api.voxam.in"


@router.post("/twilio/voice")
async def twilio_voice_webhook(request: Request):
    """TwiML webhook - Twilio calls this when someone dials in.

    Validates X-Twilio-Signature, generates a JWT, returns TwiML
    that tells Twilio to open a Media Stream to our secured WebSocket.
    """
    from phone.security import validate_twilio_signature, generate_ws_token

    # Parse form data (Twilio sends POST with form-encoded params)
    form = await request.form()
    params = {k: v for k, v in form.items()}

    # Validate Twilio signature
    # Twilio signs against the public URL it sent the request to, but behind
    # ngrok/nginx request.url shows the internal URL. Reconstruct from headers.
    signature = request.headers.get("X-Twilio-Signature", "")
    proto = request.headers.get("x-forwarded-proto", request.url.scheme)
    host = request.headers.get("x-forwarded-host") or request.headers.get("host", str(request.url.hostname))
    url = f"{proto}://{host}{request.url.path}"
    if not validate_twilio_signature(url, params, signature):
        print(f"Phone: invalid Twilio signature from {request.client.host}")
        return Response(status_code=403, content="Invalid signature")

    call_sid = params.get("CallSid", "unknown")
    caller_phone = params.get("From", "unknown")
    print(f"Phone: incoming call {call_sid} from {caller_phone}")

    # Generate short-lived JWT for WebSocket auth
    token = generate_ws_token(call_sid, caller_phone)

    # Build WebSocket URL
    # Production: nginx terminates SSL → X-Forwarded-Proto: https → wss://
    # Local dev: no proxy → http → ws://
    ws_host = PHONE_WS_HOST or request.headers.get("host", "localhost:8000")
    proto = request.headers.get("x-forwarded-proto", request.url.scheme)
    ws_scheme = "wss" if proto == "https" else "ws"
    ws_url = f"{ws_scheme}://{ws_host}/ws/phone-agent/{token}"

    # Return TwiML that opens a Media Stream to our secured WebSocket
    twiml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Connect>
        <Stream url="{ws_url}">
            <Parameter name="From" value="{caller_phone}" />
        </Stream>
    </Connect>
</Response>"""

    return Response(content=twiml, media_type="application/xml")


@router.websocket("/ws/phone-agent/{token}")
async def ws_phone_agent(websocket: WebSocket, token: str):
    """Secured WebSocket endpoint for Twilio Media Streams.

    Validates the JWT before accepting the connection.
    """
    from phone.security import verify_ws_token
    import jwt as pyjwt

    try:
        claims = verify_ws_token(token)
    except pyjwt.ExpiredSignatureError:
        print("Phone: WebSocket rejected - token expired")
        await websocket.close(code=4001, reason="Token expired")
        return
    except pyjwt.InvalidTokenError:
        print("Phone: WebSocket rejected - invalid token")
        await websocket.close(code=4003, reason="Invalid token")
        return

    print(f"Phone: WebSocket authenticated - call_sid={claims.get('call_sid')}")
    from phone.twilio_handler import phone_agent_websocket
    await phone_agent_websocket(websocket)
