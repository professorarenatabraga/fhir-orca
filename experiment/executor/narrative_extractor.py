# experiment/executor/narrative_extractor.py
"""
Condition B/C's SHARED candidate-generation step (EXPERIMENT_PROTOCOL.md
§5.1: "B — Same Questionnaire/InterviewPlan/slot prompts as C"). One-shot,
not turn-by-turn — EXPERIMENT_PROTOCOL.md §5.2: "all three conditions
consume the identical frozen clinical narrative per case — no live
interview inside E1" — so this deliberately does NOT go through
ConversationService's per-turn OrchestratorAgent loop (that machinery is
for E2's live interview). Produces exactly the SessionState.filled shape
PROTOCOL_AMENDMENT_003.md defined: a plain value per non-repeating slot, a
List[Dict[str, Any]] (one dict per occurrence) under the group key for a
repeating group.

A slot with SlotSpec.initial already set is a Questionnaire-authored
default (e.g. Q2's fixed Observation.status='final', Q1/Q2's '-code' helper
fields) — never asked of the LLM at all, applied directly. This is not a
narrative-extraction shortcut invented for the harness: it is exactly what
FHIR Questionnaire.item.initial means.
"""
import json
from typing import Any, Dict, List

from src.models.interview import InterviewPlan, SlotSpec

from experiment.executor.llm_client import LLMClient
from experiment.executor.models import LLMCallRecord

_SYSTEM_PROMPT = (
    "Você é um extrator de dados clínicos estruturados. Leia a narrativa clínica "
    "fornecida e extraia SOMENTE informações explicitamente afirmadas nela — nunca "
    "invente, infira além do texto, ou preencha um campo que a narrativa não sustenta. "
    "Responda em JSON, e SOMENTE em JSON, exatamente na forma descrita."
)


def _slot_description(slot: SlotSpec) -> str:
    parts = [f"- \"{slot.slot_id}\" ({slot.type}): {slot.label}"]
    if slot.answer_options:
        opts = ", ".join(f"{o.code}" + (f" ({o.display})" if o.display else "") for o in slot.answer_options)
        parts.append(f"  opções válidas: {opts}")
    return "\n".join(parts)


def build_user_prompt(plan: InterviewPlan, narrative: str) -> str:
    """Pura — mesma narrativa + mesmo InterviewPlan sempre produzem o mesmo
    prompt, byte a byte (pré-condição para B/C compartilharem exatamente o
    mesmo candidato pré-gate quando o LLM/config também são os mesmos)."""
    non_repeating = [s for s in plan.slots if not s.group_repeats and s.initial is None]
    repeating_groups: Dict[str, List[SlotSpec]] = {}
    for s in plan.slots:
        if s.group_repeats and s.initial is None:
            key = ":".join(s.extraction_group_path)
            repeating_groups.setdefault(key, []).append(s)

    lines = [
        "Narrativa clínica:",
        '"""',
        narrative.strip(),
        '"""',
        "",
        "Extraia os seguintes campos, respondendo em JSON com exatamente esta forma:",
        "{",
    ]
    for slot in non_repeating:
        lines.append(f'  "{slot.slot_id}": <valor ou null se não mencionado>,')
    for group_key, slots_in_group in repeating_groups.items():
        lines.append(f'  "{group_key}": [ {{ ... }}, ... ]  // uma entrada por ocorrência mencionada na narrativa')
    lines.append("}")
    lines.append("")
    lines.append("Descrição de cada campo:")
    for slot in non_repeating:
        lines.append(_slot_description(slot))
    for group_key, slots_in_group in repeating_groups.items():
        lines.append(f'\nCada objeto da lista "{group_key}" deve ter estas chaves:')
        for slot in slots_in_group:
            lines.append(_slot_description(slot))
    lines.append("")
    lines.append(
        "Se um campo (ou um grupo inteiro) não for mencionado na narrativa, omita-o do JSON "
        "(ou use null/lista vazia) — nunca invente um valor."
    )
    return "\n".join(lines)


def extract_filled_from_narrative(
    plan: InterviewPlan, narrative: str, llm_client: LLMClient,
) -> "tuple[Dict[str, Any], List[LLMCallRecord]]":
    """Retorna (filled, [LLMCallRecord]) — filled já pronto para
    SessionState.filled (defaults de slot.initial aplicados, resposta do
    LLM mesclada por cima). Nunca lança em resposta malformada do LLM — um
    LLMCallRecord.error é preservado e 'filled' cai de volta só nos
    defaults (candidato pobre, não um crash do harness)."""
    non_repeating = [s for s in plan.slots if not s.group_repeats]
    repeating_groups: Dict[str, List[SlotSpec]] = {}
    for s in plan.slots:
        if s.group_repeats:
            key = ":".join(s.extraction_group_path)
            repeating_groups.setdefault(key, []).append(s)

    user_prompt = build_user_prompt(plan, narrative)
    call = llm_client.complete_json(_SYSTEM_PROMPT, user_prompt)

    filled: Dict[str, Any] = {}
    for slot in non_repeating:
        if slot.initial is not None:
            filled[slot.slot_id] = slot.initial

    llm_output = call.parsed or {}
    for slot in non_repeating:
        if slot.slot_id in llm_output and llm_output[slot.slot_id] is not None:
            filled[slot.slot_id] = llm_output[slot.slot_id]

    for group_key, slots_in_group in repeating_groups.items():
        occurrences = llm_output.get(group_key)
        if not isinstance(occurrences, list):
            continue
        slot_by_id = {s.slot_id: s for s in slots_in_group}
        built_occurrences = []
        for occ in occurrences:
            if not isinstance(occ, dict):
                continue
            occurrence: Dict[str, Any] = {}
            for slot in slots_in_group:
                if slot.initial is not None:
                    occurrence[slot.slot_id] = slot.initial
            for slot_id, value in occ.items():
                if slot_id in slot_by_id and value is not None:
                    occurrence[slot_id] = value
            if occurrence:
                built_occurrences.append(occurrence)
        if built_occurrences:
            filled[group_key] = built_occurrences

    return filled, [call]
