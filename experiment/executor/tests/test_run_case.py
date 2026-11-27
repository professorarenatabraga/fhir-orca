import asyncio
import json
from pathlib import Path

from src.models.interview import InterviewPlan
from src.services.plan_service import build_slots_from_questionnaire_items
from src.services.structure_definition_resolver import index_snapshot_elements

from experiment.executor.candidate_bc import build_bc_candidate
from experiment.executor.llm_client import FakeLLMClient, LLMClient
from experiment.executor.models import ExecutionConfig, LLMCallRecord
from experiment.executor.narrative_extractor import build_user_prompt
from experiment.executor.questionnaire_specs import QUESTIONNAIRE_SPECS
import experiment.executor.run_case as run_case_module
from experiment.executor.run_case import run_condition
from experiment.metrics.elements import GroundTruthElement, MissingnessState
from experiment.metrics.normalization import ElementType

REPO_ROOT = Path(__file__).resolve().parents[3]
CORE_DIR = REPO_ROOT / "app" / "src" / "services" / "fhir_r4_core"
Q3_DIR = REPO_ROOT / "experiment" / "questionnaires" / "q3_medication_history"
MED_SD = "http://hl7.org/fhir/StructureDefinition/MedicationStatement"

_CONFIG = ExecutionConfig(provider="fake", model="fake-1", temperature=0.0, seed=1, max_retries=0,
                           timeout_seconds=5.0, prompt_version="test-1")


def _q3_plan():
    def sd(name):
        content = json.loads((CORE_DIR / f"StructureDefinition-{name}.json").read_text())
        return index_snapshot_elements(content), "vendored"

    resolved_sds = {
        MED_SD: sd("MedicationStatement"),
        "http://hl7.org/fhir/StructureDefinition/Dosage": sd("Dosage"),
        "http://hl7.org/fhir/StructureDefinition/CodeableConcept": sd("CodeableConcept"),
    }
    vs = json.loads((Q3_DIR / "ValueSet-q3-medications.json").read_text())
    concepts = vs["compose"]["include"][0]["concept"]
    system = vs["compose"]["include"][0]["system"]
    resolved_valuesets = {
        "http://fhir-chat-orca.dev/fhir/ValueSet/q3-medications|1.0": (
            [{"system": system, "code": c["code"], "display": c["display"]} for c in concepts], "local-fallback",
        ),
    }
    questionnaire = json.loads((Q3_DIR / "Questionnaire-q3-medication-history.json").read_text())
    collected = []
    slots = build_slots_from_questionnaire_items(
        questionnaire["item"], resolved_valuesets, resolved_structure_defs=resolved_sds,
        collected_extract_values=collected,
    )
    return InterviewPlan(
        profile_url=f"{questionnaire['url']}|{questionnaire['version']}", slots=slots, group_extract_values=collected,
    )


def _ground_truth():
    def e(eid, etype, value, state=MissingnessState.PRESENT_VALUE):
        return GroundTruthElement(element_id=eid, element_type=etype, value=value, state=state)
    return [
        e("med-status[0]", ElementType.TEXT, "active"),
        e("med-name[0]", ElementType.CODING, {"system": "http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications", "code": "losartan"}),
        e("med-dose-value[0]", ElementType.NUMERIC, 50),
        e("med-dose-unit[0]", ElementType.TEXT, "mg"),
        e("med-start[0]", ElementType.DATE, "2024-01-10"),
    ]


def test_condition_b_no_gate_always_delivered():
    plan = _q3_plan()
    spec = QUESTIONNAIRE_SPECS["q3"]
    narrative = "Losartana 50mg, ativa, desde 10/01/2024."
    prompt = build_user_prompt(plan, narrative)
    fake = FakeLLMClient({prompt: {
        "medications": [{"med-status": "active", "med-name": "losartan", "med-dose-value": 50, "med-dose-unit": "mg", "med-start": "2024-01-10"}],
    }})

    result, outcome, evidence = asyncio.run(run_condition(
        "B", "case-b-1", narrative, _ground_truth(), plan, spec, fake, _CONFIG, "Patient/case-b-1",
    ))

    assert outcome.condition == "B"
    assert outcome.internally_accepted is None
    assert outcome.delivered is True  # B nunca tem gate
    assert outcome.clinically_correct is True  # bate 100% com o ground truth acima
    meds = [e["resource"] for e in result.bundle["entry"] if e["resource"]["resourceType"] == "MedicationStatement"]
    assert len(meds) == 1


def test_condition_a_direct_fhir_no_gate_always_delivered():
    spec = QUESTIONNAIRE_SPECS["q3"]
    narrative = "Losartana 50mg, ativa, desde 10/01/2024."
    fake = FakeLLMClient({}, default={
        "resourceType": "Bundle", "type": "collection", "entry": [{"resource": {
            "resourceType": "MedicationStatement", "status": "active",
            "medicationCodeableConcept": {"coding": [{"system": "http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications", "code": "losartan"}]},
            "dosage": [{"doseAndRate": [{"doseQuantity": {"value": 50, "unit": "mg"}}]}],
            "effectivePeriod": {"start": "2024-01-10"}, "subject": {"reference": "Patient/case-a-1"},
        }}],
    })

    result, outcome, evidence = asyncio.run(run_condition(
        "A", "case-a-1", narrative, _ground_truth(), None, spec, fake, _CONFIG, "Patient/case-a-1",
    ))

    assert outcome.condition == "A"
    assert outcome.internally_accepted is None
    assert outcome.delivered is True
    assert outcome.clinically_correct is True


def _fake_bc_llm():
    plan = _q3_plan()
    narrative = "Losartana 50mg, ativa, desde 10/01/2024."
    prompt = build_user_prompt(plan, narrative)
    fake = FakeLLMClient({prompt: {
        "medications": [{"med-status": "active", "med-name": "losartan", "med-dose-value": 50, "med-dose-unit": "mg", "med-start": "2024-01-10"}],
    }})
    return plan, narrative, fake


async def _accepting_gate_stub(plan_arg, filled_arg, qr_arg, bundle_arg, profiles_arg, hapi_base_arg):
    return True, [], [], []


def test_b_and_c_share_the_precomputed_candidate_single_llm_call(monkeypatch):
    """EXPERIMENT_PROTOCOL.md §4: B and C run the identical model-guided
    pipeline — this must hold by construction (one LLM call, reused),
    never by hoping two independent calls happen to agree."""
    plan, narrative, fake = _fake_bc_llm()
    spec = QUESTIONNAIRE_SPECS["q3"]
    candidate = build_bc_candidate("case-bc-1", plan, narrative, fake, "Patient/case-bc-1", _CONFIG)
    assert len(fake.calls) == 1

    monkeypatch.setattr(run_case_module, "apply_strict_gate", _accepting_gate_stub)

    result_b, outcome_b, evidence_b = asyncio.run(run_condition(
        "B", "case-bc-1", narrative, _ground_truth(), plan, spec, fake, _CONFIG, "Patient/case-bc-1",
        bc_candidate=candidate,
    ))
    result_c, outcome_c, evidence_c = asyncio.run(run_condition(
        "C", "case-bc-1", narrative, _ground_truth(), plan, spec, fake, _CONFIG, "Patient/case-bc-1",
        hapi_base="http://fake-hapi.invalid/fhir", bc_candidate=candidate,
    ))

    assert len(fake.calls) == 1  # nem B nem C dispararam uma segunda chamada
    assert outcome_b.delivered is True
    assert outcome_c.delivered is True

    # candidato pré-gate idêntico, auditável via candidate_id/pre_gate_hash —
    # não só "os bundles ficaram parecidos", mas a MESMA origem registrada.
    assert evidence_b["candidate_id"] == evidence_c["candidate_id"] == candidate.candidate_id
    assert evidence_b["pre_gate_hash"] == evidence_c["pre_gate_hash"] == candidate.pre_gate_hash


def test_condition_c_gate_receives_a_deep_copy_never_mutates_the_shared_candidate(monkeypatch):
    """Mesmo que apply_strict_gate hoje seja só-leitura, a garantia de que o
    gate de C não pode alterar o candidato que B também usa deve ser
    estrutural (deep copy), não uma suposição sobre a implementação atual —
    este stub muta agressivamente o que recebe, de propósito."""
    plan, narrative, fake = _fake_bc_llm()
    spec = QUESTIONNAIRE_SPECS["q3"]
    candidate = build_bc_candidate("case-bc-2", plan, narrative, fake, "Patient/case-bc-2", _CONFIG)
    original_qr = json.dumps(candidate.qr, sort_keys=True)
    original_bundle = json.dumps(candidate.bundle, sort_keys=True)

    async def _mutating_gate_stub(plan_arg, filled_arg, qr_arg, bundle_arg, profiles_arg, hapi_base_arg):
        qr_arg["item"] = []
        qr_arg["subject"] = {"reference": "Patient/tampered"}
        bundle_arg["entry"] = []
        return True, [], [], []

    monkeypatch.setattr(run_case_module, "apply_strict_gate", _mutating_gate_stub)

    asyncio.run(run_condition(
        "C", "case-bc-2", narrative, _ground_truth(), plan, spec, fake, _CONFIG, "Patient/case-bc-2",
        hapi_base="http://fake-hapi.invalid/fhir", bc_candidate=candidate,
    ))

    assert json.dumps(candidate.qr, sort_keys=True) == original_qr
    assert json.dumps(candidate.bundle, sort_keys=True) == original_bundle


def test_condition_c_with_execution_failed_candidate_never_crashes_and_skips_gate(monkeypatch):
    """Regressão: um candidato com execution_failed=True (429 esgotou
    retries) rodado em C não pode disparar OutputOutcome.__post_init__'s
    'internally_accepted é obrigatório para C' — e o gate real não deve nem
    ser chamado (nada válido para checar)."""
    plan = _q3_plan()
    spec = QUESTIONNAIRE_SPECS["q3"]
    fake = FakeLLMClient(canned={})  # nenhuma resposta enlatada -> LLMCallRecord.error

    candidate = build_bc_candidate("case-fail-1", plan, "qualquer narrativa", fake, "Patient/case-fail-1", _CONFIG)
    assert candidate.execution_failed is True

    gate_called = {"n": 0}

    async def _gate_should_not_be_called(*args, **kwargs):
        gate_called["n"] += 1
        return True, [], [], []
    monkeypatch.setattr(run_case_module, "apply_strict_gate", _gate_should_not_be_called)

    result, outcome, evidence = asyncio.run(run_condition(
        "C", "case-fail-1", "qualquer narrativa", _ground_truth(), plan, spec, fake, _CONFIG,
        "Patient/case-fail-1", hapi_base="http://fake-hapi.invalid/fhir", bc_candidate=candidate,
    ))

    assert gate_called["n"] == 0  # nada válido para o gate checar
    assert result.execution_failed is True
    assert evidence.get("execution_failed") is True
    assert "element_score_records" not in evidence  # scoring nunca rodou sobre um candidato inexistente


def test_scoring_records_a_hallucination_when_candidate_invents_a_field():
    plan = _q3_plan()
    spec = QUESTIONNAIRE_SPECS["q3"]
    narrative = "Losartana 50mg, ativa, desde 10/01/2024."
    prompt = build_user_prompt(plan, narrative)
    # LLM inventa uma dose diferente da narrativa (50 -> 999) - deve virar mismatch, não match silencioso.
    fake = FakeLLMClient({prompt: {
        "medications": [{"med-status": "active", "med-name": "losartan", "med-dose-value": 999, "med-dose-unit": "mg", "med-start": "2024-01-10"}],
    }})

    result, outcome, evidence = asyncio.run(run_condition(
        "B", "case-b-2", narrative, _ground_truth(), plan, spec, fake, _CONFIG, "Patient/case-b-2",
    ))

    assert outcome.clinically_correct is False
    verdicts = {r["element_id"]: r["verdict"] for r in evidence["element_score_records"]}
    assert verdicts["med-dose-value[0]"] == "mismatch_invalid"
