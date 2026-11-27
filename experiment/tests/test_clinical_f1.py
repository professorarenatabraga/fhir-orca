import pytest

from experiment.metrics.clinical_f1 import (
    ElementVerdict, breakdown_by_element_type, ground_truth_in_scope_count, hallucinated_element_rate,
    invalid_element_rate, macro_f1, micro_f1, missing_element_rate, precision_recall_f1, score_case,
)
from experiment.metrics.elements import CandidateElement, GroundTruthElement, MissingnessState, compose_element_id
from experiment.metrics.normalization import ElementType


def gt(element_id, element_type, value, state=MissingnessState.PRESENT_VALUE, expected_absent=False):
    return GroundTruthElement(element_id, element_type, value, state, expected_absent)


def cand(element_id, element_type, value):
    return CandidateElement(element_id, element_type, value)


def _verdicts(records):
    return {(r.element_id, r.verdict) for r in records}


def test_perfect_match_is_all_true_positive():
    ground_truth = [gt("smoking", ElementType.BOOLEAN, True), gt("birthDate", ElementType.DATE, "1978-04-11")]
    candidates = [cand("smoking", ElementType.BOOLEAN, "sim"), cand("birthDate", ElementType.DATE, "11/04/1978")]
    records = score_case("case-1", ground_truth, candidates)
    assert _verdicts(records) == {("smoking", ElementVerdict.TRUE_POSITIVE), ("birthDate", ElementVerdict.TRUE_POSITIVE)}
    p, r, f1 = precision_recall_f1(records)
    assert (p, r, f1) == (1.0, 1.0, 1.0)


def test_missing_candidate_element_is_false_negative():
    ground_truth = [gt("smoking", ElementType.BOOLEAN, True)]
    records = score_case("case-1", ground_truth, [])
    assert _verdicts(records) == {("smoking", ElementVerdict.FALSE_NEGATIVE_MISSING)}
    p, r, f1 = precision_recall_f1(records)
    assert (p, r, f1) == (0.0, 0.0, 0.0)


def test_hallucinated_candidate_element_is_false_positive():
    ground_truth = [gt("smoking", ElementType.BOOLEAN, True)]
    candidates = [cand("smoking", ElementType.BOOLEAN, True), cand("alcohol_use", ElementType.TEXT, "occasional")]
    records = score_case("case-1", ground_truth, candidates)
    assert _verdicts(records) == {
        ("smoking", ElementVerdict.TRUE_POSITIVE),
        ("alcohol_use", ElementVerdict.FALSE_POSITIVE_HALLUCINATED),
    }
    p, r, f1 = precision_recall_f1(records)
    assert p == 0.5 and r == 1.0


def test_not_mentioned_ground_truth_excluded_from_scope():
    ground_truth = [
        gt("smoking", ElementType.BOOLEAN, True),
        gt("alcohol_use", ElementType.TEXT, None, state=MissingnessState.NOT_MENTIONED),
    ]
    records = score_case("case-1", ground_truth, [cand("smoking", ElementType.BOOLEAN, True)])
    assert len(records) == 1
    assert records[0].element_id == "smoking"


def test_candidate_value_for_not_mentioned_element_is_still_hallucination():
    # NOT_MENTIONED está fora de escopo, mas se o candidato ainda assim
    # produzir um valor ali, isso é uma alucinação (inventou informação sem
    # lastro na narrativa) — não um 'match de sorte'.
    ground_truth = [
        gt("smoking", ElementType.BOOLEAN, True),
        gt("alcohol_use", ElementType.TEXT, None, state=MissingnessState.NOT_MENTIONED),
    ]
    candidates = [cand("smoking", ElementType.BOOLEAN, True), cand("alcohol_use", ElementType.TEXT, "occasional")]
    records = score_case("case-1", ground_truth, candidates)
    assert _verdicts(records) == {
        ("smoking", ElementVerdict.TRUE_POSITIVE),
        ("alcohol_use", ElementVerdict.FALSE_POSITIVE_HALLUCINATED),
    }


def test_wrong_value_is_mismatch_invalid_counting_as_both_fp_and_fn():
    ground_truth = [gt("smoking_years", ElementType.NUMERIC, 18)]
    candidates = [cand("smoking_years", ElementType.NUMERIC, 5)]
    records = score_case("case-1", ground_truth, candidates)
    assert _verdicts(records) == {("smoking_years", ElementVerdict.MISMATCH_INVALID)}
    p, r, f1 = precision_recall_f1(records)
    assert (p, r, f1) == (0.0, 0.0, 0.0)  # tp=0, fp=1, fn=1


def test_malformed_candidate_value_is_mismatch_invalid_not_a_crash():
    ground_truth = [gt("smoking", ElementType.BOOLEAN, True)]
    candidates = [cand("smoking", ElementType.BOOLEAN, "talvez")]  # não está em BOOLEAN_LOOKUP
    records = score_case("case-1", ground_truth, candidates)
    assert _verdicts(records) == {("smoking", ElementVerdict.MISMATCH_INVALID)}


def test_expected_absent_correctly_empty_is_not_counted_in_prf1():
    ground_truth = [
        gt("smoking", ElementType.BOOLEAN, True),
        gt("secondary_diagnosis", ElementType.CODING, None, expected_absent=True),
    ]
    records = score_case("case-1", ground_truth, [cand("smoking", ElementType.BOOLEAN, True)])
    assert _verdicts(records) == {
        ("smoking", ElementVerdict.TRUE_POSITIVE),
        ("secondary_diagnosis", ElementVerdict.CORRECT_ABSENT),
    }
    p, r, f1 = precision_recall_f1(records)
    assert (p, r, f1) == (1.0, 1.0, 1.0)  # CORRECT_ABSENT não entra no denominador


# --- PROTOCOL_AMENDMENT_004.md: denominador zero quando G e C são ambos vazios ---

def test_empty_ground_truth_and_empty_candidate_is_perfect_match():
    """'nenhum medicamento' corretamente extraído como 'nenhum medicamento'
    (ex.: Q3's case-104) — correspondência perfeita, não 'nada a medir'."""
    records = score_case("case-1", [], [])
    assert records == []
    p, r, f1 = precision_recall_f1(records)
    assert (p, r, f1) == (1.0, 1.0, 1.0)


def test_empty_ground_truth_with_all_expected_absent_correctly_empty_is_perfect_match():
    """Mesmo caso, mas via expected_absent (só CORRECT_ABSENT records, nenhum
    TP) — TP=FP=FN=0 igualmente, mesma exceção se aplica."""
    ground_truth = [gt("secondary_diagnosis", ElementType.CODING, None, expected_absent=True)]
    records = score_case("case-1", ground_truth, [])
    assert _verdicts(records) == {("secondary_diagnosis", ElementVerdict.CORRECT_ABSENT)}
    p, r, f1 = precision_recall_f1(records)
    assert (p, r, f1) == (1.0, 1.0, 1.0)


def test_empty_ground_truth_with_nonempty_candidate_stays_zero_f1_pure_hallucination():
    """G vazio, C não-vazio — a exceção acima NÃO se aplica; permanece
    F1=0.0 e o elemento produzido conta como alucinação, inalterado desde
    antes deste amendment."""
    records = score_case("case-1", [], [cand("unexpected_medication", ElementType.CODING, {"system": "x", "code": "y"})])
    assert _verdicts(records) == {("unexpected_medication", ElementVerdict.FALSE_POSITIVE_HALLUCINATED)}
    p, r, f1 = precision_recall_f1(records)
    assert (p, r, f1) == (0.0, 0.0, 0.0)


def test_macro_f1_no_longer_penalizes_a_correctly_empty_case_among_others():
    empty_case_records = score_case("case-empty", [], [])
    normal_case_records = score_case("case-normal", [gt("smoking", ElementType.BOOLEAN, True)], [cand("smoking", ElementType.BOOLEAN, True)])
    assert macro_f1({"case-empty": empty_case_records, "case-normal": normal_case_records}) == pytest.approx(1.0)


def test_expected_absent_but_candidate_produced_a_value_is_hallucination():
    ground_truth = [gt("secondary_diagnosis", ElementType.CODING, None, expected_absent=True)]
    candidates = [cand("secondary_diagnosis", ElementType.CODING, "http://snomed.info/sct|123")]
    records = score_case("case-1", ground_truth, candidates)
    assert _verdicts(records) == {("secondary_diagnosis", ElementVerdict.FALSE_POSITIVE_HALLUCINATED)}


def test_duplicate_ground_truth_element_id_raises():
    ground_truth = [gt("smoking", ElementType.BOOLEAN, True), gt("smoking", ElementType.BOOLEAN, False)]
    with pytest.raises(ValueError, match="duplicado"):
        score_case("case-1", ground_truth, [])


def test_duplicate_candidate_element_id_raises():
    ground_truth = [gt("smoking", ElementType.BOOLEAN, True)]
    candidates = [cand("smoking", ElementType.BOOLEAN, True), cand("smoking", ElementType.BOOLEAN, False)]
    with pytest.raises(ValueError, match="duplicado"):
        score_case("case-1", ground_truth, candidates)


# ---------- macro vs micro (regressão direta do achado da revisão: casos com
# muitos elementos não podem dominar o macro-F1) ----------

def test_macro_f1_weights_each_case_equally_regardless_of_element_count():
    # caso pequeno: 100% correto (1 elemento)
    small_case = score_case("small", [gt("a", ElementType.BOOLEAN, True)], [cand("a", ElementType.BOOLEAN, True)])
    # caso grande: 0% correto (10 elementos, todos ausentes)
    big_gt = [gt(f"e{i}", ElementType.NUMERIC, i) for i in range(10)]
    big_case = score_case("big", big_gt, [])

    records_by_case = {"small": small_case, "big": big_case}
    # macro: média(1.0, 0.0) = 0.5 — não deve ser puxado pelo caso com 10x mais elementos
    assert macro_f1(records_by_case) == pytest.approx(0.5)

    all_records = small_case + big_case
    # micro: agrega TP/FP/FN primeiro — tp=1, fn=10 -> recall baixo, dominado pelo caso grande
    assert micro_f1(all_records) < macro_f1(records_by_case)


def test_breakdown_by_element_type_isolates_types():
    records = (
        score_case("c1", [gt("smoking", ElementType.BOOLEAN, True)], [cand("smoking", ElementType.BOOLEAN, True)])
        + score_case("c1b", [gt("age", ElementType.NUMERIC, 40)], [cand("age", ElementType.NUMERIC, 41)])
    )
    breakdown = breakdown_by_element_type(records)
    assert breakdown[ElementType.BOOLEAN] == (1.0, 1.0, 1.0)
    assert breakdown[ElementType.NUMERIC] == (0.0, 0.0, 0.0)


def test_rates_use_ground_truth_in_scope_as_denominator_never_including_hallucinations():
    ground_truth = [gt("smoking", ElementType.BOOLEAN, True), gt("birthDate", ElementType.DATE, "1978-04-11")]
    candidates = [cand("smoking", ElementType.BOOLEAN, True), cand("unexpected_field", ElementType.TEXT, "x")]
    records = score_case("case-1", ground_truth, candidates)
    assert ground_truth_in_scope_count(records) == 2  # smoking (TP) + birthDate (FN) — não conta 'unexpected_field'
    assert hallucinated_element_rate(records) == pytest.approx(0.5)  # 1 alucinação / 2 elementos em escopo
    assert missing_element_rate(records) == pytest.approx(0.5)       # birthDate ausente / 2
    assert invalid_element_rate(records) == 0.0


def test_rates_are_zero_not_crash_when_no_ground_truth_in_scope():
    records = score_case("case-1", [gt("x", ElementType.TEXT, None, state=MissingnessState.NOT_MENTIONED)], [])
    assert hallucinated_element_rate(records) == 0.0
    assert missing_element_rate(records) == 0.0
    assert invalid_element_rate(records) == 0.0


# ---------- identidade de instância de recurso (regressão pedida na revisão:
# Q3/MedicationStatement repete recursos — o mesmo element path em duas
# instâncias distintas NUNCA pode colidir num único element_id) ----------

def test_repeated_resource_instances_are_scored_independently_not_collided():
    med_0 = compose_element_id("MedicationStatement.medication", resource_instance=0)
    med_1 = compose_element_id("MedicationStatement.medication", resource_instance=1)
    ground_truth = [
        gt(med_0, ElementType.CODING, "http://www.nlm.nih.gov/research/umls/rxnorm|979480"),  # losartan
        gt(med_1, ElementType.CODING, "http://www.nlm.nih.gov/research/umls/rxnorm|6809"),     # metformin
    ]
    # candidato acerta a instância 0, erra a instância 1 (troca por outro código) —
    # se as duas colidissem no mesmo element_id, isso seria mascarado.
    candidates = [
        cand(med_0, ElementType.CODING, "http://www.nlm.nih.gov/research/umls/rxnorm|979480"),
        cand(med_1, ElementType.CODING, "http://www.nlm.nih.gov/research/umls/rxnorm|999999"),
    ]
    records = score_case("case-med", ground_truth, candidates)
    assert _verdicts(records) == {
        (med_0, ElementVerdict.TRUE_POSITIVE),
        (med_1, ElementVerdict.MISMATCH_INVALID),
    }
    p, r, f1 = precision_recall_f1(records)
    assert (p, r, f1) == (0.5, 0.5, 0.5)  # tp=1, fp=1, fn=1


def test_omitting_resource_instance_context_collides_and_is_caught_not_silently_merged():
    # regressão negativa: SEM compose_element_id (ou equivalente), duas
    # instâncias repetidas usando o MESMO path colidem no mesmo element_id —
    # o guard de duplicata de score_case tem que pegar isso, nunca mesclar
    # silenciosamente as duas respostas em uma só.
    bare_path = "MedicationStatement.medication"
    ground_truth = [
        gt(bare_path, ElementType.CODING, "http://www.nlm.nih.gov/research/umls/rxnorm|979480"),
        gt(bare_path, ElementType.CODING, "http://www.nlm.nih.gov/research/umls/rxnorm|6809"),
    ]
    with pytest.raises(ValueError, match="duplicado"):
        score_case("case-med-bad", ground_truth, [])
