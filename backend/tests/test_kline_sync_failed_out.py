"""回归: sync_and_persist_daily_batch 必须接受 failed_out 并透出失败标的。

daily_pipeline (#514) 的修复/定向分支传 failed_out=repair_failed_symbols,
但本函数签名漏接该参数 → TypeError, 数据修正/boot 自检修复路径必炸
(v0.3.21/v0.3.22 用户同步失败截图: "got an unexpected keyword argument
'failed_out'")。
"""
from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace

import polars as pl
import pytest

from app.data_providers import custom
from app.services import kline_sync
from app.tickflow.repository import DataStore, KlineRepository


@pytest.fixture
def repo(tmp_path):
    return KlineRepository(DataStore(tmp_path))


def test_accepts_failed_out_and_surfaces_failed_symbols(monkeypatch, repo):
    monkeypatch.setattr(kline_sync.preferences, "get_daily_data_provider", lambda: "tickflow")
    def fake_sync_daily_batch(symbols, **kwargs):
        # 模拟分块拉取失败: 内部经由 failed_out 出参上报失败标的
        kwargs["failed_out"].extend(["600519.SH", "000001.SZ"])
        return pl.DataFrame()

    monkeypatch.setattr(kline_sync, "sync_daily_batch", fake_sync_daily_batch)
    capset = SimpleNamespace(has=lambda cap: True, limits=lambda cap: None)
    failed: list[str] = []

    written = kline_sync.sync_and_persist_daily_batch(
        ["600519.SH", "000001.SZ"], repo, capset, failed_out=failed)

    assert written == 0
    assert failed == ["600519.SH", "000001.SZ"]


def test_failed_out_omitted_still_works(monkeypatch, repo):
    monkeypatch.setattr(kline_sync.preferences, "get_daily_data_provider", lambda: "tickflow")
    monkeypatch.setattr(
        kline_sync, "sync_daily_batch", lambda symbols, **kw: pl.DataFrame())
    capset = SimpleNamespace(has=lambda cap: True, limits=lambda cap: None)

    assert kline_sync.sync_and_persist_daily_batch(
        ["600519.SH"], repo, capset) == 0


@pytest.mark.parametrize("entry", ["sync", "repair"])
def test_selected_provider_missing_daily_reports_unavailable(monkeypatch, repo, entry):
    monkeypatch.setattr(kline_sync.preferences, "get_daily_data_provider", lambda: "local_feed")
    monkeypatch.setattr(custom, "provider_has_dataset", lambda name, dataset: False)
    monkeypatch.setattr(kline_sync, "sync_daily_batch", lambda *a, **kw: pytest.fail("误用 TickFlow"))
    capset = SimpleNamespace(has=lambda cap: True, limits=lambda cap: None)
    symbols = ["600519.SH"]
    with pytest.raises(kline_sync.DailySourceUnavailableError, match="local_feed"):
        if entry == "sync":
            kline_sync.sync_and_persist_daily_batch(symbols, repo, capset)
        else:
            list(kline_sync.iter_daily_frames(
                symbols, capset, start_time=datetime(2026, 6, 1), end_time=datetime(2026, 6, 12),
            ))


@pytest.mark.parametrize("stream", [False, True])
def test_unrequested_stock_cannot_enter_daily_store(monkeypatch, repo, stream):
    frame = pl.DataFrame({
        "symbol": ["600000.SH", "000001.SZ"], "date": [datetime(2026, 6, 1).date()] * 2,
        "open": [10., 10.], "high": [10., 10.], "low": [10., 10.], "close": [10., 10.],
        "volume": [10., 10.], "amount": [1e4, 1e4],
    })
    provider = SimpleNamespace(get_daily=lambda symbols, start_time, end_time, on_chunk_done: frame)
    if stream:
        provider.iter_daily = lambda *a, **kw: iter((frame.head(1), frame.tail(1)))
    monkeypatch.setattr(custom, "provider_has_dataset", lambda *a: True)
    monkeypatch.setattr(custom, "get_provider", lambda _: provider)
    with pytest.raises(kline_sync.ProviderRequestError, match="未请求"):
        kline_sync.sync_and_persist_daily_batch(
            ["600000.SH"], repo, object(), provider_name="test", start_date=datetime(2026, 6, 1),
            end_date=datetime(2026, 6, 12), failed_out=[],
        )
    assert not list((repo.store.data_dir / "kline_daily").glob("date=*"))
