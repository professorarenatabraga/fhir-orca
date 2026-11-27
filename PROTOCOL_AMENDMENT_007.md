# Protocol Amendment 007 — scope correction: applied MDE/FHIR research, not a clinical validation study

**Status at the time of this amendment:** the final test set (72 cases,
`experiment/final_dataset/`, `EXPERIMENT_PROTOCOL.md` §12 roadmap step 9)
had just been authored and committed. No LLM has been run against it; step
10 (the final test run) has not started and does not start from this
amendment. This is a protocol-text amendment, not a codebase fix — no
`app/`, `experiment/executor/`, or `experiment/metrics/` file changes as a
result of it, and no baseline retag.

## What was misaligned

`EXPERIMENT_PROTOCOL.md` §2's own words, unchanged since v1: this paper is
about **FHIR-driven MDE** — an executable-`Questionnaire`-constrained
extraction architecture (E1), its adaptability under protocol change (E2),
and its fault-detection behavior under injected failures (E3). Nowhere
does the central thesis (§2) or any of the three experiments' research
questions (§3) claim clinical validity, care-quality improvement, or
patient-safety performance — the object under test is a software
architecture evaluated on a synthetic benchmark.

§5.4, unchanged since v2, nonetheless made ground-truth review a specific
clinical-research instrument mandatory: *"two independent clinical
reviewers cover 100% of narratives/clinical ground truth with adjudication
and reported inter-rater agreement (κ); one FHIR expert covers 100% of
expected FHIR resources."* That requirement is the right instrument for a
study claiming clinical validity or diagnostic/care performance — it is
the wrong instrument for a study whose own thesis never makes that claim.
Left as originally written, it silently pulled the final test set's
completion into a clinical-validation logic the paper does not attempt,
and made two human reviewers external to this project (plus a separate
FHIR-expert reviewer, arranged separately) a hard blocker on step 10 for a
requirement the paper's own stated scope doesn't need satisfied that way.

## Why this is a legitimate scope correction, not a weakening

The synthetic benchmark's validity does not rest on a clinician's
agreement that a fictional patient's narrative is clinically plausible —
it rests on whether the pipeline correctly, deterministically, and
conformantly transforms a `Questionnaire`-constrained narrative into FHIR
resources that match a machine-checkable ground truth, and whether that
transformation holds up under HL7's own structural/terminology validators.
Every one of those checks is already implemented, already run, and
independent of any human clinical judgment:

- FHIR structural conformance — HL7 FHIR Validator CLI (§5.5.3, pinned in
  `EXPERIMENT_FREEZE.md`).
- Terminology conformance — the independent, isolated terminology
  evaluator (§5.5.3, same freeze document), never C's own runtime
  validator.
- `Questionnaire`/`QuestionnaireResponse`/`StructureDefinition`/`ValueSet`
  internal consistency — `PlanService`/`ExtractionService`, the same
  production code path E1 exercises for real, run offline against every
  case (documented per-dataset: `experiment/pilot_dataset/README.md`,
  `experiment/final_dataset/README.md`'s "Verified, not assumed").
- Element-level scoring correctness — the harness's own deterministic
  fake-LLM scoring path (ground truth in, ground truth out, exact-match
  expected), used already as a pre-execution sanity check on both the
  pilot and final datasets.

This is exactly the class of check §5.7a's freeze list already commits
this study to trusting as authoritative (the external evaluator *is* "the
experiment's ruler," per §12's own roadmap framing). Removing the
dual-clinician/FHIR-expert requirement does not remove scrutiny of the
dataset — it removes a scrutiny mechanism built for a claim this paper
does not make, and keeps the one this paper's own architecture already
depends on and already exercises.

The rejected alternative — keeping §5.4's requirement as written and
sourcing the two clinical reviewers + one FHIR reviewer before step 10 —
was not rejected because it is unavailable; it was rejected because
satisfying it would misrepresent what the resulting review certifies. A
clinician confirming a synthetic vignette's plausibility does not make
this an evaluated-for-clinical-use study, and keeping the requirement
around after concluding that would only produce a review whose
completion, once granted, invites exactly the overclaim §7/§9's threats-
to-validity discipline is supposed to guard against.

## The fix (protocol text only)

- **§5.4 Ground truth** — the sentence *"two independent clinical
  reviewers cover 100% of narratives/clinical ground truth with
  adjudication and reported inter-rater agreement (κ); one FHIR expert
  covers 100% of expected FHIR resources"* is struck as a **requirement**
  and replaced with: ground truth is authored against the frozen
  canonicalization/missingness specification below, and validated by the
  deterministic technical checks already implemented in this pipeline
  (structural + terminology external evaluators, offline
  `PlanService`/`ExtractionService` structural verification, harness
  fake-LLM scoring verification) — never by human clinical adjudication,
  because this study does not claim clinical validity. A note is added
  pointing to this amendment.
- **§11 Decisions carried over** — the line listing "made dual-clinician
  ground-truth review mandatory" as a v1→v2 decision gets an inline note
  that this amendment supersedes it for the final test set.
- **§12 roadmap step 9 / step 10** — the final test set
  (`experiment/final_dataset/`, 72 cases) no longer lists the §5.4 human
  review as an open item blocking step 10. The dataset's completion
  criterion is the deterministic verification already documented in
  `experiment/final_dataset/README.md`, not a pending external human
  review.
- **`experiment/final_dataset/README.md`** — its "What is still
  outstanding" section is updated to remove the dual-clinician/FHIR-expert
  review as a blocker, citing this amendment; the already-performed
  deterministic verification section is unchanged (it was always the
  substantive check) and is now also the *sufficient* one.
- **`EXPERIMENT_FREEZE.md`** — the "Not part of this freeze" section,
  written when the final test set did not yet exist, is updated to reflect
  that the set is now authored, hash-manifested
  (`experiment/final_dataset/FINAL_MANIFEST.json`, generated alongside
  this amendment), and no longer blocked on a human-review dependency —
  only on explicit authorization to run step 10.

`experiment/final_dataset/REVIEW_PACKET.md` (already generated) is kept as
optional supporting documentation — a reviewer may still use it
informally if one becomes available — but is no longer required, and
nothing in this project is blocked on it.

## What this does NOT change

No `app/` file, no `experiment/executor/` file, no `experiment/metrics/`
file, no prompt, no `Questionnaire`/`StructureDefinition`/`ValueSet`, no
evaluator, no metric definition, and no LLM configuration changes as a
result of this amendment. Specifically unchanged:

- the 72 final-test-set cases themselves (content, count, stratum
  allocation) — `experiment/final_dataset/`,
- **N = 72** (`EXPERIMENT_FREEZE.md`),
- the A/B/C architecture and gate logic,
- the metrics/normalization specification (§5.4's canonicalization and
  missingness taxonomy — unchanged, only the *review mechanism* for
  ground truth changes, not the ground-truth format or scoring rules),
- the two evaluated LLM providers and their framing as a
  robustness/generalization factor, not a comparison arm
  (`EXPERIMENT_FREEZE.md`'s "Research framing" section — unaffected by
  this amendment, restated here only to confirm it is not touched by it).

No baseline retag (`research-baseline-v5` stays current); no test suite
impact (`app/tests` + `experiment/` remain 317/317, unaffected — this
amendment changes no importable code).

## Scope note

Not a reaction to any unfavorable finding — no result exists yet to react
to; the final test set has not been run against either evaluated LLM.
This is a pre-execution scope correction, made before step 10, for
exactly the reason §5.7a's own freeze discipline exists: to fix what needs
fixing *before* opening the final test set to real execution, not after.
Step 10 remains gated on a separate, explicit authorization, unaffected by
this amendment.
