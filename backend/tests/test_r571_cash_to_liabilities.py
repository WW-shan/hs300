from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts" / "research_r571_cash_to_liabilities.py"


def _runner():
    spec = importlib.util.spec_from_file_location("r571_cash_to_liabilities", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_r571_declares_frozen_contract() -> None:
    module = _runner()
    assert module.RESEARCH_TYPE == "statistical_screen"
    assert module.RESEARCH_ID == "R571"
    assert module.HORIZONS == (20, 60)
    assert module.EXPECTED_CANDIDATES == ("cf_r571_cash_to_liabilities",)
    assert module.CONTROL_IDS == ()


def _financial_frames(*, total_liabilities: list[float] | None = None) -> tuple[pl.DataFrame, pl.DataFrame]:
    periods = [
        date(2021, 3, 31),
        date(2022, 3, 31),
    ]
    liabilities = total_liabilities or [100.0, 125.0]
    metrics = pl.DataFrame(
        {
            "symbol": ["600000.SH"] * 2,
            "period_end": [period.isoformat() for period in periods],
            "announce_date": ["2022-04-30"] * 2,
            "bps": [5.0] * 2,
            "roe": [10.0] * 2,
            "gross_margin": [30.0] * 2,
            "net_margin": [10.0] * 2,
            "revenue_yoy": [8.0] * 2,
            "net_income_yoy": [6.0] * 2,
            "debt_to_asset_ratio": [40.0] * 2,
        }
    )
    balance = pl.DataFrame(
        {
            "symbol": ["600000.SH"] * 2,
            "period_end": [period.isoformat() for period in periods],
            "announce_date": ["2022-04-30"] * 2,
            "cash_and_equivalents": [25.0, 30.0],
            "total_assets": [100.0, 110.0],
            "total_liabilities": liabilities,
        }
    )
    return metrics, balance


def _write_financial_root(tmp_path: Path, *, total_liabilities: list[float] | None = None) -> Path:
    metrics, balance = _financial_frames(total_liabilities=total_liabilities)
    root = tmp_path / "financials"
    for table, frame in (("metrics", metrics), ("balance_sheet", balance)):
        path = root / table
        path.mkdir(parents=True)
        frame.write_parquet(path / "part.parquet")
    return tmp_path


def test_r571_factor_is_registered_in_project_financial_pipeline(tmp_path: Path) -> None:
    from app.backtest.fundamentals import (
        DERIVED_FUNDAMENTAL_FACTOR_NAMES,
        attach_fundamental_factors,
        load_fundamental_snapshot,
    )

    _write_financial_root(tmp_path)
    assert "cash_to_liabilities_latest" in DERIVED_FUNDAMENTAL_FACTOR_NAMES
    snapshot = load_fundamental_snapshot(tmp_path)
    assert snapshot is not None
    row = snapshot.filter(pl.col("period_end") == date(2022, 3, 31)).row(0, named=True)
    assert row["cash_to_liabilities_latest"] == pytest.approx(0.24)
    assert row["_announce_cash_to_liabilities_latest"] == date(2022, 4, 30)

    panel = pl.DataFrame(
        {
            "symbol": ["600000.SH", "600000.SH", "600000.SH"],
            "date": [date(2022, 4, 29), date(2022, 4, 30), date(2022, 5, 5)],
        }
    )
    attached = attach_fundamental_factors(
        panel, snapshot, ["cash_to_liabilities_latest"]
    )
    # The 2021 report is already effective and can be forward-filled; the new
    # 2022 report becomes usable only after its 2022-04-30 announcement.
    assert attached["cash_to_liabilities_latest"].to_list() == [
        pytest.approx(0.25),
        pytest.approx(0.25),
        pytest.approx(0.24),
    ]


def test_r571_non_positive_liabilities_are_null(tmp_path: Path) -> None:
    from app.backtest.fundamentals import load_fundamental_snapshot

    _write_financial_root(tmp_path, total_liabilities=[0.0, -5.0])
    snapshot = load_fundamental_snapshot(tmp_path)
    assert snapshot is not None
    values = snapshot["cash_to_liabilities_latest"].to_list()
    assert values == [None, None]


def test_r571_missing_cash_or_liabilities_stay_null(tmp_path: Path) -> None:
    from app.backtest.fundamentals import load_fundamental_snapshot

    _write_financial_root(tmp_path)
    balance_path = tmp_path / "financials" / "balance_sheet" / "part.parquet"
    balance = pl.read_parquet(balance_path).with_columns(
        pl.when(pl.col("period_end").cast(pl.Utf8).str.slice(0, 10) == "2021-03-31")
        .then(None)
        .otherwise(pl.col("cash_and_equivalents"))
        .alias("cash_and_equivalents"),
        pl.when(pl.col("period_end").cast(pl.Utf8).str.slice(0, 10) == "2022-03-31")
        .then(None)
        .otherwise(pl.col("total_liabilities"))
        .alias("total_liabilities"),
    )
    balance.write_parquet(balance_path)
    snapshot = load_fundamental_snapshot(tmp_path)
    assert snapshot is not None
    assert snapshot["cash_to_liabilities_latest"].to_list() == [None, None]


def test_r571_factor_is_registered_as_stock_only_pit() -> None:
    from app.factors.registry import get_factor

    spec = get_factor("cash_to_liabilities_latest")
    assert spec is not None
    assert spec.group == "财务"
    assert spec.pit is True
    assert spec.pit_source == "financial_announce"
    assert spec.asset_types == frozenset({"stock"})


def test_r571_candidate_definition_is_draft_and_sidecar_bound() -> None:
    module = _runner()
    definitions = module.load_candidate_definitions(ROOT)
    assert tuple(definitions) == module.EXPECTED_CANDIDATES
    candidate = definitions["cf_r571_cash_to_liabilities"]
    assert candidate["kind"] == "single"
    assert candidate["status"] == "draft"
    assert candidate["direction"] == "high"
    assert candidate["members"] == {"cash_to_liabilities_latest": 1.0}


def _balance_frame() -> pl.DataFrame:
    return pl.DataFrame(
        {
            "symbol": ["A", "A"],
            "period_end": [date(2021, 3, 31), date(2022, 3, 31)],
            "cash_and_equivalents": [25.0, 30.0],
            "total_liabilities": [100.0, 125.0],
            "_announce_balance": [date(2022, 4, 15), date(2022, 4, 15)],
        }
    )


def test_r571_uses_strict_t_plus_one_attachment() -> None:
    module = _runner()
    frame = module.cash_to_liabilities(_balance_frame())
    current = frame.filter(pl.col("period_end") == date(2022, 3, 31)).row(0, named=True)
    assert current["cash_to_liabilities_latest"] == pytest.approx(0.24)
    assert current["_announce_cash_to_liabilities_latest"] == date(2022, 4, 15)

    daily = pl.DataFrame(
        {
            "symbol": ["A", "A", "A"],
            "date": [date(2022, 4, 14), date(2022, 4, 15), date(2022, 4, 18)],
        }
    )
    joined = module.attach_cash_to_liabilities(daily, frame)
    assert joined[module.FACTOR_ID].to_list() == [None, None, pytest.approx(0.24)]


def test_r571_requires_positive_industry_size_neutral_ic() -> None:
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
        "incremental": {"train": {"directional_delta": 0.001, "p_value": 0.10}},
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


def test_r571_uses_usable_dates_not_single_warmup_day() -> None:
    module = _runner()
    row = {
        "horizon": 60,
        "coverage": {
            "factor_non_null_ratio": 0.95,
            "valid_dates": 600,
            "valid_dates_ge_30": 550,
            "minimum_cross_section": 1,
            "median_cross_section": 230.0,
        },
        "train_ic": 0.01,
        "validation_ic": 0.01,
        "recent_ic": 0.01,
        "incremental": {"train": {"directional_delta": 0.001, "p_value": 0.10}},
        "neutral_ic": {
            "industry_size": {
                "train": {"directional_ic": 0.01},
                "validation": {"directional_ic": 0.01},
            }
        },
        "q_value": 0.10,
        "correlation_to_stable7": 0.20,
    }
    gate = module._horizon_gate(row)
    checks = gate["selection_checks"]
    assert checks["usable_cross_section_dates_ge_500"] is True
    assert checks["median_cross_section_ge_30"] is True
    assert "minimum_cross_section_ge_30" not in checks
