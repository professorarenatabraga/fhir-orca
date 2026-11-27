# app/src/services/terminology_service.py
"""
Conformidade terminológica: $expand (compile-time — restringe o espaço de
resposta permitido) e ValueSet/$validate-code (runtime — confirma que o
Coding efetivamente extraído pertence ao ValueSet). São operações e
perguntas diferentes ("quais códigos existem?" vs "este código pertence?"),
por isso modelos e métodos separados (ver models/terminology.py) — não
reaproveita ResourceValidationResult, cujo protocolo FHIR subjacente
(OperationOutcome) é diferente do de $validate-code (Parameters).

IMPORTANTE — assim como instance_validation_service.py, este módulo é um
adaptador ESPECÍFICO DO HAPI. HapiTerminologyClassifier isola tudo que
depende do texto exato das mensagens de erro do HAPI (não padronizado pelo
FHIR); o resto (TerminologyService, os modelos, evaluate_terminology_policy)
é agnóstico de implementação.

Verificado ao vivo contra um HAPI real nesta sessão:
  - $expand: o HTTP status é informativo de verdade aqui (200 sucesso, 404
    ValueSet desconhecida, 500 quando não consegue expandir — ex.: filter
    referenciando um CodeSystem que o servidor não tem carregado). Aceita
    ValueSet inline via POST Parameters{valueSet: <resource>}, sem precisar
    registrar antes.
  - $validate-code: quase sempre HTTP 200 com Parameters{result, message?,
    display?} — a decisão nunca vem do HTTP status. Quando result=false,
    existem 3 padrões de mensagem distintos (ver HapiTerminologyClassifier):
    só um deles é não-conformidade genuína; os outros dois são "não
    conseguimos determinar" (CodeSystem/ValueSet desconhecido, ou ValueSet
    que não pôde ser expandida) — por isso são reclassificados como
    execution_status='unavailable', não conformance_status='invalid'.
  - ValueSet inline NÃO é confiável para $validate-code (a operação não tem
    parâmetro de CodeSystem inline — validar um código cujo system o
    servidor não conhece continua impossível mesmo com a ValueSet inline).
    Por isso validate_code() só usa a forma registrada (url); o bootstrap
    (registrar ValueSet + CodeSystem no terminology server) é
    responsabilidade de quem prepara o ambiente, não deste serviço.
"""
import logging
import os
import time
from typing import Any, Dict, List, Optional, Tuple

import httpx

from src.models.interview import AnswerOption
from src.models.terminology import TerminologyValidationResult, ValueSetExpansionResult

logger = logging.getLogger(__name__)


def _param_value(params_json: Dict[str, Any], name: str) -> Any:
    """Acha o primeiro parameter[name=name] num Parameters e retorna seu
    valor (value[x], desembrulhado) — result/message/display/etc são sempre
    escalares simples nas respostas de $validate-code."""
    for p in (params_json or {}).get("parameter", []) or []:
        if p.get("name") != name:
            continue
        for k, v in p.items():
            if k.startswith("value"):
                return v
    return None


class HapiTerminologyClassifier:
    """Isola o que é específico do HAPI na interpretação de $validate-code.
    Métodos estáticos e puros — sem I/O."""

    # Mensagens observadas ao vivo quando result=false mas o problema NÃO é
    # o código estar fora do ValueSet — são falhas de disponibilidade da
    # infraestrutura terminológica (ValueSet/CodeSystem desconhecidos, ou
    # ValueSet que não pôde ser expandida). Strings, não códigos de erro
    # estruturados — o $validate-code do HAPI não expõe um messageId
    # estruturado equivalente ao de $validate (ver instance_validation_service.py).
    _UNKNOWN_CODESYSTEM_MARKER = "is unknown and can't be validated"
    _EXPANSION_FAILED_MARKER = "Failed to expand ValueSet"

    @classmethod
    def classify_validate_code(
        cls, params_json: Dict[str, Any]
    ) -> Tuple[str, str, Optional[bool], Optional[str], Optional[str], Optional[str]]:
        """
        Retorna (execution_status, conformance_status, server_result, message,
        recommended_display, reason).
        """
        result = _param_value(params_json, "result")
        message = _param_value(params_json, "message")
        display = _param_value(params_json, "display")

        if not isinstance(result, bool):
            return "failed", "unknown", None, message, display, "invalid_response"

        if result:
            return "completed", "valid", True, message, display, None

        msg = message or ""
        if cls._UNKNOWN_CODESYSTEM_MARKER in msg:
            return "unavailable", "unknown", False, message, display, "unknown_codesystem_or_valueset"
        if cls._EXPANSION_FAILED_MARKER in msg:
            return "unavailable", "unknown", False, message, display, "expansion_failed"

        # Padrão restante observado ao vivo: "Unknown code '...' for
        # in-memory expansion of ValueSet '...'" — a ValueSet FOI expandida
        # com sucesso; o código genuinamente não está nela.
        return "completed", "invalid", False, message, display, None


def evaluate_terminology_policy(
    results: List[TerminologyValidationResult], mode: str
) -> Tuple[bool, List[str]]:
    """
    Função pura, mesma tabela-verdade de evaluate_validation_policy
    (instance_validation_service.py):
    - conformance_status='invalid' bloqueia SEMPRE.
    - execution_status != 'completed' ('unavailable' ou 'failed') só
      bloqueia em modo 'strict'.
    """
    reasons: List[str] = []
    for r in results:
        if r.conformance_status == "invalid":
            reasons.append(
                f"código '{r.code}' (system={r.system}) não pertence ao ValueSet '{r.value_set_url}' — "
                f"{r.message or 'sem detalhe'}"
            )
        elif r.execution_status != "completed" and mode == "strict":
            reasons.append(
                f"código '{r.code}' (system={r.system}): validação terminológica não pôde ser concluída "
                f"(execution_status={r.execution_status}, reason={r.reason}) — modo strict rejeita"
            )
    return (len(reasons) == 0, reasons)


class TerminologyService:
    """Chama $expand e ValueSet/$validate-code no terminology server (HAPI)."""

    def __init__(
        self,
        hapi_base: Optional[str] = None,
        timeout: float = 15.0,
        transport: Optional[httpx.BaseTransport] = None,
    ):
        self.hapi_base = (hapi_base or os.getenv("HAPI_BASE", "http://fhir:8080/fhir")).rstrip("/")
        self.timeout = timeout
        self._transport = transport

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=self.timeout, transport=self._transport)

    @staticmethod
    def _parse_expansion(expansion_vs_json: Dict[str, Any]) -> Tuple[List[AnswerOption], Optional[int], Optional[str], Optional[str]]:
        expansion = expansion_vs_json.get("expansion") or {}
        codes = [
            AnswerOption(code=c.get("code"), display=c.get("display"), system=c.get("system"))
            for c in expansion.get("contains", []) or []
            if c.get("code") is not None
        ]
        return codes, expansion.get("total"), expansion.get("identifier"), expansion.get("timestamp")

    async def expand_value_set(
        self, value_set_url: str, version: Optional[str] = None, inline_content: Optional[dict] = None,
    ) -> ValueSetExpansionResult:
        params = {"url": value_set_url}
        if version:
            params["valueSetVersion"] = version

        started = time.monotonic()
        try:
            async with self._client() as client:
                resp = await client.get(f"{self.hapi_base}/ValueSet/$expand", params=params)
        except httpx.TimeoutException:
            return ValueSetExpansionResult(
                value_set_url=value_set_url, value_set_version=version,
                execution_status="failed", reason="timeout", source="terminology-server-$expand",
                duration_ms=(time.monotonic() - started) * 1000,
            )
        except httpx.RequestError as e:
            logger.warning("Erro de conexão em $expand para '%s': %s", value_set_url, e)
            return ValueSetExpansionResult(
                value_set_url=value_set_url, value_set_version=version,
                execution_status="failed", reason="connection_error", source="terminology-server-$expand",
                duration_ms=(time.monotonic() - started) * 1000,
            )

        if resp.status_code == 200:
            body = resp.json()
            codes, total, identifier, timestamp = self._parse_expansion(body)
            return ValueSetExpansionResult(
                value_set_url=value_set_url, value_set_version=version, execution_status="completed",
                codes=codes, total=total, expansion_identifier=identifier, timestamp=timestamp,
                source="terminology-server-$expand", raw_response=body,
                duration_ms=(time.monotonic() - started) * 1000,
            )

        if resp.status_code == 404 and inline_content is not None:
            return await self._expand_inline(value_set_url, version, inline_content, started)

        reason = "value_set_not_found" if resp.status_code == 404 else "expansion_failed"
        logger.warning(
            "$expand para '%s' retornou HTTP %s (%s): %s",
            value_set_url, resp.status_code, reason, resp.text[:300],
        )
        return ValueSetExpansionResult(
            value_set_url=value_set_url, value_set_version=version,
            execution_status="unavailable", reason=reason, source="terminology-server-$expand",
            duration_ms=(time.monotonic() - started) * 1000,
        )

    async def _expand_inline(
        self, value_set_url: str, version: Optional[str], inline_content: dict, started: float,
    ) -> ValueSetExpansionResult:
        body_params = {"resourceType": "Parameters", "parameter": [{"name": "valueSet", "resource": inline_content}]}
        try:
            async with self._client() as client:
                resp = await client.post(f"{self.hapi_base}/ValueSet/$expand", json=body_params)
        except httpx.RequestError as e:
            logger.warning("Erro de conexão em $expand inline para '%s': %s", value_set_url, e)
            return ValueSetExpansionResult(
                value_set_url=value_set_url, value_set_version=version,
                execution_status="failed", reason="connection_error", source="terminology-server-$expand-inline",
                duration_ms=(time.monotonic() - started) * 1000,
            )

        if resp.status_code != 200:
            return ValueSetExpansionResult(
                value_set_url=value_set_url, value_set_version=version,
                execution_status="unavailable", reason="expansion_failed", source="terminology-server-$expand-inline",
                duration_ms=(time.monotonic() - started) * 1000,
            )

        body = resp.json()
        codes, total, identifier, timestamp = self._parse_expansion(body)
        return ValueSetExpansionResult(
            value_set_url=value_set_url, value_set_version=version, execution_status="completed",
            codes=codes, total=total, expansion_identifier=identifier, timestamp=timestamp,
            source="terminology-server-$expand-inline", raw_response=body,
            duration_ms=(time.monotonic() - started) * 1000,
        )

    async def validate_code(
        self, value_set_url: str, system: Optional[str], code: str,
        display: Optional[str] = None, version: Optional[str] = None,
    ) -> TerminologyValidationResult:
        """Só a forma registrada (sem ValueSet inline — ver docstring do módulo)."""
        params = {"url": value_set_url, "code": code}
        if system:
            params["system"] = system
        if display:
            params["display"] = display
        if version:
            params["valueSetVersion"] = version

        started = time.monotonic()
        try:
            async with self._client() as client:
                resp = await client.get(f"{self.hapi_base}/ValueSet/$validate-code", params=params)
        except httpx.TimeoutException:
            return TerminologyValidationResult(
                value_set_url=value_set_url, value_set_version=version, system=system, code=code,
                submitted_display=display, execution_status="failed", conformance_status="unknown",
                reason="timeout", duration_ms=(time.monotonic() - started) * 1000,
            )
        except httpx.RequestError as e:
            logger.warning("Erro de conexão em \\$validate-code para '%s#%s': %s", system, code, e)
            return TerminologyValidationResult(
                value_set_url=value_set_url, value_set_version=version, system=system, code=code,
                submitted_display=display, execution_status="failed", conformance_status="unknown",
                reason="connection_error", duration_ms=(time.monotonic() - started) * 1000,
            )
        duration_ms = (time.monotonic() - started) * 1000

        if resp.status_code >= 400:
            logger.warning(
                "\\$validate-code para '%s#%s' retornou HTTP %s (chamada falhou, não é veredito): %s",
                system, code, resp.status_code, resp.text[:300],
            )
            return TerminologyValidationResult(
                value_set_url=value_set_url, value_set_version=version, system=system, code=code,
                submitted_display=display, execution_status="failed", conformance_status="unknown",
                reason=f"http_{resp.status_code}", duration_ms=duration_ms,
            )

        try:
            body = resp.json()
        except ValueError:
            return TerminologyValidationResult(
                value_set_url=value_set_url, value_set_version=version, system=system, code=code,
                submitted_display=display, execution_status="failed", conformance_status="unknown",
                reason="invalid_response", duration_ms=duration_ms,
            )

        execution_status, conformance_status, server_result, message, recommended_display, reason = (
            HapiTerminologyClassifier.classify_validate_code(body)
        )
        display_matches = (
            (recommended_display == display) if (recommended_display is not None and display is not None) else None
        )

        return TerminologyValidationResult(
            value_set_url=value_set_url, value_set_version=version, system=system, code=code,
            submitted_display=display, execution_status=execution_status, conformance_status=conformance_status,
            reason=reason, server_result=server_result, recommended_display=recommended_display,
            display_matches=display_matches, message=message, raw_response=body, duration_ms=duration_ms,
        )
