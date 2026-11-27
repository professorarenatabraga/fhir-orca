# experiment/analysis/tests/test_mixed_model.py
"""Unit checks for mixed_model.py — needs pandas/statsmodels, skipped
(not failed) on the bare host. Run inside experiment/analysis/Dockerfile's
image (see experiment/analysis/README.md)."""
import math

import pytest

pytest.importorskip("pandas")
pytest.importorskip("statsmodels")

from experiment.analysis.loader import CaseRow
from experiment.analysis.mixed_model import build_pairwise_frame, fit_mixed_model, log_transform, logit


def test_logit_hand_computed():
    assert math.isclose(logit(0.5), 0.0, abs_tol=1e-9)
    assert logit(0.9) > 0
    assert logit(0.1) < 0
    assert math.isclose(logit(0.9), -logit(0.1), rel_tol=1e-9)  # symmetry


def test_logit_continuity_correction_at_boundaries():
    # exact 0/1 must not raise (math.log(0) domain error) - clipped instead.
    lo, hi = logit(0.0), logit(1.0)
    assert math.isfinite(lo) and math.isfinite(hi)
    assert lo < 0 < hi


def test_log_transform_hand_computed():
    assert math.isclose(log_transform(1.0), 0.0, abs_tol=1e-9)
    assert math.isclose(log_transform(math.e), 1.0, rel_tol=1e-9)


def _row(provider, qid, case_id, condition, value, jitter=0.0):
    r = CaseRow(provider=provider, questionnaire=qid, case_id=case_id, condition=condition,
                n_reps_total=5, n_execution_failed=0)
    # small per-rep jitter around `value`, clipped to (0, 1) - a fixture
    # with LITERALLY zero within-case residual variance is a genuine MLE
    # degenerate case (nothing left for the random-intercept variance to
    # explain), not a realistic case-level outcome - real per-case F1
    # always has some rep-to-rep spread.
    import random
    rng = random.Random(hash((provider, case_id, condition)) & 0xFFFFFFFF)
    r.f1_per_rep = [min(0.999, max(0.001, value + jitter * rng.uniform(-1, 1))) for _ in range(5)]
    return r


def test_build_pairwise_frame_excludes_cases_missing_either_side():
    rows = [
        _row("openai", "qsyn", "c1", "A", 0.5), _row("openai", "qsyn", "c1", "B", 0.9),
        _row("openai", "qsyn", "c2", "A", 0.5),  # no B for c2 -> excluded
    ]
    df = build_pairwise_frame(rows, "B", "A", lambda r: r.f1_mean, transform="logit")
    assert df["case"].nunique() == 1
    assert len(df) == 2  # one row per condition for the one included case


def test_fit_mixed_model_recovers_known_effect():
    rows = []
    # 20 cases per provider, B clearly higher F1 than A, no LLM effect.
    for provider in ("openai", "gemini"):
        for i in range(20):
            case_id = f"c{i}"
            rows.append(_row(provider, "qsyn", case_id, "A", 0.5, jitter=0.1))
            rows.append(_row(provider, "qsyn", case_id, "B", 0.95, jitter=0.03))
    df = build_pairwise_frame(rows, "B", "A", lambda r: r.f1_mean, transform="logit")
    fit = fit_mixed_model(df, ref_architecture="A")
    assert fit["converged"] is True
    assert fit["architecture_coef"] > 0
    assert fit["architecture_p"] < 0.001
    assert "llm_interaction_p" in fit
    assert fit["llm_interaction_p"] > 0.05  # no LLM effect engineered -> should not be significant at the conventional threshold


def test_fit_mixed_model_handles_insufficient_data_gracefully():
    fit = fit_mixed_model(build_pairwise_frame([], "B", "A", lambda r: r.f1_mean, transform="logit"), "A")
    assert fit["n_cases"] == 0
    assert "note" in fit
