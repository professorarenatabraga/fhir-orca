# app/src/models/interview.py
from pydantic import BaseModel, Field
from typing import Optional, Literal, List, Any, Dict

# Vocabulário real de Questionnaire.item.type (FHIR R4), restrito aos tipos que
# este sistema sabe processar hoje. Tipos não suportados (attachment/reference/
# quantity/group/display) caem em "string" via PlanService.map_fhir_item_type,
# com log de aviso — não fazem parte deste Literal.
SlotType = Literal[
    "string", "text", "boolean", "decimal", "integer",
    "date", "dateTime", "time", "url", "choice", "open-choice",
]

# Dicas de formato/validação locais (ex.: documentos brasileiros), independentes
# do tipo FHIR do slot. Antes, esses valores viviam indevidamente dentro de
# SlotType; agora SlotType é fiel ao FHIR e isso vira um campo à parte.
FormatHint = Literal["cpf", "cns", "phone", "email", "postalCode", "geo"]


class AnswerOption(BaseModel):
    """Uma opção válida para um slot 'choice'/'open-choice', vinda de
    Questionnaire.item.answerOption ou de um ValueSet resolvido via answerValueSet."""
    code: str
    display: Optional[str] = None
    system: Optional[str] = None


class EnableWhenCondition(BaseModel):
    """Espelha Questionnaire.item.enableWhen. 'answer' já vem desembrulhado
    (ex.: um Coding vira só o .code) pelo fhir_value_codec na hora do parse."""
    question: str
    operator: Literal["=", "!=", "exists", ">", "<", ">=", "<="]
    answer: Any = None


class ExtractionPath(BaseModel):
    """
    Alvo de extração parseado de Questionnaire.item.definition, no formato
    '<StructureDefinition-canonical>#<Type>.<path>' (SDC Definition-based
    Extraction). Por convenção SDC, o fragmento após '#' corresponde ao id de
    um ElementDefinition (StructureDefinition.snapshot.element[].id) — aqui
    ele é tratado como uma string de path já pronta para navegação (não
    resolvida contra o StructureDefinition real: não há suporte a slicing,
    fixed/pattern values ou choice [x] via perfil nesta versão; 'path' é o
    fragmento tal como escrito, usado literalmente).
    """
    structure_definition_url: str
    resource_type: str
    path: str
    # Preenchidos por PlanService quando o StructureDefinition referenciado
    # pôde ser resolvido (artifact store ou pacote FHIR R4 core vendorizado) e
    # o elemento foi validado com sucesso via structure_definition_resolver.
    # verified=False (default) é o estado "não verificado" — degradação
    # graciosa quando a SD não foi encontrada em lugar nenhum, não um erro.
    verified: bool = False
    element_id: Optional[str] = None
    source: Optional[str] = None
    # PROTOCOL_AMENDMENT_002.md (Gap B): nomes de segmento (não ids completos)
    # cujo ElementDefinition.max é '*'/>1, em qualquer StructureDefinition
    # atravessada (resource de origem ou um datatype complexo vendorizado no
    # meio do caminho — ex.: 'dosage'/'doseAndRate' via MedicationStatement ->
    # Dosage). ExtractionService usa isto para decidir onde envolver listas,
    # no lugar da antiga lista hardcoded (_LISTish, mantida só para o
    # fallback legado, que não tem StructureDefinition nenhuma para consultar).
    repeating_segments: List[str] = Field(default_factory=list)
    # Gap C: type code FHIR do elemento terminal efetivamente resolvido
    # (ex.: 'code', 'Coding', 'CodeableConcept') — usado por
    # ExtractionService._materialize_value para decidir COMO um answer
    # 'valueCoding' vira o valor final (código cru, Coding completo, ou
    # CodeableConcept.coding[]), em vez de descartar system/display cedo
    # demais só porque o campo folha não é uma extensão.
    resolved_type_code: Optional[str] = None


class SdcDefinitionExtract(BaseModel):
    """
    Espelha a extensão SDC STU4 'sdc-questionnaire-definitionExtract'
    (Questionnaire raiz ou Questionnaire.item) — o scoper NORMATIVO de
    fronteira de instância de recurso (Fase 2.4), no lugar da convenção
    proprietária "grupo com item.definition" usada até a Fase 2.3.

    'structure_definition_url' vem da sub-extensão 'definition' (1..1,
    obrigatória) — que a IG define como um canonical PURO (resource/profile
    canonical URL, opcionalmente versionado com '|versão'), DIFERENTE do
    formato '<canonical>#<Type>.<path>' de item.definition (que embute o
    ElementDefinition.id de destino). Por isso NÃO reaproveita
    definition_parser.parse_definition (que exige '#') — ver
    parse_definition_extract. Como o canonical puro não embute o resourceType,
    'resource_type' começa None (o parser é uma função pura, sem I/O) e só é
    preenchido depois por PlanService, ao resolver a própria StructureDefinition
    (via structure_definition_resolver.root_resource_type) — None permanente
    significa "SD não resolvida" (degradação graciosa, mesmo espírito de
    ExtractionPath.verified=False).

    As demais sub-extensões (fullUrl/ifNoneMatch/ifModifiedSince/ifMatch/
    ifNoneExist) são expressões FHIRPath: capturadas como texto, NÃO avaliadas
    nesta versão (exigiriam um motor FHIRPath, que este projeto não tem) —
    cada uma presente é listada em unsupported_features, para não ser
    silenciosamente ignorada. O SDC STU4 permite MÚLTIPLAS ocorrências desta
    extensão no mesmo escopo (perfis distintos coexistindo) — este subset só
    estabelece a fronteira a partir da primeira ocorrência; quando há mais de
    uma, 'multiple-definitionExtract' também é adicionado a
    unsupported_features (nunca ignorado silenciosamente — ver
    parse_definition_extract).
    """
    structure_definition_url: str
    resource_type: Optional[str] = None
    full_url_expression: Optional[str] = None
    if_none_match_expression: Optional[str] = None
    if_modified_since_expression: Optional[str] = None
    if_match_expression: Optional[str] = None
    if_none_exist_expression: Optional[str] = None
    unsupported_features: List[str] = Field(default_factory=list)


class GroupExtractValue(BaseModel):
    """
    PROTOCOL_AMENDMENT_002.md (Gap A) — subset MÍNIMO e explícito, inspirado
    na extensão SDC STU4 'sdc-questionnaire-definitionExtractValue' (não uma
    implementação dela: não há motor FHIRPath neste projeto). Reconhecida no
    MESMO item que estabelece um escopo real de sdc-questionnaire-
    definitionExtract — não escaneada recursivamente em itens descendentes
    nesta versão. Copia um valor CONTEXTUAL (nunca vindo de uma resposta do
    paciente — ex.: 'quem é o subject' não é uma pergunta sensata numa
    entrevista sobre a própria pessoa) para um elemento do recurso extraído,
    uma vez por INSTÂNCIA do escopo — a mesma repetição de grupo que produz
    MedicationStatement[0]/[1]/... aplica o mesmo valor contextual a cada um.

    Duas responsabilidades normativamente distintas, nunca fundidas numa só
    string: 'target' é o DESTINO — a sub-extensão 'definition', no MESMO
    formato '<StructureDefinition-canonical>#<Type>.<path>' de item.definition,
    resolvido/verificado pela MESMA máquina (structure_definition_resolver) —
    PlanService valida que o canonical de 'target' casa com o canonical que
    o escopo sdc-questionnaire-definitionExtract já estabeleceu (mesma regra
    normativa já aplicada a item.definition dentro de um escopo real) e que o
    tipo resolvido do elemento alvo é compatível com o que 'expression'
    produz — ambos ValueError (Questionnaire não conformante), nunca uma
    degradação silenciosa. 'expression' é a ORIGEM — validada contra um
    vocabulário fechado, muito pequeno (ver SUPPORTED_EXTRACT_VALUE_EXPRESSIONS
    em definition_parser.py) — hoje só '%resource.subject'. Uma expressão
    fora desse vocabulário NUNCA é ignorada silenciosamente: supported=False
    propaga para sdc_unsupported_features do escopo (mesmo gate 'strict' já
    existente para as demais sub-extensões de expressão não avaliadas).
    """
    group_path: List[str] = Field(default_factory=list)
    target: ExtractionPath  # destino — mesmo mecanismo/verificação de item.definition
    expression: Optional[str] = None
    supported: bool = False


class SlotSpec(BaseModel):
    slot_id: str
    fhir_path: str
    type: SlotType
    min: int = 0
    max: int | Literal["*"] = 1
    required: bool = False
    value_set_url: Optional[str] = None
    regex: Optional[str] = None
    examples: List[str] = Field(default_factory=list)
    prompt_template: Optional[str] = None
    label: Optional[str] = None

    # --- enriquecimento fiel ao Questionnaire (fundação MDE) ---
    repeats: bool = False
    answer_options: List[AnswerOption] = Field(default_factory=list)
    # Proveniência de answer_options quando veio de answerValueSet (Fase 2.3):
    # 'terminology-server-$expand' | 'terminology-server-$expand-inline' |
    # 'local-fallback' | None (answerOption inline, ou nada resolvido).
    answer_options_source: Optional[str] = None
    max_length: Optional[int] = None
    initial: Optional[Any] = None
    definition: Optional[str] = None
    extraction_path: Optional[ExtractionPath] = None
    group_path: List[str] = Field(default_factory=list)
    # Prefixo de group_path até (e incluindo) o grupo ancestral mais próximo que
    # define seu próprio 'definition' — marca uma fronteira de instância de
    # recurso (ex.: cada repetição de um grupo "vital-sign" vira uma Observation
    # separada). Lista vazia = sem fronteira de grupo (uma única instância do
    # resourceType, comportamento padrão/legado). Simplificação pragmática no
    # lugar da extensão SDC sdc-questionnaire-itemExtractionContext/
    # definitionExtract — documentada como tal, não uma implementação da
    # extensão oficial.
    extraction_group_path: List[str] = Field(default_factory=list)
    # StructureDefinition canônica declarada pelo grupo ancestral que marca a
    # fronteira de instância (extraction_group_path), quando resolvida com
    # sucesso — é o "profile alvo" pertencente à PRÓPRIA instância de
    # extração (não inferido de resourceType nem por consenso entre slots
    # folha). None quando não há grupo com definition resolvida (ex.:
    # recursos sem fronteira de grupo, como o Patient nos fixtures atuais).
    group_target_profile: Optional[str] = None
    # PROTOCOL_AMENDMENT_003.md: True quando o grupo que estabelece
    # extraction_group_path para este slot tem, ele mesmo, repeats=true no
    # Questionnaire — ou seja, quando este slot pertence a um grupo do qual
    # pode existir MAIS DE UMA ocorrência numa QuestionnaireResponse (ex.:
    # 'medications' em Q3). Puramente estático/compile-time (PlanService não
    # sabe quantas ocorrências existirão numa sessão real — só que ESSE
    # grupo é o tipo que pode repetir). QuestionnaireResponseBuilder usa isto
    # para saber quais slots ler de SessionState.filled[group_key] (lista de
    # ocorrências) em vez de SessionState.filled[slot_id] (valor único).
    group_repeats: bool = False
    enable_when: List[EnableWhenCondition] = Field(default_factory=list)
    enable_behavior: Literal["any", "all"] = "any"
    format_hint: Optional[FormatHint] = None

    # Fase 2.4: qual mecanismo estabeleceu a fronteira de instância deste
    # slot. 'legacy-definition-guided' (default) preserva o comportamento
    # anterior à Fase 2.4 — nenhum fixture pré-existente usa a extensão SDC
    # real, então todos continuam caindo aqui sem mudança de comportamento.
    extraction_semantics: Literal["sdc-definition-extract", "legacy-definition-guided"] = "legacy-definition-guided"
    # Herdado do SdcDefinitionExtract do escopo (quando extraction_semantics
    # é 'sdc-definition-extract') — sub-extensões de expressão presentes mas
    # não executadas (ver SdcDefinitionExtract). Modo strict rejeita se não vazio.
    sdc_unsupported_features: List[str] = Field(default_factory=list)


class InterviewPlan(BaseModel):
    profile_url: str
    slots: List[SlotSpec] = Field(default_factory=list)
    # definitionExtract declarado no PRÓPRIO Questionnaire (não num item) —
    # por regra SDC, o recurso correspondente é SEMPRE extraído, mesmo que a
    # QuestionnaireResponse não tenha nenhuma resposta associada a ele.
    root_extraction: Optional[SdcDefinitionExtract] = None
    # PROTOCOL_AMENDMENT_002.md (Gap A) — valores contextuais (não vindos de
    # resposta) a copiar para cada instância extraída de um escopo. Ver
    # GroupExtractValue.
    group_extract_values: List[GroupExtractValue] = Field(default_factory=list)


class SlotAnswer(BaseModel):
    slot_id: str
    value: Any
    normalized: Any = None
    confidence: float = 0.0
    needs_clarification: bool = False
    warnings: List[str] = Field(default_factory=list)


class SessionState(BaseModel):
    session_id: str
    profile_url: str
    filled: Dict[str, Any] = Field(default_factory=dict)
    pending: List[str] = Field(default_factory=list)
    history: List[Dict[str, str]] = Field(default_factory=list)
