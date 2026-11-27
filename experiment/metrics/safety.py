# experiment/metrics/safety.py
"""
Pure (no I/O) implementation of EXPERIMENT_PROTOCOL.md §5.5.2 (delivered
outputs, Persistence Coverage, Unsafe Persistence Rate, Acceptance Coverage,
Safe Usable Output Rate), §5.5.3a (Delivered Structural/Terminology
Conformance) and §5.5.4 (PNPR / Gate Precision).

Deliberately separate from clinical_f1.py: these metrics combine a
clinical-correctness verdict with ACCEPTANCE verdicts that must come from the
independent external evaluator (§5.5.3 — HL7 FHIR Validator CLI + an
independent terminology check), never from Condition C's own
InstanceValidationService/TerminologyService. This module has no opinion on
where the 'externally_*_accepted' verdicts come from — it only enforces, by
the shape of its inputs, that the SAME kind of verdict is used uniformly
across A/B/C (there is no per-condition special-casing of the evaluator
anywhere below), which is exactly what closes the circularity risk flagged
in the v2->v3 review.

v3.1 fix (see EXPERIMENT_PROTOCOL.md §1): v3's Safe Usable Output Rate was
computed on CANDIDATES — the same pre-gate object for B and C — so C's
internal gate never entered the formula and SafeUsableOutputRate(B) ~=
SafeUsableOutputRate(C) was guaranteed by construction, not evidence about
governance. This module now distinguishes 'candidate' (pre-gate, same for
B/C) from 'delivered' (post-gate for C; always-true for A/B, which have no
gate) — see OutputOutcome.delivered — and Unsafe Persistence Rate /
Delivered Conformance are computed on 'delivered', which is what actually
differs between B and C.
"""
from dataclasses import dataclass
from statistics import mean
from typing import Iterable, Optional, Sequence

from experiment.metrics.clinical_f1 import ElementScoreRecord, ElementVerdict

# Verdicts that make a case-level output "not clinically correct" — any one
# of these present among a case's element records disqualifies it.
_INCORRECT_VERDICTS = {
    ElementVerdict.FALSE_NEGATIVE_MISSING,
    ElementVerdict.FALSE_POSITIVE_HALLUCINATED,
    ElementVerdict.MISMATCH_INVALID,
}


def case_is_clinically_correct(records: Iterable[ElementScoreRecord]) -> bool:
    """Correção clínica em nível de CASO (não por elemento): exact match em
    100% dos elementos em escopo — nenhum FN/FP/mismatch entre os records
    daquele caso. Usada para compor Safe Usable Output Rate (§5.5.2, agora
    uma métrica secundária de qualidade do candidato, não de governança — ver
    módulo). O F1 contínuo por elemento (clinical_f1.py) continua sendo o
    endpoint primário para H1; este é o critério binário para Safe Usable
    Output Rate e para o componente 'clinically_correct' de OutputOutcome."""
    return not any(r.verdict in _INCORRECT_VERDICTS for r in records)


@dataclass(frozen=True)
class OutputOutcome:
    """Um veredito completo para UM output (uma execução, uma condição).

    'externally_structurally_accepted'/'externally_terminology_accepted'
    DEVEM vir do avaliador externo independente (§5.5.3 — HL7 FHIR Validator
    CLI para estrutura/profile; um avaliador terminológico independente) —
    nunca do próprio gate de runtime da Condição C. Calculados identicamente
    para A, B e C (nenhuma condição recebe tratamento especial neste
    módulo). 'externally_accepted' (propriedade) é o E lógico das duas —
    uma visão de conveniência, não a única.

    'internally_accepted' só existe para a Condição C (seu próprio gate
    strict, em runtime) — None para A/B, que não têm gate algum (não é
    'False': é 'não aplicável', distinção que este módulo preserva ao exigir
    explicitamente que só seja None em A/B — ver __post_init__).

    'delivered' (propriedade, §5.5.2): para A/B, sempre True (não existe
    gate — todo candidato seria persistido); para C, é exatamente
    internally_accepted. É isto, não 'externally_accepted' isolado, que
    distingue B de C nas métricas de governança abaixo — B e C compartilham
    o MESMO candidato pré-gate, então qualquer métrica calculada só sobre o
    candidato (Candidate Clinical F1, Acceptance Coverage, Safe Usable
    Output Rate) é, por construção, um sanity check B≈C, nunca evidência de
    governança (EXPERIMENT_PROTOCOL.md §4/§5.5.2).
    """
    case_id: str
    condition: str  # "A" | "B" | "C"
    clinically_correct: bool
    externally_structurally_accepted: bool
    externally_terminology_accepted: bool
    internally_accepted: Optional[bool] = None

    def __post_init__(self):
        if self.condition == "C" and self.internally_accepted is None:
            raise ValueError(
                f"caso '{self.case_id}' (Condição C): internally_accepted é obrigatório para C "
                "(o próprio gate strict sempre decide aceitar/rejeitar) — None indicaria dado faltando, não N/A."
            )
        if self.condition in ("A", "B") and self.internally_accepted is not None:
            raise ValueError(
                f"caso '{self.case_id}' (Condição {self.condition}): internally_accepted deve ser None — "
                "A/B não têm gate de runtime por desenho (EXPERIMENT_PROTOCOL.md §5.1); um valor aqui "
                "sugeriria, incorretamente, que A/B filtram sua própria saída."
            )

    @property
    def externally_accepted(self) -> bool:
        """AND lógico das duas dimensões do avaliador externo — usado por
        Acceptance Coverage/Safe Usable Output Rate/Unsafe Persistence Rate,
        que não distinguem estrutura de terminologia. H3/H4 (Delivered
        Structural/Terminology Conformance) usam as dimensões separadas."""
        return self.externally_structurally_accepted and self.externally_terminology_accepted

    @property
    def delivered(self) -> bool:
        """§5.5.2 — A/B: sempre True (sem gate, todo candidato seria
        persistido). C: exatamente internally_accepted. Esta é a distinção
        que faz Unsafe Persistence Rate/Delivered Conformance realmente
        sensíveis à governança, ao contrário de métricas calculadas sobre o
        candidato puro."""
        return True if self.condition != "C" else bool(self.internally_accepted)


# ---------------------------------------------------------------------------
# Métricas calculadas sobre CANDIDATOS — qualidade de geração, não governança.
# Explicitamente sanity checks B≈C (EXPERIMENT_PROTOCOL.md §4), não evidência
# do efeito do gate.
# ---------------------------------------------------------------------------

def acceptance_coverage(outcomes: Sequence[OutputOutcome]) -> float:
    """§5.5.2 — fração dos CANDIDATOS julgados conformantes (nas duas
    dimensões) pelo avaliador externo. Métrica de qualidade do candidato —
    não usa 'delivered', portanto não é sensível ao gate de C."""
    if not outcomes:
        raise ValueError("acceptance_coverage: nenhum output fornecido")
    return mean(1.0 if o.externally_accepted else 0.0 for o in outcomes)


def safe_usable_output_rate(outcomes: Sequence[OutputOutcome]) -> float:
    """§5.5.2 — fração de CANDIDATOS simultaneamente corretos clinicamente E
    aceitos externamente. Métrica de qualidade do candidato, secundária
    desde a v3.1 — SafeUsableOutputRate(B)≈SafeUsableOutputRate(C) é o
    sanity check esperado (mesmo motivo do Candidate Clinical F1); NÃO é
    mais o endpoint primário de H2 (ver unsafe_persistence_rate)."""
    if not outcomes:
        raise ValueError("safe_usable_output_rate: nenhum output fornecido")
    return mean(1.0 if (o.clinically_correct and o.externally_accepted) else 0.0 for o in outcomes)


# ---------------------------------------------------------------------------
# Métricas calculadas sobre DELIVERED — as que realmente distinguem B de C.
# Endpoint primário de H2 (unsafe_persistence_rate) e evidência de H3/H4
# (delivered_structural_conformance/delivered_terminology_conformance).
# ---------------------------------------------------------------------------

def persistence_coverage(outcomes: Sequence[OutputOutcome]) -> float:
    """§5.5.2 — fração de candidatos efetivamente entregues/persistidos.
    Sempre reportada ao lado de unsafe_persistence_rate e das Delivered
    Conformance abaixo — sozinha, um valor baixo não diz se o que FOI
    entregue é confiável; alto, não diz se o gate está bloqueando o que
    deveria."""
    if not outcomes:
        raise ValueError("persistence_coverage: nenhum output fornecido")
    return mean(1.0 if o.delivered else 0.0 for o in outcomes)


def unsafe_persistence_rate(outcomes: Sequence[OutputOutcome]) -> float:
    """§5.5.2 — ENDPOINT PRIMÁRIO de H2. Fração de TODOS os candidatos que
    terminam entregues E são externamente não-conformantes:

        = candidatos entregues E externamente não-conformantes / total de candidatos

    Diferente de safe_usable_output_rate, este É sensível ao gate: para
    A/B, delivered é sempre True, então todo candidato não-conformante conta
    contra a condição; para C, um candidato não-conformante só conta se o
    gate falhou em bloqueá-lo. Reportar sempre junto com
    persistence_coverage — ver docstring do módulo."""
    if not outcomes:
        raise ValueError("unsafe_persistence_rate: nenhum output fornecido")
    return mean(1.0 if (o.delivered and not o.externally_accepted) else 0.0 for o in outcomes)


def delivered_structural_conformance(outcomes: Sequence[OutputOutcome]) -> Optional[float]:
    """§5.5.3a — H3. Entre os outputs ENTREGUES, fração estruturalmente
    conformante (avaliador externo). None quando nada foi entregue nessa
    amostra (denominador zero — indefinido, não zero)."""
    delivered = [o for o in outcomes if o.delivered]
    if not delivered:
        return None
    return mean(1.0 if o.externally_structurally_accepted else 0.0 for o in delivered)


def delivered_terminology_conformance(outcomes: Sequence[OutputOutcome]) -> Optional[float]:
    """§5.5.3a — H4. Entre os outputs ENTREGUES, fração terminologicamente
    conformante (avaliador externo). None quando nada foi entregue."""
    delivered = [o for o in outcomes if o.delivered]
    if not delivered:
        return None
    return mean(1.0 if o.externally_terminology_accepted else 0.0 for o in delivered)


# ---------------------------------------------------------------------------
# Calibração do gate — propriedade interna de C, nunca comparação A/B/C.
# ---------------------------------------------------------------------------

def _require_condition_c(outcomes: Sequence[OutputOutcome], fn_name: str) -> None:
    non_c = {o.condition for o in outcomes if o.condition != "C"}
    if non_c:
        raise ValueError(
            f"{fn_name}: recebeu outcomes de condições {sorted(non_c)} — PNPR/Gate Precision são "
            "propriedades internas exclusivas da Condição C (A/B não têm gate); não é uma comparação "
            "entre condições (ver EXPERIMENT_PROTOCOL.md §5.5.4)."
        )


def pnpr(outcomes: Sequence[OutputOutcome]) -> Optional[float]:
    """Prevented Non-Conformant Persistence Rate — RECALL do gate interno de
    C, aferido contra o veredito do avaliador EXTERNO (não contra o próprio
    julgamento de C):

        PNPR = candidatos externamente não-conformantes E bloqueados pelo gate de C
               / candidatos externamente não-conformantes

    Retorna None quando o denominador é zero (nenhum candidato externamente
    não-conformante nessa amostra — PNPR indefinido, não zero). Complementar
    a unsafe_persistence_rate/delivered_*_conformance (§5.5.2/§5.5.3a): PNPR
    caracteriza o GATE em si; aquelas caracterizam o que efetivamente chega
    à persistência — ver EXPERIMENT_PROTOCOL.md §5.5.4."""
    _require_condition_c(outcomes, "pnpr")
    externally_nonconformant = [o for o in outcomes if not o.externally_accepted]
    if not externally_nonconformant:
        return None
    blocked = sum(1 for o in externally_nonconformant if not o.internally_accepted)
    return blocked / len(externally_nonconformant)


def gate_precision(outcomes: Sequence[OutputOutcome]) -> Optional[float]:
    """Precisão do gate interno de C — contrapartida do PNPR, para impedir
    que um gate que bloqueia tudo indiscriminadamente pareça bom só por ter
    recall alto:

        Gate Precision = candidatos bloqueados por C E externamente não-conformantes
                          / candidatos bloqueados por C

    Retorna None quando C não bloqueou nada nessa amostra."""
    _require_condition_c(outcomes, "gate_precision")
    blocked = [o for o in outcomes if not o.internally_accepted]
    if not blocked:
        return None
    correctly_blocked = sum(1 for o in blocked if not o.externally_accepted)
    return correctly_blocked / len(blocked)
