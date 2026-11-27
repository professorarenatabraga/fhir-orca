# app/src/client/evolution_client.py
import os, httpx

EV_BASE = os.getenv("EVOLUTION_URL", "http://evolution-api:8080")
EV_APIKEY = os.getenv("AUTHENTICATION_API_KEY", "")

async def send_whatsapp_text(instance: str, number: str, text: str) -> dict:
    url = f"{EV_BASE}/message/sendText/{instance}"
    headers = {"apikey": EV_APIKEY, "Content-Type": "application/json"}
    payload = {"number": number, "text": text}
    async with httpx.AsyncClient(timeout=20) as client:
        r = await client.post(url, headers=headers, json=payload)
        r.raise_for_status()
        return r.json()
