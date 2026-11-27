from src.models.interview import AnswerOption
from src.services.fhir_value_codec import unwrap_value_x, wrap_value_x


def test_unwrap_value_x_scalar():
    assert unwrap_value_x({"valueString": "abc"}) == "abc"


def test_unwrap_value_x_coding_returns_code():
    assert unwrap_value_x({"valueCoding": {"system": "sys", "code": "male", "display": "Masculino"}}) == "male"


def test_unwrap_value_x_answer_prefix():
    assert unwrap_value_x({"answerBoolean": True}, prefix="answer") is True


def test_unwrap_value_x_none_container():
    assert unwrap_value_x(None) is None
    assert unwrap_value_x({}) is None


def test_wrap_value_x_integer_cast():
    assert wrap_value_x("integer", "34") == {"valueInteger": 34}


def test_wrap_value_x_integer_cast_failure_degrades_to_string():
    assert wrap_value_x("integer", "not-a-number") == {"valueString": "not-a-number"}


def test_wrap_value_x_boolean_pt_br_strings():
    assert wrap_value_x("boolean", "sim") == {"valueBoolean": True}
    assert wrap_value_x("boolean", "não") == {"valueBoolean": False}


def test_wrap_value_x_choice_matches_by_code():
    opts = [AnswerOption(code="male", display="Masculino", system="http://hl7.org/fhir/administrative-gender")]
    assert wrap_value_x("choice", "male", opts) == {
        "valueCoding": {"system": "http://hl7.org/fhir/administrative-gender", "code": "male", "display": "Masculino"}
    }


def test_wrap_value_x_choice_matches_by_display_case_insensitive():
    opts = [AnswerOption(code="male", display="Masculino", system=None)]
    assert wrap_value_x("choice", "masculino", opts) == {
        "valueCoding": {"code": "male", "display": "Masculino"}  # sem 'system' (None omitido, não null)
    }


def test_wrap_value_x_choice_omits_none_system_and_display_instead_of_null():
    """Regressão: um Coding com system=None não pode virar {'system': null} no
    JSON — o HAPI rejeita ('This property must be a simple value, not a
    Null'). Achado ao vivo no smoke test com um answerOption sem system."""
    opts = [AnswerOption(code="final", display="final", system=None)]
    assert wrap_value_x("choice", "final", opts) == {"valueCoding": {"code": "final", "display": "final"}}


def test_wrap_value_x_choice_no_match_degrades_to_string():
    opts = [AnswerOption(code="male", display="Masculino")]
    assert wrap_value_x("choice", "unknown-value", opts) == {"valueString": "unknown-value"}
