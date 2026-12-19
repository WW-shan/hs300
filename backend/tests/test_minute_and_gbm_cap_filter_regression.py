from __future__ import annotations

from datetime import date, datetime
from types import SimpleNamespace

import numpy as np
import polars as pl
from tivelo_backtest.research.matrix import LEGACY_PRICE_SCALE

from app.backtest.minute_replay import MinuteSignalReplayer
from app.backtest.synthetic_gbm import (
    SyntheticMarket,
    SyntheticPathSpec,
    build_project_market,
    build_synthetic_panel,
)
from app.strategy.engine import StrategyDataContext, StrategyEngine


def test_minute_market_cap_uses_unadjusted_minute_close(tmp_path) -> None:
    (tmp_path / "minute_cap.py").write_text(
        "import polars as pl\n"
        'META = {"id": "minute_cap", "name": "minute cap", '
        '"asset_types": ["stock"], "timeframes": ["1m"]}\n'
        'EXECUTION_BACKEND = "minute_filter"\n'
        "def filter_minute_history(df, params):\n"
        "    return df.group_by(\"symbol\").agg(\n"
        "        close=pl.col(\"close\").last(),\n"
        "        amount=pl.col(\"amount\").last(),\n"
        "        last_datetime=pl.col(\"datetime\").last(),\n"
        "    )\n",
        encoding="utf-8",
    )
    engine = StrategyEngine(strategy_dirs=[tmp_path])
    symbol = "600001.SH"
    timestamp = datetime(2026, 12, 18, 9, 35)
    context = StrategyDataContext(
        asset_type="stock",
        timeframe="1m",
        as_of=date(2026, 12, 18),
        current=pl.DataFrame(
            {
                "symbol": [symbol],
                "name": ["正常股"],
                "raw_close": [1.0],
                "total_shares": [100_000_000.0],
                "float_shares": [50_000_000.0],
            }
        ),
        history=pl.DataFrame(
            {
                "symbol": [symbol],
                "datetime": [timestamp],
                "close": [10.0],
                "amount": [50_000_000.0],
            }
        ),
    )

    result = engine.run("minute_cap", context)

    assert result.total == 1
    assert result.rows[0]["symbol"] == symbol


def test_hfq_minute_replay_filters_market_cap_on_unadjusted_minute_close(tmp_path) -> None:
    trade_day = date(2026, 12, 18)
    previous_day = date(2026, 12, 17)
    symbol = "600001.SH"
    minute_timestamp = datetime(2026, 12, 18, 9, 35)
    (tmp_path / "minute_cap.py").write_text(
        "import polars as pl\n"
        'META = {"id": "minute_cap", "name": "minute cap", '
        '"asset_types": ["stock"], "timeframes": ["1m"]}\n'
        'EXECUTION_BACKEND = "minute_filter"\n'
        "def filter_minute_history(df, params):\n"
        "    return df.group_by(\"symbol\").agg(\n"
        "        close=pl.col(\"close\").last(),\n"
        "        amount=pl.col(\"amount\").last(),\n"
        "        last_datetime=pl.col(\"datetime\").last(),\n"
        "    )\n",
        encoding="utf-8",
    )

    class Repository:
        def list_minute_dates(self, start, end, asset_type):
            return [trade_day]

        def get_minute_for_backtest(self, symbols, dates, asset_type):
            return pl.DataFrame(
                {
                    "symbol": [symbol],
                    "datetime": [minute_timestamp],
                    "open": [10.0],
                    "high": [10.0],
                    "low": [10.0],
                    "close": [10.0],
                    "volume": [100.0],
                    "amount": [1_000_000_000.0],
                }
            )

    class RecordingStrategyEngine:
        history = None

        def __init__(self):
            self.engine = StrategyEngine(strategy_dirs=[tmp_path])

        def run(self, strategy_id, context, pool, params, overrides):
            self.history = context.history
            return self.engine.run(strategy_id, context, pool, params, overrides)

    strategy_engine = RecordingStrategyEngine()
    strategy = strategy_engine.engine.get("minute_cap")
    panel = pl.DataFrame(
        {
            "date": [previous_day, trade_day],
            "symbol": [symbol, symbol],
            "name": ["正常股", "正常股"],
            "open": [10.0, 10.0],
            "high": [10.0, 10.0],
            "low": [10.0, 10.0],
            "close": [10.0, 10.0],
            "raw_close": [10.0, 10.0],
            "total_shares": [200_000_000.0, 200_000_000.0],
            "float_shares": [100_000_000.0, 100_000_000.0],
            LEGACY_PRICE_SCALE: [1.0, 0.1],
        }
    )

    result = MinuteSignalReplayer(
        SimpleNamespace(repo=Repository()), strategy_engine
    ).replay(
        strategy,
        panel=panel,
        start=trade_day,
        end=trade_day,
        params={},
        overrides={"basic_filter": {"price_min": 0.0, "amount_min": 0.0}},
        symbols=[symbol],
        price_basis="hfq",
    )

    assert result.replayed_days == 1
    assert result.strategy_matches == 1
    assert len(result.hits) == 1
    assert strategy_engine.history is not None
    assert strategy_engine.history["close"].item() == 1.0
    assert strategy_engine.history["raw_close"].item() == 10.0


def test_synthetic_market_cap_fields_are_realistic_without_random_draws() -> None:
    close = np.array([[10.0, 15.0], [11.0, 16.0]], dtype=np.float32)
    volume = np.array([[1_000_000.0, 1_200_000.0], [1_300_000.0, 1_100_000.0]])
    turnover_rate = np.array([[5.0, 4.0], [4.0, 6.0]], dtype=np.float32)
    arrays = {
        "open": close.copy(),
        "high": close.copy(),
        "low": close.copy(),
        "close": close.copy(),
        "volume": volume.copy(),
        "amount": close * volume,
        "turnover_rate": turnover_rate.copy(),
    }
    score = np.full(close.shape, 50.0, dtype=np.float32)
    market = SyntheticMarket(
        spec=SyntheticPathSpec("neutral", beta=0.0, path_id=0),
        dates=(date(2024, 1, 2), date(2024, 1, 3)),
        symbols=("000001.SZ", "000002.SZ"),
        industries={"000001.SZ": "银行", "000002.SZ": "银行"},
        **arrays,
        scores={"signal": score.copy()},
        signal_seed=0,
        realized_equal_weight_return=0.0,
        realized_equal_weight_volatility=0.0,
    )
    random_state = np.random.get_state()

    panel = build_synthetic_panel(market)
    matrix = build_project_market(market)

    state_after = np.random.get_state()
    assert random_state[0] == state_after[0]
    np.testing.assert_array_equal(random_state[1], state_after[1])
    assert random_state[2:] == state_after[2:]
    for name, values in arrays.items():
        np.testing.assert_array_equal(getattr(market, name), values)
    expected_shares = np.maximum(
        2e8,
        (volume.ravel() * 100.0)
        / np.maximum(turnover_rate.ravel() / 100.0, 1e-4),
    ).astype(np.float32)
    for name in ("raw_close", "total_shares", "float_shares"):
        assert name in matrix.fields
        assert name in panel.columns
    np.testing.assert_array_equal(panel["raw_close"].to_numpy(), close.ravel())
    np.testing.assert_array_equal(panel["float_shares"].to_numpy(), expected_shares)
    np.testing.assert_array_equal(panel["total_shares"].to_numpy(), expected_shares)
    assert np.isfinite(expected_shares).all()
    assert (expected_shares > 0).all()
    assert (panel["raw_close"].to_numpy() * expected_shares > 1e9).all()
