# experiment/analysis/tests/test_stats.py
"""Hand-computed / textbook-verified checks for the pure-Python
statistical primitives (no scipy/statsmodels available to cross-check
against in this environment — see experiment/analysis/__init__.py)."""
import math

from experiment.analysis.stats import (
    bootstrap_ci, holm_correction, mcnemar_exact, wilcoxon_signed_rank,
)


def test_wilcoxon_exact_hand_computed_n3():
    # abs diffs = [1,2,3] -> ranks exactly [1,2,3] (no ties). Positive
    # diffs at ranks 1 and 3 -> W+ = 4. Full 8-outcome enumeration by hand
    # (see stats.py's docstring derivation) gives p = 0.75 exactly.
    w, p, n = wilcoxon_signed_rank([1, -2, 3])
    assert n == 3
    assert w == 4
    assert math.isclose(p, 0.75, rel_tol=1e-9)


def test_wilcoxon_exact_symmetric_median_case():
    # abs diffs = [1,2,3], positive at rank1 and rank2 negative... choose
    # signs giving W+ = 3 (median of the null distribution, mean=3): e.g.
    # ranks {1,2} positive, {3} negative -> W+=3.
    w, p, n = wilcoxon_signed_rank([1, 2, -3])
    assert w == 3
    # exactly at the null mean (n(n+1)/4 = 3) -> P(W+<=3)=P(W+>=3)=5/8 by
    # the hand enumeration in stats.py's docstring; two-sided p = 2*5/8,
    # capped at 1.0.
    assert math.isclose(p, 1.0, rel_tol=1e-9)


def test_wilcoxon_all_zero_differences_undefined():
    w, p, n = wilcoxon_signed_rank([0, 0, 0])
    assert (w, p, n) == (None, None, 0)


def test_wilcoxon_drops_zero_differences_from_n():
    # one zero diff dropped -> n=3 behaves exactly like the n=3 case above.
    w, p, n = wilcoxon_signed_rank([1, -2, 3, 0])
    assert n == 3
    assert w == 4
    assert math.isclose(p, 0.75, rel_tol=1e-9)


def test_wilcoxon_normal_approx_used_for_large_n():
    # n=30 (> the exact-method cutoff of 25), all consistently positive ->
    # should reject the null (small p), and the code path taken must be
    # the normal approximation, not a crash.
    diffs = [i + 0.1 for i in range(1, 31)]  # all positive, no ties
    w, p, n = wilcoxon_signed_rank(diffs)
    assert n == 30
    assert p < 0.001


def test_mcnemar_exact_hand_computed():
    # b=1, c=9, n=10: tail = (C(10,0)+C(10,1)) / 2^10 = 11/1024;
    # p = 2*11/1024 = 11/512 exactly.
    n, p = mcnemar_exact(1, 9)
    assert n == 10
    assert math.isclose(p, 11 / 512, rel_tol=1e-12)


def test_mcnemar_symmetric_in_b_c():
    n1, p1 = mcnemar_exact(3, 7)
    n2, p2 = mcnemar_exact(7, 3)
    assert n1 == n2
    assert math.isclose(p1, p2, rel_tol=1e-12)


def test_mcnemar_zero_discordant_pairs_undefined():
    n, p = mcnemar_exact(0, 0)
    assert (n, p) == (0, None)


def test_mcnemar_equal_counts_not_significant():
    n, p = mcnemar_exact(5, 5)
    assert n == 10
    assert math.isclose(p, 1.0, rel_tol=1e-9)


def test_holm_correction_hand_computed():
    # Worked example (see stats.py test derivation in the review that
    # added this test): sorted p-values [0.005, 0.01, 0.03, 0.04] at
    # original indices [3, 0, 2, 1]; step-down multipliers (4,3,2,1) with
    # cumulative max enforced.
    p_values = [0.01, 0.04, 0.03, 0.005]
    adjusted = holm_correction(p_values)
    assert math.isclose(adjusted[0], 0.03, rel_tol=1e-9)
    assert math.isclose(adjusted[1], 0.06, rel_tol=1e-9)
    assert math.isclose(adjusted[2], 0.06, rel_tol=1e-9)
    assert math.isclose(adjusted[3], 0.02, rel_tol=1e-9)


def test_holm_correction_never_decreases_relative_order_below_raw():
    # A Holm-adjusted p-value is never smaller than its own raw p-value.
    p_values = [0.001, 0.2, 0.5, 0.049, 0.3]
    adjusted = holm_correction(p_values)
    for raw, adj in zip(p_values, adjusted):
        assert adj >= raw - 1e-12


def test_holm_correction_passes_through_none():
    p_values = [0.01, None, 0.02]
    adjusted = holm_correction(p_values)
    assert adjusted[1] is None
    assert adjusted[0] is not None and adjusted[2] is not None


def test_bootstrap_ci_deterministic_for_fixed_seed():
    values = [0.1, 0.5, 0.9, 0.3, 0.7, 0.2, 0.8, 0.4, 0.6, 1.0]
    r1 = bootstrap_ci(values, seed=1)
    r2 = bootstrap_ci(values, seed=1)
    assert r1 == r2


def test_bootstrap_ci_point_estimate_is_the_mean():
    values = [0.0, 1.0, 0.0, 1.0]
    point, lo, hi = bootstrap_ci(values, seed=1)
    assert math.isclose(point, 0.5, rel_tol=1e-9)
    assert lo <= point <= hi


def test_bootstrap_ci_degenerate_single_value_collapses():
    point, lo, hi = bootstrap_ci([0.42], seed=1)
    assert point == lo == hi == 0.42


def test_bootstrap_ci_all_equal_values_zero_width():
    point, lo, hi = bootstrap_ci([0.7, 0.7, 0.7, 0.7], seed=1)
    assert point == lo == hi == 0.7
