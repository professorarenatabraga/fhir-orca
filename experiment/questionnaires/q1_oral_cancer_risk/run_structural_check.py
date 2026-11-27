"""
Q1 (oral cancer risk) structural-only acceptance check — mirrors
q3_medication_history/run_full_chain_check.py's applicable subset. NO
terminology leg here, deliberately: Q1's Coding-valued fields
(tobacco-use/alcohol-use) use inline answerOption, not answerValueSet — no
ValueSet is bound to them, so there is nothing for internal/external
terminology validators to check (SlotSpec.value_set_url is None for both).
Skipped, not faked.

    Questionnaire + QuestionnaireResponse (development case-001-explicit)
        -> PlanService -> ExtractionService -> Patient
        -> internal structural ($validate, Condition C's own HAPI)
        -> external structural (HL7 FHIR Validator CLI, independent)

Usage:
    HAPI_BASE=http://localhost:9099/fhir \
    VALIDATOR_CLI_JAR=$(python3 -m experiment.evaluator.bootstrap_validator) \
    python3 -m experiment.questionnaires.q1_oral_cancer_risk.run_structural_check
"""
import asyncio
import json
import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "app"))
sys.path.insert(0, str(REPO_ROOT))

from src.models.interview import InterviewPlan  # noqa: E402
from src.services.extraction_service import ExtractionService  # noqa: E402
from src.services.instance_validation_service import InstanceValidationService  # noqa: E402
from src.services.plan_service import build_slots_from_questionnaire_items  # noqa: E402
from src.services.structure_definition_resolver import index_snapshot_elements  # noqa: E402

from experiment.evaluator.structural import HL7FhirValidatorCli, HL7ValidatorConfig  # noqa: E402

HAPI_BASE = os.environ.get("HAPI_BASE", "http://localhost:9099/fhir")
VALIDATOR_CLI_JAR = os.environ.get("VALIDATOR_CLI_JAR")
EVIDENCE_DIR = Path(os.environ.get("Q1_EVIDENCE_DIR", str(Path(__file__).parent / "evidence")))

HERE = Path(__file__).parent
CORE_DIR = REPO_ROOT / "app" / "src" / "services" / "fhir_r4_core"
DEV_CASE = REPO_ROOT / "experiment" / "development_dataset" / "q1_oral_cancer_risk" / "case-001-explicit"

results = []


def check(name: str, ok: bool, detail: str = ""):
    results.append((name, ok, detail))
    print(f"[{'OK ' if ok else 'FAIL'}] {name}" + (f" — {detail}" if detail and not ok else ""))


def _sd(name: str):
    content = json.loads((CORE_DIR / f"StructureDefinition-{name}.json").read_text())
    return index_snapshot_elements(content), "vendored"


def _external_config() -> HL7ValidatorConfig:
    if not VALIDATOR_CLI_JAR or not os.path.exists(VALIDATOR_CLI_JAR):
        raise SystemExit(f"VALIDATOR_CLI_JAR não aponta para um jar existente ('{VALIDATOR_CLI_JAR}').")
    return HL7ValidatorConfig(
        jar_path=VALIDATOR_CLI_JAR, validator_version="6.10.2",
        jar_sha256="see experiment/evaluator/vendor/VALIDATOR_RELEASE.json",
        ig_packages=("hl7.terminology#7.3.0", "hl7.fhir.uv.extensions#5.3.0"),
    )


async def main() -> int:
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    questionnaire = json.loads((HERE / "Questionnaire-q1-oral-cancer-risk.json").read_text())
    qr = json.loads((DEV_CASE / "questionnaire_response.json").read_text())

    resolved_sds = {
        "http://hl7.org/fhir/StructureDefinition/Patient": _sd("Patient"),
        "http://hl7.org/fhir/StructureDefinition/Observation": _sd("Observation"),
    }
    slots = build_slots_from_questionnaire_items(questionnaire["item"], {}, resolved_structure_defs=resolved_sds)
    check("PlanService: todos os slots verified", all(s.extraction_path.verified for s in slots if s.extraction_path))

    plan = InterviewPlan(profile_url=f"{questionnaire['url']}|{questionnaire['version']}", slots=slots)
    bundle = ExtractionService().extract_bundle(qr, plan)
    resources = [e["resource"] for e in bundle["entry"]]
    check("extração: 1 Patient + 6 Observation", len(resources) == 7 and resources[0]["resourceType"] == "Patient")
    (EVIDENCE_DIR / "01_bundle.json").write_text(json.dumps(bundle, indent=2, ensure_ascii=False))
    if len(resources) != 7:
        return 1

    internal_validator = InstanceValidationService(hapi_base=HAPI_BASE)
    external_cli = HL7FhirValidatorCli(_external_config())
    internal_all, external_all = [], []
    for r in resources:
        label = r["resourceType"] + (f" ({r['code']['text']})" if r["resourceType"] == "Observation" else "")
        result = await internal_validator.validate_resource(r, profile=None)
        internal_all.append(result)
        errors = [i for i in result.issues if i.severity in ("error", "fatal")]
        check(f"internal $validate {label}: {result.execution_status}/{result.conformance_status}",
              result.execution_status == "completed" and not errors, "; ".join(e.diagnostics or "" for e in errors))

        ext_result = external_cli.validate(r, profile=None)
        external_all.append(ext_result)
        ext_errors = [i for i in ext_result.issues if i.severity in ("error", "fatal")]
        check(f"external HL7 Validator CLI {label}: {ext_result.execution_status}/{ext_result.conformance_status}",
              str(ext_result.execution_status) == "ExecutionStatus.COMPLETED" and not ext_errors,
              "; ".join((e.message or "") for e in ext_errors))

    (EVIDENCE_DIR / "02_internal_structural.json").write_text(json.dumps(
        [r.model_dump() for r in internal_all], indent=2, ensure_ascii=False, default=str))
    (EVIDENCE_DIR / "03_external_structural.json").write_text(json.dumps([
        {"execution_status": str(r.execution_status), "conformance_status": str(r.conformance_status),
         "issues": [i.__dict__ for i in r.issues]} for r in external_all
    ], indent=2, ensure_ascii=False))

    total = len(results)
    passed = sum(1 for _, ok, _ in results if ok)
    print(f"\n{passed}/{total} checagens passaram. Evidências em: {EVIDENCE_DIR}")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
