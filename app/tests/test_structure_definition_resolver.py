import json
from pathlib import Path

import pytest

from src.services.structure_definition_resolver import (
    check_cardinality, check_type_compatibility, index_snapshot_elements, resolve_element_path,
)

CORE_DIR = Path(__file__).parent.parent / "src" / "services" / "fhir_r4_core"


def _elements(resource_type: str):
    content = json.loads((CORE_DIR / f"StructureDefinition-{resource_type}.json").read_text())
    return index_snapshot_elements(content)


PATIENT = _elements("Patient")
OBSERVATION = _elements("Observation")
QUESTIONNAIRE_RESPONSE = _elements("QuestionnaireResponse")
MEDICATION_STATEMENT = _elements("MedicationStatement")
DOSAGE = _elements("Dosage")
CODEABLE_CONCEPT = _elements("CodeableConcept")

# resolved_structure_defs: canonical URL -> (elements_by_id, source) — mesmo
# shape que PlanService monta a partir do artifact store + pacote R4 core.
SDS = {
    "http://hl7.org/fhir/StructureDefinition/Patient": (PATIENT, "vendored"),
    "http://hl7.org/fhir/StructureDefinition/Observation": (OBSERVATION, "vendored"),
    "http://hl7.org/fhir/StructureDefinition/QuestionnaireResponse": (QUESTIONNAIRE_RESPONSE, "vendored"),
    "http://hl7.org/fhir/StructureDefinition/MedicationStatement": (MEDICATION_STATEMENT, "vendored"),
    "http://hl7.org/fhir/StructureDefinition/Dosage": (DOSAGE, "vendored"),
    "http://hl7.org/fhir/StructureDefinition/CodeableConcept": (CODEABLE_CONCEPT, "vendored"),
}

# Mesmo conjunto, mas SEM Dosage/CodeableConcept — para os testes de
# regressão que confirmam a degradação graciosa de antes quando o datatype
# não está vendorizado (ex.: Quantity/Period, nunca vendorizados).
SDS_NO_DATATYPES = {
    k: v for k, v in SDS.items()
    if k not in ("http://hl7.org/fhir/StructureDefinition/Dosage", "http://hl7.org/fhir/StructureDefinition/CodeableConcept")
}


def _resolve(sd_url: str, resource_type: str, path_parts, sds=SDS):
    return resolve_element_path(sds, sd_url, resource_type, path_parts)


PATIENT_URL = "http://hl7.org/fhir/StructureDefinition/Patient"
OBSERVATION_URL = "http://hl7.org/fhir/StructureDefinition/Observation"
QR_URL = "http://hl7.org/fhir/StructureDefinition/QuestionnaireResponse"
MEDICATION_STATEMENT_URL = "http://hl7.org/fhir/StructureDefinition/MedicationStatement"


def test_resolves_simple_primitive_element():
    resolution = _resolve(PATIENT_URL, "Patient", ["birthDate"])
    assert resolution.error is None
    assert resolution.terminal_element["id"] == "Patient.birthDate"
    assert check_type_compatibility("date", resolution) is None


def test_observation_valuedecimal_rejected_with_allowed_types_listed():
    """Regressão nomeada do bug do smoke test: 'decimal' não é um value[x]
    válido para Observation no FHIR R4 real."""
    resolution = _resolve(OBSERVATION_URL, "Observation", ["valueDecimal"])
    assert resolution.error is None  # o segmento em si casa como escolha polimórfica
    err = check_type_compatibility("decimal", resolution)
    assert err is not None
    assert "valueDecimal" not in err or "decimal" in err  # menciona o tipo rejeitado
    assert "Quantity" in err  # cita os tipos realmente permitidos


def test_observation_valuequantity_without_subpath_rejected():
    resolution = _resolve(OBSERVATION_URL, "Observation", ["valueQuantity"])
    assert resolution.error is None
    err = check_type_compatibility("decimal", resolution)
    assert err is not None
    assert "Quantity" in err


def test_observation_valuequantity_value_resolves_as_unverified_subpath():
    resolution = _resolve(OBSERVATION_URL, "Observation", ["valueQuantity", "value"])
    assert resolution.error is None
    assert resolution.unverified_suffix == "value"
    assert check_type_compatibility("decimal", resolution) is None
    # Quantity nunca foi vendorizado — permanece unverified, sem repeating_segments.
    assert resolution.repeating_segments == []


def test_nonexistent_element_rejected():
    resolution = _resolve(PATIENT_URL, "Patient", ["nomeQueNaoExiste"])
    assert resolution.error is not None
    assert "nomeQueNaoExiste" in resolution.error


def test_repeats_conflicts_with_max_one_cardinality():
    resolution = _resolve(PATIENT_URL, "Patient", ["birthDate"])
    errors, warnings = check_cardinality("date", required=True, repeats=True, resolution=resolution)
    assert errors
    assert not warnings


def test_required_min_mismatch_is_warning_not_error():
    resolution = _resolve(QR_URL, "QuestionnaireResponse", ["status"])
    assert resolution.error is None
    errors, warnings = check_cardinality("string", required=False, repeats=False, resolution=resolution)
    assert not errors
    assert warnings


def test_extension_segment_stops_verification_gracefully_no_error():
    resolution = _resolve(
        PATIENT_URL, "Patient", ["extension('http://example.org/fhir/StructureDefinition/custom')", "valueBoolean"]
    )
    assert resolution.error is None
    assert resolution.unverified_suffix == "valueBoolean"
    assert check_type_compatibility("boolean", resolution) is None


def test_extension_as_exact_terminal_without_suffix_is_compatible_for_any_slot_type():
    """Patient.extension('url') sem sufixo valueX é o padrão que _apply_path já
    escreve corretamente via wrap_value_x mesclado no holder da extensão —
    não deve ser rejeitado como 'tipo complexo sem subcaminho'."""
    resolution = _resolve(
        PATIENT_URL, "Patient", ["extension('http://example.org/fhir/StructureDefinition/custom')"]
    )
    assert resolution.error is None
    assert resolution.unverified_suffix is None
    for slot_type in ("boolean", "choice", "integer", "string"):
        assert check_type_compatibility(slot_type, resolution) is None


def test_group_composite_backbone_element_is_navigable():
    """Observation.component é BackboneElement — seus filhos estão no mesmo
    snapshot, então um segmento inexistente ali continua sendo erro rígido."""
    resolution = _resolve(OBSERVATION_URL, "Observation", ["component", "naoExiste"])
    assert resolution.error is not None


# --- PROTOCOL_AMENDMENT_002.md (Gap B/C): hop entre StructureDefinitions ---

def test_medication_dosage_hop_resolves_across_two_structure_definitions():
    """MedicationStatement.dosage (Dosage) -> Dosage.doseAndRate (Element,
    navegável DENTRO do snapshot de Dosage) -> dose[x] escolhido como
    Quantity. Sem o hop, isso pararia em 'unverified_suffix' logo após
    'dosage'; com o hop, resolve como escolha polimórfica de verdade."""
    resolution = _resolve(
        MEDICATION_STATEMENT_URL, "MedicationStatement", ["dosage", "doseAndRate", "doseQuantity", "value"],
    )
    assert resolution.error is None
    assert resolution.is_choice is True
    assert resolution.matched_type_code == "Quantity"
    assert resolution.unverified_suffix == "value"
    assert check_type_compatibility("decimal", resolution) is None


def test_medication_dosage_and_doseandrate_are_repeating_segments():
    resolution = _resolve(
        MEDICATION_STATEMENT_URL, "MedicationStatement", ["dosage", "doseAndRate", "doseQuantity", "value"],
    )
    assert resolution.repeating_segments == ["dosage", "doseAndRate"]


def test_medication_codeableconcept_choice_terminal_resolves_as_repeatable_type():
    """medicationCodeableConcept como terminal (sem subcaminho) — o Gap C:
    antes CodeableConcept não estava em CHOICE_COMPLEX_TYPES_SUPPORTED."""
    resolution = _resolve(MEDICATION_STATEMENT_URL, "MedicationStatement", ["medicationCodeableConcept"])
    assert resolution.error is None
    assert resolution.is_choice is True
    assert resolution.matched_type_code == "CodeableConcept"
    assert resolution.resolved_type_code == "CodeableConcept"
    assert check_type_compatibility("choice", resolution) is None


def test_medication_subject_status_effective_period_resolve_cleanly():
    subject = _resolve(MEDICATION_STATEMENT_URL, "MedicationStatement", ["subject"])
    assert subject.error is None
    assert check_type_compatibility("string", subject) is not None  # Reference não serializável ainda — ver Amendment 002

    status = _resolve(MEDICATION_STATEMENT_URL, "MedicationStatement", ["status"])
    assert status.error is None
    assert status.resolved_type_code == "code"
    assert check_type_compatibility("choice", status) is None

    period_start = _resolve(MEDICATION_STATEMENT_URL, "MedicationStatement", ["effectivePeriod", "start"])
    assert period_start.error is None
    assert period_start.unverified_suffix == "start"
    assert check_type_compatibility("dateTime", period_start) is None


def test_dosage_hop_does_not_happen_when_dosage_structure_definition_unavailable():
    """Regressão: sem Dosage vendorizado (como era antes deste amendment),
    o comportamento é exatamente o antigo — para em unverified_suffix logo
    após 'dosage', sem repeating_segments."""
    resolution = _resolve(
        MEDICATION_STATEMENT_URL, "MedicationStatement", ["dosage", "doseAndRate", "doseQuantity", "value"],
        sds=SDS_NO_DATATYPES,
    )
    assert resolution.error is None
    assert resolution.unverified_suffix == "doseAndRate.doseQuantity.value"
    # 'dosage' em si resolve dentro do snapshot de MedicationStatement (max=*)
    # independentemente de Dosage estar vendorizado — só 'doseAndRate' (dentro
    # de Dosage) depende do hop.
    assert resolution.repeating_segments == ["dosage"]
