# Final dataset (`EXPERIMENT_PROTOCOL.md` §5.7a, roadmap step 9 — `EXPERIMENT_FREEZE.md`)

**Deterministically verified and hash-manifested (`PROTOCOL_AMENDMENT_007.md`
removed the dual-clinician/FHIR-expert review as a requirement — see
below); not yet run against either evaluated LLM.** This is the dataset
for the final test set — disjoint from
`experiment/development_dataset/`'s 9 cases and
`experiment/pilot_dataset/`'s 24 cases (different patients, values,
narratives throughout; the pilot's own cases were already used to
diagnose and fix the system, so §5.7a's disjointness rule forbids reusing
them here). Per `EXPERIMENT_FREEZE.md`: **N = 72**, not the 150 the
protocol's §5.7 named only as a pending working figure.

## Size and strata

24 cases × 3 questionnaires = **72 cases**, 3 cases per §5.3 stratum
(explicit/colloquial/temporal/negation/self-correction/absent/uncertain/noisy)
in each questionnaire — the balanced allocation `EXPERIMENT_FREEZE.md`
specifies (24/questionnaire ÷ 8 strata = 3/stratum), a coverage/symmetry
choice, **not a per-cell power guarantee** (no power was computed at the
per-questionnaire or per-stratum level — see the freeze document's own
caveat). Q3's medication counts span 0–3 across the 24 cases (5 cases
with 0 medications, spread across `negation`/`uncertain`/`noisy` strata —
more than the pilot's single zero-medication case, deliberately, to
exercise `PROTOCOL_AMENDMENT_005.md`'s empty-repeating-group fix under
more than one linguistic framing).

Case IDs: `q{1,2,3}-{201..224}`, numbered `{stratum-group}xx-{stratum
name}` in directory name — disjoint from development (`case-001..003`)
and pilot (`case-101..108`) numbering by construction.

## Layout

Identical shape to `../pilot_dataset/`/`../development_dataset/` — see
those directories' own READMEs for the full field-by-field format —
`narrative.txt` + `ground_truth.json` (`elements.GroundTruthElement`-shaped)
+ `questionnaire_response.json` per case, three directories
(`q1_oral_cancer_risk/`, `q2_vital_signs/`, `q3_medication_history/`).

## Verified, not assumed

All 72 cases' `questionnaire_response.json` run through the real
`PlanService`/`ExtractionService` (offline) produce exactly the expected
resource set per case (confirmed programmatically: no crash, expected
resource types only, correct `MedicationStatement` count per Q3 case
including the five zero-medication cases — no phantom resource) and,
walked recursively, never leave a present-but-empty `"item": []` anywhere
in the tree (`PROTOCOL_AMENDMENT_005.md`'s own fix, checked here as a
generation-time invariant, not assumed from the app-side fix alone — a
first draft of this dataset's own generator script reproduced that exact
bug independently, in `experiment/`, for its zero-medication Q3 cases,
caught by this same check before being committed).

Q3's 24 cases additionally verified via the harness's own scoring path
(`--llm fake --dataset final --questionnaires q3 --conditions B`, a
deterministic ground-truth-echoing fake LLM, no network — same
harness-mechanics-proof convention as the pilot dataset's own check):
all 24 `clinically_correct=True`, **macro F1 `1.000`**.

Q1/Q2 are not run through this same fake-LLM scoring check, for the same
reason the pilot dataset's README already documents: the convenience
fake-LLM helper (`run_executor.py`'s `_fake_llm_for_case`) has a known
element_id/slot_id naming mismatch for Q1/Q2, isolated to that one
throwaway test helper — not the harness itself (`narrative_extractor.py`/
`candidate_bc.py`/`questionnaire_specs.py` are independently verified
correct via unit tests and every real Q1/Q2 run in
`experiment/executor/evidence/pilot_run/`). The offline
`PlanService`/`ExtractionService` structural check above (resource
set/types, no crash, no empty-item-array) covers Q1/Q2 the same as Q3.

Re-run both checks:
```bash
python3 -c "
import sys; sys.path.insert(0, 'app'); sys.path.insert(0, '.')
# see experiment/final_dataset/ generation scripts' own verification pass
"
python3 -m experiment.executor.run_executor --llm fake --dataset final --questionnaires q3 --conditions B
```

## What is still outstanding before this can be called the final test set

- **§5.4's dual-clinician + FHIR-expert review is no longer required.**
  `PROTOCOL_AMENDMENT_007.md` struck this as a mandatory prerequisite:
  this study's own thesis (§2) claims an applied MDE/HL7 FHIR/LLM
  architecture evaluated on a synthetic benchmark, never clinical
  validity or care-quality/safety performance, so clinical adjudication
  is the wrong validity check for it. The deterministic technical
  validation in "Verified, not assumed" below — already performed — is
  the check this dataset's completion now depends on.
  `experiment/final_dataset/REVIEW_PACKET.md` (already generated) is kept
  as optional supporting documentation should an informal reviewer become
  available, but nothing here is blocked on it.
- **Freeze** — now closed: `experiment/final_dataset/FINAL_MANIFEST.json`
  (mirroring `experiment/pilot_dataset/PILOT_MANIFEST.json`/
  `generate_manifest.py`) hashes this dataset's 72 cases; see
  `EXPERIMENT_FREEZE.md` for the consolidated freeze record.
- **No evaluated LLM has run against this set** — same rule as the pilot
  dataset before its own real run: nothing here is prompt-tuning
  material, and running a real evaluated LLM against it starts §5.7a's
  "prompt wording is frozen" clock. Step 10 (the final run) requires a
  separate, explicit authorization, not given by this dataset's
  completion.

## Authorship caveat (same as development/pilot, restated because it matters most here)

Narratives and ground truth were generated synthetically by an LLM (distinct from the evaluated models) in one pass, and this
is the set the paper's results will actually come from. Per
`PROTOCOL_AMENDMENT_007.md`, this dataset's validity does not rest on
clinical-realism review (this study makes no clinical-validity claim) —
it rests on the deterministic technical checks above: every case's
`questionnaire_response.json` produces the expected FHIR resource set
through the real production pipeline, no malformed FHIR JSON anywhere,
and Q3's cases are independently confirmed to score exactly right against
their own ground truth via the harness's deterministic fake-LLM path.
Those checks are what "verified" means for this dataset; nothing further
gates its completion.
