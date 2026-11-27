# Invalidated preflight — NOT part of the formal pilot

21/480 units (`openai`, `q1`, cases `q1-101`/`q1-102`/start of `q1-103`),
produced by the first `run_pilot.py` invocation before the external-evaluator
mechanics were changed from inline-per-condition to post-hoc/batched (see
`experiment/executor/README.md`'s "External evaluation is post-hoc, not
inline" section).

**Do not use these for variance/effect estimation, power calculation, or N
freeze.** Preserved only as a paper trail — real LLM calls, real outcomes,
nothing wrong with the data itself — but produced under a since-changed
harness configuration (external structural/terminology checks ran inline,
once per condition, including a redundant second pass over C re-validating
the exact same pre-gate candidate B already validated), which is not the
configuration `PILOT_MANIFEST.json` freezes going forward.

Stopped deliberately at 21/480: at the observed throughput (~2.6 min/unit,
dominated by the external HL7 Validator CLI's JVM-per-call overhead,
un-deduplicated between B and C), the full run projected to ~20+ hours —
an operational bottleneck in the harness, not a scientific one. The formal
pilot restarts from repetition 1 after the fix, never resuming from this
checkpoint.
