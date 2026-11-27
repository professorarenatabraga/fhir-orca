import logging
from typing import Any, Optional
from src.agents.agent_interface import AgentInterface
from src.models.interview import InterviewPlan, SessionState, SlotSpec
from src.agents.question_agent import QuestionAgent

logger = logging.getLogger(__name__)


def _as_number(v: Any) -> Optional[float]:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _compare_ordered(actual: Any, operator: str, expected: Any) -> bool:
    """
    Compara 'actual' e 'expected' para os operadores >, <, >=, <=. Tenta
    comparação numérica primeiro (cobre integer/decimal); se algum dos dois
    não for numérico, cai para comparação direta (funciona para datas
    ISO-8601 'AAAA-MM-DD', que comparam corretamente como string). Tipos
    incomparáveis retornam False com um warning, em vez de lançar.
    """
    a_num, e_num = _as_number(actual), _as_number(expected)
    left, right = (a_num, e_num) if (a_num is not None and e_num is not None) else (actual, expected)
    try:
        if operator == ">":
            return left > right
        if operator == "<":
            return left < right
        if operator == ">=":
            return left >= right
        if operator == "<=":
            return left <= right
    except TypeError:
        logger.warning("enableWhen: não foi possível comparar %r %s %r", actual, operator, expected)
    return False


class OrchestratorAgent(AgentInterface):
    """
    Decide o próximo slot obrigatório/pendente e fornece a 'pergunta' base.
    Agora usa QuestionAgent para gerar a pergunta com LLM (ou fallback).
    """

    def __init__(self, plan: InterviewPlan, question_agent: Optional[QuestionAgent] = None):
        self.plan = plan
        self._slot_index = {s.slot_id: s for s in plan.slots}
        self.question_agent = question_agent

    def _is_enabled(self, slot: SlotSpec, state: SessionState) -> bool:
        """Avalia slot.enable_when contra state.filled, respeitando enable_behavior."""
        if not slot.enable_when:
            return True

        results = []
        for cond in slot.enable_when:
            actual = state.filled.get(cond.question)
            if cond.operator == "exists":
                results.append((actual is not None) == bool(cond.answer))
            elif actual is None:
                # a pergunta de gate ainda não foi respondida -> condição não satisfeita.
                # (não usar 'actual != cond.answer' aqui: None != valor daria True e
                # habilitaria o slot precocemente)
                results.append(False)
            elif cond.operator == "=":
                results.append(actual == cond.answer)
            elif cond.operator == "!=":
                results.append(actual != cond.answer)
            elif cond.operator in (">", "<", ">=", "<="):
                results.append(_compare_ordered(actual, cond.operator, cond.answer))
            else:
                results.append(False)  # operador não suportado -> conservadoramente desabilitado

        return all(results) if slot.enable_behavior == "all" else any(results)

    def next_pending_slot(self, state: SessionState) -> Optional[SlotSpec]:
        for s in self.plan.slots:
            if s.required and s.slot_id not in state.filled and self._is_enabled(s, state):
                return s
        for s in self.plan.slots:
            if not s.required and s.slot_id not in state.filled and self._is_enabled(s, state):
                return s
        return None

    def is_complete(self, state: SessionState) -> bool:
        """
        Gate de conclusão real da entrevista. Não usar 'not state.pending' para
        isso: um slot desabilitado por enableWhen nunca é respondido e por isso
        nunca sai de 'pending', o que travaria para sempre qualquer
        Questionnaire com ramo condicional se 'pending' fosse usado como gate.
        """
        return self.next_pending_slot(state) is None

    async def execute(self, state: SessionState) -> dict:
        slot = self.next_pending_slot(state)
        if not slot:
            return {"done": True, "message": "Coleta concluída.", "next_slot": None}

        # Gera pergunta com LLM (se disponível) ou fallback ao label
        if self.question_agent:
            question = await self.question_agent.render(slot, previous_history=state.history)
        else:
            question = slot.prompt_template or f"Informe {slot.label or slot.slot_id}:"

        return {
            "done": False,
            "next_slot": slot.slot_id,
            "question": question,
            "slot_spec": slot.dict(),
        }
