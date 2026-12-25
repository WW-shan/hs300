"""财务表发布后，同一进程的 DuckDB 查询及数据画像必须能看到新版本。"""
from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from types import SimpleNamespace

import polars as pl
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import data, financials
from app.repository import DataStore, KlineRepository
from app.services import financial_sync, preferences
from app.services.data_status_cache import DataStatusCache


def _finish(cache):
    thread = cache._thread
    if thread is not None:
        thread.join(5)
        assert not thread.is_alive()


@pytest.fixture
def sync(tmp_path, monkeypatch):
    root = tmp_path / "样本 [AB]"
    app = FastAPI()
    app.include_router(data.router)
    app.include_router(financials.router)
    app.state.capabilities = SimpleNamespace(has=lambda *_: True)
    scheduler = app.state.financial_scheduler = financial_sync.FinancialScheduler()
    cache = DataStatusCache({**data._TABLE_TTLS, "storage": 60, "last_runs": float("inf")})
    monkeypatch.setattr(data, "_status_cache", cache)
    monkeypatch.setattr(data.job_store, "active_status", lambda: None)
    monkeypatch.setattr(preferences, "get_financial_sync_times", dict)
    monkeypatch.setattr(preferences, "set_financial_sync_time", lambda *_: None)
    monkeypatch.setattr(preferences, "get_financial_provider", lambda: "fixture")
    monkeypatch.setattr("app.data_providers.custom.provider_has_dataset",
                        lambda name, dataset: (name, dataset) == ("fixture", "financial"))
    frame = pl.DataFrame({"symbol": ["600000.SH"], "period_end": ["2024-06-30"], "roe": [1.0]})
    state = SimpleNamespace(cache=cache, scheduler=scheduler, frame=frame)
    monkeypatch.setattr(financial_sync, "_fetch_table", lambda *args, **kwargs: state.frame)
    with closing(DataStore(root)) as store, TestClient(app) as client:
        frame.select("symbol").write_parquet(root / "instruments/instruments.parquet")
        state.repo = app.state.repo = KlineRepository(store)
        scheduler.start(root, app.state.capabilities, repo=state.repo)
        state.status = lambda: client.get("/api/data/status").json()
        state.tables = lambda: client.get("/api/financials/status").json()["tables"]
        try:
            yield state
        finally:
            _finish(cache)


def test_first_sync_binds_only_the_published_table(sync, monkeypatch):
    calls = []
    refresh = sync.repo.refresh_view

    def track(name, glob):
        calls.append(name)
        return refresh(name, glob)

    monkeypatch.setattr(sync.repo, "refresh_view", track)
    assert sync.scheduler.run_now("metrics") == {"metrics": 1}
    assert sync.repo.execute_all("SELECT symbol, roe FROM financials_metrics") == [("600000.SH", 1.0)]
    sync.scheduler.run_now("metrics")
    assert sync.scheduler.sync_results == {"metrics": "unchanged"}
    assert calls == ["financials_metrics"]


def test_timestamp_persistence_error_does_not_fail_published_sync(sync, monkeypatch, caplog):
    def fail_save(*args):
        raise OSError("disk unavailable")

    monkeypatch.setattr(preferences, "set_financial_sync_time", fail_save)
    assert sync.scheduler.run_now("metrics") == {"metrics": 1}
    assert sync.scheduler.last_sync["metrics"]
    assert sync.scheduler.sync_results == {"metrics": "success"}
    assert any("metrics" in message and "OSError" in message for message in caplog.messages)


def test_rebuild_views_picks_up_financial_files_created_after_startup(sync):
    for table in financial_sync.FINANCIAL_TABLES:
        financial_sync._write_table(table, sync.frame, sync.repo.store.data_dir)
    sync.repo.rebuild_views()
    for table in financial_sync.FINANCIAL_TABLES:
        assert sync.repo.execute_one(f"SELECT symbol FROM financials_{table}") == ("600000.SH",)


@pytest.mark.parametrize("deferred", [False, True])
def test_sync_all_respects_deferred_open(sync, deferred):
    root = sync.repo.store.data_dir
    with closing(DataStore(root, defer_database=deferred)) as store:
        repo = KlineRepository(store)
        rows = financial_sync.sync_all(root, SimpleNamespace(has=lambda *_: True), repo=repo)
        assert rows == dict.fromkeys(financial_sync.FINANCIAL_TABLES, 1)
        assert (store._db is None) == deferred
        assert repo.execute_one("SELECT symbol FROM financials_cash_flow") == ("600000.SH",)


def test_publication_invalidates_only_financial_and_storage_statistics(sync, monkeypatch):
    daily_calls = []
    monkeypatch.setattr(data, "_safe_aggregate_daily", lambda _: daily_calls.append(1))
    sync.status()
    _finish(sync.cache)
    before = sync.status()
    assert not before["stats_pending"] and before["financials"] is None
    sync.scheduler.run_now("metrics")
    pending = sync.status()
    assert pending["stats_pending"] and pending["financials"] is None
    _finish(sync.cache)
    first = sync.status()
    assert not first["stats_pending"] and first["financials"]["tables"] == sync.tables()
    assert first["storage"]["financials_files"] > before["storage"]["financials_files"]
    sync.frame = sync.frame.with_columns(pl.lit("2024-09-30").alias("period_end"), pl.lit(2.0).alias("bps"))
    sync.scheduler.run_now("metrics")
    pending = sync.status()
    assert pending["stats_pending"] and pending["financials"]["rows"] == 1
    _finish(sync.cache)
    second = sync.status()
    assert not second["stats_pending"] and second["financials"]["rows"] == 2
    assert second["financials"]["tables"] == sync.tables()
    assert sync.repo.execute_all("SELECT bps FROM financials_metrics ORDER BY period_end") == [(None,), (2.0,)]
    sync.scheduler.run_now("metrics")
    assert sync.scheduler.sync_results == {"metrics": "unchanged"}
    assert not sync.status()["stats_pending"]
    assert daily_calls == [1]


def test_inflight_empty_statistics_cannot_hide_a_concurrent_publication(sync, monkeypatch):
    entered, release = threading.Event(), threading.Event()
    aggregate = data._safe_aggregate_financials

    def slow_read(repo):
        result = aggregate(repo)
        entered.set()
        release.wait(5)
        return result

    monkeypatch.setattr(data, "_safe_aggregate_financials", slow_read)
    try:
        sync.status()
        assert entered.wait(3)
        sync.scheduler.run_now("income")
    finally:
        release.set()
    _finish(sync.cache)
    assert sync.status()["stats_pending"]
    _finish(sync.cache)
    assert sync.status()["financials"]["tables"]["income"]["rows"] == 1


def test_full_sync_defers_statistics_until_all_tables_finish_even_after_partial_failure(sync, monkeypatch):
    entered, release = threading.Event(), threading.Event()

    def fetch(table, *args, **kwargs):
        if table == "income":
            entered.set()
            release.wait(5)
            raise RuntimeError("来源失败")
        return sync.frame if table == "metrics" else pl.DataFrame()

    monkeypatch.setattr(financial_sync, "_fetch_table", fetch)
    sync.status()
    _finish(sync.cache)
    with ThreadPoolExecutor(1) as pool:
        task = pool.submit(sync.scheduler.run_now)
        try:
            assert entered.wait(3)
            assert sync.status()["stats_pending"] and sync.cache._thread is None
            assert sync.repo.execute_one("SELECT roe FROM financials_metrics") == (1.0,)
        finally:
            release.set()
        assert task.result(timeout=5)["metrics"] == 1
    assert sync.scheduler.sync_results["income"] == "failed"
    assert sync.status()["stats_pending"]
    _finish(sync.cache)
    assert sync.status()["financials"]["tables"] == sync.tables()


def test_failed_share_recompute_still_exposes_published_file(sync, monkeypatch):
    def fail():
        raise RuntimeError("重算失败")

    monkeypatch.setattr(sync.scheduler, "_recompute_share_dependents", fail)
    sync.status()
    _finish(sync.cache)
    with pytest.raises(RuntimeError, match="重算失败"):
        sync.scheduler.run_now("shares")
    assert sync.scheduler.sync_results == {"shares": "failed"} and not sync.scheduler.last_sync
    assert sync.status()["stats_pending"]
    _finish(sync.cache)
    failed = sync.status()
    assert failed["financials"]["tables"] == sync.tables() and failed["enriched"] is None
    assert sync.repo.execute_one("SELECT count(*) FROM financials_shares") == (1,)

    def recover():
        partition = sync.repo.store.data_dir / "kline_daily_enriched/date=2024-07-01"
        partition.mkdir()
        sync.frame.select("symbol").write_parquet(partition / "part.parquet")
        sync.repo.rebuild_views()

    monkeypatch.setattr(sync.scheduler, "_recompute_share_dependents", recover)
    sync.scheduler.run_now("shares")
    assert sync.status()["stats_pending"]
    _finish(sync.cache)
    recovered = sync.status()
    assert recovered["enriched"]["latest_date"] == "2024-07-01"
    assert recovered["storage"]["enriched_files"] == 1


def test_view_refresh_failure_is_reported_and_identical_retry_recovers(sync, monkeypatch):
    with monkeypatch.context() as mp:
        mp.setattr(sync.repo, "refresh_view", lambda *_: False)
        with pytest.raises(RuntimeError, match="视图"):
            sync.scheduler.run_now("metrics")
    assert sync.scheduler.sync_results == {"metrics": "failed"} and not sync.scheduler.last_sync
    assert sync.tables()["metrics"]["rows"] == 1
    sync.scheduler.run_now("metrics")
    assert sync.scheduler.sync_results == {"metrics": "success"} and sync.scheduler.last_sync["metrics"]
    assert sync.repo.execute_one("SELECT roe FROM financials_metrics") == (1.0,)


def test_empty_retry_binds_published_shares_before_recomputing(sync, monkeypatch):
    pending = sync.repo.store.data_dir / "financials/shares/.recompute-pending"
    seen = []

    def recompute():
        seen.append(sync.repo.execute_one("SELECT symbol FROM financials_shares"))

    monkeypatch.setattr(sync.scheduler, "_recompute_share_dependents", recompute)
    with monkeypatch.context() as mp:
        mp.setattr(sync.repo, "refresh_view", lambda *_: False)
        with pytest.raises(RuntimeError, match="视图"):
            sync.scheduler.run_now("shares")
    assert pending.exists() and not seen
    sync.frame = pl.DataFrame()
    assert sync.scheduler.run_now("shares") == {"shares": 0}
    assert seen == [("600000.SH",)] and not pending.exists()
    assert sync.scheduler.sync_results == {"shares": "success"}
