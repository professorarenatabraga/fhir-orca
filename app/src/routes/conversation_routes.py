# app/src/routes/conversation_routes.py
from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from typing import Optional
from src.services.conversation_service import ConversationService
from src.utils.ids import canonical_session_id

from src.services.errors import SessionNotFoundError, ValidationRejectedError

router = APIRouter()

def get_service() -> ConversationService:
    return ConversationService()  # instancia “fresca” por request

class SessionStart(BaseModel):
    channel: str = "whatsapp"
    profile_url: str = "patient-profile"

class IncomingMessage(BaseModel):
    text: str
    from_user: Optional[str] = None

@router.post("/sessions", status_code=201)
async def start_session(payload: SessionStart, service: ConversationService = Depends(get_service)):
    try:
        return await service.create_session(payload.profile_url)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erro ao criar sessão: {e}")

@router.post("/sessions/{session_id}/message")
async def handle_message(session_id: str, msg: IncomingMessage, service: ConversationService = Depends(get_service)):
    sid = canonical_session_id(session_id)
    user_text = msg.text or msg.from_user or ""
    try:
        # verifique a sessão primeiro (ou deixe para o service; tanto faz)
        await service.get_session(sid)
    except SessionNotFoundError:
        raise HTTPException(status_code=404, detail="Sessão não encontrada.")

    try:
        return await service.handle_user_message(sid, user_text)
    except SessionNotFoundError:
        # caso handle_user_message também verifique e não ache
        raise HTTPException(status_code=404, detail="Sessão não encontrada.")
    except Exception as e:
        # não mascare erros internos como 404
        raise HTTPException(status_code=500, detail=f"Erro ao processar mensagem: {e}")

@router.post("/sessions/{session_id}/finalize")
async def finalize_session(session_id: str, service: ConversationService = Depends(get_service)):
    sid = canonical_session_id(session_id)
    try:
        return await service.finalize_and_submit(sid)
    except KeyError:
        raise HTTPException(status_code=404, detail="Sessão não encontrada.")
    except ValidationRejectedError as e:
        # Nada foi persistido, mas o QuestionnaireResponse e o veredito por
        # recurso (Fase 2.2) são preservados no corpo do erro — são o
        # registro científico de por que a rejeição aconteceu.
        raise HTTPException(status_code=400, detail=e.to_dict())
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erro ao finalizar sessão: {e}")

@router.get("/sessions/list")
async def list_sessions(service: ConversationService = Depends(get_service)):
    return await service.list_all_sessions()

@router.get("/sessions/{session_id}")
async def read_session(session_id: str, service: ConversationService = Depends(get_service)):
    sid = canonical_session_id(session_id)
    try:
        state = await service.get_session(sid)
        return state.dict() if hasattr(state, "dict") else state.model_dump()
    except KeyError:
        raise HTTPException(status_code=404, detail="Sessão não encontrada.")


@router.get("/debug/sessions-raw")
async def debug_sessions_raw(service: ConversationService = Depends(get_service)):
    coll = service._sessions_coll()
    out = []
    async for d in coll.find({}).limit(50):
        out.append({
            "_id": d.get("_id"),
            "session_id": d.get("session_id"),
            "profile_url": d.get("profile_url"),
            "history_len": len(d.get("history", [])),
            "pending_len": len(d.get("pending", [])),
        })
    return out

