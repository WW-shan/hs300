"""研究模式启动门控测试。

覆盖:
- 配置默认值: ``research_only_mode`` 默认 True (纯历史研究);
- True 路径: lifespan 不启动任何调度器 / 轮询 / 长连接 / 看门狗 / 延迟自检;
- False 路径: 显式关闭研究模式后, 原有后台启动链完整保留。
"""
from __future__ import annotations

import asyncio
import threading
from types import SimpleNamespace

import pytest

import app.main as main_module
from app.config import Settings
from app.services import ext_pull as ext_pull_module
from app.services import financial_sync as financial_sync_module


def test_research_only_mode_defaults_to_true() -> None:
    """裸启动必须默认处于研究模式, 只有显式设 0 才恢复完整应用。"""
    assert Settings.model_fields["research_only_mode"].default is True


def test_research_only_mode_env_zero_disables(monkeypatch) -> None:
    monkeypatch.setenv("RESEARCH_ONLY_MODE", "0")
    assert Settings(_env_file=None).research_only_mode is False


def test_engine_job_manager_autostart_false_starts_no_thread(tmp_path) -> None:
    """真实 EngineJobManager: autostart=False 时只保留实例, 不创建调度线程。"""
    from app.services.engine_jobs.manager import EngineJobManager

    manager = EngineJobManager(tmp_path, autostart=False)
    try:
        assert manager._thread is None
    finally:
        assert manager.shutdown()


class _FakeRepo:
    def __init__(self, data_dir) -> None:
        self.store = SimpleNamespace(data_dir=data_dir)
        self.enriched_ready = False
        self._on_warmup_done = None
        self._on_refresh_done = None
        self.refresh_calls: list[bool] = []

    def refresh_cache(self, background: bool = False) -> None:
        self.refresh_calls.append(background)

    def get_matrix_data_generation(self, asset: str) -> str:
        del asset
        return "test-generation"


@pytest.fixture()
def lifespan_env(tmp_path, monkeypatch):
    """搭一个只验证启动编排的 lifespan 环境, 所有真实服务替换为计数器桩。"""
    calls = {
        "scheduler": 0,
        "pull_set_app_state": 0,
        "pull_start": 0,
        "pull_refresh": 0,
        "minute_init": 0,
        "minute_start": 0,
        "depth_init": 0,
        "depth_boot": 0,
        "depth_start_polling": 0,
        "watchdog": 0,
        "wecom_boot": 0,
        "quote_boot": 0,
        "timer": 0,
        "integrity_boot": 0,
        "financial_start": 0,
        "financial_auto_schedule": None,
        "engine_manager_init": 0,
        "engine_manager_autostart": None,
    }
    fake_repo = _FakeRepo(tmp_path)

    class FakeQuoteService:
        def set_repo(self, repo) -> None:
            del repo

        def set_app_state(self, app_state) -> None:
            del app_state

        def boot_check(self) -> None:
            calls["quote_boot"] += 1

        def stop(self) -> None:
            pass

    class FakeStrategyMonitorService:
        pass

    class FakeDepthService:
        def __init__(self) -> None:
            calls["depth_init"] += 1

        def set_repo(self, repo) -> None:
            del repo

        def set_app_state(self, app_state) -> None:
            del app_state

        def boot_check(self) -> None:
            calls["depth_boot"] += 1

        def start_polling(self) -> None:
            calls["depth_start_polling"] += 1

        def stop_polling(self) -> None:
            pass

    class FakeMinuteRefreshService:
        def __init__(self, repo) -> None:
            del repo
            calls["minute_init"] += 1

        def set_app_state(self, app_state) -> None:
            del app_state

        def start(self) -> bool:
            calls["minute_start"] += 1
            return True

        def stop(self) -> None:
            pass

    class FakeWecomBotService:
        def set_app_state(self, app_state) -> None:
            del app_state

        def boot_check(self) -> None:
            calls["wecom_boot"] += 1

        def stop(self) -> None:
            pass

    class FakeUpgradeGuard:
        def __init__(self, data_dir) -> None:
            del data_dir

        def start_background_scan(self) -> None:
            pass

    class FakeScheduler:
        def shutdown(self, wait: bool = False) -> None:
            del wait

    def fake_start_scheduler(repo, capset):
        del repo, capset
        calls["scheduler"] += 1
        return FakeScheduler()

    class FakeWatchdog:
        async def stop(self) -> None:
            pass

    def fake_start_watchdog(app_state, repo):
        del app_state, repo
        calls["watchdog"] += 1
        return FakeWatchdog()

    class FakeTimer:
        def __init__(self, interval, function, args=()) -> None:
            del function, args
            calls["timer"] += 1
            self.interval = interval
            self.daemon = False

        def start(self) -> None:
            pass

    def fake_boot_integrity_check(app_state) -> None:
        del app_state
        calls["integrity_boot"] += 1

    class FakeMiningManager:
        def __init__(self, *args, **kwargs) -> None:
            del args, kwargs

        def recover_interrupted(self) -> int:
            return 0

        def shutdown(self) -> bool:
            return True

    class FakeScreenerService:
        def __init__(self, *args, **kwargs) -> None:
            del args, kwargs

        def _load_enriched_history(self, *args, **kwargs):
            del args, kwargs
            return None

    class FakeStrategyEngine:
        def __init__(self, *args, **kwargs) -> None:
            del args, kwargs

        def list_strategies(self) -> list[dict]:
            return []

        def load_errors(self) -> list[dict]:
            return []

        def reload(self) -> None:
            pass

    class FakeEngineJobManager:
        def __init__(self, data_dir, *, autostart: bool = True) -> None:
            del data_dir
            calls["engine_manager_init"] += 1
            calls["engine_manager_autostart"] = autostart
            self._thread = object() if autostart else None

        def shutdown(self) -> bool:
            return True

    class FakeSectorMonitorService:
        def __init__(self, repo) -> None:
            del repo

    async def fake_ensure_builtin_presets(data_dir) -> None:
        del data_dir

    def fake_financial_start(data_dir, capset, *, auto_schedule=False, repo=None) -> None:
        del data_dir, capset, repo
        calls["financial_start"] += 1
        calls["financial_auto_schedule"] = auto_schedule

    def fake_pull_start(data_dir, *, skip_initial_interval_pull=False) -> None:
        del data_dir
        calls["pull_start"] += 1
        calls["pull_start_skip_initial"] = skip_initial_interval_pull

    def fake_pull_refresh(data_dir) -> None:
        del data_dir
        calls["pull_refresh"] += 1

    # main.py 顶层引用
    monkeypatch.setattr(main_module, "DataStore", lambda: SimpleNamespace(data_dir=tmp_path))
    monkeypatch.setattr(main_module, "KlineRepository", lambda store: fake_repo)
    monkeypatch.setattr(
        main_module,
        "detect_capabilities",
        lambda: SimpleNamespace(all=lambda: [], has=lambda cap: False),
    )
    monkeypatch.setattr(main_module, "QuoteService", FakeQuoteService)
    monkeypatch.setattr(main_module, "start_backend_extensions", lambda *a, **k: None)
    monkeypatch.setattr(main_module, "current_extension_context", lambda **k: SimpleNamespace())

    # 函数内部 import 的模块级符号
    monkeypatch.setattr("app.services.auth.bootstrap_from_env", lambda: None)
    monkeypatch.setattr("app.strategy.custom_signals.seed_if_empty", lambda _: 0)
    monkeypatch.setattr("app.factors.store.load_runtime_registry", lambda _: 0)
    monkeypatch.setattr("app.services.mining_manager.MiningJobManager", FakeMiningManager)
    monkeypatch.setattr("app.services.mining_jobs.MiningRunStore", lambda *a, **k: SimpleNamespace())
    monkeypatch.setattr("app.data_providers.custom.load_all", lambda: None)
    monkeypatch.setattr("app.data_providers.custom.list_sources", lambda: [])
    monkeypatch.setattr("app.data_providers.capabilities.resolve_capability_sources", lambda: [])
    monkeypatch.setattr("app.extensions.packages.start_managed_extensions", lambda *a, **k: None)
    monkeypatch.setattr("app.services.upgrade_guard.UpgradeGuard", FakeUpgradeGuard)
    monkeypatch.setattr("app.strategy.monitor.StrategyMonitorService", FakeStrategyMonitorService)
    monkeypatch.setattr("app.services.depth_service.DepthService", FakeDepthService)
    monkeypatch.setattr("app.services.minute_refresh.MinuteRefreshService", FakeMinuteRefreshService)
    monkeypatch.setattr(main_module.daily_pipeline, "set_app_state", lambda _state: None)
    monkeypatch.setattr(main_module.daily_pipeline, "start_scheduler", fake_start_scheduler)
    monkeypatch.setattr("app.services.data_integrity.boot_integrity_check", fake_boot_integrity_check)
    monkeypatch.setattr(threading, "Timer", FakeTimer)
    monkeypatch.setattr("app.enriched_generation.recover_stale_publications", lambda _: [])
    monkeypatch.setattr("app.services.wecom_bot_service.WecomBotService", FakeWecomBotService)
    monkeypatch.setattr("app.services.ext_presets.ensure_builtin_presets", fake_ensure_builtin_presets)
    monkeypatch.setattr(ext_pull_module.pull_scheduler, "set_app_state", lambda _state: calls.__setitem__("pull_set_app_state", calls["pull_set_app_state"] + 1))
    monkeypatch.setattr(ext_pull_module.pull_scheduler, "start", fake_pull_start)
    monkeypatch.setattr(ext_pull_module.pull_scheduler, "refresh", fake_pull_refresh)
    monkeypatch.setattr(ext_pull_module.pull_scheduler, "stop", lambda: None)
    monkeypatch.setattr(financial_sync_module.financial_scheduler, "start", fake_financial_start)
    monkeypatch.setattr(financial_sync_module.financial_scheduler, "stop", lambda: None)
    monkeypatch.setattr("app.watchdog.start_watchdog", fake_start_watchdog)
    monkeypatch.setattr("app.services.screener.ScreenerService", FakeScreenerService)
    monkeypatch.setattr("app.strategy.strategy_seeds.seed_missing_builtins", lambda _: 0)
    monkeypatch.setattr("app.strategy.engine.StrategyEngine", FakeStrategyEngine)
    monkeypatch.setattr("app.services.preferences.get_strategy_monitor_enabled", lambda: False)
    monkeypatch.setattr("app.strategy.monitor_rules.load_all", lambda _: [])
    monkeypatch.setattr("app.strategy.paper_watch.sync", lambda *a, **k: {"watching": []})
    monkeypatch.setattr("app.services.sector_monitor.SectorMonitorService", FakeSectorMonitorService)
    monkeypatch.setattr("app.services.engine_jobs.manager.EngineJobManager", FakeEngineJobManager)
    monkeypatch.setattr("app.services.quote_service.shutdown_delivery_executors", lambda: None)

    def run() -> SimpleNamespace:
        app = SimpleNamespace(
            state=SimpleNamespace(
                extension_registry=SimpleNamespace(),
                mining_lock_acquired=True,
            )
        )

        async def exercise() -> None:
            async with main_module._application_lifespan(app):
                pass

        asyncio.run(exercise())
        return app

    return SimpleNamespace(calls=calls, run=run)


def test_research_only_mode_skips_all_background_components(
    lifespan_env, monkeypatch, caplog,
) -> None:
    monkeypatch.setattr(main_module.settings, "research_only_mode", True)
    with caplog.at_level("INFO", logger="app.main"):
        app = lifespan_env.run()

    calls = lifespan_env.calls
    assert calls["scheduler"] == 0
    assert calls["pull_start"] == 0
    assert calls["pull_refresh"] == 0
    assert calls["pull_set_app_state"] == 0
    assert calls["minute_init"] == 0
    assert calls["minute_start"] == 0
    assert calls["depth_init"] == 0
    assert calls["depth_boot"] == 0
    assert calls["depth_start_polling"] == 0
    assert calls["watchdog"] == 0
    assert calls["wecom_boot"] == 0
    assert calls["quote_boot"] == 0
    assert calls["timer"] == 0
    assert calls["integrity_boot"] == 0

    # 研究模式下 EngineJobManager 只保留手动研究 API 实例, 不启动调度线程。
    assert calls["engine_manager_init"] == 1
    assert calls["engine_manager_autostart"] is False
    assert app.state.engine_job_manager is not None
    assert app.state.engine_job_manager._thread is None

    assert app.state.scheduler is None
    assert app.state.pull_scheduler is None
    assert app.state.minute_refresh is None
    assert app.state.depth_service is None
    assert app.state.watchdog is None
    assert app.state.wecom_bot_service is None

    # 财务调度器只做手动同步初始化, 默认不开启自动调度, 不属于后台任务。
    assert calls["financial_start"] == 1
    assert calls["financial_auto_schedule"] is False

    messages = [record.getMessage() for record in caplog.records]
    assert any(
        "research_only_mode" in message and "disabled" in message
        for message in messages
    ), f"研究模式必须留一条明确启动日志, 实际={messages}"
    assert any(
        "EngineJobManager autostart disabled" in message
        for message in messages
    ), f"研究模式必须说明 EngineJobManager 不启动调度线程, 实际={messages}"


def test_full_mode_keeps_all_background_components(lifespan_env, monkeypatch) -> None:
    """显式关闭研究模式后, 原有启动链必须保持完整。"""
    monkeypatch.setattr(main_module.settings, "research_only_mode", False)
    monkeypatch.setattr(main_module.settings, "skip_ext_pull_startup_sync", True)
    app = lifespan_env.run()

    calls = lifespan_env.calls
    assert calls["scheduler"] == 1
    assert calls["pull_start"] == 1
    assert calls["pull_start_skip_initial"] is True
    assert calls["pull_refresh"] == 2  # lifespan 启动 + 扩展启动后刷新
    assert calls["pull_set_app_state"] == 1
    assert calls["minute_init"] == 1
    assert calls["minute_start"] == 1
    assert calls["depth_init"] == 1
    assert calls["depth_boot"] == 1
    assert calls["depth_start_polling"] == 1
    assert calls["watchdog"] == 1
    assert calls["wecom_boot"] == 1
    assert calls["quote_boot"] == 1
    assert calls["timer"] == 1
    assert calls["financial_start"] == 1
    assert calls["financial_auto_schedule"] is False
    assert calls["engine_manager_init"] == 1
    assert calls["engine_manager_autostart"] is True
    assert app.state.engine_job_manager is not None
    assert app.state.engine_job_manager._thread is not None

    assert app.state.scheduler is not None
    assert app.state.pull_scheduler is not None
    assert app.state.minute_refresh is not None
    assert app.state.depth_service is not None
    assert app.state.watchdog is not None
    assert app.state.wecom_bot_service is not None
