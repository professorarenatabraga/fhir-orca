# experiment/e2_adaptability/a/scenario_4_new_obs_type.py
"""Condition-A style direct-FHIR instructions + extractor for the E2
adaptability baseline (EXPERIMENT_PROTOCOL.md §6.2) — mirrors
experiment/executor/questionnaire_specs.py's own hand-written,
per-questionnaire pattern (hardcoded instructions text + hardcoded
extraction function). Independent of the real questionnaire_specs.py —
never imported by, or imports from, E1's actual harness.

Scenario 4 — new Observation type (oxygen-saturation, Quantity) added.
"""
from typing import Any, Dict, List

from experiment.metrics.elements import CandidateElement
from experiment.metrics.normalization import ElementType


DIRECT_FHIR_INSTRUCTIONS = """\
Produza um Bundle FHIR R4 (resourceType "Bundle", type "collection") contendo
até três recursos Observation, um por achado mencionado na narrativa.
Cada Observation: code.text (um destes textos exatos: "Presença de tosse",
"Diagnóstico respiratório primário", "Saturação de oxigênio"), status
"final", e valueBoolean (para tosse), valueCodeableConcept.coding[0] {system:
"http://fhir-chat-orca.dev/fhir/CodeSystem/e2-diagnosis", code, display}
(para o diagnóstico), ou valueQuantity {value, unit: "%"} (para saturação de
oxigênio)."""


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
        elif code_text == "Saturação de oxigênio" and r.get("valueQuantity"):
            vq = r["valueQuantity"]
            elements.append(CandidateElement("oxygen-saturation-value", ElementType.QUANTITY, {
                "value": vq.get("value"), "unit": vq.get("unit"),
            }))
    return elements
