"""清空、回测、数据源和策略运行的跨模块回归测试。"""
from __future__ import annotations

import ast
import asyncio
import threading
from contextlib import closing, nullcontext
from datetime import date, datetime
from types import SimpleNamespace
from unittest.mock import Mock
from urllib.parse import urlencode

import polars as pl
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.api import backtest, data, kline, screener, strategy
from app.backtest import factor
from app.data_providers import custom
from app.data_providers.capability_set import Cap, CapabilityLimits, CapabilitySet
from app.enriched_generation import EnrichedPublication, get_enriched_generation
from app.factors import ext_factors, registry
from app.hs300 import current
from app.plugins.akshare import provider as akshare
from app.repository import DataStore, KlineRepository
from app.repository.store import DataResetError, advance_reset_revision, reset_revision
from app.services import (
    daily_bootstrap,
    financial_sync,
    heavy_job_limiter,
    kline_sync,
    memory_budget,
    pipeline_jobs,
    preferences,
    strategy_cache,
)
from app.strategy.engine import StrategyDataContext, StrategyResult

DAY = date(2026, 3, 2)
SYMBOL = "600000.SH"
OTHER = "000001.SZ"
WINDOW = {"start_time": datetime(2026, 3, 1), "end_time": datetime(2026, 3, 3)}


def _request(repo, **kwargs):
    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(repo=repo, **kwargs)))


def _daily(symbol=SYMBOL):
    return pl.DataFrame({
        "symbol": [symbol], "date": [DAY], "open": [10.0], "high": [11.0], "low": [9.0],
        "close": [10.5], "volume": [1000.0], "amount": [10500.0],
    })


def _native(cap):
    return CapabilitySet({cap: CapabilityLimits()})


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline_jobs, "_run_slot_owner", None)
    monkeypatch.setattr(pipeline_jobs.job_store, "clear", Mock())
    monkeypatch.setattr(data, "invalidate_data_cache", Mock())
    monkeypatch.setattr(strategy_cache, "_memory_cache", {})
    with closing(DataStore(tmp_path)) as store:
        yield KlineRepository(store)


def test_clear_requires_management_before_entering_handler(monkeypatch):
    app = FastAPI()
    app.include_router(data.router)
    enter = Mock(side_effect=AssertionError("清空前必须检查管理权限"))
    monkeypatch.setattr(pipeline_jobs, "try_acquire_run_slot", enter)
    with TestClient(app, base_url="http://localhost", client=("127.0.0.1", 12345)) as client:
        response = client.post("/api/data/clear", headers={"Origin": "https://other.example"})
    assert response.status_code == 403
    enter.assert_not_called()


def test_clear_claims_last_asset_before_deleting_any_data(repo, tmp_path):
    raw = tmp_path / "kline_daily/part.parquet"
    _daily().write_parquet(raw)
    before = {asset: get_enriched_generation(tmp_path, asset) for asset in ("stock", "etf")}
    revision = reset_revision(tmp_path)
    active = EnrichedPublication(tmp_path, "index")
    active.begin()
    try:
        with pytest.raises(HTTPException) as exc:
            data.clear_data(_request(repo))
        assert exc.value.status_code == 409
        assert raw.exists() and reset_revision(tmp_path) == revision
        assert {asset: get_enriched_generation(tmp_path, asset) for asset in before} == before
        assert pipeline_jobs._run_slot_owner is None
    finally:
        active.abandon()


def test_clear_drops_live_views_recreates_financial_dirs_and_evicts_caches(repo, tmp_path, monkeypatch):
    root = tmp_path / "financials"
    _daily().write_parquet(tmp_path / "kline_daily/part.parquet")
    for name in financial_sync.FINANCIAL_TABLES:
        _daily().select("symbol").write_parquet(root / name / "part.parquet")
    pending = root / "shares/.recompute-pending"
    pending.touch()
    repo.rebuild_views()
    expected = {"kline_daily", "kline_daily_all"} | {f"financials_{n}" for n in financial_sync.FINANCIAL_TABLES}
    assert expected <= {name for name, in repo.execute_all("SHOW TABLES")}
    revision = reset_revision(tmp_path)
    results = {"demo": {"rows": [{"symbol": SYMBOL}], "total": 1}}
    strategy_cache.write_cache(tmp_path, str(DAY), results, revision=revision)
    monitor, panel = Mock(), Mock()
    engine = SimpleNamespace(_shared_matrix_cache={1: 1}, _realtime_matrices={2: 2},
                             _realtime_matrix_lock=threading.Lock())
    monkeypatch.setattr(ext_factors, "_frame_cache", {(str(tmp_path.resolve()), "test"): object()})
    request = _request(repo, strategy_engine=engine, monitor_engine=monitor, backtest_engine=panel)
    assert data.clear_data(request) == {"deleted_files": 1 + len(financial_sync.FINANCIAL_TABLES)}
    assert expected.isdisjoint(name for name, in repo.execute_all("SHOW TABLES"))
    assert all((root / name).is_dir() for name in financial_sync.FINANCIAL_TABLES)
    assert not pending.exists()
    assert not engine._shared_matrix_cache and not engine._realtime_matrices and not ext_factors._frame_cache
    assert {c.args[0] for c in monitor.invalidate_daily_asset.call_args_list} == {"stock", "etf", "index"}
    panel.clear_panel_cache.assert_called_once_with()
    with pytest.raises(DataResetError):
        strategy_cache.write_cache(tmp_path, str(DAY), results, revision=revision)
    assert strategy_cache.read_cache(tmp_path) is None
    assert not (tmp_path / "user_data/strategy_cache.json").exists()


@pytest.mark.parametrize("endpoint", [kline.sync_symbol, kline.sync_batch])
def test_daily_manual_sync_rejects_a_reset_during_fetch(endpoint, tmp_path, monkeypatch):
    repo = Mock(store=SimpleNamespace(data_dir=tmp_path))
    request = _request(repo, capabilities=_native(Cap.KLINE_DAILY_BATCH))

    def fetch(symbols, **kwargs):
        advance_reset_revision(tmp_path)
        return _daily()

    monkeypatch.setattr(preferences, "get_daily_data_provider", lambda: "tickflow")
    monkeypatch.setattr(kline_sync, "sync_daily_batch", fetch)
    with pytest.raises(HTTPException) as exc:
        endpoint(request, SYMBOL if endpoint is kline.sync_symbol else [SYMBOL], 30)
    assert exc.value.status_code == 409
    repo.append_daily.assert_not_called()
    repo.refresh_view.assert_not_called()


def test_quote_snapshot_cannot_repopulate_cleared_daily_data(tmp_path, monkeypatch):
    repo = Mock(store=SimpleNamespace(data_dir=tmp_path))

    def fetch(**kwargs):
        advance_reset_revision(tmp_path)
        return _daily().rename({"close": "last_price"}).to_dicts()

    client = SimpleNamespace(quotes=SimpleNamespace(get_by_universes=fetch))
    monkeypatch.setattr("app.tickflow.client.get_client", lambda: client)
    monkeypatch.setattr(kline_sync, "cn_today", lambda: DAY)
    with pytest.raises(DataResetError):
        kline_sync.sync_daily_by_quotes(repo)
    repo.flush_live_daily.assert_not_called()
    repo.merge_live_daily_asset.assert_not_called()


@pytest.mark.parametrize("source", ["tickflow", "custom"])
def test_factor_sync_rejects_a_reset_while_fetching(tmp_path, monkeypatch, source):
    repo = Mock(store=SimpleNamespace(data_dir=tmp_path))

    def fetch(symbols, **kwargs):
        advance_reset_revision(tmp_path)
        return pl.DataFrame({"symbol": symbols, "trade_date": [DAY], "ex_factor": [1.1]})

    monkeypatch.setattr(preferences, "get_adj_factor_provider", lambda: source)
    monkeypatch.setattr(custom, "provider_has_dataset", lambda name, ds: (name, ds) == ("custom", "adj_factor"))
    monkeypatch.setattr(custom, "get_provider", lambda _: SimpleNamespace(get_adj_factors=fetch))
    monkeypatch.setattr(kline_sync, "get_client", lambda: SimpleNamespace(klines=SimpleNamespace(ex_factors=fetch)))
    with pytest.raises(DataResetError):
        kline_sync.sync_adj_factor([SYMBOL], repo, _native(Cap.ADJ_FACTOR))
    assert not (tmp_path / "adj_factor/all.parquet").exists()


def test_streamed_daily_reset_before_publication_removes_staging(tmp_path):
    repo = Mock(store=SimpleNamespace(data_dir=tmp_path))
    with pytest.raises(DataResetError):
        kline_sync._persist_daily_chunks([_daily()], repo, before_publish=lambda: advance_reset_revision(tmp_path))
    repo.append_daily.assert_not_called()
    assert not list((tmp_path / ".daily_sync_staging").rglob("*.parquet"))


@pytest.mark.parametrize("during", ["between_capture_and_read", "fetch", "compute"])
def test_daily_detail_rejects_stale_factors_and_enriched(tmp_path, monkeypatch, during):
    repo = Mock(store=SimpleNamespace(data_dir=tmp_path))
    repo.get_daily_asset.return_value = pl.DataFrame()
    repo.get_historical_shares.return_value = pl.DataFrame()
    monkeypatch.setattr(preferences, "data_source_stamp", lambda: ())
    monkeypatch.setattr(daily_bootstrap.shared_heavy_job_limiter, "slot", lambda *a, **kw: nullcontext())
    monkeypatch.setattr(kline_sync, "iter_daily_frames", lambda *a, **kw: iter([_daily()]))
    revision = reset_revision(tmp_path)
    if during == "between_capture_and_read":
        advance_reset_revision(tmp_path)

    def factors(*args, **kwargs):
        if during == "fetch":
            advance_reset_revision(tmp_path)
        return pl.DataFrame({"symbol": [SYMBOL], "trade_date": [DAY], "ex_factor": [1.1]})

    def compute(frame, **kwargs):
        if during == "compute":
            # 模拟清空删除已发布的因子，后续计算不得重新生成旧数据。
            (tmp_path / "adj_factor/all.parquet").unlink()
            advance_reset_revision(tmp_path)
        return frame

    monkeypatch.setattr(kline_sync, "fetch_adj_factor_single", factors)
    monkeypatch.setattr(daily_bootstrap, "compute_enriched", compute)
    with pytest.raises(DataResetError):
        daily_bootstrap._ensure_history(repo, CapabilitySet(), SYMBOL, "stock", DAY, DAY, (), revision)
    assert not list(tmp_path.rglob("*.parquet"))
    repo.append_daily_asset.assert_not_called()
    repo.append_enriched_asset.assert_not_called()


def test_daily_detail_rejects_reset_before_prepared_cache_write(tmp_path, monkeypatch):
    repo = Mock(store=SimpleNamespace(data_dir=tmp_path))
    monkeypatch.setattr(preferences, "data_source_stamp", lambda: ())
    monkeypatch.setattr(preferences, "get_daily_data_provider", lambda: "tickflow")
    monkeypatch.setattr(preferences, "get_adj_factor_provider", lambda: "tickflow")

    def finish_work(*args, **kwargs):
        advance_reset_revision(tmp_path)
        return _daily()

    monkeypatch.setattr(daily_bootstrap._work, "run", finish_work)
    with pytest.raises(DataResetError):
        daily_bootstrap.ensure_history(repo, CapabilitySet(), SYMBOL, "stock", DAY, DAY)
    repo.remember_prepared_daily.assert_not_called()


def test_daily_detail_keeps_original_revision_when_clear_precedes_bootstrap(tmp_path, monkeypatch):
    repo = Mock(store=SimpleNamespace(data_dir=tmp_path))
    repo.resolve_asset_type.return_value = "stock"
    repo.get_daily_asset.return_value = pl.DataFrame()
    repo.get_historical_shares.return_value = pl.DataFrame()
    monkeypatch.setattr(kline, "_get_stock_info", lambda *_: {})
    monkeypatch.setattr(daily_bootstrap.shared_heavy_job_limiter, "slot", lambda *a, **kw: nullcontext())
    monkeypatch.setattr(kline_sync, "iter_daily_frames", lambda *a, **kw: iter([_daily()]))
    monkeypatch.setattr(kline_sync, "fetch_adj_factor_single", lambda *a, **kw: pl.DataFrame())
    monkeypatch.setattr(daily_bootstrap, "compute_enriched", lambda frame, **kw: frame)
    prepare = daily_bootstrap.ensure_history

    def clear_then_prepare(*args, **kwargs):
        advance_reset_revision(tmp_path)
        return prepare(*args, **kwargs)

    monkeypatch.setattr(daily_bootstrap, "ensure_history", clear_then_prepare)
    with pytest.raises(HTTPException) as exc:
        kline.get_daily(_request(repo), SYMBOL, 30, None, str(DAY), None)
    assert exc.value.status_code == 409
    repo.append_daily_asset.assert_not_called()
    repo.append_enriched_asset.assert_not_called()
    repo.remember_prepared_daily.assert_not_called()


@pytest.mark.parametrize("custom_allowed", [False, True])
def test_native_daily_capability_cannot_be_granted_by_a_plugin(monkeypatch, repo, custom_allowed):
    class Plugin:
        def supports_asset_type(self, dataset, asset_type):
            return dataset == "daily" and asset_type == "stock"

        def get_daily(self, symbols, **kwargs):
            return _daily()

    monkeypatch.setattr(preferences, "get_daily_data_provider", lambda: "plugin")
    monkeypatch.setattr(custom, "provider_has_dataset", lambda name, dataset: custom_allowed)
    monkeypatch.setattr(custom, "get_provider", lambda name: Plugin())
    capset = CapabilitySet()
    capset.grant(Cap.KLINE_DAILY_BATCH)
    if custom_allowed:
        assert kline_sync.daily_batch_available(capset)
        monkeypatch.setattr(kline_sync, "_normalize_bare_symbols", lambda syms, root: (syms, {}, []))
        assert kline_sync.sync_and_persist_daily_batch([SYMBOL], repo, capset) == 1
    else:
        assert not kline_sync.daily_batch_available(capset)
        monkeypatch.setattr(preferences, "get_daily_data_provider", lambda: "tickflow")
        assert kline_sync.sync_and_persist_daily_batch([SYMBOL], repo, capset) == 0


def test_only_legacy_capability_objects_use_their_native_has_method(monkeypatch, repo):
    calls = []

    def fetch(symbols, **kwargs):
        calls.append(kwargs)
        return _daily()

    monkeypatch.setattr(preferences, "get_daily_data_provider", lambda: "tickflow")
    monkeypatch.setattr(kline_sync, "sync_daily_batch", fetch)
    legacy = SimpleNamespace(has=lambda cap: cap == Cap.KLINE_DAILY_BATCH,
                              limits=lambda cap: CapabilityLimits(batch=100))
    assert kline_sync.sync_and_persist_daily_batch([SYMBOL], repo, legacy, count=7) == 1
    assert calls and calls[0]["provider_name"] == "tickflow" and calls[0]["asset_type"] == "stock"


def test_native_daily_authorization_does_not_follow_custom_grant(monkeypatch):
    capset = CapabilitySet()
    capset.grant(Cap.KLINE_DAILY_BATCH)
    monkeypatch.setattr(preferences, "get_daily_data_provider", lambda: "tickflow")
    assert not kline_sync.daily_batch_available(capset)
    with pytest.raises(kline_sync.DailySourceUnavailableError):
        list(kline_sync.iter_daily_frames([SYMBOL], capset, **WINDOW))


def test_explicit_daily_provider_and_asset_are_pinned(monkeypatch):
    calls = []

    class Plugin:
        def supports_asset_type(self, dataset, asset_type):
            return asset_type == "etf"

        def get_daily(self, symbols, **kwargs):
            calls.append(kwargs)
            return _daily()

    monkeypatch.setattr(custom, "provider_has_dataset", lambda *_: True)
    get_provider = Mock(return_value=Plugin())
    monkeypatch.setattr(custom, "get_provider", get_provider)
    monkeypatch.setattr(preferences, "get_daily_data_provider", Mock(side_effect=AssertionError))
    result = kline_sync.sync_daily_batch([SYMBOL], asset_type="etf", provider_name="pinned")
    assert result.height == 1
    get_provider.assert_called_once_with("pinned")
    assert calls[0]["asset_type"] == "etf" and "start_time" in calls[0]


@pytest.mark.parametrize("provider_name", ["tickflow", "unregistered"])
def test_plugin_grant_cannot_authorize_financial_sync(monkeypatch, tmp_path, provider_name):
    capset = CapabilitySet()
    capset.grant(Cap.FINANCIAL)
    monkeypatch.setattr(preferences, "get_financial_provider", lambda: provider_name)
    monkeypatch.setattr(custom, "provider_has_dataset", lambda *_: False)
    monkeypatch.setattr(financial_sync, "_financial_capability_label", lambda: "financial")
    monkeypatch.setattr(financial_sync, "_get_symbols", Mock(side_effect=AssertionError))
    assert financial_sync._fetch_table("metrics", [SYMBOL], capset, provider_name="tickflow").is_empty()
    assert financial_sync.sync_all(tmp_path, capset) == {}
    scheduler = financial_sync.FinancialScheduler()
    scheduler.start(tmp_path, capset)
    monkeypatch.setattr(scheduler, "_begin_sync", Mock(side_effect=AssertionError))
    assert scheduler.run_now() == {}
    assert not scheduler.trigger()["started"]


def test_native_financial_capability_does_not_authorize_unknown_plugins(monkeypatch):
    monkeypatch.setattr(custom, "provider_has_dataset", lambda *_: False)
    caps = _native(Cap.FINANCIAL)
    assert financial_sync.financial_available(caps, "tickflow")
    assert not financial_sync.financial_available(caps, "unregistered")


@pytest.mark.parametrize("explicit", [True, False])
def test_all_financial_tables_keep_one_selected_provider(monkeypatch, tmp_path, explicit):
    preference = Mock(side_effect=["fixture", "other"])
    monkeypatch.setattr(preferences, "get_financial_provider", preference)
    monkeypatch.setattr(custom, "provider_has_dataset", lambda name, dataset: (name, dataset) == ("fixture", "financial"))
    monkeypatch.setattr(financial_sync, "_get_symbols", lambda _: [SYMBOL])
    fetch = Mock(return_value=pl.DataFrame())
    monkeypatch.setattr(financial_sync, "_fetch_table", fetch)
    kwargs = {"provider_name": "fixture"} if explicit else {}
    assert financial_sync.sync_all(tmp_path, CapabilitySet(), **kwargs) == dict.fromkeys(financial_sync.FINANCIAL_TABLES, 0)
    assert preference.call_count == (0 if explicit else 1)
    assert {c.args[0] for c in fetch.call_args_list} == set(financial_sync.FINANCIAL_TABLES)
    assert all(c.kwargs["provider_name"] == "fixture" for c in fetch.call_args_list)


def test_missing_ipo_batch_may_be_disjoint_only_after_schema_validation():
    unrelated = pl.DataFrame({"symbol": [OTHER], "period_end": ["2025-12-31"], "roe": [1.0]})
    assert financial_sync._incoming_reports(unrelated, [SYMBOL], allow_disjoint=True).is_empty()
    with pytest.raises(ValueError, match="报告期"):
        financial_sync._incoming_reports(pl.DataFrame({"symbol": [OTHER], "period_end": ["bad"]}),
                                         [SYMBOL], allow_disjoint=True)
    with pytest.raises(ValueError, match="不匹配"):
        financial_sync._incoming_reports(unrelated, [SYMBOL])


def test_standalone_financial_sync_consumes_pending_share_recompute(tmp_path, monkeypatch):
    (tmp_path / "instruments").mkdir()
    pl.DataFrame({"symbol": [SYMBOL]}).write_parquet(tmp_path / "instruments/instruments.parquet")
    pending = tmp_path / "financials/shares/.recompute-pending"
    pending.parent.mkdir(parents=True)
    pending.touch()
    monkeypatch.setattr(preferences, "get_financial_provider", lambda: "plugin")
    monkeypatch.setattr(custom, "provider_has_dataset", lambda *_: True)
    monkeypatch.setattr(financial_sync, "_fetch_table", lambda *a, **kw: pl.DataFrame())
    recompute = Mock()
    monkeypatch.setattr(financial_sync, "_recompute_share_dependents", recompute)
    monkeypatch.setattr(financial_sync, "_refresh_financials_views", Mock())
    results = financial_sync.sync_all(tmp_path, CapabilitySet())
    assert results == dict.fromkeys(financial_sync.FINANCIAL_TABLES, 0)
    recompute.assert_called_once_with(tmp_path, None)
    assert not pending.exists()


@pytest.mark.parametrize("deferred", [False, True])
def test_refresh_empty_financial_glob_drops_existing_views(tmp_path, deferred):
    with closing(DataStore(tmp_path, defer_database=deferred)) as store:
        repo = KlineRepository(store)
        for table in financial_sync.FINANCIAL_TABLES:
            financial_sync._write_table(table, pl.DataFrame({"symbol": [SYMBOL], "period_end": ["2025-12-31"]}), tmp_path)
        assert store.database_initialized is not deferred
        if not deferred:
            repo.rebuild_views()
        for table in financial_sync.FINANCIAL_TABLES:
            name = f"financials_{table}"
            assert (name,) in repo.execute_all("SHOW TABLES")
            assert repo.refresh_view(name, str(tmp_path / "missing/*.parquet"))
            assert (name,) not in repo.execute_all("SHOW TABLES")


@pytest.mark.parametrize("total, available, explicit, passed", [
    (2 * 1024**3, 600 * 1024**2, "", True),
    (2 * 1024**3, 600 * 1024**2, str(1024**3), False),
    (2 * 1024**3, 400 * 1024**2, "", False),
    (8 * 1024**3, 600 * 1024**2, "", False),
])
def test_low_memory_admission_uses_relative_threshold_unless_explicit(monkeypatch, total, available, explicit, passed):
    monkeypatch.setenv("TICK_HEAVY_MIN_AVAILABLE_BYTES", explicit)
    monkeypatch.setattr(heavy_job_limiter, "_HEAVY_MIN_AVAILABLE_BYTES", 1024**3)
    monkeypatch.setattr(memory_budget, "memory_budget", lambda: memory_budget.MemoryBudget(total, available))
    trim = Mock()
    monkeypatch.setattr(memory_budget, "trim_native_heap", trim)
    assert heavy_job_limiter._memory_admission_ok() is passed
    assert trim.call_count == (0 if passed else 1)


def test_low_memory_admission_zero_threshold_disables_gate(monkeypatch):
    monkeypatch.setattr(heavy_job_limiter, "_HEAVY_MIN_AVAILABLE_BYTES", 0)
    monkeypatch.setattr(memory_budget, "memory_budget", Mock(side_effect=AssertionError("disabled")))
    assert heavy_job_limiter._memory_admission_ok()


def test_akshare_uses_closed_periods_and_only_tolerates_open_empty_windows(monkeypatch):
    source = akshare.AkShareProvider()
    calls = []
    monkeypatch.setattr(akshare, "_today_cn", lambda: date(2026, 4, 30))

    class FakeAkShare:
        @staticmethod
        def stock_lrb_em(date):
            calls.append(date)
            if date in {"20251231", "20260331"}:
                return pl.DataFrame()
            return pl.DataFrame({"股票代码": ["600000"], "营业总收入": [1.0]})

    monkeypatch.setattr(akshare, "_akshare", lambda: FakeAkShare)
    monkeypatch.setattr(akshare, "_validate_financial_rows", lambda *_: None)
    monkeypatch.setattr(akshare, "_canonical_financial_row", lambda row, table, symbol, period: {
        "symbol": symbol, "period_end": period.isoformat(), "announce_date": period.isoformat(),
    })
    result = source.get_financials("income", [SYMBOL], latest_only=True)
    assert calls == ["20250930", "20251231", "20260331"]
    assert result["period_end"].to_list() == ["2025-09-30"]


def test_akshare_statutory_period_boundaries():
    assert akshare._latest_closed_report_period(date(2026, 4, 30)) == date(2025, 9, 30)
    assert akshare._latest_closed_report_period(date(2026, 5, 1)) == date(2026, 3, 31)
    assert akshare._latest_closed_report_period(date(2026, 8, 31)) == date(2026, 3, 31)
    assert akshare._latest_closed_report_period(date(2026, 9, 1)) == date(2026, 6, 30)
    assert akshare._open_report_periods(date(2026, 4, 30)) == [date(2025, 12, 31), date(2026, 3, 31)]
    assert akshare._open_report_periods(date(2026, 5, 1)) == []
    assert akshare._open_report_periods(date(2026, 8, 31)) == [date(2026, 6, 30)]
    assert akshare._open_report_periods(date(2026, 10, 31)) == [date(2026, 9, 30)]
    assert akshare._latest_closed_report_period(date(2026, 11, 1)) == date(2026, 9, 30)


def test_ext_value_map_cache_bounds_bytes_entries_and_signature():
    cache = screener._ExtValueMapCache(max_entries=2, max_bytes=4096)
    cache.put((1,), ("a",), {SYMBOL: 1})
    cache.put((2,), ("b",), {SYMBOL: 2})
    assert cache.get((1,), ("a",)) == {SYMBOL: 1}
    cache.put((3,), ("c",), {SYMBOL: 3})
    assert cache.get((2,), ("b",)) is None
    assert cache.get((1,), ("a",)) == {SYMBOL: 1}
    assert cache.get((1,), ("stale",)) is None
    cache.put((4,), ("d",), {SYMBOL: "x" * 5000})
    assert cache.get((4,), ("d",)) is None
    cache.clear()
    assert cache._bytes == 0 and not cache._entries


def test_run_all_implicitly_limits_ready_strategies_and_caches_only_unscoped(monkeypatch, tmp_path):
    repo = SimpleNamespace(store=SimpleNamespace(data_dir=tmp_path))
    plain, ready = "plain", "ready"
    seen, writes = [], []
    context = StrategyDataContext("stock", "1d", DAY,
                                  current=pl.DataFrame({"symbol": [SYMBOL, OTHER], "close": [1, 2]}))

    class Engine:
        def get(self, sid):
            return SimpleNamespace(meta={"hs300_paper_ready": sid == ready})

        def has(self, sid):
            return sid in {plain, ready}

        def list_strategies(self):
            return []

        def run_all(self, ctx, *, strategy_ids, **kwargs):
            seen.append((tuple(strategy_ids), ctx.scope_symbols))
            return {sid: StrategyResult(DAY, sid, rows=[], total=0) for sid in strategy_ids}

    engine = Engine()
    service = Mock()
    service.build_strategy_context.return_value = context
    monkeypatch.setattr(screener, "ScreenerService", lambda *a, **k: service)
    monkeypatch.setattr(screener, "_latest_run_date", lambda *a: DAY)
    monkeypatch.setattr(screener, "_scope_pool", lambda pool, hs300, asset_type="stock": [SYMBOL] if hs300 else pool)
    monkeypatch.setattr(screener.strategy_config, "list_overrides", lambda *_: {})
    monkeypatch.setattr(screener, "_coverage_warnings", lambda *a, **k: [])
    monkeypatch.setattr(screener, "_admit_submission", lambda *_: None)
    monkeypatch.setattr(screener.strategy_cache, "write_cache", lambda *a, **kw: writes.append(a[2]))
    monkeypatch.setattr(screener.screener_work.full_batch_work, "run", lambda key, compute, **kw: compute())
    request = _request(repo, strategy_engine=engine)
    result = screener.run_all(request, {"strategy_ids": [plain, ready], "summary_only": True})
    assert set(result["results"]) == {plain, ready}
    assert seen == [((plain,), None), ((ready,), (SYMBOL,))]
    assert writes == [{plain: {"total": 0, "as_of": str(DAY), "rows": []}}]


def test_published_ai_strategy_writes_atomically_and_restores_after_reload_failure(tmp_path, monkeypatch):
    path = tmp_path / "draft.py"
    original = 'META = {\n    "id": "ai_demo",\n    "research_only": True,\n}\n'

    class Engine:
        source = "ai"

        def __init__(self, fail=False):
            self.fail = fail
            self.meta = {"research_only": True}

        def get(self, sid):
            return SimpleNamespace(source="ai", meta=self.meta, file_path=path)

        def reload(self):
            code = path.read_text(encoding="utf-8")
            self.meta = ast.literal_eval(ast.parse(code).body[0].value)
            if self.fail and not self.meta["research_only"]:
                raise RuntimeError("reload failed")

    writes = []
    writer = strategy.atomic_write_text
    monkeypatch.setattr(strategy, "atomic_write_text", lambda target, text: (writes.append(target), writer(target, text))[1])
    monkeypatch.setattr(strategy, "_invalidate_strategy_runtime", Mock())
    monkeypatch.setattr(strategy.strategy_pool, "register", Mock())
    engine = Engine()
    monkeypatch.setattr(strategy, "_get_engine", lambda request: engine)
    path.write_text(original, encoding="utf-8")
    assert strategy.publish_ai_strategy("ai_demo", _request(SimpleNamespace()))["ok"]
    assert len(writes) == 1 and '"research_only": False' in path.read_text(encoding="utf-8")

    path.write_text(original, encoding="utf-8")
    engine = Engine(fail=True)
    monkeypatch.setattr(strategy, "_get_engine", lambda request: engine)
    with pytest.raises(HTTPException) as exc:
        strategy.publish_ai_strategy("ai_demo", _request(SimpleNamespace()))
    assert exc.value.status_code == 500
    assert path.read_text(encoding="utf-8") == original
    assert len(writes) == 3


@pytest.mark.parametrize("change", [None, "daily", "enriched"])
def test_sync_factor_run_pins_both_revisions_around_computation(monkeypatch, tmp_path, change):
    revisions = {"daily": "raw", "enriched": "gen"}
    request = _request(SimpleNamespace(store=SimpleNamespace(data_dir=tmp_path)), backtest_engine=Mock())
    monkeypatch.setattr(backtest, "admit_request", Mock())
    monkeypatch.setattr(backtest, "_release_low_memory_parent_caches", Mock())
    monkeypatch.setattr(registry, "missing_factor_ids", lambda _: [])
    monkeypatch.setattr(backtest, "_daily_data_revisions", lambda root: {"stock": revisions["daily"]})
    monkeypatch.setattr(backtest, "get_enriched_generation", lambda root, asset: revisions["enriched"])

    def run(self, cfg):
        if change:
            revisions[change] = "changed"
        return {"ok": True}

    monkeypatch.setattr(factor.FactorBacktestService, "run", run)
    req = backtest.FactorBacktestRequest(factor_name="test", start=date(2026, 1, 1), end=DAY)
    if change:
        with pytest.raises(HTTPException) as exc:
            backtest.factor_run(req, request)
        assert exc.value.status_code == 409
    else:
        payload = backtest.factor_run(req, request)
        assert payload["daily_data_revisions"] == {"stock": "raw"}
        assert payload["enriched_data_revisions"] == {"stock": "gen"}


def test_snapshot_backtest_does_not_use_live_revisions(monkeypatch, tmp_path):
    monkeypatch.setattr(backtest, "_capture_backtest_revisions", Mock(side_effect=AssertionError))
    assert backtest._stamp_backtest_revisions({}, tmp_path, None) == {"daily_data_revisions": {}}


@pytest.mark.parametrize("request_id", [None, "r1"])
def test_hs300_cold_reconnect_and_membership_eviction(monkeypatch, tmp_path, request_id):
    monkeypatch.setattr(backtest, "_running_jobs", {})
    monkeypatch.setattr(backtest, "_daily_data_revisions", lambda *_: {})
    monkeypatch.setattr(backtest.threading, "Timer", Mock())
    monkeypatch.setattr(current, "read_cached_members", Mock(side_effect=[None, SimpleNamespace(symbols=[OTHER])]))
    options = {"force": False, "hs300": True, "data_dir": tmp_path, "request_id": request_id}
    first, created = backtest._acquire_or_evict_job("cold", **options)
    assert created and first.hs300_members is None
    backtest._finish_job(first, result={"resolved_symbols": [SYMBOL]})
    assert first.hs300_members == frozenset({SYMBOL})
    second, created = backtest._acquire_or_evict_job("cold", **options)
    if request_id:
        assert not created and second is first
    else:
        assert created and second is not first and second.hs300_members == frozenset({OTHER})
        first.expiry_timer.cancel.assert_called_once_with()


def test_blank_query_fields_share_stream_and_cancel_key_with_omitted_fields(monkeypatch, tmp_path):
    blank = dict.fromkeys(("symbols", "start", "end", "params", "overrides", "regime_filter", "position_policy",
                           "position_policy_params", "snapshot", "entry_filters", "filter_data_version"), "  ")
    expected = backtest._strategy_cancel_job_key(urlencode({"strategy_id": "demo"}))
    assert backtest._strategy_cancel_job_key(urlencode({"strategy_id": "demo", **blank})) == expected
    monkeypatch.setattr(backtest, "_cleanup_stale_jobs", Mock())
    monkeypatch.setattr(backtest, "_guard_minute_strategy_backtest", Mock())
    monkeypatch.setattr(backtest, "_daily_data_revisions", lambda *_: {})
    job = backtest._BacktestJob(expected)
    job.done = True
    acquire = Mock(return_value=(job, False))
    monkeypatch.setattr(backtest, "_acquire_or_evict_job", acquire)
    repo = Mock(store=SimpleNamespace(data_dir=tmp_path))
    repo.earliest_daily_date.return_value = None
    asyncio.run(backtest.strategy_stream(_request(repo), strategy_id="demo", **blank))
    assert acquire.call_args.args[0] == expected
    with pytest.raises(HTTPException) as exc:
        asyncio.run(backtest.strategy_stream(_request(repo), strategy_id="demo", hs300=True, **blank))
    assert exc.value.status_code == 422
