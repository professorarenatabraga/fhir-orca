from src.agents.orchestrator_agent import OrchestratorAgent
from src.models.interview import EnableWhenCondition, InterviewPlan, SessionState, SlotSpec


def _plan():
    slot_a = SlotSpec(slot_id="A", fhir_path="A", type="string", label="A", required=True)
    slot_b = SlotSpec(
        slot_id="B", fhir_path="B", type="string", label="B", required=True,
        enable_when=[EnableWhenCondition(question="A", operator="=", answer="yes")],
    )
    slot_c = SlotSpec(slot_id="C", fhir_path="C", type="string", label="C", required=True)
    return InterviewPlan(profile_url="http://example.org/x", slots=[slot_a, slot_b, slot_c])


def _state(**filled):
    plan = _plan()
    return SessionState(session_id="s1", profile_url=plan.profile_url, filled=filled)


def test_b_skipped_until_gate_answered():
    plan = _plan()
    orch = OrchestratorAgent(plan)
    state = _state()
    nxt = orch.next_pending_slot(state)
    assert nxt.slot_id == "A"


def test_b_becomes_eligible_once_gate_matches():
    plan = _plan()
    orch = OrchestratorAgent(plan)
    state = _state(A="yes")
    nxt = orch.next_pending_slot(state)
    assert nxt.slot_id == "B"


def test_b_permanently_skipped_and_completion_gate_ignores_it():
    plan = _plan()
    orch = OrchestratorAgent(plan)
    state = _state(A="no", C="anything")

    nxt = orch.next_pending_slot(state)
    assert nxt is None  # B nunca entra em filled, mas não bloqueia a conclusão

    # Regressão do bug de 'pending': B nunca sai de state.pending, mas
    # is_complete() não depende de 'pending' — deve considerar a entrevista
    # completa mesmo com B ausente de filled.
    assert orch.is_complete(state) is True


def test_ordered_operators():
    slot_a = SlotSpec(slot_id="age", fhir_path="age", type="integer", label="age", required=True)
    slot_b = SlotSpec(
        slot_id="senior-flag", fhir_path="senior-flag", type="string", label="senior", required=True,
        enable_when=[EnableWhenCondition(question="age", operator=">=", answer=65)],
    )
    plan = InterviewPlan(profile_url="http://example.org/x", slots=[slot_a, slot_b])
    orch = OrchestratorAgent(plan)

    state_young = SessionState(session_id="s1", profile_url=plan.profile_url, filled={"age": "40"})
    assert orch.next_pending_slot(state_young) is None  # senior-flag desabilitado

    state_old = SessionState(session_id="s2", profile_url=plan.profile_url, filled={"age": "70"})
    nxt = orch.next_pending_slot(state_old)
    assert nxt.slot_id == "senior-flag"
