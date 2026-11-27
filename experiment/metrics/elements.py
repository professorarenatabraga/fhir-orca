# experiment/metrics/elements.py
"""
Pure data model for one scoring unit: a single clinical element within one
case, either from ground truth or from a system's candidate output.
Implements EXPERIMENT_PROTOCOL.md §5.4's missingness taxonomy.
"""
from dataclasses import dataclass
from enum import Enum
from typing import Any, Optional

from experiment.metrics.normalization import ElementType


class MissingnessState(str, Enum):
    """Estado de um GroundTruthElement — nunca inferido, sempre declarado
    explicitamente na autoria do caso (EXPERIMENT_PROTOCOL.md §5.4)."""

    # Um valor explícito é afirmado — inclui uma negativa explícita
    # ("nunca fui fumante" -> smoking=false) que é, ela mesma, um valor
    # presente, não uma ausência.
    PRESENT_VALUE = "present-value"
    # Subcaso de PRESENT_VALUE rastreado separadamente para o cruzamento com
    # o estrato linguístico "Negation" (§5.3) — sempre um valor no escopo da
    # escoragem, nunca excluído do denominador.
    EXPLICIT_NEGATION = "explicit-negation"
    # Genuinamente ausente da narrativa por desenho (estrato "Absent
    # information", §5.3) — EXCLUÍDO do denominador de F1 do caso, a menos
    # que expected_absent=True (ver GroundTruthElement).
    NOT_MENTIONED = "not-mentioned"


IN_SCOPE_STATES = {MissingnessState.PRESENT_VALUE, MissingnessState.EXPLICIT_NEGATION}


def compose_element_id(element_path: str, resource_instance: object = None) -> str:
    """
    Constrói um element_id que inclui contexto de instância de recurso —
    OBRIGATÓRIO para recursos que repetem (EXPERIMENT_PROTOCOL.md §5.5.1: 'a
    identidade de um elemento para escoragem é (resource instance, element
    path, normalized value), nunca (element path, value) puro'). Sem isso,
    'MedicationStatement[0].medication' e 'MedicationStatement[1].medication'
    colidiriam no mesmo element_id — relevante a partir de Q3 (histórico
    medicamentoso, com múltiplos MedicationStatement por caso).

    'resource_instance' é qualquer identificador estável da instância dentro
    do caso (índice de repetição, um id lógico do caso de teste, etc.) —
    None é aceito para elementos que genuinamente não repetem (ex.: Patient
    único por caso), produzindo o element_path puro.

    Não valida unicidade (isso é responsabilidade de score_case, que already
    levanta ValueError em element_id duplicado) — só fornece uma convenção
    única e testada para o chamador não reinventar concatenação de string.
    """
    if resource_instance is None:
        return element_path
    return f"{element_path}[{resource_instance}]"


@dataclass(frozen=True)
class GroundTruthElement:
    """Um elemento clínico esperado para um caso. 'element_id' é um
    identificador estável (ex.: slot_id ou FHIR element path) — comparável
    entre ground truth e candidato só quando os dois usam o MESMO id.

    Para recursos que repetem (ex.: múltiplos MedicationStatement num mesmo
    caso, a partir de Q3), 'element_id' PRECISA incluir contexto de
    instância — use compose_element_id(path, resource_instance) em vez de
    apenas o FHIR element path. Um element_id que colide entre duas
    instâncias distintas é tratado como erro (score_case levanta
    ValueError), nunca mesclado silenciosamente.

    'expected_absent': caso raro em que o valor CORRETO é a ausência explícita
    de informação (ex.: um 'dataAbsentReason' esperado) — distinto de
    NOT_MENTIONED (que é excluído da escoragem, não algo a acertar). Quando
    True, o elemento fica no escopo, mas conta como certo apenas se o
    candidato também não produzir valor para esse element_id; um valor
    produzido nesse caso é um falso positivo (alucinação), nunca um match.
    """
    element_id: str
    element_type: ElementType
    value: Any
    state: MissingnessState = MissingnessState.PRESENT_VALUE
    expected_absent: bool = False

    def __post_init__(self):
        if self.expected_absent and self.state == MissingnessState.NOT_MENTIONED:
            raise ValueError(
                f"'{self.element_id}': expected_absent=True é incompatível com state=NOT_MENTIONED "
                "(NOT_MENTIONED já significa 'fora de escopo'; expected_absent é 'em escopo, valor correto é nada')."
            )
        if self.state in IN_SCOPE_STATES and not self.expected_absent and self.value is None:
            raise ValueError(
                f"'{self.element_id}': state={self.state.value} exige um 'value' não-None "
                "(ausência genuína é NOT_MENTIONED, não um valor None dentro do escopo)."
            )


@dataclass(frozen=True)
class CandidateElement:
    """Um elemento efetivamente produzido por um sistema (A, B ou C) para um
    caso — 'candidato' no sentido do protocolo: capturado ANTES de qualquer
    gate de persistência (EXPERIMENT_PROTOCOL.md §5.5.1), nunca removido do
    conjunto por rejeição posterior."""
    element_id: str
    element_type: ElementType
    value: Any
