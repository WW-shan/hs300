from __future__ import annotations

import json
import multiprocessing
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import polars as pl
import pytest
from fastapi import HTTPException

from app.api import data as data_api
from app.backtest.engine import PanelCache
from app.enriched_generation import (
    EnrichedGenerationUnavailableError,
    get_enriched_generation,
)
from app.factor_research.locking import FileLock
from app.services import financial_sync, preferences
from app.services.data_status_cache import DataStatusCache


class _RepoStub:
    def __init__(self, data_dir: Path) -> None:
        self.store = SimpleNamespace(data_dir=data_dir)
        self._write_lock = threading.Lock()
        self.calls: list[str] = []

    def invalidate_live_minute_cache(self) -> None:
        pass

    def clear_cache(self) -> None:
        self.calls.append("clear_cache")

    def refresh_cache(self) -> None:
        self.calls.append("refresh_cache")

    def rebuild_views(self) -> None:
        self.calls.append("rebuild_views")


def _request(repo: _RepoStub) -> SimpleNamespace:
    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(repo=repo)))


def _write_parquet_placeholder(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"parquet-placeholder")


def _stub_clear_side_effects(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.api import overview
    from app.services import alert_store, pipeline_jobs
    from app.services.pipeline_jobs import job_store
    from app.services.screener import ScreenerService

    monkeypatch.setattr(job_store, "clear", lambda: None)
    monkeypatch.setattr(alert_store, "clear", lambda _data_dir: None)
    monkeypatch.setattr(ScreenerService, "clear_history_cache", lambda: None)
    monkeypatch.setattr(overview, "invalidate_overview_cache", lambda: None)
    monkeypatch.setattr(data_api, "invalidate_data_cache", lambda _table=None, **_kwargs: None)
    # 重置重任务执行槽, 隔离其他测试可能残留的持有者
    monkeypatch.setattr(pipeline_jobs, "_run_slot_owner", None)


def test_clear_skips_symlinked_managed_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _stub_clear_side_effects(monkeypatch)
    data_dir = tmp_path / "data"
    external_dir = tmp_path / "outside"
    data_dir.mkdir()
    external_dir.mkdir()
    parquet = external_dir / "outside.parquet"
    keep = external_dir / "nested" / "keep.txt"
    _write_parquet_placeholder(parquet)
    keep.parent.mkdir()
    keep.write_text("outside data", encoding="utf-8")
    managed_link = data_dir / "kline_daily"
    try:
        managed_link.symlink_to(external_dir, target_is_directory=True)
    except (NotImplementedError, OSError) as exc:
        pytest.skip(f"directory symlinks are unavailable: {exc}")

    result = data_api.clear_data(_request(_RepoStub(data_dir)))

    assert result == {"deleted_files": 0}
    assert managed_link.is_symlink()
    assert parquet.read_bytes() == b"parquet-placeholder"
    assert keep.read_text(encoding="utf-8") == "outside data"


def test_clear_does_not_follow_nested_directory_symlinks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _stub_clear_side_effects(monkeypatch)
    data_dir = tmp_path / "data"
    external_dir = tmp_path / "outside"
    managed_partition = data_dir / "kline_daily" / "date=2026-08-14"
    external_dir.mkdir()
    local_parquet = managed_partition / "part.parquet"
    outside_parquet = external_dir / "outside.parquet"
    outside_keep = external_dir / "keep.txt"
    _write_parquet_placeholder(local_parquet)
    _write_parquet_placeholder(outside_parquet)
    outside_keep.write_text("outside data", encoding="utf-8")
    nested_link = managed_partition / "external"
    try:
        nested_link.symlink_to(external_dir, target_is_directory=True)
    except (NotImplementedError, OSError) as exc:
        pytest.skip(f"directory symlinks are unavailable: {exc}")

    result = data_api.clear_data(_request(_RepoStub(data_dir)))

    assert result == {"deleted_files": 1}
    assert not local_parquet.exists()
    assert not nested_link.exists()
    assert outside_parquet.read_bytes() == b"parquet-placeholder"
    assert outside_keep.read_text(encoding="utf-8") == "outside data"


def test_clear_data_bumps_enriched_generations_and_invalidates_panel_cache(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _stub_clear_side_effects(monkeypatch)
    repo = _RepoStub(tmp_path)
    stock_file = tmp_path / "kline_daily_enriched" / "date=2026-08-14" / "part.parquet"
    etf_file = tmp_path / "kline_etf_enriched" / "date=2026-08-14" / "part.parquet"
    index_file = tmp_path / "kline_index_enriched" / "date=2026-08-14" / "part.parquet"
    _write_parquet_placeholder(stock_file)
    _write_parquet_placeholder(etf_file)
    _write_parquet_placeholder(index_file)
    index_before = get_enriched_generation(tmp_path, "index")
    stock_before = get_enriched_generation(tmp_path, "stock")
    etf_before = get_enriched_generation(tmp_path, "etf")

    cache = PanelCache()
    cache_args = (["000001.SZ"], date(2026, 8, 14), date(2026, 8, 14), None)
    computes: list[int] = []

    def compute(*_args) -> pl.DataFrame:
        computes.append(len(computes) + 1)
        return pl.DataFrame({"value": [computes[-1]]})

    cache.get_or_compute(*cache_args, compute, "stock", stock_before)
    result = data_api.clear_data(_request(repo))
    stock_after = get_enriched_generation(tmp_path, "stock")
    etf_after = get_enriched_generation(tmp_path, "etf")
    cached_after = cache.get_or_compute(*cache_args, compute, "stock", stock_after)

    assert result == {"deleted_files": 3}
    assert not index_file.exists()
    assert get_enriched_generation(tmp_path, "index") != index_before
    assert not stock_file.exists()
    assert not etf_file.exists()
    assert stock_after != stock_before
    assert etf_after != etf_before
    assert cached_after["value"].item() == 2
    assert cache.stats()["compute_count"] == 2
    assert repo.calls == ["clear_cache", "rebuild_views"]


def test_clear_data_restores_ready_generation_when_first_delete_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _RepoStub(tmp_path)
    target = tmp_path / "kline_daily_enriched" / "date=2026-08-14" / "part.parquet"
    _write_parquet_placeholder(target)
    generation_before = get_enriched_generation(tmp_path, "stock")
    original_unlink = Path.unlink

    def fail_target(path: Path, *args, **kwargs) -> None:
        if path == target:
            raise PermissionError("injected delete failure")
        original_unlink(path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", fail_target)

    with pytest.raises(PermissionError, match="injected delete failure"):
        data_api.clear_data(_request(repo))

    assert target.is_file()
    assert get_enriched_generation(tmp_path, "stock") == generation_before
    marker = json.loads(
        (tmp_path / ".matrix_generation_stock.json").read_text(encoding="utf-8")
    )
    assert marker["state"] == "ready"


def test_clear_data_keeps_generation_publishing_after_partial_delete(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _RepoStub(tmp_path)
    enriched_dir = tmp_path / "kline_daily_enriched"
    first = enriched_dir / "date=2026-08-13" / "part.parquet"
    second = enriched_dir / "date=2026-08-14" / "part.parquet"
    _write_parquet_placeholder(first)
    _write_parquet_placeholder(second)
    get_enriched_generation(tmp_path, "stock")
    original_unlink = Path.unlink
    parquet_unlinks = 0

    def fail_second_parquet(path: Path, *args, **kwargs) -> None:
        nonlocal parquet_unlinks
        if path.suffix == ".parquet" and enriched_dir in path.parents:
            parquet_unlinks += 1
            if parquet_unlinks == 2:
                raise PermissionError("injected partial delete failure")
        original_unlink(path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", fail_second_parquet)

    with pytest.raises(PermissionError, match="injected partial delete failure"):
        data_api.clear_data(_request(repo))

    assert sum(path.exists() for path in (first, second)) == 1
    marker = json.loads(
        (tmp_path / ".matrix_generation_stock.json").read_text(encoding="utf-8")
    )
    assert marker["state"] == "publishing"
    with pytest.raises(EnrichedGenerationUnavailableError, match="being published"):
        get_enriched_generation(tmp_path, "stock")


def test_clear_data_recovers_stale_publishing_marker_from_dead_process(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """外部进程(崩掉的脚本/中断的管道)残留 publishing 标记且 owner pid 已死时,
    清空不应 500 — clear 语义就是接管一切 (用户实测场景: POST /api/data/clear
    报 another enriched publication is incomplete)。"""
    _stub_clear_side_effects(monkeypatch)
    repo = _RepoStub(tmp_path)
    target = tmp_path / "kline_daily_enriched" / "date=2026-08-14" / "part.parquet"
    _write_parquet_placeholder(target)
    (tmp_path / ".matrix_generation_stock.json").write_text(
        json.dumps({
            "state": "publishing",
            "generation": "stale-generation",
            "publication_id": "stale-publication",
            "owner_pid": 999999999,  # 不存在的 pid → 探测判定已死
            "updated_at_ns": 0,
        }),
        encoding="utf-8",
    )

    result = data_api.clear_data(_request(repo))

    assert result == {"deleted_files": 1}
    assert not target.exists()
    marker = json.loads(
        (tmp_path / ".matrix_generation_stock.json").read_text(encoding="utf-8")
    )
    assert marker["state"] == "ready"
    assert get_enriched_generation(tmp_path, "stock") == marker["generation"]


def test_clear_data_rejected_while_data_task_running(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """有数据任务运行时清空必须 fail-closed: 409 拒绝且不删除任何文件。

    互斥缺失的旧风险: 一边删除一边由管道线程继续写入 parquet, 终态既非
    "已清空"也非"完整同步"; 且 job_store.clear() 清掉取消标志后, 僵尸线程
    失去协作式取消信号继续写盘。
    """
    from app.services import pipeline_jobs

    _stub_clear_side_effects(monkeypatch)
    repo = _RepoStub(tmp_path)
    stock_file = tmp_path / "kline_daily_enriched" / "date=2026-08-14" / "part.parquet"
    _write_parquet_placeholder(stock_file)

    # 模拟一个运行中的数据任务持有重任务执行槽
    monkeypatch.setattr(pipeline_jobs, "_run_slot_owner", "pipeline-job-1")
    with pytest.raises(HTTPException) as exc_info:
        data_api.clear_data(_request(repo))
    assert exc_info.value.status_code == 409

    # fail-closed: 文件原样保留, 槽位持有者不变
    assert stock_file.exists()
    assert pipeline_jobs._run_slot_owner == "pipeline-job-1"
    assert repo.calls == []

    # 槽释放后可正常清空, 且清空结束时槽位被释放 (不阻塞后续任务)
    monkeypatch.setattr(pipeline_jobs, "_run_slot_owner", None)
    result = data_api.clear_data(_request(repo))
    assert result == {"deleted_files": 1}
    assert not stock_file.exists()
    assert pipeline_jobs._run_slot_owner is None


@pytest.fixture
def financial_request(tmp_path, monkeypatch):
    _stub_clear_side_effects(monkeypatch)
    monkeypatch.setattr(preferences, "get_financial_provider", lambda: "fixture")
    monkeypatch.setattr("app.data_providers.custom.provider_has_dataset",
                        lambda name, dataset: (name, dataset) == ("fixture", "financial"))
    monkeypatch.setattr(preferences, "get_financial_sync_times", dict)
    monkeypatch.setattr(preferences, "set_financial_sync_time", lambda *_: None)
    frame = pl.DataFrame({"symbol": ["600000.SH"], "period_end": ["2024-06-30"], "roe": [1.0]})
    monkeypatch.setattr(financial_sync, "_fetch_table", lambda *a, **kw: frame)
    (tmp_path / "instruments").mkdir()
    frame.select("symbol").write_parquet(tmp_path / "instruments/instruments.parquet")
    request = _request(_RepoStub(tmp_path))
    state = request.app.state
    state.capabilities = SimpleNamespace(has=lambda *_: True)
    state.financial_scheduler = financial_sync.FinancialScheduler()
    state.financial_scheduler.start(tmp_path, state.capabilities)
    return request


@pytest.mark.parametrize("entry", ["scheduler", "sync_all", "sync_metrics"])
def test_clear_rejects_first_financial_fetch(tmp_path, monkeypatch, financial_request, entry):
    state = financial_request.app.state
    entered, release = threading.Event(), threading.Event()
    fetch = financial_sync._fetch_table

    def slow_fetch(*args, **kwargs):
        entered.set()
        assert release.wait(5)
        return fetch(*args, **kwargs)

    monkeypatch.setattr(financial_sync, "_fetch_table", slow_fetch)
    with ThreadPoolExecutor(1) as pool:
        if entry == "scheduler":
            task = pool.submit(state.financial_scheduler.run_now, "metrics")
        else:
            task = pool.submit(getattr(financial_sync, entry), tmp_path, state.capabilities)
        try:
            assert entered.wait(3)
            with FileLock(tmp_path / "financials/.write.lock"):
                pass  # 数据源请求不得占用发布锁。
            with pytest.raises(HTTPException) as exc:
                data_api.clear_data(financial_request)
            assert exc.value.status_code == 409 and "财务" in exc.value.detail
            assert (tmp_path / "instruments/instruments.parquet").exists()
        finally:
            release.set()
        assert task.result()
    assert (tmp_path / "financials/metrics/part.parquet").exists()
    previous = state.financial_scheduler.last_sync
    data_api.clear_data(financial_request)
    assert not list(tmp_path.rglob("*.parquet"))
    assert not state.financial_scheduler.sync_results
    assert state.financial_scheduler.last_sync == previous


def test_clear_blocks_financial_registration_and_releases_on_error(tmp_path, monkeypatch, financial_request):
    state = financial_request.app.state
    scheduler = state.financial_scheduler
    entered, release = threading.Event(), threading.Event()

    def fail_clear(_request):
        entered.set()
        assert release.wait(5)
        raise OSError("clear failed")

    monkeypatch.setattr(data_api, "_clear_data_impl", fail_clear)
    with ThreadPoolExecutor(1) as pool:
        task = pool.submit(data_api.clear_data, financial_request)
        try:
            assert entered.wait(3)
            with FileLock(tmp_path / "financials/.write.lock"):
                pass  # 清空全盘扫描期间也不持发布锁。
            result = scheduler.trigger("metrics")
            assert result["started"] is False and "清空" in result["reason"]
            assert scheduler.run_now("metrics") == {"_skipped": 1}
            assert not scheduler.sync_results
            with pytest.raises(RuntimeError, match="清空"):
                financial_sync.sync_all(tmp_path, state.capabilities)
        finally:
            release.set()
        with pytest.raises(OSError, match="clear failed"):
            task.result()
    assert scheduler.run_now("metrics") == {"metrics": 1}


def test_clear_respects_pending_share_recompute_and_live_writer(tmp_path, monkeypatch, financial_request):
    scheduler = financial_request.app.state.financial_scheduler
    pending = tmp_path / "financials/shares/.recompute-pending"
    lock = tmp_path / "financials/.write.lock"

    def recompute():
        assert pending.exists()
        with FileLock(lock):
            pass
        with pytest.raises(HTTPException) as exc:
            data_api.clear_data(financial_request)
        assert exc.value.status_code == 409 and pending.exists()

    monkeypatch.setattr(scheduler, "_recompute_share_dependents", recompute)
    assert scheduler.run_now("shares") == {"shares": 1}
    assert not pending.exists()
    with FileLock(lock):
        with pytest.raises(HTTPException) as exc:
            data_api.clear_data(financial_request)
        assert exc.value.status_code == 409 and lock.exists()
    assert data_api.clear_data(financial_request) == {"deleted_files": 2}


def _interrupted_sync(root, entered, release):
    def stop_during_fetch(*args, **kwargs):
        entered.set()
        if release.wait(15):
            os._exit(7)  # 模拟在 finally 执行前异常终止。
        raise TimeoutError

    financial_sync._fetch_table = stop_during_fetch
    financial_sync.sync_metrics(root, None, provider_name="fixture")


def test_clear_recovers_interrupted_sync_in_another_process(tmp_path, financial_request):
    ctx = multiprocessing.get_context("spawn")
    entered, release = ctx.Event(), ctx.Event()
    task = ctx.Process(target=_interrupted_sync, args=(tmp_path, entered, release))
    task.start()
    try:
        assert entered.wait(15)
        with pytest.raises(HTTPException) as exc:
            data_api.clear_data(financial_request)
        assert exc.value.status_code == 409
    finally:
        release.set()
        task.join(5)
        if task.is_alive():
            task.terminate()
            task.join(5)
    assert task.exitcode == 7
    assert data_api.clear_data(financial_request) == {"deleted_files": 1}


def test_failed_thread_start_releases_registration_even_when_write_lock_is_busy(
    tmp_path, financial_request, monkeypatch,
):
    scheduler = financial_request.app.state.financial_scheduler
    with ExitStack() as stack:
        def fail_start(_thread):
            stack.enter_context(FileLock(tmp_path / "financials/.write.lock"))
            raise OSError("no thread available")

        monkeypatch.setattr(threading.Thread, "start", fail_start)
        with pytest.raises(OSError, match="no thread available"):
            scheduler.trigger("metrics")
        assert not scheduler.is_syncing
    assert data_api.clear_data(financial_request) == {"deleted_files": 1}


def test_clear_recovers_reused_pid(tmp_path, financial_request):
    root = tmp_path / "financials"
    root.mkdir()
    orphan = root / f".task-sync-{os.getpid()}-1.0-{'a' * 32}"
    orphan.touch()
    unrelated = root / ".task-sync-history"
    unrelated.touch()
    assert data_api.clear_data(financial_request) == {"deleted_files": 1}
    assert not orphan.exists() and unrelated.exists()


def test_clear_data_pauses_and_restores_minute_refresh(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """清空期间必须暂停全量分钟增量线程 (独立写 kline_minute, 不占 run slot),
    结束后按原运行状态恢复 — 否则"清完又被写回部分今日数据"。"""
    _stub_clear_side_effects(monkeypatch)
    repo = _RepoStub(tmp_path)
    calls: list[str] = []

    class _MrsStub:
        def status(self):
            return {"running": True}

        def stop(self):
            calls.append("stop")

        def start(self):
            calls.append("start")

    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(repo=repo)))
    request.app.state.minute_refresh = _MrsStub()
    data_api.clear_data(request)
    assert calls == ["stop", "start"]

    # 原本未运行则不重启
    calls.clear()

    class _MrsIdle(_MrsStub):
        def status(self):
            return {"running": False}

    request.app.state.minute_refresh = _MrsIdle()
    data_api.clear_data(request)
    assert calls == ["stop"]


def test_clear_discards_status_snapshot_and_rejects_inflight_old_statistics(tmp_path, monkeypatch):
    invalidate = data_api.invalidate_data_cache
    _stub_clear_side_effects(monkeypatch)
    monkeypatch.setattr(data_api, "invalidate_data_cache", invalidate)
    cache = DataStatusCache({"daily": 30})
    monkeypatch.setattr(data_api, "_status_cache", cache)
    loaders = {"daily": lambda: {"rows": 42}}
    cache.snapshot(loaders, is_busy=lambda: False)
    if cache._thread is not None:
        cache._thread.join(2)
    cache.invalidate()
    entered, release = threading.Event(), threading.Event()

    def old_statistics():
        entered.set()
        assert release.wait(3)
        return {"rows": 99}

    try:
        cache.snapshot({"daily": old_statistics}, is_busy=lambda: False)
        assert entered.wait(1)
        assert data_api.clear_data(_request(_RepoStub(tmp_path))) == {"deleted_files": 0}
        assert cache.snapshot(loaders, is_busy=lambda: True)["daily"] is None
    finally:
        release.set()
        thread = cache._thread
        if thread is not None:
            thread.join(2)
            assert not thread.is_alive()
    assert cache.snapshot(loaders, is_busy=lambda: True)["daily"] is None


def test_clear_does_not_wait_for_daily_preparation_holding_normal_slot(tmp_path, monkeypatch):
    from app.repository import DataStore, KlineRepository
    from app.repository.store import DataResetError, data_write_guard, reset_revision
    from app.services import heavy_job_limiter

    _stub_clear_side_effects(monkeypatch)
    limiter = heavy_job_limiter.HeavyJobLimiter(capacity=2, queue_timeout_s=0.5)
    monkeypatch.setattr(heavy_job_limiter, "shared_heavy_job_limiter", limiter)
    monkeypatch.setattr(heavy_job_limiter, "_memory_admission_ok", lambda: True)
    with closing(DataStore(tmp_path)) as store, ThreadPoolExecutor(1) as pool:
        repo = KlineRepository(store)
        revision = reset_revision(tmp_path)
        # 补齐线程已持有普通额度，下一步即将申请写锁。清空持写锁时不能申请独占额度。
        with limiter.slot("normal"):
            result = pool.submit(data_api.clear_data, _request(repo)).result(timeout=3)
            assert result == {"deleted_files": 0}
            with pytest.raises(DataResetError), data_write_guard(tmp_path, revision):
                pytest.fail("清空前的请求不应继续写入")


def test_clear_discards_index_quotes_and_historical_share_cache(tmp_path, monkeypatch):
    from app.repository import DataStore, KlineRepository
    from app.services.quote_service import QuoteService

    _stub_clear_side_effects(monkeypatch)
    with closing(DataStore(tmp_path)) as store:
        repo = KlineRepository(store)
        quotes = QuoteService()
        quotes.set_repo(repo)
        quotes._index_quotes_cache = pl.DataFrame({"symbol": ["000300.SH"], "last_price": [4100.0]})
        quotes._index_symbol_count = 1
        quotes._last_quote_key = ("cached",)
        quotes._prev_stock_volume = {"600000.SH": (10.0, 100.0)}
        request = _request(repo)
        request.app.state.quote_service = quotes
        path = tmp_path / "financials/shares/part.parquet"
        shares = pl.DataFrame({"symbol": ["600000.SH"], "period_end": [date(2026, 3, 31)], "float_shares": [100.0]})
        shares.write_parquet(path)
        mtime = path.stat().st_mtime_ns
        assert repo.get_historical_shares().equals(shares)
        assert data_api.clear_data(request) == {"deleted_files": 1}
        # 从备份恢复的新文件可能保留原 mtime，必须读取新值。
        shares.with_columns(float_shares=pl.lit(200.0)).write_parquet(path)
        os.utime(path, ns=(mtime, mtime))
        assert quotes.get_index_quotes().is_empty()
        assert quotes._index_symbol_count == 0
        assert quotes._last_quote_key is None
        assert quotes._prev_stock_volume is None
        assert repo.get_historical_shares()["float_shares"].item() == 200.0


@pytest.mark.parametrize("phase", ["running", "queued"])
def test_clear_discards_in_flight_quote_alerts(tmp_path, monkeypatch, phase):
    from app.services import alert_store
    from app.services.quote_service import QuoteService

    # 让清空后的首次新告警恰好触发滚动清理，消除前序用例写入计数的影响。
    writes = 2 if phase == "running" else 1
    monkeypatch.setattr(alert_store, "_write_count", alert_store.PRUNE_EVERY - writes)
    clear_alerts = alert_store.clear
    _stub_clear_side_effects(monkeypatch)
    monkeypatch.setattr(alert_store, "clear", clear_alerts)
    monkeypatch.setattr(alert_store, "_publish_events", lambda _events: None)
    request = _request(_RepoStub(tmp_path))
    quotes = request.app.state.quote_service = QuoteService()
    monkeypatch.setattr(quotes, "_wanted_quotes", lambda: {})
    monkeypatch.setattr(quotes, "_fetch_full_market_quotes", lambda **kw: (pl.DataFrame(), None, None))
    monkeypatch.setattr(preferences, "data_source_stamp", lambda: ())
    reached = threading.Event()
    release = threading.Event()
    lock = quotes._evaluate_lock

    class EvaluationGate:
        def __enter__(self):
            if phase == "queued" and threading.current_thread() is not threading.main_thread():
                reached.set()
                assert release.wait(3)
            elif lock.locked():
                # 清空正在等已进入评估的任务，允许它写完告警再统一删除。
                release.set()
            lock.acquire()

        def __exit__(self, *_exc):
            lock.release()

    def evaluate(*_snapshot):
        reached.set()
        assert release.wait(3)
        source = "fresh" if threading.current_thread() is threading.main_thread() else "stale"
        alert_store.append_many(tmp_path, [{"source": source, "ts": time.time_ns() // 1_000_000}])

    monkeypatch.setattr(quotes, "_evaluate_lock", EvaluationGate())
    monkeypatch.setattr(quotes, "_evaluate_monitors", evaluate)
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(quotes._fetch_quotes)
        try:
            assert reached.wait(3)
            assert data_api.clear_data(request) == {"deleted_files": 0}
        finally:
            release.set()
        future.result(timeout=3)
    path = tmp_path / "user_data/alerts.jsonl"
    assert not path.exists() or not path.read_text()
    # 下一次正常取数仍应能评估并写入新告警。
    quotes._fetch_quotes()
    assert [event["source"] for event in alert_store.list_recent(tmp_path)] == ["fresh"]
