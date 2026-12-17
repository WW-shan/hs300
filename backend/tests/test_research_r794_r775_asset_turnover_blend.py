from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r794_r775_asset_turnover_blend.py"


def _runner() -> Any:
    spec = importlib.util.spec_from_file_location("r794_synthetic", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_module_binds_r775_as_engine_control() -> None:
    runner = _runner()
    module = runner._base_module()
    module._module = runner._module
    arm = module._module()
    assert arm.CONTROL == runner.CONTROL
    assert arm.CANDIDATE == runner.CANDIDATE
    assert arm.engine.BASELINE_SCORE_FIELD == runner.CONTROL
    assert arm.engine.SCORE_FIELD == runner.CANDIDATE
    assert arm.engine.VARIANTS == (runner.CONTROL, runner.CANDIDATE)
    # Regression: aggregate_fold_point reads these module-level globals.
    assert arm.engine.CONTROL_VARIANT == runner.CONTROL
    assert arm.engine.CANDIDATE_VARIANT == runner.CANDIDATE
    globals_ = arm.engine.aggregate_fold_point.__globals__
    assert globals_["CONTROL_VARIANT"] == runner.CONTROL
    assert globals_["CANDIDATE_VARIANT"] == runner.CANDIDATE


def test_asset_blend_keeps_base_when_asset_missing_and_adds_five_percent() -> None:
    runner = _runner()
    frame = pl.DataFrame({
        "base": [50.0, 50.0, 80.0],
        "asset_rank": [None, 1.0, 0.0],
    })
    out = frame.with_columns(
        runner.asset_blend_score(pl.col("base"), pl.col("asset_rank")).alias("blended")
    )
    values = out["blended"].to_list()
    assert values[0] == pytest.approx(50.0)
    assert values[1] == pytest.approx((0.5 + 0.05) / 1.05 * 100.0)
    assert values[2] == pytest.approx(0.8 / 1.05 * 100.0)
