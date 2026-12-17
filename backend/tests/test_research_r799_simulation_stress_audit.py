from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r799_simulation_stress_audit.py"


def _runner() -> Any:
    spec = importlib.util.spec_from_file_location("r799_synthetic", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_partial_and_limit_ratios() -> None:
    runner = _runner()
    assert runner._pctl([1.0, 2.0, 3.0, 4.0], 0.5) == pytest.approx(2.0)
    assert runner._pctl([], 0.5) is None
    assert runner._limit_ratio("600000.SH", "浦发银行") == pytest.approx(0.10)
    assert runner._limit_ratio("300015.SZ", "爱尔眼科") == pytest.approx(0.20)
    assert runner._limit_ratio("688981.SH", "中芯国际") == pytest.approx(0.20)
    assert runner._limit_ratio("830799.BJ", "艾融软件") == pytest.approx(0.30)
    assert runner._limit_ratio("600000.SH", "*ST测试") == pytest.approx(0.05)


def test_adv20_uses_trailing_window() -> None:
    runner = _runner()
    days = [f"2024-01-{index:02d}" for index in range(1, 26)]
    amounts = [float(index) for index in range(1, 26)]
    lookup = {"AAA.SZ": (days, amounts)}
    # entry on 2024-01-25 -> last 20 values [6..25] mean = 15.5
    assert runner._adv20(lookup, "AAA.SZ", "2024-01-25") == pytest.approx(15.5)
    assert runner._adv20(lookup, "AAA.SZ", "2024-01-01") == pytest.approx(1.0)
    assert runner._adv20(lookup, "BBB.SZ", "2024-01-25") is None


def test_participation_metrics_scales_with_capital_and_counts_thresholds() -> None:
    runner = _runner()
    days = [f"2024-01-{index:02d}" for index in range(1, 21)]
    lookup = {"AAA.SZ": (days, [100.0] * 20), "BBB.SZ": (days, [1_000.0] * 20)}
    trades = [
        {"symbol": "AAA.SZ", "entry_date": "2024-01-20", "entry_value": 10.0},  # 10%
        {"symbol": "BBB.SZ", "entry_date": "2024-01-20", "entry_value": 100.0},  # 10%
        {"symbol": "CCC.SZ", "entry_date": "2024-01-20", "entry_value": 5.0},  # missing ADV
    ]
    out = runner.participation_metrics(
        trades, lookup, base_capital=100.0, multiples=(1.0, 10.0), thresholds=(0.05, 0.10)
    )
    assert out["trade_count"] == 3
    assert out["adv_available"] == 2
    assert out["adv_missing"] == 1
    assert out["median"] == pytest.approx(0.10)
    assert out["max"] == pytest.approx(0.10)
    assert out["by_capital_multiple"]["1x"]["counts_over"]["5%"] == 2
    assert out["by_capital_multiple"]["1x"]["counts_over"]["10%"] == 0
    assert out["by_capital_multiple"]["10x"]["max"] == pytest.approx(1.0)


def test_limit_metrics_flags_open_at_limit_and_limit_days() -> None:
    runner = _runner()
    kline = {
        ("AAA.SZ", "2024-01-02"): {
            "open": 11.0,
            "close": 11.0,
            "raw_close": 11.0,
            "consecutive_limit_ups": 1,
            "consecutive_limit_downs": 0,
        },
        ("AAA.SZ", "2024-01-03"): {
            "open": 9.9,
            "close": 9.9,
            "raw_close": 9.9,
            "consecutive_limit_ups": 0,
            "consecutive_limit_downs": 1,
        },
    }
    previous = {("AAA.SZ", "2024-01-02"): 10.0, ("AAA.SZ", "2024-01-03"): 11.0}
    names = {"AAA.SZ": "AA公司"}
    trades = [
        {
            "symbol": "AAA.SZ",
            "name": "AA公司",
            "entry_date": "2024-01-02",
            "exit_date": "2024-01-03",
            "blocked_exit_days": 2,
        }
    ]
    out = runner.limit_metrics(trades, kline, previous, names)
    assert out["entry_limit_up_days"] == 1
    assert out["entry_open_at_limit_up"] == 1
    assert out["exit_limit_down_days"] == 1
    assert out["exit_open_at_limit_down"] == 1
    assert out["sum_blocked_exit_days"] == 2


def test_suspension_metrics_counts_missing_days_inside_holding_window() -> None:
    runner = _runner()
    market = ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]
    symbol_dates = {"AAA.SZ": {"2024-01-02", "2024-01-04", "2024-01-05"}}
    trades = [
        {"symbol": "AAA.SZ", "entry_date": "2024-01-02", "exit_date": "2024-01-04"},
        {"symbol": "BBB.SZ", "entry_date": "2024-01-02", "exit_date": "2024-01-03"},
    ]
    out = runner.suspension_metrics(trades, market, symbol_dates)
    assert out["trades_with_missing_bar"] == 2
    assert out["total_missing_symbol_days"] == 3  # AAA: 01-03 (1), BBB: 01-02,01-03 (2)
    assert out["max_missing_days_one_trade"] == 2


def test_turnover_and_concentration_metrics() -> None:
    runner = _runner()
    market = ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]
    trades = [
        {"symbol": "AAA.SZ", "entry_date": "2024-01-02", "exit_date": "2024-01-04", "duration": 2},
        {"symbol": "BBB.SZ", "entry_date": "2024-01-02", "exit_date": "2024-01-04", "duration": 2},
    ]
    turn = runner.turnover_metrics(trades, "2024-01-01", "2025-01-01")
    assert turn["trade_count"] == 2
    assert turn["trades_per_year"] == pytest.approx(2 / (366 / 365.25), rel=1e-6)
    assert turn["avg_holding_days"] == pytest.approx(2.0)

    industry = {
        "AAA.SZ": (["2020-01-01"], ["1"]),
        "BBB.SZ": (["2020-01-01"], ["1"]),
    }
    con = runner.concentration_metrics(trades, market, industry, max_positions=10)
    assert con["avg_positions"] == pytest.approx(2.0)
    assert con["observed_max_single_weight"] == pytest.approx(0.5)
    # both holdings are in the same industry -> HHI = 1.0
    assert con["industry_hhi_avg"] == pytest.approx(1.0)
    assert con["industry_hhi_max"] == pytest.approx(1.0)
