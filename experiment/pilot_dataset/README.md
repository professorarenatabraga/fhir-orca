# Pilot dataset (`EXPERIMENT_PROTOCOL.md` §5.7/§5.7a, roadmap step 7)

**Not yet run as the pilot, and not to be reported as one.** This is the
**dataset** for §5.7a's pilot set — disjoint from
`experiment/development_dataset/`'s 9 cases (different patients, values,
narratives throughout) — plus a mechanical check that the harness runs
against it correctly. §5.6 requires two LLMs crossed with A/B/C; this
environment has real credentials for exactly one provider. Per the review
round's explicit instruction: build and verify the dataset now, do **not**
declare the pilot itself complete on a single provider.

**What "verified" means here, precisely, so it isn't mistaken for more than
it is:** every check against this dataset so far (offline
`PlanService`/`ExtractionService`, and the one `--llm fake` harness run
noted below) used a deterministic fake LLM or no LLM at all — **neither of
the two evaluated systems has seen a single case in this set.** This is
exactly the infrastructure-only work §5.7a's freeze rule anticipates and
allows ("Harness/infrastructure bugs may still be fixed if discovered
here") — it is not piloting, and does not start the clock on "prompt
wording is frozen the moment piloting begins." That freeze takes effect
only once a real evaluated LLM is run against this set. Until then, cases/
prompts here may still be corrected (as Amendment 004 was: a metrics-layer
fix, prompted by this dry run, not by any model's output) — never as a
reaction to how an evaluated model performs, because no evaluated model has
performed against this set at all yet.

## Layout

Identical shape to `../development_dataset/` (see that directory's own
`README.md` for the full field-by-field format) — `narrative.txt` +
`ground_truth.json` (separate file, `elements.GroundTruthElement`-shaped) +
`questionnaire_response.json` per case, three directories
(`q1_oral_cancer_risk/`, `q2_vital_signs/`, `q3_medication_history/`).

## Size and strata: one case per linguistic stratum, per questionnaire

8 cases × 3 questionnaires = **24 cases**, one per §5.3 stratum
(explicit/colloquial/temporal/negation/self-correction/absent/uncertain/noisy)
in each questionnaire — clean 1:1 stratum coverage, unlike the
development set's cross-questionnaire spread. Still well short of the
working final-set figure (50/questionnaire, §5.7) — sized for a first
variance estimate, not the final N. Q3's 8 cases additionally span the
medication-count range the resource was chosen to exercise: 0 (`case-104`,
an explicit "no medications" narrative — a genuine test that the pipeline
handles zero occurrences of a repeating group cleanly, not just one/many),
1, 2, and 3 medications across the other seven.

## Verified, not assumed

All 24 cases' `questionnaire_response.json` run through the real
`PlanService`/`ExtractionService` (offline) produce exactly the expected
resource set per case — including `q3-104`'s zero `MedicationStatement`
(confirmed no crash, no phantom resource) and `q3-105`'s self-correction
case (the corrected value is what's asserted, not the retracted one, same
as `q1-105`'s corrected birthdate `1989-08-25` not `1988-08-25`).

The harness (`experiment/executor/`) was additionally run end-to-end
against `q3`'s 8 pilot cases through Condition B, with a deterministic
ground-truth-echoing fake LLM (`--dataset pilot --llm fake`, no network,
same harness-mechanics-proof convention as the development set's own
check): all 8 `clinically_correct=True`, **macro F1 `1.000`**.

That run first surfaced `PROTOCOL_AMENDMENT_004.md`: before that fix, this
same check scored macro F1 `0.875` despite every case being flagged
correct — `q3-104` (zero ground-truth elements, zero candidate elements —
a correctly-recognized "no medications" case) fell into
`precision_recall_f1`'s zero-denominator convention and scored `F1=0.0`,
the same as blind hallucination. Fixed at the metric level (`G=∅, C=∅ ->
P=R=F1=1.0`, every other zero-denominator case unchanged) before any pilot
run, not worked around in this dataset.

Re-run the mechanical check:
```bash
python3 -m experiment.executor.run_executor --llm fake --dataset pilot --questionnaires q3 --conditions B
```

## Authorship caveat (same as the development set, restated because it
## matters more here)

Narratives and ground truth were generated synthetically by an LLM (distinct from the evaluated models) in one pass. This
section originally flagged that as insufficient without the §5.4
dual-clinician + FHIR-expert review; **`PROTOCOL_AMENDMENT_007.md`**
later struck that requirement entirely (this study claims no clinical
validity, so clinical adjudication was the wrong validity check for it),
replacing it with the deterministic technical validation described
elsewhere in this README. Left here, unedited otherwise, as an accurate
record of what this document said at the time N was frozen from this
pilot's results (§5.7) — see the amendment for the current requirement.
