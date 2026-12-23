"""分钟K精确成交按回测资产类型路由分钟分区 (CONTRIBUTING §3.3)。

回测页可选 ETF + 「高精度」(minute_fill)。撮合层读分钟K时:
  - 全量模式 (_simulate_independent_matrix) 写死 asset_type="stock";
  - 持仓模式 (_simulate_portfolio_matrix) 按代码格式猜 (".SH" 且 "5" 开头才算 ETF),
    深市 ETF (159xxx.SZ) 被当成股票。
两条路径都去股票分钟分区找 ETF 的分钟K, 找不到就静默退回日K价成交,
「高精度」对 ETF 不生效且无任何提示。
"""
from __future__ import annotations

from contextlib import closing
from datetime import date, datetime, timedelta

import polars as pl
import pytest

from app.backtest.engine import BacktestEngine, MatcherConfig
from app.backtest.strategy import StrategyBacktestConfig, StrategyBacktestService
from app.repository import DataStore, KlineRepository
from app.strategy.engine import StrategyDef

START = date(2024, 1, 1)
DAILY_OPEN = 11.0
MINUTE_VWAP = 10.5


@pytest.fixture(autouse=True)
def _migrated_signal_definitions(monkeypatch):
    """注入迁移自内置的信号定义 (信号列定义驱动, 不依赖运行目录)。"""
    from tests.signal_seeds import install_pipeline_caches

    install_pipeline_caches(monkeypatch)


class _MinuteRepo:
    """只在 ETF 分钟分区里有数据 (与真实仓库按资产类型分开存储一致)。"""

    def __init__(self) -> None:
        self.asset_types: list[str] = []

    def get_index_daily(self, *args, **kwargs) -> pl.DataFrame:
        return pl.DataFrame()

    def get_minute_by_dates(self, symbols, dates, asset_type="stock"):
        self.asset_types.append(asset_type)
        if asset_type != "etf":
            return pl.DataFrame()
        day = START + timedelta(days=1)
        return pl.DataFrame({
            "symbol": [symbols[0], symbols[0]],
            "datetime": [datetime.combine(day, datetime.min.time()).replace(hour=9, minute=31),
                         datetime.combine(day, datetime.min.time()).replace(hour=9, minute=32)],
            "open": [10.4, 10.6],
            "high": [10.5, 10.7],
            "low": [10.3, 10.5],
            "close": [10.4, 10.6],
            "volume": [100.0, 100.0],
            # 契约口径: amount(元) = 价 x volume(手) x 100 股 (#387)
            "amount": [10.4 * 100.0 * 100, 10.6 * 100.0 * 100],
        })


def _panel(symbol: str) -> pl.DataFrame:
    rows = []
    for i, price in enumerate([10.0, DAILY_OPEN, 12.0]):
        rows.append({
            "symbol": symbol, "name": symbol, "date": START + timedelta(days=i),
            "open": price, "high": price, "low": price, "close": price,
            "volume": 1_000, "amount": 1e6,
            "signal_limit_up": False, "signal_limit_down": False,
        })
    return pl.DataFrame(rows).sort(["symbol", "date"])


def _strategy() -> StrategyDef:
    return StrategyDef(
        meta={"id": "etf_test", "name": "etf_test", "scoring": {}, "params": [], "limit": 100,
              "asset_types": ["stock", "etf"]},
        basic_filter={},
        entry_signals=[],
        exit_signals=[],
        stop_loss=None,
        trailing_stop=None,
        trailing_take_profit_activate=None,
        trailing_take_profit_drawdown=None,
        max_hold_days=1,
        filter_fn=lambda df, params: pl.col("date") == START,
        filter_history_fn=None,
        lookback_days=1,
        source="custom",
        file_path=None,
    )


class _StrategyEngineStub:
    def get(self, strategy_id: str) -> StrategyDef:
        return _strategy()


@pytest.mark.parametrize(
    ("mode", "symbol"),
    [
        ("position", "159915.SZ"),
        ("full", "159915.SZ"),
        ("full", "510300.SH"),
    ],
    ids=["position-sz-etf", "full-sz-etf", "full-sh-etf"],
)
def test_etf_minute_fill_reads_etf_minute_partition(mode, symbol):
    repo = _MinuteRepo()
    engine = BacktestEngine(repo=repo)  # type: ignore[arg-type]
    panel = _panel(symbol)
    engine.load_panel_for_backtest = lambda symbols, s, e, plan, asset_type="stock": panel  # type: ignore[method-assign]
    service = StrategyBacktestService(engine=engine, strategy_engine=_StrategyEngineStub())

    result = service.run(StrategyBacktestConfig(
        strategy_id="etf_test",
        symbols=[symbol],
        start=START,
        end=START + timedelta(days=2),
        mode=mode,
        matching="open_t+1",
        fees_pct=0,
        slippage_bps=0,
        holding_days=1,
        max_positions=1,
        asset_type="etf",
        minute_fill=True,
    ))

    assert result.error is None
    assert repo.asset_types and set(repo.asset_types) == {"etf"}
    assert len(result.trades) == 1
    assert result.trades[0]["entry_price"] == pytest.approx(MINUTE_VWAP)  # 分钟 VWAP, 不是日K开盘 11.0


@pytest.fixture
def minute_engine(tmp_path, monkeypatch):
    monkeypatch.setattr("app.config.settings.data_dir", tmp_path)
    with closing(DataStore(tmp_path)) as store:
        yield BacktestEngine(KlineRepository(store))


def _minute_file(tmp_path, offset, price, *, symbol="159915.SZ"):
    day = START + timedelta(days=offset)
    path = tmp_path / f"kline_etf_minute/date={day}/part.parquet"
    path.parent.mkdir(exist_ok=True, parents=True)
    pl.DataFrame({
        "symbol": [symbol], "datetime": [datetime.combine(day, datetime.min.time()).replace(hour=9, minute=31)],
        "open": [price], "high": [price], "low": [price], "close": [price],
        "volume": [100.0], "amount": [price * 10_000],
    }).write_parquet(path)
    return path


def _run_etf(minute_engine, mode):
    symbol = "159915.SZ"
    panel = _panel(symbol)
    # 全量模式在 2 日结束，3 日到期卖出。4 日仅作观察缓冲，没有分钟分区。
    panel = pl.concat([panel, panel.tail(1).with_columns(date=pl.lit(START + timedelta(days=3)))])
    minute_engine.load_panel_for_backtest = lambda *a, **kw: panel
    service = StrategyBacktestService(engine=minute_engine, strategy_engine=_StrategyEngineStub())
    return service.run(StrategyBacktestConfig(
        strategy_id="etf_test", symbols=[symbol], start=START,
        end=START + timedelta(days=1 if mode == "full" else 2), mode=mode,
        matching="open_t+1", fees_pct=0, slippage_bps=0, holding_days=1,
        max_positions=1, asset_type="etf", minute_fill=True,
    ))


@pytest.mark.parametrize("mode", ["position", "full"])
@pytest.mark.parametrize("offset", [1, 2], ids=["entry", "max-hold"])
@pytest.mark.parametrize("damage", ["missing", "corrupt"])
def test_required_minute_partition_cannot_fall_back_to_daily(tmp_path, minute_engine, mode, offset, damage):
    files = {i: _minute_file(tmp_path, i, 9.5 + i) for i in (1, 2)}
    if damage == "missing":
        files[offset].unlink()
    else:
        files[offset].write_bytes(b"broken parquet")
    result = _run_etf(minute_engine, mode)
    assert result.error and str(START + timedelta(days=offset)) in result.error
    assert "分钟" in result.error and not result.trades


@pytest.mark.parametrize("mode", ["position", "full"])
def test_max_hold_uses_actual_exit_day_without_requiring_unused_buffer(tmp_path, minute_engine, mode):
    _minute_file(tmp_path, 1, MINUTE_VWAP)
    _minute_file(tmp_path, 2, 11.5)
    result = _run_etf(minute_engine, mode)
    assert result.error is None
    trade, = result.trades
    assert (trade["entry_price"], trade["exit_price"], trade["exit_reason"]) == (MINUTE_VWAP, 11.5, "max_hold")


@pytest.mark.parametrize("method", ["simulate_portfolio", "simulate_independent_candidates"])
def test_minutes_not_required_for_close_only_or_suspended_or_no_position(minute_engine, method):
    panel = _panel("159915.SZ")
    run = getattr(minute_engine, method)
    entries = pl.Series([True, False, False])
    exits = pl.Series([False, True, False])
    config = MatcherConfig(asset_type="etf", minute_fill=True, matching="close_t")
    trade, = run(panel, entries, exits, config).trades
    assert (trade.entry_price, trade.exit_price) == (10.0, DAILY_OPEN)
    config = MatcherConfig(asset_type="etf", minute_fill=True, matching="open_t+1")
    assert not run(panel, None, exits, config).trades
    stopped = panel.with_columns(volume=pl.lit(0))
    assert not run(stopped, entries, exits, config).trades


@pytest.mark.parametrize("method", ["simulate_portfolio", "simulate_independent_candidates"])
def test_pending_exit_loads_raw_minutes_once_per_day_for_all_symbols(method):
    from tivelo_backtest.research.matrix import LEGACY_PRICE_SCALE

    symbols = ["159915.SZ", "510300.SH"]
    calls = []

    class RawRepo:
        def get_minute_for_backtest(self, requested, dates, asset_type):
            calls.append((set(requested), dates, asset_type))
            return pl.DataFrame([
                {"symbol": symbol, "datetime": datetime.combine(day, datetime.min.time()),
                 "open": 5.0, "high": 6.0, "low": 4.0, "close": 5.75 if day == START + timedelta(days=3) else 5.25}
                for symbol in requested for day in dates
            ])

    panel = pl.concat([_panel(symbol) for symbol in symbols])
    extra = panel.filter(pl.col("date") == START + timedelta(days=2)).with_columns(
        date=pl.lit(START + timedelta(days=3)),
    )
    panel = pl.concat([panel, extra]).sort("symbol", "date").with_columns(
        pl.when(pl.col("date") == START + timedelta(days=2)).then(0).otherwise(1000).alias("volume"),
        pl.lit(2.0).alias(LEGACY_PRICE_SCALE),
    )
    run = getattr(BacktestEngine(repo=RawRepo()), method)
    result = run(panel, panel["date"] == START, None, MatcherConfig(
        asset_type="etf", minute_fill=True, matching="open_t+1", max_hold_days=1, max_positions=2,
        slippage_bps=0, fees_pct=0,
    ))
    assert calls == [(set(symbols), [START + timedelta(days=i)], "etf") for i in (1, 3)]
    assert len(result.trades) == 2
    assert {(trade.entry_price, trade.exit_price, trade.blocked_exit_days) for trade in result.trades} == {
        (5.25, 5.75, 1)
    }


@pytest.mark.parametrize("method", ["simulate_portfolio", "simulate_independent_candidates"])
def test_risk_price_does_not_require_scheduled_exit_minutes(minute_engine, method):
    panel = _panel("159915.SZ").with_columns(
        pl.when(pl.col("date") == START + timedelta(days=1)).then(8.).otherwise(pl.col("low")).alias("low")
    )
    result = getattr(minute_engine, method)(panel, panel["date"] == START, None, MatcherConfig(
        asset_type="etf", minute_fill=True, entry_fill="close_t", exit_fill="open_t+1", max_hold_days=1,
        stop_loss_pct=0.1, slippage_bps=0, fees_pct=0,
    ))
    trade, = result.trades
    assert (trade.exit_reason, trade.exit_price) == ("stop_loss", 9.0)


def test_missing_symbol_with_valid_market_partition_stays_distinct_from_missing_market(tmp_path, minute_engine):
    _minute_file(tmp_path, 1, 10.5, symbol="510300.SH")
    _minute_file(tmp_path, 2, 11.5)
    result = _run_etf(minute_engine, "full")
    assert result.error is None
    trade, = result.trades
    assert (trade["entry_price"], trade["exit_price"]) == (DAILY_OPEN, 11.5)


def test_nonfinite_price_for_actual_fill_is_not_a_daily_fallback(tmp_path, minute_engine):
    _minute_file(tmp_path, 1, float("nan"))
    _minute_file(tmp_path, 2, 11.5)
    result = _run_etf(minute_engine, "position")
    assert result.error and "2024-01-02" in result.error and not result.trades


@pytest.mark.parametrize("method", ["simulate_portfolio", "simulate_independent_candidates"])
def test_unused_exit_in_same_batch_does_not_require_a_partition(tmp_path, minute_engine, method):
    _minute_file(tmp_path, 1, MINUTE_VWAP)
    panel = _panel("159915.SZ")
    result = getattr(minute_engine, method)(panel, panel["date"] == START, pl.Series([True, True, False]), MatcherConfig(
        asset_type="etf", minute_fill=True, entry_fill="close_t", exit_fill="open_t+1",
    ))
    trade, = result.trades
    assert (trade.exit_reason, trade.exit_price) == ("signal", MINUTE_VWAP)


@pytest.mark.parametrize("method", ["simulate_portfolio", "simulate_independent_candidates"])
def test_terminal_exit_with_no_signal_reads_only_the_last_session(tmp_path, minute_engine, method):
    _minute_file(tmp_path, 2, 11.5)
    panel = _panel("159915.SZ")
    result = getattr(minute_engine, method)(panel, panel["date"] == START, None, MatcherConfig(
        asset_type="etf", minute_fill=True, entry_fill="close_t", exit_fill="open_t+1",
    ))
    trade, = result.trades
    assert (trade.exit_reason, trade.exit_price) == ("end", 11.5)


def test_malformed_idle_placeholder_cannot_override_valid_ohlc(tmp_path, minute_engine):
    path = _minute_file(tmp_path, 1, MINUTE_VWAP)
    bars = pl.read_parquet(path)
    idle = bars.with_columns(
        pl.col("datetime") + pl.duration(minutes=1),
        *(pl.lit(0.).alias(col) for col in ("open", "high", "low", "close", "volume", "amount")),
    )
    pl.concat([bars, idle]).write_parquet(path)
    _minute_file(tmp_path, 2, 11.5)
    result = _run_etf(minute_engine, "position")
    assert result.error is None
    trade, = result.trades
    assert trade["entry_price"] == MINUTE_VWAP


@pytest.mark.parametrize("method", ["simulate_portfolio", "simulate_independent_candidates"])
def test_next_minute_distinguishes_absent_day_from_no_next_bar(tmp_path, minute_engine, method):
    from app.backtest.engine import MinuteFillDataError

    panel = _panel("159915.SZ")
    entries = panel["date"] == START
    exits = panel["date"] == START + timedelta(days=1)
    run = getattr(minute_engine, method)
    config = MatcherConfig(asset_type="etf", minute_fill=True, entry_fill="close_t", exit_fill="signal_next_minute")
    with pytest.raises(MinuteFillDataError, match="2024-01-02"):
        run(panel, entries, exits, config)
    _minute_file(tmp_path, 1, MINUTE_VWAP)
    trade, = run(panel, entries, exits, config).trades
    assert (trade.exit_price, trade.blocked_exit_days) == (12., 1)


def test_unselected_candidate_with_invalid_minutes_does_not_block_portfolio(tmp_path, minute_engine):
    path = _minute_file(tmp_path, 1, MINUTE_VWAP)
    good = pl.read_parquet(path)
    other = good.with_columns(symbol=pl.lit("510300.SH"), close=pl.lit(float("nan")))
    pl.concat([good, other]).write_parquet(path)
    panel = pl.concat([_panel("159915.SZ"), _panel("510300.SH")]).with_columns(
        pl.when(pl.col("symbol") == "159915.SZ").then(2.).otherwise(1.).alias("score"),
    )
    trade, = minute_engine.simulate_portfolio(panel, panel["date"] == START, None, MatcherConfig(
        asset_type="etf", minute_fill=True, entry_fill="open_t+1", exit_fill="close_t", max_positions=1,
    )).trades
    assert (trade.symbol, trade.entry_price) == ("159915.SZ", MINUTE_VWAP)


def test_invalid_turnover_does_not_create_zero_or_infinite_fill():
    import numpy as np

    for bad in (float("inf"), float("-inf"), -100.0):
        arr = np.array([[10.5, 10.5, 10.5, 10.5, bad, 105000.0]], dtype=np.float64)
        assert BacktestEngine._resolve_minute_fill(arr, None, "buy") == pytest.approx(10.5)
        arr = np.array([[10.5, 10.5, 10.5, 10.5, 100.0, bad]], dtype=np.float64)
        assert BacktestEngine._resolve_minute_fill(arr, None, "buy") == pytest.approx(10.5)


@pytest.mark.parametrize("volume,amount", [
    (-1., 1000.), (1., -1000.), (float("nan"), 1000.), (1., float("nan")), (0., 1000.), (1., 0.),
])
def test_invalid_turnover_with_valid_bars_does_not_bias_vwap(volume, amount):
    import numpy as np

    arr = np.array([
        [10., 10., 10., 10., 10., 10000.],
        [10.5, 10.5, 10.5, 10.5, volume, amount],
    ])
    assert BacktestEngine._resolve_minute_fill(arr, None, "sell") == pytest.approx(10.5)


@pytest.mark.parametrize("empty", [0., float("nan")])
def test_empty_turnover_pair_is_ignored_by_vwap(empty):
    import numpy as np

    arr = np.array([
        [10., 10., 10., 10., 10., 10000.],
        [10.5, 10.5, 10.5, 10.5, empty, empty],
    ])
    assert BacktestEngine._resolve_minute_fill(arr, None, "buy") == pytest.approx(10.)
