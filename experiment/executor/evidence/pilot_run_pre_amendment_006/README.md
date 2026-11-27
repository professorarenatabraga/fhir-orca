# Pre-Amendment-006 pilot run ("pilot v2") — NOT used for N/power/freeze

Full 720/720 pilot execution, run under `PROTOCOL_AMENDMENT_005.md`'s fix
(Q1/Q2's `group` items migrated to real SDC extraction, `QuestionnaireResponseBuilder`'s
empty-`item` bug fixed). Real LLM calls, real cost — preserved in full.

Analyzing this run found `PROTOCOL_AMENDMENT_006.md`'s defect:
Amendment 005's Q1/Q2 migration only covered the `group` items (the
Observations) — `patient-name`/`patient-birthdate`/`patient-gender` are
loose at the Questionnaire root (outside any group), and `PlanService`'s
root-level `definitionExtract` had never propagated
`extraction_semantics` to those top-level slots. Condition C's
`persistence_coverage` for Q1/Q2 barely moved between pilot v1 and pilot
v2 (0.292 → 0.333) because of this — the same 100%-false-positive
blocking pattern, just with a different root cause than Amendment 005
alone had assumed.

**Do not use these numbers for variance/effect-size estimation, the power
calculation, or the freeze.** Same reasoning as
`pilot_run_pre_amendment_005/`: Condition C's behavior here still doesn't
reflect the architectural property (B vs C, gate governance) the pilot
measures. H1 (Candidate Clinical F1, A vs B) is unaffected — F1 is
computed on the pre-gate candidate, untouched by anything about
Condition C's gate.

The pilot was re-run in full, from repetition 1, after Amendment 006's
fix — see `experiment/executor/evidence/pilot_run/` for the run that
actually feeds N/power/freeze ("pilot v3"), and `PROTOCOL_AMENDMENT_006.md`
for the full analysis and fix.
