# Protocol Amendment 006 — root-level `definitionExtract` never reached top-level slots

**Status at the time of this amendment:** the pilot's second run
("pilot v2", `experiment/executor/evidence/pilot_run_pre_amendment_006/`
after this commit) had completed — 720/720, real LLM calls — under
`PROTOCOL_AMENDMENT_005.md`'s fix. Analyzing its results (Condition C's
`persistence_coverage` barely moved, 0.292→0.333) showed Amendment 005's
Q1/Q2 migration was **incomplete**, found and fixed before any N
calculation or freeze. Sanctioned by `EXPERIMENT_PROTOCOL.md` §5.7a, same
as Amendment 005.

## What was found

100% of Q1's and Q2's Condition-C rejections persisted in pilot v2, same
reject-reason text as before Amendment 005
(*"um ou mais recursos foram extraídos via convenção legada
(extraction_semantics='legacy-definition-guided') ..."*). That reject
message is a single, generic string covering TWO distinct causes
(`all_sdc_aligned` in `instance_validation_service.py` checks both
`extraction_semantics=='sdc-definition-extract'` AND an empty
`sdc_unsupported_features`) — it doesn't say which one actually failed,
which is why the pilot v1 analysis (`PROTOCOL_AMENDMENT_005.md`) read
this as "still legacy" without distinguishing.

Direct inspection (`_load_plan('q1')`, the exact function the harness
uses) showed the real cause: Amendment 005 migrated Q1's/Q2's **`group`
items** (the Observations) to the real SDC extension, correctly. But
`patient-name`, `patient-birthdate`, `patient-gender` are items **loose
at the Questionnaire root** — outside any `group` — and every Q1/Q2 case
answers all three. `PlanService.get_plan_from_questionnaire_url` parses a
root-level `definitionExtract` (`Questionnaire.extension`, not
`item.extension`) into `InterviewPlan.root_extraction`, but — until this
amendment — only used it to trigger automatic resource creation
(`extraction_service.py`); it never propagated `extraction_semantics`/
`group_target_profile`/`sdc_unsupported_features` to
`build_slots_from_questionnaire_items`'s top-level call, so root-level
slots always fell back to the function's default,
`'legacy-definition-guided'` — regardless of whether the Questionnaire
itself had a real root SDC scope. Q3 never hit this because it has no
loose root-level items (only the `medications` group).

The harness's own loader, `experiment/executor/run_executor.py`'s
`_load_plan`, had a second copy of the same gap: it called
`build_slots_from_questionnaire_items` directly (never
`PlanService.get_plan_from_questionnaire_url`), so it never parsed
`Questionnaire.extension` at all — fixed identically, in the same commit.

## Why this is not a workaround

Per SDC STU4's Form Data Extraction spec, a `definitionExtract` on a
`Questionnaire`'s own root establishes a real, normative extraction scope
for that resource — the standard does not distinguish "root scope" from
"item scope" for the purpose of what counts as an aligned
`sdc-definition-extract` boundary; the root's one additional, genuinely
distinct behavior is that its resource is *always* created, even with
zero contributing answers (already implemented, unchanged by this
amendment). Migrating Q1's/Q2's root-level Patient fields to use this
mechanism is applying the same normative model already used for their
Observation groups, not inventing a parser-pleasing special case. The
rejected alternative (a new flag that treats a slot as "SDC-aligned" for
gate purposes while explicitly not applying the SDC semantics the
standard actually attaches to a root scope) was correctly identified as
the worse option — it would have meant the gate's classification no
longer means what it claims to mean.

## The fix

- `app/src/services/plan_service.py::get_plan_from_questionnaire_url`:
  when `root_extraction` resolves (`resource_type is not None`), the
  top-level call to `build_slots_from_questionnaire_items` now passes
  `parent_extraction_semantics='sdc-definition-extract'`,
  `parent_group_target_profile=root_extraction.structure_definition_url`,
  `parent_sdc_unsupported_features=root_extraction.unsupported_features`.
  A `group` item with its own extension/definition always recomputes its
  own scope from itself first (unchanged code path) — it never inherits
  the parent's, so Q1/Q2's Observation groups are unaffected by this.
- `experiment/executor/run_executor.py::_load_plan`: mirrors the same
  logic (parses `questionnaire.get("extension")`, resolves the root
  type, propagates the three `parent_*` parameters, populates
  `InterviewPlan.root_extraction`) — this is the function the executor/
  pilot harness actually calls; it never routed through
  `PlanService.get_plan_from_questionnaire_url` at all.
- `experiment/questionnaires/{q1_oral_cancer_risk,q2_vital_signs}/
  Questionnaire-*.json`: added the real `sdc-questionnaire-
  definitionExtract` extension on the Questionnaire root, pointing at
  `http://hl7.org/fhir/StructureDefinition/Patient` — no other change to
  either artifact.

## What this changes in the extracted candidate — verified, not assumed

`ExtractionService.extract_bundle`'s `_establishing_profile` adds
`meta.profile` to a resource only when the establishing profile differs
from the resource type's own base canonical
(`http://hl7.org/fhir/StructureDefinition/<Type>`) — SDC's own rule
("If the resource is created by a profile definition rather than a core
resource type profile, the profile name will be added"). Since
`http://hl7.org/fhir/StructureDefinition/Patient` *is* the base
canonical, **no `meta.profile` is added** — confirmed live, not assumed.

Regression check: for all 16 Q1/Q2 pilot cases, replayed each case's
*already-recorded* pilot-v2 LLM answer (`BC_llm_calls.json`, no new LLM
call) through the old harness's saved `B_bundle.json` (reference) versus
the new code's `ExtractionService.extract_bundle` output (same `filled`,
new `_load_plan`) — **16/16 bit-for-bit identical**, no exceptions
needed. Exactly one `Patient` per case both before and after (never
duplicated — `root_instance_key` and the field-contributed instance key
share the same `(resourceType, (), ())` tuple, so root-seeding and
field-population always target the same dict). A synthetic case with
zero Patient answers confirms the SDC-mandated behavior: `Patient` is
still created, empty (`{"resourceType": "Patient"}`), never omitted.

## Verification

- `app/tests/test_plan_service.py`: 2 new tests — a root-level slot
  (`patient-name`, outside any group) now gets
  `extraction_semantics='sdc-definition-extract'` while a sibling group
  (`bp-value`) still establishes its own, independent scope; and the
  zero-answers case, asserting the resulting bundle is exactly
  `[{"resourceType": "Patient"}]`.
- Full suite: 317/317 (`app/tests` + `experiment/`), up from 315.
- Live (real HAPI + external HL7 Validator CLI): Q1 16/16, Q2 10/10
  structural checks pass; Q3 unaffected, 20/20. `_load_plan('q1')`/
  `_load_plan('q2')` confirm every slot (root-level and grouped) reports
  `extraction_semantics='sdc-definition-extract'`,
  `sdc_unsupported_features=[]`. The real `build_bc_candidate ->
  apply_strict_gate` path, fed a full Q1 narrative through a
  deterministic fake LLM, now accepts (previously rejected) — one
  `Patient`, no duplication.
- `research-baseline-v5` tagged after this commit.

## Scope note

Not a reaction to F1 or the two providers' relative performance — this
closes a governance-classification gap independent of model output
quality (the regression check above proves the actual extracted content
is unaffected). No prompt, pilot case, ground truth, or metric changed.
Pilot v2 (720/720, real cost) is preserved in full as
`experiment/executor/evidence/pilot_run_pre_amendment_006/` — not used
for variance/effect-size estimation or the freeze, same reasoning as
`pilot_run_pre_amendment_005/`. The pilot is re-run in full, from
repetition 1, under this amendment's fix ("pilot v3") before any N
calculation.
