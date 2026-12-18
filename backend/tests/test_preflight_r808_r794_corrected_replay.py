from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/preflight_r808_r794_corrected_replay.py"


def mod():
    s = importlib.util.spec_from_file_location("r808", SCRIPT)
    m = importlib.util.module_from_spec(s)
    assert s.loader
    s.loader.exec_module(m)
    return m


def test_payload_binds_all_inputs_and_disables_execution():
    p = mod().payload()
    assert p["research_id"] == "R808"
    assert len(p["input_hashes"]) >= 6
    assert p["parameters"]["source_r794_preregistration_sha256"]
    assert p["gates"]["execution_enabled"] is False
    assert p["gates"]["new_runs"] == 24
    mod().ResearchPreregistration.model_validate(p)


def test_freeze_refuses_existing_target(monkeypatch, tmp_path: Path):
    m = mod()
    target = tmp_path / "r808.json"
    target.write_text("existing", encoding="utf-8")
    monkeypatch.setattr(m, "PREREG", target)
    import pytest

    with pytest.raises(FileExistsError):
        m.freeze()
