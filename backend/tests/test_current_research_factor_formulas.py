"""Check the live definitions independently of the preregistered DSL fixtures."""

from __future__ import annotations

import json
import math
from pathlib import Path

import polars as pl
import pytest

from app.factors.registry import factor_dependencies, isolated_registry
from app.factors.store import register_definition
from app.strategy.scoring import materialize_scoring_columns

FACTORS = Path(__file__).resolve().parents[2] / "data/user_data/custom_factors"


def test_current_research_formulas_preserve_valid_scores_and_expanded_inputs() -> None:
    frame = pl.DataFrame({
        "debt_ratio_latest": [40.0, 80.0, None],
        "annual_vol_20d": [0.2, 0.4, 0.2],
        "pb_latest": [1.0, 3.0, None],
        "raw_close": [10.0, 12.0, 9.0],
        "high": [12.0, 12.0, 12.0],
        "low": [8.0, 8.0, 8.0],
        "close": [8.0, 12.0, 10.0],
    })
    inputs = {
        "uf_solvency_buffer": {"debt_ratio_latest", "annual_vol_20d"},
        "uf_merton_dd": {"debt_ratio_latest", "annual_vol_20d", "pb_latest", "raw_close"},
        "uf_close_position_reversal": {"high", "low", "close"},
    }
    with isolated_registry() as registry:
        for name, expected in inputs.items():
            registry.pop(name, None)
            spec = register_definition(json.loads((FACTORS / f"{name}.json").read_bytes()))
            assert spec.id == name
            assert factor_dependencies([name]) == expected
        scored = materialize_scoring_columns(frame, inputs.keys())

    assert scored["uf_solvency_buffer"].to_list() == pytest.approx([math.log(3.0), math.log(0.5), None])
    # q = PB * (1 - debt) / debt. Asset volatility is equity volatility times q / (1 + q).
    merton = []
    for q, vol in [(1.5, 0.2), (0.75, 0.4)]:
        asset_vol = vol * q / (1 + q)
        merton.append(math.log1p(q) / asset_vol - 0.5 * asset_vol)
    assert scored["uf_merton_dd"].to_list() == pytest.approx([*merton, None])
    assert scored["uf_close_position_reversal"].to_list() == [1.0, 0.0, 0.5]
