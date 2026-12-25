"""Matrix structures, builders, NumPy features, and matrix-strategy contract."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import threading
import time
import uuid
from bisect import bisect_left, bisect_right
from collections.abc import Callable, Mapping, Sequence
from contextlib import nullcontext, suppress
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from pathlib import Path
from types import MappingProxyType
from typing import Any, Protocol, runtime_checkable

import numpy as np
import polars as pl
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.dataset as pads
from tivelo_backtest.legacy.factor_rank import (  # noqa: F401
    FactorRankResearchMatrixStrategy as BaseFactorRankResearchMatrixStrategy,
)
from tivelo_backtest.research.matrix import (  # noqa: F401
    LEGACY_PRICE_SCALE,
    MarketDataMatrix,
    MarketMatrix,
    PanelMatrixEncoding,
    SignalMatrix,
    ValidBarIndex,
    _build_valid_bar_index,
    _finalize_signal_matrix,
    make_signal_matrix,
    slice_market_data_matrix,
    slice_signal_matrix,
    validate_signal_matrix,
)
from tivelo_backtest.research.matrix_features import (  # noqa: F401
    _ACTIVE_MATRIX_CACHE,
    _ACTIVE_VALID_BAR_INDEX,
    MatrixComputeCache,
    _activate_valid_bar_index,
    _cached_matrix_operation,
    _freeze_cache_value,
    _matrix_ema,
    _matrix_macd,
    _matrix_ratio,
    _matrix_relative,
    _matrix_rolling_corr,
    _matrix_rolling_skew,
    _resolve_valid_bar_index,
    _rolling_reduce,
    _valid_ewm_kernel,
    _valid_return_over_bars,
    _valid_rolling_kernel,
    _valid_rolling_reduce,
    _valid_shift_kernel,
    active_matrix_compute_cache,
    ewm_adjust_false,
    rolling_max,
    rolling_mean,
    rolling_min,
    rolling_quantile,
    rolling_std,
    rolling_sum,
    safe_divide,
    shift,
    valid_ewm_adjust_false,
    valid_rolling_max,
    valid_rolling_mean,
    valid_rolling_min,
    valid_rolling_std,
    valid_rolling_sum,
    valid_shift,
)
from tivelo_backtest.research.matrix_features import matrix_feature as research_matrix_feature

from app.backtest.dynamic_daily import REPLAY_SCALE, current_replay
from app.backtest.minute_trigger import build_minute_exit_reference
from app.backtest.numba_runtime import run_numba_parallel  # noqa: F401
from app.data_quality.kline_partitions import (
    NON_TRADING_DAY_PARTITIONS,
    POST_CUTOFF_UNIVERSE_PARTITIONS,
    normal_universe_symbols,
    snapshot_dates,
)
from app.etf_rules import etf_rules, is_etf_symbol, pin_etf_rules
from app.market_time import cn_today
from app.parquet import date_partition_dirs, partition_files
from app.price_limits import (
    no_limit_window_days,
    no_limit_window_margin_days,
    numpy_etf_bands,
    numpy_gem_pre_registration_vector,
    numpy_limit_pct_for_date,
    numpy_limit_pct_vectors,
    numpy_limit_price,
    parse_listing_date,
    write_numpy_price_limit_matrix,
)
from app.share_capital import apply_historical_float_shares, load_share_history
from app.strategy.scoring import (
    SCORING_DIRECTION_LOW,
    neutralize_columns,
    neutralize_enabled,
)

try:
    from numba import njit, prange
except ImportError:
    def njit(*args, **kwargs):
        if len(args) == 1 and callable(args[0]) and not kwargs:
            return args[0]

        def decorator(func):
            return func

        return decorator

    prange = range

_MATRIX_CACHE_VERSION = 1
# Price-limit rules are baked into the mmap fields and lock arrays.
_DIRECT_MATRIX_LOADER_VERSION = 11
_MATRIX_AXIS_INDEX_VERSION = 1
_ARROW_BATCH_SIZE = 131_072
_LOW_MEMORY_ARROW_BATCH_SIZE = 32_768
_SCORE_ASSET_CHUNK_SIZE = 256
_ROLLING_MATERIALIZED_WINDOW_BUDGET_BYTES = 32 * 1024 * 1024
_MATRIX_DISK_CACHE_DEFAULT_MAX_BYTES = 512 * 1024 * 1024
_LOW_MEMORY_UNCACHED_ARRAY_BYTES = 16 * 1024 * 1024

logger = logging.getLogger(__name__)


class MatrixPrewarmCancelledError(RuntimeError):
    """A matrix cache prewarm was cancelled during application shutdown."""


def _raise_if_matrix_cancelled(cancel_event: threading.Event | None) -> None:
    if cancel_event is not None and cancel_event.is_set():
        raise MatrixPrewarmCancelledError("matrix cache prewarm cancelled")


_MATRIX_DISK_CACHE_LOCK = threading.RLock()
_MATRIX_DISK_CACHE_LEASES: dict[str, int] = {}
_MATRIX_DISK_CACHE_PENDING_DELETE: set[str] = set()


@dataclass(frozen=True)
class MatrixCacheProfile:
    """Shared disk-cache boundary for one matrix-native asset universe."""

    field_columns: frozenset[str]
    warmup_bars: int
    forward_bars: int
    max_disk_bytes: int = _MATRIX_DISK_CACHE_DEFAULT_MAX_BYTES
    generation: str = "default"


def build_market_data_matrix(
    panel: pl.DataFrame,
    *,
    field_columns: set[str] | frozenset[str] | None = None,
) -> MarketDataMatrix:
    """Encode a long base panel into immutable ``time x asset`` arrays."""
    if panel.is_empty():
        raise ValueError("cannot build MarketDataMatrix from an empty panel")

    timestamp_col, unique_timestamps, symbol_values, time_id, asset_id = _encode_axes(panel)
    shape = (len(unique_timestamps), len(symbol_values))

    def float_matrix(
        column: str,
        default: float = np.nan,
        null_fill: float | None = None,
    ) -> np.ndarray:
        return _float_matrix(panel, column, shape, time_id, asset_id, default, null_fill)

    open_ = float_matrix("open")
    high = float_matrix("high")
    low = float_matrix("low")
    close = float_matrix("close")
    volume = float_matrix("volume", 0.0 if "volume" in panel.columns else 1.0, 0.0)
    limit_up_locked = _bool_matrix(panel, "signal_limit_up", shape, time_id, asset_id)
    limit_down_locked = _bool_matrix(panel, "signal_limit_down", shape, time_id, asset_id)
    tradable = _tradable_matrix(open_, high, low, close, volume)

    core_columns = {
        timestamp_col,
        "symbol",
        "name",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "signal_limit_up",
        "signal_limit_down",
    }
    wanted_fields = set(field_columns or ()) - core_columns
    fields: dict[str, np.ndarray] = {}
    for column in sorted(wanted_fields):
        if column == "price_limit_pct":
            continue
        if column in panel.columns and panel[column].dtype.is_numeric():
            fields[column] = float_matrix(column)
        elif column == "raw_close":
            fields[column] = np.full(shape, np.nan, dtype=np.float32)

    names = [""] * len(symbol_values)
    if "name" in panel.columns:
        row_names = panel["name"].fill_null("").cast(pl.Utf8).to_numpy()
        for row, aid in enumerate(asset_id):
            if not names[int(aid)] and row_names[row]:
                names[int(aid)] = str(row_names[row])

    if "price_limit_pct" in wanted_fields:
        trading_dates = unique_timestamps.cast(pl.Date).to_list()
        fields["price_limit_pct"] = write_numpy_price_limit_matrix(
            np.empty(shape, dtype=np.float32),
            trading_dates,
            symbol_values,
            names,
            valid=np.isfinite(close),
        )

    timestamp_labels = tuple(str(value)[:19] for value in unique_timestamps.to_numpy())
    timestamps = _timestamp_int64(unique_timestamps)
    session_dates = unique_timestamps.cast(pl.Date).to_numpy()
    session_values = np.unique(session_dates)
    session_ids = np.searchsorted(session_values, session_dates).astype(np.int32)

    arrays = (
        timestamps,
        session_ids,
        open_,
        high,
        low,
        close,
        volume,
        tradable,
        limit_up_locked,
        limit_down_locked,
        *fields.values(),
    )
    _make_read_only(*arrays)

    return MarketDataMatrix(
        timestamps=timestamps,
        timestamp_labels=timestamp_labels,
        session_ids=session_ids,
        symbols=tuple(str(value) for value in symbol_values),
        names=tuple(names),
        open=open_,
        high=high,
        low=low,
        close=close,
        volume=volume,
        tradable=tradable,
        limit_up_locked=limit_up_locked,
        limit_down_locked=limit_down_locked,
        fields=MappingProxyType(fields),
    )


@pin_etf_rules()
def load_market_data_matrix_from_daily_panel(
    panel: pl.DataFrame,
    start: date,
    end: date,
    *,
    field_columns: set[str],
    instruments: pl.DataFrame,
    data_dir: Path | None = None,
    cancel_event: threading.Event | None = None,
) -> MarketDataMatrix:
    """Build with the same daily scanner, field projection and limit masks as Parquet."""
    dataset = pads.dataset(panel.to_arrow())
    _validate_matrix_dataset_schema(dataset)
    if instruments is not None and "listing_date" in instruments.columns:
        dates = panel["date"].cast(pl.Date).drop_nulls().unique().to_list()
        instruments = _with_listing_windows(instruments, dates)
    return _build_market_data_matrix_from_dataset(
        dataset, start, end, _normalize_matrix_cache_fields(field_columns), None, instruments,
        data_dir=data_dir, batch_size=_ARROW_BATCH_SIZE, cache_status="none", cancel_event=cancel_event,
    )


@pin_etf_rules()
def load_market_data_matrix_from_parquet(
    parquet_root: Path,
    start: date,
    end: date,
    *,
    field_columns: set[str] | frozenset[str],
    symbols: list[str] | None = None,
    instruments: pl.DataFrame | None = None,
    batch_size: int = _ARROW_BATCH_SIZE,
    cache_root: Path | None = None,
    coverage_start: date | None = None,
    coverage_end: date | None = None,
    cache_field_columns: set[str] | frozenset[str] | None = None,
    cache_max_bytes: int = _MATRIX_DISK_CACHE_DEFAULT_MAX_BYTES,
    profile_generation: str = "default",
    source_generation: str | None = None,
    allow_quarantined: bool = False,
    current_hs300: bool = False,
    cancel_event: threading.Event | None = None,
) -> MarketDataMatrix:
    """Load a daily market matrix, reusing a covering read-only mmap when possible."""
    _raise_if_matrix_cancelled(cancel_event)
    if start > end:
        raise ValueError("matrix parquet range start must not exceed end")
    root = Path(parquet_root)
    if not root.exists():
        raise ValueError(f"matrix parquet root does not exist: {root}")
    if current_hs300 and (
        not symbols or allow_quarantined or root.name not in {"kline_daily", "kline_daily_enriched"}
    ):
        raise ValueError("current HS300 requires resolved stock symbols and trading-day filtering")
    partitions = {date.fromisoformat(p.name[5:]): p for p in date_partition_dirs(root)}
    if not partitions:
        raise ValueError("本地指标数据为空，请先在数据页面同步日K并完成指标计算")
    available_start, available_end = next(iter(partitions)), next(reversed(partitions))
    effective_start = max(start, available_start)
    effective_end = min(end, available_end)
    if effective_start > effective_end:
        raise ValueError("matrix parquet range contains no market data")
    requested_fields = _normalize_matrix_cache_fields(field_columns)
    requested_coverage_start = coverage_start or start
    requested_coverage_end = coverage_end or end
    if requested_coverage_start > start or requested_coverage_end < end:
        raise ValueError("matrix cache coverage must include the requested range")
    build_start = max(requested_coverage_start, available_start)
    build_end = min(requested_coverage_end, available_end)
    build_fields = frozenset(
        requested_fields
        | _normalize_matrix_cache_fields(cache_field_columns or field_columns)
    )
    normalized_symbols = _normalize_symbol_request(symbols)
    if instruments is not None and "listing_date" in instruments.columns:
        instruments = _with_listing_windows(instruments, list(partitions))
    # Older tables supplied only the latest snapshot. Pin that fallback to
    # the source's latest date so a reused matrix cannot carry yesterday's quotes.
    if (
        instruments is not None
        and "as_of" not in instruments.columns
        and {"limit_up", "limit_down"}.intersection(instruments.columns)
    ):
        instruments = instruments.with_columns(pl.lit(available_end).alias("as_of"))
    instrument_fingerprint = _instrument_fingerprint(instruments).hex()
    if build_fields.intersection({"float_shares", "total_shares", "turnover_rate"}):
        with suppress(FileNotFoundError):
            stat = (root.parent / "financials" / "shares" / "part.parquet").stat()
            instrument_fingerprint += f":shares:{stat.st_mtime_ns}:{stat.st_size}"
    if "etf" in root.name or (
        instruments is not None and "symbol" in instruments.columns
        and any(is_etf_symbol(str(s)) for s in instruments["symbol"])
    ):
        instrument_fingerprint += etf_rules().fingerprint

    # Prior bars affect the first limit lock even when no mmap is requested.
    filter_end = build_end if cache_root is not None else effective_end
    filter_expr = _matrix_parquet_filter_expression(
        root,
        build_start,
        filter_end,
        normalized_symbols,
        allow_quarantined=allow_quarantined,
        current_hs300=current_hs300,
    )

    if cache_root is None:
        market = _build_market_data_matrix_from_dataset(
            _matrix_parquet_dataset(root, partitions, build_start, effective_end),
            build_start,
            effective_end,
            requested_fields,
            normalized_symbols,
            instruments,
            batch_size=batch_size,
            cache_status="disabled",
            data_dir=root.parent,
            filter_expr=filter_expr,
            cancel_event=cancel_event,
        )
        if build_start == effective_start:
            return market
        return _slice_and_project_market_data_matrix(market, effective_start, effective_end, requested_fields)

    cache_dir = Path(cache_root)
    cache_dir.mkdir(parents=True, exist_ok=True)
    covering = _find_covering_matrix_cache(
        cache_dir,
        root,
        partitions,
        build_start,
        effective_start,
        effective_end,
        requested_fields,
        normalized_symbols,
        instrument_fingerprint,
        source_generation,
        allow_quarantined,
        current_hs300,
    )
    if covering is not None:
        path, status = covering
        try:
            market = _load_market_data_matrix_cache(
                path, cache_status=status, history_start=build_start, end=effective_end, instruments=instruments,
            )
            return _slice_and_project_market_data_matrix(
                market,
                effective_start,
                effective_end,
                requested_fields,
            )
        except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
            logger.warning("invalid matrix disk cache %s: %s", path, exc)
            shutil.rmtree(path, ignore_errors=True)

    build_partitions = _partition_fingerprints(root, partitions, build_start, build_end)
    if not build_partitions:
        raise ValueError("matrix parquet range contains no market data")
    cache_path = _matrix_disk_cache_path(
        cache_dir,
        root,
        build_start,
        build_end,
        build_fields,
        normalized_symbols,
        build_partitions,
        instrument_fingerprint,
        profile_generation,
        source_generation,
        allow_quarantined,
        current_hs300,
    )
    if (cache_path / "manifest.json").exists():
        market = _load_market_data_matrix_cache(cache_path, cache_status="exact")
        return _slice_and_project_market_data_matrix(
            market,
            effective_start,
            effective_end,
            requested_fields,
        )

    _build_market_data_matrix_cache_from_dataset(
        _matrix_parquet_dataset(root, partitions, build_start, build_end),
        root,
        cache_path,
        build_start,
        build_end,
        build_fields,
        normalized_symbols,
        instruments,
        build_partitions,
        instrument_fingerprint,
        profile_generation,
        source_generation,
        batch_size=batch_size,
        axis_cache_root=cache_dir,
        filter_expr=filter_expr,
        allow_quarantined=allow_quarantined,
        current_hs300=current_hs300,
        cancel_event=cancel_event,
    )
    _raise_if_matrix_cancelled(cancel_event)
    _prune_matrix_disk_cache(
        cache_dir,
        keep=cache_path,
        max_bytes=int(cache_max_bytes),
        current_source_generation=source_generation,
    )
    market = _load_market_data_matrix_cache(cache_path, cache_status="built")
    return _slice_and_project_market_data_matrix(
        market,
        effective_start,
        effective_end,
        requested_fields,
    )


def _matrix_parquet_dataset(
    root: Path, partitions: Mapping[date, Path], start: date, end: date,
) -> pads.Dataset:
    # Arrow directory discovery also consumes unfinished *.parquet.tmp files.
    files = [
        str(path) for day, part in partitions.items() if start <= day <= end
        for path in partition_files(part)
    ]
    if not files:
        raise ValueError("matrix parquet range contains no market data")
    dataset = pads.dataset(
        files,
        format="parquet",
        partition_base_dir=str(root),
        partitioning=pads.partitioning(pa.schema([("date", pa.date32())]), flavor="hive"),
    )
    _validate_matrix_dataset_schema(dataset)
    # Arrow infers the schema from the first shard. An old or all-null shard
    # must only leave its own raw prices missing, not mask every following day.
    schema = dataset.schema
    for name in ("raw_close", "raw_high", "raw_low"):
        index = schema.get_field_index(name)
        if index < 0:
            schema = schema.append(pa.field(name, pa.float64()))
        elif pa.types.is_null(schema.field(index).type):
            schema = schema.set(index, pa.field(name, pa.float64()))
    return dataset.replace_schema(schema) if schema != dataset.schema else dataset


def _validate_matrix_dataset_schema(dataset: pads.Dataset) -> None:
    available = set(dataset.schema.names)
    required = {"symbol", "date", "open", "high", "low", "close", "volume"}
    missing = required - available
    if missing:
        raise ValueError(f"matrix parquet missing columns: {sorted(missing)}")


def _normalize_matrix_cache_fields(
    field_columns: set[str] | frozenset[str],
) -> frozenset[str]:
    ignored = {
        "symbol",
        "date",
        "name",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "signal_limit_up",
        "signal_limit_down",
    }
    return frozenset(str(name) for name in field_columns if str(name) not in ignored)


def _normalize_symbol_request(symbols: list[str] | None) -> tuple[str, ...] | None:
    if symbols is None:
        return None
    return tuple(sorted({str(symbol) for symbol in symbols}))


def _matrix_filter_expression(
    start: date,
    end: date,
    symbols: tuple[str, ...] | None,
):
    expression = (pads.field("date") >= pa.scalar(start)) & (
        pads.field("date") <= pa.scalar(end)
    )
    if symbols is not None:
        expression &= pads.field("symbol").isin(list(symbols))
    return expression


def _matrix_parquet_filter_expression(
    root: Path,
    start: date,
    end: date,
    symbols: tuple[str, ...] | None,
    *,
    allow_quarantined: bool,
    current_hs300: bool = False,
):
    expression = _matrix_filter_expression(start, end, symbols)
    table = root.name
    if allow_quarantined or table not in {"kline_daily", "kline_daily_enriched"}:
        return expression

    if current_hs300:
        # The official list is already pinned in the symbol predicate. Mixed-universe
        # sessions need no second intersection with a neighbouring historical list.
        return expression & ~pads.field("date").isin([p.date for p in NON_TRADING_DAY_PARTITIONS])

    excluded_dates = tuple(
        partition.date
        for partition in (*NON_TRADING_DAY_PARTITIONS, *POST_CUTOFF_UNIVERSE_PARTITIONS)
    )
    if excluded_dates:
        expression &= ~pads.field("date").isin(list(excluded_dates))

    requested_symbols = None if symbols is None else set(symbols)
    for day in snapshot_dates(table):
        if not start <= day <= end:
            continue
        try:
            universe = set(normal_universe_symbols(table, root.parent, anchor=day))
        except FileNotFoundError:
            continue
        if requested_symbols is not None:
            universe.intersection_update(requested_symbols)
        if universe:
            snapshot_filter = (pads.field("date") != pa.scalar(day)) | pads.field(
                "symbol"
            ).isin(sorted(universe))
        else:
            snapshot_filter = pads.field("date") != pa.scalar(day)
        expression &= snapshot_filter
    return expression


def _matrix_share_history(
    dataset: pads.Dataset, wanted_fields: frozenset[str], data_dir: Path | None,
) -> pl.DataFrame:
    missing = wanted_fields.difference(dataset.schema.names)
    if data_dir is not None and (
        missing.intersection({"float_shares", "total_shares"})
        or ("turnover_rate" in missing and "float_shares" not in dataset.schema.names)
    ):
        return load_share_history(data_dir)
    return pl.DataFrame()


def _resolve_matrix_storage_fields(
    dataset: pads.Dataset,
    wanted_fields: frozenset[str],
    instruments: pl.DataFrame | None,
    history: pl.DataFrame,
) -> tuple[list[str], list[str], list[str]]:
    available = set(dataset.schema.names)
    parquet_fields = sorted(
        name
        for name in wanted_fields
        if name != "price_limit_pct"
        and name in available
        and _arrow_numeric(dataset.schema.field(name).type)
    )
    instrument_columns = set(instruments.columns) if instruments is not None else set()
    matrix_fields = set(parquet_fields)
    vector_fields = set()
    needed_shares = wanted_fields.intersection({"total_shares", "float_shares"})
    if "raw_close" in wanted_fields:
        matrix_fields.add("raw_close")
    if "turnover_rate" in wanted_fields and "turnover_rate" not in parquet_fields:
        matrix_fields.add("turnover_rate")
        needed_shares = needed_shares.union({"float_shares"})
    for name in sorted(needed_shares - matrix_fields):
        if name in available and _arrow_numeric(dataset.schema.field(name).type):
            parquet_fields.append(name)
            matrix_fields.add(name)
        elif name in history.columns and not history.is_empty():
            matrix_fields.add(name)
        elif name in instrument_columns:
            vector_fields.add(name)
    if "price_limit_pct" in wanted_fields:
        matrix_fields.add("price_limit_pct")
    resolved = matrix_fields | vector_fields
    unresolved = wanted_fields - resolved
    if unresolved:
        raise ValueError(f"matrix parquet fields unavailable: {sorted(unresolved)}")
    return parquet_fields, sorted(matrix_fields), sorted(vector_fields)


def _build_market_data_matrix_from_dataset(
    dataset: pads.Dataset,
    start: date,
    end: date,
    wanted_fields: frozenset[str],
    symbols: tuple[str, ...] | None,
    instruments: pl.DataFrame | None,
    *,
    batch_size: int,
    cache_status: str,
    data_dir: Path | None = None,
    filter_expr=None,
    cancel_event: threading.Event | None = None,
) -> MarketDataMatrix:
    _raise_if_matrix_cancelled(cancel_event)
    if filter_expr is None:
        filter_expr = _matrix_filter_expression(start, end, symbols)
    actual_dates, actual_symbols = _collect_parquet_axes(
        dataset,
        filter_expr,
        batch_size=batch_size,
        cancel_event=cancel_event,
    )
    if not actual_dates or not actual_symbols:
        raise ValueError("matrix parquet range contains no market data")
    history = _matrix_share_history(dataset, wanted_fields, data_dir)
    parquet_fields, matrix_fields, vector_fields = _resolve_matrix_storage_fields(
        dataset,
        wanted_fields,
        instruments,
        history,
    )
    shape = (len(actual_dates), len(actual_symbols))
    arrays = {
        "open": np.full(shape, np.nan, dtype=np.float32),
        "high": np.full(shape, np.nan, dtype=np.float32),
        "low": np.full(shape, np.nan, dtype=np.float32),
        "close": np.full(shape, np.nan, dtype=np.float32),
        "volume": np.zeros(shape, dtype=np.float32),
    }
    fields = {
        name: np.full(shape, np.nan, dtype=np.float32)
        for name in matrix_fields
    }
    seen = np.zeros(shape, dtype=bool)
    _scan_matrix_values(
        dataset,
        filter_expr,
        actual_dates,
        actual_symbols,
        arrays,
        fields,
        parquet_fields,
        seen,
        batch_size=batch_size,
        cancel_event=cancel_event,
    )
    _raise_if_matrix_cancelled(cancel_event)
    names, latest_limits = _populate_matrix_derived_arrays(
        actual_symbols,
        arrays,
        fields,
        wanted_fields,
        instruments,
        seen,
        parquet_fields=parquet_fields,
        history=history,
        actual_dates=actual_dates,
        vector_fields=vector_fields,
    )
    if "price_limit_pct" in fields:
        write_numpy_price_limit_matrix(
            fields["price_limit_pct"],
            actual_dates,
            actual_symbols,
            names,
            valid=seen,
        )
    for name in vector_fields:
        fields[name] = _mask_vector_field_to_matrix(fields[name], seen, mask_is_bool=True)
    tradable = _tradable_matrix(
        arrays["open"],
        arrays["high"],
        arrays["low"],
        arrays["close"],
        arrays["volume"],
    )
    raw_close = fields.get("raw_close", arrays["close"])
    limit_up_locked, limit_down_locked = _limit_lock_matrices(
        arrays["close"],
        raw_close,
        seen,
        actual_dates,
        actual_symbols,
        names,
        latest_limits,
        out_limit_pct=fields.get("price_limit_pct"),
    )
    del seen
    from app.services.memory_budget import is_low_memory_budget, trim_native_heap

    if is_low_memory_budget():
        trim_native_heap()
    timestamps, session_ids = _matrix_time_axes(actual_dates)
    _make_read_only(
        timestamps,
        session_ids,
        *arrays.values(),
        tradable,
        limit_up_locked,
        limit_down_locked,
        *fields.values(),
    )
    return MarketDataMatrix(
        timestamps=timestamps,
        timestamp_labels=tuple(value.isoformat() for value in actual_dates),
        session_ids=session_ids,
        symbols=tuple(actual_symbols),
        names=tuple(names),
        open=arrays["open"],
        high=arrays["high"],
        low=arrays["low"],
        close=arrays["close"],
        volume=arrays["volume"],
        tradable=tradable,
        limit_up_locked=limit_up_locked,
        limit_down_locked=limit_down_locked,
        fields=MappingProxyType(fields),
        cache_status=cache_status,
    )


def _build_market_data_matrix_cache_from_dataset(
    dataset: pads.Dataset,
    root: Path,
    cache_path: Path,
    start: date,
    end: date,
    wanted_fields: frozenset[str],
    symbols: tuple[str, ...] | None,
    instruments: pl.DataFrame | None,
    source_partitions: Mapping[str, str],
    instrument_fingerprint: str,
    profile_generation: str,
    source_generation: str | None,
    *,
    batch_size: int,
    axis_cache_root: Path,
    filter_expr=None,
    allow_quarantined: bool = False,
    current_hs300: bool = False,
    cancel_event: threading.Event | None = None,
) -> None:
    _raise_if_matrix_cancelled(cancel_event)
    build_started = time.perf_counter()
    timing_ms: dict[str, float] = {}
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = cache_path.parent / f".{cache_path.name}.{uuid.uuid4().hex}.tmp"
    temporary.mkdir()
    mapped: list[np.memmap] = []
    try:
        if filter_expr is None:
            filter_expr = _matrix_parquet_filter_expression(
                root,
                start,
                end,
                symbols,
                allow_quarantined=allow_quarantined,
                current_hs300=current_hs300,
            )
        stage_started = time.perf_counter()
        actual_dates, actual_symbols = _load_or_build_matrix_axes(
            dataset,
            root,
            start,
            end,
            symbols,
            source_partitions,
            filter_expr,
            batch_size=batch_size,
            cache_root=axis_cache_root,
            allow_quarantined=allow_quarantined,
            current_hs300=current_hs300,
            cancel_event=cancel_event,
        )
        _raise_if_matrix_cancelled(cancel_event)
        if not actual_dates or not actual_symbols:
            raise ValueError("matrix parquet range contains no market data")
        timing_ms["axes"] = round((time.perf_counter() - stage_started) * 1000, 1)
        stage_started = time.perf_counter()
        history = _matrix_share_history(dataset, wanted_fields, root.parent)
        parquet_fields, matrix_fields, vector_fields = _resolve_matrix_storage_fields(
            dataset,
            wanted_fields,
            instruments,
            history,
        )
        shape = (len(actual_dates), len(actual_symbols))
        array_specs, field_specs, total_bytes = _matrix_binary_layout(
            shape,
            matrix_fields,
            vector_fields,
        )
        data_path = temporary / "matrix.bin"
        with data_path.open("wb") as stream:
            stream.truncate(total_bytes)

        arrays = {
            name: _open_matrix_memmap(data_path, spec, mapped)
            for name, spec in array_specs.items()
        }
        fields = {
            name: _open_matrix_memmap(data_path, spec, mapped)
            for name, spec in field_specs.items()
        }
        timestamps, session_ids = _matrix_time_axes(actual_dates)
        arrays["timestamps"][:] = timestamps
        arrays["session_ids"][:] = session_ids
        timing_ms["layout"] = round((time.perf_counter() - stage_started) * 1000, 1)
        stage_started = time.perf_counter()
        seen = np.zeros(shape, dtype=bool)
        _scan_matrix_values(
            dataset,
            filter_expr,
            actual_dates,
            actual_symbols,
            arrays,
            fields,
            parquet_fields,
            seen,
            batch_size=batch_size,
            cancel_event=cancel_event,
        )
        _raise_if_matrix_cancelled(cancel_event)
        if not seen.any():
            raise ValueError("matrix parquet range contains no requested market data")
        timing_ms["scan"] = round((time.perf_counter() - stage_started) * 1000, 1)
        stage_started = time.perf_counter()
        _mask_unseen_staging_core(arrays, fields, parquet_fields, seen)
        names, latest_limits = _populate_matrix_derived_arrays(
            actual_symbols,
            arrays,
            fields,
            wanted_fields,
            instruments,
            seen,
            parquet_fields=parquet_fields,
            history=history,
            actual_dates=actual_dates,
            vector_fields=vector_fields,
        )
        _mask_unseen_staging_fields(fields, seen)
        _raise_if_matrix_cancelled(cancel_event)
        if "price_limit_pct" in fields:
            write_numpy_price_limit_matrix(
                fields["price_limit_pct"],
                actual_dates,
                actual_symbols,
                names,
                valid=seen,
            )
        _write_tradable_matrix(
            arrays["tradable"],
            arrays["open"],
            arrays["high"],
            arrays["low"],
            arrays["close"],
            arrays["volume"],
        )
        _limit_lock_matrices(
            arrays["close"],
            fields.get("raw_close", arrays["close"]),
            seen,
            actual_dates,
            actual_symbols,
            names,
            latest_limits,
            out_up=arrays["limit_up_locked"],
            out_down=arrays["limit_down_locked"],
            out_limit_pct=fields.get("price_limit_pct"),
        )
        timing_ms["derived"] = round((time.perf_counter() - stage_started) * 1000, 1)
        _raise_if_matrix_cancelled(cancel_event)
        stage_started = time.perf_counter()
        for values in mapped:
            values.flush()
        _close_matrix_memmaps(mapped)
        mapped.clear()
        del seen
        from app.services.memory_budget import is_low_memory_budget, trim_native_heap

        if is_low_memory_budget():
            if hasattr(os, "posix_fadvise") and hasattr(os, "POSIX_FADV_DONTNEED"):
                with suppress(OSError), data_path.open("rb") as built_stream:
                    os.posix_fadvise(built_stream.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
            trim_native_heap()
        timing_ms["flush_close"] = round((time.perf_counter() - stage_started) * 1000, 1)
        timing_ms["total_before_publish"] = round(
            (time.perf_counter() - build_started) * 1000,
            1,
        )

        manifest = {
            "version": _DIRECT_MATRIX_LOADER_VERSION,
            "allow_quarantined": allow_quarantined,
            "current_hs300": current_hs300,
            "storage": "matrix.bin",
            "parquet_root": str(root.resolve()),
            "coverage_start": start.isoformat(),
            "coverage_end": end.isoformat(),
            "cache_field_columns": sorted(wanted_fields),
            "symbols_request": None if symbols is None else list(symbols),
            "source_partitions": dict(source_partitions),
            "instrument_fingerprint": instrument_fingerprint,
            "profile_generation": str(profile_generation),
            "source_generation": source_generation,
            "build_timing_ms": timing_ms,
            "timestamp_labels": [value.isoformat() for value in actual_dates],
            "symbols": list(actual_symbols),
            "names": list(names),
            "arrays": array_specs,
            "fields": field_specs,
        }
        (temporary / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8",
        )
        _raise_if_matrix_cancelled(cancel_event)
        try:
            os.replace(temporary, cache_path)
        except OSError:
            if (cache_path / "manifest.json").exists():
                shutil.rmtree(temporary, ignore_errors=True)
            else:
                raise
    except BaseException:
        _close_matrix_memmaps(mapped)
        shutil.rmtree(temporary, ignore_errors=True)
        raise


def _matrix_binary_layout(
    shape: tuple[int, int],
    matrix_fields: list[str],
    vector_fields: list[str],
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]], int]:
    time_count = shape[0]
    arrays = [
        ("timestamps", np.dtype(np.int64), (time_count,)),
        ("session_ids", np.dtype(np.int32), (time_count,)),
        ("open", np.dtype(np.float32), shape),
        ("high", np.dtype(np.float32), shape),
        ("low", np.dtype(np.float32), shape),
        ("close", np.dtype(np.float32), shape),
        ("volume", np.dtype(np.float32), shape),
        ("tradable", np.dtype(np.uint8), shape),
        ("limit_up_locked", np.dtype(np.uint8), shape),
        ("limit_down_locked", np.dtype(np.uint8), shape),
    ]
    offset = 0

    def add_spec(dtype: np.dtype, value_shape: tuple[int, ...]) -> dict[str, Any]:
        nonlocal offset
        offset += (-offset) % 64
        spec = {
            "offset": offset,
            "dtype": dtype.str,
            "shape": list(value_shape),
        }
        offset += int(np.prod(value_shape, dtype=np.int64)) * dtype.itemsize
        return spec

    array_specs = {name: add_spec(dtype, value_shape) for name, dtype, value_shape in arrays}
    field_specs = {
        name: add_spec(np.dtype(np.float32), shape)
        for name in matrix_fields
    }
    field_specs.update({
        name: add_spec(np.dtype(np.float32), (shape[1],))
        for name in vector_fields
    })
    return array_specs, field_specs, offset


def _open_matrix_memmap(
    path: Path,
    spec: Mapping[str, Any],
    mapped: list[np.memmap],
) -> np.memmap:
    values = np.memmap(
        path,
        dtype=np.dtype(str(spec["dtype"])),
        mode="r+",
        offset=int(spec["offset"]),
        shape=tuple(int(value) for value in spec["shape"]),
        order="C",
    )
    mapped.append(values)
    return values


def _mask_unseen_staging_core(
    arrays: Mapping[str, np.ndarray],
    fields: Mapping[str, np.ndarray],
    parquet_fields: list[str],
    seen: np.ndarray,
) -> None:
    rows_per_chunk = max(1, (32 * 1024 * 1024) // max(1, seen.shape[1]))
    targets = [
        arrays["open"],
        arrays["high"],
        arrays["low"],
        arrays["close"],
        *(fields[name] for name in parquet_fields),
    ]
    for start in range(0, seen.shape[0], rows_per_chunk):
        stop = min(seen.shape[0], start + rows_per_chunk)
        missing = ~seen[start:stop]
        for target in targets:
            target[start:stop][missing] = np.nan


def _mask_unseen_staging_fields(
    fields: Mapping[str, np.ndarray],
    seen: np.ndarray,
) -> None:
    rows_per_chunk = max(1, (32 * 1024 * 1024) // max(1, seen.shape[1]))
    for start in range(0, seen.shape[0], rows_per_chunk):
        stop = min(seen.shape[0], start + rows_per_chunk)
        missing = ~seen[start:stop]
        for target in fields.values():
            if target.ndim == 2:
                target[start:stop][missing] = np.nan


def _close_matrix_memmaps(mapped: list[np.memmap]) -> None:
    for values in reversed(mapped):
        try:  # noqa: SIM105
            values.flush()
        except (OSError, ValueError):
            pass
        mmap_obj = getattr(values, "_mmap", None)
        if mmap_obj is not None:
            try:  # noqa: SIM105
                mmap_obj.close()
            except (OSError, ValueError):
                pass


def _mask_vector_field_to_matrix(
    values: np.ndarray,
    mask_or_close: np.ndarray,
    *,
    mask_is_bool: bool,
) -> np.ndarray:
    """Materialize a broadcast vector field to float32 without float64 promotion."""
    shape = mask_or_close.shape
    out = np.full(shape, np.nan, dtype=np.float32)
    rows_per_chunk = max(1, (32 * 1024 * 1024) // max(1, shape[1] * 4))
    for start in range(0, shape[0], rows_per_chunk):
        stop = min(shape[0], start + rows_per_chunk)
        valid = (
            mask_or_close[start:stop]
            if mask_is_bool
            else np.isfinite(mask_or_close[start:stop])
        )
        np.copyto(out[start:stop], values[start:stop], where=valid)
    return out


def _scan_matrix_values(
    dataset: pads.Dataset,
    filter_expr,
    actual_dates: list[date],
    actual_symbols: list[str],
    arrays: Mapping[str, np.ndarray],
    fields: Mapping[str, np.ndarray],
    parquet_fields: list[str],
    seen: np.ndarray,
    *,
    batch_size: int,
    cancel_event: threading.Event | None = None,
) -> None:
    from app.services.memory_budget import is_low_memory_budget, trim_native_heap

    low_mem = is_low_memory_budget()
    eff_batch_size = min(int(batch_size), _LOW_MEMORY_ARROW_BATCH_SIZE) if low_mem else int(batch_size)
    date_to_id = {value: index for index, value in enumerate(actual_dates)}
    symbol_to_id = {value: index for index, value in enumerate(actual_symbols)}
    scan_columns = [
        "symbol",
        "date",
        "open",
        "high",
        "low",
        "close",
        "volume",
        *parquet_fields,
    ]
    scanner = dataset.scanner(
        columns=scan_columns,
        filter=filter_expr,
        batch_size=eff_batch_size,
        use_threads=not low_mem,
    )
    flat_seen = seen.ravel()
    asset_count = len(actual_symbols)
    scan_targets = {
        "open": arrays["open"],
        "high": arrays["high"],
        "low": arrays["low"],
        "close": arrays["close"],
        "volume": arrays["volume"],
        **{name: fields[name] for name in parquet_fields},
    }
    for batch in scanner.to_batches():
        _raise_if_matrix_cancelled(cancel_event)
        time_ids = _arrow_axis_ids(_batch_column(batch, "date"), date_to_id)
        asset_ids = _arrow_axis_ids(_batch_column(batch, "symbol"), symbol_to_id)
        flat_ids = time_ids.astype(np.int64) * asset_count + asset_ids
        if np.unique(flat_ids).size != flat_ids.size or flat_seen[flat_ids].any():
            raise ValueError("MarketDataMatrix requires unique date/symbol rows")
        flat_seen[flat_ids] = True
        for name, target in scan_targets.items():
            values = _arrow_float_values(
                _batch_column(batch, name),
                null_fill=0.0 if name == "volume" else np.nan,
            )
            target[time_ids, asset_ids] = values
        del batch
    del scanner
    if low_mem:
        trim_native_heap()


def _populate_matrix_derived_arrays(
    actual_symbols: list[str],
    arrays: Mapping[str, np.ndarray],
    fields: dict[str, np.ndarray],
    wanted_fields: frozenset[str],
    instruments: pl.DataFrame | None,
    seen: np.ndarray,
    *,
    parquet_fields: list[str],
    vector_fields: list[str],
    history: pl.DataFrame,
    actual_dates: list[date],
) -> tuple[list[str], Mapping[str, np.ndarray]]:
    instrument_wanted = set(wanted_fields) & {"total_shares", "float_shares"}
    if "turnover_rate" in wanted_fields and "turnover_rate" not in parquet_fields:
        instrument_wanted.add("float_shares")
    names, instrument_fields, latest_limits = _instrument_axis_values(
        actual_symbols,
        instrument_wanted,
        instruments,
        time_count=seen.shape[0],
    )
    for name, values in instrument_fields.items():
        if name in parquet_fields or (name in history.columns and name in fields and name not in vector_fields):
            continue
        if name not in fields:
            fields[name] = values
            continue
        if name in vector_fields:
            fields[name][:] = values[0]
        else:
            np.copyto(fields[name], values, where=seen)
    if "raw_close" in wanted_fields and "raw_close" not in parquet_fields:
        fields["raw_close"].fill(np.nan)
    for name in ("float_shares", "total_shares"):
        if name not in fields or name in parquet_fields or name in vector_fields:
            continue
        _write_historical_shares(
            fields[name], actual_dates, actual_symbols, seen, history, name,
            instrument_fields.get(name),
        )
    if "turnover_rate" in wanted_fields and "turnover_rate" not in parquet_fields:
        float_shares = fields.get("float_shares")
        if float_shares is None:
            # 非股票资产 (etf/index) 无股本数据: instruments 无 float_shares 列,
            # 也无法从 parquet 读到 turnover_rate (数据源不提供, ETF 无换手率口径)。
            # 此时矩阵中该字段保持全 NaN 列 (matrix_fields 已占位), 与运行期
            # _optional_field 的降级语义一致, 供不需要换手率的策略正常回测。
            # 若本应有股本 (vector_fields 含 float_shares) 却取不到值, 才是数据
            # 异常, 由 _resolve_matrix_storage_fields 的 vector 装载路径显式失败。
            if "float_shares" in vector_fields:
                raise ValueError("matrix turnover_rate requires float_shares")
            fields["turnover_rate"].fill(np.nan)
            logger.debug(
                "turnover_rate unavailable (asset has no float_shares); keeping NaN column"
            )
        else:
            _write_turnover_rate_matrix(
                fields["turnover_rate"],
                arrays["volume"],
                float_shares,
            )
    return names, latest_limits


def _write_historical_shares(
    target: np.ndarray,
    dates: list[date],
    symbols: list[str],
    seen: np.ndarray,
    history: pl.DataFrame,
    name: str,
    fallback: np.ndarray | None,
) -> None:
    # Bound the long-form as-of join even when the output is a full-market mmap.
    target.fill(np.nan)
    today = cn_today()
    days = np.asarray(dates, dtype="datetime64[D]")
    codes = np.asarray(symbols)
    width = max(1, 250_000 // len(days))
    for start in range(0, len(symbols), width):
        stop = start + width
        t, a = np.nonzero(seen[:, start:stop])
        if not len(t):
            continue
        a += start
        rows = pl.DataFrame({"date": days[t], "symbol": codes[a]})
        if fallback is not None:
            rows = rows.with_columns(pl.Series("float_shares", fallback[t, a]))
        if history.is_empty() or "symbol" not in history.columns:
            continue
        records = history.filter(pl.col("symbol").is_in(symbols[start:stop]))
        if name != "float_shares":
            # Historical share-capital files normally expose only float_shares.
            # Do not reinterpret that column as total_shares.
            if name not in records.columns:
                continue
            records = records.with_columns(pl.col(name).alias("float_shares"))
        resolved = apply_historical_float_shares(rows, records, today=today)
        if "float_shares" in resolved.columns:
            target[t, a] = resolved["float_shares"].to_numpy()


def _write_turnover_rate_matrix(
    target: np.ndarray,
    volume: np.ndarray,
    float_shares: np.ndarray,
) -> None:
    shares = (
        float_shares
        if float_shares.ndim == 2
        else np.broadcast_to(float_shares.reshape(1, -1), volume.shape)
    )
    rows_per_chunk = max(1, (32 * 1024 * 1024) // max(1, volume.shape[1] * 4))
    for start in range(0, volume.shape[0], rows_per_chunk):
        stop = min(volume.shape[0], start + rows_per_chunk)
        out = target[start:stop]
        np.multiply(volume[start:stop], np.float32(10_000.0), out=out)
        shares_chunk = shares[start:stop]
        valid = np.isfinite(shares_chunk) & (shares_chunk != 0)
        np.divide(
            out,
            shares_chunk,
            out=out,
            where=valid,
        )
        out[~valid] = np.nan


def _write_tradable_matrix(
    target: np.ndarray,
    open_: np.ndarray,
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    volume: np.ndarray,
) -> None:
    rows_per_chunk = max(1, (32 * 1024 * 1024) // max(1, open_.shape[1] * 4))
    for start in range(0, open_.shape[0], rows_per_chunk):
        stop = min(open_.shape[0], start + rows_per_chunk)
        values = (
            np.isfinite(open_[start:stop])
            & np.isfinite(high[start:stop])
            & np.isfinite(low[start:stop])
            & np.isfinite(close[start:stop])
            & np.isfinite(volume[start:stop])
            & (volume[start:stop] > 0)
        )
        target[start:stop] = values.astype(np.uint8, copy=False)


def _matrix_time_axes(actual_dates: list[date]) -> tuple[np.ndarray, np.ndarray]:
    epoch = date(1970, 1, 1)
    timestamps = np.asarray(
        [(value - epoch).days * 86_400_000 for value in actual_dates],
        dtype=np.int64,
    )
    return timestamps, np.arange(len(actual_dates), dtype=np.int32)


def _matrix_disk_cache_path(
    cache_root: Path,
    parquet_root: Path,
    start: date,
    end: date,
    field_columns: frozenset[str],
    symbols: tuple[str, ...] | None,
    source_partitions: Mapping[str, str],
    instrument_fingerprint: str,
    profile_generation: str,
    source_generation: str | None,
    allow_quarantined: bool,
    current_hs300: bool = False,
) -> Path:
    payload = {
        "version": _DIRECT_MATRIX_LOADER_VERSION,
        "parquet_root": str(parquet_root.resolve()),
        "coverage_start": start.isoformat(),
        "coverage_end": end.isoformat(),
        "fields": sorted(field_columns),
        "symbols": symbols,
        "source_partitions": dict(source_partitions),
        "instrument_fingerprint": instrument_fingerprint,
        "profile_generation": str(profile_generation),
        "source_generation": source_generation,
        "allow_quarantined": allow_quarantined,
        "current_hs300": current_hs300,
    }
    digest = hashlib.blake2b(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8"),
        digest_size=20,
    )
    return cache_root / f"v{_DIRECT_MATRIX_LOADER_VERSION}-{digest.hexdigest()}"


def _partition_fingerprints(
    root: Path,
    partitions: Mapping[date, Path],
    start: date,
    end: date,
) -> dict[str, str]:
    result: dict[str, str] = {}
    for partition_date, partition in partitions.items():
        if not start <= partition_date <= end:
            continue
        digest = hashlib.blake2b(digest_size=20)
        files = partition_files(partition)
        if not files:
            continue
        for path in files:
            stat = path.stat()
            digest.update(str(path.relative_to(root)).encode("utf-8"))
            digest.update(int(stat.st_size).to_bytes(8, "little", signed=False))
            digest.update(int(stat.st_mtime_ns).to_bytes(8, "little", signed=False))
        result[partition_date.isoformat()] = digest.hexdigest()
    return result


def _with_listing_windows(instruments: pl.DataFrame, trading_dates: Sequence[date]) -> pl.DataFrame:
    """Count listing sessions before slicing the matrix so narrow reads do not restart the window."""
    if "symbol" not in instruments.columns:
        return instruments
    from app.services.etf_calendar import HISTORICAL_CLOSURES
    from app.services.trading_day import announced_weekday_closures

    # A pinned snapshot can start after listing or contain only suspended
    # symbols. Use local exchange notices, never live quotes or workspace bars.
    closed = HISTORICAL_CLOSURES | announced_weekday_closures()
    covered = {d.year for d in closed}
    observed = set(trading_dates)
    excluded = {p.date for p in NON_TRADING_DAY_PARTITIONS}
    ends = []
    last_day = max(observed, default=date.min)
    for symbol, raw in instruments.select("symbol", "listing_date").iter_rows():
        listing = parse_listing_date(raw)
        count = no_limit_window_days(symbol, listing) if symbol else 0
        if not count or listing is None or listing > last_day:
            ends.append(0)
            continue
        # Listing itself is session one even if it predates local history.
        if count == 1:
            ends.append(listing.toordinal())
            continue
        boundary = listing.toordinal() + no_limit_window_margin_days(symbol)
        for offset in range(1, min(boundary, last_day.toordinal()) - listing.toordinal() + 1):
            day = listing + timedelta(days=offset)
            session = (day.weekday() < 5 and day not in closed) if day.year in covered else day in observed
            if session and day not in excluded:
                count -= 1
                if count == 1:
                    boundary = day.toordinal()
                    break
        ends.append(boundary)
    return instruments.with_columns(pl.Series("_no_limit_until", ends, dtype=pl.Int32))


def _instrument_fingerprint(instruments: pl.DataFrame | None) -> bytes:
    if instruments is None or instruments.is_empty() or "symbol" not in instruments.columns:
        return b"no-instruments"
    columns = [
        name
        for name in (
            "symbol", "name", "total_shares", "float_shares", "limit_up", "limit_down", "as_of",
            "listing_date", "_no_limit_until",
        )
        if name in instruments.columns
    ]
    payload = instruments.select(columns).sort("symbol").to_dicts()
    return hashlib.blake2b(
        json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8"),
        digest_size=20,
    ).digest()


def _find_covering_matrix_cache(
    root: Path,
    parquet_root: Path,
    partitions: Mapping[date, Path],
    history_start: date,
    start: date,
    end: date,
    requested_fields: frozenset[str],
    symbols: tuple[str, ...] | None,
    instrument_fingerprint: str,
    source_generation: str | None,
    allow_quarantined: bool,
    current_hs300: bool = False,
) -> tuple[Path, str] | None:
    matches: list[tuple[int, int, Path, str]] = []
    prefixes: dict[date, dict[str, str]] = {}
    end_label = end.isoformat()
    for path in root.glob(f"v{_DIRECT_MATRIX_LOADER_VERSION}-*"):
        manifest_path = path / "manifest.json"
        if not manifest_path.exists():
            continue
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            if int(manifest.get("version", -1)) != _DIRECT_MATRIX_LOADER_VERSION:
                continue
            if manifest.get("parquet_root") != str(parquet_root.resolve()):
                continue
            if manifest.get("symbols_request") != (None if symbols is None else list(symbols)):
                continue
            if manifest.get("instrument_fingerprint") != instrument_fingerprint:
                continue
            if bool(manifest.get("allow_quarantined", False)) != allow_quarantined:
                continue
            if bool(manifest.get("current_hs300", False)) != current_hs300:
                continue
            if source_generation is not None:  # noqa: SIM102
                if manifest.get("source_generation") != source_generation:
                    continue
            cached_start = date.fromisoformat(str(manifest["coverage_start"]))
            cached_end = date.fromisoformat(str(manifest["coverage_end"]))
            if cached_start > history_start or cached_end < end:
                continue
            cached_fields = frozenset(str(name) for name in manifest["cache_field_columns"])
            if not requested_fields.issubset(cached_fields):
                continue
            if source_generation is None:
                # Limit locks use the last observed close, potentially before a
                # suspension. Compare the whole consumed prefix, including removals.
                cached_partitions = manifest.get("source_partitions")
                if not isinstance(cached_partitions, dict):
                    continue
                if cached_start not in prefixes:
                    prefixes[cached_start] = _partition_fingerprints(parquet_root, partitions, cached_start, end)
                cached_prefix = {k: v for k, v in cached_partitions.items() if k <= end_label}
                if cached_prefix != prefixes[cached_start]:
                    continue
            storage = path / str(manifest.get("storage", "matrix.bin"))
            size = storage.stat().st_size
            exact = (
                cached_start == start
                and cached_end == end
                and cached_fields == requested_fields
            )
            matches.append((size, -path.stat().st_mtime_ns, path, "exact" if exact else "covering"))
        except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
            continue
    if not matches:
        return None
    _size, _mtime, path, status = min(matches)
    return path, status


class _MatrixDiskCacheLease:
    def __init__(self, path: Path) -> None:
        self.path = str(path)
        with _MATRIX_DISK_CACHE_LOCK:
            _MATRIX_DISK_CACHE_LEASES[self.path] = (
                _MATRIX_DISK_CACHE_LEASES.get(self.path, 0) + 1
            )

    def __del__(self) -> None:
        path = self.path
        should_delete = False
        with _MATRIX_DISK_CACHE_LOCK:
            remaining = _MATRIX_DISK_CACHE_LEASES.get(path, 0) - 1
            if remaining > 0:
                _MATRIX_DISK_CACHE_LEASES[path] = remaining
            else:
                _MATRIX_DISK_CACHE_LEASES.pop(path, None)
                should_delete = path in _MATRIX_DISK_CACHE_PENDING_DELETE
        if should_delete:
            _try_delete_matrix_cache_path(Path(path))


def _try_delete_matrix_cache_path(path: Path) -> bool:
    try:
        shutil.rmtree(path)
    except OSError as exc:
        logger.debug("matrix disk cache prune skipped %s: %s", path, exc)
        with _MATRIX_DISK_CACHE_LOCK:
            _MATRIX_DISK_CACHE_PENDING_DELETE.add(str(path))
        return False
    with _MATRIX_DISK_CACHE_LOCK:
        _MATRIX_DISK_CACHE_PENDING_DELETE.discard(str(path))
    return True


def _reset_pre_window_locks(
    arrays: Mapping[str, np.ndarray], prices: np.ndarray, labels: Sequence[str], symbols: list[str],
    instruments: pl.DataFrame | None, first: int, stop: int,
) -> None:
    """A wider mmap can only affect each symbol's first observation in the new history."""
    quotes = None
    if instruments is not None and "as_of" in instruments.columns:
        _, _, quotes = _instrument_axis_values(symbols, set(), instruments, time_count=0)
    pending = np.arange(prices.shape[1])
    for start in range(first, stop, 32):
        # Stop following a symbol after its first bar, even when it resumed
        # weeks later. Allocate only a small block of still-unseen prices.
        present = np.isfinite(prices[start:min(start + 32, stop), pending])
        seen = present.any(axis=0)
        cols = pending[seen]
        rows = start + present.argmax(axis=0)[seen]
        for side in ("limit_up", "limit_down"):
            locks = arrays[f"{side}_locked"]
            reset = locks[rows, cols] != 0
            if quotes is not None and reset.any():
                quoted = quotes[side][cols]
                dated = (quoted > 0) & (quoted < 10_000.0)
                for i in np.flatnonzero(reset & dated):
                    if quotes["as_of"][cols[i]] == date.fromisoformat(labels[rows[i]]).toordinal():
                        reset[i] = False
            locks[rows[reset], cols[reset]] = 0
        pending = pending[~seen]
        if not len(pending):
            break


def _load_market_data_matrix_cache(
    path: Path,
    *,
    cache_status: str,
    history_start: date | None = None,
    end: date | None = None,
    instruments: pl.DataFrame | None = None,
) -> MarketDataMatrix:
    manifest = json.loads((path / "manifest.json").read_text(encoding="utf-8"))
    if int(manifest["version"]) != _DIRECT_MATRIX_LOADER_VERSION:
        raise ValueError("matrix disk cache version mismatch")
    storage_path = path / str(manifest["storage"])
    labels = tuple(str(value) for value in manifest["timestamp_labels"])
    first = bisect_left(labels, history_start.isoformat()) if history_start else 0

    def load_array(spec: Mapping[str, Any], *, private: bool = False) -> np.ndarray:
        values = np.memmap(
            storage_path,
            dtype=np.dtype(str(spec["dtype"])),
            # Copy-on-write only dirties the corrected pages in this reader.
            mode="c" if private else "r",
            offset=int(spec["offset"]),
            shape=tuple(int(value) for value in spec["shape"]),
            order="C",
        )
        values.flags.writeable = private
        return values

    arrays = {
        name: load_array(spec, private=first > 0 and name in {"limit_up_locked", "limit_down_locked"})
        for name, spec in manifest["arrays"].items()
    }
    stored_fields = {name: load_array(spec) for name, spec in manifest["fields"].items()}
    shape = arrays["open"].shape
    if any(
        values.shape != shape
        for name, values in arrays.items()
        if name not in {"timestamps", "session_ids"}
    ):
        raise ValueError("matrix disk cache contains inconsistent array shapes")
    if any(
        values.shape not in {shape, (shape[1],)}
        for values in stored_fields.values()
    ):
        raise ValueError("matrix disk cache contains inconsistent field shapes")
    vector_field_names = frozenset(
        name
        for name, values in stored_fields.items()
        if values.shape == (shape[1],)
    )
    fields = {
        name: (
            values
            if values.shape == shape
            else np.broadcast_to(values.reshape(1, -1), shape)
        )
        for name, values in stored_fields.items()
    }
    if first:
        stop = bisect_right(labels, end.isoformat()) if end else len(labels)
        _reset_pre_window_locks(
            arrays, fields.get("raw_close", arrays["close"]), labels, manifest["symbols"], instruments, first, stop,
        )
    _make_read_only(*arrays.values(), *fields.values())
    os.utime(path, None)
    return MarketDataMatrix(
        timestamps=arrays["timestamps"],
        timestamp_labels=labels,
        session_ids=arrays["session_ids"],
        symbols=tuple(str(value) for value in manifest["symbols"]),
        names=tuple(str(value) for value in manifest["names"]),
        open=arrays["open"],
        high=arrays["high"],
        low=arrays["low"],
        close=arrays["close"],
        volume=arrays["volume"],
        tradable=arrays["tradable"],
        limit_up_locked=arrays["limit_up_locked"],
        limit_down_locked=arrays["limit_down_locked"],
        fields=MappingProxyType(fields),
        cache_status=cache_status,
        cache_path=str(path),
        cache_lease=_MatrixDiskCacheLease(path),
        vector_fields=vector_field_names,
        cache_timing_ms=MappingProxyType({
            str(name): float(value)
            for name, value in manifest.get("build_timing_ms", {}).items()
        }),
    )


def select_market_symbols(market: MarketDataMatrix, symbols: list[str]) -> MarketDataMatrix:
    """共享矩阵可能覆盖更大股票池，必须在策略排名之前投影到本次股票池。"""
    selected = set(symbols)
    ids = [i for i, symbol in enumerate(market.symbols) if symbol in selected]
    if not ids:
        raise ValueError("指定股票池内没有行情数据")
    if len(ids) == len(market.symbols):
        return market

    def take(values: np.ndarray) -> np.ndarray:
        result = np.take(values, ids, axis=-1)
        result.flags.writeable = False
        return result

    return replace(
        market, symbols=tuple(market.symbols[i] for i in ids), names=tuple(market.names[i] for i in ids),
        open=take(market.open), high=take(market.high), low=take(market.low), close=take(market.close),
        volume=take(market.volume), tradable=take(market.tradable), limit_up_locked=take(market.limit_up_locked),
        limit_down_locked=take(market.limit_down_locked), _valid_bars=None,
        cache_status="memory", cache_path=None, cache_lease=None,
        fields=MappingProxyType({name: take(values) for name, values in market.fields.items()}),
    )


def _slice_and_project_market_data_matrix(
    market: MarketDataMatrix,
    start: date,
    end: date,
    requested_fields: frozenset[str],
) -> MarketDataMatrix:
    labels = market.timestamp_labels
    start_label = start.isoformat()
    end_label = end.isoformat()
    start_id = bisect_left(labels, start_label)
    stop_id = bisect_right(labels, end_label)
    if start_id >= stop_id:
        raise ValueError("matrix parquet range contains no market data")
    sliced = slice_market_data_matrix(market, start_id, stop_id)
    missing = requested_fields - set(sliced.fields)
    if missing:
        raise ValueError(f"matrix disk cache missing requested fields: {sorted(missing)}")
    projected_values: dict[str, np.ndarray] = {}
    for name in sorted(requested_fields):
        values = sliced.fields[name]
        if name in sliced.vector_fields:
            values = _mask_vector_field_to_matrix(
                values,
                sliced.close,
                mask_is_bool=False,
            )
            values.flags.writeable = False
        projected_values[name] = values
    projected = MappingProxyType(projected_values)
    return MarketDataMatrix(
        timestamps=sliced.timestamps,
        timestamp_labels=sliced.timestamp_labels,
        session_ids=sliced.session_ids,
        symbols=sliced.symbols,
        names=sliced.names,
        open=sliced.open,
        high=sliced.high,
        low=sliced.low,
        close=sliced.close,
        volume=sliced.volume,
        tradable=sliced.tradable,
        limit_up_locked=sliced.limit_up_locked,
        limit_down_locked=sliced.limit_down_locked,
        fields=projected,
        cache_status=sliced.cache_status,
        cache_path=sliced.cache_path,
        cache_lease=sliced.cache_lease,
        vector_fields=frozenset(),
        cache_timing_ms=sliced.cache_timing_ms,
    )


def _prune_matrix_disk_cache(
    root: Path,
    *,
    keep: Path,
    max_bytes: int,
    current_source_generation: str | None = None,
) -> None:
    if max_bytes <= 0:
        raise ValueError("matrix disk cache max_bytes must be positive")
    with _MATRIX_DISK_CACHE_LOCK:
        pending = [Path(value) for value in _MATRIX_DISK_CACHE_PENDING_DELETE]
    for path in pending:
        with _MATRIX_DISK_CACHE_LOCK:
            leased = _MATRIX_DISK_CACHE_LEASES.get(str(path), 0) > 0
        if not leased:
            _try_delete_matrix_cache_path(path)

    entries: list[tuple[Path, int, int]] = []
    for path in root.glob("v*-*"):
        if not path.is_dir():
            continue
        try:
            size = sum(item.stat().st_size for item in path.rglob("*") if item.is_file())
            entries.append((path, size, path.stat().st_mtime_ns))
        except OSError:
            continue
    if current_source_generation is not None:
        try:
            keep_manifest = json.loads(
                (keep / "manifest.json").read_text(encoding="utf-8")
            )
            keep_parquet_root = keep_manifest.get("parquet_root")
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            keep_parquet_root = None
        for path, _size, _mtime in list(entries):
            if path == keep:
                continue
            try:
                manifest = json.loads(
                    (path / "manifest.json").read_text(encoding="utf-8")
                )
                same_universe = (
                    keep_parquet_root is not None
                    and manifest.get("parquet_root") == keep_parquet_root
                    and manifest.get("symbols_request") is None
                )
                old_generation = manifest.get("source_generation") != current_source_generation
            except (OSError, ValueError, TypeError, json.JSONDecodeError):
                same_universe = False
                old_generation = False
            if not (same_universe and old_generation):
                continue
            with _MATRIX_DISK_CACHE_LOCK:
                leased = _MATRIX_DISK_CACHE_LEASES.get(str(path), 0) > 0
                if leased:
                    _MATRIX_DISK_CACHE_PENDING_DELETE.add(str(path))
            if not leased:
                _try_delete_matrix_cache_path(path)
        entries = [entry for entry in entries if entry[0] == keep or entry[0].exists()]
    total = sum(size for _path, size, _mtime in entries)
    for path, size, _mtime in sorted(entries, key=lambda item: item[2]):
        if total <= max_bytes:
            break
        if path == keep:
            continue
        with _MATRIX_DISK_CACHE_LOCK:
            leased = _MATRIX_DISK_CACHE_LEASES.get(str(path), 0) > 0
            if leased:
                _MATRIX_DISK_CACHE_PENDING_DELETE.add(str(path))
        if leased:
            continue
        if _try_delete_matrix_cache_path(path):
            total -= size


def _matrix_axis_cache_path(
    cache_root: Path,
    parquet_root: Path,
    start: date,
    end: date,
    symbols: tuple[str, ...] | None,
    allow_quarantined: bool,
    current_hs300: bool = False,
) -> Path:
    payload = json.dumps(
        {
            "root": str(parquet_root.resolve()),
            "start": start.isoformat(),
            "end": end.isoformat(),
            "symbols": symbols,
            "allow_quarantined": allow_quarantined,
            "current_hs300": current_hs300,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    digest = hashlib.blake2b(payload.encode("utf-8"), digest_size=16).hexdigest()
    return cache_root / f".axes-v{_MATRIX_AXIS_INDEX_VERSION}-{digest}.json"


def _load_or_build_matrix_axes(
    dataset: pads.Dataset,
    parquet_root: Path,
    start: date,
    end: date,
    symbols: tuple[str, ...] | None,
    source_partitions: Mapping[str, str],
    filter_expr,
    *,
    batch_size: int,
    cache_root: Path,
    allow_quarantined: bool,
    current_hs300: bool = False,
    cancel_event: threading.Event | None = None,
) -> tuple[list[date], list[str]]:
    _raise_if_matrix_cancelled(cancel_event)
    path = _matrix_axis_cache_path(
        cache_root, parquet_root, start, end, symbols, allow_quarantined, current_hs300
    )
    previous: dict[str, Any] | None = None
    if path.exists():
        try:
            previous = json.loads(path.read_text(encoding="utf-8"))
            valid_policy = (
                int(previous.get("version", -1)) == _MATRIX_AXIS_INDEX_VERSION
                and bool(previous.get("allow_quarantined", False)) == allow_quarantined
                and bool(previous.get("current_hs300", False)) == current_hs300
            )
            if not valid_policy:
                previous = None
            elif previous.get("source_partitions") == dict(source_partitions):
                return (
                    [date.fromisoformat(value) for value in previous["dates"]],
                    [str(value) for value in previous["symbols"]],
                )
        except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
            previous = None

    if previous is not None:
        previous_partitions = previous.get("source_partitions", {})
        changed_labels = {
            value
            for value, fingerprint in source_partitions.items()
            if previous_partitions.get(value) != fingerprint
        }
        removed_labels = set(previous_partitions) - set(source_partitions)
        rewritten_labels = {
            value for value in changed_labels if value in previous_partitions
        }
        if removed_labels or rewritten_labels:
            actual_dates, actual_symbols = _collect_parquet_axes(
                dataset,
                filter_expr,
                batch_size=batch_size,
                cancel_event=cancel_event,
            )
            changed_labels = set()
            retained_dates = {value.isoformat() for value in actual_dates}
        else:
            retained_dates = {
                str(value)
                for value in previous.get("dates", [])
                if str(value) in source_partitions and str(value) not in changed_labels
            }
            actual_symbols = sorted({str(value) for value in previous.get("symbols", [])})
        if changed_labels:
            from app.services.memory_budget import is_low_memory_budget

            low_mem = is_low_memory_budget()
            changed_dates = [date.fromisoformat(value) for value in sorted(changed_labels)]
            changed_filter = filter_expr & pads.field("date").isin(changed_dates)
            scanner = dataset.scanner(
                columns=["date", "symbol"],
                filter=changed_filter,
                batch_size=min(int(batch_size), _LOW_MEMORY_ARROW_BATCH_SIZE) if low_mem else int(batch_size),
                use_threads=not low_mem,
            )
            symbols_set = set(actual_symbols)
            for batch in scanner.to_batches():
                _raise_if_matrix_cancelled(cancel_event)
                retained_dates.update(
                    value.isoformat()
                    for value in pc.unique(_batch_column(batch, "date")).to_pylist()
                )
                symbols_set.update(
                    str(value)
                    for value in pc.unique(_batch_column(batch, "symbol")).to_pylist()
                )
            actual_symbols = sorted(symbols_set)
        actual_dates = [date.fromisoformat(value) for value in sorted(retained_dates)]
    else:
        actual_dates, actual_symbols = _collect_parquet_axes(
            dataset,
            filter_expr,
            batch_size=batch_size,
            cancel_event=cancel_event,
        )

    _raise_if_matrix_cancelled(cancel_event)
    payload = {
        "version": _MATRIX_AXIS_INDEX_VERSION,
        "allow_quarantined": allow_quarantined,
        "current_hs300": current_hs300,
        "source_partitions": dict(source_partitions),
        "dates": [value.isoformat() for value in actual_dates],
        "symbols": list(actual_symbols),
    }
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    os.replace(temporary, path)
    return actual_dates, actual_symbols


def _collect_parquet_axes(
    dataset: pads.Dataset,
    filter_expr,
    *,
    batch_size: int,
    cancel_event: threading.Event | None = None,
) -> tuple[list[date], list[str]]:
    from app.services.memory_budget import is_low_memory_budget, trim_native_heap

    low_mem = is_low_memory_budget()
    eff_batch_size = min(int(batch_size), _LOW_MEMORY_ARROW_BATCH_SIZE) if low_mem else int(batch_size)
    group_limit = 2 if low_mem else 8
    dates: set[date] = set()
    symbols: set[str] = set()
    scanner = dataset.scanner(
        columns=["date", "symbol"],
        filter=filter_expr,
        batch_size=eff_batch_size,
        use_threads=not low_mem,
    )
    read_s = 0.0
    unique_s = 0.0
    group: list[pa.RecordBatch] = []
    batches = scanner.to_batches()
    while True:
        step = time.perf_counter()
        try:
            batch = next(batches)
        except StopIteration:
            read_s += time.perf_counter() - step
            break
        read_s += time.perf_counter() - step
        _raise_if_matrix_cancelled(cancel_event)
        group.append(batch)
        if len(group) < group_limit:
            continue
        step = time.perf_counter()
        table = pa.Table.from_batches(group)
        dates.update(pc.unique(table["date"]).to_pylist())
        symbols.update(str(value) for value in pc.unique(table["symbol"]).to_pylist())
        unique_s += time.perf_counter() - step
        del table
        group.clear()
    if group:
        _raise_if_matrix_cancelled(cancel_event)
        step = time.perf_counter()
        table = pa.Table.from_batches(group)
        dates.update(pc.unique(table["date"]).to_pylist())
        symbols.update(str(value) for value in pc.unique(table["symbol"]).to_pylist())
        unique_s += time.perf_counter() - step
        del table
        group.clear()
    del batches, scanner
    if low_mem:
        trim_native_heap()
    logger.info("matrix axes scan read_ms=%.1f unique_ms=%.1f", read_s * 1000, unique_s * 1000)
    return sorted(dates), sorted(symbols)


def _arrow_axis_ids(values: pa.Array, mapping: Mapping[Any, int]) -> np.ndarray:
    encoded = pc.dictionary_encode(values)
    dictionary_ids = np.asarray(
        [mapping[value] for value in encoded.dictionary.to_pylist()],
        dtype=np.int32,
    )
    indices = encoded.indices.to_numpy(zero_copy_only=False)
    return dictionary_ids[np.asarray(indices, dtype=np.int32)]


def _batch_column(batch: pa.RecordBatch, name: str) -> pa.Array:
    return batch.column(batch.schema.get_field_index(name))


def _arrow_float_values(values: pa.Array, *, null_fill: float) -> np.ndarray:
    casted = pc.cast(values, pa.float32(), safe=False)
    if casted.null_count:
        casted = pc.fill_null(casted, pa.scalar(null_fill, type=pa.float32()))
    result = np.array(
        casted.to_numpy(zero_copy_only=False),
        dtype=np.float32,
        copy=True,
    )
    replacement = np.float32(null_fill)
    result[~np.isfinite(result)] = replacement
    return result


def _arrow_numeric(value_type: pa.DataType) -> bool:
    return bool(
        pa.types.is_integer(value_type)
        or pa.types.is_floating(value_type)
        or pa.types.is_decimal(value_type)
    )


def _instrument_axis_values(
    symbols: list[str],
    wanted_fields: set[str],
    instruments: pl.DataFrame | None,
    *,
    time_count: int,
) -> tuple[list[str], dict[str, np.ndarray], dict[str, np.ndarray]]:
    names = [""] * len(symbols)
    fields: dict[str, np.ndarray] = {}
    limits = {
        "limit_up": np.full(len(symbols), np.nan, dtype=np.float32),
        "limit_down": np.full(len(symbols), np.nan, dtype=np.float32),
        "as_of": np.zeros(len(symbols), dtype=np.int32),
        "listing_date": np.zeros(len(symbols), dtype=np.int32),
        "no_limit_until": np.zeros(len(symbols), dtype=np.int32),
    }
    if instruments is None or instruments.is_empty() or "symbol" not in instruments.columns:
        return names, fields, limits

    by_symbol = {
        str(row["symbol"]): row
        for row in instruments.unique(subset=["symbol"]).iter_rows(named=True)
    }
    numeric_fields = [
        name
        for name in sorted(wanted_fields)
        if name in instruments.columns and instruments[name].dtype.is_numeric()
    ]
    vectors = {
        name: np.full(len(symbols), np.nan, dtype=np.float32)
        for name in numeric_fields
    }
    for asset_id, symbol in enumerate(symbols):
        row = by_symbol.get(symbol)
        if row is None:
            continue
        names[asset_id] = str(row.get("name") or "")
        for name, target in vectors.items():
            value = row.get(name)
            if value is not None:
                target[asset_id] = np.float32(value)
        listing = parse_listing_date(row.get("listing_date"))
        if listing is not None:
            limits["listing_date"][asset_id] = listing.toordinal()
            limits["no_limit_until"][asset_id] = row["_no_limit_until"]
        quoted_date = parse_listing_date(row.get("as_of"))
        if quoted_date is not None:
            limits["as_of"][asset_id] = quoted_date.toordinal()
            for name in ("limit_up", "limit_down"):
                value = row.get(name)
                if value is not None:
                    limits[name][asset_id] = np.float32(value)

    shape = (1, len(symbols))
    fields.update({
        name: np.broadcast_to(values.reshape(shape), (time_count, len(symbols)))
        for name, values in vectors.items()
    })
    return names, fields, limits


def _limit_lock_matrices(
    close: np.ndarray,
    raw_close: np.ndarray,
    seen: np.ndarray,
    trading_dates: Sequence[date],
    symbols: list[str],
    names: list[str],
    latest_limits: Mapping[str, np.ndarray],
    *,
    out_up: np.ndarray | None = None,
    out_down: np.ndarray | None = None,
    out_limit_pct: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    shape = close.shape
    up_locked = out_up if out_up is not None else np.zeros(shape, dtype=np.uint8)
    down_locked = out_down if out_down is not None else np.zeros(shape, dtype=np.uint8)
    if up_locked.shape != shape or down_locked.shape != shape:
        raise ValueError("limit lock output shape mismatch")
    if len(trading_dates) != shape[0]:
        raise ValueError("price-limit date axis mismatch")
    up_locked.fill(0)
    down_locked.fill(0)
    legacy_pct, current_pct = numpy_limit_pct_vectors(symbols, names)
    pre_gem_pct = numpy_gem_pre_registration_vector(symbols, legacy_pct, names)

    etf_bands = list(numpy_etf_bands(symbols))
    scales = np.array([1000.0 if is_etf_symbol(s) else 100.0 for s in symbols])
    tolerance = 0.5 / scales
    previous_close = np.full(shape[1], np.nan, dtype=np.float64)
    previous_raw = np.full(shape[1], np.nan, dtype=np.float64)
    previous_adjustment = np.full(shape[1], np.nan, dtype=np.float64)
    quoted_dates = latest_limits["as_of"]
    quoted_days = set(quoted_dates.tolist())
    latest_up = latest_limits["limit_up"]
    latest_down = latest_limits["limit_down"]
    no_limit_until = latest_limits.get("no_limit_until")
    last_window = no_limit_until.max(initial=0) if no_limit_until is not None else 0
    for time_id, trading_date in enumerate(trading_dates):
        limit_pct = numpy_limit_pct_for_date(
            trading_date, pre_gem_pct, legacy_pct, current_pct,
        )
        if etf_bands:
            limit_pct = limit_pct.copy()
            for band, indices, starts in etf_bands:
                if band.start <= trading_date <= band.end:
                    limit_pct[indices[starts <= trading_date.toordinal()]] = band.value
        present = seen[time_id]
        current_close = close[time_id].astype(np.float64, copy=False)
        current_raw = raw_close[time_id].astype(np.float64, copy=False)
        current_adjustment = np.full(shape[1], np.nan, dtype=np.float64)
        np.divide(
            current_close,
            current_raw,
            out=current_adjustment,
            where=np.isfinite(current_raw) & (current_raw != 0),
        )
        adjustment_changed = (
            np.isfinite(current_adjustment)
            & np.isfinite(previous_adjustment)
            & (np.abs(current_adjustment - previous_adjustment) > 1e-6)
        )
        # 除权日交易所参考价 = 前复权昨收还原到当日口径 (prev_qfq / 当日复权比例)。
        # prev_qfq = raw_prev / F(prev) × F(today) ⇒ 商 = raw_prev × F(today)/F(prev)
        # = raw_prev / ex_factor, 即除权参考价。直接拿 prev_qfq 当参考价会把限价
        # 压低 F(prev)/F(today) 倍 — 窗口后还有更晚除权事件时, 除权日被误标
        # 涨停锁死、真封死跌停漏检。
        safe_adjustment = np.where(
            np.isfinite(current_adjustment) & (current_adjustment > 0),
            current_adjustment,
            1.0,
        )
        reference = np.where(adjustment_changed, previous_close / safe_adjustment, previous_raw)
        valid = present & np.isfinite(current_raw) & (current_raw > 0)
        has_reference = np.isfinite(reference) & (reference > 0)
        ordinal = trading_date.toordinal()
        if ordinal in quoted_days:
            matches = quoted_dates == ordinal
            no_limit = matches & np.isfinite(latest_up) & (latest_up >= 10_000.0)
            use_up = matches & (latest_up > 0) & (latest_up < 10_000.0)
            use_down = matches & (latest_down > 0) & (latest_down < 10_000.0)
            valid &= ~no_limit
            if out_limit_pct is not None:
                out_limit_pct[time_id, no_limit] = np.nan
        if no_limit_until is not None and ordinal <= last_window:
            initial = (latest_limits["listing_date"] <= ordinal) & (ordinal <= no_limit_until)
            if ordinal in quoted_days:
                initial &= ~(use_up | use_down)
            valid &= ~initial
            if out_limit_pct is not None:
                out_limit_pct[time_id, initial] = np.nan
        # A dated exchange price needs no inferred prior close. Leave the
        # unquoted side unavailable if there is no reference in this snapshot.
        valid &= (has_reference | use_up | use_down) if ordinal in quoted_days else has_reference
        if valid.any():
            if ordinal in quoted_days:
                reference = np.where(has_reference, reference, np.nan)
            up_price = numpy_limit_price(reference, limit_pct, up=True, scale=scales)
            down_price = numpy_limit_price(reference, limit_pct, up=False, scale=scales)
            if ordinal in quoted_days:
                up_price = np.where(use_up, latest_up, up_price)
                down_price = np.where(use_down, latest_down, down_price)
            up_locked[time_id, valid] = (
                current_raw[valid] >= up_price[valid] - tolerance[valid]
            ).astype(np.uint8)
            down_locked[time_id, valid] = (
                current_raw[valid] <= down_price[valid] + tolerance[valid]
            ).astype(np.uint8)

        previous_close[present] = current_close[present]
        previous_raw[present] = current_raw[present]
        previous_adjustment[present] = current_adjustment[present]
    return up_locked, down_locked


def build_market_matrix_from_signals(
    market: MarketDataMatrix,
    signals: SignalMatrix,
    *,
    entry_delay_bars: int = 0,
    exit_delay_bars: int = 0,
    reference_price: np.ndarray | None = None,
    minute_exit_trigger: bool = False,
    entry_price_override: np.ndarray | None = None,
) -> MarketMatrix:
    """Combine signals; entry delays use asset bars, exit delays use the global axis."""
    if entry_delay_bars not in (0, 1) or exit_delay_bars not in (0, 1):
        raise ValueError("phase-two MarketMatrix supports only zero or one bar delay")
    validate_signal_matrix(signals, market.shape)
    if entry_price_override is not None and entry_price_override.shape != market.shape:
        raise ValueError("entry_price_override shape does not match MarketDataMatrix")

    present = _present_matrix(market.open, market.high, market.low, market.close, market.volume)
    entry, entry_signal_time, entry_signal_code = _delay_signal_matrix(
        signals.entry,
        signals.entry_signal_code,
        present,
        entry_delay_bars,
    )
    exit_, exit_signal_time, exit_signal_code = _delay_signal_matrix(
        signals.exit,
        signals.exit_signal_code,
        present,
        exit_delay_bars,
        global_delay=True,
    )

    if reference_price is not None:
        if reference_price.shape != market.shape:
            raise ValueError("reference_price shape does not match MarketDataMatrix")
        resolved_reference_price = np.array(reference_price, dtype=np.float32, copy=True)
    else:
        # polars_expr / 长表路径不传 reference_price, 回退用 panel 均线。
        # enriched maN 含当根收盘; 盘中成交不可能知道当日收盘, 代数剔除
        # 与 build_minute_entry_reference / 卖出侧同一纪律 (#388 只修了
        # matrix_native 显式传入的那条路径)。
        resolved_reference_price = np.full(market.shape, np.nan, dtype=np.float32)
        with np.errstate(divide="ignore", invalid="ignore"):
            for window, column in ((5, "ma5"), (10, "ma10"), (20, "ma20")):
                values = market.fields.get(column)
                if values is None:
                    continue
                stripped = (float(window) * values - market.close) / float(window - 1)
                use = (
                    ~np.isfinite(resolved_reference_price)
                    & np.isfinite(stripped)
                    & (stripped > 0)
                )
                resolved_reference_price[use] = stripped[use].astype(np.float32, copy=False)

    if minute_exit_trigger:
        trigger_reference = build_minute_exit_reference(
            market.close,
            market.fields,
            signals.exit_signal_code,
            signals.exit_signal_ids,
        )
        trigger_mask = signals.exit != 0
        resolved_reference_price[trigger_mask] = trigger_reference[trigger_mask]

    _make_read_only(
        entry,
        exit_,
        resolved_reference_price,
        entry_signal_time,
        exit_signal_time,
        entry_signal_code,
        exit_signal_code,
    )

    return MarketMatrix(
        timestamps=market.timestamps,
        timestamp_labels=market.timestamp_labels,
        session_ids=market.session_ids,
        symbols=market.symbols,
        names=market.names,
        open=market.open,
        high=market.high,
        low=market.low,
        close=market.close,
        volume=market.volume,
        score=signals.score,
        entry=entry,
        exit=exit_,
        tradable=market.tradable,
        limit_up_locked=market.limit_up_locked,
        limit_down_locked=market.limit_down_locked,
        reference_price=resolved_reference_price,
        entry_signal_time=entry_signal_time,
        exit_signal_time=exit_signal_time,
        entry_signal_code=entry_signal_code,
        exit_signal_code=exit_signal_code,
        entry_signal_ids=signals.entry_signal_ids,
        exit_signal_ids=signals.exit_signal_ids,
        unexecuted_exit_intents=tuple(
            (int(asset), market.shape[0] - 1, int(signals.exit_signal_code[-1, asset]))
            for asset in np.flatnonzero(signals.exit[-1])
        ) if exit_delay_bars and market.shape[0] else (),
        price_scale=market.fields.get(REPLAY_SCALE, market.fields.get(LEGACY_PRICE_SCALE)),
        entry_price=(
            np.array(entry_price_override, dtype=np.float32, copy=True)
            if entry_price_override is not None
            else None
        ),
    )


def build_market_matrix(
    panel: pl.DataFrame,
    entries: pl.Series | None,
    exits: pl.Series | None,
    *,
    entry_delay_bars: int = 0,
    exit_delay_bars: int = 0,
    entry_signal_ids: list[str] | None = None,
    exit_signal_ids: list[str] | None = None,
    minute_exit_trigger: bool = False,
) -> MarketMatrix:
    """Backward-compatible long-panel boundary used by legacy/Polars strategies."""
    if panel.is_empty():
        raise ValueError("cannot build MarketMatrix from an empty panel")
    encoding = encode_panel_matrix(
        panel,
        entry_signal_ids=entry_signal_ids,
        exit_signal_ids=exit_signal_ids,
    )
    score = (
        panel.get_column("score")
        if "score" in panel.columns and panel["score"].dtype.is_numeric()
        else None
    )
    return build_market_matrix_from_encoding(
        encoding,
        score=score,
        entries=entries,
        exits=exits,
        entry_delay_bars=entry_delay_bars,
        exit_delay_bars=exit_delay_bars,
        minute_exit_trigger=minute_exit_trigger,
    )


def encode_panel_matrix(
    panel: pl.DataFrame,
    *,
    entry_signal_ids: list[str] | None = None,
    exit_signal_ids: list[str] | None = None,
) -> PanelMatrixEncoding:
    """编码面板的参数无关半边: 行情矩阵 + 轴 id + 信号码矩阵。

    score/entry/exit 掩码随参数组变化, 不在编码内 — 见
    build_market_matrix_from_encoding。"""
    market = build_market_data_matrix(
        panel, field_columns={"ma5", "ma10", "ma20", LEGACY_PRICE_SCALE},
    )
    _, _, _, time_id, asset_id = _encode_axes(panel)
    shape = market.shape
    entry_codes, normalized_entry_ids = _signal_code_matrix(
        panel, entry_signal_ids, shape, time_id, asset_id,
    )
    exit_codes, normalized_exit_ids = _signal_code_matrix(
        panel, exit_signal_ids, shape, time_id, asset_id,
    )
    return PanelMatrixEncoding(
        market=market,
        time_id=time_id,
        asset_id=asset_id,
        panel_rows=len(panel),
        entry_signal_code=entry_codes,
        entry_signal_ids=normalized_entry_ids,
        exit_signal_code=exit_codes,
        exit_signal_ids=normalized_exit_ids,
        sim_columns=tuple(panel.columns),
    )


def build_market_matrix_from_encoding(
    encoding: PanelMatrixEncoding,
    *,
    score: pl.Series | None,
    entries: pl.Series | None,
    exits: pl.Series | None,
    entry_delay_bars: int = 0,
    exit_delay_bars: int = 0,
    minute_exit_trigger: bool = False,
) -> MarketMatrix:
    """共享编码 + 参数相关的 score/entry/exit → MarketMatrix (优化器试算路径)。

    散布与合成和 build_market_matrix 走同一套件 (_scatter_bool_series /
    make_signal_matrix / build_market_matrix_from_signals), score 的
    非有限值→nan 语义与 _float_matrix 一致。"""
    shape = encoding.shape
    raw_entry = _scatter_bool_series(
        entries, encoding.panel_rows, shape, encoding.time_id, encoding.asset_id,
    )
    raw_exit = _scatter_bool_series(
        exits, encoding.panel_rows, shape, encoding.time_id, encoding.asset_id,
    )
    score_matrix = None
    if score is not None and len(score) == encoding.panel_rows:
        score_matrix = np.full(shape, np.nan, dtype=np.float32)
        values = np.array(
            score.cast(pl.Float32, strict=False).to_numpy(),
            dtype=np.float32,
            copy=True,
        )
        values[~np.isfinite(values)] = np.nan
        score_matrix[encoding.time_id, encoding.asset_id] = values
    signals = make_signal_matrix(
        shape,
        entry=raw_entry,
        exit=raw_exit,
        score=np.nan_to_num(score_matrix, nan=0.0) if score_matrix is not None else None,
        entry_signal_code=encoding.entry_signal_code,
        exit_signal_code=encoding.exit_signal_code,
        entry_signal_ids=encoding.entry_signal_ids,
        exit_signal_ids=encoding.exit_signal_ids,
    )
    return build_market_matrix_from_signals(
        encoding.market,
        signals,
        entry_delay_bars=entry_delay_bars,
        exit_delay_bars=exit_delay_bars,
        minute_exit_trigger=minute_exit_trigger,
    )


class RealtimeMarketDataMatrix:
    """Mutable staging buffer for one live asset universe.

    Historical rows are built once. Repeated snapshots for the current bar only
    overwrite the last row; a later timestamp appends one row. Strategies only
    receive read-only views through :meth:`snapshot`.
    """

    def __init__(
        self,
        panel: pl.DataFrame,
        *,
        field_columns: set[str] | frozenset[str],
        build_count: int = 1,
    ) -> None:
        self.field_columns = frozenset(field_columns)
        self.market = _writable_market_copy(
            build_market_data_matrix(panel, field_columns=self.field_columns)
        )
        self.generation = 1
        self.build_count = int(build_count)
        self.update_count = 0

    @staticmethod
    def with_live_price(panel: pl.DataFrame, fields: set[str] | frozenset[str]) -> pl.DataFrame:
        """实时快照的 close 为成交原价，历史行情不能据此推断原价。"""
        if "raw_close" in fields and "raw_close" not in panel.columns and "close" in panel.columns:
            return panel.with_columns(pl.col("close").alias("raw_close"))
        return panel

    def update(self, latest_panel: pl.DataFrame) -> None:
        if latest_panel.is_empty():
            raise ValueError("cannot update live matrix from an empty panel")
        timestamp_col = "datetime" if "datetime" in latest_panel.columns else "date"
        if timestamp_col not in latest_panel.columns:
            raise ValueError("live matrix update requires date or datetime")
        if latest_panel[timestamp_col].n_unique() != 1:
            raise ValueError("live matrix update must contain exactly one timestamp")

        latest = build_market_data_matrix(
            self.with_live_price(latest_panel, self.field_columns),
            field_columns=self.field_columns,
        )
        target_ids = _live_target_asset_ids(self.market.symbols, latest.symbols)
        latest_timestamp = int(latest.timestamps[0])
        current_timestamp = int(self.market.timestamps[-1])
        if latest_timestamp < current_timestamp:
            raise ValueError("live matrix update timestamp is older than current snapshot")

        if latest_timestamp == current_timestamp:
            _overwrite_latest_market_row(self.market, latest, target_ids)
        else:
            self.market = _append_market_row(self.market, latest, target_ids)
        self.generation += 1
        self.update_count += 1

    def snapshot(self) -> MarketDataMatrix:
        return _readonly_market_view(self.market)


def _live_target_asset_ids(
    symbols: tuple[str, ...],
    latest_symbols: tuple[str, ...],
) -> np.ndarray:
    symbol_array = np.asarray(symbols)
    latest_array = np.asarray(latest_symbols)
    target_ids = np.searchsorted(symbol_array, latest_array)
    valid = target_ids < len(symbol_array)
    if not valid.all() or not np.array_equal(symbol_array[target_ids], latest_array):
        raise ValueError("live matrix symbol axis changed; rebuild required")
    return target_ids.astype(np.int32, copy=False)


def _market_array_fields() -> tuple[str, ...]:
    return (
        "open",
        "high",
        "low",
        "close",
        "volume",
        "tradable",
        "limit_up_locked",
        "limit_down_locked",
    )


def _writable_market_copy(market: MarketDataMatrix) -> MarketDataMatrix:
    fields = {name: np.array(values, copy=True) for name, values in market.fields.items()}
    return MarketDataMatrix(
        timestamps=np.array(market.timestamps, copy=True),
        timestamp_labels=market.timestamp_labels,
        session_ids=np.array(market.session_ids, copy=True),
        symbols=market.symbols,
        names=market.names,
        open=np.array(market.open, copy=True),
        high=np.array(market.high, copy=True),
        low=np.array(market.low, copy=True),
        close=np.array(market.close, copy=True),
        volume=np.array(market.volume, copy=True),
        tradable=np.array(market.tradable, copy=True),
        limit_up_locked=np.array(market.limit_up_locked, copy=True),
        limit_down_locked=np.array(market.limit_down_locked, copy=True),
        fields=MappingProxyType(fields),
    )


def _readonly_view(values: np.ndarray) -> np.ndarray:
    view = values.view()
    view.flags.writeable = False
    return view


def _readonly_market_view(market: MarketDataMatrix) -> MarketDataMatrix:
    fields = {name: _readonly_view(values) for name, values in market.fields.items()}
    return MarketDataMatrix(
        timestamps=_readonly_view(market.timestamps),
        timestamp_labels=market.timestamp_labels,
        session_ids=_readonly_view(market.session_ids),
        symbols=market.symbols,
        names=market.names,
        open=_readonly_view(market.open),
        high=_readonly_view(market.high),
        low=_readonly_view(market.low),
        close=_readonly_view(market.close),
        volume=_readonly_view(market.volume),
        tradable=_readonly_view(market.tradable),
        limit_up_locked=_readonly_view(market.limit_up_locked),
        limit_down_locked=_readonly_view(market.limit_down_locked),
        fields=MappingProxyType(fields),
    )


def _overwrite_latest_market_row(
    market: MarketDataMatrix,
    latest: MarketDataMatrix,
    target_ids: np.ndarray,
) -> None:
    # 同一根行情原地更新，写入任何数组前先校验所有字段。
    for name in market.fields:
        if name not in latest.fields:
            raise ValueError(f"live matrix update missing field: {name}")
    for name in _market_array_fields():
        getattr(market, name)[-1, target_ids] = getattr(latest, name)[0]
    for name, values in market.fields.items():
        values[-1, target_ids] = latest.fields[name][0]
    object.__setattr__(market, "_valid_bars", None)


def _append_market_row(
    market: MarketDataMatrix,
    latest: MarketDataMatrix,
    target_ids: np.ndarray,
) -> MarketDataMatrix:
    asset_count = len(market.symbols)

    def aligned(values: np.ndarray, fill: float | int) -> np.ndarray:
        row = np.full(asset_count, fill, dtype=values.dtype)
        row[target_ids] = values[0]
        return row

    arrays: dict[str, np.ndarray] = {}
    for name in _market_array_fields():
        source = getattr(latest, name)
        fill = np.nan if np.issubdtype(source.dtype, np.floating) else 0
        arrays[name] = np.concatenate(
            [getattr(market, name), aligned(source, fill)[None, :]],
            axis=0,
        )

    fields: dict[str, np.ndarray] = {}
    for name, old_values in market.fields.items():
        latest_values = latest.fields.get(name)
        if latest_values is None:
            raise ValueError(f"live matrix update missing field: {name}")
        fields[name] = np.concatenate(
            [old_values, aligned(latest_values, np.nan)[None, :]],
            axis=0,
        )

    latest_label = latest.timestamp_labels[0]
    same_session = latest_label[:10] == market.timestamp_labels[-1][:10]
    next_session = int(market.session_ids[-1]) if same_session else int(market.session_ids[-1]) + 1
    return MarketDataMatrix(
        timestamps=np.concatenate([market.timestamps, latest.timestamps[:1]]),
        timestamp_labels=(*market.timestamp_labels, latest_label),
        session_ids=np.concatenate([
            market.session_ids,
            np.array([next_session], dtype=np.int32),
        ]),
        symbols=market.symbols,
        names=market.names,
        fields=MappingProxyType(fields),
        **arrays,
    )


def _encode_axes(
    panel: pl.DataFrame,
) -> tuple[str, pl.Series, np.ndarray, np.ndarray, np.ndarray]:
    timestamp_col = "datetime" if "datetime" in panel.columns else "date"
    required = {timestamp_col, "symbol", "open", "high", "low", "close"}
    missing = required - set(panel.columns)
    if missing:
        raise ValueError(f"MarketDataMatrix missing columns: {sorted(missing)}")

    timestamp_series = panel[timestamp_col]
    unique_timestamps = timestamp_series.unique().sort()
    symbol_series = panel["symbol"].cast(pl.Utf8)
    unique_symbols = symbol_series.unique().sort()
    row_timestamps = timestamp_series.to_numpy()
    timestamp_values = unique_timestamps.to_numpy()
    row_symbols = symbol_series.to_numpy()
    symbol_values = unique_symbols.to_numpy()
    time_id = np.searchsorted(timestamp_values, row_timestamps).astype(np.int32)
    asset_id = np.searchsorted(symbol_values, row_symbols).astype(np.int32)
    keys = time_id.astype(np.int64) * len(symbol_values) + asset_id
    if np.unique(keys).size != len(panel):
        raise ValueError("MarketDataMatrix requires unique timestamp/symbol rows")
    return timestamp_col, unique_timestamps, symbol_values, time_id, asset_id


def _float_matrix(
    panel: pl.DataFrame,
    column: str,
    shape: tuple[int, int],
    time_id: np.ndarray,
    asset_id: np.ndarray,
    default: float = np.nan,
    null_fill: float | None = None,
) -> np.ndarray:
    out = np.full(shape, default, dtype=np.float32)
    if column not in panel.columns:
        return out
    values = np.array(
        panel[column].cast(pl.Float32, strict=False).to_numpy(),
        dtype=np.float32,
        copy=True,
    )
    values[~np.isfinite(values)] = np.nan if null_fill is None else null_fill
    out[time_id, asset_id] = values
    return out


def _timestamp_int64(series: pl.Series) -> np.ndarray:
    if series.dtype == pl.Date:
        return series.cast(pl.Datetime("ms")).cast(pl.Int64).to_numpy()
    if isinstance(series.dtype, pl.Datetime):
        return series.cast(pl.Datetime("ms")).cast(pl.Int64).to_numpy()
    return series.cast(pl.Int64, strict=False).to_numpy()


def _bool_matrix(
    panel: pl.DataFrame,
    column: str,
    shape: tuple[int, int],
    time_id: np.ndarray,
    asset_id: np.ndarray,
) -> np.ndarray:
    out = np.zeros(shape, dtype=np.uint8)
    if column in panel.columns:
        out[time_id, asset_id] = panel[column].fill_null(False).cast(pl.UInt8).to_numpy()
    return out


def _tradable_matrix(
    open_: np.ndarray,
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    volume: np.ndarray,
) -> np.ndarray:
    shape = open_.shape
    out = np.empty(shape, dtype=np.uint8)
    if shape[0] == 0 or shape[1] == 0:
        return out
    rows_per_chunk = max(1, (32 * 1024 * 1024) // max(1, shape[1] * 4))
    for start in range(0, shape[0], rows_per_chunk):
        stop = min(shape[0], start + rows_per_chunk)
        o_c = open_[start:stop]
        h_c = high[start:stop]
        l_c = low[start:stop]
        c_c = close[start:stop]
        v_c = volume[start:stop]
        present = _present_matrix(o_c, h_c, l_c, c_c, v_c)
        valid_ohlc = present & ((o_c > 0) | (h_c > 0) | (l_c > 0) | (c_c > 0))
        out[start:stop] = valid_ohlc & np.isfinite(v_c) & (v_c > 0)
    return out


def _present_matrix(
    open_: np.ndarray,
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    volume: np.ndarray,
) -> np.ndarray:
    del volume
    return (
        np.isfinite(open_)
        | np.isfinite(high)
        | np.isfinite(low)
        | np.isfinite(close)
    )


def _normalize_signal(signal: str) -> str:
    return signal if signal.startswith(("signal_", "csg_")) else f"signal_{signal}"


def _signal_code_matrix(
    panel: pl.DataFrame,
    signal_ids: list[str] | None,
    shape: tuple[int, int],
    time_id: np.ndarray,
    asset_id: np.ndarray,
) -> tuple[np.ndarray, tuple[str, ...]]:
    normalized = tuple(_normalize_signal(signal) for signal in (signal_ids or []))
    row_codes = np.full(len(panel), -1, dtype=np.int16)
    for code, column in enumerate(normalized):
        if column not in panel.columns:
            continue
        mask = panel[column].fill_null(False).cast(pl.Boolean).to_numpy()
        row_codes[(row_codes < 0) & mask] = code
    codes = np.full(shape, -1, dtype=np.int16)
    codes[time_id, asset_id] = row_codes
    return codes, normalized


def _scatter_bool_series(
    series: pl.Series | None,
    length: int,
    shape: tuple[int, int],
    time_id: np.ndarray,
    asset_id: np.ndarray,
) -> np.ndarray:
    out = np.zeros(shape, dtype=np.uint8)
    if series is None or len(series) != length:
        return out
    out[time_id, asset_id] = series.fill_null(False).cast(pl.UInt8).to_numpy()
    return out


def _delay_signal_matrix(
    raw: np.ndarray,
    codes: np.ndarray,
    present: np.ndarray,
    delay_bars: int,
    *,
    global_delay: bool = False,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    shape = raw.shape
    output = np.zeros(shape, dtype=np.uint8)
    signal_time = np.full(shape, -1, dtype=np.int32)
    signal_code = np.full(shape, -1, dtype=np.int16)
    if global_delay:
        # An exit intent survives missing quotes; the matcher defers its fill.
        source_count = shape[0] - delay_bars
        sources, assets = np.nonzero(raw[:source_count])
        targets = sources + delay_bars
        output[targets, assets] = 1
        signal_time[targets, assets] = sources
        signal_code[targets, assets] = codes[sources, assets]
        return output, signal_time, signal_code
    for asset_id in range(shape[1]):
        rows = np.flatnonzero(present[:, asset_id])
        if len(rows) <= delay_bars:
            continue
        source_rows = rows[: len(rows) - delay_bars] if delay_bars else rows
        target_rows = rows[delay_bars:] if delay_bars else rows
        active = raw[source_rows, asset_id] != 0
        if not active.any():
            continue
        sources = source_rows[active]
        targets = target_rows[active]
        output[targets, asset_id] = 1
        signal_time[targets, asset_id] = sources.astype(np.int32)
        signal_code[targets, asset_id] = codes[sources, asset_id]
    return output, signal_time, signal_code


def _coerce_array(
    value: np.ndarray | None,
    shape: tuple[int, int],
    dtype: np.dtype | type,
    fill: int | float,
) -> np.ndarray:
    if value is None:
        return np.full(shape, fill, dtype=dtype)
    array = np.asarray(value, dtype=dtype)
    if array.shape != shape:
        raise ValueError(f"matrix shape {array.shape} does not match expected {shape}")
    return np.array(array, dtype=dtype, copy=True)


def _make_read_only(*arrays: np.ndarray) -> None:
    for array in arrays:
        array.flags.writeable = False


# ============================================================================
# Matrix-native strategy protocol and framework-owned pipeline
# ============================================================================


@runtime_checkable
class MatrixStrategy(Protocol):
    def required_fields(self) -> frozenset[str]: ...

    def required_warmup_bars(self, params: dict) -> int: ...

    def compute_signals(
        self,
        market: MarketDataMatrix,
        params: dict,
    ) -> SignalMatrix: ...


@dataclass(frozen=True)
class MatrixPipelineConfig:
    basic_filter: dict
    scoring: dict[str, float]
    order_by: str | None
    descending: bool
    scoring_directions: dict[str, str] = field(default_factory=dict)
    asset_mask: np.ndarray | None = None
    neutralize: Mapping[str, Any] | None = None
    industry_by_symbol: Mapping[str, str] | None = None
    max_industry_positions: int = 0
    protect_strategy_cache: bool = False


class MatrixStrategyPipeline:
    """Apply framework-owned filtering and scoring to a matrix strategy output."""

    def run(
        self,
        strategy: MatrixStrategy,
        market: MarketDataMatrix,
        params: dict,
        config: MatrixPipelineConfig,
        timing_ms: dict[str, float] | None = None,
    ) -> SignalMatrix:
        with _activate_valid_bar_index(market.valid_bars):
            return self._run_with_valid_bars(
                strategy,
                market,
                params,
                config,
                timing_ms,
            )

    def _run_with_valid_bars(
        self,
        strategy: MatrixStrategy,
        market: MarketDataMatrix,
        params: dict,
        config: MatrixPipelineConfig,
        timing_ms: dict[str, float] | None,
    ) -> SignalMatrix:
        strategy_started = time.perf_counter()
        dynamic = REPLAY_SCALE in market.fields
        signals = (current_replay().dynamic_signals(strategy, market, params)
                   if dynamic else strategy.compute_signals(market, params))
        validate_signal_matrix(signals, market.shape)
        if timing_ms is not None:
            timing_ms["strategy_signals"] = round(
                (time.perf_counter() - strategy_started) * 1000,
                1,
            )

        filter_started = time.perf_counter()
        cache = active_matrix_compute_cache()
        protect_cache = (
            cache is not None
            and config.protect_strategy_cache
            and not cache.has_cached_operation("basic_filter_mask")
            and cache.current_bytes + _estimate_pipeline_cache_bytes(market, config)
            > cache.max_bytes
        )
        cache_scope = (
            cache.suspend()
            if protect_cache
            else nullcontext()
        )
        with cache_scope:
            basic_mask = build_pipeline_filter_mask(market, config)
            base_resolver = decision_feature if dynamic else matrix_feature
            neutralized: dict[str, np.ndarray] = {}
            if neutralize_enabled(config.neutralize):
                if not config.industry_by_symbol:
                    raise ValueError("矩阵评分中性化缺少 industry_by_symbol")
                style_columns = neutralize_columns(config.neutralize)
                scoring_names = _neutralize_scoring_names(config, params, strategy)
                if not scoring_names:
                    raise ValueError("矩阵评分中性化缺少评分字段")
                industry_ids = np.asarray(
                    [
                        config.industry_by_symbol.get(symbol, "")
                        for symbol in market.symbols
                    ],
                    dtype=object,
                )
                style_values = (
                    base_resolver(market, style_columns[0]) if style_columns else None
                )
                excluded = set(config.neutralize.get("exclude") or [])
                for name in scoring_names:
                    if name in excluded:
                        continue
                    values = base_resolver(market, name)
                    neutralized[name] = neutralize_matrix_feature(
                        values,
                        basic_mask,
                        industry_ids,
                        style_values,
                        shrink=float(config.neutralize.get("shrink", 1.0)),
                    )
                # 中性化后的评分必须进入策略自身的阈值/排名逻辑，不能只改
                # 展示用 score。把中性化字段替换进矩阵副本后重算入场和离场。
                neutral_fields = MappingProxyType({**market.fields, **neutralized})
                neutral_market = replace(market, fields=neutral_fields, _valid_bars=None)
                signals = (
                    current_replay().dynamic_signals(strategy, neutral_market, params)
                    if dynamic
                    else strategy.compute_signals(neutral_market, params)
                )
                validate_signal_matrix(signals, market.shape)

            entry_mask = signals.entry.astype(bool) & basic_mask
            max_industry_positions = int(config.max_industry_positions or 0)
            if max_industry_positions > 0:
                if not config.industry_by_symbol:
                    raise ValueError("行业持仓上限缺少 industry_by_symbol")
                entry_mask = _limit_industry_positions(
                    entry_mask,
                    signals.score,
                    market.symbols,
                    config.industry_by_symbol,
                    max_industry_positions,
                )
            entry = entry_mask.astype(np.uint8)

            def resolve_feature(current_market, name):
                if name in neutralized:
                    return neutralized[name]
                return base_resolver(current_market, name)

            score = build_matrix_score(
                market,
                entry.astype(bool),
                config.scoring,
                config.order_by,
                config.descending,
                fallback=signals.score,
                directions=config.scoring_directions,
                resolve_feature=resolve_feature,
            )
            entry_codes = np.where(entry != 0, signals.entry_signal_code, -1).astype(np.int16)
            exit_codes = np.where(signals.exit != 0, signals.exit_signal_code, -1).astype(np.int16)
        if timing_ms is not None:
            timing_ms["filter_score"] = round(
                (time.perf_counter() - filter_started) * 1000,
                1,
            )
        return make_signal_matrix(
            market.shape,
            entry=entry,
            exit=signals.exit,
            score=score,
            entry_signal_code=entry_codes,
            exit_signal_code=exit_codes,
            entry_signal_ids=signals.entry_signal_ids,
            exit_signal_ids=signals.exit_signal_ids,
        )


def _limit_industry_positions(
    eligible: np.ndarray,
    score: np.ndarray,
    symbols: Sequence[str],
    industry_by_symbol: Mapping[str, str],
    maximum: int,
) -> np.ndarray:
    """Keep the highest-scored eligible names under a per-industry cap."""
    if maximum <= 0:
        return eligible
    capped = np.zeros(eligible.shape, dtype=bool)
    for time_id in range(eligible.shape[0]):
        asset_ids = np.flatnonzero(eligible[time_id])
        order = asset_ids[np.argsort(-score[time_id, asset_ids], kind="stable")]
        counts: dict[str, int] = {}
        for asset_id in order:
            industry = industry_by_symbol.get(
                symbols[int(asset_id)], "unclassified"
            )
            if counts.get(industry, 0) >= maximum:
                continue
            counts[industry] = counts.get(industry, 0) + 1
            capped[time_id, asset_id] = True
    return capped


def _neutralize_scoring_names(
    config: MatrixPipelineConfig,
    params: dict,
    strategy: Any = None,
) -> list[str]:
    """Return the score fields owned by either the pipeline or the strategy.

    ``factor_rank_research`` deliberately keeps ``META["scoring"]`` empty and
    passes its research factor set through ``params["scoring"]`` or instance
    scoring.  The pipeline must neutralize those strategy-owned fields too;
    otherwise the accepted neutralization override silently leaves the signal
    matrix unchanged.  Dynamic per-day scoring has no single static
    cross-section to neutralize, so reject it rather than pretending the
    override applied.
    """
    if config.scoring:
        return list(config.scoring)
    dynamic = params.get("dynamic_scoring")
    if dynamic is not None:
        raise ValueError("矩阵评分中性化暂不支持 dynamic_scoring")
    raw = params.get("scoring")
    if isinstance(raw, Mapping):
        return [str(name) for name in raw]
    parameter_fields = getattr(strategy, "required_fields_for_params", None)
    if callable(parameter_fields):
        return [str(name) for name in parameter_fields(params)]
    return []


def _estimate_pipeline_cache_bytes(
    market: MarketDataMatrix,
    config: MatrixPipelineConfig,
) -> int:
    float_bytes = int(market.close.nbytes)
    bool_bytes = int(market.shape[0] * market.shape[1])
    estimated = bool_bytes
    if config.asset_mask is not None:
        estimated += bool_bytes

    feature_names = {
        name
        for name, weight in config.scoring.items()
        if float(weight) != 0.0
    }
    if not feature_names and config.order_by and config.order_by != "score":
        feature_names.add(str(config.order_by))
    for name in feature_names:
        if name in {"open", "high", "low", "close", "volume"} or name in market.fields:
            continue
        estimated += 5 * float_bytes
    return estimated


def build_pipeline_filter_mask(
    market: MarketDataMatrix,
    config: MatrixPipelineConfig,
) -> np.ndarray:
    basic_mask = build_basic_filter_mask(market, config.basic_filter)
    if config.asset_mask is None:
        return basic_mask

    asset_mask = np.asarray(config.asset_mask, dtype=bool)
    if asset_mask.ndim == 2:
        # [T, S] 时变成掩码: HS300 等逐日成分约束在评分前过滤候选。
        if asset_mask.shape != market.shape:
            raise ValueError("matrix strategy asset mask shape does not match market")
        return _cached_matrix_operation(
            "pipeline_filter_mask",
            (basic_mask, asset_mask),
            {},
            lambda: basic_mask & asset_mask,
        )
    if asset_mask.shape != (market.shape[1],):
        raise ValueError("matrix strategy asset mask length does not match market")
    return _cached_matrix_operation(
        "pipeline_filter_mask",
        (basic_mask, asset_mask),
        {},
        lambda: basic_mask & asset_mask[None, :],
    )


def build_basic_filter_mask(market: MarketDataMatrix, config: dict) -> np.ndarray:
    cache = active_matrix_compute_cache()
    if cache is None:
        return _build_basic_filter_mask_uncached(market, config)
    return cache.get_or_compute(
        "basic_filter_mask",
        (),
        config,
        lambda: _build_basic_filter_mask_uncached(market, config),
        key_parts=cache.market_token(market),
    )


def _build_basic_filter_mask_uncached(market: MarketDataMatrix, config: dict) -> np.ndarray:
    if not config or not config.get("enabled", True):
        return np.ones(market.shape, dtype=bool)

    mask = np.ones(market.shape, dtype=bool)
    raw_close = market.fields.get("raw_close")
    if config.get("price_min") is not None or config.get("price_max") is not None:
        # 仅未提供原价字段的合成面板沿用 close，历史原价缺失的行不能通过价格界。
        close = market.close if raw_close is None else raw_close
        mask &= np.isfinite(close) & (close > 0)
        if config.get("price_min") is not None:
            mask &= close >= float(config["price_min"])
        if config.get("price_max") is not None:
            mask &= close <= float(config["price_max"])

    # Capitalization is a nominal market value; adjusted historical close must
    # not rescale shares' market value. Replay matrices expose raw_close too,
    # while ordinary qfq matrices need the same field explicitly here.
    for prefix, share_field in (("market_cap", "total_shares"), ("float_cap", "float_shares")):
        if any(config.get(f"{prefix}_{bound}") is not None for bound in ("min", "max")):
            # No raw close means nominal market value is not computable; never
            # substitute an adjusted historical price.
            cap_close = (
                raw_close
                if raw_close is not None
                else np.full(market.shape, np.nan, dtype=np.float32)
            )
            mask &= np.isfinite(cap_close) & (cap_close > 0)
            shares = _optional_field(market, share_field)
            # A configured capitalization constraint cannot be evaluated when
            # shares are absent; fail closed rather than treating missing data
            # as permission to pass the filter.
            values = cap_close * shares
            mask &= np.isfinite(shares) & (shares > 0) & np.isfinite(values)
            _apply_bound(mask, values, config, prefix)
            del values
    _apply_bound(mask, _required_field_for_bound(market, config, "amount"), config, "amount")
    _apply_bound(mask, _optional_field(market, "turnover_rate"), config, "turnover")

    if config.get("exclude_st"):
        asset_mask = np.array(
            [
                not any(token in name.upper() for token in ("ST", "*ST", "退"))
                for name in market.names
            ],
            dtype=bool,
        )
        mask &= asset_mask[None, :]

    boards = config.get("boards")
    if isinstance(boards, list) and boards:
        board_mask = np.zeros(len(market.symbols), dtype=bool)
        for asset_id, symbol in enumerate(market.symbols):
            board_mask[asset_id] = _symbol_in_boards(symbol, boards)
        mask &= board_mask[None, :]
    return mask


def neutralize_matrix_feature(
    values: np.ndarray,
    universe: np.ndarray,
    industry_ids: np.ndarray,
    style_values: np.ndarray | None = None,
    *,
    shrink: float = 1.0,
) -> np.ndarray:
    """Industry/size-neutralize one matrix feature without crossing dates.

    Mirrors the Polars scoring contract: demean and z-score within each
    (date, industry), optionally residualize against one style field first,
    then blend the neutral value with the raw value by ``shrink``.
    """
    if values.shape != universe.shape:
        raise ValueError("neutralization values and universe must have equal shape")
    if industry_ids.shape != (values.shape[1],):
        raise ValueError("neutralization industry ids must match asset axis")
    if not 0.0 <= shrink <= 1.0:
        raise ValueError("neutralization shrink must be between 0 and 1")
    # Neutralized values are only defined inside the eligible cross-section.
    # Keeping raw values for masked-out assets lets them dominate the later
    # global min-max normalization and can erase every eligible candidate.
    output = np.full(values.shape, np.nan, dtype=np.float32)
    valid = np.isfinite(values) & universe
    if style_values is not None:
        if style_values.shape != values.shape:
            raise ValueError("neutralization style values must match feature shape")
        valid &= np.isfinite(style_values)
    for time_id in range(values.shape[0]):
        row_valid = valid[time_id]
        if not row_valid.any():
            continue
        raw = values[time_id].astype(np.float64, copy=True)
        work = raw.copy()
        if style_values is not None:
            style = style_values[time_id].astype(np.float64, copy=True)
            mean_raw = float(raw[row_valid].mean())
            mean_style = float(style[row_valid].mean())
            centered = raw - mean_raw
            style_centered = style - mean_style
            denom = float(np.dot(style_centered[row_valid], style_centered[row_valid]))
            beta = (
                float(np.dot(centered[row_valid], style_centered[row_valid])) / denom
                if denom > 0.0
                else 0.0
            )
            work = centered - beta * style_centered
        neutral = np.full(values.shape[1], np.nan, dtype=np.float64)
        for industry in set(industry_ids[row_valid].tolist()):
            group = row_valid & (industry_ids == industry)
            if not group.any():
                continue
            group_values = work[group]
            mean = float(group_values.mean())
            std = float(group_values.std(ddof=0))
            neutral[group] = (group_values - mean) / std if std > 1e-12 else 0.0
        output[time_id, row_valid] = (
            shrink * neutral[row_valid] + (1.0 - shrink) * raw[row_valid]
        ).astype(np.float32)
    return output


def build_matrix_score(
    market: MarketDataMatrix,
    universe: np.ndarray,
    scoring: dict[str, float],
    order_by: str | None,
    descending: bool,
    *,
    fallback: np.ndarray,
    directions: Mapping[str, str] | None = None,
    resolve_feature=None,
) -> np.ndarray:
    resolve_feature = resolve_feature or matrix_feature
    weights = {name: float(weight) for name, weight in scoring.items() if float(weight) != 0.0}
    total_weight = sum(weights.values())
    if weights and total_weight > 0:
        score = np.zeros(market.shape, dtype=np.float32)
        all_finite = universe.copy()
        row_count, asset_count = market.shape
        chunk_size = min(_SCORE_ASSET_CHUNK_SIZE, asset_count)
        finite_scratch = np.empty((row_count, chunk_size), dtype=bool)
        work_mask = np.empty((row_count, chunk_size), dtype=bool)
        value_scratch = np.empty((row_count, chunk_size), dtype=np.float32)
        for name, weight in weights.items():
            values = resolve_feature(market, name)
            row_min = np.full(row_count, np.inf, dtype=np.float32)
            row_max = np.full(row_count, -np.inf, dtype=np.float32)
            for start in range(0, asset_count, chunk_size):
                stop = min(start + chunk_size, asset_count)
                width = stop - start
                finite = finite_scratch[:, :width]
                values_chunk = values[:, start:stop]
                np.isfinite(values_chunk, out=finite)
                all_finite[:, start:stop] &= finite
                finite &= universe[:, start:stop]
                np.minimum(
                    row_min,
                    np.min(values_chunk, axis=1, where=finite, initial=np.inf),
                    out=row_min,
                )
                np.maximum(
                    row_max,
                    np.max(values_chunk, axis=1, where=finite, initial=-np.inf),
                    out=row_max,
                )
            row_range = row_max - row_min
            varying_rows = np.isfinite(row_range) & (row_range > 0)
            normalized_weight = np.float32(weight / total_weight)
            for start in range(0, asset_count, chunk_size):
                stop = min(start + chunk_size, asset_count)
                width = stop - start
                finite = finite_scratch[:, :width]
                mask = work_mask[:, :width]
                scratch = value_scratch[:, :width]
                values_chunk = values[:, start:stop]
                np.isfinite(values_chunk, out=finite)
                finite &= universe[:, start:stop]
                scratch.fill(0.0)
                np.logical_and(finite, varying_rows[:, None], out=mask)
                np.subtract(values_chunk, row_min[:, None], out=scratch, where=mask)
                np.divide(scratch, row_range[:, None], out=scratch, where=mask)
                np.logical_and(finite, ~varying_rows[:, None], out=mask)
                scratch[mask] = np.float32(0.5)
                if (directions or {}).get(name) == SCORING_DIRECTION_LOW:
                    scratch[finite] = np.float32(1.0) - scratch[finite]
                scratch *= normalized_weight
                score[:, start:stop] += scratch
            del values
        score *= np.float32(100.0)
        score[~universe | ~all_finite] = 0.0
        return score

    if order_by and order_by != "score":
        values = resolve_feature(market, order_by)
        result = np.zeros(market.shape, dtype=np.float32)
        direction = np.float32(1.0 if descending else -1.0)
        for start in range(0, market.shape[1], _SCORE_ASSET_CHUNK_SIZE):
            stop = min(start + _SCORE_ASSET_CHUNK_SIZE, market.shape[1])
            values_chunk = values[:, start:stop]
            valid = universe[:, start:stop] & np.isfinite(values_chunk)
            np.multiply(
                values_chunk,
                direction,
                out=result[:, start:stop],
                where=valid,
            )
        return result
    result = np.zeros(market.shape, dtype=np.float32)
    np.copyto(result, fallback, where=universe)
    return result


_MATRIX_COMPUTED_FEATURES = frozenset({
    "prev_close", "change_pct", "change_amount", "amplitude",
    "boll_upper", "boll_lower", "boll_position", "boll_width",
    "high_60d", "low_60d", "annual_vol_20d",
    "macd_dif", "macd_dea", "macd_hist",
    "macd_dif_pct", "macd_dea_pct", "macd_hist_pct",
    "kdj_k", "kdj_d", "kdj_j", "atr_14", "atr_pct",
    "vol_ma5", "vol_ma10", "vol_ratio_5d", "vol_ratio_10d", "vol_trend_5_10",
    "turnover_ratio_5d", "log_amount", "amount_ratio_5d",
    "gap_return", "intraday_return", "close_position",
    "distance_to_high_60d", "distance_from_low_60d",
    "max_ret_20d", "ret_skew_20d", "up_days_20d",
    "amihud_20d", "turnover_z_60d", "vol_price_corr_20d",
    "vwap_bias", "vol_trend_5_60",
    "limit_up_count_20d", "limit_up_count_60d",
    # --- 扩充批次 (2026-09-05): 与注册表/scoring 口径一致的 16 个新虚拟因子 ---
    "log_float_mv", "mom_accel_20_60", "rsi_14_delta_5d",
    "overnight_ret_20d", "intraday_ret_20d", "downside_vol_20d",
    "vol_regime_5_60", "amplitude_trend_20_60", "obv_trend_20d",
    "amount_mean_20d", "turnover_mean_20d", "turnover_std_20d",
    "position_240d", "distance_to_high_240d", "kdj_kd_diff",
})


def _matrix_cached_op(
    operation: str,
    inputs: tuple[np.ndarray, ...],
    params: Any,
    compute: Callable[[], np.ndarray],
    *,
    key_parts: Any = (),
) -> np.ndarray:
    cache = active_matrix_compute_cache()
    if cache is None:
        return compute()
    from app.services.memory_budget import is_low_memory_budget

    if any(np.asarray(arr).nbytes >= _LOW_MEMORY_UNCACHED_ARRAY_BYTES for arr in inputs) and is_low_memory_budget():
        with cache.suspend():
            result = np.asarray(compute())
        if result.flags.writeable:
            result.flags.writeable = False
        return result
    return _cached_matrix_operation(
        operation,
        inputs,
        params,
        compute,
        key_parts=key_parts,
    )


def matrix_feature(market: MarketDataMatrix, name: str) -> np.ndarray:
    if name in {"open", "high", "low", "close", "volume"} or name in market.fields:
        return market.field(name)
    if name in {"vwap_bias", "log_float_mv"}:
        quote = market.fields.get("raw_close", market.close)
        flow = market.field("amount" if name == "vwap_bias" else "turnover_rate")
        return _matrix_cached_op(
            "matrix_feature", (market.close, quote, market.volume, flow), {"name": name},
            lambda: research_matrix_feature(market, name),
        )
    from app.factors.registry import get_factor

    spec = get_factor(name)
    if spec is not None and spec.kind in {"custom", "composite"}:
        return _registered_matrix_feature(market, name)
    supported = (
        name in _MATRIX_COMPUTED_FEATURES
        or (name.startswith("ma") and name.endswith("_bias") and name[2:-5].isdigit())
        or (name.startswith("ema") and name.endswith("_bias") and name[3:-5].isdigit())
        or (name.startswith("ma") and name[2:].isdigit())
        or (name.startswith("ema") and name[3:].isdigit())
        or (name.startswith("rsi_") and name[4:].isdigit())
        or (name.startswith("momentum_") and name.endswith("d"))
    )
    if not supported:
        raise ValueError(f"unsupported matrix feature: {name}")
    with _activate_valid_bar_index(market.valid_bars):
        return _matrix_cached_op(
            "matrix_feature",
            (market.close,),
            {"name": name},
            lambda: _compute_matrix_feature(market, name),
        )


def decision_feature(market: MarketDataMatrix, name: str) -> np.ndarray:
    """Feature at each decision's price basis, before cross-stock ranking."""
    if REPLAY_SCALE in market.fields:
        return current_replay().decision_feature(market, name)
    return matrix_feature(market, name)


def _compute_composite_matrix_feature(market: MarketDataMatrix, spec: Any, *, low_mem: bool) -> np.ndarray:
    from app.services.memory_budget import trim_native_heap

    if not spec.components:
        raise ValueError(f"factor {spec.id} is missing required inputs")
    shape = market.shape
    total = np.zeros(shape, dtype=np.float32)
    close_valid = np.isfinite(market.close)
    invalid = ~close_valid
    rows_per_chunk = max(1, (8 * 1024 * 1024) // max(1, shape[1] * 8))
    for member_id, weight in spec.components:
        member = matrix_feature(market, str(member_id))
        w = float(weight)
        for start in range(0, shape[0], rows_per_chunk):
            stop = min(shape[0], start + rows_per_chunk)
            chunk = member[start:stop].astype(np.float64, copy=True)
            valid = close_valid[start:stop] & np.isfinite(chunk)
            counts = valid.sum(axis=1)
            safe_chunk = np.where(valid, chunk, 0.0)
            means = np.divide(
                safe_chunk.sum(axis=1),
                counts,
                out=np.full(stop - start, np.nan, dtype=np.float64),
                where=counts >= 2,
            )
            centered = np.where(valid, chunk - means[:, None], 0.0)
            variances = np.divide(
                (centered * centered).sum(axis=1),
                counts - 1,
                out=np.full(stop - start, np.nan, dtype=np.float64),
                where=counts >= 2,
            )
            row_min = np.min(chunk, axis=1, where=valid, initial=np.inf)
            row_max = np.max(chunk, axis=1, where=valid, initial=-np.inf)
            stds = np.sqrt(np.maximum(variances, 0.0))
            usable_row = (counts >= 2) & (row_max > row_min) & np.isfinite(stds) & (stds > 0.0)
            cell_ok = valid & usable_row[:, None]
            invalid[start:stop] |= ~cell_ok
            z = np.zeros_like(chunk)
            np.divide(centered, stds[:, None], out=z, where=cell_ok)
            total[start:stop] += (z * w).astype(np.float32, copy=False)
        del member
        if low_mem:
            trim_native_heap()
    total[invalid] = np.nan
    total.flags.writeable = False
    return total


def _registered_matrix_feature(market: MarketDataMatrix, name: str) -> np.ndarray:
    from app.factors.registry import factor_calculation_order, get_factor
    from app.services.memory_budget import is_low_memory_budget, trim_native_heap
    from app.strategy.scoring import materialize_scoring_columns

    ordered = factor_calculation_order([name])
    derived_specs = []
    definitions = []
    for fid in ordered:
        spec = get_factor(fid)
        if spec is not None and spec.kind in {"custom", "composite"}:
            derived_specs.append(spec)
            definitions.append((fid, spec.version, spec.lang, spec.formula_text, spec.components))
    derived_ids = {s.id for s in derived_specs}
    needed_external = {
        dep
        for s in derived_specs
        for dep in s.inputs
        if dep not in derived_ids and dep not in {"symbol", "date"}
    }
    inputs = [fid for fid in ordered if fid in needed_external]

    low_mem = is_low_memory_budget()
    cache = active_matrix_compute_cache()
    bypass_op_cache = cache is None or (
        low_mem and market.close.nbytes >= _LOW_MEMORY_UNCACHED_ARRAY_BYTES
    )
    root_spec = get_factor(name)
    if root_spec is not None and root_spec.kind == "composite" and bypass_op_cache:
        if cache is not None:
            with cache.suspend():
                return _compute_composite_matrix_feature(market, root_spec, low_mem=low_mem)
        return _compute_composite_matrix_feature(market, root_spec, low_mem=low_mem)

    precomputed: tuple[np.ndarray, ...] | None = (
        None if bypass_op_cache else tuple(matrix_feature(market, fid) for fid in inputs)
    )

    def compute() -> np.ndarray:
        # 只还原真实 K 线, 保持停牌期间时序窗口与 Polars 检验路径一致。
        assets_i64, times_i64 = np.nonzero(np.isfinite(market.close).T)
        idx_dtype = np.int32 if max(market.shape, default=0) < (1 << 31) else np.int64
        assets = assets_i64.astype(idx_dtype, copy=False)
        times = times_i64.astype(idx_dtype, copy=False)
        del assets_i64, times_i64

        sym_series = pl.Series("symbol", list(market.symbols), dtype=pl.Utf8).gather(assets)
        date_series = pl.Series(
            "date", np.asarray(market.timestamp_labels, dtype="datetime64[D]")
        ).gather(times)
        frame = pl.DataFrame({"symbol": sym_series, "date": date_series})
        del sym_series, date_series

        if precomputed is not None:
            for fid, values in zip(inputs, precomputed, strict=True):
                vals = values[times, assets]
                col_s = pl.Series(fid, vals, nan_to_null=True).cast(pl.Float64)
                del vals
                frame = frame.hstack([col_s])
                del col_s
        else:
            for fid in inputs:
                values = matrix_feature(market, fid)
                vals = values[times, assets]
                del values
                col_s = pl.Series(fid, vals, nan_to_null=True).cast(pl.Float64)
                del vals
                frame = frame.hstack([col_s])
                del col_s

        frame = materialize_scoring_columns(frame, [name])
        if name not in frame.columns:
            del frame
            raise ValueError(f"factor {name} is missing required inputs")
        out_vals = (
            frame.get_column(name)
            .cast(pl.Float32, strict=False)
            .fill_null(float("nan"))
            .to_numpy()
        )
        del frame
        if low_mem:
            from app.factors.materialize_cache import clear_memory_cache

            clear_memory_cache()
            trim_native_heap()
        result = np.full(market.shape, np.nan, dtype=np.float32)
        result[times, assets] = out_vals
        del out_vals, times, assets
        if low_mem:
            trim_native_heap()
        return result

    if bypass_op_cache:
        if cache is not None:
            with cache.suspend():
                result = compute()
        else:
            result = compute()
        result.flags.writeable = False
        return result

    # 把全部依赖的定义与输入纳入键, 子因子改公式后父因子也必须重新计算。
    assert precomputed is not None
    return _cached_matrix_operation(
        "registered_factor", (market.close, *precomputed),
        {"definitions": definitions, "inputs": inputs}, compute,
    )


def _compute_matrix_feature(market: MarketDataMatrix, name: str) -> np.ndarray:
    close_valid = np.isfinite(market.close)
    if name == "prev_close":
        return valid_shift(market.close, 1, close_valid)
    if name == "change_pct":
        return _valid_return_over_bars(market.close, close_valid, 1)
    if name == "change_amount":
        previous = valid_shift(market.close, 1, close_valid)
        out = np.full(market.shape, np.nan, dtype=np.float32)
        np.subtract(market.close, previous, out=out, where=np.isfinite(previous))
        return out
    if name == "amplitude":
        previous = valid_shift(market.close, 1, close_valid)
        out = np.full(market.shape, np.nan, dtype=np.float32)
        np.divide(
            market.high - market.low,
            previous,
            out=out,
            where=np.isfinite(previous) & (previous > 0),
        )
        return out
    if name.startswith("momentum_") and name.endswith("d"):
        try:
            bars = int(name.removeprefix("momentum_").removesuffix("d"))
        except ValueError as exc:
            raise ValueError(f"unsupported matrix feature: {name}") from exc
        return _valid_return_over_bars(market.close, close_valid, bars)
    if name.startswith("ma") and name.endswith("_bias"):
        period = int(name.removeprefix("ma").removesuffix("_bias"))
        return _matrix_relative(market.close, valid_rolling_mean(market.close, close_valid, period))
    if name.startswith("ema") and name.endswith("_bias"):
        period = int(name.removeprefix("ema").removesuffix("_bias"))
        return _matrix_relative(market.close, _matrix_ema(market.close, close_valid, period))
    if name.startswith("ma") and name[2:].isdigit():
        return valid_rolling_mean(market.close, close_valid, int(name[2:]))
    if name.startswith("ema") and name[3:].isdigit():
        return _matrix_ema(market.close, close_valid, int(name[3:]))
    if name in {"macd_dif", "macd_dea", "macd_hist"}:
        dif, dea = _matrix_macd(market.close, close_valid)
        if name == "macd_dif":
            return dif
        if name == "macd_dea":
            return dea
        return ((dif - dea) * np.float32(2.0)).astype(np.float32, copy=False)
    if name in {"macd_dif_pct", "macd_dea_pct", "macd_hist_pct"}:
        source = matrix_feature(market, name.removesuffix("_pct"))
        return _matrix_ratio(source, market.close)
    if name in {"vol_ratio_5d", "vol_ratio_10d"}:
        window = 5 if name == "vol_ratio_5d" else 10
        volume_valid = close_valid & np.isfinite(market.volume)
        previous_volume = valid_shift(market.volume, 1, volume_valid)
        previous_mean = valid_rolling_mean(
            previous_volume,
            np.isfinite(previous_volume),
            window,
        )
        return _matrix_ratio(market.volume, previous_mean)
    if name in {"vol_ma5", "vol_ma10"}:
        window = 5 if name == "vol_ma5" else 10
        volume_valid = close_valid & np.isfinite(market.volume)
        return valid_rolling_mean(market.volume, volume_valid, window)
    if name == "vol_trend_5_10":
        return _matrix_relative(
            matrix_feature(market, "vol_ma5"),
            matrix_feature(market, "vol_ma10"),
        )
    if name == "turnover_ratio_5d":
        turnover = market.field("turnover_rate")
        valid = close_valid & np.isfinite(turnover)
        previous = valid_shift(turnover, 1, valid)
        return _matrix_relative(
            turnover,
            valid_rolling_mean(previous, np.isfinite(previous), 5),
        )
    if name == "log_amount":
        amount = market.field("amount")
        out = np.full(market.shape, np.nan, dtype=np.float32)
        valid = close_valid & np.isfinite(amount) & (amount >= 0)
        np.log(amount + np.float32(1.0), out=out, where=valid)
        return out
    if name == "amount_ratio_5d":
        amount = market.field("amount")
        valid = close_valid & np.isfinite(amount)
        previous = valid_shift(amount, 1, valid)
        return _matrix_relative(
            amount,
            valid_rolling_mean(previous, np.isfinite(previous), 5),
        )
    if name == "boll_upper" or name == "boll_lower":
        middle = valid_rolling_mean(market.close, close_valid, 20)
        deviation = valid_rolling_std(market.close, close_valid, 20, ddof=1)
        offset = np.float32(2.0) * deviation
        return middle + offset if name == "boll_upper" else middle - offset
    if name == "boll_position":
        return _matrix_ratio(
            market.close - matrix_feature(market, "boll_lower"),
            matrix_feature(market, "boll_upper") - matrix_feature(market, "boll_lower"),
        )
    if name == "boll_width":
        return _matrix_ratio(
            matrix_feature(market, "boll_upper") - matrix_feature(market, "boll_lower"),
            matrix_feature(market, "ma20"),
        )
    if name == "high_60d":
        return valid_rolling_max(market.close, close_valid, 60)
    if name == "low_60d":
        return valid_rolling_min(market.close, close_valid, 60)
    if name == "annual_vol_20d":
        daily = _valid_return_over_bars(market.close, close_valid, 1)
        return valid_rolling_std(
            daily,
            np.isfinite(daily),
            20,
            ddof=1,
        ) * np.float32(252 ** 0.5)
    if name in {"kdj_k", "kdj_d", "kdj_j"}:
        low_valid = close_valid & np.isfinite(market.low)
        high_valid = close_valid & np.isfinite(market.high)
        low_9 = valid_rolling_min(market.low, low_valid, 9)
        high_9 = valid_rolling_max(market.high, high_valid, 9)
        rsv = _matrix_ratio(market.close - low_9, high_9 - low_9) * np.float32(100.0)
        k = valid_ewm_adjust_false(rsv, np.isfinite(rsv), alpha=1.0 / 3.0)
        if name == "kdj_k":
            return k
        d = valid_ewm_adjust_false(k, np.isfinite(k), alpha=1.0 / 3.0)
        if name == "kdj_d":
            return d
        return (np.float32(3.0) * k - np.float32(2.0) * d).astype(np.float32, copy=False)
    if name in {"atr_14", "atr_pct"}:
        previous = valid_shift(market.close, 1, close_valid)
        true_range = np.fmax.reduce([
            market.high - market.low,
            np.abs(market.high - previous),
            np.abs(market.low - previous),
        ]).astype(np.float32, copy=False)
        true_range[~close_valid] = np.nan
        atr = valid_ewm_adjust_false(true_range, np.isfinite(true_range), alpha=1.0 / 14.0)
        return atr if name == "atr_14" else _matrix_ratio(atr, market.close)
    if name.startswith("rsi_") and name[4:].isdigit():
        window = int(name[4:])
        delta = market.close - valid_shift(market.close, 1, close_valid)
        delta_valid = close_valid
        gain = np.where(delta > 0, delta, 0.0).astype(np.float32, copy=False)
        loss = np.where(delta < 0, -delta, 0.0).astype(np.float32, copy=False)
        gain[~delta_valid] = np.nan
        loss[~delta_valid] = np.nan
        average_gain = valid_ewm_adjust_false(
            gain,
            delta_valid,
            alpha=1.0 / window,
        )
        average_loss = valid_ewm_adjust_false(
            loss,
            delta_valid,
            alpha=1.0 / window,
        )
        denominator = np.where(average_loss == 0, np.float32(1e-12), average_loss)
        out = np.full(market.shape, np.nan, dtype=np.float32)
        np.divide(average_gain, denominator, out=out, where=np.isfinite(denominator))
        out = np.float32(100.0) - np.float32(100.0) / (np.float32(1.0) + out)
        return out
    if name == "gap_return":
        return _matrix_relative(market.open, valid_shift(market.close, 1, close_valid))
    if name == "intraday_return":
        return _matrix_relative(market.close, market.open)
    if name == "close_position":
        return _matrix_ratio(market.close - market.low, market.high - market.low)
    if name == "distance_to_high_60d":
        return _matrix_relative(market.close, matrix_feature(market, "high_60d"))
    if name == "distance_from_low_60d":
        return _matrix_relative(market.close, matrix_feature(market, "low_60d"))
    if name == "max_ret_20d":
        daily = matrix_feature(market, "change_pct")
        return valid_rolling_max(daily, np.isfinite(daily), 20)
    if name == "ret_skew_20d":
        return _matrix_rolling_skew(matrix_feature(market, "change_pct"), 20)
    if name == "up_days_20d":
        daily = matrix_feature(market, "change_pct")
        up = np.where(daily > 0, np.float32(1.0), np.float32(0.0)).astype(np.float32)
        up[~np.isfinite(daily)] = np.nan
        return valid_rolling_sum(up, np.isfinite(up), 20)
    if name == "amihud_20d":
        daily = matrix_feature(market, "change_pct")
        amount = market.field("amount")
        amount_yi = amount / np.float32(1e8)
        illiquidity = _matrix_ratio(np.abs(daily), amount_yi)
        return valid_rolling_mean(
            illiquidity,
            close_valid & np.isfinite(illiquidity),
            20,
        )
    if name == "turnover_z_60d":
        turnover = market.field("turnover_rate")
        valid = close_valid & np.isfinite(turnover)
        previous = valid_shift(turnover, 1, valid)
        baseline_valid = np.isfinite(previous)
        mean = valid_rolling_mean(previous, baseline_valid, 60)
        std = valid_rolling_std(previous, baseline_valid, 60, ddof=1)
        deviation = _matrix_ratio(turnover - mean, std)
        deviation[np.isfinite(std) & (std <= 0)] = np.nan
        return deviation
    if name == "vol_price_corr_20d":
        daily = matrix_feature(market, "change_pct")
        return _matrix_rolling_corr(daily, market.volume, close_valid, 20)
    if name == "vol_trend_5_60":
        volume_valid = close_valid & np.isfinite(market.volume)
        fast = valid_rolling_mean(market.volume, volume_valid, 5)
        slow = valid_rolling_mean(market.volume, volume_valid, 60)
        return _matrix_relative(fast, slow)
    if name in {"limit_up_count_20d", "limit_up_count_60d"}:
        window = 20 if name == "limit_up_count_20d" else 60
        consecutive = market.field("consecutive_limit_ups")
        hits = np.where(np.isfinite(consecutive) & (consecutive > 0), np.float32(1.0), np.float32(0.0))
        hits = hits.astype(np.float32)
        return valid_rolling_sum(hits, close_valid, window)
    # --- 扩充批次 (2026-09-05): numpy 内核实现, 口径与 strategy/scoring.py 一致 ---
    if name == "mom_accel_20_60" or name == "kdj_kd_diff":
        left, right = (
            (matrix_feature(market, "momentum_20d"), matrix_feature(market, "momentum_60d"))
            if name == "mom_accel_20_60"
            else (matrix_feature(market, "kdj_k"), matrix_feature(market, "kdj_d"))
        )
        out = np.full(market.shape, np.nan, dtype=np.float32)
        np.subtract(left, right, out=out, where=np.isfinite(left) & np.isfinite(right))
        return out
    if name == "rsi_14_delta_5d":
        rsi = matrix_feature(market, "rsi_14")
        return rsi - valid_shift(rsi, 5, np.isfinite(rsi))
    if name == "overnight_ret_20d":
        overnight = _matrix_relative(market.open, matrix_feature(market, "prev_close"))
        return valid_rolling_sum(overnight, np.isfinite(overnight), 20)
    if name == "intraday_ret_20d":
        intraday = _matrix_relative(market.close, market.open)
        return valid_rolling_sum(intraday, np.isfinite(intraday), 20)
    if name == "downside_vol_20d":
        daily = matrix_feature(market, "change_pct")
        downside = np.where(
            np.isfinite(daily), np.minimum(daily, np.float32(0.0)), np.nan,
        ).astype(np.float32)
        mean_sq = valid_rolling_mean(np.square(downside, dtype=np.float32), np.isfinite(downside), 20)
        out = np.full(market.shape, np.nan, dtype=np.float32)
        np.sqrt(mean_sq, out=out, where=np.isfinite(mean_sq))
        return out
    if name == "vol_regime_5_60":
        daily = matrix_feature(market, "change_pct")
        valid = np.isfinite(daily)
        return _matrix_ratio(
            valid_rolling_std(daily, valid, 5, ddof=1),
            valid_rolling_std(daily, valid, 60, ddof=1),
        )
    if name == "amplitude_trend_20_60":
        amplitude = matrix_feature(market, "amplitude")
        valid = np.isfinite(amplitude)
        return _matrix_relative(
            valid_rolling_mean(amplitude, valid, 20),
            valid_rolling_mean(amplitude, valid, 60),
        )
    if name == "obv_trend_20d":
        daily = matrix_feature(market, "change_pct")
        volume_valid = close_valid & np.isfinite(market.volume)
        signed = np.where(
            np.isfinite(daily), np.sign(daily) * market.volume, np.nan,
        ).astype(np.float32)
        total = valid_rolling_sum(signed, volume_valid & np.isfinite(daily), 20)
        scale = valid_rolling_mean(market.volume, volume_valid, 20) * np.float32(20.0)
        return _matrix_ratio(total, scale)
    if name == "amount_mean_20d":
        amount = market.field("amount")
        return valid_rolling_mean(amount / np.float32(1e8), np.isfinite(amount), 20)
    if name == "turnover_mean_20d" or name == "turnover_std_20d":
        turnover = market.field("turnover_rate")
        valid = np.isfinite(turnover)
        mean = valid_rolling_mean(turnover, valid, 20)
        if name == "turnover_mean_20d":
            return mean
        return _matrix_ratio(valid_rolling_std(turnover, valid, 20, ddof=1), mean)
    if name == "position_240d":
        high = valid_rolling_max(market.close, close_valid, 240)
        low = valid_rolling_min(market.close, close_valid, 240)
        return _matrix_ratio(market.close - low, high - low)
    if name == "distance_to_high_240d":
        return _matrix_relative(market.close, valid_rolling_max(market.close, close_valid, 240))
    raise ValueError(f"unsupported matrix feature: {name}")


def apply_time_masks(
    signals: SignalMatrix,
    entry_time_mask: np.ndarray,
    exit_time_mask: np.ndarray,
) -> SignalMatrix:
    if entry_time_mask.shape != (signals.shape[0],) or exit_time_mask.shape != (signals.shape[0],):
        raise ValueError("time mask length does not match SignalMatrix")
    entry_mask = np.asarray(entry_time_mask, dtype=bool)
    exit_mask = np.asarray(exit_time_mask, dtype=bool)
    entry = np.array(signals.entry, dtype=np.uint8, copy=True)
    exit_ = np.array(signals.exit, dtype=np.uint8, copy=True)
    entry[~entry_mask] = 0
    exit_[~exit_mask] = 0
    entry_codes = np.array(signals.entry_signal_code, dtype=np.int16, copy=True)
    exit_codes = np.array(signals.exit_signal_code, dtype=np.int16, copy=True)
    entry_codes[entry == 0] = -1
    exit_codes[exit_ == 0] = -1
    return _finalize_signal_matrix(
        entry,
        exit_,
        signals.score,
        entry_codes,
        exit_codes,
        entry_signal_ids=signals.entry_signal_ids,
        exit_signal_ids=signals.exit_signal_ids,
    )


def _optional_field(market: MarketDataMatrix, name: str) -> np.ndarray:
    values = market.fields.get(name)
    if values is None:
        return np.full(market.shape, np.nan, dtype=np.float32)
    return values


def _required_field_for_bound(
    market: MarketDataMatrix,
    config: dict,
    name: str,
) -> np.ndarray:
    if config.get(f"{name}_min") is None and config.get(f"{name}_max") is None:
        return np.full(market.shape, np.nan, dtype=np.float32)
    return market.field(name)


def _apply_bound(mask: np.ndarray, values: np.ndarray, config: dict, prefix: str) -> None:
    minimum = config.get(f"{prefix}_min")
    maximum = config.get(f"{prefix}_max")
    if minimum is not None and np.isfinite(values).any():
        mask &= values >= float(minimum)
    if maximum is not None and np.isfinite(values).any():
        mask &= values <= float(maximum)


def _symbol_in_boards(symbol: str, boards: list[str]) -> bool:
    for board in boards:
        if board == "沪主板" and symbol.startswith("60"):
            return True
        if board == "深主板" and symbol.startswith(("00", "001")):
            return True
        if board == "创业板" and symbol.startswith(("300", "301", "302")):
            return True
        if board == "科创板" and symbol.startswith(("688", "689")):
            return True
        if board == "北交所" and symbol.endswith(".BJ"):
            return True
    return False
