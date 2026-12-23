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
    if not From.strip() or len(From) > 100:
        raise HTTPException(400, "Invalid sender")
    response = MessagingResponse()
    response.message(reply(Body, From))
    return Response(content=str(response), media_type="application/xml")
