from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path
from typing import Any

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r769_k7_r711_risk_complement.py"


def _runner() -> Any:
    spec = importlib.util.spec_from_file_location("r769_synthetic", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _frame(n: int = 30) -> pl.DataFrame:
    return pl.DataFrame(
        {
            "date": [date(2024, 1, 2)] * n,
            "symbol": [f"S{i:02d}" for i in range(n)],
            "r657_k7_cq_w0p25_source_score": [70.0] * n,
            "raw": [float(i) for i in range(n)],
            "static13_cq": [70.0] * n,
        }
    )


def test_combo_formula_and_missing_passthrough() -> None:
    runner = _runner()
    frame, diag = runner.combine_k7_r711(_frame())
    low = frame.filter(pl.col("symbol") == "S00").select(
        "static13_cq_k7_corrected_r711_w0p05"
    ).item()
    high = frame.filter(pl.col("symbol") == "S29").select(
        "static13_cq_k7_corrected_r711_w0p05"
    ).item()
    base = 0.70 * 13.25
    expected_low = (base + 0.05 * 0.0) / (13.25 + 0.05) * 100.0
    expected_high = (base + 0.05 * 1.0) / (13.25 + 0.05) * 100.0
    assert low == pytest.approx(expected_low)
    assert high == pytest.approx(expected_high)
    assert diag["r711_valid_rows"] == 30

    frame_missing = _frame().with_columns(
        pl.when(pl.col("symbol") == "S00").then(None).otherwise(pl.col("raw")).alias("raw")
    )
    scored, _ = runner.combine_k7_r711(frame_missing)
    missing = scored.filter(pl.col("symbol") == "S00").select(
        "static13_cq_k7_corrected_r711_w0p05"
    ).item()
    assert missing == pytest.approx(70.0)


def test_base_module_configures_candidate() -> None:
    runner = _runner()
    module = runner._base_module()
    module._module = runner._module_high(module)
    arm = module._module()
    assert arm.engine.SCORE_FIELD == runner.CANDIDATE
    assert arm.engine.BASELINE_SCORE_FIELD == runner.CONTROL
    assert arm.engine.FACTOR_DIRECTION == runner.DIRECTION
