# experiment/e2_adaptability/bc/check_scenario.py
"""
Offline "build/test success" check for one B/C scenario directory (E2/H5,
EXPERIMENT_PROTOCOL.md §6.2). Mirrors experiment/questionnaires/
q3_medication_history/run_full_chain_check.py's own offline pattern
(vendored StructureDefinitions, no live Mongo/HAPI needed for structural
compilation) — no LLM call, no live server, per the explicit constraint
this sub-study runs under.

Loads a Questionnaire + ValueSet + hand-crafted QuestionnaireResponse from
one scenario directory, compiles an InterviewPlan via the REAL
PlanService.build_slots_from_questionnaire_items (app/src/, unmodified),
extracts the real Bundle via the REAL ExtractionService (unmodified), and
reports pass/fail — this IS the "build/test success" metric, verified,
not assumed.

Usage:
    python3 -m experiment.e2_adaptability.bc.check_scenario <scenario_dir>
"""
import json
import sys
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "app"))
sys.path.insert(0, str(REPO_ROOT))

from src.services.extraction_service import ExtractionService  # noqa: E402
from src.services.plan_service import build_slots_from_questionnaire_items  # noqa: E402
from src.services.structure_definition_resolver import index_snapshot_elements  # noqa: E402
from src.models.interview import InterviewPlan  # noqa: E402

CORE_DIR = REPO_ROOT / "app" / "src" / "services" / "fhir_r4_core"
OBSERVATION_SD = "http://hl7.org/fhir/StructureDefinition/Observation"
MEDICATION_STATEMENT_SD = "http://hl7.org/fhir/StructureDefinition/MedicationStatement"


def _sd(name: str):
    content = json.loads((CORE_DIR / f"StructureDefinition-{name}.json").read_text())
    return index_snapshot_elements(content), "vendored"


def _resolved_valuesets_from_file(vs_path: Path) -> Dict[str, Tuple[list, str]]:
    """Pre-resolves an inline (self-contained compose.include.concept)
    ValueSet OFFLINE, exactly matching the shape build_slots_from_
    questionnaire_items expects for its 'resolved_valuesets' parameter —
    no live $expand call, since these ValueSets are inline by construction."""
    if not vs_path.exists():
        return {}
    vs = json.loads(vs_path.read_text())
    ref = f"{vs['url']}|{vs['version']}"
    concepts = []
    for inc in vs.get("compose", {}).get("include", []):
        system = inc.get("system")
        for c in inc.get("concept", []):
            concepts.append({"code": c["code"], "display": c.get("display"), "system": system})
    return {ref: (concepts, "local-fallback")}


def check_scenario(scenario_dir: Path) -> Dict[str, Any]:
    q_path = scenario_dir / "Questionnaire-e2-baseline.json"
    if not q_path.exists():
        q_path = scenario_dir.parent / "baseline" / "Questionnaire-e2-baseline.json"  # scenario_2: Q unchanged
    vs_path = scenario_dir / "ValueSet-e2-diagnosis.json"
    if not vs_path.exists():
        vs_path = scenario_dir.parent / "baseline" / "ValueSet-e2-diagnosis.json"
    qr_path = next(scenario_dir.glob("questionnaire_response_*.json"))

    questionnaire = json.loads(q_path.read_text())
    qr = json.loads(qr_path.read_text())
    resolved_valuesets = _resolved_valuesets_from_file(vs_path)
    resolved_sds = {OBSERVATION_SD: _sd("Observation"), MEDICATION_STATEMENT_SD: _sd("MedicationStatement")}

    result: Dict[str, Any] = {"scenario_dir": scenario_dir.name, "build_test_success": False}
    try:
        collected_extract_values = []
        slots = build_slots_from_questionnaire_items(
            questionnaire["item"], resolved_valuesets, resolved_structure_defs=resolved_sds,
            collected_extract_values=collected_extract_values,
        )
        plan = InterviewPlan(
            profile_url=f"{questionnaire['url']}|{questionnaire['version']}", slots=slots,
            group_extract_values=collected_extract_values,
        )
        bundle, trace, _profiles = ExtractionService().extract_bundle(qr, plan, with_trace=True)
        result["n_slots_compiled"] = len(slots)
        result["n_resources_extracted"] = len(bundle.get("entry", []))
        result["resource_types"] = sorted({e["resource"]["resourceType"] for e in bundle.get("entry", [])})
        result["bundle"] = bundle
        result["build_test_success"] = len(bundle.get("entry", [])) > 0
    except Exception as exc:  # noqa: BLE001 - reported explicitly, this IS the failure signal
        result["error"] = f"{type(exc).__name__}: {exc}"
        result["build_test_success"] = False
    return result


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: python3 -m experiment.e2_adaptability.bc.check_scenario <scenario_dir>")
        return 1
    result = check_scenario(Path(sys.argv[1]))
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result["build_test_success"] else 1


if __name__ == "__main__":
    sys.exit(main())
