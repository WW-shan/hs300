from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r785a_r775_size_blend_recovery.py"


def _runner() -> Any:
    spec = importlib.util.spec_from_file_location("r785a_synthetic", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_module_uses_r775_as_control() -> None:
    runner = _runner()
    module = runner._base_module()
    module._module = runner._module
    arm = module._module()
    assert arm.CONTROL == runner.CONTROL
    assert arm.CANDIDATE == runner.CANDIDATE
    assert arm.engine.BASELINE_SCORE_FIELD == runner.CONTROL
    assert arm.engine.SCORE_FIELD == runner.CANDIDATE
    assert arm.engine.VARIANTS == (runner.CONTROL, runner.CANDIDATE)


def test_size_blend_keeps_base_when_size_missing_and_adds_five_percent() -> None:
    runner = _runner()
    frame = pl.DataFrame({
        "base": [50.0, 50.0, 80.0],
        "size_rank": [None, 1.0, 0.0],
    })
    out = frame.with_columns(
        runner.size_blend_score(pl.col("base"), pl.col("size_rank")).alias("blended")
    )
    values = out["blended"].to_list()
    assert values[0] == pytest.approx(50.0)
    assert values[1] == pytest.approx((0.5 + 0.05) / 1.05 * 100.0)
    assert values[2] == pytest.approx(0.8 / 1.05 * 100.0)
