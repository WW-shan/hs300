from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path
from typing import Any

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r753_core_weight_structure.py"


@pytest.fixture(scope="module")
def runner() -> Any:
    spec = importlib.util.spec_from_file_location("r753_synthetic", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _frame(runner: Any) -> pl.DataFrame:
    columns = runner._core_columns()
    n = 30
    data = {"date": [date(2024, 1, 2)] * n, "symbol": [f"S{i:02d}" for i in range(n)]}
    for index, column in enumerate(columns):
        data[column] = [((i + index) % 7) / 8.0 for i in range(n)]
    data["_r654_rank_cash_quality_raw"] = [i / (n - 1) for i in range(n)]
    return pl.DataFrame(data)


def test_two_fixed_schemes_target_only_their_predeclared_weights(runner: Any) -> None:
    schemes = {scheme["variant"]: scheme for scheme in runner._weight_schemes()}
    assert set(schemes) == {"baseline", "two_train_positive_high", "holder_qoq_low_only"}
    assert set(schemes["baseline"]["weights"].values()) == {1.0}
    high = schemes["two_train_positive_high"]["weights"]
    low = schemes["holder_qoq_low_only"]["weights"]
    assert sorted(c for c, weight in high.items() if weight == runner.HIGH_WEIGHT) == sorted([
        "_r635_core_rank_ext_alt_hs300_holder_top10_share_chg_yoy",
        "_r635_core_rank_ext_alt_hs300_vol_of_vol_60d_low",
    ])
    assert [c for c, weight in low.items() if weight == runner.LOW_WEIGHT] == [
        "_r635_core_rank_ext_alt_hs300_holder_top10_share_chg_qoq"
    ]


def test_weighted_core_uses_weighted_denominator_and_keeps_cash_residual(runner: Any) -> None:
    frame = _frame(runner)
    weights = {column: 1.0 for column in runner._core_columns()}
    baseline, _ = runner._weighted_core(frame, weights, "r753_baseline_test")
    assert baseline["r753_baseline_test"].is_not_null().all()
    assert baseline.select(pl.col("_r753_core_num").is_finite().all()).item()
    assert baseline.select(pl.col("_r753_core_den").is_finite().all()).item()
    missing = frame.with_columns(pl.lit(None, dtype=pl.Float64).alias(runner._core_columns()[0]))
    missing_scores, _ = runner._weighted_core(missing, weights, "r753_missing_test")
    assert missing_scores["_r753_core_den"].min() == pytest.approx(12.0)


def test_r753_grid_has_36_unique_variant_window_cost_paths(runner: Any) -> None:
    rows = runner.run_rows()
    assert len(rows) == 36
    assert len({(row["variant"], row["window"], row["cost"]) for row in rows}) == 36
    assert {row["variant"] for row in rows} == set(runner._weight_schemes()[i]["variant"] for i in range(3))
