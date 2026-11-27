# experiment/executor/run_executor.py
"""
E1 Executor CLI — runs every case of one or more questionnaires' development
sets through Conditions A/B/C, saves full evidence, and reports
experiment/metrics' own aggregate metrics per condition. NOT the E1 pilot or
final run (EXPERIMENT_PROTOCOL.md §5.7a) — this is roadmap step 6's harness,
exercised here on the 9 development cases to find/fix harness bugs, per the
review round's explicit framing ("primeiro faça o harness funcionar nos 9
casos de development").

Usage:
    # harness-mechanics proof, no network, no real LLM (FakeLLMClient with a
    # canned "read the ground truth back" response per case):
    python3 -m experiment.executor.run_executor --llm fake --questionnaires q1,q2,q3

    # real run (needs OPENAI_API_KEY; app/.env is loaded if present):
    HAPI_BASE=http://localhost:9099/fhir \
    TX_EVAL_BASE=http://localhost:9299/fhir \
    VALIDATOR_CLI_JAR=$(python3 -m experiment.evaluator.bootstrap_validator) \
    python3 -m experiment.executor.run_executor --llm openai --model gpt-4o-mini

    # second provider, same shape (needs GEMINI_API_KEY; app/.env is loaded if present):
    HAPI_BASE=http://localhost:9099/fhir \
    TX_EVAL_BASE=http://localhost:9299/fhir \
    VALIDATOR_CLI_JAR=$(python3 -m experiment.evaluator.bootstrap_validator) \
    python3 -m experiment.executor.run_executor --llm gemini --model gemini-3.6-flash

Condition C's gate and every OutputOutcome's externally_*_accepted need a
live HAPI/external evaluators — without them, this prints a loud warning and
proceeds with externally_*_accepted=True (nothing checked, not "checked and
fine") and skips Condition C entirely (never fakes gate acceptance).
"""
import argparse
import asyncio
import json
import os
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "app"))
sys.path.insert(0, str(REPO_ROOT))

from src.models.interview import InterviewPlan  # noqa: E402
from src.services.definition_parser import parse_definition_extract  # noqa: E402
from src.services.plan_service import build_slots_from_questionnaire_items  # noqa: E402
from src.services.structure_definition_resolver import index_snapshot_elements, root_resource_type  # noqa: E402

from experiment.evaluator.structural import HL7FhirValidatorCli, HL7ValidatorConfig  # noqa: E402
from experiment.evaluator.terminology_hapi import HapiTerminologyEvaluator  # noqa: E402
from experiment.executor.candidate_bc import build_bc_candidate  # noqa: E402
from experiment.executor.dev_dataset_loader import (  # noqa: E402
    DEV_DATASET_ROOT, FINAL_DATASET_ROOT, PILOT_DATASET_ROOT, load_all_cases,
)
from experiment.executor.llm_client import (  # noqa: E402
    FakeLLMClient, GeminiHttpLLMClient, LLMClient, OpenAIHttpLLMClient, RateLimitedLLMClient,
)
from experiment.executor.models import ExecutionConfig  # noqa: E402
from experiment.executor.questionnaire_specs import QUESTIONNAIRE_SPECS  # noqa: E402
from experiment.executor.run_case import run_condition  # noqa: E402
from experiment.metrics.clinical_f1 import macro_f1, score_case  # noqa: E402
from experiment.metrics.safety import (  # noqa: E402
    delivered_structural_conformance, delivered_terminology_conformance,
    persistence_coverage, unsafe_persistence_rate,
)

CORE_DIR = REPO_ROOT / "app" / "src" / "services" / "fhir_r4_core"

QUESTIONNAIRE_DIRS = {
    "q1": ("q1_oral_cancer_risk", "Questionnaire-q1-oral-cancer-risk.json", None),
    "q2": ("q2_vital_signs", "Questionnaire-q2-vital-signs.json", None),
    "q3": ("q3_medication_history", "Questionnaire-q3-medication-history.json",
           "http://fhir-chat-orca.dev/fhir/ValueSet/q3-medications|1.0"),
}


def _sd(name: str):
    content = json.loads((CORE_DIR / f"StructureDefinition-{name}.json").read_text())
    return index_snapshot_elements(content), "vendored"


def _resolved_sds_for(qid: str) -> Dict[str, tuple]:
    if qid == "q1":
        return {
            "http://hl7.org/fhir/StructureDefinition/Patient": _sd("Patient"),
            "http://hl7.org/fhir/StructureDefinition/Observation": _sd("Observation"),
        }
    if qid == "q2":
        return {
            "http://hl7.org/fhir/StructureDefinition/Patient": _sd("Patient"),
            "http://hl7.org/fhir/StructureDefinition/Observation": _sd("Observation"),
        }
    return {
        "http://hl7.org/fhir/StructureDefinition/MedicationStatement": _sd("MedicationStatement"),
        "http://hl7.org/fhir/StructureDefinition/Dosage": _sd("Dosage"),
        "http://hl7.org/fhir/StructureDefinition/CodeableConcept": _sd("CodeableConcept"),
    }


def _resolved_valuesets_for(qid: str, questionnaire_dir: Path) -> Dict[str, tuple]:
    if qid != "q3":
        return {}
    vs = json.loads((questionnaire_dir / "ValueSet-q3-medications.json").read_text())
    concepts = vs["compose"]["include"][0]["concept"]
    system = vs["compose"]["include"][0]["system"]
    return {
        "http://fhir-chat-orca.dev/fhir/ValueSet/q3-medications|1.0": (
            [{"system": system, "code": c["code"], "display": c["display"]} for c in concepts], "local-fallback",
        ),
    }


def _load_plan(qid: str) -> InterviewPlan:
    """PROTOCOL_AMENDMENT_006.md: espelha src.services.plan_service.
    PlanService.get_plan_from_questionnaire_url's handling of a
    definitionExtract on the Questionnaire ROOT (not just on an item) —
    this harness loader used to skip that entirely (never called
    parse_definition_extract on the Questionnaire's own 'extension', never
    populated InterviewPlan.root_extraction), so a Questionnaire like Q1/
    Q2 with a root-level SDC scope for Patient still had its root-level
    slots (patient-name/patient-birthdate/patient-gender — outside any
    'group' item) default to extraction_semantics='legacy-definition-
    guided', same bug PlanService itself had before this amendment."""
    subdir, filename, _ = QUESTIONNAIRE_DIRS[qid]
    q_dir = REPO_ROOT / "experiment" / "questionnaires" / subdir
    questionnaire = json.loads((q_dir / filename).read_text())
    resolved_sds = _resolved_sds_for(qid)
    resolved_valuesets = _resolved_valuesets_for(qid, q_dir)

    root_extraction = parse_definition_extract(questionnaire.get("extension"))
    parent_extraction_semantics = "legacy-definition-guided"
    parent_group_target_profile = None
    parent_sdc_unsupported_features: List[str] = []
    if root_extraction is not None:
        found = resolved_sds.get(root_extraction.structure_definition_url)
        resolved_type = root_resource_type(found[0]) if found is not None else None
        if resolved_type is not None:
            root_extraction = root_extraction.model_copy(update={"resource_type": resolved_type})
            parent_extraction_semantics = "sdc-definition-extract"
            parent_group_target_profile = root_extraction.structure_definition_url
            parent_sdc_unsupported_features = list(root_extraction.unsupported_features)

    collected = []
    slots = build_slots_from_questionnaire_items(
        questionnaire["item"], resolved_valuesets, resolved_structure_defs=resolved_sds,
        collected_extract_values=collected, parent_extraction_semantics=parent_extraction_semantics,
        parent_group_target_profile=parent_group_target_profile,
        parent_sdc_unsupported_features=parent_sdc_unsupported_features,
    )
    return InterviewPlan(
        profile_url=f"{questionnaire['url']}|{questionnaire['version']}", slots=slots, group_extract_values=collected,
        root_extraction=root_extraction,
    )


def _fake_llm_for_case(ground_truth, plan: Optional[InterviewPlan], narrative: str, qid: str) -> FakeLLMClient:
    """Harness-mechanics proof: a FakeLLMClient that 'reads back' the ground
    truth for THIS case — proves routing/gating/scoring/evidence wiring end
    to end without claiming any real extraction result."""
    from experiment.executor.narrative_extractor import build_user_prompt as bc_prompt
    from experiment.executor.direct_fhir import build_user_prompt as a_prompt

    gt_by_id = {el.element_id: el.value for el in ground_truth}
    canned = {}

    if plan is not None:
        non_repeating = {}
        repeating: Dict[str, List[dict]] = {}
        for el_id, value in gt_by_id.items():
            if "[" in el_id:
                base, idx_s = el_id[:-1].split("[")
                idx = int(idx_s)
                group_key = ":".join(next(s.extraction_group_path for s in plan.slots if s.slot_id == base))
                repeating.setdefault(group_key, {})
                repeating[group_key].setdefault(idx, {})[base] = value.get("code") if isinstance(value, dict) else value
            else:
                non_repeating[el_id] = value.get("code") if isinstance(value, dict) else value
        bc_response = dict(non_repeating)
        for group_key, by_idx in repeating.items():
            bc_response[group_key] = [by_idx[i] for i in sorted(by_idx)]
        canned[bc_prompt(plan, narrative)] = bc_response

    spec = QUESTIONNAIRE_SPECS[qid]
    a_response = {"resourceType": "Bundle", "type": "collection", "entry": []}
    canned[a_prompt(spec.direct_fhir_instructions, narrative, "Patient/fake")] = a_response
    return FakeLLMClient(canned, default={})


def _dump_llm_calls(calls) -> str:
    return json.dumps(
        [{"system_prompt": c.system_prompt, "user_prompt": c.user_prompt,
          "raw_response_text": c.raw_response_text, "parsed": c.parsed, "model": c.model,
          "usage": c.usage, "attempt": c.attempt, "error": c.error} for c in calls],
        indent=2, ensure_ascii=False, default=str,
    )


# Conservative pacing default per provider — a margin under the observed
# hard cap (Gemini's free tier: 20 req/min for gemini-3.6-flash, confirmed
# live 2026-08-25 via a burst of smoke-test calls that tripped HTTP 429).
# None = unpaced (fake/openai, where no limit has been observed). Always
# overridable via --requests-per-minute.
_DEFAULT_REQUESTS_PER_MINUTE = {"gemini": 15.0}


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--llm", choices=["fake", "openai", "gemini"], default="fake")
    parser.add_argument("--model", default=None,
                         help="Defaults per --llm: gpt-4o-mini (openai), gemini-3.6-flash (gemini) — "
                              "gemini-2.5-flash returned HTTP 404 for this key as of 2026-08-25 "
                              "('no longer available to new users'), 3.6-flash is the current one.")
    parser.add_argument("--questionnaires", default="q1,q2,q3")
    parser.add_argument("--conditions", default="A,B,C")
    parser.add_argument("--dataset", choices=["dev", "pilot", "final"], default="dev",
                         help="'dev' (default, 9 cases, EXPERIMENT_PROTOCOL.md §12 step 5), "
                              "'pilot' (24 cases, disjoint, §5.7a), or "
                              "'final' (72 cases, disjoint from both — EXPERIMENT_FREEZE.md's N=72) — "
                              "the final set is NOT to be declared complete/reported before its own "
                              "dual-clinician + FHIR-expert review (§5.4) and freeze.")
    parser.add_argument("--requests-per-minute", type=float, default=None,
                         help="Explicit pacing cap for real LLM calls (RateLimitedLLMClient) — sleeps "
                              "BEFORE each call to stay under quota, distinct from the per-call retry/"
                              "backoff inside the client. Defaults per --llm (gemini: 15/min, a margin "
                              "under the observed 20/min free-tier cap); pass 0 to disable pacing entirely.")
    args = parser.parse_args()

    hapi_base = os.environ.get("HAPI_BASE")
    tx_eval_base = os.environ.get("TX_EVAL_BASE")
    validator_jar = os.environ.get("VALIDATOR_CLI_JAR")

    external_cli = None
    if validator_jar and os.path.exists(validator_jar):
        external_cli = HL7FhirValidatorCli(HL7ValidatorConfig(
            jar_path=validator_jar, validator_version="6.10.2",
            jar_sha256="see experiment/evaluator/vendor/VALIDATOR_RELEASE.json",
            ig_packages=("hl7.terminology#7.3.0", "hl7.fhir.uv.extensions#5.3.0"),
        ))
    else:
        print("[AVISO] VALIDATOR_CLI_JAR ausente — externally_structurally_accepted não será checado (fica True por padrão, não é o mesmo que 'checado e conforme').")

    external_tx = HapiTerminologyEvaluator(base_url=tx_eval_base) if tx_eval_base else None
    if external_tx is None:
        print("[AVISO] TX_EVAL_BASE ausente — externally_terminology_accepted não será checado.")

    conditions = args.conditions.split(",")
    if "C" in conditions and not hapi_base:
        print("[AVISO] HAPI_BASE ausente — Condição C (precisa do gate real) será PULADA, não fingida.")
        conditions = [c for c in conditions if c != "C"]

    env_var_by_provider = {"openai": "OPENAI_API_KEY", "gemini": "GEMINI_API_KEY"}
    default_model_by_provider = {"openai": "gpt-4o-mini", "gemini": "gemini-3.6-flash"}
    api_key = os.environ.get(env_var_by_provider.get(args.llm, ""))
    if args.llm in env_var_by_provider and not api_key:
        env_file = REPO_ROOT / "app" / ".env"
        if env_file.exists():
            prefix = f"{env_var_by_provider[args.llm]}="
            for line in env_file.read_text().splitlines():
                if line.startswith(prefix):
                    api_key = line.split("=", 1)[1].strip()

    model = args.model or default_model_by_provider.get(args.llm, "fake-deterministic")
    config = ExecutionConfig(
        provider=args.llm, model=(model if args.llm != "fake" else "fake-deterministic"),
        temperature=0.0, seed=1, max_retries=2, timeout_seconds=60.0, prompt_version="dev-1",
    )

    # dev's default stays experiment/executor/evidence/ (unchanged, already
    # documented in README.md/committed) — pilot/final each get their own
    # subdirectory so neither run ever overwrites another set's committed evidence.
    default_evidence_dir = Path(__file__).parent / "evidence" / (args.dataset if args.dataset != "dev" else "")
    evidence_dir = Path(os.environ.get("EXECUTOR_EVIDENCE_DIR", str(default_evidence_dir)))
    evidence_dir.mkdir(parents=True, exist_ok=True)

    requests_per_minute = args.requests_per_minute
    if requests_per_minute is None:
        requests_per_minute = _DEFAULT_REQUESTS_PER_MINUTE.get(args.llm)
    elif requests_per_minute <= 0:
        requests_per_minute = None  # --requests-per-minute 0 explicitly disables pacing

    all_outcomes = []
    all_records_by_case = {}
    per_case_summary = []
    # Execution failures (EXPERIMENT_PROTOCOL.md: "retry policy = infrastructure
    # failure only") are NEVER folded into F1/conformance/unsafe-persistence —
    # they're not a clinical verdict — but must still be counted and reported,
    # discriminated by questionnaire/LLM/condition, as an operational
    # availability statistic. See per_case_summary's own 'execution_failed'
    # field (kept there too) and the per-condition summary below.
    execution_log: List[Dict[str, object]] = []

    for qid in args.questionnaires.split(","):
        subdir, _, value_set_url = QUESTIONNAIRE_DIRS[qid]
        plan = _load_plan(qid) if qid != "__a_only__" else None
        spec = QUESTIONNAIRE_SPECS[qid]

        dataset_root = {"pilot": PILOT_DATASET_ROOT, "final": FINAL_DATASET_ROOT}.get(args.dataset, DEV_DATASET_ROOT)
        for case_id, case_dir, narrative, ground_truth, meta in load_all_cases(subdir, root=dataset_root):
            if args.llm == "fake":
                llm_client: LLMClient = _fake_llm_for_case(ground_truth, plan, narrative, qid)
            elif args.llm == "gemini":
                llm_client = GeminiHttpLLMClient(config, api_key)
            else:
                llm_client = OpenAIHttpLLMClient(config, api_key)
            if requests_per_minute is not None and args.llm != "fake":
                llm_client = RateLimitedLLMClient(llm_client, requests_per_minute=requests_per_minute)

            # EXPERIMENT_PROTOCOL.md §4: B and C run the identical model-guided
            # pipeline — built ONCE here (a single LLM call) and handed to both
            # conditions' run_condition below, never recomputed per condition
            # (see candidate_bc.py's docstring for why two independent calls
            # would only coincidentally agree, not share by construction).
            both_b_and_c = "B" in conditions and "C" in conditions
            bc_candidate = None
            if plan is not None and ("B" in conditions or "C" in conditions):
                bc_candidate = build_bc_candidate(case_id, plan, narrative, llm_client, f"Patient/{case_id}", config)
                if both_b_and_c:
                    (evidence_dir / f"{case_id}_BC_llm_calls.json").write_text(_dump_llm_calls(bc_candidate.llm_calls))

            for condition in conditions:
                cond_plan = plan if condition != "A" else None
                result, outcome, evidence = await run_condition(
                    condition, case_id, narrative, ground_truth, cond_plan, spec, llm_client, config,
                    subject_reference=f"Patient/{case_id}", hapi_base=hapi_base,
                    external_cli=external_cli, external_tx=external_tx, value_set_url=value_set_url,
                    bc_candidate=bc_candidate if condition in ("B", "C") else None,
                )

                execution_log.append({
                    "case_id": case_id, "condition": condition, "questionnaire": qid,
                    "provider": config.provider, "model": config.model,
                    "execution_failed": result.execution_failed,
                    "execution_failure_reason": result.execution_failure_reason,
                })
                if not result.execution_failed:
                    all_outcomes.append(outcome)
                    all_records_by_case[f"{case_id}:{condition}"] = score_case(
                        case_id, ground_truth, spec.extract_candidate_elements(result.bundle),
                    )

                per_case_summary.append({
                    "case_id": case_id, "condition": condition, "questionnaire": qid, "stratum": meta.get("stratum"),
                    "provider": config.provider, "model": config.model,
                    "execution_failed": result.execution_failed,
                    "execution_failure_reason": result.execution_failure_reason,
                    "clinically_correct": outcome.clinically_correct, "delivered": outcome.delivered,
                    "internally_accepted": outcome.internally_accepted,
                    "externally_structurally_accepted": outcome.externally_structurally_accepted,
                    "externally_terminology_accepted": outcome.externally_terminology_accepted,
                    "gate_reject_reasons": result.gate_reject_reasons,
                    "duration_seconds": result.duration_seconds,
                })
                (evidence_dir / f"{case_id}_{condition}_bundle.json").write_text(
                    json.dumps(result.bundle, indent=2, ensure_ascii=False, default=str))
                (evidence_dir / f"{case_id}_{condition}_evidence.json").write_text(
                    json.dumps(evidence, indent=2, ensure_ascii=False, default=str))
                # Raw LLM prompt/response, preserved verbatim (EXPERIMENT_PROTOCOL.md:
                # raw evidence before normalized verdict). B and C share ONE call
                # (written once above as {case_id}_BC_llm_calls.json when both are
                # in this run) — only write a per-condition file here for A, or for
                # B/C when the other of the pair wasn't run alongside it.
                if condition == "A" or not both_b_and_c:
                    (evidence_dir / f"{case_id}_{condition}_llm_calls.json").write_text(_dump_llm_calls(result.llm_calls))
                if result.execution_failed:
                    print(f"[{qid}] {case_id} / {condition}: EXECUTION_FAILED "
                          f"reason={result.execution_failure_reason!r}")
                else:
                    print(f"[{qid}] {case_id} / {condition}: clinically_correct={outcome.clinically_correct} "
                          f"delivered={outcome.delivered} ext_structural={outcome.externally_structurally_accepted} "
                          f"ext_terminology={outcome.externally_terminology_accepted}"
                          + (f" REJECT={result.gate_reject_reasons}" if result.gate_reject_reasons else ""))

    (evidence_dir / "00_per_case_summary.json").write_text(json.dumps(per_case_summary, indent=2, ensure_ascii=False))

    print("\n== Resumo por condição ==")
    for condition in conditions:
        log_c = [r for r in execution_log if r["condition"] == condition]
        failed_c = [r for r in log_c if r["execution_failed"]]
        outcomes_c = [o for o in all_outcomes if o.condition == condition]  # já exclui execution_failed
        if not log_c:
            continue
        print(f"\n-- Condição {condition} ({len(log_c)} execuções, {len(failed_c)} falha(s) de infraestrutura) --")
        print(f"  execution_failure_rate:             {len(failed_c) / len(log_c):.3f}"
              + ("  [reason(s): " + "; ".join(sorted({str(r["execution_failure_reason"])[:80] for r in failed_c})) + "]" if failed_c else ""))
        if not outcomes_c:
            print("  (nenhuma execução válida para métricas clínicas/conformidade — todas falharam por infraestrutura)")
            continue
        by_case_c = {key.split(":")[0]: recs for key, recs in all_records_by_case.items() if key.endswith(f":{condition}")}
        print(f"  macro F1 (candidato, {len(outcomes_c)} execução(ões) válida(s)): {macro_f1(by_case_c):.3f}")
        print(f"  persistence_coverage:               {persistence_coverage(outcomes_c):.3f}")
        print(f"  unsafe_persistence_rate:             {unsafe_persistence_rate(outcomes_c):.3f}")
        dsc = delivered_structural_conformance(outcomes_c)
        dtc = delivered_terminology_conformance(outcomes_c)
        print(f"  delivered_structural_conformance:    {dsc if dsc is None else round(dsc, 3)}")
        print(f"  delivered_terminology_conformance:   {dtc if dtc is None else round(dtc, 3)}")

    print(f"\nEvidências em: {evidence_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
