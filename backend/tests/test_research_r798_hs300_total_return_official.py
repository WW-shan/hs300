from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r798_hs300_total_return_official.py"


def _runner() -> Any:
    spec = importlib.util.spec_from_file_location("r798_synthetic", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_official_returns_uses_base_close_and_skips_extra_calendar_dates() -> None:
    runner = _runner()
    price = {"2025-01-03": 0.01, "2025-01-06": -0.02}
    closes = {
        "2024-12-31": 100.0,
        "2025-01-02": 110.0,
        "2025-01-03": 111.0,
        "2025-01-06": 108.78,
    }
    out = runner.official_returns(price, closes, first_date="2025-01-02")
    assert sorted(out) == ["2025-01-03", "2025-01-06"]
    assert out["2025-01-03"] == pytest.approx(111.0 / 110.0 - 1.0)
    assert out["2025-01-06"] == pytest.approx(108.78 / 111.0 - 1.0)


def test_official_returns_fails_when_replay_date_missing() -> None:
    runner = _runner()
    price = {"2025-01-03": 0.01}
    with pytest.raises(ValueError, match="official index missing"):
        runner.official_returns(price, {"2025-01-02": 100.0}, "2025-01-02")


def test_official_returns_fails_on_nonpositive_close() -> None:
    runner = _runner()
    price = {"2025-01-03": 0.01}
    with pytest.raises(ValueError, match="positive"):
        runner.official_returns(price, {"2025-01-02": 100.0, "2025-01-03": 0.0}, "2025-01-02")


def test_excess_delta_pp_converts_percent_to_percentage_points() -> None:
    runner = _runner()
    assert runner.excess_delta_pp(0.20, 0.19) == pytest.approx(1.0)
    assert runner.excess_delta_pp(0.174, 0.188) == pytest.approx(-1.4)


def test_preregistration_payload_validates() -> None:
    from app.factor_research.research_contract import ResearchPreregistration

    runner = _runner()
    metrics = {
        "standard_validation": {
            "suite_version": "v1",
            "schema_version": 1,
            "status": "not_applicable",
            "reason": "audit",
            "artifacts": [],
            "gbm": {"required": False, "status": "not_applicable", "reason": "none"},
            "parameter_mc": {"required": False, "status": "not_applicable", "reason": "none"},
        }
    }
    payload = runner.preregistration_payload(metrics)
    validated = ResearchPreregistration.model_validate(payload)
    assert validated.research_id == "R798"
    assert validated.research_type == "derived_analysis_only"
