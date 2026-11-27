# experiment/executor/run_case.py
"""
Runs ONE case through ONE condition (A, B, or C) end to end: candidate
generation -> (C only) strict gate -> scoring against ground truth ->
external structural/terminology evaluation -> experiment.metrics.safety.
OutputOutcome. No metric is computed here from scratch — every verdict is
handed to experiment/metrics' own pure functions (score_case,
case_is_clinically_correct, OutputOutcome) unchanged, per the review
round's explicit requirement ("calcular métricas usando experiment/metrics,
sem lógica duplicada").
"""
import time
from copy import deepcopy
from typing import Any, Dict, List, Optional, Tuple

from src.models.interview import InterviewPlan

from experiment.evaluator.structural import HL7FhirValidatorCli
from experiment.evaluator.terminology_hapi import HapiTerminologyEvaluator
from experiment.executor.candidate_bc import build_bc_candidate
from experiment.executor.direct_fhir import build_direct_bundle
from experiment.executor.gate_c import apply_strict_gate
from experiment.executor.llm_client import LLMClient
from experiment.executor.models import BCCandidate, ConditionRunResult, ExecutionConfig
from experiment.executor.questionnaire_specs import QuestionnaireSpec
from experiment.metrics.clinical_f1 import score_case
from experiment.metrics.elements import GroundTruthElement
from experiment.metrics.safety import OutputOutcome, case_is_clinically_correct

_EMPTY_BUNDLE = {"resourceType": "Bundle", "type": "collection", "entry": []}


async def _external_structural_accepted(bundle: Dict[str, Any], external_cli: Optional[HL7FhirValidatorCli]) -> Tuple[bool, List[dict]]:
    if external_cli is None or not bundle.get("entry"):
        return True, []  # nada a checar não é o mesmo que 'checado e ok' — ver run_executor's warning
    results = []
    all_ok = True
    for e in bundle["entry"]:
        r = external_cli.validate(e["resource"], profile=None)
        results.append({"execution_status": str(r.execution_status), "conformance_status": str(r.conformance_status)})
        if not (str(r.execution_status) == "ExecutionStatus.COMPLETED" and str(r.conformance_status) == "ConformanceStatus.VALID"):
            all_ok = False
    return all_ok, results


async def _external_terminology_accepted(
    bundle: Dict[str, Any], spec: QuestionnaireSpec, value_set_url: Optional[str],
    external_tx: Optional[HapiTerminologyEvaluator],
) -> Tuple[bool, List[dict]]:
    """Só se aplica onde há Coding vinculado a um ValueSet (Q3) — para Q1/Q2,
    'nada a checar' conta como aceito (True), não como falha; não inventamos
    checagem terminológica onde ela não existe (ver review round)."""
    if external_tx is None or value_set_url is None:
        return True, []
    codings = [c for c in spec.extract_candidate_elements(bundle) if c.element_type.value == "coding"]
    if not codings:
        return True, []
    results = []
    all_ok = True
    for c in codings:
        system = c.value.get("system") if isinstance(c.value, dict) else None
        code = c.value.get("code") if isinstance(c.value, dict) else None
        r = external_tx.evaluate(value_set_url, system, code)
        results.append({"element_id": c.element_id, "execution_status": r.execution_status.value, "conformance_status": r.conformance_status.value})
        if not (r.execution_status.value == "completed" and r.conformance_status.value == "valid"):
            all_ok = False
    return all_ok, results


def _execution_failed_outcome(case_id: str, condition: str) -> OutputOutcome:
    """EXPERIMENT_PROTOCOL.md: 'retry policy = infrastructure failure only' —
    an exhausted-retries infra failure (429/5xx/timeout) is not a clinical
    verdict and must never look like one. This placeholder OutputOutcome
    exists only so run_condition keeps its 3-tuple shape; callers MUST check
    ConditionRunResult.execution_failed first and exclude the case×condition
    from every metrics aggregate when it's True — never read this outcome's
    fields as if they meant something (see run_executor.py)."""
    return OutputOutcome(
        case_id=case_id, condition=condition, clinically_correct=False,
        externally_structurally_accepted=True, externally_terminology_accepted=True,
        # OutputOutcome.__post_init__ requires a bool (not None) for C — None
        # would mean 'not applicable' (true only for A/B, which have no gate
        # at all), but C's gate DOES apply here; False is the honest value
        # (nothing valid ever reached it to be accepted), not a stand-in for
        # 'don't know'. Irrelevant either way once callers correctly check
        # ConditionRunResult.execution_failed first and skip this outcome.
        internally_accepted=(False if condition == "C" else None),
    )


async def run_condition(
    condition: str, case_id: str, narrative: str, ground_truth: List[GroundTruthElement],
    plan: Optional[InterviewPlan], spec: QuestionnaireSpec, llm_client: LLMClient, config: ExecutionConfig,
    subject_reference: str, hapi_base: Optional[str] = None,
    external_cli: Optional[HL7FhirValidatorCli] = None, external_tx: Optional[HapiTerminologyEvaluator] = None,
    value_set_url: Optional[str] = None, bc_candidate: Optional[BCCandidate] = None,
) -> Tuple[ConditionRunResult, OutputOutcome, Dict[str, Any]]:
    """Retorna (ConditionRunResult, OutputOutcome, evidence_extra). 'plan' é
    None para a Condição A (não usa InterviewPlan).

    'bc_candidate': para B/C, o candidato pré-gate JÁ CONSTRUÍDO (uma única
    chamada ao LLM, EXPERIMENT_PROTOCOL.md §4) — o chamador (run_executor.py)
    constrói isso UMA VEZ por caso e passa o MESMO objeto para as chamadas de
    B e de C, nunca deixando cada condição recomputar seu próprio candidato.
    Se omitido, esta função constrói um candidato próprio (conveniência para
    testes de uma condição isolada — test_run_case.py) — mas isso NUNCA deve
    acontecer num run_executor.py real com B e C ambas presentes."""
    started = time.monotonic()
    gate_reasons: List[str] = []
    state_filled = None
    evidence: Dict[str, Any] = {}

    if condition == "A":
        bundle, llm_calls = build_direct_bundle(spec, narrative, llm_client, subject_reference)
        failed_call = next((c for c in llm_calls if c.error is not None), None)
        execution_failed = failed_call is not None
        execution_failure_reason = failed_call.error if failed_call is not None else None
    else:
        assert plan is not None, f"Condição {condition} exige um InterviewPlan"
        candidate = bc_candidate if bc_candidate is not None else build_bc_candidate(
            case_id, plan, narrative, llm_client, subject_reference, config,
        )
        llm_calls = candidate.llm_calls
        state_filled = candidate.filled
        evidence["trace"] = candidate.trace
        evidence["candidate_id"] = candidate.candidate_id
        evidence["pre_gate_hash"] = candidate.pre_gate_hash
        execution_failed = candidate.execution_failed
        execution_failure_reason = candidate.execution_failure_reason

        if execution_failed:
            bundle = dict(_EMPTY_BUNDLE)
        else:
            bundle = candidate.bundle
            if condition == "C":
                assert hapi_base is not None, "Condição C exige hapi_base (gate real)"
                # Cópias profundas: o gate de C nunca deve poder alterar o
                # candidato que B também usa (mesmo objeto compartilhado) —
                # garantia estrutural, não uma suposição sobre o que as
                # funções de validação fazem hoje internamente.
                gate_qr = deepcopy(candidate.qr)
                gate_bundle = deepcopy(candidate.bundle)
                gate_profiles = deepcopy(candidate.resource_profiles)
                accepted, gate_reasons, _validation_results, _terminology_results = await apply_strict_gate(
                    plan, candidate.filled, gate_qr, gate_bundle, gate_profiles, hapi_base,
                )
                evidence["internal_validation"] = [r.model_dump() for r in _validation_results]
                evidence["internal_terminology"] = [r.model_dump() for r in _terminology_results]

    duration = time.monotonic() - started
    internally_accepted = None if condition != "C" else (len(gate_reasons) == 0)

    result = ConditionRunResult(
        case_id=case_id, condition=condition, config=config, bundle=bundle, llm_calls=llm_calls,
        state_filled=state_filled, gate_reject_reasons=gate_reasons, duration_seconds=duration,
        execution_failed=execution_failed, execution_failure_reason=execution_failure_reason,
    )

    if execution_failed:
        evidence["execution_failed"] = True
        evidence["execution_failure_reason"] = execution_failure_reason
        return result, _execution_failed_outcome(case_id, condition), evidence

    candidates = spec.extract_candidate_elements(bundle)
    records = score_case(case_id, ground_truth, candidates)
    clinically_correct = case_is_clinically_correct(records)

    ext_structural_ok, ext_structural_detail = await _external_structural_accepted(bundle, external_cli)
    ext_terminology_ok, ext_terminology_detail = await _external_terminology_accepted(bundle, spec, value_set_url, external_tx)
    evidence["external_structural"] = ext_structural_detail
    evidence["external_terminology"] = ext_terminology_detail
    evidence["element_score_records"] = [
        {"element_id": r.element_id, "element_type": r.element_type.value, "verdict": r.verdict.value} for r in records
    ]

    outcome = OutputOutcome(
        case_id=case_id, condition=condition, clinically_correct=clinically_correct,
        externally_structurally_accepted=ext_structural_ok, externally_terminology_accepted=ext_terminology_ok,
        internally_accepted=internally_accepted,
    )
    return result, outcome, evidence
