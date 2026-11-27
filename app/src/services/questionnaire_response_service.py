# app/src/services/questionnaire_response_service.py
from datetime import datetime, timezone
from typing import Any, Dict, List, Tuple

from src.models.interview import InterviewPlan, SessionState
from src.services.fhir_value_codec import wrap_value_x


def _prune_empty_item_arrays(node: Dict[str, Any]) -> None:
    """FHIR JSON: an array element must be OMITTED when it would be empty,
    never present-but-empty (PROTOCOL_AMENDMENT_005.md — found live in the
    formal pilot: a genuine zero-occurrence repeating group, e.g. Q3's
    'no medications' narrative, left QuestionnaireResponse.item=[] at the
    root, which HAPI's $validate correctly rejects — 'Array cannot be
    empty - the property should not be present if it has no values'; the
    clinical content was right, only the serialization was FHIR-invalid).
    Walks the whole tree bottom-up — not just the root — since any group
    node could in principle end up with no children, not only the
    top-level 'item' array this was first found on."""
    for child in node.get("item", []):
        _prune_empty_item_arrays(child)
    if "item" in node and not node["item"]:
        del node["item"]


def _group_key(group_path: Tuple[str, ...]) -> str:
    """Chave usada em SessionState.filled para um grupo REPETIDO — join do
    group_path completo (não só o linkId final), para não colidir se dois
    grupos repetidos aninhados em ramos diferentes tivessem o mesmo linkId
    final. Ver QuestionnaireResponseBuilder.build."""
    return ":".join(group_path)


class QuestionnaireResponseBuilder:
    """
    Constrói um recurso FHIR QuestionnaireResponse a partir de SessionState.filled
    + InterviewPlan — o artefato central da cadeia MDE (T2: SessionState -> QR).
    Função pura: sem I/O.

    PROTOCOL_AMENDMENT_003.md: slots cujo grupo estabelecedor repete
    (SlotSpec.group_repeats — ex.: 'medications' em Q3) NÃO são lidos de
    SessionState.filled[slot_id] como os demais. São lidos de
    SessionState.filled[_group_key(extraction_group_path)], que deve ser uma
    List[Dict[str, Any]] — uma ocorrência do grupo por entrada da lista,
    cada uma um dict {slot_id: valor} só com os slots respondidos NAQUELA
    ocorrência. Cada ocorrência vira um item de grupo NOVO (nunca reusa/
    memoiza um nó, ao contrário do caminho não-repetido abaixo) — é
    exatamente essa memoização (um nó só por group_path) que fazia
    QuestionnaireResponseBuilder produzir uma única instância de grupo
    mesmo quando o autor tentava representar duas.

    Limitação documentada, não escondida: só o nível de grupo mais aninhado
    de extraction_group_path pode repetir nesta versão — um grupo repetido
    aninhado DENTRO de outro grupo repetido não é suportado (não é o caso
    de nenhum Questionnaire deste projeto hoje).
    """

    def build(self, state: SessionState, plan: InterviewPlan, status: str = "completed") -> Dict[str, Any]:
        qr: Dict[str, Any] = {
            "resourceType": "QuestionnaireResponse",
            "status": status,
            "questionnaire": plan.profile_url,
            "authored": datetime.now(timezone.utc).isoformat(),
            "item": [],
        }

        # group_nodes: mapeia a tupla de group_path (prefixo, incluindo o próprio
        # grupo) para o dict do item de grupo já inserido na árvore, criado sob
        # demanda na primeira vez que um descendente precisa dele. Só para
        # grupos NÃO repetidos — grupos repetidos nunca são memoizados aqui
        # (ver _build_repeating_group_items abaixo).
        group_nodes: Dict[Tuple[str, ...], Dict[str, Any]] = {}

        def _group_node(path: Tuple[str, ...]) -> Dict[str, Any]:
            if path in group_nodes:
                return group_nodes[path]
            node = {"linkId": path[-1], "item": []}
            group_nodes[path] = node
            if len(path) == 1:
                qr["item"].append(node)
            else:
                parent = _group_node(path[:-1])
                parent["item"].append(node)
            return node

        def _leaf_item(slot, value: Any) -> Dict[str, Any]:
            values: List[Any] = value if isinstance(value, list) else [value]
            answer = [wrap_value_x(slot.type, v, slot.answer_options) for v in values]
            return {"linkId": slot.slot_id, "text": slot.label, "answer": answer}

        repeating_groups: Dict[Tuple[str, ...], List] = {}
        for slot in plan.slots:
            if slot.group_repeats:
                repeating_groups.setdefault(tuple(slot.extraction_group_path), []).append(slot)
                continue
            if slot.slot_id not in state.filled:
                continue  # itens não respondidos são omitidos, não emitidos vazios
            leaf_item = _leaf_item(slot, state.filled[slot.slot_id])
            if slot.group_path:
                _group_node(tuple(slot.group_path))["item"].append(leaf_item)
            else:
                qr["item"].append(leaf_item)

        for group_path, slots_in_group in repeating_groups.items():
            occurrences = state.filled.get(_group_key(group_path))
            if not occurrences:
                continue  # grupo repetido sem nenhuma ocorrência respondida — omitido, não vazio
            if not isinstance(occurrences, list):
                raise ValueError(
                    f"SessionState.filled['{_group_key(group_path)}']: grupo repetido "
                    f"'{group_path[-1]}' exige uma lista de ocorrências (uma dict por "
                    f"ocorrência), recebeu {type(occurrences).__name__}."
                )
            slot_by_id = {s.slot_id: s for s in slots_in_group}
            for occurrence in occurrences:
                group_node = {"linkId": group_path[-1], "item": []}
                for slot_id, value in occurrence.items():
                    slot = slot_by_id.get(slot_id)
                    if slot is None:
                        continue  # slot_id não pertence a este grupo — defensivo
                    group_node["item"].append(_leaf_item(slot, value))
                if len(group_path) == 1:
                    qr["item"].append(group_node)
                else:
                    _group_node(group_path[:-1])["item"].append(group_node)

        _prune_empty_item_arrays(qr)
        return qr
