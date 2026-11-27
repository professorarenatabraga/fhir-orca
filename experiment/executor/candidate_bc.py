# experiment/executor/candidate_bc.py
"""
Condition B and C's SHARED pre-gate candidate (EXPERIMENT_PROTOCOL.md §4:
"B and C share the identical pre-gate extraction pipeline ... the only
thing C adds is what happens AFTER a candidate is produced"). Calls the
REAL production functions — src.services.questionnaire_response_service.
QuestionnaireResponseBuilder, src.services.extraction_service.
ExtractionService — the same ones ConversationService.finalize_and_submit
itself calls, not a harness reimplementation. The only thing this module
adds is wiring narrative_extractor's LLM-produced SessionState.filled into
them.

build_bc_candidate makes exactly ONE LLM call and returns a BCCandidate —
run_executor.py calls this once per case and hands the SAME object to both
B's and C's run_condition (run_case.py), rather than each condition
recomputing it independently. Two separate calls would only coincidentally
agree (fine in practice for a stable, low-temperature OpenAI call; not
something to rely on for a second provider/family) — this makes "B and C
share the identical candidate" true by construction, and candidate_id/
pre_gate_hash below make that shared origin auditable in the evidence
files instead of merely asserted.
"""
import hashlib
import json
import uuid
from typing import Any, Dict

from src.models.interview import InterviewPlan, SessionState
from src.services.extraction_service import ExtractionService
from src.services.questionnaire_response_service import QuestionnaireResponseBuilder

from experiment.executor.llm_client import LLMClient
from experiment.executor.models import BCCandidate, ExecutionConfig
from experiment.executor.narrative_extractor import extract_filled_from_narrative


def _pre_gate_hash(bundle: Dict[str, Any], qr: Dict[str, Any]) -> str:
    """sha256 over a canonical (sorted-key) serialization of (bundle, qr) —
    the auditable equality check for 'B and C started from the same
    candidate' (test_run_case.py asserts B's and C's BCCandidate.pre_gate_hash
    are equal, computed from a single shared object, not two LLM calls that
    merely happened to agree)."""
    canonical = json.dumps({"bundle": bundle, "qr": qr}, sort_keys=True, default=str, ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def build_bc_candidate(
    case_id: str, plan: InterviewPlan, narrative: str, llm_client: LLMClient, subject_reference: str,
    config: ExecutionConfig,
) -> BCCandidate:
    """'subject_reference' vira QuestionnaireResponse.subject — o contexto que
    PROTOCOL_AMENDMENT_002.md Gap A's definitionExtractValue propaga para
    cada recurso extraído (ex.: MedicationStatement.subject em Q3); no
    executor real este seria o Patient já registrado do caso, não algo o
    LLM inventa.

    execution_failed=True quando a chamada ao LLM esgotou retries por falha
    de infraestrutura (LLMCallRecord.error != None) — EXPERIMENT_PROTOCOL.md:
    'retry policy = infrastructure failure only'. Neste caso 'bundle'/'qr'
    ainda são construídos (com filled={} ou parcial) só para manter o shape,
    mas run_case.py/run_executor.py NUNCA os pontuam como candidato clínico —
    ver ConditionRunResult.execution_failed."""
    filled, llm_calls = extract_filled_from_narrative(plan, narrative, llm_client)
    failed_call = next((c for c in llm_calls if c.error is not None), None)

    state = SessionState(session_id=f"exec-{uuid.uuid4().hex[:8]}", profile_url=plan.profile_url, filled=filled)
    qr = QuestionnaireResponseBuilder().build(state, plan)
    qr["subject"] = {"reference": subject_reference}

    bundle, trace, resource_profiles = ExtractionService().extract_bundle(qr, plan, with_trace=True)
    candidate_id = f"{case_id}__{config.provider}__{config.model}__BC"
    return BCCandidate(
        case_id=case_id, bundle=bundle, trace=trace, resource_profiles=resource_profiles, filled=filled,
        llm_calls=llm_calls, qr=qr, candidate_id=candidate_id, pre_gate_hash=_pre_gate_hash(bundle, qr),
        execution_failed=failed_call is not None,
        execution_failure_reason=failed_call.error if failed_call is not None else None,
    )
