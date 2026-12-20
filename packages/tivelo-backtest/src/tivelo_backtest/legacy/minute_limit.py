"""Next-minute limit-order fill resolution for A-share minute strategies."""

from __future__ import annotations

from datetime import datetime, timedelta
from math import isfinite

import polars as pl


def next_minute_limit(
    row: dict,
    history: pl.DataFrame,
    *,
    tick_size: float = 0.01,
    minimum_room: float = 0.05,
    shares_per_volume_unit: int = 10,
) -> tuple[datetime, float] | None:
    symbol = row.get("symbol")
    trigger = row.get("last_datetime")
    raw_limit = row.get("limit_price")
    if not symbol or not isinstance(trigger, datetime) or raw_limit is None:
        return None
    limit_price = float(raw_limit)
    if not isfinite(limit_price) or limit_price <= 0:
        return None
    if tick_size > 0:
        limit_price = round(round(limit_price / tick_size) * tick_size, 6)
    upper = row.get("upper_price")
    if upper is not None:
        upper_val = float(upper)
        if not isfinite(upper_val) or upper_val - limit_price < minimum_room - 1e-9:
            return None
    ref_shares = float(row.get("reference_shares") or 0.0)
    if not {"symbol", "datetime", "open", "low", "close", "volume"} <= set(history.columns):
        return None
    bars = history.filter(
        (pl.col("symbol") == symbol)
        & (pl.col("datetime") > trigger)
        & (pl.col("datetime") <= trigger + timedelta(minutes=1))
    ).sort("datetime")
    if bars.height != 1:
        return None
    dt = bars["datetime"].item()
    open_p = bars["open"].item()
    low_p = bars["low"].item()
    close_p = bars["close"].item()
    vol = bars["volume"].item()
    if not all(x is not None and isfinite(x) and x > 0 for x in (open_p, low_p, close_p, vol)):
        return None
    if ref_shares > 0 and float(vol) * shares_per_volume_unit < ref_shares - 1e-9:
        return None
    if float(low_p) > limit_price + 1e-9:
        return None
    return dt, limit_price
