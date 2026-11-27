# experiment/evaluator/combined.py
"""
Bridges the raw, three-way evaluator results (ExecutionStatus x
ConformanceStatus, models.py) into the booleans experiment/metrics/safety.py's
OutputOutcome expects (externally_structurally_accepted /
externally_terminology_accepted).

The bridge is a deliberate, documented POLICY DECISION, not an obvious
mechanical mapping — flagged explicitly because it affects every governance
metric downstream (Unsafe Persistence Rate, Delivered Conformance, PNPR):

    accepted = True   iff execution_status == COMPLETED and conformance_status == VALID
    accepted = False  for EVERY other case — INVALID, UNAVAILABLE, and FAILED alike.

This is conservative on purpose: OutputOutcome's booleans have no room for
'we don't know' (that is what the protocol's formulas call for — see
EXPERIMENT_PROTOCOL.md §5.5.2/§5.5.3a), so an evaluator that could not
determine conformance is treated the same as one that found a violation, for
the sole purpose of THOSE specific downstream metrics. The raw, three-way
verdict is NEVER discarded in the process, though: `evaluator_coverage`
below reports execution_status==COMPLETED as its own statistic, and every
ExternalStructuralResult/ExternalTerminologyResult keeps its full
issues/raw_output regardless of how it gets bridged here — a low
evaluator_coverage is a signal to investigate the evaluator/profile-package
setup, not something this module hides by folding it into "nonconformant".
"""
from statistics import mean
from typing import Optional, Sequence, Tuple, Union

from experiment.evaluator.models import ExecutionStatus, ExternalStructuralResult, ExternalTerminologyResult

EvaluatorResult = Union[ExternalStructuralResult, ExternalTerminologyResult]


def to_accepted_boolean(result: EvaluatorResult) -> bool:
    """A política conservadora descrita no docstring do módulo — usada por
    ambas as dimensões (estrutural e terminológica)."""
    return result.execution_status == ExecutionStatus.COMPLETED and result.conformant


def to_output_outcome_dimensions(
    structural: ExternalStructuralResult, terminology: Optional[ExternalTerminologyResult],
) -> Tuple[bool, bool]:
    """
    Retorna (externally_structurally_accepted, externally_terminology_accepted)
    prontos para popular experiment.metrics.safety.OutputOutcome.

    'terminology=None' significa "avaliação terminológica ainda não
    conectada" (§12 roadmap — o produto concreto não foi escolhido nesta
    fase) — levanta explicitamente em vez de inventar um valor, porque um
    default silencioso aqui (True ou False) contaminaria toda métrica de
    governança rio abaixo sem que ninguém percebesse a lacuna.
    """
    if terminology is None:
        raise ValueError(
            "to_output_outcome_dimensions: nenhum resultado terminológico fornecido — o avaliador "
            "terminológico independente ainda não está conectado (EXPERIMENT_PROTOCOL.md §12, item 3). "
            "Não inventar um veredito aqui: isso contaminaria Unsafe Persistence Rate/Delivered "
            "Conformance/Acceptance Coverage sem sinalização."
        )
    return to_accepted_boolean(structural), to_accepted_boolean(terminology)


def evaluator_coverage(results: Sequence[EvaluatorResult]) -> float:
    """Fração dos resultados do avaliador (de qualquer dimensão) com
    execution_status=COMPLETED — estatística operacional separada, nunca
    misturada nas métricas de conformidade/governança acima. Uma cobertura
    baixa é motivo para investigar o pacote de profiles/terminologia
    congelado, não para tratar 'não avaliado' como 'não-conformante'."""
    if not results:
        raise ValueError("evaluator_coverage: nenhum resultado fornecido")
    return mean(1.0 if r.execution_status == ExecutionStatus.COMPLETED else 0.0 for r in results)
