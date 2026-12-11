#!/usr/bin/env python3
"""R667 pure medium-horizon financial-increment statistics.

This module contains only pure, in-memory functions. It performs no file IO,
no network access, no data loading, no backtest and no publication. Every
result is a cross-sectional statistical description; it is not a portfolio return,
not a tradable signal, not an order instruction, and not evidence of production
readiness.

The labels are per-symbol close-to-close returns over the frozen 20/60 trading
session horizons. They are not t+1 open-to-close portfolio returns. Daily raw
IC is the cross-sectional Spearman rank correlation. Daily partial IC is the
double-residual correlation of factor rank and forward-return rank after each
is regressed on the frozen K7 score rank. Only finite inputs enter a
cross-section; missing or non-finite values are never filled with zero.
"""

from __future__ import annotations

import hashlib
import math
import sys
from collections.abc import Mapping
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.backtest import stats_v2  # noqa: E402

RESEARCH_ID = "R667"
RESEARCH_TYPE = "statistical_screen"
RESEARCH_CONTRACT_HELPER_FOR = (
    "data/factor_research/research/r667_financial_increment_screen_preregistration.json"
)
DIAGNOSTIC_ONLY = True
PORTFOLIO_CLAIM = False
INFERENCE_SCOPE = "statistical_screen_cross_sectional_descriptive_no_portfolio_claim"

FACTOR_DIRECTIONS: dict[str, str] = {
    "management_expense_ratio_ttm_low": "high",
    "revenue_yoy_latest": "low",
}
FACTOR_SIGNS: dict[str, int] = {
    "management_expense_ratio_ttm_low": 1,
    "revenue_yoy_latest": -1,
}
HORIZONS = (20, 60)

START = date(2022, 5, 5)
CUTOFF = date(2026, 11, 5)
TRAIN_START = START
TRAIN_END = date(2024, 12, 31)
VALIDATION_START = date(2025, 1, 1)
VALIDATION_END = date(2025, 10, 13)
RECENT_START = date(2025, 10, 14)

WINDOWS: dict[str, tuple[date, date]] = {
    "full": (START, CUTOFF),
    "train": (TRAIN_START, TRAIN_END),
    "validation": (VALIDATION_START, VALIDATION_END),
    "recent": (RECENT_START, CUTOFF),
}

MIN_CROSS_SECTION = 30
MIN_VALID_DATES = 60
TRAIN_NW_T_MIN = 1.0
YEARLY_MIN_DATES = 20
DISPOSITION_WINDOWS = ("train",)
DISCLOSURE_ONLY_WINDOWS = ("full", "validation", "recent")

REQUIRED_PANEL_COLUMNS = (
    "date",
    "symbol",
    "close",
    "core_score",
    *FACTOR_DIRECTIONS,
)
LABEL_COLUMNS: dict[int, str] = {
    horizon: f"forward_return_{horizon}d" for horizon in HORIZONS
}
LABEL_END_COLUMNS: dict[int, str] = {
    horizon: f"label_end_{horizon}d" for horizon in HORIZONS
}


def _validated_factor_id(factor_id: Any) -> str:
    if factor_id not in FACTOR_DIRECTIONS:
        raise ValueError(f"unknown factor_id: {factor_id!r}")
    return str(factor_id)


def _validated_horizon(horizon: Any) -> int:
    if isinstance(horizon, bool) or horizon not in HORIZONS:
        raise ValueError(f"horizon must be one of {HORIZONS}")
    return int(horizon)


def _window_bounds(window: Any) -> tuple[date, date]:
    if window not in WINDOWS:
        raise ValueError(f"window must be one of {tuple(WINDOWS)}")
    return WINDOWS[str(window)]


def _require_dataframe(frame: Any, *, name: str) -> pl.DataFrame:
    if not isinstance(frame, pl.DataFrame):
        raise TypeError(f"{name} must be a polars DataFrame")
    return frame


def _require_columns(
    frame: pl.DataFrame, required: tuple[str, ...], *, name: str
) -> None:
    missing = [column for column in required if column not in frame.columns]
    if missing:
        raise ValueError(f"{name} missing required columns: {missing}")


def _require_prepared(panel: pl.DataFrame, horizon: int) -> None:
    _require_dataframe(panel, name="panel")
    _require_columns(
        panel,
        (
            "date",
            "symbol",
            "core_score",
            *LABEL_COLUMNS.values(),
            *LABEL_END_COLUMNS.values(),
        ),
        name="prepared panel",
    )
    if LABEL_COLUMNS[horizon] not in panel.columns:
        raise ValueError(f"panel is not prepared for horizon {horizon}")


def prepare_panel(panel: pl.DataFrame) -> pl.DataFrame:
    """Return a validated panel with frozen 20/60 close-to-close labels.

    The source frame is not mutated. Rows are sorted by ``symbol`` and
    ``date`` only in the returned frame. The target session is the ``h``-th
    later session on the panel-wide unique-date calendar, not the symbol's
    ``h``-th later row. If the symbol has no row, or has an invalid price, on
    that target session, both the label and ``label_end`` are null; the horizon
    never shifts forward to a later available symbol row. A label and its
    ``label_end`` are null unless both endpoint prices are finite and positive.
    Existing ``forward_return_5d`` or ``label_end`` columns are ignored.
    """
    panel = _require_dataframe(panel, name="panel")
    _require_columns(panel, REQUIRED_PANEL_COLUMNS, name="panel")
    if panel.schema["date"] != pl.Date:
        raise ValueError("panel date column must use polars Date dtype")

    if panel.select(
        pl.col("date").is_null().any() | pl.col("symbol").is_null().any()
    ).row(0)[0]:
        raise ValueError("panel date and symbol must not be null")
    last_date = panel["date"].max()
    if last_date is not None and last_date > CUTOFF:
        raise ValueError(
            f"panel contains dates after the R667 cutoff {CUTOFF.isoformat()}"
        )

    duplicates = panel.group_by(["date", "symbol"]).len().filter(pl.col("len") > 1)
    if duplicates.height:
        raise ValueError("panel must contain unique (date, symbol) rows")

    reserved = {"__r667_label_end_date", "__r667_target_close"}
    if reserved & set(panel.columns):
        raise ValueError(f"panel contains reserved R667 columns: {sorted(reserved & set(panel.columns))}")

    for column in ("close", "core_score", *FACTOR_DIRECTIONS):
        if not panel.schema[column].is_numeric():
            raise TypeError(f"panel {column} column must be numeric")

    prepared = panel.sort(["symbol", "date"])
    global_calendar = panel.select("date").unique().sort("date")
    label_end_date_column = "__r667_label_end_date"
    target_close_column = "__r667_target_close"
    close = pl.col("close").cast(pl.Float64)
    for horizon in HORIZONS:
        calendar_map = global_calendar.with_columns(
            pl.col("date").shift(-horizon).alias(label_end_date_column)
        )
        working = prepared.join(calendar_map, on="date", how="left")
        target_prices = panel.select(
            "symbol",
            pl.col("date").alias(label_end_date_column),
            pl.col("close").cast(pl.Float64).alias(target_close_column),
        )
        working = working.join(
            target_prices, on=["symbol", label_end_date_column], how="left"
        )
        target_close = pl.col(target_close_column)
        valid_endpoints = (
            pl.col(label_end_date_column).is_not_null()
            & close.is_not_null()
            & close.is_finite()
            & (close > 0.0)
            & target_close.is_not_null()
            & target_close.is_finite()
            & (target_close > 0.0)
        )
        raw_label = target_close / close - 1.0
        valid_label = (
            valid_endpoints & raw_label.is_not_null() & raw_label.is_finite()
        )
        prepared = (
            working.with_columns(
                pl.when(valid_label)
                .then(raw_label)
                .otherwise(None)
                .alias(LABEL_COLUMNS[horizon]),
                pl.when(valid_label)
                .then(pl.col(label_end_date_column))
                .otherwise(None)
                .alias(LABEL_END_COLUMNS[horizon]),
            )
            .drop([label_end_date_column, target_close_column])
            .sort(["symbol", "date"])
        )
    return prepared


def daily_raw_ic(panel: pl.DataFrame, factor_id: str, horizon: int) -> pl.DataFrame:
    """Return daily cross-sectional Spearman IC for one frozen horizon.

    Columns are ``date``, ``label_end``, ``n`` and ``raw_ic``. Dates with fewer
    than 30 finite factor/label pairs or a degenerate (null/non-finite)
    correlation are omitted rather than zero-filled.
    """
    factor_id = _validated_factor_id(factor_id)
    horizon = _validated_horizon(horizon)
    _require_prepared(panel, horizon)
    label_column = LABEL_COLUMNS[horizon]
    label_end_column = LABEL_END_COLUMNS[horizon]
    working = (
        panel.select(["date", factor_id, label_column, label_end_column])
        .filter(
            pl.col(factor_id).is_not_null()
            & pl.col(factor_id).is_finite()
            & pl.col(label_column).is_not_null()
            & pl.col(label_column).is_finite()
            & pl.col(label_end_column).is_not_null()
        )
        .with_columns(
            pl.col(factor_id).rank("average").over("date").alias("_x"),
            pl.col(label_column).rank("average").over("date").alias("_y"),
        )
    )
    daily = (
        working.group_by("date")
        .agg(
            pl.len().alias("n"),
            pl.col(label_end_column).max().alias("label_end"),
            pl.corr("_x", "_y").alias("raw_ic"),
        )
        .filter(
            (pl.col("n") >= MIN_CROSS_SECTION)
            & pl.col("raw_ic").is_not_null()
            & pl.col("raw_ic").is_finite()
            & pl.col("raw_ic").is_not_nan()
        )
        .select(["date", "label_end", "n", "raw_ic"])
        .sort("date")
    )
    return daily


def daily_partial_ic(panel: pl.DataFrame, factor_id: str, horizon: int) -> pl.DataFrame:
    """Return daily double-residual partial rank IC for one frozen horizon.

    Factor rank and forward-return rank are each regressed on the frozen K7
    ``core_score`` rank. Columns are ``date``, ``label_end``, ``n`` and
    ``partial_ic``. Dates with fewer than 30 finite factor/core/label triples or
    a degenerate correlation are omitted rather than zero-filled.
    """
    factor_id = _validated_factor_id(factor_id)
    horizon = _validated_horizon(horizon)
    _require_prepared(panel, horizon)
    label_column = LABEL_COLUMNS[horizon]
    label_end_column = LABEL_END_COLUMNS[horizon]
    working = (
        panel.select(["date", factor_id, "core_score", label_column, label_end_column])
        .filter(
            pl.col(factor_id).is_not_null()
            & pl.col(factor_id).is_finite()
            & pl.col("core_score").is_not_null()
            & pl.col("core_score").is_finite()
            & pl.col(label_column).is_not_null()
            & pl.col(label_column).is_finite()
            & pl.col(label_end_column).is_not_null()
        )
        .with_columns(
            pl.col(factor_id).rank("average").over("date").alias("_x"),
            pl.col("core_score").rank("average").over("date").alias("_c"),
            pl.col(label_column).rank("average").over("date").alias("_y"),
        )
    )
    daily = (
        working.group_by("date")
        .agg(
            pl.len().alias("n"),
            pl.col(label_end_column).max().alias("label_end"),
            pl.corr("_x", "_y").alias("r_xy"),
            pl.corr("_x", "_c").alias("r_xc"),
            pl.corr("_y", "_c").alias("r_yc"),
        )
        .with_columns(
            (
                (pl.col("r_xy") - pl.col("r_xc") * pl.col("r_yc"))
                / (
                    (1.0 - pl.col("r_xc") ** 2).clip(lower_bound=0.0)
                    * (1.0 - pl.col("r_yc") ** 2).clip(lower_bound=0.0)
                ).sqrt()
            ).alias("partial_ic")
        )
        .filter(
            (pl.col("n") >= MIN_CROSS_SECTION)
            & pl.col("partial_ic").is_not_null()
            & pl.col("partial_ic").is_finite()
            & pl.col("partial_ic").is_not_nan()
        )
        .select(["date", "label_end", "n", "partial_ic"])
        .sort("date")
    )
    return daily


def _clean_series_in_window(
    series: pl.DataFrame,
    window: str,
    *,
    value_column: str,
) -> pl.DataFrame:
    _require_dataframe(series, name="daily series")
    _require_columns(
        series, ("date", "label_end", "n", value_column), name="daily series"
    )
    begin, finish = _window_bounds(window)
    return series.filter(
        (pl.col("date") >= begin)
        & (pl.col("date") <= finish)
        & (pl.col("label_end") >= begin)
        & (pl.col("label_end") <= finish)
        & (pl.col("label_end") >= pl.col("date"))
        & (pl.col("n") >= MIN_CROSS_SECTION)
        & pl.col(value_column).is_not_null()
        & pl.col(value_column).is_finite()
        & pl.col(value_column).is_not_nan()
    ).sort("date")


def window_statistics(
    series: pl.DataFrame,
    factor_id: str,
    horizon: int,
    window: str,
    *,
    value_column: str,
) -> dict[str, Any] | None:
    """Summarize a daily IC series inside one purged window.

    Both ``date`` and ``label_end`` must fall in the window. Direction is fixed
    by the factor ID; callers cannot pass a replacement sign. Newey-West uses
    Bartlett lag equal to the horizon. Fewer than 60 valid dates is reported
    through ``meets_min_valid_dates=False`` and is never treated as eligible.
    """
    factor_id = _validated_factor_id(factor_id)
    horizon = _validated_horizon(horizon)
    begin, finish = _window_bounds(window)
    period = _clean_series_in_window(series, window, value_column=value_column)
    if period.height == 0:
        return None
    values = period[value_column].to_numpy().astype(float)
    if values.size == 0:
        return None

    sign = FACTOR_SIGNS[factor_id]
    nw = stats_v2.newey_west_t(values, lag=horizon)
    mean = float(values.mean())
    directional_mean_raw = mean * sign
    std = float(values.std()) if values.size > 1 else None
    directional_t_raw = float(nw[0]) * sign if nw is not None else None
    directional_t = directional_t_raw
    two_sided = (
        float(stats_v2.normal_two_sided_p(float(nw[0]))) if nw is not None else None
    )
    if two_sided is None or directional_t is None:
        one_sided = None
    elif directional_t > 0:
        one_sided = two_sided / 2.0
    else:
        one_sided = 1.0 - two_sided / 2.0

    return {
        "window": window,
        "start": begin.isoformat(),
        "end": finish.isoformat(),
        "horizon": horizon,
        "newey_west_lag": horizon,
        "n_dates": int(values.size),
        "meets_min_valid_dates": bool(values.size >= MIN_VALID_DATES),
        "minimum_valid_dates": MIN_VALID_DATES,
        "valid_rows": int(period["n"].sum()),
        "directional_mean_raw": directional_mean_raw,
        "directional_mean": round(directional_mean_raw, 6),
        "raw_mean": round(mean, 6),
        "std": round(std, 6) if std is not None else None,
        "ir": round(directional_mean_raw / std, 6)
        if std is not None and std > 1e-12
        else None,
        "win_rate": round(float(np.mean(values * sign > 0)), 6),
        "nw_t_directional_raw": directional_t_raw
        if directional_t_raw is not None
        else None,
        "nw_t_directional": round(directional_t_raw, 6)
        if directional_t_raw is not None
        else None,
        "p_two_sided": round(two_sided, 8) if two_sided is not None else None,
        "one_sided_p": round(one_sided, 8) if one_sided is not None else None,
        "average_cross_section": round(float(period["n"].mean()), 3),
        "label_end_max": str(period["label_end"].max()),
    }


def yearly_signs(
    series: pl.DataFrame,
    factor_id: str,
    window: str,
    *,
    value_column: str,
) -> dict[str, Any]:
    """Return direction-adjusted annual signs as disclosure-only statistics."""
    factor_id = _validated_factor_id(factor_id)
    _window_bounds(window)
    period = _clean_series_in_window(series, window, value_column=value_column)
    if period.height == 0:
        return {
            "window": window,
            "years": [],
            "years_counted": 0,
            "positive_years": 0,
            "sign_consistency": None,
            "min_dates_per_year": YEARLY_MIN_DATES,
        }
    sign = FACTOR_SIGNS[factor_id]
    yearly = (
        period.with_columns(pl.col("date").dt.year().alias("year"))
        .group_by("year")
        .agg(
            (pl.col(value_column).mean() * sign).alias("directional_mean"),
            pl.len().alias("n_dates"),
        )
        .sort("year")
    )
    rows: list[dict[str, Any]] = []
    for row in yearly.iter_rows(named=True):
        value = float(row["directional_mean"])
        rows.append(
            {
                "year": int(row["year"]),
                "n_dates": int(row["n_dates"]),
                "directional_mean": round(value, 6),
                "sign": "+" if value > 0 else ("-" if value < 0 else "0"),
            }
        )
    counted = [row for row in rows if row["n_dates"] >= YEARLY_MIN_DATES]
    positive = sum(1 for row in counted if row["directional_mean"] > 0)
    return {
        "window": window,
        "years": rows,
        "years_counted": len(counted),
        "positive_years": positive,
        "sign_consistency": round(positive / len(counted), 6) if counted else None,
        "min_dates_per_year": YEARLY_MIN_DATES,
    }


def series_sha256(series: pl.DataFrame, value_column: str) -> str:
    """Return a deterministic SHA-256 of a clean daily series.

    Each row is encoded as ``date,label_end,n,float.hex()``. Sorting by date
    makes the digest independent of input row order.
    """
    _require_dataframe(series, name="daily series")
    _require_columns(
        series, ("date", "label_end", "n", value_column), name="daily series"
    )
    if series.select(pl.col(value_column).is_finite().all()).row(0)[0] is not True:
        raise ValueError(f"daily series {value_column} must be finite")
    digest = hashlib.sha256()
    digest.update(b"date,label_end,n,value\n")
    for row in series.sort("date").iter_rows(named=True):
        digest.update(
            (
                f"{row['date'].isoformat()},{row['label_end'].isoformat()},"
                f"{int(row['n'])},{float(row[value_column]).hex()}\n"
            ).encode()
        )
    return digest.hexdigest()


def window_coverage(panel: pl.DataFrame, factor_id: str, window: str) -> dict[str, Any]:
    """Describe raw factor and K7 coverage inside one frozen window.

    ``factor_coverage`` is the share of finite factor rows among all panel rows
    in the window. ``joint_coverage`` additionally requires a finite K7 score.
    ``valid_dates`` and the cross-section widths use finite factor rows only,
    matching the raw factor-coverage view. No missing value is imputed.
    """
    factor_id = _validated_factor_id(factor_id)
    begin, finish = _window_bounds(window)
    panel = _require_dataframe(panel, name="panel")
    _require_columns(panel, ("date", factor_id, "core_score"), name="panel")
    period = panel.filter((pl.col("date") >= begin) & (pl.col("date") <= finish))
    total = period.height
    if total == 0:
        return {
            "window": window,
            "start": begin.isoformat(),
            "end": finish.isoformat(),
            "panel_rows": 0,
            "factor_valid_rows": 0,
            "factor_coverage": None,
            "core_score_valid_rows": 0,
            "core_score_coverage": None,
            "joint_valid_rows": 0,
            "joint_coverage": None,
            "valid_dates": 0,
            "minimum_cross_section": None,
            "median_cross_section": None,
            "maximum_cross_section": None,
            "first_valid_date": None,
            "last_valid_date": None,
        }
    factor_valid = period.filter(
        pl.col(factor_id).is_not_null() & pl.col(factor_id).is_finite()
    )
    core_valid = period.filter(
        pl.col("core_score").is_not_null() & pl.col("core_score").is_finite()
    )
    joint = period.filter(
        pl.col(factor_id).is_not_null()
        & pl.col(factor_id).is_finite()
        & pl.col("core_score").is_not_null()
        & pl.col("core_score").is_finite()
    )
    grouped = factor_valid.group_by("date").agg(
        pl.len().alias("n"), pl.col(factor_id).n_unique().alias("n_unique")
    )
    dispersion = grouped.filter(
        (pl.col("n") >= MIN_CROSS_SECTION) & (pl.col("n_unique") >= 2)
    )
    widths = dispersion["n"]
    valid_dates = dispersion.height
    return {
        "window": window,
        "start": begin.isoformat(),
        "end": finish.isoformat(),
        "panel_rows": int(total),
        "factor_valid_rows": int(factor_valid.height),
        "factor_coverage": round(float(factor_valid.height) / total, 6),
        "core_score_valid_rows": int(core_valid.height),
        "core_score_coverage": round(float(core_valid.height) / total, 6),
        "joint_valid_rows": int(joint.height),
        "joint_coverage": round(float(joint.height) / total, 6),
        "valid_dates": int(valid_dates),
        "minimum_cross_section": int(widths.min()) if widths.len() else None,
        "median_cross_section": round(float(widths.median()), 3)
        if widths.len()
        else None,
        "maximum_cross_section": int(widths.max()) if widths.len() else None,
        "first_valid_date": str(dispersion["date"].min()) if valid_dates else None,
        "last_valid_date": str(dispersion["date"].max()) if valid_dates else None,
    }


def _gate_stat_value(stats: Mapping[str, Any], field: str) -> Any:
    """Prefer the unrounded gate value; fall back for synthetic/manual stats."""
    raw_field = f"{field}_raw"
    if raw_field in stats:
        return stats.get(raw_field)
    return stats.get(field)


def _train_eligibility(
    train_stats: Mapping[str, Mapping[str, Any] | None],
) -> tuple[bool, list[str]]:
    reasons: list[str] = []
    for horizon in HORIZONS:
        stats = train_stats.get(str(horizon)) or {}
        n_dates = int(stats.get("n_dates") or 0)
        if n_dates < MIN_VALID_DATES:
            reasons.append(f"h{horizon}_train_dates_below_{MIN_VALID_DATES}")
        mean = _gate_stat_value(stats, "directional_mean")
        if mean is None or not math.isfinite(float(mean)) or float(mean) <= 0.0:
            reasons.append(f"h{horizon}_train_partial_directional_mean_not_positive")
        t_stat = _gate_stat_value(stats, "nw_t_directional")
        if (
            t_stat is None
            or not math.isfinite(float(t_stat))
            or float(t_stat) < TRAIN_NW_T_MIN
        ):
            reasons.append(f"h{horizon}_train_partial_nw_t_below_{TRAIN_NW_T_MIN}")
    return not reasons, reasons


def evaluate_factor(panel: pl.DataFrame, factor_id: str) -> dict[str, Any]:
    """Evaluate one frozen factor over both horizons with fixed direction."""
    factor_id = _validated_factor_id(factor_id)
    _require_prepared(panel, 20)
    _require_prepared(panel, 60)
    coverage = {window: window_coverage(panel, factor_id, window) for window in WINDOWS}
    horizons: dict[str, Any] = {}
    train_stats: dict[str, Mapping[str, Any] | None] = {}
    for horizon in HORIZONS:
        raw = daily_raw_ic(panel, factor_id, horizon)
        partial = daily_partial_ic(panel, factor_id, horizon)
        raw_windows = {
            window: window_statistics(
                raw, factor_id, horizon, window, value_column="raw_ic"
            )
            for window in WINDOWS
        }
        partial_windows = {
            window: window_statistics(
                partial, factor_id, horizon, window, value_column="partial_ic"
            )
            for window in WINDOWS
        }
        for window, stats in raw_windows.items():
            if stats is not None:
                panel_rows = coverage[window]["panel_rows"]
                stats["coverage_ratio"] = (
                    round(stats["valid_rows"] / panel_rows, 6) if panel_rows else None
                )
        for window, stats in partial_windows.items():
            if stats is not None:
                panel_rows = coverage[window]["panel_rows"]
                stats["coverage_ratio"] = (
                    round(stats["valid_rows"] / panel_rows, 6) if panel_rows else None
                )
        train_stats[str(horizon)] = partial_windows["train"]
        horizons[str(horizon)] = {
            "raw_ic": {
                "windows": raw_windows,
                "yearly": {
                    window: yearly_signs(raw, factor_id, window, value_column="raw_ic")
                    for window in WINDOWS
                },
                "series_sha256": series_sha256(raw, "raw_ic"),
                "window_series_sha256": {
                    window: series_sha256(
                        _clean_series_in_window(raw, window, value_column="raw_ic"),
                        "raw_ic",
                    )
                    for window in WINDOWS
                },
            },
            "partial_ic": {
                "windows": partial_windows,
                "yearly": {
                    window: yearly_signs(
                        partial, factor_id, window, value_column="partial_ic"
                    )
                    for window in WINDOWS
                },
                "series_sha256": series_sha256(partial, "partial_ic"),
                "window_series_sha256": {
                    window: series_sha256(
                        _clean_series_in_window(
                            partial, window, value_column="partial_ic"
                        ),
                        "partial_ic",
                    )
                    for window in WINDOWS
                },
            },
        }
    eligible, reasons = _train_eligibility(train_stats)
    return {
        "factor_id": factor_id,
        "direction": FACTOR_DIRECTIONS[factor_id],
        "sign": FACTOR_SIGNS[factor_id],
        "coverage": coverage,
        "horizons": horizons,
        "train_eligible": eligible,
        "train_eligibility_reasons": reasons,
    }


def train_metrics_from_factors(
    factors: Mapping[str, Mapping[str, Any]],
) -> dict[str, dict[str, Mapping[str, Any] | None]]:
    """Extract only the train partial-IC metrics used for disposition."""
    result: dict[str, dict[str, Mapping[str, Any] | None]] = {}
    for factor_id in FACTOR_DIRECTIONS:
        if factor_id not in factors:
            raise ValueError(f"missing factor result: {factor_id}")
        factor = factors[factor_id]
        horizons = factor.get("horizons")
        if not isinstance(horizons, Mapping):
            raise ValueError(f"factor {factor_id} result missing horizons")
        factor_metrics: dict[str, Mapping[str, Any] | None] = {}
        for horizon in HORIZONS:
            horizon_result = horizons.get(str(horizon))
            if not isinstance(horizon_result, Mapping):
                raise ValueError(f"factor {factor_id} missing horizon {horizon} result")
            partial_ic = horizon_result.get("partial_ic")
            if not isinstance(partial_ic, Mapping):
                raise ValueError(
                    f"factor {factor_id} horizon {horizon} missing partial_ic"
                )
            windows = partial_ic.get("windows")
            if not isinstance(windows, Mapping) or "train" not in windows:
                raise ValueError(
                    f"factor {factor_id} horizon {horizon} missing train window"
                )
            train = windows["train"]
            if train is not None and not isinstance(train, Mapping):
                raise ValueError(
                    f"factor {factor_id} horizon {horizon} invalid train window"
                )
            factor_metrics[str(horizon)] = train
        result[factor_id] = factor_metrics
    return result


def train_disposition(
    train_metrics: Mapping[str, Mapping[str, Mapping[str, Any] | None]],
) -> dict[str, Any]:
    """Choose at most one train-only watch candidate or reject all.

    This function receives train metrics only. Validation, recent and full
    windows are disclosure-only and cannot affect eligibility or ordering.
    Ranking is descending 20-day train partial NW t, then descending 60-day
    train partial NW t, then ascending factor ID.
    """
    unknown = set(train_metrics) - set(FACTOR_DIRECTIONS)
    missing = set(FACTOR_DIRECTIONS) - set(train_metrics)
    if unknown or missing:
        raise ValueError(
            f"train_metrics factor set mismatch: unknown={sorted(unknown)}, "
            f"missing={sorted(missing)}"
        )

    evaluations: list[dict[str, Any]] = []
    candidates: list[dict[str, Any]] = []
    for factor_id in FACTOR_DIRECTIONS:
        factor_metrics = train_metrics[factor_id]
        horizon_stats = {
            str(horizon): factor_metrics.get(str(horizon)) or {} for horizon in HORIZONS
        }
        eligible, reasons = _train_eligibility(horizon_stats)
        mean_20d_raw = _gate_stat_value(
            horizon_stats["20"], "directional_mean"
        )
        mean_60d_raw = _gate_stat_value(
            horizon_stats["60"], "directional_mean"
        )
        t_20d_raw = _gate_stat_value(horizon_stats["20"], "nw_t_directional")
        t_60d_raw = _gate_stat_value(horizon_stats["60"], "nw_t_directional")
        evaluation = {
            "factor_id": factor_id,
            "direction": FACTOR_DIRECTIONS[factor_id],
            "sign": FACTOR_SIGNS[factor_id],
            "train_eligible": eligible,
            "train_eligibility_reasons": reasons,
            "train_partial_n_dates_20d": int(horizon_stats["20"].get("n_dates") or 0),
            "train_partial_n_dates_60d": int(horizon_stats["60"].get("n_dates") or 0),
            "train_partial_directional_mean_20d": horizon_stats["20"].get(
                "directional_mean"
            ),
            "train_partial_directional_mean_60d": horizon_stats["60"].get(
                "directional_mean"
            ),
            "train_partial_directional_mean_20d_raw": mean_20d_raw,
            "train_partial_directional_mean_60d_raw": mean_60d_raw,
            "train_partial_nw_t_directional_20d": horizon_stats["20"].get(
                "nw_t_directional"
            ),
            "train_partial_nw_t_directional_60d": horizon_stats["60"].get(
                "nw_t_directional"
            ),
            "train_partial_nw_t_directional_20d_raw": t_20d_raw,
            "train_partial_nw_t_directional_60d_raw": t_60d_raw,
        }
        evaluations.append(evaluation)
        if eligible:
            candidates.append(
                {
                    "factor_id": factor_id,
                    "direction": FACTOR_DIRECTIONS[factor_id],
                    "sign": FACTOR_SIGNS[factor_id],
                    "train_partial_nw_t_directional_20d": evaluation[
                        "train_partial_nw_t_directional_20d"
                    ],
                    "train_partial_nw_t_directional_60d": evaluation[
                        "train_partial_nw_t_directional_60d"
                    ],
                    "train_partial_nw_t_directional_20d_raw": evaluation[
                        "train_partial_nw_t_directional_20d_raw"
                    ],
                    "train_partial_nw_t_directional_60d_raw": evaluation[
                        "train_partial_nw_t_directional_60d_raw"
                    ],
                    "train_partial_directional_mean_20d": evaluation[
                        "train_partial_directional_mean_20d"
                    ],
                    "train_partial_directional_mean_60d": evaluation[
                        "train_partial_directional_mean_60d"
                    ],
                    "train_partial_directional_mean_20d_raw": evaluation[
                        "train_partial_directional_mean_20d_raw"
                    ],
                    "train_partial_directional_mean_60d_raw": evaluation[
                        "train_partial_directional_mean_60d_raw"
                    ],
                    "train_partial_n_dates_20d": evaluation[
                        "train_partial_n_dates_20d"
                    ],
                    "train_partial_n_dates_60d": evaluation[
                        "train_partial_n_dates_60d"
                    ],
                }
            )

    candidates.sort(
        key=lambda row: (
            -float(row["train_partial_nw_t_directional_20d_raw"]),
            -float(row["train_partial_nw_t_directional_60d_raw"]),
            str(row["factor_id"]),
        )
    )
    return {
        "status": "watch_candidate" if candidates else "rejected",
        "watch_candidate": candidates[0] if candidates else None,
        "candidate_count": len(candidates),
        "max_candidates": 1,
        "train_only": True,
        "disposition_windows": list(DISPOSITION_WINDOWS),
        "disclosure_only_windows": list(DISCLOSURE_ONLY_WINDOWS),
        "rule": (
            "both 20d and 60d train partial directional means > 0 and both "
            "train partial directional NW t >= 1.0 with >= 60 valid dates; "
            "rank by train 20d t, train 60d t, then factor_id"
        ),
        "evaluations": evaluations,
    }


def analyze_panel(panel: pl.DataFrame) -> dict[str, Any]:
    """Build the complete R667 statistical payload without IO or publication."""
    prepared = prepare_panel(panel)
    last_date = prepared["date"].max()
    factors = {
        factor_id: evaluate_factor(prepared, factor_id)
        for factor_id in FACTOR_DIRECTIONS
    }
    train_metrics = train_metrics_from_factors(factors)
    disposition = train_disposition(train_metrics)
    first_date = prepared["date"].min()
    return {
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "statistical_only": True,
        "portfolio_claim": PORTFOLIO_CLAIM,
        "inference_scope": INFERENCE_SCOPE,
        "label_definition": (
            "panel-wide unique-date calendar: at t the target is the h-th later "
            "calendar session, then the same symbol's target close is joined; "
            "missing/invalid target price makes both label and label_end null; "
            "not a t+1 executable return"
        ),
        "horizons": list(HORIZONS),
        "windows": {
            name: {"start": begin.isoformat(), "end": finish.isoformat()}
            for name, (begin, finish) in WINDOWS.items()
        },
        "cutoff": CUTOFF.isoformat(),
        "min_cross_section": MIN_CROSS_SECTION,
        "min_valid_dates": MIN_VALID_DATES,
        "train_nw_t_min": TRAIN_NW_T_MIN,
        "newey_west_lag_rule": "horizon",
        "yearly_min_dates": YEARLY_MIN_DATES,
        "factor_directions": dict(FACTOR_DIRECTIONS),
        "factor_signs": dict(FACTOR_SIGNS),
        "panel": {
            "rows": int(prepared.height),
            "dates": int(prepared["date"].n_unique()),
            "symbols": int(prepared["symbol"].n_unique()),
            "first_date": first_date.isoformat() if first_date is not None else None,
            "last_date": last_date.isoformat() if last_date is not None else None,
            "duplicate_date_symbol_rows": 0,
        },
        "factors": factors,
        "train_metrics": train_metrics,
        "disposition": disposition,
        "disposition_windows": list(DISPOSITION_WINDOWS),
        "disclosure_only_windows": list(DISCLOSURE_ONLY_WINDOWS),
        "known_limits": [
            "statistical_screen only; not a portfolio return, tradable alpha, order, or production activation",
            "20/60 labels are close-to-close and not executable t+1 open returns",
            "horizons use the panel-wide session calendar; missing target sessions are unknown rather than shifted forward",
            "fixed current HS300 membership creates survivorship bias; no historical PIT claim",
            "validation, recent and full windows are disclosure-only and never enter disposition",
            "p values are descriptive; no BH screening or production significance claim",
        ],
    }


__all__ = [
    "CUTOFF",
    "DISCLOSURE_ONLY_WINDOWS",
    "DISPOSITION_WINDOWS",
    "FACTOR_DIRECTIONS",
    "FACTOR_SIGNS",
    "HORIZONS",
    "INFERENCE_SCOPE",
    "LABEL_COLUMNS",
    "LABEL_END_COLUMNS",
    "MIN_CROSS_SECTION",
    "MIN_VALID_DATES",
    "PORTFOLIO_CLAIM",
    "RECENT_START",
    "RESEARCH_ID",
    "RESEARCH_TYPE",
    "TRAIN_END",
    "TRAIN_NW_T_MIN",
    "TRAIN_START",
    "VALIDATION_END",
    "VALIDATION_START",
    "WINDOWS",
    "YEARLY_MIN_DATES",
    "analyze_panel",
    "daily_partial_ic",
    "daily_raw_ic",
    "evaluate_factor",
    "prepare_panel",
    "series_sha256",
    "train_disposition",
    "train_metrics_from_factors",
    "window_coverage",
    "window_statistics",
    "yearly_signs",
]
