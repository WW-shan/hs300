"""Synthetic tests for missing-quote exit intents and terminal valuation."""

from dataclasses import replace
from datetime import date, timedelta
from types import SimpleNamespace

import numpy as np
import polars as pl
import pytest
from tivelo_backtest.research import matrix as package_matrix

from app.backtest import matrix as backend_matrix
from app.backtest.engine import BacktestEngine, MatcherConfig, SimulationOptions

DAYS = tuple(date(2025, 1, value) for value in (2, 3, 6, 7, 8, 9))
EXIT_ID = "signal_membership_removed"


def _panel(case):
    rows = []
    for time_id, day in enumerate(DAYS):
        rows.append({
            "symbol": "CLOCK", "date": day,
            "open": 1.0, "high": 1.1, "low": 0.9, "close": 1.0,
            "volume": 1000.0, "signal_limit_down": False, EXIT_ID: False,
        })
        if case == "no_later_quote" and time_id >= 2:
            continue
        if case == "missing_signal_then_resume" and time_id in (2, 3):
            continue
        if case == "quote_gap_then_resume" and time_id == 3:
            continue
        row = {
            "symbol": "A", "date": day,
            "open": 10.0, "high": 11.0, "low": 9.0,
            "close": 11.0 if time_id == 1 else 10.5,
            "volume": 1000.0, "signal_limit_down": False,
            EXIT_ID: time_id == 2,
        }
        if case == "suspended_then_resume" and time_id == 3:
            row.update(open=10.0, high=10.0, low=10.0, close=10.0, volume=0.0)
        if (case == "limit_down_then_resume" and time_id == 3) or (
            case == "blocked_to_end" and time_id >= 3
        ):
            row.update(open=9.0, high=9.0, low=9.0, close=9.0, signal_limit_down=True)
        rows.append(row)
    return pl.DataFrame(rows).sort("symbol", "date")


def _config():
    return MatcherConfig(
        matching="open_t+1", initial_capital=1100.0, max_positions=1,
        commission_pct=0, stamp_tax_pct=0, slippage_bps=0,
    )


def _matrix(case, *, module=backend_matrix, exit_delay=1, exit_day=2, include_exit=True):
    market = module.build_market_data_matrix(_panel(case))
    asset_id = market.symbols.index("A")
    entry = np.zeros(market.shape, dtype=np.uint8)
    exits = np.zeros(market.shape, dtype=np.uint8)
    exit_code = np.full(market.shape, -1, dtype=np.int16)
    entry[0, asset_id] = 1
    if include_exit:
        exits[exit_day, asset_id] = 1
        exit_code[exit_day, asset_id] = 0
    signals = module.make_signal_matrix(
        market.shape, entry=entry, exit=exits,
        exit_signal_code=exit_code, exit_signal_ids=(EXIT_ID,),
    )
    prepared = module.build_market_matrix_from_signals(
        market, signals, entry_delay_bars=1, exit_delay_bars=exit_delay,
    )
    return prepared, asset_id


def _run(case, *, legacy=False, include_exit=True):
    engine = BacktestEngine(None)
    if legacy:
        panel = _panel(case)
        entries = (panel["symbol"] == "A") & (panel["date"] == DAYS[0])
        exits = (panel["symbol"] == "A") & (panel["date"] == DAYS[2])
        return engine.simulate_portfolio_legacy(
            panel, entries, exits if include_exit else None, _config(),
            exit_signal_ids=[EXIT_ID],
        )
    matrix, _ = _matrix(case, include_exit=include_exit)
    return engine.simulate_market_matrix(
        matrix, _config(), options=SimulationOptions(include_monte_carlo=False),
    )


@pytest.mark.parametrize("legacy", [False, True])
@pytest.mark.parametrize(
    "case,exit_day,blocked",
    [
        ("tradable", 3, 0),
        ("suspended_then_resume", 4, 1),
        ("limit_down_then_resume", 4, 1),
        ("quote_gap_then_resume", 4, 1),
    ],
)
def test_executable_exits_keep_signal_date_and_fill_constraints(case, exit_day, blocked, legacy):
    result = _run(case, legacy=legacy)
    trade, = result.trades
    assert trade.entry_date == str(DAYS[1])
    assert trade.exit_date == str(DAYS[exit_day])
    assert trade.exit_signal_date == str(DAYS[2])
    assert trade.exit_reason == "signal"
    assert trade.blocked_exit_days == blocked
    assert result.stats["terminal_settlement_count"] == 0
    assert result.stats["pending_exit_positions"] == 0
    assert result.equity_curve[-1]["positions"] == 0


@pytest.mark.parametrize("module", [backend_matrix, package_matrix], ids=["backend", "package"])
@pytest.mark.parametrize("exit_delay", [0, 1])
def test_exit_intent_on_missing_quote_survives_until_the_next_quote(module, exit_delay):
    matrix, _ = _matrix(
        "missing_signal_then_resume", module=module, exit_delay=exit_delay,
    )
    result = BacktestEngine(None).simulate_market_matrix(
        matrix, _config(), options=SimulationOptions(include_monte_carlo=False),
    )
    trade, = result.trades
    assert trade.exit_date == "2025-01-08"
    assert trade.exit_signal_date == "2025-01-06"
    assert trade.exit_signal_id == EXIT_ID
    assert result.stats["terminal_settlement_count"] == 0


@pytest.mark.parametrize("module", [backend_matrix, package_matrix], ids=["backend", "package"])
@pytest.mark.parametrize("exit_delay", [0, 1])
def test_exit_intent_without_any_later_quote_is_retained_for_pending_execution(module, exit_delay):
    matrix, asset_id = _matrix(
        "no_later_quote", module=module, exit_delay=exit_delay,
    )
    target_rows = np.flatnonzero(matrix.exit[:, asset_id])
    assert len(target_rows) == 1
    assert target_rows[0] >= 2 + exit_delay
    assert matrix.exit_signal_time[target_rows[0], asset_id] == 2
    assert matrix.exit_signal_code[target_rows[0], asset_id] == 0


@pytest.mark.parametrize("legacy", [False, True])
def test_missing_quotes_at_end_never_create_a_fill_before_its_signal(legacy):
    result = _run("no_later_quote", legacy=legacy, include_exit=False)
    for trade in result.trades:
        assert str(trade.entry_date) <= str(trade.exit_date)
        assert str(trade.exit_signal_date) <= str(trade.exit_date)


@pytest.mark.parametrize("legacy", [False, True])
def test_unfillable_terminal_position_is_excluded_from_closed_trade_statistics(legacy):
    result = _run("blocked_to_end", legacy=legacy)
    assert result.trades == []
    assert result.stats["n_trades"] == 0
    assert result.stats["win_rate"] == 0
    assert result.per_symbol_stats == []
    assert result.stats["terminal_settlement_count"] == 1
    assert result.stats["pending_exit_positions"] == 1


@pytest.mark.parametrize("legacy", [False, True])
@pytest.mark.parametrize(
    "case,equity", [("no_later_quote", 1200.0), ("blocked_to_end", 1000.0)],
)
def test_terminal_valuation_keeps_unavailable_cash_and_open_position(case, equity, legacy):
    result = _run(case, legacy=legacy)
    last = result.equity_curve[-1]
    assert last["date"] == "2025-01-09"
    assert last["cash"] == 100.0
    assert last["positions"] == 1
    assert last["value"] == equity
    assert last["exposure"] == round((equity - 100.0) / equity, 4)
    assert result.stats["final_equity"] == equity


@pytest.mark.parametrize("module", [backend_matrix, package_matrix], ids=["backend", "package"])
def test_entry_delay_still_uses_the_next_asset_bar(module):
    panel = _panel("tradable").filter(
        (pl.col("symbol") != "A") | (pl.col("date") != DAYS[1])
    )
    market = module.build_market_data_matrix(panel)
    asset_id = market.symbols.index("A")
    entry = np.zeros(market.shape, dtype=np.uint8)
    entry[0, asset_id] = 1
    signals = module.make_signal_matrix(market.shape, entry=entry)
    prepared = module.build_market_matrix_from_signals(market, signals, entry_delay_bars=1)
    assert np.flatnonzero(prepared.entry[:, asset_id]).tolist() == [2]
    assert prepared.entry_signal_time[2, asset_id] == 0


@pytest.mark.parametrize("module", [backend_matrix, package_matrix], ids=["backend", "package"])
@pytest.mark.parametrize("exit_delay", [0, 1])
def test_empty_market_slice_preserves_empty_result_with_delayed_exits(module, exit_delay):
    market = module.build_market_data_matrix(_panel("tradable"))
    empty = module.slice_market_data_matrix(market, 1, 1)
    signals = module.make_signal_matrix(empty.shape)
    prepared = module.build_market_matrix_from_signals(
        empty, signals, entry_delay_bars=1, exit_delay_bars=exit_delay,
    )
    assert prepared.shape == (0, 2)
    assert prepared.unexecuted_exit_intents == ()
    result = BacktestEngine(None).simulate_market_matrix(prepared, _config())
    assert result.trades == []
    assert result.equity_curve == []


@pytest.mark.parametrize("legacy", [False, True])
def test_terminal_valuation_keeps_original_pending_exit_without_closed_trade_fields(legacy):
    result = _run("blocked_to_end", legacy=legacy)
    valuation, = result.stats["terminal_valuations"]
    assert valuation["symbol"] == "A"
    assert valuation["entry_date"] == str(DAYS[1])
    assert valuation["valuation_date"] == str(DAYS[-1])
    assert valuation["price_source_date"] == str(DAYS[-1])
    assert valuation["valuation_basis"] == "last_close"
    assert valuation["valuation_price"] == 9.0
    assert valuation["shares"] == 100.0
    assert valuation["market_value"] == 900.0
    assert valuation["unrealized_pnl_amount"] == -100.0
    assert valuation["pending_exit_reason"] == "signal"
    assert valuation["pending_exit_signal_date"] == str(DAYS[2])
    assert valuation["pending_exit_signal_id"] == EXIT_ID
    assert valuation["blocked_exit_days"] == 3
    assert not {"exit_date", "exit_value", "pnl_amount"}.intersection(valuation)


@pytest.mark.parametrize("module", [backend_matrix, package_matrix])
def test_final_day_next_open_exit_is_preserved_without_same_day_signal(module):
    prepared, asset_id = _matrix("blocked_to_end", module=module, exit_day=5)
    assert not prepared.exit[:, asset_id].any()
    assert prepared.unexecuted_exit_intents == ((asset_id, 5, 0),)
    result = BacktestEngine(None).simulate_market_matrix(prepared, _config())
    intent = {"symbol": "A", "signal_date": str(DAYS[-1]), "signal_id": EXIT_ID}
    assert result.stats["unexecuted_exit_intents"] == [intent]
    assert result.stats["unexecuted_exit_intent_count"] == 1
    valuation, = result.stats["terminal_valuations"]
    assert valuation["unexecuted_exit_intents"] == [intent]
    assert valuation["pending_exit_reason"] == "end"
    assert result.trades == []


@pytest.mark.parametrize("legacy", [False, True])
@pytest.mark.parametrize("blocked", [False, True])
def test_final_day_future_signal_preserves_normal_end_execution(legacy, blocked):
    case = "blocked_to_end" if blocked else "tradable"
    engine = BacktestEngine(None)
    if legacy:
        panel = _panel(case).with_columns(
            ((pl.col("symbol") == "A") & (pl.col("date") == DAYS[-1])).alias(EXIT_ID)
        )
        entries = (panel["symbol"] == "A") & (panel["date"] == DAYS[0])
        exits = panel[EXIT_ID]
        result = engine.simulate_portfolio_legacy(
            panel, entries, exits, _config(), exit_signal_ids=[EXIT_ID],
        )
    else:
        matrix, _ = _matrix(case, exit_day=5)
        result = engine.simulate_market_matrix(matrix, _config())
    expected = [{"symbol": "A", "signal_date": str(DAYS[-1]), "signal_id": EXIT_ID}]
    assert result.stats["unexecuted_exit_intents"] == expected
    assert result.stats["unexecuted_exit_intent_count"] == 1
    if blocked:
        assert result.trades == []
        valuation, = result.stats["terminal_valuations"]
        assert valuation["pending_exit_reason"] == "end"
        assert valuation["unexecuted_exit_intents"] == expected
    else:
        trade, = result.trades
        assert trade.exit_date == str(DAYS[-1])
        assert trade.exit_reason == "end"
        assert trade.exit_signal_id is None
        assert result.stats["terminal_valuations"] == []


@pytest.mark.parametrize("counts", [{}, {
    "terminal_settlement_count": 1, "pending_exit_positions": 1,
    "unexecuted_exit_intent_count": 2,
}])
def test_evidence_preserves_optional_terminal_counts_without_defaulting_unknown_to_zero(tmp_path, counts):
    from app.backtest.evidence import EvidenceRecorder

    strategy = SimpleNamespace(file_path=None, composite=None, execution_backend="python", meta={})
    recorder = EvidenceRecorder(
        tmp_path, SimpleNamespace(strategy_id="synthetic", asset_type="stock"), strategy, None,
    )
    result = SimpleNamespace(run_id="synthetic", stats={"n_trades": 0, **counts}, trades=[])
    summary = recorder.finish(result, {})["result_summary"]
    for key in ("terminal_settlement_count", "pending_exit_positions", "unexecuted_exit_intent_count"):
        assert key in summary
        assert summary[key] == counts.get(key)


@pytest.mark.parametrize("counts", [{}, {
    "terminal_settlement_count": 1, "pending_exit_positions": 1,
    "unexecuted_exit_intent_count": 2,
}])
def test_optimizer_preserves_optional_terminal_counts_without_defaulting_unknown_to_zero(counts):
    from app.backtest.strategy import BacktestResultPolicy

    selected = BacktestResultPolicy(required_stats=("total_return",)).select_stats({
        "total_return": 0.0, "terminal_valuations": [{"symbol": "A"}], **counts,
    })
    for key in ("terminal_settlement_count", "pending_exit_positions", "unexecuted_exit_intent_count"):
        assert selected.get(key) == counts.get(key)
    assert "terminal_valuations" not in selected


def test_terminal_valuation_reports_consistent_raw_price_and_shares_for_scaled_matrix():
    prepared, _ = _matrix("no_later_quote")
    prepared = replace(
        prepared,
        **{name: getattr(prepared, name) * 2 for name in ("open", "high", "low", "close")},
        price_scale=np.full(prepared.shape, 2.0),
    )
    result = BacktestEngine(None).simulate_market_matrix(prepared, _config())
    valuation, = result.stats["terminal_valuations"]
    assert valuation["price_source_date"] == str(DAYS[1])
    assert valuation["entry_price"] == 10.0
    assert valuation["valuation_price"] == 11.0
    assert valuation["shares"] == 100.0
    assert valuation["market_value"] == valuation["shares"] * valuation["valuation_price"]
    assert result.equity_curve[-1]["value"] == 1200.0


@pytest.mark.parametrize("legacy", [False, True])
def test_cancelled_portfolio_valuation_uses_only_processed_prices(legacy):
    days = [DAYS[0] + timedelta(days=offset) for offset in range(25)]
    prices = [10.0] * 19 + [12.0] + [999.0] * 5
    panel = pl.DataFrame({
        "symbol": ["A"] * 25, "date": days,
        **{name: prices for name in ("open", "high", "low", "close")},
        "volume": [1000.0] * 25,
    })

    class CancelAfterFirstCheck:
        checks = 0

        def is_set(self):
            self.checks += 1
            return self.checks > 1

    engine = BacktestEngine(None)
    entries = pl.Series([True] + [False] * 24)
    exits = pl.Series([False] * 24 + [True])
    method = engine.simulate_portfolio_legacy if legacy else engine.simulate_portfolio
    result = method(panel, entries, exits, _config(), cancel_event=CancelAfterFirstCheck())
    valuation, = result.stats["terminal_valuations"]
    assert valuation["valuation_date"] == str(days[19])
    assert valuation["price_source_date"] == str(days[19])
    assert valuation["valuation_price"] == 12.0
    assert result.equity_curve[-1]["value"] == 1300.0
    assert result.trades == []
    assert result.stats["unexecuted_exit_intents"] == []
    assert result.stats["unexecuted_exit_intent_count"] == 0


@pytest.mark.parametrize("path", ["backend", "package", "legacy"])
def test_cancelled_portfolio_retains_seen_exit_source_before_unprocessed_target(path):
    days = [DAYS[0] + timedelta(days=offset) for offset in range(25)]
    prices = [10.0] * 19 + [12.0] + [999.0] * 5
    future_exit_id = "signal_future"
    panel = pl.DataFrame({
        "symbol": ["A"] * 25, "date": days,
        **{name: prices for name in ("open", "high", "low", "close")},
        "volume": [1000.0] * 25,
        EXIT_ID: [offset == 19 for offset in range(25)],
        future_exit_id: [offset in (20, 24) for offset in range(25)],
    })
    entries = pl.Series([True] + [False] * 24)
    exits = panel[EXIT_ID] | panel[future_exit_id]

    class CancelAfterFirstCheck:
        checks = 0

        def is_set(self):
            self.checks += 1
            return self.checks > 1

    engine = BacktestEngine(None)
    if path == "legacy":
        result = engine.simulate_portfolio_legacy(
            panel, entries, exits, _config(), cancel_event=CancelAfterFirstCheck(),
            exit_signal_ids=[EXIT_ID, future_exit_id],
        )
    else:
        module = backend_matrix if path == "backend" else package_matrix
        market = module.build_market_data_matrix(panel)
        codes = np.full(market.shape, -1, dtype=np.int16)
        codes[19, 0] = 0
        codes[[20, 24], 0] = 1
        signals = module.make_signal_matrix(
            market.shape, entry=entries.to_numpy().reshape(-1, 1),
            exit=exits.to_numpy().reshape(-1, 1), exit_signal_code=codes,
            exit_signal_ids=(EXIT_ID, future_exit_id),
        )
        prepared = module.build_market_matrix_from_signals(
            market, signals, entry_delay_bars=1, exit_delay_bars=1,
        )
        result = engine.simulate_market_matrix(
            prepared, _config(), cancel_event=CancelAfterFirstCheck(),
        )

    expected = [{"symbol": "A", "signal_date": str(days[19]), "signal_id": EXIT_ID}]
    assert result.stats["unexecuted_exit_intents"] == expected
    assert result.stats["unexecuted_exit_intent_count"] == 1
    valuation, = result.stats["terminal_valuations"]
    assert valuation["unexecuted_exit_intents"] == expected
    assert valuation["valuation_date"] == str(days[19])
    assert valuation["price_source_date"] == str(days[19])
    assert valuation["valuation_price"] == 12.0
    assert valuation["pending_exit_reason"] is None
    assert valuation["pending_exit_signal_date"] is None
    assert valuation["pending_exit_signal_id"] is None
    assert valuation["blocked_exit_days"] == 0
    assert result.stats["pending_exit_positions"] == 0
    assert result.stats["execution"]["pending_exit"] == 0
    assert result.equity_curve[-1]["value"] == 1300.0
    assert result.equity_curve[-1]["cash"] == 100.0
    assert result.equity_curve[-1]["positions"] == 1
    assert result.trades == []
