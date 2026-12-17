from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r777_r775_2025_attribution.py"


def _runner() -> Any:
    spec = importlib.util.spec_from_file_location("r777_synthetic", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_window_stats_compounds_aligned_2025_days() -> None:
    runner = _runner()
    candidate = {"2024-12-31": 9.0, "2025-01-02": 0.10, "2025-01-03": -0.10}
    control = {"2025-01-02": 0.02, "2025-01-03": 0.01}
    benchmark = {"2025-01-02": 0.01, "2025-01-03": 0.01, "2026-01-02": 9.0}
    stats = runner._window_stats(candidate, control, benchmark)
    assert stats["observations"] == 2
    assert stats["candidate_return"] == pytest.approx(-0.01)
    assert stats["control_return"] == pytest.approx(0.0302)
    assert stats["hs300_return"] == pytest.approx(0.0201)
    assert stats["candidate_minus_control"] == pytest.approx(-0.0402)


def test_monthly_compounds_within_month_and_skips_empty_months() -> None:
    runner = _runner()
    candidate = {"2025-01-02": 0.10, "2025-01-31": -0.10, "2025-02-03": 0.05}
    control = {"2025-01-02": 0.0, "2025-01-31": 0.0, "2025-02-03": 0.0}
    benchmark = {"2025-01-02": 0.0, "2025-01-31": 0.0, "2025-02-03": 0.0}
    rows = runner._monthly(candidate, control, benchmark)
    assert [row["month"] for row in rows] == ["2025-01", "2025-02"]
    assert rows[0]["candidate_return"] == pytest.approx(-0.01)
    assert rows[0]["observations"] == 2
    assert rows[1]["candidate_return"] == pytest.approx(0.05)


def test_quarterly_compounds_and_labels_quarters() -> None:
    runner = _runner()
    candidate = {"2025-01-02": 0.10, "2025-03-31": -0.10, "2025-04-01": 0.20}
    control = {day: 0.0 for day in candidate}
    benchmark = {day: 0.0 for day in candidate}
    rows = runner._quarterly(candidate, control, benchmark)
    assert [row["quarter"] for row in rows] == ["2025Q1", "2025Q2"]
    assert rows[0]["candidate_return"] == pytest.approx(-0.01)
    assert rows[1]["candidate_return"] == pytest.approx(0.20)


def test_daily_excess_reports_distribution_and_extremes() -> None:
    runner = _runner()
    candidate = {
        "2024-12-31": 0.50,
        "2025-01-02": 0.03,
        "2025-01-03": -0.02,
        "2025-01-06": 0.01,
        "2025-01-07": -0.04,
        "2025-01-08": 0.02,
    }
    benchmark = {day: 0.0 for day in candidate}
    out = runner._daily_excess(candidate, benchmark)
    assert out["observations"] == 5
    assert out["positive_share"] == pytest.approx(0.6)
    assert out["mean"] == pytest.approx(0.0)
    assert out["p05"] == pytest.approx(-0.04)
    assert out["p50"] == pytest.approx(0.01)
    assert out["p95"] == pytest.approx(0.03)
    assert out["worst5"][0] == {"date": "2025-01-07", "excess": -0.04}
    assert out["best5"][0] == {"date": "2025-01-02", "excess": 0.03}


def test_trade_attribution_groups_industry_reason_duration_and_concentration() -> None:
    runner = _runner()
    industries = {"A": "Tech", "B": "Tech", "C": "Finance"}
    trades = [
        {"symbol": "A", "entry_date": "2025-02-01", "exit_date": "2025-03-01", "pnl_pct": 0.10, "pnl_amount": 100.0, "duration": 10, "exit_reason": "signal"},
        {"symbol": "B", "entry_date": "2025-03-01", "exit_date": "2025-04-01", "pnl_pct": 0.05, "pnl_amount": 50.0, "duration": 30, "exit_reason": "max_hold"},
        {"symbol": "C", "entry_date": "2025-04-01", "exit_date": "2025-05-01", "pnl_pct": -0.03, "pnl_amount": -30.0, "duration": 50, "exit_reason": "stop_loss"},
        {"symbol": "D", "entry_date": "2025-05-01", "exit_date": "2025-06-01", "pnl_pct": -0.02, "pnl_amount": -20.0, "duration": 70, "exit_reason": "stop_loss"},
        {"symbol": "E", "entry_date": "2025-12-01", "exit_date": "2026-01-05", "pnl_pct": 0.99, "pnl_amount": 999.0, "duration": 20, "exit_reason": "signal"},
    ]
    out = runner._trade_attribution(trades, industries)
    assert out["trade_count"] == 4
    assert out["total_pnl_amount"] == pytest.approx(100.0)
    assert out["win_count"] == 2
    assert out["loss_count"] == 2
    assert out["win_rate"] == pytest.approx(0.5)
    assert out["entry_2025_exit_later_count"] == 1
    by_industry = {row["name"]: row for row in out["by_industry"]}
    assert by_industry["Tech"]["trade_count"] == 2
    assert by_industry["Tech"]["total_pnl_amount"] == pytest.approx(150.0)
    assert by_industry["Finance"]["total_pnl_amount"] == pytest.approx(-30.0)
    assert by_industry["unknown"]["total_pnl_amount"] == pytest.approx(-20.0)
    by_reason = {row["name"]: row for row in out["by_exit_reason"]}
    assert by_reason["signal"]["total_pnl_amount"] == pytest.approx(100.0)
    assert by_reason["max_hold"]["total_pnl_amount"] == pytest.approx(50.0)
    assert by_reason["stop_loss"]["trade_count"] == 2
    assert [row["name"] for row in out["by_duration_bucket"]] == ["<=20", "21-40", "41-60", ">60"]
    assert out["top5_winners"][0]["symbol"] == "A"
    assert out["top5_losers"][0]["symbol"] == "C"
    assert out["top5_winners_pnl_share"] == pytest.approx(1.0)
    assert out["top5_losers_pnl_share"] == pytest.approx(1.0)


def test_exposure_reconstructs_daily_positions_and_industry_concentration() -> None:
    runner = _runner()
    industries = {"A": "Tech", "B": "Finance", "C": "Tech"}
    trades = [
        {"symbol": "A", "entry_date": "2025-01-01", "exit_date": "2025-01-03", "position_pct": 0.5},
        {"symbol": "B", "entry_date": "2025-01-02", "exit_date": "2025-01-03", "position_pct": 0.0},
        {"symbol": "C", "entry_date": "2025-01-04", "exit_date": "2025-01-05", "position_pct": 1.0},
    ]
    days = [f"2025-01-0{day}" for day in range(1, 6)]
    out = runner._exposure(trades, days, industries)
    assert out["trading_days"] == 5
    assert out["avg_open_positions"] == pytest.approx(0.8)
    assert out["avg_utilization"] == pytest.approx(0.42)
    assert out["min_utilization"] == pytest.approx(0.0)
    assert out["max_utilization"] == pytest.approx(1.0)
    assert out["days_at_full"] == 1
    assert out["days_below_half"] == 2
    assert out["industry_hhi_mean"] == pytest.approx(0.8333333333)
    assert out["top_industry_share_mean"] == pytest.approx(0.8333333333)
    assert out["daily"][1]["open_positions"] == 2
    assert out["daily"][1]["utilization"] == pytest.approx(0.6)


def test_exposure_counts_overlapping_lots_once_per_symbol() -> None:
    runner = _runner()
    industries = {"A": "Tech", "B": "Finance"}
    trades = [
        {"symbol": "A", "entry_date": "2025-01-02", "exit_date": "2025-01-03", "position_pct": 0.2},
        {"symbol": "A", "entry_date": "2025-01-02", "exit_date": "2025-01-03", "position_pct": 0.2},
        {"symbol": "B", "entry_date": "2025-01-02", "exit_date": "2025-01-03", "position_pct": 0.1},
    ]
    out = runner._exposure(trades, ["2025-01-02"], industries)
    assert out["avg_open_positions"] == 2.0
    assert out["max_open_positions"] == 2
    assert out["avg_utilization"] == pytest.approx(0.3)


def test_path_difference_pairs_common_and_only_trades() -> None:
    runner = _runner()
    candidate = [
        {"symbol": "A", "entry_date": "2025-01-01", "exit_date": "2025-02-01", "pnl_pct": 0.10, "pnl_amount": 100.0},
        {"symbol": "B", "entry_date": "2025-01-02", "exit_date": "2025-02-02", "pnl_pct": -0.03, "pnl_amount": -30.0},
        {"symbol": "C", "entry_date": "2025-01-03", "exit_date": "2025-06-01", "pnl_pct": 0.02, "pnl_amount": 20.0},
        {"symbol": "X", "entry_date": "2024-12-01", "exit_date": "2026-01-05", "pnl_pct": 0.99, "pnl_amount": 999.0},
    ]
    control = [
        {"symbol": "A", "entry_date": "2025-01-01", "exit_date": "2025-02-01", "pnl_pct": 0.08, "pnl_amount": 80.0},
        {"symbol": "B", "entry_date": "2025-01-02", "exit_date": "2025-02-02", "pnl_pct": -0.01, "pnl_amount": -10.0},
        {"symbol": "D", "entry_date": "2025-01-04", "exit_date": "2025-03-01", "pnl_pct": 0.05, "pnl_amount": 50.0},
    ]
    out = runner._path_difference(candidate, control)
    assert out["common_count"] == 2
    assert out["candidate_only_count"] == 1
    assert out["control_only_count"] == 1
    assert out["common_candidate_pnl"] == pytest.approx(70.0)
    assert out["common_control_pnl"] == pytest.approx(70.0)
    assert out["candidate_only_pnl_sum"] == pytest.approx(20.0)
    assert out["control_only_pnl_sum"] == pytest.approx(50.0)
    assert out["net_pnl_difference"] == pytest.approx(-30.0)
    assert out["identity_residual"] == pytest.approx(0.0)
    assert out["candidate_only_top5"][0]["symbol"] == "C"
    assert out["control_only_top5"][0]["symbol"] == "D"


def test_drawdown_2025_uses_only_2025_peak_and_in_year_recovery() -> None:
    runner = _runner()
    curve = [
        {"date": "2024-12-31", "value": 2.0},
        {"date": "2025-01-02", "value": 1.10},
        {"date": "2025-01-03", "value": 1.05},
        {"date": "2025-01-10", "value": 0.88},
        {"date": "2025-02-01", "value": 1.12},
        {"date": "2025-03-01", "value": 1.20},
        {"date": "2025-04-01", "value": 1.00},
        {"date": "2025-05-01", "value": 1.25},
    ]
    out = runner._drawdown_2025(curve)
    assert out["peak_date"] == "2025-01-02"
    assert out["trough_date"] == "2025-01-10"
    assert out["recovery_date"] == "2025-02-01"
    assert out["depth"] == pytest.approx(-0.20)
    assert out["trading_days"] == 2
    unrecovered = runner._drawdown_2025(
        [
            {"date": "2025-01-02", "value": 1.0},
            {"date": "2025-01-03", "value": 0.8},
            {"date": "2025-01-04", "value": 0.9},
        ]
    )
    assert unrecovered["recovery_date"] is None
    assert unrecovered["depth"] == pytest.approx(-0.20)


def test_preregistration_payload_validates() -> None:
    from app.factor_research.research_contract import ResearchPreregistration

    runner = _runner()
    payload = runner.preregistration_payload({"standard_validation": runner.STANDARD_VALIDATION})
    validated = ResearchPreregistration.model_validate(payload)
    assert validated.research_id == "R777"
    assert validated.research_type == "derived_analysis_only"
    assert validated.gates["replay_count"] == 2
