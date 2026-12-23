from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import audit_research_research_assets as assets  # noqa: E402


def test_r670_is_classified_before_generic_runner_detection(tmp_path, monkeypatch):
    monkeypatch.setattr(assets, "ROOT", tmp_path)
    runner = tmp_path / "scripts/research_r670_k7_holding_period.py"
    runner.parent.mkdir()
    runner.write_text("# diagnostic fixture\n")
    row = assets.runner_row(runner)
    assert row["status"] == "diagnostic_custom_simulation"
    assert row["disposition"] == "keep_as_negative_knowledge"
    assert row["formal_evidence"] is True


@pytest.mark.parametrize("case", ["ok", "missing", "missing_sidecar", "drift", "wrong_name", "wrong_digest"])
def test_asset_check_never_publishes_or_repairs(tmp_path, monkeypatch, case):
    output = tmp_path / "inventory/ledger.json"
    checksum = output.with_name(output.name + ".sha256")
    monkeypatch.setattr(assets, "ROOT", tmp_path)
    monkeypatch.setattr(assets, "OUTPUT", output)
    monkeypatch.setattr(assets, "DATA", tmp_path / "data")
    monkeypatch.setattr(assets, "STRATEGY_DIRS", ())
    monkeypatch.setattr(assets, "RESEARCH", tmp_path)
    (tmp_path / "research_conformance_audit_2026-11-23.json").write_text('{"runners": []}')
    if case != "missing":
        assert assets.main([]) == 0
        if case == "missing_sidecar":
            checksum.unlink()
        elif case == "drift":
            output.write_text('{"rows": []}')
            assets.sidecar(output)
        elif case == "wrong_name":
            checksum.write_text(f"{hashlib.sha256(output.read_bytes()).hexdigest()}  other.json\n")
        elif case == "wrong_digest":
            checksum.write_text(f"{'0' * 64}  {output.name}\n")

    def forbid_write(*args, **kwargs):
        pytest.fail("--check must only read files")

    for method in ("write_bytes", "write_text", "mkdir"):
        monkeypatch.setattr(Path, method, forbid_write)
    assert assets.main(["--check"]) == (0 if case == "ok" else 1)
