"""
Tests HapiTerminologyEvaluator's I/O layer (request building, response
parsing, failure handling) with an INJECTED fake HTTP getter — never touches
the real isolated terminology instance. Mirrors test_cli_wrapper.py's split
between pure classification tests (test_terminology_hapi.py) and I/O-wrapper
tests (this file).
"""
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from experiment.evaluator.models import ConformanceStatus, ExecutionStatus
from experiment.evaluator.terminology_hapi import HapiTerminologyEvaluator

FIXTURES = Path(__file__).parent / "fixtures"


def _fake_response(json_body):
    return SimpleNamespace(json=lambda: json_body, text=json.dumps(json_body))


def test_evaluate_success_path_builds_request_and_classifies():
    captured = {}

    def fake_get(url, params, timeout):
        captured["url"] = url
        captured["params"] = params
        return _fake_response(json.loads((FIXTURES / "tx_hapi_valid.json").read_text()))

    evaluator = HapiTerminologyEvaluator(base_url="http://localhost:9299/fhir", get=fake_get)
    result = evaluator.evaluate(
        value_set="http://example.org/fhir/ValueSet/tobacco-yes-no-smoke",
        system="http://example.org/fhir/CodeSystem/yes-no-smoke", code="yes",
    )
    assert result.execution_status == ExecutionStatus.COMPLETED
    assert result.conformance_status == ConformanceStatus.VALID
    assert result.recommended_display == "Sim"
    assert "$validate-code" in captured["url"]
    assert captured["params"]["code"] == "yes"
    assert captured["params"]["system"] == "http://example.org/fhir/CodeSystem/yes-no-smoke"


def test_evaluate_preserves_raw_output_even_when_invalid():
    fixture = json.loads((FIXTURES / "tx_hapi_invalid_code.json").read_text())

    def fake_get(url, params, timeout):
        return _fake_response(fixture)

    evaluator = HapiTerminologyEvaluator(base_url="http://localhost:9299/fhir", get=fake_get)
    result = evaluator.evaluate(value_set="vs", system="sys", code="maybe")
    assert result.conformance_status == ConformanceStatus.INVALID
    assert result.raw_output == fixture  # bruto preservado, não resumido


def test_evaluate_timeout_is_failed_never_raises():
    def fake_get(url, params, timeout):
        raise httpx.TimeoutException("timed out")

    evaluator = HapiTerminologyEvaluator(base_url="http://localhost:9299/fhir", get=fake_get)
    result = evaluator.evaluate(value_set="vs", system="sys", code="yes")
    assert result.execution_status == ExecutionStatus.FAILED
    assert result.conformance_status == ConformanceStatus.UNKNOWN
    assert result.reason == "timeout"


def test_evaluate_connection_error_is_failed_never_raises():
    def fake_get(url, params, timeout):
        raise httpx.ConnectError("connection refused")

    evaluator = HapiTerminologyEvaluator(base_url="http://localhost:9299/fhir", get=fake_get)
    result = evaluator.evaluate(value_set="vs", system="sys", code="yes")
    assert result.execution_status == ExecutionStatus.FAILED
    assert "connection_error" in result.reason


def test_evaluate_non_json_response_is_failed_never_raises():
    def fake_get(url, params, timeout):
        def _raise():
            raise ValueError("not json")
        return SimpleNamespace(json=_raise, text="<html>error page</html>")

    evaluator = HapiTerminologyEvaluator(base_url="http://localhost:9299/fhir", get=fake_get)
    result = evaluator.evaluate(value_set="vs", system="sys", code="yes")
    assert result.execution_status == ExecutionStatus.FAILED
    assert result.reason == "non_json_response"
    assert result.raw_output == "<html>error page</html>"


def test_evaluate_omits_optional_params_when_not_given():
    captured = {}

    def fake_get(url, params, timeout):
        captured["params"] = params
        return _fake_response(json.loads((FIXTURES / "tx_hapi_valid.json").read_text()))

    evaluator = HapiTerminologyEvaluator(base_url="http://localhost:9299/fhir", get=fake_get)
    evaluator.evaluate(value_set="vs", system=None, code="yes", display=None)
    assert "system" not in captured["params"]
    assert "display" not in captured["params"]
