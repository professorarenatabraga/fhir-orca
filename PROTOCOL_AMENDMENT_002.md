# Protocol Amendment 002 — contextual references and StructureDefinition-driven serialization in the extraction pipeline

**Status of the base at the time of this amendment:** `research-baseline-v1`
(Amendment 001). No E1/E2/E3 data collection (development, pilot, or final)
had occurred yet. Filed under the frozen protocol's own rule.

## Summary

While designing Q3 (medication history, `EXPERIMENT_PROTOCOL.md` §12 roadmap
step 4) against `MedicationStatement`, two further gaps in the codebase
baseline were found — both blocking, both discovered *before* writing any
Q3 fixture or dataset case:

- **Gap A** — `MedicationStatement.subject` (`1..1`, `Reference`) has no
  answer to source from: nothing in the pipeline could produce a
  cross-resource reference, contextual or otherwise.
- **Gap B** — `MedicationStatement.dosage` (`0..*`) and
  `CodeableConcept.coding` (`0..*`) serialized as a bare JSON object instead
  of an array, because list-field detection (`ExtractionService._LISTish`)
  was a small hardcoded set of field names (`identifier`/`name`/`telecom`/
  `address`) instead of being derived from the real `StructureDefinition`
  cardinality.
- **Gap C**, found while designing the fix for Gap B — a `valueCoding`
  answer was unwrapped down to its bare `code` string *before* the target
  element's type was known, so the only way to ever materialize a full
  `Coding` was through the `Extension.valueCoding` special case; a core,
  non-extension `Coding`/`CodeableConcept` target (`medicationCodeableConcept`,
  needed for a properly coded medication) could never receive one.

Both are corrected here, before any development/pilot/final-test data
collection.

## Gap A — contextual references (`definitionExtractValue` subset)

**Not solved by "the Bundle's one Patient is automatically the subject."**
That would be a proprietary rule hidden inside `ExtractionService`, coupling
extraction to how many Patients happen to be in one Bundle. Instead:
`QuestionnaireResponse.subject` (the interview's own context — the FHIR-
normative place for "who is this response about") is copied into
`MedicationStatement.subject` for every extracted instance of the scope,
via a small, explicit subset inspired by SDC STU4's
`sdc-questionnaire-definitionExtractValue` extension — **not an
implementation of it** (no FHIRPath engine in this project; see
`definition_parser.parse_definition_extract_values`).

**Two normatively distinct responsibilities, never fused into one string**
(caught in review before this amendment was closed — the first version
conflated them as a bare `"<Type>.<path>"` string, matched by field name):
`definition` is the DESTINATION (`"<StructureDefinition-canonical>#<Type>.<path>"`,
the exact same format as `item.definition`, parsed with the same
`parse_definition` and resolved/verified against the real
`StructureDefinition` by the same `structure_definition_resolver` machinery
as any other extraction target — `GroupExtractValue.target` is an
`ExtractionPath`, not a bare string); `expression` is the ORIGIN.

- Recognized on the **same item** that carries a real
  `sdc-questionnaire-definitionExtract` (not scanned recursively into
  descendants in this version).
- `expression` is checked against a **closed vocabulary**
  (`definition_parser.SUPPORTED_EXTRACT_VALUE_EXPRESSIONS`) — today exactly
  one entry, `"%resource.subject"`. An expression outside that vocabulary
  is **never ignored silently**: it is folded into the establishing scope's
  `sdc_unsupported_features` (`"definitionExtractValue:<expression>"`),
  reusing the *existing* strict-mode SDC gate — no new rejection path was
  invented.
- **`definition`'s canonical must match the scope's own canonical** — the
  exact same normative rule already enforced for a plain `item.definition`
  inside an `sdc-definition-extract` scope, applied here too:
  `PlanService` raises `ValueError` (Questionnaire treated as
  non-conformant, rejected at build/`strict` time) when it doesn't. This
  check runs on the raw parsed canonical, independent of whether the target
  `StructureDefinition` itself resolves — same as the existing
  `item.definition` check.
- **When `expression` is supported, the type it produces must be
  compatible with the target's resolved type** — `definition_parser.EXPRESSION_PRODUCES_TYPE`
  maps `"%resource.subject"` to `"Reference"`; `PlanService` resolves
  `definition`'s target (`_resolve_extract_value_target`, the same
  `resolve_element_path` walk Gap B uses, without the answer-serialization
  checks `check_type_compatibility`/`check_cardinality` that don't apply to
  a contextual value) and raises `ValueError` when the resolved type is a
  concrete mismatch (e.g. `expression` producing `Reference` pointed at a
  `code` element) — degrades gracefully (no rejection) only when the target
  `StructureDefinition` itself isn't resolvable, same philosophy as
  elsewhere in this pipeline.
- `InterviewPlan.group_extract_values: List[GroupExtractValue]` carries the
  parsed, group-scoped, resolved entries; `ExtractionService.extract_bundle`
  applies each supported one, once per already-extracted instance of the
  matching scope (`(resource_type, group_path)` — the same static key
  `extraction_group_path` uses), reading the value straight from
  `QuestionnaireResponse.subject` — never inventing one when the QR has
  none (the target element is simply left unpopulated, same as any other
  missing-required-field case the existing `$validate` safety net already
  catches).
- `PlanService` is unaffected in what it *is*: it still only compiles the
  static `Questionnaire` structure. `group_extract_values` is scope-level
  metadata parsed and resolved alongside the scope, not a new kind of
  runtime state.

Not implemented: `extractAllocateId`, transaction-`fullUrl` cross-resource
linking, or a general FHIRPath engine — deliberately out of scope. If a
future scenario needs a resource created *within the same Bundle* to be
referenced (not a resource assumed to already exist, like the Patient
here), that is a different, larger amendment.

## Gap B — StructureDefinition-driven array serialization

`ExtractionService._LISTish` is now used **only** for the legacy fallback
path (`item.definition` absent, no `StructureDefinition` available to
consult at all — genuinely no better source of truth exists there). For any
**verified**, definition-guided path, list-ness is derived from the real
model:

- `structure_definition_resolver.resolve_element_path` now accepts the
  **full pool** of resolved `StructureDefinition`s (not just the origin
  resource's own), and — Gap B's actual mechanism — when it reaches an
  element of an "opaque" complex type (not `BackboneElement`/`Element`)
  whose datatype has its *own* vendored `StructureDefinition` available
  (`http://hl7.org/fhir/StructureDefinition/<TypeCode>`), it **hops** into
  that datatype's snapshot and keeps resolving the remaining path segments
  there (chaining further hops if needed). A datatype without an available
  `StructureDefinition` (e.g. `Quantity`, `Period`, `Reference` — never
  vendored) falls back to `unverified_suffix` exactly as before this
  amendment — no regression for any existing path.
- Every segment resolved this way — in the origin resource's own snapshot
  *or* across a hop — whose `ElementDefinition.max` is `*`/`>1` is recorded
  in `ElementResolution.repeating_segments` (segment names, same vocabulary
  `_apply_path` already used for `_LISTish`), propagated onto
  `ExtractionPath.repeating_segments` by `PlanService._resolve_extraction_path`.
- `PlanService.get_plan_from_questionnaire_url` closes the `StructureDefinition`
  pool by **fixed point**: after resolving the directly-referenced SDs, it
  repeatedly scans every already-resolved snapshot for complex type codes
  it doesn't have yet and fetches them (artifact store, falling back to the
  vendored package), until nothing new is found. This is driven entirely by
  what the resolved SDs themselves declare — not a hardcoded list of
  datatypes to special-case.
- Vendored for Q3: `StructureDefinition-Dosage.json`,
  `StructureDefinition-CodeableConcept.json`
  (`app/src/services/fhir_r4_core/`), same process as the existing
  `README.md` in that directory already documents.
- `MedicationStatement.dosage.doseAndRate.doseQuantity.value`/`.unit` now
  resolves `repeating_segments == ["dosage", "doseAndRate"]`, and
  `ExtractionService._apply_path` wraps each in a real JSON array (one
  entry, since Q3 v1 needs exactly one dosage per medication) instead of a
  bare object — confirmed structurally valid against a live HAPI `$validate`.

## Gap C — datatype-aware `Coding` materialization

`ExtractionService._flatten_qr_answers` no longer unwraps a `valueCoding`
answer down to its bare `code` at flattening time — it keeps the raw
`{"valueCoding": {...}}` dict through to `_apply_path`, which now knows the
target element's resolved type
(`ExtractionPath.resolved_type_code`, populated by the same
`resolve_element_path` walk as Gap B) and materializes accordingly
(`ExtractionService._materialize_value`):

| Target type | Materialized as |
|---|---|
| plain primitive (`code`, `string`, ...) | bare code string (unchanged from before this amendment) |
| `Coding` | the full `{system, code, display}` object |
| `CodeableConcept` | `{"coding": [{system, code, display}]}` |

`CHOICE_COMPLEX_TYPES_SUPPORTED` gained `"CodeableConcept"` (previously
only `"Coding"`), so `MedicationStatement.medicationCodeableConcept` now
resolves as a valid **terminal** target on its own — no `.coding.system`/
`.code`/`.display` sub-path gymnastics needed, and no dependency on Gap B's
list-wrapping for this specific case (a `CodeableConcept` target is
materialized as a whole in one step). Any answer shape that is *not*
`valueCoding` is completely unaffected — falls through to the exact same
`unwrap_value_x` call as before this amendment.

## Verification

- 258/258 tests (`app/tests` + `experiment/`), up from 238 before this
  amendment (20 new: 5 in `test_structure_definition_resolver.py` for the
  cross-SD hop/`repeating_segments`, 7 in `test_plan_service.py` for Gaps
  A/B/C at the plan-compile level — including the two rejection cases the
  review round asked for explicitly (`definition` canonical mismatch with
  the establishing scope; supported `expression` pointed at a
  type-incompatible target) — 8 in `test_extraction_service.py` for Gaps
  A/B/C end-to-end through `extract_bundle` (including the guard that a
  list-typed terminal segment without a sub-path still raises, the
  regression that a genuinely legacy, `StructureDefinition`-less path keeps
  using `_LISTish` unchanged, and an explicit assertion that
  `dosage[0].doseAndRate[0].doseQuantity` carries `value` *and* `unit`
  together in the same logical object, never split across separate array
  entries).
- 53/53 real smoke checks (`app/scripts/smoke_test.py`), unchanged from
  before this amendment — live HAPI/Mongo, strict SDC mode included, torn
  down after, run twice (once per Gap A design iteration) — confirming zero
  regression on every existing Q1/Q2-style scenario.
- A standalone live check (not part of the permanent suite; scratchpad-only),
  re-run after the Gap A `definition`/`expression` correction, exercised the
  real `PlanService.get_plan_from_questionnaire_url` +
  `ExtractionService.extract_bundle` against a minimal, two-occurrence
  `MedicationStatement` Questionnaire (repeating group, contextual
  `subject` via `definition`+`expression`, coded medication, dosage) and
  validated both resulting resources against a live HAPI `$validate`:
  `completed`/`valid` for both, correct per-instance values (no
  cross-instance bleed), real JSON arrays for `dosage`/`doseAndRate` with
  `value`+`unit` together, `medicationCodeableConcept.coding[]` with
  `system`/`code`/`display` all preserved.

## Baseline tagging

Not retagged yet. Per the reviewer's explicit direction: Gaps A/B/C are
generic pipeline fixes, verified in isolation here — `research-baseline-v1`
stays as the calibrated, terminology-closed baseline until Q3's own
`Questionnaire`/case authoring is complete and passes both the internal and
external (structural + terminology) evaluators. Only then is a new tag
(`research-baseline-v2`) cut, covering Amendments 001 and 002 together
along with the finished Q3 scenario.
