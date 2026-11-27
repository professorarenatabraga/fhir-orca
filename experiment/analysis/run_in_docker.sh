#!/usr/bin/env bash
# experiment/analysis/run_in_docker.sh
#
# Runs experiment/analysis/run_analysis.py inside the isolated
# numpy/scipy/pandas/statsmodels image (experiment/analysis/Dockerfile) —
# the host Python never gets any of these installed. Builds the image if
# it doesn't exist yet (tagged fhir-chat-orca-analysis:v1, pinned
# versions in the Dockerfile itself). The repo is bind-mounted at /repo
# (read-write, so --out can save a report file back into the repo tree)
# so the analysis CODE always comes from git, never a stale image layer.
#
# Usage:
#   experiment/analysis/run_in_docker.sh <checkpoint.jsonl> [--out report.json]
#   experiment/analysis/run_in_docker.sh --pytest   # runs the full experiment/analysis test suite instead
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
IMAGE="fhir-chat-orca-analysis:v1"

if ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
  echo "Building $IMAGE (numpy/scipy/pandas/statsmodels/pytest, pinned) ..." >&2
  docker build -t "$IMAGE" -f "$REPO_ROOT/experiment/analysis/Dockerfile" "$REPO_ROOT/experiment/analysis"
fi

if [[ "${1:-}" == "--pytest" ]]; then
  docker run --rm -v "$REPO_ROOT":/repo -w /repo --entrypoint python3 "$IMAGE" -m pytest experiment/analysis -q
else
  docker run --rm -v "$REPO_ROOT":/repo -w /repo --entrypoint python3 "$IMAGE" -m experiment.analysis.run_analysis "$@"
fi
