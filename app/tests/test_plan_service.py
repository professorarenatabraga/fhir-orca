import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.models.terminology import ValueSetExpansionResult
from src.services.artifacts_service import flatten_valueset_concepts
from src.services.plan_service import (
    PlanService, build_slots_from_questionnaire_items, collect_answer_value_set_refs,
    collect_structure_definition_refs,
)
from src.services.structure_definition_resolver import index_snapshot_elements

FIXTURES = Path(__file__).parent / "fixtures"
CORE_DIR = Path(__file__).parent.parent / "src" / "services" / "fhir_r4_core"


def _load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


@pytest.fixture
def questionnaire() -> dict:
    return _load("questionnaire_full.json")


@pytest.fixture
def valueset() -> dict:
    return _load("valueset_yes_no.json")


def _resolved_valuesets(questionnaire: dict, valueset: dict) -> dict:
    refs = collect_answer_value_set_refs(questionnaire["item"])
    return {ref: (flatten_valueset_concepts(valueset), "local-fallback") for ref in refs}


def _slots_by_id(questionnaire: dict, resolved_valuesets: dict) -> dict:
    slots = build_slots_from_questionnaire_items(questionnaire["item"], resolved_valuesets)
    return {s.slot_id: s for s in slots}


def test_inline_answer_option_parsed(questionnaire, valueset):
    slots = _slots_by_id(questionnaire, _resolved_valuesets(questionnaire, valueset))
    gender = slots["patient-gender"]
    assert gender.value_set_url is None
    codes = {o.code for o in gender.answer_options}
    assert codes == {"male", "female"}


def test_answer_value_set_resolved_via_prefetched_dict(questionnaire, valueset):
    resolved = _resolved_valuesets(questionnaire, valueset)
    slots = _slots_by_id(questionnaire, resolved)
    smoker = slots["smoker"]
    codes = {o.code for o in smoker.answer_options}
    assert codes == {"yes", "no"}
    assert smoker.answer_options_source == "local-fallback"


def test_inline_answer_option_has_no_answer_options_source(questionnaire, valueset):
    slots = _slots_by_id(questionnaire, _resolved_valuesets(questionnaire, valueset))
    assert slots["patient-gender"].answer_options_source is None


def test_nested_group_path(questionnaire, valueset):
    slots = _slots_by_id(questionnaire, _resolved_valuesets(questionnaire, valueset))
    assert slots["age"].group_path == ["demografia"]


def test_enable_when_parsed(questionnaire, valueset):
    slots = _slots_by_id(questionnaire, _resolved_valuesets(questionnaire, valueset))
    cond = slots["smoking-years"].enable_when
    assert len(cond) == 1
    assert cond[0].question == "smoker"
    assert cond[0].operator == "="
    assert cond[0].answer == "yes"


def test_integer_type_not_collapsed_to_string(questionnaire, valueset):
    slots = _slots_by_id(questionnaire, _resolved_valuesets(questionnaire, valueset))
    assert slots["age"].type == "integer"
    assert slots["smoking-years"].type == "integer"


def test_answer_option_and_answer_value_set_conflict_raises():
    items = [{
        "linkId": "bad-item",
        "type": "choice",
        "answerOption": [{"valueString": "a"}],
        "answerValueSet": "http://example.org/fhir/ValueSet/whatever",
    }]
    with pytest.raises(ValueError):
        build_slots_from_questionnaire_items(items, {})


def test_group_level_definition_creates_distinct_extraction_group_paths(questionnaire, valueset):
    slots = _slots_by_id(questionnaire, _resolved_valuesets(questionnaire, valueset))
    bp = slots["bp-value"]
    hr = slots["hr-value"]
    assert bp.extraction_group_path == ["vital-signs-bp"]
    assert hr.extraction_group_path == ["vital-signs-hr"]
    assert bp.extraction_group_path != hr.extraction_group_path


def test_slot_without_group_definition_has_empty_extraction_group_path(questionnaire, valueset):
    slots = _slots_by_id(questionnaire, _resolved_valuesets(questionnaire, valueset))
    assert slots["age"].extraction_group_path == []


def _observation_structure_def():
    content = json.loads((CORE_DIR / "StructureDefinition-Observation.json").read_text())
    return index_snapshot_elements(content), "test-source"


def _patient_structure_def():
    content = json.loads((CORE_DIR / "StructureDefinition-Patient.json").read_text())
    return index_snapshot_elements(content), "test-source"


def _questionnaire_response_structure_def():
    content = json.loads((CORE_DIR / "StructureDefinition-QuestionnaireResponse.json").read_text())
    return index_snapshot_elements(content), "test-source"


def _medication_statement_structure_def():
    content = json.loads((CORE_DIR / "StructureDefinition-MedicationStatement.json").read_text())
    return index_snapshot_elements(content), "test-source"


def _dosage_structure_def():
    content = json.loads((CORE_DIR / "StructureDefinition-Dosage.json").read_text())
    return index_snapshot_elements(content), "test-source"


def _codeable_concept_structure_def():
    content = json.loads((CORE_DIR / "StructureDefinition-CodeableConcept.json").read_text())
    return index_snapshot_elements(content), "test-source"


def test_structure_definition_resolution_rejects_incompatible_type():
    items = [{
        "linkId": "bp-value", "type": "decimal", "text": "Pressão",
        "definition": "http://hl7.org/fhir/StructureDefinition/Observation#Observation.valueDecimal",
    }]
    resolved_sds = {"http://hl7.org/fhir/StructureDefinition/Observation": _observation_structure_def()}
    with pytest.raises(ValueError, match="valueDecimal|Quantity"):
        build_slots_from_questionnaire_items(items, {}, resolved_structure_defs=resolved_sds)


def test_structure_definition_not_found_degrades_gracefully():
    items = [{
        "linkId": "bp-value", "type": "decimal", "text": "Pressão",
        "definition": "http://hl7.org/fhir/StructureDefinition/Observation#Observation.valueDecimal",
    }]
    slots = build_slots_from_questionnaire_items(items, {}, resolved_structure_defs={})
    assert slots[0].extraction_path.verified is False
    assert slots[0].extraction_path.source is None


def test_group_target_profile_propagates_from_resolved_group_definition(questionnaire, valueset):
    resolved_sds = {"http://hl7.org/fhir/StructureDefinition/Observation": _observation_structure_def()}
    slots = build_slots_from_questionnaire_items(
        questionnaire["item"], _resolved_valuesets(questionnaire, valueset), resolved_structure_defs=resolved_sds,
    )
    by_id = {s.slot_id: s for s in slots}
    assert by_id["bp-value"].group_target_profile == "http://hl7.org/fhir/StructureDefinition/Observation"
    assert by_id["hr-value"].group_target_profile == "http://hl7.org/fhir/StructureDefinition/Observation"
    assert by_id["age"].group_target_profile is None  # sem fronteira de grupo


def test_group_target_profile_none_when_group_structure_definition_not_resolved(questionnaire, valueset):
    slots = build_slots_from_questionnaire_items(
        questionnaire["item"], _resolved_valuesets(questionnaire, valueset), resolved_structure_defs={},
    )
    by_id = {s.slot_id: s for s in slots}
    assert by_id["bp-value"].group_target_profile is None


def test_structure_definition_resolution_accepts_valid_target():
    items = [{
        "linkId": "bp-value", "type": "decimal", "text": "Pressão",
        "definition": "http://hl7.org/fhir/StructureDefinition/Observation#Observation.valueQuantity.value",
    }]
    resolved_sds = {"http://hl7.org/fhir/StructureDefinition/Observation": _observation_structure_def()}
    slots = build_slots_from_questionnaire_items(items, {}, resolved_structure_defs=resolved_sds)
    assert slots[0].extraction_path.verified is True
    assert slots[0].extraction_path.source == "test-source"


# ---------- PROTOCOL_AMENDMENT_002.md — Gap B, Gap C, Gap A ----------

_SDC_DEFINITION_EXTRACT_URL = "http://hl7.org/fhir/uv/sdc/StructureDefinition/sdc-questionnaire-definitionExtract"
_SDC_DEFINITION_EXTRACT_VALUE_URL = "http://hl7.org/fhir/uv/sdc/StructureDefinition/sdc-questionnaire-definitionExtractValue"
_MEDICATION_STATEMENT_URL = "http://hl7.org/fhir/StructureDefinition/MedicationStatement"


def _medications_group_item(*, extra_extensions=None, children=None):
    extensions = [{
        "url": _SDC_DEFINITION_EXTRACT_URL,
        "extension": [{"url": "definition", "valueCanonical": _MEDICATION_STATEMENT_URL}],
    }] + (extra_extensions or [])
    return {
        "linkId": "medications", "type": "group", "repeats": True, "extension": extensions,
        "item": children or [{
            "linkId": "med-dose", "type": "decimal", "text": "Dose",
            "definition": f"{_MEDICATION_STATEMENT_URL}#MedicationStatement.dosage.doseAndRate.doseQuantity.value",
        }],
    }


def test_gap_b_dosage_and_doseandrate_repeating_segments_reach_slot(questionnaire, valueset):
    """PROTOCOL_AMENDMENT_002.md Gap B: com Dosage TAMBÉM resolvido (o
    ExtractionPath do slot herda os segmentos repetidos calculados a partir
    da cardinalidade real, atravessando MedicationStatement -> Dosage)."""
    resolved_sds = {
        _MEDICATION_STATEMENT_URL: _medication_statement_structure_def(),
        "http://hl7.org/fhir/StructureDefinition/Dosage": _dosage_structure_def(),
    }
    items = [_medications_group_item()]
    slots = build_slots_from_questionnaire_items(items, {}, resolved_structure_defs=resolved_sds)
    dose = next(s for s in slots if s.slot_id == "med-dose")
    assert dose.extraction_path.verified is True
    assert dose.extraction_path.repeating_segments == ["dosage", "doseAndRate"]


# ---------- PROTOCOL_AMENDMENT_003.md — SlotSpec.group_repeats ----------

def test_slot_in_repeating_group_gets_group_repeats_true():
    resolved_sds = {_MEDICATION_STATEMENT_URL: _medication_statement_structure_def()}
    items = [_medications_group_item()]
    slots = build_slots_from_questionnaire_items(items, {}, resolved_structure_defs=resolved_sds)
    dose = next(s for s in slots if s.slot_id == "med-dose")
    assert dose.group_repeats is True


def test_slot_in_non_repeating_group_gets_group_repeats_false(questionnaire, valueset):
    """Regressão: Q2-style (vital-signs-bp, repeats não setado no item) continua False."""
    resolved_sds = {"http://hl7.org/fhir/StructureDefinition/Observation": _observation_structure_def()}
    slots = build_slots_from_questionnaire_items(
        questionnaire["item"], _resolved_valuesets(questionnaire, valueset), resolved_structure_defs=resolved_sds,
    )
    by_id = {s.slot_id: s for s in slots}
    assert by_id["bp-value"].group_repeats is False


def test_gap_b_without_dosage_structure_definition_degrades_to_no_repeating_segments(questionnaire, valueset):
    """Regressão: sem Dosage vendorizado, comportamento idêntico a antes do
    amendment — ainda verificado (MedicationStatement.dosage em si resolve),
    mas sem atravessar para dentro do datatype."""
    resolved_sds = {_MEDICATION_STATEMENT_URL: _medication_statement_structure_def()}
    items = [_medications_group_item()]
    slots = build_slots_from_questionnaire_items(items, {}, resolved_structure_defs=resolved_sds)
    dose = next(s for s in slots if s.slot_id == "med-dose")
    assert dose.extraction_path.verified is True
    assert dose.extraction_path.repeating_segments == ["dosage"]


def test_gap_c_medication_codeable_concept_bare_terminal_verified():
    """PROTOCOL_AMENDMENT_002.md Gap C: medicationCodeableConcept como
    terminal (sem subcaminho) — antes rejeitado (CodeableConcept não estava
    em CHOICE_COMPLEX_TYPES_SUPPORTED)."""
    resolved_sds = {_MEDICATION_STATEMENT_URL: _medication_statement_structure_def()}
    items = [_medications_group_item(children=[{
        "linkId": "med-name", "type": "choice", "text": "Medicamento", "answerValueSet": "http://example.org/vs",
        "definition": f"{_MEDICATION_STATEMENT_URL}#MedicationStatement.medicationCodeableConcept",
    }])]
    slots = build_slots_from_questionnaire_items(items, {}, resolved_structure_defs=resolved_sds)
    name = next(s for s in slots if s.slot_id == "med-name")
    assert name.extraction_path.verified is True
    assert name.extraction_path.resolved_type_code == "CodeableConcept"


def _extract_value_ext(definition: str, expression: str) -> dict:
    return {
        "url": _SDC_DEFINITION_EXTRACT_VALUE_URL,
        "extension": [
            {"url": "definition", "valueString": definition},
            {"url": "expression", "valueExpression": {"language": "text/fhirpath", "expression": expression}},
        ],
    }


def test_gap_a_supported_extract_value_collected_with_resolved_target():
    """definition (destino, MESMO formato de item.definition) e expression
    (origem) são responsabilidades distintas — 'target' vem de 'definition',
    resolvido/verificado contra o StructureDefinition real, não inferido do
    texto da expression."""
    resolved_sds = {_MEDICATION_STATEMENT_URL: _medication_statement_structure_def()}
    extract_value_ext = _extract_value_ext(f"{_MEDICATION_STATEMENT_URL}#MedicationStatement.subject", "%resource.subject")
    items = [_medications_group_item(extra_extensions=[extract_value_ext])]
    collected = []
    build_slots_from_questionnaire_items(
        items, {}, resolved_structure_defs=resolved_sds, collected_extract_values=collected,
    )
    assert len(collected) == 1
    ev = collected[0]
    assert ev.supported is True
    assert ev.target.resource_type == "MedicationStatement"
    assert ev.target.path == "MedicationStatement.subject"
    assert ev.target.verified is True
    assert ev.target.resolved_type_code == "Reference"
    assert ev.group_path == ["medications"]


def test_gap_a_unsupported_expression_marks_scope_unsupported_not_silently_ignored():
    resolved_sds = {_MEDICATION_STATEMENT_URL: _medication_statement_structure_def()}
    extract_value_ext = _extract_value_ext(f"{_MEDICATION_STATEMENT_URL}#MedicationStatement.subject", "%resource.encounter")
    items = [_medications_group_item(extra_extensions=[extract_value_ext])]
    collected = []
    slots = build_slots_from_questionnaire_items(
        items, {}, resolved_structure_defs=resolved_sds, collected_extract_values=collected,
    )
    assert collected[0].supported is False
    dose = next(s for s in slots if s.slot_id == "med-dose")
    assert any("definitionExtractValue" in f for f in dose.sdc_unsupported_features)


def test_gap_a_definition_canonical_mismatch_with_scope_is_rejected():
    """Review round, check 1: o destino vem de 'definition', e seu canonical
    PRECISA casar com o que o escopo sdc-questionnaire-definitionExtract já
    estabeleceu — não pode apontar para outro resource/profile."""
    resolved_sds = {
        _MEDICATION_STATEMENT_URL: _medication_statement_structure_def(),
        "http://hl7.org/fhir/StructureDefinition/Patient": _patient_structure_def(),
    }
    extract_value_ext = _extract_value_ext(
        "http://hl7.org/fhir/StructureDefinition/Patient#Patient.birthDate", "%resource.subject",
    )
    items = [_medications_group_item(extra_extensions=[extract_value_ext])]
    with pytest.raises(ValueError, match="canonicals precisam casar"):
        build_slots_from_questionnaire_items(items, {}, resolved_structure_defs=resolved_sds)


def test_gap_a_expression_type_incompatible_with_resolved_target_is_rejected():
    """Review round, check 1: '%resource.subject' produz Reference — apontar
    para um elemento resolvido como 'code' (MedicationStatement.status) é
    Questionnaire não conformante, não uma cópia às cegas."""
    resolved_sds = {_MEDICATION_STATEMENT_URL: _medication_statement_structure_def()}
    extract_value_ext = _extract_value_ext(
        f"{_MEDICATION_STATEMENT_URL}#MedicationStatement.status", "%resource.subject",
    )
    items = [_medications_group_item(extra_extensions=[extract_value_ext])]
    with pytest.raises(ValueError, match="incompatível"):
        build_slots_from_questionnaire_items(items, {}, resolved_structure_defs=resolved_sds)


# ---------- PlanService._resolve_valueset (Fase 2.3: $expand + fallback) ----------

class _FakeArtifactServiceForVs:
    def __init__(self, content=None):
        self._content = content

    async def get_artifact(self, url, version):
        if self._content is None:
            raise KeyError("não encontrado")
        return SimpleNamespace(content=self._content)


class _FakeTerminologyServiceForVs:
    def __init__(self, result: ValueSetExpansionResult):
        self._result = result

    async def expand_value_set(self, url, version=None, inline_content=None):
        return self._result


def _plan_service_with_fakes(expansion_result, artifact_content=None) -> PlanService:
    svc = PlanService()
    svc.artifact_service = _FakeArtifactServiceForVs(artifact_content)
    svc.terminology_service = _FakeTerminologyServiceForVs(expansion_result)
    return svc


def test_resolve_valueset_uses_expand_result_when_completed():
    expansion = ValueSetExpansionResult(
        value_set_url="http://example.org/vs", execution_status="completed",
        codes=[{"code": "yes", "display": "Sim", "system": "http://example.org/cs"}],
        source="terminology-server-$expand",
    )
    svc = _plan_service_with_fakes(expansion)
    codes, source = asyncio.run(svc._resolve_valueset("http://example.org/vs"))
    assert codes == [{"system": "http://example.org/cs", "code": "yes", "display": "Sim"}]
    assert source == "terminology-server-$expand"


def test_resolve_valueset_falls_back_locally_when_expand_unavailable(valueset):
    expansion = ValueSetExpansionResult(
        value_set_url="http://example.org/vs", execution_status="unavailable", reason="value_set_not_found",
        source="terminology-server-$expand",
    )
    svc = _plan_service_with_fakes(expansion, artifact_content=valueset)
    codes, source = asyncio.run(svc._resolve_valueset("http://example.org/vs"))
    assert {c["code"] for c in codes} == {"yes", "no"}
    assert source == "local-fallback"


# ---------- Fase 2.4: sdc-questionnaire-definitionExtract ----------

SDC_EXT_URL = "http://hl7.org/fhir/uv/sdc/StructureDefinition/sdc-questionnaire-definitionExtract"


def _sdc_extension(definition: str) -> dict:
    return {"url": SDC_EXT_URL, "extension": [{"url": "definition", "valueString": definition}]}


@pytest.fixture
def sdc_questionnaire() -> dict:
    return _load("questionnaire_sdc_definition_extract.json")


def test_sdc_definition_extract_group_marks_extraction_semantics(sdc_questionnaire):
    resolved_sds = {"http://hl7.org/fhir/StructureDefinition/Observation": _observation_structure_def()}
    slots = build_slots_from_questionnaire_items(
        sdc_questionnaire["item"], {}, resolved_structure_defs=resolved_sds,
    )
    by_id = {s.slot_id: s for s in slots}
    assert by_id["bp-value"].extraction_semantics == "sdc-definition-extract"
    assert by_id["hr-value"].extraction_semantics == "sdc-definition-extract"
    assert by_id["bp-value"].group_target_profile == "http://hl7.org/fhir/StructureDefinition/Observation"
    assert by_id["bp-value"].sdc_unsupported_features == []


def test_sdc_definition_extract_unresolved_structure_definition_degrades_to_parent_scope(sdc_questionnaire):
    # SD do definitionExtract não resolvida em lugar nenhum -> degrada
    # graciosamente para o escopo herdado (legacy, na raiz), sem bloquear.
    slots = build_slots_from_questionnaire_items(
        sdc_questionnaire["item"], {}, resolved_structure_defs={},
    )
    by_id = {s.slot_id: s for s in slots}
    assert by_id["bp-value"].extraction_semantics == "legacy-definition-guided"
    assert by_id["bp-value"].group_target_profile is None


def test_sdc_definition_extract_canonical_mismatch_raises():
    items = [{
        "linkId": "vital-signs-bp", "text": "PA", "type": "group",
        "extension": [_sdc_extension("http://hl7.org/fhir/StructureDefinition/Observation")],
        "item": [{
            "linkId": "bp-value", "text": "Valor", "type": "date",
            # canonical incompatível de propósito: Patient em vez de Observation
            # (mas tipo/elemento válidos em si — isola o teste no casamento de canonical)
            "definition": "http://hl7.org/fhir/StructureDefinition/Patient#Patient.birthDate",
        }],
    }]
    resolved_sds = {
        "http://hl7.org/fhir/StructureDefinition/Observation": _observation_structure_def(),
        "http://hl7.org/fhir/StructureDefinition/Patient": _patient_structure_def(),
    }
    with pytest.raises(ValueError, match="canonicals precisam casar"):
        build_slots_from_questionnaire_items(items, {}, resolved_structure_defs=resolved_sds)


def test_legacy_fixtures_keep_legacy_extraction_semantics_regression(questionnaire, valueset):
    """Fixtures pré-Fase-2.4 (sem a extensão SDC real) continuam caindo no
    fallback legado — nenhuma mudança de comportamento para o Questionnaire
    já existente na suíte."""
    resolved_sds = {"http://hl7.org/fhir/StructureDefinition/Observation": _observation_structure_def()}
    slots = build_slots_from_questionnaire_items(
        questionnaire["item"], _resolved_valuesets(questionnaire, valueset), resolved_structure_defs=resolved_sds,
    )
    by_id = {s.slot_id: s for s in slots}
    assert by_id["bp-value"].extraction_semantics == "legacy-definition-guided"
    assert by_id["age"].extraction_semantics == "legacy-definition-guided"


def test_multiple_definition_extract_in_same_scope_flows_into_slot_unsupported_features():
    # SDC STU4 permite múltiplas ocorrências no mesmo escopo (perfis
    # distintos coexistindo) — este subset estabelece a fronteira a partir da
    # primeira, mas a ambiguidade tem que chegar ao slot (nunca ser
    # silenciosamente descartada), pois é dali que o gate strict/permissive
    # (all_sdc_aligned) lê.
    items = [{
        "linkId": "vital-signs-bp", "text": "PA", "type": "group",
        "extension": [
            _sdc_extension("http://hl7.org/fhir/StructureDefinition/Observation"),
            _sdc_extension("http://example.org/fhir/StructureDefinition/VitalSignsObservation"),
        ],
        "item": [{
            "linkId": "bp-value", "text": "Valor", "type": "integer",
            "definition": "http://hl7.org/fhir/StructureDefinition/Observation#Observation.valueInteger",
        }],
    }]
    resolved_sds = {"http://hl7.org/fhir/StructureDefinition/Observation": _observation_structure_def()}
    slots = build_slots_from_questionnaire_items(items, {}, resolved_structure_defs=resolved_sds)
    by_id = {s.slot_id: s for s in slots}
    assert by_id["bp-value"].extraction_semantics == "sdc-definition-extract"
    assert "multiple-definitionExtract" in by_id["bp-value"].sdc_unsupported_features


def test_collect_structure_definition_refs_includes_sdc_extension_urls(sdc_questionnaire):
    refs = collect_structure_definition_refs(sdc_questionnaire["item"])
    assert "http://hl7.org/fhir/StructureDefinition/Observation" in refs


def test_root_definition_extract_populates_interview_plan(sdc_questionnaire, tmp_path, monkeypatch):
    # Exercita a camada de I/O (get_plan_from_questionnaire_url) via fakes,
    # focando em root_extraction — não repete os testes de resolução de
    # ValueSet/SD já cobertos acima nem em outros testes deste arquivo.
    class _FakeArtifactService:
        def __init__(self, questionnaire_json, sd_index):
            self._q = questionnaire_json
            self._sd_index = sd_index

        async def get_artifact(self, url, version):
            if url == sdc_questionnaire["url"]:
                return SimpleNamespace(content=self._q)
            raise KeyError(url)

        async def get_structure_definition_snapshot(self, url, version):
            return self._sd_index.get(url)

    class _FakeTerminologyService:
        async def expand_value_set(self, *a, **kw):
            raise AssertionError("não deveria ser chamado (Questionnaire sem answerValueSet)")

    svc = PlanService()
    sd_index = {
        "http://hl7.org/fhir/StructureDefinition/Observation": _observation_structure_def(),
        "http://hl7.org/fhir/StructureDefinition/QuestionnaireResponse": _questionnaire_response_structure_def(),
    }
    svc.artifact_service = _FakeArtifactService(sdc_questionnaire, sd_index)
    svc.terminology_service = _FakeTerminologyService()

    plan = asyncio.run(svc.get_plan_from_questionnaire_url(sdc_questionnaire["url"]))

    assert plan.root_extraction is not None
    assert plan.root_extraction.resource_type == "QuestionnaireResponse"
    assert plan.root_extraction.structure_definition_url == "http://hl7.org/fhir/StructureDefinition/QuestionnaireResponse"


# ---------- PROTOCOL_AMENDMENT_006.md: root definitionExtract -> slots soltos ----------

@pytest.fixture
def sdc_root_and_group_questionnaire() -> dict:
    return _load("questionnaire_sdc_root_and_group.json")


def test_root_definition_extract_propagates_sdc_semantics_to_top_level_slots(sdc_root_and_group_questionnaire, monkeypatch):
    """O bug que PROTOCOL_AMENDMENT_006.md corrige: antes desta correção,
    um definitionExtract NA RAIZ do Questionnaire só alimentava a criação
    automática do recurso raiz — nunca propagava extraction_semantics=
    'sdc-definition-extract' para os itens soltos (fora de qualquer
    'group'), que ficavam presos no default 'legacy-definition-guided'
    mesmo com um escopo SDC real estabelecido. 'patient-name' está solto
    na raiz deste fixture (não dentro de nenhum group)."""
    class _FakeArtifactService:
        def __init__(self, questionnaire_json, sd_index):
            self._q = questionnaire_json
            self._sd_index = sd_index

        async def get_artifact(self, url, version):
            if url == sdc_root_and_group_questionnaire["url"]:
                return SimpleNamespace(content=self._q)
            raise KeyError(url)

        async def get_structure_definition_snapshot(self, url, version):
            return self._sd_index.get(url)

    class _FakeTerminologyService:
        async def expand_value_set(self, *a, **kw):
            raise AssertionError("não deveria ser chamado (Questionnaire sem answerValueSet)")

    svc = PlanService()
    sd_index = {
        "http://hl7.org/fhir/StructureDefinition/Observation": _observation_structure_def(),
        "http://hl7.org/fhir/StructureDefinition/Patient": _patient_structure_def(),
    }
    svc.artifact_service = _FakeArtifactService(sdc_root_and_group_questionnaire, sd_index)
    svc.terminology_service = _FakeTerminologyService()

    plan = asyncio.run(svc.get_plan_from_questionnaire_url(sdc_root_and_group_questionnaire["url"]))
    by_id = {s.slot_id: s for s in plan.slots}

    assert plan.root_extraction is not None
    assert plan.root_extraction.resource_type == "Patient"
    # O ponto central: o slot solto na raiz agora É sdc-definition-extract,
    # não mais o default legacy.
    assert by_id["patient-name"].extraction_semantics == "sdc-definition-extract"
    assert by_id["patient-name"].sdc_unsupported_features == []
    # E o grupo Observation, que TEM sua própria extensão SDC, continua
    # estabelecendo o PRÓPRIO escopo (Observation) — nunca herda o Patient
    # do pai só porque agora o pai também é sdc-definition-extract.
    assert by_id["bp-value"].extraction_semantics == "sdc-definition-extract"
    assert by_id["bp-value"].group_target_profile == "http://hl7.org/fhir/StructureDefinition/Observation"


def test_root_definition_extract_resource_created_even_with_zero_answers():
    """Regra normativa SDC citada no próprio código de extraction_service.py:
    um definitionExtract na raiz do Questionnaire é SEMPRE extraído, mesmo
    que nenhuma resposta contribua para ele — verificado end-to-end aqui
    (build -> extract), não só que root_extraction.resource_type existe."""
    from src.models.interview import InterviewPlan, SessionState, SlotSpec
    from src.services.extraction_service import ExtractionService
    from src.services.questionnaire_response_service import QuestionnaireResponseBuilder
    from src.models.interview import SdcDefinitionExtract

    plan = InterviewPlan(
        profile_url="http://example.org/fhir/Questionnaire/x|1.0",
        slots=[SlotSpec(slot_id="patient-name", fhir_path="patient-name", type="string", label="Nome")],
        root_extraction=SdcDefinitionExtract(
            structure_definition_url="http://hl7.org/fhir/StructureDefinition/Patient", resource_type="Patient",
        ),
    )
    state = SessionState(session_id="s1", profile_url=plan.profile_url, filled={})  # NENHUMA resposta

    qr = QuestionnaireResponseBuilder().build(state, plan)
    assert "item" not in qr  # PROTOCOL_AMENDMENT_005.md: nada respondido -> sem 'item'

    bundle, _, _ = ExtractionService().extract_bundle(qr, plan, with_trace=True)
    resource_types = [e["resource"]["resourceType"] for e in bundle["entry"]]
    assert resource_types == ["Patient"]
    patient = bundle["entry"][0]["resource"]
    assert patient == {"resourceType": "Patient"}  # criado, vazio — não omitido


def test_resolve_valueset_degrades_gracefully_when_expand_unavailable_and_not_trivially_enumerable():
    non_trivial_vs = {
        "resourceType": "ValueSet", "url": "http://example.org/vs",
        "compose": {"include": [{"system": "http://snomed.info/sct", "filter": [{"property": "concept", "op": "is-a", "value": "1"}]}]},
    }
    expansion = ValueSetExpansionResult(
        value_set_url="http://example.org/vs", execution_status="unavailable", reason="expansion_failed",
        source="terminology-server-$expand",
    )
    svc = _plan_service_with_fakes(expansion, artifact_content=non_trivial_vs)
    codes, source = asyncio.run(svc._resolve_valueset("http://example.org/vs"))
    assert codes == []
    assert source is None
