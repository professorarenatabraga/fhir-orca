# app/src/models/terminology.py
from pydantic import BaseModel, Field
from typing import Any, Dict, List, Literal, Optional

from src.models.interview import AnswerOption

TerminologyExecutionStatus = Literal["completed", "unavailable", "failed"]
TerminologyConformanceStatus = Literal["valid", "invalid", "unknown"]


class ValueSetExpansionResult(BaseModel):
    value_set_url: str
    value_set_version: Optional[str] = None
    execution_status: TerminologyExecutionStatus
    reason: Optional[str] = None
    codes: List[AnswerOption] = Field(default_factory=list)
    total: Optional[int] = None
    expansion_identifier: Optional[str] = None
    timestamp: Optional[str] = None
    source: str = "terminology-server-$expand"
    raw_response: Optional[Dict[str, Any]] = None
    duration_ms: Optional[float] = None


class TerminologyValidationResult(BaseModel):
    value_set_url: str
    value_set_version: Optional[str] = None
    system: Optional[str] = None
    code: str
    submitted_display: Optional[str] = None

    execution_status: TerminologyExecutionStatus
    conformance_status: TerminologyConformanceStatus
    reason: Optional[str] = None

    server_result: Optional[bool] = None
    recommended_display: Optional[str] = None
    display_matches: Optional[bool] = None
    message: Optional[str] = None

    validation_source: str = "terminology-server-$validate-code"
    raw_response: Optional[Dict[str, Any]] = None
    duration_ms: Optional[float] = None
