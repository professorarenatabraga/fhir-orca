# experiment/evaluator/terminology_hapi.py
"""
Concrete `ExternalTerminologyEvaluator` (terminology.py's interface):
`ValueSet/$validate-code` against an ISOLATED terminology instance — see
`terminology_instance/docker-compose.yml`, a SEPARATE deployment from
whatever backs Condition C's own runtime `TerminologyService`/
`$validate-code` adapter (`app/src/services/terminology_service.py`), never
imported here.

Independently implemented — own HTTP call, own `classify_validate_code_response`
— even though the backing product happens to be the same HAPI image in this
phase: the requirement (per the review round) is INSTANCE/implementation
independence loaded with the same frozen terminology artifacts, not
necessarily a different vendor. Same classification philosophy as
`HapiTerminologyClassifier` in app/ (execution_status vs conformance_status,
'unavailable' for CodeSystem/ValueSet the server doesn't know about, distinct
from 'invalid' for a genuinely out-of-ValueSet code) because that philosophy
is this project's own, not borrowed from HAPI — but the classification
markers/logic are re-derived and re-tested here independently, not imported.
"""
from typing import Any, Callable, Optional, Tuple

import httpx

from experiment.evaluator.models import ConformanceStatus, ExecutionStatus, ExternalTerminologyResult
from experiment.evaluator.terminology import ExternalTerminologyEvaluator

EVALUATOR_NAME = "Isolated HAPI terminology instance ($validate-code)"

# Mesmos marcadores de texto observados ao vivo na Fase 2.3 (HapiTerminologyClassifier)
# — HAPI/$validate-code não expõe um messageId estruturado equivalente ao de
# $validate, então a classificação de disponibilidade continua sendo
# heurística sobre a mensagem. Re-verificado ao vivo NESTA instância isolada
# (ver tests/fixtures/tx_hapi_*.json), não apenas herdado por suposição.
_UNKNOWN_CODESYSTEM_MARKER = "is unknown and can't be validated"
_EXPANSION_FAILED_MARKER = "Failed to expand ValueSet"


def _param_value(params_json: dict, name: str) -> Any:
    for p in (params_json or {}).get("parameter", []) or []:
        if p.get("name") != name:
            continue
        for k, v in p.items():
            if k.startswith("value"):
                return v
    return None


def classify_validate_code_response(
    params_json: dict,
) -> Tuple[ExecutionStatus, ConformanceStatus, Optional[str], Optional[str]]:
    """Pura. Retorna (execution_status, conformance_status, recommended_display, reason)."""
    result = _param_value(params_json, "result")
    message = _param_value(params_json, "message")
    display = _param_value(params_json, "display")

    if not isinstance(result, bool):
        return ExecutionStatus.FAILED, ConformanceStatus.UNKNOWN, display, "invalid_response"

    if result:
        return ExecutionStatus.COMPLETED, ConformanceStatus.VALID, display, None

    msg = message or ""
    if _UNKNOWN_CODESYSTEM_MARKER in msg:
        return ExecutionStatus.UNAVAILABLE, ConformanceStatus.UNKNOWN, display, "unknown_codesystem_or_valueset"
    if _EXPANSION_FAILED_MARKER in msg:
        return ExecutionStatus.UNAVAILABLE, ConformanceStatus.UNKNOWN, display, "expansion_failed"

    # Padrão restante: ValueSet expandida com sucesso, código genuinamente
    # fora dela — não-conformidade real, não indisponibilidade.
    return ExecutionStatus.COMPLETED, ConformanceStatus.INVALID, display, None


class HapiTerminologyEvaluator(ExternalTerminologyEvaluator):
    """'get' é injetável (default httpx.get) especificamente para que os
    testes não precisem da instância isolada real rodando — ver
    tests/test_terminology_hapi.py."""

    def __init__(self, base_url: str, timeout: float = 15.0, get: Callable[..., Any] = httpx.get):
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._get = get

    def evaluate(
        self, value_set: str, system: Optional[str], code: Optional[str], display: Optional[str] = None,
    ) -> ExternalTerminologyResult:
        params = {"url": value_set, "code": code}
        if system:
            params["system"] = system
        if display:
            params["display"] = display

        try:
            resp = self._get(f"{self._base_url}/ValueSet/$validate-code", params=params, timeout=self._timeout)
        except httpx.TimeoutException:
            return self._failed(value_set, system, code, display, None, "timeout")
        except httpx.HTTPError as e:
            return self._failed(value_set, system, code, display, str(e), f"connection_error: {e}")

        try:
            body = resp.json()
        except ValueError:
            return self._failed(value_set, system, code, display, resp.text, "non_json_response")

        execution_status, conformance_status, recommended_display, reason = classify_validate_code_response(body)
        return ExternalTerminologyResult(
            execution_status=execution_status, conformance_status=conformance_status,
            value_set=value_set, system=system, code=code, submitted_display=display,
            recommended_display=recommended_display, evaluator_name=EVALUATOR_NAME, evaluator_version="hapi-latest",
            issues=[], raw_output=body, reason=reason,
        )

    def _failed(self, value_set, system, code, display, raw_output, reason) -> ExternalTerminologyResult:
        return ExternalTerminologyResult(
            execution_status=ExecutionStatus.FAILED, conformance_status=ConformanceStatus.UNKNOWN,
            value_set=value_set, system=system, code=code, submitted_display=display, recommended_display=None,
            evaluator_name=EVALUATOR_NAME, evaluator_version="hapi-latest", issues=[], raw_output=raw_output, reason=reason,
        )
