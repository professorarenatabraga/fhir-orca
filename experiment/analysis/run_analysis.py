# experiment/analysis/run_analysis.py
"""
EXPERIMENT_PROTOCOL.md §8's analysis script — frozen per §5.7a before the
final test set is opened (roadmap step 9, EXPERIMENT_FREEZE.md's
"Analysis script" item). Reads a checkpoint.jsonl-shaped raw execution
ledger (experiment/analysis/loader.py), aggregates to case level, and runs
exactly the hypotheses in §4/§5.8 — nothing else.

*** Runs inside Docker — see Dockerfile / run_in_docker.sh ***
The PRIMARY analysis (§8: "mixed-effects model on case-aggregated
outcomes") needs numpy/pandas/scipy/statsmodels
(experiment/analysis/mixed_model.py), none of which the bare host
environment in this project has, or can install without root/apt or
overriding the package manager's externally-managed guard (neither
authorized). Rather than change the analysis METHOD to fit the
environment, the environment is isolated instead: this script is run
inside experiment/analysis/Dockerfile's image
(`experiment/analysis/run_in_docker.sh`), which installs exactly those
four packages and nothing else — the host's own Python is never touched.
Importing this module directly on the bare host will fail with
ImportError; that is the correct, honest failure, not a silent fallback
to a different statistical method.

*** Primary vs secondary, exactly as §8 states it ***
- PRIMARY: a mixed-effects model, `outcome ~ architecture * LLM + (1 |
  case)`, fit via statsmodels' MixedLM (experiment/analysis/
  mixed_model.py) — logit-transformed for every proportion outcome (H1,
  H2, H3, H4), log-transformed for H6's latency (§8 names both
  transforms explicitly for exactly these two data shapes). The
  architecture main-effect coefficient/p-value is the hypothesis's
  primary evidence; the architecture:LLM interaction p-value is the
  robustness/homogeneity check (large = the architectural effect does
  not depend on which LLM was used — EXPERIMENT_FREEZE.md's "LLM as
  robustness/generalization factor, never a comparison arm").
- SECONDARY/sanity-check (§8, verbatim): "McNemar's test (paired binary
  outcomes), Wilcoxon signed-rank test (paired continuous, non-normal
  metrics)" — on the SAME case-aggregated data, reported alongside the
  primary model as a non-parametric cross-check, run pooled and
  separately per LLM provider as an additional replication view. Neither
  feeds the confirmatory/secondary Holm corrections below — those use
  the primary mixed model's p-values only, per §8.

Confirmatory family (§8): H1, H2 — Holm-corrected across exactly these
two, using the PRIMARY mixed model's p-values. H2 (and H3/H4, same
compound "AND" shape: "C beats A AND C beats B") is reduced to one
p-value via the standard intersection-union test (IUT): p_H = max(p(C vs
A), p(C vs B)) — the classical way to test a compound "both must hold"
claim with one p-value.

Secondary/exploratory family (§8): H3, H4, H6 (latency — see the caveat
below), plus the B~=C candidate-level sanity checks (§4, Wilcoxon-only —
these are diagnostic checks, not §4/§5.8 hypotheses, so they are not
run through the mixed model) — Holm-corrected together, separately from
{H1, H2}, using the mixed model's p-values for H3/H4/H6 and the Wilcoxon
p-values for the two sanity checks.

*** H6 (latency) measurement caveat *** — read before reporting H6.
Condition A's `duration_seconds` includes its own real LLM call (A always
generates its own candidate). Condition B/C's `duration_seconds`
(run_case.py) is measured only AFTER the shared B/C candidate already
exists (candidate.llm_calls is reused, not re-timed) — so C's recorded
duration excludes the one real LLM call B/C's shared candidate needed,
including only the gate's own overhead (HAPI round-trip) plus scoring.
A vs C `duration_seconds` in this ledger are therefore NOT directly
comparable as total end-to-end latency; H6 here reports what the ledger
actually measures (C's gate/scoring overhead vs A's full single-call
latency) with this caveat attached to every H6 result, never silently.
Fixing the instrumentation itself would be a change to
experiment/executor/run_case.py's timing design — out of scope for this
analysis-script task (no architecture change authorized here).

Usage (via Docker — see run_in_docker.sh):
    experiment/analysis/run_in_docker.sh <checkpoint.jsonl> [--out report.json]
"""
import argparse
import json
import sys
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from experiment.analysis.loader import CaseRow, load_case_rows
from experiment.analysis.mixed_model import build_pairwise_frame, fit_mixed_model
from experiment.analysis.stats import bootstrap_ci, holm_correction, mcnemar_exact, wilcoxon_signed_rank

PROVIDERS = ("openai", "gemini")


# ---------------------------------------------------------------------------
# Pairing helpers
# ---------------------------------------------------------------------------

def _index_by_case_key(rows: Sequence[CaseRow]) -> Dict[Tuple, Dict[str, CaseRow]]:
    by_key: Dict[Tuple, Dict[str, CaseRow]] = {}
    for r in rows:
        by_key.setdefault(r.case_key, {})[r.condition] = r
    return by_key


def _paired_values(
    by_key: Dict[Tuple, Dict[str, CaseRow]], cond_x: str, cond_y: str,
    metric_fn: Callable[[CaseRow], Optional[float]], provider: Optional[str] = None,
) -> List[Tuple[Tuple, float, float]]:
    """One (case_key, x_value, y_value) per case where BOTH conditions
    have a defined metric value (None on either side excludes that case
    from this specific comparison — e.g. a case where C never delivered
    anything has no defined Delivered Structural Conformance for H3)."""
    out = []
    for key, by_cond in by_key.items():
        if provider is not None and key[0] != provider:
            continue
        rx, ry = by_cond.get(cond_x), by_cond.get(cond_y)
        if rx is None or ry is None:
            continue
        vx, vy = metric_fn(rx), metric_fn(ry)
        if vx is None or vy is None:
            continue
        out.append((key, vx, vy))
    return out


def _one_sided_p(two_sided_p: Optional[float], observed_diff_sign: Optional[float], hypothesized_positive: bool) -> Optional[float]:
    """Converts a two-sided p-value to one-sided, given the hypothesized
    direction of (x - y). hypothesized_positive=True means the hypothesis
    is 'x > y' (diff > 0); False means 'x < y' (diff < 0). Standard
    convention: half the two-sided p if the observed direction agrees
    with the hypothesis, else 1 minus half (strong non-evidence)."""
    if two_sided_p is None or observed_diff_sign is None:
        return None
    agrees = (observed_diff_sign > 0) == hypothesized_positive
    return min(1.0, two_sided_p / 2) if agrees else min(1.0, 1 - two_sided_p / 2)


# ---------------------------------------------------------------------------
# PRIMARY: mixed-effects model (§8)
# ---------------------------------------------------------------------------

def primary_mixed_model_comparison(
    rows: List[CaseRow], cond_x: str, cond_y: str, metric_fn: Callable[[CaseRow], Optional[float]],
    transform: str, hypothesized_positive: bool, label: str,
) -> Dict:
    """§8's PRIMARY analysis for one pairwise architecture comparison:
    fits `y ~ C(architecture, Treatment(cond_y)) * C(provider, Treatment('openai')) + (1|case)`
    on the transformed metric, so the architecture coefficient's sign
    matches the same (x - y) convention used everywhere else in this
    module. Returns the coefficient/p-value (main evidence), the
    architecture:provider interaction p-value (LLM-robustness check), and
    convergence diagnostics."""
    df = build_pairwise_frame(rows, cond_x, cond_y, metric_fn, transform=transform)
    fit = fit_mixed_model(df, ref_architecture=cond_y)
    p_one = _one_sided_p(fit.get("architecture_p"), fit.get("architecture_coef"), hypothesized_positive)
    return {"label": label, "transform": transform, **fit, "p_two_sided": fit.get("architecture_p"), "p_one_sided": p_one}


# ---------------------------------------------------------------------------
# SECONDARY/sanity-check: Wilcoxon signed-rank + McNemar (§8, verbatim)
# ---------------------------------------------------------------------------

def wilcoxon_comparison(
    pairs: List[Tuple[Tuple, float, float]], hypothesized_positive: bool, label: str,
) -> Dict:
    """x vs y paired comparison for one metric, one hypothesized direction
    of (x - y). Secondary/sanity-check per §8 (not the primary analysis —
    see primary_mixed_model_comparison above). Returns point estimates,
    Wilcoxon one-sided p, and a cluster (case) bootstrap CI on the mean
    difference (§8's separate, model-independent CI requirement)."""
    n = len(pairs)
    if n == 0:
        return {"label": label, "n_cases": 0, "note": "no case had both conditions defined for this metric"}
    diffs = [x - y for _, x, y in pairs]
    mean_x = sum(x for _, x, _ in pairs) / n
    mean_y = sum(y for _, _, y in pairs) / n
    w, p_two, n_eff = wilcoxon_signed_rank(diffs)
    p_one = _one_sided_p(p_two, sum(diffs) / n, hypothesized_positive)
    point, lo, hi = bootstrap_ci(diffs)
    return {
        "label": label, "n_cases": n, "n_nonzero_diffs": n_eff,
        "mean_x": mean_x, "mean_y": mean_y, "mean_diff": point,
        "diff_ci95": [lo, hi],
        "wilcoxon_W_plus": w, "p_two_sided": p_two, "p_one_sided": p_one,
    }


def _majority_bool(flags: Sequence[bool]) -> Optional[bool]:
    if not flags:
        return None
    return (sum(1 for f in flags if f) / len(flags)) >= 0.5


def mcnemar_comparison(
    by_key: Dict[Tuple, Dict[str, CaseRow]], cond_x: str, cond_y: str,
    binarize_fn: Callable[[CaseRow], Optional[bool]], hypothesized_positive: bool, label: str,
    provider: Optional[str] = None,
) -> Dict:
    """Secondary/sanity binarized check (§8: 'McNemar's test (paired
    binary outcomes)'), on the SAME case-aggregated data as the primary
    mixed model — a majority-of-5-repetitions vote per case per condition.
    hypothesized_positive=True means 'x succeeds more often than y'."""
    b = c = 0  # b: x succeeds, y doesn't; c: y succeeds, x doesn't
    n_pairs = 0
    for key, by_cond in by_key.items():
        if provider is not None and key[0] != provider:
            continue
        rx, ry = by_cond.get(cond_x), by_cond.get(cond_y)
        if rx is None or ry is None:
            continue
        bx, by_ = binarize_fn(rx), binarize_fn(ry)
        if bx is None or by_ is None:
            continue
        n_pairs += 1
        if bx and not by_:
            b += 1
        elif by_ and not bx:
            c += 1
    n_discordant, p_two = mcnemar_exact(b, c)
    p_one = _one_sided_p(p_two, float(b - c), hypothesized_positive) if p_two is not None else None
    return {
        "label": label, "n_pairs": n_pairs, "n_discordant": n_discordant,
        "x_wins": b, "y_wins": c, "p_two_sided": p_two, "p_one_sided": p_one,
    }


# ---------------------------------------------------------------------------
# Hypothesis wiring (§4/§5.8) — primary mixed model + secondary Wilcoxon replication
# ---------------------------------------------------------------------------

def _by_metric(metric_name: str) -> Callable[[CaseRow], Optional[float]]:
    return lambda row: getattr(row, metric_name)


def _majority_clinically_correct(row: CaseRow) -> Optional[bool]:
    return _majority_bool(row.clinically_correct_per_rep)


def _majority_safe(row: CaseRow) -> Optional[bool]:
    if not row.unsafe_persistent_per_rep:
        return None
    return not _majority_bool(row.unsafe_persistent_per_rep)


def _majority_structurally_conformant(row: CaseRow) -> Optional[bool]:
    return _majority_bool(row.structurally_accepted_when_delivered)


def _majority_terminology_conformant(row: CaseRow) -> Optional[bool]:
    return _majority_bool(row.terminology_accepted_when_delivered)


def _run_hypothesis(
    rows: List[CaseRow], by_key: Dict[Tuple, Dict[str, CaseRow]], cond_x: str, cond_y: str,
    metric_fn: Callable[[CaseRow], Optional[float]], transform: str, hypothesized_positive: bool, label: str,
) -> Dict:
    """One pairwise architecture comparison, primary + secondary, exactly
    as §8 splits them."""
    primary = primary_mixed_model_comparison(rows, cond_x, cond_y, metric_fn, transform, hypothesized_positive, label)
    secondary_pooled = wilcoxon_comparison(_paired_values(by_key, cond_x, cond_y, metric_fn), hypothesized_positive, label)
    secondary_by_provider = {
        p: wilcoxon_comparison(_paired_values(by_key, cond_x, cond_y, metric_fn, provider=p), hypothesized_positive, f"{label} [{p}]")
        for p in PROVIDERS
    }
    return {
        "primary_mixed_model": primary,
        "secondary_wilcoxon": {"pooled": secondary_pooled, "by_provider": secondary_by_provider},
    }


def analyze(rows: List[CaseRow]) -> Dict:
    by_key = _index_by_case_key(rows)

    # --- H1: B > A on Candidate Clinical F1 (§4) — proportion outcome -> logit ---
    h1 = _run_hypothesis(rows, by_key, "B", "A", _by_metric("f1_mean"), "logit", True, "H1: F1(B) > F1(A)")

    # --- H2: C < A and C < B on Unsafe Persistence Rate (§4/§5.5.2) —
    # compound "AND" claim, reduced via intersection-union test (IUT):
    # p_H2 = max(p(C<A), p(C<B)), using the PRIMARY model's p-values.
    h2_c_vs_a = _run_hypothesis(rows, by_key, "C", "A", _by_metric("unsafe_persistence_rate"), "logit", False, "H2: UPR(C) < UPR(A)")
    h2_c_vs_b = _run_hypothesis(rows, by_key, "C", "B", _by_metric("unsafe_persistence_rate"), "logit", False, "H2: UPR(C) < UPR(B)")
    h2_p_pooled = _iut_p(h2_c_vs_a["primary_mixed_model"], h2_c_vs_b["primary_mixed_model"])

    # --- H3: C > A and C > B on Delivered Structural Conformance (secondary) ---
    h3_c_vs_a = _run_hypothesis(rows, by_key, "C", "A", _by_metric("delivered_structural_conformance"), "logit", True, "H3: DSC(C) > DSC(A)")
    h3_c_vs_b = _run_hypothesis(rows, by_key, "C", "B", _by_metric("delivered_structural_conformance"), "logit", True, "H3: DSC(C) > DSC(B)")
    h3_p_pooled = _iut_p(h3_c_vs_a["primary_mixed_model"], h3_c_vs_b["primary_mixed_model"])

    # --- H4: C > A and C > B on Delivered Terminology Conformance (secondary) ---
    h4_c_vs_a = _run_hypothesis(rows, by_key, "C", "A", _by_metric("delivered_terminology_conformance"), "logit", True, "H4: DTC(C) > DTC(A)")
    h4_c_vs_b = _run_hypothesis(rows, by_key, "C", "B", _by_metric("delivered_terminology_conformance"), "logit", True, "H4: DTC(C) > DTC(B)")
    h4_p_pooled = _iut_p(h4_c_vs_a["primary_mixed_model"], h4_c_vs_b["primary_mixed_model"])

    # --- H6: latency overhead, C vs A (secondary hypothesis, positive
    # outcome -> log transform, per §8: "latency is plausibly log-normal").
    # No directional claim asserted as 'good'/'bad' — quantified only, per
    # §4's own H6 wording. See the measurement caveat in this module's
    # docstring.
    h6 = _run_hypothesis(rows, by_key, "C", "A", _by_metric("duration_seconds_mean"), "log", True, "H6: duration(C) vs duration(A) [caveat: not end-to-end comparable, see docstring]")

    # --- Secondary McNemar sanity checks (§8), same case-aggregated data ---
    h1_mcnemar = mcnemar_comparison(by_key, "B", "A", _majority_clinically_correct, True, "H1 McNemar: majority-correct(B) > majority-correct(A)")
    h2_mcnemar_a = mcnemar_comparison(by_key, "C", "A", _majority_safe, True, "H2 McNemar: majority-safe(C) > majority-safe(A)")
    h2_mcnemar_b = mcnemar_comparison(by_key, "C", "B", _majority_safe, True, "H2 McNemar: majority-safe(C) > majority-safe(B)")

    # --- B ~= C candidate-level sanity checks (§4) — NOT §4/§5.8
    # hypotheses, so NOT run through the primary mixed model; Wilcoxon-only,
    # exactly the diagnostic role §8 assigns them ("if either diverges
    # substantially, that is evidence of a harness bug, not governance").
    sanity_f1 = wilcoxon_comparison(_paired_values(by_key, "B", "C", _by_metric("f1_mean")), True, "sanity: F1(B) vs F1(C) [expected: no real difference]")
    sanity_suor = wilcoxon_comparison(_paired_values(by_key, "B", "C", _by_metric("safe_usable_output_rate")), True, "sanity: SafeUsableOutputRate(B) vs (C) [expected: no real difference]")

    # --- Confirmatory family: {H1, H2}, Holm across exactly these two,
    # using the PRIMARY mixed model's p-values (§8) ---
    confirmatory_raw_p = [h1["primary_mixed_model"].get("p_one_sided"), h2_p_pooled]
    confirmatory_adj_p = holm_correction(confirmatory_raw_p)

    # --- Secondary/exploratory family: H3, H4, H6 (primary model p's) +
    # both sanity checks (Wilcoxon p's) — Holm-corrected together, separate
    # from {H1, H2}.
    secondary_labels = ["H3", "H4", "H6", "sanity_B_eq_C_f1", "sanity_B_eq_C_safe_usable_output_rate"]
    secondary_raw_p = [h3_p_pooled, h4_p_pooled, h6["primary_mixed_model"].get("p_one_sided"),
                        sanity_f1.get("p_one_sided"), sanity_suor.get("p_one_sided")]
    secondary_adj_p = holm_correction(secondary_raw_p)

    # --- Descriptive-only (§5.5.2/§5.5.4 — never a hypothesis test) ---
    descriptive = _descriptive_metrics(rows)

    return {
        "confirmatory_family": {
            "holm_correction_across": ["H1", "H2"],
            "H1": {**h1, "mcnemar_secondary": h1_mcnemar, "raw_p": confirmatory_raw_p[0], "holm_adjusted_p": confirmatory_adj_p[0]},
            "H2": {
                "C_vs_A": h2_c_vs_a, "C_vs_B": h2_c_vs_b,
                "mcnemar_secondary": {"C_vs_A": h2_mcnemar_a, "C_vs_B": h2_mcnemar_b},
                "iut_p_pooled": h2_p_pooled, "raw_p": confirmatory_raw_p[1], "holm_adjusted_p": confirmatory_adj_p[1],
                "note": "compound 'C beats A AND C beats B' claim reduced to one p-value via intersection-union test: p = max(p(C vs A), p(C vs B)), from the primary mixed model.",
            },
        },
        "secondary_family": {
            "holm_correction_across": secondary_labels,
            "H3": {"C_vs_A": h3_c_vs_a, "C_vs_B": h3_c_vs_b, "iut_p_pooled": h3_p_pooled,
                   "raw_p": secondary_raw_p[0], "holm_adjusted_p": secondary_adj_p[0]},
            "H4": {"C_vs_A": h4_c_vs_a, "C_vs_B": h4_c_vs_b, "iut_p_pooled": h4_p_pooled,
                   "raw_p": secondary_raw_p[1], "holm_adjusted_p": secondary_adj_p[1]},
            "H6": {**h6, "raw_p": secondary_raw_p[2], "holm_adjusted_p": secondary_adj_p[2],
                   "measurement_caveat": "C's duration_seconds excludes the shared B/C candidate's LLM call time (already paid once, not re-timed) — see this module's docstring. Not directly comparable to A's end-to-end duration."},
            "sanity_B_eq_C_f1": {**sanity_f1, "raw_p": secondary_raw_p[3], "holm_adjusted_p": secondary_adj_p[3]},
            "sanity_B_eq_C_safe_usable_output_rate": {**sanity_suor, "raw_p": secondary_raw_p[4], "holm_adjusted_p": secondary_adj_p[4]},
        },
        "descriptive": descriptive,
        "method_note": (
            "PRIMARY analysis (§8): mixed-effects model, outcome ~ architecture "
            "* LLM + (1|case), fit via statsmodels.MixedLM inside the isolated "
            "Docker environment (experiment/analysis/Dockerfile) — logit "
            "transform for proportion outcomes (H1-H4), log transform for H6's "
            "latency, exactly as §8's own text names for each shape. SECONDARY/"
            "sanity-check (§8, verbatim): Wilcoxon signed-rank + McNemar, on the "
            "same case-aggregated data, pooled and per-provider. Confirmatory/"
            "secondary Holm corrections use the primary model's p-values. LLM "
            "is never a comparison arm — its role is the architecture:provider "
            "interaction p-value inside the primary model (robustness check) "
            "plus per-provider replication in the secondary Wilcoxon view."
        ),
    }


def _iut_p(pooled_x_vs_a: Dict, pooled_x_vs_b: Dict) -> Optional[float]:
    pa, pb = pooled_x_vs_a.get("p_one_sided"), pooled_x_vs_b.get("p_one_sided")
    if pa is None or pb is None:
        return None
    return max(pa, pb)


def _descriptive_metrics(rows: List[CaseRow]) -> Dict:
    """§5.5.2/§5.5.4 metrics reported descriptively alongside H2/H3/H4 —
    never a hypothesis test (Persistence Coverage, Acceptance Coverage,
    execution_failure_rate; PNPR/Gate Precision are C-only by definition,
    §5.5.4). Aggregated pooled and per (provider, condition)."""
    def _agg(subset: List[CaseRow]) -> Dict:
        vals = {
            "n_cases": len(subset),
            "persistence_coverage": _mean_skip_none([r.persistence_coverage for r in subset]),
            "acceptance_coverage": _mean_skip_none([r.acceptance_coverage for r in subset]),
            "safe_usable_output_rate": _mean_skip_none([r.safe_usable_output_rate for r in subset]),
            "execution_failure_rate": _mean_skip_none(
                [r.n_execution_failed / r.n_reps_total for r in subset if r.n_reps_total > 0]
            ),
        }
        return vals

    out: Dict = {"by_provider_condition": {}}
    for provider in PROVIDERS:
        out["by_provider_condition"][provider] = {}
        for cond in ("A", "B", "C"):
            subset = [r for r in rows if r.provider == provider and r.condition == cond]
            out["by_provider_condition"][provider][cond] = _agg(subset)
    return out


def _mean_skip_none(values: List[Optional[float]]) -> Optional[float]:
    vals = [v for v in values if v is not None]
    return (sum(vals) / len(vals)) if vals else None


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkpoint", type=Path, help="path to a checkpoint.jsonl ledger")
    parser.add_argument("--out", type=Path, default=None, help="write the JSON report here (default: print to stdout)")
    args = parser.parse_args(argv)

    rows = load_case_rows(args.checkpoint)
    report = analyze(rows)
    text = json.dumps(report, indent=2, ensure_ascii=False, sort_keys=False)
    if args.out:
        args.out.write_text(text + "\n")
        print(f"Relatório salvo em {args.out}")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
