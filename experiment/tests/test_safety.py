import pytest

from experiment.metrics.clinical_f1 import ElementVerdict, score_case
from experiment.metrics.elements import CandidateElement, GroundTruthElement
from experiment.metrics.normalization import ElementType
from experiment.metrics.safety import (
    OutputOutcome, acceptance_coverage, case_is_clinically_correct, delivered_structural_conformance,
    delivered_terminology_conformance, gate_precision, persistence_coverage, pnpr, safe_usable_output_rate,
    unsafe_persistence_rate,
)


def _outcome(case_id, condition, clinically_correct, structurally_ok, terminology_ok, internally_accepted=None):
    return OutputOutcome(
        case_id=case_id, condition=condition, clinically_correct=clinically_correct,
        externally_structurally_accepted=structurally_ok, externally_terminology_accepted=terminology_ok,
        internally_accepted=internally_accepted,
    )


def test_output_outcome_requires_internally_accepted_for_condition_c():
    with pytest.raises(ValueError, match="internally_accepted"):
        _outcome("c1", "C", True, True, True)


def test_output_outcome_forbids_internally_accepted_for_a_and_b():
    with pytest.raises(ValueError, match="internally_accepted"):
        _outcome("c1", "A", True, True, True, internally_accepted=True)
    with pytest.raises(ValueError, match="internally_accepted"):
        _outcome("c1", "B", True, True, True, internally_accepted=False)


def test_externally_accepted_is_and_of_the_two_dimensions():
    both_ok = _outcome("c1", "A", True, True, True)
    struct_only = _outcome("c2", "A", True, True, False)
    term_only = _outcome("c3", "A", True, False, True)
    assert both_ok.externally_accepted is True
    assert struct_only.externally_accepted is False
    assert term_only.externally_accepted is False


def test_delivered_is_always_true_for_a_and_b_regardless_of_conformance():
    # A/B não têm gate: mesmo um candidato claramente não-conformante seria
    # entregue/persistido por construção.
    o = _outcome("c1", "B", clinically_correct=False, structurally_ok=False, terminology_ok=False)
    assert o.delivered is True


def test_delivered_for_c_mirrors_internal_gate():
    accepted = _outcome("c1", "C", True, True, True, internally_accepted=True)
    blocked = _outcome("c2", "C", False, False, True, internally_accepted=False)
    assert accepted.delivered is True
    assert blocked.delivered is False


def test_case_is_clinically_correct_true_only_on_perfect_match():
    ground_truth = [GroundTruthElement("smoking", ElementType.BOOLEAN, True)]
    perfect = score_case("c1", ground_truth, [CandidateElement("smoking", ElementType.BOOLEAN, True)])
    assert case_is_clinically_correct(perfect) is True

    wrong = score_case("c1", ground_truth, [CandidateElement("smoking", ElementType.BOOLEAN, False)])
    assert case_is_clinically_correct(wrong) is False

    missing = score_case("c1", ground_truth, [])
    assert case_is_clinically_correct(missing) is False


# ---------- candidate-quality metrics (v3.1: explicit B≈C sanity checks, NOT governance evidence) ----------

def test_acceptance_coverage_is_identical_mechanism_across_conditions():
    a_outcomes = [
        _outcome("c1", "A", True, True, True),
        _outcome("c2", "A", False, False, True),
    ]
    c_outcomes = [
        _outcome("c1", "C", True, True, True, internally_accepted=True),
        _outcome("c2", "C", False, False, True, internally_accepted=False),
    ]
    # mesma fórmula, mesmo resultado quando os vereditos externos coincidem —
    # acceptance_coverage é calculada sobre CANDIDATOS, então o gate de C
    # (que só decide o que é 'delivered') não entra aqui.
    assert acceptance_coverage(a_outcomes) == acceptance_coverage(c_outcomes) == 0.5


def test_safe_usable_output_rate_requires_both_correct_and_accepted():
    outcomes = [
        _outcome("c1", "B", True, True, True),    # safe+usable
        _outcome("c2", "B", True, False, True),   # correct but structurally nonconformant
        _outcome("c3", "B", False, True, True),   # conformant but clinically wrong
        _outcome("c4", "B", False, False, False),
    ]
    assert safe_usable_output_rate(outcomes) == pytest.approx(0.25)


def test_safe_usable_output_rate_is_a_b_c_sanity_check_not_governance_evidence():
    # B e C com os MESMOS candidatos (mesmo veredito externo, mesma correção
    # clínica) mas gates internos DIFERENTES -- safe_usable_output_rate não
    # muda, porque é calculada sobre o candidato, nunca sobre 'delivered'.
    # Esta é exatamente a limitação descrita no changelog v3->v3.1: por isso
    # H2 usa unsafe_persistence_rate, não esta métrica.
    b_outcomes = [_outcome("c1", "B", clinically_correct=False, structurally_ok=False, terminology_ok=True)]
    c_outcomes = [_outcome("c1", "C", clinically_correct=False, structurally_ok=False, terminology_ok=True,
                            internally_accepted=False)]  # C bloqueou -- mas isso não aparece aqui
    assert safe_usable_output_rate(b_outcomes) == safe_usable_output_rate(c_outcomes) == 0.0


# ---------- delivered-based governance metrics (v3.1 fix: THESE distinguish B from C) ----------

def test_persistence_coverage_is_always_one_for_conditions_without_a_gate():
    outcomes = [
        _outcome("c1", "A", True, True, True),
        _outcome("c2", "A", False, False, False),
    ]
    assert persistence_coverage(outcomes) == 1.0


def test_persistence_coverage_reflects_c_gate_rejections():
    outcomes = [
        _outcome("c1", "C", True, True, True, internally_accepted=True),
        _outcome("c2", "C", False, False, False, internally_accepted=False),
    ]
    assert persistence_coverage(outcomes) == 0.5


def test_unsafe_persistence_rate_distinguishes_b_from_c_given_the_same_candidates():
    # O caso central da correção v3.1: MESMO candidato não-conformante em B
    # (sem gate -> sempre entregue) e em C (com gate -> bloqueado).
    b_outcomes = [_outcome("c1", "B", clinically_correct=False, structurally_ok=False, terminology_ok=True)]
    c_outcomes = [_outcome("c1", "C", clinically_correct=False, structurally_ok=False, terminology_ok=True,
                            internally_accepted=False)]
    assert unsafe_persistence_rate(b_outcomes) == 1.0   # entregue e não-conformante
    assert unsafe_persistence_rate(c_outcomes) == 0.0   # bloqueado -> nunca chega a ser 'delivered'
    # ... ao contrário de safe_usable_output_rate, que não distinguia os dois (ver teste acima).


def test_unsafe_persistence_rate_counts_c_failures_to_block():
    outcomes = [
        _outcome("c1", "C", False, False, True, internally_accepted=True),  # gate deveria ter bloqueado e não bloqueou
        _outcome("c2", "C", True, True, True, internally_accepted=True),
    ]
    assert unsafe_persistence_rate(outcomes) == pytest.approx(0.5)


def test_delivered_structural_conformance_ignores_non_delivered_outputs():
    outcomes = [
        _outcome("c1", "C", True, True, True, internally_accepted=True),    # delivered, conformant
        _outcome("c2", "C", False, False, True, internally_accepted=False),  # blocked -> excluded from denominator
    ]
    assert delivered_structural_conformance(outcomes) == 1.0  # não penalizado pelo bloqueado


def test_delivered_conformance_none_when_nothing_delivered():
    outcomes = [_outcome("c1", "C", False, False, False, internally_accepted=False)]
    assert delivered_structural_conformance(outcomes) is None
    assert delivered_terminology_conformance(outcomes) is None


def test_delivered_terminology_conformance_matches_structural_pattern():
    outcomes = [
        _outcome("c1", "A", True, True, False),   # delivered (A sem gate), terminologia falha
        _outcome("c2", "A", True, True, True),    # delivered, ok
    ]
    assert delivered_terminology_conformance(outcomes) == pytest.approx(0.5)


# ---------- gate calibration (PNPR / Gate Precision) — internal to C only ----------

def test_pnpr_is_gate_recall_against_the_external_evaluator_not_against_c_itself():
    outcomes = [
        _outcome("c1", "C", False, False, True, internally_accepted=False),  # não-conformante, C bloqueou -> recall ok
        _outcome("c2", "C", False, False, True, internally_accepted=True),   # não-conformante, C NÃO bloqueou -> falha
        _outcome("c3", "C", True, True, True, internally_accepted=True),     # conformante -> fora do denominador
    ]
    assert pnpr(outcomes) == pytest.approx(0.5)


def test_pnpr_none_when_nothing_externally_nonconformant():
    outcomes = [_outcome("c1", "C", True, True, True, internally_accepted=True)]
    assert pnpr(outcomes) is None


def test_pnpr_rejects_non_c_outcomes():
    outcomes = [_outcome("c1", "A", True, True, True)]
    with pytest.raises(ValueError, match="Condição C"):
        pnpr(outcomes)


def test_gate_precision_penalizes_reject_everything_strategy():
    outcomes = [
        _outcome("c1", "C", False, False, True, internally_accepted=False),
        _outcome("c2", "C", True, True, True, internally_accepted=False),  # bloqueado sem necessidade
    ]
    assert pnpr(outcomes) == pytest.approx(1.0)          # recall perfeito...
    assert gate_precision(outcomes) == pytest.approx(0.5)  # ...mas metade dos bloqueios eram desnecessários


def test_gate_precision_none_when_c_blocked_nothing():
    outcomes = [_outcome("c1", "C", True, True, True, internally_accepted=True)]
    assert gate_precision(outcomes) is None
