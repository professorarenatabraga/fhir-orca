# Pre-Amendment-005 pilot run — NOT used for N/power/freeze

Full 720/720 pilot execution (24 cases × A/B/C × 2 providers × 5
repetitions), real LLM calls, real cost — completed successfully, no
harness bug in the *execution* path. Preserved here in full because it
**is** real data and the analysis of it is exactly what found
`PROTOCOL_AMENDMENT_005.md`'s two defects:

1. Q1/Q2 used `extraction_semantics='legacy-definition-guided'` instead
   of the real SDC `sdc-questionnaire-definitionExtract` extension Q3
   already used — Condition C's strict gate requires SDC alignment, so
   every Q1/Q2 case was rejected by construction, 100% false positive
   relative to the external evaluator (confirmed via the confusion matrix:
   0/720 OpenAI B/C candidates were ever judged externally non-conformant,
   yet `persistence_coverage(C)` was only 0.292).
2. `QuestionnaireResponseBuilder` left `QuestionnaireResponse.item: []`
   present-but-empty for a genuine zero-occurrence repeating group
   (Q3's case `q3-104`, "no medications") — FHIR JSON requires the key
   omitted, not empty; HAPI correctly rejected it. 10/10 of Q3's
   "genuinely invalid" rejections were this exact case, all 5
   repetitions, both providers.

**Do not use these numbers for variance/effect-size estimation, the power
calculation, or the freeze.** A large share of Condition C's observed
behavior here was determined by these two defects, not by the
architectural property (B vs C, gate governance) the pilot exists to
measure. The pilot was re-run in full, from repetition 1, after both
fixes — see `experiment/executor/evidence/pilot_run/` for the run that
actually feeds N/power/freeze, and `PROTOCOL_AMENDMENT_005.md` for the
full analysis and fix.

H1 (Candidate Clinical F1, A vs B) is **not** invalidated by either
defect — F1 is computed on the pre-gate candidate, identical for B and C,
untouched by anything about Condition C's gate. The macro-F1 numbers from
this run (OpenAI A=0.854/B=0.973, Gemini A=0.870/B=0.921) are consistent
with — not contradicted by — the re-run; they just aren't the numbers of
record now that a clean re-run exists.
