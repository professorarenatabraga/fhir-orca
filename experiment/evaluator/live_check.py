"""
Live check for the structural evaluator — exercises the REAL HL7 FHIR
Validator CLI jar through HL7FhirValidatorCli itself (not the ad-hoc shell
probing used to capture tests/fixtures/ in the first place). Mirrors
app/scripts/smoke_test.py's separation from the unit test suite: this needs
a real jar + JVM + (first run only) network to populate the local FHIR
package cache, so it is not part of `pytest experiment/evaluator/tests`.

Usage:
    VALIDATOR_CLI_JAR=/path/to/validator_cli.jar python3 -m experiment.evaluator.live_check

Saves evidence (one JSON per case, plus a summary) to
EXPERIMENT_LIVE_EVIDENCE_DIR (default /tmp/experiment_evaluator_live_evidence).
"""
import hashlib
import json
import os
import sys
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from experiment.evaluator.models import ConformanceStatus, ExecutionStatus  # noqa: E402
from experiment.evaluator.structural import HL7FhirValidatorCli, HL7ValidatorConfig  # noqa: E402

JAR_PATH = os.environ.get("VALIDATOR_CLI_JAR")
EVIDENCE_DIR = Path(os.environ.get("EXPERIMENT_LIVE_EVIDENCE_DIR", "/tmp/experiment_evaluator_live_evidence"))

CASES = {
    "ev1_valid_observation": ({"resourceType": "Observation", "status": "final",
                                "code": {"text": "Pressao arterial"}, "valueInteger": 120}, None),
    "ev2_missing_required": ({"resourceType": "Observation", "code": {"text": "Pressao arterial"},
                               "valueInteger": 120}, None),
    "ev3_wrong_choice_type": ({"resourceType": "Observation", "status": "final",
                                "code": {"text": "Pressao arterial"}, "valueDecimal": 120.5}, None),
    "ev5_unresolvable_profile": ({"resourceType": "Observation", "status": "final",
                                   "code": {"text": "Pressao arterial"}, "valueInteger": 120},
                                  "http://example.org/fhir/StructureDefinition/unresolvable-live-check"),
}


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    if not JAR_PATH or not os.path.exists(JAR_PATH):
        print(f"VALIDATOR_CLI_JAR não aponta para um jar existente ('{JAR_PATH}') — abortando.", file=sys.stderr)
        return 1

    jar_sha256 = _sha256(JAR_PATH)
    print(f"jar: {JAR_PATH}")
    print(f"sha256: {jar_sha256}")

    config = HL7ValidatorConfig(
        jar_path=JAR_PATH, validator_version="6.10.2", jar_sha256=jar_sha256,
        ig_packages=("hl7.terminology#7.3.0", "hl7.fhir.uv.extensions#5.3.0"),
    )
    cli = HL7FhirValidatorCli(config)

    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    results = {}
    ok = True
    for name, (resource, profile) in CASES.items():
        print(f"== {name} ==")
        result = cli.validate(resource, profile=profile)
        print(f"  execution_status={result.execution_status.value} conformance_status={result.conformance_status.value} "
              f"duration_ms={result.duration_ms:.0f} reason={result.reason}")
        results[name] = {
            "execution_status": result.execution_status.value,
            "conformance_status": result.conformance_status.value,
            "reason": result.reason,
            "duration_ms": result.duration_ms,
            "exit_code": result.exit_code,
            "issues": [asdict(i) for i in result.issues],
            "raw_output": result.raw_output,
        }
        (EVIDENCE_DIR / f"{name}.json").write_text(json.dumps(results[name], indent=2, default=str))

    expectations = {
        "ev1_valid_observation": (ExecutionStatus.COMPLETED, ConformanceStatus.VALID),
        "ev2_missing_required": (ExecutionStatus.COMPLETED, ConformanceStatus.INVALID),
        "ev3_wrong_choice_type": (ExecutionStatus.COMPLETED, ConformanceStatus.INVALID),
        "ev5_unresolvable_profile": (ExecutionStatus.UNAVAILABLE, ConformanceStatus.UNKNOWN),
    }
    print("\n== Verificação ==")
    for name, (exp_exec, exp_conf) in expectations.items():
        got_exec, got_conf = results[name]["execution_status"], results[name]["conformance_status"]
        passed = got_exec == exp_exec.value and got_conf == exp_conf.value
        ok = ok and passed
        print(f"[{'OK' if passed else 'FAIL'}] {name}: esperado ({exp_exec.value},{exp_conf.value}), "
              f"obtido ({got_exec},{got_conf})")

    print("\n== validate_batch (mesma JVM, ev1 + ev2 juntos) ==")
    batch_results = cli.validate_batch([
        ("ev1_valid_observation", CASES["ev1_valid_observation"][0]),
        ("ev2_missing_required", CASES["ev2_missing_required"][0]),
    ])
    batch_ok = True
    for name in ("ev1_valid_observation", "ev2_missing_required"):
        r = batch_results[name]
        exp_exec, exp_conf = expectations[name]
        passed = r.execution_status == exp_exec and r.conformance_status == exp_conf
        # E o veredito em lote precisa bater com o mesmo caso rodado
        # individualmente acima — não só com a expectativa fixa.
        individually = results[name]
        matches_individual = (r.execution_status.value == individually["execution_status"]
                               and r.conformance_status.value == individually["conformance_status"])
        batch_ok = batch_ok and passed and matches_individual
        print(f"[{'OK' if passed and matches_individual else 'FAIL'}] {name} (batch): "
              f"({r.execution_status.value},{r.conformance_status.value}), "
              f"bate com individual={matches_individual}")
    ok = ok and batch_ok

    print(f"\nEvidência salva em: {EVIDENCE_DIR}")
    print(f"jar_sha256={jar_sha256}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
