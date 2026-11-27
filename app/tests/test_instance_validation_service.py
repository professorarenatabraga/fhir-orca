import asyncio
import json
from pathlib import Path

import httpx

from src.models.fhir_validation import ResourceValidationResult
from src.services.instance_validation_service import (
    InstanceValidationService, HapiValidationClassifier, classify_operation_outcome, evaluate_validation_policy,
)

FIXTURES = Path(__file__).parent / "fixtures"


def _load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


# ---------- classify_operation_outcome (contra respostas reais capturadas do HAPI) ----------

def test_valid_patient_outcome_completed_and_valid():
    outcome = _load("hapi_validate_patient_valid.json")
    execution, conformance, issues, reason = classify_operation_outcome(outcome)
    assert execution == "completed"
    assert conformance == "valid"
    assert reason is None
    assert any(i.severity == "warning" for i in issues)  # dom-6, preservado mesmo sendo 'valid'


def test_observation_missing_status_completed_and_invalid():
    outcome = _load("hapi_validate_observation_missing_status.json")
    execution, conformance, issues, reason = classify_operation_outcome(outcome)
    assert execution == "completed"
    assert conformance == "invalid"
    assert reason is None
    errors = [i for i in issues if i.severity == "error"]
    assert errors
    assert "minimum required" in errors[0].diagnostics


def test_unknown_profile_is_unavailable_and_unknown_not_invalid():
    """Ponto central da correção: profile desconhecido é uma dimensão distinta
    (não conseguimos determinar conformidade), não 'recurso inválido'."""
    outcome = _load("hapi_validate_unknown_profile.json")
    execution, conformance, issues, reason = classify_operation_outcome(outcome)
    assert execution == "unavailable"
    assert conformance == "unknown"
    assert reason == "unknown_profile"


def test_issue_preserves_details_codings_used_for_hapi_classification():
    """O messageId que a classificação usa vive em details.coding[], não em
    issue.code — o modelo precisa preservar isso, não só severity/diagnostics."""
    outcome = _load("hapi_validate_unknown_profile.json")
    _, _, issues, _ = classify_operation_outcome(outcome)
    blocking = [i for i in issues if i.severity == "error"]
    assert blocking
    codes = {c.get("code") for c in blocking[0].details_codings}
    assert "Validation_VAL_Profile_Unknown" in codes


def test_hapi_classifier_is_unknown_profile_issue_direct():
    outcome = _load("hapi_validate_unknown_profile.json")
    blocking = [i for i in outcome["issue"] if i["severity"] == "error"]
    assert blocking and HapiValidationClassifier.is_unknown_profile_issue(blocking[0])


# ---------- evaluate_validation_policy ----------

def _result(execution="completed", conformance="valid", reason=None, resource_type="Observation"):
    return ResourceValidationResult(
        resource_type=resource_type, execution_status=execution, conformance_status=conformance, reason=reason,
    )


def test_permissive_rejects_invalid():
    accepted, reasons = evaluate_validation_policy([_result(conformance="invalid")], mode="permissive")
    assert not accepted and reasons


def test_permissive_accepts_unavailable_and_failed():
    accepted, _ = evaluate_validation_policy(
        [_result(execution="unavailable", conformance="unknown", reason="unknown_profile")], mode="permissive"
    )
    assert accepted
    accepted, _ = evaluate_validation_policy(
        [_result(execution="failed", conformance="unknown", reason="connection_error")], mode="permissive"
    )
    assert accepted


def test_strict_rejects_unavailable_and_failed():
    accepted, reasons = evaluate_validation_policy(
        [_result(execution="unavailable", conformance="unknown")], mode="strict"
    )
    assert not accepted and reasons
    accepted, reasons = evaluate_validation_policy(
        [_result(execution="failed", conformance="unknown")], mode="strict"
    )
    assert not accepted and reasons


def test_strict_rejects_unverified_mapping_even_if_all_resources_valid():
    accepted, reasons = evaluate_validation_policy([_result()], mode="strict", all_slots_verified=False)
    assert not accepted
    assert any("verificad" in r for r in reasons)


def test_permissive_accepts_unverified_mapping():
    accepted, _ = evaluate_validation_policy([_result()], mode="permissive", all_slots_verified=False)
    assert accepted


# ---------- Fase 2.4: sdc-questionnaire-definitionExtract alignment gate ----------

def test_strict_rejects_when_not_all_sdc_aligned_even_if_all_resources_valid():
    accepted, reasons = evaluate_validation_policy([_result()], mode="strict", all_sdc_aligned=False)
    assert not accepted
    assert any("legacy-definition-guided" in r for r in reasons)


def test_permissive_accepts_when_not_all_sdc_aligned():
    accepted, _ = evaluate_validation_policy([_result()], mode="permissive", all_sdc_aligned=False)
    assert accepted


def test_strict_accepts_when_all_sdc_aligned_and_all_slots_verified():
    accepted, reasons = evaluate_validation_policy(
        [_result()], mode="strict", all_slots_verified=True, all_sdc_aligned=True
    )
    assert accepted and reasons == []


def test_one_invalid_resource_blocks_the_whole_batch():
    results = [_result(resource_type="Patient"), _result(conformance="invalid", resource_type="Observation")]
    accepted, reasons = evaluate_validation_policy(results, mode="permissive")
    assert not accepted
    assert len(reasons) == 1
    assert "Observation" in reasons[0]


# ---------- InstanceValidationService.validate_resource (rede simulada via MockTransport) ----------
# Sem pytest-asyncio no ambiente: roda as corrotinas via asyncio.run() dentro
# de testes síncronos comuns.

def test_validate_resource_valid_via_mock_transport():
    outcome = _load("hapi_validate_patient_valid.json")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/Patient/$validate")
        return httpx.Response(200, json=outcome)

    service = InstanceValidationService(hapi_base="http://fake-hapi/fhir", transport=httpx.MockTransport(handler))
    result = asyncio.run(service.validate_resource({"resourceType": "Patient"}))

    assert result.execution_status == "completed"
    assert result.conformance_status == "valid"
    assert result.raw_operation_outcome == outcome  # OperationOutcome bruto preservado


def test_validate_resource_connection_error_is_failed():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("boom", request=request)

    service = InstanceValidationService(hapi_base="http://fake-hapi/fhir", transport=httpx.MockTransport(handler))
    result = asyncio.run(service.validate_resource({"resourceType": "Observation"}))

    assert result.execution_status == "failed"
    assert result.conformance_status == "unknown"
    assert result.reason == "connection_error"


def test_validate_resource_passes_profile_and_mode_as_query_params():
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["profile"] = request.url.params.get("profile")
        captured["mode"] = request.url.params.get("mode")
        return httpx.Response(200, json=_load("hapi_validate_patient_valid.json"))

    service = InstanceValidationService(hapi_base="http://fake-hapi/fhir", transport=httpx.MockTransport(handler))
    asyncio.run(service.validate_resource(
        {"resourceType": "Patient"}, profile="http://hl7.org/fhir/StructureDefinition/Patient", mode="create"
    ))

    assert captured["profile"] == "http://hl7.org/fhir/StructureDefinition/Patient"
    assert captured["mode"] == "create"


def test_validate_resource_default_mode_is_not_sent():
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["mode"] = request.url.params.get("mode")
        return httpx.Response(200, json=_load("hapi_validate_patient_valid.json"))

    service = InstanceValidationService(hapi_base="http://fake-hapi/fhir", transport=httpx.MockTransport(handler))
    asyncio.run(service.validate_resource({"resourceType": "Patient"}))

    assert captured["mode"] is None


def test_validate_resource_unknown_profile_reclassified_as_unavailable():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_load("hapi_validate_unknown_profile.json"))

    service = InstanceValidationService(hapi_base="http://fake-hapi/fhir", transport=httpx.MockTransport(handler))
    result = asyncio.run(service.validate_resource(
        {"resourceType": "Observation"}, profile="http://example.org/fhir/StructureDefinition/nao-existe"
    ))

    assert result.execution_status == "unavailable"
    assert result.conformance_status == "unknown"
    assert result.reason == "unknown_profile"


def test_validate_resource_http_error_status_is_failed_not_invalid():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="internal error")

    service = InstanceValidationService(hapi_base="http://fake-hapi/fhir", transport=httpx.MockTransport(handler))
    result = asyncio.run(service.validate_resource({"resourceType": "Observation"}))

    assert result.execution_status == "failed"
    assert result.conformance_status == "unknown"
    assert result.reason == "http_500"


def test_describe_validator_extracts_software_info_and_caches():
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        assert request.url.path.endswith("/metadata")
        return httpx.Response(200, json={
            "resourceType": "CapabilityStatement",
            "fhirVersion": "4.0.1",
            "software": {"name": "HAPI FHIR Server", "version": "6.2.0"},
        })

    service = InstanceValidationService(hapi_base="http://fake-hapi/fhir", transport=httpx.MockTransport(handler))
    info1 = asyncio.run(service.describe_validator())
    info2 = asyncio.run(service.describe_validator())

    assert info1["software_name"] == "HAPI FHIR Server"
    assert info1["fhir_version"] == "4.0.1"
    assert info1 == info2
    assert calls["count"] == 1  # cacheado, não busca de novo
