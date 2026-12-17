from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r757_combo_r711_f6.py"


def _runner() -> Any:
    spec = importlib.util.spec_from_file_location("r757_synthetic", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_combination_is_equal_weight_and_missing_endpoint_is_null() -> None:
    runner = _runner()
    frame = pl.DataFrame(
        {
            "date": [date(2024, 1, 2)] * 6,
            "symbol": [f"S{i}" for i in range(6)],
            "raw": [0.0, 1.0, 2.0, None, 4.0, 5.0],
            runner.FACTOR_ID: [0.0, 1.0, 2.0, 3.0, None, 5.0],
        }
    )
    result = runner.combine_r711_f6(frame)
    assert result["combo_raw"].to_list()[3] is None
    assert result["combo_raw"].to_list()[4] is None
    assert result["combo_raw"].to_list()[0] == 0.0
    assert result["combo_raw"].to_list()[5] == 1.0


def test_base_module_configures_fixed_high_weight() -> None:
    runner = _runner()
    module = runner._base_module()
    module._module = runner._module_high(module)
    arm = module._module()
    assert arm.engine.FACTOR_DIRECTION == runner.DIRECTION
    assert arm.engine.RAW_RANK_FIELD == runner.RAW_RANK_FIELD
    spec = arm.engine.candidate_spec()
    assert spec["factor_direction"] == runner.DIRECTION
    assert spec["candidate_weight"] == runner.WEIGHT
