"""
Downloads (or verifies an already-present) HL7 FHIR Validator CLI jar into
experiment/evaluator/vendor/, per the pinned release recorded in
vendor/VALIDATOR_RELEASE.json — the jar itself is NOT committed to git
(~190MB; see .gitignore), only this provenance record and this script are.

Never resolves 'latest' — the release tag and expected SHA-256 are read from
the committed JSON record, and a mismatch (corrupt download, tampered file,
or someone manually dropping in a different version) is a hard error, never
a silent "close enough."

Usage:
    python3 -m experiment.evaluator.bootstrap_validator [--force]

    --force   re-download even if a file already exists at the target path
              (still verified against the recorded SHA-256 afterward).

Exit code 0 iff a jar matching the recorded SHA-256 ends up at the target
path. Prints the resolved path on success (usable as
`VALIDATOR_CLI_JAR=$(python3 -m experiment.evaluator.bootstrap_validator)`).
"""
import argparse
import hashlib
import json
import sys
import urllib.request
from pathlib import Path

VENDOR_DIR = Path(__file__).parent / "vendor"
RELEASE_RECORD = VENDOR_DIR / "VALIDATOR_RELEASE.json"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def bootstrap(force: bool = False) -> Path:
    release = json.loads(RELEASE_RECORD.read_text())
    target = VENDOR_DIR / release["artifact"]

    if target.exists() and not force:
        actual = _sha256(target)
        if actual == release["sha256"]:
            print(f"[bootstrap_validator] já presente e verificado: {target}", file=sys.stderr)
            return target
        raise RuntimeError(
            f"'{target}' já existe mas o SHA-256 não bate com o registrado em "
            f"VALIDATOR_RELEASE.json (esperado {release['sha256']}, obtido {actual}) — "
            f"arquivo corrompido/adulterado/versão errada. Rode com --force para rebaixar, "
            f"nunca ignore esta divergência silenciosamente."
        )

    print(f"[bootstrap_validator] baixando {release['download_url']} ...", file=sys.stderr)
    VENDOR_DIR.mkdir(parents=True, exist_ok=True)
    tmp_path = target.with_suffix(target.suffix + ".part")
    urllib.request.urlretrieve(release["download_url"], tmp_path)

    actual = _sha256(tmp_path)
    if actual != release["sha256"]:
        tmp_path.unlink(missing_ok=True)
        raise RuntimeError(
            f"SHA-256 do download não bate com VALIDATOR_RELEASE.json "
            f"(esperado {release['sha256']}, obtido {actual}) — download descartado, NÃO instalado "
            f"como se fosse válido."
        )
    tmp_path.rename(target)
    print(f"[bootstrap_validator] baixado e verificado: {target} (sha256={actual})", file=sys.stderr)
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true", help="re-download mesmo se já existir localmente")
    args = parser.parse_args()

    try:
        path = bootstrap(force=args.force)
    except Exception as e:
        print(f"[bootstrap_validator] ERRO: {e}", file=sys.stderr)
        return 1
    print(str(path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
