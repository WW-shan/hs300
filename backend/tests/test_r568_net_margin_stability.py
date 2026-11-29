from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts" / "research_r568_net_margin_stability.py"
FUNDAMENTALS = ROOT / "backend" / "app" / "backtest" / "fundamentals.py"


def _runner():
    spec = importlib.util.spec_from_file_location("r568_net_margin_stability", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_r568_declares_frozen_contract() -> None:
    module = _runner()
    assert module.RESEARCH_TYPE == "statistical_screen"
    assert module.RESEARCH_ID == "R568"
    assert module.HORIZONS == (20, 60)
    assert module.EXPECTED_CANDIDATES == ("cf_r568_net_margin_stability_8q",)
    assert module.CONTROL_IDS == ()


def test_r568_quarterly_flow_differences_ytd_and_rejects_quarter_gaps() -> None:
    module = _runner()
    frame = pl.DataFrame(
        {
            "symbol": ["A"] * 5,
            "period_end": [
                date(2021, 3, 31),
                date(2021, 6, 30),
                date(2021, 9, 30),
                date(2021, 12, 31),
                date(2022, 6, 30),
            ],
            "revenue": [10.0, 30.0, 60.0, 100.0, 50.0],
        }
    ).with_columns(
        (pl.col("period_end").dt.year() * 4 + pl.col("period_end").dt.quarter()).alias(
            "_period_index"
        )
    )
    result = module.quarterly_flow(frame, "revenue")
    assert result["_q_revenue"].to_list() == [10.0, 20.0, 30.0, 40.0, None]


def test_r568_net_margin_stability_uses_eight_complete_quarters_and_t_plus_one() -> None:
    module = _runner()
    periods = [
        date(2021, 3, 31),
        date(2021, 6, 30),
        date(2021, 9, 30),
        date(2021, 12, 31),
        date(2022, 3, 31),
        date(2022, 6, 30),
        date(2022, 9, 30),
        date(2022, 12, 31),
    ]
    cumulative_revenue = [100.0, 220.0, 360.0, 500.0, 110.0, 240.0, 390.0, 540.0]
    cumulative_income = [10.0, 22.0, 36.0, 50.0, 22.0, 48.0, 78.0, 108.0]
    metrics = pl.DataFrame(
        {
            "symbol": ["A"] * 8,
            "period_end": periods,
            "announce_date": [None] * 8,
            "revenue": cumulative_revenue,
            "net_income": cumulative_income,
        }
    )
    frame = module.net_margin_stability(metrics)
    valid = frame.filter(pl.col("net_margin_stability_8q_low").is_not_null())
    assert valid.height == 1
    assert valid["_announce_metrics"].item() == date(2023, 5, 3)
    # Single-quarter margins: 10%, 10%, 10%, 10%, 20%, 20%, 20%, 20%.
    assert valid["net_margin_stability_8q_low"].item() == pytest.approx(-0.05)

    daily = pl.DataFrame(
        {
            "symbol": ["A", "A"],
            "date": [date(2023, 5, 3), date(2023, 5, 4)],
        }
    )
    joined = module.attach_stability(daily, frame)
    assert joined["cf_r568_net_margin_stability_8q"].to_list() == [None, pytest.approx(-0.05)]


def test_r568_missing_quarter_keeps_window_null() -> None:
    module = _runner()
    periods = [
        date(2021, 3, 31),
        date(2021, 6, 30),
        date(2021, 9, 30),
        date(2021, 12, 31),
        date(2022, 6, 30),
        date(2022, 9, 30),
        date(2022, 12, 31),
        date(2023, 3, 31),
    ]
    metrics = pl.DataFrame(
        {
            "symbol": ["A"] * 8,
            "period_end": periods,
            "announce_date": [None] * 8,
            "revenue": [100.0, 200.0, 300.0, 400.0, 210.0, 330.0, 460.0, 110.0],
            "net_income": [10.0, 20.0, 30.0, 40.0, 21.0, 33.0, 46.0, 11.0],
        }
    )
    frame = module.net_margin_stability(metrics)
    assert frame.filter(pl.col("net_margin_stability_8q_low").is_not_null()).is_empty()


def test_r568_candidate_definition_is_draft_and_sidecar_bound() -> None:
    module = _runner()
    definitions = module.load_candidate_definitions(ROOT)
    assert tuple(definitions) == module.EXPECTED_CANDIDATES
    candidate = definitions["cf_r568_net_margin_stability_8q"]
    assert candidate["kind"] == "single"
    assert candidate["status"] == "draft"
    assert candidate["direction"] == "high"


def test_r568_factor_is_registered_in_project_financial_pipeline(tmp_path: Path) -> None:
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
        date(2022, 6, 30),
        date(2022, 9, 30),
        date(2022, 12, 31),
    ]
    metrics = pl.DataFrame(
        {
            "symbol": ["600000.SH"] * 8,
            "period_end": [period.isoformat() for period in periods],
            "announce_date": ["2023-04-30"] * 8,
            "bps": [5.0] * 8,
            "roe": [10.0] * 8,
            "gross_margin": [30.0] * 8,
            "net_margin": [10.0] * 8,
            "revenue_yoy": [8.0] * 8,
            "net_income_yoy": [6.0] * 8,
            "debt_to_asset_ratio": [40.0] * 8,
            "revenue": [100.0, 220.0, 360.0, 500.0, 110.0, 240.0, 390.0, 540.0],
            "net_income": [10.0, 22.0, 36.0, 50.0, 22.0, 48.0, 78.0, 108.0],
        }
    )
    path = tmp_path / "financials" / "metrics"
    path.mkdir(parents=True)
    metrics.write_parquet(path / "part.parquet")

    assert "net_margin_stability_8q_low" in DERIVED_FUNDAMENTAL_FACTOR_NAMES
    snapshot = load_fundamental_snapshot(tmp_path)
    assert snapshot is not None
    row = snapshot.filter(pl.col("period_end") == date(2022, 12, 31)).row(0, named=True)
    assert row["net_margin_stability_8q_low"] == pytest.approx(-0.05)
    assert row["_announce_net_margin_stability_8q_low"] == date(2023, 4, 30)

    panel = pl.DataFrame(
        {
            "symbol": ["600000.SH", "600000.SH"],
            "date": [date(2023, 4, 30), date(2023, 5, 4)],
        }
    )
    attached = attach_fundamental_factors(
        panel, snapshot, ["net_margin_stability_8q_low"]
    )
    assert attached["net_margin_stability_8q_low"].to_list() == [
        None,
        pytest.approx(-0.05),
    ]
