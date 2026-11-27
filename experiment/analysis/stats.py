# experiment/analysis/stats.py
"""
Pure Python standard-library statistical primitives for §8's analysis —
no numpy/scipy/statsmodels (see experiment/analysis/__init__.py's
docstring for why). Every function here implements a standard, named,
textbook procedure — nothing invented:

- Wilcoxon signed-rank test (paired, two-sided) — exact null distribution
  by direct enumeration (dynamic programming over the 2^n sign
  assignments) for n <= 25 with no ties among |differences|; normal
  approximation with the standard tie correction and continuity
  correction otherwise. Matches the same method scipy.stats.wilcoxon
  implements (verified against textbook worked examples in
  tests/test_stats.py, not against scipy itself — unavailable here).
- McNemar's exact test (paired binary, two discordant-pair counts) — exact
  binomial tail, matches statsmodels' mcnemar(exact=True).
- Holm–Bonferroni step-down correction for a family of p-values.
- Percentile cluster bootstrap — resamples CASES (the already-paired
  per-case differences) with replacement, per EXPERIMENT_PROTOCOL.md §8's
  "cluster bootstrap by case, never by raw execution." Deterministic given
  a fixed seed (frozen here at seed=1, mirroring the execution config's
  own frozen seed in EXPERIMENT_FREEZE.md, for a reproducible report).
"""
import math
import random
from typing import Callable, List, Optional, Sequence, Tuple

BOOTSTRAP_SEED = 1  # mirrors EXPERIMENT_FREEZE.md's frozen execution seed
N_BOOTSTRAP = 10_000


def _norm_sf(z: float) -> float:
    """Standard normal survival function P(Z > z), via math.erfc (stdlib,
    exact to double precision) — no scipy.stats.norm needed."""
    return 0.5 * math.erfc(z / math.sqrt(2))


def _ranks_with_ties(values: Sequence[float]) -> List[float]:
    """Average (mid) ranks, 1-indexed, standard tie handling."""
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        avg_rank = (i + 1 + j + 1) / 2.0
        for k in range(i, j + 1):
            ranks[order[k]] = avg_rank
        i = j + 1
    return ranks


def _exact_signed_rank_le(n: int, target: float) -> float:
    """P(W+ <= target) under the null, W+ = sum of a random subset of
    {1, ..., n} (each rank independently included with prob 0.5) — exact,
    via dynamic programming over achievable sums (dp[s] = #subsets summing
    to s), used only when n <= 25 and ranks are untied integers."""
    max_sum = n * (n + 1) // 2
    dp = [0] * (max_sum + 1)
    dp[0] = 1
    for r in range(1, n + 1):
        for s in range(max_sum, r - 1, -1):
            dp[s] += dp[s - r]
    total = 2 ** n
    cum = sum(dp[: int(math.floor(target)) + 1]) if target >= 0 else 0
    return cum / total


def wilcoxon_signed_rank(
    differences: Sequence[float],
) -> Tuple[Optional[float], Optional[float], int]:
    """Paired, two-sided Wilcoxon signed-rank test on `differences`
    (x_i - y_i per case). Zero differences are dropped (standard
    'wilcox' zero-method) — n_effective is what remains. Returns
    (statistic W+, two-sided p-value, n_effective); (None, None, 0) if
    n_effective == 0 (every paired difference was exactly zero — no
    evidence of any direction, not a p=1.0 assertion)."""
    nonzero = [d for d in differences if d != 0]
    n = len(nonzero)
    if n == 0:
        return None, None, 0

    abs_d = [abs(d) for d in nonzero]
    ranks = _ranks_with_ties(abs_d)
    w_pos = sum(r for r, d in zip(ranks, nonzero) if d > 0)

    has_ties = len(set(abs_d)) < n
    if n <= 25 and not has_ties:
        # exact: ranks are exactly {1, ..., n} in some order attached to
        # random signs; W+ is the sum of the positively-signed ranks.
        le = _exact_signed_rank_le(n, w_pos)
        # two-sided: 2 * min(P(W+ <= w), P(W+ >= w)), capped at 1.0
        ge = 1.0 - _exact_signed_rank_le(n, w_pos - 1)
        p = min(1.0, 2 * min(le, ge))
        return w_pos, p, n

    # Normal approximation with tie correction + continuity correction —
    # standard formula (e.g. Cureton 1967 / any nonparametrics textbook).
    mean_w = n * (n + 1) / 4.0
    tie_groups: dict = {}
    for v in abs_d:
        tie_groups[v] = tie_groups.get(v, 0) + 1
    tie_term = sum(t ** 3 - t for t in tie_groups.values())
    var_w = (n * (n + 1) * (2 * n + 1) - tie_term / 2.0) / 24.0
    if var_w <= 0:
        return w_pos, 1.0, n
    sd_w = math.sqrt(var_w)
    correction = 0.5 if w_pos > mean_w else (-0.5 if w_pos < mean_w else 0.0)
    z = (w_pos - mean_w - correction) / sd_w
    p = 2 * _norm_sf(abs(z))
    return w_pos, min(1.0, p), n


def mcnemar_exact(b: int, c: int) -> Tuple[int, Optional[float]]:
    """Exact McNemar test on discordant pair counts (b, c) — pairs where
    the first condition succeeded and the second didn't (b), and vice
    versa (c). n = b + c concordant-excluded pairs. Returns (n, p); p is
    None when n == 0 (no discordant pairs — undefined, not 1.0)."""
    n = b + c
    if n == 0:
        return 0, None
    lo = min(b, c)
    tail = sum(math.comb(n, i) for i in range(0, lo + 1)) / (2 ** n)
    p = min(1.0, 2 * tail)
    return n, p


def holm_correction(p_values: Sequence[Optional[float]]) -> List[Optional[float]]:
    """Holm–Bonferroni step-down correction. None entries (undefined
    p-value — e.g. zero discordant pairs) pass through unadjusted and are
    excluded from the family size used to correct the others; this
    matches treating an undefined test as absent from the family, not as
    p=0 or p=1."""
    indexed = [(i, p) for i, p in enumerate(p_values) if p is not None]
    m = len(indexed)
    out: List[Optional[float]] = list(p_values)
    if m == 0:
        return out
    indexed.sort(key=lambda ip: ip[1])
    running_max = 0.0
    for rank, (orig_i, p) in enumerate(indexed):
        adjusted = min(1.0, (m - rank) * p)
        running_max = max(running_max, adjusted)
        out[orig_i] = running_max
    return out


def bootstrap_ci(
    values: Sequence[float], stat_fn: Callable[[Sequence[float]], float] = None,
    n_boot: int = N_BOOTSTRAP, alpha: float = 0.05, seed: int = BOOTSTRAP_SEED,
) -> Tuple[float, float, float]:
    """Percentile cluster bootstrap: `values` is already one value per
    CASE (e.g. a per-case paired difference, or a per-case metric) —
    resampling this list with replacement IS the cluster-by-case bootstrap
    EXPERIMENT_PROTOCOL.md §8 requires (never resampling raw executions).
    Returns (point_estimate, ci_lo, ci_hi) at the given alpha (default
    95% CI). Deterministic for a fixed seed."""
    if stat_fn is None:
        stat_fn = lambda xs: sum(xs) / len(xs)  # noqa: E731
    n = len(values)
    point = stat_fn(values)
    if n == 0:
        return point, point, point
    rng = random.Random(seed)
    boots = []
    for _ in range(n_boot):
        sample = [values[rng.randrange(n)] for _ in range(n)]
        boots.append(stat_fn(sample))
    boots.sort()
    lo_idx = int((alpha / 2) * n_boot)
    hi_idx = int((1 - alpha / 2) * n_boot) - 1
    hi_idx = min(hi_idx, n_boot - 1)
    return point, boots[lo_idx], boots[hi_idx]
