# Q2 — Vital signs and risk factors

`Patient` (name/birthdate/gender) + three fixed, statically-named
`Observation` groups (blood pressure, heart rate, body temperature) — same
instance-boundary mechanism as Q1, formalizing (with real
quantity/unit pairs and clinical labeling) the pattern already proven since
the foundation phase's own smoke fixtures.

## Structural check

`run_structural_check.py` — no terminology leg, deliberately: nothing here
produces a `Coding` at all (`code.text` is plain free text, `valueQuantity`
carries no coding, `status` is a plain `code` primitive from a fixed inline
`answerOption`) — nothing for `$validate-code` to check.

```
Questionnaire + QuestionnaireResponse (development case-001-colloquial)
    -> PlanService -> ExtractionService -> Patient + 3 Observation
    -> internal structural ($validate, Condition C's own HAPI), each resource
    -> external structural (HL7 FHIR Validator CLI, independent), each resource
```

**10/10 checks passed** — `completed`/`valid` on both the internal and
external structural evaluator, for all 4 resources, clean on the first run
(no `example.org`/custom-extension issues — Q2 introduces neither).

```bash
HAPI_BASE=http://localhost:9099/fhir \
VALIDATOR_CLI_JAR=$(python3 -m experiment.evaluator.bootstrap_validator) \
python3 -m experiment.questionnaires.q2_vital_signs.run_structural_check
```
