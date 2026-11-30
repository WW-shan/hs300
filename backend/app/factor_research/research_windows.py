"""Shared label-window semantics for statistical and portfolio research."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

import polars as pl


@dataclass(frozen=True)
class ResearchWindow:
    """Fixed research windows whose sample membership follows label completion."""

    train_start: date
    train_end: date
    validation_start: date
    validation_end: date
    recent_start: date
    end: date
    label_horizon: int
    embargo_sessions: int = 0

    def __post_init__(self) -> None:
        if self.label_horizon <= 0:
            raise ValueError("label_horizon must be positive")
        if self.embargo_sessions < 0:
            raise ValueError("embargo_sessions must not be negative")
        if self.train_start >= self.train_end:
            raise ValueError("train_start must be earlier than train_end")
        if self.train_end >= self.validation_start:
            raise ValueError("validation_start must be later than train_end")
        if self.validation_start > self.validation_end:
            raise ValueError("validation_end must not be earlier than validation_start")
        if self.validation_end >= self.recent_start:
            raise ValueError("recent_start must be later than validation_end")
        if self.recent_start > self.end:
            raise ValueError("end must not be earlier than recent_start")

    def as_dict(self) -> dict[str, Any]:
        return {
            "start": self.train_start.isoformat(),
            "train_start": self.train_start.isoformat(),
            "train_end": self.train_end.isoformat(),
            "validation_start": self.validation_start.isoformat(),
            "validation_end": self.validation_end.isoformat(),
            "recent_start": self.recent_start.isoformat(),
            "end": self.end.isoformat(),
            "label_horizon": self.label_horizon,
            "embargo_sessions": self.embargo_sessions,
        }


def _require_daily_frame(frame: pl.DataFrame, columns: set[str]) -> None:
    absent = sorted(columns - set(frame.columns))
    if absent:
        raise ValueError(f"research frame missing columns: {absent}")
    if frame.schema["date"] != pl.Date:
        raise ValueError("research frame date column must be Date")
    if frame.select(["symbol", "date"]).is_duplicated().any():
        raise ValueError("research frame contains duplicate symbol/date rows")


def add_forward_return_label(
    frame: pl.DataFrame,
    *,
    horizon: int,
    price_column: str = "close",
    label_column: str | None = None,
    label_end_column: str = "label_end",
) -> pl.DataFrame:
    """Add a trading-session forward return and its last label session."""
    if horizon <= 0:
        raise ValueError("horizon must be positive")
    _require_daily_frame(frame, {"symbol", "date", price_column})
    if price_column not in frame.columns:
        raise ValueError(f"missing price column: {price_column}")

    target = label_column or f"forward_return_{horizon}d"
    calendar = frame["date"].unique().sort().to_frame()
    calendar = calendar.with_columns(
        pl.col("date").shift(-horizon).alias(label_end_column)
    )
    prices = frame.select(
        "symbol",
        pl.col("date").alias(label_end_column),
        pl.col(price_column).alias("_label_price"),
    )
    labelled = (
        frame.join(calendar, on="date", how="left")
        .join(prices, on=["symbol", label_end_column], how="left")
        .with_columns(
            pl.when(
                pl.col(label_end_column).is_not_null()
                & pl.col(price_column).is_not_null()
                & pl.col("_label_price").is_not_null()
                & (pl.col(price_column) != 0)
            )
            .then(pl.col("_label_price") / pl.col(price_column) - 1.0)
            .otherwise(None)
            .cast(pl.Float64)
            .alias(target)
        )
        .drop("_label_price")
        .sort(["symbol", "date"])
    )
    return labelled


def _effective_validation_start(
    trading_dates: pl.Series,
    window: ResearchWindow,
) -> date:
    ordered = trading_dates.sort().to_list()
    if not ordered:
        raise ValueError("research frame has no trading dates")
    after_train = [item for item in ordered if item > window.train_end]
    if not after_train:
        return window.validation_start
    index = min(len(after_train) - 1, window.embargo_sessions)
    return max(window.validation_start, after_train[index])


def assign_research_window(
    frame: pl.DataFrame,
    window: ResearchWindow,
) -> pl.DataFrame:
    """Assign train/validation/recent/excluded from signal dates and label ends."""
    _require_daily_frame(frame, {"symbol", "date", "label_end"})
    if frame.schema["label_end"] not in {pl.Date, pl.Null}:
        raise ValueError("label_end column must be Date")
    trading_dates = frame["date"].unique().sort()
    effective_validation_start = _effective_validation_start(trading_dates, window)
    in_train = (
        (pl.col("date") >= window.train_start)
        & (pl.col("label_end").is_not_null())
        & (pl.col("label_end") <= window.train_end)
    )
    in_validation = (
        (pl.col("date") >= effective_validation_start)
        & (pl.col("label_end").is_not_null())
        & (pl.col("label_end") <= window.validation_end)
    )
    in_recent = (
        (pl.col("date") >= window.recent_start)
        & (pl.col("date") <= window.end)
    )
    split = (
        pl.when(in_train)
        .then(pl.lit("train"))
        .when(in_validation)
        .then(pl.lit("validation"))
        .when(in_recent)
        .then(pl.lit("recent"))
        .otherwise(pl.lit("excluded"))
        .alias("_research_window")
    )
    return frame.with_columns(split)


def equal_weight_forward_return(
    frame: pl.DataFrame,
    *,
    return_column: str,
    output_column: str | None = None,
) -> pl.DataFrame:
    """Aggregate the daily equal-weight return from non-null stock labels."""
    missing = {"date", return_column} - set(frame.columns)
    if missing:
        raise ValueError(f"equal-weight frame missing columns: {sorted(missing)}")
    target = output_column or f"equal_weight_{return_column}"
    return (
        frame.group_by("date")
        .agg(pl.col(return_column).mean().alias(target))
        .sort("date")
    )


def window_diagnostics(
    frame: pl.DataFrame,
    window: ResearchWindow,
    *,
    label_column: str,
) -> dict[str, Any]:
    """Describe effective sample boundaries without changing research results."""
    if "_research_window" not in frame.columns:
        frame = assign_research_window(frame, window)
    splits = {}
    for name in ("train", "validation", "recent", "excluded"):
        part = frame.filter(
            (pl.col("_research_window") == name)
            & pl.col(label_column).is_not_null()
        )
        splits[name] = {
            "rows": part.height,
            "first_signal_date": str(part["date"].min()) if part.height else None,
            "last_signal_date": str(part["date"].max()) if part.height else None,
            "last_label_end": str(part["label_end"].max()) if part.height else None,
        }
    effective_validation_start = _effective_validation_start(
        frame["date"].unique().sort(), window
    )
    return {
        "configured": window.as_dict(),
        "effective_validation_start": effective_validation_start.isoformat(),
        "label_end_purge": True,
        "recent_used_for_selection": False,
        "splits": splits,
    }
