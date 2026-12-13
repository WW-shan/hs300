import sys
from datetime import date
from math import exp
from pathlib import Path

import polars as pl
import pytest
from polars.testing import assert_frame_equal

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "scripts"))
import research_r699_month_open as r


def _quotes(n=30, sessions=11):
    rows = [(date(2022, 12, 30), str(i), 1.0, 1.0) for i in range(n)]
    market = extra = 0.0
    for m, rate in enumerate([1, 2, 3, 4, 6, 7, 8, 40, -30, 1, 2, 3, 4, 5], 1):
        for d in range(1, sessions + 1):
            day = date(2023 + (m - 1) // 12, (m - 1) % 12 + 1, d)
            market += 0.008 if d <= 3 else -0.002
            extra += 0.001 * (rate + (1, 2, -3)[d - 1] if d <= 3 else -1)
            rows.extend(
                (day, str(i), exp(market + (extra if i == 0 else 0)), 1.0) for i in range(n)
            )
    return pl.DataFrame(rows, schema=["date", "symbol", "close", "volume"], orient="row")


def _at(frame, day=date(2023, 9, 1), symbol="0"):
    return (
        frame.filter((pl.col("date") == day) & (pl.col("symbol") == symbol))
        .select("_r699_months", "r699_raw")
        .row(0)
    )


def test_prior_month_median_common_move_and_future_invariance():
    q = _quotes()
    out = r.r699_feature_panel(q.reverse()).sort("date", "symbol")
    assert_frame_equal(
        out.select("date", "symbol"), q.select("date", "symbol").sort("date", "symbol")
    )
    assert _at(out, date(2023, 8, 11)) == (7, None)
    # Middle monthly spreads are 0.005 and 0.007. September is excluded.
    assert _at(out) == (8, pytest.approx(0.006))
    assert _at(out, date(2023, 9, 11)) == (8, pytest.approx(0.006))
    assert _at(out, symbol="1") == (8, pytest.approx(0.0))
    before = pl.col("date") <= date(2023, 9, 1)
    assert_frame_equal(
        out.filter(before),
        r.r699_feature_panel(q.filter(before)).sort("date", "symbol"),
    )


def test_missing_calendar_months_expire_instead_of_extending_history():
    d = pl.col("date")
    q = _quotes().filter((d < date(2023, 9, 1)) | ((d.dt.year() == 2024) & (d.dt.day() == 1)))
    out = r.r699_feature_panel(q)
    assert _at(out, date(2024, 1, 1)) == (8, pytest.approx(0.006))
    assert _at(out, date(2024, 2, 1)) == (7, None)


@pytest.mark.parametrize("n,day", [(31, 2), (31, 6), (30, 2)])
def test_missing_opening_day_or_adjacent_pair_or_market_breadth(n, day):
    # Nine later sessions minus the gap and the next change leaves only seven.
    # With 30 names, losing one peer also removes the day for the whole pool.
    missing = (pl.col("date") == date(2023, 8, day)) & (
        pl.col("symbol") == ("0" if n == 31 else "1")
    )
    q = _quotes(n, sessions=12).filter(~missing)
    out = r.r699_feature_panel(q)
    assert _at(out) == (7, None)
    assert _at(out, symbol="2")[0] == (8 if n == 31 else 7)


@pytest.mark.parametrize(
    "field,bad",
    [
        ("close", 0.0),
        ("close", float("nan")),
        ("volume", -1.0),
        ("volume", float("inf")),
    ],
)
def test_valid_today_suffices_for_historical_signal(field, bad):
    hit = (pl.col("date") == date(2023, 9, 1)) & (pl.col("symbol") == "0")
    q = _quotes().with_columns(pl.when(hit).then(bad).otherwise(pl.col(field)).alias(field))
    out = r.r699_feature_panel(q)
    assert _at(out) == (8, None)
    assert _at(out, date(2023, 9, 2)) == (8, pytest.approx(0.006))
    assert _at(out, date(2023, 10, 1))[0] == 8


def test_private_adapter_and_score_spec():
    import research_r691_peer_amount_resilience as prior

    assert prior.engine.FACTOR_ID == "r691_raw"
    assert r.base.PREREG_PATH.name == "r699_month_open_preregistration.json"
    assert r.base._run == r._run
    spec = r.engine.candidate_spec()
    assert (
        spec["factor_id"],
        spec["factor_direction"],
        spec["factor_mode"],
        spec["candidate_weight"],
    ) == ("r699_raw", "high", "raw", 0.05)
    plan = r.engine.run_plan()
    assert plan["research_id"] == "R699"
    assert len(plan["new_runs"]) == len(plan["reuse_runs"]) == 12
    point = {
        "mean_incremental_excess_annual": 0.01,
        "compounded_incremental_return": 0.02,
        "min_incremental_sharpe": -1.0,
    }
    choose = r.adapter.select_candidate_increment
    assert choose(point)["selected_variant"] == r.CANDIDATE_VARIANT
    assert choose(point)["selection_policy"].startswith("r699_")
    assert not choose({**point, "compounded_incremental_return": 0})["selection_eligible"]
