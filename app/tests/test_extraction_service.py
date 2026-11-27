import pytest

from src.models.interview import (
    AnswerOption, ExtractionPath, GroupExtractValue, InterviewPlan, SdcDefinitionExtract, SlotSpec,
)
from src.services.extraction_service import ExtractionService, to_transaction_bundle

MEDICATION_STATEMENT_SD = "http://hl7.org/fhir/StructureDefinition/MedicationStatement"


def _plan(slots, root_extraction=None, group_extract_values=None):
    return InterviewPlan(
        profile_url="http://example.org/fhir/Questionnaire/x|1.0", slots=slots, root_extraction=root_extraction,
        group_extract_values=group_extract_values or [],
    )


def _qr(items):
    return {"resourceType": "QuestionnaireResponse", "status": "completed", "item": items}


def _bundle_resource(bundle, resource_type):
    matches = [e["resource"] for e in bundle["entry"] if e["resource"]["resourceType"] == resource_type]
    assert len(matches) == 1, f"esperava 1 recurso {resource_type}, achou {len(matches)}"
    return matches[0]


def test_legacy_linkid_as_path_regression_for_original_bug():
    # Regressão direta do bug relatado: fhir_path atravessando um segmento
    # list-ish ('identifier') sem 'definition' — antes corrompia via 'cur = self'.
    slot = SlotSpec(slot_id="patient-id", fhir_path="Patient.identifier.value", type="string", label="ID")
    plan = _plan([slot])
    qr = _qr([{"linkId": "patient-id", "answer": [{"valueString": "12345678900"}]}])

    bundle = ExtractionService().extract_bundle(qr, plan)

    patient = _bundle_resource(bundle, "Patient")
    assert patient["identifier"] == [{"value": "12345678900"}]


def test_extension_as_terminal_segment_writes_value():
    slot = SlotSpec(
        slot_id="risk-score", fhir_path="risk-score", type="decimal", label="Risco",
        extraction_path=ExtractionPath(
            structure_definition_url="http://hl7.org/fhir/StructureDefinition/Patient",
            resource_type="Patient",
            path="Patient.extension('http://acme.org/risk')",
        ),
    )
    plan = _plan([slot])
    qr = _qr([{"linkId": "risk-score", "answer": [{"valueDecimal": 0.7}]}])

    bundle = ExtractionService().extract_bundle(qr, plan)

    patient = _bundle_resource(bundle, "Patient")
    assert patient["extension"] == [{"url": "http://acme.org/risk", "valueDecimal": 0.7}]


def test_multiple_resource_types_produce_separate_bundle_entries():
    patient_slot = SlotSpec(
        slot_id="birth-date", fhir_path="birth-date", type="date", label="Nascimento",
        extraction_path=ExtractionPath(
            structure_definition_url="http://hl7.org/fhir/StructureDefinition/Patient",
            resource_type="Patient", path="Patient.birthDate",
        ),
    )
    obs_slot = SlotSpec(
        slot_id="weight", fhir_path="weight", type="decimal", label="Peso",
        extraction_path=ExtractionPath(
            structure_definition_url="http://hl7.org/fhir/StructureDefinition/Observation",
            resource_type="Observation", path="Observation.valueDecimal",
        ),
    )
    plan = _plan([patient_slot, obs_slot])
    qr = _qr([
        {"linkId": "birth-date", "answer": [{"valueDate": "1990-01-01"}]},
        {"linkId": "weight", "answer": [{"valueDecimal": 70.5}]},
    ])

    bundle = ExtractionService().extract_bundle(qr, plan)

    types = sorted(e["resource"]["resourceType"] for e in bundle["entry"])
    assert types == ["Observation", "Patient"]
    assert _bundle_resource(bundle, "Patient")["birthDate"] == "1990-01-01"
    assert _bundle_resource(bundle, "Observation")["valueDecimal"] == 70.5


def test_choice_via_extension_produces_full_coding_not_bare_string():
    opts = [AnswerOption(code="male", display="Masculino", system="http://hl7.org/fhir/administrative-gender")]
    slot = SlotSpec(
        slot_id="gender-ext", fhir_path="gender-ext", type="choice", label="Sexo", answer_options=opts,
        extraction_path=ExtractionPath(
            structure_definition_url="http://hl7.org/fhir/StructureDefinition/Patient",
            resource_type="Patient", path="Patient.extension('http://acme.org/gender-detail')",
        ),
    )
    plan = _plan([slot])
    qr = _qr([{"linkId": "gender-ext", "answer": [{"valueCoding": {"code": "male"}}]}])

    bundle = ExtractionService().extract_bundle(qr, plan)

    ext = _bundle_resource(bundle, "Patient")["extension"][0]
    assert ext["valueCoding"] == {"system": "http://hl7.org/fhir/administrative-gender", "code": "male", "display": "Masculino"}


def test_group_extraction_boundary_produces_separate_instances_of_same_type():
    bp = SlotSpec(
        slot_id="bp-value", fhir_path="bp-value", type="integer", label="PA",
        extraction_group_path=["vital-signs-bp"],
        extraction_path=ExtractionPath(
            structure_definition_url="http://hl7.org/fhir/StructureDefinition/Observation",
            resource_type="Observation", path="Observation.valueInteger",
        ),
    )
    hr = SlotSpec(
        slot_id="hr-value", fhir_path="hr-value", type="integer", label="FC",
        extraction_group_path=["vital-signs-hr"],
        extraction_path=ExtractionPath(
            structure_definition_url="http://hl7.org/fhir/StructureDefinition/Observation",
            resource_type="Observation", path="Observation.valueInteger",
        ),
    )
    plan = _plan([bp, hr])
    qr = _qr([
        {"linkId": "bp-value", "answer": [{"valueInteger": 120}]},
        {"linkId": "hr-value", "answer": [{"valueInteger": 72}]},
    ])

    bundle = ExtractionService().extract_bundle(qr, plan)

    obs_entries = [e["resource"] for e in bundle["entry"] if e["resource"]["resourceType"] == "Observation"]
    assert len(obs_entries) == 2  # não colidem no mesmo recurso
    values = sorted(o["valueInteger"] for o in obs_entries)
    assert values == [72, 120]


# --- PROTOCOL_AMENDMENT_001.md: identidade de instância de grupo REPETIDO ---
# (mesmo linkId de grupo, múltiplas ocorrências na MESMA QuestionnaireResponse
# — diferente do teste acima, que usa dois linkIds de grupo distintos).

def test_repeating_group_produces_one_resource_instance_per_occurrence():
    """Duas ocorrências de um grupo repetido (mesmo linkId 'medications',
    dois QuestionnaireResponse.item irmãos — representação normativa FHIR/SDC
    de repetição de grupo) precisam virar dois MedicationStatement distintos,
    não colidir num só (o bug corrigido pelo Amendment 001)."""
    dose = SlotSpec(
        slot_id="med-dose", fhir_path="med-dose", type="integer", label="Dose",
        extraction_group_path=["medications"],
        extraction_path=ExtractionPath(
            structure_definition_url="http://hl7.org/fhir/StructureDefinition/MedicationStatement",
            resource_type="MedicationStatement", path="MedicationStatement.dosage",
        ),
    )
    plan = _plan([dose])
    qr = _qr([
        {"linkId": "medications", "item": [{"linkId": "med-dose", "answer": [{"valueInteger": 50}]}]},
        {"linkId": "medications", "item": [{"linkId": "med-dose", "answer": [{"valueInteger": 500}]}]},
    ])

    bundle = ExtractionService().extract_bundle(qr, plan)

    med_entries = [e["resource"] for e in bundle["entry"] if e["resource"]["resourceType"] == "MedicationStatement"]
    assert len(med_entries) == 2
    assert sorted(m["dosage"] for m in med_entries) == [50, 500]


def test_repeating_group_three_occurrences_no_cross_instance_field_bleed():
    """Três ocorrências (não só duas — evita uma correção especializada para
    'exatamente dois'), com dois campos cada, verificando que cada recurso
    carrega o par (nome, dose) correto da SUA ocorrência, nunca misturado
    com o de outra."""
    name = SlotSpec(
        slot_id="med-name", fhir_path="med-name", type="string", label="Medicamento",
        extraction_group_path=["medications"],
        extraction_path=ExtractionPath(
            structure_definition_url="http://hl7.org/fhir/StructureDefinition/MedicationStatement",
            resource_type="MedicationStatement", path="MedicationStatement.text",
        ),
    )
    dose = SlotSpec(
        slot_id="med-dose", fhir_path="med-dose", type="integer", label="Dose",
        extraction_group_path=["medications"],
        extraction_path=ExtractionPath(
            structure_definition_url="http://hl7.org/fhir/StructureDefinition/MedicationStatement",
            resource_type="MedicationStatement", path="MedicationStatement.dosage",
        ),
    )
    plan = _plan([name, dose])
    qr = _qr([
        {"linkId": "medications", "item": [
            {"linkId": "med-name", "answer": [{"valueString": "losartan"}]},
            {"linkId": "med-dose", "answer": [{"valueInteger": 50}]},
        ]},
        {"linkId": "medications", "item": [
            {"linkId": "med-name", "answer": [{"valueString": "metformina"}]},
            {"linkId": "med-dose", "answer": [{"valueInteger": 500}]},
        ]},
        {"linkId": "medications", "item": [
            {"linkId": "med-name", "answer": [{"valueString": "sinvastatina"}]},
            {"linkId": "med-dose", "answer": [{"valueInteger": 20}]},
        ]},
    ])

    bundle = ExtractionService().extract_bundle(qr, plan)

    med_entries = [e["resource"] for e in bundle["entry"] if e["resource"]["resourceType"] == "MedicationStatement"]
    assert len(med_entries) == 3
    by_name = {m["text"]: m["dosage"] for m in med_entries}
    assert by_name == {"losartan": 50, "metformina": 500, "sinvastatina": 20}


def test_repeating_leaf_question_unaffected_by_group_occurrence_fix():
    """Regressão explícita: pergunta repetida (item.type != group,
    repeats=true) continua representada por UM item com múltiplos answer[],
    não por múltiplos items irmãos — só answer[0] é extraído, exatamente
    como antes do Amendment 001 (extração de múltiplos answer[] da MESMA
    pergunta segue fora de escopo; este amendment é só sobre grupos)."""
    slot = SlotSpec(
        slot_id="allergy", fhir_path="allergy", type="string", label="Alergia", repeats=True,
        extraction_path=ExtractionPath(
            structure_definition_url="http://hl7.org/fhir/StructureDefinition/Patient",
            resource_type="Patient", path="Patient.text",
        ),
    )
    plan = _plan([slot])
    qr = _qr([
        {"linkId": "allergy", "answer": [{"valueString": "penicilina"}, {"valueString": "dipirona"}]},
    ])

    bundle = ExtractionService().extract_bundle(qr, plan)

    patient = _bundle_resource(bundle, "Patient")  # falha se houvesse >1 Patient
    assert patient["text"] == "penicilina"


# --- PROTOCOL_AMENDMENT_002.md ---

# Gap A: MedicationStatement.subject (1..1, Reference) via group_extract_values

def _medication_dose_slot(repeating_segments=None):
    return SlotSpec(
        slot_id="med-dose", fhir_path="med-dose", type="decimal", label="Dose",
        extraction_group_path=["medications"],
        extraction_path=ExtractionPath(
            structure_definition_url=MEDICATION_STATEMENT_SD, resource_type="MedicationStatement",
            path="MedicationStatement.dosage.doseAndRate.doseQuantity.value",
            repeating_segments=repeating_segments or [],
        ),
    )


def _subject_target():
    return ExtractionPath(
        structure_definition_url=MEDICATION_STATEMENT_SD, resource_type="MedicationStatement",
        path="MedicationStatement.subject",
    )


def test_gap_a_contextual_subject_applied_to_every_repeated_instance():
    plan = _plan(
        [_medication_dose_slot()],
        group_extract_values=[GroupExtractValue(
            group_path=["medications"], target=_subject_target(),
            expression="%resource.subject", supported=True,
        )],
    )
    qr = {
        "resourceType": "QuestionnaireResponse", "status": "completed",
        "subject": {"reference": "Patient/001"},
        "item": [
            {"linkId": "medications", "item": [{"linkId": "med-dose", "answer": [{"valueDecimal": 50}]}]},
            {"linkId": "medications", "item": [{"linkId": "med-dose", "answer": [{"valueDecimal": 500}]}]},
        ],
    }

    bundle = ExtractionService().extract_bundle(qr, plan)

    meds = [e["resource"] for e in bundle["entry"] if e["resource"]["resourceType"] == "MedicationStatement"]
    assert len(meds) == 2
    for m in meds:
        assert m["subject"] == {"reference": "Patient/001"}


def test_gap_a_unsupported_extract_value_never_applied():
    """supported=False (expression fora do subset) nunca é aplicado às
    cegas — quem bloqueia a persistência é o gate strict via
    sdc_unsupported_features (PlanService), não uma invenção de valor aqui."""
    plan = _plan(
        [_medication_dose_slot()],
        group_extract_values=[GroupExtractValue(
            group_path=["medications"], target=_subject_target(),
            expression="%resource.encounter", supported=False,
        )],
    )
    qr = _qr([{"linkId": "medications", "item": [{"linkId": "med-dose", "answer": [{"valueDecimal": 50}]}]}])

    bundle = ExtractionService().extract_bundle(qr, plan)

    med = _bundle_resource(bundle, "MedicationStatement")
    assert "subject" not in med


def test_gap_a_missing_qr_subject_leaves_target_unpopulated_not_invented():
    plan = _plan(
        [_medication_dose_slot()],
        group_extract_values=[GroupExtractValue(
            group_path=["medications"], target=_subject_target(),
            expression="%resource.subject", supported=True,
        )],
    )
    qr = _qr([{"linkId": "medications", "item": [{"linkId": "med-dose", "answer": [{"valueDecimal": 50}]}]}])

    bundle = ExtractionService().extract_bundle(qr, plan)

    med = _bundle_resource(bundle, "MedicationStatement")
    assert "subject" not in med


# Gap B: repeating_segments (StructureDefinition-driven) produzem arrays JSON reais

def test_gap_b_repeating_segments_produce_real_nested_json_arrays():
    dose_value = SlotSpec(
        slot_id="dose-value", fhir_path="dose-value", type="decimal", label="Valor",
        extraction_group_path=["medications"],
        extraction_path=ExtractionPath(
            structure_definition_url=MEDICATION_STATEMENT_SD, resource_type="MedicationStatement",
            path="MedicationStatement.dosage.doseAndRate.doseQuantity.value",
            repeating_segments=["dosage", "doseAndRate"],
        ),
    )
    dose_unit = SlotSpec(
        slot_id="dose-unit", fhir_path="dose-unit", type="string", label="Unidade",
        extraction_group_path=["medications"],
        extraction_path=ExtractionPath(
            structure_definition_url=MEDICATION_STATEMENT_SD, resource_type="MedicationStatement",
            path="MedicationStatement.dosage.doseAndRate.doseQuantity.unit",
            repeating_segments=["dosage", "doseAndRate"],
        ),
    )
    plan = _plan([dose_value, dose_unit])
    qr = _qr([{"linkId": "medications", "item": [
        {"linkId": "dose-value", "answer": [{"valueDecimal": 50}]},
        {"linkId": "dose-unit", "answer": [{"valueString": "mg"}]},
    ]}])

    med = _bundle_resource(ExtractionService().extract_bundle(qr, plan), "MedicationStatement")

    assert isinstance(med["dosage"], list) and len(med["dosage"]) == 1
    assert isinstance(med["dosage"][0]["doseAndRate"], list) and len(med["dosage"][0]["doseAndRate"]) == 1
    assert med["dosage"][0]["doseAndRate"][0]["doseQuantity"] == {"value": 50, "unit": "mg"}


def test_gap_b_terminal_list_segment_without_subpath_still_raises():
    """Regressão: a guarda que já existia para _LISTish (não pode terminar
    num campo de lista sem subcaminho) continua valendo para
    repeating_segments."""
    slot = SlotSpec(
        slot_id="dosage-bare", fhir_path="dosage-bare", type="string", label="Dosagem",
        extraction_path=ExtractionPath(
            structure_definition_url=MEDICATION_STATEMENT_SD, resource_type="MedicationStatement",
            path="MedicationStatement.dosage", repeating_segments=["dosage"],
        ),
    )
    plan = _plan([slot])
    qr = _qr([{"linkId": "dosage-bare", "answer": [{"valueString": "x"}]}])
    with pytest.raises(ValueError, match="dosage"):
        ExtractionService().extract_bundle(qr, plan)


# Gap C: valueCoding materializado conforme o tipo do elemento ALVO

def test_gap_c_coding_answer_to_plain_code_target_stays_bare_code():
    slot = SlotSpec(
        slot_id="status", fhir_path="status", type="choice", label="Status",
        extraction_path=ExtractionPath(
            structure_definition_url=MEDICATION_STATEMENT_SD, resource_type="MedicationStatement",
            path="MedicationStatement.status", resolved_type_code="code",
        ),
    )
    plan = _plan([slot])
    qr = _qr([{"linkId": "status", "answer": [
        {"valueCoding": {"system": "http://hl7.org/fhir/CodeSystem/medication-statement-status", "code": "active", "display": "Active"}},
    ]}])

    med = _bundle_resource(ExtractionService().extract_bundle(qr, plan), "MedicationStatement")
    assert med["status"] == "active"


def test_gap_c_coding_answer_to_coding_target_keeps_full_object():
    slot = SlotSpec(
        slot_id="route", fhir_path="route", type="choice", label="Via",
        extraction_path=ExtractionPath(
            structure_definition_url=MEDICATION_STATEMENT_SD, resource_type="MedicationStatement",
            path="MedicationStatement.dosage.doseAndRate.type", resolved_type_code="Coding",
        ),
    )
    plan = _plan([slot])
    qr = _qr([{"linkId": "route", "answer": [
        {"valueCoding": {"system": "http://example.org/route", "code": "oral", "display": "Oral"}},
    ]}])

    med = _bundle_resource(ExtractionService().extract_bundle(qr, plan), "MedicationStatement")
    assert med["dosage"]["doseAndRate"]["type"] == {
        "system": "http://example.org/route", "code": "oral", "display": "Oral",
    }


def test_gap_c_coding_answer_to_codeableconcept_target_becomes_coding_array():
    """A materialização que fecha o Gap C original: 'medicamento codificado'
    direto em MedicationStatement.medicationCodeableConcept, sem precisar de
    subcaminho .coding.system/.code/.display nem de extension()."""
    slot = SlotSpec(
        slot_id="med-name", fhir_path="med-name", type="choice", label="Medicamento",
        extraction_group_path=["medications"],
        extraction_path=ExtractionPath(
            structure_definition_url=MEDICATION_STATEMENT_SD, resource_type="MedicationStatement",
            path="MedicationStatement.medicationCodeableConcept", resolved_type_code="CodeableConcept",
        ),
    )
    plan = _plan([slot])
    qr = _qr([{"linkId": "medications", "item": [{"linkId": "med-name", "answer": [
        {"valueCoding": {
            "system": "http://example.org/fhir/CodeSystem/medications", "code": "losartan", "display": "Losartana",
        }},
    ]}]}])

    med = _bundle_resource(ExtractionService().extract_bundle(qr, plan), "MedicationStatement")
    assert med["medicationCodeableConcept"] == {"coding": [{
        "system": "http://example.org/fhir/CodeSystem/medications", "code": "losartan", "display": "Losartana",
    }]}


def test_extract_bundle_with_trace_records_slot_to_target_mapping():
    slot = SlotSpec(
        slot_id="birth-date", fhir_path="birth-date", type="date", label="Nascimento",
        extraction_path=ExtractionPath(
            structure_definition_url="http://hl7.org/fhir/StructureDefinition/Patient",
            resource_type="Patient", path="Patient.birthDate",
        ),
    )
    plan = _plan([slot])
    qr = _qr([{"linkId": "birth-date", "answer": [{"valueDate": "1990-01-01"}]}])

    bundle, trace, resource_profiles = ExtractionService().extract_bundle(qr, plan, with_trace=True)

    assert bundle["entry"]
    assert trace == [{
        "slot_id": "birth-date", "definition": None, "resource_type": "Patient",
        "path": "birthDate", "used_fallback": False,
        "element_id": None, "verified": False, "source": None,
        "extraction_group_path": [], "occurrence_key": [],
        "structure_definition_url": "http://hl7.org/fhir/StructureDefinition/Patient",
        "extraction_semantics": "legacy-definition-guided",
    }]
    # extraction_path.verified=False (default do fixture) -> sem profile inferido
    assert resource_profiles == [None]


def test_extract_bundle_infers_profile_when_slots_agree_and_verified():
    slot_a = SlotSpec(
        slot_id="birth-date", fhir_path="birth-date", type="date", label="Nascimento",
        extraction_path=ExtractionPath(
            structure_definition_url="http://hl7.org/fhir/StructureDefinition/Patient",
            resource_type="Patient", path="Patient.birthDate", verified=True,
        ),
    )
    slot_b = SlotSpec(
        slot_id="gender", fhir_path="gender", type="string", label="Sexo",
        extraction_path=ExtractionPath(
            structure_definition_url="http://hl7.org/fhir/StructureDefinition/Patient",
            resource_type="Patient", path="Patient.gender", verified=True,
        ),
    )
    plan = _plan([slot_a, slot_b])
    qr = _qr([
        {"linkId": "birth-date", "answer": [{"valueDate": "1990-01-01"}]},
        {"linkId": "gender", "answer": [{"valueString": "female"}]},
    ])

    _, _, resource_profiles = ExtractionService().extract_bundle(qr, plan, with_trace=True)

    assert resource_profiles == ["http://hl7.org/fhir/StructureDefinition/Patient"]


def test_extract_bundle_group_target_profile_is_authoritative_over_consensus():
    """group_target_profile (declarado pelo próprio grupo) vence mesmo que os
    slots folha individualmente apontem para outra StructureDefinition."""
    slot = SlotSpec(
        slot_id="bp-value", fhir_path="bp-value", type="decimal", label="PA",
        extraction_group_path=["vital-signs-bp"],
        group_target_profile="http://hl7.org/fhir/StructureDefinition/Observation",
        extraction_path=ExtractionPath(
            structure_definition_url="http://example.org/fhir/StructureDefinition/SomeOtherSD",
            resource_type="Observation", path="Observation.valueDecimal", verified=True,
        ),
    )
    plan = _plan([slot])
    qr = _qr([{"linkId": "bp-value", "answer": [{"valueDecimal": 120.0}]}])

    _, _, resource_profiles = ExtractionService().extract_bundle(qr, plan, with_trace=True)

    assert resource_profiles == ["http://hl7.org/fhir/StructureDefinition/Observation"]


def test_extract_bundle_no_profile_when_slots_disagree():
    slot_a = SlotSpec(
        slot_id="birth-date", fhir_path="birth-date", type="date", label="Nascimento",
        extraction_path=ExtractionPath(
            structure_definition_url="http://hl7.org/fhir/StructureDefinition/Patient",
            resource_type="Patient", path="Patient.birthDate", verified=True,
        ),
    )
    slot_b = SlotSpec(
        slot_id="gender", fhir_path="gender", type="string", label="Sexo",
        extraction_path=ExtractionPath(
            structure_definition_url="http://example.org/fhir/StructureDefinition/CustomPatient",
            resource_type="Patient", path="Patient.gender", verified=True,
        ),
    )
    plan = _plan([slot_a, slot_b])
    qr = _qr([
        {"linkId": "birth-date", "answer": [{"valueDate": "1990-01-01"}]},
        {"linkId": "gender", "answer": [{"valueString": "female"}]},
    ])

    _, _, resource_profiles = ExtractionService().extract_bundle(qr, plan, with_trace=True)

    assert resource_profiles == [None]


# ---------- Fase 2.4: sdc-questionnaire-definitionExtract ----------

def test_extract_bundle_sets_meta_profile_when_establishing_sd_is_a_profile():
    slot = SlotSpec(
        slot_id="bp-value", fhir_path="bp-value", type="integer", label="PA",
        extraction_group_path=["vital-signs-bp"],
        group_target_profile="http://example.org/fhir/StructureDefinition/BloodPressureObservation",
        extraction_semantics="sdc-definition-extract",
        extraction_path=ExtractionPath(
            structure_definition_url="http://example.org/fhir/StructureDefinition/BloodPressureObservation",
            resource_type="Observation", path="Observation.valueInteger", verified=True,
        ),
    )
    plan = _plan([slot])
    qr = _qr([{"linkId": "bp-value", "answer": [{"valueInteger": 120}]}])

    bundle = ExtractionService().extract_bundle(qr, plan)

    obs = _bundle_resource(bundle, "Observation")
    assert obs["meta"]["profile"] == ["http://example.org/fhir/StructureDefinition/BloodPressureObservation"]


def test_extract_bundle_no_meta_profile_when_establishing_sd_is_base_core_type():
    slot = SlotSpec(
        slot_id="birth-date", fhir_path="birth-date", type="date", label="Nascimento",
        extraction_path=ExtractionPath(
            structure_definition_url="http://hl7.org/fhir/StructureDefinition/Patient",
            resource_type="Patient", path="Patient.birthDate", verified=True,
        ),
    )
    plan = _plan([slot])
    qr = _qr([{"linkId": "birth-date", "answer": [{"valueDate": "1990-01-01"}]}])

    bundle = ExtractionService().extract_bundle(qr, plan)

    patient = _bundle_resource(bundle, "Patient")
    assert "meta" not in patient


def test_extract_bundle_root_extraction_creates_resource_even_without_answers():
    root_extraction = SdcDefinitionExtract(
        structure_definition_url="http://hl7.org/fhir/StructureDefinition/QuestionnaireResponse",
        resource_type="QuestionnaireResponse",  # normalmente preenchido por PlanService ao resolver a SD
    )
    slot = SlotSpec(
        slot_id="unrelated", fhir_path="unrelated", type="string", label="N/A",
        extraction_path=ExtractionPath(
            structure_definition_url="http://hl7.org/fhir/StructureDefinition/Patient",
            resource_type="Patient", path="Patient.gender",
        ),
    )
    plan = _plan([slot], root_extraction=root_extraction)
    qr = _qr([])  # nenhuma resposta

    bundle = ExtractionService().extract_bundle(qr, plan)

    types = [e["resource"]["resourceType"] for e in bundle["entry"]]
    assert "QuestionnaireResponse" in types


def test_extract_bundle_root_extraction_with_unresolved_type_does_not_seed_resource():
    # resource_type=None (default) é o estado "SD não resolvida" (ver
    # PlanService/SdcDefinitionExtract) — degrada graciosamente, não tenta
    # criar um recurso sem saber o resourceType.
    root_extraction = SdcDefinitionExtract(
        structure_definition_url="http://example.org/fhir/StructureDefinition/NaoResolvida",
    )
    slot = SlotSpec(
        slot_id="unrelated", fhir_path="unrelated", type="string", label="N/A",
        extraction_path=ExtractionPath(
            structure_definition_url="http://hl7.org/fhir/StructureDefinition/Patient",
            resource_type="Patient", path="Patient.gender",
        ),
    )
    plan = _plan([slot], root_extraction=root_extraction)
    qr = _qr([{"linkId": "unrelated", "answer": [{"valueString": "female"}]}])

    bundle = ExtractionService().extract_bundle(qr, plan)

    types = [e["resource"]["resourceType"] for e in bundle["entry"]]
    assert types == ["Patient"]  # nenhum recurso "fantasma" sem resourceType conhecido


def test_trace_records_sdc_extraction_semantics():
    slot = SlotSpec(
        slot_id="bp-value", fhir_path="bp-value", type="integer", label="PA",
        extraction_group_path=["vital-signs-bp"],
        extraction_semantics="sdc-definition-extract",
        extraction_path=ExtractionPath(
            structure_definition_url="http://hl7.org/fhir/StructureDefinition/Observation",
            resource_type="Observation", path="Observation.valueInteger",
        ),
    )
    plan = _plan([slot])
    qr = _qr([{"linkId": "bp-value", "answer": [{"valueInteger": 120}]}])

    _, trace, _ = ExtractionService().extract_bundle(qr, plan, with_trace=True)

    assert trace[0]["extraction_semantics"] == "sdc-definition-extract"


def test_to_transaction_bundle_wraps_entries_with_post_request():
    collection_bundle = {"resourceType": "Bundle", "type": "collection",
                          "entry": [{"resource": {"resourceType": "Patient", "birthDate": "1990-01-01"}}]}

    tx = to_transaction_bundle(collection_bundle)

    assert tx["type"] == "transaction"
    assert tx["entry"] == [{
        "resource": {"resourceType": "Patient", "birthDate": "1990-01-01"},
        "request": {"method": "POST", "url": "Patient"},
    }]
