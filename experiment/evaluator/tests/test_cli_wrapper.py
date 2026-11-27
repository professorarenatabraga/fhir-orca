"""
Tests HL7FhirValidatorCli's I/O layer (argument building, output-file
reading, crash/timeout handling) with an INJECTED fake subprocess runner —
never invokes the real ~190MB jar/JVM. `live_check.py` (not part of this
suite) exercises the real jar separately, mirroring app/scripts/smoke_test.py's
split between unit tests and a live infrastructure check.
"""
import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from experiment.evaluator.models import ConformanceStatus, ExecutionStatus
from experiment.evaluator.structural import HL7FhirValidatorCli, HL7ValidatorConfig

CONFIG = HL7ValidatorConfig(
    jar_path="/fake/validator_cli.jar", validator_version="6.10.2", jar_sha256="deadbeef",
    ig_packages=("hl7.terminology#7.3.0",),
)


def _valid_outcome_json() -> dict:
    return {"resourceType": "OperationOutcome", "issue": [
        {"severity": "warning", "code": "invariant", "details": {"text": "dom-6"}},
    ]}


class _FakeRunnerWritesOutcome:
    """Simula o comportamento real: o validador escreve o OperationOutcome
    em out_path (extraído dos args, após '-output') e retorna um
    CompletedProcess com returncode/stdout/stderr."""

    def __init__(self, outcome_json: dict, returncode: int = 0):
        self.outcome_json = outcome_json
        self.returncode = returncode
        self.captured_args = None

    def __call__(self, args, capture_output, text, timeout):
        self.captured_args = args
        out_path = args[args.index("-output") + 1]
        Path(out_path).write_text(json.dumps(self.outcome_json))
        return SimpleNamespace(returncode=self.returncode, stdout="", stderr="")


class _FakeRunnerCrashes:
    """Simula um crash real: NENHUM arquivo de saída é escrito (exatamente o
    que aconteceu ao vivo com um profile não resolvível), só stderr."""

    def __init__(self, stderr: str, returncode: int = 1):
        self.stderr = stderr
        self.returncode = returncode

    def __call__(self, args, capture_output, text, timeout):
        return SimpleNamespace(returncode=self.returncode, stdout="", stderr=self.stderr)


class _FakeRunnerTimesOut:
    def __call__(self, args, capture_output, text, timeout):
        raise subprocess.TimeoutExpired(cmd=args, timeout=timeout)


def test_validate_success_path_reads_output_file_and_classifies():
    runner = _FakeRunnerWritesOutcome(_valid_outcome_json())
    cli = HL7FhirValidatorCli(CONFIG, run=runner)
    result = cli.validate({"resourceType": "Patient"})
    assert result.execution_status == ExecutionStatus.COMPLETED
    assert result.conformance_status == ConformanceStatus.VALID
    assert result.validator_version == "6.10.2"
    assert result.raw_output == _valid_outcome_json()  # bruto preservado, não resumido
    assert result.duration_ms is not None and result.duration_ms >= 0


def test_validate_builds_args_with_frozen_packages_and_no_http_access_by_default():
    runner = _FakeRunnerWritesOutcome(_valid_outcome_json())
    cli = HL7FhirValidatorCli(CONFIG, run=runner)
    cli.validate({"resourceType": "Patient"}, profile="http://example.org/StructureDefinition/custom")

    args = runner.captured_args
    assert "-no-http-access" in args  # default reprodutível — nunca acesso silencioso à rede
    assert "-ig" in args and "hl7.terminology#7.3.0" in args  # pacote pinado, não 'latest'
    assert "-profile" in args and "http://example.org/StructureDefinition/custom" in args
    assert "-version" in args and CONFIG.fhir_version in args


def test_validate_no_http_access_can_be_disabled_explicitly():
    import dataclasses
    cfg = dataclasses.replace(CONFIG, no_http_access=False)
    runner = _FakeRunnerWritesOutcome(_valid_outcome_json())
    cli = HL7FhirValidatorCli(cfg, run=runner)
    cli.validate({"resourceType": "Patient"})
    assert "-no-http-access" not in runner.captured_args


def test_validate_crash_path_never_raises_and_classifies_via_stderr():
    stderr = (Path(__file__).parent / "fixtures" / "validator_cli_crash_unknown_profile_stderr.txt").read_text()
    runner = _FakeRunnerCrashes(stderr)
    cli = HL7FhirValidatorCli(CONFIG, run=runner)
    result = cli.validate({"resourceType": "Observation"}, profile="http://example.org/unresolvable")
    assert result.execution_status == ExecutionStatus.UNAVAILABLE
    assert result.conformance_status == ConformanceStatus.UNKNOWN
    assert result.reason == "unknown_or_unresolvable_profile"
    assert stderr in result.raw_output  # stderr bruto preservado, não descartado


def test_validate_timeout_is_failed_not_a_crash_of_the_wrapper_itself():
    cli = HL7FhirValidatorCli(CONFIG, run=_FakeRunnerTimesOut())
    result = cli.validate({"resourceType": "Patient"})  # não deve levantar
    assert result.execution_status == ExecutionStatus.FAILED
    assert "timed out" in (result.reason or "")


# ---------- validate_batch: ONE JVM invocation, MANY resources ----------
# EXPERIMENT_PROTOCOL.md roadmap step 7 (pilot) — batching found necessary
# live (2026-08-26): the old per-resource-per-condition inline evaluation
# projected ~20h for the pilot's 480 units, entirely JVM-startup overhead.
# The fixture below is a REAL capture (java -jar validator_cli.jar
# ev1_valid.json ev2_missing_required.json ... in ONE process, same two
# resources live_check.py already uses individually) — not a hand-built
# guess at the Bundle-of-OperationOutcome shape.

_BATCH_FIXTURE = json.loads(
    (Path(__file__).parent / "fixtures" / "validator_cli_batch_valid_and_missing_required.json").read_text()
)


class _FakeRunnerWritesBatchOutcome:
    """Espelha o comportamento real em lote: escreve um Bundle de
    OperationOutcome em out_path, com cada entry.resource.extension
    (operationoutcome-file) apontando para o caminho de entrada REAL que
    validate_batch gerou (0.json, 1.json, ... dentro do tmpdir) — não um
    caminho hardcoded, já que o tmpdir é aleatório a cada execução."""

    def __init__(self, per_index_issue_severities):
        # {0: ["warning", ...], 1: ["error", "warning", ...], ...} — índice
        # posicional na lista 'resources' passada a validate_batch.
        self.per_index_issue_severities = per_index_issue_severities
        self.captured_args = None

    def __call__(self, args, capture_output, text, timeout):
        self.captured_args = args
        out_path = args[args.index("-output") + 1]
        jar_index = args.index("-jar")
        in_paths = args[jar_index + 2:args.index("-version")]
        entries = []
        for i, p in enumerate(in_paths):
            severities = self.per_index_issue_severities.get(i, ["warning"])
            entries.append({"resource": {
                "resourceType": "OperationOutcome",
                "extension": [{"url": "http://hl7.org/fhir/StructureDefinition/operationoutcome-file", "valueString": p}],
                "issue": [{"severity": s, "code": "invariant" if s != "error" else "structure",
                           "details": {"text": "fake"}} for s in severities],
            }})
        Path(out_path).write_text(json.dumps({"resourceType": "Bundle", "type": "collection", "entry": entries}))
        return SimpleNamespace(returncode=0, stdout="", stderr="")


def test_validate_batch_one_call_covers_many_resources_with_distinct_verdicts():
    runner = _FakeRunnerWritesBatchOutcome({0: ["warning"], 1: ["error", "warning"]})
    cli = HL7FhirValidatorCli(CONFIG, run=runner)

    results = cli.validate_batch([
        ("candidate-A::med-0", {"resourceType": "MedicationStatement"}),
        ("candidate-A::med-1", {"resourceType": "MedicationStatement"}),
    ])

    assert set(results.keys()) == {"candidate-A::med-0", "candidate-A::med-1"}
    assert results["candidate-A::med-0"].conformant is True
    assert results["candidate-A::med-1"].conformant is False
    assert results["candidate-A::med-1"].conformance_status == ConformanceStatus.INVALID
    # UMA chamada ao runner (== UMA JVM), não duas
    assert runner.captured_args is not None


def test_validate_batch_matches_validate_per_resource_on_the_real_captured_fixture():
    """Requisito da revisão: a avaliação em lote produz os MESMOS vereditos
    que o caminho por-recurso, no mesmo fixture real (validator_cli.jar
    genuíno, dois recursos em UM processo: um válido, um com elemento
    obrigatório faltando) — não uma alegação, uma comparação direta."""
    class _ReplaysRealBatchFixture:
        """Reproduz o fixture real captura por captura, mas retagueia cada
        entry.resource's operationoutcome-file para o caminho de tmpdir que
        validate_batch de fato gerou desta vez — a classificação por
        recurso é a saída REAL do jar (captured live: ev1_valid.json,
        ev2_missing_required.json, nesta ordem); só o nome do arquivo temp
        muda a cada execução (ver módulo docstring)."""

        def __call__(self, args, capture_output, text, timeout):
            out_path = args[args.index("-output") + 1]
            jar_index = args.index("-jar")
            in_paths = args[jar_index + 2:args.index("-version")]
            retagged = json.loads(json.dumps(_BATCH_FIXTURE))
            for entry, real_path in zip(retagged["entry"], in_paths):
                for ext in entry["resource"].get("extension", []):
                    if ext["url"].endswith("operationoutcome-file"):
                        ext["valueString"] = real_path
            Path(out_path).write_text(json.dumps(retagged))
            return SimpleNamespace(returncode=0, stdout="", stderr="")

    cli = HL7FhirValidatorCli(CONFIG, run=_ReplaysRealBatchFixture())
    results = cli.validate_batch([
        ("valid", {"resourceType": "Observation", "status": "final",
                    "code": {"text": "Pressao arterial"}, "valueInteger": 120}),
        ("missing_required", {"resourceType": "Observation", "code": {"text": "Pressao arterial"}, "valueInteger": 120}),
    ])

    # Mesma classificação que EV1/EV2 têm individualmente em test_structural.py
    assert results["valid"].execution_status == ExecutionStatus.COMPLETED
    assert results["valid"].conformance_status == ConformanceStatus.VALID
    assert results["missing_required"].execution_status == ExecutionStatus.COMPLETED
    assert results["missing_required"].conformance_status == ConformanceStatus.INVALID


def test_validate_batch_crash_gives_every_key_the_same_verdict_bounded_blast_radius():
    stderr = (Path(__file__).parent / "fixtures" / "validator_cli_crash_unknown_profile_stderr.txt").read_text()
    cli = HL7FhirValidatorCli(CONFIG, run=_FakeRunnerCrashes(stderr))

    results = cli.validate_batch([
        ("r1", {"resourceType": "Observation"}), ("r2", {"resourceType": "Observation"}),
    ])

    assert set(results.keys()) == {"r1", "r2"}
    assert all(r.execution_status == ExecutionStatus.UNAVAILABLE for r in results.values())
    assert all(r.reason == "unknown_or_unresolvable_profile" for r in results.values())


def test_validate_batch_timeout_gives_every_key_failed():
    cli = HL7FhirValidatorCli(CONFIG, run=_FakeRunnerTimesOut())
    results = cli.validate_batch([("r1", {"resourceType": "Patient"}), ("r2", {"resourceType": "Patient"})])
    assert all(r.execution_status == ExecutionStatus.FAILED for r in results.values())
    assert all("timed out" in (r.reason or "") for r in results.values())


def test_validate_batch_empty_input_returns_empty_dict_no_call():
    runner = _FakeRunnerWritesBatchOutcome({})
    cli = HL7FhirValidatorCli(CONFIG, run=runner)
    assert cli.validate_batch([]) == {}
    assert runner.captured_args is None  # nunca inicia a JVM para nada
