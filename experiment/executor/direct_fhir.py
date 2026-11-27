# experiment/executor/direct_fhir.py
"""
Condition A — direct LLM -> FHIR (EXPERIMENT_PROTOCOL.md §5.1): "Given the
target FHIR profile/schema description and structured/schema-constrained
output at the API level ... matching FHIR-GPT-class practice". No
Questionnaire/InterviewPlan/slot mechanism at all — the LLM sees only the
narrative and a description of the target resource shape
(questionnaire_specs.QuestionnaireSpec.direct_fhir_instructions), same
narrative as B/C. No gate (A never has one) — 'delivered' is always True,
matching experiment.metrics.safety.OutputOutcome's own rule.
"""
from typing import Any, Dict, List, Tuple

from experiment.executor.llm_client import LLMClient
from experiment.executor.models import LLMCallRecord
from experiment.executor.questionnaire_specs import QuestionnaireSpec

_SYSTEM_PROMPT = (
    "Você é um sistema de extração direta de dados clínicos para FHIR R4. Leia a "
    "narrativa e produza SOMENTE o JSON do Bundle FHIR pedido — nunca invente um "
    "achado, medicamento ou valor que a narrativa não sustenta explicitamente. "
    "Responda em JSON, e SOMENTE em JSON."
)


def build_user_prompt(instructions: str, narrative: str, subject_reference: str) -> str:
    return (
        f"{instructions}\n\n"
        f"subject.reference a usar (quando aplicável): \"{subject_reference}\"\n\n"
        f"Narrativa clínica:\n\"\"\"\n{narrative.strip()}\n\"\"\""
    )


def build_direct_bundle(
    spec: QuestionnaireSpec, narrative: str, llm_client: LLMClient, subject_reference: str,
) -> Tuple[Dict[str, Any], List[LLMCallRecord]]:
    user_prompt = build_user_prompt(spec.direct_fhir_instructions, narrative, subject_reference)
    call = llm_client.complete_json(_SYSTEM_PROMPT, user_prompt)

    parsed = call.parsed or {}
    if parsed.get("resourceType") == "Bundle" and isinstance(parsed.get("entry"), list):
        bundle = parsed
    else:
        # Resposta malformada (não é um Bundle) — candidato vazio, não um
        # crash do harness; o LLMCallRecord preserva o bruto para diagnóstico.
        bundle = {"resourceType": "Bundle", "type": "collection", "entry": []}
    return bundle, [call]
