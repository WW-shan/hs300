from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import research_r672_scoring as scoring  # noqa: E402
import research_r672_skew_reserve_config as config  # noqa: E402


def _point(
    name: str,
    *,
    mean_excess: float | bool | None = 0.02,
    compounded: float | bool | None = 0.03,
    min_sharpe: float | None = -1.0,
    mean_sharpe: float | None = 0.3,
    mdd: float | None = -0.3,
    order: int | None = None,
) -> dict[str, Any]:
    point: dict[str, Any] = {
        "variant": name,
        "mean_incremental_excess_annual": mean_excess,
        "compounded_incremental_return": compounded,
        "min_incremental_sharpe": min_sharpe,
        "mean_incremental_sharpe": mean_sharpe,
        "worst_fold_max_drawdown": mdd,
    }
    if order is not None:
        point["order"] = order
    return point


def _two_points(**overrides: Any) -> list[dict[str, Any]]:
    points = [
        _point(config.NEW_VARIANTS[0], order=0),
        _point(config.NEW_VARIANTS[1], order=1),
    ]
    points[0].update(overrides.get("raw", {}))
    points[1].update(overrides.get("residual", {}))
    return points


def test_directional_rank_handles_ties_zero_invalid_values_and_threshold() -> None:
    values = [0.0, 0.0, *range(1, 29)]
    high = scoring.directional_rank(values, "high")
    low = scoring.directional_rank(values, "low")
    assert high[:2] == pytest.approx([0.5 / 29, 0.5 / 29])
    assert low[:2] == pytest.approx([28.5 / 29, 28.5 / 29])
    assert high[-1] == pytest.approx(1.0)
    assert low[-1] == pytest.approx(0.0)

    invalid = [None, float("nan"), float("inf"), -float("inf"), True, False, "bad", 0.0, 1.0]
    ranked = scoring.directional_rank(invalid, "high", min_cross_section=1)
    assert ranked[:7] == [None] * 7
    assert ranked[7:] == pytest.approx([0.0, 1.0])
    assert scoring.directional_rank(list(range(29)), "low") == [None] * 29

    with pytest.raises(ValueError, match="direction"):
        scoring.directional_rank(values, "sideways")


def test_candidate_rank_frame_preserves_zero_skips_invalid_values_and_gates_n() -> None:
    frame = pl.DataFrame(
        {
            "date": ["2024-01-02"] * 32,
            "symbol": [f"S{i:03d}" for i in range(32)],
            config.FACTOR_ID: [0.0, *[float(i) for i in range(1, 30)], None, float("nan")],
        }
    )
    ranked = scoring.candidate_rank_frame(frame, "raw_rank").sort("symbol").to_dicts()
    assert ranked[0]["raw_rank"] == pytest.approx(1.0)
    assert ranked[29]["raw_rank"] == pytest.approx(0.0)
    assert ranked[30]["raw_rank"] is None
    assert ranked[31]["raw_rank"] is None

    below_minimum = frame.head(29)
    assert scoring.candidate_rank_frame(below_minimum, "raw_rank")["raw_rank"].null_count() == 29
    with pytest.raises(ValueError, match="candidate frame"):
        scoring.candidate_rank_frame(frame.drop(config.FACTOR_ID), "raw_rank")


def test_rank_core_residual_matches_independent_rank_ols_not_raw_score_control() -> None:
    n = 64
    index = np.arange(n, dtype=float)
    core = index**2 + 3.0 * index
    candidate = np.sin(index / 5.0) + 0.02 * index
    frame = pl.DataFrame(
        {
            "date": ["2024-01-02"] * n,
            "symbol": [f"S{i:03d}" for i in range(n)],
            "core_score": core,
            "raw_rank": candidate,
        }
    )
    result, diagnostics = scoring.residualize_candidate_rank(
        frame, "raw_rank", "residual", "residual_rank"
    )
    actual = result.sort("symbol")["residual"].to_numpy()

    rank_core = pl.Series("core_rank", core).rank("average").to_numpy()
    rank_design = np.column_stack((np.ones(n), rank_core))
    rank_beta = np.linalg.lstsq(rank_design, candidate, rcond=None)[0]
    expected = candidate - rank_design @ rank_beta
    assert np.max(np.abs(actual - expected)) < 1e-12

    raw_design = np.column_stack((np.ones(n), core / 100.0))
    raw_beta = np.linalg.lstsq(raw_design, candidate, rcond=None)[0]
    raw_core_residual = candidate - raw_design @ raw_beta
    assert np.max(np.abs(actual - raw_core_residual)) > 1e-3

    expected_rank = (
        pl.Series("expected", expected).rank("average").to_numpy() - 1.0
    ) / (n - 1.0)
    assert np.max(
        np.abs(result.sort("symbol")["residual_rank"].to_numpy() - expected_rank)
    ) < 1e-12
    assert abs(float(actual.mean())) < 1e-12
    assert abs(float(np.dot(rank_core, actual))) < 1e-10
    day = diagnostics["dates"][0]
    assert day["control"] == "daily_rank_core_score"
    assert day["intercept"] == pytest.approx(rank_beta[0])
    assert day["slope"] == pytest.approx(rank_beta[1])
    assert day["mean_error"] < 1e-10
    assert day["orthogonal_error"] < 1e-8


def test_rank_core_residual_preserves_missing_pairs_and_requires_30() -> None:
    n = 32
    candidate: list[float | None] = [float(i) / 31.0 for i in range(n)]
    core: list[float | None] = [float(i) for i in range(n)]
    candidate[0] = None
    core[1] = None
    frame = pl.DataFrame(
        {
            "date": ["2024-01-02"] * n,
            "symbol": [f"S{i:03d}" for i in range(n)],
            "core_score": core,
            "raw_rank": candidate,
        }
    )
    result, diagnostics = scoring.residualize_candidate_rank(
        frame, "raw_rank", "residual", "residual_rank"
    )
    ordered = result.sort("symbol").to_dicts()
    assert ordered[0]["residual"] is None
    assert ordered[0]["residual_rank"] is None
    assert ordered[1]["residual"] is None
    assert ordered[1]["residual_rank"] is None
    assert all(row["residual"] is not None for row in ordered[2:])
    assert all(row["residual_rank"] is not None for row in ordered[2:])
    assert diagnostics["dates"][0]["n"] == 30

    short = frame.head(29)
    short_result, short_diagnostics = scoring.residualize_candidate_rank(
        short, "raw_rank", "residual", "residual_rank"
    )
    assert short_result["residual"].null_count() == 29
    assert short_result["residual_rank"].null_count() == 29
    assert short_diagnostics["dates"][0]["status"] == "insufficient_cross_section"


def test_selection_requires_exactly_two_frozen_weighted_alternatives() -> None:
    assert config.CANDIDATE_WEIGHT == 0.05
    assert config.NEW_VARIANTS == (
        "ret_skew_raw_w0p05",
        "ret_skew_residual_w0p05",
    )
    with pytest.raises(ValueError, match="exactly the two"):
        scoring.select_incremental_risk_return([])
    unknown = _two_points(residual={"variant": "ret_skew_other_w0p05"})
    with pytest.raises(ValueError, match="exactly the two"):
        scoring.select_incremental_risk_return(unknown)


@pytest.mark.parametrize(
    ("field", "reason"),
    [
        ("mean_incremental_excess_annual", "mean_incremental_excess_not_positive"),
        ("compounded_incremental_return", "compounded_incremental_return_not_positive"),
    ],
)
@pytest.mark.parametrize("bad_value", [None, float("nan"), float("inf"), True, 0.0, -0.01])
def test_invalid_return_inputs_are_ineligible_not_zero_filled(
    field: str, reason: str, bad_value: float | bool | None
) -> None:
    points = _two_points(raw={field: bad_value})
    selection = scoring.select_incremental_risk_return(points)
    assert selection["selected_variant"] == config.NEW_VARIANTS[1]
    failed = selection["points"][0]
    assert failed["selection_eligible"] is False
    assert reason in failed["exclusion_reasons"]


@pytest.mark.parametrize(
    ("field", "reason"),
    [
        ("mean_incremental_sharpe", "mean_incremental_sharpe_missing_or_nonfinite"),
        ("worst_fold_max_drawdown", "worst_fold_max_drawdown_missing_or_nonfinite"),
    ],
)
@pytest.mark.parametrize("bad_value", [None, float("nan"), float("inf"), True])
def test_missing_risk_dimensions_are_ineligible_not_zero_filled(
    field: str, reason: str, bad_value: float | bool | None
) -> None:
    points = _two_points(raw={field: bad_value})
    selection = scoring.select_incremental_risk_return(points)
    assert selection["selected_variant"] == config.NEW_VARIANTS[1]
    failed = selection["points"][0]
    assert failed["selection_eligible"] is False
    assert reason in failed["exclusion_reasons"]


def test_negative_single_fold_sharpe_is_disclosure_only_not_veto() -> None:
    points = _two_points(
        raw={"min_incremental_sharpe": -9.0},
        residual={"min_incremental_sharpe": -100.0},
    )
    selection = scoring.select_incremental_risk_return(points)
    assert selection["eligible_points"] == list(config.NEW_VARIANTS)
    assert selection["selected_variant"] == config.NEW_VARIANTS[0]
    assert all(
        not any("min_incremental_sharpe" in reason for reason in point["exclusion_reasons"])
        for point in selection["points"]
    )
    assert scoring.selection_protocol()["min_incremental_sharpe_role"] == (
        "disclosure_only_no_veto"
    )


def test_negative_incremental_returns_have_no_winner() -> None:
    points = _two_points(
        raw={"mean_incremental_excess_annual": -0.1},
        residual={"compounded_incremental_return": -0.1},
    )
    selection = scoring.select_incremental_risk_return(points)
    assert selection["eligible_points"] == []
    assert selection["selected_variant"] is None
    assert selection["no_winner_reason"] == "no_point_passed_incremental_eligibility"
    assert selection["validation_confirmation"] == {
        "selected_variant": None,
        "validation_confirmed": False,
        "not_run_as_confirmation": True,
        "status": "not_run",
        "reselect_performed": False,
    }


def test_pareto_then_return_first_ranking_keeps_tradeoff_point() -> None:
    points = _two_points(
        raw={
            "mean_incremental_excess_annual": 0.20,
            "compounded_incremental_return": 0.03,
            "mean_incremental_sharpe": 0.2,
            "worst_fold_max_drawdown": -0.30,
        },
        residual={
            "mean_incremental_excess_annual": 0.10,
            "compounded_incremental_return": 0.04,
            "mean_incremental_sharpe": 0.8,
            "worst_fold_max_drawdown": -0.20,
        },
    )
    selection = scoring.select_incremental_risk_return(points)
    assert set(selection["risk_return_pareto_frontier"]) == set(config.NEW_VARIANTS)
    assert selection["selected_variant"] == config.NEW_VARIANTS[0]
    assert selection["ranking_within_frontier"][0] == {
        "variant": config.NEW_VARIANTS[0],
        "rank": 1,
    }


def test_dominated_alternative_is_removed_before_ranking() -> None:
    points = _two_points(
        raw={
            "mean_incremental_excess_annual": 0.20,
            "compounded_incremental_return": 0.04,
            "mean_incremental_sharpe": 0.5,
            "worst_fold_max_drawdown": -0.20,
        },
        residual={
            "mean_incremental_excess_annual": 0.10,
            "compounded_incremental_return": 0.03,
            "mean_incremental_sharpe": 0.3,
            "worst_fold_max_drawdown": -0.30,
        },
    )
    selection = scoring.select_incremental_risk_return(points)
    assert selection["risk_return_pareto_frontier"] == [config.NEW_VARIANTS[0]]
    assert selection["selected_variant"] == config.NEW_VARIANTS[0]


def test_stable_tie_break_uses_frozen_variant_order_and_does_not_mutate_input() -> None:
    raw = _point(config.NEW_VARIANTS[0])
    residual = _point(config.NEW_VARIANTS[1])
    points = [residual, raw]
    selection = scoring.select_incremental_risk_return(points)
    assert selection["selected_variant"] == config.NEW_VARIANTS[0]
    assert selection["ranking_within_frontier"][0]["variant"] == config.NEW_VARIANTS[0]
    assert [point["variant"] for point in points] == [config.NEW_VARIANTS[1], config.NEW_VARIANTS[0]]
    assert "selection_eligible" not in raw
    assert "selection_eligible" not in residual


def test_selection_protocol_is_canonical_and_uses_only_return_eligibility() -> None:
    protocol = scoring.selection_protocol()
    assert protocol["eligibility"] == {
        "mean_incremental_excess_annual": ">0",
        "compounded_incremental_return": ">0",
        "missing": "ineligible_not_zero",
    }
    assert protocol["pareto_dimensions"] == [
        "mean_incremental_excess_annual",
        "mean_incremental_sharpe",
        "worst_fold_max_drawdown",
    ]
    assert protocol["ranking"][-1] == "frozen_order_asc"
    assert protocol["validation_used_for_selection"] is False
    assert protocol["recent_used_for_selection"] is False
    assert scoring.select_incremental_risk_return(_two_points())["selection_protocol_sha256"] == (
        scoring.canonical_sha256(protocol)
    )
