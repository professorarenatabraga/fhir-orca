# app/src/agents/interaction_agent.py
import os
import json
import re
import logging
from langchain_openai import ChatOpenAI
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from src.agents.agent_interface import AgentInterface
from src.models.interview import SlotSpec, SlotAnswer
from src.services.validation_service import validate_value

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """
Você é um assistente que extrai e NORMALIZA valores para um campo (slot) FHIR do paciente.
- Deve responder SOMENTE com JSON no seguinte formato:
  {{ "value": <valor_bruto>, "normalized": <valor_normalizado_ou_nulo>, "confidence": 0.0-1.0 }}
- Se estiver incerto, deixe "normalized" nulo e "confidence" baixa.
- Para 'date': output AAAA-MM-DD.
- Para 'phone': inclua DDI+DDD se ausente (+55 se usuário no Brasil).
- Para 'gender' (code): mapear {{ "Feminino":"female", "Masculino":"male", "Outro":"other" }}.
- Não narre nada fora do JSON.
""".strip()

class InteractionAgent(AgentInterface):
    def __init__(self, model: str = "gpt-4o-mini"):
        self.llm = ChatOpenAI(
            model=model,
            api_key=os.getenv("OPENAI_API_KEY"),
            temperature=0,
        )

    def _safe_json_loads(self, raw: str, fallback_value: str) -> dict:
        try:
            return json.loads(raw)
        except Exception:
            pass
        try:
            start = raw.find("{")
            end = raw.rfind("}")
            if start != -1 and end != -1 and end > start:
                snippet = raw[start:end + 1]
                return json.loads(snippet)
        except Exception:
            pass
        logger.warning("Falha ao parsear JSON da LLM. Conteúdo bruto:\n%s", raw)
        return {"value": fallback_value, "normalized": None, "confidence": 0.0}

    async def extract(self, slot: SlotSpec, user_text: str) -> SlotAnswer:
        options_block = ""
        if slot.answer_options:
            opts_txt = ", ".join(
                f'{o.code} ("{o.display}")' if o.display else o.code
                for o in slot.answer_options
            )
            options_block = (
                f"\nOpções válidas (responda em 'normalized' com o CODE exato): {opts_txt}"
            )

        user_prompt = f"""
Campo: {slot.label or slot.slot_id}
Tipo: {slot.type}
Exemplos: {slot.examples}{options_block}
Entrada do usuário: "{user_text}"
Responda SOMENTE o JSON pedido.
""".strip()

        prompt = ChatPromptTemplate.from_messages(
            [("system", SYSTEM_PROMPT), ("human", user_prompt)]
        )
        chain = prompt | self.llm | StrOutputParser()

        raw = await chain.ainvoke({})  # sem variáveis de template
        obj = self._safe_json_loads(raw, user_text)

        # -----------------------------
        # Pós-processamento local (robustez)
        # -----------------------------
        value = obj.get("normalized") or obj.get("value")

        # 1) Normaliza datas "soltas" → AAAA-MM-DD
        if slot.type == "date" and isinstance(value, str):
            m = re.match(r"^\s*(\d{4})[-/](\d{1,2})[-/](\d{1,2})\s*$", value)
            if m:
                y, mo, d = m.groups()
                value = f"{int(y):04d}-{int(mo):02d}-{int(d):02d}"
                obj["normalized"] = value

        # Se o slot tem opções reais (answerOption/answerValueSet resolvido),
        # tenta "encaixar" o valor no code exato — por code primeiro, depois por
        # display (case-insensitive). É isso que garante que state.filled acabe
        # guardando um código FHIR de verdade (do qual dependem enableWhen,
        # validation_service e o valueCoding da QuestionnaireResponse).
        if slot.answer_options and isinstance(value, str):
            v_norm = value.strip().lower()
            matched = None
            for opt in slot.answer_options:
                if opt.code == value:
                    matched = opt.code
                    break
            if matched is None:
                for opt in slot.answer_options:
                    if (opt.display or "").strip().lower() == v_norm:
                        matched = opt.code
                        break
            if matched is not None:
                value = matched
                obj["normalized"] = value

        if slot.format_hint == "phone" and isinstance(value, str):
            digits = re.sub(r"\D", "", value)
            # tenta montar +DDI DDD XXXXXXXX/XXXXX-XXXX, assumindo BR se não houver DDI
            if digits.startswith("55"):
                ddi = "+55"
                rest = digits[2:]
            elif value.strip().startswith("+"):
                ddi = "+" + digits[:-11] if len(digits) > 11 else "+55"
                rest = digits[-11:]
            else:
                ddi = "+55"
                rest = digits
            if len(rest) in (10, 11):
                ddd, num = rest[:2], rest[2:]
                value = f"{ddi} {ddd} {num}"
                obj["normalized"] = value

        # validação
        errors = validate_value(slot, value)
        needs = len(errors) > 0

        return SlotAnswer(
            slot_id=slot.slot_id,
            value=obj.get("value"),
            normalized=value,
            confidence=float(obj.get("confidence", 0.0) or 0.0),
            needs_clarification=needs,
            warnings=errors,
        )

    async def execute(self, slot: SlotSpec, user_text: str) -> dict:
        ans = await self.extract(slot, user_text)
        if ans.needs_clarification:
            followup = (
                f"Há um problema: {', '.join(ans.warnings)}. "
                f"Por favor, corrija {slot.label or slot.slot_id}."
            )
        else:
            followup = "Valor registrado. Obrigado."

        return {
            "slot_id": ans.slot_id,
            "value": ans.value,
            "normalized": ans.normalized,
            "confidence": ans.confidence,
            "needs_clarification": ans.needs_clarification,
            "warnings": ans.warnings,
            "message": followup,
        }
