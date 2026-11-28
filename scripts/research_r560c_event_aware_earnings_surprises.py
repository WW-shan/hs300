#!/usr/bin/env python3
"""R560C: event-aware earnings surprises."""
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
RESEARCH_ID = "R560C"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/"
    "r560c_event_aware_earnings_surprises_preregistration.json"
)
RUNNER = "scripts/research_r560c_event_aware_earnings_surprises.py"
DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = RESEARCH / "r560c_event_aware_earnings_surprises_preregistration.json"
RESULT = RESEARCH / "r560c_event_aware_earnings_surprises_result.json"
MARKDOWN = RESEARCH / "r560c_event_aware_earnings_surprises_result.md"
EVENT_ROWS = RESEARCH / "r560c_event_aware_earnings_surprises_event_rows.parquet"
FORECAST_ROOT = DATA / "research" / "r63_forecast"
EXPRESS_ROOT = DATA / "research" / "r64_express"
MEMBERSHIP = RESEARCH / "r526_unified_pit_bundle_window" / "daily_snapshots.parquet"
INDUSTRY = RESEARCH / "r526_unified_pit_bundle_window" / "industry_history.parquet"

START = date(2022, 5, 5)
TRAIN_END = date(2024, 12, 31)
VALIDATION_START = date(2025, 1, 1)
VALIDATION_END = date(2025, 10, 13)
RECENT_START = date(2025, 10, 14)
END = date(2026, 11, 5)
LOAD_START = date(2018, 1, 1)
HORIZONS = (20, 60)
MIN_EVENT_GAP = 60
MIN_MONTH_EVENTS = 10
MIN_OCCURRENCE_PAIRS = 30
MAX_FDR_Q = 0.20
MAX_OCCURRENCE_P = 0.20
MIN_TRAIN_MEAN = 0.01
MIN_VALIDATION_MEAN = 0.005
MIN_SIGN_RATIO = 0.55
EXPECTED_CANDIDATES = (
    "event_occurrence",
    "positive_event_surprise_60d",
    "negative_event_surprise_60d",
    "event_signed_surprise_60d",
)
FORECAST_PRINCIPAL = "归属于上市公司股东的净利润"
FORECAST_FALLBACK = "净利润"
EXCLUDED_FORECAST = {
    "扣除非经常性损益后的净利润",
    "扣除非经常性损益后的净利润(元)",
}


def scientific_design() -> dict[str, Any]:
    return {
        "candidates": list(EXPECTED_CANDIDATES),
        "horizons": list(HORIZONS),
        "event_sources": ["forecast", "express"],
        "windows": {
            "start": str(START),
            "train_end": str(TRAIN_END),
            "validation_start": str(VALIDATION_START),
            "validation_end": str(VALIDATION_END),
            "recent_start": str(RECENT_START),
            "end": str(END),
        },
        "execution": {
            "matching": "announcement_t_plus_one_open_to_horizon_open",
            "cost_multiplier": 2,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "cost_multipliers": [3, 5],
        "cost_policy": "2x baseline; 3x stress; 5x warning only",
        "event_rules": {
            "forecast_priority": [FORECAST_PRINCIPAL, FORECAST_FALLBACK],
            "excluded_forecast_indicators": sorted(EXCLUDED_FORECAST),
            "express_strength": "net_income_yoy, fallback net_income/prior_net_income-1",
            "aggregate_duplicates": "median_by_symbol_report_date_announce_date",
            "deoverlap_trading_sessions": MIN_EVENT_GAP,
            "minimum_monthly_events_for_ic": MIN_MONTH_EVENTS,
            "matching": "same_industry_nearest_log_float_mv_event_free_within_60_sessions",
        },
        "gates": {
            "train_mean_min": MIN_TRAIN_MEAN,
            "validation_mean_min": MIN_VALIDATION_MEAN,
            "sign_ratio_min": MIN_SIGN_RATIO,
            "fdr_q_max": MAX_FDR_Q,
            "occurrence_p_max": MAX_OCCURRENCE_P,
            "occurrence_pairs_min": MIN_OCCURRENCE_PAIRS,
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
                "reason": "Event formulas are frozen before evaluation",
            },
        },
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    }


def _symbol_from_code(column: str = "code6") -> pl.Expr:
    code = pl.col(column).cast(pl.String).str.extract(r"(\d{6})", 1).str.zfill(6)
    return (
        pl.when(code.str.starts_with("6"))
        .then(code + ".SH")
        .when(code.str.starts_with("0") | code.str.starts_with("3"))
        .then(code + ".SZ")
        .when(code.str.starts_with("4") | code.str.starts_with("8") | code.str.starts_with("9"))
        .then(code + ".BJ")
        .otherwise(None)
    )


def normalize_forecast_events(raw: pl.DataFrame, symbols: list[str]) -> pl.DataFrame:
    if raw.is_empty():
        return pl.DataFrame(
            schema={
                "symbol": pl.String,
                "report_date": pl.Date,
                "announce_date": pl.Date,
                "event_occurrence": pl.Int8,
                "strength": pl.Float64,
                "event_source": pl.String,
            }
        )
    work = raw.with_columns(
        _symbol_from_code().alias("symbol"),
        pl.col("indicator").cast(pl.String).str.replace_all(" ", "").alias("_indicator"),
        pl.col("strength").cast(pl.Float64, strict=False).alias("_strength"),
    )
    priority = (
        pl.when(pl.col("_indicator") == FORECAST_PRINCIPAL)
        .then(1)
        .when(pl.col("_indicator") == FORECAST_FALLBACK)
        .then(2)
        .otherwise(None)
    )
    work = (
        work.filter(
            pl.col("symbol").is_in(symbols)
            & pl.col("announce_date").is_not_null()
            & pl.col("report_date").is_not_null()
            & ~pl.col("_indicator").is_in(sorted(EXCLUDED_FORECAST))
        )
        .with_columns(priority.alias("_priority"))
        .filter(pl.col("_priority").is_not_null())
        .sort(
            ["symbol", "report_date", "announce_date", "_priority", "_strength"],
            nulls_last=True,
        )
        .group_by(["symbol", "report_date", "announce_date"], maintain_order=True)
        .agg(
            pl.col("_priority").min().alias("_priority"),
            pl.col("_strength").filter(
                pl.col("_priority") == pl.col("_priority").min()
            ).median().alias("strength"),
        )
    )
    return work.select(
        "symbol",
        "report_date",
        "announce_date",
        pl.lit(1, dtype=pl.Int8).alias("event_occurrence"),
        pl.col("strength").cast(pl.Float64),
        pl.lit("forecast").alias("event_source"),
    ).sort(["announce_date", "symbol"])


def normalize_express_events(raw: pl.DataFrame, symbols: list[str]) -> pl.DataFrame:
    if raw.is_empty():
        return pl.DataFrame(
            schema={
                "symbol": pl.String,
                "report_date": pl.Date,
                "announce_date": pl.Date,
                "event_occurrence": pl.Int8,
                "strength": pl.Float64,
                "event_source": pl.String,
            }
        )
    work = raw.with_columns(
        _symbol_from_code().alias("symbol"),
        pl.when(pl.col("net_income_yoy").is_not_null())
        .then(pl.col("net_income_yoy").cast(pl.Float64, strict=False))
        .when(
            pl.col("prior_net_income").is_not_null()
            & (pl.col("prior_net_income") != 0)
            & pl.col("net_income").is_not_null()
        )
        .then((pl.col("net_income") / pl.col("prior_net_income") - 1.0).round(12))
        .otherwise(None)
        .alias("_strength"),
    )
    work = (
        work.filter(
            pl.col("symbol").is_in(symbols)
            & pl.col("announce_date").is_not_null()
            & pl.col("report_date").is_not_null()
        )
        .group_by(["symbol", "report_date", "announce_date"])
        .agg(pl.col("_strength").median().alias("strength"))
    )
    return work.select(
        "symbol",
        "report_date",
        "announce_date",
        pl.lit(1, dtype=pl.Int8).alias("event_occurrence"),
        pl.col("strength").cast(pl.Float64),
        pl.lit("express").alias("event_source"),
    ).sort(["announce_date", "symbol"])


def convert_raw_event_percentages(
    forecast: pl.DataFrame,
    express: pl.DataFrame,
) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Convert provider percentage-point fields to decimal returns once."""
    forecast_out = (
        forecast.with_columns((pl.col("strength").cast(pl.Float64, strict=False) / 100.0).alias("strength"))
        if "strength" in forecast.columns
        else forecast
    )
    express_out = (
        express.with_columns(
            (pl.col("net_income_yoy").cast(pl.Float64, strict=False) / 100.0).alias(
                "net_income_yoy"
            )
        )
        if "net_income_yoy" in express.columns
        else express
    )
    return forecast_out, express_out


def add_strength_components(frame: pl.DataFrame) -> pl.DataFrame:
    return frame.with_columns(
        pl.when(pl.col("strength") > 0)
        .then(pl.col("strength"))
        .when(pl.col("strength") <= 0)
        .then(0.0)
        .otherwise(None)
        .alias("positive_event_surprise_60d"),
        pl.when(pl.col("strength") < 0)
        .then(pl.col("strength"))
        .when(pl.col("strength") >= 0)
        .then(0.0)
        .otherwise(None)
        .alias("negative_event_surprise_60d"),
        pl.col("strength").alias("event_signed_surprise_60d"),
    )


def compute_event_car(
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
    if symbol not in series:
        return {"eligible": False, "reason": "missing_symbol"}
    dates, opens = series[symbol]
    if len(dates) != len(opens):
        raise ValueError("series dates and opens must align")
    entry_index = next((i for i, value in enumerate(dates) if value > announce_date), None)
    if entry_index is None or entry_index + horizon >= len(dates):
        return {"eligible": False, "reason": "insufficient_price_window"}
    entry_date = dates[entry_index]
    exit_date = dates[entry_index + horizon]
    entry_open = opens[entry_index]
    exit_open = opens[entry_index + horizon]
    if entry_open is None or exit_open is None or entry_open <= 0 or exit_open <= 0:
        return {"eligible": False, "reason": "invalid_open"}
    stock_return = exit_open / entry_open - 1.0
    benchmark_dates = [value for value in trading_dates if entry_date <= value < exit_date]
    if not benchmark_dates or any(value not in benchmark for value in benchmark_dates):
        return {"eligible": False, "reason": "benchmark_gap"}
    benchmark_return = 1.0
    for value in benchmark_dates:
        benchmark_return *= 1.0 + benchmark[value]
    benchmark_return -= 1.0
    return {
        "eligible": True,
        "symbol": symbol,
        "entry_date": entry_date,
        "exit_date": exit_date,
        "entry_open": float(entry_open),
        "exit_open": float(exit_open),
        "stock_return": float(stock_return),
        "benchmark_return": float(benchmark_return),
        "car": float(stock_return - benchmark_return),
    }


def deoverlap_events(
    frame: pl.DataFrame,
    trading_dates: list[date],
    *,
    min_gap: int = MIN_EVENT_GAP,
) -> tuple[pl.DataFrame, dict[str, int]]:
    if min_gap < 1:
        raise ValueError("min_gap must be positive")
    positions = {value: index for index, value in enumerate(sorted(set(trading_dates)))}
    keep_rows: list[dict[str, Any]] = []
    last_position: dict[str, int] = {}
    work = frame.sort(["symbol", "announce_date"])
    for row in work.iter_rows(named=True):
        announce = row["announce_date"]
        position = positions.get(announce)
        if position is None:
            continue
        previous = last_position.get(row["symbol"])
        if previous is not None and position - previous < min_gap:
            continue
        keep_rows.append(row)
        last_position[row["symbol"]] = position
    out = pl.DataFrame(keep_rows, schema=work.schema) if keep_rows else work.head(0)
    return out, {
        "before": work.height,
        "after": out.height,
        "dropped": work.height - out.height,
    }


def monthly_event_ic(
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


def match_control(
    event: dict[str, Any],
    candidates: pl.DataFrame,
    event_positions: dict[str, list[int]],
    *,
    min_gap: int = MIN_EVENT_GAP,
) -> str | None:
    entry_index = int(event["entry_index"])
    industry = event.get("industry_l1")
    event_symbol = str(event["symbol"])
    work = candidates.filter(
        (pl.col("symbol") != event_symbol)
        & pl.col("industry_l1").is_not_null()
        & (pl.col("industry_l1") == industry)
        & pl.col("log_float_mv").is_not_null()
    )
    rows: list[tuple[float, str]] = []
    for row in work.iter_rows(named=True):
        symbol = str(row["symbol"])
        # The control path is forward-looking from this event entry. A prior
        # event outside that path does not contaminate the future CAR window.
        contaminated = any(
            0 <= position - entry_index <= min_gap
            for position in event_positions.get(symbol, [])
        )
        if contaminated:
            continue
        distance = abs(float(row["log_float_mv"]) - float(event["log_float_mv"]))
        rows.append((distance, symbol))
    return min(rows)[1] if rows else None


def candidate_gate(candidate: dict[str, Any]) -> dict[str, Any]:
    train = candidate.get("train") or {}
    validation = candidate.get("validation") or {}
    checks = {
        "train_mean_ge_0_01": float(train.get("mean") or 0.0) >= MIN_TRAIN_MEAN,
        "validation_mean_ge_0_005": float(validation.get("mean") or 0.0) >= MIN_VALIDATION_MEAN,
        "train_sign_ratio_ge_0_55": float(train.get("sign_ratio") or 0.0) >= MIN_SIGN_RATIO,
        "validation_sign_ratio_ge_0_55": float(validation.get("sign_ratio") or 0.0) >= MIN_SIGN_RATIO,
        "fdr_q_le_0_20": candidate.get("q_value") is not None and float(candidate["q_value"]) <= MAX_FDR_Q,
    }
    return {
        "checks": checks,
        "selection_pass": all(checks.values()),
        "recent_is_diagnostic_only": True,
        "conclusion": "finalist" if all(checks.values()) else "rejected",
    }


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_sidecar(path: Path) -> str:
    sidecar = path.with_name(path.name + ".sha256")
    if not sidecar.is_file():
        raise RuntimeError(f"missing sidecar: {path}")
    parts = sidecar.read_text(encoding="ascii").strip().split()
    if len(parts) != 2 or parts[1] != path.name or parts[0] != sha256(path):
        raise RuntimeError(f"invalid sidecar: {path}")
    return parts[0]


def _write_immutable(path: Path, raw: bytes) -> None:
    if path.exists() or path.with_name(path.name + ".sha256").exists():
        raise FileExistsError(f"immutable research artifact already exists: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
    path.with_name(path.name + ".sha256").write_text(
        f"{hashlib.sha256(raw).hexdigest()}  {path.name}\n",
        encoding="ascii",
    )


def _frame_hash(frame: pl.DataFrame) -> str:
    digest = hashlib.sha256()
    digest.update(str(frame.schema).encode("utf-8"))
    digest.update(b"\0")
    digest.update(frame.write_csv().encode("utf-8"))
    return digest.hexdigest()


def _load_module(name: str) -> Any:
    import importlib.util

    path = ROOT / "scripts" / f"{name}.py"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _input_paths(root: Path) -> dict[str, Path]:
    return {
        "membership": root / MEMBERSHIP.relative_to(ROOT),
        "industry": root / INDUSTRY.relative_to(ROOT),
        "forecast_manifest": root / FORECAST_ROOT.relative_to(ROOT) / "manifest.json",
        "express_manifest": root / EXPRESS_ROOT.relative_to(ROOT) / "manifest.json",
        "r560b_result": root
        / "data/factor_research/research/r560b_expectation_quality_interaction_result.json",
    }


def _event_cache_hash(root: Path, event_root: Path) -> str:
    digest = hashlib.sha256()
    paths = sorted(event_root.glob("*.parquet"))
    if not paths:
        raise FileNotFoundError(event_root)
    for path in paths:
        digest.update(path.relative_to(root).as_posix().encode("utf-8"))
        digest.update(b"\0")
        with path.open("rb") as stream:
            while chunk := stream.read(1024 * 1024):
                digest.update(chunk)
        digest.update(b"\0")
    return digest.hexdigest()


def load_raw_events(root: Path) -> tuple[pl.DataFrame, pl.DataFrame, dict[str, Any]]:
    forecast_root = root / FORECAST_ROOT.relative_to(ROOT)
    express_root = root / EXPRESS_ROOT.relative_to(ROOT)
    forecast_frames = [
        pl.read_parquet(path).with_columns(
            pl.lit(path.stem).str.strptime(pl.Date, "%Y-%m-%d").alias("report_date")
        )
        for path in sorted(forecast_root.glob("*.parquet"))
    ]
    express_frames = [
        pl.read_parquet(path).with_columns(
            pl.lit(path.stem).str.strptime(pl.Date, "%Y-%m-%d").alias("report_date")
        )
        for path in sorted(express_root.glob("*.parquet"))
    ]
    if not forecast_frames or not express_frames:
        raise RuntimeError("earnings event caches are empty")
    forecast_raw = pl.concat(forecast_frames, how="diagonal_relaxed").rename(
        {
            "股票代码": "code6",
            "公告日期": "announce_date",
            "预测指标": "indicator",
            "业绩变动幅度": "strength",
        }
    )
    express_raw = pl.concat(express_frames, how="diagonal_relaxed").rename(
        {
            "股票代码": "code6",
            "公告日期": "announce_date",
            "净利润-净利润": "net_income",
            "净利润-去年同期": "prior_net_income",
            "净利润-同比增长": "net_income_yoy",
        }
    )
    forecast_raw, express_raw = convert_raw_event_percentages(forecast_raw, express_raw)
    audit = {
        "forecast_raw_rows": forecast_raw.height,
        "express_raw_rows": express_raw.height,
        "forecast_files": len(forecast_frames),
        "express_files": len(express_frames),
        "forecast_min_announce": str(forecast_raw["announce_date"].min()),
        "forecast_max_announce": str(forecast_raw["announce_date"].max()),
        "express_min_announce": str(express_raw["announce_date"].min()),
        "express_max_announce": str(express_raw["announce_date"].max()),
    }
    return forecast_raw, express_raw, audit


def load_membership(root: Path) -> pl.DataFrame:
    return (
        pl.read_parquet(root / MEMBERSHIP.relative_to(ROOT), columns=["query_date", "symbol"])
        .select(pl.col("query_date").cast(pl.Date).alias("date"), pl.col("symbol").cast(pl.String))
        .drop_nulls()
        .unique()
        .sort(["date", "symbol"])
    )


def load_price_panel(root: Path, symbols: list[str]) -> pl.DataFrame:
    paths = sorted((root / "data/kline_daily_enriched").glob("date=*/part.parquet"))
    if not paths:
        raise FileNotFoundError(root / "data/kline_daily_enriched")
    prices = (
        pl.scan_parquet([str(path) for path in paths])
        .filter(
            pl.col("symbol").is_in(symbols)
            & (pl.col("date") >= LOAD_START)
            & (pl.col("date") <= END)
        )
        .select(["symbol", "date", "open", "close", "volume", "turnover_rate"])
        .collect()
        .sort(["symbol", "date"])
    ).with_columns(
        pl.when((pl.col("turnover_rate") > 0) & (pl.col("volume") > 0))
        .then((pl.col("close") * pl.col("volume") / pl.col("turnover_rate")).log())
        .otherwise(None)
        .alias("log_float_mv")
    )
    r530 = _load_module("research_r530_unified_factor_library_mc")
    industry = r530.load_pit_industry(root)
    return r530.map_industry_asof(prices, industry)


def membership_asof(
    events: pl.DataFrame,
    membership: pl.DataFrame,
) -> pl.DataFrame:
    right = membership.sort(["symbol", "date"])
    return (
        events.sort(["symbol", "announce_date"])
        .join_asof(
            right,
            left_on="announce_date",
            right_on="date",
            by="symbol",
            strategy="backward",
            # The eager engine cannot verify per-symbol order; both inputs are sorted above.
            check_sortedness=False,
        )
    )


def build_event_returns(
    events: pl.DataFrame,
    prices: pl.DataFrame,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    series = {
        symbol: (
            group["date"].to_list(),
            group["open"].to_list(),
        )
        for (symbol,), group in prices.group_by("symbol", maintain_order=True)
    }
    trading_dates = sorted(prices["date"].unique().to_list())
    daily_symbol_returns = (
        prices.sort(["symbol", "date"])
        .with_columns((pl.col("open") / pl.col("open").shift(1).over("symbol") - 1.0).alias("_r"))
        .filter(pl.col("_r").is_not_null() & pl.col("_r").is_finite())
        .group_by("date")
        .agg(pl.col("_r").mean().alias("benchmark_return"))
        .sort("date")
    )
    benchmark = dict(
        zip(
            daily_symbol_returns["date"].to_list(),
            daily_symbol_returns["benchmark_return"].to_list(),
            strict=True,
        )
    )
    attribute_columns = [
        column for column in ("industry_l1", "log_float_mv") if column in prices.columns
    ]
    attributes = (
        prices.select(["symbol", "date", *attribute_columns]).unique(
            subset=["symbol", "date"], keep="first"
        )
        if attribute_columns
        else pl.DataFrame(schema={"symbol": pl.String, "date": pl.Date})
    )
    attribute_lookup = {
        (row["symbol"], row["date"]): row for row in attributes.iter_rows(named=True)
    }
    rows: list[dict[str, Any]] = []
    rejected: dict[str, int] = {}
    for row in events.iter_rows(named=True):
        enriched = dict(row)
        enriched["entry_index"] = next(
            (
                index
                for index, value in enumerate(series.get(row["symbol"], ([], []))[0])
                if value > row["announce_date"]
            ),
            None,
        )
        if enriched["entry_index"] is None:
            rejected["missing_entry"] = rejected.get("missing_entry", 0) + 1
            continue
        for horizon in HORIZONS:
            result = compute_event_car(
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
            enriched[f"car{horizon}"] = result["car"]
            enriched[f"stock_return_{horizon}d"] = result["stock_return"]
            enriched[f"benchmark_return_{horizon}d"] = result["benchmark_return"]
            enriched[f"entry_date_{horizon}d"] = result["entry_date"]
            enriched[f"exit_date_{horizon}d"] = result["exit_date"]
        if any(f"car{horizon}" in enriched for horizon in HORIZONS):
            entry_date = enriched.get("entry_date_20d") or enriched.get("entry_date_60d")
            attributes_row = attribute_lookup.get((row["symbol"], entry_date), {})
            for column in attribute_columns:
                enriched[column] = attributes_row.get(column)
            rows.append(enriched)
    if not rows:
        raise RuntimeError("no eligible earnings event returns")
    return pl.DataFrame(rows).sort(["announce_date", "symbol"]), {
        "eligible_events": len(rows),
        "rejected": rejected,
        "trading_sessions": len(trading_dates),
        "benchmark_days": len(benchmark),
    }


def _period_stats(ic: pl.DataFrame, start: date, end: date, horizon: int) -> dict[str, Any]:
    from app.backtest import stats_v2

    values = (
        ic.filter((pl.col("month") >= start) & (pl.col("month") <= end))["ic"]
        .drop_nulls()
        .to_numpy()
    )
    if values.size == 0:
        return {
            "months": 0,
            "mean": None,
            "p_value": None,
            "sign_ratio": None,
            "nw_t": None,
        }
    nw = stats_v2.newey_west_t(values, lag=horizon)
    p_value = stats_v2.normal_two_sided_p(nw[0]) if nw is not None else None
    return {
        "months": int(values.size),
        "mean": round(float(values.mean()), 8),
        "p_value": round(float(p_value), 8) if p_value is not None else None,
        "sign_ratio": round(float((values > 0).mean()), 6),
        "nw_t": round(float(nw[0]), 6) if nw is not None else None,
    }


def _assign_qvalues(candidates: dict[str, dict[str, Any]]) -> None:
    from app.backtest import stats_v2

    trials = [
        (factor_id, horizon, row)
        for factor_id, candidate in candidates.items()
        for horizon, row in candidate["horizons"].items()
    ]
    qvalues = stats_v2.bh_fdr_qvalues(
        [((row.get("train") or {}).get("p_value")) for _, _, row in trials]
    )
    for (_, _, row), qvalue in zip(trials, qvalues, strict=True):
        row["q_value"] = round(float(qvalue), 8) if qvalue is not None else None


def _event_candidate_stats(
    events: pl.DataFrame,
    factor_column: str,
    horizon: int,
) -> dict[str, Any]:
    ic = monthly_event_ic(events, factor_column, f"car{horizon}")
    return {
        "train": _period_stats(ic, START, TRAIN_END, horizon),
        "validation": _period_stats(ic, VALIDATION_START, VALIDATION_END, horizon),
        "recent": _period_stats(ic, RECENT_START, END, horizon),
        "full": _period_stats(ic, START, END, horizon),
        "ic_months": ic,
    }


def _occurrence_stats(
    matched: pl.DataFrame,
    *,
    horizon: int,
) -> dict[str, Any]:
    from app.backtest import stats_v2

    work = matched.filter(
        pl.col(f"car{horizon}").is_not_null()
        & pl.col(f"control_car{horizon}").is_not_null()
    )
    if work.is_empty():
        return {"pairs": 0, "mean": None, "p_value": None, "t": None, "sign_ratio": None}
    values = (
        work[f"car{horizon}"] - work[f"control_car{horizon}"]
    ).to_numpy()
    nw = stats_v2.newey_west_t(values, lag=horizon)
    p_value = stats_v2.normal_two_sided_p(nw[0]) if nw is not None else None
    return {
        "pairs": int(values.size),
        "mean": round(float(values.mean()), 8),
        "p_value": round(float(p_value), 8) if p_value is not None else None,
        "t": round(float(nw[0]), 6) if nw is not None else None,
        "sign_ratio": round(float((values > 0).mean()), 6),
    }


def occurrence_period_stats(
    matched: pl.DataFrame,
    *,
    horizon: int,
) -> dict[str, Any]:
    def period(start: date, end: date) -> dict[str, Any]:
        subset = matched.filter(
            (pl.col("announce_date") >= start) & (pl.col("announce_date") <= end)
        )
        return _occurrence_stats(subset, horizon=horizon)

    return {
        "train": period(START, TRAIN_END),
        "validation": period(VALIDATION_START, VALIDATION_END),
        "recent": period(RECENT_START, END),
        "full": period(START, END),
    }


def occurrence_candidate_gate(stats: dict[str, Any]) -> dict[str, Any]:
    train = stats.get("train") or {}
    validation = stats.get("validation") or {}
    checks = {
        "train_pairs_ge_30": int(train.get("pairs") or 0) >= MIN_OCCURRENCE_PAIRS,
        "validation_pairs_ge_30": int(validation.get("pairs") or 0) >= MIN_OCCURRENCE_PAIRS,
        "train_mean_positive": float(train.get("mean") or 0.0) > 0.0,
        "validation_mean_positive": float(validation.get("mean") or 0.0) > 0.0,
        "train_nw_p_le_0_20": train.get("p_value") is not None
        and float(train["p_value"]) <= MAX_OCCURRENCE_P,
        "validation_nw_p_le_0_20": validation.get("p_value") is not None
        and float(validation["p_value"]) <= MAX_OCCURRENCE_P,
    }
    return {
        "checks": checks,
        "selection_pass": all(checks.values()),
        "recent_is_diagnostic_only": True,
        "conclusion": "finalist" if all(checks.values()) else "rejected",
    }


def finalize_candidate_payload(candidate: dict[str, Any]) -> None:
    """Remove evaluation-only dataframes before Pydantic serialization."""
    for row in (candidate.get("horizons") or {}).values():
        row.pop("ic_months", None)


def build_matched_controls(
    events: pl.DataFrame,
    prices: pl.DataFrame,
    membership: pl.DataFrame,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    trading_dates = sorted(prices["date"].unique().to_list())
    date_index = {value: index for index, value in enumerate(trading_dates)}
    event_positions: dict[str, list[int]] = {}
    for row in events.iter_rows(named=True):
        position = date_index.get(row["entry_date_60d"])
        if position is not None:
            event_positions.setdefault(row["symbol"], []).append(position)
    benchmark_returns = dict(
        zip(
            prices.sort(["symbol", "date"])
            .with_columns(
                (pl.col("open") / pl.col("open").shift(1).over("symbol") - 1.0).alias("_r")
            )
            .filter(pl.col("_r").is_not_null() & pl.col("_r").is_finite())
            .group_by("date")
            .agg(pl.col("_r").mean().alias("benchmark_return"))
            .sort("date")["date"]
            .to_list(),
            prices.sort(["symbol", "date"])
            .with_columns(
                (pl.col("open") / pl.col("open").shift(1).over("symbol") - 1.0).alias("_r")
            )
            .filter(pl.col("_r").is_not_null() & pl.col("_r").is_finite())
            .group_by("date")
            .agg(pl.col("_r").mean().alias("benchmark_return"))
            .sort("date")["benchmark_return"]
            .to_list(),
            strict=True,
        )
    )
    symbol_dates: dict[str, list[date]] = {}
    symbol_opens: dict[str, list[float]] = {}
    for (symbol,), group in prices.sort(["symbol", "date"]).group_by(
        "symbol", maintain_order=True
    ):
        symbol_dates[str(symbol)] = group["date"].to_list()
        symbol_opens[str(symbol)] = group["open"].to_list()
    membership_symbols = membership["symbol"].unique().to_list()
    price_snapshot = (
        prices.filter(pl.col("symbol").is_in(membership_symbols))
        .join(
            membership.rename({"date": "query_date"}),
            left_on=["symbol", "date"],
            right_on=["symbol", "query_date"],
            how="inner",
        )
        .sort(["date", "symbol"])
    )
    rows: list[dict[str, Any]] = []
    unmatched = 0
    for event in events.iter_rows(named=True):
        entry_date = event.get("entry_date_60d")
        if entry_date is None:
            continue
        candidates = price_snapshot.filter(
            (pl.col("date") == entry_date)
            & (pl.col("industry_l1").is_not_null())
            & pl.col("log_float_mv").is_not_null()
        )
        control = match_control(
            {
                "symbol": event["symbol"],
                "entry_index": date_index[entry_date],
                "industry_l1": event.get("industry_l1"),
                "log_float_mv": event.get("log_float_mv"),
            },
            candidates,
            event_positions,
        )
        if control is None:
            unmatched += 1
            continue
        control_dates = symbol_dates.get(control, [])
        control_date_index = {value: index for index, value in enumerate(control_dates)}
        control_entry_index = control_date_index.get(entry_date)
        if control_entry_index is None:
            unmatched += 1
            continue
        item = dict(event)
        item["control_symbol"] = control
        item["control_entry_index"] = control_entry_index
        control_opens = symbol_opens.get(control, [])
        for horizon in HORIZONS:
            event_exit = event.get(f"exit_date_{horizon}d")
            control_exit_index = control_date_index.get(event_exit) if event_exit else None
            if control_exit_index is None or control_exit_index >= len(control_opens):
                item[f"control_car{horizon}"] = None
                continue
            control_return = (
                control_opens[control_exit_index] / control_opens[control_entry_index] - 1.0
            )
            benchmark_return = event.get(f"benchmark_return_{horizon}d")
            if benchmark_return is None:
                benchmark_dates = [
                    value for value in trading_dates if entry_date <= value < event_exit
                ]
                if not benchmark_dates or any(
                    value not in benchmark_returns for value in benchmark_dates
                ):
                    item[f"control_car{horizon}"] = None
                    continue
                benchmark_return = 1.0
                for value in benchmark_dates:
                    benchmark_return *= 1.0 + benchmark_returns[value]
                benchmark_return -= 1.0
            item[f"control_car{horizon}"] = control_return - benchmark_return
        rows.append(item)
    return pl.DataFrame(rows), {
        "matched": len(rows),
        "unmatched": unmatched,
        "event_count": events.height,
    }


def _neutralized_event_stats(
    events: pl.DataFrame,
    factor_column: str,
    horizon: int,
) -> dict[str, Any]:
    from app.strategy.scoring import neutralize_scoring_columns

    work = events.filter(
        pl.col(factor_column).is_not_null()
        & pl.col(f"car{horizon}").is_not_null()
        & pl.col("industry_l1").is_not_null()
        & pl.col("log_float_mv").is_not_null()
    ).with_columns(pl.lit(date(2000, 1, 1)).alias("date"))
    if work.height < 2:
        return {"mean": None, "months": 0}
    neutral = neutralize_scoring_columns(
        work,
        [factor_column],
        {"industry": "industry_l1", "styles": ["log_float_mv"]},
        universe_col=None,
    )
    ic = monthly_event_ic(neutral, factor_column, f"car{horizon}")
    return {
        "train": _period_stats(ic, START, TRAIN_END, horizon),
        "validation": _period_stats(ic, VALIDATION_START, VALIDATION_END, horizon),
        "recent": _period_stats(ic, RECENT_START, END, horizon),
        "full": _period_stats(ic, START, END, horizon),
    }


def build_payload(root: Path) -> tuple[dict[str, Any], pl.DataFrame]:
    from app.factor_research.standard_validation import (
        build_standard_validation_receipt,
        check_standard_validation_constraints,
    )

    membership = load_membership(root)
    symbols = sorted(membership["symbol"].unique().to_list())
    forecast_raw, express_raw, source_audit = load_raw_events(root)
    forecast = normalize_forecast_events(forecast_raw, symbols)
    express = normalize_express_events(express_raw, symbols)
    events = pl.concat([forecast, express], how="diagonal_relaxed").sort(
        ["announce_date", "symbol", "event_source"]
    )
    events = membership_asof(events, membership).filter(
        pl.col("date").is_not_null()
        & (pl.col("announce_date") >= START)
        & (pl.col("announce_date") <= END)
    )
    events = add_strength_components(events)
    prices = load_price_panel(root, symbols)
    events_with_returns, return_audit = build_event_returns(events, prices)
    events_with_returns = add_strength_components(events_with_returns)
    deoverlapped, deoverlap_audit = deoverlap_events(
        events_with_returns,
        sorted(prices["date"].unique().to_list()),
    )
    matched, match_audit = build_matched_controls(deoverlapped, prices, membership)
    candidates: dict[str, dict[str, Any]] = {}
    for factor_column in EXPECTED_CANDIDATES:
        horizon_stats = {
            str(horizon): _event_candidate_stats(deoverlapped, factor_column, horizon)
            for horizon in HORIZONS
        }
        candidates[factor_column] = {
            "factor_id": factor_column,
            "horizons": horizon_stats,
            "neutralized": {
                str(horizon): _neutralized_event_stats(deoverlapped, factor_column, horizon)
                for horizon in HORIZONS
            },
            "occurrence": {
                str(horizon): _occurrence_stats(matched, horizon=horizon)
                for horizon in HORIZONS
            },
        }
    from app.backtest import stats_v2

    primary_trials = [
        (factor_id, row["horizons"]["60"])
        for factor_id, row in candidates.items()
        if factor_id != "event_occurrence"
    ]
    qvalues = stats_v2.bh_fdr_qvalues(
        [row["train"].get("p_value") for _, row in primary_trials]
    )
    for (_, row), qvalue in zip(primary_trials, qvalues, strict=True):
        row["q_value"] = round(float(qvalue), 8) if qvalue is not None else None
    occurrence_stats = occurrence_period_stats(matched, horizon=60)
    finalists: list[dict[str, Any]] = []
    for factor_id, candidate in candidates.items():
        finalize_candidate_payload(candidate)
        if factor_id == "event_occurrence":
            gate = occurrence_candidate_gate(occurrence_stats)
            candidate["occurrence_periods_60d"] = occurrence_stats
        else:
            gate = candidate_gate(candidate["horizons"]["60"])
        candidate["gate"] = gate
        if gate["selection_pass"]:
            finalists.append({"factor_id": factor_id, "primary_horizon": 60})
    receipt = build_standard_validation_receipt(
        {"status": "not_applicable", "reason": "Event study produces no portfolio path"},
        {"status": "not_applicable", "reason": "Event formulas are frozen before evaluation"},
        artifacts=[],
    )
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"R560C standard validation failed: {checked['errors']}")
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "design": scientific_design(),
        "data": {
            **source_audit,
            **return_audit,
            "membership_sessions": membership.height // 300,
            "events_after_membership": events.height,
            "deoverlap": deoverlap_audit,
            "matched_controls": match_audit,
        },
        "candidates": candidates,
        "finalists": finalists,
        "standard_validation": receipt,
        "conclusion": "watch_only" if finalists else "rejected",
        "known_limits": [
            "This is an event study, not a portfolio backtest or trading recommendation.",
            "Event returns use the project enriched open prices and a same-path equal-weight HS300 benchmark.",
            "Announcement dates are treated as post-close information; entry is the next trading session open.",
            "Forecast and express strength units differ by source and are normalized to decimal returns.",
            "Recent-year values are diagnostic only; selection uses training and validation.",
            "Matched controls are same-industry and nearest-size but do not prove causal attribution.",
            "No leverage, orders, paper targets or active version are produced.",
        ],
        "negative_knowledge": (
            []
            if finalists
            else [
                "The frozen event-aware earnings surprise formulas did not pass the 60-day train+validation gates."
            ]
        ),
    }
    attachment = deoverlapped.select(
        [
            "symbol",
            "report_date",
            "announce_date",
            "event_source",
            "event_occurrence",
            "strength",
            "industry_l1",
            "log_float_mv",
            "entry_date_20d",
            "exit_date_20d",
            "car20",
            "entry_date_60d",
            "exit_date_60d",
            "car60",
        ]
    )
    return payload, attachment


def render_markdown(payload: dict[str, Any]) -> str:
    lines = [
        "# R560C 事件驱动业绩预期差",
        "",
        "> 统计事件研究，不是组合收益或交易结论；公告后下一交易日开盘进入。",
        "",
        "## 数据",
        "",
        f"- 业绩预告原始行：{payload['data']['forecast_raw_rows']:,}",
        f"- 业绩快报原始行：{payload['data']['express_raw_rows']:,}",
        f"- 入选事件：{payload['data']['events_after_membership']:,}",
        f"- 去重叠后：{payload['data']['deoverlap']['after']:,}",
        f"- 匹配对照：{payload['data']['matched_controls']['matched']:,}",
        f"- 结论：`{payload['conclusion']}`",
        "",
        "## 结果",
        "",
        "| 候选 | 周期 | train 均值 | train p | validation 均值 | validation p | recent 均值 | q | 门槛 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for factor_id, row in sorted(payload["candidates"].items()):
        for horizon, trial in sorted(row["horizons"].items()):
            gate = row["gate"] if horizon == "60" else {"selection_pass": False}
            lines.append(
                f"| `{factor_id}` | {horizon}d | {trial['train']['mean']} "
                f"| {trial['train']['p_value']} | {trial['validation']['mean']} "
                f"| {trial['validation']['p_value']} | {trial['recent']['mean']} "
                f"| {trial.get('q_value')} | {'PASS' if gate['selection_pass'] else 'reject'} |"
            )
    lines += [
        "",
        "## 边界",
        "",
        *[f"- {item}" for item in payload["known_limits"]],
        "",
    ]
    return "\n".join(lines)


def serialize_parquet_bytes(frame: pl.DataFrame) -> bytes:
    import io

    buffer = io.BytesIO()
    frame.write_parquet(buffer)
    return buffer.getvalue()


def publish_result(payload: dict[str, Any], attachment: pl.DataFrame) -> dict[str, Any]:
    from app.factor_research.research_contract import (
        ResearchResultEnvelope,
        publish_research_artifacts,
    )

    prereg_hash = verify_sidecar(PREREG)
    prereg = json.loads(PREREG.read_text(encoding="utf-8"))
    attachment_bytes = serialize_parquet_bytes(attachment)
    result = ResearchResultEnvelope.model_validate(
        {
            "schema_version": 1,
            "research_id": RESEARCH_ID,
            "research_type": RESEARCH_TYPE,
            "runner": RUNNER,
            "runner_sha256": prereg["runner_sha256"],
            "preregistration_sha256": prereg_hash,
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "conclusion": payload["conclusion"],
            "gate_results": {
                "finalists": payload["finalists"],
                "data": payload["data"],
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
            "source_result_hashes": [prereg_hash],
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
        operation="r560c_event_aware_earnings_surprises_published",
        attachments=[(EVENT_ROWS.name, attachment_bytes)],
    )
    return published.__dict__


def freeze_preregistration(root: Path) -> Path:
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        raise FileExistsError(f"R560C preregistration already exists: {PREREG}")
    design = scientific_design()
    input_hashes = {name: sha256(path) for name, path in _input_paths(root).items()}
    input_hashes["forecast_events"] = _event_cache_hash(
        root, root / FORECAST_ROOT.relative_to(ROOT)
    )
    input_hashes["express_events"] = _event_cache_hash(
        root, root / EXPRESS_ROOT.relative_to(ROOT)
    )
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": "Do HS300 earnings forecast and express announcements produce tradeable 20/60-day drift after announcement-time gating?",
        "hypothesis": "Event occurrence and signed earnings surprise are distinct signals; positive surprises should drift upward and negative surprises downward after the announcement.",
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "data_source": "project_data_with_r526_pit_membership_and_project_event_cache",
        "input_hashes": input_hashes,
        "parameters": design,
        "sample": design["windows"],
        "execution": design["execution"],
        "gates": design["gates"],
        "falsification_checks": [
            "selection_uses_training_and_validation_only",
            "recent_not_used_for_selection",
            "forecast_principal_indicator_precedes_fallback",
            "excluded_nonrecurring_indicator_does_not_supply_strength",
            "occurrence_retained_when_strength_missing",
            "entry_is_next_trading_day_open",
            "same_symbol_events_are_deoverlapped_by_60_sessions",
            "controls_exclude_forward_event_contamination",
            "industry_and_size_neutralization_reported",
            "no_portfolio_return_claim",
        ],
        "output_policy": design["output_policy"],
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    _write_immutable(PREREG, raw)
    return PREREG


def verify_binding(root: Path) -> None:
    prereg = json.loads((root / RESEARCH_PREREGISTRATION).read_text(encoding="utf-8"))
    verify_sidecar(root / RESEARCH_PREREGISTRATION)
    if prereg["runner_sha256"] != sha256(Path(__file__).resolve()):
        raise RuntimeError("R560C runner hash no longer matches preregistration")
    for name, path in _input_paths(root).items():
        if sha256(path) != prereg["input_hashes"].get(name):
            raise RuntimeError(f"R560C input changed: {name}")
    if _event_cache_hash(root, root / FORECAST_ROOT.relative_to(ROOT)) != prereg["input_hashes"].get("forecast_events"):
        raise RuntimeError("R560C forecast cache changed")
    if _event_cache_hash(root, root / EXPRESS_ROOT.relative_to(ROOT)) != prereg["input_hashes"].get("express_events"):
        raise RuntimeError("R560C express cache changed")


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
        raise FileExistsError("R560C result already exists; refusing overwrite")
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
