from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts" / "research_r572_roa_ttm.py"


def _runner():
    spec = importlib.util.spec_from_file_location("r572_roa_ttm", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_r572_declares_frozen_contract() -> None:
    module = _runner()
    assert module.RESEARCH_TYPE == "statistical_screen"
    assert module.RESEARCH_ID == "R572"
    assert module.HORIZONS == (20, 60)
    assert module.EXPECTED_CANDIDATES == ("cf_r572_roa_ttm",)
    assert module.CONTROL_IDS == ()


def _financial_frames(
    *,
    total_assets: list[float] | None = None,
    drop_period: date | None = None,
) -> tuple[pl.DataFrame, pl.DataFrame]:
    periods = [
        date(2021, 3, 31),
        date(2021, 6, 30),
        date(2021, 9, 30),
        date(2021, 12, 31),
        date(2022, 3, 31),
    ]
    if drop_period is not None:
        periods = [period for period in periods if period != drop_period]
    net_income = [10.0, 20.0, 30.0, 40.0, 50.0][: len(periods)]
    revenue = [100.0, 200.0, 300.0, 400.0, 500.0][: len(periods)]
    assets = total_assets or [400.0] * len(periods)
    metrics = pl.DataFrame(
        {
            "symbol": ["600000.SH"] * len(periods),
            "period_end": [period.isoformat() for period in periods],
            "announce_date": ["2022-04-30"] * len(periods),
            "revenue": revenue,
            "net_income": net_income,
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
            "announce_date": ["2022-04-30"] * len(periods),
            "cash_and_equivalents": [20.0] * len(periods),
            "total_assets": assets,
            "total_liabilities": [100.0] * len(periods),
            "total_equity": [300.0] * len(periods),
        }
    )
    return metrics, balance


def _write_financial_root(
    tmp_path: Path,
    *,
    total_assets: list[float] | None = None,
    drop_period: date | None = None,
) -> Path:
    metrics, balance = _financial_frames(total_assets=total_assets, drop_period=drop_period)
    root = tmp_path / "financials"
    for table, frame in (("metrics", metrics), ("balance_sheet", balance)):
        path = root / table
        path.mkdir(parents=True, exist_ok=True)
        frame.write_parquet(path / "part.parquet")
    return tmp_path


def test_r572_factor_is_registered_in_project_financial_pipeline(tmp_path: Path) -> None:
    from app.backtest.fundamentals import (
        DERIVED_FUNDAMENTAL_FACTOR_NAMES,
        attach_fundamental_factors,
        load_fundamental_snapshot,
    )

    _write_financial_root(tmp_path)
    assert "roa_ttm" in DERIVED_FUNDAMENTAL_FACTOR_NAMES
    snapshot = load_fundamental_snapshot(tmp_path)
    assert snapshot is not None
    row = snapshot.filter(pl.col("period_end") == date(2022, 3, 31)).row(0, named=True)
    assert row["roa_ttm"] == pytest.approx(0.20)
    assert row["_announce_roa_ttm"] == date(2022, 4, 30)

    panel = pl.DataFrame(
        {
            "symbol": ["600000.SH", "600000.SH", "600000.SH"],
            "date": [date(2022, 4, 29), date(2022, 4, 30), date(2022, 5, 5)],
        }
    )
    attached = attach_fundamental_factors(panel, snapshot, ["roa_ttm"])
    assert attached["roa_ttm"].to_list() == [
        None,
        None,
        pytest.approx(0.20),
    ]


def test_r572_requires_four_consecutive_quarters(tmp_path: Path) -> None:
    from app.backtest.fundamentals import load_fundamental_snapshot

    _write_financial_root(tmp_path, drop_period=date(2021, 9, 30))
    snapshot = load_fundamental_snapshot(tmp_path)
    assert snapshot is not None
    row = snapshot.filter(pl.col("period_end") == date(2022, 3, 31)).row(0, named=True)
    assert row["roa_ttm"] is None


def test_r572_non_positive_or_missing_assets_are_null(tmp_path: Path) -> None:
    from app.backtest.fundamentals import load_fundamental_snapshot

    _write_financial_root(tmp_path, total_assets=[400.0, 400.0, 400.0, 400.0, 0.0])
    snapshot = load_fundamental_snapshot(tmp_path)
    assert snapshot is not None
    assert snapshot.filter(pl.col("period_end") == date(2022, 3, 31))["roa_ttm"].item() is None

    _write_financial_root(tmp_path, total_assets=[400.0, 400.0, 400.0, 400.0, -1.0])
    snapshot = load_fundamental_snapshot(tmp_path)
    assert snapshot is not None
    assert snapshot.filter(pl.col("period_end") == date(2022, 3, 31))["roa_ttm"].item() is None


def test_r572_factor_is_registered_as_stock_only_pit() -> None:
    from app.factors.registry import get_factor

    spec = get_factor("roa_ttm")
    assert spec is not None
    assert spec.group == "财务"
    assert spec.pit is True
    assert spec.pit_source == "financial_announce"
    assert spec.asset_types == frozenset({"stock"})


def test_r572_candidate_definition_is_draft_and_sidecar_bound() -> None:
    module = _runner()
    definitions = module.load_candidate_definitions(ROOT)
    assert tuple(definitions) == module.EXPECTED_CANDIDATES
    candidate = definitions["cf_r572_roa_ttm"]
    assert candidate["kind"] == "single"
    assert candidate["status"] == "draft"
    assert candidate["direction"] == "high"
    assert candidate["members"] == {"roa_ttm": 1.0}


def test_r572_uses_strict_t_plus_one_attachment() -> None:
    module = _runner()
    frame = pl.DataFrame(
        {
            "symbol": ["A"],
            "period_end": [date(2022, 3, 31)],
            "roa_ttm": [0.20],
            "_announce_roa_ttm": [date(2022, 4, 15)],
        }
    )
    prepared = module.roa_ttm(frame)
    assert prepared["roa_ttm"].to_list() == [pytest.approx(0.20)]

    daily = pl.DataFrame(
        {
            "symbol": ["A", "A", "A"],
            "date": [date(2022, 4, 14), date(2022, 4, 15), date(2022, 4, 18)],
        }
    )
    joined = module.attach_roa_ttm(daily, prepared)
    assert joined[module.FACTOR_ID].to_list() == [None, None, pytest.approx(0.20)]


def test_r572_uses_usable_dates_not_single_warmup_day() -> None:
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
