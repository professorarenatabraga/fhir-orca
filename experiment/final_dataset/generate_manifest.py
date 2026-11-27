# experiment/final_dataset/generate_manifest.py
"""
Freezes `FINAL_MANIFEST.json` — the final-test-set-specific piece of
EXPERIMENT_PROTOCOL.md §5.7a's freeze list, closing roadmap step 9
(`EXPERIMENT_FREEZE.md`). Deliberately narrow: everything else on the
freeze list (LLM snapshots, execution config, prompts, Questionnaire/
ValueSet hashes, validator versions) is already pinned in
`EXPERIMENT_FREEZE.md` (sourced from the pilot run, same infra/config the
final run uses) and is NOT re-derived or re-queried here — this script's
only job is the one thing that is genuinely new since that document was
written: the final dataset's own content, and a fresh confirmation that
`app/` hasn't silently drifted since `research-baseline-v5`. Unlike
`experiment/pilot_dataset/generate_manifest.py`, this does not need any
live Docker/HAPI/validator infrastructure — nothing here queries a
running service.

Usage:
    python3 -m experiment.final_dataset.generate_manifest
"""
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
FINAL_ROOT = Path(__file__).resolve().parent
QUESTIONNAIRE_IDS = ["q1_oral_cancer_risk", "q2_vital_signs", "q3_medication_history"]
STRATA = ["explicit", "colloquial", "temporal", "negation", "self-correction", "absent", "uncertain", "noisy"]


def _git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(REPO_ROOT), *args], capture_output=True, text=True, check=True).stdout.strip()


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _sha256_tree(root: Path):
    """Same scoping discipline as pilot_dataset/generate_manifest.py's own
    fix (found and corrected there, see its own docstring): only
    root/{qid}/case-*/**/*, never everything under root — this file
    (generate_manifest.py itself), README.md, REVIEW_PACKET.md, and any
    future *_MANIFEST.json are all deliberately excluded, so the dataset
    hash reflects only the 72 cases' own content."""
    h = hashlib.sha256()
    files = sorted(p for qid in QUESTIONNAIRE_IDS for p in (root / qid).glob("case-*/**/*") if p.is_file())
    per_file = {}
    for p in files:
        digest = _sha256_file(p)
        rel = str(p.relative_to(root))
        per_file[rel] = digest
        h.update(rel.encode("utf-8"))
        h.update(digest.encode("utf-8"))
    return h.hexdigest(), per_file


def _stratum_of(case_dir_name: str) -> str:
    # "case-201-explicit" -> "explicit"
    for stratum in STRATA:
        if case_dir_name.endswith(f"-{stratum}"):
            return stratum
    raise ValueError(f"case dir name doesn't end in a known stratum: {case_dir_name}")


def main() -> int:
    dataset_hash, per_file_hashes = _sha256_tree(FINAL_ROOT)

    case_counts = {}
    stratum_counts = {}
    for qid in QUESTIONNAIRE_IDS:
        case_dirs = sorted(p.name for p in (FINAL_ROOT / qid).glob("case-*") if p.is_dir())
        case_counts[qid] = len(case_dirs)
        per_stratum = {s: 0 for s in STRATA}
        for name in case_dirs:
            per_stratum[_stratum_of(name)] += 1
        stratum_counts[qid] = per_stratum

    # Same baseline-drift check as pilot_dataset/generate_manifest.py —
    # computed live via git diff, never hand-asserted.
    all_tags = _git("tag", "-l", "research-baseline-*").splitlines()
    baseline_tag = max(all_tags, key=lambda t: int(t.rsplit("-v", 1)[1]))
    app_diff = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "diff", "--stat", baseline_tag, "HEAD", "--", "app/"],
        capture_output=True, text=True, check=True,
    ).stdout
    app_tree_identical = app_diff.strip() == ""

    manifest = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "baseline": {
            "app_commit": _git("rev-parse", "HEAD"),
            "app_commit_short": _git("rev-parse", "--short", "HEAD"),
            "baseline_tag": baseline_tag,
            "app_tree_identical_to_tag": app_tree_identical,
        },
        "protocol": {
            "document": "EXPERIMENT_PROTOCOL.md",
            "amendments_applied": [f"PROTOCOL_AMENDMENT_{i:03d}.md" for i in range(1, 8)],
        },
        "note": (
            "Execution config, LLM snapshots, prompt-source hashes, "
            "Questionnaire/ValueSet hashes, and validator versions are "
            "already pinned in EXPERIMENT_FREEZE.md (sourced from pilot "
            "v3, same infra/config the final run uses) and are not "
            "re-derived here — this manifest covers only the final test "
            "set's own content."
        ),
        "final_dataset": {
            "root": "experiment/final_dataset",
            "case_counts": case_counts,
            "total_cases": sum(case_counts.values()),
            "stratum_counts_per_questionnaire": stratum_counts,
            "aggregate_sha256": dataset_hash,
            "per_file_sha256": per_file_hashes,
        },
    }

    out_path = FINAL_ROOT / "FINAL_MANIFEST.json"
    out_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False, sort_keys=False) + "\n")
    print(f"Manifest congelado em {out_path}")
    print(f"  app_commit: {manifest['baseline']['app_commit_short']} (== {manifest['baseline']['baseline_tag']}: {manifest['baseline']['app_tree_identical_to_tag']})")
    print(f"  final_dataset aggregate_sha256: {dataset_hash}")
    print(f"  total_cases: {manifest['final_dataset']['total_cases']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
