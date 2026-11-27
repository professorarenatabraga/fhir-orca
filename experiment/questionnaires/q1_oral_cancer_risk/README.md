# Q1 — Oral cancer risk

`Patient` (name/birthdate/gender) + six `Observation` groups (tobacco use,
tobacco-use duration, alcohol use, oral lesion presence, lesion duration,
family history) — the simplest of the three questionnaires structurally,
one instance of each, no repeating groups.

## Design note: `Observation`, not `Patient` extensions

The first version of this artifact modeled the six risk factors as custom
`Patient` extensions (`Patient.extension('.../q1-tobacco-use')`, etc.) —
mirroring this project's foundation-phase smoke fixtures (`smoker`,
`data-consent`). Running it through the **external** HL7 FHIR Validator CLI
for the first time (nothing before this ever ran a custom extension through
it — the foundation-phase smoke suite only exercises the internal HAPI
`$validate`, and the calibration scripts' external-CLI cases never used a
custom extension) surfaced a real difference from the internal validator:
the external CLI rejects an extension whose own `StructureDefinition` it
cannot resolve (`"Não foi possível encontrar a extensão ..., pelo que não é
permitida aqui"`) — stricter than HAPI's own `$validate`, which accepts an
unregistered extension permissively. Publishing/vendoring a proper
`StructureDefinition` for each of the six custom extensions (so the
external CLI's local `-ig` cache could resolve them) was the *correct* fix
in principle, but heavier than the content warrants here: these are exactly
the kind of clinical *findings* `Observation` already models natively —
tobacco/alcohol use, a persistent lesion, family history are findings, not
immutable patient traits — so the artifact was redesigned around
`Observation` (the same core-field mechanism already proven end-to-end by
Q2), not patched around the extension gap. No `app/` change was needed
either way — this was entirely an artifact-authoring decision.

**Worth being explicit about:** this makes Q1 structurally closer to Q2
(both now `Patient` + `Observation` groups) than the two were originally
designed to be. That is an acceptable, deliberate trade for external-
validator interoperability — decided *before* any pilot/final-test data
existed, purely because the original design failed a validator check, never
because of an experimental result — and Q3 (`MedicationStatement`, a
repeating group, a different resource entirely) still carries the real
structural diversity across the three questionnaires. Recorded here so it
reads as a documented decision, not an unremarked drift.

## Structural check

`run_structural_check.py` — no terminology leg: nothing here produces a
`Coding` bound to a `ValueSet` (booleans/integers/free text throughout), so
there is nothing for `$validate-code` to check, skipped rather than forced.

```
Questionnaire + QuestionnaireResponse (development case-001-explicit)
    -> PlanService -> ExtractionService -> Patient + 6 Observation
    -> internal structural ($validate, Condition C's own HAPI), each resource
    -> external structural (HL7 FHIR Validator CLI, independent), each resource
```

**16/16 checks passed** — `completed`/`valid` on both the internal and
external structural evaluator, for all 7 resources.

```bash
HAPI_BASE=http://localhost:9099/fhir \
VALIDATOR_CLI_JAR=$(python3 -m experiment.evaluator.bootstrap_validator) \
python3 -m experiment.questionnaires.q1_oral_cancer_risk.run_structural_check
```
