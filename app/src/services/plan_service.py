# app/src/services/plan_service.py
import logging
from typing import Optional, Tuple, List, Dict, Set

from src.models.interview import (
    InterviewPlan, SlotSpec, AnswerOption, EnableWhenCondition, FormatHint, GroupExtractValue, SdcDefinitionExtract,
)
from src.services.artifacts_service import ArtifactService, flatten_valueset_concepts
from src.services.definition_parser import (
    EXPRESSION_PRODUCES_TYPE, parse_definition, parse_definition_extract, parse_definition_extract_values,
    split_fhirpath_segments,
)
from src.services.fhir_value_codec import unwrap_value_x
from src.services.structure_definition_resolver import (
    check_cardinality, check_type_compatibility, referenced_complex_type_codes, resolve_element_path,
    root_resource_type,
)
from src.services.terminology_service import TerminologyService

logger = logging.getLogger(__name__)

# Tipos de Questionnaire.item.type que este sistema processa nativamente
# (espelha o SlotType).
_SUPPORTED_ITEM_TYPES = {
    "string", "text", "boolean", "decimal", "integer",
    "date", "dateTime", "time", "url", "choice", "open-choice",
}
# Tipos reais do FHIR R4 (Questionnaire.item.type) que são reconhecidos como
# válidos mas ainda não têm suporte conversacional (UX/validação/extração
# próprias) neste sistema — distintos de um tipo desconhecido/malformado.
# 'group' e 'display' nunca chegam aqui (tratados antes: group não vira slot,
# display não é respondível).
_RECOGNIZED_UNSUPPORTED_ITEM_TYPES = {"quantity", "reference", "attachment"}


# ---------------------------------------------------------------------------
# Camada pura (sem I/O) — testável sem Mongo/ArtifactService
# ---------------------------------------------------------------------------

def map_fhir_item_type(fhir_q_type: str) -> str:
    """
    Passthrough dos tipos suportados. Para tipos reais do FHIR reconhecidos mas
    sem suporte conversacional ainda (quantity/reference/attachment), cai em
    'string' com um log distinto do caso de tipo verdadeiramente desconhecido
    — importante para não alegar "suportamos o sistema de tipos do FHIR"
    quando hoje é um subconjunto (11 dos 14 tipos que aceitam resposta).
    """
    t = (fhir_q_type or "").strip()
    if t in _SUPPORTED_ITEM_TYPES:
        return t
    if t in _RECOGNIZED_UNSUPPORTED_ITEM_TYPES:
        logger.warning(
            "Questionnaire.item.type '%s' é válido no FHIR mas ainda sem suporte "
            "conversacional neste sistema; tratando como 'string'.", t
        )
        return "string"
    logger.warning("Questionnaire.item.type '%s' desconhecido; usando 'string'.", t)
    return "string"


def infer_format_hint(
    link_id: Optional[str], regex: Optional[str], value_set_url: Optional[str]
) -> Optional[FormatHint]:
    """
    Heurísticas locais (documentos/formatos brasileiros) para popular
    SlotSpec.format_hint — centraliza o que antes estava espalhado em
    question_agent._options_hint, a partir do linkId e do answerValueSet.
    """
    lid = (link_id or "").lower()
    vs = (value_set_url or "").lower()

    if "sid/cpf" in vs or "cpf" in lid:
        return "cpf"
    if "sid/cns" in vs or "cns" in lid:
        return "cns"
    if "contact-point-system" in vs or "phone" in lid or "telefone" in lid or "celular" in lid:
        return "phone"
    if "email" in lid or "e-mail" in lid:
        return "email"
    if "cep" in lid or "postal" in lid:
        return "postalCode"
    if "latitude" in lid or "longitude" in lid:
        return "geo"
    return None


def _parse_answer_options(opts: List[dict]) -> List[AnswerOption]:
    out: List[AnswerOption] = []
    for opt in opts or []:
        if "valueCoding" in opt:
            coding = opt["valueCoding"] or {}
            out.append(AnswerOption(
                code=str(coding.get("code")),
                display=coding.get("display"),
                system=coding.get("system"),
            ))
        elif "valueString" in opt:
            out.append(AnswerOption(code=str(opt["valueString"]), display=str(opt["valueString"])))
        else:
            # valueInteger/valueDate/valueTime/valueReference/... — melhor esforço
            for k, v in opt.items():
                if k.startswith("value"):
                    out.append(AnswerOption(code=str(v), display=str(v)))
                    break
    return out


_ENABLE_WHEN_OPERATORS = {"=", "!=", "exists", ">", "<", ">=", "<="}


def _parse_enable_when(it: dict) -> Tuple[List[EnableWhenCondition], str]:
    """Retorna (condições, enable_behavior). Quando há 2+ condições, o FHIR
    exige enableBehavior explícito ('all'/'any'); aqui, na ausência dele,
    default para 'any' com warning (não rejeitamos o Questionnaire por isso —
    validação estrita de conformidade na ingestão fica para uma iteração
    futura, junto de uma pipeline de validação de artefatos mais ampla)."""
    conditions = it.get("enableWhen") or []
    out: List[EnableWhenCondition] = []
    for cond in conditions:
        question = cond.get("question")
        operator = cond.get("operator")
        if not question or operator not in _ENABLE_WHEN_OPERATORS:
            logger.warning("enableWhen com question/operator inválido/não suportado: %r", cond)
            continue
        answer = unwrap_value_x(cond, prefix="answer")
        out.append(EnableWhenCondition(question=question, operator=operator, answer=answer))

    enable_behavior = it.get("enableBehavior")
    if enable_behavior not in ("all", "any"):
        if len(out) >= 2:
            logger.warning(
                "Item '%s' tem %d condições enableWhen sem enableBehavior explícito "
                "(obrigatório no FHIR nesse caso); assumindo 'any'.", it.get("linkId"), len(out)
            )
        enable_behavior = "any"
    return out, enable_behavior


def _resolve_extraction_path(
    extraction_path, link_id: str, slot_type: str, required: bool, repeats: bool,
    resolved_structure_defs: Dict[str, Tuple[Dict[str, dict], str]],
):
    """
    Se o StructureDefinition referenciado por extraction_path foi resolvido
    (artifact store ou pacote FHIR R4 core vendorizado), valida o elemento
    (existência, compatibilidade de tipo, cardinalidade básica) via
    structure_definition_resolver e retorna uma cópia de extraction_path com
    verified/element_id/source preenchidos. Levanta ValueError em caso de
    elemento inexistente, tipo incompatível, ou conflito rígido de
    cardinalidade — Questionnaire tratado como não conformante nesses casos.

    Se a SD não foi encontrada em lugar nenhum, degrada graciosamente: loga
    warning e devolve extraction_path como veio (verified=False) — SD ausente
    não é a mesma coisa que elemento inválido dentro de uma SD resolvida.
    """
    found = resolved_structure_defs.get(extraction_path.structure_definition_url)
    if found is None:
        logger.warning(
            "Item '%s': StructureDefinition '%s' não encontrada (nem no artifact store, "
            "nem no pacote FHIR R4 core vendorizado) — extraction_path fica não verificado.",
            link_id, extraction_path.structure_definition_url,
        )
        return extraction_path

    _, source = found
    path_parts = split_fhirpath_segments(extraction_path.path)[1:]  # descarta o '<Type>' inicial
    resolution = resolve_element_path(
        resolved_structure_defs, extraction_path.structure_definition_url,
        extraction_path.resource_type, path_parts,
    )

    type_error = check_type_compatibility(slot_type, resolution)
    if type_error:
        raise ValueError(f"Item '{link_id}': {type_error}")

    card_errors, card_warnings = check_cardinality(slot_type, required, repeats, resolution)
    if card_errors:
        raise ValueError(f"Item '{link_id}': {'; '.join(card_errors)}")
    for w in card_warnings:
        logger.warning("Item '%s': %s", link_id, w)

    element_id = resolution.terminal_element.get("id") if resolution.terminal_element else None
    return extraction_path.model_copy(update={
        "verified": True, "element_id": element_id, "source": source,
        "repeating_segments": list(resolution.repeating_segments),
        "resolved_type_code": resolution.resolved_type_code,
    })


def _resolve_extract_value_target(
    target, resolved_structure_defs: Dict[str, Tuple[Dict[str, dict], str]],
):
    """
    PROTOCOL_AMENDMENT_002.md (Gap A, revisão pós-review): resolve o DESTINO
    de um sdc-questionnaire-definitionExtractValue contra seu próprio
    StructureDefinition — mesma máquina (resolve_element_path) usada para
    item.definition, mas SEM check_type_compatibility/check_cardinality: são
    checagens de resposta-de-slot (esse elemento vai receber um answer de
    paciente, serializável de tal forma), e aqui não há slot nenhum, só um
    destino a apontar para um valor CONTEXTUAL. Degrada graciosamente quando
    a SD não foi encontrada (verified fica False) — mesma filosofia de
    _resolve_extraction_path.
    """
    found = resolved_structure_defs.get(target.structure_definition_url)
    if found is None:
        return target

    _, source = found
    path_parts = split_fhirpath_segments(target.path)[1:]
    resolution = resolve_element_path(
        resolved_structure_defs, target.structure_definition_url, target.resource_type, path_parts,
    )
    if resolution.error:
        raise ValueError(f"sdc-questionnaire-definitionExtractValue.definition '{target.path}': {resolution.error}")

    element_id = resolution.terminal_element.get("id") if resolution.terminal_element else None
    return target.model_copy(update={
        "verified": True, "element_id": element_id, "source": source,
        "resolved_type_code": resolution.resolved_type_code,
    })


def build_slots_from_questionnaire_items(
    items: List[dict],
    resolved_valuesets: Dict[str, Tuple[List[dict], Optional[str]]],
    parent_group_path: Optional[List[str]] = None,
    parent_extraction_group_path: Optional[List[str]] = None,
    resolved_structure_defs: Optional[Dict[str, Tuple[Dict[str, dict], str]]] = None,
    parent_group_target_profile: Optional[str] = None,
    parent_extraction_semantics: str = "legacy-definition-guided",
    parent_sdc_unsupported_features: Optional[List[str]] = None,
    collected_extract_values: Optional[List[GroupExtractValue]] = None,
    parent_group_repeats: bool = False,
) -> List[SlotSpec]:
    """
    Percorre recursivamente Questionnaire.item[] e monta um SlotSpec completo
    por item folha, preservando a semântica do FHIR (tipo real, answerOption/
    answerValueSet resolvido, enableWhen, repeats, initial, maxLength,
    definition, hierarquia de grupos). Itens 'group' não geram SlotSpec
    próprio — apenas contribuem para group_path dos seus descendentes.

    Fronteira de instância de recurso (Fase 2.4): a extensão SDC STU4 real
    'sdc-questionnaire-definitionExtract' (extension[] de QUALQUER item, não
    só group) tem precedência e marca a fronteira de forma normativa —
    slots dentro desse escopo ganham extraction_semantics='sdc-definition-extract'.
    Quando ausente, cai no fallback legado já existente: um item 'group' com
    seu próprio 'definition' (ex.: ".../StructureDefinition/Observation#Observation")
    marca a fronteira do mesmo jeito, mas rotulado extraction_semantics=
    'legacy-definition-guided' — simplificação proprietária pré-Fase-2.4,
    mantida só como fallback. Em ambos os casos, cada ocorrência do escopo vira
    um recurso separado na extração, em vez de colidir com outras instâncias
    do mesmo resourceType.

    'resolved_valuesets' mapeia a string exata do answerValueSet (como escrita
    no item, "url" ou "url|versão") para (codes, source) — codes já achatado
    em {"system","code","display"}, source identificando a proveniência
    ('terminology-server-$expand[-inline]' ou 'local-fallback', Fase 2.3) —
    pré-buscado pelo chamador (PlanService), para que esta função não toque
    Mongo/rede/terminology server.

    'resolved_structure_defs' mapeia a URL canônica de StructureDefinition
    (como aparece na parte antes do '#' em item.definition) para
    (elements_by_id, source_label) — pré-buscada pelo chamador (artifact
    store, com fallback para o pacote FHIR R4 core vendorizado). Quando
    presente, cada item.definition é validado via structure_definition_resolver
    (elemento existe, tipo compatível, cardinalidade básica); quando a SD não
    foi encontrada em lugar nenhum, degrada graciosamente (extraction_path
    fica com verified=False, sem bloquear o build do plano).

    Levanta ValueError se: um item definir answerOption E answerValueSet ao
    mesmo tempo — o FHIR proíbe a coexistência dos dois (invariante qs-1); OU
    se item.definition apontar para um elemento inexistente, incompatível com
    o tipo do slot, ou em conflito rígido de cardinalidade (repeats vs. max)
    dentro de uma StructureDefinition que FOI resolvida — em todos esses
    casos, o Questionnaire é tratado como não conformante, não uma escolha
    silenciosa de precedência ou best-effort.

    'collected_extract_values' (PROTOCOL_AMENDMENT_002.md, Gap A) é um
    acumulador MUTÁVEL passado pelo chamador — cada sdc-questionnaire-
    definitionExtractValue encontrado no MESMO item que estabelece um escopo
    real de definitionExtract é anexado a ele (não faz parte do valor de
    retorno, para não mudar o tipo de retorno já usado em vários lugares).
    Quem chama no topo (PlanService.get_plan_from_questionnaire_url) lê o
    acumulador de volta para popular InterviewPlan.group_extract_values.
    """
    parent_group_path = parent_group_path or []
    parent_extraction_group_path = parent_extraction_group_path or []
    resolved_structure_defs = resolved_structure_defs or {}
    parent_sdc_unsupported_features = parent_sdc_unsupported_features or []
    if collected_extract_values is None:
        collected_extract_values = []
    out: List[SlotSpec] = []

    for it in items or []:
        t = (it.get("type") or "").strip()
        link_id = it.get("linkId")

        # Fase 2.4: a extensão SDC real tem precedência sobre a convenção
        # legada — checada em QUALQUER item (raiz é tratada à parte, em
        # get_plan_from_questionnaire_url; aqui só Questionnaire.item).
        sdc_extract = parse_definition_extract(it.get("extension"))
        if sdc_extract is not None:
            found = resolved_structure_defs.get(sdc_extract.structure_definition_url)
            resolved_type = root_resource_type(found[0]) if found is not None else None
            if found is not None and resolved_type is not None:
                scope_extraction_group_path = parent_group_path + [link_id]
                scope_group_target_profile = sdc_extract.structure_definition_url
                scope_extraction_semantics = "sdc-definition-extract"
                scope_sdc_unsupported_features = list(sdc_extract.unsupported_features)
                # PROTOCOL_AMENDMENT_003.md: repeats do PRÓPRIO item que
                # estabelece o escopo — não confundir com o 'repeats' de um
                # slot folha individual (SlotSpec.repeats, semântica
                # diferente: pergunta repetida, não grupo repetido).
                scope_group_repeats = bool(it.get("repeats", False))

                # PROTOCOL_AMENDMENT_002.md (Gap A): sdc-questionnaire-
                # definitionExtractValue reconhecida no MESMO item que acabou
                # de estabelecer este escopo real. Duas checagens rígidas,
                # nunca degradação silenciosa (mesma filosofia já aplicada a
                # item.definition dentro de um escopo real, algumas linhas
                # abaixo): (1) o canonical de 'definition' PRECISA casar com
                # o que o escopo já estabeleceu; (2) quando a expression é
                # suportada, o tipo que ela produz precisa ser compatível com
                # o tipo resolvido do elemento alvo. Uma expression fora do
                # subset suportado vira feature não suportada do PRÓPRIO
                # escopo (mesmo gate strict das demais), nunca é ignorada.
                for extract_value in parse_definition_extract_values(it.get("extension")):
                    if extract_value.target.structure_definition_url != scope_group_target_profile:
                        raise ValueError(
                            f"Item '{link_id}': sdc-questionnaire-definitionExtractValue.definition aponta "
                            f"para '{extract_value.target.structure_definition_url}', mas o escopo "
                            f"sdc-questionnaire-definitionExtract estabelece '{scope_group_target_profile}' — "
                            f"os canonicals precisam casar (regra normativa SDC STU4; Questionnaire não conformante)."
                        )

                    resolved_target = _resolve_extract_value_target(extract_value.target, resolved_structure_defs)
                    if extract_value.supported:
                        expected_type = EXPRESSION_PRODUCES_TYPE.get(extract_value.expression)
                        if expected_type and resolved_target.resolved_type_code not in (None, expected_type):
                            raise ValueError(
                                f"Item '{link_id}': sdc-questionnaire-definitionExtractValue.expression "
                                f"'{extract_value.expression}' produz '{expected_type}', mas o elemento alvo "
                                f"'{resolved_target.element_id}' é do tipo '{resolved_target.resolved_type_code}' "
                                f"— incompatível (Questionnaire não conformante)."
                            )

                    collected_extract_values.append(extract_value.model_copy(
                        update={"group_path": scope_extraction_group_path, "target": resolved_target}
                    ))
                    if not extract_value.supported:
                        scope_sdc_unsupported_features.append(
                            f"definitionExtractValue:{extract_value.expression!r}"
                        )
            else:
                logger.warning(
                    "Item '%s': sdc-questionnaire-definitionExtract aponta para StructureDefinition "
                    "'%s' não encontrada ou sem resourceType determinável a partir do snapshot — "
                    "fronteira não estabelecida (degradação graciosa).",
                    link_id, sdc_extract.structure_definition_url,
                )
                scope_extraction_group_path = parent_extraction_group_path
                scope_group_target_profile = parent_group_target_profile
                scope_extraction_semantics = parent_extraction_semantics
                scope_sdc_unsupported_features = parent_sdc_unsupported_features
                scope_group_repeats = parent_group_repeats
        elif t == "group":
            group_definition = it.get("definition")
            group_parsed = parse_definition(group_definition) if group_definition else None
            if group_parsed is not None:
                scope_extraction_group_path = parent_group_path + [link_id]
                # O profile-alvo da instância vem do PRÓPRIO grupo (não é
                # inferido de resourceType nem por consenso entre slots
                # folha) — só quando a StructureDefinition dele foi de fato
                # resolvida (artifact store ou pacote R4 core); senão fica
                # None e extract_bundle cai no fallback por consenso.
                found = resolved_structure_defs.get(group_parsed.structure_definition_url)
                scope_group_target_profile = group_parsed.structure_definition_url if found is not None else None
                scope_extraction_semantics = "legacy-definition-guided"
                scope_sdc_unsupported_features = []
                scope_group_repeats = bool(it.get("repeats", False))
            else:
                scope_extraction_group_path = parent_extraction_group_path
                scope_group_target_profile = parent_group_target_profile
                scope_extraction_semantics = parent_extraction_semantics
                scope_sdc_unsupported_features = parent_sdc_unsupported_features
                scope_group_repeats = parent_group_repeats
        else:
            scope_extraction_group_path = parent_extraction_group_path
            scope_group_target_profile = parent_group_target_profile
            scope_extraction_semantics = parent_extraction_semantics
            scope_sdc_unsupported_features = parent_sdc_unsupported_features
            scope_group_repeats = parent_group_repeats

        if t == "group":
            out.extend(build_slots_from_questionnaire_items(
                it.get("item", []), resolved_valuesets,
                parent_group_path + [link_id], scope_extraction_group_path,
                resolved_structure_defs, scope_group_target_profile,
                scope_extraction_semantics, scope_sdc_unsupported_features,
                collected_extract_values, scope_group_repeats,
            ))
            continue

        label = it.get("text") or link_id
        slot_type = map_fhir_item_type(t)
        value_set_url = it.get("answerValueSet")
        inline_options = it.get("answerOption")

        if inline_options and value_set_url:
            raise ValueError(
                f"Item '{link_id}' define answerOption E answerValueSet simultaneamente — "
                f"proibido pelo FHIR (Questionnaire não conformante)."
            )

        answer_options_source = None
        if isinstance(inline_options, list) and inline_options:
            answer_options = _parse_answer_options(inline_options)
        elif value_set_url:
            vs_codes, answer_options_source = resolved_valuesets.get(value_set_url, ([], None))
            answer_options = [
                AnswerOption(code=str(c.get("code")), display=c.get("display"), system=c.get("system"))
                for c in vs_codes
                if c.get("code") is not None
            ]
        else:
            answer_options = []

        definition = it.get("definition")
        extraction_path = parse_definition(definition) if definition else None
        required = bool(it.get("required", False))
        repeats = bool(it.get("repeats", False))
        if extraction_path is not None:
            extraction_path = _resolve_extraction_path(
                extraction_path, link_id, slot_type, required, repeats, resolved_structure_defs,
            )
            # Fase 2.4, regra normativa SDC: dentro de um escopo estabelecido
            # pela extensão real, o canonical de item.definition PRECISA
            # casar com o canonical do definitionExtract do escopo — não é
            # uma escolha de precedência, é não-conformidade.
            if scope_extraction_semantics == "sdc-definition-extract" and scope_group_target_profile is not None:
                if extraction_path.structure_definition_url != scope_group_target_profile:
                    raise ValueError(
                        f"Item '{link_id}': item.definition aponta para "
                        f"'{extraction_path.structure_definition_url}', mas o escopo "
                        f"sdc-questionnaire-definitionExtract estabelece '{scope_group_target_profile}' — "
                        f"os canonicals precisam casar (regra normativa SDC STU4; Questionnaire não conformante)."
                    )
        initial_entries = it.get("initial") or []
        if repeats:
            initial_value = [unwrap_value_x(e, prefix="value") for e in initial_entries] or None
        else:
            initial_value = unwrap_value_x(initial_entries[0], prefix="value") if initial_entries else None

        format_hint = infer_format_hint(link_id, it.get("regex"), value_set_url)
        enable_when, enable_behavior = _parse_enable_when(it)

        slot_kwargs = dict(
            slot_id=link_id,
            fhir_path=link_id,
            type=slot_type,
            required=required,
            label=label,
            prompt_template=label,
            repeats=repeats,
            answer_options=answer_options,
            answer_options_source=answer_options_source,
            max_length=it.get("maxLength"),
            initial=initial_value,
            definition=definition,
            extraction_path=extraction_path,
            group_path=list(parent_group_path),
            extraction_group_path=list(scope_extraction_group_path),
            group_target_profile=scope_group_target_profile,
            group_repeats=scope_group_repeats,
            extraction_semantics=scope_extraction_semantics,
            sdc_unsupported_features=list(scope_sdc_unsupported_features),
            enable_when=enable_when,
            enable_behavior=enable_behavior,
            format_hint=format_hint,
        )
        if value_set_url:
            slot_kwargs["value_set_url"] = value_set_url

        # Dica legível no prompt (mantida por compatibilidade com question_agent;
        # question_agent passa a preferir answer_options quando disponível).
        if answer_options:
            human_opts = [o.display or o.code for o in answer_options]
            slot_kwargs["prompt_template"] = f"{label} (opções: {', '.join(human_opts)})"

        out.append(SlotSpec(**slot_kwargs))

    return out


def collect_answer_value_set_refs(items: List[dict]) -> Set[str]:
    """Varre a árvore coletando as strings de answerValueSet distintas, pulando
    itens que também definem answerOption inline (o conflito em si é tratado
    como erro por build_slots_from_questionnaire_items, não aqui)."""
    refs: Set[str] = set()
    for it in items or []:
        if (it.get("type") or "").strip() == "group":
            refs |= collect_answer_value_set_refs(it.get("item", []))
            continue
        vs = it.get("answerValueSet")
        if vs and not it.get("answerOption"):
            refs.add(vs)
    return refs


def collect_structure_definition_refs(items: List[dict]) -> Set[str]:
    """Varre a árvore (leaf E group) coletando as URLs canônicas de
    StructureDefinition referenciadas por item.definition E pela extensão
    sdc-questionnaire-definitionExtract (Fase 2.4), para pré-busca."""
    refs: Set[str] = set()
    for it in items or []:
        definition = it.get("definition")
        if definition:
            parsed = parse_definition(definition)
            if parsed is not None:
                refs.add(parsed.structure_definition_url)
        sdc_extract = parse_definition_extract(it.get("extension"))
        if sdc_extract is not None:
            refs.add(sdc_extract.structure_definition_url)
        if (it.get("type") or "").strip() == "group":
            refs |= collect_structure_definition_refs(it.get("item", []))
    return refs


# ---------------------------------------------------------------------------
# Camada de I/O (async) — resolve artefatos e delega à camada pura acima
# ---------------------------------------------------------------------------

class PlanService:
    """
    Gera o plano de entrevista (InterviewPlan) dinamicamente a partir de um Questionnaire salvo.
    """

    def __init__(self):
        self.artifact_service = ArtifactService()
        self.terminology_service = TerminologyService()

    def _split_url_version(self, s: str) -> Tuple[str, Optional[str]]:
        # aceita "url|versao" ou só "url"
        if "|" in s:
            url, ver = s.split("|", 1)
            return url.strip(), (ver.strip() or None)
        return s.strip(), None

    async def get_plan_for_profile(self, profile_url: str) -> InterviewPlan:
        return await self.get_plan_from_questionnaire_url(profile_url)

    async def _resolve_valueset(self, vs_ref: str) -> Tuple[List[dict], Optional[str]]:
        """
        Fase 2.3: tenta $expand real no terminology server primeiro (com
        fallback para ValueSet inline quando não registrada — usa o conteúdo
        já buscado do artifact store, sem exigir bootstrap manual). Se o
        terminology server não conseguir completar (unavailable/failed), cai
        no achatamento local já existente (flatten_valueset_concepts) — que
        por sua vez só resolve ValueSets trivialmente enumeradas (concept[]
        direto; pula filter/exclude/include.valueSet com warning, como já
        fazia). Sem consenso nenhum, retorna ([], None) — degradação
        graciosa, mesma filosofia da Fase 2.1 para StructureDefinition.
        """
        vs_url, vs_ver = self._split_url_version(vs_ref)

        inline_content: Optional[dict] = None
        try:
            artifact = await self.artifact_service.get_artifact(vs_url, vs_ver)
            inline_content = artifact.content
        except KeyError:
            pass

        expansion = await self.terminology_service.expand_value_set(vs_url, vs_ver, inline_content=inline_content)
        if expansion.execution_status == "completed":
            codes = [{"system": o.system, "code": o.code, "display": o.display} for o in expansion.codes]
            return codes, expansion.source

        logger.warning(
            "answerValueSet '%s': $expand não completou (execution_status=%s, reason=%s); "
            "tentando fallback local.", vs_ref, expansion.execution_status, expansion.reason,
        )
        if inline_content is not None:
            local_codes = flatten_valueset_concepts(inline_content)
            if local_codes:
                return local_codes, "local-fallback"
        return [], None

    async def get_plan_from_questionnaire_url(self, questionnaire_url: str) -> InterviewPlan:
        url, ver = self._split_url_version(questionnaire_url)
        try:
            q_artifact = await self.artifact_service.get_artifact(url=url, version=ver)
            questionnaire_json = q_artifact.content
        except KeyError:
            raise ValueError(f"Questionnaire com a URL '{questionnaire_url}' não encontrado.")

        items = questionnaire_json.get("item", [])

        # Fase 2.4: definitionExtract no PRÓPRIO Questionnaire (não num item)
        # — por regra SDC, o recurso correspondente é SEMPRE extraído, mesmo
        # sem nenhuma resposta associada. Parseado aqui (fora da recursão de
        # items, que só olha Questionnaire.item).
        root_extraction = parse_definition_extract(questionnaire_json.get("extension"))

        # Pré-resolve todos os ValueSets referenciados por answerValueSet na árvore
        # ($expand real, com fallback — ver _resolve_valueset), para que a
        # montagem dos slots (camada pura) não precise tocar Mongo/rede.
        resolved_valuesets: Dict[str, Tuple[List[dict], Optional[str]]] = {}
        for vs_ref in collect_answer_value_set_refs(items):
            resolved_valuesets[vs_ref] = await self._resolve_valueset(vs_ref)

        # Pré-busca os StructureDefinition referenciados por item.definition E
        # por sdc-questionnaire-definitionExtract, raiz incluída (artifact
        # store, com fallback local para o pacote FHIR R4 core vendorizado —
        # sem chamada de rede) para validar type/cardinalidade na montagem
        # dos slots e para reconhecer escopos SDC reais.
        structure_def_refs = collect_structure_definition_refs(items)
        if root_extraction is not None:
            structure_def_refs = structure_def_refs | {root_extraction.structure_definition_url}

        resolved_structure_defs: Dict[str, Tuple[Dict[str, dict], str]] = {}
        for sd_ref in structure_def_refs:
            sd_url, sd_ver = self._split_url_version(sd_ref)
            found = await self.artifact_service.get_structure_definition_snapshot(sd_url, sd_ver)
            if found is not None:
                resolved_structure_defs[sd_ref] = found

        # PROTOCOL_AMENDMENT_002.md (Gap B): fecha o pool de SDs por ponto
        # fixo — qualquer datatype complexo que os SDs já resolvidos
        # referenciam (ex.: MedicationStatement -> Dosage) também é buscado,
        # recursivamente, até não haver mais candidatos novos. Inteiramente
        # dirigido pelo que os próprios SDs declaram, não uma lista de
        # datatypes hardcoded — um candidato sem StructureDefinition
        # disponível (artifact store nem pacote vendorizado) simplesmente não
        # entra no pool, e resolve_element_path degrada graciosamente para
        # unverified_suffix nesse ponto, como sempre fez.
        changed = True
        while changed:
            changed = False
            candidate_codes: Set[str] = set()
            for elements_by_id, _ in resolved_structure_defs.values():
                candidate_codes |= referenced_complex_type_codes(elements_by_id)
            for code in candidate_codes:
                canonical = f"http://hl7.org/fhir/StructureDefinition/{code}"
                if canonical in resolved_structure_defs:
                    continue
                found = await self.artifact_service.get_structure_definition_snapshot(canonical, None)
                if found is not None:
                    resolved_structure_defs[canonical] = found
                    changed = True

        # Fase 2.4: o canonical puro de root_extraction não embute o
        # resourceType (diferente de item.definition) — só pode vir de
        # resolver a própria SD. Sem isso, extraction_service não saberia que
        # tipo de recurso semear; degrada graciosamente (resource_type fica
        # None, root_extraction continua registrado para rastreabilidade, mas
        # não aciona a criação automática do recurso — ver extraction_service).
        if root_extraction is not None:
            found = resolved_structure_defs.get(root_extraction.structure_definition_url)
            resolved_type = root_resource_type(found[0]) if found is not None else None
            if resolved_type is not None:
                root_extraction = root_extraction.model_copy(update={"resource_type": resolved_type})
            else:
                logger.warning(
                    "definitionExtract na raiz do Questionnaire aponta para StructureDefinition "
                    "'%s' não encontrada ou sem resourceType determinável a partir do snapshot — "
                    "criação automática do recurso na raiz não será acionada (degradação graciosa).",
                    root_extraction.structure_definition_url,
                )

        # PROTOCOL_AMENDMENT_006.md: um definitionExtract NA RAIZ do
        # Questionnaire estabelece um escopo real (Fase 2.4) tanto quanto um
        # definitionExtract num item — a normativa SDC não distingue os dois
        # para fins de "este é um scope sdc-definition-extract puro"; só a
        # regra de criação automática do recurso (acima) é exclusiva da
        # raiz. Até esta correção, root_extraction só alimentava aquela
        # criação automática — os slots de nível raiz (fora de qualquer
        # item 'group', ex.: Q1/Q2's patient-name/patient-birthdate/
        # patient-gender) nunca herdavam a semântica do escopo raiz,
        # caindo no default de build_slots_from_questionnaire_items
        # ('legacy-definition-guided') mesmo quando o Questionnaire raiz
        # tinha uma extensão SDC real. Um item 'group' com sua PRÓPRIA
        # extensão/definition (ex.: Q1/Q2's Observation groups) sempre
        # recalcula seu próprio escopo a partir de si mesmo — nunca herda
        # o do pai — então isto não afeta esses grupos, só os slots soltos.
        parent_extraction_semantics = "legacy-definition-guided"
        parent_group_target_profile: Optional[str] = None
        parent_sdc_unsupported_features: List[str] = []
        if root_extraction is not None and root_extraction.resource_type is not None:
            parent_extraction_semantics = "sdc-definition-extract"
            parent_group_target_profile = root_extraction.structure_definition_url
            parent_sdc_unsupported_features = list(root_extraction.unsupported_features)

        group_extract_values: List[GroupExtractValue] = []
        slots = build_slots_from_questionnaire_items(
            items, resolved_valuesets, resolved_structure_defs=resolved_structure_defs,
            collected_extract_values=group_extract_values,
            parent_extraction_semantics=parent_extraction_semantics,
            parent_group_target_profile=parent_group_target_profile,
            parent_sdc_unsupported_features=parent_sdc_unsupported_features,
        )
        if not slots:
            raise ValueError("O Questionnaire não contém itens (perguntas) para criar um plano.")

        return InterviewPlan(
            profile_url=f"{url}{'|'+ver if ver else ''}", slots=slots, root_extraction=root_extraction,
            group_extract_values=group_extract_values,
        )
