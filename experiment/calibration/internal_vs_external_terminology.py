"""
Instrument calibration (terminology) — mirrors internal_vs_external.py's
role for structure/profile. NOT part of the E1/E2/E3 experiment, NOT a
result to report as a finding. Compares Condition C's own internal
terminology validator (`app/src/services/terminology_service.py`, calling a
live HAPI `$validate-code`) against the independent external terminology
evaluator (`experiment/evaluator/terminology_hapi.py`, an ISOLATED HAPI
instance — a SEPARATE deployment, see terminology_instance/docker-compose.yml)
on the SAME frozen ValueSet, loaded independently into both instances.

Usage (needs both a live HAPI reachable at HAPI_BASE for C's own instance,
AND the isolated terminology instance at TX_EVAL_BASE — both must already
have the frozen ValueSet registered):
    HAPI_BASE=http://localhost:9099/fhir \
    TX_EVAL_BASE=http://localhost:9299/fhir \
    python3 -m experiment.calibration.internal_vs_external_terminology
"""
import asyncio
import json
import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "app"))
sys.path.insert(0, str(REPO_ROOT))

from src.services.terminology_service import TerminologyService  # noqa: E402

from experiment.evaluator.terminology_hapi import HapiTerminologyEvaluator  # noqa: E402

HAPI_BASE = os.environ.get("HAPI_BASE", "http://localhost:9099/fhir")
TX_EVAL_BASE = os.environ.get("TX_EVAL_BASE", "http://localhost:9299/fhir")
EVIDENCE_DIR = Path(os.environ.get("CALIBRATION_EVIDENCE_DIR", str(Path(__file__).parent / "evidence_terminology")))

VALUE_SET = "http://example.org/fhir/ValueSet/tobacco-yes-no-smoke"
SYSTEM = "http://example.org/fhir/CodeSystem/yes-no-smoke"

# Mesma bateria de casos conhecidos capturada ao vivo para os fixtures do
# avaliador (test_terminology_hapi.py) — reaproveitados aqui como casos de
# calibração, não redescobertos às cegas.
CASES = {
    "valid_code": (VALUE_SET, SYSTEM, "yes", None),
    "invalid_code": (VALUE_SET, SYSTEM, "maybe", None),
    "unavailable_valueset": ("http://example.org/fhir/ValueSet/never-registered-calibration-vs", SYSTEM, "yes", None),
    "wrong_display_valid_code": (VALUE_SET, SYSTEM, "yes", "WrongDisplayOnPurpose"),
}


async def run() -> int:
    internal_service = TerminologyService(hapi_base=HAPI_BASE)
    external_evaluator = HapiTerminologyEvaluator(base_url=TX_EVAL_BASE)

    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    rows = []
    for case_name, (value_set, system, code, display) in CASES.items():
        print(f"== {case_name} ==")
        internal = await internal_service.validate_code(value_set, system, code, display=display)
        external = external_evaluator.evaluate(value_set, system, code, display=display)

        internal_tuple = (internal.execution_status, internal.conformance_status)
        external_tuple = (external.execution_status.value, external.conformance_status.value)
        agree = internal_tuple == external_tuple

        print(f"  internal (C's HAPI):        execution_status={internal_tuple[0]:<11} conformance_status={internal_tuple[1]}")
        print(f"  external (isolated HAPI):   execution_status={external_tuple[0]:<11} conformance_status={external_tuple[1]}")
        print(f"  semantic_agreement: {'yes' if agree else 'NO -- INVESTIGATE'}")

        rows.append({
            "case": case_name, "internal_execution_status": internal_tuple[0], "internal_conformance_status": internal_tuple[1],
            "external_execution_status": external_tuple[0], "external_conformance_status": external_tuple[1],
            "internal_recommended_display": internal.recommended_display, "external_recommended_display": external.recommended_display,
            "semantic_agreement": agree,
        })
        (EVIDENCE_DIR / f"{case_name}_internal.json").write_text(json.dumps(internal.model_dump(), indent=2, default=str))
        (EVIDENCE_DIR / f"{case_name}_external.json").write_text(json.dumps({
            "execution_status": external.execution_status.value, "conformance_status": external.conformance_status.value,
            "recommended_display": external.recommended_display, "reason": external.reason, "raw_output": external.raw_output,
        }, indent=2, default=str))

    summary_lines = ["case                       internal                 external                 semantic_agreement"]
    for r in rows:
        summary_lines.append(
            f"{r['case']:<26} {r['internal_execution_status']}/{r['internal_conformance_status']:<10} "
            f"{r['external_execution_status']}/{r['external_conformance_status']:<10} "
            f"{'yes' if r['semantic_agreement'] else 'NO'}"
        )
    summary_text = "\n".join(summary_lines)
    print("\n== Resumo ==")
    print(summary_text)
    (EVIDENCE_DIR / "00_summary.txt").write_text(summary_text + "\n")
    (EVIDENCE_DIR / "00_summary.json").write_text(json.dumps(rows, indent=2))

    disagreements = [r for r in rows if not r["semantic_agreement"]]
    if disagreements:
        print(f"\n{len(disagreements)} divergência(s) encontrada(s) — investigar antes de prosseguir para Q3.")
        return 1
    print(f"\n{len(rows)}/{len(rows)} casos com concordância semântica. Evidência em: {EVIDENCE_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(run()))
