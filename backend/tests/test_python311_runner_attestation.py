from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
AUDIT_PATH = ROOT / "scripts/audit_research_contract.py"
ATTESTATION_RELATIVE = (
    "docs/research-audits/2026-12-24-python311-runner-compatibility-attestation.json"
)


def _audit_module():
    spec = importlib.util.spec_from_file_location("python311_runner_attestation_test", AUDIT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _copy_attestation_fixture(tmp_path: Path) -> tuple[object, Path, dict]:
    module = _audit_module()
    attestation = ROOT / ATTESTATION_RELATIVE
    destination = tmp_path / ATTESTATION_RELATIVE
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(attestation, destination)
    shutil.copyfile(
        attestation.with_name(attestation.name + ".sha256"),
        destination.with_name(destination.name + ".sha256"),
    )
    for relative in module._PYTHON311_COMPATIBILITY_PREVIOUS_HASHES:
        source = ROOT / relative
        target = tmp_path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    payload = json.loads(destination.read_text(encoding="utf-8"))
    return module, destination, payload


def _write_attestation(path: Path, payload: dict, *, update_sidecar: bool = True) -> None:
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    if update_sidecar:
        checksum = hashlib.sha256(path.read_bytes()).hexdigest()
        path.with_name(path.name + ".sha256").write_text(
            f"{checksum}  {path.name}\n", encoding="ascii"
        )


def test_python311_attestation_accepts_only_exact_historical_and_current_runner_hashes(
    tmp_path: Path,
) -> None:
    module, _path, _payload = _copy_attestation_fixture(tmp_path)
    bindings = module._load_python311_runner_compatibility_attestation(tmp_path)

    assert set(bindings) == set(module._PYTHON311_COMPATIBILITY_PREVIOUS_HASHES)
    for runner, (previous, current) in bindings.items():
        assert previous == module._PYTHON311_COMPATIBILITY_PREVIOUS_HASHES[runner]
        assert current == module.digest(tmp_path / runner)


@pytest.mark.parametrize(
    ("mutation", "message"),
    [
        ("duplicate_path", "duplicated or invalid"),
        ("unexpected_path", "path unexpected"),
        ("historical_hash", "historical hash invalid"),
        ("current_hash", "current bytes mismatch"),
        ("missing_row", "runner set invalid"),
    ],
)
def test_python311_attestation_rejects_malformed_or_mismatched_rows(
    tmp_path: Path, mutation: str, message: str
) -> None:
    module, path, payload = _copy_attestation_fixture(tmp_path)
    if mutation == "duplicate_path":
        payload["runners"][1]["path"] = payload["runners"][0]["path"]
    elif mutation == "unexpected_path":
        payload["runners"][0]["path"] = "scripts/research_unexpected.py"
    elif mutation == "historical_hash":
        payload["runners"][0]["previous_sha256"] = "0" * 64
    elif mutation == "current_hash":
        payload["runners"][0]["current_sha256"] = "0" * 64
    elif mutation == "missing_row":
        payload["runners"].pop()
    _write_attestation(path, payload)

    with pytest.raises(ValueError, match=message):
        module._load_python311_runner_compatibility_attestation(tmp_path)


def test_python311_attestation_rejects_runner_byte_drift_and_stale_sidecar(
    tmp_path: Path,
) -> None:
    module, path, payload = _copy_attestation_fixture(tmp_path)
    runner = tmp_path / payload["runners"][0]["path"]
    runner.write_bytes(runner.read_bytes() + b"\n# un-attested drift\n")
    with pytest.raises(ValueError, match="current bytes mismatch"):
        module._load_python311_runner_compatibility_attestation(tmp_path)

    _write_attestation(path, payload)
    payload["purpose"] = "tampered without sidecar update"
    _write_attestation(path, payload, update_sidecar=False)
    with pytest.raises(ValueError, match="sidecar invalid"):
        module._load_python311_runner_compatibility_attestation(tmp_path)
