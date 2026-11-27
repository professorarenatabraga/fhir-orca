"""
EV1-EV7 known-case battery for the structural evaluator (per the review
round's request: "the tests matter more than the count"). Fixtures under
tests/fixtures/ are REAL captures from a live run of HL7 FHIR Validator CLI
6.10.2 (`validator_cli.jar`, sha256
a3addadfa18dfa23146a0a243b6ede68eaad92157a5407738c468bb3d7e4ccd6, downloaded
from github.com/hapifhir/org.hl7.fhir.core/releases/download/6.10.2/), run
with `-version 4.0.1 -tx n/a -no-http-access` — not hand-written guesses at
what the validator's JSON output looks like.

    EV1 (valid)              -> validator_cli_valid.json               -> COMPLETED/VALID
    EV2 (missing required)   -> validator_cli_missing_required.json    -> COMPLETED/INVALID
    EV3 (wrong choice[x])    -> validator_cli_wrong_choice_type.json   -> COMPLETED/INVALID
    EV4 (malformed JSON)     -> validator_cli_malformed_json.json      -> FAILED/UNKNOWN (not INVALID)
    EV5 (unresolvable/unknown profile) -> validator_cli_crash_unknown_profile_stderr.txt -> UNAVAILABLE/UNKNOWN

A dedicated "profile violation" case was not captured separately from EV2/
EV3 — both are already StructureDefinition-level 'error' issues from the
real validator, and a synthetic third example would not add independent
signal over what's already captured live; noted here rather than silently
padding the count with a hand-built fixture.
"""
import json
from pathlib import Path

import pytest

from experiment.evaluator.models import ConformanceStatus, ExecutionStatus
from experiment.evaluator.structural import classify_crash, classify_operation_outcome

FIXTURES = Path(__file__).parent / "fixtures"


def _load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


# ---------- EV1: valid ----------

def test_ev1_valid_resource_is_completed_valid():
    outcome = _load("validator_cli_valid.json")
    execution_status, conformance_status, issues, reason = classify_operation_outcome(outcome)
    assert execution_status == ExecutionStatus.COMPLETED
    assert conformance_status == ConformanceStatus.VALID
    assert reason is None
    # warnings/best-practice issues are preserved, never dropped just because they're not blocking
    assert len(issues) >= 1
    assert all(i.severity != "error" and i.severity != "fatal" for i in issues)


# ---------- EV2: missing required element ----------

def test_ev2_missing_required_element_is_completed_invalid():
    outcome = _load("validator_cli_missing_required.json")
    execution_status, conformance_status, issues, reason = classify_operation_outcome(outcome)
    assert execution_status == ExecutionStatus.COMPLETED
    assert conformance_status == ConformanceStatus.INVALID
    error_issues = [i for i in issues if i.severity == "error"]
    assert len(error_issues) == 1
    assert "status" in (error_issues[0].message or "")


# ---------- EV3: wrong choice[x] type (the Phase-1 Observation.valueDecimal defect,
# independently reproduced against a DIFFERENT validator than HAPI) ----------

def test_ev3_wrong_choice_type_is_completed_invalid():
    outcome = _load("validator_cli_wrong_choice_type.json")
    execution_status, conformance_status, issues, reason = classify_operation_outcome(outcome)
    assert execution_status == ExecutionStatus.COMPLETED
    assert conformance_status == ConformanceStatus.INVALID
    error_issues = [i for i in issues if i.severity == "error"]
    assert len(error_issues) == 1
    assert "valueDecimal" in (error_issues[0].message or "")


# ---------- EV4: malformed JSON -> EXECUTION failure, never conformance=invalid ----------

def test_ev4_malformed_json_is_failed_not_invalid():
    outcome = _load("validator_cli_malformed_json.json")
    execution_status, conformance_status, issues, reason = classify_operation_outcome(outcome)
    # a distinção central pedida na revisão: "resource invalid" != "evaluator failed"
    assert execution_status == ExecutionStatus.FAILED
    assert conformance_status == ConformanceStatus.UNKNOWN
    assert conformance_status != ConformanceStatus.INVALID
    assert reason is not None and "JSON" in reason


def test_ev4_fatal_severity_present_in_fixture():
    outcome = _load("validator_cli_malformed_json.json")
    assert any(i["severity"] == "fatal" for i in outcome["issue"])


# ---------- EV5: unresolvable/unknown profile -> UNAVAILABLE (recognized reason), never VALID ----------

def test_ev5_unresolvable_profile_crash_is_unavailable_not_valid():
    stderr_text = (FIXTURES / "validator_cli_crash_unknown_profile_stderr.txt").read_text()
    execution_status, reason = classify_crash(stderr_text, exit_code=1)
    assert execution_status == ExecutionStatus.UNAVAILABLE
    assert execution_status != ExecutionStatus.FAILED  # motivo reconhecido, não um crash genérico
    assert reason == "unknown_or_unresolvable_profile"


def test_unrecognized_crash_falls_back_to_failed_with_exit_code_preserved():
    execution_status, reason = classify_crash("java.lang.OutOfMemoryError: Java heap space", exit_code=137)
    assert execution_status == ExecutionStatus.FAILED
    assert "137" in reason


# ---------- conformant property wiring (models.py) ----------

def test_conformant_property_true_only_for_completed_and_valid():
    import dataclasses

    from experiment.evaluator.models import ExternalStructuralResult

    valid = ExternalStructuralResult(
        execution_status=ExecutionStatus.COMPLETED, conformance_status=ConformanceStatus.VALID, issues=[],
        validator_name="x", validator_version="1", fhir_version="4.0.1", profile=None, duration_ms=1.0, raw_output={},
    )
    invalid = dataclasses.replace(valid, conformance_status=ConformanceStatus.INVALID)
    unavailable = dataclasses.replace(valid, execution_status=ExecutionStatus.UNAVAILABLE, conformance_status=ConformanceStatus.UNKNOWN)
    assert valid.conformant is True
    assert invalid.conformant is False
    assert unavailable.conformant is False
