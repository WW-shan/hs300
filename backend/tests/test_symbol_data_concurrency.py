"""同标的补齐与分时读取跨窗口共享执行，更新广播给所有订阅者。"""
import asyncio
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from types import SimpleNamespace
from unittest.mock import Mock

import polars as pl
import pytest

from app.api import kline
from app.services import daily_bootstrap, kline_sync
from app.services.quote_service import QuoteService
from app.tickflow.capabilities import CapabilitySet
from app.tickflow.repository import DataStore, KlineRepository


def test_same_minute_sync_executes_once_and_notifies_both_windows(tmp_path, monkeypatch):
    repo = KlineRepository(DataStore(tmp_path))
    repo.save_etf_instruments(pl.DataFrame({"symbol": ["159558.SZ"]}))
    quotes = QuoteService()
    subscribers = [quotes.subscribe(), quotes.subscribe()]
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
        repo=repo, capabilities=CapabilitySet(), quote_service=quotes,
    )))
    entered, release = threading.Event(), threading.Event()
    calls = []

    def sync(*args, **kwargs):
        calls.append(1)
        entered.set()
        assert release.wait(3)
        return 2

    monkeypatch.setattr(kline, "_minute_allowed", lambda _: True)
    monkeypatch.setattr(kline_sync, "sync_and_persist_minute", sync)
    monkeypatch.setattr("app.jobs.daily_pipeline._refresh_single_view", lambda *a: None)

    async def check():
        first = asyncio.create_task(kline.sync_minute_single(request, {"symbol": "159558.SZ", "days": 10}))
        assert await asyncio.to_thread(entered.wait, 3)
        second = asyncio.create_task(kline.sync_minute_single(request, {"symbol": "159558.SZ", "days": 10}))
        await asyncio.sleep(0.05)
        release.set()
        return await asyncio.gather(first, second)

    results = asyncio.run(check())
    assert [r["rows"] for r in results] == [2, 2]
    assert len(calls) == 1
    assert all("minute" in sub.pop()["data_updated"] for sub in subscribers)


def test_same_live_minute_read_is_shared(monkeypatch):
    entered, release = threading.Event(), threading.Event()
    calls = []

    def fetch(*args, **kwargs):
        calls.append(1)
        entered.set()
        assert release.wait(3)
        return pl.DataFrame({"symbol": ["159558.SZ"], "close": [1.0]}), False

    monkeypatch.setattr(kline_sync, "_try_custom_minute", fetch)
    capset = CapabilitySet()
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(kline_sync.fetch_minute_single, "159558.SZ", date(2026, 11, 5), "etf", capset=capset)
        assert entered.wait(3)
        second = pool.submit(kline_sync.fetch_minute_single, "159558.SZ", date(2026, 11, 5), "etf", capset=capset)
        threading.Event().wait(0.05)
        release.set()
        assert first.result(3).equals(second.result(3))
    assert len(calls) == 1


@pytest.mark.parametrize("already_local", [True, False], ids=["before-fetch", "during-fetch"])
def test_stock_preparation_prefers_local_bars_while_market_cache_is_cold(tmp_path, monkeypatch, already_local):
    repo = KlineRepository(DataStore(tmp_path))
    symbol, day = "000001.SZ", date(2026, 11, 5)
    local = pl.DataFrame({
        "symbol": [symbol], "date": [day], "open": [10.0], "high": [11.0], "low": [9.0],
        "close": [11.0], "volume": [100.0], "amount": [1100.0],
    })
    if already_local:
        repo.append_enriched(local)

    def fetch(*args, **kwargs):
        # 模拟另一个同步任务在上游返回前发布了更新的本地行情。
        repo.append_enriched(local)
        yield local.with_columns(pl.lit(10.0).alias("close"))

    upstream = Mock(side_effect=fetch)
    monkeypatch.setattr(kline_sync, "iter_daily_frames", upstream)
    bars = daily_bootstrap.ensure_history(repo, CapabilitySet(), symbol, "stock", day, day)
    assert bars["close"].to_list() == [11.0]
    assert upstream.call_count == (0 if already_local else 1)


@pytest.mark.parametrize(("symbol", "asset_type"), [("000001.SZ", "stock"), ("159558.SZ", "etf")])
def test_list_and_detail_share_daily_preparation_and_notify_every_window(tmp_path, monkeypatch, symbol, asset_type):
    repo = KlineRepository(DataStore(tmp_path))
    if asset_type == "etf":
        repo.save_etf_instruments(pl.DataFrame({"symbol": [symbol]}))
    capset = CapabilitySet()
    quotes = QuoteService()
    subscribers = [quotes.subscribe(), quotes.subscribe()]
    entered, release = threading.Event(), threading.Event()
    calls = []
    day = date(2026, 11, 5)

    def fetch(*args, **kwargs):
        calls.append(1)
        entered.set()
        assert release.wait(3)
        yield pl.DataFrame({
            "symbol": [symbol], "date": [day], "open": [1.0], "high": [1.0], "low": [1.0],
            "close": [1.0], "volume": [100.0], "amount": [100.0],
        })

    monkeypatch.setattr(kline_sync, "iter_daily_frames", fetch)
    monkeypatch.setattr(kline_sync, "fetch_adj_factor_single", lambda *a, **kw: pl.DataFrame())
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(daily_bootstrap.prepare, repo, capset, [symbol], day, on_updated=quotes.notify_data_updated)
        assert entered.wait(3)
        second = pool.submit(daily_bootstrap.ensure_history, repo, capset, symbol, asset_type, date(2026, 10, 5), day,
                             on_updated=quotes.notify_data_updated)
        threading.Event().wait(0.05)
        release.set()
        assert first.result(3)[0]["status"] == "ready"
        assert second.result(3).height == 1
    assert len(calls) == 1
    assert all("daily" in sub.pop()["data_updated"] for sub in subscribers)


@pytest.mark.parametrize("route", ["detail", "watchlist"])
def test_daily_preparation_must_not_repopulate_after_reset(tmp_path, monkeypatch, route):
    from contextlib import closing

    from app.repository.store import advance_reset_revision

    day = date(2026, 11, 5)
    symbols = ["000001.SZ", "000002.SZ"]
    ensure = daily_bootstrap.ensure_history
    calls = []

    def reset_before_prepare(*args, **kwargs):
        # 已完成 API 的本地读取和代次复核，在补齐开始前发生清空。
        if not calls:
            advance_reset_revision(tmp_path)
        calls.append(args[2])
        return ensure(*args, **kwargs)

    def fetch(requested, *_args, **_kwargs):
        yield pl.DataFrame({
            "symbol": requested, "date": [day], "open": [10.0], "high": [11.0], "low": [9.0],
            "close": [10.0], "volume": [100.0], "amount": [1000.0],
        })

    def factors(symbol, **kwargs):
        return pl.DataFrame({"symbol": [symbol], "trade_date": [day], "ex_factor": [1.05]})

    monkeypatch.setattr(daily_bootstrap, "ensure_history", reset_before_prepare)
    monkeypatch.setattr(kline_sync, "iter_daily_frames", fetch)
    monkeypatch.setattr(kline_sync, "fetch_adj_factor_single", factors)
    monkeypatch.setattr(daily_bootstrap, "compute_enriched", lambda frame, **kw: frame)
    capset = CapabilitySet()
    updated = Mock()
    with closing(DataStore(tmp_path)) as store:
        repo = KlineRepository(store)
        monkeypatch.setattr(repo, "remember_prepared_daily", Mock())
        if route == "detail":
            state = SimpleNamespace(repo=repo, capabilities=capset, quote_service=SimpleNamespace(notify_data_updated=updated))
            request = SimpleNamespace(app=SimpleNamespace(state=state), headers={})
            with pytest.raises(kline.HTTPException) as error:
                kline.get_daily(request, symbols[0], 120, str(day), str(day), None)
            assert error.value.status_code == 409
        else:
            results = daily_bootstrap.prepare(repo, capset, symbols, day, on_updated=updated)
            assert [row["status"] for row in results] == ["failed", "failed"]
        assert calls
        assert not list(tmp_path.rglob("*.parquet"))
        repo.remember_prepared_daily.assert_not_called()
        updated.assert_not_called()
