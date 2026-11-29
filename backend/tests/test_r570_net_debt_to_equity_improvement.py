from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts" / "research_r570_net_debt_to_equity_improvement.py"


def _runner():
    spec = importlib.util.spec_from_file_location("r570_net_debt_improvement", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _financial_frames(periods: list[date], *, announce: str = "2022-04-30"):
    metrics = pl.DataFrame(
        {
            "symbol": ["600000.SH"] * len(periods),
            "period_end": [period.isoformat() for period in periods],
            "announce_date": [announce] * len(periods),
            "bps": [5.0] * len(periods),
            "roe": [10.0] * len(periods),
            "gross_margin": [30.0] * len(periods),
            "net_margin": [10.0] * len(periods),
            "revenue_yoy": [8.0] * len(periods),
            "net_income_yoy": [6.0] * len(periods),
            "debt_to_asset_ratio": [40.0] * len(periods),
        }
    )
    balance = pl.DataFrame(
        {
            "symbol": ["600000.SH"] * len(periods),
            "period_end": [period.isoformat() for period in periods],
            "announce_date": [announce] * len(periods),
            "cash_and_equivalents": [10.0, 12.0, 14.0, 16.0, 20.0][: len(periods)],
            "total_assets": [100.0] * len(periods),
            "total_liabilities": [40.0, 42.0, 44.0, 46.0, 50.0][: len(periods)],
            "total_equity": [60.0, 58.0, 56.0, 54.0, 50.0][: len(periods)],
        }
    )
    return metrics, balance


def _write_financial_root(tmp_path: Path, periods: list[date]) -> Path:
    metrics, balance = _financial_frames(periods)
    root = tmp_path / "financials"
    for table, frame in (("metrics", metrics), ("balance_sheet", balance)):
        path = root / table
        path.mkdir(parents=True)
        frame.write_parquet(path / "part.parquet")
    return tmp_path


def test_r570_declares_frozen_contract() -> None:
    module = _runner()
    assert module.RESEARCH_TYPE == "statistical_screen"
    assert module.RESEARCH_ID == "R570"
    assert module.HORIZONS == (20, 60)
    assert module.EXPECTED_CANDIDATES == ("cf_r570_net_debt_to_equity_improvement_yoy",)
    assert module.CONTROL_IDS == ()


def test_r570_factor_is_registered_in_project_financial_pipeline(tmp_path: Path) -> None:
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
    _write_financial_root(tmp_path, periods)
    assert "net_debt_to_equity_improvement_yoy" in DERIVED_FUNDAMENTAL_FACTOR_NAMES
    snapshot = load_fundamental_snapshot(tmp_path)
    assert snapshot is not None
    row = snapshot.filter(pl.col("period_end") == date(2022, 3, 31)).row(0, named=True)
    assert row["net_debt_to_equity_improvement_yoy"] == pytest.approx(-0.10)
    assert row["_announce_net_debt_to_equity_improvement_yoy"] == date(2022, 4, 30)

    panel = pl.DataFrame(
        {
            "symbol": ["600000.SH", "600000.SH"],
            "date": [date(2022, 4, 30), date(2022, 5, 5)],
        }
    )
    attached = attach_fundamental_factors(
        panel, snapshot, ["net_debt_to_equity_improvement_yoy"]
    )
    assert attached["net_debt_to_equity_improvement_yoy"].to_list() == [
        None,
        pytest.approx(-0.10),
    ]


def test_r570_requires_four_consecutive_quarters(tmp_path: Path) -> None:
    from app.backtest.fundamentals import load_fundamental_snapshot

    periods = [
        date(2021, 3, 31),
        date(2021, 6, 30),
        date(2021, 9, 30),
        date(2021, 12, 31),
        date(2022, 6, 30),
    ]
    _write_financial_root(tmp_path, periods)
    snapshot = load_fundamental_snapshot(tmp_path)
    assert snapshot is not None
    row = snapshot.filter(pl.col("period_end") == date(2022, 6, 30)).row(0, named=True)
    assert row["net_debt_to_equity_improvement_yoy"] is None


def test_r570_rejects_non_positive_equity(tmp_path: Path) -> None:
    from app.backtest.fundamentals import load_fundamental_snapshot

    periods = [
        date(2021, 3, 31),
        date(2021, 6, 30),
        date(2021, 9, 30),
        date(2021, 12, 31),
        date(2022, 3, 31),
    ]
    _write_financial_root(tmp_path, periods)
    balance_path = tmp_path / "financials" / "balance_sheet" / "part.parquet"
    balance = pl.read_parquet(balance_path).with_columns(
        pl.when(pl.col("period_end").cast(pl.Utf8).str.slice(0, 10) == "2021-03-31")
        .then(0.0)
        .otherwise(pl.col("total_equity"))
        .alias("total_equity")
    )
    balance.write_parquet(balance_path)
    snapshot = load_fundamental_snapshot(tmp_path)
    assert snapshot is not None
    row = snapshot.filter(pl.col("period_end") == date(2022, 3, 31)).row(0, named=True)
    assert row["net_debt_to_equity_improvement_yoy"] is None


def test_r570_factor_is_registered_as_stock_only_pit() -> None:
    from app.factors.registry import get_factor

    spec = get_factor("net_debt_to_equity_improvement_yoy")
    assert spec is not None
    assert spec.group == "财务"
    assert spec.pit is True
    assert spec.pit_source == "financial_announce"
    assert spec.asset_types == frozenset({"stock"})


def test_r570_candidate_definition_is_draft_and_sidecar_bound() -> None:
    module = _runner()
    definitions = module.load_candidate_definitions(ROOT)
    assert tuple(definitions) == module.EXPECTED_CANDIDATES
    candidate = definitions["cf_r570_net_debt_to_equity_improvement_yoy"]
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
            "cash_and_equivalents": [10.0, 12.0, 14.0, 16.0, 20.0],
            "total_assets": [100.0] * 5,
            "total_liabilities": [40.0, 42.0, 44.0, 46.0, 50.0],
            "total_equity": [60.0, 58.0, 56.0, 54.0, 50.0],
            "_announce_balance": [
                date(2022, 4, 15),
                date(2021, 8, 31),
                date(2021, 10, 31),
                date(2022, 4, 30),
                date(2022, 3, 1),
            ],
        }
    )


def test_r570_uses_later_announcement_and_strict_t_plus_one() -> None:
    module = _runner()
    frame = module.net_debt_to_equity_improvement(_balance_frame())
    current = frame.filter(pl.col("period_end") == date(2022, 3, 31)).row(0, named=True)
    assert current["net_debt_to_equity_improvement_yoy"] == pytest.approx(-0.10)
    assert current["_announce_net_debt_to_equity_improvement_yoy"] == date(2022, 4, 15)

    daily = pl.DataFrame(
        {
            "symbol": ["A", "A", "A"],
            "date": [date(2022, 4, 14), date(2022, 4, 15), date(2022, 4, 18)],
        }
    )
    joined = module.attach_net_debt_to_equity_improvement(daily, frame)
    assert joined[module.FACTOR_ID].to_list() == [None, None, pytest.approx(-0.10)]


def test_r570_keeps_quarter_gap_and_missing_equity_null() -> None:
    module = _runner()
    gap = _balance_frame().filter(pl.col("period_end") != date(2021, 9, 30))
    gap_result = module.net_debt_to_equity_improvement(gap)
    assert gap_result.filter(
        pl.col("period_end") == date(2022, 3, 31)
    )["net_debt_to_equity_improvement_yoy"].item() is None

    missing = _balance_frame().with_columns(
        pl.when(pl.col("period_end").cast(pl.Utf8).str.slice(0, 10) == "2021-03-31")
        .then(None)
        .otherwise(pl.col("total_equity"))
        .alias("total_equity")
    )
    missing_result = module.net_debt_to_equity_improvement(missing)
    assert missing_result.filter(
        pl.col("period_end") == date(2022, 3, 31)
    )["net_debt_to_equity_improvement_yoy"].item() is None
