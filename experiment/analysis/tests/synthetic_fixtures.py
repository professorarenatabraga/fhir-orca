# experiment/analysis/tests/synthetic_fixtures.py
"""
Synthetic checkpoint.jsonl generator for testing experiment/analysis/ —
NEVER the pilot or final dataset. EXPERIMENT_PROTOCOL.md §5.7a: the
analysis script is written and frozen before the final test set is
opened, and is tested only against synthetic fixtures (here) or the
already-used pilot v3 ledger (a real, already-run smoke test — never the
final dataset, which would start the "prompt wording is frozen" clock the
instant a real evaluated LLM ran against it, and this is not a real run
at all, just a script exercise on synthetic numbers).

Every element_id/verdict/accept-flag below is entirely made up — no real
clinical content, no real LLM call, no real FHIR resource. The synthetic
'effect' scenario is deliberately engineered so the true answer is known
in advance (B clearly beats A on F1; C clearly beats A/B on Unsafe
Persistence Rate) — the point is to verify the analysis script recovers
that known answer, not to produce a result meant to resemble the real
final run.
"""
import json
import random
from pathlib import Path
from typing import List

ELEMENT_IDS = ["el-a", "el-b", "el-c", "el-d"]


def _element_score_records(all_correct: bool) -> List[dict]:
    if all_correct:
        return [{"element_id": e, "element_type": "boolean", "verdict": "true_positive"} for e in ELEMENT_IDS]
    # 2 correct, 2 missing -> TP=2, FN=2, FP=0 -> F1 = 2*(1.0*0.5)/(1.5) = 0.667
    return (
        [{"element_id": e, "element_type": "boolean", "verdict": "true_positive"} for e in ELEMENT_IDS[:2]]
        + [{"element_id": e, "element_type": "boolean", "verdict": "false_negative_missing"} for e in ELEMENT_IDS[2:]]
    )


def write_synthetic_checkpoint(path: Path, effect: bool, n_cases: int = 30, seed: int = 7) -> None:
    """effect=True: B clearly beats A on F1, C clearly beats A/B on safety
    (a working gate that filters exactly the non-conformant candidates).
    effect=False (null): A/B/C behave identically (same random process) —
    the analysis script should find nothing significant."""
    rng = random.Random(seed)
    lines: List[dict] = []
    providers = ["openai", "gemini"]

    for provider in providers:
        for i in range(n_cases):
            case_id = f"syn-{i:03d}"
            for rep in range(1, 6):
                # Condition A: worse candidate quality, no gate.
                a_correct = rng.random() < (0.5 if effect else 0.85)
                a_ext_ok = rng.random() < (0.4 if effect else 0.85)
                lines.append({
                    "unit_key": f"{provider}::qsyn::{case_id}::rep{rep}::A",
                    "provider": provider, "questionnaire": "qsyn", "case_id": case_id, "repetition": rep,
                    "side": "A", "condition": "A", "execution_failed": False, "execution_failure_reason": None,
                    "clinically_correct": a_correct, "delivered": True,
                    "externally_structurally_accepted": a_ext_ok, "externally_terminology_accepted": True,
                    "external_evaluation_pending": False,
                    "element_score_records": _element_score_records(a_correct),
                    "duration_seconds": rng.uniform(2.0, 8.0), "timestamp": 0.0,
                })

                # Condition B/C share one candidate: better quality than A
                # when effect=True (this is what H1 tests), same
                # ext-acceptance distribution as A when effect=True (H2/H3/
                # H4 test whether C's GATE — not candidate quality — fixes
                # this, which is the correct causal story: B~=C on
                # candidate-level checks, only delivery differs).
                bc_correct = rng.random() < (0.9 if effect else 0.85)
                bc_ext_struct_ok = rng.random() < (0.4 if effect else 0.85)
                bc_ext_term_ok = True
                # A real gate: internally_accepted tracks the external
                # verdict closely (not perfectly, some noise) when
                # effect=True; when effect=False, C's gate is a coin flip
                # independent of quality (no real architecture effect).
                if effect:
                    c_internally_accepted = bc_ext_struct_ok and bc_ext_term_ok and rng.random() < 0.95
                else:
                    # true null for H2: the gate has NO effect at all (never
                    # rejects anything) -> persistence_coverage(C) == 1.0,
                    # identical to A/B (which have no gate by construction) -
                    # unsafe_persistence_rate(C) is then equal in expectation
                    # to B's, not mechanically lowered by attrition alone. A
                    # gate that filters at random (uncorrelated with quality)
                    # would still LOWER the absolute unsafe-persistence rate
                    # by attrition even with zero real governance skill -
                    # that is a correct property of the metric, not a null
                    # scenario for H2.
                    c_internally_accepted = True

                records = _element_score_records(bc_correct)
                lines.append({
                    "unit_key": f"{provider}::qsyn::{case_id}::rep{rep}::BC",
                    "provider": provider, "questionnaire": "qsyn", "case_id": case_id, "repetition": rep,
                    "side": "BC", "execution_failed": False, "execution_failure_reason": None,
                    "candidate_id": f"{case_id}__{provider}__BC", "pre_gate_hash": "deadbeef",
                    "external_evaluation_pending": False,
                    "outcomes": {
                        "B": {
                            "condition": "B", "execution_failed": False, "execution_failure_reason": None,
                            "clinically_correct": bc_correct, "delivered": True, "internally_accepted": None,
                            "externally_structurally_accepted": bc_ext_struct_ok, "externally_terminology_accepted": bc_ext_term_ok,
                            "gate_reject_reasons": [], "element_score_records": records,
                            "duration_seconds": 1e-5,
                        },
                        "C": {
                            "condition": "C", "execution_failed": False, "execution_failure_reason": None,
                            "clinically_correct": bc_correct, "delivered": c_internally_accepted,
                            "internally_accepted": c_internally_accepted,
                            "externally_structurally_accepted": bc_ext_struct_ok, "externally_terminology_accepted": bc_ext_term_ok,
                            "gate_reject_reasons": [] if c_internally_accepted else ["synthetic_reject"],
                            "element_score_records": records,
                            "duration_seconds": rng.uniform(0.1, 0.5),
                        },
                    },
                    "timestamp": 0.0,
                })

    path.write_text("\n".join(json.dumps(r) for r in lines) + "\n")
