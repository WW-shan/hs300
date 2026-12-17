from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path
from typing import Any

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r763_asset_growth_low.py"


def _runner() -> Any:
    spec = importlib.util.spec_from_file_location("r763_synthetic", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _source(rows: list[dict[str, Any]]) -> pl.DataFrame:
    return pl.DataFrame(
        rows,
        schema={
            "symbol": pl.String,
            "period_end": pl.Date,
            "announce_date": pl.Date,
            "total_assets": pl.Float64,
        },
    )


def test_pit_uses_later_of_current_and_prior_announcement() -> None:
    runner = _runner()
    source = _source(
        [
            {
                "symbol": "000001.SZ",
                "period_end": date(2023, 3, 31),
                "announce_date": date(2023, 4, 28),
                "total_assets": 100.0,
            },
            {
                "symbol": "000001.SZ",
                "period_end": date(2024, 3, 31),
                "announce_date": date(2024, 4, 30),
                "total_assets": 120.0,
            },
        ]
    )
    frame, _ = runner.asset_growth_panel(
        source, [date(2024, 4, 30), date(2024, 5, 1)], ["000001.SZ"]
    )
    values = frame["asset_growth_yoy_low"].to_list()
    assert values[0] is None
    assert values[1] == pytest.approx(-0.2)


def test_requires_exact_four_quarter_lag() -> None:
    runner = _runner()
    source = _source(
        [
            {
                "symbol": "000001.SZ",
                "period_end": date(2023, 6, 30),
                "announce_date": date(2023, 8, 30),
                "total_assets": 100.0,
            },
            {
                "symbol": "000001.SZ",
                "period_end": date(2024, 3, 31),
                "announce_date": date(2024, 4, 30),
                "total_assets": 120.0,
            },
        ]
    )
    frame, _ = runner.asset_growth_panel(
        source, [date(2024, 5, 1)], ["000001.SZ"]
    )
    assert frame["asset_growth_yoy_low"].to_list() == [None]


def test_older_period_arriving_later_does_not_overwrite_newer_period() -> None:
    runner = _runner()
    source = _source(
        [
            {
                "symbol": "000001.SZ",
                "period_end": date(2022, 12, 31),
                "announce_date": date(2023, 3, 30),
                "total_assets": 80.0,
            },
            {
                "symbol": "000001.SZ",
                "period_end": date(2023, 12, 31),
                "announce_date": date(2024, 4, 30),
                "total_assets": 100.0,
            },
            {
                "symbol": "000001.SZ",
                "period_end": date(2024, 3, 31),
                "announce_date": date(2024, 6, 30),
                "total_assets": 110.0,
            },
            {
                "symbol": "000001.SZ",
                "period_end": date(2023, 3, 31),
                "announce_date": date(2024, 7, 30),
                "total_assets": 90.0,
            },
        ]
    )
    frame, _ = runner.asset_growth_panel(
        source, [date(2024, 7, 1), date(2024, 7, 31)], ["000001.SZ"]
    )
    # 2024-07-01 still uses 2023Q4 vs 2022Q4 (-0.25) because 2023Q1 is not yet
    # visible; after both the 2023Q1 and 2024Q1 records become visible on
    # 2024-07-31, the newer 2024Q1 period wins and the older 2023Q1 cannot
    # replace it.
    values = frame["asset_growth_yoy_low"].to_list()
    assert values[0] == pytest.approx(-0.25)
    assert values[1] == pytest.approx(-(110.0 / 90.0 - 1.0))


def test_newer_period_with_missing_assets_clears_old_value() -> None:
    runner = _runner()
    source = _source(
        [
            {
                "symbol": "000001.SZ",
                "period_end": date(2023, 3, 31),
                "announce_date": date(2023, 4, 28),
                "total_assets": 100.0,
            },
            {
                "symbol": "000001.SZ",
                "period_end": date(2024, 3, 31),
                "announce_date": date(2024, 4, 30),
                "total_assets": 110.0,
            },
            {
                "symbol": "000001.SZ",
                "period_end": date(2024, 6, 30),
                "announce_date": date(2024, 8, 30),
                "total_assets": None,
            },
        ]
    )
    frame, _ = runner.asset_growth_panel(
        source, [date(2024, 5, 1), date(2024, 8, 31)], ["000001.SZ"]
    )
    values = frame["asset_growth_yoy_low"].to_list()
    assert values[0] == pytest.approx(-(110.0 / 100.0 - 1.0))
    assert values[1] is None


def test_base_module_configures_fixed_high_direction() -> None:
    runner = _runner()
    module = runner._base_module()
    module._module = runner._module_high(module)
    arm = module._module()
    assert arm.engine.FACTOR_DIRECTION == runner.DIRECTION
    assert arm.engine.RAW_RANK_FIELD == runner.RAW_RANK_FIELD
    assert arm.engine.candidate_spec()["factor_direction"] == runner.DIRECTION
