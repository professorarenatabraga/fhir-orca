# Instrument calibration — internal (HAPI) × external validators (structural + terminology)

**Not part of the E1/E2/E3 experiment. Not a result to report as a
finding.** This is a calibration check of the measuring instrument itself —
run once on the development set, before Q3, per the review round that
requested it explicitly: *"pegar os mesmos recursos problemáticos
descobertos durante o desenvolvimento... e comparar C internal validator
verdict VS external validator verdict... como calibração da régua."*

## What it compares

`internal_vs_external.py` runs the SAME small set of resources through:
- **internal** — Condition C's own production validator,
  `app/src/services/instance_validation_service.py`, calling a live HAPI
  `$validate`;
- **external** — `experiment/evaluator/structural.py`'s
  `HL7FhirValidatorCli`, the independent HL7 FHIR Validator CLI, run
  out-of-process.

Comparison is on **normalized classification** (`execution_status ×
conformance_status`) only — never on raw message text. The two validators
are *expected* to phrase the same underlying defect differently (already
observed for `Observation.valueDecimal`: HAPI says "not a valid choice
type", the HL7 CLI says "unrecognized property" — same real defect,
independent confirmation, see `experiment/README.md`'s Phase E-eval
section) — text divergence is not itself a calibration failure. A
**classification** divergence would be.

## Cases (development-set only, not the frozen experiment dataset)

| Case | Internal (HAPI) | External (HL7 CLI) | Result |
|---|---|---|---|
| `valid_observation` | `completed`/`valid` | `completed`/`valid` | agree |
| `value_decimal` (Phase 1's defect) | `completed`/`invalid` | `completed`/`invalid` | agree |
| `missing_status` (Phase 2.2's defect) | `completed`/`invalid` | `completed`/`invalid` | agree |
| `unknown_profile` | `unavailable`/`unknown` | `unavailable`/`unknown` | agree — **conceptual agreement, different underlying mechanism** (see below) |

**4/4 semantic agreement**, run live against HAPI (`fhir-chat-orca-smoke`
Docker stack, torn down after) and the real HL7 FHIR Validator CLI jar. Raw
evidence for both sides of every case is in `evidence/` (small JSON, safe to
commit — no ~190MB jar involved).

A fifth "profile violation" case, distinct from `value_decimal`/
`missing_status`, was deliberately not added — both of those are already
StructureDefinition-level `error` issues from real validators; a synthetic
third example of the same mechanism would not add independent calibration
signal.

### `unknown_profile`: same classification, different real mechanism

This is the case the review round flagged as particularly valuable, and it's
worth spelling out exactly why the agreement is *conceptual*, not
*mechanical*:

- **HAPI** returns HTTP 200 with an `OperationOutcome` containing an
  `error`-severity issue recognizable as "profile could not be resolved" —
  `is_unknown_profile_issue` in `instance_validation_service.py` classifies
  this as `execution_status=unavailable`.
- **The HL7 FHIR Validator CLI**, run with `-no-http-access` (this project's
  reproducibility default), **crashes the process entirely** — no
  `OperationOutcome` at all — when a profile canonical isn't in the frozen
  local package set. `classify_crash` in `experiment/evaluator/structural.py`
  recognizes the specific `"Unable to find definitions at URL"` stderr
  pattern and classifies *that* as `execution_status=unavailable`.

Two structurally different failure modes (a classified issue in a normal
response vs. an uncaught process crash) converging on the same **normalized
verdict** — exactly the reason this project models `execution_status` as its
own dimension, separate from `conformance_status`, instead of inferring
conformance from HTTP status or exit code. If this convergence had NOT held
(e.g., the external evaluator silently reporting something that reads as
"valid" for an unresolvable profile), that would have been a real evaluator
defect, caught here, on four cheap development-set resources, instead of
discovered after thousands of E1 executions.

## Running it

Needs a live HAPI (e.g. `docker compose -p fhir-chat-orca-smoke -f
infra/docker-compose.yml up -d orcadb fhir mongo`) and a bootstrapped
validator jar:

```bash
HAPI_BASE=http://localhost:9099/fhir \
VALIDATOR_CLI_JAR=$(python3 -m experiment.evaluator.bootstrap_validator) \
python3 -m experiment.calibration.internal_vs_external
```

Exits non-zero and prints `NO -- INVESTIGATE` against any disagreeing case —
the intended reaction to that is to stop and investigate before touching Q3
or the dataset, not to proceed.

## Terminology calibration

`internal_vs_external_terminology.py` mirrors the script above for
`$validate-code`. It compares:
- **internal** — Condition C's own production terminology validator,
  `app/src/services/terminology_service.py`, calling a live HAPI
  `$validate-code`;
- **external** — `experiment/evaluator/terminology_hapi.py`'s
  `HapiTerminologyEvaluator`, run against an **isolated** terminology
  instance (`experiment/evaluator/terminology_instance/docker-compose.yml`
  — a separate deployment from C's own, never importing
  `TerminologyService`), loaded with the same frozen ValueSet/CodeSystem.

Independent **implementation/instance**, not necessarily a different
vendor: the requirement (per the review round) is that the classification
logic be re-derived and re-tested against its own instance, not imported
from `app/`'s `HapiTerminologyClassifier` — see `terminology_hapi.py`'s
module docstring for why the same underlying HAPI image is still an
acceptable calibration partner in this phase.

| Case | Internal (HAPI) | External (isolated HAPI) | Result |
|---|---|---|---|
| `valid_code` | `completed`/`valid` | `completed`/`valid` | agree |
| `invalid_code` | `completed`/`invalid` | `completed`/`invalid` | agree |
| `unavailable_valueset` (unregistered ValueSet) | `unavailable`/`unknown` | `unavailable`/`unknown` | agree |
| `wrong_display_valid_code` | `completed`/`valid` | `completed`/`valid` | agree |

**4/4 semantic agreement**, run live against C's own HAPI
(`fhir-chat-orca-smoke`) and a separate isolated HAPI instance
(`terminology_instance/docker-compose.yml`, `tx-eval` container, torn down
after). Raw evidence for both sides of every case is in
`evidence_terminology/`.

Run it:

```bash
HAPI_BASE=http://localhost:9099/fhir \
TX_EVAL_BASE=http://localhost:9299/fhir \
python3 -m experiment.calibration.internal_vs_external_terminology
```

(needs both C's own HAPI and the isolated `tx-eval` instance up, both with
the frozen ValueSet/CodeSystem already registered). Same non-zero-exit-on-
disagreement contract as the structural script above.
