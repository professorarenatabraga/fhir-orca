# experiment/analysis/__init__.py
"""
EXPERIMENT_PROTOCOL.md §8's statistical analysis — the last item on §5.7a's
freeze list (EXPERIMENT_FREEZE.md's "Analysis script" section). Written and
frozen BEFORE the final test set (experiment/final_dataset/) is opened to
real execution, tested only against synthetic fixtures and the pilot v3
ledger (never the final dataset — that would itself violate §5.7a).

PRIMARY analysis (§8): a mixed-effects model, `outcome ~ architecture *
LLM + (1 | case)` (mixed_model.py), fit via statsmodels.MixedLM. That
library — and numpy/scipy/pandas alongside it — is not available on this
project's host environment and cannot be installed there without either
root/apt access or overriding the environment's package-manager guard,
neither available here. Rather than change the analysis METHOD to work
around that gap (an earlier pass of this work did exactly that, promoting
the secondary Wilcoxon/McNemar tests to primary — a real deviation from
§8's frozen text, caught and reverted), the ENVIRONMENT is isolated
instead: run_analysis.py and mixed_model.py run inside a throwaway Docker
image (Dockerfile/run_in_docker.sh) with those packages pinned — nothing
is ever installed on the host. SECONDARY/sanity-check analyses (§8,
verbatim: Wilcoxon signed-rank, McNemar) are pure Python stdlib
(stats.py) and run on the host directly. See run_analysis.py's own module
docstring for the full primary/secondary wiring.
"""
