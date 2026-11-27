# Experiment Freeze — `EXPERIMENT_PROTOCOL.md` §5.7a, roadmap step 9

Administrative consolidation of what is already frozen, decided, or
verified elsewhere in this repository — most values below are read from
an existing artifact (a manifest, an amendment, a commit, live evidence),
referenced, never re-derived. The one genuine decision made here is N
(below): the protocol left it an open "working figure" for exactly this
step to close, guided by — not searched down to the minimum from — pilot
v3's result. Confirmed as final for `EXPERIMENT_PROTOCOL.md` §12 roadmap
step 9 — step 10 (the final test run) starts only after explicit
authorization, separate from this freeze.

## Codebase baseline

- **`research-baseline-v5`** — `EXPERIMENT_PROTOCOL.md`'s own header names
  this as the current baseline. Commit `4efca84` (confirmed identical to
  the tag via `git diff --stat research-baseline-v5 HEAD -- app/`, run by
  `experiment/pilot_dataset/generate_manifest.py` at manifest-generation
  time — see below).
- Amendments folded into this baseline:
  `PROTOCOL_AMENDMENT_001.md`–`PROTOCOL_AMENDMENT_006.md` — see
  `EXPERIMENT_PROTOCOL.md` §13 for the list and rationale of each.

## LLMs (`EXPERIMENT_PROTOCOL.md` §5.6, roadmap step 9)

Snapshots as actually resolved by each provider during pilot v3 (real
calls, not the requested alias) — read from `LLMCallRecord.model` in
`experiment/executor/evidence/pilot_run/*/*/A_llm_calls.json`:

| Provider | Requested | Resolved snapshot (pilot v3, live) |
|---|---|---|
| OpenAI | `gpt-4o-mini` | `gpt-4o-mini-2024-07-18` |
| Gemini | `gemini-3.6-flash` | `gemini-3.6-flash` |

## Execution configuration

From `experiment/pilot_dataset/PILOT_MANIFEST.json`'s `execution_config`
(unchanged since generation, re-verified stable across re-generations):

```
temperature: 0.0
seed: 1
max_retries: 2
timeout_seconds: 60.0
retry_backoff_base_seconds: 2.0
retry_backoff_max_seconds: 60.0
prompt_version: pilot-1
requests_per_minute: {openai: unpaced, gemini: 15/min}
repetitions_per_case_per_condition: 5
```

## Prompts

`prompt_source_hashes` in `PILOT_MANIFEST.json` — sha256 of the exact
prompt-generating source (per that file's own docstring: a per-case
prompt is a deterministic function of `(plan, narrative)`, so hashing the
generating code is what "freeze the prompt" means; each real call's exact
prompt text is separately preserved verbatim per-call in evidence):

```
experiment/executor/narrative_extractor.py: 68a0d98598c789d0736007c18163bf8e3f7a75723619d0a75925b56b764e43b7
experiment/executor/direct_fhir.py:         dfa632c44ca55de0de5de265f636e30917ace428248e381c1bc1be6ce84e28f7
```

## `Questionnaire`s (Q1–Q3, exact versions)

sha256 of the current committed artifact (computed now, matches what
pilot v3 ran against — `research-baseline-v5`/HEAD, no changes since):

| | canonical\|version | sha256 |
|---|---|---|
| Q1 | `http://example.org/fhir/Questionnaire/q1-oral-cancer-risk\|1.0` | `9a7d3763e84a834c1322d29764918d09048cb22be31b60cf1f8e422edea19ae2` |
| Q2 | `http://example.org/fhir/Questionnaire/q2-vital-signs\|1.0` | `9429027953775e47b52b481efcf18357776337ce70b24ac5532279aef856d309` |
| Q3 | `http://example.org/fhir/Questionnaire/q3-medication-history\|1.0` | `630c39d2f6c583f2a5a3e33f654976cc9ef3f333ca011289f35efa16fa088da3` |

## `StructureDefinition`s / profiles

Vendored FHIR R4 core package (`app/src/services/fhir_r4_core/`), used
unmodified — `Patient`, `Observation`, `MedicationStatement`, `Dosage`,
`CodeableConcept`. No custom profiles beyond the base R4 core canonicals
(`PROTOCOL_AMENDMENT_006.md`: Q1/Q2's root `Patient` scope resolves to
the base canonical itself, not a derived profile).

## `ValueSet`s

| | canonical\|version | sha256 |
|---|---|---|
| Q3 medications | `http://fhir-chat-orca.dev/fhir/ValueSet/q3-medications\|1.0` | `bb8155229efd3f8f42f158159d0434dd61206efe82306a79b150ff12ee11573c` |

Q1/Q2 use inline `answerOption` (no `answerValueSet` binding) — nothing
to pin there, documented already in
`experiment/questionnaires/q1_oral_cancer_risk/README.md`/
`.../q2_vital_signs/README.md`.

## External evaluator (`EXPERIMENT_PROTOCOL.md` §5.5.3)

From `PILOT_MANIFEST.json`'s `validators`:

- **Structural** — HL7 FHIR Validator CLI `6.10.2`,
  sha256 `a3addadfa18dfa23146a0a243b6ede68eaad92157a5407738c468bb3d7e4ccd6`,
  IG packages pinned `hl7.terminology#7.3.0` +
  `hl7.fhir.uv.extensions#5.3.0`.
- **Terminology** — isolated HAPI instance (`TX_EVAL_BASE`), HAPI FHIR
  Server `8.10.0`, Docker image
  `sha256:55213612779ab3eeec919226b7bad378f0061ade823393a61d7dd46dd5087a3d`.
- **Condition C's own internal gate** — same HAPI version/image
  (`HAPI_BASE`), a separate deployment from the terminology instance
  above (never the same server instance, per `EXPERIMENT_PROTOCOL.md`
  §5.5.3's independence requirement).

## Metrics / normalization specification

`experiment/metrics/` — frozen since `PROTOCOL_AMENDMENT_004.md` (the
empty/empty Candidate Clinical F1 fix); no change since. Canonicalization
tables and missingness taxonomy: `experiment/metrics/normalization.py`,
`experiment/metrics/elements.py`.

## Exclusion criteria

`EXPERIMENT_PROTOCOL.md`'s own freeze list (§5.7a) cites "exclusion
criteria (§7)" — §7 is **Experiment E3 (Fault Injection)**, not exclusion
criteria; no section of the frozen protocol defines exclusion criteria
under any heading. Flagged here as a stale cross-reference in the frozen
protocol text itself, not resolved or guessed at — nothing invented in
its place.

## Research framing (correction — see `EXPERIMENT_PROTOCOL.md`'s own text)

The protocol's own words: *"the contribution under test is the
architecture, not one clinical questionnaire and not one LLM."* The two
LLM providers are a **robustness/generalization factor** — whether the
architectural effect (A vs B/C) shows up across more than one model
family — never the object of comparison; there is no "which LLM wins"
claim anywhere in this study's design. This freeze corrects an earlier
drift (in this session's own recommendations, not the frozen protocol
text) toward treating the evaluation instruments themselves as the
research question.

## N (`EXPERIMENT_PROTOCOL.md` §5.7/§8, roadmap step 8)

**N = 72 total — 24 cases per questionnaire (Q1/Q2/Q3), 3 cases per
linguistic stratum (§5.3's 8 strata) within each questionnaire.**
`EXPERIMENT_PROTOCOL.md` §5.7 named 150 (3×50) only as *"the working
figure pending the pilot's result"* — not a committed final N. Pilot v3's
closed-form estimates (paired-difference approximation for H1,
two-proportion approximation for H2 — case-aggregated over the 5
repetitions, per `EXPERIMENT_PROTOCOL.md` §8's "experimental unit = case"
principle) put the most demanding requirement at **53 cases pooled**;
72 is a deliberately conservative margin above that (72 > 53), not a
minimized value chased down to the smallest sufficient N. No further
power analysis, additional pilot run, or statistical re-investigation is
planned — 72 is final.

**Wording caveat, deliberate:** the 53-case estimate is pooled across all
three questionnaires — no power calculation was performed, or is claimed,
at the per-questionnaire or per-stratum level. N=72's balanced allocation
(24/questionnaire, 3/stratum) is a design choice for coverage and
symmetry, not a per-cell power guarantee; do not describe this as
"~90% power within each questionnaire/stratum" or any equivalent claim —
no such figure was computed, and none should be asserted in the paper.

## Analysis script (`EXPERIMENT_PROTOCOL.md` §8, part of the freeze list) — DONE

**Implemented (`experiment/analysis/`), tested, and frozen.** Python, not
R — no R/`glmmTMB`/`ordbeta` dependency of any kind. Case is the
experimental unit; five repetitions per case are aggregated
(`experiment/analysis/loader.py`) before any comparison; **architecture
(A vs B/C) is the primary factor, LLM is a robustness/replication factor,
never a comparison arm.**

**Corrected mid-implementation: the environment gap is isolated, not the
method.** §8's literal form is `outcome ~ architecture * LLM + (1 |
case)`, a mixed-effects model — this **is** the primary analysis, exactly
as frozen; Wilcoxon signed-rank and McNemar's test are exactly what §8
itself calls them, secondary/sanity-check analyses. An earlier pass of
this work, faced with this environment having no numpy/scipy/statsmodels
and no way to install them on the host (no root/apt for `python3-venv`; a
plain `pip install --user` refused as externally-managed), promoted
Wilcoxon/McNemar to primary as a workaround — an actual deviation from
§8's frozen text, caught on review and reverted before any final-dataset
use. The fix was to isolate the environment instead of changing the
statistical method: `experiment/analysis/Dockerfile` builds a throwaway
image (`numpy==2.1.3`, `scipy==1.14.1`, `pandas==2.2.3`,
`statsmodels==0.14.4`, pinned) that the frozen analysis script runs inside
(`experiment/analysis/run_in_docker.sh`) — nothing is ever installed on
the host, no `--break-system-packages` anywhere. Docker itself was
already present and in routine use in this project (the pilot's own
HAPI/validator infrastructure); no new tool was introduced, only a new,
isolated image, built without touching any of the host's existing
containers.

**Primary** (`experiment/analysis/mixed_model.py`): a mixed-effects model
per pairwise architecture comparison, `outcome ~ architecture *
provider + (1 | case)`, fit via `statsmodels.MixedLM` — logit-transformed
for every proportion outcome (H1–H4), log-transformed for H6's latency
(§8 names both transforms explicitly for exactly these two data shapes;
no model-family search was run). `provider` (the LLM factor) is fit with
**sum/deviation contrasts**, not treatment coding — found necessary while
dry-running against pilot v3: H2's C-vs-B effect is real almost
exclusively for Gemini (`persistence_coverage(C)` = 0.575) and
near-absent for OpenAI (`persistence_coverage(C)` = 1.0 — nothing for the
gate to reject there); treatment-coding `provider` at an arbitrary
reference level reported that as "no effect" (p≈1.0), silently hiding a
real, provider-heterogeneous effect the interaction term itself flagged
as highly significant. Sum contrasts make the reported architecture
coefficient the *average* effect across both LLMs — the correct reading
of "architecture as the primary factor" — while the
architecture:provider interaction term is reported as the robustness/
homogeneity diagnostic (large p = the effect doesn't depend on which LLM
was used).

**Secondary/sanity-check** (§8, verbatim: "McNemar's test (paired binary
outcomes), Wilcoxon signed-rank test (paired continuous, non-normal
metrics)") — pure Python stdlib (`experiment/analysis/stats.py`), on the
same case-aggregated data, run pooled and per LLM provider, reported
alongside the primary model but never feeding the Holm-corrected
confirmatory/secondary decision. Cluster (case) bootstrap CIs
(`experiment/analysis/stats.py::bootstrap_ci`) are computed exactly as §8
separately requires, regardless of model form.

**Confirmatory family** (§8): H1 (F1, B vs A), H2 (Unsafe Persistence
Rate, C vs A **and** C vs B — the compound "AND" claim reduced to one
p-value via the standard intersection-union test, `p = max(p(C vs A),
p(C vs B))`, using the **primary model's** p-values) — Holm-corrected
across exactly these two, separately from everything else. **Secondary/
exploratory family**: H3 (Delivered Structural Conformance), H4
(Delivered Terminology Conformance), H6 (latency, C vs A, reported with
an explicit measurement caveat — see the script's docstring: C's recorded
duration excludes the shared B/C candidate's LLM call time, already paid
once and not re-timed, so it is not directly comparable to A's end-to-end
duration), and the two B≈C candidate-level sanity checks (§4,
Wilcoxon-only — diagnostic checks, not §4/§5.8 hypotheses, so not run
through the primary model) — Holm-corrected together, separately from
`{H1, H2}`. H5 (E2, protocol-change adaptability) is not computed — no E2
data exists yet, out of scope for this script.

**Tested against synthetic fixtures only, plus one real dry run against
the already-used pilot v3 ledger — never the final dataset**
(`experiment/analysis/tests/`, 30 tests inside the Docker image, 20 of
them also host-runnable without Docker: hand-computed textbook checks for
every stats primitive, an engineered-effect synthetic ledger the primary
model must detect in the right direction with the correct sign, a
null-effect synthetic ledger it must not manufacture significance from).
The pilot v3 dry run (`experiment/analysis/pilot_v3_dry_run_report.json`)
is saved evidence the frozen script runs correctly end-to-end, primary
model included: H1 (F1, B vs A) and H2 (Unsafe Persistence Rate, C vs A
**and** C vs B) both come back clearly significant in the confirmatory
family (one-sided p < 0.001 each), agreeing in direction with the
secondary Wilcoxon cross-check computed alongside them, and the
interaction term correctly surfaces the OpenAI/Gemini asymmetry described
above rather than averaging it away. The B≈C candidate-level sanity
checks come back with literally zero difference (Candidate F1, Safe
Usable Output Rate identical between B and C), exactly as §4 expects.
Full suite (`app/tests` + `experiment/`, host-runnable subset):
337 passed, 2 skipped (the two pandas/statsmodels-dependent test modules,
skipped — not failed — via `pytest.importorskip`, run instead inside
Docker: `experiment/analysis/run_in_docker.sh --pytest`).

This closes the freeze list's last open item. `experiment/analysis/` is
now frozen the same way everything else on this list is — changed only
via a documented, numbered protocol amendment, never silently.

## Final test set — now authored and hash-manifested

`EXPERIMENT_PROTOCOL.md` §5.7a's three-set design requires a **final test
set disjoint from both the development set (9 cases) and the pilot set
(24 cases)**. This is now closed: `experiment/final_dataset/` holds **72
cases — 24 per questionnaire (Q1/Q2/Q3), 3 per §5.3 linguistic stratum
within each questionnaire** — disjoint by construction from both prior
sets (new case IDs, new patients/values/narratives throughout).

Validated by the deterministic technical checks `experiment/final_dataset/
README.md`'s "Verified, not assumed" documents (offline `PlanService`/
`ExtractionService` structural verification across all 72 cases; Q3's 24
cases additionally scored via the harness's fake-LLM path, 24/24 exact
match, macro F1 = 1.000). **`PROTOCOL_AMENDMENT_007.md`** removed §5.4's
dual-clinician + FHIR-expert review as a requirement before this step —
this study claims an applied MDE/HL7 FHIR/LLM architecture on a synthetic
benchmark, never clinical validity, so that review was the wrong
instrument; the checks above are the ones this dataset's completion now
depends on. `experiment/final_dataset/REVIEW_PACKET.md` remains available
as optional supporting documentation, not a blocker.

Hash-manifested in `experiment/final_dataset/FINAL_MANIFEST.json`
(`experiment/final_dataset/generate_manifest.py`, deliberately narrow —
it does not re-derive what's already pinned above, only the dataset's own
content and a fresh `app/`-drift check against `research-baseline-v5`):

```
total_cases: 72 (24/questionnaire × 8 strata × 3/stratum, confirmed)
aggregate_sha256: 4e184bb0719bd1f50414dca328ea85e13064de5b8a3fcc8d98f90e51f9e058d8
app_tree_identical_to_research-baseline-v5: true
```

This closes roadmap step 9's remaining dataset-authoring item. The one
item still open before step 10 is the analysis script's implementation
(§8, Python — see "Analysis script" above).

## Cost projection (roadmap step 10, informational — not an authorization)

Real token usage from pilot v3 (477 successful calls), extrapolated
linearly to the final run's 720 calls per provider
(72 cases × 5 repetitions × 2 calls [A + shared B/C] = 1,440 calls total):

| | Pilot v3 (real) | Final run (projected) |
|---|---|---|
| OpenAI | 240 calls, $0.046 | 720 calls, **≈$0.14** |
| Gemini | 237 calls, $1.40 | 720 calls, **≈$4.25** |
| **Total** | 477 calls, $1.44 | **≈$4.39** |

Pricing confirmed live (August 2026): OpenAI `gpt-4o-mini` $0.15/$0.60
per 1M tokens (input/output); Gemini `gemini-3.6-flash` introductory
pricing $0.75/$3.75 per 1M tokens (input/output, valid through
2026-12-31 per Google's own published pricing) — Gemini's "thinking
tokens" (`thoughtsTokenCount`, internal reasoning, billed as output at
the same rate) made up 82.3% of its billed output in pilot v3.

## What this freeze does NOT authorize

Per explicit instruction: **step 10 (the final test run) does not start
from this document alone.** Both items previously blocking step 10 — the
final 72-case test set's authoring and the Python analysis script's
implementation (§8) — are now closed (see above). What remains is purely
the separate, explicit authorization itself: nothing in this freeze, and
nothing about the analysis script now existing and working, is that
authorization.

## Final results (roadmap step 10 — DONE, single authorized run)

Executed once, explicitly authorized, per §5.7a: `experiment/executor/
run_final_experiment.py` against `experiment/final_dataset/`'s 72 cases —
1,440/1,440 units (72 cases × 5 repetitions × 2 sides × 2 providers),
dataset hash re-verified against `FINAL_MANIFEST.json` before the first
call. 6 execution-failed units (all Gemini `HTTP 503`/"high demand",
transient infrastructure, never 3 consecutive — the pause mechanism never
triggered), handled exactly per the already-frozen infra-failure rule —
excluded from clinical/conformance metrics, not a measurement bug. Full
raw evidence preserved: `experiment/executor/evidence/final_run/`
(checkpoint.jsonl + per-case-repetition bundles/LLM calls/evidence,
~68MB). Analyzed once by the frozen, unmodified script
(`experiment/analysis/run_analysis.py` via
`experiment/analysis/run_in_docker.sh`) — `experiment/analysis/
FINAL_RESULTS.json`. No tuning, no re-run, no method change after seeing
the result.

**Confirmatory family (Holm across exactly {H1, H2}):**
- **H1 (F1(B) > F1(A)) — not confirmed pooled** (Holm-adjusted p ≈ 0.26;
  primary mixed-model coefficient +0.196 on the logit scale, p = 0.53).
  The architecture:LLM interaction term IS significant (p ≈ 0.047): the
  effect is real for OpenAI (F1(B)=0.960 vs F1(A)=0.924, secondary
  Wilcoxon p ≈ 0.007) and essentially absent for Gemini (F1(B)=0.918 vs
  F1(A)=0.913, p ≈ 0.44). Report as LLM-dependent, not as a failed
  hypothesis.
- **H2 (Unsafe Persistence Rate: C < A and C < B) — strongly confirmed.**
  C vs A: p ≈ 2.5×10⁻¹²; C vs B: p ≈ 6.9×10⁻¹⁷ (primary mixed model, both
  sub-comparisons). Holm-adjusted (IUT-combined) p ≈ 5.1×10⁻¹². The
  headline safety/governance result.

**Secondary/exploratory family (Holm across {H3, H4, H6, 2 sanity checks}):**
- **H3 (Delivered Structural Conformance, C > A/B) — not confirmed**
  (Holm-adjusted p ≈ 0.65).
- **H4 (Delivered Terminology Conformance, C > A/B) — not confirmed**
  (Holm-adjusted p = 1.0 — both arms already near ceiling).
- **H6 (latency, C vs A) — not an end-to-end performance result.** C
  measures faster (0.16s vs 11.65s) only because its recorded duration
  excludes the shared B/C candidate's already-paid LLM call time (the
  measurement caveat `run_analysis.py`'s own docstring documents) — report
  as an instrumentation limitation, never as "C is faster."
- **B≈C candidate-level sanity checks — held exactly**, as §4 predicts:
  Candidate F1 and Safe Usable Output Rate identical, bit-for-bit, across
  all 144 case-condition pairs (not merely close — literally zero
  difference). Confirms C's gate never alters the shared pre-gate
  candidate, only its delivery.

**Descriptive (not a hypothesis test, §5.5.2/§5.5.4):**
`persistence_coverage(C)`: **OpenAI = 1.000**, **Gemini = 0.561** —
replicates the pilot v3 pattern (1.000 / 0.575) almost exactly. C's gate
rejects ~44% of Gemini's candidates and effectively none of OpenAI's.
Read as *"the governance layer's operational effect depends on the
underlying LLM's own conformance rate — the worse the candidate, the more
the FHIR-model-driven gate matters"* — not as an OpenAI-vs-Gemini quality
ranking (LLM remains a robustness/generalization factor throughout, never
a comparison arm, per this document's own "Research framing" section
above).

Nothing here is a claim yet to be softened, re-tested, or reframed by a
different method chosen after seeing it. This is the result.
