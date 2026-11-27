import pytest

from src.models.interview import AnswerOption, InterviewPlan, SessionState, SlotSpec
from src.services.questionnaire_response_service import QuestionnaireResponseBuilder


def _plan(slots):
    return InterviewPlan(profile_url="http://example.org/fhir/Questionnaire/x|1.0", slots=slots)


def test_primitive_types_wrapped_correctly():
    plan = _plan([
        SlotSpec(slot_id="age", fhir_path="age", type="integer", label="Idade"),
    ])
    state = SessionState(session_id="s1", profile_url=plan.profile_url, filled={"age": "34"})

    qr = QuestionnaireResponseBuilder().build(state, plan)

    assert qr["resourceType"] == "QuestionnaireResponse"
    assert qr["questionnaire"] == plan.profile_url
    assert qr["item"] == [{"linkId": "age", "text": "Idade", "answer": [{"valueInteger": 34}]}]


def test_group_hierarchy_mirrors_group_path():
    plan = _plan([
        SlotSpec(slot_id="age", fhir_path="age", type="integer", label="Idade", group_path=["demografia"]),
    ])
    state = SessionState(session_id="s1", profile_url=plan.profile_url, filled={"age": "34"})

    qr = QuestionnaireResponseBuilder().build(state, plan)

    assert qr["item"] == [
        {"linkId": "demografia", "item": [
            {"linkId": "age", "text": "Idade", "answer": [{"valueInteger": 34}]},
        ]},
    ]


def test_choice_slot_produces_full_value_coding():
    opts = [AnswerOption(code="male", display="Masculino", system="http://hl7.org/fhir/administrative-gender")]
    plan = _plan([
        SlotSpec(slot_id="gender", fhir_path="gender", type="choice", label="Sexo", answer_options=opts),
    ])
    state = SessionState(session_id="s1", profile_url=plan.profile_url, filled={"gender": "male"})

    qr = QuestionnaireResponseBuilder().build(state, plan)

    assert qr["item"][0]["answer"] == [
        {"valueCoding": {"system": "http://hl7.org/fhir/administrative-gender", "code": "male", "display": "Masculino"}}
    ]


def test_unanswered_slot_is_absent_from_qr():
    plan = _plan([
        SlotSpec(slot_id="age", fhir_path="age", type="integer", label="Idade"),
        SlotSpec(slot_id="weight", fhir_path="weight", type="decimal", label="Peso"),
    ])
    state = SessionState(session_id="s1", profile_url=plan.profile_url, filled={"age": "34"})

    qr = QuestionnaireResponseBuilder().build(state, plan)

    link_ids = [it["linkId"] for it in qr["item"]]
    assert link_ids == ["age"]


# --- PROTOCOL_AMENDMENT_003.md: SessionState.filled -> QR para grupo repetido ---

def _medication_slots():
    return [
        SlotSpec(slot_id="med-name", fhir_path="med-name", type="string", label="Medicamento",
                 extraction_group_path=["medications"], group_repeats=True),
        SlotSpec(slot_id="med-dose", fhir_path="med-dose", type="integer", label="Dose",
                 extraction_group_path=["medications"], group_repeats=True),
    ]


def test_repeating_group_two_occurrences_become_two_sibling_group_items():
    plan = _plan(_medication_slots())
    state = SessionState(session_id="s1", profile_url=plan.profile_url, filled={
        "medications": [
            {"med-name": "losartan", "med-dose": 50},
            {"med-name": "metformin", "med-dose": 500},
        ],
    })

    qr = QuestionnaireResponseBuilder().build(state, plan)

    assert qr["item"] == [
        {"linkId": "medications", "item": [
            {"linkId": "med-name", "text": "Medicamento", "answer": [{"valueString": "losartan"}]},
            {"linkId": "med-dose", "text": "Dose", "answer": [{"valueInteger": 50}]},
        ]},
        {"linkId": "medications", "item": [
            {"linkId": "med-name", "text": "Medicamento", "answer": [{"valueString": "metformin"}]},
            {"linkId": "med-dose", "text": "Dose", "answer": [{"valueInteger": 500}]},
        ]},
    ]


def test_repeating_group_three_occurrences_no_cross_occurrence_bleed():
    plan = _plan(_medication_slots())
    state = SessionState(session_id="s1", profile_url=plan.profile_url, filled={
        "medications": [
            {"med-name": "losartan", "med-dose": 50},
            {"med-name": "metformin", "med-dose": 500},
            {"med-name": "simvastatin", "med-dose": 20},
        ],
    })

    qr = QuestionnaireResponseBuilder().build(state, plan)

    assert len(qr["item"]) == 3
    names = [
        next(it["answer"][0]["valueString"] for it in group["item"] if it["linkId"] == "med-name")
        for group in qr["item"]
    ]
    doses = [
        next(it["answer"][0]["valueInteger"] for it in group["item"] if it["linkId"] == "med-dose")
        for group in qr["item"]
    ]
    assert names == ["losartan", "metformin", "simvastatin"]
    assert doses == [50, 500, 20]


def test_repeating_group_missing_from_filled_is_omitted_not_empty():
    """PROTOCOL_AMENDMENT_005.md: found live in the formal pilot — this
    test's own name always claimed 'omitted, not empty', but the assertion
    below used to check `qr["item"] == []`, which IS the bug (a present-
    but-empty array), not what FHIR JSON requires (the key absent
    entirely). HAPI's $validate correctly rejects `item: []` — 'Array
    cannot be empty - the property should not be present if it has no
    values' — confirmed live against Q3's own 'no medications' pilot case."""
    plan = _plan(_medication_slots())
    state = SessionState(session_id="s1", profile_url=plan.profile_url, filled={})

    qr = QuestionnaireResponseBuilder().build(state, plan)

    assert "item" not in qr


def test_qr_with_no_slots_filled_at_all_omits_item_key():
    """O caso raiz exato do achado ao vivo: nenhum slot não-repetido
    respondido E o único grupo repetido do questionário sem ocorrências —
    QuestionnaireResponse inteira sem 'item'."""
    plan = _plan(_medication_slots())
    state = SessionState(session_id="s1", profile_url=plan.profile_url, filled={})

    qr = QuestionnaireResponseBuilder().build(state, plan)

    assert "item" not in qr
    assert qr["resourceType"] == "QuestionnaireResponse"  # o resto da QR continua normal


def test_empty_repeating_group_alongside_other_answered_content_only_own_key_pruned():
    """Um grupo repetido vazio ao lado de conteúdo respondido normalmente —
    só o 'item' do que ficaria vazio some; o resto da árvore é intocado."""
    plan = _plan(_medication_slots() + [
        SlotSpec(slot_id="age", fhir_path="age", type="integer", label="Idade"),
    ])
    state = SessionState(session_id="s1", profile_url=plan.profile_url, filled={"age": "34"})
    # 'medications' ausente de filled -> zero ocorrências, mas 'age' está presente.

    qr = QuestionnaireResponseBuilder().build(state, plan)

    assert qr["item"] == [{"linkId": "age", "text": "Idade", "answer": [{"valueInteger": 34}]}]


def test_nested_group_that_ends_up_empty_has_its_own_item_key_pruned():
    """Grupo aninhado (não só a raiz) que fica sem filhos também não pode
    ficar com 'item': [] — testa _prune_empty_item_arrays diretamente,
    não só através do fluxo normal de build() (que hoje nunca cria um nó
    sem imediatamente popular um filho)."""
    from src.services.questionnaire_response_service import _prune_empty_item_arrays

    tree = {"linkId": "root", "item": [
        {"linkId": "outer", "item": [
            {"linkId": "inner-empty", "item": []},
            {"linkId": "leaf", "answer": [{"valueString": "x"}]},
        ]},
        {"linkId": "all-empty", "item": []},
    ]}

    _prune_empty_item_arrays(tree)

    assert "item" not in tree["item"][0]["item"][0]  # inner-empty perdeu 'item'
    assert tree["item"][0]["item"][1] == {"linkId": "leaf", "answer": [{"valueString": "x"}]}  # leaf intocado
    assert "item" not in tree["item"][1]  # all-empty perdeu 'item'
    assert tree["item"][0]["linkId"] == "outer"  # outer preserva os filhos restantes (não ficou vazio)


def test_repeating_group_non_list_value_raises_not_silently_coerced():
    plan = _plan(_medication_slots())
    state = SessionState(session_id="s1", profile_url=plan.profile_url,
                          filled={"medications": {"med-name": "losartan"}})

    with pytest.raises(ValueError, match="lista de ocorrências"):
        QuestionnaireResponseBuilder().build(state, plan)


def test_non_repeating_group_still_memoizes_single_node_regression():
    """Regressão: um grupo NÃO repetido continua produzindo um único nó,
    mesmo com múltiplos slots — o comportamento de antes do Amendment 003."""
    plan = _plan([
        SlotSpec(slot_id="bp-value", fhir_path="bp-value", type="integer", label="PA", group_path=["vitals"]),
        SlotSpec(slot_id="bp-status", fhir_path="bp-status", type="string", label="Status", group_path=["vitals"]),
    ])
    state = SessionState(session_id="s1", profile_url=plan.profile_url,
                          filled={"bp-value": 120, "bp-status": "final"})

    qr = QuestionnaireResponseBuilder().build(state, plan)

    assert len(qr["item"]) == 1
    assert qr["item"][0]["linkId"] == "vitals"
    assert len(qr["item"][0]["item"]) == 2
