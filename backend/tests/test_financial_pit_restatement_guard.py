from __future__ import annotations

from datetime import date, timedelta

import polars as pl
import pytest

from app.backtest.fundamentals import (
    COMPARATIVE_OVERWRITE_MIN_DAYS_AFTER_DEADLINE,
    _pit_expr,
    financial_pit_date,
    summarize_financial_pit_vintage,
)


def test_genuine_late_filing_is_not_clamped_to_deadline_buffer() -> None:
    period_end = date(2023, 12, 31)
    deadline = date(2024, 4, 30)
    late_announcement = date(2024, 6, 28)

    assert financial_pit_date(period_end, late_announcement) == late_announcement
    assert financial_pit_date(
        period_end,
        deadline + timedelta(days=COMPARATIVE_OVERWRITE_MIN_DAYS_AFTER_DEADLINE),
    ) == deadline + timedelta(days=COMPARATIVE_OVERWRITE_MIN_DAYS_AFTER_DEADLINE)


def test_comparative_overwrites_and_unusable_dates_use_conservative_fallback() -> None:
    period_end = date(2023, 12, 31)
    fallback = date(2024, 5, 3)

    assert financial_pit_date(period_end, date(2025, 4, 25)) == fallback
    assert financial_pit_date(period_end, period_end) == fallback
    assert financial_pit_date(period_end, None) == fallback


@pytest.mark.parametrize("first_column", ["first_announce_date", "initial_announce_date"])
def test_trusted_first_announcement_overrides_comparative_date(first_column: str) -> None:
    period_end = date(2023, 12, 31)
    first_announcement = date(2024, 4, 17)
    comparative_announcement = date(2025, 4, 25)
    frame = pl.DataFrame(
        {
            "period_end": [period_end],
            "announce_date": [comparative_announcement],
            first_column: [first_announcement],
        }
    )

    result = frame.with_columns(
        _pit_expr("announce_date", first_column).alias("pit_date")
    )

    assert result["pit_date"].to_list() == [first_announcement]
    assert financial_pit_date(
        period_end, comparative_announcement, first_announcement
    ) == first_announcement


def test_polars_pit_expression_matches_scalar_policy() -> None:
    period_end = date(2023, 12, 31)
    dates = [date(2024, 4, 20), date(2024, 6, 28), date(2025, 4, 25), None]
    frame = pl.DataFrame(
        {"period_end": [period_end] * len(dates), "announce_date": dates}
    ).with_columns(_pit_expr("announce_date").alias("pit_date"))

    assert frame["pit_date"].to_list() == [
        financial_pit_date(period_end, observed) for observed in dates
    ]


def test_vintage_summary_classifies_late_and_clamped_rows_and_can_reject() -> None:
    period_end = date(2023, 12, 31)
    frame = pl.DataFrame(
        {
            "period_end": [period_end] * 4,
            "announce_date": [
                date(2024, 4, 20),
                date(2024, 6, 28),
                date(2025, 4, 25),
                None,
            ],
        }
    )

    summary = summarize_financial_pit_vintage(frame)

    assert summary == {
        "exact_within_deadline": 1,
        "genuine_late_filing": 1,
        "comparative_overwrite_clamped": 1,
        "missing_or_invalid_clamped": 1,
        "total": 4,
    }
    with pytest.raises(ValueError, match="comparative-overwrite rows: 1"):
        summarize_financial_pit_vintage(frame, reject_clamped_restatements=True)


@pytest.mark.parametrize("shared_first", [False, True])
def test_vintage_counts_real_amendments_without_rejecting_them(shared_first: bool) -> None:
    frame = pl.DataFrame({
        "symbol": ["600000.SH", "600000.SH", "000001.SZ", "600000.SH"],
        "period_end": ["2023-12-31"] * 4,
        "announce_date": ["2025-04-25", "2024-04-20", "2024-05-20", "2024-04-19"],
    })
    if shared_first:
        frame = frame.with_columns(pl.Series("initial_announce_date", ["2024-04-19"] * 2 + [None, "2024-04-19"]))
    summary = summarize_financial_pit_vintage(frame, reject_clamped_restatements=True)
    assert summary == {
        "exact_within_deadline": 1, "genuine_late_filing": 1, "revision": 2,
        "comparative_overwrite_clamped": 0, "missing_or_invalid_clamped": 0, "total": 4,
    }
    late = frame.head(1).drop("initial_announce_date", strict=False).with_columns(pl.lit("600002.SH").alias("symbol"))
    with pytest.raises(ValueError, match="comparative-overwrite rows: 1"):
        summarize_financial_pit_vintage(pl.concat([frame, late], how="diagonal"), reject_clamped_restatements=True)
