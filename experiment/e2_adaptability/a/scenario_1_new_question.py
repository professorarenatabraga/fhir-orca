# experiment/e2_adaptability/a/scenario_1_new_question.py
"""Condition-A style direct-FHIR instructions + extractor for the E2
adaptability baseline (EXPERIMENT_PROTOCOL.md §6.2) — mirrors
experiment/executor/questionnaire_specs.py's own hand-written,
per-questionnaire pattern (hardcoded instructions text + hardcoded
extraction function). Independent of the real questionnaire_specs.py —
never imported by, or imports from, E1's actual harness.

Scenario 1 — new question (fever-present) added.
"""
from typing import Any, Dict, List

from experiment.metrics.elements import CandidateElement
from experiment.metrics.normalization import ElementType


DIRECT_FHIR_INSTRUCTIONS = """\
Produza um Bundle FHIR R4 (resourceType "Bundle", type "collection") contendo
até três recursos Observation, um por achado mencionado na narrativa.
Cada Observation: code.text (um destes textos exatos: "Presença de tosse",
"Diagnóstico respiratório primário", "Presença de febre"), status "final", e
valueBoolean (para tosse e febre) ou valueCodeableConcept.coding[0] {system:
"http://fhir-chat-orca.dev/fhir/CodeSystem/e2-diagnosis", code, display}
(para o diagnóstico, um destes códigos: asthma, bronchitis, pneumonia)."""


def extract_candidate_elements(bundle: Dict[str, Any]) -> List[CandidateElement]:
    elements: List[CandidateElement] = []
    for entry in bundle.get("entry", []):
        r = entry["resource"]
        if r.get("resourceType") != "Observation":
            continue
        code_text = (r.get("code") or {}).get("text")
        if code_text == "Presença de tosse" and "valueBoolean" in r:
            elements.append(CandidateElement("cough-present-value", ElementType.BOOLEAN, r["valueBoolean"]))
        elif code_text == "Diagnóstico respiratório primário" and r.get("valueCodeableConcept"):
            cc = r["valueCodeableConcept"]
            coding = (cc.get("coding") or [{}])[0]
            elements.append(CandidateElement("primary-diagnosis-value", ElementType.CODING, {
                "system": coding.get("system"), "code": coding.get("code"),
            }))
        elif code_text == "Presença de febre" and "valueBoolean" in r:
            elements.append(CandidateElement("fever-present-value", ElementType.BOOLEAN, r["valueBoolean"]))
    return elements
