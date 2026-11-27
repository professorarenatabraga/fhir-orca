# experiment/analysis/tests/test_loader.py
"""Hand-checked aggregation correctness for loader.py, on a tiny synthetic
ledger (never the pilot or final dataset — see synthetic_fixtures.py)."""
import json
import math

from experiment.analysis.loader import load_case_rows


def _write(tmp_path, records):
    p = tmp_path / "checkpoint.jsonl"
    p.write_text("\n".join(json.dumps(r) for r in records) + "\n")
    return p


def _a_record(rep, case_id="c1", clinically_correct=True, ext_ok=True, execution_failed=False, duration=1.0):
    return {
        "unit_key": f"openai::qsyn::{case_id}::rep{rep}::A", "provider": "openai", "questionnaire": "qsyn",
        "case_id": case_id, "repetition": rep, "side": "A", "condition": "A",
        "execution_failed": execution_failed, "execution_failure_reason": ("boom" if execution_failed else None),
        "clinically_correct": clinically_correct, "delivered": True,
        "externally_structurally_accepted": ext_ok, "externally_terminology_accepted": True,
        "element_score_records": [
            {"element_id": "el-a", "element_type": "boolean",
             "verdict": "true_positive" if clinically_correct else "false_negative_missing"},
        ],
        "duration_seconds": duration,
    }


def test_execution_failed_reps_excluded_from_metrics_but_counted_in_totals(tmp_path):
    records = [_a_record(1), _a_record(2, execution_failed=True), _a_record(3)]
    p = _write(tmp_path, records)
    rows = load_case_rows(p)
    assert len(rows) == 1
    row = rows[0]
    assert row.n_reps_total == 3
    assert row.n_execution_failed == 1
    assert row.n_valid == 2
    # only reps 1 and 3 contribute -> f1_mean over 2 all-correct reps = 1.0
    assert math.isclose(row.f1_mean, 1.0, rel_tol=1e-9)


def test_f1_mean_averages_per_rep_f1_not_pooled_tp_fp_fn(tmp_path):
    # rep1: 2 elements, both true_positive -> F1=1.0.
    # rep2: 2 elements, 1 true_positive + 1 false_negative_missing ->
    #   TP=1, FP=0, FN=1 -> precision=1.0, recall=0.5, F1=2/3.
    # Per-case MEAN of per-rep F1 (§8's own worked example: "per-case mean
    # F1") = (1.0 + 2/3) / 2 = 5/6 - THIS is what f1_mean must equal.
    # A pooled/micro computation (TP=3,FP=0,FN=1 across both reps together)
    # would instead give F1 = 2*0.75*1/1.75 = 0.857..., a DIFFERENT number
    # - asserting the exact 5/6 value pins down which of the two this
    # aggregation actually does.
    rec1 = _a_record(1)
    rec1["element_score_records"] = [
        {"element_id": "el-a", "element_type": "boolean", "verdict": "true_positive"},
        {"element_id": "el-b", "element_type": "boolean", "verdict": "true_positive"},
    ]
    rec2 = _a_record(2)
    rec2["element_score_records"] = [
        {"element_id": "el-a", "element_type": "boolean", "verdict": "true_positive"},
        {"element_id": "el-b", "element_type": "boolean", "verdict": "false_negative_missing"},
    ]
    p = _write(tmp_path, [rec1, rec2])
    row = load_case_rows(p)[0]
    assert math.isclose(row.f1_mean, 5 / 6, rel_tol=1e-9)


def test_persistence_and_unsafe_persistence_rate_hand_computed(tmp_path):
    # 4 reps, all delivered (A has no gate). 3/4 externally accepted ->
    # unsafe_persistence_rate = 1/4 = 0.25 (delivered AND NOT accepted);
    # persistence_coverage = 4/4 = 1.0 (A always 'delivers').
    records = [
        _a_record(1, ext_ok=True), _a_record(2, ext_ok=True),
        _a_record(3, ext_ok=True), _a_record(4, ext_ok=False),
    ]
    p = _write(tmp_path, records)
    row = load_case_rows(p)[0]
    assert math.isclose(row.persistence_coverage, 1.0, rel_tol=1e-9)
    assert math.isclose(row.unsafe_persistence_rate, 0.25, rel_tol=1e-9)


def test_condition_c_delivered_only_when_internally_accepted(tmp_path):
    rec = {
        "unit_key": "openai::qsyn::c1::rep1::BC", "provider": "openai", "questionnaire": "qsyn",
        "case_id": "c1", "repetition": 1, "side": "BC", "execution_failed": False, "execution_failure_reason": None,
        "candidate_id": "x", "pre_gate_hash": "y", "outcomes": {
            "B": {"condition": "B", "execution_failed": False, "execution_failure_reason": None,
                  "clinically_correct": True, "delivered": True, "internally_accepted": None,
                  "externally_structurally_accepted": False, "externally_terminology_accepted": True,
                  "element_score_records": [{"element_id": "el-a", "element_type": "boolean", "verdict": "true_positive"}],
                  "duration_seconds": 0.0},
            "C": {"condition": "C", "execution_failed": False, "execution_failure_reason": None,
                  "clinically_correct": True, "delivered": False, "internally_accepted": False,
                  "externally_structurally_accepted": False, "externally_terminology_accepted": True,
                  "gate_reject_reasons": ["blocked"],
                  "element_score_records": [{"element_id": "el-a", "element_type": "boolean", "verdict": "true_positive"}],
                  "duration_seconds": 0.1},
        },
    }
    p = _write(tmp_path, [rec])
    rows = {r.condition: r for r in load_case_rows(p)}
    # B has no gate -> always delivered, even though externally rejected ->
    # counts as unsafe-persistent (1/1 rep).
    assert rows["B"].unsafe_persistence_rate == 1.0
    # C's gate correctly blocked it -> never delivered -> unsafe_persistence
    # is 0 (nothing delivered to be unsafe) and delivered_structural_
    # conformance is undefined (no delivered reps).
    assert rows["C"].unsafe_persistence_rate == 0.0
    assert rows["C"].delivered_structural_conformance is None
    assert rows["C"].persistence_coverage == 0.0
