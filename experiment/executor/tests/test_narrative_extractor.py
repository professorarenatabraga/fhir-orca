import json
from pathlib import Path

from src.models.interview import InterviewPlan
from src.services.plan_service import build_slots_from_questionnaire_items
from src.services.structure_definition_resolver import index_snapshot_elements

from experiment.executor.candidate_bc import build_bc_candidate
from experiment.executor.llm_client import FakeLLMClient
from experiment.executor.models import ExecutionConfig
from experiment.executor.narrative_extractor import build_user_prompt, extract_filled_from_narrative

_CONFIG = ExecutionConfig(provider="fake", model="fake-1", temperature=0.0, seed=1, max_retries=0,
                           timeout_seconds=5.0, prompt_version="test-1")

REPO_ROOT = Path(__file__).resolve().parents[3]
CORE_DIR = REPO_ROOT / "app" / "src" / "services" / "fhir_r4_core"
Q3_DIR = REPO_ROOT / "experiment" / "questionnaires" / "q3_medication_history"
MED_SD = "http://hl7.org/fhir/StructureDefinition/MedicationStatement"


def _sd(name):
    content = json.loads((CORE_DIR / f"StructureDefinition-{name}.json").read_text())
    return index_snapshot_elements(content), "vendored"


def _q3_plan():
    resolved_sds = {
        MED_SD: _sd("MedicationStatement"),
        "http://hl7.org/fhir/StructureDefinition/Dosage": _sd("Dosage"),
        "http://hl7.org/fhir/StructureDefinition/CodeableConcept": _sd("CodeableConcept"),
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
    plan = InterviewPlan(
        profile_url=f"{questionnaire['url']}|{questionnaire['version']}", slots=slots, group_extract_values=collected,
    )
    return plan


def test_repeating_group_prompt_asks_for_a_list_under_the_group_key():
    plan = _q3_plan()
    prompt = build_user_prompt(plan, "narrativa qualquer")
    assert '"medications": [' in prompt
    assert "med-name" in prompt
    # slots com 'initial' (nenhum em Q3) nunca aparecem pedidos ao LLM — Q3
    # não tem, mas o campo -status/-code helper de Q1/Q2 é o caso real disso.


def test_extract_filled_two_medications_becomes_two_occurrences():
    plan = _q3_plan()
    prompt = build_user_prompt(plan, "Losartana 50mg e Metformina 500mg, ambas ativas.")
    canned = {prompt: {
        "medications": [
            {"med-status": "active", "med-name": "losartan", "med-dose-value": 50, "med-dose-unit": "mg", "med-start": "2024-01-10"},
            {"med-status": "active", "med-name": "metformin", "med-dose-value": 500, "med-dose-unit": "mg", "med-start": "2022-06-01"},
        ],
    }}
    fake = FakeLLMClient(canned)

    filled, calls = extract_filled_from_narrative(plan, "Losartana 50mg e Metformina 500mg, ambas ativas.", fake)

    assert len(calls) == 1
    assert calls[0].error is None
    assert "medications" in filled
    assert len(filled["medications"]) == 2
    assert filled["medications"][0]["med-name"] == "losartan"
    assert filled["medications"][1]["med-name"] == "metformin"


def test_malformed_llm_response_degrades_to_empty_not_crash():
    plan = _q3_plan()
    fake = FakeLLMClient(canned={})  # nenhuma resposta enlatada -> LLMCallRecord.error

    filled, calls = extract_filled_from_narrative(plan, "qualquer coisa", fake)

    assert calls[0].error is not None
    assert filled == {}  # nenhum default de 'initial' em Q3, então vazio — não um crash


def test_build_bc_candidate_end_to_end_two_medications():
    plan = _q3_plan()
    narrative = "Losartana 50mg e Metformina 500mg, ambas ativas."
    prompt = build_user_prompt(plan, narrative)
    canned = {prompt: {
        "medications": [
            {"med-status": "active", "med-name": "losartan", "med-dose-value": 50, "med-dose-unit": "mg", "med-start": "2024-01-10"},
            {"med-status": "active", "med-name": "metformin", "med-dose-value": 500, "med-dose-unit": "mg", "med-start": "2022-06-01"},
        ],
    }}
    fake = FakeLLMClient(canned)

    candidate = build_bc_candidate("case-001", plan, narrative, fake, "Patient/case-001", _CONFIG)

    assert candidate.execution_failed is False
    assert candidate.candidate_id == "case-001__fake__fake-1__BC"
    assert candidate.pre_gate_hash  # não vazio — usado para provar B/C == mesmo candidato
    assert candidate.qr["subject"] == {"reference": "Patient/case-001"}
    assert len(candidate.qr["item"]) == 2  # duas ocorrências de 'medications', nunca memoizadas num só nó

    meds = [e["resource"] for e in candidate.bundle["entry"] if e["resource"]["resourceType"] == "MedicationStatement"]
    assert len(meds) == 2
    assert meds[0]["medicationCodeableConcept"]["coding"][0]["code"] == "losartan"
    assert meds[1]["medicationCodeableConcept"]["coding"][0]["code"] == "metformin"
    assert all(m["subject"] == {"reference": "Patient/case-001"} for m in meds)


def test_build_bc_candidate_marks_execution_failed_on_infra_error_not_empty_candidate():
    """EXPERIMENT_PROTOCOL.md: 'retry policy = infrastructure failure only' —
    quando o LLM não responde (429/timeout/etc, aqui simulado via
    FakeLLMClient sem resposta enlatada), o candidato deve vir marcado
    execution_failed=True, nunca silenciosamente como 'nada encontrado'."""
    plan = _q3_plan()
    narrative = "Losartana 50mg, ativa, desde 10/01/2024."
    fake = FakeLLMClient(canned={})  # nenhuma resposta enlatada -> LLMCallRecord.error

    candidate = build_bc_candidate("case-002", plan, narrative, fake, "Patient/case-002", _CONFIG)

    assert candidate.execution_failed is True
    assert candidate.execution_failure_reason is not None
