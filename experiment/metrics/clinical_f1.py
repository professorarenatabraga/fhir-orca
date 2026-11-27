# experiment/metrics/clinical_f1.py
"""
Pure (no I/O) implementation of EXPERIMENT_PROTOCOL.md §5.5.1 — Candidate
Clinical F1 — and of §5.5.5's hallucinated/missing/invalid-element rates,
which fall out of the same per-element scoring as simple sub-counts.

Scoring convention (set-based, standard for slot-filling/information
extraction — chosen explicitly here, not left implicit):
    ground truth set G = {(element_id, canonical_value) for in-scope elements}
    candidate set   C = {(element_id, canonical_value) for produced elements}
    TP = |G ∩ C|
    FP = |C - G|   (hallucinated element_ids, AND element_ids present in G
                     but with a non-matching/invalid candidate value)
    FN = |G - C|   (missing element_ids, AND element_ids present in C but
                     with a non-matching/invalid value)
A wrong-value element therefore counts as BOTH an FP (for the wrong thing
said) and an FN (for the right thing not said) — this is deliberate, not
double-counting by accident: it is the standard treatment for slot-filling
P/R/F1 and is what makes 'invalid-element rate' (mismatch) distinguishable
from pure 'hallucinated' (no ground-truth counterpart at all) and pure
'missing' (no candidate value at all) — see ElementVerdict below.

'Candidate' means captured BEFORE any persistence gate (§5.5.1) — this
module has no notion of acceptance/rejection at all; that is
experiment/metrics/safety.py's job, deliberately kept separate so a
rejected Condition-C output can never shrink this module's denominator.
"""
from collections import defaultdict
from dataclasses import dataclass
from enum import Enum
from statistics import mean
from typing import Dict, Iterable, List, Sequence, Tuple

from experiment.metrics.elements import CandidateElement, GroundTruthElement, IN_SCOPE_STATES
from experiment.metrics.normalization import ElementType, NormalizationError, canonicalize


class ElementVerdict(str, Enum):
    TRUE_POSITIVE = "true_positive"
    FALSE_NEGATIVE_MISSING = "false_negative_missing"            # ground truth has it, candidate doesn't
    FALSE_POSITIVE_HALLUCINATED = "false_positive_hallucinated"  # candidate has it, ground truth doesn't (in scope)
    MISMATCH_INVALID = "mismatch_invalid"                        # both have it, values differ / candidate malformed
    CORRECT_ABSENT = "correct_absent"                            # expected_absent, candidate correctly produced nothing


@dataclass(frozen=True)
class ElementScoreRecord:
    case_id: str
    element_id: str
    element_type: ElementType
    verdict: ElementVerdict


def score_case(
    case_id: str, ground_truth: Sequence[GroundTruthElement], candidates: Sequence[CandidateElement],
) -> List[ElementScoreRecord]:
    """
    Escora um único caso. Pura — nenhuma agregação entre casos acontece aqui
    (ver macro_f1/micro_f1 abaixo, que operam sobre listas de
    ElementScoreRecord já produzidas por chamadas repetidas desta função).

    NOT_MENTIONED elementos são excluídos do escopo (protocolo §5.4) — nem
    aparecem no resultado. expected_absent=True conta como CORRECT_ABSENT
    quando o candidato não produz valor (não entra em TP/FP/FN — ver módulo);
    um valor produzido ali é FALSE_POSITIVE_HALLUCINATED (o candidato inventou
    algo que o ground truth diz que não deveria existir).
    """
    in_scope = [e for e in ground_truth if e.state in IN_SCOPE_STATES]
    gt_ids = [e.element_id for e in in_scope]
    if len(gt_ids) != len(set(gt_ids)):
        dupes = {i for i in gt_ids if gt_ids.count(i) > 1}
        raise ValueError(f"caso '{case_id}': element_id duplicado no ground truth em escopo: {dupes}")
    cand_ids = [c.element_id for c in candidates]
    if len(cand_ids) != len(set(cand_ids)):
        dupes = {i for i in cand_ids if cand_ids.count(i) > 1}
        raise ValueError(f"caso '{case_id}': element_id duplicado no candidato: {dupes}")

    gt_by_id: Dict[str, GroundTruthElement] = {e.element_id: e for e in in_scope}
    cand_by_id: Dict[str, CandidateElement] = {c.element_id: c for c in candidates}

    records: List[ElementScoreRecord] = []

    for element_id, gt in gt_by_id.items():
        cand = cand_by_id.get(element_id)
        if gt.expected_absent:
            if cand is None:
                records.append(ElementScoreRecord(case_id, element_id, gt.element_type, ElementVerdict.CORRECT_ABSENT))
            else:
                records.append(ElementScoreRecord(case_id, element_id, gt.element_type, ElementVerdict.FALSE_POSITIVE_HALLUCINATED))
            continue

        if cand is None:
            records.append(ElementScoreRecord(case_id, element_id, gt.element_type, ElementVerdict.FALSE_NEGATIVE_MISSING))
            continue

        try:
            match = canonicalize(gt.value, gt.element_type) == canonicalize(cand.value, gt.element_type)
        except NormalizationError:
            # candidato malformado sob o tipo declarado do ground truth —
            # tratado como não-match (nunca como crash da escoragem nem como
            # match silencioso), contribuindo para invalid-element rate.
            match = False
        verdict = ElementVerdict.TRUE_POSITIVE if match else ElementVerdict.MISMATCH_INVALID
        records.append(ElementScoreRecord(case_id, element_id, gt.element_type, verdict))

    for element_id, cand in cand_by_id.items():
        if element_id not in gt_by_id:
            # inclui tanto element_id genuinamente inexistente no ground truth
            # quanto element_id que existe mas está NOT_MENTIONED (fora de
            # escopo) — em ambos os casos o candidato produziu uma informação
            # sem lastro no ground truth em escopo: alucinação.
            records.append(ElementScoreRecord(case_id, element_id, cand.element_type, ElementVerdict.FALSE_POSITIVE_HALLUCINATED))

    return records


# ---------------------------------------------------------------------------
# Agregação — opera sobre List[ElementScoreRecord] (de 1+ casos), nunca sabe
# de onde os records vieram.
# ---------------------------------------------------------------------------

def _tp_fp_fn(records: Iterable[ElementScoreRecord]) -> Tuple[int, int, int]:
    tp = fp = fn = 0
    for r in records:
        if r.verdict == ElementVerdict.TRUE_POSITIVE:
            tp += 1
        elif r.verdict == ElementVerdict.FALSE_POSITIVE_HALLUCINATED:
            fp += 1
        elif r.verdict == ElementVerdict.FALSE_NEGATIVE_MISSING:
            fn += 1
        elif r.verdict == ElementVerdict.MISMATCH_INVALID:
            fp += 1
            fn += 1
        # CORRECT_ABSENT: não conta em TP/FP/FN (análogo a um true negative;
        # P/R/F1 set-based não tem uma noção de TN — ver docstring do módulo).
    return tp, fp, fn


def precision_recall_f1(records: Iterable[ElementScoreRecord]) -> Tuple[float, float, float]:
    """
    Convenção explícita para denominador zero (nunca deixado implícito):
    precision=0.0 quando TP+FP=0 (nada foi predito); recall=0.0 quando
    TP+FN=0 (nada era esperado, no set-based scoring isso só ocorre se não
    houver elementos em escopo E nenhuma alucinação); F1=0.0 quando P+R=0.

    PROTOCOL_AMENDMENT_004.md — EXCEÇÃO à convenção acima, isolada e
    explícita: quando TP=FP=FN=0 SIMULTANEAMENTE (ground truth em escopo
    vazio E candidato vazio — ex.: 'nenhum medicamento' corretamente
    extraído como 'nenhum medicamento'), P=R=F1=1.0 — correspondência
    perfeita, não um caso "nada para medir" a zerar. Distinto de:
      - G vazio, C não-vazio (TP=0, FP>0, FN=0): alucinação pura,
        P=R=F1=0.0 — já correto antes deste amendment, inalterado;
      - G não-vazio, C vazio (TP=0, FP=0, FN>0): nada predito quando algo
        era esperado — P=0.0 (convenção acima), R=0.0, F1=0.0 — inalterado.
    Sem esta exceção, um sistema que corretamente não inventa nada quando
    nada é esperado seria penalizado (F1=0.0) exatamente como um sistema
    que alucina às cegas — o oposto do que Candidate Clinical F1 deveria
    medir (EXPERIMENT_PROTOCOL.md §5.5.1).
    """
    tp, fp, fn = _tp_fp_fn(records)
    if tp == 0 and fp == 0 and fn == 0:
        return 1.0, 1.0, 1.0
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
    return precision, recall, f1


def macro_f1(records_by_case: Dict[str, List[ElementScoreRecord]]) -> float:
    """F1 primário do protocolo (§5.4/§5.8): média do F1 de cada caso,
    protegendo contra casos com muitos elementos dominarem o resultado."""
    if not records_by_case:
        raise ValueError("macro_f1: nenhum caso fornecido")
    per_case = [precision_recall_f1(records)[2] for records in records_by_case.values()]
    return mean(per_case)


def micro_f1(all_records: Iterable[ElementScoreRecord]) -> float:
    """F1 secundário do protocolo: agrupa TP/FP/FN de todos os casos antes de
    calcular — casos com mais elementos pesam mais."""
    return precision_recall_f1(all_records)[2]


def breakdown_by_element_type(
    all_records: Iterable[ElementScoreRecord],
) -> Dict[ElementType, Tuple[float, float, float]]:
    """P/R/F1 (micro, dentro de cada tipo) por ElementType — categórico/código,
    booleano, numérico, data/hora, texto livre (§5.5.1)."""
    by_type: Dict[ElementType, List[ElementScoreRecord]] = defaultdict(list)
    for r in all_records:
        by_type[r.element_type].append(r)
    return {t: precision_recall_f1(recs) for t, recs in by_type.items()}


def ground_truth_in_scope_count(records: Iterable[ElementScoreRecord]) -> int:
    """Denominador comum para as taxas de §5.5.5 abaixo: elementos do ground
    truth realmente em escopo (TP + missing + mismatch — nunca inclui
    alucinações, que não têm contraparte no ground truth)."""
    return sum(
        1 for r in records
        if r.verdict in (ElementVerdict.TRUE_POSITIVE, ElementVerdict.FALSE_NEGATIVE_MISSING, ElementVerdict.MISMATCH_INVALID)
    )


def hallucinated_element_rate(records: Iterable[ElementScoreRecord]) -> float:
    records = list(records)
    denom = ground_truth_in_scope_count(records)
    if denom == 0:
        return 0.0
    return sum(1 for r in records if r.verdict == ElementVerdict.FALSE_POSITIVE_HALLUCINATED) / denom


def missing_element_rate(records: Iterable[ElementScoreRecord]) -> float:
    records = list(records)
    denom = ground_truth_in_scope_count(records)
    if denom == 0:
        return 0.0
    return sum(1 for r in records if r.verdict == ElementVerdict.FALSE_NEGATIVE_MISSING) / denom


def invalid_element_rate(records: Iterable[ElementScoreRecord]) -> float:
    records = list(records)
    denom = ground_truth_in_scope_count(records)
    if denom == 0:
        return 0.0
    return sum(1 for r in records if r.verdict == ElementVerdict.MISMATCH_INVALID) / denom
