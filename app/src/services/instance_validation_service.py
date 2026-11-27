# app/src/services/instance_validation_service.py
"""
Validação de instância FHIR via $validate contra o HAPI, executada sobre cada
recurso candidato ANTES do POST transacional — complementa a Fase 2.1
(compatibilidade do mapeamento Questionnaire.item.definition -> ElementDefinition,
verificada na construção do InterviewPlan) com a validação da instância
concretamente gerada.

IMPORTANTE — este módulo é um adaptador ESPECÍFICO DO HAPI, não uma camada
genérica de "validação FHIR". A classificação de "profile desconhecido"
(_is_unknown_profile_issue) depende de um messageId interno do HAPI
(`Validation_VAL_Profile_Unknown`) que não faz parte do padrão FHIR — a
especificação só exige que o servidor sinalize erro quando não consegue
validar contra o profile pedido, sem padronizar esse identificador. Se este
projeto um dia trocar de validador (outro servidor, um validador standalone),
só a função de classificação (HapiValidationClassifier) precisa mudar; o
resto (InstanceValidationService, o modelo ResourceValidationResult, a
política em evaluate_validation_policy) é agnóstico de implementação.

Verificado ao vivo contra um HAPI real nesta sessão (ver fixtures em
app/tests/fixtures/hapi_validate_*.json, capturadas de respostas reais):
  - $validate retorna HTTP 200 mesmo com issue[].severity == "error". A
    decisão de aceitar/rejeitar tem que vir de issue[].severity, nunca do
    status code HTTP.
  - Um profile canônico desconhecido pelo servidor também retorna HTTP 200
    com um issue severity=error, mas isso significa "não foi possível
    determinar conformidade contra aquele profile", não "recurso inválido" —
    por isso duas dimensões separadas (execution_status/conformance_status)
    em vez de um único valid/invalid/unavailable.
"""
import logging
import os
import time
from typing import Any, Dict, List, Optional, Tuple

import httpx

from src.models.fhir_validation import ResourceValidationResult, ValidationIssue

logger = logging.getLogger(__name__)

BLOCKING_SEVERITIES = {"fatal", "error"}


class HapiValidationClassifier:
    """
    Isola TUDO que depende de comportamento específico do HAPI (não do padrão
    FHIR) na interpretação de um OperationOutcome de $validate. Métodos
    estáticos e puros — sem I/O.
    """

    @staticmethod
    def is_unknown_profile_issue(issue: Dict[str, Any]) -> bool:
        """
        Heurística específica do HAPI: sinaliza profile canônico que o
        servidor não conseguiu resolver. Detectada via o messageId
        'Validation_VAL_Profile_Unknown' (em details.coding[].code, system
        'http://hl7.org/fhir/java-core-messageId') ou, como fallback, uma
        substring do diagnostics. Primeiro lugar a revisar se o backend de
        validação mudar.
        """
        codes = {c.get("code") for c in (issue.get("details") or {}).get("coding", [])}
        if "Validation_VAL_Profile_Unknown" in codes:
            return True
        diagnostics = issue.get("diagnostics") or ""
        # HAPI 8.10.0 (verificado ao vivo nesta sessão — Fase 2.4 smoke test)
        # emite, para o MESMO profile desconhecido, até 3 issues de severity
        # 'error' em vez de 1: a frase abaixo ("has not been checked...") além
        # das 1-2 já reconhecidas ("Failed to retrieve profile..."). Sem essa
        # segunda substring, um dos três issues não batia no padrão e o
        # classify() (que exige TODOS os blocking issues como unknown-profile)
        # caía para 'invalid' — falso positivo: não é o recurso que é
        # inválido, é o profile que não pôde ser resolvido, exatamente a
        # mesma condição sinalizada pelas outras duas frases.
        return "Failed to retrieve profile" in diagnostics or "has not been checked because it could not be found" in diagnostics

    @staticmethod
    def parse_issue(raw_issue: Dict[str, Any]) -> ValidationIssue:
        details = raw_issue.get("details") or {}
        return ValidationIssue(
            severity=raw_issue.get("severity", "information"),
            code=raw_issue.get("code"),
            details_text=details.get("text"),
            details_codings=[
                {"system": c.get("system"), "code": c.get("code"), "display": c.get("display")}
                for c in (details.get("coding") or [])
            ],
            diagnostics=raw_issue.get("diagnostics"),
            expression=raw_issue.get("expression") or [],
            location=raw_issue.get("location") or [],
        )

    @classmethod
    def classify(
        cls, outcome_json: Dict[str, Any]
    ) -> Tuple[str, str, List[ValidationIssue], Optional[str]]:
        """
        Pura. Retorna (execution_status, conformance_status, issues, reason)
        a partir de um OperationOutcome já recebido com sucesso (HTTP 200).
        Sempre inclui TODOS os issues (mesmo os não-bloqueantes), não só os
        que decidiram o resultado.
        """
        raw_issues = outcome_json.get("issue") or []
        issues = [cls.parse_issue(i) for i in raw_issues]

        blocking = [i for i in raw_issues if i.get("severity") in BLOCKING_SEVERITIES]
        if not blocking:
            return "completed", "valid", issues, None

        if all(cls.is_unknown_profile_issue(i) for i in blocking):
            return "unavailable", "unknown", issues, "unknown_profile"

        return "completed", "invalid", issues, None


# Aliases no nível do módulo (compatibilidade e conveniência para os testes/
# outros módulos que só precisam da classificação, sem instanciar a classe).
def classify_operation_outcome(
    outcome_json: Dict[str, Any],
) -> Tuple[str, str, List[ValidationIssue], Optional[str]]:
    return HapiValidationClassifier.classify(outcome_json)


def evaluate_validation_policy(
    results: List[ResourceValidationResult], mode: str,
    all_slots_verified: bool = True, all_sdc_aligned: bool = True,
) -> Tuple[bool, List[str]]:
    """
    Função pura. (aceito, motivos_de_bloqueio). Política, por extenso:

        PERMISSIVE (default — compatibilidade/desenvolvimento):
            conformance_status='invalid'        -> BLOQUEIA (sempre, nos dois modos)
            execution_status!='completed'       -> aceita (warning, prossegue)
            mapeamento não verificado (Fase 2.1) -> aceita
            extração via convenção legada/       -> aceita
            feature SDC não suportada (Fase 2.4)

        STRICT (uso experimental/científico):
            conformance_status='invalid'        -> BLOQUEIA
            execution_status!='completed'       -> BLOQUEIA (unavailable OU failed —
                                                    "não sabemos se é conforme" não é
                                                    o mesmo que "é conforme")
            mapeamento não verificado (Fase 2.1) -> BLOQUEIA
            extração via convenção legada/       -> BLOQUEIA
            feature SDC não suportada (Fase 2.4)

        Em ambos os modos: só 'completed' + 'valid' progride sem objeção; os
        issues/raw_operation_outcome de TODO resultado (bloqueante ou não)
        continuam preservados no retorno do chamador, nunca escondidos.

    Para avaliação experimental, use sempre 'strict' — só assim é possível
    afirmar que nenhum mapeamento não verificado, extração via fallback
    proprietário, ou recurso não confirmado como conforme entrou na
    persistência ("All experimental questionnaires used standards-aligned
    SDC extraction semantics; proprietary legacy extraction fallbacks were
    disabled.").
    """
    reasons: List[str] = []
    for r in results:
        if r.conformance_status == "invalid":
            blocking_issues = [i for i in r.issues if i.severity in BLOCKING_SEVERITIES]
            first_diag = blocking_issues[0].diagnostics if blocking_issues else None
            reasons.append(
                f"{r.resource_type}: inválido ({len(blocking_issues)} issue(s) bloqueante(s), "
                f"profile={r.profile}) — {first_diag or 'sem diagnóstico'}"
            )
        elif r.execution_status != "completed" and mode == "strict":
            reasons.append(
                f"{r.resource_type}: validação não pôde ser concluída "
                f"(execution_status={r.execution_status}, reason={r.reason}) — modo strict rejeita"
            )

    if mode == "strict" and not all_slots_verified:
        reasons.append(
            "um ou mais mapeamentos (item.definition) não foram verificados contra StructureDefinition "
            "— modo strict rejeita"
        )

    if mode == "strict" and not all_sdc_aligned:
        reasons.append(
            "um ou mais recursos foram extraídos via convenção legada (extraction_semantics="
            "'legacy-definition-guided') ou dependem de uma sub-extensão SDC não suportada "
            "(fullUrl/ifNoneMatch/ifModifiedSince/ifMatch/ifNoneExist) — modo strict exige "
            "sdc-questionnaire-definitionExtract puro (Fase 2.4)"
        )

    return (len(reasons) == 0, reasons)


class InstanceValidationService:
    """Chama $validate no HAPI para um recurso candidato e classifica o resultado."""

    def __init__(
        self,
        hapi_base: Optional[str] = None,
        timeout: float = 15.0,
        transport: Optional[httpx.BaseTransport] = None,
    ):
        self.hapi_base = (hapi_base or os.getenv("HAPI_BASE", "http://fhir:8080/fhir")).rstrip("/")
        self.timeout = timeout
        # 'transport' só é usado em testes (httpx.MockTransport), para simular
        # respostas do HAPI sem rede real — ver test_instance_validation_service.py.
        self._transport = transport
        self._validator_info: Optional[Dict[str, Any]] = None  # cache por instância, ver describe_validator()

    async def validate_resource(
        self, resource: Dict[str, Any], profile: Optional[str] = None, mode: Optional[str] = None
    ) -> ResourceValidationResult:
        """
        mode: parâmetro 'mode' do $validate (create/update/delete). Deixado
        None por padrão deliberadamente — a métrica de conformidade estrutural/
        profile deve usar validação geral, não regras operacionais específicas
        de 'create' (unicidade, políticas locais do servidor etc.); 'mode' fica
        disponível para uso operacional futuro, não é usado pelo fluxo de
        finalize_and_submit hoje.
        """
        resource_type = resource.get("resourceType", "Unknown")
        endpoint = f"{self.hapi_base}/{resource_type}/$validate"
        params: Dict[str, str] = {}
        if profile:
            params["profile"] = profile
        if mode:
            params["mode"] = mode

        started = time.monotonic()
        try:
            async with httpx.AsyncClient(timeout=self.timeout, transport=self._transport) as client:
                resp = await client.post(endpoint, params=params or None, json=resource)
        except httpx.TimeoutException:
            logger.warning("Timeout ao validar %s em %s", resource_type, endpoint)
            return ResourceValidationResult(
                resource_type=resource_type, profile=profile, mode=mode,
                execution_status="failed", conformance_status="unknown", reason="timeout",
                duration_ms=(time.monotonic() - started) * 1000,
            )
        except httpx.RequestError as e:
            logger.warning("Erro de conexão ao validar %s em %s: %s", resource_type, endpoint, e)
            return ResourceValidationResult(
                resource_type=resource_type, profile=profile, mode=mode,
                execution_status="failed", conformance_status="unknown", reason="connection_error",
                duration_ms=(time.monotonic() - started) * 1000,
            )
        duration_ms = (time.monotonic() - started) * 1000

        if resp.status_code >= 400:
            # $validate normalmente responde 200 mesmo com issues de erro (ver
            # docstring do módulo); um 4xx/5xx aqui indica que a PRÓPRIA
            # chamada de validação falhou, não que o recurso é inválido.
            logger.warning(
                "$validate para %s retornou HTTP %s (chamada de validação falhou, não é veredito sobre o recurso): %s",
                resource_type, resp.status_code, resp.text[:300],
            )
            return ResourceValidationResult(
                resource_type=resource_type, profile=profile, mode=mode,
                execution_status="failed", conformance_status="unknown", reason=f"http_{resp.status_code}",
                duration_ms=duration_ms,
            )

        try:
            outcome = resp.json()
        except ValueError:
            return ResourceValidationResult(
                resource_type=resource_type, profile=profile, mode=mode,
                execution_status="failed", conformance_status="unknown", reason="invalid_response",
                duration_ms=duration_ms,
            )

        execution_status, conformance_status, issues, reason = HapiValidationClassifier.classify(outcome)

        return ResourceValidationResult(
            resource_type=resource_type, profile=profile, mode=mode,
            execution_status=execution_status, conformance_status=conformance_status, reason=reason,
            issues=issues, raw_operation_outcome=outcome, duration_ms=duration_ms,
        )

    async def describe_validator(self) -> Dict[str, Any]:
        """
        Identidade do validador para reprodutibilidade (registrar uma vez por
        execução experimental): software/versão e fhirVersion via o próprio
        /metadata (CapabilityStatement) do servidor, mais o endpoint usado.
        Cacheado por instância (não muda entre chamadas na mesma execução);
        falha silenciosamente para um dict parcial (não deve derrubar o fluxo
        principal por causa disso).
        """
        if self._validator_info is not None:
            return self._validator_info

        info: Dict[str, Any] = {"validation_source": "hapi-$validate", "endpoint": self.hapi_base}
        try:
            async with httpx.AsyncClient(timeout=self.timeout, transport=self._transport) as client:
                resp = await client.get(f"{self.hapi_base}/metadata")
            if resp.status_code == 200:
                capability = resp.json()
                software = capability.get("software") or {}
                info["software_name"] = software.get("name")
                info["software_version"] = software.get("version")
                info["fhir_version"] = capability.get("fhirVersion")
        except httpx.RequestError as e:
            logger.warning("Não foi possível obter /metadata do HAPI para identidade do validador: %s", e)

        self._validator_info = info
        return info
