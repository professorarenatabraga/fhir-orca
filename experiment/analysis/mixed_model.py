# experiment/analysis/mixed_model.py
"""
EXPERIMENT_PROTOCOL.md §8's PRIMARY analysis: a mixed-effects model,
`outcome ~ architecture * LLM + (1 | case)`, fit via
statsmodels.MixedLM. Needs numpy/pandas/scipy/statsmodels — none of
which the bare host environment in this project has, or can install
without root/apt or overriding the package manager's externally-managed
guard (neither authorized). This module (and everything importing it,
i.e. run_analysis.py) is meant to run ONLY inside the Docker image this
directory defines — see Dockerfile / run_in_docker.sh — never on the
host Python directly; importing it there will raise ImportError, which
is the correct, honest failure (not a silent fallback to a different
method).

Family/link, chosen from the pilot's data (§8): every outcome this study
reports is either a per-case PROPORTION (the mean of up to 5 binary/
near-binary per-repetition values — F1, unsafe-persistence rate,
delivered structural/terminology conformance) or, for H6, a strictly
positive latency. §8's own text names the appropriate treatment for each
of those two shapes explicitly: "a proportion in [0,1] needs ... a logit
transform" and "latency is plausibly log-normal." Every model fit here
uses exactly one of those two transforms (never both explored and
compared — that would be an invented model-selection step): logit for
every proportion outcome (H1, H2, H3, H4), log for H6. No AIC/BIC search
across candidate families was run.

The `architecture * LLM` interaction term is fit in every model, exactly
as §8's own formula specifies — LLM is never dropped from the model, and
its interaction coefficient's p-value is reported as the robustness/
homogeneity check ("does the architecture effect depend on which LLM was
used") — large means the effect generalizes, which is what
EXPERIMENT_FREEZE.md's framing of LLM as a robustness/generalization
factor, never a comparison arm, actually means in model terms.
"""
import math
import warnings
from typing import Callable, Dict, List, Optional, Tuple

import numpy as np  # noqa: F401 - transitively required by pandas/statsmodels; not used directly
import pandas as pd
from statsmodels.formula.api import mixedlm

from experiment.analysis.loader import CaseRow

_EPS = 1e-4  # continuity correction for exact 0/1 proportions before the logit transform


def logit(p: float) -> float:
    p = min(max(p, _EPS), 1 - _EPS)
    return math.log(p / (1 - p))


def log_transform(x: float) -> float:
    return math.log(max(x, 1e-9))


TRANSFORMS = {"logit": logit, "log": log_transform}


def build_pairwise_frame(
    rows: List[CaseRow], cond_x: str, cond_y: str, metric_fn: Callable[[CaseRow], Optional[float]],
    transform: str,
) -> pd.DataFrame:
    """Long-format frame — one row per (case, condition in {x, y}) with
    the transformed outcome — exactly what mixedlm's formula API expects.
    Only cases with a defined metric on BOTH conditions are included
    (identical inclusion rule to the paired Wilcoxon comparisons in
    run_analysis.py, so the primary and secondary analyses run on the
    same sample)."""
    by_key: Dict[Tuple, Dict[str, CaseRow]] = {}
    for r in rows:
        if r.condition in (cond_x, cond_y):
            by_key.setdefault(r.case_key, {})[r.condition] = r

    tfn = TRANSFORMS[transform]
    records = []
    for key, by_cond in by_key.items():
        rx, ry = by_cond.get(cond_x), by_cond.get(cond_y)
        if rx is None or ry is None:
            continue
        vx, vy = metric_fn(rx), metric_fn(ry)
        if vx is None or vy is None:
            continue
        provider, qid, case_id = key
        case_label = f"{provider}::{qid}::{case_id}"
        records.append({"case": case_label, "provider": provider, "architecture": cond_x, "y": tfn(vx)})
        records.append({"case": case_label, "provider": provider, "architecture": cond_y, "y": tfn(vy)})
    return pd.DataFrame.from_records(records)


def fit_mixed_model(df: pd.DataFrame, ref_architecture: str) -> Dict:
    """Fits `y ~ C(architecture, Treatment(ref)) * C(provider, Treatment('openai')) + (1|case)`.
    Returns the architecture main-effect coefficient/p-value/CI (the
    primary evidence for the hypothesis this frame was built for), the
    architecture:provider interaction p-value (the LLM-robustness check),
    and convergence diagnostics. Never crashes and never fabricates a
    result on insufficient/degenerate data — returns a 'note' instead."""
    if df.empty:
        return {"n_cases": 0, "note": "no case had both conditions defined for this metric"}
    n_cases = df["case"].nunique()
    if n_cases < 2:
        return {"n_cases": n_cases, "note": "fewer than 2 cases — cannot fit a random intercept"}
    if df["architecture"].nunique() < 2:
        return {"n_cases": n_cases, "note": "only one architecture level present in this frame"}

    # `provider` uses SUM (deviation) contrasts, not treatment/dummy coding:
    # with a significant architecture:provider interaction, a
    # treatment-coded main effect is only "the effect AT the reference
    # provider," not the pooled/average effect across both — found while
    # dry-running this against pilot v3 (H2's C-vs-B effect is real only
    # for Gemini, ~absent for OpenAI, per persistence_coverage(C)=1.0 for
    # OpenAI in EXPERIMENT_FREEZE.md; treatment coding reported that as
    # 'no effect', p~1.0, hiding it). Sum coding makes the architecture
    # main-effect coefficient the AVERAGE effect across both LLM levels —
    # the correct reading of "architecture as the primary factor" — while
    # the interaction term still reports exactly how much that effect
    # deviates per provider (the robustness/homogeneity check).
    formula = f'y ~ C(architecture, Treatment("{ref_architecture}")) * C(provider, Sum)'
    md = mixedlm(formula, df, groups=df["case"])
    # MixedLM's default optimizer (lbfgs) occasionally lands on a boundary
    # solution (a random-intercept variance near/at zero) for small,
    # low-noise samples — a real MLE difficulty, not a bug. Retried with a
    # short list of alternative optimizers, in order, keeping the first
    # that reports convergence; if none converge, the LAST attempt's
    # estimates are still returned (never fabricated, never crashed) with
    # converged=False so callers can see the fit is less trustworthy.
    res = None
    for method in (["lbfgs"], ["powell"], ["nm"], ["cg"]):
        try:
            with warnings.catch_warnings():
                # Failed attempts in this fallback chain are EXPECTED to
                # warn (boundary solutions, singular covariance) — the
                # loop already checks `.converged` explicitly below and
                # keeps trying; suppressing here avoids spamming stderr
                # with warnings about an attempt this code already knows
                # about and handles, never suppressing an unhandled one.
                warnings.simplefilter("ignore")
                candidate = md.fit(reml=True, method=method, disp=False)
        except Exception:  # noqa: BLE001 - this attempt failed; the loop tries the next method
            continue
        res = candidate
        if candidate.converged:
            break
    if res is None:
        return {"n_cases": n_cases, "note": "model failed to fit under every optimizer tried"}

    arch_term = next((k for k in res.params.index if k.startswith("C(architecture") and ":" not in k), None)
    inter_term = next((k for k in res.params.index if k.startswith("C(architecture") and ":" in k), None)
    ci = res.conf_int()

    result = {
        "n_cases": n_cases, "n_obs": int(len(df)), "converged": bool(res.converged),
        "formula": formula, "outcome_scale": "transformed (see caller's transform= argument)",
    }
    if arch_term is not None:
        result.update({
            "architecture_coef": float(res.params[arch_term]),
            "architecture_p": float(res.pvalues[arch_term]),
            "architecture_ci95": [float(ci.loc[arch_term, 0]), float(ci.loc[arch_term, 1])],
        })
    else:
        result["note"] = "architecture main-effect term not found in fitted model"
    if inter_term is not None:
        result["llm_interaction_p"] = float(res.pvalues[inter_term])
    group_var = getattr(res, "cov_re", None)
    result["group_var"] = float(group_var.iloc[0, 0]) if group_var is not None and not group_var.empty else None
    return result
