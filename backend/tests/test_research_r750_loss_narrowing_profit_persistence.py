from __future__ import annotations

import importlib.util
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import polars as pl
import pytest
from polars.testing import assert_frame_equal

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r750_loss_narrowing_profit_persistence.py"
B5 = "b5_loss_narrowing"
B6 = "b6_profit_persistence"
Q22 = (date(2022, 3, 31), date(2022, 6, 30), date(2022, 9, 30), date(2022, 12, 31))
Q23 = (date(2023, 3, 31), date(2023, 6, 30), date(2023, 9, 30), date(2023, 12, 31))
Q24 = (date(2024, 3, 31), date(2024, 6, 30), date(2024, 9, 30), date(2024, 12, 31))
CORE_COLUMNS = tuple(f"core_rank_{i}" for i in range(13))
FOLDS = ("f1", "f2", "f3")


@pytest.fixture(scope="module")
def runner() -> Any:
    spec = importlib.util.spec_from_file_location("r750_synthetic_test", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _income(
    rows: list[tuple[date, float | None]],
    *,
    announcements: dict[date, date | None] | None = None,
    symbol: str = "A",
) -> pl.DataFrame:
    return pl.DataFrame({
        "symbol": [symbol] * len(rows),
        "period_end": pl.Series([p for p, _ in rows], dtype=pl.Date),
        "announce_date": pl.Series(
            [(announcements or {}).get(p) for p, _ in rows], dtype=pl.Date
        ),
        "operating_profit": pl.Series([v for _, v in rows], dtype=pl.Float64),
    })


def _balance(
    rows: list[tuple[date, float | None]],
    *,
    announcements: dict[date, date | None] | None = None,
    symbol: str = "A",
) -> pl.DataFrame:
    return _income(rows, announcements=announcements, symbol=symbol).rename(
        {"operating_profit": "total_assets"}
    )


def _row(events: pl.DataFrame, period: date, symbol: str = "A") -> dict[str, Any]:
    row = events.filter((pl.col("period_end") == period) & (pl.col("symbol") == symbol))
    assert row.height == 1
    return row.row(0, named=True)


def _loss_sources() -> tuple[pl.DataFrame, pl.DataFrame]:
    # Q1 loss=20/100, Q2 loss=(30-20)/200: narrowing=0.20-0.05.
    return (
        _income([(Q23[0], -20.0), (Q23[1], -30.0)]),
        _balance([(Q22[0], 100.0), (Q22[1], 200.0)]),
    )


def _persistence_sources() -> tuple[pl.DataFrame, pl.DataFrame]:
    # Single-quarter profits: 2022=(10,20,30), 2023=(20,40,60).
    # With lagged assets=100, the three g values are (0.1,0.2,0.3).
    return (
        _income([
            (Q22[0], 10.0), (Q22[1], 30.0), (Q22[2], 60.0),
            (Q23[0], 20.0), (Q23[1], 60.0), (Q23[2], 120.0),
        ]),
        _balance([(Q22[0], 100.0), (Q22[1], 100.0), (Q22[2], 100.0)]),
    )


def _grid(days: list[date], symbols: tuple[str, ...] = ("A",)) -> pl.DataFrame:
    return pl.DataFrame([
        {"date": day, "symbol": symbol} for day in days for symbol in symbols
    ])


def _score_frame(b5: list[float | None], b6: list[float | None]) -> pl.DataFrame:
    assert len(b5) == len(b6)
    return pl.DataFrame({
        "date": [date(2024, 1, 2)] * len(b5),
        "symbol": [f"S{i}" for i in range(len(b5))],
        B5: pl.Series(b5, dtype=pl.Float64),
        B6: pl.Series(b6, dtype=pl.Float64),
    }).with_columns(
        *(pl.lit(0.6).alias(column) for column in CORE_COLUMNS),
        pl.lit(0.8).alias("_r657_rank_cash_quality_residual"),
        # Core numerator=7.8, cash numerator=0.2, total weight=13.25.
        pl.lit(100.0 * 8.0 / 13.25).alias("static13_cq"),
    )


def _point(
    variant: str,
    *,
    excess: tuple[Any, Any, Any] = (0.03, 0.02, 0.01),
    total: tuple[Any, Any, Any] = (0.06, 0.05, 0.04),
    control: tuple[Any, Any, Any] = (0.01, 0.01, 0.01),
    sharpe: tuple[Any, Any, Any] = (0.2, 0.2, 0.2),
    drawdown: tuple[Any, Any, Any] = (-0.2, -0.1, -0.15),
) -> dict[str, Any]:
    return {
        "variant": variant,
        "fold_incremental_excess_annual": dict(zip(FOLDS, excess, strict=True)),
        "fold_candidate_total_return": dict(zip(FOLDS, total, strict=True)),
        "fold_control_total_return": dict(zip(FOLDS, control, strict=True)),
        "fold_incremental_sharpe": dict(zip(FOLDS, sharpe, strict=True)),
        "fold_candidate_max_drawdown": dict(zip(FOLDS, drawdown, strict=True)),
    }


def test_quarterly_profit_uses_same_year_adjacent_ytd_and_q1_reset(runner: Any) -> None:
    income = _income([
        (Q22[3], 100.0), (Q23[0], 10.0), (Q23[1], 30.0),
        (Q23[3], 100.0), (Q24[0], 7.0), (Q24[2], 40.0),
    ])
    events = runner.quarterly_events(income, _balance([(Q22[0], 100.0)]))
    assert events["period_end"].to_list() == [p for p, _ in [
        (Q22[3], 100.0), (Q23[0], 10.0), (Q23[1], 30.0),
        (Q23[3], 100.0), (Q24[0], 7.0), (Q24[2], 40.0),
    ]]
    assert events["_q_op"].to_list() == [None, 10.0, 20.0, None, 7.0, None]


def test_b5_hand_calculation_does_not_require_last_year_profit(runner: Any) -> None:
    income, balance = _loss_sources()
    events = runner.quarterly_events(income, balance)
    row = _row(events, Q23[1])
    assert row["_q_op"] == -10.0
    assert row["_g"] is None
    assert row[B5] == pytest.approx(0.15)
    assert row[B6] is None


@pytest.mark.parametrize(
    ("q1_ytd", "q2_ytd", "expected"),
    [(-10.0, -50.0, -0.1), (-20.0, -60.0, 0.0),
     (-20.0, -15.0, None), (20.0, 10.0, None),
     (0.0, -10.0, None), (-10.0, -10.0, None)],
)
def test_b5_keeps_narrowing_widening_and_only_strict_two_loss_state(
    runner: Any, q1_ytd: float, q2_ytd: float, expected: float | None,
) -> None:
    _, balance = _loss_sources()
    row = _row(runner.quarterly_events(
        _income([(Q23[0], q1_ytd), (Q23[1], q2_ytd)]), balance
    ), Q23[1])
    if expected is None:
        assert row[B5] is None
    else:
        assert row[B5] == pytest.approx(expected)


@pytest.mark.parametrize("bad", [None, 0.0, -1.0, float("nan"), float("inf"), -float("inf")])
@pytest.mark.parametrize("period", [Q22[0], Q22[1]])
def test_b5_requires_both_exact_lagged_positive_finite_assets(
    runner: Any, bad: float | None, period: date,
) -> None:
    income, balance = _loss_sources()
    balance = balance.with_columns(
        pl.when(pl.col("period_end") == period).then(pl.lit(bad, dtype=pl.Float64))
        .otherwise(pl.col("total_assets")).alias("total_assets")
    )
    row = _row(runner.quarterly_events(income, balance), Q23[1])
    assert row[B5] is None
    assert row["_b5_available"] == date(2023, 9, 3)
    assert row["_b5_effective"] == date(2023, 9, 4)


@pytest.mark.parametrize("bad", [None, float("nan"), float("inf"), -float("inf")])
def test_nonfinite_income_cannot_create_quarterly_profit_or_candidate(
    runner: Any, bad: float | None,
) -> None:
    _, balance = _loss_sources()
    events = runner.quarterly_events(_income([(Q23[0], bad), (Q23[1], -30.0)]), balance)
    assert events["_q_op"].to_list() == [None, None]
    assert events[B5].to_list() == [None, None]
    assert events[B6].to_list() == [None, None]


def test_b5_cannot_bridge_missing_quarter_or_substitute_nearby_assets(runner: Any) -> None:
    income = _income([(Q23[0], -20.0), (Q23[2], -40.0)])
    balance = _balance([(Q22[0], 100.0), (Q22[1], 200.0), (Q22[2], 300.0)])
    assert _row(runner.quarterly_events(income, balance), Q23[2])[B5] is None
    income, _ = _loss_sources()
    wrong_asset_periods = _balance([(Q22[0], 100.0), (Q22[2], 200.0)])
    assert _row(runner.quarterly_events(income, wrong_asset_periods), Q23[1])[B5] is None


def test_b6_is_three_quarter_minimum_of_yoy_profit_over_lagged_assets(runner: Any) -> None:
    income, balance = _persistence_sources()
    events = runner.quarterly_events(income, balance)
    assert [_row(events, p)["_g"] for p in Q23[:3]] == pytest.approx([0.1, 0.2, 0.3])
    assert _row(events, Q23[1])[B6] is None
    assert _row(events, Q23[2])[B6] == pytest.approx(0.1)


@pytest.mark.parametrize(
    ("current_ytd", "assets", "expected"),
    [([20.0, 30.0, 120.0], [100.0, 200.0, 300.0], -0.05),
     ([0.0, 0.0, 0.0], [100.0, 100.0, 100.0], -0.3)],
)
def test_b6_keeps_true_minimum_for_cross_zero_and_all_negative_windows(
    runner: Any, current_ytd: list[float], assets: list[float], expected: float,
) -> None:
    income = _income([
        (Q22[0], 10.0), (Q22[1], 30.0), (Q22[2], 60.0),
        *zip(Q23[:3], current_ytd, strict=True),
    ])
    balance = _balance(list(zip(Q22[:3], assets, strict=True)))
    assert _row(runner.quarterly_events(income, balance), Q23[2])[B6] == pytest.approx(expected)


@pytest.mark.parametrize("missing_period", Q22[:3])
def test_b6_requires_every_g_and_does_not_skip_null_in_min(
    runner: Any, missing_period: date,
) -> None:
    income, balance = _persistence_sources()
    balance = balance.filter(pl.col("period_end") != missing_period)
    events = runner.quarterly_events(income, balance)
    assert _row(events, Q23[2])[B6] is None
    assert _row(events, Q23[2])["_b6_effective"] == date(2023, 11, 4)


def test_b6_exact_quarter_window_cannot_use_prior_available_g(runner: Any) -> None:
    income, balance = _persistence_sources()
    income = pl.concat([income, _income([(Q24[0], 30.0), (Q24[1], 90.0)])])
    balance = pl.concat([balance, _balance([(Q23[0], 100.0), (Q23[1], 100.0)])])
    events = runner.quarterly_events(income, balance)
    assert _row(events, Q23[2])["_g"] == pytest.approx(0.3)
    assert _row(events, Q24[0])["_g"] == pytest.approx(0.1)
    assert _row(events, Q24[1])["_g"] == pytest.approx(0.2)
    assert _row(events, Q24[1])[B6] is None  # Missing actual 2023Q4 income report.
    assert Q23[3] not in events["period_end"].to_list()


def test_announcement_normalization_and_actual_ytd_dependency_dates(runner: Any) -> None:
    income = _income(
        [(Q23[0], -20.0), (Q23[1], -30.0)],
        announcements={Q23[0]: date(2023, 4, 28), Q23[1]: date(2023, 8, 15)},
    )
    _, balance = _loss_sources()
    events = runner.quarterly_events(income, balance)
    assert _row(events, Q23[0])["_q_available"] == date(2023, 4, 28)
    row = _row(events, Q23[1])
    assert row["_q_available"] == date(2023, 8, 15)
    assert row["_b5_available"] == date(2023, 9, 3)
    assert row["_b5_effective"] == date(2023, 9, 4)
    invalid_dates = income.with_columns(pl.Series(
        "announce_date", [Q23[0], date(2023, 9, 5)], dtype=pl.Date
    ))
    normalized = runner.quarterly_events(invalid_dates, balance)
    assert normalized["_q_available"].to_list() == [date(2023, 5, 3), date(2023, 9, 3)]


def test_daily_attachment_adds_one_day_once_and_uses_supplied_trading_grid(runner: Any) -> None:
    income, balance = _loss_sources()
    events = runner.quarterly_events(income, balance)
    daily = runner.attach_daily_factors(
        _grid([date(2023, 9, 1), date(2023, 9, 4), date(2023, 9, 5)]), events
    )
    assert daily[B5].to_list() == [None, pytest.approx(0.15), pytest.approx(0.15)]
    assert daily["_b5_period_end"].to_list() == [Q23[0], Q23[1], Q23[1]]
    income, balance = _persistence_sources()
    events = runner.quarterly_events(income, balance)
    row = _row(events, Q23[2])
    assert row["_b6_available"] == date(2023, 11, 3)
    assert row["_b6_effective"] == date(2023, 11, 4)  # Saturday gate, not a fabricated session.
    daily = runner.attach_daily_factors(_grid([date(2023, 11, 3), date(2023, 11, 6)]), events)
    assert daily[B6].to_list() == [None, pytest.approx(0.1)]


def test_turnaround_actual_report_null_clears_loss_signal_and_is_not_filtered(runner: Any) -> None:
    income, balance = _loss_sources()
    income = pl.concat([income, _income([(Q23[2], -25.0)])])  # Q3 itself earns +5.
    events = runner.quarterly_events(income, balance)
    row = _row(events, Q23[2])
    assert row["_q_op"] == 5.0
    assert row[B5] is None
    assert row["_b5_effective"] == date(2023, 11, 4)
    daily = runner.attach_daily_factors(_grid([date(2023, 11, 3), date(2023, 11, 6)]), events)
    assert daily[B5].to_list() == [pytest.approx(0.15), None]
    assert daily["_b5_period_end"].to_list() == [Q23[1], Q23[2]]


def test_absent_report_creates_no_synthetic_event_or_staleness_ttl(runner: Any) -> None:
    income, balance = _loss_sources()
    events = runner.quarterly_events(income, balance)
    assert events.height == 2
    daily = runner.attach_daily_factors(_grid([date(2023, 9, 4), date(2026, 11, 5)]), events)
    assert daily[B5].to_list() == pytest.approx([0.15, 0.15])
    assert daily["_b5_period_end"].to_list() == [Q23[1], Q23[1]]


@pytest.mark.parametrize("late_old", [False, True])
def test_latest_null_period_wins_same_day_and_late_old_report_cannot_restore_value(
    runner: Any, late_old: bool,
) -> None:
    income, balance = _loss_sources()
    events = runner.quarterly_events(income, balance).with_columns(
        pl.when(pl.col("period_end") == Q23[0]).then(pl.lit(0.9))
        .otherwise(None).alias(B5),
        pl.when(pl.col("period_end") == Q23[0]).then(pl.lit(0.8))
        .otherwise(None).alias(B6),
    )
    for prefix in ("b5", "b6"):
        old_date = date(2023, 9, 6) if late_old else date(2023, 9, 3)
        events = events.with_columns(
            pl.when(pl.col("period_end") == Q23[0]).then(pl.lit(old_date))
            .otherwise(pl.lit(date(2023, 9, 3))).alias(f"_{prefix}_available"),
        ).with_columns(
            (pl.col(f"_{prefix}_available") + timedelta(days=1))
            .alias(f"_{prefix}_effective")
        )
    daily = runner.attach_daily_factors(_grid([date(2023, 9, 4), date(2023, 9, 7)]), events.reverse())
    for factor, prefix in ((B5, "b5"), (B6, "b6")):
        assert daily[factor].to_list() == [None, None]
        assert daily[f"_{prefix}_period_end"].to_list() == [Q23[1], Q23[1]]


def test_source_order_and_other_symbols_cannot_change_quarterly_values(runner: Any) -> None:
    income_a, balance_a = _loss_sources()
    income_b = _income([(Q23[0], -40.0), (Q23[1], -60.0)], symbol="B")
    balance_b = _balance([(Q22[0], 100.0), (Q22[1], 200.0)], symbol="B")
    income = pl.concat([income_a, income_b])
    balance = pl.concat([balance_a, balance_b])
    expected = runner.quarterly_events(income, balance).sort(["symbol", "period_end"])
    actual = runner.quarterly_events(income.reverse(), balance.reverse()).sort(["symbol", "period_end"])
    assert_frame_equal(actual, expected)
    assert _row(actual, Q23[1], "A")[B5] == pytest.approx(0.15)
    assert _row(actual, Q23[1], "B")[B5] == pytest.approx(0.3)


def test_rank_n5_average_ties_and_independent_fixed_weight_injections(runner: Any) -> None:
    panel = _score_frame([-2.0, 1.0, 1.0, 3.0, 5.0], [5.0, 3.0, 1.0, 1.0, -2.0])
    scored = runner.add_candidate_scores(panel, core_columns=CORE_COLUMNS)
    for factor, ranks in ((B5, [0.2, 0.5, 0.5, 0.8, 1.0]),
                          (B6, [1.0, 0.8, 0.5, 0.5, 0.2])):
        assert scored[runner.RANKS[factor]].to_list() == pytest.approx(ranks)
        assert scored[runner.CANDIDATES[factor]].to_list() == pytest.approx([
            100.0 * (8.0 + 0.05 * rank) / 13.30 for rank in ranks
        ])
    assert_frame_equal(scored.select(panel.columns), panel)


def test_rank_n1_nonfinite_and_all_missing_keep_exact_control(runner: Any) -> None:
    panel = _score_frame([float("nan"), float("inf"), -float("inf"), None, -2.0], [None] * 5)
    scored = runner.add_candidate_scores(panel, core_columns=CORE_COLUMNS)
    assert scored[runner.RANKS[B5]].to_list() == [None, None, None, None, 1.0]
    assert scored[runner.RANKS[B6]].to_list() == [None] * 5
    control = panel["static13_cq"].to_list()
    assert scored[runner.CANDIDATES[B5]].head(4).to_list() == control[:4]
    assert scored[runner.CANDIDATES[B6]].to_list() == control
    assert scored[runner.CANDIDATES[B5]][4] == pytest.approx(100.0 * 8.05 / 13.30)


def test_all_tied_rank_is_average_rank_over_n_without_30_stock_gate(runner: Any) -> None:
    scored = runner.add_candidate_scores(_score_frame([7.0] * 5, [None] * 5), core_columns=CORE_COLUMNS)
    assert scored[runner.RANKS[B5]].to_list() == pytest.approx([0.6] * 5)


def test_candidate_missing_does_not_add_denominator_when_core_or_cash_missing(runner: Any) -> None:
    panel = _score_frame([None], [1.0]).with_columns(
        pl.lit(None, dtype=pl.Float64).alias(CORE_COLUMNS[0]),
        pl.lit(None, dtype=pl.Float64).alias("_r657_rank_cash_quality_residual"),
        pl.lit(60.0).alias("static13_cq"),
    )
    scored = runner.add_candidate_scores(panel, core_columns=CORE_COLUMNS)
    assert scored[runner.CANDIDATES[B5]][0] == 60.0
    assert scored[runner.CANDIDATES[B6]][0] == pytest.approx(100.0 * (7.2 + 0.05) / 12.05)


def test_candidate_injection_rejects_control_reconstruction_mismatch(runner: Any) -> None:
    panel = _score_frame([1.0], [1.0]).with_columns(
        (pl.col("static13_cq") + 0.01).alias("static13_cq")
    )
    with pytest.raises((ValueError, RuntimeError), match=r"(?i)control"):
        runner.add_candidate_scores(panel, core_columns=CORE_COLUMNS)


def test_no_base_score_cannot_be_rescued_by_a_candidate_alone(runner: Any) -> None:
    panel = _score_frame([1.0], [1.0]).with_columns(
        *(pl.lit(None, dtype=pl.Float64).alias(column) for column in CORE_COLUMNS),
        pl.lit(None, dtype=pl.Float64).alias("_r657_rank_cash_quality_residual"),
        pl.lit(None, dtype=pl.Float64).alias("static13_cq"),
    )
    scored = runner.add_candidate_scores(panel, core_columns=CORE_COLUMNS)
    for candidate in runner.CANDIDATES.values():
        assert scored[candidate][0] is None


def test_run_grid_has_36_unique_paths_and_fixed_two_candidate_order(runner: Any) -> None:
    rows = runner.run_rows()
    assert len(rows) == 36
    assert len({(row["variant"], row["window"], row["cost"]) for row in rows}) == 36
    assert list(runner.CANDIDATES) == [B5, B6]
    for variant in (runner.CONTROL, *runner.CANDIDATES.values()):
        paths = {(row["window"], row["cost"]) for row in rows if row["variant"] == variant}
        assert paths == {
            *((window, "2x") for window in ("f1", "f2", "f3", "train", "validation", "recent", "full")),
            *((window, "3x") for window in ("train", "validation", "recent", "full")),
            ("full", "5x"),
        }


def test_selection_requires_both_return_criteria_and_allows_negative_fold_or_low_sharpe(
    runner: Any,
) -> None:
    b5, b6 = runner.CANDIDATES[B5], runner.CANDIDATES[B6]
    negative_compound = _point(b5, total=(0.0, 0.0, 0.0))
    positive = _point(
        b6, excess=(-0.01, 0.03, 0.04), total=(-0.1, 0.2, 0.1),
        sharpe=(-5.0, -4.0, -3.0), drawdown=(-0.9, -0.8, -0.7),
    )
    result = runner.select_candidates([negative_compound, positive])
    assert result["selected_variant"] == b6
    points = {point["variant"]: point for point in result["points"]}
    assert points[b5]["eligible"] is False
    assert points[b6]["eligible"] is True
    assert points[b6]["mean_incremental_excess_annual"] == pytest.approx(0.02)
    assert points[b6]["compounded_incremental_return"] == pytest.approx(0.9 * 1.2 * 1.1 - 1.01**3)


@pytest.mark.parametrize("excess", [(-0.01, -0.01, -0.01), (0.0, 0.0, 0.0)])
def test_no_eligible_candidate_does_not_choose_least_bad(runner: Any, excess: tuple[float, ...]) -> None:
    points = [_point(variant, excess=excess) for variant in runner.CANDIDATES.values()]
    result = runner.select_candidates(points)
    assert result["selected_variant"] is None
    assert result["pareto_frontier"] == []
    assert all(point["eligible"] is False for point in result["points"])


@pytest.mark.parametrize("field", [
    "fold_incremental_excess_annual", "fold_candidate_total_return", "fold_control_total_return",
])
@pytest.mark.parametrize("bad", [None, True, float("nan"), float("inf"), -float("inf")])
def test_selection_does_not_coerce_bool_missing_or_nonfinite_return_inputs(
    runner: Any, field: str, bad: Any,
) -> None:
    point = _point(runner.CANDIDATES[B5])
    point[field]["f2"] = bad
    result = runner.select_candidates([point])
    assert result["selected_variant"] is None
    assert result["points"][0]["eligible"] is False


@pytest.mark.parametrize("field", ["fold_incremental_excess_annual", "fold_candidate_total_return"])
def test_derived_nonfinite_return_criterion_is_ineligible(runner: Any, field: str) -> None:
    point = _point(runner.CANDIDATES[B5])
    point[field] = dict.fromkeys(FOLDS, 1e308)
    result = runner.select_candidates([point])
    assert result["selected_variant"] is None
    assert result["points"][0]["eligible"] is False


class _ForbiddenMetric:
    def __float__(self) -> float:
        raise AssertionError("selection read a non-training metric")

    def __add__(self, other: Any) -> Any:
        raise AssertionError("selection aggregated a non-training metric")

    __radd__ = __add__


def test_selection_reads_exact_training_folds_not_validation_continuous_train_or_stress(
    runner: Any,
) -> None:
    b5, b6 = runner.CANDIDATES[B5], runner.CANDIDATES[B6]
    points = [_point(b5), _point(b6, excess=(0.01, 0.01, 0.01))]
    expected = runner.select_candidates(points)["selected_variant"]
    assert expected == b5
    for point in points:
        for key in tuple(point):
            if key.startswith("fold_"):
                point[key].update(dict.fromkeys(
                    ("validation", "train", "full", "recent", "3x", "5x"), _ForbiddenMetric()
                ))
        point.update(dict.fromkeys(("validation", "recent", "full", "3x", "5x"), _ForbiddenMetric()))
    assert runner.select_candidates(points)["selected_variant"] == expected


def test_pareto_removes_dominated_point_before_compound_tiebreak(runner: Any) -> None:
    b5, b6 = runner.CANDIDATES[B5], runner.CANDIDATES[B6]
    dominated = _point(b5, total=(0.5, 0.5, 0.5), sharpe=(0.1, 0.1, 0.1))
    dominating = _point(b6, total=(0.02, 0.02, 0.02), sharpe=(0.3, 0.3, 0.3))
    result = runner.select_candidates([dominated, dominating])
    assert result["pareto_frontier"] == [b6]
    assert result["selected_variant"] == b6


def test_unknown_incremental_sharpe_is_eligible_and_sorts_after_known_negative(runner: Any) -> None:
    b5, b6 = runner.CANDIDATES[B5], runner.CANDIDATES[B6]
    unknown = _point(b5, sharpe=(None, None, None))
    known = _point(b6, sharpe=(-10.0, -10.0, -10.0))
    alone = runner.select_candidates([unknown])
    assert alone["selected_variant"] == b5
    assert alone["points"][0]["mean_incremental_sharpe"] is None
    assert runner.select_candidates([unknown, known])["selected_variant"] == b6


def test_pareto_nondominated_tie_uses_compound_then_frozen_candidate_order(runner: Any) -> None:
    b5, b6 = runner.CANDIDATES[B5], runner.CANDIDATES[B6]
    lower_compound = _point(b5, total=(0.03, 0.03, 0.03))
    higher_compound = _point(b6, total=(0.04, 0.04, 0.04))
    result = runner.select_candidates([lower_compound, higher_compound])
    assert set(result["pareto_frontier"]) == {b5, b6}
    assert result["selected_variant"] == b6
    equal = runner.select_candidates([_point(b6), _point(b5)])
    assert equal["selected_variant"] == b5


class _GuardedRuns(dict[str, Any]):
    def __init__(self, *args: Any, allowed: set[str], **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.allowed = allowed

    def __getitem__(self, key: str) -> Any:
        assert key in self.allowed, f"confirmation read an unselected run: {key}"
        return super().__getitem__(key)

    def get(self, key: str, default: Any = None) -> Any:
        assert key in self.allowed, f"confirmation read an unselected run: {key}"
        return super().get(key, default)


def test_no_winner_does_not_read_any_validation_run(runner: Any) -> None:
    result = runner.validation_confirmation({"selected_variant": None}, _GuardedRuns(allowed=set()))
    assert result["selected_variant"] is None
    assert result["validation_confirmed"] is False
    assert result["status"] == "not_run_as_confirmation"


@pytest.mark.parametrize(
    ("candidate_excess", "control_excess", "confirmed"),
    [(0.01, 0.0, True), (0.01, 0.01, False), (0.0, -0.1, False),
     (-0.01, -0.1, False), (None, -0.1, False), (True, 0.0, False),
     (float("nan"), 0.0, False), (0.01, float("inf"), False)],
)
def test_validation_only_confirms_training_winner_with_two_strict_positive_terms(
    runner: Any, candidate_excess: Any, control_excess: Any, confirmed: bool,
) -> None:
    selected = runner.CANDIDATES[B5]
    selected_key = f"{selected}|validation|2x"
    control_key = f"{runner.CONTROL}|validation|2x"
    runs = _GuardedRuns({
        selected_key: {"profile": {"annualized_excess": candidate_excess}},
        control_key: {"profile": {"annualized_excess": control_excess}},
        f"{runner.CANDIDATES[B6]}|validation|2x": _ForbiddenMetric(),
        f"{selected}|recent|2x": _ForbiddenMetric(),
    }, allowed={selected_key, control_key})
    result = runner.validation_confirmation({"selected_variant": selected}, runs)
    assert result["selected_variant"] == selected
    assert result["validation_confirmed"] is confirmed
    assert result["status"] == ("confirmed_positive" if confirmed else "not_confirmed")


def test_strict_selection_requires_both_frozen_candidates(runner: Any) -> None:
    with pytest.raises(ValueError, match=r"requires both candidates"):
        runner.select_candidates([_point(runner.CANDIDATES[B5])], strict=True)
    both = runner.select_candidates([_point(v) for v in runner.CANDIDATES.values()], strict=True)
    assert both["selected_variant"] in runner.CANDIDATES.values()


def test_validation_result_exposes_not_run_and_reselect_fields(runner: Any) -> None:
    result = runner.validation_confirmation({"selected_variant": None}, {})
    assert result["not_run_as_confirmation"] is True
    assert result["reselect_performed"] is False
    assert result["validation_window_status"] == "disclosure_only_not_confirmation"
