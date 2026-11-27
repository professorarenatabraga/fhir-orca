# app/src/models/artifacts.py
from pydantic import BaseModel, Field
from typing import Optional, Literal

ArtifactType = Literal["ValueSet", "StructureDefinition", "Questionnaire", "CodeSystem"]

class ArtifactIn(BaseModel):
    type: ArtifactType
    url: str = Field(..., description="Canonical URL do artefato")
    version: Optional[str] = Field(None, description="Versão do artefato")
    content: dict = Field(..., description="JSON completo do artefato FHIR")

class ArtifactOut(ArtifactIn):
    id: str
    hash: str
