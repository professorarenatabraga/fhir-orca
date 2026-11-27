"""
Smoke test ponta-a-ponta da fundação MDE + FHIR (Questionnaire -> InterviewPlan
-> SessionState -> QuestionnaireResponse -> Bundle transacional -> HAPI real).

Não passa pelo InteractionAgent/QuestionAgent (LLM) de propósito: SessionState
é inserido diretamente no Mongo simulando o resultado de uma conversa já
concluída (ver ressalva no relatório final). Tudo a partir daí — GET da sessão,
finalize_and_submit, persistência no HAPI — usa os endpoints/serviços reais.

Requer: API rodando em API_BASE, Mongo e HAPI acessíveis nos endereços abaixo
(ajustáveis via variáveis de ambiente). Salva evidência de cada estágio em
EVIDENCE_DIR.

Uso: python3 scripts/smoke_test.py
"""
import asyncio
import json
import os
import sys
import uuid
from pathlib import Path

import httpx
from motor.motor_asyncio import AsyncIOMotorClient

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

API_BASE = os.environ.get("SMOKE_API_BASE", "http://localhost:8099")
HAPI_BASE = os.environ.get("SMOKE_HAPI_BASE", "http://localhost:9099/fhir")
MONGO_URL = os.environ.get("MONGO_URL", "mongodb://localhost:27099/sobrevidas_chat_smoke")
MONGO_DB = os.environ.get("MONGO_DB", "sobrevidas_chat_smoke")
EVIDENCE_DIR = Path(os.environ.get("SMOKE_EVIDENCE_DIR", "/tmp/smoke_evidence"))
FIXTURES_DIR = Path(__file__).parent / "smoke_fixtures"

os.environ.setdefault("MONGO_URL", MONGO_URL)
os.environ.setdefault("MONGO_DB", MONGO_DB)
os.environ.setdefault("HAPI_BASE", HAPI_BASE)

from src.services.plan_service import PlanService  # noqa: E402
from src.services.artifacts_service import ArtifactService  # noqa: E402
from src.services.questionnaire_response_service import QuestionnaireResponseBuilder  # noqa: E402
from src.services.extraction_service import ExtractionService, to_transaction_bundle  # noqa: E402
from src.services.instance_validation_service import InstanceValidationService  # noqa: E402
from src.services.terminology_service import TerminologyService  # noqa: E402
from src.services.conversation_service import ConversationService  # noqa: E402
from src.services.errors import ValidationRejectedError  # noqa: E402
from src.models.interview import SessionState  # noqa: E402

results = []  # (nome, ok: bool, detalhe: str)


def check(name: str, ok: bool, detail: str = ""):
    results.append((name, ok, detail))
    mark = "OK " if ok else "FAIL"
    print(f"[{mark}] {name}" + (f" — {detail}" if detail and not ok else ""))


def save(stage: str, obj):
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    path = EVIDENCE_DIR / f"{stage}.json"
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False, default=str))
    return path


async def insert_session(db, session_id: str, profile_url: str, filled: dict, pending: list):
    doc = {
        "_id": session_id, "session_id": session_id, "profile_url": profile_url,
        "filled": filled, "pending": pending, "history": [],
    }
    await db.get_collection("sessions").replace_one({"_id": session_id}, doc, upsert=True)
    return doc


async def main():
    client = httpx.AsyncClient(timeout=30)
    mongo = AsyncIOMotorClient(MONGO_URL)
    db = mongo[MONGO_DB]
    plan_service = PlanService()

    print(f"== Smoke test: API={API_BASE} HAPI={HAPI_BASE} Mongo={MONGO_URL} ==\n")

    # ---------- 1) Upload dos artefatos ----------
    valueset = json.loads((FIXTURES_DIR / "valueset_yes_no.json").read_text())
    questionnaire = json.loads((FIXTURES_DIR / "questionnaire_smoke_v1.json").read_text())
    questionnaire_legacy = json.loads((FIXTURES_DIR / "questionnaire_smoke_legacy.json").read_text())
    save("01_questionnaire_original", questionnaire)
    save("01b_questionnaire_legacy_original", questionnaire_legacy)
    save("01c_valueset_original", valueset)

    for label, artifact in [("ValueSet", valueset), ("Questionnaire", questionnaire),
                             ("Questionnaire (legado)", questionnaire_legacy)]:
        r = await client.post(f"{API_BASE}/artifacts/upload-json", json={
            "type": artifact["resourceType"], "url": artifact["url"],
            "version": artifact.get("version"), "content": artifact,
        })
        check(f"upload artefato: {label}", r.status_code in (200, 201), f"{r.status_code} {r.text[:300]}")

    q_url = f"{questionnaire['url']}|{questionnaire['version']}"
    q_legacy_url = f"{questionnaire_legacy['url']}|{questionnaire_legacy['version']}"

    # ---------- 1b) Bootstrap terminológico (Fase 2.3): registra a ValueSet
    # DE VERDADE no terminology server (aqui, o próprio HAPI) — necessário
    # para ValueSet/$validate-code em runtime (que, por design, não usa forma
    # inline — ver terminology_service.py). $expand em compile-time já teria
    # funcionado via fallback inline mesmo sem isso; este passo existe para
    # exercitar o caminho "registrado" de verdade, não só o inline.
    r = await client.post(f"{HAPI_BASE}/ValueSet", json=valueset)
    already_registered = r.status_code == 422 and "already have one" in r.text
    check("bootstrap terminológico: ValueSet registrada no HAPI (para $validate-code runtime)",
          r.status_code in (200, 201) or already_registered, f"{r.status_code} {r.text[:300]}")

    # ---------- 2) InterviewPlan (T1) ----------
    plan = await plan_service.get_plan_from_questionnaire_url(q_url)
    save("02_interview_plan", plan.model_dump())
    slot_types = {s.slot_id: s.type for s in plan.slots}
    check("InterviewPlan: 12 slots produzidos", len(plan.slots) == 12, f"{len(plan.slots)} slots")
    check("InterviewPlan: tipos primitivos fiéis (não colapsados)",
          slot_types.get("patient-birthdate") == "date"
          and slot_types.get("smoking-years") == "integer"
          and slot_types.get("bp-value") == "decimal"
          and slot_types.get("patient-consent") == "boolean",
          str(slot_types))
    smoker_slot = next(s for s in plan.slots if s.slot_id == "smoker")
    check("InterviewPlan: answerValueSet resolvido em answer_options",
          {o.code for o in smoker_slot.answer_options} == {"yes", "no"},
          str(smoker_slot.answer_options))
    check("InterviewPlan: answer_options via $expand real do terminology server (Fase 2.3), não fallback local",
          smoker_slot.answer_options_source == "terminology-server-$expand",
          str(smoker_slot.answer_options_source))
    smoking_years_slot = next(s for s in plan.slots if s.slot_id == "smoking-years")
    check("InterviewPlan: enableWhen presente em smoking-years",
          len(smoking_years_slot.enable_when) == 1 and smoking_years_slot.enable_when[0].answer == "yes",
          str(smoking_years_slot.enable_when))
    bp_slot = next(s for s in plan.slots if s.slot_id == "bp-value")
    hr_slot = next(s for s in plan.slots if s.slot_id == "hr-value")
    check("InterviewPlan: grupos Observation com extraction_group_path distintos",
          bp_slot.extraction_group_path == ["vital-signs-bp"]
          and hr_slot.extraction_group_path == ["vital-signs-hr"]
          and bp_slot.extraction_group_path != hr_slot.extraction_group_path,
          f"bp={bp_slot.extraction_group_path} hr={hr_slot.extraction_group_path}")

    plan_legacy = await plan_service.get_plan_from_questionnaire_url(q_legacy_url)
    save("02b_interview_plan_legacy", plan_legacy.model_dump())
    check("InterviewPlan legado: 3 slots, sem extraction_path (fallback)",
          len(plan_legacy.slots) == 3 and all(s.extraction_path is None for s in plan_legacy.slots))

    all_slot_ids = [s.slot_id for s in plan.slots]

    # ---------- 3) Cenário A: entrevista completa (fumante) ----------
    sid_a = f"smoke-A-{uuid.uuid4().hex[:8]}"
    filled_a = {
        "patient-name": "Maria da Silva Teste",
        "patient-birthdate": "1985-04-12",
        "patient-gender": "female",
        "patient-consent": True,
        "smoker": "yes",
        "smoking-years": 12,
        "bp-code": "Pressão arterial sistólica/diastólica",
        "bp-value": 128.5,
        "bp-status": "final",
        "hr-code": "Frequência cardíaca",
        "hr-value": 76,
        "hr-status": "final",
    }
    await insert_session(db, sid_a, q_url, filled_a, all_slot_ids)

    r = await client.get(f"{API_BASE}/conversation/sessions/{sid_a}")
    save("03_session_state_A", r.json() if r.status_code == 200 else {"status": r.status_code, "text": r.text})
    check("SessionState (A) recuperado via API com filled correto",
          r.status_code == 200 and r.json().get("filled") == filled_a, f"{r.status_code}")

    # artefatos intermediários construídos com o MESMO código que finalize_and_submit usa
    qr_a = QuestionnaireResponseBuilder().build(SessionState(session_id=sid_a, profile_url=q_url, filled=filled_a), plan)
    save("04_questionnaire_response_A", qr_a)
    bundle_a, trace_a, profiles_a = ExtractionService().extract_bundle(qr_a, plan, with_trace=True)
    save("05_bundle_collection_A", bundle_a)
    save("05b_trace_A", trace_a)
    save("05d_resource_profiles_A", profiles_a)
    tx_a = to_transaction_bundle(bundle_a)
    save("05c_bundle_transaction_A", tx_a)
    check("QuestionnaireResponse (A): grupos vital-signs aninhados",
          any(it.get("linkId") == "vital-signs-bp" for it in qr_a["item"])
          and any(it.get("linkId") == "vital-signs-hr" for it in qr_a["item"]))
    check("Bundle (A): 3 recursos (1 Patient + 2 Observation distintas)",
          len(bundle_a["entry"]) == 3
          and sum(1 for e in bundle_a["entry"] if e["resource"]["resourceType"] == "Observation") == 2)
    patient_in_bundle = next(e["resource"] for e in bundle_a["entry"] if e["resource"]["resourceType"] == "Patient")
    smoker_ext = next((e for e in patient_in_bundle.get("extension", [])
                        if e["url"] == "http://example.org/fhir/StructureDefinition/tobacco-use-smoke"), None)
    check("Bundle (A): 'smoker' via answerValueSet vira valueCoding completo (não string crua)",
          smoker_ext is not None and smoker_ext.get("valueCoding", {}).get("display") == "Sim",
          str(smoker_ext))

    r = await client.post(f"{API_BASE}/conversation/sessions/{sid_a}/finalize")
    finalize_a = r.json() if r.status_code == 200 else {"status": r.status_code, "text": r.text}
    save("06_finalize_response_A", finalize_a)
    check("finalize_and_submit (A) OK", r.status_code == 200, f"{r.status_code} {r.text[:300]}")
    created_a = finalize_a.get("created_resources", [])
    check("finalize (A): 4 recursos persistidos (QR + Patient + 2 Observation)", len(created_a) == 4, str(created_a))
    validation_a = finalize_a.get("validation", [])
    check("finalize (A): validation_mode default é 'permissive'",
          finalize_a.get("validation_mode") == "permissive", str(finalize_a.get("validation_mode")))
    check("finalize (A): todos os 4 candidatos completos e conformes via HAPI $validate real",
          len(validation_a) == 4
          and all(v["execution_status"] == "completed" and v["conformance_status"] == "valid" for v in validation_a),
          str(validation_a))
    check("finalize (A): identidade do validador registrada (/metadata)",
          bool(finalize_a.get("validator", {}).get("software_name")), str(finalize_a.get("validator")))
    observation_profiles = {v["profile"] for v in validation_a if v["resource_type"] == "Observation"}
    check("finalize (A): profile inferido do PRÓPRIO grupo (Fase 2.1 -> Fase 2.2)",
          observation_profiles == {"http://hl7.org/fhir/StructureDefinition/Observation"},
          str(observation_profiles))

    terminology_a = finalize_a.get("terminology_validation", [])
    check("finalize (A): \\$validate-code rodou para o código 'smoker' (ValueSet registrada de verdade)",
          len(terminology_a) == 1 and terminology_a[0]["code"] == "yes", str(terminology_a))
    check("finalize (A): código 'smoker' classificado completed+valid via terminology server real",
          terminology_a
          and terminology_a[0]["execution_status"] == "completed"
          and terminology_a[0]["conformance_status"] == "valid",
          str(terminology_a))

    persisted_a = []
    for res in created_a:
        rt, rid = res["resourceType"], res["id"]
        rr = await client.get(f"{HAPI_BASE}/{rt}/{rid}")
        body = rr.json() if rr.status_code == 200 else {"status": rr.status_code}
        persisted_a.append(body)
        save(f"07_persisted_{rt}_{rid}", body)
    patient_persisted = next((b for b in persisted_a if b.get("resourceType") == "Patient"), None)
    check("Patient persistido no HAPI com birthDate/gender corretos",
          patient_persisted is not None
          and patient_persisted.get("birthDate") == "1985-04-12"
          and patient_persisted.get("gender") == "female",
          str(patient_persisted))
    def _obs_value(b):
        if "valueInteger" in b:
            return b["valueInteger"]
        if "valueQuantity" in b:
            return b["valueQuantity"].get("value")
        return None
    obs_values = sorted(v for v in (_obs_value(b) for b in persisted_a if b.get("resourceType") == "Observation") if v is not None)
    check("Observations persistidas com os valores corretos (76, 128.5)", obs_values == [76, 128.5], str(obs_values))

    # ---------- 4) Cenário B: enableWhen desabilitado (não fumante) ----------
    sid_b = f"smoke-B-{uuid.uuid4().hex[:8]}"
    filled_b = dict(filled_a)
    filled_b["smoker"] = "no"
    del filled_b["smoking-years"]  # nunca respondido: gate enableWhen desabilitado
    await insert_session(db, sid_b, q_url, filled_b, all_slot_ids)
    save("08_session_state_B_filled", filled_b)

    r = await client.post(f"{API_BASE}/conversation/sessions/{sid_b}/finalize")
    finalize_b = r.json() if r.status_code == 200 else {"status": r.status_code, "text": r.text}
    save("09_finalize_response_B", finalize_b)
    check("finalize (B) sucesso mesmo com smoking-years ausente (enableWhen) — regressão do bug de 'pending'",
          r.status_code == 200, f"{r.status_code} {r.text[:300]}")

    # ---------- 5) Cenário C: sessão genuinamente incompleta deve falhar ----------
    sid_c = f"smoke-C-{uuid.uuid4().hex[:8]}"
    filled_c = dict(filled_a)
    del filled_c["patient-name"]  # obrigatório e SEM enableWhen -> deve bloquear finalize
    await insert_session(db, sid_c, q_url, filled_c, all_slot_ids)
    r = await client.post(f"{API_BASE}/conversation/sessions/{sid_c}/finalize")
    save("10_finalize_response_C_incomplete", {"status": r.status_code, "text": r.text})
    check("finalize (C) falha corretamente quando falta campo obrigatório real",
          r.status_code >= 400, f"{r.status_code}")

    # ---------- 6) Cenário D: Questionnaire legado (sem item.definition) ----------
    sid_d = f"smoke-D-{uuid.uuid4().hex[:8]}"
    filled_d = {
        "Patient.name.text": "João Legado",
        "Patient.birthDate": "1970-01-01",
        "Patient.gender": "male",
    }
    legacy_slot_ids = [s.slot_id for s in plan_legacy.slots]
    await insert_session(db, sid_d, q_legacy_url, filled_d, legacy_slot_ids)

    r = await client.post(f"{API_BASE}/conversation/sessions/{sid_d}/finalize")
    finalize_d = r.json() if r.status_code == 200 else {"status": r.status_code, "text": r.text}
    save("11_finalize_response_D_legacy", finalize_d)
    check("finalize (D, legado) OK via fallback linkId-como-path", r.status_code == 200, f"{r.status_code} {r.text[:300]}")
    created_d = finalize_d.get("created_resources", [])
    patient_d_id = next((c["id"] for c in created_d if c["resourceType"] == "Patient"), None)
    if patient_d_id:
        rr = await client.get(f"{HAPI_BASE}/Patient/{patient_d_id}")
        body = rr.json()
        save(f"12_persisted_legacy_Patient_{patient_d_id}", body)
        check("Patient legado persistido com name.text/birthDate/gender corretos",
              body.get("birthDate") == "1970-01-01"
              and body.get("gender") == "male"
              and body.get("name", [{}])[0].get("text") == "João Legado",
              str(body))
    else:
        check("Patient legado persistido", False, "nenhum Patient em created_resources")

    # ---------- 7) Cenário E: item.definition estruturalmente inválido (o bug do valueDecimal) ----------
    # Fase 2: reintroduz exatamente o problema encontrado na Fase 1 (um
    # item.definition apontando para Observation.valueDecimal, que o HAPI
    # aceitava e descartava silenciosamente) e confirma que agora o build do
    # InterviewPlan REJEITA antes de qualquer POST ao HAPI.
    bad_questionnaire = json.loads(json.dumps(questionnaire))  # cópia
    bad_questionnaire["url"] = "http://example.org/fhir/Questionnaire/rastreio-smoke-invalid"
    for item in bad_questionnaire["item"]:
        if item.get("linkId") == "vital-signs-bp":
            item["item"][1]["definition"] = (
                "http://hl7.org/fhir/StructureDefinition/Observation#Observation.valueDecimal"
            )
    save("13_questionnaire_invalid_definition", bad_questionnaire)
    r = await client.post(f"{API_BASE}/artifacts/upload-json", json={
        "type": "Questionnaire", "url": bad_questionnaire["url"],
        "version": bad_questionnaire.get("version"), "content": bad_questionnaire,
    })
    check("upload artefato: Questionnaire (definition inválida)", r.status_code in (200, 201))

    q_bad_url = f"{bad_questionnaire['url']}|{bad_questionnaire['version']}"
    try:
        await plan_service.get_plan_from_questionnaire_url(q_bad_url)
        check("build do InterviewPlan REJEITA Observation.valueDecimal (Fase 2)", False,
              "não levantou ValueError — deveria ter rejeitado antes do HAPI")
    except ValueError as e:
        save("14_plan_build_rejected_invalid_definition", {"error": str(e)})
        check("build do InterviewPlan REJEITA Observation.valueDecimal (Fase 2)",
              "Quantity" in str(e) or "valueDecimal" in str(e) or "decimal" in str(e), str(e))

    # ---------- 8) Cenário F: instância inválida (Observation sem status) rejeitada pelo $validate real ----------
    # Fase 2.2: Observation.status não é coberto por nenhum item.definition
    # deste Questionnaire (não é sobre mapeamento — a Fase 2.1 não tem como
    # pegar isso), mas é obrigatório no FHIR. Reintroduz um Questionnaire sem
    # os itens *-status e confirma que finalize_and_submit REJEITA antes de
    # qualquer POST, com o OperationOutcome real preservado.
    no_status_questionnaire = json.loads(json.dumps(questionnaire))
    no_status_questionnaire["url"] = "http://example.org/fhir/Questionnaire/rastreio-smoke-no-status"
    for item in no_status_questionnaire["item"]:
        if item.get("linkId") in ("vital-signs-bp", "vital-signs-hr"):
            item["item"] = [it for it in item["item"] if not it["linkId"].endswith("-status")]
    save("15_questionnaire_no_status", no_status_questionnaire)
    r = await client.post(f"{API_BASE}/artifacts/upload-json", json={
        "type": "Questionnaire", "url": no_status_questionnaire["url"],
        "version": no_status_questionnaire.get("version"), "content": no_status_questionnaire,
    })
    check("upload artefato: Questionnaire (sem Observation.status)", r.status_code in (200, 201))

    q_no_status_url = f"{no_status_questionnaire['url']}|{no_status_questionnaire['version']}"
    plan_no_status = await plan_service.get_plan_from_questionnaire_url(q_no_status_url)
    filled_f = {k: v for k, v in filled_a.items() if not k.endswith("-status")}
    sid_f = f"smoke-F-{uuid.uuid4().hex[:8]}"
    await insert_session(db, sid_f, q_no_status_url, filled_f, [s.slot_id for s in plan_no_status.slots])

    r = await client.post(f"{API_BASE}/conversation/sessions/{sid_f}/finalize")
    save("16_finalize_response_F_invalid_instance", {"status": r.status_code, "text": r.text})
    check("finalize (F) REJEITA Observation sem status via $validate real, antes do POST",
          r.status_code >= 400 and "minimum required" in r.text, f"{r.status_code} {r.text[:400]}")
    rejection_body_f = r.json().get("detail", {}) if r.status_code >= 400 else {}
    check("finalize (F): QuestionnaireResponse/trace/validation preservados no corpo da rejeição "
          "(nada é persistido, mas os artefatos científicos não somem)",
          bool(rejection_body_f.get("questionnaire_response"))
          and bool(rejection_body_f.get("trace"))
          and bool(rejection_body_f.get("validation")),
          str(list(rejection_body_f.keys())))

    # ---------- 9) Cenário G: profile indisponível (StructureDefinition custom não registrada no HAPI) ----------
    # Fase 2.2, ponto 2: 'unavailable/unknown' precisa ser distinto de
    # 'invalid'. Um profile customizado resolvido pela Fase 2.1 (existe no
    # NOSSO artifact store) mas nunca registrado no HAPI é exatamente o
    # cenário real onde isso acontece — não é hipotético.
    core_dir = Path(__file__).parent.parent / "src" / "services" / "fhir_r4_core"
    observation_sd = json.loads((core_dir / "StructureDefinition-Observation.json").read_text())
    custom_sd = json.loads(json.dumps(observation_sd))
    custom_sd["url"] = "http://example.org/fhir/StructureDefinition/custom-observation-smoke"
    custom_sd.pop("version", None)  # sem versão: a referência no group.definition também não usa '|versão'
    r = await client.post(f"{API_BASE}/artifacts/upload-json", json={
        "type": "StructureDefinition", "url": custom_sd["url"], "version": None, "content": custom_sd,
    })
    check("upload artefato: StructureDefinition customizada (não registrada no HAPI)", r.status_code in (200, 201))

    custom_profile_questionnaire = json.loads(json.dumps(questionnaire))
    custom_profile_questionnaire["url"] = "http://example.org/fhir/Questionnaire/rastreio-smoke-custom-profile"
    for item in custom_profile_questionnaire["item"]:
        if item.get("linkId") == "vital-signs-bp":
            item["definition"] = f"{custom_sd['url']}#Observation"
    save("17_questionnaire_custom_unregistered_profile", custom_profile_questionnaire)
    r = await client.post(f"{API_BASE}/artifacts/upload-json", json={
        "type": "Questionnaire", "url": custom_profile_questionnaire["url"],
        "version": custom_profile_questionnaire.get("version"), "content": custom_profile_questionnaire,
    })
    check("upload artefato: Questionnaire (profile customizado)", r.status_code in (200, 201))

    q_custom_url = f"{custom_profile_questionnaire['url']}|{custom_profile_questionnaire['version']}"
    plan_custom = await plan_service.get_plan_from_questionnaire_url(q_custom_url)
    bp_slot_custom = next(s for s in plan_custom.slots if s.slot_id == "bp-value")
    check("InterviewPlan: group_target_profile aponta pro profile customizado (Fase 2.1 resolveu)",
          bp_slot_custom.group_target_profile == custom_sd["url"], str(bp_slot_custom.group_target_profile))

    sid_g = f"smoke-G-{uuid.uuid4().hex[:8]}"
    await insert_session(db, sid_g, q_custom_url, filled_a, [s.slot_id for s in plan_custom.slots])
    r = await client.post(f"{API_BASE}/conversation/sessions/{sid_g}/finalize")
    finalize_g = r.json() if r.status_code == 200 else {"status": r.status_code, "text": r.text}
    save("18_finalize_response_G_unknown_profile", finalize_g)
    check("finalize (G) sucede em modo permissive mesmo com profile indisponível (unavailable != invalid)",
          r.status_code == 200, f"{r.status_code} {r.text[:300]}")
    bp_validation_g = next(
        (v for v in finalize_g.get("validation", [])
         if v["resource_type"] == "Observation" and v.get("profile") == custom_sd["url"]), None
    )
    check("finalize (G): Observation com profile customizado classificada como execution_status='unavailable'",
          bp_validation_g is not None
          and bp_validation_g["execution_status"] == "unavailable"
          and bp_validation_g["conformance_status"] == "unknown"
          and bp_validation_g["reason"] == "unknown_profile",
          str(bp_validation_g))

    # ---------- 10) Cenário H: validador indisponível (conexão falha) ----------
    # Terceira categoria de falha pedida explicitamente: infraestrutura de
    # validação inacessível (timeout/conexão), distinta de 'invalid' e de
    # 'unavailable por profile desconhecido'.
    unreachable_service = InstanceValidationService(hapi_base="http://127.0.0.1:1/fhir", timeout=2.0)
    result_h = await unreachable_service.validate_resource({"resourceType": "Patient"})
    save("19_validate_resource_unreachable_validator", result_h.model_dump())
    check("validador indisponível (conexão) classificado como execution_status='failed'",
          result_h.execution_status == "failed" and result_h.conformance_status == "unknown", str(result_h))

    # ---------- 11) Cenário M: código genuinamente fora do ValueSet (Fase 2.3) ----------
    # Um código que escapou do snap-to-code local (ex.: LLM não encontrou
    # correspondência) — a estrutura FHIR continua válida (Coding com code
    # arbitrário ainda é sintaticamente um Coding), só a terminologia pega
    # isso. Usa 'open-choice' (não 'choice') de propósito: validation_service
    # (Fase 1) não impõe pertencimento a texto livre de open-choice — a
    # checagem local NÃO bloqueia aqui, então quem tem que pegar é
    # exclusivamente o \$validate-code real (Fase 2.3), não um gate anterior.
    open_choice_questionnaire = json.loads(json.dumps(questionnaire))
    open_choice_questionnaire["url"] = "http://example.org/fhir/Questionnaire/rastreio-smoke-open-choice"
    for item in open_choice_questionnaire["item"]:
        if item.get("linkId") == "smoker":
            item["type"] = "open-choice"
    r = await client.post(f"{API_BASE}/artifacts/upload-json", json={
        "type": "Questionnaire", "url": open_choice_questionnaire["url"],
        "version": open_choice_questionnaire.get("version"), "content": open_choice_questionnaire,
    })
    check("upload artefato: Questionnaire (smoker como open-choice)", r.status_code in (200, 201))

    q_open_choice_url = f"{open_choice_questionnaire['url']}|{open_choice_questionnaire['version']}"
    plan_open_choice = await plan_service.get_plan_from_questionnaire_url(q_open_choice_url)
    filled_m = dict(filled_a)
    filled_m["smoker"] = "maybe"  # não existe no ValueSet yes-no-smoke
    sid_m = f"smoke-M-{uuid.uuid4().hex[:8]}"
    await insert_session(db, sid_m, q_open_choice_url, filled_m, [s.slot_id for s in plan_open_choice.slots])
    r = await client.post(f"{API_BASE}/conversation/sessions/{sid_m}/finalize")
    save("20_finalize_response_M_wrong_code", {"status": r.status_code, "text": r.text})
    check("finalize (M) REJEITA código fora do ValueSet via \\$validate-code real, antes do POST "
          "(checagem local de open-choice não bloqueia por si só)",
          r.status_code >= 400 and "Unknown code" in r.text, f"{r.status_code} {r.text[:400]}")

    # ---------- 12) Cenário N: ValueSet/CodeSystem não registrada no terminology server ----------
    # $expand em compile-time funciona via fallback inline (Fase 2.3) mesmo
    # sem registro — mas $validate-code em runtime não usa inline por design,
    # então precisa estar registrada. Sem isso, é 'unavailable', não 'invalid'.
    unregistered_vs = json.loads(json.dumps(valueset))
    unregistered_vs["url"] = "http://example.org/fhir/ValueSet/tobacco-yes-no-unregistered-smoke"
    unregistered_vs["compose"]["include"][0]["system"] = "http://example.org/fhir/CodeSystem/yes-no-unregistered-smoke"
    unregistered_vs.pop("version", None)  # sem versão: a referência no answerValueSet também não usa '|versão'
    r = await client.post(f"{API_BASE}/artifacts/upload-json", json={
        "type": "ValueSet", "url": unregistered_vs["url"], "version": None,
        "content": unregistered_vs,
    })
    check("upload artefato: ValueSet não registrada no terminology server (só no nosso artifact store)",
          r.status_code in (200, 201))

    unregistered_questionnaire = json.loads(json.dumps(questionnaire))
    unregistered_questionnaire["url"] = "http://example.org/fhir/Questionnaire/rastreio-smoke-unregistered-vs"
    for item in unregistered_questionnaire["item"]:
        if item.get("linkId") == "smoker":
            item["answerValueSet"] = unregistered_vs["url"]
    r = await client.post(f"{API_BASE}/artifacts/upload-json", json={
        "type": "Questionnaire", "url": unregistered_questionnaire["url"],
        "version": unregistered_questionnaire.get("version"), "content": unregistered_questionnaire,
    })
    check("upload artefato: Questionnaire (ValueSet não registrada)", r.status_code in (200, 201))

    q_unreg_url = f"{unregistered_questionnaire['url']}|{unregistered_questionnaire['version']}"
    plan_unreg = await plan_service.get_plan_from_questionnaire_url(q_unreg_url)
    smoker_slot_unreg = next(s for s in plan_unreg.slots if s.slot_id == "smoker")
    check("InterviewPlan (N): \\$expand funcionou via fallback inline mesmo sem registro no HAPI",
          {o.code for o in smoker_slot_unreg.answer_options} == {"yes", "no"}
          and smoker_slot_unreg.answer_options_source == "terminology-server-$expand-inline",
          str((smoker_slot_unreg.answer_options, smoker_slot_unreg.answer_options_source)))

    sid_n = f"smoke-N-{uuid.uuid4().hex[:8]}"
    await insert_session(db, sid_n, q_unreg_url, filled_a, [s.slot_id for s in plan_unreg.slots])
    r = await client.post(f"{API_BASE}/conversation/sessions/{sid_n}/finalize")
    finalize_n = r.json() if r.status_code == 200 else {"status": r.status_code, "text": r.text}
    save("21_finalize_response_N_unregistered_valueset", finalize_n)
    check("finalize (N) sucede em modo permissive mesmo com terminologia indisponível em runtime",
          r.status_code == 200, f"{r.status_code} {r.text[:300]}")
    smoker_term_n = next(iter(finalize_n.get("terminology_validation", [])), None)
    check("finalize (N): validação terminológica de 'smoker' classificada como execution_status='unavailable'",
          smoker_term_n is not None
          and smoker_term_n["execution_status"] == "unavailable"
          and smoker_term_n["reason"] == "unknown_codesystem_or_valueset",
          str(smoker_term_n))

    # ---------- 13) Cenário O: display divergente (Fase 2.3) ----------
    # Chamada direta ao TerminologyService (mesmo padrão do cenário H para
    # InstanceValidationService) — testa result=true + display recomendado
    # devolvido, sem sobrescrever o valor submetido.
    direct_terminology_service = TerminologyService(hapi_base=HAPI_BASE)
    result_o = await direct_terminology_service.validate_code(
        valueset["url"] + "|" + valueset["version"], valueset["compose"]["include"][0]["system"], "yes",
        display="Yes (errado de propósito)",
    )
    save("22_validate_code_wrong_display", result_o.model_dump())
    check("validate_code (O): display divergente ainda é conformance_status='valid', com recommended_display",
          result_o.conformance_status == "valid"
          and result_o.recommended_display == "Sim"
          and result_o.display_matches is False,
          str(result_o))

    # ---------- 14) Cenário P: alinhamento SDC STU4 real, modo strict sucede ----------
    # Fase 2.4: Questionnaire com a extensão normativa
    # 'sdc-questionnaire-definitionExtract' em TODOS os grupos que estabelecem
    # fronteira de instância (patient-info -> Patient, vital-signs-bp/hr ->
    # Observation), em vez da convenção proprietária legada. Chama
    # finalize_and_submit diretamente (bypassa a rota HTTP) porque o modo de
    # validação não é um parâmetro de request na rota atual — é o mesmo padrão
    # já usado nos cenários H/O para exercitar um serviço diretamente.
    sdc_questionnaire = json.loads((FIXTURES_DIR / "questionnaire_smoke_sdc.json").read_text())
    save("23_questionnaire_sdc_original", sdc_questionnaire)
    r = await client.post(f"{API_BASE}/artifacts/upload-json", json={
        "type": "Questionnaire", "url": sdc_questionnaire["url"],
        "version": sdc_questionnaire.get("version"), "content": sdc_questionnaire,
    })
    check("upload artefato: Questionnaire (sdc-questionnaire-definitionExtract real)", r.status_code in (200, 201))

    q_sdc_url = f"{sdc_questionnaire['url']}|{sdc_questionnaire['version']}"
    plan_sdc = await plan_service.get_plan_from_questionnaire_url(q_sdc_url)
    save("24_interview_plan_sdc", plan_sdc.model_dump())
    used_semantics = {s.extraction_semantics for s in plan_sdc.slots}
    check("InterviewPlan (SDC): 100% dos slots com extraction_semantics='sdc-definition-extract'",
          used_semantics == {"sdc-definition-extract"}, str(used_semantics))

    sid_p = f"smoke-P-{uuid.uuid4().hex[:8]}"
    filled_p = dict(filled_a)  # slot_ids idênticos: agrupar em 'patient-info' não muda o link_id
    await insert_session(db, sid_p, q_sdc_url, filled_p, [s.slot_id for s in plan_sdc.slots])

    conversation_service = ConversationService()
    try:
        finalize_p = await conversation_service.finalize_and_submit(sid_p, validation_mode="strict")
        save("25_finalize_response_P_sdc_strict", finalize_p)
        check("finalize (P) SUCEDE em modo strict com extração 100% SDC-alinhada "
              "(\"experimental questionnaires used standards-aligned SDC extraction semantics\")",
              True)
        created_p = finalize_p.get("created_resources", [])
        check("finalize (P): 4 recursos persistidos (QR + Patient + 2 Observation)", len(created_p) == 4, str(created_p))
    except ValidationRejectedError as e:
        save("25_finalize_response_P_sdc_strict", {"reasons": e.reasons, "validation": e.validation})
        check("finalize (P) SUCEDE em modo strict com extração 100% SDC-alinhada", False, str(e.reasons))

    # ---------- 15) Cenário Q: fallback legado, modo strict REJEITA ----------
    # Espelho direto do P: o MESMO Questionnaire legado já usado no cenário A
    # (convenção proprietária "grupo com item.definition", sem a extensão SDC
    # real) — em modo strict, deve ser rejeitado citando explicitamente
    # 'legacy-definition-guided'. Demonstração literal de "proprietary legacy
    # extraction fallbacks were disabled" quando strict está ativo.
    sid_q = f"smoke-Q-{uuid.uuid4().hex[:8]}"
    await insert_session(db, sid_q, q_url, filled_a, all_slot_ids)
    try:
        finalize_q = await conversation_service.finalize_and_submit(sid_q, validation_mode="strict")
        save("26_finalize_response_Q_legacy_strict", finalize_q)
        check("finalize (Q) REJEITA em modo strict quando a extração usa fallback legado", False,
              "finalize_and_submit sucedeu — deveria ter rejeitado citando legacy-definition-guided")
    except ValidationRejectedError as e:
        save("26_finalize_response_Q_legacy_strict", {"reasons": e.reasons})
        check("finalize (Q) REJEITA em modo strict quando a extração usa fallback legado "
              "(motivo cita 'legacy-definition-guided')",
              any("legacy-definition-guided" in r for r in e.reasons), str(e.reasons))

    await client.aclose()
    mongo.close()

    # ---------- Relatório final ----------
    print("\n== Resumo ==")
    n_ok = sum(1 for _, ok, _ in results if ok)
    for name, ok, detail in results:
        print(f"{'OK ' if ok else 'FAIL'} — {name}" + (f" ({detail})" if detail and not ok else ""))
    print(f"\n{n_ok}/{len(results)} checagens passaram. Evidências em: {EVIDENCE_DIR}")
    save("00_summary", {"passed": n_ok, "total": len(results),
                         "checks": [{"name": n, "ok": ok, "detail": d} for n, ok, d in results]})
    return 0 if n_ok == len(results) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
