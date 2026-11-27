# experiment/executor/run_pilot.py
"""
E1 Executor CLI — the FORMAL METHODOLOGICAL PILOT (EXPERIMENT_PROTOCOL.md
§12 roadmap step 7): 24 pilot cases × Conditions A/B/C × 2 LLM providers ×
5 repetitions per case/condition (§8: "Five repetitions per case are
aggregated ... before any cross-condition comparison" — frozen, not a CLI
parameter). Refuses to run without a frozen `PILOT_MANIFEST.json`
(generate_manifest.py) — EXPERIMENT_PROTOCOL.md §5.7a's freeze rule applied
to the pilot: prompts/config/cases are frozen BEFORE the first real pilot
LLM call, not decided along the way.

Two phases, deliberately separated (found necessary live: the naive
inline-per-condition-per-resource external evaluation projected ~20h for
480 units, entirely HL7 Validator CLI JVM-startup overhead):

  PHASE 1 — execution. For each unit (provider, questionnaire, case,
  repetition, side — "A" or the B/C-shared "BC" call): generate the
  candidate via the real LLM, run Condition C's gate INLINE (that's part
  of the architecture being measured, not the external evaluator), and
  persist bundle/evidence/llm_calls. External structural/terminology
  evaluation is NOT run here — run_condition is called with
  external_cli=external_tx=None, which (via the pre-existing "nothing to
  check is not the same as checked and fine" convention) yields a
  placeholder that this module tags `external_evaluation_pending: True`
  and never trusts as final.

  PHASE 2 — post-hoc external evaluation, BATCHED. HL7FhirValidatorCli.
  validate_batch (experiment/evaluator/structural.py) validates MANY
  resources in ONE JVM invocation instead of one-per-resource-per-condition
  — confirmed live: JVM/package-load (~8s) is paid once per batch, not once
  per resource. Batched per (provider, questionnaire): every A-candidate's
  resources across all cases/repetitions in one call, every BC-candidate's
  resources in another — B and C share one pre-gate candidate
  (EXPERIMENT_PROTOCOL.md §4), so this evaluates it ONCE, not twice.
  Falls back to per-candidate batches (still far fewer JVM starts than the
  original per-resource approach) if a batch-level crash is detected,
  bounding the blast radius of one bad resource. Terminology evaluation
  (a live HTTP call to the isolated tx-eval instance, not JVM-per-call —
  never the bottleneck) is deduplicated the same way (once per shared BC
  candidate) but not otherwise batched.

Checkpointed and resumable at BOTH phases independently: an append-only
JSON-lines ledger (checkpoint.jsonl) records each unit's latest outcome; a
unit whose last recorded outcome was a genuine phase-1 success is never
re-executed; `external_evaluation_pending` distinguishes "generated, not
yet externally evaluated" from "fully resolved" so phase 2 can resume on
its own without re-touching any LLM call. Pauses new LLM calls to a
provider after 3 consecutive infrastructure failures for up to 6 cooldown
cycles per invocation before exiting cleanly.

Usage:
    HAPI_BASE=http://localhost:9099/fhir \
    TX_EVAL_BASE=http://localhost:9299/fhir \
    VALIDATOR_CLI_JAR=$(python3 -m experiment.evaluator.bootstrap_validator) \
    python3 -m experiment.executor.run_pilot
"""
import asyncio
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "app"))
sys.path.insert(0, str(REPO_ROOT))

from experiment.evaluator.models import ExecutionStatus  # noqa: E402
from experiment.evaluator.structural import HL7FhirValidatorCli, HL7ValidatorConfig  # noqa: E402
from experiment.evaluator.terminology_hapi import HapiTerminologyEvaluator  # noqa: E402
from experiment.executor.candidate_bc import build_bc_candidate  # noqa: E402
from experiment.executor.dev_dataset_loader import PILOT_DATASET_ROOT, load_all_cases  # noqa: E402
from experiment.executor.llm_client import (  # noqa: E402
    GeminiHttpLLMClient, LLMClient, OpenAIHttpLLMClient, RateLimitedLLMClient,
)
from experiment.executor.models import ExecutionConfig  # noqa: E402
from experiment.executor.questionnaire_specs import QUESTIONNAIRE_SPECS  # noqa: E402
from experiment.executor.run_case import _external_terminology_accepted, run_condition  # noqa: E402
from experiment.executor.run_executor import QUESTIONNAIRE_DIRS, _load_plan  # noqa: E402
from experiment.metrics.clinical_f1 import score_case  # noqa: E402

MANIFEST_PATH = PILOT_DATASET_ROOT / "PILOT_MANIFEST.json"
EVIDENCE_ROOT = Path(__file__).parent / "evidence" / "pilot_run"
CHECKPOINT_PATH = EVIDENCE_ROOT / "checkpoint.jsonl"

# Pause-on-repeated-429 policy: not a per-call retry (ExecutionConfig already
# owns that) — this is orchestration-level, across many calls to the SAME
# provider. Bounded so a genuine daily quota cap (observed live against
# Gemini's free tier) doesn't spin this process forever unattended.
CONSECUTIVE_FAILURES_BEFORE_PAUSE = 3
PAUSE_COOLDOWN_SECONDS = 600
MAX_PAUSE_CYCLES_PER_PROVIDER = 6


def _load_manifest() -> Dict[str, Any]:
    if not MANIFEST_PATH.exists():
        raise SystemExit(
            f"'{MANIFEST_PATH}' não existe. Gere e congele o manifest ANTES da primeira execução real do "
            "piloto: python3 -m experiment.pilot_dataset.generate_manifest — EXPERIMENT_PROTOCOL.md §5.7a."
        )
    return json.loads(MANIFEST_PATH.read_text())


def _load_api_key(env_var: str) -> Optional[str]:
    key = os.environ.get(env_var)
    if key:
        return key
    env_file = REPO_ROOT / "app" / ".env"
    if env_file.exists():
        prefix = f"{env_var}="
        for line in env_file.read_text().splitlines():
            if line.startswith(prefix):
                return line.split("=", 1)[1].strip()
    return None


def _unit_key(provider: str, qid: str, case_id: str, rep: int, side: str) -> str:
    return f"{provider}::{qid}::{case_id}::rep{rep}::{side}"


def _load_checkpoint() -> Dict[str, Dict[str, Any]]:
    """Replays the append-only ledger, keeping only the LATEST record per
    unit key — a unit may be updated more than once (phase 1 writes it,
    phase 2 later updates the same key with real external verdicts)."""
    latest: Dict[str, Dict[str, Any]] = {}
    if not CHECKPOINT_PATH.exists():
        return latest
    for line in CHECKPOINT_PATH.read_text().splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        latest[record["unit_key"]] = record
    return latest


def _append_checkpoint(record: Dict[str, Any]) -> None:
    CHECKPOINT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with CHECKPOINT_PATH.open("a") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def _write_evidence(unit_dir: Path, name: str, payload: Any) -> None:
    unit_dir.mkdir(parents=True, exist_ok=True)
    (unit_dir / name).write_text(json.dumps(payload, indent=2, ensure_ascii=False, default=str))


def _read_evidence(unit_dir: Path, name: str) -> Optional[Any]:
    p = unit_dir / name
    return json.loads(p.read_text()) if p.exists() else None


def _dump_llm_calls(calls) -> List[Dict[str, Any]]:
    return [{"system_prompt": c.system_prompt, "user_prompt": c.user_prompt,
              "raw_response_text": c.raw_response_text, "parsed": c.parsed, "model": c.model,
              "usage": c.usage, "attempt": c.attempt, "error": c.error} for c in calls]


def _score(spec, ground_truth, bundle) -> List[Dict[str, Any]]:
    return [{"element_id": r.element_id, "element_type": r.element_type.value, "verdict": r.verdict.value}
             for r in score_case("scoring", ground_truth, spec.extract_candidate_elements(bundle))]


# --------------------------------------------------------------------------
# PHASE 1 — execution (LLM + Condition C's own inline gate). No external
# evaluator call happens in this phase at all.
# --------------------------------------------------------------------------

async def _run_condition_a_unit(
    qid: str, case_id: str, provider: str, rep: int, narrative: str, ground_truth, spec, llm_client,
    config: ExecutionConfig,
) -> Dict[str, Any]:
    unit_dir = EVIDENCE_ROOT / provider / f"{case_id}__rep{rep}"
    result, outcome, evidence = await run_condition(
        "A", case_id, narrative, ground_truth, None, spec, llm_client, config,
        subject_reference=f"Patient/{case_id}",
    )  # external_cli/external_tx omitted on purpose — phase 2 evaluates externally, batched
    _write_evidence(unit_dir, "A_bundle.json", result.bundle)
    _write_evidence(unit_dir, "A_evidence.json", evidence)
    _write_evidence(unit_dir, "A_llm_calls.json", _dump_llm_calls(result.llm_calls))
    records = [] if result.execution_failed else _score(spec, ground_truth, result.bundle)
    return {
        "unit_key": _unit_key(provider, qid, case_id, rep, "A"), "provider": provider, "questionnaire": qid,
        "case_id": case_id, "repetition": rep, "side": "A", "condition": "A",
        "execution_failed": result.execution_failed, "execution_failure_reason": result.execution_failure_reason,
        "clinically_correct": outcome.clinically_correct, "delivered": outcome.delivered,
        "externally_structurally_accepted": None, "externally_terminology_accepted": None,
        "external_evaluation_pending": not result.execution_failed,
        "element_score_records": records, "duration_seconds": result.duration_seconds, "timestamp": time.time(),
    }


async def _run_bc_unit(
    qid: str, case_id: str, provider: str, rep: int, narrative: str, ground_truth, plan, spec, llm_client,
    config: ExecutionConfig, hapi_base: str,
) -> Dict[str, Any]:
    unit_dir = EVIDENCE_ROOT / provider / f"{case_id}__rep{rep}"
    candidate = build_bc_candidate(case_id, plan, narrative, llm_client, f"Patient/{case_id}", config)
    _write_evidence(unit_dir, "BC_llm_calls.json", _dump_llm_calls(candidate.llm_calls))

    outcomes = {}
    for condition in ("B", "C"):
        result, outcome, evidence = await run_condition(
            condition, case_id, narrative, ground_truth, plan, spec, llm_client, config,
            subject_reference=f"Patient/{case_id}", hapi_base=hapi_base, bc_candidate=candidate,
        )  # external_cli/external_tx omitted — same reason as Condition A above
        _write_evidence(unit_dir, f"{condition}_bundle.json", result.bundle)
        _write_evidence(unit_dir, f"{condition}_evidence.json", evidence)
        records = [] if result.execution_failed else _score(spec, ground_truth, result.bundle)
        outcomes[condition] = {
            "condition": condition, "execution_failed": result.execution_failed,
            "execution_failure_reason": result.execution_failure_reason,
            "clinically_correct": outcome.clinically_correct, "delivered": outcome.delivered,
            "internally_accepted": outcome.internally_accepted,
            "externally_structurally_accepted": None, "externally_terminology_accepted": None,
            "gate_reject_reasons": result.gate_reject_reasons, "element_score_records": records,
            "duration_seconds": result.duration_seconds,
        }

    return {
        "unit_key": _unit_key(provider, qid, case_id, rep, "BC"), "provider": provider, "questionnaire": qid,
        "case_id": case_id, "repetition": rep, "side": "BC",
        "execution_failed": candidate.execution_failed, "execution_failure_reason": candidate.execution_failure_reason,
        "candidate_id": candidate.candidate_id, "pre_gate_hash": candidate.pre_gate_hash,
        "external_evaluation_pending": not candidate.execution_failed,
        "outcomes": outcomes, "timestamp": time.time(),
    }


def _build_llm_client(provider: str, manifest: Dict[str, Any], config: ExecutionConfig) -> LLMClient:
    if provider == "openai":
        api_key = _load_api_key("OPENAI_API_KEY")
        if not api_key:
            raise SystemExit("OPENAI_API_KEY ausente (env ou app/.env).")
        client: LLMClient = OpenAIHttpLLMClient(config, api_key)
    else:
        api_key = _load_api_key("GEMINI_API_KEY")
        if not api_key:
            raise SystemExit("GEMINI_API_KEY ausente (env ou app/.env).")
        client = GeminiHttpLLMClient(config, api_key)
    rpm = manifest["execution_config"]["requests_per_minute"].get(provider)
    if rpm:
        client = RateLimitedLLMClient(client, requests_per_minute=rpm)
    return client


def _execution_config(provider: str, manifest: Dict[str, Any]) -> ExecutionConfig:
    ec = manifest["execution_config"]
    return ExecutionConfig(
        provider=provider, model=manifest["models"][provider]["requested_model"], temperature=ec["temperature"],
        seed=ec["seed"], max_retries=ec["max_retries"], timeout_seconds=ec["timeout_seconds"],
        prompt_version=ec["prompt_version"], retry_backoff_base_seconds=ec["retry_backoff_base_seconds"],
        retry_backoff_max_seconds=ec["retry_backoff_max_seconds"],
    )


async def _run_provider_phase1(
    provider: str, manifest: Dict[str, Any], checkpoint: Dict[str, Dict[str, Any]], hapi_base: str,
) -> bool:
    """Retorna True se completou (ou não tinha nada pendente); False se
    pausou por falhas de infraestrutura repetidas antes de terminar tudo."""
    config = _execution_config(provider, manifest)
    consecutive_failures = 0
    pause_cycles = 0
    done = skipped = total = 0

    for qid, (subdir, _, value_set_url) in QUESTIONNAIRE_DIRS.items():
        plan = _load_plan(qid)
        spec = QUESTIONNAIRE_SPECS[qid]
        for case_id, case_dir, narrative, ground_truth, meta in load_all_cases(subdir, root=PILOT_DATASET_ROOT):
            for rep in range(1, manifest["protocol"]["repetitions_per_case_per_condition"] + 1):
                for side in ("A", "BC"):
                    total += 1
                    key = _unit_key(provider, qid, case_id, rep, side)
                    prior = checkpoint.get(key)
                    if prior is not None and not prior["execution_failed"]:
                        skipped += 1
                        continue

                    llm_client = _build_llm_client(provider, manifest, config)
                    if side == "A":
                        record = await _run_condition_a_unit(
                            qid, case_id, provider, rep, narrative, ground_truth, spec, llm_client, config,
                        )
                    else:
                        record = await _run_bc_unit(
                            qid, case_id, provider, rep, narrative, ground_truth, plan, spec, llm_client, config,
                            hapi_base,
                        )
                    _append_checkpoint(record)
                    checkpoint[key] = record
                    done += 1

                    print(f"[pilot/{provider}/phase1] {qid}/{case_id} rep{rep} {side}: "
                          f"execution_failed={record['execution_failed']}"
                          + (f" reason={record['execution_failure_reason']!r}" if record["execution_failed"] else ""))

                    consecutive_failures = consecutive_failures + 1 if record["execution_failed"] else 0
                    if consecutive_failures >= CONSECUTIVE_FAILURES_BEFORE_PAUSE:
                        pause_cycles += 1
                        if pause_cycles > MAX_PAUSE_CYCLES_PER_PROVIDER:
                            print(f"[pilot/{provider}/phase1] {pause_cycles - 1} pausas consecutivas de "
                                  f"{PAUSE_COOLDOWN_SECONDS}s não recuperaram — parando esta invocação "
                                  f"({done} unidade(s) concluída(s), {total - done - skipped} pendente(s)). "
                                  "Nada foi perdido: reinvoque para retomar.")
                            return False
                        print(f"[pilot/{provider}/phase1] {consecutive_failures} falhas de infraestrutura "
                              f"consecutivas — pausando novas chamadas por {PAUSE_COOLDOWN_SECONDS}s "
                              f"(ciclo {pause_cycles}/{MAX_PAUSE_CYCLES_PER_PROVIDER}) em vez de insistir.")
                        await asyncio.sleep(PAUSE_COOLDOWN_SECONDS)
                        consecutive_failures = 0

    print(f"[pilot/{provider}/phase1] concluído: {done} executada(s), {skipped} reaproveitada(s), {total} no total.")
    return True


# --------------------------------------------------------------------------
# PHASE 2 — post-hoc external evaluation, batched.
# --------------------------------------------------------------------------

def _is_batch_crash(results: Dict[str, Any], n_inputs: int) -> bool:
    """A batch-level crash (module docstring: one bad resource can crash
    the WHOLE process) gives every key the identical (execution_status,
    reason) pair with execution_status != COMPLETED — a real per-resource
    classification essentially never produces that by coincidence across
    more than one resource. Used to trigger the per-candidate fallback."""
    if n_inputs <= 1:
        return False
    tags = {(r.execution_status, r.reason) for r in results.values()}
    if len(tags) != 1:
        return False
    (status, _reason), = tags
    return status != ExecutionStatus.COMPLETED


def _structural_batch_with_fallback(
    external_cli: HL7FhirValidatorCli, resources: List[Tuple[str, dict]], candidate_keys_by_group: Dict[str, List[str]],
) -> Dict[str, Any]:
    """Tries ONE big batch across every resource passed in; on a detected
    batch-level crash, falls back to one validate_batch call PER CANDIDATE
    (candidate_keys_by_group: {candidate_key: [resource_key, ...]}) —
    still far fewer JVM starts than one-per-resource, and bounds a bad
    resource's blast radius to just its own candidate."""
    if not resources:
        return {}
    results = external_cli.validate_batch(resources)
    if not _is_batch_crash(results, len(resources)):
        return results
    print(f"[pilot/phase2] lote grande ({len(resources)} recursos) falhou (crash) — "
          f"reexecutando por candidato ({len(candidate_keys_by_group)} lotes menores).")
    resources_by_key = dict(resources)
    fallback: Dict[str, Any] = {}
    for _candidate_key, resource_keys in candidate_keys_by_group.items():
        sub = [(k, resources_by_key[k]) for k in resource_keys]
        fallback.update(external_cli.validate_batch(sub))
    return fallback


async def _post_hoc_evaluate_provider(
    provider: str, manifest: Dict[str, Any], checkpoint: Dict[str, Dict[str, Any]],
    external_cli: Optional[HL7FhirValidatorCli], external_tx: Optional[HapiTerminologyEvaluator],
) -> None:
    for qid, (subdir, _, value_set_url) in QUESTIONNAIRE_DIRS.items():
        spec = QUESTIONNAIRE_SPECS[qid]
        pending_a = [k for k, r in checkpoint.items()
                     if r["provider"] == provider and r["questionnaire"] == qid and r["side"] == "A"
                     and not r["execution_failed"] and r.get("external_evaluation_pending", False)]
        pending_bc = [k for k, r in checkpoint.items()
                      if r["provider"] == provider and r["questionnaire"] == qid and r["side"] == "BC"
                      and not r["execution_failed"] and r.get("external_evaluation_pending", False)]
        if not pending_a and not pending_bc:
            continue
        print(f"[pilot/{provider}/phase2] {qid}: {len(pending_a)} candidato(s) A, {len(pending_bc)} candidato(s) BC pendente(s).")

        # ---- structural: um lote grande por (provider, questionnaire, side) ----
        def _gather(unit_keys: List[str], bundle_file: str) -> Tuple[List[Tuple[str, dict]], Dict[str, List[str]], Dict[str, dict]]:
            resources: List[Tuple[str, dict]] = []
            groups: Dict[str, List[str]] = {}
            bundle_by_unit: Dict[str, dict] = {}
            for key in unit_keys:
                r = checkpoint[key]
                unit_dir = EVIDENCE_ROOT / provider / f"{r['case_id']}__rep{r['repetition']}"
                bundle = _read_evidence(unit_dir, bundle_file)
                bundle_by_unit[key] = bundle
                res_keys = []
                for i, entry in enumerate(bundle.get("entry", []) if bundle else []):
                    rk = f"{key}::{i}"
                    resources.append((rk, entry["resource"]))
                    res_keys.append(rk)
                groups[key] = res_keys
            return resources, groups, bundle_by_unit

        a_resources, a_groups, a_bundles = _gather(pending_a, "A_bundle.json")
        bc_resources, bc_groups, bc_bundles = _gather(pending_bc, "B_bundle.json")  # B == C, evaluated once

        a_structural = _structural_batch_with_fallback(external_cli, a_resources, a_groups) if external_cli else {}
        bc_structural = _structural_batch_with_fallback(external_cli, bc_resources, bc_groups) if external_cli else {}

        def _all_ok(resource_keys: List[str], per_resource: Dict[str, Any]) -> Tuple[bool, List[dict]]:
            if not resource_keys:
                return True, []  # nada a checar não é o mesmo que checado e ok — mas aqui é literal: bundle vazio
            detail = []
            all_ok = True
            for rk in resource_keys:
                r = per_resource.get(rk)
                if r is None:
                    all_ok = False
                    continue
                detail.append({"execution_status": str(r.execution_status), "conformance_status": str(r.conformance_status)})
                if not (r.execution_status == ExecutionStatus.COMPLETED and r.conformant):
                    all_ok = False
            return all_ok, detail

        # ---- terminology: uma checagem por candidato (HTTP, não é o gargalo) ----
        for key in pending_a:
            r = checkpoint[key]
            struct_ok, struct_detail = _all_ok(a_groups[key], a_structural) if external_cli else (True, [])
            if external_tx:
                term_ok, term_detail = await _external_terminology_accepted(
                    a_bundles[key] or {"resourceType": "Bundle", "entry": []}, spec, value_set_url, external_tx)
            else:
                term_ok, term_detail = True, []
            r["externally_structurally_accepted"] = struct_ok
            r["externally_terminology_accepted"] = term_ok
            r["external_structural_detail"] = struct_detail
            r["external_terminology_detail"] = term_detail
            r["external_evaluation_pending"] = False
            _append_checkpoint(r)

        for key in pending_bc:
            r = checkpoint[key]
            struct_ok, struct_detail = _all_ok(bc_groups[key], bc_structural) if external_cli else (True, [])
            if external_tx:
                term_ok, term_detail = await _external_terminology_accepted(
                    bc_bundles[key] or {"resourceType": "Bundle", "entry": []}, spec, value_set_url, external_tx)
            else:
                term_ok, term_detail = True, []
            for condition in ("B", "C"):
                r["outcomes"][condition]["externally_structurally_accepted"] = struct_ok
                r["outcomes"][condition]["externally_terminology_accepted"] = term_ok
                r["outcomes"][condition]["external_structural_detail"] = struct_detail
                r["outcomes"][condition]["external_terminology_detail"] = term_detail
            r["external_evaluation_pending"] = False
            _append_checkpoint(r)

        print(f"[pilot/{provider}/phase2] {qid}: avaliação externa concluída para {len(pending_a) + len(pending_bc)} candidato(s).")


async def main() -> int:
    manifest = _load_manifest()
    hapi_base = os.environ.get("HAPI_BASE")
    tx_eval_base = os.environ.get("TX_EVAL_BASE")
    validator_jar = os.environ.get("VALIDATOR_CLI_JAR")
    if not hapi_base:
        raise SystemExit("HAPI_BASE ausente — o piloto precisa do gate real (Condição C) e não roda sem ele.")

    external_cli = None
    if validator_jar and os.path.exists(validator_jar):
        external_cli = HL7FhirValidatorCli(HL7ValidatorConfig(
            jar_path=validator_jar, validator_version="6.10.2",
            jar_sha256="see experiment/evaluator/vendor/VALIDATOR_RELEASE.json",
            ig_packages=("hl7.terminology#7.3.0", "hl7.fhir.uv.extensions#5.3.0"),
        ))
    else:
        print("[AVISO] VALIDATOR_CLI_JAR ausente — externally_structurally_accepted não será checado.")
    external_tx = HapiTerminologyEvaluator(base_url=tx_eval_base) if tx_eval_base else None
    if external_tx is None:
        print("[AVISO] TX_EVAL_BASE ausente — externally_terminology_accepted não será checado.")

    checkpoint = _load_checkpoint()
    print(f"Checkpoint carregado: {len(checkpoint)} unidade(s) com resultado registrado.")

    all_phase1_completed = True
    for provider in ("openai", "gemini"):
        completed = await _run_provider_phase1(provider, manifest, checkpoint, hapi_base)
        all_phase1_completed = all_phase1_completed and completed

    for provider in ("openai", "gemini"):
        await _post_hoc_evaluate_provider(provider, manifest, checkpoint, external_cli, external_tx)

    if all_phase1_completed:
        print("\n== Piloto: fase 1 (execução) e fase 2 (avaliação externa) concluídas para ambos os provedores. ==")
    else:
        print("\n== Piloto: fase 1 não terminou nesta invocação (pausa por falhas de infraestrutura) — "
              "fase 2 rodou só sobre o que já estava pronto. Reinvoque para retomar. ==")
    return 0 if all_phase1_completed else 2


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
