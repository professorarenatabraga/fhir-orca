from src.services.errors import ValidationRejectedError


def test_validation_rejected_error_preserves_artifacts_in_to_dict():
    qr = {"resourceType": "QuestionnaireResponse", "status": "completed"}
    trace = [{"slot_id": "x"}]
    validation = [{"resource_type": "Observation", "conformance_status": "invalid"}]

    err = ValidationRejectedError(
        reasons=["Observation: inválido"], mode="permissive",
        questionnaire_response=qr, trace=trace, validation=validation,
    )

    body = err.to_dict()
    assert body["questionnaire_response"] == qr
    assert body["trace"] == trace
    assert body["validation"] == validation
    assert body["validation_mode"] == "permissive"
    assert "Observation: inválido" in body["message"]
    assert "detail" not in body  # ver comentário em errors.py: evita aninhar detail.detail na resposta HTTP


def test_validation_rejected_error_is_a_value_error():
    err = ValidationRejectedError(reasons=["x"], mode="strict", questionnaire_response={}, trace=[], validation=[])
    assert isinstance(err, ValueError)


def test_validation_rejected_error_preserves_terminology_validation():
    term = [{"code": "yes", "conformance_status": "invalid"}]
    err = ValidationRejectedError(
        reasons=["y"], mode="permissive", questionnaire_response={}, trace=[], validation=[],
        terminology_validation=term,
    )
    assert err.to_dict()["terminology_validation"] == term


def test_validation_rejected_error_terminology_validation_defaults_to_empty_list():
    err = ValidationRejectedError(reasons=["y"], mode="permissive", questionnaire_response={}, trace=[], validation=[])
    assert err.to_dict()["terminology_validation"] == []
