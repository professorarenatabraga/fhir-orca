# app/src/services/validation_service.py
import re
from datetime import date
from typing import Any
from src.models.interview import SlotSpec

def validate_value(slot: SlotSpec, value: Any) -> list[str]:
    errors: list[str] = []
    label = slot.label or slot.slot_id

    if slot.regex and isinstance(value, str):
        if not re.match(slot.regex, value):
            errors.append(f"Formato inválido para {label}")

    if slot.type in ("date", "dateTime") and isinstance(value, str):
        try:
            date_part = value.split("T", 1)[0]
            y, m, d = map(int, date_part.split("-"))
            dt = date(y, m, d)
            if dt > date.today():
                errors.append(f"{label} não pode ser uma data futura.")
        except Exception:
            errors.append(f"{label}: data inválida. Use AAAA-MM-DD.")

    if slot.type in ("choice", "open-choice") and slot.answer_options and isinstance(value, (str, int, float)):
        v = value if isinstance(value, str) else str(value)
        codes = {o.code for o in slot.answer_options}
        displays = {(o.display or "").strip().lower() for o in slot.answer_options if o.display}
        matches = v in codes or v.strip().lower() in displays
        if slot.type == "choice" and not matches:
            errors.append(f"Valor '{value}' não é uma opção válida para {label}.")
        # open-choice: texto livre é legítimo por definição, não gera erro.

    if slot.format_hint == "cpf" and isinstance(value, str):
        if not re.match(r"^\d{11}$", value):
            errors.append("CPF deve conter 11 dígitos (somente números).")

    if slot.format_hint == "postalCode" and isinstance(value, str):
        if not re.match(r"^\d{5}-?\d{3}$", value):
            errors.append("CEP deve ser 00000-000.")

    if slot.max_length and isinstance(value, str) and len(value) > slot.max_length:
        errors.append(f"{label} excede o tamanho máximo de {slot.max_length} caracteres.")

    return errors
