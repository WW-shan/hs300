from __future__ import annotations

import hashlib
import importlib.util
import json
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "audit_research_research_assets.py"


def _module():
    spec = importlib.util.spec_from_file_location("research_asset_audit_contract", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_formal_call_detection_ignores_descriptive_text(tmp_path: Path) -> None:
    path = tmp_path / "derived.py"
    path.write_text(
        'NOTE = "all formal evidence uses run_with_evidence + require_formal_evidence"\n',
        encoding="utf-8",
    )
    assert _module().calls_run_with_evidence(path) is False

    path.write_text(
        "def execute(service, config):\n"
        "    return service.run_with_evidence(config)\n",
        encoding="utf-8",
    )
    assert _module().calls_run_with_evidence(path) is True


def test_tracked_files_exclude_untracked_user_strategies(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    directory = repo / "data" / "strategies" / "custom"
    directory.mkdir(parents=True)
    tracked = directory / "tracked.py"
    untracked = directory / "local_user_file.py"
    tracked.write_text("META = {}\n", encoding="utf-8")
    untracked.write_text("META = {}\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "add", "data/strategies/custom/tracked.py"],
        check=True,
    )

    module = _module()
    files = module.tracked_files(repo, directory, "*.py", recursive=False)

    assert files == [tracked]


def test_r655_pyc_recovery_archive_is_digest_bound_and_preserves_history() -> None:
    archive = ROOT / "docs/research-audits/2026-12-10-r655-pyc-recovery-audit.json"
    sidecar = archive.with_name(archive.name + ".sha256")
    sidecar_parts = sidecar.read_text(encoding="ascii").split()
    assert len(sidecar_parts) == 2
    assert sidecar_parts[0] == hashlib.sha256(archive.read_bytes()).hexdigest()
    assert sidecar_parts[1] == archive.name

    payload = json.loads(archive.read_text(encoding="utf-8"))
    assert payload["status"] == "source_not_recoverable"
    assert payload["source_recovery"]["source_sha256_matches_archive"] is False
    assert payload["source_recovery"]["recovered_source_files_created"] == []
    assert payload["r655i_relation"]["archived_failure_chain_member"] is False

    archived = ROOT / payload["archived_failure_chain"]["archive_path"]
    assert hashlib.sha256(archived.read_bytes()).hexdigest() == payload[
        "archived_failure_chain"
    ]["archive_sha256"]

    rows = payload["pyc_archives"]
    assert [row["round"] for row in rows] == [
        "R655C",
        "R655D",
        "R655E",
        "R655F",
        "R655G",
        "R655H",
        "R655I",
    ]
    for row in rows:
        assert row["source_sha256_recovered"] is None
        assert row["recovered_source_path"] is None
        assert not (ROOT / row["source_path"]).exists()
        assert row["header"]["flags"] == 0
        if row["archived_failure_chain_member"]:
            record = row["archived_failure_record"]
            assert record is not None
            assert record["runner_sha256"] == row["source_sha256_verification"][
                "archive_runner_sha256"
            ]
        else:
            assert row["round"] == "R655I"
            assert row["archived_failure_record"] is None

        pyc = ROOT / row["pyc_path"]
        if not pyc.exists():
            continue
        raw = pyc.read_bytes()
        assert len(raw) == row["pyc_size_bytes"]
        assert hashlib.sha256(raw).hexdigest() == row["pyc_sha256"]
        magic, flags, mtime, source_size = struct.unpack("<4sIII", raw[:16])
        assert magic.hex() == row["header"]["magic_hex"]
        assert flags == row["header"]["flags"]
        assert mtime == row["header"]["source_mtime_epoch"]
        assert source_size == row["header"]["source_size_bytes"]
        assert raw[:16].hex() == row["header"]["header_hex"]
        assert hashlib.sha256(raw[16:]).hexdigest() == row["code_object"][
            "marshal_payload_sha256"
        ]


def test_asset_inventory_does_not_invent_formal_evidence_for_attribution(tmp_path: Path) -> None:
    path = tmp_path / "attribution.py"
    path.write_text(
        'NOTE = "uses run_with_evidence in its input study"\n',
        encoding="utf-8",
    )
    module = _module()
    monkeypatch_target = ROOT / "scripts" / "_test_asset_attribution_fixture.py"
    try:
        monkeypatch_target.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
        assert module.runner_row(monkeypatch_target)["formal_evidence"] is False
    finally:
        monkeypatch_target.unlink(missing_ok=True)
    assert module.calls_run_with_evidence(path) is False
    path.write_text(
        "def execute(service, config):\n"
        "    return service.run_with_evidence(config)\n",
        encoding="utf-8",
    )
    assert module.calls_run_with_evidence(path) is True
