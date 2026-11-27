# experiment/executor/questionnaire_specs.py
"""
Everything that's QUESTIONNAIRE-SPECIFIC in the executor, in one place:
- the target-resource description text for Condition A's direct-FHIR prompt
  (EXPERIMENT_PROTOCOL.md §5.1: "Given the target FHIR profile/schema
  description ... matching FHIR-GPT-class practice");
- the Bundle -> CandidateElement extractor used to score ALL THREE
  conditions identically (element_id conventions match
  experiment/development_dataset/*/case-*/ground_truth.json exactly, so
  ground truth and candidates are directly comparable via
  experiment/metrics/clinical_f1.score_case with no translation layer).

Scoring reads the OUTPUT BUNDLE for every condition, including B/C — not
their internal SessionState.filled — specifically so Condition A (which has
no SessionState at all) is scored by the exact same method as B/C, never a
methodologically different one.
"""
from typing import Any, Callable, Dict, List

from experiment.metrics.elements import CandidateElement
from experiment.metrics.normalization import ElementType


def _patient(bundle: Dict[str, Any]) -> Dict[str, Any]:
    return next((e["resource"] for e in bundle.get("entry", []) if e["resource"].get("resourceType") == "Patient"), {})


def _observations_by_code_text(bundle: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    out = {}
    for e in bundle.get("entry", []):
        r = e["resource"]
        if r.get("resourceType") == "Observation":
            code_text = (r.get("code") or {}).get("text")
            if code_text:
                out[code_text] = r
    return out


def _extract_q1(bundle: Dict[str, Any]) -> List[CandidateElement]:
    elements: List[CandidateElement] = []
    patient = _patient(bundle)
    if patient.get("name"):
        text = patient["name"][0].get("text")
        if text:
            elements.append(CandidateElement("patient-name", ElementType.TEXT, text))
    if patient.get("birthDate"):
        elements.append(CandidateElement("patient-birthdate", ElementType.DATE, patient["birthDate"]))
    if patient.get("gender"):
        elements.append(CandidateElement("patient-gender", ElementType.TEXT, patient["gender"]))

    obs = _observations_by_code_text(bundle)
    boolean_map = {
        "Uso de tabaco": "tobacco-use",
        "Uso de álcool": "alcohol-use",
        "Lesão bucal persistente": "oral-lesion-present",
        "Histórico familiar de câncer de boca": "family-history-oral-cancer",
    }
    numeric_map = {
        "Tempo de tabagismo (anos)": "tobacco-years",
        "Duração da lesão bucal (semanas)": "lesion-duration-weeks",
    }
    for code_text, element_id in boolean_map.items():
        r = obs.get(code_text)
        if r is not None and "valueBoolean" in r:
            elements.append(CandidateElement(element_id, ElementType.BOOLEAN, r["valueBoolean"]))
    for code_text, element_id in numeric_map.items():
        r = obs.get(code_text)
        if r is not None and "valueInteger" in r:
            elements.append(CandidateElement(element_id, ElementType.NUMERIC, r["valueInteger"]))
    return elements


def _extract_q2(bundle: Dict[str, Any]) -> List[CandidateElement]:
    elements: List[CandidateElement] = []
    patient = _patient(bundle)
    if patient.get("name"):
        text = patient["name"][0].get("text")
        if text:
            elements.append(CandidateElement("patient-name", ElementType.TEXT, text))
    if patient.get("birthDate"):
        elements.append(CandidateElement("patient-birthdate", ElementType.DATE, patient["birthDate"]))

    obs = _observations_by_code_text(bundle)
    quantity_map = {
        "Pressão arterial sistólica": "bp-value",
        "Frequência cardíaca": "hr-value",
        "Temperatura corporal": "temp-value",
    }
    for code_text, element_id in quantity_map.items():
        r = obs.get(code_text)
        vq = (r or {}).get("valueQuantity")
        if isinstance(vq, dict) and "value" in vq:
            elements.append(CandidateElement(element_id, ElementType.QUANTITY, {"value": vq["value"], "unit": vq.get("unit")}))
    return elements


def _extract_q3(bundle: Dict[str, Any]) -> List[CandidateElement]:
    elements: List[CandidateElement] = []
    meds = [e["resource"] for e in bundle.get("entry", []) if e["resource"].get("resourceType") == "MedicationStatement"]
    for i, m in enumerate(meds):
        if "status" in m:
            elements.append(CandidateElement(f"med-status[{i}]", ElementType.TEXT, m["status"]))
        cc = m.get("medicationCodeableConcept")
        if isinstance(cc, dict) and cc.get("coding"):
            coding = cc["coding"][0]
            elements.append(CandidateElement(f"med-name[{i}]", ElementType.CODING, {
                "system": coding.get("system"), "code": coding.get("code"),
            }))
        dosage = m.get("dosage") or []
        if dosage and isinstance(dosage[0], dict) and dosage[0].get("doseAndRate"):
            dq = dosage[0]["doseAndRate"][0].get("doseQuantity") or {}
            if "value" in dq:
                elements.append(CandidateElement(f"med-dose-value[{i}]", ElementType.NUMERIC, dq["value"]))
            if "unit" in dq:
                elements.append(CandidateElement(f"med-dose-unit[{i}]", ElementType.TEXT, dq["unit"]))
        period = m.get("effectivePeriod") or {}
        if "start" in period:
            elements.append(CandidateElement(f"med-start[{i}]", ElementType.DATE, period["start"]))
        if "end" in period:
            elements.append(CandidateElement(f"med-end[{i}]", ElementType.DATE, period["end"]))
    return elements


_Q1_DIRECT_FHIR_INSTRUCTIONS = """\
Produza um Bundle FHIR R4 (resourceType "Bundle", type "collection") contendo
EXATAMENTE um recurso Patient e até seis recursos Observation, um por fator de
risco mencionado na narrativa. Patient: name[0].text, birthDate (YYYY-MM-DD),
gender (male|female|other|unknown). Cada Observation mencionada:
code.text (um destes textos exatos: "Uso de tabaco", "Tempo de tabagismo (anos)",
"Uso de álcool", "Lesão bucal persistente", "Duração da lesão bucal (semanas)",
"Histórico familiar de câncer de boca"), status "final", e valueBoolean (para os
quatro primeiros) ou valueInteger (para os dois de tempo/duração)."""

_Q2_DIRECT_FHIR_INSTRUCTIONS = """\
Produza um Bundle FHIR R4 (resourceType "Bundle", type "collection") contendo
EXATAMENTE um recurso Patient e até três recursos Observation. Patient:
name[0].text, birthDate (YYYY-MM-DD). Cada Observation mencionada: code.text
(um destes textos exatos: "Pressão arterial sistólica", "Frequência cardíaca",
"Temperatura corporal"), status "final", valueQuantity {value, unit} (mmHg,
/min, Cel respectivamente)."""

_Q3_DIRECT_FHIR_INSTRUCTIONS = """\
Produza um Bundle FHIR R4 (resourceType "Bundle", type "collection") contendo
UM recurso MedicationStatement por medicamento mencionado na narrativa (zero,
um, ou vários — nunca invente um medicamento não mencionado). Cada
MedicationStatement: status (code: active|completed|stopped),
medicationCodeableConcept.coding[0] {system: "http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications",
code, display}, dosage[0].doseAndRate[0].doseQuantity {value, unit},
effectivePeriod {start (YYYY-MM-DD), end se mencionado}, subject.reference
(copie literalmente o valor fornecido abaixo)."""


class QuestionnaireSpec:
    def __init__(self, questionnaire_id: str, direct_fhir_instructions: str,
                 extract_candidate_elements: Callable[[Dict[str, Any]], List[CandidateElement]]):
        self.questionnaire_id = questionnaire_id
        self.direct_fhir_instructions = direct_fhir_instructions
        self.extract_candidate_elements = extract_candidate_elements


QUESTIONNAIRE_SPECS: Dict[str, QuestionnaireSpec] = {
    "q1": QuestionnaireSpec("q1", _Q1_DIRECT_FHIR_INSTRUCTIONS, _extract_q1),
    "q2": QuestionnaireSpec("q2", _Q2_DIRECT_FHIR_INSTRUCTIONS, _extract_q2),
    "q3": QuestionnaireSpec("q3", _Q3_DIRECT_FHIR_INSTRUCTIONS, _extract_q3),
}
