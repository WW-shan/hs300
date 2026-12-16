from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r755_dividend_growth_low.py"


def _runner() -> Any:
    spec = importlib.util.spec_from_file_location("r755_synthetic", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_dividend_growth_panel_keeps_missing_as_null() -> None:
    runner = _runner()
    source = pl.DataFrame(
        {
            "symbol": ["A", "B", "A", "B"],
            "date": [date(2024, 1, 2), date(2024, 1, 2), date(2024, 1, 3), date(2024, 1, 3)],
            "dividend_growth_ttm": [1.0, None, 2.0, 3.0],
        }
    )
    frame, diag = runner.dividend_growth_panel(source, [date(2024, 1, 2), date(2024, 1, 3)], ["A", "B"])
    assert frame["dividend_growth_ttm"].to_list() == [1.0, None, 2.0, 3.0]
    assert diag["valid_rows"] == 3
    assert diag["missing_rows"] == 1


def test_dividend_growth_panel_requires_full_grid() -> None:
    runner = _runner()
    source = pl.DataFrame(
        {
            "symbol": ["A", "B"],
            "date": [date(2024, 1, 2), date(2024, 1, 2)],
            "dividend_growth_ttm": [1.0, 2.0],
        }
    )
    try:
        runner.dividend_growth_panel(source, [date(2024, 1, 2), date(2024, 1, 3)], ["A", "B"])
    except ValueError as exc:
        assert "frozen signal grid" in str(exc)
    else:
        raise AssertionError("missing grid rows should fail closed")


def test_base_module_configures_fixed_low_direction() -> None:
    runner = _runner()
    module = runner._base_module()
    module._module = runner._module_low(module)
    arm = module._module()
    assert arm.engine.FACTOR_DIRECTION == runner.DIRECTION
    assert arm.engine.RAW_RANK_FIELD == runner.RAW_RANK_FIELD
    assert arm.engine.candidate_spec()["factor_direction"] == runner.DIRECTION
