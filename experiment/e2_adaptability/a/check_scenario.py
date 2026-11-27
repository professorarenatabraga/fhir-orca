# experiment/e2_adaptability/a/check_scenario.py
"""
Offline "build/test success" check for one Condition-A scenario module
(E2/H5, EXPERIMENT_PROTOCOL.md §6.2). No LLM call: a hand-crafted Bundle
(what an LLM following that scenario's DIRECT_FHIR_INSTRUCTIONS would
plausibly produce) is fed directly into that scenario's
extract_candidate_elements — this checks the hand-written extraction code
itself is correct, exactly the "build/test success" question for
condition A (whose implementation is the instructions text + this
extractor, never a FHIR artifact).

Usage:
    python3 -m experiment.e2_adaptability.a.check_scenario <scenario_module_name>
"""
import importlib
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "app"))
sys.path.insert(0, str(REPO_ROOT))

_BUNDLE = "resourceType"


def _bundle(*resources) -> Dict[str, Any]:
    return {"resourceType": "Bundle", "type": "collection", "entry": [{"resource": r} for r in resources]}


def _obs(text: str, **value) -> Dict[str, Any]:
    return {"resourceType": "Observation", "code": {"text": text}, "status": "final", **value}


HAND_CRAFTED_BUNDLES: Dict[str, Dict[str, Any]] = {
    "baseline": _bundle(
        _obs("Presença de tosse", valueBoolean=True),
        _obs("Diagnóstico respiratório primário", valueCodeableConcept={
            "coding": [{"system": "http://fhir-chat-orca.dev/fhir/CodeSystem/e2-diagnosis", "code": "bronchitis", "display": "Bronquite"}]}),
    ),
    "scenario_1_new_question": _bundle(
        _obs("Presença de tosse", valueBoolean=True),
        _obs("Diagnóstico respiratório primário", valueCodeableConcept={
            "coding": [{"system": "http://fhir-chat-orca.dev/fhir/CodeSystem/e2-diagnosis", "code": "bronchitis", "display": "Bronquite"}]}),
        _obs("Presença de febre", valueBoolean=False),
    ),
    "scenario_2_valueset_swap": _bundle(
        _obs("Presença de tosse", valueBoolean=True),
        _obs("Diagnóstico respiratório primário", valueCodeableConcept={
            "coding": [{"system": "http://fhir-chat-orca.dev/fhir/CodeSystem/e2-diagnosis", "code": "covid19", "display": "COVID-19"}]}),
    ),
    "scenario_3_enablewhen": _bundle(
        # cough NOT present -> diagnosis must be enforced-omitted by the
        # extractor even if a diagnosis Observation is (incorrectly, or by
        # an LLM ignoring the instruction) present in the bundle.
        _obs("Presença de tosse", valueBoolean=False),
        _obs("Diagnóstico respiratório primário", valueCodeableConcept={
            "coding": [{"system": "http://fhir-chat-orca.dev/fhir/CodeSystem/e2-diagnosis", "code": "asthma", "display": "Asma"}]}),
    ),
    "scenario_4_new_obs_type": _bundle(
        _obs("Presença de tosse", valueBoolean=True),
        _obs("Diagnóstico respiratório primário", valueCodeableConcept={
            "coding": [{"system": "http://fhir-chat-orca.dev/fhir/CodeSystem/e2-diagnosis", "code": "bronchitis", "display": "Bronquite"}]}),
        _obs("Saturação de oxigênio", valueQuantity={"value": 95.5, "unit": "%"}),
    ),
    "scenario_5_profile_swap": _bundle(
        _obs("Presença de tosse", valueBoolean=True),
        {"resourceType": "MedicationStatement", "status": "active", "medicationCodeableConcept": {
            "coding": [{"system": "http://fhir-chat-orca.dev/fhir/CodeSystem/e2-diagnosis", "code": "bronchitis", "display": "Bronquite"}]}},
    ),
}

EXPECTED_ELEMENT_IDS: Dict[str, List[str]] = {
    "baseline": ["cough-present-value", "primary-diagnosis-value"],
    "scenario_1_new_question": ["cough-present-value", "primary-diagnosis-value", "fever-present-value"],
    "scenario_2_valueset_swap": ["cough-present-value", "primary-diagnosis-value"],
    "scenario_3_enablewhen": ["cough-present-value"],  # diagnosis must be SUPPRESSED (cough=False)
    "scenario_4_new_obs_type": ["cough-present-value", "primary-diagnosis-value", "oxygen-saturation-value"],
    "scenario_5_profile_swap": ["cough-present-value", "primary-diagnosis-value"],
}


def check_scenario(name: str) -> Dict[str, Any]:
    result: Dict[str, Any] = {"scenario": name, "build_test_success": False}
    try:
        mod = importlib.import_module(f"experiment.e2_adaptability.a.{name}")
        bundle = HAND_CRAFTED_BUNDLES[name]
        elements = mod.extract_candidate_elements(bundle)
        got_ids = sorted(e.element_id for e in elements)
        expected_ids = sorted(EXPECTED_ELEMENT_IDS[name])
        result["got_element_ids"] = got_ids
        result["expected_element_ids"] = expected_ids
        result["build_test_success"] = got_ids == expected_ids
        if not result["build_test_success"]:
            result["error"] = "extracted element_ids did not match expected"
    except Exception as exc:  # noqa: BLE001 - reported explicitly, this IS the failure signal
        result["error"] = f"{type(exc).__name__}: {exc}"
    return result


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: python3 -m experiment.e2_adaptability.a.check_scenario <scenario_module_name>")
        return 1
    result = check_scenario(sys.argv[1])
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result["build_test_success"] else 1


if __name__ == "__main__":
    sys.exit(main())
