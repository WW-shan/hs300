"""Nominal prices remain available when minute strategies consume adjusted bars."""
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import polars as pl
import pytest

from app.backtest.minute_replay import MinuteSignalReplayer
from app.repository import KlineRepository
from app.services.minute_adjust import mark_minute_basis_raw
from app.services.screener import ScreenerService
from app.strategy.engine import StrategyEngine

DAY = date(2026, 3, 5)
SYMBOL = "600001.SH"


def _setup(tmp_path: Path, *, migrated=True, complete=True):
    repo = KlineRepository(SimpleNamespace(data_dir=tmp_path))
    repo._instruments_cache = pl.DataFrame({"symbol": [SYMBOL], "name": ["正常股"]})
    # Cache has a completed prior day and today's enriched snapshot.
    panel = pl.DataFrame({
        "date": [DAY - timedelta(days=1), DAY], "symbol": [SYMBOL] * 2,
        "name": ["正常股"] * 2, "close": [5.0, 5.25],
        "raw_close": [10.0, 10.5], "total_shares": [2e8] * 2,
        "float_shares": [1e8] * 2, "amount": [1e8] * 2,
    })
    repo._enriched_history_cache = pl.concat([panel.head(1).with_columns(date=pl.lit(DAY - timedelta(days=150))), panel])
    close = [10.0, 10.5] if migrated else [5.0, 5.25]
    bars = pl.DataFrame({
        "symbol": [SYMBOL] * 2,
        "datetime": [datetime(2026, 3, 5, 9, 31), datetime(2026, 3, 5, 15)],
        **{c: close for c in ("open", "high", "low", "close")},
        "volume": [1e5] * 2, "amount": [1e8, 1.05e8],
    })
    if migrated:
        mark_minute_basis_raw(tmp_path)
    minute_path = tmp_path / "kline_minute" / f"date={DAY}" / "part.parquet"
    minute_path.parent.mkdir(parents=True)
    bars.head(2 if complete else 1).write_parquet(minute_path)
    daily_path = tmp_path / "kline_daily" / f"date={DAY}" / "part.parquet"
    daily_path.parent.mkdir(parents=True)
    pl.DataFrame({"symbol": [SYMBOL], "close": [10.5]}).write_parquet(daily_path)
    (tmp_path / "adj_factor").mkdir()
    pl.DataFrame({"symbol": [SYMBOL], "trade_date": [DAY + timedelta(days=1)], "ex_factor": [2.0]}).write_parquet(tmp_path / "adj_factor" / "part.parquet")
    (tmp_path / "first.py").write_text('''import polars as pl
META = {"id": "first", "name": "first", "asset_types": ["stock"],
        "timeframes": ["1m"], "daily_history_bars": 1}
EXECUTION_BACKEND = "minute_filter"
def filter_minute_history(df, params, *, daily=None):
    rows = df.group_by("symbol").agg(
        close=pl.col("close").first(), last_datetime=pl.col("datetime").first(),
    )
    return rows.drop("last_datetime") if params.get("omit_time") else rows
''', encoding="utf-8")
    return repo, panel, StrategyEngine(strategy_dirs=[tmp_path])


def _screen(repo, panel, engine):
    return ScreenerService(repo).build_strategy_context(
        engine, DAY, ["first"], timeframe="1m", current=panel.tail(1),
    )


@pytest.mark.parametrize("migrated", [True, False])
@pytest.mark.parametrize("config, expected", [
    ({"price_min": 7.0}, 1), ({"price_max": 7.0}, 0),
    ({"market_cap_min": 1.5e9}, 1), ({"float_cap_min": 1.03e9}, 0),
])
def test_minute_price_and_cap_use_raw_trigger_quote_in_screener_and_qfq_replay(tmp_path, migrated, config, expected):
    repo, panel, engine = _setup(tmp_path, migrated=migrated)
    overrides = {"basic_filter": config}
    context = _screen(repo, panel, engine)
    screen = engine.run("first", context, overrides=overrides)
    replay = MinuteSignalReplayer(SimpleNamespace(repo=repo), engine).replay(
        engine.get("first"), panel=panel, start=DAY, end=DAY,
        params={}, overrides=overrides, price_basis="qfq",
    )
    assert (screen.total, replay.strategy_matches, len(replay.hits)) == (expected,) * 3
    if expected:
        assert (screen.rows[0]["close"], screen.rows[0]["raw_close"]) == (5.0, 10.0)
        assert replay.hits[0].trigger_time == "09:31"
        assert replay.hits[0].entry_price == 5.0


def test_minute_screener_uses_prior_completed_snapshot_for_enriched_filters(tmp_path):
    repo, panel, engine = _setup(tmp_path)
    current = panel.tail(1).with_columns(amount=pl.lit(1e10), turnover_rate=pl.lit(99.0))
    ctx = ScreenerService(repo).build_strategy_context(engine, DAY, ["first"], timeframe="1m", current=current)
    assert ctx.daily_history["date"].to_list() == [DAY - timedelta(days=150), DAY - timedelta(days=1)]
    assert engine.run("first", ctx, overrides={"basic_filter": {"amount_min": 1e9}}).total == 0


def test_partial_legacy_day_cannot_use_last_available_bar_as_closing_anchor(tmp_path):
    repo, panel, engine = _setup(tmp_path, migrated=False, complete=False)
    ctx = _screen(repo, panel, engine)
    result = engine.run("first", ctx, overrides={"basic_filter": {"market_cap_min": 1e8}})
    assert result.total == 0
    cfg = {"price_max": 7.0, "market_cap_min": None}
    # 缺收盘锚点时无法还原触发原价，复权价 5 元不能用于判断 7 元上限。
    assert engine.run("first", ctx, overrides={"basic_filter": cfg}).total == 0


def test_missing_trigger_time_cannot_borrow_a_later_quote_for_cap(tmp_path):
    repo, panel, engine = _setup(tmp_path)
    ctx = _screen(repo, panel, engine)
    ctx.history = ctx.history.with_columns(raw_close=pl.Series([10.0, 10.5]))
    result = engine.run("first", ctx, params={"omit_time": True}, overrides={"basic_filter": {"market_cap_min": 2.05e9}})
    assert result.total == 0


def test_screener_overlays_pending_quotes_but_replay_reads_only_persisted_prices(tmp_path):
    repo, panel, engine = _setup(tmp_path)
    first = repo.get_minute_for_backtest([SYMBOL], [DAY]).head(1).with_columns(close=pl.lit(10.2))
    repo.stage_stock_minutes(DAY, first, True)
    ctx = _screen(repo, panel, engine)
    overrides = {"basic_filter": {"price_min": 10.1}}
    screen = engine.run("first", ctx, overrides=overrides)
    replay = MinuteSignalReplayer(SimpleNamespace(repo=repo), engine).replay(
        engine.get("first"), panel=panel, start=DAY, end=DAY, params={}, overrides=overrides, price_basis="qfq",
    )
    assert (screen.total, replay.strategy_matches) == (1, 0)
    assert screen.rows[0]["raw_close"] == 10.2


@pytest.mark.parametrize("replay", [False, True])
def test_strategy_reader_retries_if_minute_basis_changes_during_read(tmp_path, monkeypatch, replay):
    repo, panel, engine = _setup(tmp_path, migrated=False)
    read = repo._read_minute_dates

    def migrate(*args, **kwargs):
        bars = read(*args, **kwargs)
        path = tmp_path / "kline_minute" / f"date={DAY}" / "part.parquet"
        bars.with_columns(pl.col("close") * 2).write_parquet(path)
        mark_minute_basis_raw(tmp_path)
        monkeypatch.setattr(repo, "_read_minute_dates", read)
        return bars

    monkeypatch.setattr(repo, "_read_minute_dates", migrate)
    if replay:
        inputs = MinuteSignalReplayer(SimpleNamespace(repo=repo), engine).inputs(
            engine.get("first"), panel=panel, minute_days=[DAY], params={}, overrides={},
        )
        bars = inputs["load_day"](DAY)
    else:
        bars = _screen(repo, panel, engine).history
    assert bars["close"].to_list() == [5.0, 5.25]
    assert bars["raw_close"].to_list() == [10.0, 10.5]
