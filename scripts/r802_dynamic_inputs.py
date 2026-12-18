"""R802 historical-membership matrix adapter.

This module does not calculate scores or prices. It adapts the read-only
``preflight_r802_member_scores.build_inputs`` result to the shared SignalMatrix
contract and preserves the simulator's next-executable-opening exit behavior.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime
from pathlib import Path
from types import MappingProxyType
from typing import Any

import numpy as np
import polars as pl

MEMBER_REMOVED_SIGNAL = "r802_member_removed"
R714_SCORE = "static13_cq"
R775_SCORE = "static13_cq_r769_r768_equal_blend"


@dataclass(frozen=True)
class DynamicInputs:
    prices: pl.DataFrame
    membership: pl.DataFrame
    scores: pl.DataFrame
    source_info: dict[str, Any]


def _attach_scores(prepared: Any, scores: pl.DataFrame, fields: Sequence[str]) -> Any:
    """Attach long-form scores to the prepared time-by-symbol matrix axis."""
    market = prepared.market_data
    dates = [_as_date(value) for value in market.timestamp_labels]
    symbols = list(market.symbols)
    needed = {"symbol", "date", *fields}
    missing = needed - set(scores.columns)
    if missing:
        raise ValueError(f"score input is missing columns: {sorted(missing)}")
    score_rows = scores.filter(
        pl.col("date").cast(pl.Date).is_in(dates)
        & pl.col("symbol").cast(pl.String).is_in(symbols)
    ).select(pl.col("symbol").cast(pl.String), pl.col("date").cast(pl.Date), *fields)
    if score_rows.select(pl.struct("symbol", "date").is_duplicated().any()).item():
        raise ValueError("duplicate score symbol/date keys")
    date_axis = pl.DataFrame({"date": dates}, schema={"date": pl.Date})
    symbol_axis = pl.DataFrame({"symbol": symbols}, schema={"symbol": pl.String})
    aligned = date_axis.join(symbol_axis, how="cross").join(
        score_rows, on=["symbol", "date"], how="left", validate="1:1"
    ).sort(["date", "symbol"])
    arrays = {}
    for field in fields:
        values = aligned[field].cast(pl.Float32).to_numpy().reshape(len(dates), len(symbols)).copy()
        values[~np.isfinite(values)] = np.nan
        values.flags.writeable = False
        arrays[field] = values
    all_fields = dict(market.fields)
    all_fields.update(arrays)
    extended_market = replace(market, fields=MappingProxyType(all_fields))
    return replace(prepared, market_data=extended_market)


def prepare_dynamic(service: Any, config: Any, inputs: DynamicInputs, *, calendar=None):
    """Prepare an R804C-compatible shared matrix over the historical member axis.

    The shared service remains responsible for loading OHLCV, executable limit
    locks, industry inputs, and all other market fields. Only the universe and
    the two precomputed R802 score fields differ from an R804C config.
    """
    symbols = sorted(inputs.membership.get_column("symbol").cast(pl.String).unique().to_list())
    if not symbols:
        raise ValueError("historical membership is empty")
    if getattr(config, "hs300", False):
        raise ValueError("dynamic membership preparation cannot use current-HS300 filtering")
    dynamic_config = replace(config, symbols=symbols)
    prepared = (service.prepare_matrix_optimization([dynamic_config]) if calendar is None else
                replace(calendar,signature=service._matrix_prepare_signature(dynamic_config)))
    seed = prepared.market_data
    dates = [_as_date(value) for value in seed.timestamp_labels]
    if not dates:
        raise ValueError("shared market preparation returned an empty date axis")
    if not set(symbols).issubset(set(inputs.prices["symbol"].cast(pl.String).unique().to_list())):
        absent = sorted(set(symbols) - set(inputs.prices["symbol"].cast(pl.String).unique().to_list()))
        raise ValueError(f"historical member symbols have no source price rows: {absent[:10]}")

    # Build on the exact R804C market date axis, but source prices from the
    # explicit R802 assembly so R797-only securities are not silently omitted.
    base_fields = set(seed.fields)
    # Historical capital must not be synthesized from today's instrument table.
    # Preserve the field as null when a downstream strategy asks for it.
    capital_fields = base_fields.intersection({"float_shares", "total_shares"})
    loader_fields = base_fields - capital_fields
    required_prices = {"symbol", "date", "open", "high", "low", "close", "volume"}
    missing_prices = required_prices - set(inputs.prices.columns)
    if missing_prices:
        raise ValueError(f"R802 price input is missing required columns: {sorted(missing_prices)}")
    dates_frame = pl.DataFrame({"date": dates}, schema={"date": pl.Date})
    symbols_frame = pl.DataFrame({"symbol": symbols}, schema={"symbol": pl.String})
    price_fields = sorted((loader_fields | {"open", "high", "low", "close", "volume",
                                             "amount", "raw_close", "turnover_rate"})
                          - {"price_limit_pct"})
    source = inputs.prices.filter(
        pl.col("symbol").cast(pl.String).is_in(symbols)
        & pl.col("date").cast(pl.Date).is_in(dates)
    ).select(
        pl.col("symbol").cast(pl.String), pl.col("date").cast(pl.Date),
        pl.lit(1, dtype=pl.UInt8).alias("_source_seen"),
        *[(pl.col(field).cast(pl.Float64) if field in inputs.prices.columns
           else pl.lit(None, dtype=pl.Float64)).alias(field) for field in price_fields],
    )
    if source.select(pl.struct("symbol", "date").is_duplicated().any()).item():
        raise ValueError("R802 source prices contain duplicate symbol/date keys")
    panel = dates_frame.join(symbols_frame, how="cross").join(
        source, on=["symbol", "date"], how="left", validate="1:1"
    )
    from app.backtest.matrix import (
        _instrument_axis_values,
        _limit_lock_matrices,
        build_market_data_matrix,
    )
    from app.price_limits import write_numpy_price_limit_matrix

    # Keep an explicit presence bitmap.  A row with a null price is still an
    # observed source row and must remain distinguishable from an absent bar.
    panel = panel.with_columns(pl.col("_source_seen").fill_null(0).cast(pl.UInt8).alias("_seen")).sort(["date", "symbol"])
    seen = panel["_seen"].to_numpy().reshape(len(dates), len(symbols)).astype(bool, copy=False)
    # ``build_market_data_matrix`` is the shared encoder for the assembled
    # R797 supplement.  Limit locks are filled below by the same routine used
    # by the parquet loader; never replace them with all-false placeholders.
    market = build_market_data_matrix(panel, field_columns=loader_fields | {"price_limit_pct"})
    if list(market.symbols) != symbols:
        raise ValueError("R802 shared matrix symbol axis does not match historical membership")
    if list(market.timestamp_labels) != [day.isoformat() for day in dates]:
        raise ValueError("R802 shared matrix dates differ from the R804C prepared axis")
    repo = getattr(getattr(getattr(service, "engine", None), "repo", None), "get_instruments_asset", None)
    instruments = repo(getattr(config, "asset_type", "stock")) if repo is not None else pl.DataFrame()
    names, _instrument_fields, latest_limits = _instrument_axis_values(
        symbols, set(loader_fields), instruments, time_count=len(dates)
    )
    # Preserve the seed's display names when no instrument snapshot is
    # present, aligned by symbol; added members intentionally remain blank.
    if not any(names) and getattr(seed, "names", None):
        seed_names = {
            str(symbol): str(name)
            for symbol, name in zip(seed.symbols, seed.names, strict=True)
        }
        names = [seed_names.get(symbol, "") for symbol in symbols]
    fields_with_limits = dict(market.fields)
    price_limit_pct = np.empty(market.shape, dtype=np.float32)
    write_numpy_price_limit_matrix(
        price_limit_pct, dates, symbols, names, valid=seen & np.isfinite(market.close)
    )
    price_limit_pct.flags.writeable = False
    fields_with_limits["price_limit_pct"] = price_limit_pct
    up_locked, down_locked = _limit_lock_matrices(
        market.close,
        fields_with_limits.get("raw_close", market.close),
        seen,
        dates,
        symbols,
        names,
        latest_limits,
    )
    if calendar is not None:
        # The fixed-calendar reference already contains the exchange lock
        # decision for its original symbols.  Its first visible day may rely
        # on a warm-up close outside this sliced axis; recomputing from the
        # slice would therefore turn a genuine first-day lock into false.
        # Keep those measured values and compute locks only for added members.
        seed_symbols = {str(symbol): index for index, symbol in enumerate(seed.symbols)}
        for index, symbol in enumerate(symbols):
            seed_index = seed_symbols.get(symbol)
            if seed_index is not None:
                up_locked[:, index] = seed.limit_up_locked[:, seed_index]
                down_locked[:, index] = seed.limit_down_locked[:, seed_index]
    up_locked.flags.writeable = down_locked.flags.writeable = False
    market = replace(
        market,
        names=tuple(names),
        limit_up_locked=up_locked,
        limit_down_locked=down_locked,
        fields=MappingProxyType(fields_with_limits),
    )
    if capital_fields:
        fields_with_null_capital = dict(market.fields)
        for field in capital_fields:
            fields_with_null_capital[field] = np.full(market.shape, np.nan, dtype=np.float32)
            fields_with_null_capital[field].flags.writeable = False
        market = replace(market, fields=MappingProxyType(fields_with_null_capital))
    # The shared loader's volume zero is a storage default for absent bars;
    # retain missing observations as NaN in this research input.
    volume = market.volume.copy()
    volume[~np.isfinite(market.close)] = np.nan
    volume.flags.writeable = False
    market = replace(market, volume=volume)
    # The seed cache/reference arrays are tied to the seed market object.  A
    # dynamic market must receive matching objects so later matrix operations
    # cannot reuse entries computed against a different price axis.
    updates: dict[str, Any] = {"market_data": market}
    if hasattr(prepared, "reference_price"):
        reference_price = None
        if getattr(dynamic_config, "minute_fill", False):
            from app.backtest.matrix import build_minute_entry_reference

            reference_price = build_minute_entry_reference(market.close)
        updates["reference_price"] = reference_price
    if hasattr(prepared, "compute_cache"):
        from app.backtest.matrix import MatrixComputeCache

        old_cache = prepared.compute_cache
        updates["compute_cache"] = MatrixComputeCache(max_bytes=old_cache.max_bytes)
        if calendar is None:
            old_cache.close()
    prepared = replace(prepared, **updates)
    prepared = _attach_scores(prepared, inputs.scores, (R714_SCORE, R775_SCORE))
    return dynamic_config, prepared


def build_inputs(root: Path) -> DynamicInputs:
    """Build the existing score preflight inputs without running evidence paths."""
    import sys

    root = root.resolve()
    scripts = str(root / "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    from preflight_r802_member_scores import build_inputs as build_member_scores

    prices, membership, scores, source_info = build_member_scores(root)
    return DynamicInputs(prices, membership, scores, source_info)


def _as_date(value: Any) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, np.datetime64):
        return date.fromisoformat(np.datetime_as_string(value, unit="D"))
    return date.fromisoformat(str(value)[:10])


def membership_mask(
    dates: Sequence[Any], symbols: Sequence[str], membership: pl.DataFrame
) -> np.ndarray:
    """Return a strict date-by-symbol historical membership bitmap.

    Missing membership rows mean non-member. Duplicate keys and null keys fail
    closed, and dates with no observed member records remain all false.
    """
    required = {"symbol", "date"}
    if not required.issubset(membership.columns):
        raise ValueError("membership requires symbol and date columns")
    rows = membership.select(
        pl.col("symbol").cast(pl.String), pl.col("date").cast(pl.Date)
    )
    if rows.select(pl.any_horizontal(pl.all().is_null()).any()).item():
        raise ValueError("membership contains null keys")
    if rows.select(pl.struct("symbol", "date").is_duplicated().any()).item():
        raise ValueError("membership contains duplicate symbol/date keys")
    date_index = {_as_date(value): idx for idx, value in enumerate(dates)}
    symbol_index = {str(symbol): idx for idx, symbol in enumerate(symbols)}
    if len(date_index) != len(dates) or len(symbol_index) != len(symbols):
        raise ValueError("matrix axes must not contain duplicates")
    mask = np.zeros((len(dates), len(symbols)), dtype=bool)
    for symbol, day in rows.iter_rows():
        ti = date_index.get(day)
        ai = symbol_index.get(symbol)
        if ti is not None and ai is not None:
            mask[ti, ai] = True
    return mask


def apply_membership_to_signals(
    signals: Any,
    dates: Sequence[Any],
    symbols: Sequence[str],
    membership: pl.DataFrame,
    *, mask: np.ndarray | None = None,
):
    """Mask non-member entries and emit a sell intent on each removal day.

    The returned exit is a signal-time intent. Shared execution code applies
    its normal pending-exit and next-executable-opening rules when prices are
    absent, suspended, or otherwise non-fillable.
    """
    from app.backtest.matrix import make_signal_matrix, validate_signal_matrix

    shape = (len(dates), len(symbols))
    validate_signal_matrix(signals, shape)
    member = membership_mask(dates, symbols, membership) if mask is None else mask
    if member.shape != shape or member.dtype != bool:
        raise ValueError("invalid membership mask")
    entries = np.asarray(signals.entry).copy()
    exits = np.asarray(signals.exit).copy()
    entry_codes = np.asarray(signals.entry_signal_code).copy()
    exit_codes = np.asarray(signals.exit_signal_code).copy()

    entries[~member] = 0
    removed = np.zeros(shape, dtype=bool)
    if len(dates) > 1:
        removed[1:] = member[:-1] & ~member[1:]
    exits[removed] = 1

    exit_ids = tuple(signals.exit_signal_ids)
    if MEMBER_REMOVED_SIGNAL not in exit_ids:
        exit_ids = (*exit_ids, MEMBER_REMOVED_SIGNAL)
    removal_code = exit_ids.index(MEMBER_REMOVED_SIGNAL)
    exit_codes[removed] = removal_code
    return make_signal_matrix(
        shape,
        entry=entries,
        exit=exits,
        score=np.asarray(signals.score).copy(),
        entry_signal_code=entry_codes,
        exit_signal_code=exit_codes,
        entry_signal_ids=tuple(signals.entry_signal_ids),
        exit_signal_ids=exit_ids,
    )
