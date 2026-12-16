from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path
from typing import Any

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r751_c2_analyst_margin_divergence_repaired.py"


@pytest.fixture(scope="module")
def runner() -> Any:
    spec = importlib.util.spec_from_file_location("r751_synthetic", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_month_contiguous_change_never_crosses_missing_month(runner: Any) -> None:
    monthly = pl.DataFrame({
        "snapshot_date": [date(2024, 1, 31), date(2024, 3, 31), date(2024, 2, 29), date(2024, 3, 31)],
        "symbol": ["A", "A", "B", "B"],
        "_p": [0.2, 0.5, 0.3, 0.8],
    })
    result = runner.month_contiguous_margin_change(monthly).sort(["symbol", "snapshot_date"])
    values = result["_margin_change"].to_list()
    assert values[0] is None
    assert values[1] is None
    assert values[2] is None
    assert values[3] == pytest.approx(0.5)


def test_strict_snapshot_mapping_uses_first_trading_day_after_snapshot(runner: Any) -> None:
    quotes = pl.DataFrame({
        "date": [date(2024, 1, 31), date(2024, 2, 1), date(2024, 2, 2), date(2024, 2, 29), date(2024, 3, 1)],
        "symbol": ["A"] * 5,
    })
    snapshots = pl.DataFrame({"snapshot_date": [date(2024, 1, 31), date(2024, 2, 29)]})
    monthly = pl.DataFrame({
        "snapshot_date": [date(2024, 1, 31), date(2024, 2, 29)],
        "symbol": ["A", "A"],
        "_margin_change": [0.2, -0.1],
    })
    result = runner.strict_snapshot_mapping(quotes, snapshots, monthly)
    assert result["_margin_change"].to_list() == [None, pytest.approx(0.2), pytest.approx(0.2), pytest.approx(0.2), pytest.approx(-0.1)]


def test_missing_current_snapshot_symbol_clears_old_margin_value(runner: Any) -> None:
    quotes = pl.DataFrame({
        "date": [date(2024, 1, 31), date(2024, 2, 1), date(2024, 2, 29), date(2024, 3, 1)],
        "symbol": ["A", "A", "A", "A"],
    })
    snapshots = pl.DataFrame({"snapshot_date": [date(2024, 1, 31), date(2024, 2, 29)]})
    monthly = pl.DataFrame({
        "snapshot_date": [date(2024, 1, 31)],
        "symbol": ["A"],
        "_margin_change": [0.2],
    })
    result = runner.strict_snapshot_mapping(quotes, snapshots, monthly)
    assert result["_margin_change"].to_list() == [None, pytest.approx(0.2), pytest.approx(0.2), None]


def test_c2_raw_combines_low_coverage_with_high_margin_change(runner: Any) -> None:
    values = list(range(30))
    frame = pl.DataFrame({
        "date": [date(2024, 1, 2)] * 30,
        "symbol": [f"S{i:02d}" for i in values],
        "raw": [float(value) for value in values],
        "_margin_change": [float(29 - value) for value in values],
    })
    result = runner.combine_c2_raw(frame)
    expected = [(29 - value) / 29.0 for value in values]
    assert result["c2_analyst_margin_divergence_repaired"].to_list() == pytest.approx(expected)
    missing = frame.with_columns(
        pl.when(pl.col("symbol") == "S29").then(None).otherwise(pl.col("raw")).alias("raw")
    )
    assert runner.combine_c2_raw(missing)["c2_analyst_margin_divergence_repaired"].to_list()[-1] is None
