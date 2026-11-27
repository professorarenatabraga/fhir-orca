# Teste de integração downstream (fundação MDE + FHIR)

`smoke_test.py` exercita a cadeia real `SessionState (populado) →
QuestionnaireResponse → Bundle transacional → HAPI`, contra um servidor
Mongo/HAPI real (não mocks), preservando evidência de cada estágio.

**Nomenclatura deliberada**: isto é um **teste de integração downstream, do
estado conversacional já populado até os recursos FHIR persistidos** — não um
teste "ponta a ponta do sistema conversacional". `SessionState.filled` é
inserido diretamente no Mongo (simulando o resultado de uma entrevista já
concluída), em vez de passar pelos endpoints de conversa reais, porque
`InteractionAgent`/`QuestionAgent` (LLM) exigem uma `OPENAI_API_KEY` real e
válida, que não estava disponível neste ambiente. Tudo a partir daí — leitura
via API, `finalize_and_submit`, construção de `QuestionnaireResponse`/`Bundle`,
POST transacional ao HAPI, leitura de volta dos recursos persistidos — usa o
código de produção real, sem mocks. A camada de extração de linguagem natural
(texto do paciente → slot via LLM) permanece não testada por este script:

```text
Linguagem natural
       ↓
      LLM              ← NÃO testado aqui
       ↓
SessionState.filled
       ↓
QuestionnaireResponse   ← testado
       ↓
Extração                ← testado
       ↓
Bundle FHIR              ← testado
       ↓
HAPI                     ← testado
```

## Rodando

Suba Mongo + HAPI (ex.: `docker compose -f ../../infra/docker-compose.yml up -d orcadb fhir mongo`),
rode a API (`uvicorn main:app`) e então:

```bash
SMOKE_API_BASE=http://localhost:8099 \
SMOKE_HAPI_BASE=http://localhost:9099/fhir \
MONGO_URL=mongodb://localhost:27099/sobrevidas_chat_smoke \
MONGO_DB=sobrevidas_chat_smoke \
HAPI_BASE=http://localhost:9099/fhir \
SMOKE_EVIDENCE_DIR=/tmp/smoke_evidence \
python3 scripts/smoke_test.py
```

Ajuste as portas/URLs para o seu ambiente.

## Fixtures (`smoke_fixtures/`)

- `questionnaire_smoke_v1.json` — Questionnaire com `item.definition`, cobrindo:
  grupo `Patient` (nome/nascimento/sexo via `answerOption`), `boolean` via
  extensão, `choice` via `answerValueSet` resolvido (`smoker`), `enableWhen`
  condicionando `smoking-years`, e dois grupos `Observation` distintos
  (`vital-signs-bp`, `vital-signs-hr`, cada um com `code`/`value`/`status`)
  provando que a fronteira de instância por grupo evita colisão no mesmo
  recurso. `Observation.status` foi adicionado especificamente para que os
  recursos passem em `$validate` (é obrigatório no FHIR mas nenhum
  `item.definition` "de conteúdo" cobre isso — só a validação de instância
  pega essa lacuna, ver Fase 2.2 abaixo).
- `questionnaire_smoke_legacy.json` — sem nenhum `item.definition`, para testar
  o fallback linkId-como-path (compatibilidade com Questionnaires já existentes).
- `valueset_yes_no.json` — ValueSet versionado, referenciado por
  `answerValueSet` com `|1.0`.

## Evidência

`smoke_evidence_example/` contém a saída de uma execução real bem-sucedida
(53/53 checagens, atualizada na Fase 2.4), incluindo o Questionnaire original,
o `InterviewPlan` produzido, o `SessionState`, o `QuestionnaireResponse`, o
`Bundle` (coleção e transacional), o trace `slot -> definition -> elemento
extraído`, as respostas de `finalize_and_submit` (incluindo
`validation`/`validation_mode`, Fase 2.2, e os cenários SDC P/Q, Fase 2.4), e
os recursos efetivamente lidos de volta do HAPI após a persistência
(`00_summary.json` tem o resumo das checagens).

**Achado relevante desta execução — preservado permanentemente, não é só uma
nota de rodapé**: um `item.definition` inicial apontava `bp-value` (tipo
`decimal`) para `Observation.valueDecimal` — um elemento que o HAPI aceitou
silenciosamente no POST (HTTP 201, sem erro), mas que **não é um `value[x]`
válido para `Observation`** no FHIR R4 (os tipos permitidos são
Quantity/CodeableConcept/string/boolean/integer/Range/Ratio/SampledData/time/
dateTime/Period — não `decimal` puro). O valor foi descartado silenciosamente
pelo parser do HAPI — o recurso persistido *parecia* correto (200/201, sem
`OperationOutcome` de erro) mas perdeu informação clínica. Correção aplicada:
`Observation.valueQuantity.value`.

Isso é uma demonstração empírica de que **sucesso a nível de transporte HTTP
não implica conformidade estrutural FHIR nem preservação semântica** — motivo
concreto (não hipotético) para a Fase 2 (validação `$validate` contra o
profile antes do POST, não depois) e para uma RQ candidata do futuro
experimento:

> Em que medida a validação dirigida por modelo previne transformações
> FHIR estruturalmente válidas-na-aparência mas não-conformantes ou com perda
> de informação, comparado a uma geração LLM→FHIR não restrita?

Candidato a virar teste de regressão permanente: um `item.definition` cujo
elemento alvo não é um `value[x]`/campo válido do resourceType deveria ser
rejeitado deterministicamente pelo pipeline (Fase 2), não descoberto só depois
que o HAPI aceita e descarta o campo silenciosamente.

**Fechamento (Fase 2)**: implementado. `structure_definition_resolver.py`
resolve `item.definition` contra o `StructureDefinition` real (artifact store
→ pacote FHIR R4 core vendorizado local, `fhir_r4_core/`, sem rede) e valida
tipo/cardinalidade na construção do `InterviewPlan`. O cenário E deste script
reintroduz exatamente `Observation.valueDecimal` e confirma que agora o build
do plano **rejeita antes de qualquer POST ao HAPI**, com uma mensagem citando
os tipos realmente permitidos:

```
Item 'bp-value': 'Observation.value[x]' não aceita o tipo 'decimal' —
tipos permitidos pelo FHIR: ['CodeableConcept','Period','Quantity','Range',
'Ratio','SampledData','boolean','dateTime','integer','string','time'].
```

Ver `../src/services/structure_definition_resolver.py` para o escopo exato
desta validação (o que é verificado vs. o que fica como limitação conhecida:
sem recursão em datatypes complexos, sem resolução de extensões customizadas,
sem slicing).

## Fase 2.2 — validação de instância (`$validate`) antes da persistência

Verificado ao vivo contra o HAPI real: `$validate` retorna **HTTP 200 mesmo
com `issue[].severity == "error"`** — a decisão de aceitar/rejeitar vem de
`issue[].severity`, nunca do status code HTTP. Um `profile` canônico
desconhecido pelo servidor também retorna HTTP 200 com um issue `error`
(`Validation_VAL_Profile_Unknown`) — isso é "não foi possível determinar
conformidade", não "recurso inválido".

**Duas dimensões separadas, não um único `valid/invalid/unavailable`**:
`execution_status` (`completed`/`unavailable`/`failed` — a chamada de
validação conseguiu rodar e produzir um veredito?) × `conformance_status`
(`valid`/`invalid`/`unknown` — dado que rodou, o recurso é conforme?). Isso
evita que uma métrica futura de "taxa de invalidez" misture "recurso
realmente não-conforme" com "não conseguimos validar" (profile desconhecido,
timeout, validador fora do ar). `HapiValidationClassifier` isola tudo que
depende do HAPI especificamente (o messageId `Validation_VAL_Profile_Unknown`
não é padrão FHIR) — o resto do módulo (`InstanceValidationService`,
`ResourceValidationResult`, `evaluate_validation_policy`) é agnóstico de
implementação. O `OperationOutcome` bruto é sempre preservado
(`raw_operation_outcome`), e cada `issue` guarda `details_text`/
`details_codings`/`location` além de `severity`/`diagnostics`.

`profile` para cada recurso extraído vem do **próprio grupo que declara a
fronteira de instância** (`SlotSpec.group_target_profile`, resolvido na Fase
2.1) — não de `resourceType` nem por heurística sobre o primeiro slot; só cai
no fallback por consenso entre slots folha quando não há fronteira de grupo
(ex.: `Patient`, sem grupo). `$validate` chamado para o `QuestionnaireResponse`
e cada recurso extraído **antes** de qualquer POST; todos entram no MESMO
`Bundle.type=transaction` (o `QuestionnaireResponse` deixou de ser um POST
separado) — atomicidade real: um recurso reprovado bloqueia a submissão
inteira, nada é persistido.

Política explícita (`VALIDATION_MODE` env; `permissive` é o default):

| | `conformance_status="invalid"` | `execution_status != "completed"` | mapeamento não verificado (Fase 2.1) |
|---|---|---|---|
| **permissive** | bloqueia | aceita (warning) | aceita |
| **strict** | bloqueia | bloqueia | bloqueia |

Em avaliação experimental, usar sempre `strict` — só assim dá pra afirmar que
nenhum mapeamento não verificado ou recurso não confirmado como conforme
entrou na persistência. `mode` do `$validate` (`create`/`update`/`delete`) é
um parâmetro à parte, não usado por padrão — a métrica de conformidade
estrutural/profile não deve incluir regras operacionais do servidor.
`InstanceValidationService.describe_validator()` registra a identidade do
validador (`/metadata`: software/versão, `fhirVersion`) uma vez por execução,
incluída na resposta como `"validator"`.

**Quando a submissão é rejeitada, nada é persistido — mas os artefatos não
somem**: `ValidationRejectedError` (`src/services/errors.py`) carrega o
`QuestionnaireResponse`, o `trace` e o veredito por recurso no corpo do erro
HTTP 400 (`detail.questionnaire_response`/`detail.trace`/`detail.validation`),
porque são o registro científico de por que a rejeição aconteceu.

**Três categorias de falha recriadas deliberadamente e classificadas
corretamente** (cenários F, G, H):

1. **Recurso inválido** — `Observation` sem `status` (obrigatório no FHIR,
   mas fora do alcance da Fase 2.1: não é sobre `item.definition`).
   `conformance_status="invalid"`, rejeitado antes do POST, `OperationOutcome`
   real preservado: `"Observation.status: minimum required = 1, but only found 0"`.
2. **Profile indisponível** — um `StructureDefinition` customizado resolvido
   pela Fase 2.1 (existe no nosso artifact store) mas nunca registrado no
   HAPI. `execution_status="unavailable"`, `reason="unknown_profile"` — modo
   `permissive` aceita mesmo assim (issues preservados no resultado).
3. **Validador indisponível** — `InstanceValidationService` apontado para um
   endereço que recusa conexão. `execution_status="failed"`,
   `reason="connection_error"`.

**Achado real durante esta implementação**: o primeiro cenário A falhou na
primeira rodada — não por causa do fixture, mas por um bug real em
`fhir_value_codec.wrap_value_x`: um `Coding` sem `system` virava
`{"system": null, ...}` no JSON, e o HAPI rejeita isso ("This property must
be a simple value, not a Null") — `null` explícito não é a mesma coisa que
campo ausente em FHIR. Corrigido para omitir campos `None` em vez de
serializá-los como `null`.

## Fase 2.3 — conformidade terminológica (`$expand` compile-time, `$validate-code` runtime)

Verificado ao vivo contra o HAPI real: `$expand` tem **status HTTP informativo de
verdade** (200/404/500 — diferente de `$validate`/`$validate-code`) e aceita
`ValueSet` **inline** via `POST Parameters{valueSet: <resource>}` sem precisar
registrar antes. `$validate-code` é como `$validate`: quase sempre HTTP 200,
decisão vem de `result`/`message`, nunca do status. `result=false` tem **três
padrões de mensagem distintos**, só um genuinamente `invalid`:

1. `"CodeSystem is unknown and can't be validated"` → `unavailable` (servidor não conhece o CodeSystem/ValueSet).
2. `"Failed to expand ValueSet '...' Could not validate code"` → `unavailable` (ValueSet existe, não pôde ser expandida).
3. `"Unknown code '...' for in-memory expansion of ValueSet '...'"` → `invalid` de verdade (ValueSet expandida com sucesso, código não está nela).

**`ValueSet` inline funciona bem para `$expand`, não é confiável para
`$validate-code`** — a operação não tem parâmetro de `CodeSystem` inline
(comportamento do contrato FHIR R4, não bug a contornar). Por isso:
`TerminologyService.expand_value_set` tenta registrado → cai para inline
quando 404 e há conteúdo local; `TerminologyService.validate_code` só usa a
forma registrada — exige bootstrap (`ValueSet` de fato registrada no
terminology server) para funcionar em runtime.

Separação arquitetural: `$expand` (compile-time, `PlanService`) restringe o
espaço de resposta permitido — vira `InterviewPlan.answer_options`. `$validate-code`
(runtime, `ConversationService`) confirma a instância concreta extraída —
inclusive códigos que **não bateram** com nenhuma opção conhecida localmente
(exatamente o caso que essa camada existe para pegar: um valor que escapou do
snap-to-code do `InteractionAgent`). Modelos próprios
(`TerminologyValidationResult`/`ValueSetExpansionResult`) — não reaproveita
`ResourceValidationResult`, protocolo FHIR subjacente é diferente
(`Parameters` vs `OperationOutcome`). `HapiTerminologyClassifier` isola o que
é específico do HAPI, mesmo padrão de `HapiValidationClassifier` (Fase 2.2).

Cenários M/N/O do smoke test: **M** — código fora do ValueSet num slot
`open-choice` (a checagem local de Fase 1 não impõe pertencimento a texto
livre, então só o `$validate-code` real pega) → rejeitado com a mensagem real
do padrão 3. **N** — `ValueSet` resolvida via `$expand` inline em compile-time
(funciona sem registro) mas nunca registrada no terminology server → runtime
`$validate-code` retorna `unavailable`/`unknown_codesystem_or_valueset`, modo
permissive aceita mesmo assim. **O** — `display` divergente com `system`/`code`
corretos → `conformance_status="valid"`, `recommended_display` capturado sem
sobrescrever o `submitted_display`.

**Fórmulas de métrica para registrar desde já** (não implementadas ainda —
não há experimento rodando, mas errar a fórmula desde a base contaminaria
qualquer resultado futuro):

```
terminology validation coverage = completed / requested
terminology conformance rate    = valid / completed   (NÃO valid / total)
```

Indisponibilidade de infraestrutura terminológica (ValueSet não registrada,
servidor fora do ar) não pode contar como "código inválido" nessas métricas.

## Fase 2.4 — alinhamento com SDC STU4 (`sdc-questionnaire-definitionExtract`)

Fonte de verdade: a IG oficial **SDC STU4 v4.0.0** (`hl7.org/fhir/uv/sdc/STU4/`),
lida diretamente nesta fase — não há operação de servidor equivalente a
sondar (é uma extensão declarada no `Questionnaire`, não um comportamento de
execução do HAPI). Citações-chave verificadas na IG:

- A extensão pode aparecer em `Questionnaire` (raiz) OU `Questionnaire.item`
  — não é exclusiva de grupos.
- Na raiz, "the resource will always be extracted, even if there are no
  answer items"; num item, "the resource will only be extracted if there are
  answers to that item... For items that repeat, a new instance of the
  resource will be created for each repetition."
- "the canonical URL to the profile in [item.]definition MUST match the
  canonical URL in the definitionExtract extension" — regra normativa de
  casamento de canonical, não uma preferência.
- "If the resource is created by a profile definition rather than a core
  resource type profile, the profile name will be added to the meta of the
  extracted resource."

**Trocado**: a fronteira de instância de recurso ("este grupo vira um recurso
separado") deixa de ser decidida pela convenção proprietária deste projeto
(um item `group` com seu próprio `definition`) e passa a ser decidida pela
extensão normativa `sdc-questionnaire-definitionExtract` — reconhecida em
QUALQUER item (raiz ou não, grupo ou não), com precedência sobre a convenção
antiga. A convenção antiga permanece como **fallback legado**, explicitamente
rotulado `extraction_semantics="legacy-definition-guided"` por slot (distinto
de `"sdc-definition-extract"`), e bloqueado em modo `strict`
(`evaluate_validation_policy(..., all_sdc_aligned=False)` → rejeita citando o
motivo por extenso).

**Escopo deliberadamente contido** (combinado antes da implementação, para
não alegar mais conformidade do que o projeto realmente tem):

- Implementado: `definitionExtract` como scoper real (raiz e item); casamento
  de canonical entre `item.definition` e o `definitionExtract` do escopo
  (violação → `ValueError`, Questionnaire não conformante); `meta.profile`
  quando o `definitionExtract` aponta para um profile (SD com URL diferente
  da base `http://hl7.org/fhir/StructureDefinition/<Type>`); recurso da raiz
  sempre criado, mesmo sem respostas.
- Parseado mas **não avaliado** (capturado no modelo, listado em
  `sdc_unsupported_features`, nunca ignorado silenciosamente): as
  sub-extensões de expressão FHIRPath `fullUrl`, `ifNoneMatch`,
  `ifModifiedSince`, `ifMatch`, `ifNoneExist` — exigiriam um motor de
  avaliação FHIRPath, que este projeto não tem.
- Fora de escopo, documentado como tal: `definitionExtractValue` (valores
  calculados/fixos sem resposta direta), `extractAllocateId` (UUIDs
  cross-reference), execução de múltiplas instâncias por repetição de GRUPO
  (a semântica é reconhecida/modelada — `repeats` continua existindo desde a
  Fase 1 — mas a UX de coleta conversacional de N repetições de um grupo não
  existe). Por isso o termo usado em código/documentação é **"SDC STU4-aligned
  definition-based extraction (subset)"**, nunca "SDC-compliant" tout court.

**Dois pontos normativos corrigidos após revisão contra a IG, antes de fechar
a fase** (a implementação inicial tinha ficado sutilmente errada em ambos —
registrado aqui porque um `Questionnaire` real, gerado por outra ferramenta
sem conhecer as peculiaridades deste código, teria caído nos dois):

1. **`definitionExtract.definition` é um canonical PURO, não o formato de
   `item.definition`.** A IG define a sub-extensão `definition` de
   `sdc-questionnaire-definitionExtract` como "resource/profile canonical
   URL" — opcionalmente versionada com `|versão` — e não como
   `<canonical>#<Type>.<path>` (esse segundo formato é exclusivo de
   `item.definition`, que precisa localizar um `ElementDefinition` dentro do
   snapshot; `definitionExtract` aponta para a `StructureDefinition` inteira,
   não para um elemento dela). A primeira versão desta fase reaproveitou
   ingenuamente `parse_definition` (que EXIGE `#`) para os dois casos — o que
   faria `parse_definition_extract` **rejeitar silenciosamente qualquer
   `definitionExtract` genuinamente conformante** (canonical puro, sem `#`),
   e só "funcionar" nos fixtures deste projeto porque eles foram escritos
   artificialmente com um `#Type` postiço. Corrigido: `parse_definition_extract`
   agora usa seu próprio parser de canonical (aceita puro ou versionado,
   rejeita e loga quando vem com `#` — sinal de confusão de formato). Como
   consequência, `resourceType` deixou de vir do parsing (o canonical não o
   embute) — `SdcDefinitionExtract.resource_type` começa `None` e só é
   preenchido por `PlanService`, que resolve a `StructureDefinition`
   referenciada e lê o tipo base a partir do elemento raiz do snapshot
   (`structure_definition_resolver.root_resource_type` — por convenção FHIR,
   `snapshot.element[0].id` é sempre o tipo base, mesmo em profiles com
   `url`/`name` diferentes). `resource_type is None` degrada graciosamente
   (mesmo espírito de `ExtractionPath.verified=False`): a fronteira SDC não é
   estabelecida, e a criação automática de recurso na raiz não é acionada.
2. **Múltiplos `definitionExtract` no MESMO escopo são permitidos pela IG**
   (perfis distintos coexistindo — a restrição é só que `definition` seja
   única *dentro de cada ocorrência*, não que a extensão apareça uma única
   vez). A primeira versão pegava só a primeira ocorrência via `next(...)`,
   sem nenhum sinal de que havia mais. Corrigido: `parse_definition_extract`
   detecta múltiplas ocorrências, continua estabelecendo a fronteira a partir
   da primeira (mesmo escopo contido desta fase), mas adiciona
   `"multiple-definitionExtract"` a `unsupported_features` — que já reusa o
   MESMO canal que bloqueia `fullUrl`/`ifNoneMatch`/etc. em modo `strict`
   (`all_sdc_aligned`), sem precisar de nenhum gate novo. Nunca ignorado
   silenciosamente.

Cenários P/Q do smoke test (chamam `ConversationService.finalize_and_submit`
diretamente, bypassando a rota HTTP, porque o modo de validação não é hoje um
parâmetro de request — mesmo padrão já usado nos cenários H/O para exercitar
um serviço diretamente): **P** — Questionnaire com a extensão SDC real em
todo grupo que estabelece fronteira de instância (`patient-info` → `Patient`,
`vital-signs-bp`/`vital-signs-hr` → `Observation`) → `InterviewPlan` 100%
`sdc-definition-extract` → `finalize` em modo `strict` **sucede**. **Q** — o
MESMO Questionnaire legado do cenário A (convenção proprietária, sem a
extensão) → `finalize` no MESMO modo `strict` **é rejeitado**, citando
`legacy-definition-guided` no motivo — demonstração literal de "experimental
questionnaires used standards-aligned SDC extraction semantics; proprietary
legacy extraction fallbacks were disabled."

**Achado real durante o smoke test ao vivo desta fase** (não é sobre SDC —
sobre o classificador da Fase 2.2, `is_unknown_profile_issue`): o HAPI FHIR
Server 8.10.0 (`hapiproject/hapi:latest` no momento desta sessão — a tag
`latest` é móvel, então isto é uma observação datada, não uma garantia de
versão) passou a emitir, para o MESMO profile canônico desconhecido, um
terceiro `issue` de `severity=error` com o texto "Profile reference '...' has
not been checked because it could not be found, and the validator is set to
not fetch unknown profiles" — além dos dois já reconhecidos ("Invalid
profile. Failed to retrieve profile with url=..."). Como `classify()` exige
que **todos** os issues bloqueantes batam no padrão de "profile desconhecido"
para classificar como `unavailable`, esse terceiro issue (que não continha a
substring já reconhecida) fazia o cenário G cair para `invalid` — falso
positivo: não é o recurso que é inválido, é o mesmo profile não resolvido de
sempre, só que anunciado com uma frase adicional. Corrigido ampliando a
heurística de `is_unknown_profile_issue` para reconhecer também essa segunda
frase. Reforça o motivo pelo qual esse classificador é isolado numa classe
própria (`HapiValidationClassifier`) e documentado como um adaptador
ESPECÍFICO do HAPI, não uma camada genérica — comportamento de servidor real
muda entre versões, mesmo dentro da mesma major version.

**Fórmula de métrica para registrar desde já** (mesmo padrão das fases
anteriores — não implementada como código de métrica agora, só a fórmula):

```
standards-aligned extraction coverage = recursos extraídos via sdc-definition-extract / todos os recursos extraídos
```

## Estado do projeto e próxima fase

Este script + `smoke_evidence_example/` documentam cinco camadas: a **fundação
arquitetural** (`mde-fhir-foundation-v1`), a resolução `item.definition` →
`StructureDefinition` → `ElementDefinition` (Fase 2.1), a **validação de
instância via `$validate`** antes da persistência (Fase 2.2), a
**conformidade terminológica via `$expand`/`$validate-code`** (Fase 2.3), e o
**alinhamento com a extensão normativa SDC STU4 `definitionExtract`**
(Fase 2.4, subset — ver seção acima): 126 testes unitários + 53 checagens de
integração downstream, todas passando. Cobre `answerOption`/`answerValueSet`,
`enableWhen` (7 operadores), sessão genuinamente incompleta, múltiplas
`Observation`, `item.definition` validado contra o StructureDefinition real,
rejeição determinística de mapeamento incompatível *e* de instância inválida
(`OperationOutcome` real preservado) antes de qualquer POST, política
`permissive`/`strict` (agora incluindo o gate de alinhamento SDC), fallback
legado explicitamente rotulado e bloqueável, persistência/leitura real no
HAPI e rastreabilidade completa; um `$expand`/`$validate-code` real contra o
terminology server, com fallback local só para ValueSets trivialmente
enumeradas; e o scoper `sdc-questionnaire-definitionExtract` real, com
casamento de canonical e `meta.profile`. Isso ainda **não** é o baseline
experimental do artigo — LLM/NLU ponta-a-ponta segue pendente. Ordem prevista
para a próxima fase (sem adicionar features de chatbot):

1. ~~Resolver `item.definition` contra o `StructureDefinition` real~~ — feito
   na Fase 2.1 (`structure_definition_resolver.py`).
2. ~~Validador (`$validate` / `OperationOutcome`) contra o HAPI antes do
   POST~~ — feito na Fase 2.2 (`instance_validation_service.py`). Achado real
   nesta fase: um `Coding` com `system=None` virava `"system": null` no JSON
   (rejeitado pelo HAPI: "This property must be a simple value, not a Null")
   — corrigido em `fhir_value_codec.wrap_value_x` (campos ausentes agora são
   omitidos, não `null`).
3. ~~Terminology server real (`$expand`/`$validate-code`)~~ — feito na Fase
   2.3 (`terminology_service.py`). Corrigiu, ao longo do caminho, uma lacuna
   real no próprio desenho: `_collect_terminology_validations` só validava
   códigos que já batiam com uma opção conhecida localmente — o que o
   deixaria incapaz de pegar exatamente o caso que existe para pegar (um
   código que escapou do snap-to-code local).
4. ~~Alinhamento com a extensão SDC oficial
   (`sdc-questionnaire-definitionExtract`)~~ — feito na Fase 2.4 (subset;
   sub-extensões de expressão FHIRPath parseadas mas não avaliadas,
   `definitionExtractValue`/`extractAllocateId`/multi-instância por repetição
   de grupo fora de escopo — ver seção acima).
5. Resolução recursiva dentro de datatypes complexos/extensões customizadas
   aninhadas; avaliação real das expressões FHIRPath capturadas em
   `sdc_unsupported_features` (exigiria um motor FHIRPath, que o projeto não
   tem hoje).

Só depois disso entra o desenho do experimento (baseline LLM→FHIR direto vs.
esta abordagem, métricas de correção clínica/conformidade/adaptabilidade).
