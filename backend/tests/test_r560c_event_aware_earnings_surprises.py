from __future__ import annotations

import importlib.util
import math
from datetime import date, timedelta
from pathlib import Path

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts" / "research_r560c_event_aware_earnings_surprises.py"


def _runner():
    spec = importlib.util.spec_from_file_location("r560c_event_study", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    __import__("sys").modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_r560c_declares_event_study_contract() -> None:
    module = _runner()
    assert module.RESEARCH_TYPE == "statistical_screen"
    assert module.RESEARCH_ID == "R560C"
    assert module.HORIZONS == (20, 60)
    assert module.RESEARCH_PREREGISTRATION.endswith(
        "r560c_event_aware_earnings_surprises_preregistration.json"
    )
    design = module.scientific_design()
    assert design["execution"] == {
        "matching": "announcement_t_plus_one_open_to_horizon_open",
        "cost_multiplier": 2,
        "leverage": "none",
        "max_exposure_pct": 1.0,
    }
    assert design["cost_multipliers"] == [3, 5]
    assert design["cost_policy"] == "2x baseline; 3x stress; 5x warning only"
    assert design["standard_validation"]["gbm"]["status"] == "not_applicable"
    assert design["standard_validation"]["parameter_mc"]["status"] == "not_applicable"


def test_forecast_priority_and_occurrence_are_separate() -> None:
    module = _runner()
    raw = pl.DataFrame(
        {
            "code6": ["000001", "000001", "000001"],
            "report_date": [date(2024, 3, 31)] * 3,
            "announce_date": [date(2024, 4, 20)] * 3,
            "indicator": [
                "归属于上市公司股东的净利润",
                "净利润",
                "扣除非经常性损益后的净利润",
            ],
            "strength": [None, 0.20, 0.90],
        }
    )
    events = module.normalize_forecast_events(raw, ["000001.SZ"])
    assert events.height == 1
    row = events.row(0, named=True)
    assert row["symbol"] == "000001.SZ"
    assert row["event_occurrence"] == 1
    assert row["strength"] is None
    assert row["event_source"] == "forecast"


def test_forecast_principal_indicator_wins_over_exact_net_income() -> None:
    module = _runner()
    raw = pl.DataFrame(
        {
            "code6": ["000001", "000001"],
            "report_date": [date(2024, 3, 31)] * 2,
            "announce_date": [date(2024, 4, 20)] * 2,
            "indicator": ["归属于上市公司股东的净利润", "净利润"],
            "strength": [0.10, 0.50],
        }
    )
    events = module.normalize_forecast_events(raw, ["000001.SZ"])
    assert events["strength"].to_list() == [0.10]


def test_express_strength_fallback_keeps_occurrence_when_missing() -> None:
    module = _runner()
    raw = pl.DataFrame(
        {
            "code6": ["000001", "000001"],
            "report_date": [date(2024, 3, 31)] * 2,
            "announce_date": [date(2024, 4, 20), date(2024, 6, 30)],
            "net_income": [120.0, None],
            "prior_net_income": [100.0, None],
            "net_income_yoy": [None, None],
        }
    )
    events = module.normalize_express_events(raw, ["000001.SZ"]).sort("announce_date")
    assert events.height == 2
    assert events["event_occurrence"].to_list() == [1, 1]
    assert events["strength"][0] == 0.2
    assert events["strength"][1] is None


def test_positive_negative_and_signed_strength_are_distinct() -> None:
    module = _runner()
    frame = pl.DataFrame({"strength": [-0.3, 0.0, 0.2, None]})
    out = module.add_strength_components(frame)
    assert out["positive_event_surprise_60d"].to_list() == [0.0, 0.0, 0.2, None]
    assert out["negative_event_surprise_60d"].to_list() == [-0.3, 0.0, 0.0, None]
    assert out["event_signed_surprise_60d"].to_list() == [-0.3, 0.0, 0.2, None]


def test_event_return_starts_next_trading_day_open() -> None:
    module = _runner()
    dates = [date(2024, 1, 2), date(2024, 1, 3), date(2024, 1, 4), date(2024, 1, 5)]
    series = {"000001.SZ": (dates, [90.0, 100.0, 110.0, 120.0])}
    benchmark = {dates[0]: 0.01, dates[1]: 0.02, dates[2]: 0.03, dates[3]: 0.04}
    row = module.compute_event_car(
        symbol="000001.SZ",
        announce_date=date(2024, 1, 2),
        horizon=2,
        series=series,
        benchmark=benchmark,
        trading_dates=dates,
    )
    assert row["entry_date"] == date(2024, 1, 3)
    assert row["exit_date"] == date(2024, 1, 5)
    assert row["entry_open"] == 100.0
    assert row["exit_open"] == 120.0
    assert abs(row["stock_return"] - 0.2) < 1e-12
    assert abs(row["benchmark_return"] - ((1.02 * 1.03) - 1.0)) < 1e-12


def test_deoverlap_uses_60_trading_sessions() -> None:
    module = _runner()
    dates = [date(2024, 1, 1) + timedelta(days=index) for index in range(90)]
    frame = pl.DataFrame(
        {
            "symbol": ["A", "A", "A"],
            "announce_date": [dates[0], dates[59], dates[60]],
        }
    )
    out, audit = module.deoverlap_events(frame, dates, min_gap=60)
    assert out["announce_date"].to_list() == [dates[0], dates[60]]
    assert audit["before"] == 3
    assert audit["after"] == 2
    assert audit["dropped"] == 1


def test_monthly_ic_requires_at_least_ten_events() -> None:
    module = _runner()
    frame = pl.DataFrame(
        {
            "announce_date": [date(2024, 1, 2)] * 9,
            "strength": [float(value) for value in range(9)],
            "car20": [float(value) for value in range(9)],
        }
    )
    result = module.monthly_event_ic(frame, "strength", "car20", minimum=10)
    assert result.height == 0


def test_matching_excludes_event_contaminated_neighbor() -> None:
    module = _runner()
    event = {
        "symbol": "A",
        "entry_index": 40,
        "industry_l1": "bank",
        "log_float_mv": 10.0,
    }
    candidates = pl.DataFrame(
        {
            "symbol": ["B", "C", "D"],
            "industry_l1": ["bank", "bank", "bank"],
            "log_float_mv": [10.1, 10.2, 11.0],
        }
    )
    selected = module.match_control(
        event,
        candidates,
        {"A": [40], "B": [50], "C": [10], "D": []},
        min_gap=60,
    )
    assert selected == "C"


def test_candidate_gate_does_not_select_on_recent() -> None:
    module = _runner()
    passing = {
        "train": {"mean": 0.03, "p_value": 0.10, "months": 20, "sign_ratio": 0.60},
        "validation": {"mean": 0.02, "p_value": 0.15, "months": 8, "sign_ratio": 0.62},
        "recent": {"mean": -0.50, "p_value": 0.01, "months": 10, "sign_ratio": 0.00},
        "q_value": 0.12,
    }
    gate = module.candidate_gate(passing)
    assert gate["selection_pass"] is True
    assert gate["recent_is_diagnostic_only"] is True


def test_raw_event_percentage_units_are_converted_to_decimal() -> None:
    module = _runner()
    forecast = pl.DataFrame({"strength": [87.15, None]})
    express = pl.DataFrame({"net_income_yoy": [-35.0, None]})
    forecast_decimal, express_decimal = module.convert_raw_event_percentages(forecast, express)
    assert forecast_decimal["strength"].to_list() == [0.8715, None]
    assert express_decimal["net_income_yoy"].to_list() == pytest.approx([-0.35, None])


def test_event_rows_attach_industry_and_float_market_value_on_entry_date() -> None:
    module = _runner()
    dates = [date(2024, 1, 1) + timedelta(days=index) for index in range(25)]
    prices = pl.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": [100.0 + index for index in range(len(dates))],
            "industry_l1": ["bank"] * len(dates),
            "log_float_mv": [9.0 + index / 100 for index in range(len(dates))],
        }
    )
    events = pl.DataFrame(
        {
            "symbol": ["000001.SZ"],
            "report_date": [date(2023, 12, 31)],
            "announce_date": [dates[0]],
            "event_occurrence": [1],
            "strength": [0.2],
            "event_source": ["forecast"],
        }
    )
    out, _ = module.build_event_returns(events, prices)
    row = out.row(0, named=True)
    assert row["industry_l1"] == "bank"
    assert math.isclose(row["log_float_mv"], 9.01)
    assert row["entry_date_20d"] == dates[1]
    assert row["car20"] is not None


def test_occurrence_gate_uses_train_and_validation_not_recent() -> None:
    module = _runner()
    train_dates = [date(2024, 1, 1) + timedelta(days=index) for index in range(120)]
    validation_dates = [date(2025, 1, 1) + timedelta(days=index) for index in range(120)]
    matched = pl.DataFrame(
        {
            "announce_date": train_dates + validation_dates,
            "car60": [0.01, 0.03] * 120,
            "control_car60": [0.0] * 240,
        }
    )
    stats = module.occurrence_period_stats(matched, horizon=60)
    gate = module.occurrence_candidate_gate(stats)
    assert stats["train"]["pairs"] == 120
    assert stats["validation"]["pairs"] == 120
    assert stats["recent"]["pairs"] == 0
    assert gate["selection_pass"] is True
    assert gate["recent_is_diagnostic_only"] is True


def test_attachment_is_serialized_as_parquet_bytes() -> None:
    module = _runner()
    frame = pl.DataFrame({"symbol": ["000001.SZ"], "car60": [0.12]})
    raw = module.serialize_parquet_bytes(frame)
    restored = pl.read_parquet(__import__("io").BytesIO(raw))
    assert restored.equals(frame)


def test_membership_asof_matches_the_event_symbol() -> None:
    module = _runner()
    events = pl.DataFrame(
        {
            "symbol": ["000001.SZ", "000002.SZ"],
            "announce_date": [date(2024, 1, 3), date(2024, 1, 3)],
            "event_occurrence": [1, 1],
        }
    )
    membership = pl.DataFrame(
        {
            "date": [date(2024, 1, 2)],
            "symbol": ["000001.SZ"],
        }
    )
    out = module.membership_asof(events, membership).sort("symbol")
    assert out["symbol"].to_list() == ["000001.SZ", "000002.SZ"]
    assert out["date"].to_list() == [date(2024, 1, 2), None]


def test_candidate_payload_removes_dataframe_internal_columns() -> None:
    module = _runner()
    candidate = {
        "horizons": {
            "60": {
                "train": {"mean": 0.02, "p_value": 0.1, "months": 20, "sign_ratio": 0.6},
                "validation": {"mean": 0.01, "p_value": 0.1, "months": 8, "sign_ratio": 0.6},
                "recent": {"mean": 0.0, "p_value": 0.5, "months": 3, "sign_ratio": 0.5},
                "q_value": 0.1,
                "ic_months": pl.DataFrame({"month": [date(2024, 1, 1)], "ic": [0.1]}),
            }
        }
    }
    module.finalize_candidate_payload(candidate)
    assert "ic_months" not in candidate["horizons"]["60"]
