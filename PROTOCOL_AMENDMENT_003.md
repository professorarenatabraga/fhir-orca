# Protocol Amendment 003 — repeating-group support in `SessionState`/`QuestionnaireResponseBuilder`

**Status at the time of this amendment:** `research-baseline-v2`. No E1/E2/E3
data collection had occurred yet. Found while designing the E1 Executor
A/B/C harness (`EXPERIMENT_PROTOCOL.md` §12 roadmap step 6) — specifically,
while confirming the harness's Condition B/C candidate-generation path
could reuse the *real* production pipeline
(`ConversationService.finalize_and_submit`), not a harness-only
reimplementation.

## What was found

Amendment 001 fixed `ExtractionService`'s reading of an *already
well-formed* `QuestionnaireResponse` with a repeating group into distinct
resource instances. It did not — because nothing exercised it — check the
two layers that *produce* that `QuestionnaireResponse` in the real,
deployed system:

- `ConversationService`'s live per-turn answer handling:
  `state.filled[answer.slot_id] = answer.normalized` — a plain overwrite,
  keyed only by bare `slot_id`, with no occurrence index. A second
  medication answered in the same session overwrites the first before a
  `QuestionnaireResponse` is ever built.
- `QuestionnaireResponseBuilder._group_node` — memoizes **one** group node
  per `group_path`, created on first use and reused for every subsequent
  slot in that group. Even if `state.filled[slot_id]` somehow held a list
  (`["losartan", "metformin"]`), the builder would emit multiple `answer[]`
  entries on **one** leaf item inside **one** group instance — not two
  sibling group instances — and would have no way to keep `med-name`'s and
  `med-dose-value`'s lists correctly paired by occurrence.

So the real production path from a filled interview session to a
`QuestionnaireResponse` had never supported a repeating group at all,
independent of and upstream from Amendment 001's fix.

## Scope of this amendment (deliberately narrower than the full gap)

The E1 Executor (`EXPERIMENT_PROTOCOL.md` §5.2: "all three conditions
consume the identical frozen clinical narrative per case — no live
interview inside E1") builds `SessionState.filled` **in one shot**, from an
LLM reading the whole frozen narrative — it never goes through
`ConversationService`'s per-turn `process_message`-style loop at all. So
only `QuestionnaireResponseBuilder` blocks the Executor; the live per-turn
`ConversationService` accumulation gap matters for **E2** (live interview),
not E1, and is **not** fixed here — tracked as still open, deliberately
deferred (fixing it means teaching `OrchestratorAgent` to decide *when to
loop back and ask for another occurrence* mid-conversation, a materially
different and larger problem than building a batch representation once).

## The fix

- `SlotSpec` gains `group_repeats: bool` (`PlanService`-computed, purely
  static/compile-time — mirrors how `extraction_group_path` is already
  computed): true when the group establishing a slot's
  `extraction_group_path` has `repeats=true` on its own `Questionnaire`
  item. `PlanService` still only compiles static structure — it has no
  knowledge of how many occurrences a session will produce, same principle
  as Amendment 001.
- `SessionState.filled`'s contract is now two-shaped, not one: a
  non-repeating slot is `filled[slot_id] = value`, unchanged; a slot with
  `group_repeats=True` is **not** written under its own `slot_id` at all —
  instead `filled[group_key] = List[Dict[str, Any]]`, one dict per
  occurrence, each holding `{slot_id: value}` for exactly the slots
  answered in that occurrence. `group_key` is `":".join(extraction_group_path)`
  (`_group_key` in `questionnaire_response_service.py`).
- `QuestionnaireResponseBuilder.build()` handles the two shapes separately:
  non-repeating slots go through the unchanged memoized-`_group_node` path;
  repeating-group slots are read from `filled[group_key]`, and **every**
  occurrence creates a brand-new sibling group item — never memoized,
  which is exactly the fix (the old code's bug was that one node was
  reused for the whole group's lifetime).
- Documented limitation, not hidden: a repeating group nested *inside*
  another repeating group is not supported (only the last segment of
  `extraction_group_path` may repeat) — not a shape any `Questionnaire` in
  this project uses.

**Found while verifying the fix live, not initially in scope, fixed as part
of the same amendment (not a separate stop — it is the direct, necessary
completion of making `finalize_and_submit`'s real C-gate actually work for
Q3, which is the whole point of this amendment):** two more places in
`ConversationService.finalize_and_submit` assumed every `state.filled` key
is a bare `slot_id`, silently doing nothing for a repeating-group key
instead of erroring:
- `_collect_terminology_validations` iterated `state.filled.items()`
  directly — for Q3 (every slot `group_repeats=True`), it would find **zero**
  `slot_id` keys to check at all, silently skipping `$validate-code` for
  every medication's `Coding`, never producing a false result, just an
  empty one nobody would notice was empty.
- `used_slot_ids = {sid for sid in state.filled if sid in slot_index}`,
  feeding `all_slots_verified`/`all_sdc_aligned` — same story: empty for
  Q3, and `all(...)` over an empty set is vacuously `True` in Python, so
  the `strict` gate's two most important checks (every mapping verified
  against a real `StructureDefinition`; every resource extracted via real
  `sdc-questionnaire-definitionExtract`, not the legacy fallback) would
  pass by construction for any Q3 candidate, never actually checking
  anything.

Both now also unpack `state.filled[group_key]`'s per-occurrence dicts.
Verified live: `_collect_terminology_validations`, called directly against
a real HAPI instance with two Q3 occurrences (one valid code, one
deliberately invalid), now correctly returns two results — `completed`/
`valid` and `completed`/`invalid` — where it previously returned zero.

## Verification

- 265/265 tests (`app/tests` + `experiment/`), up from 258 (7 new: 2 in
  `test_plan_service.py` for `group_repeats` compilation, 5 in
  `test_questionnaire_response_builder.py` — two/three occurrences into
  distinct sibling group items, a missing-from-`filled` group omitted (not
  emitted empty), a non-list value rejected loudly rather than silently
  coerced, and an explicit regression that a non-repeating group still
  memoizes a single node).
- An offline (no Docker) end-to-end check — `SessionState.filled` (the
  three-occurrence shape above) → `QuestionnaireResponseBuilder` →
  `ExtractionService`, exactly `ConversationService.finalize_and_submit`'s
  own call sequence, with `resolved_valuesets` populated the way the real
  async `PlanService` would (so `medicationCodeableConcept` is genuinely
  `Coding`-shaped, not degraded to a bare string from an empty
  `answer_options` list) — produced three correctly-populated, independent
  `MedicationStatement` resources: right `subject` on all three (Amendment
  002 Gap A), right `Coding` on all three (Gap C), right nested dosage
  arrays on all three (Gap B), and the third correctly carrying both
  `effectivePeriod.start` **and** `.end` for its `stopped` status — no
  value crossed between occurrences.
- A live check (real HAPI) calling `ConversationService._collect_terminology_validations`
  directly with the two-occurrence `state.filled` shape (one valid
  medication code, one deliberately invalid) — no `ConversationService`
  unit test suite exists yet in this project (it has always only been
  exercised through the live `app/scripts/smoke_test.py`, which needs
  Mongo + a real LLM key neither of which this check required), so this
  was verified live rather than added to a suite that doesn't exist:
  correctly returned two results (`completed`/`valid`,
  `completed`/`invalid`) — zero, silently, before this fix.

## Baseline tagging

Not retagged. `research-baseline-v2` still accurately describes what it
claimed (Q1–Q3 authored and validated against the applicable evaluators);
this amendment adds a capability v2 never claimed to have
(`SessionState`→`QuestionnaireResponse` for a repeating group through the
real production path). A new tag is deferred until the E1 Executor harness
this amendment unblocks is itself built and verified.
