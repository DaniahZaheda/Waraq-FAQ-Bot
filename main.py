import hashlib
import hmac
import json
import logging
import os
from collections import deque

import httpx
from fastapi import Request
from fastapi.responses import PlainTextResponse
from pathlib import Path

from fastapi import FastAPI, Form, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from twilio.twiml.messaging_response import MessagingResponse

from bot import reply

app = FastAPI()
folder = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=folder), name="static")


@app.get("/")
def home():
    return FileResponse(folder / "index.html")


@app.post("/whatsapp-webhook")
def whatsapp_webhook(Body: str = Form(...), From: str = Form(...)):
    if not From.strip() or len(From) > 100 or From.startswith("whatsapp:meta:"):
        raise HTTPException(400, "Invalid sender")
    response = MessagingResponse()
    response.message(reply(Body, From))
    return Response(content=str(response), media_type="application/xml")


# Meta uses a separate endpoint. Twilio and the website still use the original one.
log = logging.getLogger("uvicorn.error")


def error_code(error):
    code = error.get("code") if isinstance(error, dict) else None
    return code if isinstance(code, int) else "unknown"


recent_ids = deque(maxlen=500)


@app.get("/meta-webhook")
def verify_meta(request: Request):
    params = request.query_params
    expected = os.getenv("VERIFY_TOKEN")
    challenge = params.get("hub.challenge")
    if (not expected or params.get("hub.mode") != "subscribe" or not challenge
            or not hmac.compare_digest(params.get("hub.verify_token", "").encode(),
                                       expected.encode())):
        raise HTTPException(403, "Verification failed")
    return PlainTextResponse(challenge)


@app.post("/meta-webhook")
async def receive_meta(request: Request):
    secret = os.getenv("META_APP_SECRET", "").strip()
    token = os.getenv("ACCESS_TOKEN", "").strip()
    phone_id = os.getenv("PHONE_NUMBER_ID", "").strip()
    if not (secret and token and phone_id):
        log.error("META missing_settings")
        raise HTTPException(503, "Missing Meta settings")

    raw = await request.body()
    signature = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    supplied = request.headers.get("x-hub-signature-256", "")
    if not hmac.compare_digest(signature.encode(), supplied.encode()):
        log.warning("META invalid_signature")
        raise HTTPException(403, "Invalid signature")

    try:
        event = json.loads(raw)
    except ValueError:
        raise HTTPException(400, "Invalid JSON")
    if not isinstance(event, dict) or event.get("object") != "whatsapp_business_account":
        return {"ok": True}

    version = os.getenv("GRAPH_API_VERSION", "v25.0")
    url = f"https://graph.facebook.com/{version}/{phone_id}/messages"
    headers = {"Authorization": f"Bearer {token}"}
    async with httpx.AsyncClient(timeout=8, trust_env=False) as client:
        for entry in event.get("entry", []):
            for change in entry.get("changes", []):
                value = change.get("value", {})
                # Only record event types and numerical error codes.
                for status in value.get("statuses", []):
                    state = status.get("status")
                    if state in ("sent", "delivered", "read", "failed"):
                        log.info("META status=%s", state)
                    for err in status.get("errors", []):
                        log.error("META delivery_error code=%s", error_code(err))
                for err in value.get("errors", []):
                    log.error("META webhook_error code=%s", error_code(err))
                if value.get("metadata", {}).get("phone_number_id") != phone_id:
                    log.warning("META phone_id_mismatch")
                    continue
                # Delivery status updates have no messages.
                for msg in value.get("messages", []):
                    mid = msg.get("id")
                    sender = msg.get("from")
                    if not mid or mid in recent_ids or not sender:
                        continue
                    if msg.get("type") != "text":
                        continue
                    log.info("META incoming_text")
                    body = msg.get("text", {}).get("body", "")
                    answer = reply(body, "whatsapp:meta:" + sender)
                    payload = {"messaging_product": "whatsapp", "to": sender,
                               "type": "text", "text": {"body": answer}}
                    recent_ids.append(mid)
                    try:
                        result = await client.post(url, headers=headers, json=payload)
                        if not result.is_success:
                            try:
                                data = result.json()
                            except ValueError:
                                data = {}
                            err = data.get("error") if isinstance(data, dict) else None
                            log.error("META send_error http=%s code=%s",
                                      result.status_code, error_code(err))
                        result.raise_for_status()
                        log.info("META reply_accepted")
                    except httpx.HTTPError as error:
                        if mid in recent_ids:
                            recent_ids.remove(mid)
                        log.error("META send_failed type=%s", type(error).__name__)
                        raise HTTPException(502, "WhatsApp send failed")
    return {"ok": True}
