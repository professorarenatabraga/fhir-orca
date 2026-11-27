"""
Instrument calibration — NOT part of the E1/E2/E3 experiment, NOT a result to
report as a finding. Compares Condition C's own internal structural
validator (`app/src/services/instance_validation_service.py`, calling a live
HAPI `$validate`) against the independent external structural evaluator
(`experiment/evaluator/structural.py`, the HL7 FHIR Validator CLI) on the
SAME small set of known cases — some already established defects from this
project's own history (`Observation.valueDecimal`, missing `Observation.status`),
some deliberately checking the "unknown profile" behavior difference already
observed live in Phase E-eval.

Purpose: catch a genuine HAPI-vs-HL7-CLI disagreement on the DEVELOPMENT set,
now — before it could silently show up thousands of executions into the real
E1 run. If any case disagrees, STOP and investigate before Q3, per the
review round that requested this script.

Compares NORMALIZED classification (execution_status × conformance_status),
never raw message text — the two validators are expected to phrase the same
underlying defect differently (already confirmed for valueDecimal: HAPI says
"not a valid choice type", the HL7 CLI says "unrecognized property"; same
defect, different wording — see experiment/evaluator/README section in
experiment/README.md).

Usage (needs a live HAPI reachable at HAPI_BASE, and a bootstrapped
validator jar):
    HAPI_BASE=http://localhost:9099/fhir \
    VALIDATOR_CLI_JAR=$(python3 -m experiment.evaluator.bootstrap_validator) \
    python3 -m experiment.calibration.internal_vs_external
"""
import asyncio
import json
import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "app"))
sys.path.insert(0, str(REPO_ROOT))

from src.services.instance_validation_service import InstanceValidationService  # noqa: E402

from experiment.evaluator.models import ConformanceStatus, ExecutionStatus  # noqa: E402
from experiment.evaluator.structural import HL7FhirValidatorCli, HL7ValidatorConfig  # noqa: E402

HAPI_BASE = os.environ.get("HAPI_BASE", "http://localhost:9099/fhir")
VALIDATOR_CLI_JAR = os.environ.get("VALIDATOR_CLI_JAR")
EVIDENCE_DIR = Path(os.environ.get("CALIBRATION_EVIDENCE_DIR", str(Path(__file__).parent / "evidence")))

# Casos: recurso válido, os dois defeitos reais já documentados na história
# do projeto (Fase 1/2.2), e profile desconhecido — a checagem
# explicitamente pedida para "concordância conceitual, comportamento
# diferente". Um quinto caso de "profile violation" distinto não foi
# incluído: seria mecanicamente idêntico a missing_status/wrong_choice_type
# (ambos já são violações de profile detectadas por checagem estrutural),
# sem sinal independente adicional — decisão documentada, não uma omissão.
CASES = {
    "valid_observation": (
        {"resourceType": "Observation", "status": "final", "code": {"text": "Pressao arterial"}, "valueInteger": 120},
        None,
    ),
    "value_decimal": (
        # Fase 1: Observation.valueDecimal não é um value[x] válido — HTTP 201
        # no HAPI antigo, perda silenciosa de informação. Motivou toda a
        # Fase 2.1 (validação de compatibilidade em tempo de compilação).
        {"resourceType": "Observation", "status": "final", "code": {"text": "Pressao arterial"}, "valueDecimal": 120.5},
        None,
    ),
    "missing_status": (
        # Fase 2.2: Observation.status é obrigatório mas nenhum item.definition
        # "de conteúdo" cobre isso — só validação de instância pega.
        {"resourceType": "Observation", "code": {"text": "Pressao arterial"}, "valueInteger": 120},
        None,
    ),
    "unknown_profile": (
        {"resourceType": "Observation", "status": "final", "code": {"text": "Pressao arterial"}, "valueInteger": 120},
        "http://example.org/fhir/StructureDefinition/calibration-unknown-profile",
    ),
}


def _external_config() -> HL7ValidatorConfig:
    if not VALIDATOR_CLI_JAR or not os.path.exists(VALIDATOR_CLI_JAR):
        raise SystemExit(f"VALIDATOR_CLI_JAR não aponta para um jar existente ('{VALIDATOR_CLI_JAR}').")
    return HL7ValidatorConfig(
        jar_path=VALIDATOR_CLI_JAR, validator_version="6.10.2", jar_sha256="see experiment/evaluator/vendor/VALIDATOR_RELEASE.json",
        ig_packages=("hl7.terminology#7.3.0", "hl7.fhir.uv.extensions#5.3.0"),
    )


async def run() -> int:
    internal_service = InstanceValidationService(hapi_base=HAPI_BASE)
    external_cli = HL7FhirValidatorCli(_external_config())

    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    rows = []
    for case_name, (resource, profile) in CASES.items():
        print(f"== {case_name} ==")
        internal = await internal_service.validate_resource(resource, profile=profile)
        external = external_cli.validate(resource, profile=profile)

        internal_tuple = (internal.execution_status, internal.conformance_status)
        external_tuple = (external.execution_status.value, external.conformance_status.value)
        agree = internal_tuple == external_tuple

        print(f"  internal (HAPI):    execution_status={internal_tuple[0]:<11} conformance_status={internal_tuple[1]}")
        print(f"  external (HL7 CLI):  execution_status={external_tuple[0]:<11} conformance_status={external_tuple[1]}")
        print(f"  semantic_agreement: {'yes' if agree else 'NO -- INVESTIGATE'}")

        rows.append({
            "case": case_name, "internal_execution_status": internal_tuple[0], "internal_conformance_status": internal_tuple[1],
            "external_execution_status": external_tuple[0], "external_conformance_status": external_tuple[1],
            "semantic_agreement": agree,
        })
        (EVIDENCE_DIR / f"{case_name}_internal.json").write_text(json.dumps(internal.model_dump(), indent=2, default=str))
        (EVIDENCE_DIR / f"{case_name}_external.json").write_text(json.dumps({
            "execution_status": external.execution_status.value, "conformance_status": external.conformance_status.value,
            "reason": external.reason, "issues": [i.__dict__ for i in external.issues], "raw_output": external.raw_output,
        }, indent=2, default=str))

    summary_lines = ["case                    internal              external              semantic_agreement"]
    for r in rows:
        summary_lines.append(
            f"{r['case']:<23} {r['internal_execution_status']}/{r['internal_conformance_status']:<10} "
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
