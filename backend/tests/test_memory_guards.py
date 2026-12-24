"""#516 内存保护 — /health 可观测性、重任务内存准入、worker RSS 上限配置。"""
from __future__ import annotations

import asyncio
import json
import threading
from types import SimpleNamespace

import psutil
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import routes as routes_api
from app.services import heavy_job_limiter as hjl


class _VM:
    def __init__(self, available: int):
        self.total = 8 * 1024**3
        self.available = available


# ── /health 内存块 ────────────────────────────────────────────────────


def test_health_reports_memory_snapshot():
    app = FastAPI()
    app.include_router(routes_api.router)
    body = TestClient(app).get("/health").json()
    assert body["status"] == "ok"
    mem = body["memory"]
    assert mem["rss_bytes"] > 0
    assert mem["system_total_bytes"] > 0
    assert mem["system_available_bytes"] >= 0
    assert 0 <= mem["system_used_pct"] <= 100


def test_health_endpoint_can_run_without_anyio_sync_worker():
    """Health probes must not wait behind the synchronous route limiter."""
    body = asyncio.run(routes_api.health())
    assert body["status"] == "ok"


# ── 重任务内存准入 (psutil 在 _memory_admission_ok 内函数级 import,
#    patch 真模块的 virtual_memory) ───────────────────────────────────


def test_memory_admission_blocks_and_recovers(monkeypatch):
    monkeypatch.setattr(hjl, "_HEAVY_MIN_AVAILABLE_BYTES", 1024**3)
    monkeypatch.setattr(psutil, "virtual_memory", lambda: _VM(512 * 1024**2))
    limiter = hjl.HeavyJobLimiter(capacity=2)
    # 内存不足: 有空位也不放行, 超时返回 False
    assert limiter.acquire("normal", timeout=0.2) is False
    # 内存恢复 (轮询重查, 无需 notify): 正常获准
    monkeypatch.setattr(psutil, "virtual_memory", lambda: _VM(4 * 1024**3))
    assert limiter.acquire("normal", timeout=5.0) is True
    limiter.release("normal")


def test_memory_admission_disabled(monkeypatch):
    monkeypatch.setattr(hjl, "_HEAVY_MIN_AVAILABLE_BYTES", 0)
    limiter = hjl.HeavyJobLimiter(capacity=1)
    assert limiter.acquire("exclusive", timeout=0.1) is True
    limiter.release("exclusive")


def test_memory_gate_keeps_cancel_semantics(monkeypatch):
    monkeypatch.setattr(hjl, "_HEAVY_MIN_AVAILABLE_BYTES", 1024**3)
    monkeypatch.setattr(psutil, "virtual_memory", lambda: _VM(0))
    limiter = hjl.HeavyJobLimiter(capacity=1)
    cancel = threading.Event()
    t = threading.Timer(0.1, cancel.set)
    t.start()
    assert limiter.acquire("normal", timeout=5.0, cancel_event=cancel) is False
    t.join()


# ── worker RSS 上限配置解析 ──────────────────────────────────────────


def test_worker_rss_limit_env_parsing(monkeypatch):
    from app.backtest import worker

    monkeypatch.setenv("TICK_WORKER_RSS_LIMIT_BYTES", "0")
    assert worker._env_int("TICK_WORKER_RSS_LIMIT_BYTES", 123) == 0
    monkeypatch.setenv("TICK_WORKER_RSS_LIMIT_BYTES", "2147483648")
    assert worker._env_int("TICK_WORKER_RSS_LIMIT_BYTES", 123) == 2147483648
    monkeypatch.delenv("TICK_WORKER_RSS_LIMIT_BYTES")
    assert worker._env_int("TICK_WORKER_RSS_LIMIT_BYTES", 123) == 123
    monkeypatch.setenv("TICK_WORKER_RSS_LIMIT_BYTES", "not-a-number")
    assert worker._env_int("TICK_WORKER_RSS_LIMIT_BYTES", 123) == 123


def test_process_rss_bytes_for_invalid_pid():
    from app.backtest.worker import _process_rss_bytes

    assert _process_rss_bytes(None) == 0
    assert _process_rss_bytes(999999999) == 0


# ── 回测 worker RSS 上限: 设置页偏好 + 环境变量解析 ──────────────────


@pytest.fixture()
def _isolated_prefs(tmp_path, monkeypatch):
    """preferences.json 指向临时文件, 避免读写真实 data 目录。"""
    from app.services import preferences

    path = tmp_path / "preferences.json"
    monkeypatch.setattr(preferences, "_path", lambda: path)
    preferences._invalidate_cache()
    yield path
    preferences._invalidate_cache()


def test_backtest_rss_limit_pref_roundtrip_and_clamp(_isolated_prefs):
    from app.services import preferences

    assert preferences.get_backtest_worker_rss_limit_gib() == 6  # 缺省默认

    assert preferences.set_backtest_worker_rss_limit_gib(8) == 8
    assert preferences.get_backtest_worker_rss_limit_gib() == 8
    assert json.loads(_isolated_prefs.read_text(encoding="utf-8"))[
        "backtest_worker_rss_limit_gib"
    ] == 8

    # 越界钳制: 0 是合法值 (不限制), 负数按 0、超上限按 64 收口
    assert preferences.set_backtest_worker_rss_limit_gib(-3) == 0
    assert preferences.set_backtest_worker_rss_limit_gib(999) == 64

    # 手改 JSON 出现非法值时自愈回默认
    _isolated_prefs.write_text(
        json.dumps({"backtest_worker_rss_limit_gib": "abc"}), encoding="utf-8"
    )
    preferences._invalidate_cache()
    assert preferences.get_backtest_worker_rss_limit_gib() == 6


def test_effective_rss_limit_env_beats_preference(monkeypatch, _isolated_prefs):
    from app.backtest import worker
    from app.services import preferences

    preferences.set_backtest_worker_rss_limit_gib(8)
    monkeypatch.setenv("TICK_WORKER_RSS_LIMIT_BYTES", str(2 * 1024**3))
    assert worker._effective_rss_limit_bytes() == 2 * 1024**3  # 环境变量优先


def test_worker_polars_threads_are_capped_in_low_memory_container(monkeypatch):
    import pyarrow as pa

    from app.backtest import worker
    from app.services import memory_budget as memory_budget_service

    for name in ("POLARS_MAX_THREADS", *worker._LOW_MEMORY_SINGLE_THREAD_ENVS):
        monkeypatch.setenv(name, "4")
    monkeypatch.delenv("MALLOC_ARENA_MAX", raising=False)
    monkeypatch.delenv("MALLOC_CONF", raising=False)
    monkeypatch.setattr(memory_budget_service, "is_low_memory_budget", lambda: True)
    worker._configure_worker_polars_threads()
    assert worker.os.environ["POLARS_MAX_THREADS"] == "1"
    for name in worker._LOW_MEMORY_SINGLE_THREAD_ENVS:
        assert worker.os.environ[name] == "1"
    assert worker.os.environ["MALLOC_ARENA_MAX"] == "2"
    assert "background_thread:false" in worker.os.environ["MALLOC_CONF"]

    prev_cpu = pa.cpu_count()
    prev_io = pa.io_thread_count()
    try:
        pa.set_cpu_count(4)
        pa.set_io_thread_count(4)
        worker._configure_worker_pyarrow_threads()
        assert pa.cpu_count() == 1
        assert pa.io_thread_count() == 1
    finally:
        pa.set_cpu_count(prev_cpu)
        pa.set_io_thread_count(prev_io)


def test_worker_polars_threads_preserve_explicit_dynamic_setting(monkeypatch):
    from app.backtest import worker
    from app.services import memory_budget as memory_budget_service

    monkeypatch.setenv("POLARS_MAX_THREADS", "4")
    monkeypatch.setattr(memory_budget_service, "is_low_memory_budget", lambda: True)
    worker._configure_worker_polars_threads(explicit_threads=3)
    assert worker.os.environ["POLARS_MAX_THREADS"] == "3"


def test_effective_rss_limit_uses_preference_without_env(monkeypatch, _isolated_prefs):
    from app.backtest import worker
    from app.services import memory_budget as memory_budget_service
    from app.services import preferences
    from app.services.memory_budget import MemoryBudget

    monkeypatch.delenv("TICK_WORKER_RSS_LIMIT_BYTES", raising=False)
    monkeypatch.setattr(
        memory_budget_service,
        "memory_budget",
        lambda: MemoryBudget(total_bytes=16 * 1024**3, available_bytes=10 * 1024**3),
    )
    preferences.set_backtest_worker_rss_limit_gib(8)
    assert worker._effective_rss_limit_bytes() == 8 * 1024**3


def test_effective_rss_limit_unlimited_and_default(monkeypatch, _isolated_prefs):
    from app.backtest import worker
    from app.services import memory_budget as memory_budget_service
    from app.services import preferences
    from app.services.memory_budget import MemoryBudget

    monkeypatch.delenv("TICK_WORKER_RSS_LIMIT_BYTES", raising=False)
    monkeypatch.setattr(
        memory_budget_service,
        "memory_budget",
        lambda: MemoryBudget(total_bytes=1200 * 1024**2, available_bytes=512 * 1024**2),
    )
    # 未显式设置偏好时: 低内存主机按 cgroup/主机总上限收口, 绝不用 0.4x 比例误杀正常长周期回测
    assert worker._effective_rss_limit_bytes() == 1200 * 1024**2
    # 用户显式设置偏好时: 尊重界面配置 (如开启 swap 后主动调高或置 0 不限制)
    preferences.set_backtest_worker_rss_limit_gib(8)
    assert worker._effective_rss_limit_bytes() == 8 * 1024**3
    preferences.set_backtest_worker_rss_limit_gib(0)
    assert worker._effective_rss_limit_bytes() == 0
    _isolated_prefs.unlink(missing_ok=True)
    preferences._invalidate_cache()

    monkeypatch.setattr(
        memory_budget_service,
        "memory_budget",
        lambda: MemoryBudget(total_bytes=16 * 1024**3, available_bytes=10 * 1024**3),
    )
    assert worker._effective_rss_limit_bytes() == 6 * 1024**3

    # 环境变量 0 = 不限制 (保持原 env 语义)
    monkeypatch.setenv("TICK_WORKER_RSS_LIMIT_BYTES", "0")
    assert worker._effective_rss_limit_bytes() == 0

    # 环境变量显式设置但非法 → 回退内置默认, 不回落偏好
    monkeypatch.setenv("TICK_WORKER_RSS_LIMIT_BYTES", "not-a-number")
    assert worker._effective_rss_limit_bytes() == 6 * 1024**3


def test_update_backtest_worker_rss_limit_endpoint(_isolated_prefs):
    from app.api.settings import (
        BacktestWorkerRssLimitIn,
        get_preferences,
        update_backtest_worker_rss_limit,
    )
    from app.services import preferences

    result = update_backtest_worker_rss_limit(BacktestWorkerRssLimitIn(gib=8))
    assert result == {"backtest_worker_rss_limit_gib": 8}
    assert preferences.get_backtest_worker_rss_limit_gib() == 8
    # GET /preferences 同步暴露该字段, 供设置页回显
    assert get_preferences()["backtest_worker_rss_limit_gib"] == 8


def test_backtest_worker_rss_limit_request_model_rejects_out_of_range():
    from pydantic import ValidationError

    from app.api.settings import BacktestWorkerRssLimitIn

    with pytest.raises(ValidationError):
        BacktestWorkerRssLimitIn(gib=-1)
    with pytest.raises(ValidationError):
        BacktestWorkerRssLimitIn(gib=65)


def test_worker_checks_memory_configuration_before_spawning(monkeypatch, tmp_path):
    """偏好读取失败时不得遗留一个没有监管的 worker。"""
    from app.backtest import worker

    started = []
    context = SimpleNamespace(
        Queue=object,
        Event=object,
        Process=lambda **kwargs: SimpleNamespace(start=lambda: started.append(True)),
    )
    monkeypatch.setattr(worker.mp, "get_context", lambda _method: context)

    def unavailable():
        raise PermissionError("preferences unavailable")

    monkeypatch.setattr(worker, "_effective_rss_limit_bytes", unavailable)
    with pytest.raises(PermissionError, match="preferences unavailable"):
        worker.run_worker_task({"kind": "backtest", "data_dir": str(tmp_path), "config": {}})
    assert started == []


def test_low_memory_optimizer_walkforward_and_sse_keepalive_guards(monkeypatch):
    from datetime import date

    from app.api import backtest as bt_api
    from app.backtest.optimizer import _effective_matrix_cache_bytes
    from app.backtest.walkforward import Fold, WalkForwardConfig, WalkForwardService
    from app.config import settings
    from app.services import memory_budget as mb

    monkeypatch.setattr(settings, "backtest_matrix_cache_max_mb", 512)
    monkeypatch.setattr(mb, "is_low_memory_budget", lambda threshold_gib=2.5: False)
    assert _effective_matrix_cache_bytes(512) == 512 * 1024 * 1024
    assert bt_api._effective_opt_matrix_cache_mb(512) == 512
    assert bt_api._strategy_worker_slot_timeout() is None

    monkeypatch.setattr(mb, "is_low_memory_budget", lambda threshold_gib=2.5: True)
    assert _effective_matrix_cache_bytes(512) == 32 * 1024 * 1024
    assert bt_api._effective_opt_matrix_cache_mb(512) == 32
    assert bt_api._strategy_worker_slot_timeout() == 600.0

    # cgroup 受限而宿主机物理内存 8GiB 时, PanelCache 默认容量也须收口为 1
    from app.backtest.engine import PanelCache
    from app.indicators import pipeline as ind_pipeline

    monkeypatch.setattr(ind_pipeline, "_total_ram_bytes", lambda: 8 * 1024**3)
    assert PanelCache()._max_size == 1

    # prepare_matrix_optimization: 全跨度上限 <=32MiB, 分段/单折视图 (market_data_override) 上限 <=8MiB
    import numpy as np
    import polars as pl

    from app.backtest.matrix import build_market_data_matrix, make_signal_matrix
    from app.backtest.strategy import StrategyBacktestConfig, StrategyBacktestService
    from app.strategy.engine import StrategyDef

    raw_panel = pl.DataFrame({
        "symbol": ["600000.SH", "600000.SH"],
        "name": ["A", "A"],
        "date": [date(2024, 1, 2), date(2024, 1, 3)],
        "open": [10.0, 11.0],
        "high": [10.0, 11.0],
        "low": [10.0, 11.0],
        "close": [10.0, 11.0],
        "volume": [100.0, 100.0],
        "amount": [1000.0, 1100.0],
        "raw_close": [10.0, 11.0],
        "raw_high": [10.0, 11.0],
        "raw_low": [10.0, 11.0],
    })
    base_matrix = build_market_data_matrix(raw_panel, field_columns={"amount", "raw_close", "raw_high"})

    class _MiniMatrixStrategy:
        def required_fields(self):
            return frozenset({"close"})

        def required_warmup_bars(self, _params):
            return 1

        def compute_signals(self, market, _params):
            return make_signal_matrix(market.shape, entry=np.ones(market.shape, dtype=np.uint8))

    strat_def = StrategyDef(
        meta={"id": "m", "name": "m", "scoring": {}, "params": []},
        basic_filter={"enabled": False},
        entry_signals=[],
        exit_signals=[],
        stop_loss=None,
        trailing_stop=None,
        trailing_take_profit_activate=None,
        trailing_take_profit_drawdown=None,
        max_hold_days=None,
        filter_fn=None,
        filter_history_fn=None,
        lookback_days=1,
        source="custom",
        file_path=None,
        execution_backend="matrix_native",
        matrix_strategy=_MiniMatrixStrategy(),
    )
    bt_svc = StrategyBacktestService(
        SimpleNamespace(
            repo=SimpleNamespace(store=SimpleNamespace(data_dir=None)),
            load_market_data_matrix_for_backtest=lambda *_a, **_k: base_matrix,
        ),
        SimpleNamespace(get=lambda _sid: strat_def),
    )
    opt_bt_cfg = StrategyBacktestConfig(
        strategy_id="m", symbols=None, start=date(2024, 1, 2), end=date(2024, 1, 3),
    )
    full_prep = bt_svc.prepare_matrix_optimization(
        [opt_bt_cfg], matrix_cache_max_bytes=512 * 1024 * 1024,
    )
    seg_prep = bt_svc.prepare_matrix_optimization(
        [opt_bt_cfg],
        matrix_cache_max_bytes=512 * 1024 * 1024,
        market_data_override=full_prep.market_data,
    )
    try:
        assert full_prep.compute_cache.max_bytes == 32 * 1024 * 1024
        assert seg_prep.compute_cache.max_bytes == 8 * 1024 * 1024
    finally:
        seg_prep.compute_cache.close()
        full_prep.compute_cache.close()

    prepared_calls = []

    class _FakeService:
        def prepare_matrix_optimization(self, configs, *, matrix_cache_max_bytes):
            prepared_calls.append((len(configs), matrix_cache_max_bytes))
            return SimpleNamespace(
                market_data=SimpleNamespace(nbytes=1024, cache_status="none", timestamp_labels=()),
                compute_cache=SimpleNamespace(close=lambda: None),
            )

    class _FakeEngine:
        def get(self, _sid):
            return SimpleNamespace(
                execution_backend="matrix_native",
                meta={"params": [{"id": "p", "type": "int", "default": 1, "min": 1, "max": 2}]},
            )

    wf = WalkForwardService(None, _FakeService(), _FakeEngine())
    long_folds = [
        Fold(0, date(2018, 1, 2), date(2019, 1, 2), date(2019, 1, 3), date(2026, 12, 21))
    ]
    # 低内存下超 2 年全市场步进优化退回逐折按需加载, 不常驻整段超集矩阵
    full_market_cfg = WalkForwardConfig(
        strategy_id="s", symbols=None, start=date(2018, 1, 2), end=date(2026, 12, 21),
        param_grid={"p": [1]},
    )
    assert wf._prepare_shared_matrix(full_market_cfg, long_folds) is None
    assert prepared_calls == []

    # HS300 限定宇宙体积小, 仍复用共享矩阵且计算缓存收口到 <=32MiB
    hs300_cfg = WalkForwardConfig(
        strategy_id="s", symbols=None, start=date(2018, 1, 2), end=date(2026, 12, 21),
        param_grid={"p": [1]}, backtest_kwargs={"hs300": True},
    )
    assert wf._prepare_shared_matrix(hs300_cfg, long_folds) is not None
    assert prepared_calls == [(1, 32 * 1024 * 1024)]


def test_strategy_stream_emits_connected_and_keepalive_comments_for_slow_jobs(monkeypatch, tmp_path):
    from app.api import backtest as bt_api
    from app.config import settings

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "backtest_range_guard", False)
    monkeypatch.setattr(bt_api, "_SSE_KEEPALIVE_TICKS", 1)
    monkeypatch.setattr(bt_api, "admit_request", lambda *_a, **_k: None)
    monkeypatch.setattr(bt_api, "_daily_data_revisions", lambda data_dir=None: {})

    sleeps = 0

    async def _fast_sleep(_seconds: float) -> None:
        nonlocal sleeps
        sleeps += 1
        if sleeps >= 2:
            bt_api._finish_job(job, result={"run_id": "012345abcd", "stats": {}, "error": None})

    monkeypatch.setattr(bt_api.asyncio, "sleep", _fast_sleep)

    key = bt_api._make_job_key(
        "slow_strat", "600000.SH", "2024-01-01", "2024-01-10",
        "open_t+1", None, None, 0.0002, 5.0, 10, 1.0, 1_000_000.0, "equal", None, None,
    )
    job = bt_api._BacktestJob(key)
    job.started = True
    monkeypatch.setitem(bt_api._running_jobs, key, job)

    app = FastAPI()
    app.state.repo = SimpleNamespace(earliest_daily_date=lambda: None)
    app.state.strategy_engine = None
    app.include_router(bt_api.router)

    resp = TestClient(app).get(
        "/api/backtest/strategy/stream",
        params={"strategy_id": "slow_strat", "symbols": "600000.SH", "start": "2024-01-01", "end": "2024-01-10"},
    )
    assert resp.status_code == 200
    assert resp.text.startswith(": connected\n\n")
    assert ": keepalive\n\n" in resp.text
    last_block = resp.text.strip().split("\n\n")[-1].splitlines()
    assert last_block[0] == "event: done"
