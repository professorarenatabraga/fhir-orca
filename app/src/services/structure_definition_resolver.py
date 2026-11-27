# app/src/services/structure_definition_resolver.py
"""
Módulo puro (sem I/O) que resolve um caminho no estilo item.definition
(ex.: ["birthDate"] a partir de resourceType "Patient") contra os
ElementDefinition reais de um StructureDefinition (snapshot.element[]),
em vez de tratar o path como uma string livre.

Escopo desta versão (documentado, não escondido):
  - Resolve até o elemento diretamente alcançável no snapshot do
    resourceType/BackboneElement atual. Ao encontrar um elemento de tipo
    complexo "opaco" (não é BackboneElement/Element — ex.: Quantity, HumanName)
    OU um segmento extension(...), segmentos SEGUINTES não são verificados
    (ficam em `unverified_suffix`) — EXCETO quando o datatype opaco tem sua
    própria StructureDefinition vendorizada disponível (PROTOCOL_AMENDMENT_002.md
    — hoje só Dosage e CodeableConcept), caso em que a resolução CONTINUA
    dentro do snapshot desse datatype (possivelmente atravessando mais de um
    — ex.: MedicationStatement.dosage -> Dosage.doseAndRate -> Dosage's own
    dose[x] choice), acumulando `repeating_segments` (nomes de segmento cujo
    ElementDefinition.max é '*' ou >1, em QUALQUER snapshot atravessado) — é
    isso que ExtractionService usa para decidir onde envolver listas, no
    lugar de uma lista de nomes de campo hardcoded. Não há resolução dentro
    de extensões customizadas nesta versão.
  - Sem suporte a slicing (element.id com ":sliceName").
  - Only valida contra o que o pipeline consegue de fato serializar hoje
    (fhir_value_codec.wrap_value_x / ExtractionService._materialize_value):
    escolhas polimórficas complexas além de Coding/CodeableConcept são
    sinalizadas como "permitido pelo FHIR mas não serializável ainda por
    este pipeline" — uma mensagem distinta de "Questionnaire inválido".
"""
import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

from src.services.definition_parser import EXTENSION_SEGMENT_RE

logger = logging.getLogger(__name__)

FHIR_PRIMITIVE_TYPE_CODES: Set[str] = {
    "base64Binary", "boolean", "canonical", "code", "date", "dateTime", "decimal",
    "id", "instant", "integer", "markdown", "oid", "positiveInt", "string", "time",
    "unsignedInt", "uri", "url", "uuid", "xhtml",
}

# FHIR type code -> SlotSpec.type (nosso vocabulário) compatíveis para um
# elemento terminal PRIMITIVO direto (não polimórfico).
PRIMITIVE_TYPE_COMPAT: Dict[str, Set[str]] = {
    "string": {"string", "text", "choice", "open-choice"},
    "markdown": {"string", "text"},
    "code": {"string", "choice", "open-choice"},
    "id": {"string"},
    "uri": {"url", "string"}, "url": {"url", "string"}, "canonical": {"url", "string"},
    "date": {"date"},
    "dateTime": {"dateTime"}, "instant": {"dateTime"},
    "time": {"time"},
    "boolean": {"boolean"},
    "integer": {"integer"}, "positiveInt": {"integer"}, "unsignedInt": {"integer"},
    "decimal": {"decimal"},
}

# Sufixo capitalizado (como apareceria em "value<Sufixo>") -> type code real do
# FHIR (como aparece em ElementDefinition.type[].code).
FHIR_CHOICE_SUFFIX_TO_CODE: Dict[str, str] = {
    "Base64Binary": "base64Binary", "Boolean": "boolean", "Canonical": "canonical",
    "Code": "code", "Date": "date", "DateTime": "dateTime", "Decimal": "decimal",
    "Id": "id", "Instant": "instant", "Integer": "integer", "Markdown": "markdown",
    "Oid": "oid", "PositiveInt": "positiveInt", "String": "string", "Time": "time",
    "UnsignedInt": "unsignedInt", "Uri": "uri", "Url": "url", "Uuid": "uuid",
    "Quantity": "Quantity", "CodeableConcept": "CodeableConcept", "Coding": "Coding",
    "Period": "Period", "Range": "Range", "Ratio": "Ratio", "SampledData": "SampledData",
    "Reference": "Reference", "Identifier": "Identifier", "Attachment": "Attachment",
    "HumanName": "HumanName", "Address": "Address", "ContactPoint": "ContactPoint",
    "Money": "Money", "Annotation": "Annotation", "Signature": "Signature",
    "Timing": "Timing", "Dosage": "Dosage", "Meta": "Meta", "Age": "Age",
    "Distance": "Distance", "Duration": "Duration", "Count": "Count",
}

# slot.type (nosso vocabulário) -> conjunto de type codes FHIR plausíveis
# quando o item.definition usa 'value[x]' literal (tipo concreto a escolher
# com base no tipo do slot, não escrito explicitamente no path).
SLOT_TYPE_TO_LIKELY_CODES: Dict[str, Set[str]] = {
    "string": {"string"}, "text": {"string", "markdown"}, "boolean": {"boolean"},
    "decimal": {"decimal"}, "integer": {"integer"}, "date": {"date"},
    "dateTime": {"dateTime"}, "time": {"time"}, "url": {"uri", "url", "canonical"},
    "choice": {"Coding", "CodeableConcept", "code", "string"},
    "open-choice": {"Coding", "CodeableConcept", "code", "string"},
}

# Tipos complexos escolhíveis via value[x]/medication[x]/etc. que este
# pipeline sabe materializar corretamente (ver ExtractionService._materialize_value
# — PROTOCOL_AMENDMENT_002.md: um mesmo answer 'valueCoding' vira um Coding
# cru, um objeto Coding completo, ou um CodeableConcept.coding[] de um item,
# dependendo do tipo do elemento ALVO — não descartado cedo demais).
CHOICE_COMPLEX_TYPES_SUPPORTED: Dict[str, Set[str]] = {
    "Coding": {"choice", "open-choice"},
    "CodeableConcept": {"choice", "open-choice"},
}

# Convenção FHIR: a StructureDefinition de um datatype base tem canonical
# 'http://hl7.org/fhir/StructureDefinition/<TypeCode>' — usado para decidir
# se há um datatype vendorizado (fhir_r4_core/) disponível para continuar a
# resolução através de um elemento de tipo complexo "opaco".
def _base_type_canonical(type_code: str) -> str:
    return f"http://hl7.org/fhir/StructureDefinition/{type_code}"


@dataclass(frozen=True)
class ElementResolution:
    verified_id_chain: List[str] = field(default_factory=list)
    terminal_element: Optional[dict] = None
    is_choice: bool = False
    matched_type_code: Optional[str] = None  # None quando 'value[x]' literal não resolvido ainda
    unverified_suffix: Optional[str] = None
    error: Optional[str] = None
    # PROTOCOL_AMENDMENT_002.md (Gap B): nomes de segmento (não ids completos —
    # mesmo vocabulário que ExtractionPath._apply_path já usa) cujo
    # ElementDefinition.max é '*' ou >1, em QUALQUER snapshot atravessado
    # (resource de origem, ou um datatype complexo vendorizado atravessado no
    # meio do caminho, ex.: 'dosage' e 'doseAndRate'). Substitui a antiga
    # lista fixa _LISTish para paths verificados.
    repeating_segments: List[str] = field(default_factory=list)
    # Gap C: type code FHIR do elemento terminal efetivamente resolvido —
    # matched_type_code quando é uma escolha polimórfica, senão o primeiro
    # type code do próprio terminal_element. None quando não há elemento
    # terminal resolvido (path não verificado/SD ausente).
    resolved_type_code: Optional[str] = None


def index_snapshot_elements(sd_json: dict) -> Dict[str, dict]:
    """snapshot.element[] -> {id: ElementDefinition}. {} (+ warning) se não houver snapshot."""
    snapshot = (sd_json or {}).get("snapshot") or {}
    elements = snapshot.get("element")
    if not elements:
        logger.warning(
            "StructureDefinition '%s' não tem snapshot.element — resolução não verificará "
            "elementos dela (degradação graciosa).", (sd_json or {}).get("url"),
        )
        return {}
    return {e["id"]: e for e in elements if e.get("id")}


def root_resource_type(elements_by_id: Dict[str, dict]) -> Optional[str]:
    """
    Deriva o resourceType BASE a partir do snapshot já indexado: por convenção
    FHIR, o elemento raiz (snapshot.element[0]) tem id == StructureDefinition.type
    — o tipo base, mesmo para profiles cujo name/url é outro (ex.: um profile
    'MyObservation' ainda tem elemento raiz de id 'Observation') — e é o único
    id sem '.' nem ':' (slice) no snapshot inteiro.

    Existe para 'sdc-questionnaire-definitionExtract' (Fase 2.4): ao contrário
    de item.definition (que embute '<Type>' explicitamente no formato
    '<canonical>#<Type>.<path>'), a sub-extensão 'definition' desse extension é
    um canonical PURO — o resourceType só pode vir de resolver a própria SD.
    Retorna None (ambíguo/vazio) sem logar; quem chama decide como degradar.
    """
    candidates = [eid for eid in elements_by_id if "." not in eid and ":" not in eid]
    return candidates[0] if len(candidates) == 1 else None


def _type_codes(element: dict) -> List[str]:
    return [t.get("code") for t in (element.get("type") or []) if isinstance(t, dict)]


# Type codes que NUNCA correspondem a uma StructureDefinition de datatype
# complexo vendorizável do jeito simples (canonical = base URL + nome) —
# primitivos (já resolvidos via FHIR_PRIMITIVE_TYPE_CODES), System types do
# FHIRPath (id de elementos primitivos), e os três que este pipeline trata
# de outro jeito (BackboneElement/Element navegam no MESMO snapshot;
# Extension e Reference têm semântica própria, fora de escopo aqui).
_NOT_HOPPABLE_TYPE_CODES: Set[str] = FHIR_PRIMITIVE_TYPE_CODES | {"BackboneElement", "Element", "Extension", "Reference"}


def referenced_complex_type_codes(elements_by_id: Dict[str, dict]) -> Set[str]:
    """
    PROTOCOL_AMENDMENT_002.md (Gap B): varre TODOS os elementos de um
    snapshot já resolvido e devolve os type codes complexos (candidatos a
    datatype com StructureDefinition própria — ex.: 'Dosage',
    'CodeableConcept') que resolve_element_path pode precisar atravessar.
    Função pura, sem I/O — quem chama (PlanService) decide se/como buscar
    cada candidato; um candidato sem StructureDefinition vendorizada/
    registrada simplesmente não entra no pool, e a resolução degrada
    graciosamente para unverified_suffix nesse ponto, exatamente como antes
    deste amendment. Não é uma lista fixa de datatypes — é inteiramente
    dirigida pelo que os SDs já resolvidos de fato declaram.
    """
    codes: Set[str] = set()
    for element in elements_by_id.values():
        for code in _type_codes(element):
            if code and code not in _NOT_HOPPABLE_TYPE_CODES and not code.startswith("http://"):
                codes.add(code)
    return codes


def _navigable_within_same_snapshot(element: Optional[dict]) -> bool:
    """True quando os filhos deste elemento DEVEM aparecer no mesmo snapshot
    (raiz do recurso, ou um BackboneElement/Element aninhado) — nesse caso, um
    segmento sem correspondência é um erro real (typo/elemento inventado), não
    apenas um limite de resolução."""
    if element is None:
        return True
    codes = _type_codes(element)
    if not codes:
        # elemento raiz do próprio resourceType não tem 'type' (é o recurso
        # inteiro, não um campo) — seus filhos diretos estão neste snapshot.
        return True
    return any(c in ("BackboneElement", "Element") for c in codes)


def _match_choice_segment(
    elements_by_id: Dict[str, dict], current_prefix: str, seg: str
) -> Optional[Tuple[dict, Optional[str]]]:
    """Tenta casar 'seg' contra um elemento polimórfico '<current_prefix>.<base>[x]'.
    Retorna (element, matched_type_code) — matched_type_code é None quando o
    segmento é o literal 'value[x]' (tipo concreto a resolver depois via slot.type)."""
    if seg.endswith("[x]"):
        choice_id = f"{current_prefix}.{seg}"
        element = elements_by_id.get(choice_id)
        if element is not None:
            return element, None
        return None

    for elem_id, element in elements_by_id.items():
        if not elem_id.startswith(current_prefix + ".") or not elem_id.endswith("[x]"):
            continue
        base = elem_id[len(current_prefix) + 1: -3]
        if not seg.startswith(base) or seg == base:
            continue
        suffix = seg[len(base):]
        type_code = FHIR_CHOICE_SUFFIX_TO_CODE.get(suffix)
        if type_code:
            # Casa como TENTATIVA de escolha polimórfica mesmo que type_code não
            # esteja entre os permitidos por este elemento — é exatamente esse
            # caso (ex.: 'valueDecimal' num elemento que só aceita Quantity/...)
            # que deve virar um erro informativo em check_type_compatibility,
            # não um "elemento não existe" genérico aqui.
            return element, type_code
    return None


def _terminal_type_code(element: Optional[dict]) -> Optional[str]:
    if element is None:
        return None
    codes = _type_codes(element)
    return codes[0] if codes else None


def _is_repeating(element: dict) -> bool:
    max_raw = element.get("max")
    if max_raw == "*":
        return True
    try:
        return int(max_raw) > 1
    except (TypeError, ValueError):
        return False


def resolve_element_path(
    resolved_structure_defs: Dict[str, Tuple[Dict[str, dict], str]],
    structure_definition_url: str,
    resource_type: str,
    path_parts: List[str],
) -> ElementResolution:
    """Caminha path_parts (sem o segmento de resourceType inicial) a partir de
    resource_type, resolvendo contra o snapshot de structure_definition_url em
    resolved_structure_defs. Não lança — devolve um resultado estruturado;
    quem decide rejeitar é o chamador (PlanService).

    PROTOCOL_AMENDMENT_002.md (Gap B): ao encontrar um elemento de tipo
    complexo "opaco" (não BackboneElement/Element) com type code T, se
    'http://hl7.org/fhir/StructureDefinition/T' também estiver em
    resolved_structure_defs (datatype vendorizado — hoje só Dosage e
    CodeableConcept), a resolução HOP para o snapshot desse datatype e
    continua consumindo os segmentos restantes a partir dele (podendo
    encadear mais de um hop). Só cai em unverified_suffix quando o datatype
    não está vendorizado — mesma degradação graciosa de antes, agora só mais
    tarde no caminho."""
    elements_by_id = resolved_structure_defs[structure_definition_url][0]
    current_prefix = resource_type
    current_element = elements_by_id.get(resource_type)
    verified_chain = [resource_type]
    repeating_segments: List[str] = []

    i = 0
    while i < len(path_parts):
        raw_seg = path_parts[i]
        seg = raw_seg.strip()
        remaining = path_parts[i + 1:]

        m = EXTENSION_SEGMENT_RE.match(seg)
        if m:
            ext_id = f"{current_prefix}.extension"
            element = elements_by_id.get(ext_id)
            if element is None:
                return ElementResolution(error=(
                    f"elemento '{ext_id}' não existe no StructureDefinition de '{resource_type}'"
                ))
            return ElementResolution(
                verified_id_chain=verified_chain + [ext_id], terminal_element=element,
                unverified_suffix=".".join(remaining) or None, repeating_segments=repeating_segments,
            )

        direct_id = f"{current_prefix}.{seg}"
        if direct_id in elements_by_id:
            current_element = elements_by_id[direct_id]
            current_prefix = direct_id
            verified_chain.append(direct_id)
            if _is_repeating(current_element):
                repeating_segments.append(seg)
            i += 1
            continue

        choice_match = _match_choice_segment(elements_by_id, current_prefix, seg)
        if choice_match is not None:
            element, matched_type_code = choice_match
            return ElementResolution(
                verified_id_chain=verified_chain + [element["id"]], terminal_element=element,
                is_choice=True, matched_type_code=matched_type_code,
                unverified_suffix=".".join(remaining) or None,
                repeating_segments=repeating_segments, resolved_type_code=matched_type_code,
            )

        # Dead-end no snapshot atual: tenta HOP para o datatype do elemento
        # corrente, se ele for vendorizado — nunca consome 'seg' nessa
        # tentativa (só recomeça a mesma iteração contra o snapshot novo).
        hop_type_codes = _type_codes(current_element) if current_element is not None else []
        if len(hop_type_codes) == 1:
            hop_canonical = _base_type_canonical(hop_type_codes[0])
            hop_sd = resolved_structure_defs.get(hop_canonical)
            if hop_sd is not None:
                elements_by_id = hop_sd[0]
                current_prefix = hop_type_codes[0]
                current_element = elements_by_id.get(current_prefix)
                continue  # mesmo i, tenta 'seg' de novo contra o datatype

        if _navigable_within_same_snapshot(current_element):
            return ElementResolution(error=(
                f"elemento '{direct_id}' não existe no StructureDefinition de '{resource_type}' "
                f"('{current_prefix}' foi verificado, mas não tem filho '{seg}')"
            ))
        return ElementResolution(
            verified_id_chain=verified_chain, terminal_element=current_element,
            unverified_suffix=".".join([seg] + remaining), repeating_segments=repeating_segments,
            resolved_type_code=_terminal_type_code(current_element),
        )

    return ElementResolution(
        verified_id_chain=verified_chain, terminal_element=current_element,
        repeating_segments=repeating_segments, resolved_type_code=_terminal_type_code(current_element),
    )


def check_type_compatibility(
    slot_type: str, resolution: ElementResolution
) -> Optional[str]:
    """None = compatível. Caso contrário, mensagem de erro explicando por quê."""
    if resolution.error:
        return resolution.error
    if resolution.terminal_element is None:
        return None  # nada a checar (ex.: path vazio, aponta pro próprio resourceType)

    if resolution.is_choice:
        allowed_codes = _type_codes(resolution.terminal_element)
        if resolution.matched_type_code is not None:
            if resolution.matched_type_code not in allowed_codes:
                return (
                    f"'{resolution.terminal_element['id']}' não aceita o tipo "
                    f"'{resolution.matched_type_code}' — tipos permitidos pelo FHIR: "
                    f"{sorted(allowed_codes)}."
                )
            matched = resolution.matched_type_code
        else:
            candidates = SLOT_TYPE_TO_LIKELY_CODES.get(slot_type, set()) & set(allowed_codes)
            if not candidates:
                return (
                    f"nenhum tipo permitido em '{resolution.terminal_element['id']}' "
                    f"({sorted(allowed_codes)}) é compatível com slot.type='{slot_type}'."
                )
            matched = sorted(candidates)[0]

        if resolution.unverified_suffix:
            # há subcaminho dentro do tipo complexo escolhido (ex.: valueQuantity.value)
            # — a navegação genérica de _apply_path cobre isso; não há mais o que checar.
            return None
        if matched[0].isupper():
            if matched not in CHOICE_COMPLEX_TYPES_SUPPORTED:
                return (
                    f"tipo '{matched}' é permitido pelo FHIR em '{resolution.terminal_element['id']}' "
                    f"mas ainda não é serializado diretamente por este pipeline sem subcaminho "
                    f"(fhir_value_codec.wrap_value_x só produz valueCoding para choice/open-choice hoje)."
                )
            if slot_type not in CHOICE_COMPLEX_TYPES_SUPPORTED[matched]:
                return f"slot.type='{slot_type}' incompatível com o tipo complexo resolvido '{matched}'."
            return None
        if slot_type not in PRIMITIVE_TYPE_COMPAT.get(matched, set()):
            return (
                f"slot.type='{slot_type}' incompatível com o tipo primitivo resolvido "
                f"'{matched}' em '{resolution.terminal_element['id']}'."
            )
        return None

    if resolution.unverified_suffix:
        return None  # fora do alcance de verificação (datatype complexo/extension)

    codes = _type_codes(resolution.terminal_element)
    if "Extension" in codes:
        # item.definition termina exatamente em extension('...'), sem sufixo
        # valueX (ex.: "Patient.extension('url')") — padrão válido: _apply_path
        # escreve wrap_value_x(slot_type, ...) mesclado no holder da extensão
        # (que já tem 'url'), o que é uma Extension bem formada para QUALQUER
        # slot_type. Extension.value[x] aceita virtualmente qualquer datatype
        # do FHIR, e validar isso a fundo exigiria buscar o StructureDefinition
        # do próprio tipo Extension (fora de escopo — ver docstring do módulo).
        return None

    primitive_codes = [c for c in codes if c in FHIR_PRIMITIVE_TYPE_CODES]
    if primitive_codes:
        if slot_type not in PRIMITIVE_TYPE_COMPAT.get(primitive_codes[0], set()):
            return (
                f"slot.type='{slot_type}' incompatível com o elemento primitivo "
                f"'{resolution.terminal_element['id']}' (tipo FHIR '{primitive_codes[0]}')."
            )
        return None

    return (
        f"elemento terminal '{resolution.terminal_element['id']}' é de tipo complexo ({codes}); "
        f"aponte para um subcaminho dentro dele (ex.: .value, .text) em vez de um valor escalar direto."
    )


def check_cardinality(
    slot_type: str, required: bool, repeats: bool, resolution: ElementResolution
) -> Tuple[List[str], List[str]]:
    """(erros, warnings). Erro rígido só quando repeats=True colide com max do
    elemento; min>=1 sem slot required vira warning (não bloqueia)."""
    errors: List[str] = []
    warnings: List[str] = []
    element = resolution.terminal_element
    if resolution.error or element is None:
        return errors, warnings

    max_raw = element.get("max")
    if repeats and max_raw not in (None, "*"):
        try:
            max_n = int(max_raw)
        except (TypeError, ValueError):
            max_n = None
        if max_n is not None and max_n <= 1:
            errors.append(
                f"repeats=True, mas '{element.get('id')}' permite no máximo {max_raw} ocorrência(s)."
            )

    min_raw = element.get("min")
    if isinstance(min_raw, int) and min_raw >= 1 and not required:
        warnings.append(
            f"elemento '{element.get('id')}' é obrigatório no FHIR (min={min_raw}), mas o item do "
            f"Questionnaire não está marcado 'required'."
        )

    return errors, warnings
