# experiment/pilot_dataset/summarize_pilot.py
"""
Reads experiment/executor/evidence/pilot_run/checkpoint.jsonl (the formal
pilot's full raw ledger — EXPERIMENT_PROTOCOL.md §12 roadmap step 7) and
produces a consolidated, descriptive summary: execution_failure_rate and
experiment/metrics' own (macro F1, persistence_coverage,
unsafe_persistence_rate, delivered_structural/terminology_conformance)
aggregates per (provider, condition) and per (questionnaire, provider,
condition).

Deliberately does NOT do the §8 mixed-effects analysis, per-case
repetition-aggregation, variance/effect-size estimate, or power
calculation — those are roadmap steps 8/9, decided jointly, not something
this script should silently commit to. Every execution here is treated as
its own data point (case_id + repetition), which is what the *_by_case
inputs experiment.metrics functions already expect — not a stand-in for
the eventual per-case-aggregated analysis.

Usage:
    python3 -m experiment.pilot_dataset.summarize_pilot
"""
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "app"))
sys.path.insert(0, str(REPO_ROOT))

from experiment.metrics.clinical_f1 import ElementScoreRecord, ElementVerdict, macro_f1  # noqa: E402
from experiment.metrics.normalization import ElementType  # noqa: E402
from experiment.metrics.safety import (  # noqa: E402
    OutputOutcome, delivered_structural_conformance, delivered_terminology_conformance,
    persistence_coverage, unsafe_persistence_rate,
)

CHECKPOINT = REPO_ROOT / "experiment/executor/evidence/pilot_run/checkpoint.jsonl"
OUT_PATH = Path(__file__).parent / "PILOT_RESULTS_SUMMARY.json"

_VERDICT = {v.value: v for v in ElementVerdict}
_ETYPE = {t.value: t for t in ElementType}
PROVIDERS = ("openai", "gemini")
CONDITIONS = ("A", "B", "C")
QIDS = ("q1", "q2", "q3")


def _load_executions() -> List[Dict[str, Any]]:
    latest: Dict[str, Dict[str, Any]] = {}
    for line in CHECKPOINT.read_text().splitlines():
        r = json.loads(line)
        latest[r["unit_key"]] = r

    executions = []
    for r in latest.values():
        if r["side"] == "A":
            executions.append({
                "provider": r["provider"], "qid": r["questionnaire"], "case_id": r["case_id"], "rep": r["repetition"],
                "condition": "A", "execution_failed": r["execution_failed"],
                "clinically_correct": r.get("clinically_correct"), "delivered": r.get("delivered"),
                "internally_accepted": None,
                "ext_struct": r.get("externally_structurally_accepted"), "ext_term": r.get("externally_terminology_accepted"),
                "element_score_records": r.get("element_score_records") or [],
            })
        else:
            for cond in ("B", "C"):
                o = r["outcomes"][cond]
                executions.append({
                    "provider": r["provider"], "qid": r["questionnaire"], "case_id": r["case_id"], "rep": r["repetition"],
                    "condition": cond, "execution_failed": r["execution_failed"],
                    "clinically_correct": o.get("clinically_correct"), "delivered": o.get("delivered"),
                    "internally_accepted": o.get("internally_accepted"),
                    "ext_struct": o.get("externally_structurally_accepted"), "ext_term": o.get("externally_terminology_accepted"),
                    "element_score_records": o.get("element_score_records") or [],
                })
    return executions


def _metrics_for(subset: List[Dict[str, Any]]) -> Dict[str, Any]:
    valid = [e for e in subset if not e["execution_failed"]]
    n_failed = len(subset) - len(valid)
    result: Dict[str, Any] = {"n_total": len(subset), "n_execution_failed": n_failed,
                               "execution_failure_rate": (n_failed / len(subset)) if subset else None}
    if not valid:
        return result

    by_case = {}
    for e in valid:
        key = f"{e['case_id']}__rep{e['rep']}"
        by_case[key] = [
            ElementScoreRecord(case_id=key, element_id=rec["element_id"], element_type=_ETYPE[rec["element_type"]],
                                verdict=_VERDICT[rec["verdict"]])
            for rec in e["element_score_records"]
        ]
    outcomes = [
        OutputOutcome(case_id=f"{e['case_id']}__rep{e['rep']}", condition=e["condition"],
                      clinically_correct=e["clinically_correct"], externally_structurally_accepted=e["ext_struct"],
                      externally_terminology_accepted=e["ext_term"], internally_accepted=e["internally_accepted"])
        for e in valid
    ]
    dsc = delivered_structural_conformance(outcomes)
    dtc = delivered_terminology_conformance(outcomes)
    result.update({
        "macro_f1": macro_f1(by_case),
        "persistence_coverage": persistence_coverage(outcomes),
        "unsafe_persistence_rate": unsafe_persistence_rate(outcomes),
        "delivered_structural_conformance": dsc,
        "delivered_terminology_conformance": dtc,
    })
    return result


def main() -> int:
    executions = _load_executions()
    summary: Dict[str, Any] = {
        "n_condition_level_executions": len(executions),
        "expected": 24 * len(CONDITIONS) * len(PROVIDERS) * 5,
        "by_provider_condition": {}, "by_questionnaire_provider_condition": {},
    }

    for provider in PROVIDERS:
        for cond in CONDITIONS:
            subset = [e for e in executions if e["provider"] == provider and e["condition"] == cond]
            summary["by_provider_condition"].setdefault(provider, {})[cond] = _metrics_for(subset)

    for qid in QIDS:
        for provider in PROVIDERS:
            for cond in CONDITIONS:
                subset = [e for e in executions if e["qid"] == qid and e["provider"] == provider and e["condition"] == cond]
                summary["by_questionnaire_provider_condition"].setdefault(qid, {}).setdefault(provider, {})[cond] = _metrics_for(subset)

    OUT_PATH.write_text(json.dumps(summary, indent=2, ensure_ascii=False))
    print(f"Resumo consolidado salvo em {OUT_PATH}")
    print(f"n_condition_level_executions={summary['n_condition_level_executions']} (esperado {summary['expected']})")
    for provider in PROVIDERS:
        for cond in CONDITIONS:
            m = summary["by_provider_condition"][provider][cond]
            print(f"  {provider:7s} {cond}: {json.dumps(m)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
