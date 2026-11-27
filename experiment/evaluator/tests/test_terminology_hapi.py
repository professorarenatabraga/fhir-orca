"""
Known-case battery for the independent terminology evaluator, mirroring
test_structural.py's EV1-EV7 discipline: fixtures under tests/fixtures/
tx_hapi_*.json are REAL captures from a live, ISOLATED HAPI terminology
instance (experiment/evaluator/terminology_instance/, port 9299 — a
SEPARATE deployment from whatever backs Condition C's own runtime
TerminologyService), loaded with the same frozen ValueSet
(app/scripts/smoke_fixtures/valueset_yes_no.json) used elsewhere in this
project — not hand-written guesses at $validate-code's response shape.

    valid code                        -> tx_hapi_valid.json                  -> COMPLETED/VALID
    code outside the ValueSet         -> tx_hapi_invalid_code.json           -> COMPLETED/INVALID
    CodeSystem/ValueSet unavailable   -> tx_hapi_unavailable_codesystem.json -> UNAVAILABLE/UNKNOWN
    valid code, wrong submitted display -> tx_hapi_wrong_display.json        -> COMPLETED/VALID + recommended_display
    evaluator failure (malformed/timeout/connection) -> exercised via injected
        fakes in test_hapi_terminology_evaluator_wrapper.py, not a fixture
        (no live case to capture — these are genuinely infra failures).
"""
import json
from pathlib import Path

import pytest

from experiment.evaluator.models import ConformanceStatus, ExecutionStatus
from experiment.evaluator.terminology_hapi import classify_validate_code_response

FIXTURES = Path(__file__).parent / "fixtures"


def _load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


def test_valid_code_is_completed_valid():
    execution_status, conformance_status, recommended_display, reason = classify_validate_code_response(
        _load("tx_hapi_valid.json")
    )
    assert execution_status == ExecutionStatus.COMPLETED
    assert conformance_status == ConformanceStatus.VALID
    assert recommended_display == "Sim"
    assert reason is None


def test_code_outside_valueset_is_completed_invalid_not_unavailable():
    execution_status, conformance_status, recommended_display, reason = classify_validate_code_response(
        _load("tx_hapi_invalid_code.json")
    )
    assert execution_status == ExecutionStatus.COMPLETED
    assert conformance_status == ConformanceStatus.INVALID
    assert reason is None  # não confundir com uma das duas causas de indisponibilidade


def test_unknown_codesystem_is_unavailable_not_invalid():
    execution_status, conformance_status, recommended_display, reason = classify_validate_code_response(
        _load("tx_hapi_unavailable_codesystem.json")
    )
    assert execution_status == ExecutionStatus.UNAVAILABLE
    assert conformance_status == ConformanceStatus.UNKNOWN
    assert conformance_status != ConformanceStatus.INVALID  # não sabemos != está errado
    assert reason == "unknown_codesystem_or_valueset"


def test_wrong_submitted_display_is_still_valid_with_recommended_display():
    execution_status, conformance_status, recommended_display, reason = classify_validate_code_response(
        _load("tx_hapi_wrong_display.json")
    )
    assert execution_status == ExecutionStatus.COMPLETED
    assert conformance_status == ConformanceStatus.VALID  # display divergente não invalida o código
    assert recommended_display == "Sim"


def test_missing_result_parameter_is_failed():
    execution_status, conformance_status, recommended_display, reason = classify_validate_code_response(
        {"resourceType": "Parameters", "parameter": []}
    )
    assert execution_status == ExecutionStatus.FAILED
    assert conformance_status == ConformanceStatus.UNKNOWN
    assert reason == "invalid_response"
