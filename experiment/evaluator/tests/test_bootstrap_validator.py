"""
Tests bootstrap_validator's checksum-guard logic against a FAKE vendor dir
(never touches the real ~190MB jar or the network) — the actual download
path is exercised manually via `python3 -m experiment.evaluator.bootstrap_validator`,
not by this suite.
"""
import hashlib
import json

import pytest

from experiment.evaluator.bootstrap_validator import bootstrap


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _write_release_record(vendor_dir, sha256: str, artifact: str = "fake_validator.jar"):
    record = {
        "artifact": artifact, "download_url": "https://example.org/fake_validator.jar",
        "sha256": sha256, "release_tag": "0.0.0-test",
    }
    (vendor_dir / "VALIDATOR_RELEASE.json").write_text(json.dumps(record))
    return record


def test_bootstrap_accepts_existing_file_matching_recorded_sha256(tmp_path, monkeypatch):
    content = b"fake jar contents"
    _write_release_record(tmp_path, _sha256_bytes(content))
    (tmp_path / "fake_validator.jar").write_bytes(content)

    import experiment.evaluator.bootstrap_validator as mod
    monkeypatch.setattr(mod, "VENDOR_DIR", tmp_path)
    monkeypatch.setattr(mod, "RELEASE_RECORD", tmp_path / "VALIDATOR_RELEASE.json")

    result = bootstrap(force=False)
    assert result == tmp_path / "fake_validator.jar"


def test_bootstrap_refuses_existing_file_with_wrong_checksum_never_silently_reuses_it(tmp_path, monkeypatch):
    _write_release_record(tmp_path, sha256="0" * 64)  # deliberadamente errado
    (tmp_path / "fake_validator.jar").write_bytes(b"some other content entirely")

    import experiment.evaluator.bootstrap_validator as mod
    monkeypatch.setattr(mod, "VENDOR_DIR", tmp_path)
    monkeypatch.setattr(mod, "RELEASE_RECORD", tmp_path / "VALIDATOR_RELEASE.json")

    with pytest.raises(RuntimeError, match="não bate"):
        bootstrap(force=False)
