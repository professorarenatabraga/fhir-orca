# experiment/evaluator/structural.py
"""
Structural/profile independent evaluator (EXPERIMENT_PROTOCOL.md §5.5.3) —
wraps the official HL7 FHIR Validator CLI (`org.hl7.fhir.core`,
`validator_cli.jar`), run OUT-OF-PROCESS. Never imports
`app.src.services.instance_validation_service` — that module is Condition
C's own production gate and must not also be the scoring judge (the exact
circularity this evaluator exists to avoid; see EXPERIMENT_PROTOCOL.md §1,
v2->v3).

Layered like the rest of this project: a pure classification layer
(`classify_operation_outcome`, `classify_crash` — no I/O, fully unit-tested
against real captured fixtures) and an I/O layer (`HL7FhirValidatorCli`,
subprocess invocation) that calls into the pure layer. The subprocess runner
is injected (`run=subprocess.run` by default) so the classification and
argument-building logic is testable without the real ~190MB jar; a separate,
non-pytest live check (`live_check.py`) exercises the actual jar.

Verified live against HL7 FHIR Validator CLI 6.10.2 in this phase's
development (not assumed) — three distinct real behaviors, each with a
captured fixture in tests/fixtures/:

1. Valid resource -> HTTP-OperationOutcome-shaped JSON with only
   'warning'/'information' issues (`validator_cli_valid.json`).
2. Structurally invalid resource (missing required element / unrecognized
   choice[x] property) -> same JSON shape, with 'error'-severity issues,
   still a complete OperationOutcome (`validator_cli_missing_required.json`,
   `validator_cli_wrong_choice_type.json` — the second is the exact
   Phase-1 `Observation.valueDecimal` defect, reproduced against a
   DIFFERENT validator entirely: HAPI's $validate caught it via 'not a
   valid choice type'; the HL7 CLI catches the same underlying defect via
   'Propriedade não reconhecida' (unrecognized property) — different
   wording, same real defect, independent confirmation).
3. Malformed JSON input -> a 'fatal'-severity issue, code='invalid'
   (`validator_cli_malformed_json.json`) — the validator COULD produce an
   OperationOutcome here (unlike case 4 below), but it represents an
   execution failure (could not parse the input at all), not a genuine
   conformance verdict — classify_operation_outcome treats any 'fatal'
   severity as ExecutionStatus.FAILED, never ConformanceStatus.INVALID.
4. An unresolvable profile canonical (not in the frozen local package set,
   and network access disabled via -no-http-access, per §5.10's
   reproducibility requirement) -> the process CRASHES entirely, exit
   code 1, NO OperationOutcome produced at all (unlike HAPI's $validate,
   which always returns HTTP 200 with an OperationOutcome even for unknown
   profiles — a genuine adapter-behavior difference between validators,
   exactly the kind of thing this project has learned NOT to assume).
   Captured in `validator_cli_crash_unknown_profile_stderr.txt` — handled
   by classify_crash, which recognizes the 'Unable to find definitions at
   URL' pattern and classifies it as ExecutionStatus.UNAVAILABLE (a
   recognized reason), falling back to FAILED for any other crash.
"""
import json
import logging
import os
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, List, Optional, Tuple

from experiment.evaluator.models import ConformanceStatus, ExecutionStatus, ExternalIssue, ExternalStructuralResult

logger = logging.getLogger(__name__)

VALIDATOR_NAME = "HL7 FHIR Validator CLI"

# Severidades que sinalizam que o validador NÃO completou uma passada de
# validação de verdade (entrada não pôde ser parseada/processada) —
# distintas de 'error', que significa "validação completa, achou uma
# violação genuína". Heurística específica desta versão do validador,
# verificada contra validator_cli_malformed_json.json — mesmo espírito de
# HapiValidationClassifier.is_unknown_profile_issue em app/, mesma
# advertência de fragilidade caso o validador mude de comportamento.
_EXECUTION_FAILURE_SEVERITIES = {"fatal"}
_BLOCKING_CONFORMANCE_SEVERITIES = {"error"}


def parse_issue(raw_issue: dict) -> ExternalIssue:
    details = raw_issue.get("details") or {}
    return ExternalIssue(
        severity=raw_issue.get("severity", "information"),
        code=raw_issue.get("code"),
        location=list(raw_issue.get("location") or []),
        expression=list(raw_issue.get("expression") or []),
        message=details.get("text"),
    )


def classify_operation_outcome(
    outcome_json: dict,
) -> Tuple[ExecutionStatus, ConformanceStatus, List[ExternalIssue], Optional[str]]:
    """
    Pura. Classifica um OperationOutcome JÁ RECEBIDO com sucesso (o processo
    produziu o arquivo de saída) — não cobre o caso de crash sem output
    algum, ver classify_crash. Sempre retorna TODOS os issues (mesmo os não
    bloqueantes), nunca só os que decidiram o resultado.
    """
    raw_issues = outcome_json.get("issue") or []
    issues = [parse_issue(i) for i in raw_issues]

    fatal = [i for i in issues if i.severity in _EXECUTION_FAILURE_SEVERITIES]
    if fatal:
        return ExecutionStatus.FAILED, ConformanceStatus.UNKNOWN, issues, (fatal[0].message or "fatal issue reported by validator")

    blocking = [i for i in issues if i.severity in _BLOCKING_CONFORMANCE_SEVERITIES]
    if blocking:
        return ExecutionStatus.COMPLETED, ConformanceStatus.INVALID, issues, None

    return ExecutionStatus.COMPLETED, ConformanceStatus.VALID, issues, None


def classify_crash(stderr_text: str, exit_code: int) -> Tuple[ExecutionStatus, str]:
    """
    Pura. Classifica um crash do PROCESSO (nenhum OperationOutcome
    produzido) — heurística adaptador-específica, verificada ao vivo contra
    o HL7 FHIR Validator CLI 6.10.2 (ver
    tests/fixtures/validator_cli_crash_unknown_profile_stderr.txt).
    'Unable to find definitions at URL' é o padrão real observado quando um
    profile canonical não pôde ser resolvido (rede desabilitada ou pacote
    não presente localmente) — um motivo RECONHECIDO, então UNAVAILABLE
    (não 'não sabemos por quê'). Qualquer outro crash cai em FAILED, com a
    saída bruta preservada para inspeção manual (nunca descartada)."""
    if "Unable to find definitions at URL" in stderr_text:
        return ExecutionStatus.UNAVAILABLE, "unknown_or_unresolvable_profile"
    return ExecutionStatus.FAILED, f"validator process crashed (exit_code={exit_code}) — ver raw_output para o stderr completo"


@dataclass(frozen=True)
class HL7ValidatorConfig:
    """
    Configuração congelada de UMA instância do validador — pensada para ir
    inteira no freeze list do protocolo (§5.7a): jar_path +
    validator_version + ig_packages (versões EXATAS, nunca resolvidas como
    'latest') são exatamente o que precisa ser registrado para
    reprodutibilidade. no_http_access=True é o default deliberado — ver
    módulo docstring, item 4: sem isso, o validador tenta checar
    atualizações de pacote pela rede mesmo sem precisar.
    """
    jar_path: str
    validator_version: str   # ex.: "6.10.2" — registrar manualmente (a CLI não expõe isso de forma limpa via -output json)
    jar_sha256: str          # provenance — calculado uma vez no momento do download, nunca recalculado silenciosamente
    fhir_version: str = "4.0.1"
    ig_packages: Tuple[str, ...] = ()  # ex.: ("hl7.terminology#7.3.0", "hl7.fhir.uv.extensions#5.3.0") — pinados, não 'latest'
    no_http_access: bool = True
    tx_mode: str = "n/a"     # terminologia é responsabilidade de terminology.py, não deste avaliador estrutural
    java_bin: str = "java"
    timeout_seconds: float = 180.0


class HL7FhirValidatorCli:
    """
    Camada de I/O — chama o jar via subprocess. 'run' é injetável
    (default subprocess.run) especificamente para que os testes não
    precisem do jar real (~190MB) nem de uma JVM — ver
    tests/test_structural.py para os fakes usados."""

    def __init__(self, config: HL7ValidatorConfig, run: Callable[..., Any] = subprocess.run):
        self._config = config
        self._run = run

    def _build_args(self, in_path: str, out_path: str, profile: Optional[str]) -> List[str]:
        return self._build_args_multi([in_path], out_path, profile)

    def _build_args_multi(self, in_paths: List[str], out_path: str, profile: Optional[str]) -> List[str]:
        cfg = self._config
        args = [
            cfg.java_bin, "-jar", cfg.jar_path, *in_paths,
            "-version", cfg.fhir_version,
            "-tx", cfg.tx_mode,
            "-output", out_path,
            "-output-style", "json",
        ]
        if cfg.no_http_access:
            args.append("-no-http-access")
        for pkg in cfg.ig_packages:
            args += ["-ig", pkg]
        if profile:
            args += ["-profile", profile]
        return args

    def validate(self, resource: dict, profile: Optional[str] = None) -> ExternalStructuralResult:
        cfg = self._config
        with tempfile.TemporaryDirectory() as tmp:
            in_path = os.path.join(tmp, "resource.json")
            out_path = os.path.join(tmp, "result.json")
            Path(in_path).write_text(json.dumps(resource))
            args = self._build_args(in_path, out_path, profile)

            start = time.monotonic()
            try:
                proc = self._run(args, capture_output=True, text=True, timeout=cfg.timeout_seconds)
                exit_code = proc.returncode
                stdout, stderr = proc.stdout or "", proc.stderr or ""
                timed_out = False
            except subprocess.TimeoutExpired as e:
                exit_code = None
                stdout = (e.stdout or "") if isinstance(e.stdout, str) else ""
                stderr = (e.stderr or "") if isinstance(e.stderr, str) else ""
                timed_out = True
            duration_ms = (time.monotonic() - start) * 1000

            if timed_out:
                return ExternalStructuralResult(
                    execution_status=ExecutionStatus.FAILED, conformance_status=ConformanceStatus.UNKNOWN, issues=[],
                    validator_name=VALIDATOR_NAME, validator_version=cfg.validator_version, fhir_version=cfg.fhir_version,
                    profile=profile, duration_ms=duration_ms, raw_output=stdout + "\n" + stderr,
                    reason=f"validator timed out after {cfg.timeout_seconds}s", exit_code=None,
                )

            if os.path.exists(out_path):
                outcome_json = json.loads(Path(out_path).read_text())
                execution_status, conformance_status, issues, reason = classify_operation_outcome(outcome_json)
                return ExternalStructuralResult(
                    execution_status=execution_status, conformance_status=conformance_status, issues=issues,
                    validator_name=VALIDATOR_NAME, validator_version=cfg.validator_version, fhir_version=cfg.fhir_version,
                    profile=profile, duration_ms=duration_ms, raw_output=outcome_json, reason=reason, exit_code=exit_code,
                )

            stderr_text = stderr + "\n" + stdout
            execution_status, reason = classify_crash(stderr_text, exit_code if exit_code is not None else -1)
            return ExternalStructuralResult(
                execution_status=execution_status, conformance_status=ConformanceStatus.UNKNOWN, issues=[],
                validator_name=VALIDATOR_NAME, validator_version=cfg.validator_version, fhir_version=cfg.fhir_version,
                profile=profile, duration_ms=duration_ms, raw_output=stderr_text, reason=reason, exit_code=exit_code,
            )

    def validate_batch(self, resources: List[Tuple[str, dict]], profile: Optional[str] = None) -> "dict[str, ExternalStructuralResult]":
        """Validates MANY resources in ONE JVM invocation — confirmed live
        (2026-08-26): the CLI accepts multiple file arguments and returns a
        single `Bundle` of per-file `OperationOutcome` entries, each tagged
        via the `http://hl7.org/fhir/StructureDefinition/operationoutcome-file`
        extension naming the exact input path — that's how per-resource
        verdicts are recovered from one shared process. Startup/package-load
        (observed ~8s) is paid ONCE per call regardless of resource count,
        not once per resource — the actual per-resource validation work is
        comparatively negligible (observed ~0.05s/resource for small
        resources). This is what makes pilot-scale external evaluation
        (hundreds of resources) tractable as a POST-HOC batched pass instead
        of one JVM startup inline per condition per resource
        (EXPERIMENT_PROTOCOL.md roadmap step 7 — see run_pilot.py).

        `resources`: [(key, resource_dict), ...] — `key` is caller-chosen
        (never the resource's own id, which may collide/repeat across
        candidates) and is exactly what comes back as this dict's keys.

        Crash semantics (module docstring item 4) are PER-PROCESS, not
        per-resource: if the whole invocation crashes (e.g. one resource's
        profile is unresolvable), NO OperationOutcome is produced for
        ANYONE in this batch, and every key gets the SAME classify_crash
        verdict — this is exactly why callers (run_pilot.py) keep batches
        bounded to one candidate's own resources (a handful), not the whole
        pilot at once: a crash's blast radius is one candidate, recoverable
        by falling back to validate() per-resource for just that candidate,
        never losing a whole run's evidence to one bad resource."""
        cfg = self._config
        if not resources:
            return {}
        with tempfile.TemporaryDirectory() as tmp:
            paths: List[str] = []
            key_by_path: dict = {}
            for i, (key, resource) in enumerate(resources):
                p = os.path.join(tmp, f"{i}.json")
                Path(p).write_text(json.dumps(resource))
                paths.append(p)
                key_by_path[p] = key
            out_path = os.path.join(tmp, "result.json")
            args = self._build_args_multi(paths, out_path, profile)

            start = time.monotonic()
            try:
                proc = self._run(args, capture_output=True, text=True, timeout=cfg.timeout_seconds)
                exit_code = proc.returncode
                stdout, stderr = proc.stdout or "", proc.stderr or ""
                timed_out = False
            except subprocess.TimeoutExpired as e:
                exit_code = None
                stdout = (e.stdout or "") if isinstance(e.stdout, str) else ""
                stderr = (e.stderr or "") if isinstance(e.stderr, str) else ""
                timed_out = True
            duration_ms = (time.monotonic() - start) * 1000

            def _for_every_key(execution_status, conformance_status, reason, raw_output) -> "dict[str, ExternalStructuralResult]":
                return {
                    key: ExternalStructuralResult(
                        execution_status=execution_status, conformance_status=conformance_status, issues=[],
                        validator_name=VALIDATOR_NAME, validator_version=cfg.validator_version,
                        fhir_version=cfg.fhir_version, profile=profile, duration_ms=duration_ms,
                        raw_output=raw_output, reason=reason, exit_code=exit_code,
                    )
                    for _, key in key_by_path.items()
                }

            if timed_out:
                return _for_every_key(ExecutionStatus.FAILED, ConformanceStatus.UNKNOWN,
                                       f"validator timed out after {cfg.timeout_seconds}s", stdout + "\n" + stderr)

            if not os.path.exists(out_path):
                stderr_text = stderr + "\n" + stdout
                execution_status, reason = classify_crash(stderr_text, exit_code if exit_code is not None else -1)
                return _for_every_key(execution_status, ConformanceStatus.UNKNOWN, reason, stderr_text)

            output_json = json.loads(Path(out_path).read_text())
            per_path_outcome: dict = {}
            if output_json.get("resourceType") == "Bundle":
                for entry in output_json.get("entry", []):
                    r = entry.get("resource", {})
                    file_path = next(
                        (x.get("valueString") for x in r.get("extension", [])
                         if x.get("url", "").endswith("operationoutcome-file")), None,
                    )
                    if file_path is not None:
                        per_path_outcome[file_path] = r
            elif len(paths) == 1:
                # forma de arquivo único (mesmo shape que validate()) — só
                # possível quando o chamador passou um único recurso.
                per_path_outcome[paths[0]] = output_json

            results: dict = {}
            for p in paths:
                key = key_by_path[p]
                outcome_json = per_path_outcome.get(p)
                if outcome_json is None:
                    # Recurso ausente na saída em lote — nunca descartado
                    # silenciosamente: FAILED explícito, não um True por omissão.
                    results[key] = ExternalStructuralResult(
                        execution_status=ExecutionStatus.FAILED, conformance_status=ConformanceStatus.UNKNOWN,
                        issues=[], validator_name=VALIDATOR_NAME, validator_version=cfg.validator_version,
                        fhir_version=cfg.fhir_version, profile=profile, duration_ms=duration_ms,
                        raw_output=output_json, reason="recurso ausente na saída em lote do validador", exit_code=exit_code,
                    )
                    continue
                execution_status, conformance_status, issues, reason = classify_operation_outcome(outcome_json)
                results[key] = ExternalStructuralResult(
                    execution_status=execution_status, conformance_status=conformance_status, issues=issues,
                    validator_name=VALIDATOR_NAME, validator_version=cfg.validator_version,
                    fhir_version=cfg.fhir_version, profile=profile, duration_ms=duration_ms,
                    raw_output=outcome_json, reason=reason, exit_code=exit_code,
                )
            return results
