import pytest

from experiment.metrics.normalization import (
    ElementType, NormalizationError, canonicalize, canonicalize_boolean, canonicalize_coding,
    canonicalize_date, canonicalize_numeric, canonicalize_quantity, canonicalize_text, values_equal,
)


# ---------- date ----------

def test_canonicalize_date_iso_passthrough():
    assert canonicalize_date("1978-04-11") == "1978-04-11"


def test_canonicalize_date_br_format():
    assert canonicalize_date("11/04/1978") == "1978-04-11"


def test_canonicalize_date_iso_and_br_are_equal():
    assert canonicalize_date("1978-04-11") == canonicalize_date("11/04/1978")


def test_canonicalize_date_datetime_truncates_to_date():
    assert canonicalize_date("1978-04-11T10:30:00Z") == "1978-04-11"


def test_canonicalize_date_invalid_raises():
    with pytest.raises(NormalizationError):
        canonicalize_date("2024-13-40")
    with pytest.raises(NormalizationError):
        canonicalize_date("not a date")
    with pytest.raises(NormalizationError):
        canonicalize_date(None)


# ---------- boolean ----------

@pytest.mark.parametrize("raw,expected", [
    ("true", True), ("false", False),
    ("sim", True), ("não", False), ("nao", False),
    ("yes", True), ("no", False),
    ("SIM", True), (" Yes ", True),
    (True, True), (False, False),
])
def test_canonicalize_boolean_valid(raw, expected):
    assert canonicalize_boolean(raw) is expected


def test_canonicalize_boolean_unrecognized_raises():
    with pytest.raises(NormalizationError):
        canonicalize_boolean("talvez")


def test_canonicalize_boolean_none_raises():
    with pytest.raises(NormalizationError):
        canonicalize_boolean(None)


# ---------- Coding ----------

def test_canonicalize_coding_from_dict_ignores_display():
    a = canonicalize_coding({"system": "http://hl7.org/fhir/administrative-gender", "code": "female", "display": "Feminino"})
    b = canonicalize_coding({"system": "http://hl7.org/fhir/administrative-gender", "code": "female", "display": "SOMETHING ELSE"})
    assert a == b == "http://hl7.org/fhir/administrative-gender|female"


def test_canonicalize_coding_from_string():
    assert canonicalize_coding("http://example.org/cs|yes") == "http://example.org/cs|yes"


def test_canonicalize_coding_missing_system_or_code_raises():
    with pytest.raises(NormalizationError):
        canonicalize_coding({"display": "Sim"})
    with pytest.raises(NormalizationError):
        canonicalize_coding("no-pipe-here")


# ---------- Quantity ----------

def test_canonicalize_quantity_dict_prefers_ucum_code_over_display_unit():
    value, unit = canonicalize_quantity({"value": 120, "unit": "millimeters of mercury", "code": "mm[Hg]"})
    assert value == 120.0
    assert unit == "mm[Hg]"


def test_canonicalize_quantity_string_and_float_value_are_equal():
    a = canonicalize_quantity({"value": "120", "unit": "mm[Hg]"})
    b = canonicalize_quantity({"value": 120.0, "unit": "mm[Hg]"})
    assert a == b


def test_canonicalize_quantity_bare_number_has_no_unit():
    assert canonicalize_quantity(120) == (120.0, None)


def test_canonicalize_quantity_missing_value_raises():
    with pytest.raises(NormalizationError):
        canonicalize_quantity({"unit": "mm[Hg]"})


# ---------- numeric ----------

def test_canonicalize_numeric_int_and_float_string_are_equal():
    assert canonicalize_numeric("3") == canonicalize_numeric("3.0") == canonicalize_numeric(3)


def test_canonicalize_numeric_invalid_raises():
    with pytest.raises(NormalizationError):
        canonicalize_numeric("not-a-number")


# ---------- text ----------

def test_canonicalize_text_trims_and_casefolds_and_collapses_whitespace():
    assert canonicalize_text("  Fumo   Atualmente ") == canonicalize_text("fumo atualmente")


# ---------- dispatcher / values_equal ----------

def test_values_equal_dispatches_by_type():
    assert values_equal("11/04/1978", "1978-04-11", ElementType.DATE)
    assert values_equal("sim", True, ElementType.BOOLEAN)
    assert not values_equal("sim", "não", ElementType.BOOLEAN)


def test_canonicalize_unknown_boolean_never_silently_coerced():
    # regressão explícita: um valor não reconhecido tem que EXPLODIR, nunca
    # virar False por default (mascararia um dado malformado como um valor
    # válido — exatamente o tipo de degradação silenciosa que este módulo
    # existe para impedir).
    with pytest.raises(NormalizationError):
        canonicalize(object(), ElementType.BOOLEAN)
