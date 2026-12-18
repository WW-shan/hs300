from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/research_r807_corrected_r714_replay.py"


def mod():
    s = importlib.util.spec_from_file_location("r807", SCRIPT)
    assert s and s.loader
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


def test_design_binding_is_schema_valid_and_disabled():
    m = mod()
    p = m.payload()
    m.r714.r710.prior.ResearchPreregistration.model_validate(p)
    assert p["research_id"] == "R807"
    assert p["gates"]["execution_enabled"] is False
    assert p["parameters"]["source_r714_preregistration_sha256"] == m.sha256(m.OLD)


def test_design_check_reports_no_execution():
    out = mod().design_check()
    assert out["schema_valid"] is True
    assert out["execution_enabled"] is False
    assert out["planned_runs"] == 60


def test_freeze_uses_explicit_target(monkeypatch, tmp_path: Path):
    m = mod()
    target = tmp_path / "r807.json"
    calls = {}

    def write(path, raw):
        calls["path"] = path
        calls["raw"] = raw

    monkeypatch.setattr(m, "PREREG", target)
    monkeypatch.setattr(m.r714.r710.source.engine, "_write_immutable", write)
    m.freeze()
    assert calls["path"] == target
    assert b'"execution_enabled": false' in calls["raw"]
