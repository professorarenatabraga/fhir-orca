# app/src/services/conversation_service.py
import uuid
import os
import httpx
from typing import Dict, Any, List, Optional, Tuple

from pymongo.write_concern import WriteConcern
from pymongo.read_concern import ReadConcern
import re
import logging
from src.core.mongo import get_db
from src.models.interview import SessionState
from src.services.plan_service import PlanService
from src.services.extraction_service import ExtractionService, to_transaction_bundle
from src.services.questionnaire_response_service import QuestionnaireResponseBuilder
from src.services.validation_service import validate_value
from src.services.instance_validation_service import InstanceValidationService, evaluate_validation_policy
from src.services.terminology_service import TerminologyService, evaluate_terminology_policy
from src.agents.orchestrator_agent import OrchestratorAgent
from src.agents.interaction_agent import InteractionAgent
from src.agents.question_agent import QuestionAgent
from src.utils.ids import canonical_session_id

from src.services.errors import SessionNotFoundError, ValidationRejectedError

logger = logging.getLogger(__name__)

class ConversationService:
    def __init__(self):
        self._db = get_db()
        self.plan_service = PlanService()
        self.extraction_service = ExtractionService()
        self.qr_builder = QuestionnaireResponseBuilder()
        self.instance_validation_service = InstanceValidationService()
        self.terminology_service = TerminologyService()
        self.interaction_agent = InteractionAgent()
        self.question_agent = QuestionAgent()

    def _sessions_coll(self):
        return self._db.get_collection(
            "sessions",
            write_concern=WriteConcern(w="majority"),
            read_concern=ReadConcern("majority"),
        )

    async def create_session(self, profile_url: str) -> Dict[str, Any]:
        session_id = f"sess_{uuid.uuid4()}"
        coll = self._sessions_coll()

        plan = await self.plan_service.get_plan_for_profile(profile_url)
        state = SessionState(
            session_id=session_id,
            profile_url=plan.profile_url,
            pending=[s.slot_id for s in plan.slots],
        )

        orchestrator = OrchestratorAgent(plan, self.question_agent)
        first = await orchestrator.execute(state)
        first_q = first["question"]
        state.history.append({"from": "assistant", "text": first_q})

        doc = state.model_dump() if hasattr(state, "model_dump") else state.dict()
        doc["_id"] = session_id
        doc["session_id"] = session_id

        await coll.replace_one({"_id": session_id}, doc, upsert=True)
        _ = await coll.find_one({"_id": session_id})  # read-after-write

        logger.info(f"[create_session] created _id={session_id}")
        return {"session_id": session_id, "response": first_q}

    async def get_session(self, session_id: str) -> SessionState:
        sid = canonical_session_id(session_id)
        coll = self._sessions_coll()

        # tenta _id exato
        doc = await coll.find_one({"_id": sid})
        if doc:
            logger.info(f"[get_session] FOUND by _id: {sid}")
            doc.pop("_id", None)
            return SessionState(**doc)

        # tenta session_id exato (fallback)
        doc = await coll.find_one({"session_id": sid})
        if doc:
            logger.info(f"[get_session] FOUND by session_id: {sid}")
            doc.pop("_id", None)
            return SessionState(**doc)

        # debug: lista alguns ids presentes
        sample = []
        async for d in coll.find({}, {"_id": 1}).limit(10):
            sample.append(d.get("_id"))
        total = await coll.count_documents({})

        logger.warning(f"[get_session] NOT FOUND sid={repr(sid)} total={total} sample={sample}")
        raise KeyError("Sessão não encontrada.")

    async def get_session2(self, session_id: str) -> SessionState:
        sid = canonical_session_id(session_id)
        coll = self._sessions_coll()

        doc = await coll.find_one({"_id": sid})
        if doc:
            doc.pop("_id", None)
            return SessionState(**doc)

        doc = await coll.find_one({"session_id": sid})
        if doc:
            doc.pop("_id", None)
            return SessionState(**doc)

        # (logs de debug opcionais aqui)
        raise SessionNotFoundError(sid)

    async def handle_user_message(self, session_id: str, text: str) -> Dict[str, Any]:
        try:
            state = await self.get_session(session_id)  # levanta SessionNotFoundError se não achar
        except SessionNotFoundError:
            raise  # deixa a rota mapear para 404

        try:
            plan = await self.plan_service.get_plan_for_profile(state.profile_url)
            orchestrator = OrchestratorAgent(plan, self.question_agent)

            current_slot_spec = orchestrator.next_pending_slot(state)
            if not current_slot_spec:
                return {"session_id": state.session_id, "response": "Já coletamos todas as informações necessárias. Obrigado!"}

            answer = await self.interaction_agent.extract(current_slot_spec, text)
            state.history.append({"from": "user", "text": text})

            if answer.needs_clarification:
                followup = await self.question_agent.render(current_slot_spec, previous_history=state.history)
                state.history.append({"from": "assistant", "text": followup})
                response_text = followup
            else:
                state.filled[answer.slot_id] = answer.normalized
                if answer.slot_id in state.pending:
                    state.pending.remove(answer.slot_id)
                # Próximo passo
                nxt = await orchestrator.execute(state)
                if nxt.get("done"):
                    response_text = nxt.get(
                        "message") or "Coleta concluída. Se estiver tudo certo, responda 'enviar' para registrar no FHIR."
                else:
                    response_text = nxt.get("question") or nxt.get("message") or "..."
                state.history.append({"from": "assistant", "text": response_text})

            # persistência
            coll = self._sessions_coll()
            doc = state.model_dump() if hasattr(state, "model_dump") else state.dict()
            doc["_id"] = state.session_id
            doc["session_id"] = state.session_id
            await coll.replace_one({"_id": state.session_id}, doc, upsert=True)

            return {"session_id": state.session_id, "response": response_text}

        except Exception:
            logger.exception("[handle_user_message] erro ao processar sid=%s", state.session_id)
            raise  # deixa a rota transformar em 500

    async def finalize_and_submit(
        self, session_id: str, validation_mode: Optional[str] = None
    ) -> Dict[str, Any]:
        state = await self.get_session(session_id)
        plan = await self.plan_service.get_plan_for_profile(state.profile_url)

        orchestrator = OrchestratorAgent(plan)
        if not orchestrator.is_complete(state):
            # não usar 'state.pending' como gate: um slot desabilitado por
            # enableWhen nunca é respondido e por isso nunca sai de 'pending' —
            # is_complete() é o gate correto (ver orchestrator_agent.py).
            raise ValueError("A coleta de dados ainda não foi concluída.")

        # Defesa em profundidade: revalida state.filled contra o plano atual
        # (pode ter mudado durante a sessão, ex.: artefato reeditado).
        all_errors: Dict[str, list] = {}
        slot_index = {s.slot_id: s for s in plan.slots}
        for slot_id, value in state.filled.items():
            slot = slot_index.get(slot_id)
            if slot is None:
                continue
            errs = validate_value(slot, value)
            if errs:
                all_errors[slot_id] = errs
        if all_errors:
            raise ValueError(f"Dados inválidos antes do envio: {all_errors}")

        qr = self.qr_builder.build(state, plan)
        bundle, trace, resource_profiles = self.extraction_service.extract_bundle(qr, plan, with_trace=True)

        # Fase 2.2: valida CADA recurso candidato (QuestionnaireResponse +
        # recursos extraídos) via $validate ANTES de qualquer POST — um
        # recurso reprovado bloqueia a submissão inteira. QuestionnaireResponse
        # entra no MESMO Bundle.type=transaction dos recursos extraídos (não
        # mais um POST separado antes): atomicidade real — ou tudo é
        # persistido, ou nada é.
        all_candidate_resources = [qr] + [e["resource"] for e in bundle["entry"]]
        all_profiles: List[Optional[str]] = [None] + list(resource_profiles)

        validation_results = [
            await self.instance_validation_service.validate_resource(resource, profile=profile)
            for resource, profile in zip(all_candidate_resources, all_profiles)
        ]

        # Fase 2.3: ValueSet/$validate-code para cada Coding efetivamente
        # extraído (não o texto cru do usuário) — confirma a instância
        # concreta, complementando o $expand já usado em compile-time
        # (PlanService) para restringir o espaço de resposta.
        terminology_results = await self._collect_terminology_validations(plan, state)

        mode = validation_mode or os.getenv("VALIDATION_MODE", "permissive")
        # PROTOCOL_AMENDMENT_003.md: uma chave de state.filled que não é um
        # slot_id é uma chave de GRUPO REPETIDO (List[Dict[str, Any]], uma
        # ocorrência por entrada) — sem isso, used_slot_ids ficaria vazio
        # para um Questionnaire cujos slots são todos de grupo repetido (ex.:
        # Q3), e all_slots_verified/all_sdc_aligned abaixo passariam
        # VACUAMENTE (all([]) é True), não porque de fato verificaram algo.
        used_slot_ids = {sid for sid in state.filled if sid in slot_index}
        for key, value in state.filled.items():
            if key not in slot_index and isinstance(value, list):
                for occurrence in value:
                    if isinstance(occurrence, dict):
                        used_slot_ids |= {sid for sid in occurrence if sid in slot_index}
        all_slots_verified = all(
            slot_index[sid].extraction_path.verified
            for sid in used_slot_ids
            if slot_index[sid].extraction_path is not None
        )
        # Fase 2.4: alinhamento com a extensão normativa SDC STU4
        # 'sdc-questionnaire-definitionExtract' — distingue extração
        # via scoper real (sdc-definition-extract) do fallback proprietário
        # legado (legacy-definition-guided), e sinaliza dependência de
        # sub-extensões de expressão FHIRPath não avaliadas nesta versão
        # (sem motor FHIRPath no projeto).
        all_sdc_aligned = all(
            slot_index[sid].extraction_semantics == "sdc-definition-extract"
            and not slot_index[sid].sdc_unsupported_features
            for sid in used_slot_ids
            if slot_index[sid].extraction_path is not None
        )
        accepted, reject_reasons = evaluate_validation_policy(
            validation_results, mode, all_slots_verified, all_sdc_aligned
        )
        term_accepted, term_reject_reasons = evaluate_terminology_policy(terminology_results, mode)
        if not accepted or not term_accepted:
            # Nada é persistido, mas o QuestionnaireResponse e o veredito por
            # recurso/código são preservados no erro — são o registro
            # científico de por que a rejeição aconteceu, não devem ser
            # descartados junto com a exceção (ver ValidationRejectedError).
            raise ValidationRejectedError(
                reasons=reject_reasons + term_reject_reasons, mode=mode, questionnaire_response=qr, trace=trace,
                validation=[r.model_dump() for r in validation_results],
                terminology_validation=[r.model_dump() for r in terminology_results],
            )

        hapi_base = os.getenv("HAPI_BASE", "http://fhir:8080/fhir").rstrip("/")
        validator_info = await self.instance_validation_service.describe_validator()

        combined_bundle = {
            "resourceType": "Bundle", "type": "collection",
            "entry": [{"resource": r} for r in all_candidate_resources],
        }
        transaction_bundle = to_transaction_bundle(combined_bundle)

        created_resources = []
        async with httpx.AsyncClient(timeout=30) as client:
            tx_resp = await client.post(hapi_base, json=transaction_bundle)
            if tx_resp.status_code not in (200, 201):
                raise RuntimeError(
                    f"Erro ao enviar Bundle transacional ao HAPI ({tx_resp.status_code}): {tx_resp.text}"
                )
            tx_result = tx_resp.json()
            for entry in tx_result.get("entry", []):
                location = (entry.get("response") or {}).get("location") or ""
                parts = location.split("/")
                if len(parts) >= 2:
                    created_resources.append({"resourceType": parts[0], "id": parts[1]})

        return {
            "session_id": session_id,
            "status": "submitted_to_hapi",
            "validation_mode": mode,
            "validator": validator_info,
            "validation": [r.model_dump() for r in validation_results],
            "terminology_validation": [r.model_dump() for r in terminology_results],
            "created_resources": created_resources,
            "trace": trace,
            "hapi_endpoint": hapi_base,
        }

    async def _collect_terminology_validations(self, plan, state) -> List[Any]:
        """
        Fase 2.3: para cada slot choice/open-choice respondido com um
        answerValueSet conhecido, chama ValueSet/$validate-code.

        Quando o código bate com um AnswerOption já resolvido (Fase 2.1/2.3),
        usa o system/display dali. Quando NÃO bate com nenhuma opção
        conhecida localmente, ainda assim tenta validar — usando o system da
        primeira opção resolvida (ValueSets de um único CodeSystem, caso
        comum) — porque é EXATAMENTE esse o caso que a validação runtime
        existe para pegar: um código que escapou do snap-to-code local (ex.:
        o LLM não encontrou correspondência e gravou o valor bruto). Pular
        esse caso tornaria $validate-code incapaz de detectar o que se propõe
        a detectar. Só é pulado de fato quando não há absolutamente nenhuma
        opção resolvida para inferir um system (nada a tentar).

        PROTOCOL_AMENDMENT_003.md: state.filled tem duas formas possíveis por
        chave — um valor de slot comum, OU (para um grupo repetido,
        SlotSpec.group_repeats=True) uma List[Dict[str, Any]], uma ocorrência
        por entrada. slot_index não tem entrada para a CHAVE DE GRUPO em si
        (não é um slot_id) — é reconhecida aqui pelo formato do valor
        (lista), não por lookup, e cada ocorrência é validada como se fosse
        seu próprio 'state.filled' plano — nenhum código de nenhuma
        ocorrência é pulado silenciosamente.
        """
        results = []
        slot_index = {s.slot_id: s for s in plan.slots}

        async def _validate_if_applicable(slot, value) -> None:
            if slot is None or not slot.value_set_url or slot.type not in ("choice", "open-choice"):
                return
            code = value if isinstance(value, str) else str(value)
            matched = next((o for o in slot.answer_options if o.code == code), None)
            if matched is not None:
                system, display = matched.system, matched.display
            elif slot.answer_options:
                system, display = slot.answer_options[0].system, None
            else:
                return
            results.append(await self.terminology_service.validate_code(
                slot.value_set_url, system, code, display=display,
            ))

        for slot_id, value in state.filled.items():
            slot = slot_index.get(slot_id)
            if slot is not None:
                await _validate_if_applicable(slot, value)
                continue
            if isinstance(value, list):  # chave de grupo repetido — ver docstring
                for occurrence in value:
                    if not isinstance(occurrence, dict):
                        continue
                    for occ_slot_id, occ_value in occurrence.items():
                        await _validate_if_applicable(slot_index.get(occ_slot_id), occ_value)
        return results

    async def list_all_sessions(self) -> list[dict]:
        coll = self._sessions_coll()
        out = []
        async for doc in coll.find({}).sort("_id", -1).limit(100):
            d = dict(doc)
            d.pop("_id", None)
            out.append(d)
        return out
