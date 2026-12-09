from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
RUNNER = ROOT / "scripts" / "research_r651_ep_risk_reward_library.py"


def _runner():
    spec = importlib.util.spec_from_file_location("research_r651_ep_risk_reward_library", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_performance_profile_reports_risk_reward_from_curve_and_trades() -> None:
    module = _runner()
    curve = [
        {"date": "2025-01-02", "value": 1.0},
        {"date": "2025-01-03", "value": 1.1},
        {"date": "2025-01-06", "value": 1.05},
        {"date": "2025-01-07", "value": 1.15},
        {"date": "2025-01-08", "value": 1.2},
    ]
    index_returns = {
        "2025-01-03": 0.01,
        "2025-01-06": -0.01,
        "2025-01-07": 0.02,
        "2025-01-08": 0.01,
    }
    trades = [
        {"pnl_amount": 100.0},
        {"pnl_amount": -50.0},
        {"pnl_amount": 200.0},
        {"pnl_amount": -100.0},
    ]
    result = module._performance_profile(
        curve,
        trades,
        index_returns,
        start=date(2025, 1, 2),
        end=date(2025, 1, 8),
    )
    assert result["observations"] == 4
    assert abs(result["total_return"] - 0.2) < 1e-12
    assert abs(result["max_drawdown"] - (1.05 / 1.1 - 1.0)) < 1e-9
    assert result["avg_win_loss_ratio"] == 2.0
    assert result["profit_factor"] == 2.0
    assert result["win_rate"] == 0.5
    assert result["worst_day"]["date"] == "2025-01-06"


def test_monthly_diagnostics_are_descriptive_not_a_gate() -> None:
    module = _runner()
    curve = [
        {"date": "2025-01-30", "value": 1.0},
        {"date": "2025-01-31", "value": 1.1},
        {"date": "2025-02-03", "value": 1.05},
        {"date": "2025-02-04", "value": 1.15},
    ]
    index_returns = {
        "2025-01-31": 0.01,
        "2025-02-03": -0.01,
        "2025-02-04": 0.02,
    }
    result = module._monthly_diagnostics(
        curve,
        index_returns,
        start=date(2025, 1, 30),
        end=date(2025, 2, 4),
    )
    assert result["months"] == 2
    assert result["positive_excess_months"] >= 1
    assert result["diagnostic_only"] is True
    assert result["top2_positive_share"] is not None


def test_relative_profile_uses_candidate_minus_static13() -> None:
    module = _runner()
    baseline = {
        "annualized_return": 0.1,
        "annualized_excess": 0.05,
        "excess_sharpe": 0.4,
        "calmar": 0.5,
        "avg_win_loss_ratio": 1.2,
        "max_drawdown": -0.2,
    }
    candidate = {
        "annualized_return": 0.16,
        "annualized_excess": 0.1,
        "excess_sharpe": 0.6,
        "calmar": 0.8,
        "avg_win_loss_ratio": 1.5,
        "max_drawdown": -0.2,
    }
    result = module._relative_to_baseline(candidate, baseline)
    assert result["annualized_return"] == 0.06
    assert result["annualized_excess"] == 0.05
    assert result["excess_sharpe"] == 0.2
    assert result["max_drawdown"] == 0.0
