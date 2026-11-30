from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts" / "research_r574_operating_margin_ttm.py"


def _runner():
    spec = importlib.util.spec_from_file_location("r574_operating_margin_ttm", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_r574_declares_frozen_contract() -> None:
    module = _runner()
    assert module.RESEARCH_TYPE == "statistical_screen"
    assert module.RESEARCH_ID == "R574"
    assert module.HORIZONS == (20, 60)
    assert module.EXPECTED_CANDIDATES == ("cf_r574_operating_margin_ttm",)
    assert module.CONTROL_IDS == ()


def _frames(*, drop_period: date | None = None, zero_revenue: bool = False) -> tuple[pl.DataFrame, pl.DataFrame]:
    periods = [
        date(2021, 3, 31),
        date(2021, 6, 30),
        date(2021, 9, 30),
        date(2021, 12, 31),
        date(2022, 3, 31),
    ]
    if drop_period is not None:
        periods = [period for period in periods if period != drop_period]
    n = len(periods)
    revenue = [0.0] * n if zero_revenue else [100.0, 200.0, 300.0, 400.0, 100.0][:n]
    operating_profit = [10.0, 20.0, 30.0, 40.0, 10.0][:n]
    metrics = pl.DataFrame(
        {
            "symbol": ["600000.SH"] * n,
            "period_end": [period.isoformat() for period in periods],
            "announce_date": ["2022-04-30"] * n,
            "bps": [5.0] * n,
            "roe": [10.0] * n,
            "gross_margin": [30.0] * n,
            "net_margin": [10.0] * n,
            "revenue_yoy": [8.0] * n,
            "net_income_yoy": [6.0] * n,
            "debt_to_asset_ratio": [40.0] * n,
        }
    )
    income = pl.DataFrame(
        {
            "symbol": ["600000.SH"] * n,
            "period_end": [period.isoformat() for period in periods],
            "announce_date": ["2022-04-30"] * n,
            "revenue": revenue,
            "operating_profit": operating_profit,
            "total_profit": operating_profit,
            "operating_costs": [50.0] * n,
        }
    )
    return metrics, income


def _write_financial_root(
    tmp_path: Path,
    *,
    drop_period: date | None = None,
    zero_revenue: bool = False,
) -> Path:
    metrics, income = _frames(drop_period=drop_period, zero_revenue=zero_revenue)
    root = tmp_path / "financials"
    for table, frame in (("metrics", metrics), ("income", income)):
        path = root / table
        path.mkdir(parents=True, exist_ok=True)
        frame.write_parquet(path / "part.parquet")
    return tmp_path


def test_r574_factor_is_registered_in_project_financial_pipeline(tmp_path: Path) -> None:
    from app.backtest.fundamentals import (
        DERIVED_FUNDAMENTAL_FACTOR_NAMES,
        attach_fundamental_factors,
        load_fundamental_snapshot,
    )

    _write_financial_root(tmp_path)
    assert "operating_margin_ttm" in DERIVED_FUNDAMENTAL_FACTOR_NAMES
    snapshot = load_fundamental_snapshot(tmp_path)
    assert snapshot is not None
    row = snapshot.filter(pl.col("period_end") == date(2022, 3, 31)).row(0, named=True)
    assert row["operating_margin_ttm"] == pytest.approx(0.10)
    assert row["_announce_operating_margin_ttm"] == date(2022, 4, 30)

    panel = pl.DataFrame(
        {
            "symbol": ["600000.SH", "600000.SH", "600000.SH"],
            "date": [date(2022, 4, 29), date(2022, 4, 30), date(2022, 5, 5)],
        }
    )
    attached = attach_fundamental_factors(panel, snapshot, ["operating_margin_ttm"])
    assert attached["operating_margin_ttm"].to_list() == [
        None,
        None,
        pytest.approx(0.10),
    ]


def test_r574_requires_four_consecutive_quarters(tmp_path: Path) -> None:
    from app.backtest.fundamentals import load_fundamental_snapshot

    _write_financial_root(tmp_path, drop_period=date(2021, 9, 30))
    snapshot = load_fundamental_snapshot(tmp_path)
    assert snapshot is not None
    row = snapshot.filter(pl.col("period_end") == date(2022, 3, 31)).row(0, named=True)
    assert row["operating_margin_ttm"] is None


def test_r574_non_positive_revenue_is_null(tmp_path: Path) -> None:
    from app.backtest.fundamentals import load_fundamental_snapshot

    _write_financial_root(tmp_path, zero_revenue=True)
    snapshot = load_fundamental_snapshot(tmp_path)
    assert snapshot is not None
    assert snapshot.filter(pl.col("period_end") == date(2022, 3, 31))["operating_margin_ttm"].item() is None


def test_r574_factor_is_registered_as_stock_only_pit() -> None:
    from app.factors.registry import get_factor

    spec = get_factor("operating_margin_ttm")
    assert spec is not None
    assert spec.group == "财务"
    assert spec.pit is True
    assert spec.pit_source == "financial_announce"
    assert spec.asset_types == frozenset({"stock"})


def test_r574_candidate_definition_is_draft_and_sidecar_bound() -> None:
    module = _runner()
    definitions = module.load_candidate_definitions(ROOT)
    assert tuple(definitions) == module.EXPECTED_CANDIDATES
    candidate = definitions["cf_r574_operating_margin_ttm"]
    assert candidate["kind"] == "single"
    assert candidate["status"] == "draft"
    assert candidate["direction"] == "high"
    assert candidate["members"] == {"operating_margin_ttm": 1.0}


def test_r574_uses_strict_t_plus_one_attachment() -> None:
    module = _runner()
    frame = pl.DataFrame(
        {
            "symbol": ["A"],
            "period_end": [date(2022, 3, 31)],
            "operating_margin_ttm": [0.10],
            "_announce_operating_margin_ttm": [date(2022, 4, 15)],
        }
    )
    prepared = module.operating_margin_ttm(frame)
    daily = pl.DataFrame(
        {
            "symbol": ["A", "A", "A"],
            "date": [date(2022, 4, 14), date(2022, 4, 15), date(2022, 4, 18)],
        }
    )
    joined = module.attach_operating_margin_ttm(daily, prepared)
    assert joined[module.FACTOR_ID].to_list() == [None, None, pytest.approx(0.10)]


def test_r574_uses_usable_dates_not_single_warmup_day() -> None:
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
