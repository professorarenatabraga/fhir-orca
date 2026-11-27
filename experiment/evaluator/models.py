# experiment/evaluator/models.py
"""
Pure data model for the EXPERIMENT_PROTOCOL.md §5.5.3 independent external
evaluator — structural/profile (HL7 FHIR Validator CLI) and terminology
(`terminology_hapi.py`'s `HapiTerminologyEvaluator`, against an isolated
terminology instance).

Two-dimensional execution_status × conformance_status, deliberately the same
vocabulary `app/src/services/instance_validation_service.py` already
established for the production system's own $validate adapter — chosen for
consistency, not by accident: 'unavailable' (the evaluator could not
determine conformance for a specific, recognized reason — e.g. a profile it
cannot resolve) must never be conflated with 'invalid' (the evaluator DID
determine conformance and found a genuine violation), and 'failed' (the
evaluator crashed/could not run at all) is a third, distinct thing again —
verified live against the real HL7 FHIR Validator CLI 6.10.2 in this phase's
own development, not assumed: see structural.py's module docstring for the
three real behaviors observed (valid, structurally invalid, and an
unresolvable-profile crash with NO OperationOutcome produced at all — a
behavior the production HAPI $validate adapter does not have, since HAPI
always returns a 200 with an OperationOutcome even for unknown profiles).
"""
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, List, Optional


class ExecutionStatus(str, Enum):
    COMPLETED = "completed"
    UNAVAILABLE = "unavailable"  # recognized reason evaluation couldn't run (e.g. unresolvable profile)
    FAILED = "failed"            # evaluator crashed / infra problem, reason not specifically classified


class ConformanceStatus(str, Enum):
    VALID = "valid"
    INVALID = "invalid"
    UNKNOWN = "unknown"  # whenever execution_status != COMPLETED — never inferred as VALID or INVALID


@dataclass(frozen=True)
class ExternalIssue:
    """Um issue bruto do OperationOutcome do validador — preservado tal como
    veio, nunca resumido antes de guardado (EXPERIMENT_PROTOCOL.md: 'raw
    evidence -> normalized verdict', nunca o contrário)."""
    severity: str
    code: Optional[str]
    location: List[str] = field(default_factory=list)
    expression: List[str] = field(default_factory=list)
    message: Optional[str] = None


@dataclass(frozen=True)
class ExternalStructuralResult:
    """Resultado completo de UMA chamada ao avaliador estrutural/profile
    (HL7 FHIR Validator CLI) para UM recurso candidato. 'raw_output'
    preserva o OperationOutcome bruto (dict) quando o validador produziu um
    (mesmo em caso de conformance_status=INVALID), ou o texto bruto de
    stderr/stdout quando o processo falhou antes de produzir um
    OperationOutcome (execution_status != COMPLETED) — nunca descartado."""
    execution_status: ExecutionStatus
    conformance_status: ConformanceStatus
    issues: List[ExternalIssue]
    validator_name: str
    validator_version: str
    fhir_version: str
    profile: Optional[str]
    duration_ms: Optional[float]
    raw_output: Any
    reason: Optional[str] = None       # populado quando execution_status != COMPLETED
    exit_code: Optional[int] = None

    @property
    def conformant(self) -> bool:
        """True sse execution_status=COMPLETED E conformance_status=VALID —
        a política conservadora usada por combined.py para alimentar
        OutputOutcome.externally_structurally_accepted (§5.5.3): UNAVAILABLE/
        FAILED NUNCA viram 'aceito' por omissão, mas também são preservados
        à parte (ver combined.evaluator_coverage) para não desaparecer nas
        métricas de governança como se fossem 'não-conformante' por
        avaliação — são 'não sabemos', reportado separadamente."""
        return self.execution_status == ExecutionStatus.COMPLETED and self.conformance_status == ConformanceStatus.VALID


@dataclass(frozen=True)
class ExternalTerminologyResult:
    """Espelha ExternalStructuralResult, para o avaliador terminológico
    independente (produto concreto ainda não escolhido — ver terminology.py;
    o modelo já está congelado para não bloquear o resto do harness)."""
    execution_status: ExecutionStatus
    conformance_status: ConformanceStatus
    value_set: str
    system: Optional[str]
    code: Optional[str]
    submitted_display: Optional[str]
    recommended_display: Optional[str]
    evaluator_name: str
    evaluator_version: str
    issues: List[ExternalIssue]
    raw_output: Any
    reason: Optional[str] = None

    @property
    def conformant(self) -> bool:
        return self.execution_status == ExecutionStatus.COMPLETED and self.conformance_status == ConformanceStatus.VALID
