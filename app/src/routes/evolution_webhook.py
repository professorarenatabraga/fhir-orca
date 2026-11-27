# app/src/routes/evolution_webhook.py
from fastapi import APIRouter, Request, HTTPException, Header
from pydantic import BaseModel
from typing import Any, Dict, Optional, List
import httpx, os
from fastapi import Query
from src.services.conversation_service import ConversationService
from src.client.evolution_client import send_whatsapp_text  # ajuste o path real
router = APIRouter()
service = ConversationService()

API_KEY = os.getenv("AUTHENTICATION_API_KEY", "")
EXPECTED = os.getenv("EV_WEBHOOK_TOKEN", "MEU_TOKEN_SEGURO")
EV_INSTANCE = "meu-celular"
API_BASE = os.getenv("API_BASE_URL", "http://api:8000")
DEFAULT_PROFILE = os.getenv(
    "DEFAULT_PROFILE_URL",
    "https://fhir.fabrica.inf.ufg.br/ig/Questionnaire/paciente-cb|0.1.0"
)
# mapa simples em memória: numero -> session_id
SESSION_BY_NUMBER: dict[str, str] = {}

def extract_text(msg: Dict[str, Any]) -> Optional[str]:
    m = msg.get("message", {})
    if "conversation" in m:
        return m["conversation"]
    ext = m.get("extendedTextMessage", {})
    if "text" in ext:
        return ext["text"]
    img = m.get("imageMessage", {})
    if "caption" in img:
        return img["caption"]
    return None

@router.post("/webhook/evolution")
async def evolution_webhook(request: Request):
    # valida token via query
    token = request.query_params.get("token")
    if token != EXPECTED:
        raise HTTPException(status_code=401, detail="invalid token")

    payload = await request.json()
    event = (payload.get("event") or "")
    event_norm = event.replace("-", ".").lower()

    if event_norm != "messages.upsert":
        return {"ignored": event}

    raw = payload.get("data", [])

    # ✅ normaliza para lista de registros
    if isinstance(raw, dict):
        items: List[Dict[str, Any]] = [raw]
    elif isinstance(raw, list):
        items = [x for x in raw if isinstance(x, dict)]
    else:
        items = []

    for item in items:
        remote_jid = (
                item.get("remoteJid")
                or item.get("key", {}).get("remoteJid")
                or item.get("key", {}).get("remoteJid".lower())  # só por segurança
        )
        text = extract_text(item)
        if not remote_jid or not text:
            continue

        number = remote_jid.split("@")[0]

        if remote_jid.endswith("@g.us"):
            continue  # ignora grupos

        sid = await _ensure_session_for_number(number)

        async with httpx.AsyncClient(timeout=25.0) as client:
            r = await client.post(
                f"{API_BASE}/conversation/sessions/{sid}/message",
                json={"text": text}
            )
            r.raise_for_status()
            answer = r.json()

        reply = _pick_reply(answer)

        await send_whatsapp_text(instance=EV_INSTANCE, number=number, text=reply)

    return {"ok": True}


@router.post("/conversation/start-whatsapp")
async def start_whatsapp_conversation(
    number: str = Query(..., min_length=10),
    profile_url: str = Query(DEFAULT_PROFILE)
):
    try:
        # 1) cria sessão usando o MESMO endpoint que já funciona
        async with httpx.AsyncClient(timeout=30.0) as client:
            r = await client.post(
                f"{API_BASE}/conversation/sessions",
                json={"channel": "whatsapp", "profile_url": profile_url},
            )
            r.raise_for_status()
            session = r.json()

        # Pega o session_id (se vier como 'id' ou 'session_id')
        sid = session.get("id") or session.get("session_id")
        if not sid:
            # debug amigável p/ ver o que o endpoint retornou
            raise HTTPException(
                500,
                f"Formato inesperado ao criar sessão. Resposta foi: {session}"
            )

        # 2) dispara a pergunta inicial
        async with httpx.AsyncClient(timeout=30.0) as client:
            r2 = await client.post(
                f"{API_BASE}/conversation/sessions/{sid}/message",
                json={"text": "/start"},
            )
            r2.raise_for_status()
            answer = r2.json()

        text = _pick_reply(answer) or "Olá! Vamos começar?"

        # 3) envia pelo WhatsApp
        await send_whatsapp_text(instance=EV_INSTANCE, number=number, text=text)

        return {"ok": True, "session_id": sid, "sent": text, "profile_url": profile_url}
    except httpx.HTTPStatusError as e:
        raise HTTPException(500, f"Falha ao iniciar sessão via API interna: {e.response.text}")
    except Exception as e:
        raise HTTPException(500, f"Erro start-whatsapp: {e}")


async def _ensure_session_for_number(number: str) -> str:
    """Garante que existe uma sessão para o número e retorna o sid."""
    sid = SESSION_BY_NUMBER.get(number)
    if sid:
        return sid

    # cria sessão pela própria API (o mesmo caminho que funciona no Streamlit)
    async with httpx.AsyncClient(timeout=20.0) as client:
        r = await client.post(f"{API_BASE}/conversation/sessions",
                              json={"channel": "whatsapp", "profile_url": DEFAULT_PROFILE})
        r.raise_for_status()
        sess = r.json()
        sid = sess.get("id") or sess.get("session_id")
        if not sid:
            raise RuntimeError(f"Resposta inesperada ao criar sessão: {sess}")
    SESSION_BY_NUMBER[number] = sid

    # dispara a primeira pergunta opcionalmente (se quiser garantir)
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            r2 = await client.post(f"{API_BASE}/conversation/sessions/{sid}/message",
                                   json={"text": "/start"})
            # se não der 200, só segue — próxima msg do usuário toca o fluxo
            if r2.is_success:
                ans = r2.json()
                first = ans.get("next_question") or ans.get("reply")
                if first:
                    await send_whatsapp_text(instance=EV_INSTANCE, number=number, text=first)
    except Exception:
        pass

    return sid


def _pick_reply(ans: Any) -> str:
    """
    Extrai a frase de resposta independente do formato:
    - string pura
    - dict com next_question/reply/message/text
    - dict com campo 'response' que pode ser string ou dict
    """
    if isinstance(ans, str):
        return ans

    if isinstance(ans, dict):
        # 1) tentar nos campos comuns na raiz
        for k in ("next_question", "reply", "message", "text"):
            v = ans.get(k)
            if isinstance(v, str) and v.strip():
                return v

        # 2) tentar dentro de "response"
        r = ans.get("response")
        if isinstance(r, str) and r.strip():
            return r
        if isinstance(r, dict):
            for k in ("next_question", "reply", "message", "text"):
                v = r.get(k)
                if isinstance(v, str) and v.strip():
                    return v

    # fallback
    try:
        # última tentativa legível para debug
        return f"{ans}"
    except Exception:
        return "Ok!"
