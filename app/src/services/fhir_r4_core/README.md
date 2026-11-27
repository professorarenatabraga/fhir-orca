# FHIR R4 core — StructureDefinitions vendorizados

Cópia local, determinística e offline dos `StructureDefinition` oficiais do
FHIR R4 (`hl7.fhir.r4.core@4.0.1`), usados como fallback de resolução por
`structure_definition_resolver.py`/`ArtifactService.get_structure_definition_snapshot`
quando um perfil customizado equivalente não está cadastrado no `ArtifactStore`.

**Por que vendorizado em vez de buscado ao vivo (HAPI ou hl7.org)**: a
construção do `InterviewPlan` precisa ser reprodutível e independente do
estado de um servidor externo — importante para reprodutibilidade científica.
Nenhuma chamada de rede acontece na resolução contra este pacote.

**Origem**: baixados de `https://hl7.org/fhir/R4/<nome>.profile.json`
(publicação oficial HL7), `version: "4.0.1"`, cada arquivo com `snapshot.element[]`
completo (não só `differential`).

| Arquivo | `StructureDefinition.url` |
|---|---|
| `StructureDefinition-Patient.json` | `http://hl7.org/fhir/StructureDefinition/Patient` |
| `StructureDefinition-Observation.json` | `http://hl7.org/fhir/StructureDefinition/Observation` |
| `StructureDefinition-QuestionnaireResponse.json` | `http://hl7.org/fhir/StructureDefinition/QuestionnaireResponse` |

**Adicionar mais resourceTypes**: baixe o `.profile.json` oficial correspondente
(ex.: `https://hl7.org/fhir/R4/condition.profile.json` para `Condition`) e
salve neste diretório como `StructureDefinition-<Nome>.json`, mantendo o
padrão de nome — o loader (`_load_vendored_structure_definitions` em
`structure_definition_resolver.py`) lê todo `*.json` deste diretório
automaticamente, indexando por `url`.
