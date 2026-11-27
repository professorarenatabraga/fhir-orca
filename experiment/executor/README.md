# E1 Executor — Conditions A/B/C (`EXPERIMENT_PROTOCOL.md` §12 roadmap step 6)

Runs one case through all three conditions (`EXPERIMENT_PROTOCOL.md` §5.1):

```
A — direct LLM -> FHIR, schema-constrained, no Questionnaire/InterviewPlan at all, no gate.
B — model-guided (real PlanService/InterviewPlan/QuestionnaireResponseBuilder/
    ExtractionService), same pipeline as C, no gate.
C — B + the real strict gate (internal $validate + $validate-code +
    sdc-questionnaire-definitionExtract-only).
```

## Architecture

- `models.py` — `ExecutionConfig` (provider/model/temperature/seed/retries/timeout/prompt
  version/retry-backoff/requests-per-minute, registered per run, never inferred
  after the fact), `LLMCallRecord` (raw prompt+response, preserved verbatim),
  `ConditionRunResult` (now carries `execution_failed`/`execution_failure_reason`
  — see below), `BCCandidate` (B/C's shared pre-gate candidate).
- `llm_client.py` — `LLMClient` protocol; `OpenAIHttpLLMClient` (plain `httpx`,
  **not** the `openai` SDK — its HTTP client fails to decompress real responses
  in this environment, confirmed via a raw `curl` succeeding against the same
  endpoint/key); `GeminiHttpLLMClient` (Google Generative Language API, same
  plain-`httpx` contract — a genuinely different provider/model family, per
  §5.6 below); `RateLimitedLLMClient` (paces calls under a provider's observed
  rate limit — Gemini's free tier is 20 req/min for `gemini-3.6-flash`,
  confirmed live); `FakeLLMClient` (deterministic, canned, injectable — proves
  harness mechanics without a real call, same injection convention as
  `HL7FhirValidatorCli`'s `run`/`InstanceValidationService`'s `transport`).
  Both real clients sleep between retries (honoring a `Retry-After` header or
  a provider's suggested-wait text before falling back to exponential backoff)
  — `EXPERIMENT_PROTOCOL.md`: "retry policy = infrastructure failure only".
- `narrative_extractor.py` — Condition B/C's **shared** one-shot LLM step
  (`EXPERIMENT_PROTOCOL.md` §5.2: no live interview inside E1). A slot with
  `SlotSpec.initial` set is never asked of the LLM — applied directly, since
  that is exactly what `Questionnaire.item.initial` means.
- `candidate_bc.py` — `build_bc_candidate` makes **exactly ONE** LLM call and
  wires its output into the **real** production functions
  (`QuestionnaireResponseBuilder`, `ExtractionService`) — not a harness
  reimplementation — returning a `BCCandidate` (bundle, `QuestionnaireResponse`,
  trace, `candidate_id`, `pre_gate_hash`). `run_executor.py` builds this once
  per case and hands the **same object** to both B's and C's `run_condition`
  (`EXPERIMENT_PROTOCOL.md` §4: "B and C share the identical pre-gate
  candidate" — true by construction now, not by two independent LLM calls
  hopefully agreeing; `candidate_id`/`pre_gate_hash` make that shared origin
  auditable in `evidence/`). `execution_failed=True` when the LLM call
  exhausted retries on an infrastructure failure — see below.
- `gate_c.py` — Condition C's gate, built entirely from **real** production
  policy functions (`evaluate_validation_policy`, `evaluate_terminology_policy`,
  `ConversationService._collect_terminology_validations`, called unbound) —
  no gate logic of its own. `run_case.py` runs it against a **deep copy** of
  the shared candidate's `qr`/`bundle`/`resource_profiles`, so the gate is
  structurally unable to mutate what B also uses.
- `direct_fhir.py` — Condition A.
- `questionnaire_specs.py` — the one place holding what's specific to each
  `Questionnaire`: Condition A's target-resource description, and the
  `Bundle -> CandidateElement` extractor used to score **all three**
  conditions identically (element_id conventions match
  `experiment/development_dataset/*/case-*/ground_truth.json` exactly).
- `run_case.py` — one case × one condition -> `experiment.metrics.safety.OutputOutcome`
  (+ `experiment.metrics.clinical_f1.score_case` records) — no metric computed
  from scratch, every verdict handed to `experiment/metrics`' own functions.
  Accepts an already-built `BCCandidate` for B/C (see above); when a call's
  retries are exhausted on an infrastructure failure, returns
  `ConditionRunResult.execution_failed=True` and **skips scoring entirely** —
  never lets an unanswered LLM call masquerade as "found nothing" (F1=0).
- `run_executor.py` — CLI, runs every case of the given questionnaires
  through the given conditions, saves full evidence (including raw LLM
  prompts/responses — B/C's shared call is written once as
  `{case_id}_BC_llm_calls.json`), prints `experiment/metrics`' own aggregates
  per condition **excluding** `execution_failed` results (which are counted
  and reported separately as `execution_failure_rate`, discriminated by
  questionnaire/provider/model — infrastructure failures are an operational/
  availability statistic, never a clinical verdict). `--requests-per-minute`
  wraps the real client in `RateLimitedLLMClient` (default 15/min for
  `gemini`, a margin under the observed 20/min free-tier cap; pass `0` to
  disable).

## Two LLM providers (`EXPERIMENT_PROTOCOL.md` §5.6)

`EXPERIMENT_PROTOCOL.md` §5.6 requires two LLMs crossed with A/B/C. This is
now onboarded for two genuinely different provider/model families —
`OpenAIHttpLLMClient` (`gpt-4o-mini`) and `GeminiHttpLLMClient`
(`gemini-3.6-flash`, Google's Generative Language API) — via
`--llm openai|gemini`, per §5.6's actual motivation (checking the
architectural effect isn't specific to one model/family) rather than a
second OpenAI model picked for convenience.

Gemini's free-tier key is rate-limited (20 req/min for `gemini-3.6-flash`,
confirmed live) and — separately — appears to also carry a daily cap: a
burst of same-day smoke-test calls once left every subsequent call
returning `HTTP 429 RESOURCE_EXHAUSTED` for over an hour, well past the
API's own suggested per-call retry wait. `RateLimitedLLMClient` (see above)
paces real calls to stay under the per-minute limit; the daily-cap
possibility is a capacity-planning input for the formal pilot's execution
window, not a harness bug.

## Real run, `q3_medication_history`'s 3 development cases, A/B/C, `gpt-4o-mini`

Live: `PlanService` (real, offline-resolved) → LLM (real OpenAI call, one
per case per B/C, one per case for A) → `QuestionnaireResponseBuilder` →
`ExtractionService` → Condition C's real gate (live HAPI `$validate`+
`$validate-code`) → external structural (live HL7 FHIR Validator CLI) →
external terminology (live isolated `tx-eval` HAPI instance) →
`experiment/metrics` scoring.

| Condition | macro F1 (candidate) | persistence_coverage | unsafe_persistence_rate | delivered_structural_conformance | delivered_terminology_conformance |
|---|---|---|---|---|---|
| A | 0.598 | 1.000 | **1.000** | 1.0 | **0.0** |
| B | 0.979 | 1.000 | 0.000 | 1.0 | 1.0 |
| C | 0.979 | 1.000 | 0.000 | 1.0 | 1.0 |

**These are development-set numbers — 3 `q3` cases, one LLM, produced while
the harness was still being built — and must never appear in the paper as
evidence of A/B/C superiority.** Their only legitimate use is: "the
apparatus is instrumented correctly and can measure real differences
between conditions." `B == C` on F1 (`0.979`) is itself the expected sanity
check (§4: B/C share the identical pre-gate candidate), not a finding. The
real claims come only from the pilot/final-test runs (§5.7a) on their own,
methodologically-selected case sets — whatever those runs show, including
`unsafe_persistence_rate(B) == unsafe_persistence_rate(C) == 0`, is the
result to report; E3's fault injection exists precisely to measure gate
detection directly, on purpose, rather than relying on a case set to
spontaneously produce enough naturally-occurring failures.

Not a cherry-picked pass, for what it is (a mechanics check) — the numbers
tell a real, interpretable story on
their own: Condition A (no `Questionnaire`/`answerValueSet` constraint) wrote
`"losartana"` instead of the frozen code `"losartan"` in all three cases —
plausible free-text generation, invalid against the terminology it was never
constrained to — so **every** Condition-A output it "delivered" (A has no
gate; `delivered` is always `True`) was externally non-conformant:
`unsafe_persistence_rate = 1.000`, `delivered_terminology_conformance = 0.0`.
B and C, sharing the identical guided pipeline, produced clean, matching
candidates (F1 sanity check B≈C holds, `EXPERIMENT_PROTOCOL.md` §4) and
nothing externally non-conformant to block, so C's gate correctly accepted
all three (`delivered = 1.000` for C too) — this run did not happen to
produce a case where C's gate needed to actually *block* something (that
mechanism is separately, unit-tested and live-verified throughout
`PROTOCOL_AMENDMENT_00{1,2,3}.md`). One genuine model disagreement, not a
harness bug: case `q3-003`'s discontinued medication was coded `"completed"`
by the model vs. `"stopped"` in the ground truth — a real, defensible
alternative reading of "foi suspenso," exactly the kind of signal Candidate
Clinical F1 exists to surface.

Evidence for every case × condition (raw LLM prompts/responses, bundles,
internal/external validation results, element-score records) in `evidence/`.

## Real run, `q3_medication_history`'s 3 development cases, A/B/C, `gemini-3.6-flash`

Evidence in `evidence/gemini/` (same shape as `evidence/` above, kept
separate so re-running one provider never overwrites the other's committed
proof).

Same live chain as the `gpt-4o-mini` run above, post B/C-dedup fix (this
run's B and C evidence files carry identical `candidate_id`/`pre_gate_hash`
— verified, not asserted). `--requests-per-minute 15` (the default for
`--llm gemini`) — 6 real calls total for 3 cases × (A + shared B/C), zero
`execution_failed`, zero retries needed.

| Condition | macro F1 (candidate) | persistence_coverage | unsafe_persistence_rate | delivered_structural_conformance | delivered_terminology_conformance |
|---|---|---|---|---|---|
| A | 0.804 | 1.000 | **1.000** | 1.0 | **0.0** |
| B | 0.661 | 1.000 | 0.000 | 1.0 | 1.0 |
| C | 0.661 | 1.000 | 0.000 | 1.0 | 1.0 |

Same development-set caveats as the `gpt-4o-mini` table apply (3 cases, not
evidence of A/B/C superiority, not a cross-LLM comparison — that's the
pilot/final-test's job). `B == C` on F1 (`0.661`) again holds — now backed
by a `candidate_id`/`pre_gate_hash` match, not just a same-looking number.
Same qualitative pattern as the OpenAI run: Condition A (unconstrained)
produced terminology-invalid output every time it "delivered"
(`unsafe_persistence_rate = 1.000`), while B/C's `Questionnaire`-constrained
pipeline stayed terminology-clean and C's gate had nothing to block
(`delivered = 1.000` for C too — this 3-case run, like the OpenAI one,
didn't happen to produce a case needing an actual block; that mechanism is
separately unit/live-verified via `PROTOCOL_AMENDMENT_00{1,2,3}.md` and
`tests/test_run_case.py`'s deep-copy/gate tests).

Re-run it:
```bash
HAPI_BASE=http://localhost:9099/fhir \
TX_EVAL_BASE=http://localhost:9299/fhir \
VALIDATOR_CLI_JAR=$(python3 -m experiment.evaluator.bootstrap_validator) \
OPENAI_API_KEY=... \
python3 -m experiment.executor.run_executor --llm openai --model gpt-4o-mini \
    --questionnaires q3 --conditions A,B,C
```
Or, with no network/credentials at all, `--llm fake` proves the harness
mechanics (routing, gating, external-evaluator wiring, metrics) with a
deterministic canned LLM.

## What this deliberately does not do yet

- **The pilot** (`EXPERIMENT_PROTOCOL.md` §12 roadmap step 7) — a **new,
  disjoint** case set (never the 9 development cases; `experiment/pilot_dataset/`
  is built and harness-verified, but no evaluated LLM has been run against
  it — see that directory's own README), systematic A/B/C × two LLMs × the
  protocol's repetition count, and the pilot's own variance/effect-size
  estimate feeding the power calculation (§5.7/§5.7a). Roadmap step 6 (this
  harness) is closed — both providers verified end-to-end against the
  development set — but the pilot itself is a separate, much larger
  undertaking (dual-clinician-quality case review still pending per
  `experiment/pilot_dataset/README.md`, systematic multi-repetition
  execution, capacity planning around Gemini's free-tier daily cap)
  deliberately not started in this same push.
- Condition C's gate here validates the extracted resources and the real
  `QuestionnaireResponse`, exactly `finalize_and_submit`'s own candidate
  set — it does not itself call `ConversationService.finalize_and_submit`
  or persist to HAPI (no transaction POST) — this is roadmap step 6's
  harness-development scope, not roadmap step 10's final execution.
- Q1/Q2 are wired into the same harness (`questionnaire_specs.py` has both)
  but have not yet been run with a real LLM — only Q3 (the hardest case,
  and the one the review round's harness-mechanics fake-LLM run already
  covered for Q1/Q2 too, minus a naming mismatch in that fake-run's own
  test helper, not in the harness — see git history).
