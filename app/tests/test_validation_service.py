from datetime import date, timedelta

from src.models.interview import AnswerOption, SlotSpec
from src.services.validation_service import validate_value


def _choice_slot():
    opts = [AnswerOption(code="male", display="Masculino"), AnswerOption(code="female", display="Feminino")]
    return SlotSpec(slot_id="gender", fhir_path="gender", type="choice", label="Sexo", answer_options=opts)


def test_choice_value_not_in_options_errors():
    errs = validate_value(_choice_slot(), "unknown")
    assert errs
    assert "Sexo" in errs[0]


def test_choice_value_matching_code_ok():
    assert validate_value(_choice_slot(), "male") == []


def test_choice_value_matching_display_case_insensitive_ok():
    assert validate_value(_choice_slot(), "masculino") == []


def test_generic_date_future_error_uses_slot_label_not_hardcoded_birthdate_text():
    slot = SlotSpec(slot_id="follow-up-date", fhir_path="follow-up-date", type="date", label="Data de retorno")
    future = (date.today() + timedelta(days=30)).isoformat()

    errs = validate_value(slot, future)

    assert errs
    assert "Data de retorno" in errs[0]
    assert "nascimento" not in errs[0].lower()


def test_max_length_error():
    slot = SlotSpec(slot_id="notes", fhir_path="notes", type="string", label="Notas", max_length=5)
    errs = validate_value(slot, "texto muito longo")
    assert errs
