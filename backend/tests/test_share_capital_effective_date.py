from __future__ import annotations

from datetime import date

import polars as pl

from app.share_capital import apply_historical_float_shares


def test_preannounced_change_applies_on_effective_period_end() -> None:
    rows = pl.DataFrame(
        {
            "symbol": ["PRE.SH", "PRE.SH", "PRE.SH"],
            "date": [date(2024, 1, 9), date(2024, 1, 14), date(2024, 1, 15)],
            "float_shares": [50.0, 50.0, 50.0],
        }
    )
    shares = pl.DataFrame(
        {
            "symbol": ["PRE.SH"],
            "announce_date": ["2024-01-10"],
            "period_end": ["2024-01-15"],
            "float_shares": [100.0],
        }
    )

    result = apply_historical_float_shares(rows, shares, today=date(2025, 1, 1))

    assert result["float_shares"].to_list() == [50.0, 50.0, 100.0]


def test_posteffective_filing_applies_only_from_announcement_date() -> None:
    rows = pl.DataFrame(
        {
            "symbol": ["POST.SZ", "POST.SZ", "POST.SZ"],
            "date": [date(2024, 2, 1), date(2024, 2, 4), date(2024, 2, 5)],
            "float_shares": [25.0, 25.0, 25.0],
        }
    )
    shares = pl.DataFrame(
        {
            "symbol": ["POST.SZ"],
            "announce_date": ["2024-02-05"],
            "period_end": ["2024-01-31"],
            "float_shares": [75.0],
        }
    )

    result = apply_historical_float_shares(rows, shares, today=date(2025, 1, 1))

    assert result["float_shares"].to_list() == [25.0, 25.0, 75.0]


def test_missing_or_invalid_dates_fail_closed_to_row_fallback() -> None:
    rows = pl.DataFrame(
        {
            "symbol": ["MISSING.SH", "INVALID.SH", "NULL_PERIOD.SH"],
            "date": [date(2024, 5, 1)] * 3,
            "float_shares": [10.0, 20.0, 30.0],
        }
    )
    shares = pl.DataFrame(
        {
            "symbol": ["MISSING.SH", "INVALID.SH", "NULL_PERIOD.SH"],
            "announce_date": [None, "not-a-date", "2024-04-01"],
            "period_end": ["2024-04-30", "2024-04-30", None],
            "float_shares": [100.0, 200.0, 300.0],
        },
        schema_overrides={
            "announce_date": pl.String,
            "period_end": pl.String,
        },
    )

    result = apply_historical_float_shares(rows, shares, today=date(2025, 1, 1))

    assert result["float_shares"].to_list() == [10.0, 20.0, 30.0]


def test_share_history_resolves_legacy_announcement_dates_per_row() -> None:
    rows = pl.DataFrame({
        "symbol": ["A.SH"] * 4, "date": [date(2024, 4, d) for d in (19, 22, 24, 26)],
        "float_shares": [90.0] * 4,
    })
    shares = pl.DataFrame({
        "symbol": ["A.SH"] * 3, "period_end": ["2024-03-31"] * 3,
        "announce_date": ["2024-04-22", None, "bad"], "ann_date": [20240419, 20240424, 20240426],
        "float_shares": [100.0, 200.0, 300.0],
    })
    result = apply_historical_float_shares(rows, shares, today=date(2025, 1, 1))
    assert result["float_shares"].to_list() == [90.0, 100.0, 200.0, 200.0]
    legacy = apply_historical_float_shares(rows, shares.head(2).drop("announce_date"), today=date(2025, 1, 1))
    assert legacy["float_shares"].to_list() == [100.0, 100.0, 200.0, 200.0]


def test_today_keeps_the_market_row_float_shares() -> None:
    today = date(2024, 4, 15)
    rows = pl.DataFrame(
        {
            "symbol": ["TODAY.SH", "TODAY.SH"],
            "date": [date(2024, 4, 14), today],
            "float_shares": [40.0, 50.0],
        }
    )
    shares = pl.DataFrame(
        {
            "symbol": ["TODAY.SH"],
            "announce_date": ["2024-04-01"],
            "period_end": ["2024-03-31"],
            "float_shares": [100.0],
        }
    )

    result = apply_historical_float_shares(rows, shares, today=today)

    assert result["float_shares"].to_list() == [100.0, 50.0]


def test_late_restatement_of_an_old_change_cannot_replace_a_newer_change() -> None:
    rows = pl.DataFrame({
        "symbol": ["A.SH"] * 3,
        "date": [date(2024, 4, 5), date(2024, 2, 10), date(2024, 3, 5)],
        "float_shares": [90.0] * 3,
    })
    shares = pl.DataFrame({
        "symbol": ["A.SH"] * 3,
        "period_end": ["2024-01-31", "2024-02-29", "2024-01-31"],
        "announce_date": ["2024-02-05", "2024-03-05", "2024-04-05"],
        "float_shares": [100.0, 200.0, 110.0],
    })
    result = apply_historical_float_shares(rows, shares, today=date(2025, 1, 1))
    assert result["float_shares"].to_list() == [200.0, 100.0, 200.0]


def test_preannounced_revisions_apply_only_the_last_notice_on_the_effective_day() -> None:
    rows = pl.DataFrame({
        "symbol": ["A.SH"] * 2,
        "date": [date(2024, 1, 14), date(2024, 1, 15)],
        "float_shares": [90.0] * 2,
    })
    shares = pl.DataFrame({
        "symbol": ["A.SH"] * 2,
        "period_end": ["2024-01-15"] * 2,
        "announce_date": ["2024-01-12", "2024-01-10"],
        "float_shares": [120.0, 100.0],
    })
    for history in (shares, shares.reverse()):
        result = apply_historical_float_shares(rows, history, today=date(2025, 1, 1))
        assert result["float_shares"].to_list() == [90.0, 120.0]


def test_conflicting_reports_fall_back_until_the_next_unambiguous_announcement() -> None:
    rows = pl.DataFrame({
        "symbol": ["A.SH", "A.SH", "A.SH", "B.SH"],
        "date": [date(2024, 2, d) for d in (1, 2, 3, 2)],
        "float_shares": [90.0] * 4,
    })
    shares = pl.DataFrame({
        "symbol": ["A.SH"] * 4 + ["B.SH"] * 2,
        "period_end": ["2024-01-31"] * 6,
        "announce_date": [f"2024-02-0{d}" for d in (1, 2, 2, 3, 2, 2)],
        "float_shares": [100.0, 110.0, 120.0, 130.0, 150.0, 150.0],
    })
    for history in (shares, shares.reverse()):
        result = apply_historical_float_shares(rows, history, today=date(2025, 1, 1))
        assert result["float_shares"].to_list() == [100.0, 90.0, 130.0, 150.0]


def test_invalid_share_dates_and_nonfinite_counts_do_not_replace_market_values() -> None:
    rows = pl.DataFrame({"symbol": ["A.SH"], "date": [date(2024, 5, 31)], "float_shares": [90.0]})
    shares = pl.DataFrame({
        "symbol": ["A.SH"] * 2,
        "period_end": ["2024-01-31"] * 2,
        "announce_date": ["2024-02-01", "2024-03-01"],
        "float_shares": [float("inf"), float("nan")],
    })
    for history in (shares, shares.with_columns(pl.lit("NaT").alias("announce_date"))):
        result = apply_historical_float_shares(rows, history, today=date(2025, 1, 1))
        assert result.equals(rows)
