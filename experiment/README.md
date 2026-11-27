# Experiment implementation

Implements `EXPERIMENT_PROTOCOL.md` (v3.1, frozen). This directory is the
**experiment harness** — it evaluates the production system in `app/`, but is
never imported by it and never modifies it. Same phase-by-phase, tested,
documented discipline as `app/`'s own development history (see
`app/scripts/README.md`).

## Phase E0 — Metrics & normalization core (done)

The one piece of the protocol that is fully self-contained — pure functions,
no LLM, no FHIR server, no dataset — and therefore buildable and testable
immediately, ahead of the open items in `EXPERIMENT_PROTOCOL.md` §12.

- `metrics/normalization.py` — §5.4's canonicalization table (date → ISO
  8601, boolean → a fixed lookup table, `Coding`/`CodeableConcept` →
  `system|code` with `display` explicitly excluded from equality, `Quantity`
  → `(value, UCUM unit)`, free text → trim+casefold). Never degrades
  silently: an unrecognized value raises `NormalizationError` rather than
  being coerced to a default — a malformed value is a finding
  (`invalid-element rate`), not something to mask.
- `metrics/elements.py` — `GroundTruthElement`/`CandidateElement`, the
  three-state missingness taxonomy (`present-value` / `explicit-negation` /
  `not-mentioned`), `expected_absent` for the rare case where the correct
  output *is* an explicit absence, and `compose_element_id(path,
  resource_instance)` — element identity for scoring is `(resource instance,
  element path, normalized value)`, never a bare path, because repeating
  resources (two `MedicationStatement`s in one case, from Q3 onward) would
  otherwise collide onto the same key. Invariants enforced via
  `__post_init__` (e.g. `expected_absent` is incompatible with
  `not-mentioned` — they mean different things and the code refuses to
  conflate them).
- `metrics/clinical_f1.py` — §5.5.1's **Candidate Clinical F1** (set-based
  P/R/F1: `TP = |G∩C|`, `FP = |C-G|`, `FN = |G-C|`, so a wrong-value element
  counts as both an FP and an FN — documented explicitly, not an accidental
  double-count), macro-averaged (primary) and micro-averaged (secondary)
  aggregation, per-`ElementType` breakdown, and §5.5.5's
  hallucinated/missing/invalid-element rates as direct sub-counts of the same
  per-element verdicts. A candidate value that fails to canonicalize is
  scored as `MISMATCH_INVALID`, never as a crash and never as a silent match.
  A `not-mentioned` ground-truth element that the candidate nevertheless
  asserts a value for is always scored as a hallucination (§5.4's explicit
  rule, v3.1) — never a free pass because the element was out of scope.
- `metrics/safety.py` — §5.5.2's `OutputOutcome.delivered` distinction (A/B:
  always `True`, no gate exists; C: exactly `internally_accepted`), which is
  what makes the governance metrics below actually sensitive to Condition
  C's gate rather than to shared pre-gate candidate quality:
  - **candidate-quality metrics** (computed pre-gate, expected to be ≈equal
    between B and C by construction — documented and tested as sanity
    checks, not evidence): `acceptance_coverage`, `safe_usable_output_rate`.
  - **delivered-based governance metrics** (H2–H4's actual evidence):
    `persistence_coverage`, `unsafe_persistence_rate` (H2's primary —
    replaces v3's `Safe Usable Output Rate`, which could not distinguish B
    from C because it never referenced the gate at all — see the v3→v3.1
    changelog in `EXPERIMENT_PROTOCOL.md` §1),
    `delivered_structural_conformance`/`delivered_terminology_conformance`
    (H3/H4, operationalizing v3's undefined "persistence-eligible").
  - **gate calibration, internal to C only**: `pnpr` (gate recall, against
    the *external* evaluator's verdict, never against C's own judgment) and
    its `gate_precision` companion (so a reject-everything gate can't look
    good on recall alone).
  - `OutputOutcome.__post_init__` enforces the A/B/C asymmetry by
    construction: `internally_accepted` is required for `"C"` and forbidden
    for `"A"`/`"B"` (there is no gate to report for A/B — `None` there means
    "not applicable," never "unknown"). The external evaluator's verdict is
    two independent dimensions, `externally_structurally_accepted` /
    `externally_terminology_accepted` (needed to measure H3/H4 separately),
    with `externally_accepted` as their AND for the metrics that don't need
    the split.

75 unit tests (`experiment/tests/`), all passing, run independently of
`app/tests/` (126 tests, unaffected) — verified both separately and together
from the repo root with no path/naming collisions.

**Not yet built** (protocol §12's roadmap — this phase deliberately does not
touch them):
- the independent external evaluator harness (HL7 FHIR Validator CLI +
  frozen `hl7.fhir.r4.core#4.0.1` profile package; independent terminology
  check, architecturally decoupled from `InstanceValidationService`/
  `TerminologyService`) — `OutputOutcome`'s `externally_*_accepted` fields
  are consumed by this module as inputs, not produced by it. **This is the
  next phase (E-eval)**, per the reviewer's explicit sequencing: the
  evaluator is the experiment's ruler and needs to exist before Condition
  A/B/C outputs are generated against it;
- Condition A/B/C execution harness (calling into `app/`'s
  `PlanService`/`ConversationService`/etc. for B/C, and a comparable
  structured-output pipeline for A);
- Q3's `Questionnaire`/`MedicationStatement`/`Medication` authoring;
- the dataset (Q1–Q3 cases, structure-first ground truth, one primary
  narrative per case balanced across linguistic strata, §5.3) and its
  dual-clinician/FHIR-expert review process;
- the sample-size pilot (§5.7/§5.7a) — required before the final case count,
  and before the per-outcome mixed-model family/link (§8), are frozen;
- the statistical analysis script (§8 — mixed-effects models on
  case-aggregated outcomes, H1/H2 as the confirmatory family under Holm).

## Phase E-eval — Independent external evaluator (structural + terminology, both done)

Built next, per the review round's explicit sequencing: the evaluator is the
experiment's ruler and needs to exist, tested against real behavior, before
Condition A/B/C outputs are generated against it.

- `evaluator/models.py` — `ExecutionStatus`/`ConformanceStatus` (the same
  two/three-way vocabulary `app/src/services/instance_validation_service.py`
  already uses, deliberately, for consistency — `unavailable` is never
  conflated with `invalid`), `ExternalIssue`, `ExternalStructuralResult`,
  `ExternalTerminologyResult`.
- `evaluator/structural.py` — wraps the official **HL7 FHIR Validator CLI**
  (`org.hl7.fhir.core`, `validator_cli.jar`), run **out-of-process**,
  **never** importing `InstanceValidationService`/`TerminologyService`. Pure
  classification (`classify_operation_outcome`, `classify_crash`) separated
  from the I/O wrapper (`HL7FhirValidatorCli`, injectable subprocess runner
  — unit tests never touch the real ~190MB jar/JVM).
- `evaluator/terminology.py` — the `ExternalTerminologyEvaluator` ABC +
  `ExternalTerminologyResult`, decoupled from structural work by design so
  the concrete product/instance could be chosen later without blocking it.
- `evaluator/terminology_hapi.py` — the concrete evaluator:
  `HapiTerminologyEvaluator`, calling `ValueSet/$validate-code` against an
  **isolated** terminology instance
  (`evaluator/terminology_instance/docker-compose.yml`, a separate
  deployment from whatever backs Condition C's own runtime
  `TerminologyService` — never imported here). Own HTTP call, own
  `classify_validate_code_response`, independently re-derived and re-tested
  — even though the backing product happens to be the same HAPI image in
  this phase, the requirement is instance/implementation independence
  loaded with the same frozen artifacts, not necessarily a different
  vendor (see the module docstring). Same `unavailable`-vs-`invalid`
  classification philosophy as `HapiTerminologyClassifier` in `app/`
  because that philosophy is this project's own, not borrowed.
- `evaluator/combined.py` — bridges the three-way `ExecutionStatus ×
  ConformanceStatus` verdicts into the two booleans
  `experiment/metrics/safety.py`'s `OutputOutcome` expects. The bridge is a
  documented **policy decision** (`to_accepted_boolean`): `UNAVAILABLE`/
  `FAILED` are conservatively treated as "not accepted" for the governance
  metrics, but never silently — `evaluator_coverage` reports
  `execution_status==COMPLETED` as its own separate statistic, so a
  mis-configured profile package shows up as low coverage, not as inflated
  non-conformance.

**Verified live, not assumed** — `validator_cli.jar` 6.10.2 (downloaded from
`github.com/hapifhir/org.hl7.fhir.core/releases/download/6.10.2/`, sha256
`a3addadfa18dfa23146a0a243b6ede68eaad92157a5407738c468bb3d7e4ccd6`), driven
through the actual `HL7FhirValidatorCli` class via `live_check.py`
(`experiment/evaluator/live_evidence_example/`, 4/4 passing):

1. Valid resource → `OperationOutcome` with only warning/information issues.
2. Structurally invalid (missing required element, unrecognized `choice[x]`
   property) → `OperationOutcome` with an `error`-severity issue — the
   `Observation.valueDecimal` defect from Phase 1 reproduced independently
   against a **different validator than HAPI**: HAPI's `$validate` flags it
   as "not a valid choice type"; the HL7 CLI flags the same real defect as
   "Propriedade não reconhecida" (unrecognized property) — different
   wording, same underlying non-conformance, independent confirmation.
3. Malformed JSON input → a `fatal`-severity issue — classified as
   `ExecutionStatus.FAILED`, **never** `ConformanceStatus.INVALID` (the EV
   distinction the review round asked for explicitly).
4. An unresolvable/unregistered profile canonical, with `-no-http-access`
   set → the process **crashes entirely**, no `OperationOutcome` produced at
   all — a genuine behavior difference from HAPI's `$validate`, which always
   returns HTTP 200 with an `OperationOutcome` even for an unknown profile.
   `classify_crash` recognizes the real `"Unable to find definitions at
   URL"` stderr pattern and classifies this as `ExecutionStatus.UNAVAILABLE`
   (a recognized reason), falling back to `FAILED` for any other crash.

**Determinism/reproducibility, verified live:** `-no-http-access` genuinely
blocks all network access (confirmed via a real "Access to the internet is
not allowed by local security policy" error) and the validator falls back to
whatever FHIR packages are already in the local cache — which means package
*versions* must be pinned explicitly via `-ig <package>#<version>`
(`HL7ValidatorConfig.ig_packages`) for full determinism across runs, not left
to "latest version found locally," since the local cache can silently
accumulate more than one version over time. `HL7ValidatorConfig` is designed
to go entirely into the protocol's freeze list (§5.7a): `jar_path`,
`validator_version`, `jar_sha256`, and `ig_packages` together are exactly
what reproducibility requires.

**Vendoring, not committing, the jar**: `evaluator/vendor/VALIDATOR_RELEASE.json`
records the pinned release (tag, download URL, SHA-256, size, pinned
`ig_packages`) — the only part of the ~190MB jar that's committed.
`evaluator/bootstrap_validator.py` downloads (or verifies an already-present)
jar against that record, refusing loudly on any checksum mismatch rather
than silently reusing a corrupt or wrong-version file. `.gitignore` excludes
`experiment/evaluator/vendor/*.jar`.

34 unit tests (`experiment/evaluator/tests/`), all passing — the structural
EV1/EV2/EV3/EV4/EV5 battery requested in review (23 tests, built from **real
captured fixtures**, `tests/fixtures/validator_cli_*.json`, not hand-written
guesses at the validator's output shape, plus the bootstrap checksum-guard
tests), plus 11 tests for `terminology_hapi.py` split the same way — pure
classification (`test_terminology_hapi.py`, real captured fixtures
`tests/fixtures/tx_hapi_*.json`) from the I/O wrapper
(`test_hapi_terminology_evaluator_wrapper.py`, injected fake HTTP getter,
never touching the real isolated instance). Combined with Phase E0: **235
tests total** (`experiment/` + `app/tests/`), all passing, no collisions.

**Not yet built:**
- pinning `HL7ValidatorConfig` into an actual frozen `EXPERIMENT_PROTOCOL.md`
  §5.7a freeze-list record (this phase produced the mechanism, not yet the
  final frozen values — those wait for the dataset/profile package to exist).

The internal-vs-external calibration check suggested in review is done for
**both** structural and terminology — see "Phase Calibration" below.

## Phase Calibration — internal (HAPI) × external validators, development set only

**Not part of the E1/E2/E3 experiment, not a result to report as a
finding** — a check of the measuring instrument itself, run once before Q3,
per the review round's explicit request. Full writeup: `calibration/README.md`.

Ran `calibration/internal_vs_external.py` live (real HAPI, `fhir-chat-orca-smoke`
Docker stack, torn down after; real HL7 FHIR Validator CLI jar) on 4
development-set cases: a valid `Observation`, the Phase 1
`Observation.valueDecimal` defect, the Phase 2.2 missing-`status` defect, and
an unknown/unresolvable profile. **4/4 semantic agreement** — compared as
normalized `(execution_status, conformance_status)`, never as raw message
text (the two validators are expected, and confirmed, to phrase the same
defect differently — see Phase E-eval above).

The `unknown_profile` case is the one worth calling out specifically: HAPI
and the HL7 CLI arrive at the **same classification**
(`unavailable`/`unknown`) via **completely different real mechanisms** — HAPI
returns an HTTP 200 with a recognizable `error` issue; the HL7 CLI (run with
`-no-http-access`) crashes the process outright, with no `OperationOutcome`
at all. Two different failure shapes, normalized to one comparable verdict —
exactly what the `execution_status`/`conformance_status` split exists for.
Evidence (small JSON, both sides of all 4 cases) in `calibration/evidence/`.

Ran `calibration/internal_vs_external_terminology.py` live the same way —
C's own HAPI vs. an **isolated** `tx-eval` HAPI instance
(`evaluator/terminology_instance/docker-compose.yml`, torn down after) — on
4 `$validate-code` cases: a valid code, an out-of-ValueSet code, an
unregistered/unavailable ValueSet, and a valid code submitted with the
wrong display. **4/4 semantic agreement.** Evidence in
`calibration/evidence_terminology/`. Full writeup: `calibration/README.md`'s
"Terminology calibration" section.

## Running the tests

```bash
cd /home/note-leandro/PycharmProjects/fhir-chat-orca
python3 -m pytest experiment/tests experiment/evaluator/tests -q
```

(`app/tests/` continues to run from `app/`, as before — the three suites are
independent and do not share fixtures or conftest.)

To exercise the real HL7 FHIR Validator CLI (not part of the suite above —
needs the real jar + a JVM, and network on first run to populate the local
FHIR package cache):

```bash
VALIDATOR_CLI_JAR=/path/to/validator_cli.jar python3 -m experiment.evaluator.live_check
```
