# Development dataset (`EXPERIMENT_PROTOCOL.md` §12 roadmap step 5)

**Not the final/pilot dataset. Not a result to report as a finding.** Nine
hand-authored cases (three per `Questionnaire`) for debugging the
extraction harness freely, per the roadmap's own framing of this step —
distinct from §5.7a's development/pilot/final-test **case sets**, which
this is a small precursor to, not a substitute for.

## Layout

```
q1_oral_cancer_risk/case-<NNN>-<stratum>/
q2_vital_signs/case-<NNN>-<stratum>/
q3_medication_history/case-<NNN>-<...>/
    narrative.txt              — the clinical narrative (pt-BR), free text
    ground_truth.json          — structured ground truth, a SEPARATE file
                                  (§5.4: ground truth is authored and frozen
                                  independent of the narrative it's checked
                                  against)
    questionnaire_response.json — the QuestionnaireResponse a perfect
                                  extraction of the narrative would produce
                                  (not itself ground truth — a harness/
                                  debugging aid, and the input this
                                  dataset's own verification runs against)
```

`ground_truth.json`: `{"case_id", "questionnaire", "stratum", "elements": [...]}`,
each element shaped like `experiment/metrics/elements.GroundTruthElement`
(`element_id`, `element_type` — one of `experiment/metrics/normalization.ElementType`
— `value`, `state`, `expected_absent`). For Q3 (repeating resources),
`element_id` follows `compose_element_id`'s own convention
(`"med-name[0]"`, `"med-name[1]"`, ...) — §5.5.1's identity requirement,
exercised here with real cases, not just the unit tests.

## Strata coverage (§5.3: explicit/colloquial/temporal/negation/self-correction/absent/uncertain/noisy)

| Stratum | Case |
|---|---|
| explicit | `q1/case-001`, `q3/case-003` (also the ≥3-medication case) |
| negation | `q1/case-002` |
| uncertain | `q1/case-003` |
| colloquial | `q2/case-001` |
| noisy | `q2/case-002` |
| absent | `q2/case-003` (temperature genuinely never mentioned) |
| temporal | `q3/case-001` |
| self-correction | `q3/case-002` |

All 8 strata touched at least once across the 9 cases (not per-questionnaire
— disproportionate for a 3-case-per-questionnaire precursor set; the real
per-stratum balance requirement is for the frozen §5.7a dataset). Q3
deliberately spans 1/2/3 medications (`case-001`/`002`/`003`) to exercise
repeating-instance identity at more than one cardinality, not just "two."

## Verified, not assumed

Every case's `questionnaire_response.json` was run through the real
`PlanService`/`ExtractionService` (offline, local vendored
`StructureDefinition`s — no Docker needed for this check) and produces
exactly the expected resource set: `Patient` + 6 `Observation` for Q1's
`case-001` (fewer for `case-002`/`003`, whose `enableWhen`-gated and
genuinely-absent Observations are correctly missing); `Patient` + 2 or 3
`Observation` for Q2 (2 for `case-003`, since temperature is genuinely
absent there); 1/2/3 `MedicationStatement` for Q3's three cases
respectively, `subject`/dosage/`medicationCodeableConcept` all correctly
populated per case (spot-checked in detail for `q3/case-003`'s
`stopped`-status, `effectivePeriod.start`+`.end` medication).

Each questionnaire's `run_structural_check.py`/`run_full_chain_check.py`
(in `../questionnaires/<qN>/`) additionally ran ONE representative case per
questionnaire through the real internal ($validate) and external (HL7
Validator CLI) structural evaluators live — Q3 also through both
terminology evaluators, the only one of the three with a `Coding` bound to
a `ValueSet`. Not every one of these 9 cases individually, and not through
`experiment/metrics` scoring — re-running all evaluators per development
case, and wiring ground truth into actual F1/safety metrics, is E1 executor
work (roadmap step 6), not this step's job.

## What this deliberately does NOT satisfy yet (tracked, not hidden)

- **§5.4 dual-clinician + FHIR-expert review** — these narratives and their
  ground truth were generated synthetically by an LLM (distinct from the evaluated models) in one pass, not independently
  reviewed by two clinicians with adjudication. Fine for a development set
  used to debug prompts/harness; **not** fine to promote directly into the
  frozen pilot/final-test set without that review.
- **§5.3's narrative-generation independence** (the narrative-generation
  mechanism must be distinct from both LLMs under evaluation) — moot for a
  development set (never scored, never reported), relevant again once real
  dataset construction begins for §5.7a.
- **N per questionnaire** — 3, not the working figure of 50 (§5.7, itself
  still pending the pilot's variance estimate). This set exists to debug
  the harness, not to be the dataset.
