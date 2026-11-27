# experiment/executor/dev_dataset_loader.py
"""Loads experiment/development_dataset/* (or .../pilot_dataset/*) cases
into (narrative, List[GroundTruthElement]) — the one place that knows the
JSON shape documented in each dataset's own README.md, so run_executor.py
doesn't reimplement it. Same shape, same loader, for both — the split
between the two is WHICH cases exist where (EXPERIMENT_PROTOCOL.md §5.7a:
disjoint sets), not a difference in file format."""
import json
from pathlib import Path
from typing import List, Tuple

from experiment.metrics.elements import GroundTruthElement, MissingnessState
from experiment.metrics.normalization import ElementType

EXPERIMENT_ROOT = Path(__file__).resolve().parents[1]
DEV_DATASET_ROOT = EXPERIMENT_ROOT / "development_dataset"
PILOT_DATASET_ROOT = EXPERIMENT_ROOT / "pilot_dataset"
FINAL_DATASET_ROOT = EXPERIMENT_ROOT / "final_dataset"


def load_case(case_dir: Path) -> Tuple[str, List[GroundTruthElement], dict]:
    narrative = (case_dir / "narrative.txt").read_text()
    gt_json = json.loads((case_dir / "ground_truth.json").read_text())
    elements = [
        GroundTruthElement(
            element_id=el["element_id"], element_type=ElementType(el["element_type"]), value=el["value"],
            state=MissingnessState(el["state"]), expected_absent=el.get("expected_absent", False),
        )
        for el in gt_json["elements"]
    ]
    return narrative, elements, gt_json


def load_all_cases(
    questionnaire_id: str, root: Path = DEV_DATASET_ROOT,
) -> List[Tuple[str, Path, str, List[GroundTruthElement], dict]]:
    """Retorna [(case_id, case_dir, narrative, ground_truth, meta_json), ...]
    para um questionário ('q1_oral_cancer_risk' etc.), em ordem de nome de
    diretório (case-001, case-002, ...). 'root' aponta para
    DEV_DATASET_ROOT (padrão) ou PILOT_DATASET_ROOT."""
    q_dir = root / questionnaire_id
    out = []
    for case_dir in sorted(q_dir.iterdir()):
        if not case_dir.is_dir():
            continue
        narrative, elements, meta = load_case(case_dir)
        out.append((meta["case_id"], case_dir, narrative, elements, meta))
    return out
