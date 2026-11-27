# app/src/services/definition_parser.py
"""
Módulo puro (sem I/O) para interpretar caminhos no estilo FHIRPath usados em
Questionnaire.item.definition, no formato usado pela extração "definition-guided"
deste projeto (inspirada na Definition-based Extraction do SDC, mas não uma
implementação da extensão oficial 'sdc-questionnaire-definitionExtract' — ver
extraction_service.py para a ressalva completa):

    "<StructureDefinition-canonical-url>#<Type>.<path...>"

Ex.: "http://hl7.org/fhir/StructureDefinition/Patient#Patient.birthDate"
     "http://hl7.org/fhir/StructureDefinition/Patient#Patient.extension('http://acme.org/risk').valueDecimal"

Também é usado para tokenizar o 'fhir_path' legado (linkId-como-path) do
ExtractionService, já que o mesmo problema de tokenização (URLs com pontos
dentro de extension(...)) se aplica a ambos.
"""
import logging
import re
from typing import List, Optional

from src.models.interview import ExtractionPath, GroupExtractValue, SdcDefinitionExtract
from src.services.fhir_value_codec import unwrap_value_x

logger = logging.getLogger(__name__)

# SDC STU4 — extensão normativa que estabelece a fronteira de instância de um
# recurso (Fase 2.4), no lugar da convenção proprietária "grupo com
# item.definition" usada nas Fases 2.1-2.3.
SDC_DEFINITION_EXTRACT_URL = "http://hl7.org/fhir/uv/sdc/StructureDefinition/sdc-questionnaire-definitionExtract"

# PROTOCOL_AMENDMENT_002.md (Gap A) — extensão SDC STU4 irmã de
# sdc-questionnaire-definitionExtract, usada para valores CONTEXTUAIS (não
# vindos de resposta) dentro de um escopo de extração. Subset mínimo — ver
# GroupExtractValue e _SUPPORTED_EXTRACT_VALUE_EXPRESSIONS.
SDC_DEFINITION_EXTRACT_VALUE_URL = "http://hl7.org/fhir/uv/sdc/StructureDefinition/sdc-questionnaire-definitionExtractValue"

# Vocabulário FECHADO de expressões suportadas (não há motor FHIRPath neste
# projeto) — cada uma mapeada para como obtê-la a partir da
# QuestionnaireResponse em tempo de extração (ver ExtractionService). Uma
# expressão fora daqui nunca é ignorada silenciosamente — vira
# 'unsupported' e propaga para sdc_unsupported_features do escopo.
SUPPORTED_EXTRACT_VALUE_EXPRESSIONS = {"%resource.subject"}

# Tipo FHIR que cada expressão suportada produz — PlanService usa isto para
# rejeitar (Questionnaire não conformante) uma expressão suportada apontada
# para um elemento alvo de tipo incompatível (ex.: '%resource.subject',
# Reference, apontado para um elemento 'code').
EXPRESSION_PRODUCES_TYPE = {"%resource.subject": "Reference"}

# Sub-extensões de expressão FHIRPath (todas 0..1, string) — capturadas como
# texto, não avaliadas nesta versão (sem motor FHIRPath no projeto). Mapeia
# nome da sub-extensão -> nome do campo em SdcDefinitionExtract.
_SDC_EXPRESSION_SUBEXTENSIONS = {
    "fullUrl": "full_url_expression",
    "ifNoneMatch": "if_none_match_expression",
    "ifModifiedSince": "if_modified_since_expression",
    "ifMatch": "if_match_expression",
    "ifNoneExist": "if_none_exist_expression",
}

# Aceita tanto a convenção já usada no repo — extension(url="...") — quanto a
# convenção FHIRPath padrão (posicional, sem 'url=') — extension('...') / extension("...").
EXTENSION_SEGMENT_RE = re.compile(
    r'^extension\s*\(\s*(?:url\s*=\s*)?["\']([^"\']+)["\']\s*\)$', re.I
)


def split_fhirpath_segments(path: str) -> List[str]:
    """
    Tokeniza um path por '.', respeitando profundidade de parênteses — não
    quebra dentro de extension('http://algo.com/com.pontos'), cuja URL contém
    pontos. Sem isso, qualquer segmento de extensão corromperia a tokenização.
    """
    segments: List[str] = []
    buf: List[str] = []
    depth = 0
    for ch in path or "":
        if ch == "(":
            depth += 1
            buf.append(ch)
        elif ch == ")":
            depth = max(0, depth - 1)
            buf.append(ch)
        elif ch == "." and depth == 0:
            segments.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    if buf:
        segments.append("".join(buf))
    return [s for s in segments if s != ""]


def parse_definition(definition: Optional[str]) -> Optional[ExtractionPath]:
    """
    Parseia 'item.definition' no formato '<StructureDefinition-url>#<Type>.<path>'.
    Retorna None (+ log de warning) se a string não tiver '#' ou se o fragmento
    após '#' estiver vazio.
    """
    if not definition or "#" not in definition:
        if definition:
            logger.warning(
                "item.definition '%s' sem '#<Type>.<path>' — não é um alvo de "
                "extração válido (SDC Definition-based Extraction).", definition
            )
        return None

    sd_url, _, fragment = definition.partition("#")
    fragment = fragment.strip()
    if not fragment:
        logger.warning("item.definition '%s' tem fragmento vazio após '#'.", definition)
        return None

    segments = split_fhirpath_segments(fragment)
    if not segments:
        logger.warning("item.definition '%s' não pôde ser tokenizado.", definition)
        return None

    resource_type = segments[0].strip()
    return ExtractionPath(
        structure_definition_url=sd_url.strip(),
        resource_type=resource_type,
        path=fragment,
    )


def _parse_definition_extract_canonical(value: Optional[str]) -> Optional[str]:
    """
    Parseia a sub-extensão 'definition' de sdc-questionnaire-definitionExtract.
    Ao contrário de item.definition, aqui a IG define o valor como um canonical
    PURO — resource/profile canonical URL, opcionalmente versionado com
    '|versão' — SEM o sufixo '#<Type>.<path>' que item.definition usa (esse
    sufixo é o que localiza um ElementDefinition dentro do snapshot; aqui o
    alvo é a StructureDefinition inteira, não um elemento dela). Por isso NÃO
    reaproveita parse_definition. Retorna None (+ warning) se vazio, ou se
    vier com '#' — sinal de confusão entre os dois formatos, não uma
    degradação silenciosa.
    """
    if not value:
        return None
    if "#" in value:
        logger.warning(
            "sdc-questionnaire-definitionExtract.definition '%s' contém '#' — esse valor "
            "é um canonical PURO (resource/profile canonical URL), não o formato "
            "'<canonical>#<Type>.<path>' usado em item.definition; ignorando.", value,
        )
        return None
    return value.strip() or None


def parse_definition_extract(extensions: Optional[List[dict]]) -> Optional[SdcDefinitionExtract]:
    """
    Procura a extensão 'sdc-questionnaire-definitionExtract' em extensions[]
    (extension[] de um Questionnaire raiz OU de um Questionnaire.item — mesma
    extensão, dois contextos válidos por spec). Retorna None se ausente, ou se
    a sub-extensão 'definition' (obrigatória, 1..1) estiver ausente/malformada
    — mesma filosofia de degradação de parse_definition.

    'resource_type' NÃO é preenchido aqui (fica None) — o canonical puro da
    sub-extensão 'definition' não embute o tipo do recurso (diferente de
    item.definition); só pode vir de resolver a própria StructureDefinition,
    responsabilidade de PlanService (I/O), não deste parser puro.

    As sub-extensões de expressão FHIRPath (fullUrl/ifNoneMatch/
    ifModifiedSince/ifMatch/ifNoneExist) são capturadas como texto quando
    presentes e listadas em unsupported_features — parseadas, não avaliadas
    (sem motor FHIRPath no projeto nesta fase).

    O SDC STU4 permite MÚLTIPLAS ocorrências desta extensão no mesmo escopo
    (perfis distintos coexistindo, cada um com 'definition' única dentro do
    escopo em que é introduzida). Este subset só estabelece a fronteira a
    partir da PRIMEIRA ocorrência válida; quando há mais de uma, a ambiguidade
    NUNCA é ignorada silenciosamente — 'multiple-definitionExtract' é
    adicionado a unsupported_features, o que já basta para o modo strict
    rejeitar via o mesmo gate das demais features não suportadas.
    """
    matches = [e for e in (extensions or []) if e.get("url") == SDC_DEFINITION_EXTRACT_URL]
    if not matches:
        return None

    unsupported: List[str] = []
    if len(matches) > 1:
        logger.warning(
            "%d ocorrências de sdc-questionnaire-definitionExtract no mesmo escopo — SDC STU4 "
            "permite múltiplas (perfis distintos coexistindo), mas este subset só estabelece a "
            "fronteira a partir da primeira; sinalizando como feature não suportada.",
            len(matches),
        )
        unsupported.append("multiple-definitionExtract")

    ext = matches[0]
    canonical: Optional[str] = None
    field_kwargs: dict = {}

    for sub in ext.get("extension") or []:
        name = sub.get("url")
        if name == "definition":
            canonical = _parse_definition_extract_canonical(unwrap_value_x(sub, prefix="value"))
        elif name in _SDC_EXPRESSION_SUBEXTENSIONS:
            value = unwrap_value_x(sub, prefix="value")
            if value:
                field_kwargs[_SDC_EXPRESSION_SUBEXTENSIONS[name]] = value
                unsupported.append(name)

    if not canonical:
        logger.warning(
            "Extensão sdc-questionnaire-definitionExtract sem sub-extensão 'definition' "
            "(obrigatória, 1..1) válida — ignorando."
        )
        return None

    return SdcDefinitionExtract(
        structure_definition_url=canonical, unsupported_features=unsupported, **field_kwargs,
    )


def parse_definition_extract_values(extensions: Optional[List[dict]]) -> List[GroupExtractValue]:
    """
    Procura TODAS as extensões 'sdc-questionnaire-definitionExtractValue' em
    extensions[] (mesmo item que carrega sdc-questionnaire-definitionExtract
    — ver módulo). Cada ocorrência exige as sub-extensões 'definition'
    (string, 1..1 — "<StructureDefinition-canonical>#<Type>.<path>", O MESMO
    formato de item.definition — reaproveita parse_definition, não uma
    string solta) e 'expression' (Expression, 1..1, sub-extensão
    'expression' com o texto FHIRPath) — ocorrência sem as duas, ou cujo
    'definition' não parseia, é ignorada com warning (mesma filosofia de
    degradação de parse_definition_extract).

    group_path fica vazio aqui (função pura, sem contexto de hierarquia de
    grupos) — PlanService preenche via model_copy ao montar o escopo, e é
    também PlanService (não este parser puro) que resolve/verifica 'target'
    contra o StructureDefinition real e valida o casamento de canonical com
    o escopo — aqui só se parseia a sintaxe.
    """
    out: List[GroupExtractValue] = []
    for ext in extensions or []:
        if ext.get("url") != SDC_DEFINITION_EXTRACT_VALUE_URL:
            continue

        definition: Optional[str] = None
        expression: Optional[str] = None
        for sub in ext.get("extension") or []:
            name = sub.get("url")
            if name == "definition":
                definition = unwrap_value_x(sub, prefix="value")
            elif name == "expression":
                value_expression = sub.get("valueExpression") or {}
                expression = value_expression.get("expression")

        target = parse_definition(definition) if definition else None
        if target is None:
            logger.warning(
                "sdc-questionnaire-definitionExtractValue sem sub-extensão 'definition' "
                "(obrigatória, 1..1, formato '<canonical>#<Type>.<path>') válida — ignorando."
            )
            continue

        supported = expression in SUPPORTED_EXTRACT_VALUE_EXPRESSIONS
        if not supported:
            logger.warning(
                "sdc-questionnaire-definitionExtractValue com expression '%s' fora do "
                "subset suportado (%s) — sinalizando como feature não suportada, "
                "nunca ignorando em silêncio.", expression, sorted(SUPPORTED_EXTRACT_VALUE_EXPRESSIONS),
            )
        out.append(GroupExtractValue(target=target, expression=expression, supported=supported))

    return out
