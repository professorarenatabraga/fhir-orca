# experiment/analysis/loader.py
"""
Reads a checkpoint.jsonl-shaped raw execution ledger (the same shape
run_pilot.py produces — EXPERIMENT_PROTOCOL.md §12 roadmap step 7/10) and
aggregates it to CASE level, per EXPERIMENT_PROTOCOL.md §8's "experimental
unit = case... five repetitions per case are aggregated (e.g., per-case
mean F1, per-case proportion-accepted) before any cross-condition
comparison." One CaseRow per (provider, questionnaire, case_id,
condition) — exactly the granularity the pairwise A/B/C statistical tests
in run_analysis.py consume.

Deliberately mirrors experiment/pilot_dataset/summarize_pilot.py's own
raw-ledger reading convention (last JSON line per unit_key wins — phase 1
writes a pending record, phase 2 appends the resolved one) rather than
importing it, to avoid coupling this frozen analysis script to a sibling
script that was never meant to be a library. No metric is computed from
scratch here beyond simple per-case aggregation (mean/proportion) — every
per-execution verdict is read from experiment/metrics' own already-scored
element_score_records / OutputOutcome shape, unchanged.
"""
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from experiment.metrics.clinical_f1 import ElementScoreRecord, ElementVerdict, precision_recall_f1
from experiment.metrics.normalization import ElementType
from experiment.metrics.safety import OutputOutcome, case_is_clinically_correct

_VERDICT = {v.value: v for v in ElementVerdict}
_ETYPE = {t.value: t for t in ElementType}
CONDITIONS = ("A", "B", "C")


@dataclass
class CaseRow:
    """One (provider, questionnaire, case_id, condition) cell — the row
    granularity §8's pairwise tests operate on. 'case_key' is
    (provider, questionnaire, case_id): the join key across the three
    conditions for a paired case-level comparison."""
    provider: str
    questionnaire: str
    case_id: str
    condition: str
    n_reps_total: int
    n_execution_failed: int
    f1_per_rep: List[float] = field(default_factory=list)
    clinically_correct_per_rep: List[bool] = field(default_factory=list)
    delivered_per_rep: List[bool] = field(default_factory=list)
    externally_accepted_per_rep: List[bool] = field(default_factory=list)  # candidate-level (§5.5.2)
    unsafe_persistent_per_rep: List[bool] = field(default_factory=list)  # delivered AND NOT externally_accepted
    structurally_accepted_when_delivered: List[bool] = field(default_factory=list)  # only among delivered reps
    terminology_accepted_when_delivered: List[bool] = field(default_factory=list)  # only among delivered reps
    internally_accepted_per_rep: List[Optional[bool]] = field(default_factory=list)  # C only
    duration_seconds_per_rep: List[float] = field(default_factory=list)

    @property
    def case_key(self):
        return (self.provider, self.questionnaire, self.case_id)

    @property
    def n_valid(self) -> int:
        return self.n_reps_total - self.n_execution_failed

    def mean(self, values: List[float]) -> Optional[float]:
        return (sum(values) / len(values)) if values else None

    @property
    def f1_mean(self) -> Optional[float]:
        return self.mean(self.f1_per_rep)

    @property
    def clinically_correct_rate(self) -> Optional[float]:
        return self.mean([1.0 if v else 0.0 for v in self.clinically_correct_per_rep])

    @property
    def persistence_coverage(self) -> Optional[float]:
        return self.mean([1.0 if v else 0.0 for v in self.delivered_per_rep])

    @property
    def acceptance_coverage(self) -> Optional[float]:
        return self.mean([1.0 if v else 0.0 for v in self.externally_accepted_per_rep])

    @property
    def safe_usable_output_rate(self) -> Optional[float]:
        if not self.clinically_correct_per_rep:
            return None
        pairs = zip(self.clinically_correct_per_rep, self.externally_accepted_per_rep)
        return self.mean([1.0 if (c and e) else 0.0 for c, e in pairs])

    @property
    def unsafe_persistence_rate(self) -> Optional[float]:
        return self.mean([1.0 if v else 0.0 for v in self.unsafe_persistent_per_rep])

    @property
    def delivered_structural_conformance(self) -> Optional[float]:
        return self.mean([1.0 if v else 0.0 for v in self.structurally_accepted_when_delivered])

    @property
    def delivered_terminology_conformance(self) -> Optional[float]:
        return self.mean([1.0 if v else 0.0 for v in self.terminology_accepted_when_delivered])

    @property
    def duration_seconds_mean(self) -> Optional[float]:
        return self.mean(self.duration_seconds_per_rep)


def _load_raw_executions(checkpoint_path: Path) -> List[Dict[str, Any]]:
    """Same 'last line per unit_key wins' convention as summarize_pilot.py's
    _load_executions — checkpoint.jsonl is append-only; phase 2 (post-hoc
    external evaluation) appends the resolved record over phase 1's
    pending one, never rewrites the file."""
    latest: Dict[str, Dict[str, Any]] = {}
    for line in checkpoint_path.read_text().splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        latest[r["unit_key"]] = r

    executions: List[Dict[str, Any]] = []
    for r in latest.values():
        if r["side"] == "A":
            executions.append({
                "provider": r["provider"], "qid": r["questionnaire"], "case_id": r["case_id"], "rep": r["repetition"],
                "condition": "A", "execution_failed": r["execution_failed"],
                "clinically_correct": r.get("clinically_correct"), "delivered": r.get("delivered"),
                "internally_accepted": None,
                "ext_struct": r.get("externally_structurally_accepted"), "ext_term": r.get("externally_terminology_accepted"),
                "element_score_records": r.get("element_score_records") or [],
                "duration_seconds": r.get("duration_seconds"),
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
                    "duration_seconds": o.get("duration_seconds"),
                })
    return executions


def load_case_rows(checkpoint_path: Path) -> List[CaseRow]:
    """Groups the raw execution ledger into one CaseRow per
    (provider, questionnaire, case_id, condition), aggregating repetitions.
    execution_failed reps are excluded from every clinical/conformance
    aggregate (EXPERIMENT_PROTOCOL.md: 'retry policy = infrastructure
    failure only' — an infra failure is not a clinical verdict) but still
    counted in n_reps_total/n_execution_failed for execution_failure_rate
    reporting."""
    executions = _load_raw_executions(checkpoint_path)

    rows: Dict[tuple, CaseRow] = {}
    for e in executions:
        key = (e["provider"], e["qid"], e["case_id"], e["condition"])
        row = rows.setdefault(key, CaseRow(
            provider=e["provider"], questionnaire=e["qid"], case_id=e["case_id"], condition=e["condition"],
            n_reps_total=0, n_execution_failed=0,
        ))
        row.n_reps_total += 1
        if e["execution_failed"]:
            row.n_execution_failed += 1
            continue

        records = [
            ElementScoreRecord(case_id=e["case_id"], element_id=rec["element_id"],
                                element_type=_ETYPE[rec["element_type"]], verdict=_VERDICT[rec["verdict"]])
            for rec in e["element_score_records"]
        ]
        f1 = precision_recall_f1(records)[2]
        row.f1_per_rep.append(f1)
        row.clinically_correct_per_rep.append(case_is_clinically_correct(records))

        outcome = OutputOutcome(
            case_id=e["case_id"], condition=e["condition"], clinically_correct=e["clinically_correct"],
            externally_structurally_accepted=bool(e["ext_struct"]), externally_terminology_accepted=bool(e["ext_term"]),
            internally_accepted=e["internally_accepted"],
        )
        row.delivered_per_rep.append(outcome.delivered)
        row.externally_accepted_per_rep.append(outcome.externally_accepted)
        row.unsafe_persistent_per_rep.append(outcome.delivered and not outcome.externally_accepted)
        row.internally_accepted_per_rep.append(e["internally_accepted"])
        if outcome.delivered:
            row.structurally_accepted_when_delivered.append(outcome.externally_structurally_accepted)
            row.terminology_accepted_when_delivered.append(outcome.externally_terminology_accepted)
        if e["duration_seconds"] is not None:
            row.duration_seconds_per_rep.append(e["duration_seconds"])

    return list(rows.values())
