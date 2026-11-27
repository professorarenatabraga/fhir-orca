import os
from typing import Optional, List

from langchain_openai import ChatOpenAI
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser

from src.agents.agent_interface import AgentInterface
from src.models.interview import SlotSpec

QUESTION_SYSTEM = """
Você é um entrevistador cordial e objetivo. Faça perguntas curtas, naturais e claras.
- Use o contexto recente para evitar repetir o que já foi dito.
- Se houver opções, ofereça-as no próprio enunciado (ex.: "CPF ou CNS?").
- Se houver dica de formato, inclua em parênteses (curta), ex.: "(AAAA-MM-DD)".
- Escreva APENAS a pergunta ao usuário (uma frase). Sem prefixos, listas ou explicações.
"""

def _format_hint(slot: SlotSpec) -> str:
    t = (slot.type or "").lower()
    fh = slot.format_hint
    sid = (slot.slot_id or "").lower()

    if t == "date":
        return "(AAAA-MM-DD)"
    if t == "datetime":
        return "(AAAA-MM-DDThh:mm:ss)"
    if fh == "email":
        return "(ex.: nome@dominio.com)"
    if fh == "phone":
        return "(ex.: +55 62 91234-5678)"
    if fh == "postalCode":
        return "(ex.: 75060-040 ou 75060040)"
    if fh == "cpf":
        return "(11 dígitos, só números)"
    if fh == "cns":
        return "(15 dígitos, só números)"
    if "latitude" in sid:
        return "(número decimal entre -90 e 90)"
    if "longitude" in sid:
        return "(número decimal entre -180 e 180)"
    return ""

def _options_hint(slot: SlotSpec) -> str:
    vs = getattr(slot, "value_set_url", None) or ""
    vs = vs.lower()

    # heurísticas simples
    if "sid/cpf" in vs or "sid/cns" in vs:
        return "CPF ou CNS"
    if "administrative-gender" in vs or "valueset-administrative-gender" in vs:
        return "Masculino, Feminino ou Outro"
    if "valueset-contact-point-system" in vs or "contact-point-system" in vs:
        return "telefone ou e-mail"
    return ""

class QuestionAgent(AgentInterface):
    def __init__(self, model: str = "gpt-4o-mini"):
        api_key = os.getenv("OPENAI_API_KEY")
        self.llm = ChatOpenAI(model=model, api_key=api_key, temperature=0.2) if api_key else None
        self.parser = StrOutputParser()

    def _options_text(self, slot: SlotSpec) -> str:
        """Prefere as opções reais (answerOption/answerValueSet resolvido) sobre
        a heurística _options_hint, que fica como fallback para ValueSets ainda
        não resolvidos (ex.: baseados em 'filter')."""
        if slot.answer_options:
            return "/".join(o.display or o.code for o in slot.answer_options)
        return _options_hint(slot)

    async def render(self, slot: SlotSpec, previous_history: Optional[List[dict]] = None) -> str:
        # fallback determinístico (sem LLM)
        if not self.llm:
            label = slot.label or slot.slot_id
            hint = _format_hint(slot)
            opts = self._options_text(slot)
            if opts and hint:
                return f"{label} {hint} ({opts})"
            if opts:
                return f"{label} ({opts})"
            if hint:
                return f"{label} {hint}"
            return label

        hist = previous_history or []
        last_turns = "\n".join(
            f"{m.get('from')}: {m.get('text')}" for m in hist[-6:]
            if isinstance(m, dict) and m.get("text")
        )

        label = slot.label or slot.slot_id
        hint = _format_hint(slot)
        opts = self._options_text(slot)

        extra = []
        if opts:
            extra.append(f"Opções: {opts}")
        if hint:
            extra.append(f"Dica de formato: {hint}")

        human = f"""
Campo:
- id: {slot.slot_id}
- rótulo: {label}
- tipo: {slot.type}
- obrigatório: {slot.required}
{('- ' + ' / '.join(extra)) if extra else ''}

Histórico recente (use para evitar soar repetitivo):
{last_turns or '—'}

Gere UMA pergunta natural e direta para coletar esse campo.
Inclua as opções e/ou a dica de formato quando cabível, em no máximo 20 palavras.
A resposta deve ser APENAS a pergunta (uma única frase).
""".strip()

        prompt = ChatPromptTemplate.from_messages([("system", QUESTION_SYSTEM), ("human", human)])
        chain = prompt | self.llm | self.parser
        return await chain.ainvoke({})

    async def execute(self, *args, **kwargs) -> dict:
        return {}
