from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts" / "research_r569_cash_buffer_improvement.py"

def _runner():
    spec = importlib.util.spec_from_file_location("r569_cash_buffer_improvement", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_r569_declares_frozen_contract() -> None:
    module = _runner()
    assert module.RESEARCH_TYPE == "statistical_screen"
    assert module.RESEARCH_ID == "R569"
    assert module.HORIZONS == (20, 60)
    assert module.EXPECTED_CANDIDATES == ("cf_r569_cash_buffer_improvement_yoy",)
    assert module.CONTROL_IDS == ()


def test_r569_factor_is_registered_in_project_financial_pipeline(tmp_path: Path) -> None:
    from app.backtest.fundamentals import (
        DERIVED_FUNDAMENTAL_FACTOR_NAMES,
        attach_fundamental_factors,
        load_fundamental_snapshot,
    )

    periods = [
        date(2021, 3, 31),
        date(2021, 6, 30),
        date(2021, 9, 30),
        date(2021, 12, 31),
        date(2022, 3, 31),
    ]
    metrics = pl.DataFrame(
        {
            "symbol": ["600000.SH"] * 5,
            "period_end": [period.isoformat() for period in periods],
            "announce_date": ["2022-04-30"] * 5,
            "bps": [5.0] * 5,
            "roe": [10.0] * 5,
            "gross_margin": [30.0] * 5,
            "net_margin": [10.0] * 5,
            "revenue_yoy": [8.0] * 5,
            "net_income_yoy": [6.0] * 5,
            "debt_to_asset_ratio": [40.0] * 5,
        }
    )
    balance = pl.DataFrame(
        {
            "symbol": ["600000.SH"] * 5,
            "period_end": [period.isoformat() for period in periods],
            "announce_date": ["2022-04-30"] * 5,
            "cash_and_equivalents": [10.0, 12.0, 14.0, 16.0, 15.0],
            "total_assets": [100.0] * 5,
            "total_liabilities": [40.0] * 5,
        }
    )
    root = tmp_path / "financials"
    for table, frame in (("metrics", metrics), ("balance_sheet", balance)):
        path = root / table
        path.mkdir(parents=True)
        frame.write_parquet(path / "part.parquet")

    assert "cash_buffer_improvement_yoy" in DERIVED_FUNDAMENTAL_FACTOR_NAMES
    snapshot = load_fundamental_snapshot(tmp_path)
    assert snapshot is not None
    row = snapshot.filter(pl.col("period_end") == date(2022, 3, 31)).row(0, named=True)
    assert row["cash_buffer_improvement_yoy"] == pytest.approx(0.05)
    assert row["_announce_cash_buffer_improvement_yoy"] == date(2022, 4, 30)

    panel = pl.DataFrame(
        {
            "symbol": ["600000.SH", "600000.SH"],
            "date": [date(2022, 4, 30), date(2022, 5, 5)],
        }
    )
    attached = attach_fundamental_factors(
        panel, snapshot, ["cash_buffer_improvement_yoy"]
    )
    assert attached["cash_buffer_improvement_yoy"].to_list() == [
        None,
        pytest.approx(0.05),
    ]


def test_r569_requires_four_consecutive_quarters(tmp_path: Path) -> None:
    from app.backtest.fundamentals import load_fundamental_snapshot

    periods = [
        date(2021, 3, 31),
        date(2021, 6, 30),
        date(2021, 9, 30),
        date(2021, 12, 31),
        date(2022, 6, 30),
    ]
    metrics = pl.DataFrame(
        {
            "symbol": ["600000.SH"] * 5,
            "period_end": [period.isoformat() for period in periods],
            "announce_date": ["2022-08-31"] * 5,
            "bps": [5.0] * 5,
            "roe": [10.0] * 5,
            "gross_margin": [30.0] * 5,
            "net_margin": [10.0] * 5,
            "revenue_yoy": [8.0] * 5,
            "net_income_yoy": [6.0] * 5,
            "debt_to_asset_ratio": [40.0] * 5,
        }
    )
    balance = pl.DataFrame(
        {
            "symbol": ["600000.SH"] * 5,
            "period_end": [period.isoformat() for period in periods],
            "announce_date": ["2022-08-31"] * 5,
            "cash_and_equivalents": [10.0, 12.0, 14.0, 16.0, 20.0],
            "total_assets": [100.0] * 5,
            "total_liabilities": [40.0] * 5,
        }
    )
    root = tmp_path / "financials"
    for table, frame in (("metrics", metrics), ("balance_sheet", balance)):
        path = root / table
        path.mkdir(parents=True)
        frame.write_parquet(path / "part.parquet")

    snapshot = load_fundamental_snapshot(tmp_path)
    assert snapshot is not None
    row = snapshot.filter(pl.col("period_end") == date(2022, 6, 30)).row(0, named=True)
    assert row["cash_buffer_improvement_yoy"] is None


def test_r569_factor_is_registered_as_stock_only_pit() -> None:
    from app.factors.registry import get_factor

    spec = get_factor("cash_buffer_improvement_yoy")
    assert spec is not None
    assert spec.group == "财务"
    assert spec.pit is True
    assert spec.pit_source == "financial_announce"
    assert spec.asset_types == frozenset({"stock"})


def test_r569_candidate_definition_is_draft_and_sidecar_bound() -> None:
    module = _runner()
    definitions = module.load_candidate_definitions(ROOT)
    assert tuple(definitions) == module.EXPECTED_CANDIDATES
    candidate = definitions["cf_r569_cash_buffer_improvement_yoy"]
    assert candidate["kind"] == "single"
    assert candidate["status"] == "draft"
    assert candidate["direction"] == "high"


def _balance_frame() -> pl.DataFrame:
    periods = [
        date(2021, 3, 31),
        date(2021, 6, 30),
        date(2021, 9, 30),
        date(2021, 12, 31),
        date(2022, 3, 31),
    ]
    return pl.DataFrame(
        {
            "symbol": ["A"] * 5,
            "period_end": periods,
            "cash_and_equivalents": [10.0, 12.0, 14.0, 16.0, 15.0],
            "total_assets": [100.0] * 5,
            "_announce_balance": [
                date(2022, 4, 15),
                date(2021, 8, 31),
                date(2021, 10, 31),
                date(2022, 4, 30),
                date(2022, 3, 1),
            ],
        }
    )


def test_r569_uses_later_announcement_and_strict_t_plus_one() -> None:
    module = _runner()
    frame = module.cash_buffer_improvement(_balance_frame())
    current = frame.filter(pl.col("period_end") == date(2022, 3, 31)).row(0, named=True)
    assert current["cash_buffer_improvement_yoy"] == pytest.approx(0.05)
    assert current["_announce_cash_buffer_improvement_yoy"] == date(2022, 4, 15)

    daily = pl.DataFrame(
        {
            "symbol": ["A", "A", "A"],
            "date": [date(2022, 4, 14), date(2022, 4, 15), date(2022, 4, 18)],
        }
    )
    joined = module.attach_cash_buffer_improvement(daily, frame)
    assert joined[module.FACTOR_ID].to_list() == [None, None, pytest.approx(0.05)]


def test_r569_keeps_quarter_gap_and_missing_ratio_null() -> None:
    module = _runner()
    gap = _balance_frame().filter(pl.col("period_end") != date(2021, 9, 30))
    gap_result = module.cash_buffer_improvement(gap)
    assert gap_result.filter(
        pl.col("period_end") == date(2022, 3, 31)
    )["cash_buffer_improvement_yoy"].item() is None

    missing = _balance_frame().with_columns(
        pl.when(pl.col("period_end") == date(2021, 3, 31))
        .then(None)
        .otherwise(pl.col("cash_and_equivalents"))
        .alias("cash_and_equivalents")
    )
    missing_result = module.cash_buffer_improvement(missing)
    assert missing_result.filter(
        pl.col("period_end") == date(2022, 3, 31)
    )["cash_buffer_improvement_yoy"].item() is None


def test_r569_later_quarter_announcement_controls_effective_date() -> None:
    module = _runner()
    frame = _balance_frame().with_columns(
        pl.when(pl.col("period_end") == date(2022, 3, 31))
        .then(pl.lit(date(2022, 5, 1)))
        .otherwise(pl.col("_announce_balance"))
        .alias("_announce_balance")
    )
    current = module.cash_buffer_improvement(frame).filter(
        pl.col("period_end") == date(2022, 3, 31)
    ).row(0, named=True)
    assert current["cash_buffer_improvement_yoy"] == pytest.approx(0.05)
    assert current["_announce_cash_buffer_improvement_yoy"] == date(2022, 5, 1)


def test_r569_correlation_keeps_six_decimals() -> None:
    module = _runner()
    assert module._correlation_to_stable7({"mean_abs": 0.4234567}) == 0.423457
    assert module._correlation_to_stable7({}) is None


def test_r569_requires_positive_industry_size_neutral_ic() -> None:
    module = _runner()
    row = {
        "horizon": 60,
        "coverage": {
            "factor_non_null_ratio": 0.80,
            "valid_dates": 600,
            "minimum_cross_section": 30,
        },
        "train_ic": 0.01,
        "validation_ic": 0.01,
        "recent_ic": 0.01,
        "incremental": {
            "train": {"directional_delta": 0.001, "p_value": 0.10}
        },
        "neutral_ic": {
            "industry_size": {
                "train": {"directional_ic": 0.0},
                "validation": {"directional_ic": 0.01},
            }
        },
        "q_value": 0.10,
        "correlation_to_stable7": 0.20,
    }
    gate = module._horizon_gate(row)
    assert gate["selection_checks"]["industry_size_train_ic_positive"] is False
    assert gate["pass"] is False
