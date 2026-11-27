# Experimental Protocol — Model-Constrained LLM Extraction for FHIR-Based Clinical Data Collection

**Status:** FROZEN v3.1 — approved experimental protocol. Changes after this point require a documented protocol amendment.

**Codebase baseline:** `research-baseline-v5` — the baseline the pilot (§12 roadmap step 7) is run against. StructureDefinition/ElementDefinition compile-time validation, `$validate` runtime instance validation, `$expand`/`$validate-code` terminology conformance, SDC STU4-aligned `definitionExtract` subset (both item-level and Questionnaire-root-level, `PROTOCOL_AMENDMENT_006.md`), repeating-group instance identity in extraction (`PROTOCOL_AMENDMENT_001.md`), contextual references + StructureDefinition-driven complex extraction (`PROTOCOL_AMENDMENT_002.md`), repeating-group support in `SessionState`/`QuestionnaireResponseBuilder`/the real gate (`PROTOCOL_AMENDMENT_003.md`, found building the E1 Executor — see below), and the empty-`item`-array fix (`PROTOCOL_AMENDMENT_005.md`). This protocol does not add FHIR/SDC features to that baseline; it defines how to evaluate it. Supersedes `research-baseline-v4` (Amendment 005 only), `research-baseline-v3` (Q1-Q3/Executor, predates both pilot-found amendments), `research-baseline-v2` (Q1–Q3 authored/validated, but predates Amendment 003), `research-baseline-v1`, and `mde-fhir-conformance-v1` (all kept as historical tags, never moved).

**What the paper is trying to show** (kept at the top, deliberately, so no later section drifts from it):

```
                       FHIR-driven MDE
                             │
             ┌───────────────┼───────────────┐
             ▼                ▼                ▼
      1. ACCURACY      2. SAFETY /       3. ADAPTABILITY
                        INTEROPERABILITY
        A vs B            A/B vs C        Questionnaire-only
   (constraint effect)  (governance      protocol changes
                          effect)
```

Three sub-studies inside one paper, each answering a different RQ, not twenty separate questions:
- **E1 — Extraction & Interoperability** (primary): accuracy (A vs B) and safety/interoperability (A/B vs C).
- **E2 — Conversational Acquisition & Adaptability** (secondary): does the live guided conversation acquire information well, and can the protocol be changed through models alone.
- **E3 — Fault Injection / Detection Effectiveness** (secondary, split out of E1 in this revision): controlled, reproducible answer to "which layer catches which known failure class."

---

## 1. Revision changelog

### v1 → v2
Split E1/E2 to remove the interview-vs-extraction confound; strengthened A into a competitive baseline; fixed the experimental unit to the case (not the raw execution) with a mixed-effects model as the primary analysis; added a sample-size justification requirement; added linguistic-difficulty strata; closed Q3 to medication history; made the two-LLM factor mandatory; made dual-clinician ground-truth review mandatory; reframed PNPR; added a fault-injection sub-study; moved adaptability fully to E2; decomposed RQ5's latency; pre-declared a primary endpoint.

### v2 → v3 (this revision)
1. **Selection-bias fix for B vs C.** v2 risked comparing B's and C's clinical F1 *after* C's gate had already filtered its sample — that inflates C's apparent accuracy by construction, not by architecture. §5.5.1 now separates **Candidate Clinical F1** (computed on every output, pre-gate, denominator never shrunk by rejection) from **Acceptance Coverage** and **Safe Usable Output Rate** (§5.5.2). A rejected C output stays in the F1 denominator as an error, exactly like an uncorrected A/B output would.
2. **Independent external evaluator, decoupled from C's own validators.** v2's "external evaluator" reused `InstanceValidationService`/`TerminologyService` — the same adapters C's own runtime gate uses — which is circular: C would look conformant by the very rule that filtered it. §5.5.3 now specifies the **HL7 FHIR Validator CLI** (`hl7.fhir.r4.core#4.0.1` + a frozen profile package) as the structural/profile judge, and an independent terminology evaluator (frozen `ValueSet`s / a terminology server instance not used by C's runtime), applied identically and only *after* generation to A's, B's, and C's outputs.
3. **Formal element-comparison specification.** "Element-level F1" is no longer left undefined. §5.5.1a now specifies a canonicalization step (dates → ISO 8601, booleans → a fixed mapping table, `Coding`/`CodeableConcept` → `system|code`, `Quantity` → `(value, UCUM unit)`, free text → declared normalization) and an explicit three-state missingness taxonomy (`present-value` / `explicit-negation` / `not-mentioned`) so "absent," "false," and "uncertain" are never conflated. Primary aggregation is macro-averaged (protects against frequent-question dominance); micro-averaged F1 is reported as a secondary.
4. **Development / Pilot / Final-test set separation**, with an explicit freeze list (§5.7a) and a hard rule against tuning prompts on pilot or final-test results.
5. **Hypotheses realigned to the constraint/governance split**, and the fault-injection sub-study promoted to its own labeled experiment, **E3**, fully out of E1's execution budget (previously §5.6 inside E1).

Two additional small fixes: narrative generation for the dataset must not use the same LLMs being evaluated (§5.4), to avoid contaminating the benchmark with the system under test; E3 is explicitly framed as a sub-study inside the same paper, not a separate research program.

### v3 → v3.1 (this revision)

A second, narrower review caught one conceptual bug and six precision fixes, all confined to E1's governance metrics and E1/E8's statistical bookkeeping — the E1/E2/E3 architecture from v3 is unchanged and stays approved.

1. **H2 didn't actually measure the B→C governance effect — fixed.** §5.5.2's `Safe Usable Output Rate`, as defined in v3, is computed on *candidates* — the same pre-gate object for B and C — so C's internal gate never enters the formula at all: `SafeUsableOutputRate(B) ≈ SafeUsableOutputRate(C)` was mathematically expected by construction, exactly like the already-acknowledged `Candidate Clinical F1(B) ≈ Candidate Clinical F1(C)` sanity check (§4) — except v3 was using it as H2's *primary* evidence for governance, which cannot work. Fixed by introducing an explicit **delivered output** concept (§5.5.2: for A/B, delivered = the candidate, always, since neither has a gate; for C, delivered = the candidate *iff* C's internal gate accepted it) and a new primary governance metric, **Unsafe Persistence Rate**, computed on delivered outputs — this is the metric that can actually differ between B and C, because `delivered` differs between them. `Safe Usable Output Rate` is kept as a secondary, candidate-quality descriptive metric, now explicitly re-labeled alongside Candidate Clinical F1 as an *expected B≈C sanity check*, not evidence.
2. **H3/H4 operationalized.** "Among persistence-eligible outputs" was undefined prose in v3. Now defined via the same `delivered` concept as fix 1: **Delivered Structural Conformance** and **Delivered Terminology Conformance** (§5.5.3a), each `= delivered outputs externally conformant on that dimension / delivered outputs` — always reported alongside **Persistence Coverage** (`= delivered / total candidates`), so a "reject everything" gate cannot look good on conformance alone (100% conformance at near-0% coverage is flagged, not hidden).
3. **External-evaluator verdict split into two dimensions.** To support fix 2, the evaluator (§5.5.3, unchanged in its independence design) now reports `externally_structurally_accepted` and `externally_terminology_accepted` separately, not one combined boolean — `Acceptance Coverage`/`Safe Usable Output Rate`'s combined "externally accepted" is their logical AND, still available, just no longer the only view.
4. **`not-mentioned` + model-asserted value is explicitly stated as a hallucination**, not merely "excluded" (§5.4) — a sentence that was implicit in the E0 implementation but not asserted in the protocol text itself, closing a real ambiguity: "excluded from the denominator" must never be read as "also excluded from penalty if invented."
5. **H1/H2 declared as the confirmatory family**, with explicit family-wise α control via the Holm procedure across exactly {H1, H2} (§8) — separate from, and prior to, the broader Holm–Bonferroni correction already applied across all pairwise/secondary comparisons.
6. **One primary narrative per case in E1**, assigned to a single linguistic stratum (§5.3), stratum-balanced across each `Questionnaire`'s cases — resolving v3's ambiguity about whether `case` or `case × narrative` was the unit. Additional narrative variants of the same case are demoted to a secondary robustness analysis, never pooled into the primary case-level unit.
7. **Mixed-model family/link is no longer asserted generically.** §8's `outcome ~ architecture + (1 | case)` was written as if one model form fit every outcome; it does not (binary outcomes need a binomial link, counts need Poisson/negative-binomial, latency is plausibly log-normal, F1 needs a proportion-appropriate treatment). The exact family/link per outcome is now explicitly deferred to be chosen *from the pilot's data* and frozen into the analysis script before the final test set is opened (§5.7a) — never chosen from final-test-set data.
8. **Final-test bug-discovery protocol added** (§5.7a): a bug found mid-final-test invalidates that run; it is never patched in place and continued. The fix is applied, the change is logged as an explicit protocol amendment, and results are collected on a new, not-yet-seen final test set — the already-run, now-invalid set is reported as such, not silently discarded.

---

## 2. Research objective and experiment map

**Central thesis** (unchanged across all revisions): constraining LLM interpretation through executable FHIR models (`Questionnaire` → `InterviewPlan`) and deterministic, validated transformations (`QuestionnaireResponse` → FHIR Bundle) improves the correctness, interoperable conformance, and traceability of clinical data capture, compared with unconstrained direct LLM-to-FHIR generation. The contribution under test is the **architecture**, not one clinical questionnaire and not one LLM.

```
E1 — EXTRACTION / INTEROPERABILITY  (PRIMARY)

        SAME frozen clinical narrative
                    │
        ┌───────────┼───────────┐
        ▼           ▼           ▼
        A           B           C
        │           │           │
        └───────────┴───────────┘
                    ↓
      Candidate outputs (ALL of them,
      including anything C's gate would
      later reject) → ground truth +
      independent external evaluator


E2 — CONVERSATIONAL ACQUISITION / ADAPTABILITY  (SECONDARY)

Structured patient case → patient simulator → live guided interview
(B/C only) → information acquired
                    +
5 controlled Questionnaire/protocol changes × A/B/C


E3 — FAULT INJECTION / DETECTION EFFECTIVENESS  (SECONDARY)

7 known failure classes, already implemented and tested in this
codebase, injected in a controlled way → which layer (if any)
catches each one, for each of A/B/C
```

**Motivating context** (as supplied by the user across review rounds, cited as reported, not independently re-verified in this session): a systematic mapping of LLM+MDE work reporting 42% of studies without any baseline; FHIR Workbench's F1≈0.36 on direct note-to-FHIR generation; FHIR-GPT's >90% exact match on several `MedicationStatement` elements (the direct motivation for Q3, §5.4); Note2FHIR's own caveat about GPT-4o-generated notes' unverifiable clinical precision (the direct motivation for §5.4's ground-truth process); JHIR work on LLM susceptibility to phrasing/omission/perturbation (the direct motivation for §5.4's linguistic-difficulty strata); HL7's FHIR R4 validation specification identifying the HL7 FHIR Validator as the tool used to validate the FHIR examples themselves against profiles (the direct motivation for §5.5.3's evaluator choice).

---

## 3. Research questions (mapped to experiment)

| RQ | Question | Experiment |
|---|---|---|
| RQ1 — Clinical information extraction | Does model-constrained extraction improve clinical information capture accuracy compared with direct LLM-to-FHIR generation? | E1 |
| RQ2 — FHIR interoperability | Does the proposed model-driven approach improve structural, profile, and terminology conformance of generated FHIR resources? | E1 |
| RQ3 — Error prevention | To what extent does model-driven validation detect and prevent non-conformant or information-losing transformations before persistence? | E1 (headline metric) + E3 (controlled, per-failure-class detail) |
| RQ4 — Adaptability | Can clinical data-collection workflows be modified through FHIR models without corresponding application-code changes? | E2 |
| RQ5 — Operational trade-off | What latency, token, and computational overhead is introduced by model-driven constraints and conformance validation? | E1 |

---

## 4. Hypotheses (realigned to the constraint/governance split)

| # | Hypothesis | Tests |
|---|---|---|
| H1 | **B** shows higher Candidate Clinical F1 than **A**. | constraint effect (A→B) — **confirmatory family (§8)** |
| H2 | **C** shows a lower **Unsafe Persistence Rate** (§5.5.2) than **A** and **B**, reported together with Persistence Coverage so a reject-everything gate cannot look good in isolation. | governance effect (B→C), headline safety claim — **confirmatory family (§8)** |
| H3 | **C** shows higher **Delivered Structural Conformance** (§5.5.3a) than **A** and **B**. | governance effect, structural precision — secondary |
| H4 | **C** shows higher **Delivered Terminology Conformance** (§5.5.3a) than **A** and **B**. | governance effect, terminology precision — secondary |
| H5 | Protocol changes require fewer application-code modifications under **C** than under **A**/**B**. (`PROTOCOL_AMENDMENT_008.md`: struck "significantly" — §6.2 is a controlled engineering evaluation over 5 deliberately chosen cases, not a sample a significance test's assumptions apply to.) | E2 |
| H6 | **C** introduces a latency overhead relative to **A**, whose magnitude is quantified (not asserted as "acceptable" — that judgment is left to the reader given the reported magnitude). | E1, decomposed cost |

**By construction, H1 is not tested as B vs C, and neither is the candidate-quality half of H2.** B and C share the identical pre-gate extraction pipeline (`Questionnaire` → `InterviewPlan` → typed slot extraction → deterministic materialization) — the only thing C adds is what happens *after* a candidate is produced. So both Candidate Clinical F1(B) ≈ Candidate Clinical F1(C) **and** Safe Usable Output Rate(B) ≈ Safe Usable Output Rate(C) (§5.5.2 — computed on candidates, before delivery) are **expected sanity checks**, not results to chase: if either diverges substantially, that is evidence of a harness bug (e.g., C's candidate capture point is not actually pre-gate), not evidence about governance. The entire B→C effect is expected to show up in H2's `delivered`-based metrics and in H3/H4, never in a candidate-level metric — this is the exact fix applied in v3.1 after v3's H2 was found not to isolate the gate's effect at all (§1). Every hypothesis is reported regardless of outcome (§8).

---

## 5. Experiment E1 — Extraction & Interoperability (primary)

### 5.1 Conditions A/B/C

Unchanged from v2's ablation design:

**A — Direct LLM → FHIR, strong baseline.** Given the target FHIR profile/schema description and structured/schema-constrained output at the API level (not free-text JSON) — matching FHIR-GPT-class practice, so a win for B/C is against a competitive baseline.

**B — Model-guided extraction, no conformance gates.** Same `Questionnaire`/`InterviewPlan`/slot prompts as C. No StructureDefinition/ElementDefinition check, no `$validate`, no `$validate-code`, no `strict` SDC gate.

**C — Full architecture.** B + StructureDefinition compatibility + `$validate` + `$validate-code` + `strict` SDC-aligned `definitionExtract` gate.

```
A → B : effect of model-constrained (schema-guided) extraction        → H1
B → C : effect of conformance governance, on top of that              → H2, H3, H4
A → C : total effect of the full architecture
```

### 5.2 Input equivalence

Unchanged: all three conditions consume the **identical frozen clinical narrative** per case — no live interview inside E1 (that is E2's separate question, §6.1). Architectural comparisons additionally hold the LLM fixed, crossed (not confounded) with the mandatory two-LLM factor (§5.6).

### 5.3 Dataset

Unchanged structurally from v2: 3 `Questionnaire`s (Q1 oral cancer risk, Q2 vital signs/risk factors, Q3 medication history — `MedicationStatement`/`Medication`, closed in v2), N cases each (N justified in §5.7, 50/questionnaire the working figure), structure-first case construction, linguistic-difficulty strata (explicit/colloquial/temporal/negation/self-correction/absent/uncertain/noisy — see v2 §5.3 for the full stratum table, unchanged here).

**Closed in this revision — one primary narrative per case.** v3 left it ambiguous whether a case could carry several narrative variants (one per stratum) while the experimental unit stayed `case` (§5.8/§8) — that would silently produce a `case × narrative` hierarchy the statistical plan doesn't model. Resolved: **each case is assigned exactly one primary narrative, in exactly one linguistic stratum**, and strata are balanced across each `Questionnaire`'s case set (e.g., roughly N/8 cases per stratum, adjusted per §5.7's pilot). This keeps `case` a clean, flat experimental unit. Additional narrative variants of the same structured case (e.g., a colloquial *and* a temporal phrasing of the same ground truth) may still be authored, but are run only as a **secondary robustness analysis**, reported separately, never pooled into the primary per-stratum or pooled E1 results.

**New in this revision — narrative-generation independence:** the natural-language narratives generated from each structured case **must not** be produced by either of the two LLMs used as the systems under evaluation (§5.6). Use human authorship, or a third, distinct generation mechanism/model not otherwise used in the experiment — in either case, subject to the same validation as any other narrative (§5.4, corrected by `PROTOCOL_AMENDMENT_007.md`). This avoids contaminating the benchmark with the same model family being scored on it.

### 5.4 Ground truth

Frozen before any system execution. **Review mechanism corrected by `PROTOCOL_AMENDMENT_007.md`**: v2's requirement that two independent clinical reviewers cover 100% of narratives/clinical ground truth with adjudication and reported inter-rater agreement (κ), plus one FHIR expert covering 100% of expected FHIR resources, is struck as a mandatory prerequisite — this study does not claim clinical validity, care-quality performance, or patient-safety performance (§2), so a clinical-adjudication instrument is the wrong validity check for it. Ground truth is instead validated by the deterministic technical checks already implemented in this pipeline: the independent structural/terminology external evaluators (§5.5.3), offline `PlanService`/`ExtractionService` structural verification (no crash, correct resource set, no malformed FHIR JSON), and the harness's own deterministic fake-LLM scoring path (ground truth in, ground truth out, exact match expected) — see `PROTOCOL_AMENDMENT_007.md` and each dataset's own README ("Verified, not assumed") for what was actually run.

**New in this revision — formal normalization specification, authored and frozen alongside ground truth, before the pilot begins (§5.7a):**

```
raw output → canonical comparison representation
```

| Type | Canonicalization rule |
|---|---|
| date / dateTime | Parse to ISO 8601 (`1978-04-11`), compare as dates, not strings — `"11/04/1978"` and `1978-04-11` are equal. |
| boolean | Map free text / coded phrasing to `true`/`false` via a fixed, versioned lookup table authored before the pilot. |
| `Coding` / `CodeableConcept` | Canonical key is `system|code`; `display` text is **not** part of the equality check (display divergence is reported separately as `display accuracy`, consistent with the terminology-service behavior already implemented). |
| `Quantity` | Canonical form is `(value, UCUM unit)`; numeric equality after normalizing to the ground truth's declared precision — `120` and `120.0` are equal once both are parsed as numbers, never compared as strings. |
| free text | Trimmed/case-folded exact match where the ground-truth element is itself free text; not used for coded/structured elements. |

**Missingness taxonomy** (resolves "absence vs. false vs. uncertain," left open in v2): every ground-truth element for a case is tagged with exactly one of:
- `present-value` — an explicit value is asserted (including an explicit negative, e.g. "never smoked" is `present-value: false`, not "missing"),
- `explicit-negation` — a sub-case of `present-value` worth tracking separately for the linguistic-strata breakdown (§5.3's "Negation" stratum),
- `not-mentioned` — genuinely absent from the narrative by design (§5.3's "Absent information" stratum).

A `not-mentioned` ground-truth element is **excluded** from that case's F1 denominator (extraction cannot be faulted for not recovering information that was never stated) unless the case's ground truth specifically expects a "no information available" / `dataAbsentReason`-style output, in which case producing *that* is the correct answer and its absence is a miss. `explicit-negation` and other `present-value` elements are always in-scope for scoring.

**Stated explicitly in this revision, to close an ambiguity in how v3 was read:** "excluded from the denominator" governs only the *penalty for not recovering* a `not-mentioned` element — it does **not** exempt a system from penalty if it invents one anyway. If a `not-mentioned` element is absent from a candidate's output, it contributes neither a true positive nor a false negative (out of scope, as above); but if a system nevertheless asserts a value for it, that assertion **is** scored — as a false positive / hallucinated element (§5.5.1), exactly as if the ground truth had no such element at all. Example: the narrative says nothing about alcohol use, and the candidate output nonetheless contains `alcohol_use = occasional` — that is a hallucination, full stop, never a free pass because the ground-truth element was out of scope.

**Endpoint aggregation:** macro-averaged across cases (protects against a few frequent questions dominating the score) is primary; micro-averaged is reported as a secondary.

### 5.5 Metrics — separated to remove the B/C selection-bias risk

**5.5.1 Candidate Clinical F1 — computed on every candidate output, before any gate**

For each of {categorical/code, boolean, numeric, date/time, free text}, using §5.4's canonicalization and missingness rules:
```
exact match, precision, recall, F1   (macro-averaged primary, micro-averaged secondary)
```
Computed identically for A, B, and C's *candidates* — for C, "candidate" is the pre-gate resource state (already materialized in this codebase as `all_candidate_resources`, before `InstanceValidationService`/`TerminologyService` run). **A rejected C candidate is never removed from this denominator.** This is what makes H1 (A vs B) and the B≈C sanity check (§4) meaningful rather than an artifact of C's own filtering.

**Element identity for repeating resources (relevant from Q3 onward):** an element's identity for scoring is `(resource instance, element path, normalized value)`, never bare `(element path, value)` — `MedicationStatement[0].medication` and `MedicationStatement[1].medication` are distinct scoring units, not one path compared against whichever value happens to be produced first. A ground-truth or candidate set that collapses repeating instances onto the same identity is a data/harness bug, not a valid scoring input, and must be rejected rather than silently merged.

**5.5.2 Delivered outputs, and the governance metrics that actually depend on the gate**

**The core fix in this revision.** v3's `Safe Usable Output Rate` was computed on *candidates* — the same pre-gate object for B and C — so C's internal gate never entered the formula, and `SafeUsableOutputRate(B) ≈ SafeUsableOutputRate(C)` was guaranteed by construction, not an empirical finding. A metric that can't move when the thing it's supposed to measure (the gate) is switched off is not measuring that thing. Fixed by defining what actually differs between conditions — **delivered**:

```
delivered(output) =
    A, B  →  always true                          (no gate exists — every candidate would be persisted)
    C     →  true iff C's own internal strict gate accepted the candidate
```

```
Persistence Coverage    = delivered outputs / total candidates
Unsafe Persistence Rate = delivered outputs the external evaluator (§5.5.3) judges NON-conformant / total candidates
```

`Unsafe Persistence Rate` is the metric that can actually distinguish B from C: for B, every non-conformant candidate is `delivered` (no gate), so it always counts against B; for C, a non-conformant candidate only counts if the gate failed to catch it. **This — not Safe Usable Output Rate — is H2's primary metric.** `Persistence Coverage` is reported alongside it, always: a gate that blocks everything drives Unsafe Persistence Rate toward 0 *and* Persistence Coverage toward 0 simultaneously, which is visibly not a win, closing the "reject everything looks great" gaming risk raised for PNPR in §5.5.4 below — the same discipline, applied here too.

```
Acceptance Coverage = candidates judged conformant by the independent external evaluator (§5.5.3) / total candidates
```
`Acceptance Coverage` is a **candidate-quality** metric (like Candidate Clinical F1 and Safe Usable Output Rate below) — computed on candidates, not on delivered outputs, so it is *also* an expected B≈C sanity check, not a governance signal. It remains useful as a description of how conformant each condition's raw generation is, before any gate has a chance to act.

`Safe Usable Output Rate` (kept, redefined as secondary) is a **candidate-quality** descriptive metric, not a governance metric:
```
Safe Usable Output Rate = candidates that are BOTH clinically correct (case-level exact match, §5.4's
                           canonicalization) AND externally accepted (§5.5.3) / total candidates
```
Computed on candidates, exactly like Candidate Clinical F1 — so `SafeUsableOutputRate(B) ≈ SafeUsableOutputRate(C)` is, like Candidate F1, an **expected sanity check** (§4), not evidence of anything about governance.

**5.5.3a Delivered conformance (H3/H4) — operationalizing "persistence-eligible"**

v3 said "among persistence-eligible outputs" without defining it. Now defined via the same `delivered` concept as above, and split by the external evaluator's two independent dimensions (§5.5.3):

```
Delivered Structural Conformance  = delivered outputs, externally structurally conformant / delivered outputs
Delivered Terminology Conformance = delivered outputs, externally terminology conformant / delivered outputs
```

Always reported next to `Persistence Coverage` — 99.9% delivered conformance at 10% coverage is a materially different, and much weaker, result than 99.9% at 98% coverage, and the protocol requires both numbers to appear together, never one without the other.

**5.5.3 Independent external evaluator — decoupled from C's own runtime validators**

The core fix in this revision. C's own `InstanceValidationService`/`TerminologyService` must **not** be reused as the judge, because C was filtered by exactly that rule — using it as the evaluator would make C look conformant by definition, not by evidence.

```
Candidate output (A, B, or C — after generation, never during)
                    │
     ┌──────────────┴──────────────┐
     ▼                              ▼
HL7 FHIR Validator CLI      Independent terminology evaluator
hl7.fhir.r4.core#4.0.1      (frozen ValueSets, or a terminology
+ frozen profile package      server instance NOT used by C's
                               own runtime $validate-code)
     └──────────────┬──────────────┘
                     ▼
        independent conformance verdict
```

- **Structure/profile:** the official **HL7 FHIR Validator CLI**, run out-of-process against a frozen `hl7.fhir.r4.core#4.0.1` package plus the same frozen profiles used to build the dataset (§5.7a) — the same tool HL7 itself uses to validate the FHIR spec's own published examples against profiles. Run identically, after the fact, against A's, B's, and C's candidate resources. Produces `externally_structurally_accepted` (boolean).
- **Terminology:** an equally independent check — either the frozen `ValueSet`s captured in ground truth, evaluated with a terminology engine not otherwise used by C, or a separate terminology-server instance not wired into C's runtime `$validate-code` calls. Whichever is chosen, it must be the **same** evaluator applied to all three arms, and it must be recorded and version-pinned in the freeze list (§5.7a). Produces `externally_terminology_accepted` (boolean).
- **Reported as two dimensions, not pre-collapsed into one** (new in this revision, needed for H3/H4, §5.5.3a): `externally_accepted` (used by Acceptance Coverage/Safe Usable Output Rate/Unsafe Persistence Rate) is their logical AND — a convenience view, not the only one.
- C's own runtime `InstanceValidationService`/`TerminologyService` remain exactly what they are: the **production gate**, exercised only inside C's own pipeline to decide persistence. They are never used as the scoring judge for any of A/B/C.

**5.5.4 Gate calibration — internal to C, now grounded against the independent evaluator instead of self-referential**

```
PNPR (gate recall)   = candidates the external evaluator judges non-conformant AND blocked by C's internal gate
                        / candidates the external evaluator judges non-conformant
Gate Precision        = candidates blocked by C's internal gate AND externally non-conformant
                        / candidates blocked by C's internal gate
```

PNPR is redefined here against the **external** evaluator's verdict (not "produced," which was ambiguous in v2), making it a genuine recall measure rather than a self-referential one. Gate Precision is added in this revision specifically to forestall the trivial "reject everything" gaming of PNPR alone — a gate with perfect recall and poor precision is not actually useful. Both are reported as descriptive properties of C, never as an A-vs-B-vs-C comparison (A/B have no gate by construction — this remains unchanged from v2's reframing).

**Relationship to §5.5.2/§5.5.3a's `delivered`-based metrics (clarified in v3.1):** PNPR/Gate Precision and Unsafe Persistence Rate/Delivered Conformance are complementary, not redundant. PNPR/Gate Precision characterize **the gate's own calibration** in isolation (of what C blocked or should have blocked, how well-aimed was it) — a C-only diagnostic. Unsafe Persistence Rate/Delivered Conformance characterize **what actually reaches persistence** and are the metrics compared across A/B/C for H2–H4 — the gate's calibration matters to the paper only insofar as it changes what gets delivered, which is exactly what those metrics measure directly.

**5.5.5 Hallucination / information loss** — unchanged from v2, using §5.4's canonicalization:
```
hallucinated-element rate, missing-element rate, invalid-element rate, silent-information-loss rate
```
(all computed on **candidates**, consistent with §5.5.1 never shrinking the denominator by rejection.)

**5.5.6 Operational cost** — unchanged from v2 (§5.9 below), decomposed by pipeline stage.

### 5.6 LLM factor (mandatory)

Unchanged from v2: two LLMs, crossed with architecture —
```
outcome ~ architecture × LLM + (1 | case)
```
version/snapshot-pinned immediately before execution begins (§5.7a's freeze list).

### 5.7 Sample-size / power justification

Unchanged process from v2: define the minimum relevant effect for each co-primary endpoint (§5.8), run a methodological pilot (kept strictly separate from the final test set — see §5.7a) to estimate variance/discordance, compute required N, freeze N before main collection. **N = 72 confirmed** (§12 roadmap step 8) — 24 cases per questionnaire, 3 per linguistic stratum (§5.3), a conservative margin above pilot v3's ~53-case closed-form estimate; the 150 (3×50) figure previously named here was always only the working figure pending the pilot's result, never a committed final N. See `EXPERIMENT_FREEZE.md`.

### 5.7a Development / Pilot / Final-test set separation (new in this revision)

Three disjoint sets, no case reused across sets:

```
DEVELOPMENT SET     — build/debug prompts and harness; system may be freely changed.
PILOT SET           — estimate variance/power for §5.7; prompts are NOT tuned based on
                       pilot results. Harness/infrastructure bugs may still be fixed if
                       discovered here, but prompt wording is frozen the moment piloting
                       begins — otherwise the pilot does not actually validate anything.
FINAL TEST SET       — fully frozen once the pilot determines N; zero changes of any kind;
                       this is the only source of results reported in the paper.
```

**Freeze list**, locked once the pilot completes and before the final test set is run:
- prompts (versioned, referenced by hash — already required by §5.9's provenance controls),
- LLM model snapshots (§5.6),
- `Questionnaire`s (Q1–Q3, exact versions),
- `StructureDefinition`s/profiles,
- `ValueSet`s,
- the external evaluator (§5.5.3: exact HL7 FHIR Validator version + frozen profile package + terminology evaluator configuration),
- the metrics/normalizer specification (§5.4's canonicalization tables and missingness taxonomy),
- exclusion criteria (§7),
- the analysis script (§8) — written and, ideally, tested against the pilot data before being run once, unmodified, on the final test set.

This is the direct mitigation for researcher-degrees-of-freedom risk: nothing on this list may be adjusted after seeing final-test-set results. The mixed-effects model's exact family/link per outcome (§8) is chosen from the **pilot's** data specifically so it can be added to this freeze list before the final test set is opened — never chosen from, or adjusted based on, final-test-set data.

**Bug discovered during the final test run (new in this revision).** If a harness/infrastructure bug is discovered *after* the final test set has been opened:
```
bug discovered during final test
        ↓
   that run is INVALID — reported as such, never silently discarded
        ↓
   do NOT patch in place and continue the same run
        ↓
   fix the bug; log it as an explicit, dated protocol amendment (what broke, what changed)
        ↓
   re-run on a NEW final test set the system has not previously been exposed to
```
The invalidated run and the amendment are both reported in the paper's methodology — this is a credibility protection, not an embarrassment to hide: a documented amendment is far less damaging to the study's validity than an undocumented silent re-run, or a same-set re-run that risks the harness having implicitly "seen" the data.

### 5.8 Co-primary endpoints (pre-declared)

E1 tests two distinct causal claims (§4), so two co-primary endpoints are declared rather than forcing one:

- **Primary — accuracy claim (H1):** Candidate Clinical F1 (§5.5.1, macro-averaged), compared A vs B.
- **Primary — safety claim (H2):** Unsafe Persistence Rate (§5.5.2), compared C vs A and C vs B, always reported with Persistence Coverage alongside it.

These two — H1's Candidate Clinical F1 and H2's Unsafe Persistence Rate — are also this study's **confirmatory family** (§8): the two claims the paper is willing to stake a corrected, family-wise significance level on. Everything else is secondary/exploratory, reported with effect sizes and (separately corrected) significance, but not part of the confirmatory claim.

**Key secondaries (pre-declared, not chosen post hoc):** Delivered Structural Conformance (H3, §5.5.3a), Delivered Terminology Conformance (H4, §5.5.3a), Persistence Coverage (§5.5.2, always reported alongside H2), Acceptance Coverage and Safe Usable Output Rate (§5.5.2, candidate-quality/sanity-check metrics), Gate Precision/Recall (§5.5.4). All other §5.5 metrics are exploratory/supporting. This ordering is part of the freeze list (§5.7a).

### 5.9 Operational cost, decomposed (RQ5 / H6)

Unchanged from v2:
```
LLM latency / FHIR validation latency ($validate) / terminology latency ($validate-code) / total latency
input tokens / output tokens / LLM calls / FHIR operations / terminology operations / estimated cost
```

### 5.10 Provenance controls

Unchanged from v2 (frozen narrative, LLM/model version, temperature, execution window, `Questionnaire`/`StructureDefinition`/`ValueSet` versions, FHIR server build/version — including the already-observed HAPI 8.10.0 diagnostic-wording sensitivity documented in `app/scripts/README.md` — versioned prompts, fixed retry cap, seeds where exposed), now additionally covering the external evaluator's own version pin (§5.5.3) and folded into §5.7a's freeze list.

---

## 6. Experiment E2 — Conversational Acquisition & Adaptability (secondary)

Unchanged from v2, reported separately from E1's causal claim:

**6.1 Conversational acquisition sub-study** — structured case → patient simulator → live guided interview (B/C only) → information acquired; a live-interview analogue of §5.5.1's metrics, never pooled with E1's frozen-narrative numbers.

**6.2 Controlled adaptability sub-study (RQ4/H5)** — 5 controlled changes (new question, `ValueSet` binding change, new `enableWhen`, new `Observation` type, profile/constraint swap) × A/B/C, measuring files changed, LOC modified, artifacts/components affected, tests affected, application-code-changed flag, build/test success, and adaptation time as a **secondary** metric only (downgraded per v2, since single-developer measurement is not a credible between-architecture time comparison unless multiple developers are used).

---

## 7. Experiment E3 — Fault Injection / Detection Effectiveness (secondary, new placement)

Pulled out of E1 in this revision, mirroring how adaptability was pulled into its own E2 sub-study in v2 — same rationale: it answers a specific, controlled question and should not share E1's execution budget or dilute E1's causal design.

Reuses already-implemented, already-tested failure modes from this codebase — no new detection code needed, only orchestration to inject each known-bad artifact and record which layer (if any) catches it, per condition:

| ID | Fault | Detecting layer in C (already implemented) |
|---|---|---|
| F1 | Wrong `choice[x]` type (`Observation.valueDecimal`) | Compile-time StructureDefinition/ElementDefinition check (Phase 2.1) |
| F2 | Missing required element (`Observation.status`) | Runtime `$validate` (Phase 2.2) |
| F3 | Cardinality violation | Compile-time cardinality check (Phase 2.1) |
| F4 | Terminology violation (unknown/wrong code) | Runtime `$validate-code` (Phase 2.3) |
| F5 | Unknown/unregistered profile | Runtime `$validate`, classified `unavailable`/`unknown`, not conflated with `invalid` (Phase 2.2) |
| F6 | Legacy extraction fallback used under `strict` | SDC-alignment gate, `all_sdc_aligned` (Phase 2.4) |
| F7 | Canonical mismatch (`item.definition` vs. its `definitionExtract` scope) | Compile-time canonical-matching check (Phase 2.4) |

Per fault, per condition (A/B/C): detected before persistence? (Y/N) · detecting layer · blocking vs. warning-only. This directly and reproducibly answers RQ3's "which layer catches which known failure class," independent of whether the main dataset happens to produce enough naturally-occurring errors of each type to be statistically informative on its own.

---

## 8. Statistical analysis

Unchanged core design from v2, restated for completeness:

- **Experimental unit = case**, not raw execution. Five repetitions per case are aggregated (e.g., per-case mean F1, per-case proportion-accepted) before any cross-condition comparison. One primary narrative per case (§5.3) — `case × narrative` is never treated as the unit for the primary analysis.
- **Primary analysis:** mixed-effects model on case-aggregated outcomes, in the general form
  ```
  outcome ~ architecture + (1 | case)
  outcome ~ architecture * LLM + (1 | case)     (with the mandatory two-LLM factor, §5.6)
  ```
  **The exact family/link is not asserted generically** — a binary outcome (e.g., delivered/not) needs a binomial link, a count (e.g., issues per resource) needs Poisson/negative-binomial, latency is plausibly log-normal, and a proportion in `[0,1]` (e.g., per-case F1) needs a proportion-appropriate treatment (e.g., beta regression or a logit transform), not an unweighted linear model applied uniformly to all of them. The family/link **per outcome** is chosen from the pilot's data (§5.7) and frozen into the analysis script, as part of §5.7a's freeze list, before the final test set is opened — this choice is never made from, or revised based on, final-test-set data.
- **Confirmatory family — H1 and H2 (new in this revision).** These are the two claims the paper commits to at a corrected family-wise significance level, via the **Holm procedure** applied specifically across `{H1, H2}` — kept explicitly separate from, and reported before, the broader correction below. H3–H6 are secondary/exploratory: reported with full rigor (effect sizes, CIs, tests) but not part of the confirmatory claim.
- **Secondary/sanity-check analyses**, on the same case-aggregated data: McNemar's test (paired binary outcomes), Wilcoxon signed-rank test (paired continuous, non-normal metrics).
- **Confidence intervals:** cluster bootstrap by case, never by raw execution.
- **Multiple comparisons (secondary/exploratory family):** Holm–Bonferroni (or equivalent) across the remaining pairwise A/B/C tests and metric families (H3–H6 and all exploratory metrics) — a separate correction from the H1/H2 confirmatory family above, not pooled with it.
- Absolute effect sizes reported alongside every test, not `p`-values alone.
- Every hypothesis (H1–H6) reported regardless of outcome — including the B≈C Candidate-F1 and B≈C Safe-Usable-Output-Rate sanity checks (§4), both expected to hold and each itself a noteworthy (negative) finding if it didn't.
- The analysis script — including the per-outcome model family/link chosen from the pilot — is written and frozen per §5.7a before the final test set is run, and is not modified afterward except via the bug-discovery/amendment protocol (§5.7a).

---

## 9. Threats to validity

Unchanged core threats from v2 (construct, internal, external, conclusion, researcher bias, the E1/E2 interview-vs-extraction confound — already resolved by §5.2's input equivalence), with two additions from this revision:

**Evaluator validity (new).** The independent external evaluator (§5.5.3) is only as trustworthy as its own configuration — an outdated or misconfigured HL7 FHIR Validator / profile package would bias all three arms identically (not favor C specifically, since it's applied uniformly), but could still under- or over-state absolute conformance rates. Mitigated by version-pinning and freezing the evaluator itself (§5.7a) and reporting its exact version in every publication of results.

**Narrative-generation contamination (new).** If the dataset's narratives were generated by the same LLM(s) being evaluated, an architecture using that LLM could appear to perform better simply because the narrative and the extractor share the same underlying model's linguistic habits. Mitigated by §5.3's rule that narrative generation uses a distinct mechanism (human authorship or a third model) from the two LLMs under evaluation.

---

## 10. RQ ↔ result mapping

| RQ | Experiment | Hypotheses | Primary result source |
|---|---|---|---|
| RQ1 — clinical extraction | E1 | H1 | §5.5.1 Candidate Clinical F1 (A vs B) |
| RQ2 — FHIR interoperability | E1 | H3, H4 | §5.5.3a Delivered Structural/Terminology Conformance (reported with Persistence Coverage) |
| RQ3 — error prevention | E1 (headline) + E3 (detail) | H2 | §5.5.2 Unsafe Persistence Rate (with Persistence Coverage); §5.5.4 PNPR/Gate Precision; §7's per-fault-class detection table |
| RQ4 — adaptability | E2 | H5 | §6.2's table |
| RQ5 — operational trade-off | E1 | H6 | §5.9 decomposed latency/operations/tokens/cost |

---

## 11. Decisions carried over (closed in v2, unchanged)

Q3 = medication history; two LLMs mandatory; ~~two independent clinical reviewers + adjudication~~ (superseded by `PROTOCOL_AMENDMENT_007.md` — see §5.4: replaced by deterministic technical validation, this study makes no clinical-validity claim); retry policy = infrastructure failure only; mixed-effects model = primary analysis. See v2's §11 for the original rationale — restated here only where this revision changed the underlying metric (§5.5.4's PNPR redefinition; primary endpoint is now the §5.8 co-primary pair, not a single metric).

## 12. Implementation roadmap and remaining open items

Ordered per the reviewer's explicit sequencing: the external evaluator is the experiment's ruler and must exist, tested, before Condition A/B/C outputs are generated against it — building the executor first and discovering evaluator limitations second would risk having to change output serialization/storage after the fact. LLM snapshot selection is deliberately kept late, since API-served models drift and pinning early just means re-pinning later.

1. ~~Protocol reviewed and frozen~~ — v3.1 (this revision).
2. ~~**Phase E0 — metrics/normalization core**~~ — done (`experiment/metrics/`): §5.4's canonicalization table, the missingness taxonomy, §5.5.1's Candidate Clinical F1 (macro/micro, per-`ElementType` breakdown, hallucinated/missing/invalid rates), and §5.5.2/§5.5.4's safety metrics. Being brought into sync with this revision's `delivered`/Unsafe Persistence Rate/Delivered Conformance redefinition before it is considered closed for this round.
3. ~~**Build the external evaluator harness**~~ (§5.5.3) — done. HL7 FHIR Validator CLI (`experiment/evaluator/structural.py`) and an independent terminology evaluator (`experiment/evaluator/terminology_hapi.py`, an isolated HAPI instance — separate deployment, never importing `TerminologyService`), both calibrated against Condition C's own internal validators (`experiment/calibration/`).
4. ~~Concrete authoring of Q3's `Questionnaire`~~ — done (`experiment/questionnaires/q3_medication_history/`), `MedicationStatement`-based, `medicationCodeableConcept` (no separate `Medication` resource needed), repeating-instance identity (§5.5.1) exercised explicitly and verified against all four evaluators (internal/external × structural/terminology) — see that directory's `README.md`. Required two protocol amendments to the codebase baseline, both found and closed before any data collection: `PROTOCOL_AMENDMENT_001.md` (repeating-group instance identity) and `PROTOCOL_AMENDMENT_002.md` (contextual references, StructureDefinition-driven complex extraction). Baseline retagged `research-baseline-v2`.
5. **Development-set dataset construction** (§5.7a) — next. Prompts and harness debugged here, freely.
6. ~~Condition A/B/C execution harness~~ — built (`experiment/executor/`), calling into `app/`'s real `PlanService`/`QuestionnaireResponseBuilder`/`ExtractionService` for B/C's shared pre-gate candidate and the real gate-policy functions for C, plus a schema-constrained direct-FHIR path for A. Verified against the development set (§12 step 5) with real LLM calls from **both** evaluated-provider families (`gpt-4o-mini`, `gemini-3.6-flash` — see `experiment/executor/README.md`): Condition A showed a real, measured `unsafe_persistence_rate` of 1.000 on its 3-case runs (an invented/free-text terminology code, correctly caught by the external evaluator, with nothing to block it — Condition A has no gate by design) against B/C's 0.000, exactly the effect H2 exists to detect, reproduced independently with each provider. Required a third protocol amendment, found and closed while building the harness, before any pilot/final-test data: `PROTOCOL_AMENDMENT_003.md` (repeating groups in `SessionState`/`QuestionnaireResponseBuilder`/`ConversationService`'s gate, upstream of Amendment 001's extraction-side fix). Onboarding the second provider surfaced two further harness-only fixes, closed the same way (found before any pilot/final-test data, `app/` untouched) and documented in `experiment/executor/README.md` rather than as protocol amendments — B/C were independently recomputing their shared pre-gate candidate via two separate LLM calls instead of one shared call (now `BCCandidate`, built once, `candidate_id`/`pre_gate_hash` auditable), and an LLM call that exhausted retries on an infrastructure failure (e.g. Gemini's free-tier `HTTP 429`) previously degraded into an empty candidate scored as "found nothing" instead of the `execution_failed` state it now produces — excluded from clinical/conformance metrics, reported separately as `execution_failure_rate` (`EXPERIMENT_PROTOCOL.md`: "retry policy = infrastructure failure only").
7. ~~Methodological pilot~~ (§5.7/§5.7a) — done. Dataset built (`experiment/pilot_dataset/`, 24 cases, disjoint from the development set, one per §5.3 stratum per questionnaire). Run three times: pilot v1 (`pilot_run_pre_amendment_005/`) and pilot v2 (`pilot_run_pre_amendment_006/`) were each invalidated for power/freeze by a defect the pilot itself surfaced — Amendment 005 (Q1/Q2's `group` items still legacy-convention) and Amendment 006 (Amendment 005's migration was itself incomplete — root-level slots needed the same propagation fix), each found and fixed before re-running, exactly what §5.7a's "harness/infrastructure bugs may still be fixed if discovered here" allows. **Pilot v3**, under `research-baseline-v5`, is final: Condition C's gate-calibration confusion matrix (accepted/blocked × externally conformant/non-conformant) came back clean — PNPR/Gate Precision = 1.0 wherever anything existed to measure, zero false positives, zero false negatives — `persistence_coverage(C)` 1.000 (OpenAI) / 0.575 (Gemini, real content-driven rejections only). The dual-clinician case review `experiment/pilot_dataset/README.md` flagged as outstanding at the time is no longer applicable — `PROTOCOL_AMENDMENT_007.md` removed that requirement from §5.4 entirely, for both the pilot and final sets, replacing it with the deterministic technical validation already run.
8. ~~Power calculation and N freeze~~ — done. **N = 72 — 24 cases per questionnaire, 3 per linguistic stratum (§5.3)**. Pilot v3's closed-form sanity-check estimates (paired-difference approximation for H1, two-proportion approximation for H2, case-aggregated over the 5 repetitions) put the most demanding requirement at 53 cases pooled; 72 is a deliberate conservative margin above that (not chased down to the minimum), replacing the 150 (3×50) figure that was only ever "the working figure pending the pilot's result" (§5.7), never a committed final N. No further power analysis or additional pilot run planned. See `EXPERIMENT_FREEZE.md`.
9. ~~Administrative freeze~~ (§5.7a's freeze list) — done. See `EXPERIMENT_FREEZE.md` for the full consolidation (baseline, LLM snapshots, execution config, prompts, `Questionnaire`/`StructureDefinition`/`ValueSet` hashes, external evaluator versions, N). The final test set (72 cases, `experiment/final_dataset/`, disjoint from both the development and pilot sets) is authored, verified (`experiment/final_dataset/README.md`'s "Verified, not assumed"), and hash-manifested (`experiment/final_dataset/FINAL_MANIFEST.json`). `PROTOCOL_AMENDMENT_007.md` corrected §5.4's ground-truth review mechanism (deterministic technical validation, not dual-clinician review) before this set was considered complete — a scope correction, not a weakening; see the amendment for why. The analysis script (`experiment/analysis/`, Python — §8's mixed-effects model as the primary analysis, `outcome ~ architecture * LLM + (1|case)` via statsmodels.MixedLM, run inside an isolated Docker image since numpy/scipy/pandas/statsmodels aren't available on the host and can't be installed there; Wilcoxon/McNemar remain exactly the secondary/sanity-check role §8 itself gives them, per an explicit correction after an earlier pass wrongly promoted them to primary — see `EXPERIMENT_FREEZE.md`'s "Analysis script" section) is implemented, unit-tested, and dry-run against the pilot v3 ledger — never the final dataset. Every item on §5.7a's freeze list is now closed.
10. ~~Final test set execution~~ (§5.7a) — done, single run, explicitly authorized. `experiment/executor/run_final_experiment.py`, mechanically identical to `run_pilot.py` (see its own docstring for the confined list of differences), against `experiment/final_dataset/`'s 72 cases — 1,440/1,440 units executed, hash-verified against `FINAL_MANIFEST.json` before the first call. 6 execution-failed units (Gemini `HTTP 503`, transient infra, never 3 consecutive — no pause triggered), handled per §5.7a's own rule, not a bug. Full raw evidence preserved (`experiment/executor/evidence/final_run/`). Results (`experiment/analysis/FINAL_RESULTS.json`, produced by the frozen, unmodified analysis script, zero tuning) are the only source of reported results — see `EXPERIMENT_FREEZE.md`'s "Final results" section for the headline numbers.

Still open, to be settled before the step that needs them (not before implementation starts in general):
- ~~Fixed retry-attempt cap and infrastructure-timeout thresholds, as concrete numbers (needed by step 6).~~ Settled in `ExecutionConfig` (`experiment/executor/models.py`): `max_retries=2`, `timeout_seconds=60.0`, exponential retry backoff (`retry_backoff_base_seconds=2.0`, capped at `retry_backoff_max_seconds=60.0`, honoring a provider's own suggested wait — `Retry-After` header or Gemini's "retry in Ns" text — when present).
- Whether E2's adaptability time metric uses multiple developers or stays descriptive-only (needed before E2 runs, independent of this roadmap's steps 1–10).
- Choice of the independent terminology evaluator's concrete instance/product (needed by step 3).

No further experiment code beyond E0 is written until this protocol is re-confirmed frozen at v3.1.

## 13. Protocol amendments

- **Amendment 001** (`PROTOCOL_AMENDMENT_001.md`) — repeating-group instance
  identity in the extraction pipeline, found and fixed during Q3 authoring
  (§12 roadmap step 4), before any development/pilot/final-test data
  collection. Codebase baseline retagged `research-baseline-v1` (see the
  header above); `mde-fhir-conformance-v1` kept as the pre-amendment
  historical tag.
- **Amendment 002** (`PROTOCOL_AMENDMENT_002.md`) — also found during Q3
  authoring, before any data collection: (Gap A) a minimal, explicit
  `definitionExtractValue`-inspired subset for contextual references
  (`QuestionnaireResponse.subject` -> `MedicationStatement.subject`); (Gap B)
  list-field serialization driven by real `StructureDefinition` cardinality
  (replacing a hardcoded field-name set) for repeating complex fields like
  `dosage`/`CodeableConcept.coding`; (Gap C) `valueCoding` answers
  materialized according to the target element's actual type (primitive vs.
  `Coding` vs. `CodeableConcept`) instead of being unwrapped to a bare code
  before the target type is known. Not yet retagged — `research-baseline-v1`
  stays current until Q3's own Questionnaire/cases are complete and pass
  both evaluators; `research-baseline-v2` will cover Amendments 001+002
  together.
- **Amendment 003** (`PROTOCOL_AMENDMENT_003.md`) — found while designing
  the E1 Executor A/B/C harness (§12 roadmap step 6): the real production
  path from a filled interview session to a `QuestionnaireResponse`
  (`QuestionnaireResponseBuilder`) never supported a repeating group at
  all, independent of Amendment 001's fix one layer downstream — a
  second occurrence would overwrite the first before extraction ever saw
  it. Fixed for the batch/one-shot case E1 needs; `ConversationService`'s
  live per-turn accumulation (E2's concern) deliberately left open, tracked
  in the amendment. Verified against the E1 Executor's real run (§12 step
  6) — baseline retagged `research-baseline-v3` (see the header above);
  `research-baseline-v2` kept as the pre-amendment historical tag (it
  covers Q1–Q3 authoring, not the Executor's own results, which postdate
  it).
- **Amendment 004** (`PROTOCOL_AMENDMENT_004.md`) — found verifying the
  pilot dataset's harness mechanics (§12 step 7), before the pilot itself
  is run: §5.4 leaves the empty-ground-truth/empty-candidate case of
  Candidate Clinical F1 (§5.5.1) implicit — `experiment/metrics/clinical_f1.
  precision_recall_f1`'s zero-denominator convention scored it `F1=0.0`,
  the same as blind hallucination. Now `P=R=F1=1.0` for that one case only
  (`TP=FP=FN=0`); every other zero-denominator case unchanged. Entirely
  within `experiment/metrics/` — `app/` untouched, no baseline retag.
- **Amendment 005** (`PROTOCOL_AMENDMENT_005.md`) — found analyzing the
  formal pilot's FIRST run (720/720, real LLM calls): Q1's/Q2's group
  items still used the legacy `item.definition`-only convention instead
  of the real SDC `sdc-questionnaire-definitionExtract` extension Q3
  already used, so Condition C's strict gate rejected them by
  construction — 100% false positive relative to the external evaluator's
  own verdict, confirmed via the accepted/blocked × externally-conformant
  confusion matrix. Migrated to match Q3's pattern
  (`experiment/`-only). Separately, `QuestionnaireResponseBuilder` left
  `QuestionnaireResponse.item: []` present-but-empty for a genuine
  zero-occurrence repeating group (Q3's case `q3-104`, "no medications")
  — FHIR JSON requires the key omitted; fixed with a general, recursive
  prune, not special-cased to the root (`app/`). First amendment to touch
  `app/` since `research-baseline-v3` — retagged `research-baseline-v4`.
  Pilot v1 preserved as `pilot_run_pre_amendment_005/`, not used for
  power/freeze.
- **Amendment 006** (`PROTOCOL_AMENDMENT_006.md`) — found analyzing the
  pilot's SECOND run ("pilot v2", under Amendment 005's fix):
  `persistence_coverage(C)` for Q1/Q2 barely moved, because Amendment
  005's migration only covered Q1's/Q2's `group` items (the
  Observations) — `patient-name`/`patient-birthdate`/`patient-gender` are
  loose at the Questionnaire root (no enclosing `group`), and
  `PlanService`'s root-level `definitionExtract` (`InterviewPlan.
  root_extraction`) had never propagated `extraction_semantics` to
  top-level slots, only triggered automatic resource creation. Per SDC
  STU4, a root-level `definitionExtract` establishes a real, normative
  scope like any item-level one (not a special case invented to satisfy
  the gate) — `PlanService.get_plan_from_questionnaire_url` and the
  executor's own `_load_plan` (a second copy of the same gap) now
  propagate it; Q1/Q2 gained the root extension pointing at `Patient`.
  Regression-verified against all 16 Q1/Q2 pilot cases' already-recorded
  LLM answers: bit-for-bit identical extracted content, one `Patient`
  per case (never duplicated), and — per the same SDC rule — `Patient`
  still created empty when zero fields are answered. `research-baseline-v5`.
  Pilot v2 preserved as `pilot_run_pre_amendment_006/`, not used for
  power/freeze.
- **Amendment 007** (`PROTOCOL_AMENDMENT_007.md`) — a protocol-text scope
  correction, found and applied after the final test set (§12 roadmap
  step 9, `experiment/final_dataset/`, 72 cases) was authored but before
  step 10 (final execution). §5.4's ground-truth review requirement (two
  independent clinical reviewers + adjudication + κ, one FHIR expert) is
  struck as mandatory — this study's own §2 thesis claims an applied
  MDE/HL7 FHIR/LLM architecture evaluated on a synthetic benchmark, never
  clinical validity, care-quality, or patient-safety performance, so a
  clinical-adjudication instrument is the wrong validity check for it.
  Replaced by the deterministic technical validation already implemented
  and already run: the independent structural/terminology external
  evaluators (§5.5.3), offline `PlanService`/`ExtractionService`
  structural verification, and the harness's own fake-LLM scoring check —
  see each dataset's README ("Verified, not assumed"). No `app/`,
  `experiment/executor/`, or `experiment/metrics/` file changed; no
  baseline retag; the 72 cases, N=72, prompts, architecture, metrics, and
  both evaluated LLMs are all unchanged. `experiment/final_dataset/
  REVIEW_PACKET.md` (already generated) is kept as optional supporting
  documentation, no longer a blocker.
- **Amendment 008** (`PROTOCOL_AMENDMENT_008.md`) — a protocol-text
  wording correction, applied before E2/H5's controlled adaptability
  sub-study (§6.2) started (no E2 data existed yet). §4's H5 row said
  changes require "significantly fewer" application-code modifications
  under C — "significantly" implies a significance test, which §6.2's
  design (5 deliberately chosen controlled changes, not a random/
  representative sample) does not support. Struck to "fewer application-
  code modifications." No `app/`, `experiment/executor/`, or
  `experiment/metrics/` file changed; no baseline retag; E1's frozen
  results untouched.
