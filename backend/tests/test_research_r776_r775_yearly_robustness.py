from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r776_r775_yearly_robustness.py"


def _runner() -> Any:
    spec = importlib.util.spec_from_file_location("r776_synthetic", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_yearly_compounds_by_calendar_year() -> None:
    runner = _runner()
    returns = {"2023-01-03": 0.10, "2023-12-29": -0.10, "2024-01-02": 0.20}
    benchmark = {"2023-01-03": 0.05, "2023-12-29": 0.05, "2024-01-02": 0.10}
    rows = runner._yearly(returns, benchmark)
    assert rows[0]["year"] == "2023"
    assert rows[0]["strategy_return"] == -0.01
    assert rows[0]["hs300_return"] == 0.1025
    assert rows[0]["strategy_minus_hs300"] < 0


def test_rolling_excess_reports_positive_share() -> None:
    runner = _runner()
    returns = {f"2024-01-{i:02d}": 0.001 for i in range(1, 5)}
    benchmark = {f"2024-01-{i:02d}": 0.0 for i in range(1, 5)}
    out = runner._rolling(returns, benchmark, 2)
    assert out["observations"] == 3
    assert out["positive_share"] == 1.0


def test_drawdown_episode_detects_peak_and_trough() -> None:
    runner = _runner()
    curve = [
        {"date": "2024-01-01", "value": 1.0},
        {"date": "2024-01-02", "value": 0.9},
        {"date": "2024-01-03", "value": 0.8},
        {"date": "2024-01-04", "value": 1.1},
    ]
    rows = runner._drawdown_episodes(curve)
    assert rows[0]["peak_date"] == "2024-01-01"
    assert rows[0]["trough_date"] == "2024-01-03"
    assert rows[0]["recovery_date"] == "2024-01-04"
    assert rows[0]["depth"] < -0.19
