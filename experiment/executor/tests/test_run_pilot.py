# experiment/executor/tests/test_run_pilot.py
"""
Unit tests for run_pilot.py's two-phase design:
  - Phase 1 (execution): checkpoint/resume mechanics, never a real LLM call
    (FakeLLMClient throughout). A unit whose last recorded outcome was a
    genuine success is never repeated; one whose last outcome was
    execution_failed IS retried.
  - Phase 2 (post-hoc external evaluation): batched, B/C-deduplicated,
    with a fallback to per-candidate batches on a detected batch-level
    crash. Never a real JVM/HL7 Validator CLI call (an injected fake
    HL7FhirValidatorCli, same convention as test_cli_wrapper.py).
"""
import asyncio
import json
from dataclasses import replace
from pathlib import Path

import pytest

from experiment.evaluator.models import ConformanceStatus, ExecutionStatus, ExternalStructuralResult
from experiment.evaluator.structural import HL7FhirValidatorCli, HL7ValidatorConfig
from experiment.executor.llm_client import FakeLLMClient
from experiment.executor.models import ExecutionConfig
from experiment.executor.narrative_extractor import build_user_prompt
from experiment.executor.questionnaire_specs import QUESTIONNAIRE_SPECS
from experiment.executor.run_executor import _load_plan
from experiment.executor import run_pilot as rp
from experiment.metrics.elements import GroundTruthElement, MissingnessState
from experiment.metrics.normalization import ElementType

_CONFIG = ExecutionConfig(provider="fake", model="fake-1", temperature=0.0, seed=1, max_retries=0,
                           timeout_seconds=5.0, prompt_version="test-1")


def pytest_run(coro):
    return asyncio.run(coro)


def _ground_truth():
    return [GroundTruthElement(element_id="med-status[0]", element_type=ElementType.TEXT, value="active",
                                state=MissingnessState.PRESENT_VALUE)]


# ---------- checkpoint plumbing ----------

def test_checkpoint_round_trip_keeps_latest_record_per_unit(tmp_path, monkeypatch):
    monkeypatch.setattr(rp, "CHECKPOINT_PATH", tmp_path / "checkpoint.jsonl")

    rp._append_checkpoint({"unit_key": "openai::q3::case-1::rep1::A", "execution_failed": True, "attempt": 1})
    loaded = rp._load_checkpoint()
    assert loaded["openai::q3::case-1::rep1::A"]["execution_failed"] is True

    rp._append_checkpoint({"unit_key": "openai::q3::case-1::rep1::A", "execution_failed": False, "attempt": 2})
    loaded = rp._load_checkpoint()
    assert len(loaded) == 1
    assert loaded["openai::q3::case-1::rep1::A"]["execution_failed"] is False
    assert loaded["openai::q3::case-1::rep1::A"]["attempt"] == 2


def test_checkpoint_missing_file_is_empty(tmp_path, monkeypatch):
    monkeypatch.setattr(rp, "CHECKPOINT_PATH", tmp_path / "does_not_exist.jsonl")
    assert rp._load_checkpoint() == {}


# ---------- Phase 1: execution units ----------

def test_run_condition_a_unit_writes_evidence_and_succeeds_marked_pending(tmp_path, monkeypatch):
    monkeypatch.setattr(rp, "EVIDENCE_ROOT", tmp_path)
    spec = QUESTIONNAIRE_SPECS["q3"]
    fake = FakeLLMClient({}, default={
        "resourceType": "Bundle", "type": "collection", "entry": [{"resource": {
            "resourceType": "MedicationStatement", "status": "active",
            "medicationCodeableConcept": {"coding": [{"system": "http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications", "code": "losartan"}]},
            "subject": {"reference": "Patient/case-1"},
        }}],
    })

    record = pytest_run(rp._run_condition_a_unit("q3", "case-1", "fake", 1, "narrativa", _ground_truth(), spec, fake, _CONFIG))

    assert record["execution_failed"] is False
    assert record["side"] == "A"
    assert record["unit_key"] == "fake::q3::case-1::rep1::A"
    # Fase 1 nunca decide externally_*: fica None + pending=True até a fase 2.
    assert record["externally_structurally_accepted"] is None
    assert record["externally_terminology_accepted"] is None
    assert record["external_evaluation_pending"] is True
    unit_dir = tmp_path / "fake" / "case-1__rep1"
    assert (unit_dir / "A_bundle.json").exists()
    assert (unit_dir / "A_evidence.json").exists()
    assert (unit_dir / "A_llm_calls.json").exists()


def test_run_condition_a_unit_marks_execution_failed_without_scoring_or_pending_eval(tmp_path, monkeypatch):
    monkeypatch.setattr(rp, "EVIDENCE_ROOT", tmp_path)
    spec = QUESTIONNAIRE_SPECS["q3"]
    fake = FakeLLMClient(canned={})

    record = pytest_run(rp._run_condition_a_unit("q3", "case-2", "fake", 1, "narrativa", _ground_truth(), spec, fake, _CONFIG))

    assert record["execution_failed"] is True
    assert record["element_score_records"] == []
    assert record["external_evaluation_pending"] is False  # nada a avaliar externamente


def test_run_bc_unit_shares_single_call_between_b_and_c(tmp_path, monkeypatch):
    monkeypatch.setattr(rp, "EVIDENCE_ROOT", tmp_path)
    plan = _load_plan("q3")
    spec = QUESTIONNAIRE_SPECS["q3"]
    narrative = "Losartana 50mg, ativa, desde 10/01/2024."
    prompt = build_user_prompt(plan, narrative)
    fake = FakeLLMClient({prompt: {
        "medications": [{"med-status": "active", "med-name": "losartan", "med-dose-value": 50, "med-dose-unit": "mg", "med-start": "2024-01-10"}],
    }})

    record = pytest_run(rp._run_bc_unit(
        "q3", "case-3", "fake", 1, narrative, _ground_truth(), plan, spec, fake, _CONFIG, "http://fake-hapi.invalid/fhir",
    ))

    assert len(fake.calls) == 1  # UMA chamada para B+C, não duas
    assert record["side"] == "BC"
    assert "B" in record["outcomes"] and "C" in record["outcomes"]
    assert record["outcomes"]["B"]["externally_structurally_accepted"] is None
    assert record["external_evaluation_pending"] is True
    unit_dir = tmp_path / "fake" / "case-3__rep1"
    assert (unit_dir / "BC_llm_calls.json").exists()
    assert not (unit_dir / "B_llm_calls.json").exists()  # nunca duplicado por condição


def test_run_provider_phase1_resume_skips_success_but_retries_execution_failed(tmp_path, monkeypatch):
    monkeypatch.setattr(rp, "EVIDENCE_ROOT", tmp_path)
    monkeypatch.setattr(rp, "CHECKPOINT_PATH", tmp_path / "checkpoint.jsonl")
    monkeypatch.setattr(rp, "QUESTIONNAIRE_DIRS", {"q3": ("q3_medication_history", "irrelevant.json", None)})

    plan = _load_plan("q3")
    narrative = "Losartana 50mg, ativa, desde 10/01/2024."
    prompt = build_user_prompt(plan, narrative)
    fake = FakeLLMClient({prompt: {
        "medications": [{"med-status": "active", "med-name": "losartan", "med-dose-value": 50, "med-dose-unit": "mg", "med-start": "2024-01-10"}],
    }})
    monkeypatch.setattr(rp, "_build_llm_client", lambda provider, manifest, config: fake)

    one_case = [("case-only", tmp_path, narrative, _ground_truth(), {"stratum": "explicit"})]
    monkeypatch.setattr(rp, "load_all_cases", lambda subdir, root: one_case)

    import experiment.executor.run_case as run_case_module

    async def _accepting_gate_stub(*a, **k):
        return True, [], [], []
    monkeypatch.setattr(run_case_module, "apply_strict_gate", _accepting_gate_stub)

    manifest = {
        "protocol": {"repetitions_per_case_per_condition": 1},
        "models": {"fakeprov": {"requested_model": "fake-1"}},
        "execution_config": {
            "temperature": 0.0, "seed": 1, "max_retries": 0, "timeout_seconds": 5.0,
            "prompt_version": "test-1", "retry_backoff_base_seconds": 0.0, "retry_backoff_max_seconds": 0.0,
            "requests_per_minute": {"fakeprov": None},
        },
    }
    checkpoint = {
        rp._unit_key("fakeprov", "q3", "case-only", 1, "A"): {"unit_key": "x", "execution_failed": False},
        rp._unit_key("fakeprov", "q3", "case-only", 1, "BC"): {"unit_key": "y", "execution_failed": True},
    }

    completed = pytest_run(rp._run_provider_phase1("fakeprov", manifest, checkpoint, "http://fake-hapi.invalid/fhir"))

    assert completed is True
    assert len(fake.calls) == 1
    assert fake.calls[0][1] == prompt
    updated = checkpoint[rp._unit_key("fakeprov", "q3", "case-only", 1, "BC")]
    assert updated["execution_failed"] is False


# ---------- Phase 2: post-hoc external evaluation ----------

_STRUCT_CONFIG = HL7ValidatorConfig(jar_path="/fake.jar", validator_version="6.10.2", jar_sha256="deadbeef")


def _valid_result(**overrides) -> ExternalStructuralResult:
    base = dict(execution_status=ExecutionStatus.COMPLETED, conformance_status=ConformanceStatus.VALID,
                issues=[], validator_name="fake", validator_version="6.10.2", fhir_version="4.0.1",
                profile=None, duration_ms=1.0, raw_output={}, reason=None, exit_code=0)
    base.update(overrides)
    return ExternalStructuralResult(**base)


class _FakeExternalCli:
    """Espelha HL7FhirValidatorCli.validate_batch's shape sem I/O real —
    conta quantas vezes foi chamado (== quantos processos JVM teriam sido
    iniciados) e permite forçar um crash de lote para testar o fallback."""

    def __init__(self, verdict_by_resource_key=None, crash_on_call_index=None):
        self.verdict_by_resource_key = verdict_by_resource_key or {}
        self.crash_on_call_index = crash_on_call_index
        self.calls = []  # cada item: lista de resource_keys passadas numa chamada

    def validate_batch(self, resources):
        self.calls.append([k for k, _ in resources])
        if self.crash_on_call_index is not None and len(self.calls) - 1 == self.crash_on_call_index:
            crash = _valid_result(execution_status=ExecutionStatus.FAILED, conformance_status=ConformanceStatus.UNKNOWN,
                                   reason="validator process crashed (exit_code=1)")
            return {k: crash for k, _ in resources}
        return {k: self.verdict_by_resource_key.get(k, _valid_result()) for k, _ in resources}


def _seed_checkpoint_bc_unit(tmp_path, monkeypatch, meds_coding, case_id="case-9"):
    monkeypatch.setattr(rp, "EVIDENCE_ROOT", tmp_path)
    unit_dir = tmp_path / "openai" / f"{case_id}__rep1"
    bundle = {"resourceType": "Bundle", "type": "collection", "entry": [{"resource": {
        "resourceType": "MedicationStatement", "status": "active",
        "medicationCodeableConcept": {"coding": [meds_coding]},
        "subject": {"reference": f"Patient/{case_id}"},
    }}]}
    rp._write_evidence(unit_dir, "B_bundle.json", bundle)
    rp._write_evidence(unit_dir, "C_bundle.json", bundle)
    key = rp._unit_key("openai", "q3", case_id, 1, "BC")
    return key, {
        "unit_key": key, "provider": "openai", "questionnaire": "q3", "case_id": case_id, "repetition": 1,
        "side": "BC", "execution_failed": False, "external_evaluation_pending": True,
        "outcomes": {
            "B": {"condition": "B", "externally_structurally_accepted": None, "externally_terminology_accepted": None},
            "C": {"condition": "C", "externally_structurally_accepted": None, "externally_terminology_accepted": None},
        },
    }


def test_post_hoc_evaluates_bc_shared_candidate_once_not_twice(tmp_path, monkeypatch):
    """O ponto central pedido na revisão: B e C compartilham o mesmo
    candidato pré-gate, então a avaliação estrutural externa roda UMA vez
    (uma entrada de recurso no lote), nunca duas."""
    key, record = _seed_checkpoint_bc_unit(tmp_path, monkeypatch, {
        "system": "http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications", "code": "losartan"})
    checkpoint = {key: record}
    monkeypatch.setattr(rp, "CHECKPOINT_PATH", tmp_path / "checkpoint.jsonl")
    monkeypatch.setattr(rp, "QUESTIONNAIRE_DIRS", {"q3": ("q3_medication_history", "irrelevant.json", "irrelevant|1.0")})

    fake_cli = _FakeExternalCli()
    pytest_run(rp._post_hoc_evaluate_provider("openai", {}, checkpoint, fake_cli, None))

    # UMA chamada ao lote (== uma JVM) cobrindo o único recurso do candidato compartilhado.
    assert len(fake_cli.calls) == 1
    assert len(fake_cli.calls[0]) == 1  # um recurso: o MedicationStatement do candidato BC

    updated = checkpoint[key]
    assert updated["external_evaluation_pending"] is False
    # B e C recebem o MESMO veredito (o candidato é o mesmo objeto).
    assert updated["outcomes"]["B"]["externally_structurally_accepted"] is True
    assert updated["outcomes"]["C"]["externally_structurally_accepted"] is True


def test_post_hoc_falls_back_to_per_candidate_batches_on_batch_crash(tmp_path, monkeypatch):
    """2 candidatos (case-9 válido, case-bad estruturalmente inválido) — o
    lote grande crasha (simulado), o fallback por candidato roda e
    recupera vereditos reais e DISTINTOS entre os dois, provando que a
    fase 2 nunca perde/mistura evidência por causa de um recurso ruim."""
    key1, record1 = _seed_checkpoint_bc_unit(tmp_path, monkeypatch, {
        "system": "http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications", "code": "losartan"}, case_id="case-9")
    key2, record2 = _seed_checkpoint_bc_unit(tmp_path, monkeypatch, {
        "system": "http://fhir-chat-orca.dev/fhir/CodeSystem/q3-medications", "code": "losartan"}, case_id="case-bad")
    checkpoint = {key1: record1, key2: record2}
    monkeypatch.setattr(rp, "CHECKPOINT_PATH", tmp_path / "checkpoint.jsonl")
    monkeypatch.setattr(rp, "QUESTIONNAIRE_DIRS", {"q3": ("q3_medication_history", "irrelevant.json", "irrelevant|1.0")})

    class _CrashesOnBigBatchThenDistinguishesPerCandidate:
        def __init__(self):
            self.calls = []

        def validate_batch(self, resources):
            self.calls.append([k for k, _ in resources])
            if len(resources) > 1:
                crash = _valid_result(execution_status=ExecutionStatus.FAILED, reason="crash")
                return {k: crash for k, _ in resources}
            key = resources[0][0]
            if "case-bad" in key:
                return {key: _valid_result(conformance_status=ConformanceStatus.INVALID, reason=None)}
            return {key: _valid_result()}

    fake_cli = _CrashesOnBigBatchThenDistinguishesPerCandidate()
    pytest_run(rp._post_hoc_evaluate_provider("openai", {}, checkpoint, fake_cli, None))

    assert len(fake_cli.calls) == 3  # 1 lote grande (crasha) + 2 lotes por candidato (fallback)
    assert checkpoint[key1]["outcomes"]["B"]["externally_structurally_accepted"] is True
    assert checkpoint[key2]["outcomes"]["B"]["externally_structurally_accepted"] is False
    assert checkpoint[key1]["external_evaluation_pending"] is False
    assert checkpoint[key2]["external_evaluation_pending"] is False


def test_is_batch_crash_detects_identical_non_completed_verdicts_across_many():
    crash = _valid_result(execution_status=ExecutionStatus.FAILED, conformance_status=ConformanceStatus.UNKNOWN,
                           reason="validator process crashed (exit_code=1)")
    results = {"r1": crash, "r2": crash, "r3": crash}
    assert rp._is_batch_crash(results, n_inputs=3) is True


def test_is_batch_crash_false_for_genuinely_distinct_per_resource_verdicts():
    results = {
        "r1": _valid_result(),
        "r2": _valid_result(conformance_status=ConformanceStatus.INVALID, reason=None),
    }
    assert rp._is_batch_crash(results, n_inputs=2) is False


def test_is_batch_crash_false_for_a_single_resource():
    crash = _valid_result(execution_status=ExecutionStatus.FAILED)
    assert rp._is_batch_crash({"r1": crash}, n_inputs=1) is False


def test_structural_batch_with_fallback_retries_per_candidate_on_crash():
    """Um lote de 2 candidatos (1 recurso cada) crasha inteiro; o fallback
    deve reexecutar cada candidato em separado e recuperar vereditos reais
    e distintos, em vez de propagar o crash do lote grande."""

    class _CrashesOnceThenWorksPerCandidate:
        def __init__(self):
            self.calls = []

        def validate_batch(self, resources):
            self.calls.append([k for k, _ in resources])
            if len(resources) > 1:
                crash = _valid_result(execution_status=ExecutionStatus.FAILED, reason="crash")
                return {k: crash for k, _ in resources}
            # chamada por candidato (1 recurso) -> veredito real e distinto
            key = resources[0][0]
            if "Bad" in key:
                return {key: _valid_result(conformance_status=ConformanceStatus.INVALID, reason=None)}
            return {key: _valid_result()}

    cli = _CrashesOnceThenWorksPerCandidate()
    resources = [("candA::0", {"resourceType": "Patient"}), ("candBad::0", {"resourceType": "Patient"})]
    groups = {"candA": ["candA::0"], "candBad": ["candBad::0"]}

    results = rp._structural_batch_with_fallback(cli, resources, groups)

    assert len(cli.calls) == 3  # 1 lote grande (crasha) + 2 lotes por candidato
    assert results["candA::0"].conformant is True
    assert results["candBad::0"].conformant is False
