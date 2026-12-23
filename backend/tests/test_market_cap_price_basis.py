"""Nominal capitalization uses raw prices in both shared filtering paths."""
from dataclasses import replace
from datetime import date
from types import SimpleNamespace

import polars as pl
import pytest

from app.backtest.matrix import build_basic_filter_mask, build_market_data_matrix
from app.strategy.engine import StrategyEngine


def _panel(raw_close=10.0, shares=150_000_000.0):
    return pl.DataFrame({
        "date": [date(2024, 1, 2)], "symbol": ["000001.SZ"],
        "open": [5.0], "high": [5.0], "low": [5.0], "close": [5.0],
        "raw_close": pl.Series([raw_close], dtype=pl.Float64),
        "total_shares": pl.Series([shares], dtype=pl.Float64),
        "float_shares": pl.Series([shares], dtype=pl.Float64),
    })


def _decisions(panel, config):
    market = build_market_data_matrix(
        panel, field_columns={"raw_close", "total_shares", "float_shares"}
    )
    # Inject original fields directly as a filter unit test: matrix assembly
    # may normalize inf share observations into its legacy missing sentinel.
    fields = dict(market.fields)
    for field in ("total_shares", "float_shares"):
        fields[field] = panel[field].to_numpy().reshape(1, 1)
    market = replace(market, fields=fields)
    expr = StrategyEngine._basic_filter_expr(panel, config)
    return bool(build_basic_filter_mask(market, config)[0, 0]), panel.filter(expr).height == 1


@pytest.mark.parametrize("prefix", ["market_cap", "float_cap"])
@pytest.mark.parametrize("bound,threshold,expected", [
    ("min", 1e9, True), ("max", 1e9, False),
    ("min", 1.5e9, True), ("max", 1.5e9, True),
])
def test_nominal_cap_min_max_are_equal_in_dataframe_and_matrix(prefix, bound, threshold, expected):
    assert _decisions(_panel(), {"enabled": True, f"{prefix}_{bound}": threshold}) == (expected, expected)


@pytest.mark.parametrize("prefix", ["market_cap", "float_cap"])
@pytest.mark.parametrize("raw", [None, float("nan"), float("inf"), 0.0, -10.0])
@pytest.mark.parametrize("bound", ["min", "max"])
def test_explicit_invalid_raw_price_never_passes_cap_filter(prefix, raw, bound):
    assert _decisions(_panel(raw), {"enabled": True, f"{prefix}_{bound}": 1e9}) == (False, False)


@pytest.mark.parametrize("prefix", ["market_cap", "float_cap"])
@pytest.mark.parametrize("shares", [float("inf"), -150_000_000.0, 0.0])
def test_invalid_share_counts_never_pass_cap_filter(prefix, shares):
    assert _decisions(_panel(shares=shares), {"enabled": True, f"{prefix}_max": 1e9}) == (False, False)


@pytest.mark.parametrize("prefix,field", [("market_cap", "total_shares"), ("float_cap", "float_shares")])
def test_daily_matrix_requests_raw_price_for_each_cap_filter(prefix, field):
    strategy = SimpleNamespace(
        matrix_strategy=SimpleNamespace(required_fields=lambda: {"close"}),
        basic_filter={}, meta={},
    )
    fields = StrategyEngine._matrix_field_columns(
        strategy, {"basic_filter": {f"{prefix}_min": 1e9}}, {}
    )
    assert {"raw_close", field} <= fields


def test_missing_raw_column_fails_closed_in_dataframe_and_matrix():
    panel = _panel().drop("raw_close")
    assert _decisions(panel, {"enabled": True, "market_cap_min": 1e9}) == (False, False)


def test_price_limit_rejects_bad_raw_price_even_without_cap_bound():
    assert _decisions(_panel(float("nan")), {"enabled": True, "price_min": 4}) == (False, False)


def test_missing_share_counts_fail_closed_in_matrix_and_dataframe():
    panel = _panel(shares=None)
    market = build_market_data_matrix(panel, field_columns={"raw_close", "total_shares"})
    config = {"enabled": True, "market_cap_min": 1e9}
    assert build_basic_filter_mask(market, config).tolist() == [[False]]
    assert StrategyEngine._basic_filter_expr(panel, config) is not None
    assert panel.filter(StrategyEngine._basic_filter_expr(panel, config)).is_empty()


def test_missing_share_column_fails_closed_in_dataframe():
    panel = _panel().drop("total_shares")
    config = {"enabled": True, "market_cap_min": 1e9}
    assert panel.filter(StrategyEngine._basic_filter_expr(panel, config)).is_empty()


def test_bad_raw_price_is_rejected_in_mixed_cross_section():
    panel = pl.concat([_panel(), _panel(float("nan")).with_columns(pl.lit("000002.SZ").alias("symbol"))])
    market = build_market_data_matrix(panel, field_columns={"raw_close", "total_shares"})
    cfg = {"enabled": True, "market_cap_min": 1e9}
    assert build_basic_filter_mask(market, cfg).tolist() == [[True, False]]
    assert panel.filter(StrategyEngine._basic_filter_expr(panel, cfg))["symbol"].to_list() == ["000001.SZ"]


def test_partially_missing_share_counts_only_exclude_missing_member() -> None:
    panel = pl.DataFrame({
        "date": [date(2024, 1, 2)] * 2,
        "symbol": ["000001.SZ", "000002.SZ"],
        "open": [5.0, 5.0], "high": [5.0, 5.0], "low": [5.0, 5.0],
        "close": [5.0, 5.0], "raw_close": [10.0, 10.0],
        "total_shares": [150_000_000.0, None],
    })
    market = build_market_data_matrix(panel, field_columns={"raw_close", "total_shares"})
    config = {"enabled": True, "market_cap_min": 1e9}
    assert build_basic_filter_mask(market, config).tolist() == [[True, False]]
    assert panel.filter(StrategyEngine._basic_filter_expr(panel, config))["symbol"].to_list() == [
        "000001.SZ"
    ]


@pytest.mark.parametrize("prefix,field", [("market_cap", "total_shares"), ("float_cap", "float_shares")])
def test_absent_matrix_share_field_fails_closed(prefix, field):
    panel = _panel().drop(field)
    market = build_market_data_matrix(panel, field_columns={"raw_close"})
    assert build_basic_filter_mask(
        market, {"enabled": True, f"{prefix}_max": 2e9}
    ).tolist() == [[False]]


@pytest.mark.parametrize("bound,expected", [("min", True), ("max", False)])
def test_price_filter_prefers_supplied_nominal_price_in_both_paths(bound, expected):
    assert _decisions(_panel(), {f"price_{bound}": 7}) == (expected, expected)


@pytest.mark.parametrize("close", [None, float("nan"), float("inf"), -1.0, 0.0])
@pytest.mark.parametrize("bound", ["min", "max"])
def test_price_filter_rejects_invalid_close_without_a_nominal_quote(close, bound):
    panel = _panel(None).with_columns(pl.lit(close, dtype=pl.Float64).alias("close"))
    assert _decisions(panel, {f"price_{bound}": 4}) == (False, False)


def test_daily_matrix_requests_raw_price_for_price_filter_without_cap():
    strategy = SimpleNamespace(
        matrix_strategy=SimpleNamespace(required_fields=lambda: {"close"}),
        basic_filter={}, meta={},
    )
    fields = StrategyEngine._matrix_field_columns(strategy, {"basic_filter": {"price_max": 7}}, {})
    assert "raw_close" in fields
