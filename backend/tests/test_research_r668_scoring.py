from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import research_r668_scoring as scoring  # noqa: E402


def test_average_ties_and_direction_endpoints() -> None:
    values = [0.0, 0.0, *range(1, 29)]
    assert scoring.directional_rank(values, "high")[:2] == pytest.approx([0.5 / 29, 0.5 / 29])
    assert scoring.directional_rank(values, "low")[:2] == pytest.approx([28.5 / 29, 28.5 / 29])
    assert scoring.directional_rank(values, "high")[-1] == 1.0
    assert scoring.directional_rank([None] * 29 + [0.0], "low") == [None] * 30


def test_residual_matches_independent_least_squares_and_preserves_null() -> None:
    n = 40
    core = np.linspace(10.0, 70.0, n)
    raw = np.linspace(0.0, 1.0, n) ** 2
    raw[-1] = np.nan
    valid = np.isfinite(raw)
    design = np.column_stack((np.ones(valid.sum()), core[valid] / 100))
    beta = np.linalg.lstsq(design, raw[valid], rcond=None)[0]
    expected = raw[valid] - design @ beta
    frame = pl.DataFrame({"date": [np.datetime64("2024-01-01").astype("datetime64[D]").astype(object)] * n, "symbol": [str(i) for i in range(n)], "core_score": core, "rank": raw})
    result, diagnostics = scoring.residualize_candidate_rank(frame, "rank", "residual", "residual_rank")
    actual = np.asarray([value for value in result["residual"].to_list() if value is not None])
    assert np.max(np.abs(actual - expected)) < 1e-12
    assert result["residual"].to_list()[-1] is None
    assert diagnostics["minimum_cross_section"] == n - 1


def test_selection_rejects_nonfinite_and_does_not_use_return_only_prefilter() -> None:
    good = {"variant": "good", "mean_incremental_excess_annual": 0.02, "compounded_incremental_return": 0.03, "min_incremental_sharpe": 0.2, "mean_incremental_sharpe": 0.3, "worst_fold_max_drawdown": -0.3, "order": 0}
    invalid = {**good, "variant": "invalid", "mean_incremental_excess_annual": float("nan"), "min_incremental_sharpe": 2.0}
    result = scoring.select_incremental_risk_return([good, invalid])
    assert result["selected_variant"] == "good"
    assert result["risk_return_pareto_frontier"] == ["good"]
    assert "mean_incremental_excess_not_positive" in result["points"][1]["exclusion_reasons"]


@pytest.mark.parametrize("bad_value", [None, float("nan"), float("inf")])
def test_nonfinite_pareto_drawdown_cannot_be_selected(bad_value: float | None) -> None:
    point = {
        "variant": "bad_mdd", "mean_incremental_excess_annual": 0.1,
        "compounded_incremental_return": 0.2, "min_incremental_sharpe": 0.4,
        "mean_incremental_sharpe": 0.5, "worst_fold_max_drawdown": bad_value,
    }
    result = scoring.select_incremental_risk_return([point])
    assert result["selected_variant"] is None
    assert result["risk_return_pareto_frontier"] == []
    assert "worst_fold_max_drawdown_missing_or_nonfinite" in result["points"][0]["exclusion_reasons"]
