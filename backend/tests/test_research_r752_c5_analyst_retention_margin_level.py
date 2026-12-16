from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path
from typing import Any

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r752_c5_analyst_retention_margin_level.py"


@pytest.fixture(scope="module")
def runner() -> Any:
    spec = importlib.util.spec_from_file_location("r752_synthetic", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_c5_combines_high_retention_with_low_margin_crowding(runner: Any) -> None:
    values = list(range(30))
    frame = pl.DataFrame({
        "date": [date(2024, 1, 2)] * 30,
        "symbol": [f"S{i:02d}" for i in values],
        "raw": [float(value) for value in values],
        "r708_raw": [float(29 - value) for value in values],
    })
    result = runner.combine_c5_raw(frame)
    assert result["c5_analyst_retention_margin_level"].to_list() == pytest.approx(
        [value / 29.0 for value in values]
    )


def test_c5_missing_either_endpoint_stays_null(runner: Any) -> None:
    values = list(range(30))
    frame = pl.DataFrame({
        "date": [date(2024, 1, 2)] * 30,
        "symbol": [f"S{i:02d}" for i in values],
        "raw": [float(value) for value in values],
        "r708_raw": [float(29 - value) for value in values],
    })
    missing_retention = frame.with_columns(
        pl.when(pl.col("symbol") == "S00").then(None).otherwise(pl.col("raw")).alias("raw")
    )
    missing_margin = frame.with_columns(
        pl.when(pl.col("symbol") == "S00").then(None).otherwise(pl.col("r708_raw")).alias("r708_raw")
    )
    assert runner.combine_c5_raw(missing_retention)["c5_analyst_retention_margin_level"].to_list()[0] is None
    assert runner.combine_c5_raw(missing_margin)["c5_analyst_retention_margin_level"].to_list()[0] is None
