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
