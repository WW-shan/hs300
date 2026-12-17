from __future__ import annotations

import importlib.util
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r766_momentum_12_1.py"


def _runner() -> Any:
    spec = importlib.util.spec_from_file_location("r766_synthetic", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _prices(n: int = 300) -> pl.DataFrame:
    start = date(2020, 1, 1)
    return pl.DataFrame(
        {
            "symbol": ["A"] * n,
            "date": [start + timedelta(days=i) for i in range(n)],
            "close": [100.0 + i for i in range(n)],
        }
    )


def test_momentum_uses_twelve_month_formation_and_one_month_skip() -> None:
    runner = _runner()
    prices = _prices()
    signal_date = prices["date"][260]
    frame, diag = runner.momentum_panel(prices, [signal_date], ["A"])
    expected = prices["close"][239] / prices["close"][8] - 1.0
    assert frame["momentum_12_1"].to_list()[0] == pytest.approx(expected)
    assert diag["coverage"] == 1.0


def test_insufficient_history_is_null() -> None:
    runner = _runner()
    prices = _prices(100)
    frame, _ = runner.momentum_panel(prices, [prices["date"][-1]], ["A"])
    assert frame["momentum_12_1"].to_list() == [None]


def test_missing_price_is_null() -> None:
    runner = _runner()
    prices = _prices(300).with_columns(
        pl.when(pl.int_range(0, 300) == 239).then(None).otherwise(pl.col("close")).alias("close")
    )
    frame, _ = runner.momentum_panel(prices, [prices["date"][260]], ["A"])
    assert frame["momentum_12_1"].to_list() == [None]


def test_base_module_configures_fixed_high_direction() -> None:
    runner = _runner()
    module = runner._base_module()
    module._module = runner._module_high(module)
    arm = module._module()
    assert arm.engine.FACTOR_DIRECTION == runner.DIRECTION
    assert arm.engine.RAW_RANK_FIELD == runner.RAW_RANK_FIELD
    assert arm.engine.candidate_spec()["factor_direction"] == runner.DIRECTION
