from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r761_margin_flow_residual.py"


def _runner() -> Any:
    spec = importlib.util.spec_from_file_location("r761_synthetic", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _frame() -> pl.DataFrame:
    n = 40
    data: dict[str, Any] = {"date": [date(2024, 1, 2)] * n, "symbol": [f"S{i:02d}" for i in range(n)]}
    runner = _runner()
    for index, column in enumerate(runner.r715._core_columns()):
        data[column] = [((i + index) % 9) / 8.0 for i in range(n)]
    data["_r657_rank_cash_quality_residual"] = [i / (n - 1) for i in range(n)]
    data["r708_raw"] = [i / (n - 1) for i in range(n)]
    return pl.DataFrame(data)


def test_residual_missing_preserves_control_score() -> None:
    runner = _runner()
    frame = _frame()
    result, _ = runner.combine_margin_residual(frame)
    assert result["_r761_margin_flow_residual"].is_not_null().all()
    assert result[runner.CANDIDATE].is_not_null().all()


def test_missing_margin_endpoint_stays_null() -> None:
    runner = _runner()
    frame = _frame().with_columns(
        pl.when(pl.col("symbol") == "S00").then(None).otherwise(pl.col("r708_raw")).alias("r708_raw")
    )
    result, _ = runner.combine_margin_residual(frame)
    row = result.filter(pl.col("symbol") == "S00")
    assert row[runner.RESIDUAL].to_list() == [None]


def test_base_module_configures_fixed_residual_weight() -> None:
    runner = _runner()
    module = runner._base_module()
    module._module = runner._module_high(module)
    arm = module._module()
    assert arm.engine.FACTOR_MODE == "rank-core-residual"
    assert arm.engine.FACTOR_DIRECTION == runner.DIRECTION
    assert arm.engine.candidate_spec()["candidate_weight"] == runner.WEIGHT
