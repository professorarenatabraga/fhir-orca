# experiment/evaluator/terminology.py
"""
Independent terminology evaluator — the ABC (EXPERIMENT_PROTOCOL.md §12
roadmap step 3), deliberately kept decoupled from structural work so that
work wasn't blocked on choosing the concrete product/instance. It has since
been chosen: `terminology_hapi.py`'s `HapiTerminologyEvaluator`, run against
an isolated terminology instance (`terminology_instance/docker-compose.yml`).
Whatever implements this ABC MUST be architecturally decoupled from
Condition C's own runtime `TerminologyService`/`$validate-code` adapter —
same non-negotiable independence as structural.py's evaluator (§5.5.3), not
just 'a different config of the same thing'.
"""
from abc import ABC, abstractmethod
from typing import Optional

from experiment.evaluator.models import ExternalTerminologyResult


class ExternalTerminologyEvaluator(ABC):
    """Contrato mínimo — qualquer implementação concreta (§12 roadmap) tem
    que satisfazer isto. Assinatura espelha ConversationService/
    TerminologyService.validate_code em app/, DE PROPÓSITO, para que os
    dados de entrada sejam os mesmos — a independência exigida está na
    IMPLEMENTAÇÃO por trás desta interface (uma instância/adaptador
    diferente), não no formato dos dados trocados."""

    @abstractmethod
    def evaluate(
        self, value_set: str, system: Optional[str], code: Optional[str], display: Optional[str] = None,
    ) -> ExternalTerminologyResult:
        """Avalia um único Coding candidato contra um ValueSet — pura do
        ponto de vista do chamador (I/O fica encapsulado na implementação
        concreta). Deve preservar issues/raw_output completos mesmo quando
        conformance_status=INVALID ou execution_status!=COMPLETED — nunca
        resumir antes de devolver (mesma disciplina de structural.py)."""
        raise NotImplementedError
