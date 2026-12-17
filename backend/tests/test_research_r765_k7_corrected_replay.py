from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path
from typing import Any

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r765_k7_corrected_replay.py"


def _runner() -> Any:
    spec = importlib.util.spec_from_file_location("r765_synthetic", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_k7_score_frame_copies_source_and_control() -> None:
    runner = _runner()
    panel = pl.DataFrame(
        {
            "date": [date(2024, 1, 2), date(2024, 1, 2)],
            "symbol": ["A", "B"],
            "r657_k7_cq_w0p25_source_score": [55.0, 65.0],
        }
    )
    base = pl.DataFrame(
        {
            "date": [date(2024, 1, 2), date(2024, 1, 2)],
            "symbol": ["A", "B"],
            "static13_cq": [50.0, 60.0],
        }
    )
    frame, diag = runner.k7_score_frame(panel, base)
    assert frame["r765_k7_cq_w0p25_corrected"].to_list() == [55.0, 65.0]
    assert frame["static13_cq"].to_list() == [50.0, 60.0]
    assert diag["coverage"] == 1.0
    assert diag["rows"] == 2


def test_k7_score_frame_rejects_missing_source_values() -> None:
    runner = _runner()
    panel = pl.DataFrame(
        {
            "date": [date(2024, 1, 2)],
            "symbol": ["A"],
            "r657_k7_cq_w0p25_source_score": [None],
        },
        schema_overrides={"r657_k7_cq_w0p25_source_score": pl.Float64},
    )
    base = pl.DataFrame(
        {"date": [date(2024, 1, 2)], "symbol": ["A"], "static13_cq": [50.0]}
    )
    with pytest.raises(ValueError, match="contains nulls"):
        runner.k7_score_frame(panel, base)


def test_base_module_configures_fixed_candidate() -> None:
    runner = _runner()
    module = runner._base_module()
    module._module = runner._module_high(module)
    arm = module._module()
    assert arm.engine.SCORE_FIELD == runner.CANDIDATE
    assert arm.engine.BASELINE_SCORE_FIELD == runner.CONTROL
    assert arm.engine.FACTOR_DIRECTION == runner.DIRECTION
