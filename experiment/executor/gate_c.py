# experiment/executor/gate_c.py
"""
Condition C's gate — StructureDefinition compatibility (already baked into
'verified' at plan-compile time) + $validate + $validate-code + strict
SDC-aligned definitionExtract (EXPERIMENT_PROTOCOL.md §5.1). Reuses the
REAL production policy functions
(instance_validation_service.evaluate_validation_policy,
terminology_service.evaluate_terminology_policy) and the REAL
ConversationService._collect_terminology_validations (called unbound, with
a minimal stand-in for 'self' carrying only terminology_service — the same
method finalize_and_submit itself calls, not a reimplementation) — this
module has NO gate logic of its own beyond wiring these together with
'strict' mode, exactly ConversationService.finalize_and_submit's own C-path
(EXPERIMENT_PROTOCOL.md §5.1: C is evaluated in 'strict' mode — see
instance_validation_service.evaluate_validation_policy's own docstring:
"Para avaliação experimental, use sempre 'strict'").
"""
from types import SimpleNamespace
from typing import Any, Dict, List, Tuple

from src.models.interview import InterviewPlan, SessionState
from src.services.conversation_service import ConversationService
from src.services.instance_validation_service import InstanceValidationService, evaluate_validation_policy
from src.services.terminology_service import TerminologyService, evaluate_terminology_policy


async def apply_strict_gate(
    plan: InterviewPlan, filled: Dict[str, Any], qr: Dict[str, Any], bundle: Dict[str, Any],
    resource_profiles: List[Any], hapi_base: str,
) -> Tuple[bool, List[str], List[Any], List[Any]]:
    """Retorna (accepted, reject_reasons, validation_results, terminology_results)."""
    slot_index = {s.slot_id: s for s in plan.slots}
    state = SessionState(session_id="gate", profile_url=plan.profile_url, filled=filled)

    instance_validation_service = InstanceValidationService(hapi_base=hapi_base)
    all_candidate_resources = [qr] + [e["resource"] for e in bundle["entry"]]
    all_profiles = [None] + list(resource_profiles)
    validation_results = [
        await instance_validation_service.validate_resource(resource, profile=profile)
        for resource, profile in zip(all_candidate_resources, all_profiles)
    ]

    # A MESMA função real que ConversationService.finalize_and_submit chama —
    # unbound, com um 'self' mínimo (só precisa de .terminology_service).
    fake_self = SimpleNamespace(terminology_service=TerminologyService(hapi_base=hapi_base))
    terminology_results = await ConversationService._collect_terminology_validations(fake_self, plan, state)

    # PROTOCOL_AMENDMENT_003.md: used_slot_ids precisa desempacotar ocorrências
    # de grupo repetido — a mesma correção aplicada em finalize_and_submit.
    used_slot_ids = {sid for sid in filled if sid in slot_index}
    for key, value in filled.items():
        if key not in slot_index and isinstance(value, list):
            for occurrence in value:
                if isinstance(occurrence, dict):
                    used_slot_ids |= {sid for sid in occurrence if sid in slot_index}

    all_slots_verified = all(
        slot_index[sid].extraction_path.verified
        for sid in used_slot_ids
        if slot_index[sid].extraction_path is not None
    )
    all_sdc_aligned = all(
        slot_index[sid].extraction_semantics == "sdc-definition-extract"
        and not slot_index[sid].sdc_unsupported_features
        for sid in used_slot_ids
    )

    accepted, reasons = evaluate_validation_policy(validation_results, "strict", all_slots_verified, all_sdc_aligned)
    term_accepted, term_reasons = evaluate_terminology_policy(terminology_results, "strict")
    return accepted and term_accepted, reasons + term_reasons, validation_results, terminology_results
