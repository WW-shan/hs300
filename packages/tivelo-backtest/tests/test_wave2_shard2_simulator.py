"""Small daily panels exercising execution, valuation and portfolio constraints."""

from datetime import date

import numpy as np
import polars as pl
import pytest

from tivelo_backtest.legacy.simulator import LegacySimulator, MatcherConfig
from tivelo_backtest.research.matrix import LEGACY_PRICE_SCALE, build_market_data_matrix

DAYS = [date(2025, 1, i) for i in (6, 7, 8, 9, 10)]
INDEPENDENT = "simulate_independent_candidates"
PORTFOLIO = "simulate_portfolio"


def panel(symbols="A", price=10.0):
    return pl.DataFrame([
        dict(symbol=symbol, date=day, open=price, high=price, low=price, close=price,
             score=float(10 - i), volume=10000.0)
        for i, symbol in enumerate(symbols) for day in DAYS
    ])


def simulate(frame, path, *, entries=None, **kw):
    opts = dict(matching="open_t+1", initial_capital=10000, commission_pct=0,
                stamp_tax_pct=0, slippage_bps=0, max_positions=1)
    if entries is None:
        entries = (frame["symbol"] == "A") & (frame["date"] == DAYS[0])
    exits = (frame["symbol"] == "A") & (frame["date"] == DAYS[1])
    return getattr(LegacySimulator(), path)(frame, entries, exits, MatcherConfig(**(opts | kw)))


@pytest.mark.parametrize("path", [INDEPENDENT, PORTFOLIO])
@pytest.mark.parametrize("locked", [False, True])
def test_scheduled_open_does_not_see_later_low_or_closing_lock(path, locked):
    day = pl.col("date") == DAYS[2]
    frame = panel().with_columns(
        pl.when(day).then(8.0).otherwise(10.0).alias("low"),
        *(pl.when(day).then(11.0).otherwise(10.0).alias(c) for c in ["high", "close"]),
        (day & locked).alias("signal_limit_up"),
    )
    trade, = simulate(frame, path, hold_limit_up=True, stop_loss_pct=0.1).trades
    assert (trade.exit_date, trade.exit_price, trade.exit_reason) == (str(DAYS[2]), 10.0, "signal")


def test_opening_gap_risk_precedes_independent_exit():
    frame = panel().with_columns(*(pl.when(pl.col("date") == DAYS[2]).then(8.0)
                                   .otherwise(10.0).alias(c) for c in ["open", "low"]))
    trade, = simulate(frame, INDEPENDENT, stop_loss_pct=0.1).trades
    assert (trade.exit_reason, trade.exit_price) == ("stop_loss", 8.0)


def test_missing_session_keeps_delayed_exit():
    frame = panel("AB").filter(~((pl.col("symbol") == "A") & (pl.col("date") == DAYS[2])))
    trade, = simulate(frame, INDEPENDENT).trades
    assert (trade.exit_reason, trade.exit_signal_date) == ("signal", str(DAYS[1]))
    assert (trade.exit_date, trade.blocked_exit_days) == (str(DAYS[3]), 1)


def test_consecutive_missing_sessions_keep_original_delayed_exit_signal():
    missing = (pl.col("symbol") == "A") & pl.col("date").is_in(DAYS[2:4])
    frame = panel("AB").filter(~missing)

    trade, = simulate(frame, INDEPENDENT).trades

    assert (trade.exit_reason, trade.exit_signal_date) == ("signal", str(DAYS[1]))
    assert (trade.exit_date, trade.blocked_exit_days) == (str(DAYS[4]), 2)


@pytest.mark.parametrize("path", [INDEPENDENT, PORTFOLIO])
@pytest.mark.parametrize(("asset_type", "price", "tick"), [("stock", 1100.0, .01), ("etf", 100.0, .001)])
def test_five_ticks_are_not_one_price(path, asset_type, price, tick):
    day = pl.col("date") == DAYS[2]
    frame = panel(price=price).with_columns(day.alias("signal_limit_down"),
        pl.when(day).then(price - 5*tick).otherwise(price).alias("low"))
    trade, = simulate(frame, path, asset_type=asset_type, initial_capital=200000).trades
    assert (trade.exit_date, trade.blocked_exit_days) == (str(DAYS[2]), 0)


@pytest.mark.parametrize("path", [INDEPENDENT, PORTFOLIO])
@pytest.mark.parametrize("scale", [pytest.param(0.5, id="qfq"), pytest.param(2.0, id="hfq")])
@pytest.mark.parametrize(("ticks", "expected_exit_index", "expected_blocked_days"), [
    (1, 3, 1),
    (5, 2, 0),
    (11, 2, 0),
])
def test_one_price_tick_boundary_uses_adjustment_scale(
    path, scale, ticks, expected_exit_index, expected_blocked_days,
):
    price = 10.0 * scale
    day = pl.col("date") == DAYS[2]
    frame = panel(price=price).with_columns(
        pl.lit(scale).alias(LEGACY_PRICE_SCALE),
        day.alias("signal_limit_down"),
        pl.when(day).then(price - ticks * 0.01 * scale).otherwise(price).alias("low"),
    )

    trade, = simulate(frame, path, initial_capital=200000).trades

    assert (trade.exit_date, trade.blocked_exit_days) == (
        str(DAYS[expected_exit_index]),
        expected_blocked_days,
    )


@pytest.mark.parametrize(("capital", "lots"), [(1005, 1), (100500, 100), (100499.99, 99), (1004.99, 0)])
def test_affordable_lots(capital, lots):
    result = simulate(panel(price=10.05), PORTFOLIO, initial_capital=capital)
    assert sum(t.lots for t in result.trades) == lots
    assert sum(t.entry_value for t in result.trades) <= capital


@pytest.mark.parametrize(("capital", "lots"), [(1006.00, 0), (1006.01, 1)])
def test_affordable_lot_boundary_includes_commission(capital, lots):
    result = simulate(
        panel(price=10.05),
        PORTFOLIO,
        initial_capital=capital,
        commission_pct=0.001,
    )

    assert sum(trade.lots for trade in result.trades) == lots
    assert sum(trade.entry_value for trade in result.trades) <= capital


@pytest.mark.parametrize("path", [INDEPENDENT, INDEPENDENT + "_legacy"])
def test_blocked_terminal_mark_has_no_sale_cost_or_realized_win(path):
    tail = pl.col("date") >= DAYS[2]
    frame = panel().with_columns(tail.alias("signal_limit_down"),
        *(pl.when(tail).then(11.0).otherwise(10.0).alias(c) for c in ["open", "low", "high", "close"]))
    result = simulate(frame, path, commission_pct=.001, stamp_tax_pct=.001)
    mark, = result.trades
    assert (mark.settlement_status, mark.exit_value, mark.blocked_exit_days) == ("unexecuted_terminal", 1100, 3)
    assert mark.pnl_amount == 99
    assert result.stats["avg_return"] == pytest.approx(99/1001, abs=.00005)
    assert result.stats["n_trades"] == result.stats["win_rate"] == 0


@pytest.mark.parametrize("industries", [{"A": "X", "B": "X", "C": "Y"}, {"C": "Y"}])
def test_industry_cap_counts_survivors_and_refills_from_another_industry(industries):
    frame = panel("ABC")
    entries = ((frame["symbol"] == "B") & (frame["date"] == DAYS[0])) | (
        (frame["symbol"] != "B") & (frame["date"] == DAYS[1]))
    result = simulate(frame, PORTFOLIO, entries=entries, max_positions=2,
                      industry_by_symbol=industries, max_industry_positions=1)
    assert {t.symbol for t in result.trades} == {"B", "C"}


def test_explicit_zero_volume_and_missing_nominal_price():
    frame = panel().with_columns(pl.lit(0.0).alias("volume"), pl.lit(11.0).alias("high"))
    market = build_market_data_matrix(frame, field_columns={"raw_close"})
    assert not market.tradable.any()
    assert np.isnan(market.fields["raw_close"]).all()
    assert build_market_data_matrix(frame.drop("volume")).tradable.all()
