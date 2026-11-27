# experiment/analysis/Dockerfile
#
# Isolated Python environment for experiment/analysis/'s §8 mixed-effects
# model — numpy/scipy/statsmodels/pandas, none of which the host
# environment has or can install (no root/apt for python3-venv; a plain
# `pip install --user` is refused as externally-managed). Docker keeps
# this entirely off the host's Python — no --break-system-packages
# anywhere, nothing installed on the host at all. The repository itself
# is NOT baked into the image; it is bind-mounted at run time
# (experiment/analysis/run_in_docker.sh) so the frozen analysis CODE
# always comes from git, never from a stale image layer.
#
# Build once:
#   docker build -t fhir-chat-orca-analysis:v1 -f experiment/analysis/Dockerfile experiment/analysis
FROM python:3.12-slim

# Pinned exact versions (recorded here, not left to "whatever pip
# resolves today" — mirrors EXPERIMENT_FREEZE.md's own discipline for
# every other external tool version pinned in this project).
RUN pip install --no-cache-dir \
    numpy==2.1.3 \
    scipy==1.14.1 \
    pandas==2.2.3 \
    statsmodels==0.14.4 \
    pytest==8.3.4

WORKDIR /repo
ENTRYPOINT ["python3"]
