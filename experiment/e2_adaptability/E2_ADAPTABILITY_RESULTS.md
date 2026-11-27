# E2 — Controlled Adaptability Sub-Study: Results

Status: complete. Corresponds to `EXPERIMENT_PROTOCOL.md` §6.2 / H5, as
worded by `PROTOCOL_AMENDMENT_008.md` ("fewer application-code
modifications", not "significantly fewer" — see that amendment for why).

## Method

Five controlled protocol changes, each independently branched from the
same baseline (never chained): new question, `ValueSet` binding change,
new `enableWhen`, new `Observation` type, profile/constraint swap. Each
was applied under all three conditions (A/B/C) and measured with
`experiment/e2_adaptability/measure.py`:

- **Diffs are real** `diff -u` output between each scenario's file(s) and
  the corresponding baseline file — not estimated or hand-counted.
- **Build/test success** comes from running the real `PlanService`/
  `ExtractionService` (B/C, via `bc/check_scenario.py`) or the scenario's
  own hand-written extractor (A, via `a/check_scenario.py`) — no LLM call
  in this sub-study.
- **A/B/C are reported separately**, never fused, even where B and C are
  mechanically identical (both share the same pre-gate extraction
  pipeline; C's gate only acts after a candidate is produced — confirmed
  by inspection that `gate_c.py`/`instance_validation_service.py` carry
  no resource-type-specific branching).
- **Operational noise** is explicitly recorded as zero: this sub-study
  needed no live HAPI instance, so there was no reseed step to separate
  out.
- **Application-code-changed** means a change under `app/src/`. For A,
  each scenario's hand-written instructions/extractor *is* its
  application code by construction. For B/C, it means anything beyond
  the FHIR artifact files themselves (`Questionnaire`/`ValueSet`).

Full per-scenario data (files changed, LOC, artifacts affected, tests
affected, build/test result) is in `E2_RESULTS.json`.

## Results

| Scenario | A: app-code changed | B: app-code changed | C: app-code changed |
|---|---|---|---|
| new question | yes (+8/-4) | no | no |
| ValueSet swap | yes (+5/-2) | no | no |
| new `enableWhen` | yes (+20/-8) | no | no |
| new Observation type | yes (+13/-5) | no | no |
| profile/constraint swap | yes (+15/-14) | no | no |

**5/5 under A, 0/5 under B and C.** All 15 build/test checks (5
scenarios × A/B/C) passed.

## Interpretation

Consistent with H5 as corrected by Amendment 008: across these 5
deliberately chosen controlled changes, protocol changes required an
application-code modification every time under A and none of the time
under B or C. This is reported as a descriptive count over 5 selected
cases, not a significance claim — see `PROTOCOL_AMENDMENT_008.md` for
why §6.2's design does not support one.
