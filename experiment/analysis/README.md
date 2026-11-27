# experiment/analysis/ — §8's statistical analysis script

`EXPERIMENT_PROTOCOL.md` §8, the last item on §5.7a's freeze list
(`EXPERIMENT_FREEZE.md`'s "Analysis script" section, roadmap step 9).
Written and frozen **before** `experiment/final_dataset/` is opened to
real execution — tested only against synthetic fixtures and the
already-run pilot v3 ledger, never the final dataset itself.

## Primary vs secondary — exactly as §8 states it

- **PRIMARY**: a mixed-effects model, `outcome ~ architecture * LLM + (1
  | case)`, fit via `statsmodels.MixedLM`
  (`experiment/analysis/mixed_model.py`) — logit-transformed for every
  proportion outcome (H1–H4), log-transformed for H6's latency (§8 names
  both transforms explicitly for exactly these two data shapes). This
  needs numpy/pandas/scipy/statsmodels, which this project's host
  environment does not have and cannot install without root/apt or
  overriding the package manager's externally-managed guard — so this
  script runs inside an isolated Docker image
  (`Dockerfile`/`run_in_docker.sh`), never on the bare host. **An earlier
  version of this script promoted Wilcoxon/McNemar to primary instead,
  to work around that same environment gap — that was a real deviation
  from §8's frozen text and has been reverted; the environment is now
  isolated via Docker instead of changing the method.**
- **SECONDARY/sanity-check** (§8, verbatim): "McNemar's test (paired
  binary outcomes), Wilcoxon signed-rank test (paired continuous,
  non-normal metrics)" — pure Python stdlib
  (`experiment/analysis/stats.py`), on the same case-aggregated data,
  reported pooled and per LLM provider alongside the primary model, never
  feeding the Holm-corrected confirmatory/secondary decision itself.

## What's in this directory

- `loader.py` — reads a `checkpoint.jsonl`-shaped raw execution ledger
  and aggregates repetitions to **case level** (§8: "experimental unit =
  case ... five repetitions per case are aggregated ... before any
  cross-condition comparison"). Reuses `experiment/metrics/`'s own
  already-scored `element_score_records`/`OutputOutcome` shape — no
  metric recomputed from scratch. Pure stdlib, runs on the host.
- `mixed_model.py` — the primary analysis. Needs pandas/statsmodels — see
  its own module docstring for the full family/link justification and
  for a real methodological subtlety found while dry-running against
  pilot v3: `provider` is fit with **sum (deviation) contrasts**, not
  treatment/dummy coding, so the architecture main-effect coefficient is
  the *average* effect across both LLMs, not "the effect at one arbitrary
  reference provider" — with a significant architecture:LLM interaction
  present (as pilot v3's H2 genuinely has), treatment coding would have
  silently reported "no effect" for a comparison that is only null at one
  of the two providers.
- `stats.py` — pure Python standard-library secondary/sanity-check
  primitives: Wilcoxon signed-rank, McNemar's exact test,
  Holm–Bonferroni, percentile cluster (case) bootstrap. Hand-computed
  textbook verifications in `tests/test_stats.py`. Runs on the host.
- `run_analysis.py` — wires §4/§5.8's hypotheses (H1–H4, H6; H5 is E2, not
  run here) to the case-level data: H1/H2 as the confirmatory family
  (Holm across exactly `{H1, H2}`, using the primary mixed model's
  p-values), H3/H4/H6 + the two B≈C candidate-level sanity checks
  (Wilcoxon-only — these are §4 diagnostic checks, not §4/§5.8
  hypotheses) as a separate secondary/exploratory family. **Needs
  pandas/statsmodels — run via Docker.**
- `Dockerfile` / `run_in_docker.sh` — the isolated environment (pinned
  `numpy==2.1.3`, `scipy==1.14.1`, `pandas==2.2.3`, `statsmodels==0.14.4`,
  `pytest==8.3.4`). Nothing is installed on the host; the repo is
  bind-mounted into the container at run time so the frozen analysis code
  always comes from git.

## Running it

```bash
# host-runnable unit tests only (loader.py, stats.py — pure stdlib):
python3 -m pytest experiment/analysis -q
# -> passes the host-runnable tests; the two pandas/statsmodels-dependent
#    test modules SKIP cleanly (not fail) via pytest.importorskip.

# full suite, including the primary mixed-model tests, inside Docker:
./experiment/analysis/run_in_docker.sh --pytest

# a real dry run, against the pilot v3 ledger (already used for N — never
# the final dataset):
./experiment/analysis/run_in_docker.sh \
  experiment/executor/evidence/pilot_run/checkpoint.jsonl \
  --out experiment/analysis/pilot_v3_dry_run_report.json
```

`pilot_v3_dry_run_report.json` in this directory is exactly that dry
run's saved output — evidence the frozen script (mixed model primary,
Wilcoxon/McNemar secondary) actually executes end-to-end, not just
unit-tested. Its primary-model numbers agree in direction and
significance with the already-reported pilot v3 findings
(`experiment/pilot_dataset/PILOT_RESULTS_SUMMARY.json`,
`EXPERIMENT_PROTOCOL.md` §12 roadmap step 7) and with the secondary
Wilcoxon/McNemar cross-check computed alongside them: H1 (F1, B>A) and H2
(Unsafe Persistence Rate, C<A and C<B) both come back clearly significant
in the confirmatory family, and the interaction term correctly surfaces
that H2's C-vs-B effect is real primarily for Gemini
(`persistence_coverage(C)` 0.575) and near-absent for OpenAI
(`persistence_coverage(C)` 1.0 — no room for the gate to matter there).
This is a smoke test, not a substitute for step 10's real analysis — it
exists to prove the script runs correctly before the final test set is
ever opened to it.

## What this is not

Not a re-estimation of N or power (§5.7/`EXPERIMENT_FREEZE.md` — closed,
72, unchanged), not a new metric or endpoint (every quantity here already
exists in `experiment/metrics/`), not a change to the dataset, prompts,
architecture, or either evaluated LLM's configuration. This script is run
exactly once for real, against `experiment/final_dataset/`'s real
execution ledger, after step 10 — never before, never on a subset, never
re-run with a different method chosen after seeing that result (§5.7a).
