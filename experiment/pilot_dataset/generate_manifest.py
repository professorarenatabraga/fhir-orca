# experiment/pilot_dataset/generate_manifest.py
"""
Freezes `PILOT_MANIFEST.json` — EXPERIMENT_PROTOCOL.md §5.7a's freeze list,
applied to the pilot specifically, BEFORE a single real pilot LLM call is
made (roadmap step 7). Every field here is either read from git/the
filesystem/a live capability query, never hand-typed — so re-running this
script is the audit trail: if anything in the frozen inputs drifted, the
diff shows exactly what.

What is NOT pinned here (deliberately, per EXPERIMENT_PROTOCOL.md §12 step 9):
exact dated LLM snapshots. The pilot runs whatever the provider resolves
`gpt-4o-mini`/`gemini-3.6-flash` to right now — each real LLMCallRecord
already captures the resolved snapshot string per call (OpenAI's
response.model, Gemini's response.modelVersion), preserved in evidence.
Exact snapshot pinning is step 9's job, for the FINAL test set, close to
that execution — pinning it now would just mean re-pinning later.

Usage (needs HAPI_BASE/TX_EVAL_BASE/VALIDATOR_CLI_JAR — the same live infra
the pilot run itself needs, queried here only to freeze what they report):
    HAPI_BASE=http://localhost:9099/fhir TX_EVAL_BASE=http://localhost:9299/fhir \
    VALIDATOR_CLI_JAR=$(python3 -m experiment.evaluator.bootstrap_validator) \
    python3 -m experiment.pilot_dataset.generate_manifest
"""
import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import httpx

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))
PILOT_ROOT = Path(__file__).resolve().parent
QUESTIONNAIRE_IDS = ["q1_oral_cancer_risk", "q2_vital_signs", "q3_medication_history"]
REPETITIONS = 5  # EXPERIMENT_PROTOCOL.md §5.7/§8: "Five repetitions per case are
# aggregated ... before any cross-condition comparison" — frozen by the protocol
# itself, not a parameter this script or run_pilot.py may vary.


def _git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(REPO_ROOT), *args], capture_output=True, text=True, check=True).stdout.strip()


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _sha256_tree(root: Path) -> str:
    """Deterministic hash over every case file's (relative path, content)
    under root/{qid}/case-*/, sorted — the pilot dataset's frozen
    identity. Any future edit to a single narrative.txt/ground_truth.json
    changes this, visibly. Deliberately scoped to just the case
    directories — NOT everything under `root` — after finding this
    silently absorbed unrelated files (PILOT_RESULTS_SUMMARY*.json,
    generate_manifest.py/summarize_pilot.py themselves, this manifest's
    own prior versions) into what was supposed to be a pure dataset-drift
    signal, making the hash spuriously change on every re-run for reasons
    that have nothing to do with the 24 cases' actual content."""
    h = hashlib.sha256()
    files = sorted(
        p for qid in QUESTIONNAIRE_IDS for p in (root / qid).glob("case-*/**/*") if p.is_file()
    )
    per_file = {}
    for p in files:
        digest = _sha256_file(p)
        per_file[str(p.relative_to(root))] = digest
        h.update(str(p.relative_to(root)).encode("utf-8"))
        h.update(digest.encode("utf-8"))
    return h.hexdigest(), per_file


def _prompt_source_hash() -> dict:
    """Hash of the actual prompt-generating CODE (narrative_extractor.py's
    build_user_prompt/system prompt, direct_fhir.py's build_user_prompt/
    system prompt) — a per-case prompt is a deterministic function of
    (plan, narrative), so hashing the generating code is what 'freeze the
    prompt' means here; the exact per-case prompt text itself is captured
    verbatim per call anyway (LLMCallRecord.system_prompt/user_prompt in
    evidence/)."""
    files = [
        REPO_ROOT / "experiment/executor/narrative_extractor.py",
        REPO_ROOT / "experiment/executor/direct_fhir.py",
    ]
    return {str(p.relative_to(REPO_ROOT)): _sha256_file(p) for p in files}


def _hapi_software(base_url: str) -> dict:
    resp = httpx.get(f"{base_url}/metadata", timeout=15.0)
    resp.raise_for_status()
    cap = resp.json()
    return {"software": cap.get("software"), "fhirVersion": cap.get("fhirVersion")}


def _docker_image_digest(container_name: str) -> str:
    out = subprocess.run(["docker", "inspect", container_name, "--format", "{{.Image}}"],
                          capture_output=True, text=True, check=True)
    return out.stdout.strip()


def main() -> int:
    hapi_base = os.environ["HAPI_BASE"]
    tx_eval_base = os.environ["TX_EVAL_BASE"]
    validator_jar = Path(os.environ["VALIDATOR_CLI_JAR"])
    validator_release = json.loads((REPO_ROOT / "experiment/evaluator/vendor/VALIDATOR_RELEASE.json").read_text())
    assert validator_release["sha256"] == hashlib.sha256(validator_jar.read_bytes()).hexdigest(), \
        "validator_cli.jar não bate com o sha256 congelado em VALIDATOR_RELEASE.json"

    dataset_hash, per_file_hashes = _sha256_tree(PILOT_ROOT)
    case_counts = {qid: len(list((PILOT_ROOT / qid).glob("case-*"))) for qid in QUESTIONNAIRE_IDS}

    # Latest research-baseline-vN tag, found (never hand-typed) — sorted
    # numerically, not lexically ('v10' would otherwise sort before 'v9').
    # A PREVIOUS version of this script hardcoded both the tag name AND
    # "app_tree_identical_to_tag": True as literals, verified by hand once
    # and never re-checked by the script itself — found and fixed while
    # generating the manifest for the PROTOCOL_AMENDMENT_005 pilot re-run,
    # where app/ genuinely changed since the previous tag and the hardcoded
    # True would have silently kept claiming otherwise.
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
            # ACTUALLY computed via `git diff --stat <tag> HEAD -- app/`
            # above, not asserted.
            "app_tree_identical_to_tag": app_tree_identical,
        },
        "protocol": {
            "document": "EXPERIMENT_PROTOCOL.md",
            "repetitions_per_case_per_condition": REPETITIONS,
        },
        "models": {
            "openai": {"provider": "openai", "requested_model": "gpt-4o-mini"},
            "gemini": {"provider": "gemini", "requested_model": "gemini-3.6-flash"},
        },
        "execution_config": {
            "temperature": 0.0,
            "seed": 1,
            "max_retries": 2,
            "timeout_seconds": 60.0,
            "retry_backoff_base_seconds": 2.0,
            "retry_backoff_max_seconds": 60.0,
            "prompt_version": "pilot-1",
            "requests_per_minute": {"openai": None, "gemini": 15.0},
        },
        "prompt_source_hashes": _prompt_source_hash(),
        "validators": {
            "external_structural_hl7_validator_cli": validator_release,
            "internal_hapi_gate_condition_c": {"base_url_env": "HAPI_BASE", **_hapi_software(hapi_base),
                                                "docker_image_id": _docker_image_digest("cb-hapi")},
            "external_terminology_isolated_instance": {"base_url_env": "TX_EVAL_BASE", **_hapi_software(tx_eval_base),
                                                         "docker_image_id": _docker_image_digest("fhir-tx-eval")},
        },
        "pilot_dataset": {
            "root": "experiment/pilot_dataset",
            "case_counts": case_counts,
            "total_cases": sum(case_counts.values()),
            "aggregate_sha256": dataset_hash,
            "per_file_sha256": per_file_hashes,
        },
    }

    out_path = PILOT_ROOT / "PILOT_MANIFEST.json"
    out_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False, sort_keys=False) + "\n")
    print(f"Manifest congelado em {out_path}")
    print(f"  app_commit: {manifest['baseline']['app_commit_short']} (== {manifest['baseline']['baseline_tag']}: {manifest['baseline']['app_tree_identical_to_tag']})")
    print(f"  pilot_dataset aggregate_sha256: {dataset_hash}")
    print(f"  total_cases: {manifest['pilot_dataset']['total_cases']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
