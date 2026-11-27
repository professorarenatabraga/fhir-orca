import pytest

from experiment.evaluator.combined import evaluator_coverage, to_accepted_boolean, to_output_outcome_dimensions
from experiment.evaluator.models import ConformanceStatus, ExecutionStatus, ExternalStructuralResult, ExternalTerminologyResult


def _structural(execution_status, conformance_status):
    return ExternalStructuralResult(
        execution_status=execution_status, conformance_status=conformance_status, issues=[],
        validator_name="x", validator_version="1", fhir_version="4.0.1", profile=None, duration_ms=1.0, raw_output={},
    )


def _terminology(execution_status, conformance_status):
    return ExternalTerminologyResult(
        execution_status=execution_status, conformance_status=conformance_status, value_set="vs", system=None,
        code=None, submitted_display=None, recommended_display=None, evaluator_name="x", evaluator_version="1",
        issues=[], raw_output={},
    )


@pytest.mark.parametrize("execution_status,conformance_status,expected", [
    (ExecutionStatus.COMPLETED, ConformanceStatus.VALID, True),
    (ExecutionStatus.COMPLETED, ConformanceStatus.INVALID, False),
    (ExecutionStatus.UNAVAILABLE, ConformanceStatus.UNKNOWN, False),  # nunca vira 'aceito' por omissão
    (ExecutionStatus.FAILED, ConformanceStatus.UNKNOWN, False),
])
def test_to_accepted_boolean_is_conservative(execution_status, conformance_status, expected):
    assert to_accepted_boolean(_structural(execution_status, conformance_status)) is expected


def test_to_output_outcome_dimensions_combines_both_axes():
    structural = _structural(ExecutionStatus.COMPLETED, ConformanceStatus.VALID)
    terminology = _terminology(ExecutionStatus.COMPLETED, ConformanceStatus.INVALID)
    struct_ok, term_ok = to_output_outcome_dimensions(structural, terminology)
    assert struct_ok is True
    assert term_ok is False  # as duas dimensões continuam independentes, nunca colapsadas cedo demais


def test_to_output_outcome_dimensions_refuses_missing_terminology_evaluation():
    structural = _structural(ExecutionStatus.COMPLETED, ConformanceStatus.VALID)
    with pytest.raises(ValueError, match="terminológic"):
        to_output_outcome_dimensions(structural, None)


def test_evaluator_coverage_tracks_execution_status_only():
    results = [
        _structural(ExecutionStatus.COMPLETED, ConformanceStatus.VALID),
        _structural(ExecutionStatus.COMPLETED, ConformanceStatus.INVALID),  # completou, mesmo que inválido
        _structural(ExecutionStatus.UNAVAILABLE, ConformanceStatus.UNKNOWN),
        _structural(ExecutionStatus.FAILED, ConformanceStatus.UNKNOWN),
    ]
    assert evaluator_coverage(results) == pytest.approx(0.5)  # 2 de 4 completaram


def test_evaluator_coverage_empty_raises():
    with pytest.raises(ValueError):
        evaluator_coverage([])
