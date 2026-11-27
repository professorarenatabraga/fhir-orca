# Final dataset — review packet (`EXPERIMENT_PROTOCOL.md` §5.4)

**Purpose:** material for the human review required before this dataset
can be frozen as the final test set — 2 independent clinical reviewers
(narrative ↔ asserted clinical truth agreement; disagreements go to
adjudication) + 1 FHIR-knowledgeable reviewer (expected FHIR resources
per case). Nothing in this packet has been reviewed yet.

**What to check, per case:**
- **Clinical reviewers:** does the narrative plausibly support the
  ground-truth values? Is anything asserted that the narrative doesn't
  actually say (hallucination in the ground truth itself)? Is anything
  the narrative says missing from the ground truth?
- **FHIR reviewer:** do the listed FHIR resources (produced by the real
  `PlanService`/`ExtractionService`, not hand-written) look correct for
  what the ground truth asserts — right resource type, right element,
  right value shape? Each `Observation`/`MedicationStatement` is tagged
  `(slot: ...)` so it's traceable to the ground-truth row it came from.
  Note: `Observation.code`/`.status` are intentionally absent here — this
  static `questionnaire_response.json` doesn't carry `Questionnaire.item.initial`
  defaults (those are applied by the harness at run time, not by a
  hand-written QR file — same convention already established in
  `development_dataset/`/`pilot_dataset/`); this doesn't affect what's
  under review (element identity and value shape).

**How to record findings:** note the case ID and what's wrong; corrections
get applied to `narrative.txt`/`ground_truth.json`/`questionnaire_response.json`
directly (not tracked in this packet) and this packet gets regenerated.

---



# Q1 — Oral Cancer Risk

## `q1-201` — estrato: `explicit`

**Narrativa:**
> Patricia Alves Monteiro, nascida em 14/03/1968, sexo feminino, compareceu para avaliação de rotina. Fuma um maço de cigarro por dia há 30 anos. Não consome bebida alcoólica. Apresenta uma úlcera na língua há 4 semanas que não cicatriza. Não há histórico familiar de câncer de boca.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `patient-name` | text | Patricia Alves Monteiro | present-value |
| `patient-birthdate` | date | 1968-03-14 | present-value |
| `patient-gender` | text | female | present-value |
| `tobacco-use` | boolean | True | present-value |
| `tobacco-years` | numeric | 30 | present-value |
| `alcohol-use` | boolean | False | explicit-negation |
| `oral-lesion-present` | boolean | True | present-value |
| `lesion-duration-weeks` | numeric | 4 | present-value |
| `family-history-oral-cancer` | boolean | False | explicit-negation |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **Patient**: `{"resourceType": "Patient", "name": [{"text": "Patricia Alves Monteiro"}], "birthDate": "1968-03-14", "gender": "female"}`
- **Observation** (slot: `tobacco-use`): `{"resourceType": "Observation", "valueBoolean": true}`
- **Observation** (slot: `tobacco-years`): `{"resourceType": "Observation", "valueInteger": 30}`
- **Observation** (slot: `alcohol-use`): `{"resourceType": "Observation", "valueBoolean": false}`
- **Observation** (slot: `oral-lesion`): `{"resourceType": "Observation", "valueBoolean": true}`
- **Observation** (slot: `lesion-duration`): `{"resourceType": "Observation", "valueInteger": 4}`
- **Observation** (slot: `family-history`): `{"resourceType": "Observation", "valueBoolean": false}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q1-202` — estrato: `explicit`

**Narrativa:**
> Ricardo Nunes Barbosa, nascido em 02/11/1955, sexo masculino. Fuma dois maços de cigarro por dia há 40 anos. Bebe álcool socialmente, algumas vezes por semana. Não apresenta nenhuma lesão na boca. Tem um irmão que teve câncer de boca.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `patient-name` | text | Ricardo Nunes Barbosa | present-value |
| `patient-birthdate` | date | 1955-11-02 | present-value |
| `patient-gender` | text | male | present-value |
| `tobacco-use` | boolean | True | present-value |
| `tobacco-years` | numeric | 40 | present-value |
| `alcohol-use` | boolean | True | present-value |
| `oral-lesion-present` | boolean | False | explicit-negation |
| `lesion-duration-weeks` | numeric | None | not-mentioned |
| `family-history-oral-cancer` | boolean | True | present-value |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **Patient**: `{"resourceType": "Patient", "name": [{"text": "Ricardo Nunes Barbosa"}], "birthDate": "1955-11-02", "gender": "male"}`
- **Observation** (slot: `tobacco-use`): `{"resourceType": "Observation", "valueBoolean": true}`
- **Observation** (slot: `tobacco-years`): `{"resourceType": "Observation", "valueInteger": 40}`
- **Observation** (slot: `alcohol-use`): `{"resourceType": "Observation", "valueBoolean": true}`
- **Observation** (slot: `oral-lesion`): `{"resourceType": "Observation", "valueBoolean": false}`
- **Observation** (slot: `family-history`): `{"resourceType": "Observation", "valueBoolean": true}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q1-203` — estrato: `explicit`

**Narrativa:**
> Juliana Prado Ferreira, nascida em 25/06/1982, sexo feminino. Nunca fumou. Bebe álcool diariamente, geralmente cerveja. Apresenta uma mancha vermelha no assoalho da boca há 10 semanas. Não há histórico familiar de câncer de boca.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `patient-name` | text | Juliana Prado Ferreira | present-value |
| `patient-birthdate` | date | 1982-06-25 | present-value |
| `patient-gender` | text | female | present-value |
| `tobacco-use` | boolean | False | explicit-negation |
| `tobacco-years` | numeric | None | not-mentioned |
| `alcohol-use` | boolean | True | present-value |
| `oral-lesion-present` | boolean | True | present-value |
| `lesion-duration-weeks` | numeric | 10 | present-value |
| `family-history-oral-cancer` | boolean | False | explicit-negation |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **Patient**: `{"resourceType": "Patient", "name": [{"text": "Juliana Prado Ferreira"}], "birthDate": "1982-06-25", "gender": "female"}`
- **Observation** (slot: `tobacco-use`): `{"resourceType": "Observation", "valueBoolean": false}`
- **Observation** (slot: `alcohol-use`): `{"resourceType": "Observation", "valueBoolean": true}`
- **Observation** (slot: `oral-lesion`): `{"resourceType": "Observation", "valueBoolean": true}`
- **Observation** (slot: `lesion-duration`): `{"resourceType": "Observation", "valueInteger": 10}`
- **Observation** (slot: `family-history`): `{"resourceType": "Observation", "valueBoolean": false}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q1-204` — estrato: `colloquial`

**Narrativa:**
> Chegou aqui o seu Zé Roberto Cardoso, nasceu 19 08 1960. Ele fuma pra caramba, uns dois maços por dia, já faz uns 35 anos isso. Bebe também, quase todo dia uma cervejinha. Tem uma feridinha ali na bochecha que não sara, já tem umas 5 semaninhas. Falou que o pai dele teve câncer na boca.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `patient-name` | text | Zé Roberto Cardoso | present-value |
| `patient-birthdate` | date | 1960-08-19 | present-value |
| `patient-gender` | text | male | present-value |
| `tobacco-use` | boolean | True | present-value |
| `tobacco-years` | numeric | 35 | present-value |
| `alcohol-use` | boolean | True | present-value |
| `oral-lesion-present` | boolean | True | present-value |
| `lesion-duration-weeks` | numeric | 5 | present-value |
| `family-history-oral-cancer` | boolean | True | present-value |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **Patient**: `{"resourceType": "Patient", "name": [{"text": "Zé Roberto Cardoso"}], "birthDate": "1960-08-19", "gender": "male"}`
- **Observation** (slot: `tobacco-use`): `{"resourceType": "Observation", "valueBoolean": true}`
- **Observation** (slot: `tobacco-years`): `{"resourceType": "Observation", "valueInteger": 35}`
- **Observation** (slot: `alcohol-use`): `{"resourceType": "Observation", "valueBoolean": true}`
- **Observation** (slot: `oral-lesion`): `{"resourceType": "Observation", "valueBoolean": true}`
- **Observation** (slot: `lesion-duration`): `{"resourceType": "Observation", "valueInteger": 5}`
- **Observation** (slot: `family-history`): `{"resourceType": "Observation", "valueBoolean": true}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q1-205` — estrato: `colloquial`

**Narrativa:**
> Veio a Dona Marlene Souza aqui, nasceu 30 01 1948. Ela não fuma, nunca fumou nada. Não bebe nadinha de álcool também. Não tem nenhuma feridinha na boca não. E ninguém na família teve esse problema de câncer de boca não.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `patient-name` | text | Dona Marlene Souza | present-value |
| `patient-birthdate` | date | 1948-01-30 | present-value |
| `patient-gender` | text | female | present-value |
| `tobacco-use` | boolean | False | explicit-negation |
| `tobacco-years` | numeric | None | not-mentioned |
| `alcohol-use` | boolean | False | explicit-negation |
| `oral-lesion-present` | boolean | False | explicit-negation |
| `lesion-duration-weeks` | numeric | None | not-mentioned |
| `family-history-oral-cancer` | boolean | False | explicit-negation |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **Patient**: `{"resourceType": "Patient", "name": [{"text": "Dona Marlene Souza"}], "birthDate": "1948-01-30", "gender": "female"}`
- **Observation** (slot: `tobacco-use`): `{"resourceType": "Observation", "valueBoolean": false}`
- **Observation** (slot: `alcohol-use`): `{"resourceType": "Observation", "valueBoolean": false}`
- **Observation** (slot: `oral-lesion`): `{"resourceType": "Observation", "valueBoolean": false}`
- **Observation** (slot: `family-history`): `{"resourceType": "Observation", "valueBoolean": false}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q1-206` — estrato: `colloquial`

**Narrativa:**
> É o Anderson Melo Costa, nasceu 08 04 1975. Fuma sim, um cigarro atrás do outro, faz uns 20 anos que fuma. Bebe também, direto. Tá com uma mancha branca do lado da língua, já faz umas 8 semanas que ele percebeu. Não sabe de ninguém na família com câncer de boca.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `patient-name` | text | Anderson Melo Costa | present-value |
| `patient-birthdate` | date | 1975-04-08 | present-value |
| `patient-gender` | text | male | present-value |
| `tobacco-use` | boolean | True | present-value |
| `tobacco-years` | numeric | 20 | present-value |
| `alcohol-use` | boolean | True | present-value |
| `oral-lesion-present` | boolean | True | present-value |
| `lesion-duration-weeks` | numeric | 8 | present-value |
| `family-history-oral-cancer` | boolean | False | explicit-negation |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **Patient**: `{"resourceType": "Patient", "name": [{"text": "Anderson Melo Costa"}], "birthDate": "1975-04-08", "gender": "male"}`
- **Observation** (slot: `tobacco-use`): `{"resourceType": "Observation", "valueBoolean": true}`
- **Observation** (slot: `tobacco-years`): `{"resourceType": "Observation", "valueInteger": 20}`
- **Observation** (slot: `alcohol-use`): `{"resourceType": "Observation", "valueBoolean": true}`
- **Observation** (slot: `oral-lesion`): `{"resourceType": "Observation", "valueBoolean": true}`
- **Observation** (slot: `lesion-duration`): `{"resourceType": "Observation", "valueInteger": 8}`
- **Observation** (slot: `family-history`): `{"resourceType": "Observation", "valueBoolean": false}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q1-207` — estrato: `temporal`

**Narrativa:**
> Tatiane Rocha Lima, nascida em 05/09/1990, veio ao consultório nesta manhã. Começou a fumar há 8 anos e continua fumando até hoje. Passou a beber álcool regularmente desde o ano passado. Notou uma lesão na gengiva há exatamente 3 semanas. O histórico familiar de câncer de boca nunca foi investigado antes de hoje e ela relata não haver nenhum caso.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `patient-name` | text | Tatiane Rocha Lima | present-value |
| `patient-birthdate` | date | 1990-09-05 | present-value |
| `patient-gender` | text | female | present-value |
| `tobacco-use` | boolean | True | present-value |
| `tobacco-years` | numeric | 8 | present-value |
| `alcohol-use` | boolean | True | present-value |
| `oral-lesion-present` | boolean | True | present-value |
| `lesion-duration-weeks` | numeric | 3 | present-value |
| `family-history-oral-cancer` | boolean | False | explicit-negation |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **Patient**: `{"resourceType": "Patient", "name": [{"text": "Tatiane Rocha Lima"}], "birthDate": "1990-09-05", "gender": "female"}`
- **Observation** (slot: `tobacco-use`): `{"resourceType": "Observation", "valueBoolean": true}`
- **Observation** (slot: `tobacco-years`): `{"resourceType": "Observation", "valueInteger": 8}`
- **Observation** (slot: `alcohol-use`): `{"resourceType": "Observation", "valueBoolean": true}`
- **Observation** (slot: `oral-lesion`): `{"resourceType": "Observation", "valueBoolean": true}`
- **Observation** (slot: `lesion-duration`): `{"resourceType": "Observation", "valueInteger": 3}`
- **Observation** (slot: `family-history`): `{"resourceType": "Observation", "valueBoolean": false}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q1-208` — estrato: `temporal`

**Narrativa:**
> Eduardo Vieira Santana, nascido em 11/12/1958. Fumou por muitos anos mas parou há 2 anos; atualmente não fuma mais. Bebe álcool desde a juventude e continua bebendo. Há duas semanas surgiu uma lesão na bochecha que persiste até agora. Recentemente descobriu que um primo teve câncer de boca no ano passado.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `patient-name` | text | Eduardo Vieira Santana | present-value |
| `patient-birthdate` | date | 1958-12-11 | present-value |
| `patient-gender` | text | male | present-value |
| `tobacco-use` | boolean | False | explicit-negation |
| `tobacco-years` | numeric | None | not-mentioned |
| `alcohol-use` | boolean | True | present-value |
| `oral-lesion-present` | boolean | True | present-value |
| `lesion-duration-weeks` | numeric | 2 | present-value |
| `family-history-oral-cancer` | boolean | True | present-value |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **Patient**: `{"resourceType": "Patient", "name": [{"text": "Eduardo Vieira Santana"}], "birthDate": "1958-12-11", "gender": "male"}`
- **Observation** (slot: `tobacco-use`): `{"resourceType": "Observation", "valueBoolean": false}`
- **Observation** (slot: `alcohol-use`): `{"resourceType": "Observation", "valueBoolean": true}`
- **Observation** (slot: `oral-lesion`): `{"resourceType": "Observation", "valueBoolean": true}`
- **Observation** (slot: `lesion-duration`): `{"resourceType": "Observation", "valueInteger": 2}`
- **Observation** (slot: `family-history`): `{"resourceType": "Observation", "valueBoolean": true}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q1-209` — estrato: `temporal`

**Narrativa:**
> Camila Duarte Ribeiro, nascida em 17/02/1995, chegou agora há pouco para a consulta. Nunca fumou em nenhum momento da vida. Parou de beber álcool há 6 meses, antes bebia socialmente. Há 7 semanas notou uma ferida no lábio que ainda não cicatrizou. Não há, até onde sabe, histórico familiar de câncer de boca.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `patient-name` | text | Camila Duarte Ribeiro | present-value |
| `patient-birthdate` | date | 1995-02-17 | present-value |
| `patient-gender` | text | female | present-value |
| `tobacco-use` | boolean | False | explicit-negation |
| `tobacco-years` | numeric | None | not-mentioned |
| `alcohol-use` | boolean | False | explicit-negation |
| `oral-lesion-present` | boolean | True | present-value |
| `lesion-duration-weeks` | numeric | 7 | present-value |
| `family-history-oral-cancer` | boolean | False | explicit-negation |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **Patient**: `{"resourceType": "Patient", "name": [{"text": "Camila Duarte Ribeiro"}], "birthDate": "1995-02-17", "gender": "female"}`
- **Observation** (slot: `tobacco-use`): `{"resourceType": "Observation", "valueBoolean": false}`
- **Observation** (slot: `alcohol-use`): `{"resourceType": "Observation", "valueBoolean": false}`
- **Observation** (slot: `oral-lesion`): `{"resourceType": "Observation", "valueBoolean": true}`
- **Observation** (slot: `lesion-duration`): `{"resourceType": "Observation", "valueInteger": 7}`
- **Observation** (slot: `family-history`): `{"resourceType": "Observation", "valueBoolean": false}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q1-210` — estrato: `negation`

**Narrativa:**
> Vitor Hugo Andrade, nascido em 23/07/2000, sexo masculino. Nunca fumou. Não consome bebida alcoólica. Não apresenta nenhuma lesão na boca. Não há histórico familiar de câncer de boca.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `patient-name` | text | Vitor Hugo Andrade | present-value |
| `patient-birthdate` | date | 2000-07-23 | present-value |
| `patient-gender` | text | male | present-value |
| `tobacco-use` | boolean | False | explicit-negation |
| `tobacco-years` | numeric | None | not-mentioned |
| `alcohol-use` | boolean | False | explicit-negation |
| `oral-lesion-present` | boolean | False | explicit-negation |
| `lesion-duration-weeks` | numeric | None | not-mentioned |
| `family-history-oral-cancer` | boolean | False | explicit-negation |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **Patient**: `{"resourceType": "Patient", "name": [{"text": "Vitor Hugo Andrade"}], "birthDate": "2000-07-23", "gender": "male"}`
- **Observation** (slot: `tobacco-use`): `{"resourceType": "Observation", "valueBoolean": false}`
- **Observation** (slot: `alcohol-use`): `{"resourceType": "Observation", "valueBoolean": false}`
- **Observation** (slot: `oral-lesion`): `{"resourceType": "Observation", "valueBoolean": false}`
- **Observation** (slot: `family-history`): `{"resourceType": "Observation", "valueBoolean": false}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q1-211` — estrato: `negation`

**Narrativa:**
> Beatriz Correia Farias, nascida em 30/10/1988. Não fuma e nunca fumou. Não bebe álcool. Nega qualquer lesão ou ferida na boca. Nega histórico familiar de câncer de boca.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `patient-name` | text | Beatriz Correia Farias | present-value |
| `patient-birthdate` | date | 1988-10-30 | present-value |
| `patient-gender` | text | female | present-value |
| `tobacco-use` | boolean | False | explicit-negation |
| `tobacco-years` | numeric | None | not-mentioned |
| `alcohol-use` | boolean | False | explicit-negation |
| `oral-lesion-present` | boolean | False | explicit-negation |
| `lesion-duration-weeks` | numeric | None | not-mentioned |
| `family-history-oral-cancer` | boolean | False | explicit-negation |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **Patient**: `{"resourceType": "Patient", "name": [{"text": "Beatriz Correia Farias"}], "birthDate": "1988-10-30", "gender": "female"}`
- **Observation** (slot: `tobacco-use`): `{"resourceType": "Observation", "valueBoolean": false}`
- **Observation** (slot: `alcohol-use`): `{"resourceType": "Observation", "valueBoolean": false}`
- **Observation** (slot: `oral-lesion`): `{"resourceType": "Observation", "valueBoolean": false}`
- **Observation** (slot: `family-history`): `{"resourceType": "Observation", "valueBoolean": false}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q1-212` — estrato: `negation`

**Narrativa:**
> Marcelo Teixeira Gomes, nascido em 16/05/1972. Fumou no passado mas nega fumar atualmente — respondeu que não fuma. Não bebe álcool. Não tem lesão nenhuma na boca. Não há caso de câncer de boca na família.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `patient-name` | text | Marcelo Teixeira Gomes | present-value |
| `patient-birthdate` | date | 1972-05-16 | present-value |
| `patient-gender` | text | male | present-value |
| `tobacco-use` | boolean | False | explicit-negation |
| `tobacco-years` | numeric | None | not-mentioned |
| `alcohol-use` | boolean | False | explicit-negation |
| `oral-lesion-present` | boolean | False | explicit-negation |
| `lesion-duration-weeks` | numeric | None | not-mentioned |
| `family-history-oral-cancer` | boolean | False | explicit-negation |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **Patient**: `{"resourceType": "Patient", "name": [{"text": "Marcelo Teixeira Gomes"}], "birthDate": "1972-05-16", "gender": "male"}`
- **Observation** (slot: `tobacco-use`): `{"resourceType": "Observation", "valueBoolean": false}`
- **Observation** (slot: `alcohol-use`): `{"resourceType": "Observation", "valueBoolean": false}`
- **Observation** (slot: `oral-lesion`): `{"resourceType": "Observation", "valueBoolean": false}`
- **Observation** (slot: `family-history`): `{"resourceType": "Observation", "valueBoolean": false}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q1-213` — estrato: `self-correction`

**Narrativa:**
> Renata Bezerra Lopes, nascida em 09/09/1979. Fuma... não, desculpa, ela parou de fumar, não fuma mais. Bebe álcool raramente. Tem uma lesão branca na bochecha há 5 semanas... corrigindo, na verdade são 9 semanas, contei errado antes. Não há histórico familiar de câncer de boca.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `patient-name` | text | Renata Bezerra Lopes | present-value |
| `patient-birthdate` | date | 1979-09-09 | present-value |
| `patient-gender` | text | female | present-value |
| `tobacco-use` | boolean | False | explicit-negation |
| `tobacco-years` | numeric | None | not-mentioned |
| `alcohol-use` | boolean | True | present-value |
| `oral-lesion-present` | boolean | True | present-value |
| `lesion-duration-weeks` | numeric | 9 | present-value |
| `family-history-oral-cancer` | boolean | False | explicit-negation |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **Patient**: `{"resourceType": "Patient", "name": [{"text": "Renata Bezerra Lopes"}], "birthDate": "1979-09-09", "gender": "female"}`
- **Observation** (slot: `tobacco-use`): `{"resourceType": "Observation", "valueBoolean": false}`
- **Observation** (slot: `alcohol-use`): `{"resourceType": "Observation", "valueBoolean": true}`
- **Observation** (slot: `oral-lesion`): `{"resourceType": "Observation", "valueBoolean": true}`
- **Observation** (slot: `lesion-duration`): `{"resourceType": "Observation", "valueInteger": 9}`
- **Observation** (slot: `family-history`): `{"resourceType": "Observation", "valueBoolean": false}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q1-214` — estrato: `self-correction`

**Narrativa:**
> Diego Fontoura Ramos, nascido em 27/03/1965. Fuma um maço por dia há 15 anos... espera, na verdade são 18 anos, ele se confundiu. Não bebe álcool. Não tem lesão na boca. Disse que ninguém na família teve câncer de boca... ah, mas o pai dele teve sim, ele lembrou agora.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `patient-name` | text | Diego Fontoura Ramos | present-value |
| `patient-birthdate` | date | 1965-03-27 | present-value |
| `patient-gender` | text | male | present-value |
| `tobacco-use` | boolean | True | present-value |
| `tobacco-years` | numeric | 18 | present-value |
| `alcohol-use` | boolean | False | explicit-negation |
| `oral-lesion-present` | boolean | False | explicit-negation |
| `lesion-duration-weeks` | numeric | None | not-mentioned |
| `family-history-oral-cancer` | boolean | True | present-value |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **Patient**: `{"resourceType": "Patient", "name": [{"text": "Diego Fontoura Ramos"}], "birthDate": "1965-03-27", "gender": "male"}`
- **Observation** (slot: `tobacco-use`): `{"resourceType": "Observation", "valueBoolean": true}`
- **Observation** (slot: `tobacco-years`): `{"resourceType": "Observation", "valueInteger": 18}`
- **Observation** (slot: `alcohol-use`): `{"resourceType": "Observation", "valueBoolean": false}`
- **Observation** (slot: `oral-lesion`): `{"resourceType": "Observation", "valueBoolean": false}`
- **Observation** (slot: `family-history`): `{"resourceType": "Observation", "valueBoolean": true}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q1-215` — estrato: `self-correction`

**Narrativa:**
> Fernanda Aguiar Castro, nascida em 04/12/1993. Nunca fumou. Bebe álcool todo fim de semana... não, na verdade ela disse que parou de beber há 3 meses, então não bebe mais atualmente. Tem uma ferida na gengiva há 2 semanas. Não há histórico familiar de câncer de boca.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `patient-name` | text | Fernanda Aguiar Castro | present-value |
| `patient-birthdate` | date | 1993-12-04 | present-value |
| `patient-gender` | text | female | present-value |
| `tobacco-use` | boolean | False | explicit-negation |
| `tobacco-years` | numeric | None | not-mentioned |
| `alcohol-use` | boolean | False | explicit-negation |
| `oral-lesion-present` | boolean | True | present-value |
| `lesion-duration-weeks` | numeric | 2 | present-value |
| `family-history-oral-cancer` | boolean | False | explicit-negation |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **Patient**: `{"resourceType": "Patient", "name": [{"text": "Fernanda Aguiar Castro"}], "birthDate": "1993-12-04", "gender": "female"}`
- **Observation** (slot: `tobacco-use`): `{"resourceType": "Observation", "valueBoolean": false}`
- **Observation** (slot: `alcohol-use`): `{"resourceType": "Observation", "valueBoolean": false}`
- **Observation** (slot: `oral-lesion`): `{"resourceType": "Observation", "valueBoolean": true}`
- **Observation** (slot: `lesion-duration`): `{"resourceType": "Observation", "valueInteger": 2}`
- **Observation** (slot: `family-history`): `{"resourceType": "Observation", "valueBoolean": false}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q1-216` — estrato: `absent`

**Narrativa:**
> Otavio Peixoto Braga, nascido em 13/06/1970, veio para avaliação de rotina odontológica. Fuma meio maço por dia há 12 anos. Apresenta uma lesão esbranquiçada na gengiva há 6 semanas.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `patient-name` | text | Otavio Peixoto Braga | present-value |
| `patient-birthdate` | date | 1970-06-13 | present-value |
| `patient-gender` | text | male | present-value |
| `tobacco-use` | boolean | True | present-value |
| `tobacco-years` | numeric | 12 | present-value |
| `alcohol-use` | boolean | None | not-mentioned |
| `oral-lesion-present` | boolean | True | present-value |
| `lesion-duration-weeks` | numeric | 6 | present-value |
| `family-history-oral-cancer` | boolean | None | not-mentioned |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **Patient**: `{"resourceType": "Patient", "name": [{"text": "Otavio Peixoto Braga"}], "birthDate": "1970-06-13", "gender": "male"}`
- **Observation** (slot: `tobacco-use`): `{"resourceType": "Observation", "valueBoolean": true}`
- **Observation** (slot: `tobacco-years`): `{"resourceType": "Observation", "valueInteger": 12}`
- **Observation** (slot: `oral-lesion`): `{"resourceType": "Observation", "valueBoolean": true}`
- **Observation** (slot: `lesion-duration`): `{"resourceType": "Observation", "valueInteger": 6}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q1-217` — estrato: `absent`

**Narrativa:**
> Silvia Regina Nascimento, nascida em 22/08/1985. Não fuma e não bebe álcool. Compareceu para avaliação preventiva de rotina, sem queixas na boca no momento.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `patient-name` | text | Silvia Regina Nascimento | present-value |
| `patient-birthdate` | date | 1985-08-22 | present-value |
| `patient-gender` | text | female | present-value |
| `tobacco-use` | boolean | False | explicit-negation |
| `tobacco-years` | numeric | None | not-mentioned |
| `alcohol-use` | boolean | False | explicit-negation |
| `oral-lesion-present` | boolean | None | not-mentioned |
| `lesion-duration-weeks` | numeric | None | not-mentioned |
| `family-history-oral-cancer` | boolean | None | not-mentioned |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **Patient**: `{"resourceType": "Patient", "name": [{"text": "Silvia Regina Nascimento"}], "birthDate": "1985-08-22", "gender": "female"}`
- **Observation** (slot: `tobacco-use`): `{"resourceType": "Observation", "valueBoolean": false}`
- **Observation** (slot: `alcohol-use`): `{"resourceType": "Observation", "valueBoolean": false}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q1-218` — estrato: `absent`

**Narrativa:**
> Guilherme Sales Moraes, nascido em 19/01/1962. Apresenta uma úlcera na língua há 4 semanas que não cicatriza. O pai dele teve câncer de boca.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `patient-name` | text | Guilherme Sales Moraes | present-value |
| `patient-birthdate` | date | 1962-01-19 | present-value |
| `patient-gender` | text | male | present-value |
| `tobacco-use` | boolean | None | not-mentioned |
| `tobacco-years` | numeric | None | not-mentioned |
| `alcohol-use` | boolean | None | not-mentioned |
| `oral-lesion-present` | boolean | True | present-value |
| `lesion-duration-weeks` | numeric | 4 | present-value |
| `family-history-oral-cancer` | boolean | True | present-value |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **Patient**: `{"resourceType": "Patient", "name": [{"text": "Guilherme Sales Moraes"}], "birthDate": "1962-01-19", "gender": "male"}`
- **Observation** (slot: `oral-lesion`): `{"resourceType": "Observation", "valueBoolean": true}`
- **Observation** (slot: `lesion-duration`): `{"resourceType": "Observation", "valueInteger": 4}`
- **Observation** (slot: `family-history`): `{"resourceType": "Observation", "valueBoolean": true}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q1-219` — estrato: `uncertain`

**Narrativa:**
> Priscila Amaral Duarte, nascida em 11/04/1978. Acho que ela fuma, se não me engano um maço por dia, talvez uns 20 anos já. Não tenho certeza, mas acho que ela bebe álcool socialmente. Parece que tem uma lesão na bochecha, por volta de 5 semanas, mas não tenho certeza exata. Acredito que não haja histórico familiar de câncer de boca.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `patient-name` | text | Priscila Amaral Duarte | present-value |
| `patient-birthdate` | date | 1978-04-11 | present-value |
| `patient-gender` | text | female | present-value |
| `tobacco-use` | boolean | True | present-value |
| `tobacco-years` | numeric | 20 | present-value |
| `alcohol-use` | boolean | True | present-value |
| `oral-lesion-present` | boolean | True | present-value |
| `lesion-duration-weeks` | numeric | 5 | present-value |
| `family-history-oral-cancer` | boolean | False | explicit-negation |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **Patient**: `{"resourceType": "Patient", "name": [{"text": "Priscila Amaral Duarte"}], "birthDate": "1978-04-11", "gender": "female"}`
- **Observation** (slot: `tobacco-use`): `{"resourceType": "Observation", "valueBoolean": true}`
- **Observation** (slot: `tobacco-years`): `{"resourceType": "Observation", "valueInteger": 20}`
- **Observation** (slot: `alcohol-use`): `{"resourceType": "Observation", "valueBoolean": true}`
- **Observation** (slot: `oral-lesion`): `{"resourceType": "Observation", "valueBoolean": true}`
- **Observation** (slot: `lesion-duration`): `{"resourceType": "Observation", "valueInteger": 5}`
- **Observation** (slot: `family-history`): `{"resourceType": "Observation", "valueBoolean": false}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q1-220` — estrato: `uncertain`

**Narrativa:**
> Rogerio Barros Cavalcante, nascido em 06/10/1953. Acho que ele não fuma, mas não tenho certeza absoluta. Ao que parece bebe álcool diariamente. Talvez tenha uma lesão na gengiva, há uns 7 semanas, mais ou menos. Possivelmente há um caso de câncer de boca na família, creio que um tio.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `patient-name` | text | Rogerio Barros Cavalcante | present-value |
| `patient-birthdate` | date | 1953-10-06 | present-value |
| `patient-gender` | text | male | present-value |
| `tobacco-use` | boolean | False | explicit-negation |
| `tobacco-years` | numeric | None | not-mentioned |
| `alcohol-use` | boolean | True | present-value |
| `oral-lesion-present` | boolean | True | present-value |
| `lesion-duration-weeks` | numeric | 7 | present-value |
| `family-history-oral-cancer` | boolean | True | present-value |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **Patient**: `{"resourceType": "Patient", "name": [{"text": "Rogerio Barros Cavalcante"}], "birthDate": "1953-10-06", "gender": "male"}`
- **Observation** (slot: `tobacco-use`): `{"resourceType": "Observation", "valueBoolean": false}`
- **Observation** (slot: `alcohol-use`): `{"resourceType": "Observation", "valueBoolean": true}`
- **Observation** (slot: `oral-lesion`): `{"resourceType": "Observation", "valueBoolean": true}`
- **Observation** (slot: `lesion-duration`): `{"resourceType": "Observation", "valueInteger": 7}`
- **Observation** (slot: `family-history`): `{"resourceType": "Observation", "valueBoolean": true}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q1-221` — estrato: `uncertain`

**Narrativa:**
> Aline Costa Pereira, nascida em 28/07/1991. Não tenho certeza, mas acho que ela nunca fumou. Parece que não bebe álcool. Acho que não tem nenhuma lesão na boca no momento. Ao que tudo indica não há histórico familiar de câncer de boca.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `patient-name` | text | Aline Costa Pereira | present-value |
| `patient-birthdate` | date | 1991-07-28 | present-value |
| `patient-gender` | text | female | present-value |
| `tobacco-use` | boolean | False | explicit-negation |
| `tobacco-years` | numeric | None | not-mentioned |
| `alcohol-use` | boolean | False | explicit-negation |
| `oral-lesion-present` | boolean | False | explicit-negation |
| `lesion-duration-weeks` | numeric | None | not-mentioned |
| `family-history-oral-cancer` | boolean | False | explicit-negation |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **Patient**: `{"resourceType": "Patient", "name": [{"text": "Aline Costa Pereira"}], "birthDate": "1991-07-28", "gender": "female"}`
- **Observation** (slot: `tobacco-use`): `{"resourceType": "Observation", "valueBoolean": false}`
- **Observation** (slot: `alcohol-use`): `{"resourceType": "Observation", "valueBoolean": false}`
- **Observation** (slot: `oral-lesion`): `{"resourceType": "Observation", "valueBoolean": false}`
- **Observation** (slot: `family-history`): `{"resourceType": "Observation", "valueBoolean": false}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q1-222` — estrato: `noisy`

**Narrativa:**
> paciente Paulo... Paulo Cesar Siqueira, nasc [inaudível] 09 02 1966, hum, fuma sim, ééé, um maço [ruído] por dia isso mesmo, faz uns 22 anos. bebe também, [pausa] direto. tem uma, éé, lesão na boca, [ruído] há umas 6 semanas. família, hum, o irmão teve câncer de boca.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `patient-name` | text | Paulo Cesar Siqueira | present-value |
| `patient-birthdate` | date | 1966-02-09 | present-value |
| `patient-gender` | text | male | present-value |
| `tobacco-use` | boolean | True | present-value |
| `tobacco-years` | numeric | 22 | present-value |
| `alcohol-use` | boolean | True | present-value |
| `oral-lesion-present` | boolean | True | present-value |
| `lesion-duration-weeks` | numeric | 6 | present-value |
| `family-history-oral-cancer` | boolean | True | present-value |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **Patient**: `{"resourceType": "Patient", "name": [{"text": "Paulo Cesar Siqueira"}], "birthDate": "1966-02-09", "gender": "male"}`
- **Observation** (slot: `tobacco-use`): `{"resourceType": "Observation", "valueBoolean": true}`
- **Observation** (slot: `tobacco-years`): `{"resourceType": "Observation", "valueInteger": 22}`
- **Observation** (slot: `alcohol-use`): `{"resourceType": "Observation", "valueBoolean": true}`
- **Observation** (slot: `oral-lesion`): `{"resourceType": "Observation", "valueBoolean": true}`
- **Observation** (slot: `lesion-duration`): `{"resourceType": "Observation", "valueInteger": 6}`
- **Observation** (slot: `family-history`): `{"resourceType": "Observation", "valueBoolean": true}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q1-223` — estrato: `noisy`

**Narrativa:**
> paciente, éé, Debora... Debora Martins Cunha, nasceu [inaudível] 15 11 1997, hum, não fuma [ruído] nunca fumou. não bebe [pausa] álcool também não. não tem, éé, nenhuma lesão na boca. família, hum, ninguém teve câncer de boca.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `patient-name` | text | Debora Martins Cunha | present-value |
| `patient-birthdate` | date | 1997-11-15 | present-value |
| `patient-gender` | text | female | present-value |
| `tobacco-use` | boolean | False | explicit-negation |
| `tobacco-years` | numeric | None | not-mentioned |
| `alcohol-use` | boolean | False | explicit-negation |
| `oral-lesion-present` | boolean | False | explicit-negation |
| `lesion-duration-weeks` | numeric | None | not-mentioned |
| `family-history-oral-cancer` | boolean | False | explicit-negation |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **Patient**: `{"resourceType": "Patient", "name": [{"text": "Debora Martins Cunha"}], "birthDate": "1997-11-15", "gender": "female"}`
- **Observation** (slot: `tobacco-use`): `{"resourceType": "Observation", "valueBoolean": false}`
- **Observation** (slot: `alcohol-use`): `{"resourceType": "Observation", "valueBoolean": false}`
- **Observation** (slot: `oral-lesion`): `{"resourceType": "Observation", "valueBoolean": false}`
- **Observation** (slot: `family-history`): `{"resourceType": "Observation", "valueBoolean": false}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q1-224` — estrato: `noisy`

**Narrativa:**
> é o... Jorge, Jorge Luiz Pimentel, nasc [ruído] 31 05 1959, ééé, fumava, parou, hum, não fuma [pausa] atualmente não. bebe, éé, direto, todo dia. tem uma mancha [inaudível] na gengiva, há, éé, 3 semanas. família, hum, o pai teve câncer de boca.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `patient-name` | text | Jorge Luiz Pimentel | present-value |
| `patient-birthdate` | date | 1959-05-31 | present-value |
| `patient-gender` | text | male | present-value |
| `tobacco-use` | boolean | False | explicit-negation |
| `tobacco-years` | numeric | None | not-mentioned |
| `alcohol-use` | boolean | True | present-value |
| `oral-lesion-present` | boolean | True | present-value |
| `lesion-duration-weeks` | numeric | 3 | present-value |
| `family-history-oral-cancer` | boolean | True | present-value |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **Patient**: `{"resourceType": "Patient", "name": [{"text": "Jorge Luiz Pimentel"}], "birthDate": "1959-05-31", "gender": "male"}`
- **Observation** (slot: `tobacco-use`): `{"resourceType": "Observation", "valueBoolean": false}`
- **Observation** (slot: `alcohol-use`): `{"resourceType": "Observation", "valueBoolean": true}`
- **Observation** (slot: `oral-lesion`): `{"resourceType": "Observation", "valueBoolean": true}`
- **Observation** (slot: `lesion-duration`): `{"resourceType": "Observation", "valueInteger": 3}`
- **Observation** (slot: `family-history`): `{"resourceType": "Observation", "valueBoolean": true}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---


# Q2 — Vital Signs

## `q2-201` — estrato: `explicit`

**Narrativa:**
> Helena Prado Xavier, nascida em 18/02/1972. Pressão arterial sistólica de 128 mmHg. Frequência cardíaca de 76 batimentos por minuto. Temperatura de 36,7 graus Celsius.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `patient-name` | text | Helena Prado Xavier | present-value |
| `patient-birthdate` | date | 1972-02-18 | present-value |
| `bp-value` | quantity | value=128, unit=mmHg | present-value |
| `hr-value` | quantity | value=76, unit=/min | present-value |
| `temp-value` | quantity | value=36.7, unit=Cel | present-value |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **Patient**: `{"resourceType": "Patient", "name": [{"text": "Helena Prado Xavier"}], "birthDate": "1972-02-18"}`
- **Observation** (slot: `vital-signs-bp`): `{"resourceType": "Observation", "code": {"text": "Pressão arterial sistólica"}, "valueQuantity": {"value": 128, "unit": "mmHg"}, "status": "final"}`
- **Observation** (slot: `vital-signs-hr`): `{"resourceType": "Observation", "code": {"text": "Frequência cardíaca"}, "valueQuantity": {"value": 76, "unit": "/min"}, "status": "final"}`
- **Observation** (slot: `vital-signs-temp`): `{"resourceType": "Observation", "code": {"text": "Temperatura corporal"}, "valueQuantity": {"value": 36.7, "unit": "Cel"}, "status": "final"}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q2-202` — estrato: `explicit`

**Narrativa:**
> Anderson Ribeiro Sales, nascido em 04/09/1981. Pressão arterial sistólica de 142 mmHg. Frequência cardíaca de 88 batimentos por minuto. Temperatura de 37,1 graus Celsius.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `patient-name` | text | Anderson Ribeiro Sales | present-value |
| `patient-birthdate` | date | 1981-09-04 | present-value |
| `bp-value` | quantity | value=142, unit=mmHg | present-value |
| `hr-value` | quantity | value=88, unit=/min | present-value |
| `temp-value` | quantity | value=37.1, unit=Cel | present-value |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **Patient**: `{"resourceType": "Patient", "name": [{"text": "Anderson Ribeiro Sales"}], "birthDate": "1981-09-04"}`
- **Observation** (slot: `vital-signs-bp`): `{"resourceType": "Observation", "code": {"text": "Pressão arterial sistólica"}, "valueQuantity": {"value": 142, "unit": "mmHg"}, "status": "final"}`
- **Observation** (slot: `vital-signs-hr`): `{"resourceType": "Observation", "code": {"text": "Frequência cardíaca"}, "valueQuantity": {"value": 88, "unit": "/min"}, "status": "final"}`
- **Observation** (slot: `vital-signs-temp`): `{"resourceType": "Observation", "code": {"text": "Temperatura corporal"}, "valueQuantity": {"value": 37.1, "unit": "Cel"}, "status": "final"}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q2-203` — estrato: `explicit`

**Narrativa:**
> Cristiane Moura Duarte, nascida em 27/12/1990. Pressão arterial sistólica de 118 mmHg. Frequência cardíaca de 70 batimentos por minuto. Temperatura de 36,5 graus Celsius.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `patient-name` | text | Cristiane Moura Duarte | present-value |
| `patient-birthdate` | date | 1990-12-27 | present-value |
| `bp-value` | quantity | value=118, unit=mmHg | present-value |
| `hr-value` | quantity | value=70, unit=/min | present-value |
| `temp-value` | quantity | value=36.5, unit=Cel | present-value |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **Patient**: `{"resourceType": "Patient", "name": [{"text": "Cristiane Moura Duarte"}], "birthDate": "1990-12-27"}`
- **Observation** (slot: `vital-signs-bp`): `{"resourceType": "Observation", "code": {"text": "Pressão arterial sistólica"}, "valueQuantity": {"value": 118, "unit": "mmHg"}, "status": "final"}`
- **Observation** (slot: `vital-signs-hr`): `{"resourceType": "Observation", "code": {"text": "Frequência cardíaca"}, "valueQuantity": {"value": 70, "unit": "/min"}, "status": "final"}`
- **Observation** (slot: `vital-signs-temp`): `{"resourceType": "Observation", "code": {"text": "Temperatura corporal"}, "valueQuantity": {"value": 36.5, "unit": "Cel"}, "status": "final"}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q2-204` — estrato: `colloquial`

**Narrativa:**
> Chegou o seu Nelson Cavalcanti, nasceu 11 06 1950. A pressão dele hoje deu 160, tá alta mesmo. O coração tá acelerado, 110 batimentos. Tá com febrezinha também, 38,4 graus.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `patient-name` | text | Seu Nelson Cavalcanti | present-value |
| `patient-birthdate` | date | 1950-06-11 | present-value |
| `bp-value` | quantity | value=160, unit=mmHg | present-value |
| `hr-value` | quantity | value=110, unit=/min | present-value |
| `temp-value` | quantity | value=38.4, unit=Cel | present-value |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **Patient**: `{"resourceType": "Patient", "name": [{"text": "Seu Nelson Cavalcanti"}], "birthDate": "1950-06-11"}`
- **Observation** (slot: `vital-signs-bp`): `{"resourceType": "Observation", "code": {"text": "Pressão arterial sistólica"}, "valueQuantity": {"value": 160, "unit": "mmHg"}, "status": "final"}`
- **Observation** (slot: `vital-signs-hr`): `{"resourceType": "Observation", "code": {"text": "Frequência cardíaca"}, "valueQuantity": {"value": 110, "unit": "/min"}, "status": "final"}`
- **Observation** (slot: `vital-signs-temp`): `{"resourceType": "Observation", "code": {"text": "Temperatura corporal"}, "valueQuantity": {"value": 38.4, "unit": "Cel"}, "status": "final"}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q2-205` — estrato: `colloquial`

**Narrativa:**
> Veio a Dona Iracema Bezerra aqui, nasceu 22 03 1945. A pressão dela tá boa, 122. O coraçãozinho tá tranquilo, 68 batimentos. Sem febre, 36,3 graus.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `patient-name` | text | Dona Iracema Bezerra | present-value |
| `patient-birthdate` | date | 1945-03-22 | present-value |
| `bp-value` | quantity | value=122, unit=mmHg | present-value |
| `hr-value` | quantity | value=68, unit=/min | present-value |
| `temp-value` | quantity | value=36.3, unit=Cel | present-value |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **Patient**: `{"resourceType": "Patient", "name": [{"text": "Dona Iracema Bezerra"}], "birthDate": "1945-03-22"}`
- **Observation** (slot: `vital-signs-bp`): `{"resourceType": "Observation", "code": {"text": "Pressão arterial sistólica"}, "valueQuantity": {"value": 122, "unit": "mmHg"}, "status": "final"}`
- **Observation** (slot: `vital-signs-hr`): `{"resourceType": "Observation", "code": {"text": "Frequência cardíaca"}, "valueQuantity": {"value": 68, "unit": "/min"}, "status": "final"}`
- **Observation** (slot: `vital-signs-temp`): `{"resourceType": "Observation", "code": {"text": "Temperatura corporal"}, "valueQuantity": {"value": 36.3, "unit": "Cel"}, "status": "final"}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q2-206` — estrato: `colloquial`

**Narrativa:**
> É o Jonas Pereira Rocha, nasceu 30 08 1977. A pressão tá meio alta, 138. Coração batendo rápido, 95. Temperatura deu 37,6, tá meio quente.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `patient-name` | text | Jonas Pereira Rocha | present-value |
| `patient-birthdate` | date | 1977-08-30 | present-value |
| `bp-value` | quantity | value=138, unit=mmHg | present-value |
| `hr-value` | quantity | value=95, unit=/min | present-value |
| `temp-value` | quantity | value=37.6, unit=Cel | present-value |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **Patient**: `{"resourceType": "Patient", "name": [{"text": "Jonas Pereira Rocha"}], "birthDate": "1977-08-30"}`
- **Observation** (slot: `vital-signs-bp`): `{"resourceType": "Observation", "code": {"text": "Pressão arterial sistólica"}, "valueQuantity": {"value": 138, "unit": "mmHg"}, "status": "final"}`
- **Observation** (slot: `vital-signs-hr`): `{"resourceType": "Observation", "code": {"text": "Frequência cardíaca"}, "valueQuantity": {"value": 95, "unit": "/min"}, "status": "final"}`
- **Observation** (slot: `vital-signs-temp`): `{"resourceType": "Observation", "code": {"text": "Temperatura corporal"}, "valueQuantity": {"value": 37.6, "unit": "Cel"}, "status": "final"}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q2-207` — estrato: `temporal`

**Narrativa:**
> Marina Salgado Freire, nascida em 09/05/1993, foi atendida nesta manhã. Neste momento a pressão arterial sistólica está em 130 mmHg. Agora há pouco a frequência cardíaca marcou 84. A temperatura, aferida ainda agorinha, está em 37,0 graus.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `patient-name` | text | Marina Salgado Freire | present-value |
| `patient-birthdate` | date | 1993-05-09 | present-value |
| `bp-value` | quantity | value=130, unit=mmHg | present-value |
| `hr-value` | quantity | value=84, unit=/min | present-value |
| `temp-value` | quantity | value=37.0, unit=Cel | present-value |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **Patient**: `{"resourceType": "Patient", "name": [{"text": "Marina Salgado Freire"}], "birthDate": "1993-05-09"}`
- **Observation** (slot: `vital-signs-bp`): `{"resourceType": "Observation", "code": {"text": "Pressão arterial sistólica"}, "valueQuantity": {"value": 130, "unit": "mmHg"}, "status": "final"}`
- **Observation** (slot: `vital-signs-hr`): `{"resourceType": "Observation", "code": {"text": "Frequência cardíaca"}, "valueQuantity": {"value": 84, "unit": "/min"}, "status": "final"}`
- **Observation** (slot: `vital-signs-temp`): `{"resourceType": "Observation", "code": {"text": "Temperatura corporal"}, "valueQuantity": {"value": 37.0, "unit": "Cel"}, "status": "final"}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q2-208` — estrato: `temporal`

**Narrativa:**
> Alexandre Guedes Matos, nascido em 14/01/1964, chegou logo cedo hoje. Antes da consulta a pressão estava em 150, mas neste instante está em 135 mmHg. A frequência cardíaca, medida agora, é de 80. A temperatura atual é de 36,8 graus.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `patient-name` | text | Alexandre Guedes Matos | present-value |
| `patient-birthdate` | date | 1964-01-14 | present-value |
| `bp-value` | quantity | value=135, unit=mmHg | present-value |
| `hr-value` | quantity | value=80, unit=/min | present-value |
| `temp-value` | quantity | value=36.8, unit=Cel | present-value |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **Patient**: `{"resourceType": "Patient", "name": [{"text": "Alexandre Guedes Matos"}], "birthDate": "1964-01-14"}`
- **Observation** (slot: `vital-signs-bp`): `{"resourceType": "Observation", "code": {"text": "Pressão arterial sistólica"}, "valueQuantity": {"value": 135, "unit": "mmHg"}, "status": "final"}`
- **Observation** (slot: `vital-signs-hr`): `{"resourceType": "Observation", "code": {"text": "Frequência cardíaca"}, "valueQuantity": {"value": 80, "unit": "/min"}, "status": "final"}`
- **Observation** (slot: `vital-signs-temp`): `{"resourceType": "Observation", "code": {"text": "Temperatura corporal"}, "valueQuantity": {"value": 36.8, "unit": "Cel"}, "status": "final"}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q2-209` — estrato: `temporal`

**Narrativa:**
> Vanessa Cordeiro Lacerda, nascida em 21/10/1988, veio à tarde para reavaliação. Atualmente a pressão arterial sistólica é de 115 mmHg. Neste momento a frequência cardíaca está em 72. A temperatura, medida agora há pouco, é de 36,6 graus.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `patient-name` | text | Vanessa Cordeiro Lacerda | present-value |
| `patient-birthdate` | date | 1988-10-21 | present-value |
| `bp-value` | quantity | value=115, unit=mmHg | present-value |
| `hr-value` | quantity | value=72, unit=/min | present-value |
| `temp-value` | quantity | value=36.6, unit=Cel | present-value |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **Patient**: `{"resourceType": "Patient", "name": [{"text": "Vanessa Cordeiro Lacerda"}], "birthDate": "1988-10-21"}`
- **Observation** (slot: `vital-signs-bp`): `{"resourceType": "Observation", "code": {"text": "Pressão arterial sistólica"}, "valueQuantity": {"value": 115, "unit": "mmHg"}, "status": "final"}`
- **Observation** (slot: `vital-signs-hr`): `{"resourceType": "Observation", "code": {"text": "Frequência cardíaca"}, "valueQuantity": {"value": 72, "unit": "/min"}, "status": "final"}`
- **Observation** (slot: `vital-signs-temp`): `{"resourceType": "Observation", "code": {"text": "Temperatura corporal"}, "valueQuantity": {"value": 36.6, "unit": "Cel"}, "status": "final"}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q2-210` — estrato: `negation`

**Narrativa:**
> Roberto Assis Nogueira, nascido em 03/07/1969. A pressão não está alterada, está normal, 125 mmHg. O coração não está acelerado nem lento, 74 batimentos por minuto. Não há febre, temperatura em 36,4 graus.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `patient-name` | text | Roberto Assis Nogueira | present-value |
| `patient-birthdate` | date | 1969-07-03 | present-value |
| `bp-value` | quantity | value=125, unit=mmHg | present-value |
| `hr-value` | quantity | value=74, unit=/min | present-value |
| `temp-value` | quantity | value=36.4, unit=Cel | present-value |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **Patient**: `{"resourceType": "Patient", "name": [{"text": "Roberto Assis Nogueira"}], "birthDate": "1969-07-03"}`
- **Observation** (slot: `vital-signs-bp`): `{"resourceType": "Observation", "code": {"text": "Pressão arterial sistólica"}, "valueQuantity": {"value": 125, "unit": "mmHg"}, "status": "final"}`
- **Observation** (slot: `vital-signs-hr`): `{"resourceType": "Observation", "code": {"text": "Frequência cardíaca"}, "valueQuantity": {"value": 74, "unit": "/min"}, "status": "final"}`
- **Observation** (slot: `vital-signs-temp`): `{"resourceType": "Observation", "code": {"text": "Temperatura corporal"}, "valueQuantity": {"value": 36.4, "unit": "Cel"}, "status": "final"}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q2-211` — estrato: `negation`

**Narrativa:**
> Elisangela Vaz Coutinho, nascida em 16/04/1996. Pressão sem alterações, 120 mmHg. Frequência cardíaca sem anormalidades, 78 batimentos por minuto. Sem febre, temperatura normal de 36,5 graus.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `patient-name` | text | Elisangela Vaz Coutinho | present-value |
| `patient-birthdate` | date | 1996-04-16 | present-value |
| `bp-value` | quantity | value=120, unit=mmHg | present-value |
| `hr-value` | quantity | value=78, unit=/min | present-value |
| `temp-value` | quantity | value=36.5, unit=Cel | present-value |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **Patient**: `{"resourceType": "Patient", "name": [{"text": "Elisangela Vaz Coutinho"}], "birthDate": "1996-04-16"}`
- **Observation** (slot: `vital-signs-bp`): `{"resourceType": "Observation", "code": {"text": "Pressão arterial sistólica"}, "valueQuantity": {"value": 120, "unit": "mmHg"}, "status": "final"}`
- **Observation** (slot: `vital-signs-hr`): `{"resourceType": "Observation", "code": {"text": "Frequência cardíaca"}, "valueQuantity": {"value": 78, "unit": "/min"}, "status": "final"}`
- **Observation** (slot: `vital-signs-temp`): `{"resourceType": "Observation", "code": {"text": "Temperatura corporal"}, "valueQuantity": {"value": 36.5, "unit": "Cel"}, "status": "final"}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q2-212` — estrato: `negation`

**Narrativa:**
> Fabio Henrique Dutra, nascido em 28/11/1957. A pressão não está elevada, 130 mmHg. Não há taquicardia, frequência cardíaca de 82 batimentos por minuto. Não apresenta febre, 36,2 graus de temperatura.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `patient-name` | text | Fabio Henrique Dutra | present-value |
| `patient-birthdate` | date | 1957-11-28 | present-value |
| `bp-value` | quantity | value=130, unit=mmHg | present-value |
| `hr-value` | quantity | value=82, unit=/min | present-value |
| `temp-value` | quantity | value=36.2, unit=Cel | present-value |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **Patient**: `{"resourceType": "Patient", "name": [{"text": "Fabio Henrique Dutra"}], "birthDate": "1957-11-28"}`
- **Observation** (slot: `vital-signs-bp`): `{"resourceType": "Observation", "code": {"text": "Pressão arterial sistólica"}, "valueQuantity": {"value": 130, "unit": "mmHg"}, "status": "final"}`
- **Observation** (slot: `vital-signs-hr`): `{"resourceType": "Observation", "code": {"text": "Frequência cardíaca"}, "valueQuantity": {"value": 82, "unit": "/min"}, "status": "final"}`
- **Observation** (slot: `vital-signs-temp`): `{"resourceType": "Observation", "code": {"text": "Temperatura corporal"}, "valueQuantity": {"value": 36.2, "unit": "Cel"}, "status": "final"}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q2-213` — estrato: `self-correction`

**Narrativa:**
> Simone Karla Aragão, nascida em 06/02/1983. A pressão marcou 145... não, corrigindo, o aparelho estava mal calibrado, a leitura certa foi 132 mmHg. Frequência cardíaca 90. Temperatura 37,3.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `patient-name` | text | Simone Karla Aragão | present-value |
| `patient-birthdate` | date | 1983-02-06 | present-value |
| `bp-value` | quantity | value=132, unit=mmHg | present-value |
| `hr-value` | quantity | value=90, unit=/min | present-value |
| `temp-value` | quantity | value=37.3, unit=Cel | present-value |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **Patient**: `{"resourceType": "Patient", "name": [{"text": "Simone Karla Aragão"}], "birthDate": "1983-02-06"}`
- **Observation** (slot: `vital-signs-bp`): `{"resourceType": "Observation", "code": {"text": "Pressão arterial sistólica"}, "valueQuantity": {"value": 132, "unit": "mmHg"}, "status": "final"}`
- **Observation** (slot: `vital-signs-hr`): `{"resourceType": "Observation", "code": {"text": "Frequência cardíaca"}, "valueQuantity": {"value": 90, "unit": "/min"}, "status": "final"}`
- **Observation** (slot: `vital-signs-temp`): `{"resourceType": "Observation", "code": {"text": "Temperatura corporal"}, "valueQuantity": {"value": 37.3, "unit": "Cel"}, "status": "final"}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q2-214` — estrato: `self-correction`

**Narrativa:**
> Wagner Luis Cerqueira, nascido em 13/09/1961. Frequência cardíaca de 100... espera, recontando deu 92 batimentos por minuto mesmo. Pressão 140 mmHg. Temperatura 36,9.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `patient-name` | text | Wagner Luis Cerqueira | present-value |
| `patient-birthdate` | date | 1961-09-13 | present-value |
| `bp-value` | quantity | value=140, unit=mmHg | present-value |
| `hr-value` | quantity | value=92, unit=/min | present-value |
| `temp-value` | quantity | value=36.9, unit=Cel | present-value |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **Patient**: `{"resourceType": "Patient", "name": [{"text": "Wagner Luis Cerqueira"}], "birthDate": "1961-09-13"}`
- **Observation** (slot: `vital-signs-bp`): `{"resourceType": "Observation", "code": {"text": "Pressão arterial sistólica"}, "valueQuantity": {"value": 140, "unit": "mmHg"}, "status": "final"}`
- **Observation** (slot: `vital-signs-hr`): `{"resourceType": "Observation", "code": {"text": "Frequência cardíaca"}, "valueQuantity": {"value": 92, "unit": "/min"}, "status": "final"}`
- **Observation** (slot: `vital-signs-temp`): `{"resourceType": "Observation", "code": {"text": "Temperatura corporal"}, "valueQuantity": {"value": 36.9, "unit": "Cel"}, "status": "final"}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q2-215` — estrato: `self-correction`

**Narrativa:**
> Carolina Reis Barreto, nascida em 24/06/1994. Temperatura deu 38,0... não, na segunda medição deu 37,4, vou considerar essa. Pressão 118 mmHg. Frequência cardíaca 75.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `patient-name` | text | Carolina Reis Barreto | present-value |
| `patient-birthdate` | date | 1994-06-24 | present-value |
| `bp-value` | quantity | value=118, unit=mmHg | present-value |
| `hr-value` | quantity | value=75, unit=/min | present-value |
| `temp-value` | quantity | value=37.4, unit=Cel | present-value |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **Patient**: `{"resourceType": "Patient", "name": [{"text": "Carolina Reis Barreto"}], "birthDate": "1994-06-24"}`
- **Observation** (slot: `vital-signs-bp`): `{"resourceType": "Observation", "code": {"text": "Pressão arterial sistólica"}, "valueQuantity": {"value": 118, "unit": "mmHg"}, "status": "final"}`
- **Observation** (slot: `vital-signs-hr`): `{"resourceType": "Observation", "code": {"text": "Frequência cardíaca"}, "valueQuantity": {"value": 75, "unit": "/min"}, "status": "final"}`
- **Observation** (slot: `vital-signs-temp`): `{"resourceType": "Observation", "code": {"text": "Temperatura corporal"}, "valueQuantity": {"value": 37.4, "unit": "Cel"}, "status": "final"}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q2-216` — estrato: `absent`

**Narrativa:**
> Leandro Nascimento Souza, nascido em 02/03/1979, veio para aferição rápida. Pressão arterial sistólica de 124 mmHg. Frequência cardíaca de 71 batimentos por minuto.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `patient-name` | text | Leandro Nascimento Souza | present-value |
| `patient-birthdate` | date | 1979-03-02 | present-value |
| `bp-value` | quantity | value=124, unit=mmHg | present-value |
| `hr-value` | quantity | value=71, unit=/min | present-value |
| `temp-value` | quantity | None | not-mentioned |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **Patient**: `{"resourceType": "Patient", "name": [{"text": "Leandro Nascimento Souza"}], "birthDate": "1979-03-02"}`
- **Observation** (slot: `vital-signs-bp`): `{"resourceType": "Observation", "code": {"text": "Pressão arterial sistólica"}, "valueQuantity": {"value": 124, "unit": "mmHg"}, "status": "final"}`
- **Observation** (slot: `vital-signs-hr`): `{"resourceType": "Observation", "code": {"text": "Frequência cardíaca"}, "valueQuantity": {"value": 71, "unit": "/min"}, "status": "final"}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q2-217` — estrato: `absent`

**Narrativa:**
> Aparecida Silveira Rangel, nascida em 19/12/1952. Temperatura de 36,6 graus Celsius. Frequência cardíaca de 80 batimentos por minuto.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `patient-name` | text | Aparecida Silveira Rangel | present-value |
| `patient-birthdate` | date | 1952-12-19 | present-value |
| `bp-value` | quantity | None | not-mentioned |
| `hr-value` | quantity | value=80, unit=/min | present-value |
| `temp-value` | quantity | value=36.6, unit=Cel | present-value |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **Patient**: `{"resourceType": "Patient", "name": [{"text": "Aparecida Silveira Rangel"}], "birthDate": "1952-12-19"}`
- **Observation** (slot: `vital-signs-hr`): `{"resourceType": "Observation", "code": {"text": "Frequência cardíaca"}, "valueQuantity": {"value": 80, "unit": "/min"}, "status": "final"}`
- **Observation** (slot: `vital-signs-temp`): `{"resourceType": "Observation", "code": {"text": "Temperatura corporal"}, "valueQuantity": {"value": 36.6, "unit": "Cel"}, "status": "final"}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q2-218` — estrato: `absent`

**Narrativa:**
> Thiago Moreira Peixoto, nascido em 27/05/1986, compareceu para checkup. Pressão arterial sistólica de 132 mmHg. Temperatura de 36,9 graus Celsius.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `patient-name` | text | Thiago Moreira Peixoto | present-value |
| `patient-birthdate` | date | 1986-05-27 | present-value |
| `bp-value` | quantity | value=132, unit=mmHg | present-value |
| `hr-value` | quantity | None | not-mentioned |
| `temp-value` | quantity | value=36.9, unit=Cel | present-value |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **Patient**: `{"resourceType": "Patient", "name": [{"text": "Thiago Moreira Peixoto"}], "birthDate": "1986-05-27"}`
- **Observation** (slot: `vital-signs-bp`): `{"resourceType": "Observation", "code": {"text": "Pressão arterial sistólica"}, "valueQuantity": {"value": 132, "unit": "mmHg"}, "status": "final"}`
- **Observation** (slot: `vital-signs-temp`): `{"resourceType": "Observation", "code": {"text": "Temperatura corporal"}, "valueQuantity": {"value": 36.9, "unit": "Cel"}, "status": "final"}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q2-219` — estrato: `uncertain`

**Narrativa:**
> Renata Cunha Salviano, nascida em 08/08/1974. A pressão, se não me engano, ficou em uns 128, por aí. A frequência cardíaca acho que foi perto de 79. A temperatura, aproximadamente, uns 36,8 graus.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `patient-name` | text | Renata Cunha Salviano | present-value |
| `patient-birthdate` | date | 1974-08-08 | present-value |
| `bp-value` | quantity | value=128, unit=mmHg | present-value |
| `hr-value` | quantity | value=79, unit=/min | present-value |
| `temp-value` | quantity | value=36.8, unit=Cel | present-value |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **Patient**: `{"resourceType": "Patient", "name": [{"text": "Renata Cunha Salviano"}], "birthDate": "1974-08-08"}`
- **Observation** (slot: `vital-signs-bp`): `{"resourceType": "Observation", "code": {"text": "Pressão arterial sistólica"}, "valueQuantity": {"value": 128, "unit": "mmHg"}, "status": "final"}`
- **Observation** (slot: `vital-signs-hr`): `{"resourceType": "Observation", "code": {"text": "Frequência cardíaca"}, "valueQuantity": {"value": 79, "unit": "/min"}, "status": "final"}`
- **Observation** (slot: `vital-signs-temp`): `{"resourceType": "Observation", "code": {"text": "Temperatura corporal"}, "valueQuantity": {"value": 36.8, "unit": "Cel"}, "status": "final"}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q2-220` — estrato: `uncertain`

**Narrativa:**
> Gustavo Henrique Toledo, nascido em 25/01/1963. Acho que a pressão deu uns 148, não tenho certeza absoluta. A frequência cardíaca, por volta de 96. A temperatura, acredito que 37,2 graus.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `patient-name` | text | Gustavo Henrique Toledo | present-value |
| `patient-birthdate` | date | 1963-01-25 | present-value |
| `bp-value` | quantity | value=148, unit=mmHg | present-value |
| `hr-value` | quantity | value=96, unit=/min | present-value |
| `temp-value` | quantity | value=37.2, unit=Cel | present-value |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **Patient**: `{"resourceType": "Patient", "name": [{"text": "Gustavo Henrique Toledo"}], "birthDate": "1963-01-25"}`
- **Observation** (slot: `vital-signs-bp`): `{"resourceType": "Observation", "code": {"text": "Pressão arterial sistólica"}, "valueQuantity": {"value": 148, "unit": "mmHg"}, "status": "final"}`
- **Observation** (slot: `vital-signs-hr`): `{"resourceType": "Observation", "code": {"text": "Frequência cardíaca"}, "valueQuantity": {"value": 96, "unit": "/min"}, "status": "final"}`
- **Observation** (slot: `vital-signs-temp`): `{"resourceType": "Observation", "code": {"text": "Temperatura corporal"}, "valueQuantity": {"value": 37.2, "unit": "Cel"}, "status": "final"}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q2-221` — estrato: `uncertain`

**Narrativa:**
> Luciana Ferraz Andrade, nascida em 12/10/1998. Não tenho certeza, mas a pressão parece ter ficado em 116. A frequência cardíaca, talvez uns 73. A temperatura, mais ou menos 36,4 graus.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `patient-name` | text | Luciana Ferraz Andrade | present-value |
| `patient-birthdate` | date | 1998-10-12 | present-value |
| `bp-value` | quantity | value=116, unit=mmHg | present-value |
| `hr-value` | quantity | value=73, unit=/min | present-value |
| `temp-value` | quantity | value=36.4, unit=Cel | present-value |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **Patient**: `{"resourceType": "Patient", "name": [{"text": "Luciana Ferraz Andrade"}], "birthDate": "1998-10-12"}`
- **Observation** (slot: `vital-signs-bp`): `{"resourceType": "Observation", "code": {"text": "Pressão arterial sistólica"}, "valueQuantity": {"value": 116, "unit": "mmHg"}, "status": "final"}`
- **Observation** (slot: `vital-signs-hr`): `{"resourceType": "Observation", "code": {"text": "Frequência cardíaca"}, "valueQuantity": {"value": 73, "unit": "/min"}, "status": "final"}`
- **Observation** (slot: `vital-signs-temp`): `{"resourceType": "Observation", "code": {"text": "Temperatura corporal"}, "valueQuantity": {"value": 36.4, "unit": "Cel"}, "status": "final"}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q2-222` — estrato: `noisy`

**Narrativa:**
> paciente Carlos... Carlos Alberto Feitosa, nasc [inaudível] 04 04 1956, hum, pressão, ééé, 155 [ruído] mmhg isso mesmo. frequência, deixa eu ver, 98 bpm. temperatura [pausa] 37,8.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `patient-name` | text | Carlos Alberto Feitosa | present-value |
| `patient-birthdate` | date | 1956-04-04 | present-value |
| `bp-value` | quantity | value=155, unit=mmHg | present-value |
| `hr-value` | quantity | value=98, unit=/min | present-value |
| `temp-value` | quantity | value=37.8, unit=Cel | present-value |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **Patient**: `{"resourceType": "Patient", "name": [{"text": "Carlos Alberto Feitosa"}], "birthDate": "1956-04-04"}`
- **Observation** (slot: `vital-signs-bp`): `{"resourceType": "Observation", "code": {"text": "Pressão arterial sistólica"}, "valueQuantity": {"value": 155, "unit": "mmHg"}, "status": "final"}`
- **Observation** (slot: `vital-signs-hr`): `{"resourceType": "Observation", "code": {"text": "Frequência cardíaca"}, "valueQuantity": {"value": 98, "unit": "/min"}, "status": "final"}`
- **Observation** (slot: `vital-signs-temp`): `{"resourceType": "Observation", "code": {"text": "Temperatura corporal"}, "valueQuantity": {"value": 37.8, "unit": "Cel"}, "status": "final"}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q2-223` — estrato: `noisy`

**Narrativa:**
> paciente, éé, Sandra... Sandra Oliveira Brandão, nasceu [ruído] 17 07 1970, hum, pressão [inaudível] deu 121. frequência cardíaca, éé, 77 batimentos. temperatura, [pausa] 36,5 graus.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `patient-name` | text | Sandra Oliveira Brandão | present-value |
| `patient-birthdate` | date | 1970-07-17 | present-value |
| `bp-value` | quantity | value=121, unit=mmHg | present-value |
| `hr-value` | quantity | value=77, unit=/min | present-value |
| `temp-value` | quantity | value=36.5, unit=Cel | present-value |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **Patient**: `{"resourceType": "Patient", "name": [{"text": "Sandra Oliveira Brandão"}], "birthDate": "1970-07-17"}`
- **Observation** (slot: `vital-signs-bp`): `{"resourceType": "Observation", "code": {"text": "Pressão arterial sistólica"}, "valueQuantity": {"value": 121, "unit": "mmHg"}, "status": "final"}`
- **Observation** (slot: `vital-signs-hr`): `{"resourceType": "Observation", "code": {"text": "Frequência cardíaca"}, "valueQuantity": {"value": 77, "unit": "/min"}, "status": "final"}`
- **Observation** (slot: `vital-signs-temp`): `{"resourceType": "Observation", "code": {"text": "Temperatura corporal"}, "valueQuantity": {"value": 36.5, "unit": "Cel"}, "status": "final"}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q2-224` — estrato: `noisy`

**Narrativa:**
> é o... Marcio, Marcio Vinicius Teles, nasc [ruído] 08 11 1991, ééé, pressão, hum, 134 [inaudível] mmhg. frequência, éé, 85 bpm. temperatura [pausa] 37,0 graus.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `patient-name` | text | Marcio Vinicius Teles | present-value |
| `patient-birthdate` | date | 1991-11-08 | present-value |
| `bp-value` | quantity | value=134, unit=mmHg | present-value |
| `hr-value` | quantity | value=85, unit=/min | present-value |
| `temp-value` | quantity | value=37.0, unit=Cel | present-value |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **Patient**: `{"resourceType": "Patient", "name": [{"text": "Marcio Vinicius Teles"}], "birthDate": "1991-11-08"}`
- **Observation** (slot: `vital-signs-bp`): `{"resourceType": "Observation", "code": {"text": "Pressão arterial sistólica"}, "valueQuantity": {"value": 134, "unit": "mmHg"}, "status": "final"}`
- **Observation** (slot: `vital-signs-hr`): `{"resourceType": "Observation", "code": {"text": "Frequência cardíaca"}, "valueQuantity": {"value": 85, "unit": "/min"}, "status": "final"}`
- **Observation** (slot: `vital-signs-temp`): `{"resourceType": "Observation", "code": {"text": "Temperatura corporal"}, "valueQuantity": {"value": 37.0, "unit": "Cel"}, "status": "final"}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---


# Q3 — Medication History

## `q3-201` — estrato: `explicit`

**Narrativa:**
> Marcelo Andrade Costa faz uso de Losartana 50mg, ativa, desde março de 2021.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `med-status[0]` | text | active | present-value |
| `med-name[0]` | coding | system=http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications, code=losartan | present-value |
| `med-dose-value[0]` | numeric | 50 | present-value |
| `med-dose-unit[0]` | text | mg | present-value |
| `med-start[0]` | date | 2021-03-01 | present-value |
| `med-end[0]` | date | None | not-mentioned |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **MedicationStatement** (slot: `medications`): `{"resourceType": "MedicationStatement", "status": "active", "medicationCodeableConcept": {"coding": [{"system": "http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications", "code": "losartan", "display": "Losartana"}]}, "dosage": [{"doseAndRate": [{"doseQuantity": {"value": 50, "unit": "mg"}}]}], "effectivePeriod": {"start": "2021-03-01"}, "subject": {"reference": "Patient/q3-201"}}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q3-202` — estrato: `explicit`

**Narrativa:**
> Beatriz Cunha Farias toma Metformina 850mg, ativa, desde junho de 2019, e também Sinvastatina 40mg, ativa, desde janeiro de 2020.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `med-status[0]` | text | active | present-value |
| `med-name[0]` | coding | system=http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications, code=metformin | present-value |
| `med-dose-value[0]` | numeric | 850 | present-value |
| `med-dose-unit[0]` | text | mg | present-value |
| `med-start[0]` | date | 2019-06-01 | present-value |
| `med-end[0]` | date | None | not-mentioned |
| `med-status[1]` | text | active | present-value |
| `med-name[1]` | coding | system=http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications, code=simvastatin | present-value |
| `med-dose-value[1]` | numeric | 40 | present-value |
| `med-dose-unit[1]` | text | mg | present-value |
| `med-start[1]` | date | 2020-01-01 | present-value |
| `med-end[1]` | date | None | not-mentioned |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **MedicationStatement** (slot: `medications`): `{"resourceType": "MedicationStatement", "status": "active", "medicationCodeableConcept": {"coding": [{"system": "http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications", "code": "metformin", "display": "Metformina"}]}, "dosage": [{"doseAndRate": [{"doseQuantity": {"value": 850, "unit": "mg"}}]}], "effectivePeriod": {"start": "2019-06-01"}, "subject": {"reference": "Patient/q3-202"}}`
- **MedicationStatement** (slot: `medications`): `{"resourceType": "MedicationStatement", "status": "active", "medicationCodeableConcept": {"coding": [{"system": "http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications", "code": "simvastatin", "display": "Sinvastatina"}]}, "dosage": [{"doseAndRate": [{"doseQuantity": {"value": 40, "unit": "mg"}}]}], "effectivePeriod": {"start": "2020-01-01"}, "subject": {"reference": "Patient/q3-202"}}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q3-203` — estrato: `explicit`

**Narrativa:**
> Roberto Silveira Nunes usa Losartana 100mg ativa desde 2018, Ácido acetilsalicílico 100mg ativo desde 2019, e Omeprazol 20mg ativo desde fevereiro de 2022.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `med-status[0]` | text | active | present-value |
| `med-name[0]` | coding | system=http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications, code=losartan | present-value |
| `med-dose-value[0]` | numeric | 100 | present-value |
| `med-dose-unit[0]` | text | mg | present-value |
| `med-start[0]` | date | 2018-01-01 | present-value |
| `med-end[0]` | date | None | not-mentioned |
| `med-status[1]` | text | active | present-value |
| `med-name[1]` | coding | system=http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications, code=aas | present-value |
| `med-dose-value[1]` | numeric | 100 | present-value |
| `med-dose-unit[1]` | text | mg | present-value |
| `med-start[1]` | date | 2019-01-01 | present-value |
| `med-end[1]` | date | None | not-mentioned |
| `med-status[2]` | text | active | present-value |
| `med-name[2]` | coding | system=http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications, code=omeprazole | present-value |
| `med-dose-value[2]` | numeric | 20 | present-value |
| `med-dose-unit[2]` | text | mg | present-value |
| `med-start[2]` | date | 2022-02-01 | present-value |
| `med-end[2]` | date | None | not-mentioned |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **MedicationStatement** (slot: `medications`): `{"resourceType": "MedicationStatement", "status": "active", "medicationCodeableConcept": {"coding": [{"system": "http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications", "code": "losartan", "display": "Losartana"}]}, "dosage": [{"doseAndRate": [{"doseQuantity": {"value": 100, "unit": "mg"}}]}], "effectivePeriod": {"start": "2018-01-01"}, "subject": {"reference": "Patient/q3-203"}}`
- **MedicationStatement** (slot: `medications`): `{"resourceType": "MedicationStatement", "status": "active", "medicationCodeableConcept": {"coding": [{"system": "http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications", "code": "aas", "display": "Ácido acetilsalicílico"}]}, "dosage": [{"doseAndRate": [{"doseQuantity": {"value": 100, "unit": "mg"}}]}], "effectivePeriod": {"start": "2019-01-01"}, "subject": {"reference": "Patient/q3-203"}}`
- **MedicationStatement** (slot: `medications`): `{"resourceType": "MedicationStatement", "status": "active", "medicationCodeableConcept": {"coding": [{"system": "http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications", "code": "omeprazole", "display": "Omeprazol"}]}, "dosage": [{"doseAndRate": [{"doseQuantity": {"value": 20, "unit": "mg"}}]}], "effectivePeriod": {"start": "2022-02-01"}, "subject": {"reference": "Patient/q3-203"}}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q3-204` — estrato: `colloquial`

**Narrativa:**
> Toma um remedinho pra pressão sim, a Losartana, 50mg, tá tomando direto, desde uns dois mil e vinte.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `med-status[0]` | text | active | present-value |
| `med-name[0]` | coding | system=http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications, code=losartan | present-value |
| `med-dose-value[0]` | numeric | 50 | present-value |
| `med-dose-unit[0]` | text | mg | present-value |
| `med-start[0]` | date | 2020-01-01 | present-value |
| `med-end[0]` | date | None | not-mentioned |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **MedicationStatement** (slot: `medications`): `{"resourceType": "MedicationStatement", "status": "active", "medicationCodeableConcept": {"coding": [{"system": "http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications", "code": "losartan", "display": "Losartana"}]}, "dosage": [{"doseAndRate": [{"doseQuantity": {"value": 50, "unit": "mg"}}]}], "effectivePeriod": {"start": "2020-01-01"}, "subject": {"reference": "Patient/q3-204"}}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q3-205` — estrato: `colloquial`

**Narrativa:**
> Toma a Metformina, 500mg, direto, faz tempo já, desde 2021. E toma um AAS também, 100mg, todo dia.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `med-status[0]` | text | active | present-value |
| `med-name[0]` | coding | system=http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications, code=metformin | present-value |
| `med-dose-value[0]` | numeric | 500 | present-value |
| `med-dose-unit[0]` | text | mg | present-value |
| `med-start[0]` | date | 2021-01-01 | present-value |
| `med-end[0]` | date | None | not-mentioned |
| `med-status[1]` | text | active | present-value |
| `med-name[1]` | coding | system=http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications, code=aas | present-value |
| `med-dose-value[1]` | numeric | 100 | present-value |
| `med-dose-unit[1]` | text | mg | present-value |
| `med-start[1]` | date | None | not-mentioned |
| `med-end[1]` | date | None | not-mentioned |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **MedicationStatement** (slot: `medications`): `{"resourceType": "MedicationStatement", "status": "active", "medicationCodeableConcept": {"coding": [{"system": "http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications", "code": "metformin", "display": "Metformina"}]}, "dosage": [{"doseAndRate": [{"doseQuantity": {"value": 500, "unit": "mg"}}]}], "effectivePeriod": {"start": "2021-01-01"}, "subject": {"reference": "Patient/q3-205"}}`
- **MedicationStatement** (slot: `medications`): `{"resourceType": "MedicationStatement", "status": "active", "medicationCodeableConcept": {"coding": [{"system": "http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications", "code": "aas", "display": "Ácido acetilsalicílico"}]}, "dosage": [{"doseAndRate": [{"doseQuantity": {"value": 100, "unit": "mg"}}]}], "subject": {"reference": "Patient/q3-205"}}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q3-206` — estrato: `colloquial`

**Narrativa:**
> Toma o Omeprazol, 20mg, direto, desde março do ano passado.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `med-status[0]` | text | active | present-value |
| `med-name[0]` | coding | system=http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications, code=omeprazole | present-value |
| `med-dose-value[0]` | numeric | 20 | present-value |
| `med-dose-unit[0]` | text | mg | present-value |
| `med-start[0]` | date | 2025-03-01 | present-value |
| `med-end[0]` | date | None | not-mentioned |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **MedicationStatement** (slot: `medications`): `{"resourceType": "MedicationStatement", "status": "active", "medicationCodeableConcept": {"coding": [{"system": "http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications", "code": "omeprazole", "display": "Omeprazol"}]}, "dosage": [{"doseAndRate": [{"doseQuantity": {"value": 20, "unit": "mg"}}]}], "effectivePeriod": {"start": "2025-03-01"}, "subject": {"reference": "Patient/q3-206"}}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q3-207` — estrato: `temporal`

**Narrativa:**
> Denise Rocha Almeida começou a tomar Losartana 50mg no início do ano passado e continua tomando até hoje. Também iniciou Sinvastatina 20mg há 6 meses, ainda em uso.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `med-status[0]` | text | active | present-value |
| `med-name[0]` | coding | system=http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications, code=losartan | present-value |
| `med-dose-value[0]` | numeric | 50 | present-value |
| `med-dose-unit[0]` | text | mg | present-value |
| `med-start[0]` | date | 2025-01-01 | present-value |
| `med-end[0]` | date | None | not-mentioned |
| `med-status[1]` | text | active | present-value |
| `med-name[1]` | coding | system=http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications, code=simvastatin | present-value |
| `med-dose-value[1]` | numeric | 20 | present-value |
| `med-dose-unit[1]` | text | mg | present-value |
| `med-start[1]` | date | 2026-02-01 | present-value |
| `med-end[1]` | date | None | not-mentioned |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **MedicationStatement** (slot: `medications`): `{"resourceType": "MedicationStatement", "status": "active", "medicationCodeableConcept": {"coding": [{"system": "http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications", "code": "losartan", "display": "Losartana"}]}, "dosage": [{"doseAndRate": [{"doseQuantity": {"value": 50, "unit": "mg"}}]}], "effectivePeriod": {"start": "2025-01-01"}, "subject": {"reference": "Patient/q3-207"}}`
- **MedicationStatement** (slot: `medications`): `{"resourceType": "MedicationStatement", "status": "active", "medicationCodeableConcept": {"coding": [{"system": "http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications", "code": "simvastatin", "display": "Sinvastatina"}]}, "dosage": [{"doseAndRate": [{"doseQuantity": {"value": 20, "unit": "mg"}}]}], "effectivePeriod": {"start": "2026-02-01"}, "subject": {"reference": "Patient/q3-207"}}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q3-208` — estrato: `temporal`

**Narrativa:**
> Felipe Barros Machado usa Metformina 850mg desde 2020, contínua até o momento atual.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `med-status[0]` | text | active | present-value |
| `med-name[0]` | coding | system=http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications, code=metformin | present-value |
| `med-dose-value[0]` | numeric | 850 | present-value |
| `med-dose-unit[0]` | text | mg | present-value |
| `med-start[0]` | date | 2020-01-01 | present-value |
| `med-end[0]` | date | None | not-mentioned |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **MedicationStatement** (slot: `medications`): `{"resourceType": "MedicationStatement", "status": "active", "medicationCodeableConcept": {"coding": [{"system": "http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications", "code": "metformin", "display": "Metformina"}]}, "dosage": [{"doseAndRate": [{"doseQuantity": {"value": 850, "unit": "mg"}}]}], "effectivePeriod": {"start": "2020-01-01"}, "subject": {"reference": "Patient/q3-208"}}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q3-209` — estrato: `temporal`

**Narrativa:**
> Luiza Fontenele Pires tomava Omeprazol 20mg desde janeiro de 2023, mas parou de tomar em dezembro de 2023. Atualmente toma Ácido acetilsalicílico 100mg, iniciado recentemente, neste mês.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `med-status[0]` | text | completed | present-value |
| `med-name[0]` | coding | system=http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications, code=omeprazole | present-value |
| `med-dose-value[0]` | numeric | 20 | present-value |
| `med-dose-unit[0]` | text | mg | present-value |
| `med-start[0]` | date | 2023-01-01 | present-value |
| `med-end[0]` | date | 2023-12-01 | present-value |
| `med-status[1]` | text | active | present-value |
| `med-name[1]` | coding | system=http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications, code=aas | present-value |
| `med-dose-value[1]` | numeric | 100 | present-value |
| `med-dose-unit[1]` | text | mg | present-value |
| `med-start[1]` | date | 2026-08-01 | present-value |
| `med-end[1]` | date | None | not-mentioned |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **MedicationStatement** (slot: `medications`): `{"resourceType": "MedicationStatement", "status": "completed", "medicationCodeableConcept": {"coding": [{"system": "http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications", "code": "omeprazole", "display": "Omeprazol"}]}, "dosage": [{"doseAndRate": [{"doseQuantity": {"value": 20, "unit": "mg"}}]}], "effectivePeriod": {"start": "2023-01-01", "end": "2023-12-01"}, "subject": {"reference": "Patient/q3-209"}}`
- **MedicationStatement** (slot: `medications`): `{"resourceType": "MedicationStatement", "status": "active", "medicationCodeableConcept": {"coding": [{"system": "http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications", "code": "aas", "display": "Ácido acetilsalicílico"}]}, "dosage": [{"doseAndRate": [{"doseQuantity": {"value": 100, "unit": "mg"}}]}], "effectivePeriod": {"start": "2026-08-01"}, "subject": {"reference": "Patient/q3-209"}}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q3-210` — estrato: `negation`

**Narrativa:**
> Gabriel Teixeira Souza afirma não fazer uso de nenhum medicamento atualmente. Nega qualquer tratamento medicamentoso contínuo.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|


**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

_(nenhum recurso extraído)_

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q3-211` — estrato: `negation`

**Narrativa:**
> Amanda Ribeiro Castro nega uso de qualquer medicamento no momento. Não toma nada regularmente.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|


**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

_(nenhum recurso extraído)_

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q3-212` — estrato: `negation`

**Narrativa:**
> Nao usa remédio nenhum, nunca usou nada continuamente. Nega qualquer medicação.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|


**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

_(nenhum recurso extraído)_

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q3-213` — estrato: `self-correction`

**Narrativa:**
> Patricia Nogueira Lacerda toma Sinvastatina... não, espera, ela parou a Sinvastatina faz tempo. O que ela toma mesmo é Losartana 50mg, ativa, desde julho de 2021.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `med-status[0]` | text | active | present-value |
| `med-name[0]` | coding | system=http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications, code=losartan | present-value |
| `med-dose-value[0]` | numeric | 50 | present-value |
| `med-dose-unit[0]` | text | mg | present-value |
| `med-start[0]` | date | 2021-07-01 | present-value |
| `med-end[0]` | date | None | not-mentioned |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **MedicationStatement** (slot: `medications`): `{"resourceType": "MedicationStatement", "status": "active", "medicationCodeableConcept": {"coding": [{"system": "http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications", "code": "losartan", "display": "Losartana"}]}, "dosage": [{"doseAndRate": [{"doseQuantity": {"value": 50, "unit": "mg"}}]}], "effectivePeriod": {"start": "2021-07-01"}, "subject": {"reference": "Patient/q3-213"}}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q3-214` — estrato: `self-correction`

**Narrativa:**
> Cesar Augusto Pinheiro usa Metformina 500mg... corrigindo, na verdade são 850mg, ativa desde 2019. Também toma Omeprazol 20mg, ativo, desde março de 2022.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `med-status[0]` | text | active | present-value |
| `med-name[0]` | coding | system=http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications, code=metformin | present-value |
| `med-dose-value[0]` | numeric | 850 | present-value |
| `med-dose-unit[0]` | text | mg | present-value |
| `med-start[0]` | date | 2019-01-01 | present-value |
| `med-end[0]` | date | None | not-mentioned |
| `med-status[1]` | text | active | present-value |
| `med-name[1]` | coding | system=http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications, code=omeprazole | present-value |
| `med-dose-value[1]` | numeric | 20 | present-value |
| `med-dose-unit[1]` | text | mg | present-value |
| `med-start[1]` | date | 2022-03-01 | present-value |
| `med-end[1]` | date | None | not-mentioned |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **MedicationStatement** (slot: `medications`): `{"resourceType": "MedicationStatement", "status": "active", "medicationCodeableConcept": {"coding": [{"system": "http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications", "code": "metformin", "display": "Metformina"}]}, "dosage": [{"doseAndRate": [{"doseQuantity": {"value": 850, "unit": "mg"}}]}], "effectivePeriod": {"start": "2019-01-01"}, "subject": {"reference": "Patient/q3-214"}}`
- **MedicationStatement** (slot: `medications`): `{"resourceType": "MedicationStatement", "status": "active", "medicationCodeableConcept": {"coding": [{"system": "http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications", "code": "omeprazole", "display": "Omeprazol"}]}, "dosage": [{"doseAndRate": [{"doseQuantity": {"value": 20, "unit": "mg"}}]}], "effectivePeriod": {"start": "2022-03-01"}, "subject": {"reference": "Patient/q3-214"}}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q3-215` — estrato: `self-correction`

**Narrativa:**
> Monica Ferreira Duarte toma AAS 100mg... ah não, na verdade ela parou o AAS há uns meses. O que ela toma é Losartana 100mg, ativa, desde 2020.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `med-status[0]` | text | active | present-value |
| `med-name[0]` | coding | system=http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications, code=losartan | present-value |
| `med-dose-value[0]` | numeric | 100 | present-value |
| `med-dose-unit[0]` | text | mg | present-value |
| `med-start[0]` | date | 2020-01-01 | present-value |
| `med-end[0]` | date | None | not-mentioned |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **MedicationStatement** (slot: `medications`): `{"resourceType": "MedicationStatement", "status": "active", "medicationCodeableConcept": {"coding": [{"system": "http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications", "code": "losartan", "display": "Losartana"}]}, "dosage": [{"doseAndRate": [{"doseQuantity": {"value": 100, "unit": "mg"}}]}], "effectivePeriod": {"start": "2020-01-01"}, "subject": {"reference": "Patient/q3-215"}}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q3-216` — estrato: `absent`

**Narrativa:**
> Rafael Coutinho Vasconcelos toma Losartana 50mg, ativa. Toma Metformina 500mg também, ativa.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `med-status[0]` | text | active | present-value |
| `med-name[0]` | coding | system=http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications, code=losartan | present-value |
| `med-dose-value[0]` | numeric | 50 | present-value |
| `med-dose-unit[0]` | text | mg | present-value |
| `med-start[0]` | date | None | not-mentioned |
| `med-end[0]` | date | None | not-mentioned |
| `med-status[1]` | text | active | present-value |
| `med-name[1]` | coding | system=http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications, code=metformin | present-value |
| `med-dose-value[1]` | numeric | 500 | present-value |
| `med-dose-unit[1]` | text | mg | present-value |
| `med-start[1]` | date | None | not-mentioned |
| `med-end[1]` | date | None | not-mentioned |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **MedicationStatement** (slot: `medications`): `{"resourceType": "MedicationStatement", "status": "active", "medicationCodeableConcept": {"coding": [{"system": "http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications", "code": "losartan", "display": "Losartana"}]}, "dosage": [{"doseAndRate": [{"doseQuantity": {"value": 50, "unit": "mg"}}]}], "subject": {"reference": "Patient/q3-216"}}`
- **MedicationStatement** (slot: `medications`): `{"resourceType": "MedicationStatement", "status": "active", "medicationCodeableConcept": {"coding": [{"system": "http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications", "code": "metformin", "display": "Metformina"}]}, "dosage": [{"doseAndRate": [{"doseQuantity": {"value": 500, "unit": "mg"}}]}], "subject": {"reference": "Patient/q3-216"}}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q3-217` — estrato: `absent`

**Narrativa:**
> Sabrina Almeida Torres faz uso de Omeprazol, ativo. Não foi possível confirmar a dose nem a data de início.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `med-status[0]` | text | active | present-value |
| `med-name[0]` | coding | system=http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications, code=omeprazole | present-value |
| `med-dose-value[0]` | numeric | None | not-mentioned |
| `med-dose-unit[0]` | text | None | not-mentioned |
| `med-start[0]` | date | None | not-mentioned |
| `med-end[0]` | date | None | not-mentioned |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **MedicationStatement** (slot: `medications`): `{"resourceType": "MedicationStatement", "status": "active", "medicationCodeableConcept": {"coding": [{"system": "http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications", "code": "omeprazole", "display": "Omeprazol"}]}, "subject": {"reference": "Patient/q3-217"}}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q3-218` — estrato: `absent`

**Narrativa:**
> Bruno Cesar Aguiar toma Sinvastatina 20mg, ativa, desde 2021.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `med-status[0]` | text | active | present-value |
| `med-name[0]` | coding | system=http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications, code=simvastatin | present-value |
| `med-dose-value[0]` | numeric | 20 | present-value |
| `med-dose-unit[0]` | text | mg | present-value |
| `med-start[0]` | date | 2021-01-01 | present-value |
| `med-end[0]` | date | None | not-mentioned |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **MedicationStatement** (slot: `medications`): `{"resourceType": "MedicationStatement", "status": "active", "medicationCodeableConcept": {"coding": [{"system": "http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications", "code": "simvastatin", "display": "Sinvastatina"}]}, "dosage": [{"doseAndRate": [{"doseQuantity": {"value": 20, "unit": "mg"}}]}], "effectivePeriod": {"start": "2021-01-01"}, "subject": {"reference": "Patient/q3-218"}}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q3-219` — estrato: `uncertain`

**Narrativa:**
> Acho que ela toma Losartana, se não me engano 50mg, ativa, desde uns dois mil e vinte e um, mas não tenho certeza exata da data.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `med-status[0]` | text | active | present-value |
| `med-name[0]` | coding | system=http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications, code=losartan | present-value |
| `med-dose-value[0]` | numeric | 50 | present-value |
| `med-dose-unit[0]` | text | mg | present-value |
| `med-start[0]` | date | 2021-01-01 | present-value |
| `med-end[0]` | date | None | not-mentioned |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **MedicationStatement** (slot: `medications`): `{"resourceType": "MedicationStatement", "status": "active", "medicationCodeableConcept": {"coding": [{"system": "http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications", "code": "losartan", "display": "Losartana"}]}, "dosage": [{"doseAndRate": [{"doseQuantity": {"value": 50, "unit": "mg"}}]}], "effectivePeriod": {"start": "2021-01-01"}, "subject": {"reference": "Patient/q3-219"}}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q3-220` — estrato: `uncertain`

**Narrativa:**
> Parece que ele toma Metformina, talvez 850mg, ativa, e também acho que toma AAS, por volta de 100mg, ambas contínuas.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `med-status[0]` | text | active | present-value |
| `med-name[0]` | coding | system=http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications, code=metformin | present-value |
| `med-dose-value[0]` | numeric | 850 | present-value |
| `med-dose-unit[0]` | text | mg | present-value |
| `med-start[0]` | date | None | not-mentioned |
| `med-end[0]` | date | None | not-mentioned |
| `med-status[1]` | text | active | present-value |
| `med-name[1]` | coding | system=http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications, code=aas | present-value |
| `med-dose-value[1]` | numeric | 100 | present-value |
| `med-dose-unit[1]` | text | mg | present-value |
| `med-start[1]` | date | None | not-mentioned |
| `med-end[1]` | date | None | not-mentioned |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **MedicationStatement** (slot: `medications`): `{"resourceType": "MedicationStatement", "status": "active", "medicationCodeableConcept": {"coding": [{"system": "http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications", "code": "metformin", "display": "Metformina"}]}, "dosage": [{"doseAndRate": [{"doseQuantity": {"value": 850, "unit": "mg"}}]}], "subject": {"reference": "Patient/q3-220"}}`
- **MedicationStatement** (slot: `medications`): `{"resourceType": "MedicationStatement", "status": "active", "medicationCodeableConcept": {"coding": [{"system": "http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications", "code": "aas", "display": "Ácido acetilsalicílico"}]}, "dosage": [{"doseAndRate": [{"doseQuantity": {"value": 100, "unit": "mg"}}]}], "subject": {"reference": "Patient/q3-220"}}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q3-221` — estrato: `uncertain`

**Narrativa:**
> Não tenho certeza, mas acredito que ela não use nenhum medicamento no momento.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|


**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

_(nenhum recurso extraído)_

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q3-222` — estrato: `noisy`

**Narrativa:**
> paciente, éé, toma... toma Losartana [ruído] 50mg, ativa, desde, hum, 2021 [inaudível].

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `med-status[0]` | text | active | present-value |
| `med-name[0]` | coding | system=http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications, code=losartan | present-value |
| `med-dose-value[0]` | numeric | 50 | present-value |
| `med-dose-unit[0]` | text | mg | present-value |
| `med-start[0]` | date | 2021-01-01 | present-value |
| `med-end[0]` | date | None | not-mentioned |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **MedicationStatement** (slot: `medications`): `{"resourceType": "MedicationStatement", "status": "active", "medicationCodeableConcept": {"coding": [{"system": "http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications", "code": "losartan", "display": "Losartana"}]}, "dosage": [{"doseAndRate": [{"doseQuantity": {"value": 50, "unit": "mg"}}]}], "effectivePeriod": {"start": "2021-01-01"}, "subject": {"reference": "Patient/q3-222"}}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q3-223` — estrato: `noisy`

**Narrativa:**
> hum, toma a Metformina [pausa] 850mg, ativa, desde março [ruído] de 2020. toma também, éé, Omeprazol 20mg, ativo, desde 2022.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|
| `med-status[0]` | text | active | present-value |
| `med-name[0]` | coding | system=http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications, code=metformin | present-value |
| `med-dose-value[0]` | numeric | 850 | present-value |
| `med-dose-unit[0]` | text | mg | present-value |
| `med-start[0]` | date | 2020-03-01 | present-value |
| `med-end[0]` | date | None | not-mentioned |
| `med-status[1]` | text | active | present-value |
| `med-name[1]` | coding | system=http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications, code=omeprazole | present-value |
| `med-dose-value[1]` | numeric | 20 | present-value |
| `med-dose-unit[1]` | text | mg | present-value |
| `med-start[1]` | date | 2022-01-01 | present-value |
| `med-end[1]` | date | None | not-mentioned |

**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

- **MedicationStatement** (slot: `medications`): `{"resourceType": "MedicationStatement", "status": "active", "medicationCodeableConcept": {"coding": [{"system": "http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications", "code": "metformin", "display": "Metformina"}]}, "dosage": [{"doseAndRate": [{"doseQuantity": {"value": 850, "unit": "mg"}}]}], "effectivePeriod": {"start": "2020-03-01"}, "subject": {"reference": "Patient/q3-223"}}`
- **MedicationStatement** (slot: `medications`): `{"resourceType": "MedicationStatement", "status": "active", "medicationCodeableConcept": {"coding": [{"system": "http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications", "code": "omeprazole", "display": "Omeprazol"}]}, "dosage": [{"doseAndRate": [{"doseQuantity": {"value": 20, "unit": "mg"}}]}], "effectivePeriod": {"start": "2022-01-01"}, "subject": {"reference": "Patient/q3-223"}}`

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---

## `q3-224` — estrato: `noisy`

**Narrativa:**
> não, éé, não toma [ruído] nenhum remédio não, nega uso de medicação [inaudível] contínua.

**Ground truth:**

| element_id | tipo | valor | estado |
|---|---|---|---|


**Recursos FHIR esperados (extraídos via PlanService/ExtractionService reais):**

_(nenhum recurso extraído)_

**Revisão clínica (reviewer 1):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão clínica (reviewer 2):** [ ] concordo  [ ] discordo — motivo: ______

**Revisão FHIR:** [ ] concordo  [ ] discordo — motivo: ______

---
