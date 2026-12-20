"""Dynamic replay price-scale attachment for minute backtest daily panels."""

from __future__ import annotations

import polars as pl

from ..research.matrix import LEGACY_PRICE_SCALE


def prepare_minute_panel(panel: pl.DataFrame, price_view) -> pl.DataFrame:
    price_view.check()
    return price_view.execution_panel(panel, LEGACY_PRICE_SCALE)
