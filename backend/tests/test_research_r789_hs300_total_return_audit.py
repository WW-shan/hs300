from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r789_hs300_total_return_audit.py"


def _runner() -> Any:
    spec = importlib.util.spec_from_file_location("r789_synthetic", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_adjusted_benchmark_adds_daily_dividend_accrual() -> None:
    runner = _runner()
    out = runner.adjusted_benchmark({"2025-01-02": 0.01}, 0.0252, trading_days=252)
    assert out["2025-01-02"] == pytest.approx(1.01 * (1.0 + 0.0001) - 1.0)


def test_adjusted_benchmark_accepts_daily_yield_mapping() -> None:
    runner = _runner()
    out = runner.adjusted_benchmark({"2025-01-02": 0.0}, {"2025-01-02": 0.0504}, trading_days=252)
    assert out["2025-01-02"] == pytest.approx(0.0002)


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
    assert validated.research_id == "R789"
    assert validated.research_type == "derived_analysis_only"
