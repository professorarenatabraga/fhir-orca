# app/src/core/mongo.py
import os
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase

_client: AsyncIOMotorClient | None = None

def get_db() -> AsyncIOMotorDatabase:
    """Retorna a DB (singleton) usando MONGO_URL e MONGO_DB do .env."""
    global _client
    uri = os.getenv("MONGO_URL")
    db_name = os.getenv("MONGO_DB", "sobrevidas_chat")
    if not uri:
        raise RuntimeError("MONGO_URL não definido")
    if _client is None:
        _client = AsyncIOMotorClient(uri)
    return _client[db_name]
