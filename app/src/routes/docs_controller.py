# src/routes/docs_controller.py
from fastapi import APIRouter

router = APIRouter()

@router.get("/ping")
async def ping():
    return {"docs": "ok"}
