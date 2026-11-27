# experiment/analysis/tests/test_run_analysis.py
"""End-to-end checks against synthetic checkpoint ledgers ONLY (never the
pilot or final dataset — see synthetic_fixtures.py's own docstring and
EXPERIMENT_PROTOCOL.md §5.7a). Verifies the analysis script recovers a
KNOWN, engineered answer: significant in the 'effect' scenario (in the
correct direction), not significant in the 'null' scenario.

Needs pandas/statsmodels (the PRIMARY mixed-model analysis, §8) — skipped,
not failed, when run on the bare host (see experiment/analysis/README.md:
run this inside experiment/analysis/Dockerfile's image)."""
import pytest

pytest.importorskip("pandas")
pytest.importorskip("statsmodels")

from experiment.analysis.loader import load_case_rows
from experiment.analysis.run_analysis import analyze
from experiment.analysis.tests.synthetic_fixtures import write_synthetic_checkpoint


def test_engineered_effect_is_detected_h1_and_h2(tmp_path):
    p = tmp_path / "checkpoint.jsonl"
    write_synthetic_checkpoint(p, effect=True, n_cases=30, seed=7)
    rows = load_case_rows(p)
    report = analyze(rows)

    h1_primary = report["confirmatory_family"]["H1"]["primary_mixed_model"]
    assert h1_primary.get("n_cases", 0) > 0
    assert h1_primary["architecture_coef"] > 0  # logit(F1(B)) > logit(F1(A)), as engineered
    assert report["confirmatory_family"]["H1"]["holm_adjusted_p"] < 0.01

    h2 = report["confirmatory_family"]["H2"]
    assert h2["C_vs_A"]["primary_mixed_model"]["architecture_coef"] < 0  # logit(UPR(C)) < logit(UPR(A))
    assert h2["C_vs_B"]["primary_mixed_model"]["architecture_coef"] < 0
    assert h2["holm_adjusted_p"] < 0.05

    # secondary Wilcoxon replication should agree in direction with the
    # primary model, pooled and within BOTH providers separately.
    h1_wilcoxon = report["confirmatory_family"]["H1"]["secondary_wilcoxon"]
    assert h1_wilcoxon["pooled"]["mean_x"] > h1_wilcoxon["pooled"]["mean_y"]
    for provider in ("openai", "gemini"):
        assert h1_wilcoxon["by_provider"][provider]["mean_x"] > h1_wilcoxon["by_provider"][provider]["mean_y"]


def test_null_scenario_finds_nothing_significant(tmp_path):
    p = tmp_path / "checkpoint.jsonl"
    write_synthetic_checkpoint(p, effect=False, n_cases=30, seed=11)
    rows = load_case_rows(p)
    report = analyze(rows)

    h1 = report["confirmatory_family"]["H1"]
    h2 = report["confirmatory_family"]["H2"]
    # Not a tautology that null data always yields p>0.05 (false positives
    # happen ~5% of the time by design) - but at these effect sizes (none
    # engineered) and this seed, both should clear a generous 0.2 bar,
    # which is what actually matters for this smoke test: the script must
    # NOT manufacture significance out of pure noise.
    assert h1["holm_adjusted_p"] is None or h1["holm_adjusted_p"] > 0.2
    # H2's null fixture gives C a gate that literally never rejects
    # anything -> C's per-rep outcomes are byte-identical to B's (same
    # shared candidate, nothing filtered) -> the model may fail to fit
    # (zero within-case variance on one side) or find nothing -> either
    # None or a large p is the correct, non-fabricated outcome.
    assert h2["holm_adjusted_p"] is None or h2["holm_adjusted_p"] > 0.2


def test_holm_correction_applied_within_each_family(tmp_path):
    p = tmp_path / "checkpoint.jsonl"
    write_synthetic_checkpoint(p, effect=True, n_cases=30, seed=7)
    report = analyze(load_case_rows(p))
    h1 = report["confirmatory_family"]["H1"]
    h2 = report["confirmatory_family"]["H2"]
    # Holm-adjusted p is never smaller than the raw p it was derived from.
    assert h1["holm_adjusted_p"] >= h1["raw_p"] - 1e-9
    assert h2["holm_adjusted_p"] >= h2["raw_p"] - 1e-9
    # the two families are corrected independently (2 tests vs 5 tests) -
    # confirmed structurally: confirmatory holds exactly {H1, H2}.
    assert report["confirmatory_family"]["holm_correction_across"] == ["H1", "H2"]
    assert len(report["secondary_family"]["holm_correction_across"]) == 5


def test_h3_h4_undefined_when_nothing_delivered(tmp_path):
    # A pathological ledger where C's gate rejects literally everything -
    # H3/H4's C-side metric is None for every case -> the pairwise
    # comparison must report n_cases=0, never crash or fabricate a value.
    import json
    lines = []
    for rep in range(1, 6):
        lines.append({
            "unit_key": f"openai::qsyn::c1::rep{rep}::BC", "provider": "openai", "questionnaire": "qsyn",
            "case_id": "c1", "repetition": rep, "side": "BC", "execution_failed": False,
            "execution_failure_reason": None, "candidate_id": "x", "pre_gate_hash": "y",
            "outcomes": {
                "B": {"condition": "B", "execution_failed": False, "execution_failure_reason": None,
                      "clinically_correct": True, "delivered": True, "internally_accepted": None,
                      "externally_structurally_accepted": True, "externally_terminology_accepted": True,
                      "element_score_records": [{"element_id": "el-a", "element_type": "boolean", "verdict": "true_positive"}],
                      "duration_seconds": 0.0},
                "C": {"condition": "C", "execution_failed": False, "execution_failure_reason": None,
                      "clinically_correct": True, "delivered": False, "internally_accepted": False,
                      "externally_structurally_accepted": True, "externally_terminology_accepted": True,
                      "gate_reject_reasons": ["always_blocks"],
                      "element_score_records": [{"element_id": "el-a", "element_type": "boolean", "verdict": "true_positive"}],
                      "duration_seconds": 0.1},
            },
        })
    p = tmp_path / "checkpoint.jsonl"
    p.write_text("\n".join(json.dumps(r) for r in lines) + "\n")
    report = analyze(load_case_rows(p))
    h3 = report["secondary_family"]["H3"]
    assert h3["C_vs_B"]["primary_mixed_model"].get("n_cases", 0) == 0
    assert h3["iut_p_pooled"] is None
    assert h3["holm_adjusted_p"] is None  # undefined p passes through holm_correction untouched, never fabricated
