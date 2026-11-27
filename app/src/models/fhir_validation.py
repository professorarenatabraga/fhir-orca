# app/src/models/fhir_validation.py
from pydantic import BaseModel, Field
from typing import Any, Dict, List, Literal, Optional

IssueSeverity = Literal["fatal", "error", "warning", "information"]

# Duas dimensões distintas, deliberadamente separadas (não misturar numa
# métrica só de "válido/inválido"):
#   - a chamada de validação em si CONSEGUIU rodar e produzir um veredito?
#   - dado que rodou, o recurso É conforme?
ValidationExecutionStatus = Literal["completed", "unavailable", "failed"]
ConformanceStatus = Literal["valid", "invalid", "unknown"]


class ValidationIssue(BaseModel):
    severity: IssueSeverity
    code: Optional[str] = None
    details_text: Optional[str] = None
    details_codings: List[Dict[str, Optional[str]]] = Field(default_factory=list)
    diagnostics: Optional[str] = None
    expression: List[str] = Field(default_factory=list)
    location: List[str] = Field(default_factory=list)  # depreciado no R4, mas ainda populado por alguns validadores


class ResourceValidationResult(BaseModel):
    resource_type: str
    profile: Optional[str] = None
    validation_source: str = "hapi-$validate"
    mode: Optional[str] = None  # parâmetro 'mode' do $validate (None = validação geral, sem create/update/delete)

    execution_status: ValidationExecutionStatus
    conformance_status: ConformanceStatus
    reason: Optional[str] = None  # detalha execution_status quando != 'completed'

    issues: List[ValidationIssue] = Field(default_factory=list)
    raw_operation_outcome: Optional[Dict[str, Any]] = None
    duration_ms: Optional[float] = None
