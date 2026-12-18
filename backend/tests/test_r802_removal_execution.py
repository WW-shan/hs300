from __future__ import annotations

import sys
from datetime import date, timedelta
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import numpy as np
import polars as pl

from app.backtest.engine import BacktestEngine, MatcherConfig
from app.backtest.matrix import (
    build_market_data_matrix,
    build_market_matrix_from_signals,
    make_signal_matrix,
)

ROOT = Path(__file__).resolve().parents[2]
_SCRIPT = ROOT / "scripts" / "r802_dynamic_inputs.py"
_SPEC = spec_from_file_location("r802_dynamic_inputs_test", _SCRIPT)
assert _SPEC and _SPEC.loader
_MODULE = module_from_spec(_SPEC)
sys.modules[_SPEC.name] = _MODULE
_SPEC.loader.exec_module(_MODULE)
MEMBER_REMOVED_SIGNAL = _MODULE.MEMBER_REMOVED_SIGNAL
apply_membership_to_signals = _MODULE.apply_membership_to_signals


START = date(2024, 1, 1)


def _synthetic_panel(days: int, quoted_days: set[int]) -> pl.DataFrame:
    rows = []
    for offset in range(days):
        value = 10.0 + offset if offset in quoted_days else None
        rows.append(
            {
                "symbol": "A",
                "date": START + timedelta(days=offset),
                "open": value,
                "high": value,
                "low": value,
                "close": value,
                "volume": 1_000.0 if value is not None else None,
            }
        )
    return pl.DataFrame(rows)


def _removal_matrix(panel: pl.DataFrame, *, exit_delay_bars: int = 1):
    dates = panel.get_column("date").to_list()
    symbols = ["A"]
    raw = make_signal_matrix(
        (len(dates), 1),
        entry=np.array([[1], *([[0]] * (len(dates) - 1))], dtype=np.uint8),
    )
    membership = pl.DataFrame({"symbol": ["A"], "date": [dates[0]]})
    signals = apply_membership_to_signals(raw, dates, symbols, membership)
    market = build_market_data_matrix(panel)
    matrix = build_market_matrix_from_signals(
        market,
        signals,
        # R802's prepared matrix carries the one-session signal-to-open
        # delays.  simulate_market_matrix consumes those executable cells and
        # must not apply a second delay from MatcherConfig.
        entry_delay_bars=1,
        exit_delay_bars=exit_delay_bars,
    )
    return signals, matrix


def _config() -> MatcherConfig:
    return MatcherConfig(
        matching="open_t+1",
        fees_pct=0,
        slippage_bps=0,
        max_positions=1,
        initial_capital=2_000,
    )


def test_removed_position_waits_through_two_missing_days_then_sells_on_next_quote() -> None:
    panel = _synthetic_panel(days=5, quoted_days={0, 1, 3, 4})
    signals, matrix = _removal_matrix(panel)

    # Entry signal on day 1 is executable at day 2's open; removal signal on
    # day 2 first attempts day 3's open, where the quote is absent, then waits
    # for the next quoted open.  The prebuilt matrix owns both delays.
    np.testing.assert_array_equal(signals.entry.ravel(), [1, 0, 0, 0, 0])
    np.testing.assert_array_equal(signals.exit.ravel(), [0, 1, 0, 0, 0])
    assert signals.exit_signal_ids == (MEMBER_REMOVED_SIGNAL,)
    np.testing.assert_array_equal(matrix.entry.ravel(), [0, 1, 0, 0, 0])
    np.testing.assert_array_equal(matrix.exit.ravel(), [0, 0, 1, 0, 0])
    np.testing.assert_array_equal(matrix.entry_signal_time.ravel(), [-1, 0, -1, -1, -1])
    np.testing.assert_array_equal(matrix.exit_signal_time.ravel(), [-1, -1, 1, -1, -1])

    result = BacktestEngine(repo=None).simulate_market_matrix(matrix, _config())

    assert len(result.trades) == 1
    trade = result.trades[0]
    assert trade.entry_date == "2024-01-02"
    assert trade.entry_signal_date == "2024-01-01"
    assert trade.exit_date == "2024-01-04"
    assert trade.exit_price == 13.0
    assert trade.exit_signal_date == "2024-01-02"
    assert trade.exit_signal_id == MEMBER_REMOVED_SIGNAL
    assert trade.blocked_exit_days == 1
    assert result.stats["pending_exit_positions"] == 0
    assert result.stats["execution"]["pending_exit"] == 1


def test_removed_position_stays_pending_and_is_only_terminally_valued() -> None:
    panel = _synthetic_panel(days=5, quoted_days={0, 1})
    signals, matrix = _removal_matrix(panel)

    np.testing.assert_array_equal(signals.exit.ravel(), [0, 1, 0, 0, 0])
    np.testing.assert_array_equal(matrix.entry.ravel(), [0, 1, 0, 0, 0])
    np.testing.assert_array_equal(matrix.exit.ravel(), [0, 0, 1, 0, 0])

    result = BacktestEngine(repo=None).simulate_market_matrix(matrix, _config())

    assert result.trades == []
    assert result.stats["pending_exit_positions"] == 1
    assert result.stats["terminal_settlement_count"] == 1
    assert result.stats["execution"]["pending_exit"] == 1
    valuation, = result.stats["terminal_valuations"]
    assert valuation["symbol"] == "A"
    assert valuation["pending_exit_reason"] == "signal"
    assert valuation["pending_exit_signal_date"] == "2024-01-02"
    assert valuation["valuation_date"] == "2024-01-05"
    assert valuation["valuation_basis"] == "last_close"
    assert valuation["valuation_price"] == 11.0
    assert valuation["blocked_exit_days"] == 3
