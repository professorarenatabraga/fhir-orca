# experiment/e2_adaptability/a/scenario_5_profile_swap.py
"""Condition-A style direct-FHIR instructions + extractor for the E2
adaptability baseline (EXPERIMENT_PROTOCOL.md §6.2) — mirrors
experiment/executor/questionnaire_specs.py's own hand-written,
per-questionnaire pattern (hardcoded instructions text + hardcoded
extraction function). Independent of the real questionnaire_specs.py —
never imported by, or imports from, E1's actual harness.

Scenario 5 — profile/target-type swap (diagnosis: Observation -> MedicationStatement).
"""
from typing import Any, Dict, List

from experiment.metrics.elements import CandidateElement
from experiment.metrics.normalization import ElementType


DIRECT_FHIR_INSTRUCTIONS = """\
Produza um Bundle FHIR R4 (resourceType "Bundle", type "collection") contendo
até dois recursos: um Observation ("Presença de tosse": code.text, status
"final", valueBoolean) e, se um diagnóstico for mencionado, UM
MedicationStatement (não mais um Observation) representando o diagnóstico
primário: status "active", medicationCodeableConcept.coding[0] {system:
"http://fhir-chat-orca.dev/fhir/CodeSystem/e2-diagnosis", code, display},
um destes códigos: asthma, bronchitis, pneumonia."""


def extract_candidate_elements(bundle: Dict[str, Any]) -> List[CandidateElement]:
    elements: List[CandidateElement] = []
    for entry in bundle.get("entry", []):
        r = entry["resource"]
        if r.get("resourceType") == "Observation":
            code_text = (r.get("code") or {}).get("text")
            if code_text == "Presença de tosse" and "valueBoolean" in r:
                elements.append(CandidateElement("cough-present-value", ElementType.BOOLEAN, r["valueBoolean"]))
        elif r.get("resourceType") == "MedicationStatement" and r.get("medicationCodeableConcept"):
            cc = r["medicationCodeableConcept"]
            coding = (cc.get("coding") or [{}])[0]
            elements.append(CandidateElement("primary-diagnosis-value", ElementType.CODING, {
                "system": coding.get("system"), "code": coding.get("code"),
            }))
    return elements
