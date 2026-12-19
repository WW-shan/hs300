from datetime import date, timedelta

import polars as pl
import pytest
from tivelo_backtest.legacy.simulator import (
    LegacySimulator,
    MatcherConfig,
    ashare_statutory_stamp_tax_pct,
)


@pytest.mark.parametrize(
    ("trade_date", "expected"),
    [
        (date(2023, 8, 25), 0.001),
        ("2023-08-25", 0.001),
        (date(2023, 8, 28), 0.0005),
        ("2023-08-28", 0.0005),
        (date(2026, 12, 20), 0.0005),
    ],
)
def test_ashare_statutory_stamp_tax_schedule_boundaries(trade_date, expected):
    assert ashare_statutory_stamp_tax_pct(trade_date) == expected


def test_ashare_statutory_stamp_tax_rejects_invalid_date():
    with pytest.raises(ValueError):
        ashare_statutory_stamp_tax_pct("2023-08-XX")
    with pytest.raises(TypeError, match="date or ISO date string"):
        ashare_statutory_stamp_tax_pct(20230828)


def _trade_panel(exit_date: date) -> pl.DataFrame:
    entry_date = exit_date - timedelta(days=1)
    return pl.DataFrame(
        [
            {
                "symbol": "600001.SH",
                "name": "test",
                "date": day,
                "open": 10.0,
                "high": 10.0,
                "low": 10.0,
                "close": 10.0,
                "volume": 100_000.0,
                "score": 1.0,
                "signal_limit_up": False,
                "signal_limit_down": False,
            }
            for day in (entry_date, exit_date)
        ]
    )


def _run_trade(path: str, exit_date: date, **config_values):
    panel = _trade_panel(exit_date)
    entries = pl.Series([True, False])
    exits = pl.Series([False, True])
    config = MatcherConfig(
        matching="close_t",
        commission_pct=0.0,
        stamp_tax_pct=0.0005,
        slippage_bps=0.0,
        initial_capital=10_000.0,
        max_positions=1,
        **config_values,
    )
    return getattr(LegacySimulator(), path)(panel, entries, exits, config)


@pytest.mark.parametrize(
    ("path", "exit_date", "expected_tax"),
    [
        (path, date(2023, 8, 25), 0.001)
        for path in (
            "simulate",
            "simulate_independent_candidates",
            "simulate_independent_candidates_legacy",
            "simulate_portfolio",
            "simulate_portfolio_legacy",
        )
    ]
    + [
        (path, date(2023, 8, 28), 0.0005)
        for path in (
            "simulate",
            "simulate_independent_candidates",
            "simulate_independent_candidates_legacy",
            "simulate_portfolio",
            "simulate_portfolio_legacy",
        )
    ]
    + [
        (path, date(2023, 8, 29), 0.0005)
        for path in (
            "simulate",
            "simulate_independent_candidates",
            "simulate_independent_candidates_legacy",
            "simulate_portfolio",
            "simulate_portfolio_legacy",
        )
    ],
)
def test_simulator_applies_sell_date_stamp_tax_to_every_execution_path(
    path, exit_date, expected_tax
):
    result = _run_trade(path, exit_date, stamp_tax_schedule="ashare_statutory")

    assert len(result.trades) == 1
    assert result.trades[0].exit_date in (exit_date, exit_date.isoformat())
    assert result.trades[0].pnl_pct == pytest.approx(-expected_tax, abs=1e-6)
    if path in ("simulate_portfolio", "simulate_portfolio_legacy"):
        assert result.trades[0].entry_value == 10_000.0
        assert result.trades[0].exit_value == round(10_000.0 * (1 - expected_tax), 2)


def test_default_flat_stamp_tax_remains_unchanged_before_schedule_effective_date():
    result = _run_trade("simulate_portfolio", date(2023, 8, 25))

    assert len(result.trades) == 1
    assert result.trades[0].exit_value == 9_995.0
    assert "stamp_tax_schedule" not in result.stats


def test_unknown_stamp_tax_schedule_fails_on_sell():
    with pytest.raises(ValueError, match="unsupported stamp tax schedule"):
        _run_trade("simulate_portfolio", date(2023, 8, 28), stamp_tax_schedule="unknown")
