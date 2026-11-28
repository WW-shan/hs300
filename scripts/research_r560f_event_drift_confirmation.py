#!/usr/bin/env python3
"""R560F: event drift after T+1 confirmation."""
from __future__ import annotations

import hashlib
import json
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

RESEARCH_TYPE = "statistical_screen"
RESEARCH_ID = "R560F"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/"
    "r560f_event_drift_confirmation_preregistration.json"
)
RUNNER = "scripts/research_r560f_event_drift_confirmation.py"
DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = RESEARCH / "r560f_event_drift_confirmation_preregistration.json"
RESULT = RESEARCH / "r560f_event_drift_confirmation_result.json"
MARKDOWN = RESEARCH / "r560f_event_drift_confirmation_result.md"
EVENT_ROWS = RESEARCH / "r560f_event_drift_confirmation_event_rows.parquet"
R560C_EVENTS = RESEARCH / "r560c_event_aware_earnings_surprises_event_rows.parquet"
R560C_RESULT = RESEARCH / "r560c_event_aware_earnings_surprises_result.json"
R560D_ATTEMPT_FAILURE = RESEARCH / "r560d_attempt1_empty_cross_section_schema_failure.json"
R560D_ATTEMPT_PREREG = RESEARCH / "r560d_event_drift_confirmation_preregistration.json"
R560E_ATTEMPT_FAILURE = RESEARCH / "r560e_attempt1_preregistration_contract_failure.json"
R560E_ATTEMPT_PREREG = RESEARCH / "r560e_event_drift_confirmation_preregistration.json"
MEMBERSHIP = RESEARCH / "r526_unified_pit_bundle_window" / "daily_snapshots.parquet"
INDUSTRY = RESEARCH / "r526_unified_pit_bundle_window" / "industry_history.parquet"
EXT_TIMESERIES = DATA / "ext_data" / "alt_hs300" / "timeseries"
REGIME = DATA / "regime_history" / "part.parquet"
INDEX_DAILY = DATA / "kline_index_daily"
BENCHMARK_SYMBOL = "000300.SH"

START = date(2022, 5, 5)
TRAIN_END = date(2024, 12, 31)
VALIDATION_START = date(2025, 1, 1)
VALIDATION_END = date(2025, 10, 13)
RECENT_START = date(2025, 10, 14)
END = date(2026, 11, 5)
LOAD_START = date(2018, 1, 1)
HORIZONS = (20, 60)
MIN_MONTH_EVENTS = 5
MAX_FDR_Q = 0.20
MIN_TRAIN_MEAN = 0.01
MIN_VALIDATION_MEAN = 0.005
MIN_SIGN_RATIO = 0.55
MIN_CONFIRMATION_IC_MONTHS = 10
CONFIRMATION_SIGNALS = (
    "turnover_confirm",
    "close_position_confirm",
    "market_confirm",
    "industry_confirm",
    "quiet_turnover_risk_filter",
)
PRIMARY_CANDIDATES = (
    "positive_event_x_turnover",
    "positive_event_x_close_position",
    "positive_event_x_market",
    "positive_event_x_industry",
    "negative_event_x_quiet_turnover",
)
SCORING_FACTORS = (
    "turnover_z_60d",
    "close_position",
    "vol_ratio_10d",
    "turnover_ratio_5d",
    "vol_price_corr_20d",
    "vol_trend_5_60",
)
MIN_CROSS_SECTION = 30
CANDIDATE_DEFINITIONS = {
    "positive_event_x_turnover": ("positive_event", "turnover_z_60d"),
    "positive_event_x_close_position": ("positive_event", "close_position"),
    "positive_event_x_market": ("positive_event", "market_score"),
    "positive_event_x_industry": ("positive_event", "stock_rel_industry_20d"),
    "negative_event_x_quiet_turnover": ("negative_event", "quiet_turnover"),
}
ATTACHMENT_COLUMNS = (
    "symbol",
    "report_date",
    "announce_date",
    "event_source",
    "event_occurrence",
    "strength",
    "bounded_strength",
    "positive_event",
    "negative_event",
    "confirmation_date",
    "close_position",
    "turnover_z_60d",
    "quiet_turnover",
    "vol_ratio_10d",
    "turnover_ratio_5d",
    "vol_price_corr_20d",
    "vol_trend_5_60",
    "market_score",
    "market_emotion_score",
    "industry_rps_20d",
    "stock_rel_industry_20d",
    "industry_context_available",
    "positive_event_x_turnover_signal",
    "positive_event_x_close_position_signal",
    "positive_event_x_market_signal",
    "positive_event_x_industry_signal",
    "negative_event_x_quiet_turnover_signal",
    "entry_date_60d",
    "exit_date_60d",
    "forward_car_60d",
)


def scientific_design() -> dict[str, Any]:
    return {
        "amends_failed_attempt": R560E_ATTEMPT_FAILURE.relative_to(ROOT).as_posix(),
        "preserves_failed_preregistration": R560E_ATTEMPT_PREREG.relative_to(ROOT).as_posix(),
        "amend_reason": (
            "R560E failed at publication because its strict execution contract rejected "
            "extra timing fields; R560F preserves every statistical rule and maps timing "
            "to matching, while R560D's empty-schema failure remains hash-bound."
        ),
        "candidates": list(PRIMARY_CANDIDATES),
        "confirmation_signals": list(CONFIRMATION_SIGNALS),
        "horizons": list(HORIZONS),
        "windows": {
            "start": str(START),
            "train_end": str(TRAIN_END),
            "validation_start": str(VALIDATION_START),
            "validation_end": str(VALIDATION_END),
            "recent_start": str(RECENT_START),
            "end": str(END),
        },
        "execution": {
            "matching": "announcement_next_session_close_to_t_plus_two_open",
            "cost_multiplier": 2,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "confirmation_timing": "announcement_next_session_close",
        "entry_timing": "confirmation_next_session_open",
        "cost_multipliers": [3, 5],
        "cost_policy": "2x baseline; 3x stress; 5x warning only",
        "event_strength_transform": "sign(x)*abs(x)/(1+abs(x))",
        "confirmation_formulas": {
            "positive_event_x_turnover": "positive_event * turnover_z_60d",
            "positive_event_x_close_position": "positive_event * close_position",
            "positive_event_x_market": "positive_event * market_score",
            "positive_event_x_industry": "positive_event * stock_rel_industry_20d",
            "negative_event_x_quiet_turnover": "negative_event * (-turnover_z_60d)",
        },
        "benchmark": "000300.SH index open-to-open",
        "cross_section_minimum": MIN_CROSS_SECTION,
        "cross_section_sample_rule": (
            "audit only confirmation dates with an entry session and full 60-session "
            "open-to-open exit window; never backfill or shorten the horizon"
        ),
        "gates": {
            "minimum_monthly_events": MIN_MONTH_EVENTS,
            "train_mean_min": MIN_TRAIN_MEAN,
            "validation_mean_min": MIN_VALIDATION_MEAN,
            "sign_ratio_min": MIN_SIGN_RATIO,
            "fdr_q_max": MAX_FDR_Q,
            "confirmation_ic_months_min": MIN_CONFIRMATION_IC_MONTHS,
            "interaction_must_beat_both_legs_train_and_validation": True,
            "recent_policy": "report_only_not_used_for_selection",
        },
        "standard_validation": {
            "suite_version": "v1",
            "gbm": {
                "required": False,
                "status": "not_applicable",
                "reason": "Event study produces no portfolio path",
            },
            "parameter_mc": {
                "required": False,
                "status": "not_applicable",
                "reason": "Confirmation formulas are frozen before evaluation",
            },
        },
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    }


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def frame_hash(frame: pl.DataFrame) -> str:
    digest = hashlib.sha256()
    digest.update(str(frame.schema).encode("utf-8"))
    digest.update(b"\0")
    digest.update(frame.sort(frame.columns).write_csv().encode("utf-8"))
    return digest.hexdigest()


def serialize_parquet(frame: pl.DataFrame) -> bytes:
    import io

    buffer = io.BytesIO()
    frame.write_parquet(buffer)
    return buffer.getvalue()


def bounded_event_strength(strength: float | None) -> float | None:
    if strength is None:
        return None
    value = float(strength)
    if value != value or value in (float("inf"), float("-inf")):
        return None
    return value / (1.0 + abs(value)) if value >= 0 else -abs(value) / (1.0 + abs(value))


def next_trading_session(dates: list[date], announce_date: date) -> date | None:
    return next((value for value in sorted(set(dates)) if value > announce_date), None)


def _series_maps(series: dict[str, tuple[list[date], list[float]]], symbol: str):
    if symbol not in series:
        return None
    dates, opens = series[symbol]
    if len(dates) != len(opens):
        raise ValueError("series dates and opens must align")
    return dates, opens


def compute_forward_car(
    *,
    symbol: str,
    announce_date: date,
    horizon: int,
    series: dict[str, tuple[list[date], list[float]]],
    benchmark: dict[date, float],
    trading_dates: list[date],
) -> dict[str, Any]:
    if horizon <= 0:
        raise ValueError("horizon must be positive")
    mapped = _series_maps(series, symbol)
    if mapped is None:
        return {"eligible": False, "reason": "missing_symbol"}
    dates, opens = mapped
    confirmation_date = next_trading_session(dates, announce_date)
    if confirmation_date is None:
        return {"eligible": False, "reason": "missing_confirmation"}
    confirmation_index = dates.index(confirmation_date)
    entry_index = confirmation_index + 1
    if entry_index + horizon > len(dates) - 1:
        return {"eligible": False, "reason": "insufficient_price_window"}
    entry_date = dates[entry_index]
    exit_date = dates[entry_index + horizon]
    entry_open, exit_open = opens[entry_index], opens[entry_index + horizon]
    if entry_open is None or exit_open is None or entry_open <= 0 or exit_open <= 0:
        return {"eligible": False, "reason": "invalid_open"}
    # load_benchmark labels each key with the open-to-open return ending on that
    # date. Therefore (entry_date, exit_date] is the matching interval.
    benchmark_dates = [value for value in trading_dates if entry_date < value <= exit_date]
    if not benchmark_dates or any(value not in benchmark for value in benchmark_dates):
        return {"eligible": False, "reason": "benchmark_gap"}
    benchmark_return = 1.0
    for value in benchmark_dates:
        benchmark_return *= 1.0 + benchmark[value]
    stock_return = exit_open / entry_open - 1.0
    return {
        "eligible": True,
        "symbol": symbol,
        "confirmation_date": confirmation_date,
        "entry_date": entry_date,
        "exit_date": exit_date,
        "entry_open": float(entry_open),
        "exit_open": float(exit_open),
        "stock_return": float(stock_return),
        "benchmark_return": float(benchmark_return - 1.0),
        "forward_car": float(stock_return - (benchmark_return - 1.0)),
    }


def confirmation_snapshot(
    prices: pl.DataFrame,
    *,
    symbol: str,
    announce_date: date,
) -> dict[str, Any]:
    frame = prices.filter(pl.col("symbol") == symbol).sort("date")
    dates = frame["date"].to_list()
    confirmation_date = next_trading_session(dates, announce_date)
    if confirmation_date is None:
        return {"eligible": False, "reason": "missing_confirmation"}
    cutoff = frame.filter(pl.col("date") <= confirmation_date)
    return {
        "eligible": True,
        "symbol": symbol,
        "confirmation_date": confirmation_date,
        "frame_hash": frame_hash(cutoff),
        "rows": cutoff.height,
    }


def add_interaction(
    frame: pl.DataFrame,
    event_column: str,
    confirmation_column: str,
    output_column: str,
) -> pl.DataFrame:
    if event_column not in frame or confirmation_column not in frame:
        raise ValueError("interaction source columns missing")
    return frame.with_columns(
        pl.when(
            pl.col(event_column).is_not_null()
            & pl.col(event_column).is_finite()
            & pl.col(confirmation_column).is_not_null()
            & pl.col(confirmation_column).is_finite()
        )
        .then(pl.col(event_column) * pl.col(confirmation_column))
        .otherwise(None)
        .alias(output_column)
    )


def confirmation_columns(frame: pl.DataFrame) -> pl.DataFrame:
    work = frame.with_columns((-pl.col("turnover_z_60d")).alias("quiet_turnover"))
    for name, (event_column, confirmation_column) in CANDIDATE_DEFINITIONS.items():
        if event_column not in work or confirmation_column not in work:
            continue
        work = add_interaction(
            work,
            event_column,
            confirmation_column,
            f"{name}_signal",
        )
    return work


def forward_open_return(
    prices: pl.DataFrame,
    *,
    symbol: str,
    confirmation_date: date,
    horizon: int,
    trading_dates: list[date],
) -> dict[str, Any]:
    if horizon <= 0:
        raise ValueError("horizon must be positive")
    entry_date = next_trading_session(trading_dates, confirmation_date)
    if entry_date is None:
        return {"eligible": False, "reason": "missing_entry_session"}
    try:
        entry_index = trading_dates.index(entry_date)
    except ValueError:
        return {"eligible": False, "reason": "entry_not_in_trading_calendar"}
    exit_index = entry_index + horizon
    if exit_index >= len(trading_dates):
        return {"eligible": False, "reason": "insufficient_price_window"}
    exit_date = trading_dates[exit_index]
    selected = prices.filter(
        (pl.col("symbol") == symbol)
        & pl.col("date").is_in([entry_date, exit_date])
    ).select("date", "open")
    if selected.height != 2:
        return {"eligible": False, "reason": "missing_open"}
    opens = {
        row["date"]: row["open"]
        for row in selected.iter_rows(named=True)
    }
    entry_open = opens.get(entry_date)
    exit_open = opens.get(exit_date)
    if (
        entry_open is None
        or exit_open is None
        or entry_open <= 0
        or exit_open <= 0
        or float(entry_open) != float(entry_open)
        or float(exit_open) != float(exit_open)
    ):
        return {"eligible": False, "reason": "invalid_open"}
    return {
        "eligible": True,
        "symbol": symbol,
        "entry_date": entry_date,
        "exit_date": exit_date,
        "forward_return": float(exit_open / entry_open - 1.0),
    }


def cross_section_confirmation(
    frame: pl.DataFrame,
    *,
    confirmation_date: date,
    factor_column: str,
    forward_returns: dict[str, float],
) -> dict[str, Any]:
    if "symbol" not in frame or "date" not in frame or factor_column not in frame:
        raise ValueError("cross-section columns missing")
    returns = pl.DataFrame(
        {
            "symbol": list(forward_returns),
            "forward_return": [float(value) for value in forward_returns.values()],
        },
        schema={"symbol": pl.String, "forward_return": pl.Float64},
    )
    work = (
        frame.filter(pl.col("date") == confirmation_date)
        .select("symbol", pl.col(factor_column).cast(pl.Float64))
        .join(returns, on="symbol", how="inner")
        .filter(
            pl.col(factor_column).is_not_null()
            & pl.col(factor_column).is_finite()
            & pl.col("forward_return").is_not_null()
            & pl.col("forward_return").is_finite()
        )
    )
    if work.height < MIN_CROSS_SECTION:
        return {
            "eligible": False,
            "reason": "insufficient_cross_section",
            "confirmation_date": confirmation_date,
            "n": work.height,
        }
    ic = work.select(
        pl.corr(
            pl.col(factor_column).rank("average"),
            pl.col("forward_return").rank("average"),
        )
    ).item()
    return {
        "eligible": True,
        "confirmation_date": confirmation_date,
        "factor": factor_column,
        "n": work.height,
        "ic": round(float(ic), 8),
    }


def market_time_series_ic(
    frame: pl.DataFrame,
    *,
    signal_column: str,
    return_column: str,
    minimum: int,
) -> dict[str, Any]:
    required = {"confirmation_date", "symbol", signal_column, return_column}
    missing = required.difference(frame.columns)
    if missing:
        raise ValueError(f"market time-series IC columns missing: {sorted(missing)}")
    work = (
        frame.select(
            pl.col("confirmation_date"),
            pl.col("symbol"),
            pl.col(signal_column).cast(pl.Float64),
            pl.col(return_column).cast(pl.Float64),
        )
        .filter(
            pl.col(signal_column).is_not_null()
            & pl.col(signal_column).is_finite()
            & pl.col(return_column).is_not_null()
            & pl.col(return_column).is_finite()
        )
        .group_by("confirmation_date")
        .agg(
            pl.col("symbol").n_unique().alias("n_symbols"),
            pl.col(signal_column).first().alias("signal"),
            pl.col(return_column).first().alias("market_return"),
        )
        .filter((pl.col("n_symbols") > 0) & pl.col("market_return").is_not_null())
        .sort("confirmation_date")
    )
    if work.height < minimum:
        return {"n": work.height, "ic": None, "minimum": minimum}
    ic = work.select(
        pl.corr(
            pl.col("signal").rank("average"),
            pl.col("market_return").rank("average"),
        )
    ).item()
    return {
        "n": work.height,
        "ic": round(float(ic), 8) if ic is not None and float(ic) == float(ic) else None,
        "minimum": minimum,
    }


def require_complete_cross_sections(results: list[dict[str, Any]]) -> None:
    for result in results:
        if result.get("eligible") is not True or int(result.get("n") or 0) < MIN_CROSS_SECTION:
            raise RuntimeError(
                "cross-section incomplete: "
                f"confirmation_date={result.get('confirmation_date')} "
                f"n={result.get('n')} reason={result.get('reason')}"
            )


def attach_asof_context(
    events: pl.DataFrame,
    regime: pl.DataFrame,
    ext: pl.DataFrame,
) -> pl.DataFrame:
    regime_frame = regime.select(
        pl.col("date").cast(pl.Date),
        pl.col("score").cast(pl.Float64).alias("market_score"),
    ).unique("date", keep="last")
    ext_frame = ext.select(
        pl.col("date").cast(pl.Date),
        pl.col("symbol").cast(pl.String),
        pl.col("industry_rps_20d").cast(pl.Float64),
        pl.col("stock_rel_industry_20d").cast(pl.Float64),
        pl.col("market_emotion_score").cast(pl.Float64),
    ).unique(["date", "symbol"], keep="last")
    work = events.join(
        regime_frame,
        left_on="confirmation_date",
        right_on="date",
        how="left",
    )
    work = work.join(
        ext_frame,
        left_on=["confirmation_date", "symbol"],
        right_on=["date", "symbol"],
        how="left",
    )
    return work.with_columns(
        (
            pl.col("industry_rps_20d").is_not_null()
            & pl.col("stock_rel_industry_20d").is_not_null()
        ).alias("industry_context_available")
    )


def _cross_section_period_stats(
    daily: list[dict[str, Any]], start: date, end: date
) -> dict[str, Any]:
    values = [
        float(row["ic"])
        for row in daily
        if row.get("eligible")
        and row.get("ic") is not None
        and start <= row["confirmation_date"] <= end
    ]
    if not values:
        return {"days": 0, "mean": None, "sign_ratio": None}
    return {
        "days": len(values),
        "mean": round(sum(values) / len(values), 8),
        "sign_ratio": round(sum(value > 0 for value in values) / len(values), 6),
    }


def _market_period_stats(
    frame: pl.DataFrame,
    *,
    signal_column: str,
    start: date,
    end: date,
) -> dict[str, Any]:
    subset = frame.filter(
        (pl.col("confirmation_date") >= start)
        & (pl.col("confirmation_date") <= end)
    )
    return market_time_series_ic(
        subset,
        signal_column=signal_column,
        return_column="market_return",
        minimum=2,
    )


def build_cross_section_audit(root: Path, events: pl.DataFrame) -> dict[str, Any]:
    membership = load_membership(root)
    confirmation_dates = sorted(
        events.filter(pl.col("confirmation_date").is_not_null())["confirmation_date"].unique().to_list()
    )
    if not confirmation_dates:
        raise RuntimeError("cross-section confirmation dates are empty")
    symbols = sorted(membership["symbol"].unique().to_list())
    prices = load_prices(root, symbols)
    ext = load_ext(root)
    regime = pl.read_parquet(root / REGIME.relative_to(ROOT)).select(
        pl.col("date").cast(pl.Date),
        pl.col("score").cast(pl.Float64).alias("market_score"),
    ).unique("date", keep="last")
    trading_dates, _ = load_benchmark(root)
    trading_dates = sorted(trading_dates)

    member_rows = (
        membership.filter(pl.col("date").is_in(confirmation_dates))
        .select(pl.col("date"), pl.col("symbol"))
    )
    panel = (
        member_rows.join(
            prices,
            on=["date", "symbol"],
            how="inner",
        )
        .join(
            ext.unique(["date", "symbol"], keep="last"),
            on=["date", "symbol"],
            how="left",
        )
        .join(regime, on="date", how="left")
        .with_columns((-pl.col("turnover_z_60d")).alias("quiet_turnover"))
        .sort(["date", "symbol"])
    )

    forward_rows: list[dict[str, Any]] = []
    for confirmation_date in confirmation_dates:
        day_members = membership.filter(pl.col("date") == confirmation_date)
        for symbol in day_members["symbol"].to_list():
            result = forward_open_return(
                prices,
                symbol=symbol,
                confirmation_date=confirmation_date,
                horizon=60,
                trading_dates=trading_dates,
            )
            if result.get("eligible"):
                forward_rows.append(
                    {
                        "date": confirmation_date,
                        "symbol": symbol,
                        "forward_return": result["forward_return"],
                    }
                )
    if not forward_rows:
        raise RuntimeError("cross-section forward returns are empty")
    forward_frame = pl.DataFrame(forward_rows).unique(["date", "symbol"], keep="last")
    panel = panel.join(forward_frame, on=["date", "symbol"], how="left")
    complete_dates = sorted(forward_frame["date"].unique().to_list())
    incomplete_dates = sorted(set(confirmation_dates).difference(complete_dates))
    panel = panel.filter(pl.col("date").is_in(complete_dates))

    stock_signals: dict[str, Any] = {}
    for factor_column in (
        "turnover_z_60d",
        "close_position",
        "stock_rel_industry_20d",
        "quiet_turnover",
    ):
        daily = []
        for confirmation_date in complete_dates:
            forward_returns = {
                row["symbol"]: row["forward_return"]
                for row in forward_frame.filter(pl.col("date") == confirmation_date)
                .select("symbol", "forward_return")
                .iter_rows(named=True)
            }
            result = cross_section_confirmation(
                panel,
                confirmation_date=confirmation_date,
                factor_column=factor_column,
                forward_returns=forward_returns,
            )
            daily.append(result)
        require_complete_cross_sections(daily)
        monthly = (
            pl.DataFrame(
                [
                    {
                        "confirmation_date": row["confirmation_date"],
                        "ic": row["ic"],
                        "n": row["n"],
                    }
                    for row in daily
                    if row.get("eligible")
                ]
            )
            .with_columns(pl.col("confirmation_date").dt.truncate("1mo").alias("month"))
            .group_by("month")
            .agg(
                pl.len().alias("days"),
                pl.col("ic").mean().alias("ic"),
            )
            .sort("month")
        )
        stock_signals[factor_column] = {
            "daily": [
                {
                    "confirmation_date": str(row["confirmation_date"]),
                    "n": row["n"],
                    "ic": row["ic"],
                }
                for row in daily
            ],
            "monthly": [
                {"month": str(row["month"]), "days": row["days"], "ic": round(float(row["ic"]), 8)}
                for row in monthly.iter_rows(named=True)
            ],
            "periods": {
                "train": _cross_section_period_stats(daily, START, TRAIN_END),
                "validation": _cross_section_period_stats(
                    daily, VALIDATION_START, VALIDATION_END
                ),
                "recent": _cross_section_period_stats(daily, RECENT_START, END),
            },
        }

    market_daily = (
        panel.group_by("date")
        .agg(
            pl.col("market_score").first().alias("market_score"),
            pl.col("market_emotion_score").first().alias("market_emotion_score"),
            pl.col("forward_return").mean().alias("market_return"),
        )
        .rename({"date": "confirmation_date"})
        .with_columns(pl.lit("MARKET").alias("symbol"))
        .sort("confirmation_date")
    )
    market_signals = {}
    for signal_column in ("market_score", "market_emotion_score"):
        market_signals[signal_column] = {
            "full": market_time_series_ic(
                market_daily,
                signal_column=signal_column,
                return_column="market_return",
                minimum=2,
            ),
            "train": _market_period_stats(
                market_daily,
                signal_column=signal_column,
                start=START,
                end=TRAIN_END,
            ),
            "validation": _market_period_stats(
                market_daily,
                signal_column=signal_column,
                start=VALIDATION_START,
                end=VALIDATION_END,
            ),
            "recent": _market_period_stats(
                market_daily,
                signal_column=signal_column,
                start=RECENT_START,
                end=END,
            ),
        }

    return {
        "horizon": 60,
        "minimum_cross_section": MIN_CROSS_SECTION,
        "confirmation_dates": len(complete_dates),
        "panel_rows": panel.height,
        "stock_signals": stock_signals,
        "market_signals": market_signals,
        "coverage": {
            "membership_dates": int(membership["date"].n_unique()),
            "confirmation_dates": len(complete_dates),
            "incomplete_window_dates": [str(value) for value in incomplete_dates],
            "forward_return_rows": forward_frame.height,
        },
    }


def monthly_ic(
    frame: pl.DataFrame,
    factor_column: str,
    return_column: str,
    *,
    minimum: int = MIN_MONTH_EVENTS,
) -> pl.DataFrame:
    work = frame.filter(
        pl.col(factor_column).is_not_null()
        & pl.col(factor_column).is_finite()
        & pl.col(return_column).is_not_null()
        & pl.col(return_column).is_finite()
    ).with_columns(pl.col("announce_date").dt.truncate("1mo").alias("month"))
    return (
        work.group_by("month")
        .agg(
            pl.len().alias("n"),
            pl.corr(
                pl.col(factor_column).rank("average"),
                pl.col(return_column).rank("average"),
            ).alias("ic"),
        )
        .filter((pl.col("n") >= minimum) & pl.col("ic").is_finite())
        .sort("month")
    )


def period_stats(ic: pl.DataFrame, start: date, end: date, horizon: int) -> dict[str, Any]:
    from app.backtest import stats_v2

    values = (
        ic.filter((pl.col("month") >= start) & (pl.col("month") <= end))["ic"]
        .drop_nulls()
        .to_numpy()
    )
    if values.size == 0:
        return {"months": 0, "mean": None, "p_value": None, "sign_ratio": None, "nw_t": None}
    nw = stats_v2.newey_west_t(values, lag=horizon)
    p_value = stats_v2.normal_two_sided_p(nw[0]) if nw is not None else None
    return {
        "months": int(values.size),
        "mean": round(float(values.mean()), 8),
        "p_value": round(float(p_value), 8) if p_value is not None else None,
        "sign_ratio": round(float((values > 0).mean()), 6),
        "nw_t": round(float(nw[0]), 6) if nw is not None else None,
    }


def candidate_gate(candidate: dict[str, Any]) -> dict[str, Any]:
    event = candidate.get("event") or {}
    confirmation = candidate.get("confirmation") or {}
    interaction = candidate.get("interaction") or {}
    train = interaction.get("train") or {}
    validation = interaction.get("validation") or {}
    checks = {
        "train_months_ge_minimum": int(train.get("months") or 0) >= MIN_CONFIRMATION_IC_MONTHS,
        "validation_months_ge_minimum": int(validation.get("months") or 0) >= 4,
        "train_mean_ge_0_01": float(train.get("mean") or 0.0) >= MIN_TRAIN_MEAN,
        "validation_mean_ge_0_005": float(validation.get("mean") or 0.0) >= MIN_VALIDATION_MEAN,
        "train_sign_ratio_ge_0_55": float(train.get("sign_ratio") or 0.0) >= MIN_SIGN_RATIO,
        "validation_sign_ratio_ge_0_55": float(validation.get("sign_ratio") or 0.0) >= MIN_SIGN_RATIO,
        "fdr_q_le_0_20": interaction.get("q_value") is not None
        and float(interaction["q_value"]) <= MAX_FDR_Q,
        "interaction_beats_event_train": float(train.get("mean") or 0.0)
        > float((event.get("train") or {}).get("mean") or 0.0),
        "interaction_beats_event_validation": float(validation.get("mean") or 0.0)
        > float((event.get("validation") or {}).get("mean") or 0.0),
        "interaction_beats_confirmation_train": float(train.get("mean") or 0.0)
        > float((confirmation.get("train") or {}).get("mean") or 0.0),
        "interaction_beats_confirmation_validation": float(validation.get("mean") or 0.0)
        > float((confirmation.get("validation") or {}).get("mean") or 0.0),
    }
    checks["interaction_beats_event"] = (
        checks["interaction_beats_event_train"]
        and checks["interaction_beats_event_validation"]
    )
    checks["interaction_beats_confirmation"] = (
        checks["interaction_beats_confirmation_train"]
        and checks["interaction_beats_confirmation_validation"]
    )
    return {
        "checks": checks,
        "selection_pass": all(checks.values()),
        "recent_is_diagnostic_only": True,
        "conclusion": "finalist" if all(checks.values()) else "rejected",
    }


def input_paths(root: Path) -> dict[str, Path]:
    return {
        "r560c_events": root / R560C_EVENTS.relative_to(ROOT),
        "r560c_result": root / R560C_RESULT.relative_to(ROOT),
        "r560d_attempt_failure": root / R560D_ATTEMPT_FAILURE.relative_to(ROOT),
        "r560d_attempt_preregistration": root / R560D_ATTEMPT_PREREG.relative_to(ROOT),
        "r560e_attempt_failure": root / R560E_ATTEMPT_FAILURE.relative_to(ROOT),
        "r560e_attempt_preregistration": root / R560E_ATTEMPT_PREREG.relative_to(ROOT),
        "membership": root / MEMBERSHIP.relative_to(ROOT),
        "industry": root / INDUSTRY.relative_to(ROOT),
        "regime": root / REGIME.relative_to(ROOT),
        "ext_timeseries": root / EXT_TIMESERIES.relative_to(ROOT),
        "kline_daily_enriched": root / "data" / "kline_daily_enriched",
        "kline_index_daily": root / "data" / "kline_index_daily",
    }


def input_hash(path: Path) -> str:
    digest = hashlib.sha256()
    if path.is_file():
        digest.update(b"file\0")
        digest.update(path.read_bytes())
        return digest.hexdigest()
    if not path.is_dir():
        raise FileNotFoundError(path)
    files = sorted(item for item in path.rglob("*") if item.is_file())
    if not files:
        raise FileNotFoundError(path)
    for item in files:
        digest.update(b"path\0")
        digest.update(item.relative_to(path).as_posix().encode("utf-8"))
        digest.update(b"\0content\0")
        digest.update(item.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def attachment_columns() -> list[str]:
    return list(ATTACHMENT_COLUMNS)


def load_prices(root: Path, symbols: list[str]) -> pl.DataFrame:
    paths = sorted((root / "data/kline_daily_enriched").glob("date=*/part.parquet"))
    if not paths:
        raise FileNotFoundError("kline_daily_enriched is empty")
    prices = (
        pl.scan_parquet([str(path) for path in paths], extra_columns="ignore")
        .filter(
            pl.col("symbol").is_in(symbols)
            & (pl.col("date") >= LOAD_START)
            & (pl.col("date") <= END)
        )
        .select(
            "symbol", "date", "open", "high", "low", "close", "volume", "amount", "turnover_rate"
        )
        .collect()
        .sort(["symbol", "date"])
    )
    from app.strategy.scoring import materialize_scoring_columns

    return materialize_scoring_columns(prices, SCORING_FACTORS)


def load_benchmark(root: Path) -> tuple[dict[date, float], list[date]]:
    paths = sorted((root / INDEX_DAILY.relative_to(ROOT)).glob("date=*/part.parquet"))
    if not paths:
        raise FileNotFoundError("kline_index_daily is empty")
    frame = (
        pl.scan_parquet([str(path) for path in paths], extra_columns="ignore")
        .filter(
            (pl.col("symbol") == BENCHMARK_SYMBOL)
            & (pl.col("date") >= LOAD_START)
            & (pl.col("date") <= END)
            & pl.col("open").is_not_null()
            & pl.col("open").is_finite()
            & (pl.col("open") > 0)
        )
        .select("date", "open")
        .collect()
        .sort("date")
    )
    if frame.height < 2:
        raise RuntimeError("000300.SH benchmark unavailable")
    # Date t labels the open-to-open return from t-1 open to t open, matching the
    # stock return interval [entry_date, exit_date).
    returns = {
        frame["date"][index]: float(frame["open"][index] / frame["open"][index - 1] - 1.0)
        for index in range(1, frame.height)
    }
    return returns, frame["date"].to_list()


def load_membership(root: Path) -> pl.DataFrame:
    return (
        pl.read_parquet(root / MEMBERSHIP.relative_to(ROOT), columns=["query_date", "symbol"])
        .select(pl.col("query_date").cast(pl.Date).alias("date"), pl.col("symbol").cast(pl.String))
        .drop_nulls()
        .unique()
        .sort(["date", "symbol"])
    )


def load_ext(root: Path) -> pl.DataFrame:
    return (
        pl.scan_parquet(str(root / EXT_TIMESERIES.relative_to(ROOT)), hive_partitioning=True)
        .select(
            pl.col("date").cast(pl.Date),
            pl.col("symbol").cast(pl.String),
            pl.col("industry_rps_20d").cast(pl.Float64),
            pl.col("stock_rel_industry_20d").cast(pl.Float64),
            pl.col("market_emotion_score").cast(pl.Float64),
        )
        .collect()
        .sort(["symbol", "date"])
    )


def build_event_rows(root: Path) -> tuple[pl.DataFrame, dict[str, Any]]:
    source = pl.read_parquet(root / R560C_EVENTS.relative_to(ROOT)).select(
        "symbol",
        "report_date",
        "announce_date",
        "event_source",
        "event_occurrence",
        "strength",
        "industry_l1",
        "log_float_mv",
    )
    symbols = sorted(source["symbol"].unique().to_list())
    prices = load_prices(root, symbols)
    membership = load_membership(root)
    series = {
        symbol: (group["date"].to_list(), group["open"].to_list())
        for (symbol,), group in prices.group_by("symbol", maintain_order=True)
    }
    benchmark, trading_dates = load_benchmark(root)
    rows: list[dict[str, Any]] = []
    rejected: dict[str, int] = {}
    for row in source.iter_rows(named=True):
        enriched = dict(row)
        enriched["bounded_strength"] = bounded_event_strength(row.get("strength"))
        enriched["positive_event"] = (
            enriched["bounded_strength"]
            if enriched["bounded_strength"] is not None and enriched["bounded_strength"] > 0
            else 0.0 if enriched["bounded_strength"] is not None else None
        )
        enriched["negative_event"] = (
            enriched["bounded_strength"]
            if enriched["bounded_strength"] is not None and enriched["bounded_strength"] < 0
            else 0.0 if enriched["bounded_strength"] is not None else None
        )
        for horizon in HORIZONS:
            result = compute_forward_car(
                symbol=row["symbol"],
                announce_date=row["announce_date"],
                horizon=horizon,
                series=series,
                benchmark=benchmark,
                trading_dates=trading_dates,
            )
            if not result["eligible"]:
                key = f"h{horizon}_{result['reason']}"
                rejected[key] = rejected.get(key, 0) + 1
                continue
            enriched[f"confirmation_date_{horizon}d"] = result["confirmation_date"]
            enriched[f"entry_date_{horizon}d"] = result["entry_date"]
            enriched[f"exit_date_{horizon}d"] = result["exit_date"]
            enriched[f"forward_car_{horizon}d"] = result["forward_car"]
        if any(f"forward_car_{horizon}d" in enriched for horizon in HORIZONS):
            confirmation_date = enriched.get("confirmation_date_20d") or enriched.get(
                "confirmation_date_60d"
            )
            price_row = prices.filter(
                (pl.col("symbol") == row["symbol"]) & (pl.col("date") == confirmation_date)
            )
            if price_row.is_empty():
                rejected["missing_confirmation_price"] = (
                    rejected.get("missing_confirmation_price", 0) + 1
                )
                continue
            confirmation = price_row.row(0, named=True)
            enriched.update(
                {
                    "confirmation_date": confirmation_date,
                    "close_position": confirmation.get("close_position"),
                    "turnover_z_60d": confirmation.get("turnover_z_60d"),
                    "vol_ratio_10d": confirmation.get("vol_ratio_10d"),
                    "turnover_ratio_5d": confirmation.get("turnover_ratio_5d"),
                    "vol_price_corr_20d": confirmation.get("vol_price_corr_20d"),
                    "vol_trend_5_60": confirmation.get("vol_trend_5_60"),
                }
            )
            rows.append(enriched)
    if not rows:
        raise RuntimeError("no eligible R560F events")
    events = pl.DataFrame(rows).sort(["announce_date", "symbol"])
    membership_events = (
        events.sort("announce_date")
        .join_asof(
            membership.rename({"date": "membership_date"}).sort("membership_date"),
            left_on="announce_date",
            right_on="membership_date",
            by="symbol",
            strategy="backward",
            check_sortedness=False,
        )
        .filter(pl.col("membership_date").is_not_null())
        .drop("membership_date")
    )
    return membership_events, {
        "source_events": source.height,
        "amends_failed_attempt": R560D_ATTEMPT_FAILURE.relative_to(ROOT).as_posix(),
        "eligible_events": membership_events.height,
        "rejected": rejected,
        "trading_sessions": len(trading_dates),
        "benchmark_days": len(benchmark),
    }


def _neutralized_interaction_stats(
    events: pl.DataFrame,
    factor_column: str,
    return_column: str,
    *,
    horizon: int,
) -> dict[str, Any]:
    from app.strategy.scoring import neutralize_scoring_columns

    required = {
        "confirmation_date",
        "announce_date",
        "symbol",
        "industry_l1",
        "log_float_mv",
        factor_column,
        return_column,
    }
    missing = required.difference(events.columns)
    if missing:
        raise RuntimeError(f"neutralization context missing columns: {sorted(missing)}")
    base = events.filter(
        pl.col(factor_column).is_not_null()
        & pl.col(factor_column).is_finite()
        & pl.col(return_column).is_not_null()
        & pl.col(return_column).is_finite()
    )
    work = base.filter(
        pl.col("industry_l1").is_not_null()
        & pl.col("log_float_mv").is_not_null()
        & pl.col("log_float_mv").is_finite()
    )
    if work.height < MIN_MONTH_EVENTS:
        raise RuntimeError(
            f"neutralization context has fewer than {MIN_MONTH_EVENTS} eligible events"
        )
    dated = work.with_columns(pl.col("confirmation_date").cast(pl.Date).alias("date"))
    variants = {
        "industry_neutralized": {"industry": "industry_l1"},
        "market_cap_neutralized": {"styles": ["log_float_mv"]},
        "jointly_neutralized": {"industry": "industry_l1", "styles": ["log_float_mv"]},
    }
    diagnostics: dict[str, Any] = {}
    for name, context in variants.items():
        neutral = neutralize_scoring_columns(
            dated,
            [factor_column],
            context,
            universe_col=None,
        )
        ic = monthly_ic(neutral, factor_column, return_column)
        diagnostics[name] = {
            "train": period_stats(ic, START, TRAIN_END, horizon),
            "validation": period_stats(ic, VALIDATION_START, VALIDATION_END, horizon),
            "recent": period_stats(ic, RECENT_START, END, horizon),
            "full": period_stats(ic, START, END, horizon),
        }
    return {
        "factor_id": factor_column,
        "horizon": horizon,
        "eligible_events": work.height,
        "neutralization_missing_context_events": base.height - work.height,
        "industry": "industry_l1",
        "style": "log_float_mv",
        "uses_future_context": False,
        **diagnostics,
    }


def build_candidates(events: pl.DataFrame) -> dict[str, Any]:
    candidates: dict[str, Any] = {}
    horizon = 60
    return_column = f"forward_car_{horizon}d"
    for name, (event_column, confirmation_column) in CANDIDATE_DEFINITIONS.items():
        interaction_column = f"{name}_signal"
        work = events
        event_ic = monthly_ic(work, event_column, return_column)
        confirmation_ic = monthly_ic(work, confirmation_column, return_column)
        interaction_ic = monthly_ic(work, interaction_column, return_column)
        candidates[name] = {
            "factor_id": name,
            "horizon": horizon,
            "event": {
                "train": period_stats(event_ic, START, TRAIN_END, horizon),
                "validation": period_stats(event_ic, VALIDATION_START, VALIDATION_END, horizon),
                "recent": period_stats(event_ic, RECENT_START, END, horizon),
            },
            "confirmation": {
                "train": period_stats(confirmation_ic, START, TRAIN_END, horizon),
                "validation": period_stats(confirmation_ic, VALIDATION_START, VALIDATION_END, horizon),
                "recent": period_stats(confirmation_ic, RECENT_START, END, horizon),
            },
            "interaction": {
                "train": period_stats(interaction_ic, START, TRAIN_END, horizon),
                "validation": period_stats(interaction_ic, VALIDATION_START, VALIDATION_END, horizon),
                "recent": period_stats(interaction_ic, RECENT_START, END, horizon),
            },
            "neutralized_interaction": _neutralized_interaction_stats(
                work,
                interaction_column,
                return_column,
                horizon=horizon,
            ),
        }
    return candidates


def assign_qvalues(candidates: dict[str, Any]) -> None:
    from app.backtest import stats_v2

    keys = list(candidates)
    qvalues = stats_v2.bh_fdr_qvalues(
        [candidates[key]["interaction"]["train"].get("p_value") for key in keys]
    )
    for key, qvalue in zip(keys, qvalues, strict=True):
        candidates[key]["interaction"]["q_value"] = (
            round(float(qvalue), 8) if qvalue is not None else None
        )


def build_payload(root: Path) -> tuple[dict[str, Any], pl.DataFrame]:
    from app.factor_research.standard_validation import (
        build_standard_validation_receipt,
        check_standard_validation_constraints,
    )

    events, data_audit = build_event_rows(root)
    regime = pl.read_parquet(root / REGIME.relative_to(ROOT))
    ext = load_ext(root)
    events = attach_asof_context(events, regime, ext)
    events = confirmation_columns(events)
    cross_section = build_cross_section_audit(root, events)
    candidates = build_candidates(events)
    assign_qvalues(candidates)
    finalists = []
    for key, candidate in candidates.items():
        gate = candidate_gate(candidate)
        candidate["gate"] = gate
        if gate["selection_pass"]:
            finalists.append({"factor_id": key, "primary_horizon": 60})
    receipt = build_standard_validation_receipt(
        {"status": "not_applicable", "reason": "Event study produces no portfolio path"},
        {"status": "not_applicable", "reason": "Confirmation formulas are frozen before evaluation"},
        artifacts=[],
    )
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"R560F standard validation failed: {checked['errors']}")
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "design": scientific_design(),
        "data": {**data_audit, "cross_section_confirmation": cross_section},
        "candidates": candidates,
        "finalists": finalists,
        "standard_validation": receipt,
        "conclusion": "watch_only" if finalists else "rejected",
        "known_limits": [
            "This is an event study, not a portfolio backtest or trading recommendation.",
            "R560C event identity is reused, but all returns are rebuilt from T+2 open.",
            "R560F amends R560D's pre-publication empty-schema failure without changing the hypothesis.",
            "Benchmark excess return uses the project 000300.SH index open-to-open path.",
            "T+1 confirmation is observable only after its close; no same-day return is claimed.",
            "Industry and market context are aligned by the T+1 date.",
            "Confirmation dates without a complete 60-session forward window are excluded before candidate statistics.",
            "Recent-year values are diagnostic only; selection uses training and validation.",
            "No leverage, orders, paper targets or active version are produced.",
        ],
        "negative_knowledge": (
            []
            if finalists
            else [
                "No frozen T+1 confirmation interaction passed the train+validation gates."
            ]
        ),
    }
    attachment = events.select(list(ATTACHMENT_COLUMNS))
    return payload, attachment


def render_markdown(payload: dict[str, Any]) -> str:
    lines = [
        "# R560F 事件漂移确认",
        "",
        "> 统计事件研究，不是组合收益或交易结论；T+1 收盘确认，T+2 开盘进入。",
        "",
        f"- 来源事件：{payload['data']['source_events']:,}",
        f"- 可用事件：{payload['data']['eligible_events']:,}",
        f"- 结论：`{payload['conclusion']}`",
        f"- 候选数：{len(payload['candidates'])}",
        "",
        "## 候选结果",
        "",
    ]
    for key, candidate in payload["candidates"].items():
        interaction = candidate["interaction"]
        lines.extend(
            [
                f"### {key}",
                "",
                f"- train IC：{interaction['train']}",
                f"- validation IC：{interaction['validation']}",
                f"- recent IC（仅披露）：{interaction['recent']}",
                f"- gate：{candidate['gate']}",
                "",
            ]
        )
    lines.extend(
        [
            "## 限制",
            "",
            *[f"- {item}" for item in payload["known_limits"]],
            "",
        ]
    )
    return "\n".join(lines)


def freeze_preregistration(root: Path) -> Path:
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        raise FileExistsError("R560F preregistration already exists")
    design = scientific_design()
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": "Do earnings event surprises become tradeable only after T+1 volume, market and industry confirmation?",
        "hypothesis": "The interaction between announcement surprise and T+1 confirmation outperforms both standalone legs.",
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "data_source": "project_data_with_r560c_event_identity_and_r526_pit_context",
        "input_hashes": {name: input_hash(path) for name, path in input_paths(root).items()},
        "parameters": design,
        "sample": design["windows"],
        "execution": design["execution"],
        "gates": design["gates"],
        "falsification_checks": [
            "selection_uses_training_and_validation_only",
            "recent_not_used_for_selection",
            "announcement_is_post_close",
            "confirmation_is_t_plus_one_close",
            "entry_is_t_plus_two_open",
            "r560c_returns_are_not_reused",
            "r560d_failed_attempt_is_bound_as_input",
            "r560e_failed_attempt_and_preregistration_are_bound_as_inputs",
            "incomplete_forward_windows_are_not_shortened_or_backfilled",
            "event_strength_is_bounded_without_future_ranking",
            "missing_leg_makes_interaction_null",
            "market_and_industry_context_are_asof_t_plus_one",
            "industry_context_missing_fails_closed",
            "interaction_must_beat_event_and_confirmation",
            "no_portfolio_return_claim",
        ],
        "output_policy": design["output_policy"],
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    from app.factor_research.research_contract import ResearchPreregistration

    ResearchPreregistration.model_validate_json(raw)
    PREREG.parent.mkdir(parents=True, exist_ok=True)
    with PREREG.open("xb") as stream:
        stream.write(raw)
    PREREG.with_name(PREREG.name + ".sha256").write_text(
        f"{hashlib.sha256(raw).hexdigest()}  {PREREG.name}\n", encoding="ascii"
    )
    return PREREG


def verify_binding(root: Path) -> None:
    prereg_path = root / RESEARCH_PREREGISTRATION
    sidecar = prereg_path.with_name(prereg_path.name + ".sha256")
    if not prereg_path.is_file() or not sidecar.is_file():
        raise RuntimeError("R560F preregistration or sidecar missing")
    if sidecar.read_text(encoding="ascii").split()[0] != sha256(prereg_path):
        raise RuntimeError("R560F preregistration sidecar mismatch")
    prereg = json.loads(prereg_path.read_text(encoding="utf-8"))
    if prereg["runner_sha256"] != sha256(Path(__file__).resolve()):
        raise RuntimeError("R560F runner hash no longer matches preregistration")
    for name, path in input_paths(root).items():
        if prereg.get("input_hashes", {}).get(name) != input_hash(path):
            raise RuntimeError(f"R560F input changed: {name}")


def publish_result(payload: dict[str, Any], attachment: pl.DataFrame) -> dict[str, Any]:
    from app.factor_research.research_contract import (
        ResearchResultEnvelope,
        publish_research_artifacts,
    )

    prereg_hash = sha256(PREREG)
    result = ResearchResultEnvelope.model_validate(
        {
            "schema_version": 1,
            "research_id": RESEARCH_ID,
            "research_type": RESEARCH_TYPE,
            "runner": RUNNER,
            "runner_sha256": sha256(Path(__file__).resolve()),
            "preregistration_sha256": prereg_hash,
            "generated_at": datetime.now().astimezone(),
            "conclusion": payload["conclusion"],
            "gate_results": {
                "data": payload["data"],
                "finalists": payload["finalists"],
                "selection_uses_recent": False,
            },
            "metrics": {
                "design": payload["design"],
                "data": payload["data"],
                "candidates": payload["candidates"],
                "finalists": payload["finalists"],
                "standard_validation": payload["standard_validation"],
                "known_limits": payload["known_limits"],
            },
            "source_result_hashes": [sha256(R560C_RESULT)],
            "formal_evidence": None,
            "known_limits": payload["known_limits"],
            "negative_knowledge": payload["negative_knowledge"],
            "output_policy": payload["design"]["output_policy"],
        }
    )
    published = publish_research_artifacts(
        DATA,
        preregistration_path=PREREG,
        result=result,
        markdown=render_markdown(payload),
        operation="r560f_event_drift_confirmation_published",
        attachments=[(EVENT_ROWS.name, serialize_parquet(attachment))],
    )
    return published.__dict__


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    if args.freeze_preregistration:
        path = freeze_preregistration(ROOT)
        print(json.dumps({"preregistration": path.relative_to(ROOT).as_posix()}))
        return 0
    if args.preflight:
        print(json.dumps(scientific_design(), ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    if RESULT.exists() or MARKDOWN.exists() or EVENT_ROWS.exists():
        raise FileExistsError("R560F result already exists; refusing overwrite")
    verify_binding(ROOT)
    payload, attachment = build_payload(ROOT)
    published = publish_result(payload, attachment)
    print(
        json.dumps(
            {
                "conclusion": payload["conclusion"],
                "finalists": payload["finalists"],
                "published_result": str(published.get("result_path")),
                "ledger_record_id": published.get("ledger_record_id"),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
