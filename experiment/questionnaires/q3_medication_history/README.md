# Q3 — Medication history (`EXPERIMENT_PROTOCOL.md` §12 roadmap step 4)

The concrete `Questionnaire`/`ValueSet` artifact for Q3, and a full-chain
acceptance check exercising it against every internal and external
evaluator this project has — the checkpoint the review round asked for
before closing Q3 and cutting `research-baseline-v2`.

## Artifacts

- `Questionnaire-q3-medication-history.json` — one repeating group
  (`medications`, `repeats=true`), `sdc-questionnaire-definitionExtract` ->
  `MedicationStatement`, `sdc-questionnaire-definitionExtractValue` copying
  `QuestionnaireResponse.subject` into `MedicationStatement.subject`
  (`PROTOCOL_AMENDMENT_002.md` Gap A). Deliberately **no** separate
  `Medication` resource/cross-reference — `medicationCodeableConcept`
  covers a properly coded medication without it (per the reviewer's
  explicit direction not to introduce cross-resource linking Q3 doesn't
  need). Six leaf items: `status` (`code`, closed answer set),
  `medicationCodeableConcept` (`answerValueSet`-bound, Gap C), dose
  value/unit (`dosage.doseAndRate.doseQuantity`, Gap B — real nested
  arrays), `effectivePeriod.start`/`.end`.
- `ValueSet-q3-medications.json` — five common oral medications. Uses
  `http://fhir-chat-orca.dev/...` instead of this project's usual
  `http://example.org/...` convention for custom systems: the external HL7
  FHIR Validator CLI flags `example.org`/`.com`/`.net` (RFC 2606-reserved
  documentation domains) as non-conformant when they appear as a *real*
  terminology binding — never caught before because no earlier fixture ran
  a core `CodeableConcept.coding` field (as opposed to a custom extension)
  through the external validator's terminology checks. `fhir-chat-orca.dev`
  is scoped to this directory only, not a project-wide rename.

  **No separate `CodeSystem-q3-medications.json`, and none is missing** —
  reviewed and empirically confirmed, not assumed. The five concepts are
  enumerated inline in `compose.include[].concept[]`; this *is* the frozen,
  self-contained terminological artifact both evaluators load (same pattern
  already used by `app/scripts/smoke_fixtures/valueset_yes_no.json` since
  the project's foundation phase — see that file). Confirmed empirically,
  not just by precedent, with a **negative control** in
  `run_full_chain_check.py`: a code *not* in the list (`"aspirin"`) is
  correctly rejected as `completed`/`invalid` by both the internal
  (`TerminologyService`) and external (`HapiTerminologyEvaluator`)
  validators — critically, **not** `unavailable`, which is what an unknown/
  unresolvable system would produce (`terminology_hapi.py`'s
  `_UNKNOWN_CODESYSTEM_MARKER`). HAPI's own diagnostic on the rejected code
  makes the mechanism explicit: `"Unknown code
  '.../CodeSystem/q3-medications#aspirin' for **in-memory expansion** of
  ValueSet '.../ValueSet/q3-medications'"` — validation runs against the
  `ValueSet` resource's own committed content, deterministically, not
  against any external terminology state/configuration.
- `questionnaire_response_case_001.json` — the primary test case:
  Losartan 50mg + Metformin 500mg, both `active`, two occurrences of the
  `medications` group in one `QuestionnaireResponse`.
- `run_full_chain_check.py` — not a pytest suite (mirrors
  `experiment/calibration/*.py`'s own nature: a live, evidence-producing
  script). See below.

## Full-chain check

```
Questionnaire + QuestionnaireResponse (2 medications)
    -> PlanService (build_slots_from_questionnaire_items, same function the
       real async PlanService uses)
    -> ExtractionService.extract_bundle -> 2 MedicationStatement
    -> internal structural ($validate, Condition C's own HAPI)
    -> external structural (HL7 FHIR Validator CLI, independent)
    -> internal terminology ($validate-code, Condition C's own HAPI)
    -> external terminology (isolated tx-eval HAPI instance)
    -> scoring identity (experiment/metrics/elements.compose_element_id)
```

**20/20 checks passed**, live: two distinct `MedicationStatement` from the
two `medications` occurrences, no cross-instance value bleed, contextual
`subject` correct on both, `dosage`/`doseAndRate`/`doseQuantity` as real
nested arrays with `value`+`unit` together, `medicationCodeableConcept.coding[]`
correct — `completed`/`valid` on **both** the internal and external
structural evaluators and **both** the internal and external terminology
evaluators, for **both** medications — plus the negative-control pair (see
above: a code outside the ValueSet correctly rejected, not confused with
`unavailable`) — and `MedicationStatement[0]`/`[1]` confirmed as distinct
scoring identities (`experiment/metrics/elements.compose_element_id`). Raw
evidence for every stage in `evidence/`.

Run it:

```bash
HAPI_BASE=http://localhost:9099/fhir \
TX_EVAL_BASE=http://localhost:9299/fhir \
VALIDATOR_CLI_JAR=$(python3 -m experiment.evaluator.bootstrap_validator) \
python3 -m experiment.questionnaires.q3_medication_history.run_full_chain_check
```

Needs: Condition C's own HAPI (`docker compose -f infra/docker-compose.yml
up -d orcadb fhir`), an isolated tx-eval HAPI (`TX_EVAL_PORT=9299 docker
compose -f experiment/evaluator/terminology_instance/docker-compose.yml up
-d`), and a bootstrapped validator jar. Registers the `ValueSet` in both
HAPI instances (idempotent `PUT` by id) before validating.

## What this does *not* cover yet

- The development-set/final-test **case dataset** (§5.7a) — this is one
  hand-authored primary case, not the N-case-per-stratum set §5.3 requires.
  That is roadmap step 5, after `research-baseline-v2`.
- A ≥3-occurrence stress case — already covered at the unit level
  (`app/tests/test_extraction_service.py::test_repeating_group_three_occurrences_no_cross_instance_field_bleed`,
  `PROTOCOL_AMENDMENT_001.md`), not repeated here.
