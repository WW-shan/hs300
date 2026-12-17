from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path
from typing import Any

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r775_r769_r768_blend.py"


def _runner() -> Any:
    spec = importlib.util.spec_from_file_location("r775_synthetic", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_blend_uses_equal_weight_and_available_side() -> None:
    runner = _runner()
    frame = pl.DataFrame(
        {
            "date": [date(2024, 1, 2)] * 3,
            "symbol": ["A", "B", "C"],
            runner.R769_FIELD: [60.0, 70.0, None],
            runner.R768_FIELD: [40.0, None, None],
        },
        schema_overrides={runner.R769_FIELD: pl.Float64, runner.R768_FIELD: pl.Float64},
    )
    scored, diag = runner.blend_scores(frame)
    values = scored[runner.CANDIDATE].to_list()
    assert values[0] == pytest.approx(50.0)
    assert values[1] == pytest.approx(70.0)
    assert values[2] is None
    assert diag["both_valid"] == 1
    assert diag["r769_only"] == 1
    assert diag["r768_only"] == 0


def test_base_module_identity() -> None:
    runner = _runner()
    module = runner._base_module()
    assert module.CONTROL == runner.CONTROL
    assert module.CANDIDATE == runner.CANDIDATE
    assert module.RESEARCH_ID == "R775"
