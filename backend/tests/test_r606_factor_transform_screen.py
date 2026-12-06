from __future__ import annotations

import importlib.util
import math
from datetime import date, timedelta
from pathlib import Path

import polars as pl

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts" / "research_r606_factor_transform_screen.py"


def _load_runner():
    spec = importlib.util.spec_from_file_location("research_r606_factor_transform_screen", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_transform_formulas_and_cs_spread_domain() -> None:
    module = _load_runner()
    dates = [date(2020, 1, 1) + timedelta(days=offset) for offset in range(21)]
    cs_spread = [0.020 - 0.0005 * offset for offset in range(21)]
    idio_20 = [-0.40 - 0.005 * offset for offset in range(21)]
    frame = pl.DataFrame(
        {
            "symbol": ["A"] * 21,
            "date": dates,
            "cs_spread_60d": cs_spread,
            "idio_vol_20d_low": idio_20,
            "idio_vol_40d_low": [-0.42] * 21,
            "idio_vol_60d_low": [-0.44] * 21,
        }
    )
    out = module.materialize_transforms(frame)
    assert out["r606_cs_spread_60d_logdrop_20d"][20] == (
        math.log1p(cs_spread[0]) - math.log1p(cs_spread[20])
    )
    assert out["r606_idio_vol_20d_low_chg_20d"][20] == idio_20[20] - idio_20[0]
    assert out["r606_idio_vol_curve_stability_20_40_60"][20] == -abs(
        idio_20[20] - 2.0 * (-0.42) + (-0.44)
    )

    invalid = frame.with_columns(
        pl.when(pl.int_range(0, 21) == 20)
        .then(-0.1)
        .otherwise(pl.col("cs_spread_60d"))
        .alias("cs_spread_60d")
    )
    invalid_out = module.materialize_transforms(invalid)
    assert invalid_out["r606_cs_spread_60d_logdrop_20d"][20] is None


def test_gate_uses_clean_coverage_and_incremental_p_only() -> None:
    module = _load_runner()
    row = {
        "coverage": {
            "factor_non_null_ratio": 0.99,
            "valid_dates": 1093,
            "median_cross_section": 248.0,
        },
        "train_ic": 0.01,
        "validation_ic": 0.02,
        "recent_ic": -0.1,
        "train_nw20_one_sided_p": 0.99,
        "incremental": {
            "train": {"directional_delta": 0.001, "p_value": 0.19},
            "recent": {"directional_delta": -0.01},
        },
        "q_value": 0.19,
        "raw_q_value": 0.99,
        "correlation_to_stable7": 0.40,
    }
    gate = module.candidate_gate(row)
    assert gate["selection_pass"] is True
    assert set(gate["selection_checks"]) == {
        "coverage_ge_0_75",
        "valid_dates_ge_500",
        "median_cross_section_ge_30",
        "train_directional_ic_gt_0",
        "validation_ic_same_sign_positive",
        "incremental_train_positive",
        "incremental_nw_p_le_0_20",
        "fdr_q_le_0_20",
        "stable7_corr_le_0_85",
    }
