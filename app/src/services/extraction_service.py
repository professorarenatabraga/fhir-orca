# app/src/services/extraction_service.py
"""
Definition-guided FHIR extraction: transforma um FHIR QuestionnaireResponse em
um Bundle de recursos clínicos, usando Questionnaire.item.definition (parseado
em SlotSpec.extraction_path) como alvo de cada resposta, e item.definition em
grupos como marcador de fronteira de instância. Para Questionnaires legados
que não definem 'definition', cai de volta no comportamento antigo (linkId
usado diretamente como path) — ver _resolve_extraction_target.

IMPORTANTE — isto NÃO é uma implementação da extensão SDC STU4
'sdc-questionnaire-definitionExtract' (o mecanismo oficial e atual do FHIR
Structured Data Capture para extração baseada em definition; 'itemExtractionContext'
é legado/depreciado nessa mesma versão do guia). É um mecanismo próprio,
inspirado nela, mais simples: usa apenas o já-padrão Questionnaire.item.definition
(sem a extensão dedicada), não resolve o fragmento após '#' contra o
StructureDefinition real (sem suporte a slicing/fixed/pattern/choice [x] via
perfil), e não integra terminology server ($expand/$validate-code). Chamar
isso de "SDC-compliant" seria uma alegação de conformidade que este código não
sustenta — o termo correto para o que está implementado é "definition-guided
extraction" ou "Questionnaire.item.definition-based mapping". Evolução para
conformidade SDC completa (definitionExtract, resolução de StructureDefinition,
terminology server) é trabalho de uma fase futura, não desta.

Este módulo substitui o antigo fhir_mapper_service.py/FHIRMapperService: o
nome antigo ("mapper") não refletia mais o que o serviço faz (extração
orientada por modelo a partir de um QuestionnaireResponse), e a versão antiga
de _apply_path estava incompleta (terminava em 'cur = self', um bug real).

PROTOCOL_AMENDMENT_001.md: identidade de instância de GRUPO REPETIDO
("MedicationStatement[0]" vs "MedicationStatement[1]", relevante a partir de
Q3) é resolvida inteiramente aqui, em tempo de resposta — nunca em
PlanService, que compila apenas a estrutura estática do Questionnaire e não
tem (nem deve ter) visibilidade sobre quantas vezes um grupo repetido foi
respondido. Ver _flatten_qr_answers e o cálculo de instance_key em
extract_bundle.
"""
import logging
from typing import Any, Dict, List, Optional, Tuple, Union

from src.models.interview import InterviewPlan, SlotSpec
from src.services.definition_parser import EXTENSION_SEGMENT_RE, split_fhirpath_segments
from src.services.fhir_value_codec import unwrap_value_x, wrap_value_x

logger = logging.getLogger(__name__)

# Uma entrada por resposta-folha achatada: (linkId, ancestor_path, raw_answer).
# ancestor_path é a cadeia (linkId, índice-entre-irmãos-com-o-mesmo-linkId)
# de TODO item ancestral percorrido até a folha (grupo ou não, fronteira de
# extração ou não), na ordem raiz -> folha, incluindo a própria folha por
# último. O índice distingue ocorrências repetidas de um mesmo linkId (a
# representação normativa FHIR/SDC de um grupo repetido: múltiplos
# QuestionnaireResponse.item irmãos com o mesmo linkId) — é o que faltava
# para não colidir instâncias repetidas em extract_bundle. raw_answer é o
# dict BRUTO de QuestionnaireResponse.item.answer[0] (ex.: {"valueCoding":
# {...}}) — Amendment 002 (Gap C): desembrulhado só em _apply_path, que
# conhece o tipo do elemento ALVO (unwrap_value_x cedo demais descartava
# system/display antes disso ser sabido).
_FlattenedAnswer = Tuple[str, Tuple[Tuple[str, int], ...], Any]

# Campos FHIR que são listas de objetos, para o FALLBACK legado (linkId-como-
# path, sem StructureDefinition nenhuma disponível para consultar
# cardinalidade real — ver ExtractionPath.repeating_segments, que substitui
# isto para todo path VERIFICADO/definition-guided desde o Amendment 002).
_LISTish = {"identifier", "name", "telecom", "address"}


def to_transaction_bundle(bundle: Dict[str, Any]) -> Dict[str, Any]:
    """
    Envolve um Bundle 'collection' (como o retornado por extract_bundle) num
    Bundle.type=transaction, com uma entrada 'request' (POST) por recurso —
    pronto para ser enviado de uma vez à raiz do servidor FHIR, em vez de um
    POST sequencial por recurso (evita estado parcial no HAPI em caso de falha
    a meio do envio). Função pura, sem I/O.
    """
    entries = []
    for e in bundle.get("entry", []):
        resource = e["resource"]
        entries.append({
            "resource": resource,
            "request": {"method": "POST", "url": resource["resourceType"]},
        })
    return {"resourceType": "Bundle", "type": "transaction", "entry": entries}


class ExtractionService:
    """Constrói um Bundle de recursos FHIR a partir de um QuestionnaireResponse + InterviewPlan."""

    def extract_bundle(
        self, questionnaire_response: Dict[str, Any], plan: InterviewPlan, *, with_trace: bool = False
    ) -> Union[Dict[str, Any], Tuple[Dict[str, Any], List[Dict[str, Any]], List[Optional[str]]]]:
        """
        Constrói o Bundle de recursos extraídos. Recursos são agrupados por
        (resourceType, extraction_group_path, occurrence_key) — não só por
        resourceType — para que grupos com sua própria 'definition' (ver
        plan_service) virem instâncias separadas (ex.: múltiplas
        Observations) em vez de colidir num único recurso por tipo.
        extraction_group_path é a cadeia ESTÁTICA de linkIds de grupo que
        estabelecem fronteira (de PlanService); occurrence_key (Amendment
        001) é o índice de repetição de cada um desses grupos NA RESPOSTA
        ATUAL, resolvido em _flatten_qr_answers — é o que separa
        MedicationStatement[0] de MedicationStatement[1] quando o mesmo
        grupo repetido aparece mais de uma vez na QuestionnaireResponse.

        Fase 2.4: se plan.root_extraction estiver setado (definitionExtract no
        Questionnaire raiz), o recurso correspondente é sempre criado, mesmo
        sem nenhuma resposta contribuindo (regra normativa SDC). Recursos
        estabelecidos por um profile (não o resourceType base) ganham
        meta.profile automaticamente.

        Se with_trace=True, retorna (bundle, trace, resource_profiles):
          - trace: lista de {"slot_id","definition","resource_type","path",
            "used_fallback","element_id","verified","source",
            "extraction_group_path","structure_definition_url",
            "extraction_semantics"} — um registro por resposta extraída, dando
            rastreabilidade explícita slot -> StructureDefinition ->
            ElementDefinition -> elemento do recurso final.
          - resource_profiles: lista paralela a bundle["entry"] (mesma ordem/
            tamanho) com a URL canônica de StructureDefinition a usar como
            'profile' na validação de instância (Fase 2.2) de cada recurso,
            quando todos os slots que contribuíram para aquele recurso
            concordam numa única StructureDefinition JÁ VERIFICADA (Fase
            2.1); None quando não há esse consenso verificado — não se
            adivinha profile de um mapeamento não verificado.
        """
        # Chave de instância: (resourceType, extraction_group_path estático,
        # occurrence_key dinâmico — Amendment 001).
        InstanceKey = Tuple[str, Tuple[str, ...], Tuple[int, ...]]
        resources: Dict[InstanceKey, Dict[str, Any]] = {}
        profile_candidates: Dict[InstanceKey, set] = {}
        group_target_profiles: Dict[InstanceKey, str] = {}
        slot_index = {s.slot_id: s for s in plan.slots}
        warned_fallback = False
        trace: List[Dict[str, Any]] = []

        if plan.root_extraction is not None and plan.root_extraction.resource_type is not None:
            # Fase 2.4, regra normativa SDC: um definitionExtract no
            # Questionnaire raiz é SEMPRE extraído, mesmo que nenhuma resposta
            # contribua para ele — semeado ANTES de processar qualquer
            # resposta (ao contrário dos demais recursos, que só existem se
            # algum slot contribuir). resource_type só está preenchido quando
            # PlanService conseguiu resolver a StructureDefinition referenciada
            # (ver models.interview.SdcDefinitionExtract) — None é degradação
            # graciosa (SD não resolvida), não aciona a criação automática.
            root_resource_type = plan.root_extraction.resource_type
            root_instance_key: InstanceKey = (root_resource_type, tuple(), tuple())
            resources.setdefault(root_instance_key, {"resourceType": root_resource_type})
            group_target_profiles[root_instance_key] = plan.root_extraction.structure_definition_url

        for link_id, ancestor_path, value in self._flatten_qr_answers(questionnaire_response):
            slot = slot_index.get(link_id)
            if slot is None:
                continue  # linkId presente na QR mas não no plano atual — defensivo

            resource_type, path_parts, used_fallback = self._resolve_extraction_target(slot)
            if used_fallback and not warned_fallback:
                logger.warning(
                    "Questionnaire '%s' não define item.definition; usando fallback "
                    "legado (linkId como path) para a extração.", plan.profile_url
                )
                warned_fallback = True

            # Amendment 001: occurrence_key isola, dentre TODOS os ancestrais
            # percorridos até esta folha na QR atual, só os índices de
            # repetição dos grupos que a estática do plano (extraction_group_path)
            # já reconhece como fronteira de instância — na mesma ordem. Um
            # linkId de grupo é único dentro do Questionnaire (regra FHIR),
            # então o filtro por pertencimento não tem ambiguidade de posição.
            scope_chain = tuple(slot.extraction_group_path)
            occurrence_key = tuple(idx for lid, idx in ancestor_path if lid in scope_chain)
            instance_key: InstanceKey = (resource_type, scope_chain, occurrence_key)
            resource = resources.setdefault(instance_key, {"resourceType": resource_type})
            self._apply_path(resource, path_parts, value, slot)

            if slot.group_target_profile:
                # Autoritativo: profile declarado pelo PRÓPRIO grupo que
                # marca esta instância (ver plan_service) — não é um "voto",
                # todo slot do mesmo grupo carrega o mesmo valor por
                # construção; sobrescrever é seguro e barato.
                group_target_profiles[instance_key] = slot.group_target_profile
            elif slot.extraction_path is not None:
                # Sem profile declarado pelo grupo (ex.: Patient, sem
                # fronteira de grupo): cai no fallback por consenso entre os
                # slots folha que contribuíram para esta instância.
                profile_candidates.setdefault(instance_key, set()).add(
                    (slot.extraction_path.verified, slot.extraction_path.structure_definition_url)
                )

            trace.append({
                "slot_id": slot.slot_id,
                "definition": slot.definition,
                "resource_type": resource_type,
                "path": ".".join(path_parts) if path_parts else None,
                "used_fallback": used_fallback,
                "element_id": slot.extraction_path.element_id if slot.extraction_path else None,
                "verified": slot.extraction_path.verified if slot.extraction_path else False,
                "source": slot.extraction_path.source if slot.extraction_path else None,
                "extraction_group_path": list(slot.extraction_group_path),
                "occurrence_key": list(occurrence_key),
                "structure_definition_url": (
                    slot.extraction_path.structure_definition_url if slot.extraction_path else None
                ),
                "extraction_semantics": slot.extraction_semantics,
            })

        # PROTOCOL_AMENDMENT_002.md (Gap A): valores CONTEXTUAIS (nunca vindos
        # de resposta) — aplicados uma vez por INSTÂNCIA já extraída do
        # escopo que os declarou (mesmo valor em toda repetição de um grupo
        # repetido — ex.: o mesmo subject em MedicationStatement[0] e [1]).
        # Só os SUPORTADOS (vocabulário fechado, ver definition_parser.py)
        # chegam aqui com valor; os demais já viraram sdc_unsupported_features
        # em PlanService e nunca são aplicados às cegas.
        for extract_value in plan.group_extract_values:
            if not extract_value.supported:
                continue
            target_path_parts = split_fhirpath_segments(extract_value.target.path)[1:]  # descarta '<Type>'
            if not target_path_parts:
                continue
            resolved_value = self._resolve_extract_value_expression(extract_value.expression, questionnaire_response)
            if resolved_value is None:
                continue
            group_path = tuple(extract_value.group_path)
            for key, resource in resources.items():
                if key[0] == extract_value.target.resource_type and key[1] == group_path:
                    self._set_nested_value(resource, target_path_parts, resolved_value)

        def _establishing_profile(key: InstanceKey) -> Optional[str]:
            if key in group_target_profiles:
                return group_target_profiles[key]
            verified_urls = {url for verified, url in profile_candidates.get(key, set()) if verified}
            return verified_urls.pop() if len(verified_urls) == 1 else None

        # SDC: "If the resource is created by a profile definition rather
        # than a core resource type profile, the profile name will be added
        # to the meta of the extracted resource." Comparação é contra a forma
        # canônica base (sem perfil) do próprio resourceType.
        for key, resource in resources.items():
            profile_url = _establishing_profile(key)
            base_canonical = f"http://hl7.org/fhir/StructureDefinition/{resource['resourceType']}"
            if profile_url and profile_url != base_canonical:
                resource.setdefault("meta", {})["profile"] = [profile_url]

        bundle = {
            "resourceType": "Bundle",
            "type": "collection",
            "entry": [{"resource": r} for r in resources.values()],
        }

        if not with_trace:
            return bundle

        resource_profiles = [_establishing_profile(key) for key in resources.keys()]
        return bundle, trace, resource_profiles

    # ------------------------- helpers ------------------------- #

    def _flatten_qr_answers(self, qr: Dict[str, Any]) -> List[_FlattenedAnswer]:
        """
        Percorre qr['item'] recursivamente (grupos não têm 'answer', só 'item'
        aninhado; folhas têm 'answer'). Usa apenas answer[0] por item (uma
        pergunta repetida — item.type != group, repeats=true — é um único
        item com múltiplos answer[]; a extração de múltiplos answer[] da
        MESMA pergunta continua fora de escopo, inalterado desde antes do
        Amendment 001).

        PROTOCOL_AMENDMENT_001.md: ao contrário da versão anterior (que
        devolvia {linkId: valor}, colidindo silenciosamente ocorrências
        repetidas do mesmo grupo), devolve uma lista de
        (linkId, ancestor_path, valor), preservando a identidade de cada
        ocorrência. ancestor_path é a cadeia (linkId, índice-entre-irmãos-
        -com-mesmo-linkId-neste-nível) de todo item ancestral até a folha —
        um grupo repetido (repeats=true) aparece na QuestionnaireResponse
        como múltiplos 'item' irmãos com o MESMO linkId (representação
        normativa FHIR/SDC de repetição de grupo); o índice de cada um
        nessa lista de irmãos é o que extract_bundle usa para não colidir
        MedicationStatement[0] com MedicationStatement[1].
        """
        out: List[_FlattenedAnswer] = []

        def walk(items: List[dict], ancestor_path: Tuple[Tuple[str, int], ...]) -> None:
            seen_counts: Dict[str, int] = {}
            for it in items or []:
                link_id = it["linkId"]
                occurrence_index = seen_counts.get(link_id, 0)
                seen_counts[link_id] = occurrence_index + 1
                item_path = ancestor_path + ((link_id, occurrence_index),)

                answer = it.get("answer")
                if answer:
                    # PROTOCOL_AMENDMENT_002.md (Gap C): guarda o dict BRUTO
                    # de answer[0] (ex.: {"valueCoding": {...}}), não mais
                    # já desembrulhado — desembrulhar cedo demais descartava
                    # system/display antes de _apply_path saber o tipo do
                    # elemento ALVO. _apply_path decide como materializar.
                    out.append((link_id, item_path, answer[0]))
                if it.get("item"):
                    walk(it["item"], item_path)

        walk(qr.get("item", []), ())
        return out

    def _resolve_extraction_target(self, slot: SlotSpec) -> Tuple[str, List[str], bool]:
        """Retorna (resource_type, path_parts, used_fallback)."""
        if slot.extraction_path is not None:
            segments = split_fhirpath_segments(slot.extraction_path.path)
            path_parts = segments[1:]  # descarta o segmento inicial '<Type>'
            return slot.extraction_path.resource_type, path_parts, False

        segments = split_fhirpath_segments(slot.fhir_path)
        resource_type = segments[0].strip() if segments and segments[0].strip() else "Basic"
        path_parts = segments[1:] if len(segments) > 1 else segments
        return resource_type, path_parts, True

    def _ensure_list_and_first_obj(self, parent: Dict[str, Any], key: str) -> Dict[str, Any]:
        """Garante que parent[key] seja uma lista com 1 dicionário e retorna esse dicionário."""
        arr = parent.get(key)
        if arr is None:
            arr = []
            parent[key] = arr
        if not isinstance(arr, list):
            arr = [arr]
            parent[key] = arr
        if not arr or not isinstance(arr[0], dict):
            arr[:] = [dict(arr[0])] if arr and isinstance(arr[0], dict) else [{}]
        return arr[0]

    def _find_or_add_extension(self, holder: Dict[str, Any], url: str) -> Dict[str, Any]:
        """Em 'holder', garante uma entry em 'extension' com a URL solicitada e retorna esse dict."""
        ext_list = holder.get("extension")
        if ext_list is None:
            ext_list = []
            holder["extension"] = ext_list
        for ext in ext_list:
            if isinstance(ext, dict) and ext.get("url") == url:
                return ext
        new_ext = {"url": url}
        ext_list.append(new_ext)
        return new_ext

    def _resolve_extract_value_expression(self, expression: Optional[str], qr: Dict[str, Any]) -> Any:
        """
        PROTOCOL_AMENDMENT_002.md (Gap A): único ponto que sabe COMO obter
        cada expressão do vocabulário fechado suportado
        (definition_parser.SUPPORTED_EXTRACT_VALUE_EXPRESSIONS) — não é um
        motor FHIRPath, é um switch explícito, um caso por expressão
        conhecida. Chamado só para extract_values já marcados supported=True.
        """
        if expression == "%resource.subject":
            return qr.get("subject")
        return None

    def _set_nested_value(self, resource: Dict[str, Any], path_parts: List[str], value: Any) -> None:
        """Setter simples para valores CONTEXTUAIS (Gap A) — sem suporte a
        extension()/listas: os alvos suportados hoje (ex.: MedicationStatement.subject)
        são Reference escalares, não polimórficos, não repetidos."""
        cur = resource
        for i, raw_seg in enumerate(path_parts):
            seg = raw_seg.strip()
            if i == len(path_parts) - 1:
                cur[seg] = value
                return
            nxt = cur.get(seg)
            if not isinstance(nxt, dict):
                nxt = {}
                cur[seg] = nxt
            cur = nxt

    def _materialize_value(self, resolved_type_code: Optional[str], raw_answer: Any) -> Any:
        """
        PROTOCOL_AMENDMENT_002.md (Gap C): decide COMO um answer bruto vira o
        valor final escrito no recurso, a partir do tipo do elemento ALVO já
        resolvido por PlanService — nunca descartando system/display antes
        de saber isso. Só muda comportamento quando raw_answer é um
        {"valueCoding": {...}} de verdade; qualquer outro shape (data,
        inteiro, string simples, booleano) cai no unwrap_value_x de sempre,
        byte a byte igual ao comportamento anterior a este amendment.
        """
        coding = None
        if isinstance(raw_answer, dict):
            for key, v in raw_answer.items():
                if key.startswith("value") and key[len("value"):] == "Coding" and isinstance(v, dict):
                    coding = v
                    break

        if coding is None:
            return unwrap_value_x(raw_answer, prefix="value")

        if resolved_type_code == "CodeableConcept":
            return {"coding": [dict(coding)]}
        if resolved_type_code == "Coding":
            return dict(coding)
        # alvo primitivo (code/string/...) ou tipo não resolvido (legado): só
        # o código, exatamente como unwrap_value_x sempre fez.
        return coding.get("code")

    def _apply_path(self, resource: Dict[str, Any], path_parts: List[str], value: Any, slot: SlotSpec) -> None:
        """
        Interpreta path_parts, criando estruturas conforme necessário. Suporta:
          - extension(url="...") / extension('...') -> cria/encontra entry em
            extension pela URL; se for o segmento terminal, escreve o valueX ali
            (desembrulhando 'value' — o answer bruto — como sempre foi feito).
          - segmentos list-like -> usa o primeiro item da lista; não pode ser o
            segmento terminal (não há forma inequívoca de escrever um valor
            direto num campo de lista). PROTOCOL_AMENDMENT_002.md (Gap B):
            para um path VERIFICADO (slot.extraction_path presente), a lista
            de segmentos list-like vem de ExtractionPath.repeating_segments —
            calculada a partir da cardinalidade real do StructureDefinition,
            atravessando datatypes complexos vendorizados quando preciso (ex.:
            MedicationStatement.dosage.doseAndRate). Sem extraction_path
            (fallback legado, sem SD nenhuma para consultar), cai em _LISTish.
          - segmentos comuns, terminais ou não -> navega/cria dicts aninhados;
            no terminal, materializa o valor via _materialize_value (Gap C).
        """
        cur: Dict[str, Any] = resource
        list_segments = (
            set(slot.extraction_path.repeating_segments) if slot.extraction_path is not None else _LISTish
        )
        resolved_type_code = slot.extraction_path.resolved_type_code if slot.extraction_path is not None else None

        for i, raw_seg in enumerate(path_parts):
            last = (i == len(path_parts) - 1)
            seg = raw_seg.strip()

            m = EXTENSION_SEGMENT_RE.match(seg)
            if m:
                ext_url = m.group(1)
                ext_holder = self._find_or_add_extension(cur, ext_url)
                if last:
                    ext_holder.update(wrap_value_x(slot.type, unwrap_value_x(value, prefix="value"), slot.answer_options))
                    return
                cur = ext_holder
                continue

            if seg in list_segments:
                if last:
                    raise ValueError(
                        f"Caminho termina em campo de lista sem subcaminho: '{seg}' "
                        f"(slot={slot.slot_id})"
                    )
                cur = self._ensure_list_and_first_obj(cur, seg)
                continue

            if last:
                cur[seg] = self._materialize_value(resolved_type_code, value)
                return

            nxt = cur.get(seg)
            if not isinstance(nxt, dict):
                nxt = {}
                cur[seg] = nxt
            cur = nxt
