from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r771_r768_r767_attribution.py"


def _runner() -> Any:
    spec = importlib.util.spec_from_file_location("r771_synthetic", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_delta_reports_improved_drawdown_as_positive() -> None:
    runner = _runner()
    a = {
        "annualized_return": 0.10,
        "annualized_excess": 0.09,
        "max_drawdown": -0.20,
        "sharpe": 1.0,
        "excess_sharpe": 0.9,
        "calmar": 0.5,
        "profit_factor": 2.0,
        "trade_count": 100,
    }
    b = {**a, "annualized_return": 0.12, "max_drawdown": -0.18, "trade_count": 106}
    delta = runner._delta(a, b)
    assert delta["annualized_return_pp"] == 2.0
    assert delta["max_drawdown_pp"] == 2.0
    assert delta["trade_count_delta"] == 6


def test_build_metrics_detects_return_cost_and_drawdown_improvement() -> None:
    runner = _runner()
    metrics = runner.build_metrics()
    assert metrics["consistency"]["full_return_positive_all_costs"] is False
    assert metrics["consistency"]["full_drawdown_improved_all_costs"] is True
    assert metrics["consistency"]["validation_identical"] is True
    assert metrics["deltas"]["full|2x"]["annualized_return_pp"] < 0
    assert metrics["deltas"]["full|2x"]["max_drawdown_pp"] > 0
    assert metrics["deltas"]["validation|2x"]["annualized_return_pp"] == 0.0


def test_preregistration_payload_validates() -> None:
    from app.factor_research.research_contract import ResearchPreregistration

    runner = _runner()
    payload = runner.preregistration_payload(runner.build_metrics())
    ResearchPreregistration.model_validate(payload)
