import pytest

from experiment.metrics.elements import GroundTruthElement, MissingnessState, compose_element_id
from experiment.metrics.normalization import ElementType


# ---------- compose_element_id (identidade de instância de recurso) ----------

def test_compose_element_id_without_instance_is_bare_path():
    assert compose_element_id("Patient.birthDate") == "Patient.birthDate"
    assert compose_element_id("Patient.birthDate", resource_instance=None) == "Patient.birthDate"


def test_compose_element_id_with_instance_disambiguates():
    a = compose_element_id("MedicationStatement.medication", resource_instance=0)
    b = compose_element_id("MedicationStatement.medication", resource_instance=1)
    assert a != b
    assert a == "MedicationStatement.medication[0]"
    assert b == "MedicationStatement.medication[1]"


def test_present_value_requires_a_value():
    with pytest.raises(ValueError, match="value"):
        GroundTruthElement(element_id="smoking", element_type=ElementType.BOOLEAN, value=None)


def test_not_mentioned_allows_no_value():
    e = GroundTruthElement(
        element_id="alcohol_use", element_type=ElementType.TEXT, value=None,
        state=MissingnessState.NOT_MENTIONED,
    )
    assert e.value is None


def test_expected_absent_incompatible_with_not_mentioned():
    with pytest.raises(ValueError, match="expected_absent"):
        GroundTruthElement(
            element_id="x", element_type=ElementType.TEXT, value=None,
            state=MissingnessState.NOT_MENTIONED, expected_absent=True,
        )


def test_expected_absent_with_present_value_state_is_valid_and_needs_no_value():
    e = GroundTruthElement(
        element_id="secondary_diagnosis", element_type=ElementType.CODING, value=None,
        state=MissingnessState.PRESENT_VALUE, expected_absent=True,
    )
    assert e.expected_absent is True
    assert e.value is None


def test_explicit_negation_is_a_present_value_in_scope():
    e = GroundTruthElement(
        element_id="smoking", element_type=ElementType.BOOLEAN, value=False,
        state=MissingnessState.EXPLICIT_NEGATION,
    )
    assert e.value is False
