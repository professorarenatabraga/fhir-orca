import asyncio
import json
from pathlib import Path

import httpx

from src.models.terminology import TerminologyValidationResult
from src.services.terminology_service import (
    HapiTerminologyClassifier, TerminologyService, evaluate_terminology_policy,
)

FIXTURES = Path(__file__).parent / "fixtures"


def _load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


# ---------- HapiTerminologyClassifier.classify_validate_code (respostas reais) ----------

def test_valid_code_is_completed_and_valid():
    params = _load("hapi_terminology_validate_code_valid.json")
    execution, conformance, result, message, display, reason = HapiTerminologyClassifier.classify_validate_code(params)
    assert execution == "completed"
    assert conformance == "valid"
    assert result is True
    assert display == "Sim"
    assert reason is None


def test_code_not_in_valueset_is_completed_and_invalid():
    """Padrão 3: ValueSet foi expandida com sucesso, código genuinamente não está nela."""
    params = _load("hapi_terminology_validate_code_invalid_code.json")
    execution, conformance, result, message, display, reason = HapiTerminologyClassifier.classify_validate_code(params)
    assert execution == "completed"
    assert conformance == "invalid"
    assert result is False
    assert "Unknown code" in message
    assert reason is None


def test_unknown_codesystem_is_unavailable_not_invalid():
    """Padrão 1: servidor não conhece o CodeSystem/ValueSet — não é o código que está errado."""
    params = _load("hapi_terminology_validate_code_unknown_codesystem.json")
    execution, conformance, result, message, display, reason = HapiTerminologyClassifier.classify_validate_code(params)
    assert execution == "unavailable"
    assert conformance == "unknown"
    assert reason == "unknown_codesystem_or_valueset"


def test_expansion_failed_is_unavailable_not_invalid():
    """Padrão 2: ValueSet existe mas não pôde ser expandida (filter sem CodeSystem carregado)."""
    params = _load("hapi_terminology_validate_code_expansion_failed.json")
    execution, conformance, result, message, display, reason = HapiTerminologyClassifier.classify_validate_code(params)
    assert execution == "unavailable"
    assert conformance == "unknown"
    assert reason == "expansion_failed"
    assert "Failed to expand ValueSet" in message


def test_wrong_display_is_still_valid_with_recommended_display():
    params = _load("hapi_terminology_validate_code_wrong_display.json")
    execution, conformance, result, message, display, reason = HapiTerminologyClassifier.classify_validate_code(params)
    assert execution == "completed"
    assert conformance == "valid"
    assert result is True
    assert display == "Sim"  # display recomendado, não o submetido ("Yes (wrong)")
    assert "does not match expected" in message


# ---------- evaluate_terminology_policy ----------

def _result(execution="completed", conformance="valid", code="yes"):
    return TerminologyValidationResult(
        value_set_url="http://example.org/vs", code=code, execution_status=execution, conformance_status=conformance,
    )


def test_permissive_rejects_invalid_code():
    accepted, reasons = evaluate_terminology_policy([_result(conformance="invalid")], mode="permissive")
    assert not accepted and reasons


def test_permissive_accepts_unavailable():
    accepted, _ = evaluate_terminology_policy(
        [_result(execution="unavailable", conformance="unknown")], mode="permissive"
    )
    assert accepted


def test_strict_rejects_unavailable():
    accepted, reasons = evaluate_terminology_policy(
        [_result(execution="unavailable", conformance="unknown")], mode="strict"
    )
    assert not accepted and reasons


def test_strict_rejects_failed():
    accepted, reasons = evaluate_terminology_policy(
        [_result(execution="failed", conformance="unknown")], mode="strict"
    )
    assert not accepted and reasons


# ---------- TerminologyService (rede simulada via MockTransport) ----------

def test_expand_value_set_success_parses_codes():
    outcome = _load("hapi_terminology_expand_success.json")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/ValueSet/$expand")
        return httpx.Response(200, json=outcome)

    service = TerminologyService(hapi_base="http://fake-hapi/fhir", transport=httpx.MockTransport(handler))
    result = asyncio.run(service.expand_value_set("http://example.org/fhir/ValueSet/yes-no-probe"))

    assert result.execution_status == "completed"
    assert {c.code for c in result.codes} == {"yes", "no"}
    assert result.source == "terminology-server-$expand"


def test_expand_value_set_not_found_without_inline_is_unavailable():
    outcome = _load("hapi_terminology_expand_not_found_404.json")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json=outcome)

    service = TerminologyService(hapi_base="http://fake-hapi/fhir", transport=httpx.MockTransport(handler))
    result = asyncio.run(service.expand_value_set("http://example.org/fhir/ValueSet/nao-existe"))

    assert result.execution_status == "unavailable"
    assert result.reason == "value_set_not_found"


def test_expand_value_set_not_found_retries_inline_when_content_provided():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.method)
        if request.method == "GET":
            return httpx.Response(404, json=_load("hapi_terminology_expand_not_found_404.json"))
        return httpx.Response(200, json=_load("hapi_terminology_expand_success.json"))

    service = TerminologyService(hapi_base="http://fake-hapi/fhir", transport=httpx.MockTransport(handler))
    result = asyncio.run(service.expand_value_set(
        "http://example.org/fhir/ValueSet/never-registered",
        inline_content={"resourceType": "ValueSet", "url": "http://example.org/fhir/ValueSet/never-registered"},
    ))

    assert calls == ["GET", "POST"]
    assert result.execution_status == "completed"
    assert result.source == "terminology-server-$expand-inline"


def test_expand_value_set_500_is_unavailable_expansion_failed():
    outcome = _load("hapi_terminology_expand_unexpandable_500.json")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json=outcome)

    service = TerminologyService(hapi_base="http://fake-hapi/fhir", transport=httpx.MockTransport(handler))
    result = asyncio.run(service.expand_value_set("http://example.org/fhir/ValueSet/snomed-filter-probe"))

    assert result.execution_status == "unavailable"
    assert result.reason == "expansion_failed"


def test_expand_value_set_connection_error_is_failed():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("boom", request=request)

    service = TerminologyService(hapi_base="http://fake-hapi/fhir", transport=httpx.MockTransport(handler))
    result = asyncio.run(service.expand_value_set("http://example.org/fhir/ValueSet/x"))

    assert result.execution_status == "failed"
    assert result.reason == "connection_error"


def test_validate_code_success_via_mock_transport():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/ValueSet/$validate-code")
        return httpx.Response(200, json=_load("hapi_terminology_validate_code_valid.json"))

    service = TerminologyService(hapi_base="http://fake-hapi/fhir", transport=httpx.MockTransport(handler))
    result = asyncio.run(service.validate_code(
        "http://example.org/fhir/ValueSet/yes-no-probe", "http://example.org/fhir/CodeSystem/yes-no-probe", "yes",
    ))

    assert result.execution_status == "completed"
    assert result.conformance_status == "valid"
    assert result.raw_response is not None


def test_validate_code_never_sends_inline_valueset():
    """Por design (achado ao vivo: inline não é confiável para $validate-code),
    validate_code só usa a forma registrada — sem parâmetro 'valueSet'."""
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["params"] = dict(request.url.params)
        return httpx.Response(200, json=_load("hapi_terminology_validate_code_valid.json"))

    service = TerminologyService(hapi_base="http://fake-hapi/fhir", transport=httpx.MockTransport(handler))
    asyncio.run(service.validate_code(
        "http://example.org/fhir/ValueSet/yes-no-probe", "http://example.org/fhir/CodeSystem/yes-no-probe", "yes",
    ))

    assert set(captured["params"].keys()) <= {"url", "system", "code", "display", "valueSetVersion"}


def test_validate_code_connection_error_is_failed():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("boom", request=request)

    service = TerminologyService(hapi_base="http://fake-hapi/fhir", transport=httpx.MockTransport(handler))
    result = asyncio.run(service.validate_code("http://example.org/vs", "http://example.org/cs", "x"))

    assert result.execution_status == "failed"
    assert result.reason == "connection_error"
