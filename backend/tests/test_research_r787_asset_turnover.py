from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r787_asset_turnover.py"


def _runner() -> Any:
    spec = importlib.util.spec_from_file_location("r787_synthetic", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_asset_turnover_panel_coverage_and_axis() -> None:
    runner = _runner()
    panel = runner.load_factor_panel("asset_turnover_ttm")
    assert {"date", "symbol", "asset_turnover_ttm"}.issubset(panel.columns)
    window = panel.filter(
        pl.col("date").is_between(pl.date(2022, 5, 5), pl.date(2026, 11, 5))
    )
    assert window["asset_turnover_ttm"].is_not_null().mean() > 0.75
    daily = window.filter(pl.col("asset_turnover_ttm").is_not_null()).group_by("date").agg(pl.len().alias("n"))
    assert daily["n"].min() >= 200


def test_module_direction_and_candidate_are_fixed() -> None:
    runner = _runner()
    module = runner._base_module()
    module._module = runner._module_direction(
        module, runner.RESEARCH_ID, runner.FACTOR_ID, runner.CANDIDATE, runner.DIRECTION
    )
    arm = module._module()
    assert arm.engine.FACTOR_ID == "asset_turnover_ttm"
    assert arm.engine.FACTOR_DIRECTION == "high"
    assert arm.engine.CANDIDATE_VARIANT == "static13_cq_asset_turnover_ttm_high_w0p05"
