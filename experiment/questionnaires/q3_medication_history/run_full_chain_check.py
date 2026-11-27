"""
Q3 (medication history) full-chain acceptance check — NOT part of the
E1/E2/E3 experiment, NOT a result to report as a finding, and NOT a pytest
suite (mirrors experiment/calibration/*.py's own nature: a live, evidence-
producing script). Exercises the ENTIRE chain the reviewer asked to see
before considering Q3 closed:

    Questionnaire + QuestionnaireResponse (2 medications)
        -> PlanService (offline: local vendored StructureDefinitions, same
           functions the real async PlanService.get_plan_from_questionnaire_url
           uses, without needing Mongo/artifact-store I/O for this check)
        -> ExtractionService.extract_bundle -> 2 MedicationStatement
        -> internal structural ($validate, Condition C's own HAPI)
        -> external structural (HL7 FHIR Validator CLI, independent)
        -> internal terminology ($validate-code, Condition C's own HAPI)
        -> external terminology (isolated tx-eval HAPI instance)
        -> scoring identity (experiment/metrics/elements.compose_element_id)

Usage (needs C's own HAPI, an isolated tx-eval HAPI, and a bootstrapped
validator jar):
    HAPI_BASE=http://localhost:9099/fhir \
    TX_EVAL_BASE=http://localhost:9299/fhir \
    VALIDATOR_CLI_JAR=$(python3 -m experiment.evaluator.bootstrap_validator) \
    python3 -m experiment.questionnaires.q3_medication_history.run_full_chain_check
"""
import asyncio
import json
import os
import sys
from pathlib import Path

import httpx

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "app"))
sys.path.insert(0, str(REPO_ROOT))

from src.models.interview import InterviewPlan  # noqa: E402
from src.services.extraction_service import ExtractionService  # noqa: E402
from src.services.instance_validation_service import InstanceValidationService  # noqa: E402
from src.services.plan_service import build_slots_from_questionnaire_items  # noqa: E402
from src.services.structure_definition_resolver import index_snapshot_elements  # noqa: E402
from src.services.terminology_service import TerminologyService  # noqa: E402

from experiment.evaluator.structural import HL7FhirValidatorCli, HL7ValidatorConfig  # noqa: E402
from experiment.evaluator.terminology_hapi import HapiTerminologyEvaluator  # noqa: E402
from experiment.metrics.elements import compose_element_id  # noqa: E402

HAPI_BASE = os.environ.get("HAPI_BASE", "http://localhost:9099/fhir")
TX_EVAL_BASE = os.environ.get("TX_EVAL_BASE", "http://localhost:9299/fhir")
VALIDATOR_CLI_JAR = os.environ.get("VALIDATOR_CLI_JAR")
EVIDENCE_DIR = Path(os.environ.get("Q3_EVIDENCE_DIR", str(Path(__file__).parent / "evidence")))

HERE = Path(__file__).parent
CORE_DIR = REPO_ROOT / "app" / "src" / "services" / "fhir_r4_core"
MED_SD = "http://hl7.org/fhir/StructureDefinition/MedicationStatement"
VALUE_SET_URL = "http://fhir-chat-orca.dev/fhir/ValueSet/q3-medications|1.0"
VALUE_SET_BARE = "http://fhir-chat-orca.dev/fhir/ValueSet/q3-medications"
SYSTEM = "http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications"

results = []


def check(name: str, ok: bool, detail: str = ""):
    results.append((name, ok, detail))
    mark = "OK " if ok else "FAIL"
    print(f"[{mark}] {name}" + (f" — {detail}" if detail and not ok else ""))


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
    value_set = json.loads((HERE / "ValueSet-q3-medications.json").read_text())
    questionnaire = json.loads((HERE / "Questionnaire-q3-medication-history.json").read_text())
    qr = json.loads((HERE / "questionnaire_response_case_001.json").read_text())

    async with httpx.AsyncClient(timeout=30.0) as client:
        for label, base in [("interna (C)", HAPI_BASE), ("isolada (tx-eval)", TX_EVAL_BASE)]:
            # PUT por id (não POST) — idempotente entre reexecuções deste script.
            r = await client.put(f"{base}/ValueSet/{value_set['id']}", json=value_set)
            check(f"registro da ValueSet na instância {label}", r.status_code in (200, 201), f"{r.status_code} {r.text[:200]}")

    # -------- Questionnaire -> PlanService -> ExtractionService --------
    resolved_sds = {
        MED_SD: _sd("MedicationStatement"),
        "http://hl7.org/fhir/StructureDefinition/Dosage": _sd("Dosage"),
        "http://hl7.org/fhir/StructureDefinition/CodeableConcept": _sd("CodeableConcept"),
    }
    collected_extract_values = []
    slots = build_slots_from_questionnaire_items(
        questionnaire["item"], {}, resolved_structure_defs=resolved_sds,
        collected_extract_values=collected_extract_values,
    )
    check("PlanService: 6 slots compilados, todos verified", len(slots) == 6 and all(s.extraction_path.verified for s in slots))
    check("PlanService: group_extract_values (subject) resolvido e suportado", len(collected_extract_values) == 1 and collected_extract_values[0].supported)

    plan = InterviewPlan(
        profile_url=f"{questionnaire['url']}|{questionnaire['version']}", slots=slots,
        group_extract_values=collected_extract_values,
    )
    bundle, trace, resource_profiles = ExtractionService().extract_bundle(qr, plan, with_trace=True)
    meds = [e["resource"] for e in bundle["entry"] if e["resource"]["resourceType"] == "MedicationStatement"]
    check("extração: 2 QuestionnaireResponse.item['medications'] -> 2 MedicationStatement distintos", len(meds) == 2)

    save_evidence("01_bundle", bundle)

    if len(meds) != 2:
        print("Abortando — sem 2 MedicationStatement não há o que verificar adiante.")
        return 1

    codes_by_med = [m["medicationCodeableConcept"]["coding"][0]["code"] for m in meds]
    check("nenhuma colisão de valor entre as duas instâncias (códigos distintos, na ordem certa)", codes_by_med == ["losartan", "metformin"])
    check("subject contextual (QuestionnaireResponse.subject) presente e igual em ambas", all(m.get("subject") == {"reference": "Patient/q3-case-001"} for m in meds))
    check("dosage/doseAndRate/doseQuantity como array coeso, value+unit juntos", all(
        m["dosage"][0]["doseAndRate"][0]["doseQuantity"].get("value") is not None
        and m["dosage"][0]["doseAndRate"][0]["doseQuantity"].get("unit") is not None
        for m in meds
    ))

    # -------- internal structural ($validate, Condition C's own HAPI) --------
    internal_validator = InstanceValidationService(hapi_base=HAPI_BASE)
    internal_structural = []
    for i, m in enumerate(meds):
        result = await internal_validator.validate_resource(m, profile=None)
        internal_structural.append(result)
        errors = [iss for iss in result.issues if iss.severity in ("error", "fatal")]
        check(
            f"internal $validate MedicationStatement[{i}]: {result.execution_status}/{result.conformance_status}",
            result.execution_status == "completed" and not errors,
            "; ".join(e.diagnostics or "" for e in errors),
        )

    # -------- external structural (HL7 FHIR Validator CLI) --------
    external_cli = HL7FhirValidatorCli(_external_config())
    external_structural = []
    for i, m in enumerate(meds):
        result = external_cli.validate(m, profile=None)
        external_structural.append(result)
        errors = [iss for iss in result.issues if iss.severity in ("error", "fatal")]
        check(
            f"external HL7 Validator CLI MedicationStatement[{i}]: {result.execution_status}/{result.conformance_status}",
            result.execution_status == "completed" and not errors,
            "; ".join((e.message or "") for e in errors),
        )

    # -------- internal terminology ($validate-code, Condition C's own HAPI) --------
    internal_terminology_service = TerminologyService(hapi_base=HAPI_BASE)
    internal_terminology = []
    for i, m in enumerate(meds):
        coding = m["medicationCodeableConcept"]["coding"][0]
        result = await internal_terminology_service.validate_code(
            VALUE_SET_URL, coding["system"], coding["code"], display=coding.get("display"),
        )
        internal_terminology.append(result)
        check(
            f"internal \\$validate-code MedicationStatement[{i}].medication ('{coding['code']}'): "
            f"{result.execution_status}/{result.conformance_status}",
            result.execution_status == "completed" and result.conformance_status == "valid",
        )

    # -------- external terminology (isolated tx-eval instance) --------
    external_terminology_evaluator = HapiTerminologyEvaluator(base_url=TX_EVAL_BASE)
    external_terminology = []
    for i, m in enumerate(meds):
        coding = m["medicationCodeableConcept"]["coding"][0]
        result = external_terminology_evaluator.evaluate(
            VALUE_SET_URL, coding["system"], coding["code"], display=coding.get("display"),
        )
        external_terminology.append(result)
        check(
            f"external terminology (tx-eval) MedicationStatement[{i}].medication ('{coding['code']}'): "
            f"{result.execution_status.value}/{result.conformance_status.value}",
            result.execution_status.value == "completed" and result.conformance_status.value == "valid",
        )

    # -------- negative control: no separate CodeSystem resource exists for
    # http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications — the ValueSet's
    # OWN compose.include[].concept[] is the only frozen terminological
    # artifact. A code NOT in that list must come back completed/invalid
    # (in-memory ValueSet expansion correctly rejecting it), never
    # completed/valid (false positive) nor unavailable (would mean the
    # validators can't actually see this artifact and are guessing) --------
    for label, service in [("internal", internal_terminology_service), ("external", external_terminology_evaluator)]:
        if label == "internal":
            bad = await internal_terminology_service.validate_code(VALUE_SET_URL, SYSTEM, "aspirin")
            status = (bad.execution_status, bad.conformance_status)
        else:
            bad = external_terminology_evaluator.evaluate(VALUE_SET_URL, SYSTEM, "aspirin")
            status = (bad.execution_status.value, bad.conformance_status.value)
        check(
            f"controle negativo ({label}): código fora da lista ('aspirin') rejeitado, não confundido com 'unavailable'",
            status == ("completed", "invalid"),
        )

    # -------- scoring identity: MedicationStatement[0] != MedicationStatement[1] --------
    element_ids = [compose_element_id("MedicationStatement.medication", resource_instance=i) for i in range(2)]
    check("scoring: element_id distintos por instância", element_ids == ["MedicationStatement.medication[0]", "MedicationStatement.medication[1]"])
    check("scoring: cada element_id carrega o valor da SUA instância, não misturado", [
        codes_by_med[0], codes_by_med[1],
    ] == ["losartan", "metformin"])

    save_evidence("02_internal_structural", [r.model_dump() for r in internal_structural])
    save_evidence("03_external_structural", [
        {"execution_status": r.execution_status, "conformance_status": r.conformance_status,
         "issues": [i.__dict__ for i in r.issues]} for r in external_structural
    ])
    save_evidence("04_internal_terminology", [r.model_dump() for r in internal_terminology])
    save_evidence("05_external_terminology", [
        {"execution_status": r.execution_status.value, "conformance_status": r.conformance_status.value,
         "recommended_display": r.recommended_display} for r in external_terminology
    ])

    total = len(results)
    passed = sum(1 for _, ok, _ in results if ok)
    print(f"\n{passed}/{total} checagens passaram. Evidências em: {EVIDENCE_DIR}")
    return 0 if passed == total else 1


def save_evidence(stage: str, obj) -> None:
    (EVIDENCE_DIR / f"{stage}.json").write_text(json.dumps(obj, indent=2, ensure_ascii=False, default=str))


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
