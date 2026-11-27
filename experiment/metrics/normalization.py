# experiment/metrics/normalization.py
"""
Pure (no I/O) canonicalization layer implementing EXPERIMENT_PROTOCOL.md §5.4's
formal element-comparison specification. Two raw values of a declared
ElementType are "equal" for scoring purposes iff their canonical forms are
equal — never via raw string/JSON equality.

Deliberately mirrors this repo's `app/src/services/*_codec.py`/`*_parser.py`
convention: pure functions, no network, no framework dependency, so the
metrics layer is unit-testable without a live LLM/FHIR/terminology server.

Canonicalization table (protocol §5.4):
  date / dateTime -> ISO 8601 date/datetime, compared as dates, not strings.
  boolean         -> fixed, versioned lookup table (see BOOLEAN_LOOKUP).
  Coding/CodeableConcept -> 'system|code' (display is NEVER part of equality —
                            same rule already used by terminology_service.py
                            in the production codebase: display divergence is
                            reported separately, not scored as nonconformant).
  Quantity        -> (value, UCUM unit) tuple; numeric equality after parsing,
                     never string comparison ('120' == '120.0').
  free text       -> trimmed + casefolded exact match.
"""
import re
from dataclasses import dataclass
from datetime import date, datetime
from enum import Enum
from typing import Any, Optional, Tuple, Union


class ElementType(str, Enum):
    DATE = "date"
    BOOLEAN = "boolean"
    CODING = "coding"
    QUANTITY = "quantity"
    NUMERIC = "numeric"
    TEXT = "text"


class NormalizationError(ValueError):
    """Raised when a raw value cannot be canonicalized under its declared
    ElementType — this is a data-quality problem in the case/output being
    scored, never silently coerced to a default (that would hide exactly the
    kind of invalid-element condition §5.5.5 exists to measure)."""


# ---------------------------------------------------------------------------
# boolean — fixed, versioned lookup table (frozen alongside the dataset per
# EXPERIMENT_PROTOCOL.md §5.7a; extend deliberately, never implicitly).
# ---------------------------------------------------------------------------
BOOLEAN_LOOKUP = {
    "true": True, "false": False,
    "sim": True, "não": False, "nao": False,
    "yes": True, "no": False,
    "1": True, "0": False,
}


def canonicalize_boolean(raw: Any) -> bool:
    if isinstance(raw, bool):
        return raw
    if raw is None:
        raise NormalizationError("valor booleano ausente não pode ser canonicalizado (use missingness state, não None)")
    key = str(raw).strip().lower()
    if key not in BOOLEAN_LOOKUP:
        raise NormalizationError(f"valor '{raw}' não reconhecido na tabela de booleanos (BOOLEAN_LOOKUP)")
    return BOOLEAN_LOOKUP[key]


# ---------------------------------------------------------------------------
# date / dateTime — ISO 8601 passthrough or DD/MM/YYYY parsing (the two
# formats actually seen in this project's fixtures/ground-truth authoring so
# far); extend explicitly if a case needs a new source format, never guess.
# ---------------------------------------------------------------------------
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}")
_BR_DATE_RE = re.compile(r"^(\d{2})/(\d{2})/(\d{4})$")


def canonicalize_date(raw: Any) -> str:
    if raw is None:
        raise NormalizationError("data ausente não pode ser canonicalizada (use missingness state, não None)")
    s = str(raw).strip()
    if _ISO_DATE_RE.match(s):
        # Valida que é uma data real (ex.: rejeita '2024-13-40'), preservando
        # o componente de hora/timezone se presente (dateTime), mas comparando
        # só a parte de data — precisão de comparação é 'date', não instante.
        try:
            datetime.fromisoformat(s.replace("Z", "+00:00"))
        except ValueError as e:
            raise NormalizationError(f"data ISO '{raw}' inválida: {e}") from e
        return s[:10]
    m = _BR_DATE_RE.match(s)
    if m:
        day, month, year = m.groups()
        try:
            return date(int(year), int(month), int(day)).isoformat()
        except ValueError as e:
            raise NormalizationError(f"data '{raw}' (formato DD/MM/YYYY) inválida: {e}") from e
    raise NormalizationError(f"data '{raw}' não reconhecida (esperado ISO 8601 ou DD/MM/YYYY)")


# ---------------------------------------------------------------------------
# Coding / CodeableConcept -> 'system|code'. display é explicitamente
# excluído da igualdade (mesma regra de terminology_service.py em produção).
# ---------------------------------------------------------------------------
def canonicalize_coding(raw: Any) -> str:
    if raw is None:
        raise NormalizationError("Coding ausente não pode ser canonicalizado (use missingness state, não None)")
    if isinstance(raw, str):
        if "|" not in raw:
            raise NormalizationError(f"Coding em string precisa do formato 'system|code', recebeu '{raw}'")
        system, code = raw.split("|", 1)
        return f"{system.strip()}|{code.strip()}"
    if isinstance(raw, dict):
        system = raw.get("system")
        code = raw.get("code")
        if not system or code is None:
            raise NormalizationError(f"Coding {raw!r} sem 'system'/'code' — display sozinho não é suficiente para escoragem")
        return f"{str(system).strip()}|{str(code).strip()}"
    raise NormalizationError(f"Coding de tipo não suportado: {type(raw).__name__}")


# ---------------------------------------------------------------------------
# Quantity -> (value, unit). unit preferencialmente o código UCUM ('code'),
# nunca a forma de exibição ('unit' textual) quando ambos estão presentes.
# ---------------------------------------------------------------------------
def canonicalize_quantity(raw: Any) -> Tuple[float, Optional[str]]:
    if raw is None:
        raise NormalizationError("Quantity ausente não pode ser canonicalizada (use missingness state, não None)")
    if isinstance(raw, (int, float)):
        return float(raw), None
    if isinstance(raw, dict):
        if "value" not in raw or raw["value"] is None:
            raise NormalizationError(f"Quantity {raw!r} sem 'value'")
        value = float(raw["value"])
        unit = raw.get("code") or raw.get("unit")
        return value, (str(unit).strip() if unit is not None else None)
    if isinstance(raw, (tuple, list)) and len(raw) == 2:
        value, unit = raw
        return float(value), (str(unit).strip() if unit is not None else None)
    raise NormalizationError(f"Quantity de tipo não suportado: {type(raw).__name__}")


def canonicalize_numeric(raw: Any) -> float:
    if raw is None:
        raise NormalizationError("valor numérico ausente não pode ser canonicalizado (use missingness state, não None)")
    try:
        return float(raw)
    except (TypeError, ValueError) as e:
        raise NormalizationError(f"valor '{raw}' não é numérico: {e}") from e


def canonicalize_text(raw: Any) -> str:
    if raw is None:
        raise NormalizationError("texto ausente não pode ser canonicalizado (use missingness state, não None)")
    return " ".join(str(raw).strip().casefold().split())


_CANONICALIZERS = {
    ElementType.DATE: canonicalize_date,
    ElementType.BOOLEAN: canonicalize_boolean,
    ElementType.CODING: canonicalize_coding,
    ElementType.QUANTITY: canonicalize_quantity,
    ElementType.NUMERIC: canonicalize_numeric,
    ElementType.TEXT: canonicalize_text,
}


def canonicalize(raw: Any, element_type: ElementType) -> Any:
    """Despacha para o canonicalizador do tipo. Levanta NormalizationError
    (nunca degrada silenciosamente) quando o valor não pode ser canonicalizado
    sob o tipo declarado — um valor malformado é um achado a reportar
    (invalid-element rate, §5.5.5), não algo a mascarar."""
    return _CANONICALIZERS[element_type](raw)


def values_equal(a_raw: Any, b_raw: Any, element_type: ElementType) -> bool:
    """True sse as formas canônicas de a_raw e b_raw (sob element_type) são
    iguais. Propaga NormalizationError se qualquer um dos lados não puder ser
    canonicalizado — o chamador decide como isso conta na escoragem (ver
    experiment/metrics/clinical_f1.py: um valor não-canonicalizável do lado do
    candidato é tratado como 'invalid', nunca como match silencioso)."""
    return canonicalize(a_raw, element_type) == canonicalize(b_raw, element_type)
