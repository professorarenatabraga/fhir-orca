from src.services.definition_parser import parse_definition, parse_definition_extract, split_fhirpath_segments

SDC_EXT_URL = "http://hl7.org/fhir/uv/sdc/StructureDefinition/sdc-questionnaire-definitionExtract"


def test_parse_definition_valid():
    ep = parse_definition("http://hl7.org/fhir/StructureDefinition/Patient#Patient.birthDate")
    assert ep is not None
    assert ep.structure_definition_url == "http://hl7.org/fhir/StructureDefinition/Patient"
    assert ep.resource_type == "Patient"
    assert ep.path == "Patient.birthDate"


def test_split_fhirpath_segments_extension_with_dots_in_url():
    # regressão: a URL dentro de extension(...) contém pontos e não pode
    # quebrar a tokenização por '.'
    segments = split_fhirpath_segments(
        "Patient.extension('http://acme.org/fhir/StructureDefinition/risk-factor').valueDecimal"
    )
    assert segments == [
        "Patient",
        "extension('http://acme.org/fhir/StructureDefinition/risk-factor')",
        "valueDecimal",
    ]


def test_parse_definition_malformed_returns_none(caplog):
    assert parse_definition("no-hash-here") is None
    assert parse_definition("http://example.org/StructureDefinition/Foo#") is None
    assert parse_definition(None) is None


# ---------- parse_definition_extract (Fase 2.4: SDC STU4 definitionExtract) ----------
#
# Ponto normativo confirmado na IG (hl7.org/fhir/uv/sdc/STU4/extraction.html):
# definitionExtract.definition é um canonical PURO (resource/profile canonical
# URL, opcionalmente versionado com '|versão') — DIFERENTE do formato
# '<canonical>#<Type>.<path>' de item.definition (que localiza um
# ElementDefinition dentro do snapshot). Os três casos abaixo são a checagem
# explícita pedida: canonical puro aceito, canonical versionado aceito,
# formato de item.definition (com '#') rejeitado.

def test_parse_definition_extract_accepts_pure_canonical():
    extensions = [{
        "url": SDC_EXT_URL,
        "extension": [{"url": "definition", "valueString": "http://hl7.org/fhir/StructureDefinition/Observation"}],
    }]
    sdc = parse_definition_extract(extensions)
    assert sdc is not None
    assert sdc.structure_definition_url == "http://hl7.org/fhir/StructureDefinition/Observation"
    assert sdc.resource_type is None  # só PlanService preenche, ao resolver a SD
    assert sdc.unsupported_features == []


def test_parse_definition_extract_accepts_versioned_canonical():
    extensions = [{
        "url": SDC_EXT_URL,
        "extension": [{"url": "definition", "valueString": "http://example.org/fhir/StructureDefinition/MyObservation|2.1.1"}],
    }]
    sdc = parse_definition_extract(extensions)
    assert sdc is not None
    assert sdc.structure_definition_url == "http://example.org/fhir/StructureDefinition/MyObservation|2.1.1"


def test_parse_definition_extract_rejects_item_definition_style_fragment(caplog):
    # formato de item.definition ('#Type.path') não é válido aqui — a IG
    # define definitionExtract.definition como canonical puro, sem fragmento.
    extensions = [{
        "url": SDC_EXT_URL,
        "extension": [{
            "url": "definition",
            "valueString": "http://hl7.org/fhir/StructureDefinition/Observation#Observation.value[x]",
        }],
    }]
    assert parse_definition_extract(extensions) is None


def test_parse_definition_extract_absent_returns_none():
    assert parse_definition_extract([]) is None
    assert parse_definition_extract(None) is None
    assert parse_definition_extract([{"url": "http://example.org/some-other-extension"}]) is None


def test_parse_definition_extract_missing_required_definition_subextension_returns_none(caplog):
    extensions = [{"url": SDC_EXT_URL, "extension": [{"url": "fullUrl", "valueString": "%resource.id"}]}]
    assert parse_definition_extract(extensions) is None


def test_parse_definition_extract_captures_expression_subextensions_as_unsupported():
    extensions = [{
        "url": SDC_EXT_URL,
        "extension": [
            {"url": "definition", "valueString": "http://hl7.org/fhir/StructureDefinition/Observation"},
            {"url": "fullUrl", "valueString": "'urn:uuid:' + %resource.id"},
            {"url": "ifNoneExist", "valueString": "identifier=123"},
        ],
    }]
    sdc = parse_definition_extract(extensions)
    assert sdc is not None
    assert set(sdc.unsupported_features) == {"fullUrl", "ifNoneExist"}
    assert sdc.full_url_expression == "'urn:uuid:' + %resource.id"
    assert sdc.if_none_exist_expression == "identifier=123"


# ---------- multiplicidade de definitionExtract no mesmo escopo ----------
#
# O SDC STU4 permite MÚLTIPLAS ocorrências desta extensão no mesmo escopo
# (perfis distintos coexistindo, cada 'definition' única dentro do escopo em
# que é introduzida). Este subset só estabelece a fronteira a partir da
# primeira ocorrência — mas a segunda NUNCA pode ser ignorada silenciosamente:
# tem que aparecer marcada, para que o gate strict/permissive já existente
# (all_sdc_aligned, via sdc_unsupported_features) reaja a ela.

def test_parse_definition_extract_single_occurrence_not_flagged_as_multiple():
    extensions = [{
        "url": SDC_EXT_URL,
        "extension": [{"url": "definition", "valueString": "http://hl7.org/fhir/StructureDefinition/Observation"}],
    }]
    sdc = parse_definition_extract(extensions)
    assert "multiple-definitionExtract" not in sdc.unsupported_features


def test_parse_definition_extract_multiple_occurrences_flagged_never_silently_ignored(caplog):
    extensions = [
        {
            "url": SDC_EXT_URL,
            "extension": [{"url": "definition", "valueString": "http://hl7.org/fhir/StructureDefinition/Observation"}],
        },
        {
            "url": SDC_EXT_URL,
            "extension": [{"url": "definition", "valueString": "http://example.org/fhir/StructureDefinition/VitalSignsObservation"}],
        },
    ]
    sdc = parse_definition_extract(extensions)
    assert sdc is not None
    # primeira ocorrência estabelece a fronteira (comportamento documentado)...
    assert sdc.structure_definition_url == "http://hl7.org/fhir/StructureDefinition/Observation"
    # ...mas a ambiguidade fica sinalizada, nunca escondida — mesmo canal que
    # já bloqueia em modo strict (evaluate_validation_policy/all_sdc_aligned).
    assert "multiple-definitionExtract" in sdc.unsupported_features
