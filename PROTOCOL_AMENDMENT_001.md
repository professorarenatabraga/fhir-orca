# Protocol Amendment 001 — repeating-group instance identity in the extraction pipeline

**Status of the base protocol at the time of this amendment:** FROZEN v3.1
(`EXPERIMENT_PROTOCOL.md`). No E1/E2/E3 data collection (development, pilot,
or final) had occurred yet. This amendment is filed under the header's own
rule: *"Changes after this point require a documented protocol amendment."*

## Summary

While authoring Q3 (medication history, `EXPERIMENT_PROTOCOL.md` §12 roadmap
step 4), a defect was found in the frozen codebase baseline
(`mde-fhir-conformance-v1`): the extraction pipeline silently collapses
repeated occurrences of a repeating `Questionnaire` group into a single
extracted resource, discarding all but the last occurrence's answers. Q3 was
pre-specified specifically to exercise repeating resource instances
(`MedicationStatement[0]`, `MedicationStatement[1]`, ... — §5.5.1: *"Element
identity for repeating resources (relevant from Q3 onward)"*), so this defect
is Q3-blocking, not incidental. The baseline is corrected under this
amendment, before any development/pilot/final-test data is collected.

## What was found

- `ExtractionService._flatten_qr_answers` (`app/src/services/extraction_service.py`)
  walked `QuestionnaireResponse.item` into a flat `{linkId: value}` dict. When
  a repeating group (`item.type=group`, `repeats=true`) appears more than
  once in the response — the normative FHIR/SDC representation of a
  repetition is multiple sibling `QuestionnaireResponse.item` entries sharing
  the same `linkId` — every leaf answer inside the second and subsequent
  occurrences overwrote the same dict key as the first, before extraction
  ever ran.
- Even with that fixed, `ExtractionService.extract_bundle` keyed extracted
  resources by `(resource_type, extraction_group_path)`, where
  `extraction_group_path` is the static chain of boundary-establishing group
  `linkId`s computed once at `Questionnaire`-compile time
  (`PlanService.build_slots_from_questionnaire_items`). That key carries no
  per-response repetition index at all, so distinct occurrences of the same
  group would still collide into one resource.
- The only existing precedent for "multiple instances of the same
  resourceType" in the codebase (a two-`Observation` vital-signs fixture)
  sidesteps the problem by statically enumerating two differently-named
  groups (`vital-signs-bp`, `vital-signs-hr`) rather than repeating one group
  — it does not exercise, and would not catch, this defect.
- SDC STU4 requires the corrected behavior normatively: for an item carrying
  `sdc-questionnaire-definitionExtract` that repeats, a new resource instance
  must be created for each repetition
  (<https://hl7.org/fhir/uv/sdc/STU4/en/extraction.html>).

## Scope of the fix (deliberately narrow)

- **`PlanService` is unchanged.** It compiles the static `Questionnaire`
  structure and has no visibility into how many times a patient answered a
  repeating group — it should not gain that visibility. `extraction_group_path`
  keeps its existing meaning (the static boundary-group `linkId` chain).
- **`ExtractionService` is corrected** to additionally track, purely from the
  `QuestionnaireResponse` tree at extraction time, the *occurrence index* of
  each ancestor item among its same-`linkId` siblings, and to fold the
  occurrence indices of the boundary-establishing ancestors
  (`slot.extraction_group_path`) into the resource-instance key. Runtime
  repetition identity is resolved entirely at the runtime/response layer, not
  pushed into the static plan.
- **The repeating-*question* case is explicitly left alone.** A repeating
  leaf question (`item.type != group`, `repeats=true`) is represented by FHIR
  as a single `QuestionnaireResponse.item` with multiple `answer[]` entries,
  not multiple sibling items — a structurally different case from a
  repeating *group*, and not addressed by this amendment (unchanged: only
  `answer[0]` is extracted per question; multi-answer extraction remains
  documented future work, as it already was before this amendment).

## Verification required before this amendment is considered closed

1. A repeating group carrying `definitionExtract`, answered twice in one
   `QuestionnaireResponse` → two distinct resource instances, no field
   collision.
2. The same, answered three times → three distinct instances (guards against
   a fix special-cased to exactly two).
3. No value from one occurrence leaks into another occurrence's resource.
4. A repeating *question* (not a group) keeps its existing single-item/
   multi-`answer[]` semantics, unaffected by this change.
5. Every existing `app/tests` + `experiment/` fixture (Q1/Q2-style,
   non-repeating) produces byte-identical extraction output to before this
   amendment.
6. Full existing test suite (`app/tests`, `experiment/`) and a real smoke run
   (`app/scripts/smoke_test.py`) pass, strict SDC mode included.

## Baseline tagging

`mde-fhir-conformance-v1` is left untouched as the historical record of the
codebase at protocol-freeze time. Once the fix above is verified, the
corrected codebase is tagged `research-baseline-v1` and
`EXPERIMENT_PROTOCOL.md`'s "Codebase baseline" line is updated to point to
it — this amendment is the record of why the two tags differ.
