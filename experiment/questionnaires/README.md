# Questionnaires (`EXPERIMENT_PROTOCOL.md` §5.3)

The three `Questionnaire`s the experiment is built on — `research-baseline-v2`
supports all three, model-driven end to end.

| | Resource(s) | Structural shape | Check | Directory |
|---|---|---|---|---|
| **Q1** — oral cancer risk | `Patient` + 6 `Observation` (tobacco/alcohol/lesion/family history) | fixed, statically-named groups | 16/16 (internal+external structural; no terminology leg applicable) | `q1_oral_cancer_risk/` |
| **Q2** — vital signs / risk factors | `Patient` + 3 `Observation` (BP, HR, temperature) | fixed, statically-named groups | 10/10 (internal+external structural; no terminology leg applicable) | `q2_vital_signs/` |
| **Q3** — medication history | `MedicationStatement` (repeating) | `repeats=true` group, dynamic instance count, `definitionExtractValue` contextual `subject`, `Dosage`/`CodeableConcept` complex extraction | 20/20 (internal+external structural AND terminology) | `q3_medication_history/` |

Each directory's own `README.md` has the full detail and how to re-run its
check. Q1's is worth reading even briefly: its first design (custom
`Patient` extensions) failed the external HL7 Validator CLI — the first
time any custom extension in this project had ever been run through it —
and was redesigned around `Observation` rather than patched.

This is a deliberate complexity ladder (protocol framing: "Q1/Q2 simple
fields -> Q3 different resource, fixed instances -> N dynamic instances,
simple values -> `CodeableConcept`/`Period`/`Dosage`/complex `choice[x]`"),
not three unrelated instruments — the same `PlanService`/`ExtractionService`
machinery handles all three without per-questionnaire special-casing.

Q1/Q2 use `http://example.org/...` for custom extensions/answer options
(this project's usual convention for non-real terminology). Q3's
`ValueSet`/`CodeSystem` deliberately don't — see its own `README.md`.

Development-set cases exercising these three (narratives + structured
ground truth) are in `../development_dataset/`.
