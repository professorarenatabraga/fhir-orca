# app/src/services/fhir_value_codec.py
"""
Módulo puro (sem I/O) que centraliza a codificação/decodificação do padrão
polimórfico value[x]/answer[x] do FHIR (ex.: valueString, valueInteger,
valueCoding, answerBoolean...). Usado por PlanService (parse de 'initial' e
'enableWhen.answer[x]'), QuestionnaireResponseBuilder (montagem de 'answer[x]')
e ExtractionService (leitura de 'answer[x]' da QuestionnaireResponse).

Nota de spec: Questionnaire.item.enableWhen.answer[x] usa o prefixo 'answer',
enquanto initial[].value[x], answerOption[].value[x] e
QuestionnaireResponse.item.answer[].value[x] usam o prefixo 'value'. Essa
inconsistência é do próprio FHIR, não uma escolha de implementação — por isso
unwrap_value_x recebe 'prefix' como parâmetro.
"""
import logging
from typing import Any, Dict, List, Optional

from src.models.interview import AnswerOption

logger = logging.getLogger(__name__)

# item.type (FHIR) -> chave value[x] correspondente, para os tipos suportados
# por SlotType. 'choice'/'open-choice' não têm entrada fixa aqui porque
# dependem de haver (ou não) um AnswerOption casando — ver wrap_value_x.
FHIR_VALUE_X_BY_TYPE: Dict[str, str] = {
    "string": "valueString",
    "text": "valueString",
    "boolean": "valueBoolean",
    "decimal": "valueDecimal",
    "integer": "valueInteger",
    "date": "valueDate",
    "dateTime": "valueDateTime",
    "time": "valueTime",
    "url": "valueUri",
    "open-choice": "valueString",
}

_TRUTHY = {"true", "sim", "yes", "1"}
_FALSY = {"false", "não", "nao", "no", "0"}


def unwrap_value_x(container: Optional[Dict[str, Any]], prefix: str = "value") -> Any:
    """
    Acha a única chave '<prefix>X' em 'container' (ex.: valueString, valueCoding,
    ou answerCoding/answerBoolean quando prefix='answer') e retorna o escalar.
    Se o valor casado for um dict com 'code' (um Coding), retorna só o code.
    Retorna None se 'container' for vazio/None ou não houver chave casando.
    """
    if not container:
        return None
    for key, val in container.items():
        if key.startswith(prefix) and len(key) > len(prefix) and key[len(prefix)].isupper():
            if isinstance(val, dict) and "code" in val:
                return val.get("code")
            return val
    return None


def wrap_value_x(item_type: str, value: Any, answer_options: Optional[List[AnswerOption]] = None) -> Dict[str, Any]:
    """
    Constrói um único {valueX: ...} para um valor atômico, dado o tipo FHIR do
    slot. Faz casts defensivos: em caso de falha, degrada para valueString
    (nunca lança) e loga um aviso.
    """
    answer_options = answer_options or []

    if item_type == "integer":
        try:
            return {"valueInteger": int(value)}
        except (TypeError, ValueError):
            logger.warning("Valor '%r' não é um inteiro válido; usando valueString.", value)
            return {"valueString": str(value)}

    if item_type == "decimal":
        try:
            return {"valueDecimal": float(value)}
        except (TypeError, ValueError):
            logger.warning("Valor '%r' não é um decimal válido; usando valueString.", value)
            return {"valueString": str(value)}

    if item_type == "boolean":
        if isinstance(value, bool):
            return {"valueBoolean": value}
        if isinstance(value, str):
            v = value.strip().lower()
            if v in _TRUTHY:
                return {"valueBoolean": True}
            if v in _FALSY:
                return {"valueBoolean": False}
            logger.warning("Valor booleano '%s' não reconhecido; usando bool() padrão.", value)
        return {"valueBoolean": bool(value)}

    if item_type in ("choice", "open-choice"):
        v_str = value if isinstance(value, str) else str(value)
        match = None
        for opt in answer_options:
            if opt.code == v_str:
                match = opt
                break
        if match is None:
            for opt in answer_options:
                if (opt.display or "").strip().lower() == v_str.strip().lower():
                    match = opt
                    break
        if match is not None:
            # Campos ausentes (system/display) devem ficar de fora do dict, não
            # como JSON null — um Coding.system=null é rejeitado pelo parser
            # FHIR do HAPI ("This property must be a simple value, not a
            # Null"), descoberto ao vivo no smoke test com uma answerOption
            # sem system (ex.: 'answerOption: [{"valueString": "final"}]').
            coding = {"code": match.code}
            if match.system is not None:
                coding["system"] = match.system
            if match.display is not None:
                coding["display"] = match.display
            return {"valueCoding": coding}
        if answer_options and item_type == "choice":
            logger.warning("Valor '%s' não casa com nenhuma answer_option; usando valueString.", v_str)
        return {"valueString": v_str}

    key = FHIR_VALUE_X_BY_TYPE.get(item_type, "valueString")
    return {key: value}
