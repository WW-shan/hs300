import sys
from datetime import date, timedelta
from math import log
from pathlib import Path

import polars as pl
import pytest
from polars.testing import assert_frame_equal

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "scripts"))
import research_r696_gap_recovery as r

REFERENCES = ["_r696_gap20", "_r696_day20", "_r696_up20", "_r696_mom20", "_r696_diff20"]


def _quote(day, opening=100.0, close=100.0, volume=1.0, symbol="a"):
    return (day, symbol, opening, close, volume)


def _panel(rows):
    return pl.DataFrame(
        rows,
        schema={
            "date": pl.Date,
            "symbol": pl.String,
            "open": pl.Float64,
            "close": pl.Float64,
            "volume": pl.Float64,
        },
        orient="row",
    )


def _month(month, pairs):
    # Reset the close to 100 with a flat open after every event. These resets
    # must not enter either side of a gap bucket.
    rows = [_quote(date(2024, month, 1))]
    for opening, close in pairs:
        rows.append(_quote(date(2024, month, len(rows) + 1), opening, close))
        rows.append(_quote(date(2024, month, len(rows) + 1), close))
    return rows


POSITIVE = [(99.5, 100.0), (100.5, 101.0)] * 3
NEGATIVE = [(99.5, 99.0), (100.5, 100.0)] * 3


def test_gap_bucket_boundaries_min_side_weights_and_ties():
    pairs = [
        (99.5, 100.0),
        (99.7, 100.0),
        (99.6, 99.0),
        (100.5, 101.0),
        (100.3, 100.0),
        (99.0, 99.0),
        (101.0, 100.0),
        (100.51, 100.0),
        (98.99, 100.0),
        (101.01, 102.0),
    ]
    rows = [row for m in range(1, 5) for row in _month(m, pairs)] + [_quote(date(2024, 5, 1))]
    out = r.r696_feature_panel(_panel(rows).reverse())
    assert out.height == len(rows)
    assert out.columns == ["date", "symbol", "r696_raw", "_r696_months", *REFERENCES]
    assert out["_r696_months"][-1] == 4
    assert out["r696_raw"][-1] == pytest.approx((2 * (2 / 3 - 1 / 2) - 1 + 1) / 4)
    assert out["r696_raw"].drop_nulls().len() == 1


def test_one_sided_buckets_do_not_count_toward_month_threshold():
    pairs = POSITIVE[:4] + [(98.0, 100.0), (100.75, 101.0)] * 2
    rows = [row for m in range(1, 6) for row in _month(m, pairs)] + [_quote(date(2024, 6, 1))]
    out = r.r696_feature_panel(_panel(rows))
    assert out["_r696_months"].max() == 0
    assert out["r696_raw"].null_count() == len(rows)


def test_previous_six_calendar_months_median_with_missing_months_and_no_lookahead():
    # Mar and May are absent for every stock. Jan is usable in July, expires in August.
    rows = [row for m in [1, 2, 4, 6] for row in _month(m, POSITIVE if m < 4 else NEGATIVE)]
    july = _month(7, NEGATIVE[:4])
    out = r.r696_feature_panel(_panel(rows + july + [_quote(date(2024, 8, 1))]))
    july_rows = out.filter(pl.col("date").dt.month() == 7)
    assert july_rows["_r696_months"].to_list() == [4] * len(july)
    assert july_rows["r696_raw"].to_list() == [0.0] * len(july)
    assert out["_r696_months"][-1] == 3 and out["r696_raw"][-1] is None
    future = r.r696_feature_panel(_panel(rows + _month(7, POSITIVE)))
    assert_frame_equal(out.head(len(rows) + 1), future.head(len(rows) + 1))


def test_median_is_not_mean_and_history_is_per_symbol_across_year_boundary():
    rows = [row for m in range(7, 13) for row in _month(m, NEGATIVE if m <= 8 else POSITIVE)]
    rows.append(_quote(date(2025, 1, 2)))
    rows.extend([_quote(row[0], symbol="b") for row in rows])
    out = r.r696_feature_panel(_panel(rows)).tail(2)
    assert out["_r696_months"].to_list() == [6, 0]
    assert out["r696_raw"].to_list() == [1.0, None]


@pytest.mark.parametrize(
    "column,bad",
    [
        ("volume", 0.0),
        ("volume", float("nan")),
        ("open", None),
        ("open", -1.0),
        ("close", float("inf")),
    ],
)
def test_invalid_current_or_previous_quote_blocks_score(column, bad):
    history = [row for m in range(1, 5) for row in _month(m, POSITIVE)]
    prices = _panel(history + [_quote(date(2024, 5, i)) for i in range(1, 5)])
    quotes = prices.with_columns(
        pl.when(pl.col("date") == date(2024, 5, 2))
        .then(bad)
        .otherwise(pl.col(column))
        .alias(column)
    )
    out = r.r696_feature_panel(quotes).tail(4)
    assert out["r696_raw"].to_list() == [1.0, None, None, 1.0]
    assert out["_r696_months"].to_list() == [4] * 4
    for ref in REFERENCES:
        assert out[ref][0] is not None and out[ref].tail(3).null_count() == 3


def test_missing_stock_day_invalidates_next_pair_and_rolling_window():
    history = [row for m in range(1, 5) for row in _month(m, POSITIVE)]
    rows = history + [_quote(date(2024, 5, i), symbol="b" if i == 2 else "a") for i in range(1, 24)]
    out = r.r696_feature_panel(_panel(rows))
    assert out.height == len(rows)
    a = out.filter(pl.col("symbol") == "a").tail(22)
    assert a["r696_raw"].head(3).to_list() == [1.0, None, 1.0]
    for ref in REFERENCES:
        assert a[ref][0] is not None and a[ref][1:-1].null_count() == 20 and a[ref][-1] == 0.0


def test_references_include_today_clip_each_log_leg_and_require_twenty_pairs():
    start = date(2024, 1, 1)
    rows = [_quote(start + timedelta(days=i)) for i in range(19)]
    rows.extend(
        [
            _quote(start + timedelta(days=19), 200.0, 110.0),
            _quote(start + timedelta(days=20), 100.0, 105.0),
        ]
    )
    out = r.r696_feature_panel(_panel(rows))
    expected = [0.2 + log(100 / 110), -0.2 + log(105 / 100), 1 / 20, 0.05]
    for name, value in zip(REFERENCES, [*expected, expected[0] - expected[1]], strict=True):
        assert out[name].head(20).null_count() == 20
        assert out[name][-1] == pytest.approx(value)


def test_flat_opens_leave_no_events_and_duplicates_are_rejected():
    rows = [_quote(date(2024, m, d)) for m in range(1, 9) for d in range(1, 10)]
    out = r.r696_feature_panel(_panel(rows))
    assert out["_r696_months"].max() == 0
    assert out["r696_raw"].null_count() == len(rows)
    with pytest.raises(pl.exceptions.ComputeError):
        r.r696_feature_panel(_panel([*rows, rows[-1]]))


def test_invalid_preceding_volume_excludes_an_event_from_its_month():
    rows = [row for m in range(1, 5) for row in _month(m, POSITIVE)]
    rows[0] = _quote(date(2024, 1, 1), volume=0.0)
    out = r.r696_feature_panel(_panel([*rows, _quote(date(2024, 5, 1))]))
    assert out["_r696_months"][-1] == 3
    assert out["r696_raw"][-1] is None


def test_private_adapter_and_score_spec():
    import research_r691_peer_amount_resilience as prior

    assert prior.engine.FACTOR_ID == "r691_raw"
    assert r.base.PREREG_PATH.name == "r696_gap_recovery_preregistration.json"
    assert r.base._run == r._run
    spec = r.engine.candidate_spec()
    assert (
        spec["factor_id"],
        spec["factor_direction"],
        spec["factor_mode"],
        spec["candidate_weight"],
    ) == ("r696_raw", "high", "raw", 0.05)
    plan = r.engine.run_plan()
    assert plan["research_id"] == "R696"
    assert len(plan["new_runs"]) == len(plan["reuse_runs"]) == 12
    point = {
        "mean_incremental_excess_annual": 0.01,
        "compounded_incremental_return": 0.02,
        "min_incremental_sharpe": -1.0,
    }
    choose = r.adapter.select_candidate_increment
    assert choose(point)["selected_variant"] == r.CANDIDATE_VARIANT
    assert choose(point)["selection_policy"].startswith("r696_")
    assert not choose({**point, "compounded_incremental_return": 0})["selection_eligible"]
