# experiment/e2_adaptability/a/scenario_3_enablewhen.py
"""Condition-A style direct-FHIR instructions + extractor for the E2
adaptability baseline (EXPERIMENT_PROTOCOL.md §6.2) — mirrors
experiment/executor/questionnaire_specs.py's own hand-written,
per-questionnaire pattern (hardcoded instructions text + hardcoded
extraction function). Independent of the real questionnaire_specs.py —
never imported by, or imports from, E1's actual harness.

Scenario 3 — enableWhen-equivalent (diagnosis conditional on cough) hand-coded.
"""
from typing import Any, Dict, List

from experiment.metrics.elements import CandidateElement
from experiment.metrics.normalization import ElementType


DIRECT_FHIR_INSTRUCTIONS = """\
Produza um Bundle FHIR R4 (resourceType "Bundle", type "collection") contendo
até dois recursos Observation, um por achado mencionado na narrativa.
Cada Observation: code.text (um destes textos exatos: "Presença de tosse",
"Diagnóstico respiratório primário"), status "final", e valueBoolean (para
tosse) ou valueCodeableConcept.coding[0] {system:
"http://fhir-chat-orca.dev/fhir/CodeSystem/e2-diagnosis", code, display}
(para o diagnóstico, um destes códigos: asthma, bronchitis, pneumonia).
IMPORTANTE: só inclua o diagnóstico respiratório primário se a narrativa
também mencionar presença de tosse — caso contrário, omita esse
Observation."""


def extract_candidate_elements(bundle: Dict[str, Any]) -> List[CandidateElement]:
    elements: List[CandidateElement] = []
    cough_present = False
    diagnosis_entry = None
    for entry in bundle.get("entry", []):
        r = entry["resource"]
        if r.get("resourceType") != "Observation":
            continue
        code_text = (r.get("code") or {}).get("text")
        if code_text == "Presença de tosse" and "valueBoolean" in r:
            cough_present = r["valueBoolean"]
            elements.append(CandidateElement("cough-present-value", ElementType.BOOLEAN, cough_present))
        elif code_text == "Diagnóstico respiratório primário" and r.get("valueCodeableConcept"):
            diagnosis_entry = r
    # enableWhen-equivalent enforcement — condition A has no declarative
    # mechanism for this, so it is enforced HERE, in hand-written code.
    if diagnosis_entry is not None and cough_present:
        cc = diagnosis_entry["valueCodeableConcept"]
        coding = (cc.get("coding") or [{}])[0]
        elements.append(CandidateElement("primary-diagnosis-value", ElementType.CODING, {
            "system": coding.get("system"), "code": coding.get("code"),
        }))
    return elements
