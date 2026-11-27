# app/main.py
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
import os, sys
from dotenv import load_dotenv
import uvicorn

def init_app() -> FastAPI:
    app = FastAPI(title="Chatbot FHIR Orchestrator")

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"],
    )

    @app.get("/")
    async def root():
        return {"message": "Ok!"}

    @app.get("/healthcheck")
    async def health():
        return {"status": "healthy"}

    from src.routes import artifacts_routes, conversation_routes, docs_controller, evolution_webhook
    app.include_router(artifacts_routes.router, tags=["artifacts"], prefix="/artifacts")
    app.include_router(conversation_routes.router, tags=["conversation"], prefix="/conversation")
    app.include_router(docs_controller.router, tags=["docs"], prefix="/docs")
    app.include_router(evolution_webhook.router, tags=["evolution"])
    return app

# Crie a instância da aplicação no escopo global para que o Uvicorn possa encontrá-la
app = init_app()

if __name__ == "__main__":
    sys.path.append(os.getcwd())

    # DEV ONLY: se rodar python localmente, carrega ../infra/.env se existir
    env_local = os.path.join(os.path.dirname(__file__), "..", "infra", ".env")
    env_local = os.path.abspath(env_local)
    if os.path.exists(env_local):
        load_dotenv(env_local)

    if not os.getenv("MONGO_URL"):
        raise RuntimeError("MONGO_URL não definido (compose passa via env_file, ou rode com ../infra/.env em dev).")

    # O uvicorn.run agora serve apenas para debug local, não é usado pelo Docker
    uvicorn.run("main:app", host=os.getenv("HOST", "0.0.0.0"), port=int(os.getenv("PORT", os.getenv("API_PORT", "8000"))), reload=True)