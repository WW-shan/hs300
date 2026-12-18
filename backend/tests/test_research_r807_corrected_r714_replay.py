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
