import sys
from datetime import date, timedelta
from math import exp
from pathlib import Path

import polars as pl
import pytest
from polars.testing import assert_frame_equal

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "scripts"))
import research_r700_volume_response as r

_RESPONSES = {5: -0.03, 11: 0.01, 17: 0.09, 23: 0.05, 29: 0.02, 35: -0.04}


def _day(i):
    return date(2023, 1, 2) + timedelta(days=2 * i)


def _quotes(n=30, days=36, volumes=None):
    if volumes is None:
        volumes = dict.fromkeys(_RESPONSES, 2.0)
    moves = {}
    for e, response in _RESPONSES.items():
        moves.update({e: 0.08, e + 1: -0.01, e + 3: 0.04, e + 5: response - 0.03})
    rows = []
    prices = [1.0] * n
    for i in range(days):
        # Rotating winners keep the daily median at 0.003, even though most peers
        # beat that rate over five sessions. The event-day jump is excluded.
        winners = range(1, 13) if i % 2 else range(13, 25)
        for j in range(n):
            extra = moves.get(i, 0.0) if j == 0 else 0.01 * (j in winners)
            prices[j] *= exp(0.003 + extra)
            volume = volumes.get(i, 1.0) if j == 0 else 1.0
            rows.append((_day(i), str(j), prices[j], volume))
    return pl.DataFrame(rows, schema=["date", "symbol", "close", "volume"], orient="row")


def _row(i, symbol="0"):
    return (pl.col("date") == _day(i)) & (pl.col("symbol") == symbol)


def _at(out, i, symbol="0"):
    return out.filter(_row(i, symbol)).select("_r700_count", "r700_raw").row(0)


def _features(q):
    return (
        r.r700_feature_panel(q)
        .select("date", "symbol", "_r700_count", "r700_raw")
        .sort("date", "symbol")
    )


def test_fifth_session_completion_relative_log_return_and_future_isolation():
    q = _quotes(days=41)
    out = _features(q.reverse())
    assert_frame_equal(
        out.select("date", "symbol"), q.select("date", "symbol").sort("date", "symbol")
    )
    assert _at(out, 9) == (0, None)
    assert _at(out, 10) == (1, None)
    assert _at(out, 33) == (4, None)
    assert _at(out, 34) == (5, pytest.approx(0.02))
    assert _at(out, 39) == (5, pytest.approx(0.02))
    assert _at(out, 40) == (6, pytest.approx(0.015))
    assert _at(out, 34, "1") == (0, None)

    before = pl.col("date") < _day(34)
    assert_frame_equal(out.filter(before), _features(q.filter(before)))
    close = pl.col("close")
    shocked = _features(
        q.with_columns(pl.when(_row(34)).then(close * exp(-0.12)).otherwise(close).alias("close"))
    )
    assert_frame_equal(out.filter(before), shocked.filter(before))
    assert _at(shocked, 34) == (5, pytest.approx(0.01))


@pytest.mark.parametrize(
    "volumes,count", [({4: 2.0}, 0), ({0: 3.5, 5: 2.99}, 0), ({0: 3.5, 5: 3.0}, 1)]
)
def test_exactly_twice_the_prior_five_session_mean(volumes, count):
    out = _features(_quotes(days=12, volumes=volumes))
    assert _at(out, 11) == (count, None)


@pytest.mark.parametrize("lose_peer,first", [(False, 1), (True, 0)])
def test_cooldown_includes_day_five_even_if_first_response_is_invalid(lose_peer, first):
    # Both 10 and 11 qualify by volume. Ignoring 10 must not restart the cooldown.
    q = _quotes(days=17, volumes={5: 2.0, 10: 3.0, 11: 4.0})
    if lose_peer:
        q = q.filter(~_row(6, "1"))
    out = _features(q)
    assert _at(out, 15) == (first, None)
    assert _at(out, 16) == (first + 1, None)


@pytest.mark.parametrize(
    "n,symbol,missing,count",
    [(31, "0", 3, 0), (31, "0", 9, 0), (30, "1", 6, 0), (31, "1", 6, 1), (30, "1", 11, 0)],
)
def test_market_session_gaps_and_thirty_adjacent_pairs(n, symbol, missing, count):
    q = _quotes(n=n, days=14, volumes={6: 2.0}).filter(~_row(missing, symbol))
    out = _features(q)
    assert _at(out, 13) == (count, None)


@pytest.mark.parametrize(
    "i,field,bad",
    [
        (0, "close", 0.0),
        (2, "volume", -1.0),
        (5, "close", float("nan")),
        (5, "volume", float("inf")),
        (6, "volume", None),
        (8, "close", float("inf")),
        (10, "volume", 0.0),
    ],
)
def test_invalid_quote_in_lookback_event_or_followup(i, field, bad):
    q = _quotes(n=31, days=13, volumes={5: 2.0})
    q = q.with_columns(pl.when(_row(i)).then(bad).otherwise(pl.col(field)).alias(field))
    assert _at(_features(q), 12) == (0, None)


def test_current_quote_masks_only_raw_and_completed_events_expire_by_market_session():
    q = (
        _quotes(days=263, volumes={5: 2.0, 11: 2.0, 17: 2.0, 23: 2.0, 29: 2.0})
        .filter(~_row(80))
        .with_columns(
            pl.when(_row(40)).then(float("nan")).otherwise(pl.col("close")).alias("close"),
            pl.when(_row(42)).then(0.0).otherwise(pl.col("volume")).alias("volume"),
        )
    )
    out = _features(q)
    assert out.filter(_row(80)).is_empty()
    assert _at(out, 40) == _at(out, 42) == (5, None)
    assert _at(out, 41) == _at(out, 43) == (5, pytest.approx(0.02))
    # Completion 10 belongs to [10, 261] despite the missing quote at 80.
    assert _at(out, 261) == (5, pytest.approx(0.02))
    assert _at(out, 262) == (4, None)


def test_private_adapter_and_score_spec():
    import research_r691_peer_amount_resilience as prior

    assert prior.engine.FACTOR_ID == "r691_raw"
    assert r.base.PREREG_PATH.name == "r700_volume_response_preregistration.json"
    assert r.base._run == r._run
    spec = r.engine.candidate_spec()
    assert (
        spec["factor_id"],
        spec["factor_direction"],
        spec["factor_mode"],
        spec["candidate_weight"],
    ) == ("r700_raw", "high", "raw", 0.05)
    plan = r.engine.run_plan()
    assert plan["research_id"] == "R700"
    assert len(plan["new_runs"]) == len(plan["reuse_runs"]) == 12
    point = {
        "mean_incremental_excess_annual": 0.01,
        "compounded_incremental_return": 0.02,
        "min_incremental_sharpe": -1.0,
    }
    choose = r.adapter.select_candidate_increment
    assert choose(point)["selected_variant"] == r.CANDIDATE_VARIANT
    assert choose(point)["selection_policy"].startswith("r700_")
    assert not choose({**point, "compounded_incremental_return": 0})["selection_eligible"]
