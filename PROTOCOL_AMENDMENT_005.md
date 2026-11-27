# Protocol Amendment 005 — Two harness/artifact defects found by the formal pilot

**Status at the time of this amendment:** the formal pilot (`EXPERIMENT_PROTOCOL.md`
§12 roadmap step 7) had already run to completion once — 720/720 executions,
24 pilot cases × A/B/C × 2 LLM providers × 5 repetitions. Both defects below
were found analyzing that run's results, before any N calculation or freeze.
Sanctioned explicitly by `EXPERIMENT_PROTOCOL.md` §5.7a: *"Harness/infrastructure
bugs may still be fixed if discovered here [the pilot], but prompt wording is
frozen the moment piloting begins."* Neither fix below touches a prompt, a
pilot case, ground truth, or a metric definition.

## What was found

Analyzing the first pilot run's Condition C outcomes against the external
evaluator's own verdict (the confusion matrix `C accepted/blocked × externally
conformant/non-conformant`, per questionnaire × provider) showed:

- **OpenAI: 0 of 720 B/C candidates were ever judged externally
  non-conformant** — yet `persistence_coverage(C)` was only 0.292. Every
  single C rejection was a false positive relative to the external ruler.
- Both root causes are **questionnaire-artifact/harness properties, not
  candidate content** — confirmed because they occur with the same
  reject-reason text on the same cases regardless of which LLM produced
  the answer:

### Defect A — Q1/Q2 still use `extraction_semantics='legacy-definition-guided'`

100% of Q1's and Q2's Condition-C rejections (`80/80` each, both providers)
carried the reject reason *"um ou mais recursos foram extraídos via
convenção legada (extraction_semantics='legacy-definition-guided') ...
modo strict exige sdc-questionnaire-definitionExtract puro"*. This is a
**compile-time** property of `PlanService.build_slots_from_questionnaire_items`
(`app/src/services/plan_service.py`): a `group` item's scope is established
via the real SDC STU4 `sdc-questionnaire-definitionExtract` extension when
present, falling back to the legacy convention (a plain `item.definition`
on the group, no SDC extension) otherwise. Q3's `Questionnaire` was authored
with the real extension (`experiment/questionnaires/q3_medication_history/`,
built earlier in this project). Q1's and Q2's group items
(`tobacco-use`, `tobacco-years`, `alcohol-use`, `oral-lesion`,
`lesion-duration`, `family-history` for Q1; `vital-signs-bp`,
`vital-signs-hr`, `vital-signs-temp` for Q2) were still authored with the
legacy convention — a drift from Q3's pattern already flagged as
non-blocking during roadmap step 6, now shown at pilot scale to be the
**entire** cause of Q1/Q2's Condition-C rejections, independent of any
LLM's answer content: since Condition C's gate requires
`all_sdc_aligned` (strict mode, `evaluate_validation_policy`), any case of
Q1/Q2 is rejected by construction regardless of whether the extracted
resource is otherwise perfectly conformant.

### Defect B — `QuestionnaireResponseBuilder` leaves `item: []` present when a repeating group has zero occurrences

100% of Q3's "genuinely invalid" Condition-C rejections (`10/10` — all 5
repetitions × both providers) were **the same case**, `q3-104` ("Diego
Nascimento Rezende afirma não fazer uso de nenhum medicamento..."), with
the reject reason *"QuestionnaireResponse: inválido ... Array cannot be
empty - the property should not be present if it has no values"*. B's
`Bundle` was correct (0 `MedicationStatement` entries, matching ground
truth) — only the `QuestionnaireResponse` itself was malformed:
`QuestionnaireResponseBuilder.build()` (`app/src/services/
questionnaire_response_service.py`) initialized `qr["item"] = []`
unconditionally and never removed the key when nothing was ever appended
to it (Q3's questionnaire has exactly one top-level scope — the repeating
`medications` group — so zero medications means zero appends). FHIR JSON
requires an empty array to be **omitted**, never present-but-empty; HAPI's
`$validate` correctly rejects it. The pilot's own pre-existing unit test,
`test_repeating_group_missing_from_filled_is_omitted_not_empty`
(`app/tests/test_questionnaire_response_builder.py`), had asserted
`qr["item"] == []` under a name that already claimed the opposite — the
test itself documented the bug without catching it.

## The fix

### Defect A
Migrated Q1's and Q2's 9 group items from `item.definition` to the real
`sdc-questionnaire-definitionExtract` extension, in the exact shape Q3
already uses (`{"url": ".../sdc-questionnaire-definitionExtract",
"extension": [{"url": "definition", "valueCanonical":
"http://hl7.org/fhir/StructureDefinition/Observation"}]}`), removing the
`definition` field from those group items. Leaf items underneath were
**not** touched — their own `item.definition` resolution is unaffected by
which mechanism established the parent scope (confirmed by reading
`build_slots_from_questionnaire_items`: the recursive call over a group's
children is identical for both branches). No `definitionExtractValue`
was added (Q1/Q2's Observations do not currently set `.subject` under the
legacy path either — this migration changes *how* the group boundary is
recognized, not what gets extracted; adding subject population would be a
new feature, out of scope for this amendment). `experiment/questionnaires/`
only — `app/` untouched by this part of the fix.

### Defect B
`QuestionnaireResponseBuilder.build()` now calls a new
`_prune_empty_item_arrays(qr)` before returning — walks the whole item
tree bottom-up and deletes any `"item"` key that would be `[]`, not just
at the root. Written generally (not special-cased to Q3's shape)
specifically because a future questionnaire could have an empty group at
a nested position, not only at the root — see
`test_nested_group_that_ends_up_empty_has_its_own_item_key_pruned`.
Every existing consumer of a built `QuestionnaireResponse`
(`ExtractionService._flatten_qr_answers`, the only in-tree reader) already
accessed `.get("item", [])`/`.get("item")` defensively — never a bare
`qr["item"]` — so omitting the key introduces no new failure mode there;
confirmed by reading, not assumed.

## Verification

- `app/tests/test_questionnaire_response_builder.py`: the pre-existing
  test's assertion corrected (`"item" not in qr`, not `== []`); 3 new
  tests — the exact q3-104-shaped zero-slots-filled case, an empty
  repeating group alongside other answered content (proving only the
  empty branch is pruned), and `_prune_empty_item_arrays` exercised
  directly on a synthetic nested tree.
- Full suite: 315/315 (`app/tests` + `experiment/`), up from 312.
- Live (`experiment/questionnaires/q1_oral_cancer_risk/run_structural_check.py`,
  `.../q2_vital_signs/run_structural_check.py`,
  `.../q3_medication_history/run_full_chain_check.py` against real
  HAPI + external HL7 Validator CLI): Q1/Q2 now build slots with
  `extraction_semantics='sdc-definition-extract'` and pass the strict
  gate on their existing development cases; Q3's zero-medication case
  produces a `QuestionnaireResponse` with no `item` key, valid per both
  internal `$validate` and the external HL7 Validator CLI.
- `research-baseline-v4` tagged after this commit (the first amendment in
  this project's history to change `app/` — Defect B — since
  `research-baseline-v3`; Defect A is `experiment/`-only and would not by
  itself have required a new tag).

## Scope note — what this is not

Not a reaction to the pilot's F1 or the two providers' relative
performance — both defects are structural/serialization properties,
independent of model output quality, found by comparing Condition C's own
verdict against the external evaluator's, exactly the calibration check
§5.5.4's Gate Precision/Recall exists to enable. No prompt, pilot case,
ground truth value, or metric definition changed. The first pilot run
(720/720, real LLM calls, real cost) is preserved in full as
`experiment/executor/evidence/pilot_run_pre_amendment_005/` — real data,
but never to be used for the variance/effect-size estimate feeding the
power calculation, since a large share of its Condition-C behavior was
determined by these two defects rather than by the architectural property
being measured. The pilot is being re-run in full, from repetition 1,
under this amendment's fix, before any N calculation or freeze.
