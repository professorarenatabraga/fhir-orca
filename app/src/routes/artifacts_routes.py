# src/routes/artifacts.py
from fastapi import APIRouter, HTTPException, UploadFile, File, Query
from typing import Optional, List
import json

from src.models.artifacts import ArtifactIn, ArtifactOut, ArtifactType
from src.services.artifacts_service import ArtifactService

router = APIRouter()
service = ArtifactService()

@router.post("/upload-json", response_model=ArtifactOut)
async def upload_artifact_json(artifact: ArtifactIn):
    try:
        return await service.upsert_artifact(artifact)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.post("/upload-file", response_model=ArtifactOut)
async def upload_artifact_file(
    file: UploadFile = File(...),
    type: Optional[ArtifactType] = Query(None, description="Tipo do artefato"),
    url: Optional[str] = Query(None, description="Canonical URL do artefato"),
    version: Optional[str] = Query(None, description="Versão do artefato"),
):
    if not file.filename.lower().endswith(".json"):
        raise HTTPException(status_code=400, detail="Envie um arquivo .json de artefato FHIR.")
    try:
        raw = await file.read()
        content = json.loads(raw.decode("utf-8"))
        payload = ArtifactIn(type=type, url=url, version=version, content=content)
        return await service.upsert_artifact(payload)
    except json.JSONDecodeError as e:
        raise HTTPException(status_code=400, detail=f"JSON inválido: {e}")
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.get("/list", response_model=List[ArtifactOut])
async def list_artifacts(
    type: Optional[ArtifactType] = None,
    url: Optional[str] = None,
    version: Optional[str] = None,
    limit: int = 50,
):
    try:
        return await service.list_artifacts(type=type, url=url, version=version, limit=limit)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.get("/get", response_model=ArtifactOut)
async def get_artifact(url: str, version: Optional[str] = None):
    try:
        return await service.get_artifact(url, version)
    except KeyError:
        raise HTTPException(status_code=404, detail="Artefato não encontrado.")
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.delete("/delete")
async def delete_artifact(url: str, version: Optional[str] = None):
    try:
        deleted = await service.delete_artifact(url, version)
        return {"deleted": deleted}
    except KeyError:
        raise HTTPException(status_code=404, detail="Artefato não encontrado.")
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.post("/register/hapi")
async def register_in_hapi(url: str, version: Optional[str] = None):
    try:
        ok, rtype, endpoint = await service.register_in_hapi(url, version)
        return {"registered": ok, "resourceType": rtype, "hapi_endpoint": endpoint}
    except KeyError:
        raise HTTPException(status_code=404, detail="Artefato não encontrado.")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except RuntimeError as e:
        # erro retornado pelo HAPI
        raise HTTPException(status_code=502, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))
