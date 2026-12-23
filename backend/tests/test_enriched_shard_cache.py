"""日线分片读取和筛选历史缓存的一致性。"""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import polars as pl
import pytest

from app.enriched_generation import EnrichedPublication
from app.repository import DataStore, KlineRepository, enriched_dirname, enriched_partition_dates
from app.services.screener import ScreenerService

DAY = date(2026, 10, 29)
ASSETS = {
    "stock": ("600000.SH", "000001.SZ"),
    "etf": ("510300.SH", "159915.SZ"),
    "index": ("000001.SH", "399001.SZ"),
}


def _bar(symbol: str, day: date, price: float) -> pl.DataFrame:
    return pl.DataFrame({
        "symbol": [symbol], "date": [day],
        "open": [price], "close": [price], "high": [price], "low": [price],
        "raw_close": [price], "raw_high": [price], "raw_low": [price],
        "volume": [1000.0], "amount": [1000 * price],
    })


def _publish(root: Path, asset: str, price: float, day: date = DAY) -> None:
    path = root / enriched_dirname(asset) / f"date={day}" / "part.parquet"
    publication = EnrichedPublication(root, asset)
    publication.write_parquet(_bar(ASSETS[asset][0], day, price), path)
    publication.commit()


@pytest.fixture(autouse=True)
def _isolate_history(tmp_path, monkeypatch):
    monkeypatch.setattr("app.config.settings.data_dir", tmp_path)
    monkeypatch.setattr("app.indicators.pipeline._custom_signal_exprs", None)
    ScreenerService.clear_history_cache()
    yield
    ScreenerService.clear_history_cache()


@pytest.mark.parametrize("asset", ASSETS)
def test_latest_and_historical_screen_include_shards_and_ignore_unpublished_days(tmp_path, asset):
    root = tmp_path / enriched_dirname(asset)
    for day in (DAY, DAY + timedelta(days=1)):
        folder = root / f"date={day}"
        folder.mkdir(parents=True)
        for i, symbol in enumerate(ASSETS[asset]):
            _bar(symbol, day, 10.0 + i).write_parquet(folder / f"part-{i}.parquet")
    empty = root / "date=2026-11-02"
    empty.mkdir()
    (empty / "part.parquet.tmp").touch()
    store = DataStore(tmp_path)
    try:
        repo = KlineRepository(store)
        latest, day = repo.get_enriched_latest_asset(asset)
        assert day == date(2026, 10, 30)
        assert sorted(latest["close"].to_list()) == [10.0, 11.0]
        result = ScreenerService(repo, asset).run(DAY, ["close > 10"])
        assert [row["symbol"] for row in result.rows] == [ASSETS[asset][1]]
    finally:
        store.close()


def test_partition_dates_count_shards_once_and_respect_closed_range(tmp_path):
    root = tmp_path / "kline_daily_enriched"
    for name in ("2026-10-28", "2026-10-29", "2026-10-30", "2026-11-02", "2026-13-01"):
        folder = root / f"date={name}"
        folder.mkdir(parents=True)
        if name != "2026-10-30":
            (folder / "part-0.parquet").touch()
            (folder / "part-1.parquet").touch()
    assert enriched_partition_dates(tmp_path, "stock", DAY, date(2026, 11, 2)) == [DAY, date(2026, 11, 2)]


def test_historical_screen_reads_shard_when_latest_day_has_standard_file(tmp_path):
    _publish(tmp_path, "stock", 11.0, DAY + timedelta(days=1))
    folder = tmp_path / "kline_daily_enriched" / f"date={DAY}"
    folder.mkdir()
    _bar("600000.SH", DAY, 10.0).write_parquet(folder / "part-0.parquet")
    store = DataStore(tmp_path)
    try:
        service = ScreenerService(KlineRepository(store))
        result = service.run(DAY, ["close = 10"])
        assert [row["symbol"] for row in result.rows] == ["600000.SH"]
    finally:
        store.close()


@pytest.mark.parametrize("asset", ASSETS)
def test_history_reuses_unchanged_window_but_reloads_same_day_correction(tmp_path, asset):
    _publish(tmp_path, asset, 10.0)
    store = DataStore(tmp_path)
    try:
        repo = KlineRepository(store)
        service = ScreenerService(repo, asset)
        original = service._load_enriched_history(DAY, 5)
        assert original["close"].to_list() == [10.0]
        _publish(tmp_path, asset, 12.0, DAY + timedelta(days=1))
        assert ScreenerService(repo, asset)._load_enriched_history(DAY, 5) is original
        _publish(tmp_path, asset, 11.0)
        repo.refresh_cache()
        assert service._load_enriched_history(DAY, 5)["close"].to_list() == [11.0]
    finally:
        store.close()


def test_history_is_scoped_to_directory_even_if_generation_is_shared(tmp_path):
    for dirname, price in (("a", 10.0), ("b", 20.0)):
        root = tmp_path / dirname
        folder = root / "kline_etf_enriched" / f"date={DAY}"
        folder.mkdir(parents=True)
        _bar("510300.SH", DAY, price).write_parquet(folder / "part.parquet")
        (root / ".matrix_generation_etf.json").write_text('{"generation": "shared"}')
        store = DataStore(root, defer_database=True)
        try:
            service = ScreenerService(KlineRepository(store), "etf")
            assert service._load_enriched_history(DAY, 5)["close"].to_list() == [price]
        finally:
            store.close()


def test_partial_publication_neither_reuses_history_nor_populates_latest(tmp_path):
    from app.services.shared_work import WorkBusyError

    _publish(tmp_path, "etf", 10.0)
    store = DataStore(tmp_path, defer_database=True)
    try:
        repo = KlineRepository(store)
        service = ScreenerService(repo, "etf")
        assert service._load_enriched_history(DAY, 5)["close"].item() == 10.0
        publication = EnrichedPublication(tmp_path, "etf")
        out = tmp_path / "kline_etf_enriched" / f"date={DAY}" / "part.parquet"
        publication.write_parquet(_bar("510300.SH", DAY, 12.0), out)
        try:
            assert repo.get_enriched_latest_asset("etf")[0].is_empty()
            with pytest.raises(WorkBusyError):
                service._load_enriched_history(DAY, 5)
        finally:
            publication.commit()
        assert repo.get_enriched_latest_asset("etf")[0]["close"].item() == 12.0
        assert service._load_enriched_history(DAY, 5)["close"].item() == 12.0
    finally:
        store.close()


def test_history_rejects_revision_during_computation(tmp_path, monkeypatch):
    from app.indicators import pipeline
    from app.services.shared_work import WorkBusyError

    _publish(tmp_path, "etf", 10.0)
    store = DataStore(tmp_path, defer_database=True)
    service = ScreenerService(KlineRepository(store), "etf")
    compute = pipeline.compute_indicators

    def revise_after_read(frame):
        _publish(tmp_path, "etf", 11.0)
        return compute(frame)

    try:
        with monkeypatch.context() as patch:
            patch.setattr(pipeline, "compute_indicators", revise_after_read)
            with pytest.raises(WorkBusyError):
                service._load_enriched_history(DAY, 5)
        assert service._load_enriched_history(DAY, 5)["close"].item() == 11.0
    finally:
        store.close()


def test_history_without_version_is_never_shared(tmp_path, monkeypatch):
    _publish(tmp_path, "etf", 10.0)
    store = DataStore(tmp_path, defer_database=True)
    repo = KlineRepository(store)
    monkeypatch.setattr(repo, "get_enriched_generation_snapshot", None)
    monkeypatch.setattr(repo, "get_matrix_data_generation", None)
    try:
        service = ScreenerService(repo, "etf")
        assert service._load_enriched_history(DAY, 5)["close"].item() == 10.0
        _publish(tmp_path, "etf", 11.0)
        assert service._load_enriched_history(DAY, 5)["close"].item() == 11.0
    finally:
        store.close()


def test_monitor_history_uses_only_days_before_target_and_reloads_prior_revision(tmp_path):
    _publish(tmp_path, "etf", 9.0, DAY - timedelta(days=2))
    _publish(tmp_path, "etf", 10.0, DAY - timedelta(days=1))
    store = DataStore(tmp_path, defer_database=True)
    try:
        service = ScreenerService(KlineRepository(store), "etf")
        before = service._load_enriched_history(DAY, 1, include_target=False)
        assert before["close"].to_list() == [10.0]
        _publish(tmp_path, "etf", 12.0)
        assert service._load_enriched_history(DAY, 1, include_target=False) is before
        _publish(tmp_path, "etf", 11.0, DAY - timedelta(days=1))
        assert service._load_enriched_history(DAY, 1, include_target=False)["close"].to_list() == [11.0]
    finally:
        store.close()


def test_warm_history_slice_is_rejected_after_revision(tmp_path):
    first = DAY - timedelta(days=130)
    _publish(tmp_path, "stock", 8.0, first)
    _publish(tmp_path, "stock", 9.0, DAY - timedelta(days=1))
    _publish(tmp_path, "stock", 10.0)
    store = DataStore(tmp_path)
    try:
        repo = KlineRepository(store)
        repo.refresh_cache()
        service = ScreenerService(repo)
        assert service._load_enriched_history(DAY, 1)["close"].to_list() == [9.0, 10.0]
        _publish(tmp_path, "stock", 11.0)
        assert service._load_enriched_history(DAY, 1)["close"].to_list() == [9.0, 11.0]
    finally:
        store.close()


def test_screener_api_returns_retryable_response_during_publication(tmp_path):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.api.screener import router
    from app.bootstrap.errors import register_exception_handlers

    store = DataStore(tmp_path, defer_database=True)
    app = FastAPI()
    app.state.repo = KlineRepository(store)
    app.include_router(router)
    register_exception_handlers(app)
    publication = EnrichedPublication(tmp_path)
    publication.begin()
    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            response = client.post("/api/screener/run", json={"as_of": str(DAY), "conditions": ["close > 0"]})
        assert response.status_code == 503
        assert response.json()["code"] == "work_busy"
        assert response.headers["Retry-After"]
    finally:
        publication.abandon()
        store.close()


def test_refresh_restores_missing_traded_symbols_from_raw_shards(tmp_path):
    _publish(tmp_path, "stock", 9.0, DAY - timedelta(days=98))
    _publish(tmp_path, "stock", 10.0, DAY - timedelta(days=1))
    _publish(tmp_path, "stock", 11.0)
    folder = tmp_path / "kline_daily" / f"date={DAY}"
    folder.mkdir(parents=True)
    for i, symbol in enumerate(ASSETS["stock"]):
        _bar(symbol, DAY, 11.0 + i).drop("raw_close", "raw_high", "raw_low").write_parquet(
            folder / f"part-{i}.parquet"
        )
    store = DataStore(tmp_path)
    try:
        frame, day = KlineRepository(store).get_enriched_latest()
        assert day == DAY
        assert sorted(frame["close"].to_list()) == [11.0, 12.0]
    finally:
        store.close()


def test_refresh_false_skips_cold_stock_partition(tmp_path):
    _publish(tmp_path, "stock", 10.0)
    store = DataStore(tmp_path, defer_database=True)
    try:
        frame, day = KlineRepository(store).get_enriched_latest_asset("stock", refresh=False)
        assert frame.is_empty() and day is None
        assert not store.database_initialized
    finally:
        store.close()


@pytest.mark.parametrize("asset", ASSETS)
def test_hot_latest_reloads_external_correction_and_new_day(tmp_path, asset):
    _publish(tmp_path, asset, 10.0)
    store = DataStore(tmp_path)
    try:
        repo = KlineRepository(store)
        service = ScreenerService(repo, asset)
        assert repo.get_enriched_latest_asset(asset)[0]["close"].item() == 10.0
        _publish(tmp_path, asset, 12.0)
        result = service.run(DAY, ["close > 11"])
        assert [row["close"] for row in result.rows] == [12.0]
        tomorrow = DAY + timedelta(days=1)
        _publish(tmp_path, asset, 13.0, tomorrow)
        assert service.latest_date() == tomorrow
        assert repo.get_enriched_latest_asset(asset)[0]["close"].item() == 13.0
    finally:
        store.close()


@pytest.mark.parametrize("asset", ASSETS)
def test_nonblocking_latest_rejects_stale_disk_frame_but_preserves_pending_quotes(tmp_path, asset, monkeypatch):
    _publish(tmp_path, asset, 10.0)
    store = DataStore(tmp_path)
    try:
        repo = KlineRepository(store)
        assert repo.get_enriched_latest_asset(asset)[1] == DAY
        refresh = "_refresh_enriched" if asset == "stock" else "_refresh_etf_enriched"
        monkeypatch.setattr(repo, refresh, lambda: pytest.fail("不应在轮询线程重算指标"))
        _publish(tmp_path, asset, 11.0)
        frame, day = repo.get_enriched_latest_asset(asset, refresh=False)
        assert frame.is_empty() and day is None
        repo.flush_live_enriched_asset(asset, _bar(ASSETS[asset][0], DAY, 13.0), persist=False)
        repo.persist_live_enriched_asset(asset, _bar(ASSETS[asset][0], DAY, 12.0), merge=False)
        frame, day = repo.get_enriched_latest_asset(asset, refresh=False)
        assert day == DAY and frame["close"].item() == 13.0
    finally:
        store.close()


@pytest.mark.parametrize("asset", ASSETS)
def test_custom_screen_rejects_in_progress_or_mixed_revision(tmp_path, asset, monkeypatch):
    from app.services.shared_work import WorkBusyError

    _publish(tmp_path, asset, 10.0)
    store = DataStore(tmp_path)
    try:
        repo = KlineRepository(store)
        service = ScreenerService(repo, asset)
        assert repo.get_enriched_latest_asset(asset)[1] == DAY
        publication = EnrichedPublication(tmp_path, asset)
        publication.begin()
        try:
            with pytest.raises(WorkBusyError):
                service.run(DAY, ["close > 0"])
            assert repo.get_enriched_latest_asset(asset, refresh=False)[0].is_empty()
        finally:
            publication.abandon()
        load = service._load_enriched_for_date

        def revise_after_load(day):
            frame = load(day)
            _publish(tmp_path, asset, 11.0)
            return frame

        monkeypatch.setattr(service, "_load_enriched_for_date", revise_after_load)
        with pytest.raises(WorkBusyError):
            service.run(DAY, ["close > 0"])
    finally:
        store.close()


def test_history_clear_during_load_prevents_stale_metadata_from_repopulating_cache(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    _publish(tmp_path, "etf", 10.0)
    store = DataStore(tmp_path, defer_database=True)
    repo = KlineRepository(store)
    service = ScreenerService(repo, "etf")
    ready, resume = Event(), Event()
    original = pl.DataFrame({"symbol": ["510300.SH"], "name": ["旧名"]})
    repo._etf_instruments_cache = original
    get_instruments = repo.get_instruments_asset

    def pause_after_read(asset):
        result = get_instruments(asset)
        ready.set()
        assert resume.wait(5)
        return result

    monkeypatch.setattr(repo, "get_instruments_asset", pause_after_read)
    try:
        with ThreadPoolExecutor(1) as executor:
            future = executor.submit(service._load_enriched_history, DAY, 5)
            try:
                assert ready.wait(5)
                repo._etf_instruments_cache = original.with_columns(pl.lit("新名").alias("name"))
                ScreenerService.clear_history_cache("etf")
            finally:
                resume.set()
            assert future.result(5)["name"].item() == "旧名"
        assert service._load_enriched_history(DAY, 5)["name"].item() == "新名"
    finally:
        store.close()


def test_warm_history_does_not_count_missing_target_as_a_trading_day(tmp_path):
    for offset in (-130, -2, -1, 1):
        _publish(tmp_path, "stock", 200.0 + offset, DAY + timedelta(days=offset))
    store = DataStore(tmp_path)
    try:
        repo = KlineRepository(store)
        repo.refresh_cache()
        assert repo.get_enriched_history(DAY, 1, include_target=False)["close"].to_list() == [199.0]
    finally:
        store.close()


def test_strategy_context_rejects_mixed_versions_between_current_and_history(tmp_path):
    from types import SimpleNamespace

    from app.services.shared_work import WorkBusyError

    _publish(tmp_path, "etf", 10.0)
    store = DataStore(tmp_path, defer_database=True)
    service = ScreenerService(KlineRepository(store), "etf")

    def history_bars(*args, **kwargs):
        _publish(tmp_path, "etf", 11.0)
        return 2

    try:
        with pytest.raises(WorkBusyError):
            service.build_strategy_context(SimpleNamespace(required_history_bars=history_bars), DAY, ["demo"])
    finally:
        store.close()


@pytest.mark.parametrize("merge", [False, True, None])
def test_index_publications_invalidate_cached_history(tmp_path, merge):
    _publish(tmp_path, "index", 10.0)
    store = DataStore(tmp_path)
    try:
        repo = KlineRepository(store)
        service = ScreenerService(repo, "index")
        assert service._load_enriched_history(DAY, 1)["close"].item() == 10.0
        incoming = _bar(ASSETS["index"][0], DAY, 11.0)
        if merge is None:
            repo.append_index_enriched(incoming)
        else:
            repo.persist_live_enriched_asset("index", incoming, merge=merge)
        assert service._load_enriched_history(DAY, 1)["close"].item() == 11.0
    finally:
        store.close()


@pytest.mark.parametrize("asset", ASSETS)
def test_live_tick_while_warming_wins_over_earlier_disk_read(tmp_path, asset, monkeypatch):
    from app.repository import cache_mixin

    _publish(tmp_path, asset, 10.0)
    store = DataStore(tmp_path)
    try:
        repo = KlineRepository(store)
        read = cache_mixin.read_parquet_partition

        def deliver_quote_after_read(*args, **kwargs):
            frame = read(*args, **kwargs)
            repo.flush_live_enriched_asset(asset, _bar(ASSETS[asset][0], DAY, 12.0), persist=False)
            return frame

        monkeypatch.setattr(cache_mixin, "read_parquet_partition", deliver_quote_after_read)
        frame, day = repo.get_enriched_latest_asset(asset)
        assert day == DAY and frame["close"].item() == 12.0
    finally:
        store.close()


@pytest.mark.parametrize("asset", ASSETS)
@pytest.mark.parametrize("columns", [None, ["date", "close"]])
def test_detail_does_not_overlay_external_correction_with_old_price(tmp_path, asset, columns):
    _publish(tmp_path, asset, 10.0)
    store = DataStore(tmp_path)
    try:
        repo = KlineRepository(store)
        assert repo.get_enriched_latest_asset(asset)[1] == DAY
        _publish(tmp_path, asset, 11.0)
        frame = repo.get_daily_asset(asset, ASSETS[asset][0], DAY, DAY, columns, refresh_latest=False)
        assert frame["close"].to_list() == [11.0]
    finally:
        store.close()


@pytest.mark.parametrize("batch", [False, True])
def test_corrected_history_with_later_live_overlay(tmp_path, batch):
    symbol = ASSETS["stock"][0]
    tomorrow = DAY + timedelta(days=1)
    _publish(tmp_path, "stock", 10.0)
    _publish(tmp_path, "stock", 11.0, tomorrow)
    store = DataStore(tmp_path)
    try:
        repo = KlineRepository(store)
        assert repo.get_enriched_latest()[1] == tomorrow
        repo.flush_live_enriched_asset("stock", _bar(symbol, tomorrow, 12.0), persist=False)
        _publish(tmp_path, "stock", 9.0)
        if batch:
            frame = repo.get_daily_batch([symbol], DAY, tomorrow, ["date", "close"])
        else:
            frame = repo.get_daily(symbol, DAY, tomorrow, ["date", "close"])
        assert frame["close"].to_list() == [9.0, 12.0]
    finally:
        store.close()


def test_daily_batch_respects_lower_bound_and_keeps_missing_live_symbols(tmp_path):
    first, second = ASSETS["stock"]
    tomorrow = DAY + timedelta(days=1)
    store = DataStore(tmp_path)
    try:
        repo = KlineRepository(store)
        repo.append_enriched(pl.concat([_bar(first, DAY, 10.0), _bar(second, DAY, 11.0)]))
        repo.flush_live_enriched_asset("stock", _bar(first, DAY, 12.0), persist=False)
        assert repo.get_daily_batch([first], tomorrow, tomorrow).is_empty()
        frame = repo.get_daily_batch([first, second], DAY, DAY, ["symbol", "close"])
        assert dict(frame.iter_rows()) == {first: 12.0, second: 11.0}
        prices = repo.get_daily_batch([first, second], DAY, DAY, ["close"])
        assert prices.columns == ["close"] and prices["close"].to_list() == [11.0, 12.0]
    finally:
        store.close()


@pytest.mark.parametrize("asset", ASSETS)
def test_merge_live_quote_cannot_resurrect_a_stale_disk_snapshot(tmp_path, asset):
    first, other = ASSETS[asset]
    _publish(tmp_path, asset, 10.0)
    store = DataStore(tmp_path)
    try:
        repo = KlineRepository(store)
        assert repo.get_enriched_latest_asset(asset)[1] == DAY
        _publish(tmp_path, asset, 11.0)
        repo.merge_live_enriched_asset(asset, _bar(other, DAY, 12.0), persist=False)
        frame = repo.get_daily_asset(asset, first, DAY, DAY, ["close"], refresh_latest=False)
        assert frame["close"].item() == 11.0
        frame = repo.get_daily_asset(asset, other, DAY, DAY, ["close"], refresh_latest=False)
        assert frame["close"].item() == 12.0
    finally:
        store.close()


@pytest.mark.parametrize("asset", ASSETS)
@pytest.mark.parametrize("mode", ["pending", "confirmed", "sync"])
def test_partial_live_merge_does_not_claim_an_unrelated_correction(tmp_path, asset, mode, monkeypatch):
    first, other = ASSETS[asset]
    _publish(tmp_path, asset, 10.0)
    store = DataStore(tmp_path)
    try:
        repo = KlineRepository(store)
        assert repo.get_enriched_latest_asset(asset)[1] == DAY
        live = _bar(other, DAY, 12.0)
        if mode == "sync":
            persist = repo._persist_live_partition

            def revise_then_write(*args, **kwargs):
                _publish(tmp_path, asset, 11.0)
                return persist(*args, **kwargs)

            monkeypatch.setattr(repo, "_persist_live_partition", revise_then_write)
            repo.merge_live_enriched_asset(asset, live)
        else:
            repo.merge_live_enriched_asset(asset, live, persist=False)
            frame, _ = repo.get_enriched_latest_asset(asset, refresh=False)
            assert dict(frame.select("symbol", "close").iter_rows()) == {first: 10.0, other: 12.0}
            _publish(tmp_path, asset, 11.0)
            if mode == "confirmed":
                repo.persist_live_enriched_asset(asset, live, merge=True)
        if mode != "pending":
            # 已确认的局部写入不能把 pending 子集绑定到新 generation。
            frame, day = repo.get_enriched_latest_asset(asset, refresh=False)
            assert frame.is_empty() and day is None
        for symbol, price in ((first, 11.0), (other, 12.0)):
            detail = repo.get_daily_asset(asset, symbol, DAY, DAY, ["close"], refresh_latest=False)
            assert detail["close"].item() == price
        _publish(tmp_path, asset, 13.0)
        frame, _ = repo.get_enriched_latest_asset(asset, refresh=False)
        if mode == "pending":
            assert dict(frame.select("symbol", "close").iter_rows()) == {other: 12.0}
        else:
            assert frame.is_empty()
    finally:
        store.close()


@pytest.mark.parametrize("asset", ASSETS)
@pytest.mark.parametrize("warm", [False, True])
def test_staged_partial_quotes_do_not_hide_other_symbols_or_later_revisions(tmp_path, asset, warm):
    from app.services.quote_service import QuoteService

    first, other = ASSETS[asset]
    _publish(tmp_path, asset, 10.0)
    store = DataStore(tmp_path)
    try:
        repo = KlineRepository(store)
        if warm:
            assert repo.get_enriched_latest_asset(asset)[1] == DAY
        quotes = QuoteService()
        quotes._repo = repo
        live = _bar(other, DAY, 12.0)
        repo.merge_live_enriched_asset(asset, live, persist=False)
        quotes._stage_live_write(asset, live, merge=True, enriched=True)
        assert quotes._flush_pending_to_disk(force=True)

        result = ScreenerService(repo, asset).run(DAY, ["close > 0"])
        assert {row["symbol"]: row["close"] for row in result.rows} == {first: 10.0, other: 12.0}
        repo.append_enriched_asset(asset, _bar(other, DAY, 13.0))
        detail = repo.get_daily_asset(asset, other, DAY, DAY, ["close"], refresh_latest=False)
        assert detail["close"].item() == 13.0
    finally:
        store.close()


def test_first_partition_published_after_empty_start_can_warm_latest(tmp_path):
    store = DataStore(tmp_path)
    try:
        repo = KlineRepository(store)
        assert repo.get_enriched_latest()[1] is None
        repo.append_enriched(_bar(ASSETS["stock"][0], DAY, 10.0))
        frame, day = repo.get_enriched_latest()
        assert day == DAY and frame["close"].item() == 10.0
    finally:
        store.close()


def test_partial_persist_reloads_new_storage_column_on_another_symbol(tmp_path):
    first, other = ASSETS["stock"]
    initial = _bar(first, DAY, 10.0)
    live = _bar(other, DAY, 12.0)
    timestamp = 1793257200000
    store = DataStore(tmp_path)
    try:
        repo = KlineRepository(store)
        repo.flush_live_enriched_asset("stock", initial)
        repo.merge_live_enriched_asset("stock", live, persist=False)
        repo.append_enriched(initial.with_columns(pl.lit(timestamp).alias("quote_ts")))
        repo.persist_live_enriched_asset("stock", live, merge=True)

        frame, day = repo.get_enriched_latest()
        assert day == DAY
        assert dict(frame.select("symbol", "quote_ts").iter_rows()) == {first: timestamp, other: None}
        repo.append_enriched(_bar(other, DAY, 13.0))
        assert repo.get_daily(other, DAY, DAY, ["close"], refresh_latest=False)["close"].item() == 13.0
    finally:
        store.close()


def test_old_write_without_timestamp_does_not_confirm_newer_pending_quote(tmp_path):
    symbol = ASSETS["stock"][0]
    old = _bar(symbol, DAY, 10.0)
    live = old.with_columns(pl.lit(1793257200000).alias("quote_ts"))
    store = DataStore(tmp_path)
    try:
        repo = KlineRepository(store)
        repo.flush_live_enriched_asset("stock", live, persist=False)
        repo.persist_live_enriched_asset("stock", old, merge=False)
        _publish(tmp_path, "stock", 11.0)
        frame, day = repo.get_enriched_latest(refresh=False)
        assert day == DAY and frame["quote_ts"].item() == 1793257200000
        repo.persist_live_enriched_asset("stock", live, merge=False)
        _publish(tmp_path, "stock", 12.0)
        assert repo.get_enriched_latest(refresh=False)[0].is_empty()
    finally:
        store.close()


def test_repeated_partial_ticks_keep_all_pending_symbols_across_revisions(tmp_path):
    asset = "index"
    first, other = ASSETS[asset]
    _publish(tmp_path, asset, 10.0)
    store = DataStore(tmp_path)
    try:
        repo = KlineRepository(store)
        assert repo.get_enriched_latest_asset(asset)[1] == DAY
        for symbol, value in ((other, 11.0), ("000300.SH", 12.0), (other, 13.0)):
            repo.merge_live_enriched_asset(asset, _bar(symbol, DAY, value), persist=False)
        _publish(tmp_path, asset, 15.0)
        frame, _ = repo.get_enriched_latest_asset(asset, refresh=False)
        assert dict(frame.select("symbol", "close").iter_rows()) == {other: 13.0, "000300.SH": 12.0}
        repo.persist_live_enriched_asset(asset, frame, merge=True)
        _publish(tmp_path, asset, 16.0)
        assert repo.get_enriched_latest_asset(asset, refresh=False)[0].is_empty()
        assert repo.get_daily_asset(asset, first, DAY, DAY, ["close"])["close"].item() == 16.0
    finally:
        store.close()


@pytest.mark.parametrize("asset", ASSETS)
@pytest.mark.parametrize("action", ["refresh", "reload", "no_disk"])
def test_pending_quotes_survive_cache_refresh_but_not_explicit_clear(tmp_path, asset, action):
    from types import SimpleNamespace

    from app.api.data import refresh_cache

    if action != "no_disk":
        _publish(tmp_path, "stock", 10.0)
        if asset != "stock":
            _publish(tmp_path, asset, 10.0)
    store = DataStore(tmp_path)
    try:
        repo = KlineRepository(store)
        live = _bar(ASSETS[asset][0], DAY, 12.0)
        repo.flush_live_enriched_asset(asset, live, persist=False)
        if action == "reload":
            refresh_cache(SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(repo=repo))))
        else:
            repo.refresh_cache()
        frame, day = repo.get_enriched_latest_asset(asset, refresh=False)
        assert day == DAY and frame["close"].item() == 12.0
        repo.clear_cache()
        assert repo.get_enriched_latest_asset(asset, refresh=False)[0].is_empty()
    finally:
        store.close()


@pytest.mark.parametrize("merge", [False, True])
def test_equal_quote_during_publication_is_not_acknowledged_until_retry(tmp_path, merge):
    from app.enriched_generation import EnrichedGenerationUnavailableError

    store = DataStore(tmp_path)
    try:
        repo = KlineRepository(store)
        live = _bar(ASSETS["stock"][0], DAY, 10.0)
        repo.append_enriched(live)
        repo.flush_live_enriched_asset("stock", live, persist=False)
        publication = EnrichedPublication(tmp_path, "stock")
        publication.begin()
        try:
            with pytest.raises(EnrichedGenerationUnavailableError):
                repo.persist_live_enriched_asset("stock", live, merge=merge)
        finally:
            publication.abandon()
        repo.persist_live_enriched_asset("stock", live, merge=merge)
        _publish(tmp_path, "stock", 12.0)
        assert repo.get_enriched_latest(refresh=False)[0].is_empty()
    finally:
        store.close()


def test_noop_live_write_does_not_bind_cache_to_intervening_generation(tmp_path, monkeypatch):
    first, other = ASSETS["stock"]
    _publish(tmp_path, "stock", 10.0)
    store = DataStore(tmp_path)
    try:
        repo = KlineRepository(store)
        assert repo.get_enriched_latest()[1] == DAY
        original_upsert = repo._optimistic_upsert_partition
        intervened = False

        def publish_unrelated_quote_before_noop(*args, **kwargs):
            nonlocal intervened
            if not intervened:
                intervened = True
                publication = EnrichedPublication(tmp_path, "stock")
                publication.write_parquet(
                    pl.concat([_bar(other, DAY, 11.0), _bar(first, DAY, 10.0)]),
                    tmp_path / "kline_daily_enriched" / f"date={DAY}" / "part.parquet",
                )
                publication.commit()
            return original_upsert(*args, **kwargs)

        monkeypatch.setattr(repo, "_optimistic_upsert_partition", publish_unrelated_quote_before_noop)
        repo.merge_live_enriched_asset("stock", _bar(first, DAY, 10.0))

        # The no-op write saw the concurrent partition, but must not claim its newer
        # generation for a cache frame assembled before that publication.
        assert intervened
        frame, day = repo.get_enriched_latest(refresh=False)
        assert frame.is_empty() and day is None
        frame, day = repo.get_enriched_latest()
        assert day == DAY
        assert dict(frame.select("symbol", "close").iter_rows()) == {first: 10.0, other: 11.0}
    finally:
        store.close()


def test_idempotent_partial_persist_does_not_bind_pending_subset_to_new_generation(tmp_path):
    first, other = ASSETS["stock"]
    path = tmp_path / "kline_daily_enriched" / f"date={DAY}" / "part.parquet"
    path.parent.mkdir(parents=True)
    initial = pl.concat([_bar(other, DAY, 12.0), _bar(first, DAY, 10.0)])
    publication = EnrichedPublication(tmp_path, "stock")
    publication.write_parquet(initial, path)
    publication.commit()

    store = DataStore(tmp_path)
    try:
        repo = KlineRepository(store)
        assert repo.get_enriched_latest()[1] == DAY
        pending = _bar(other, DAY, 12.0)
        repo.merge_live_enriched_asset("stock", pending, persist=False)

        corrected = pl.concat([_bar(other, DAY, 12.0), _bar(first, DAY, 11.0)])
        publication = EnrichedPublication(tmp_path, "stock")
        publication.write_parquet(corrected, path)
        publication.commit()

        # 幂等确认只覆盖一只标的，不能把该子集绑定到完整分区版本。
        repo.persist_live_enriched_asset("stock", pending, merge=True)
        frame, day = repo.get_enriched_latest(refresh=False)
        assert frame.is_empty() and day is None
    finally:
        store.close()


def test_scoped_daily_read_remains_available_during_unrelated_repair(tmp_path):
    from app.services import daily_health
    from app.services.data_integrity import IntegrityIssue

    first, other = ASSETS["stock"]
    _publish(tmp_path, "stock", 10.0)
    store = DataStore(tmp_path)
    try:
        repo = KlineRepository(store)
        assert repo.get_enriched_latest()[1] == DAY
        daily_health.record_issues(tmp_path, [IntegrityIssue(DAY, "kline_daily", "invalid", (other,))])
        frame = repo.get_daily(first, DAY, DAY, ["close"], refresh_latest=False)
        assert frame["close"].item() == 10.0
        with pytest.raises(daily_health.DailyIntegrityError):
            repo.get_daily(other, DAY, DAY, ["close"], refresh_latest=False)
        with pytest.raises(daily_health.DailyIntegrityError):
            repo.get_enriched_latest(refresh=False)
    finally:
        store.close()


@pytest.mark.parametrize("asset", ASSETS)
@pytest.mark.parametrize("action", ["merge", "flush", "pending"])
@pytest.mark.parametrize("legacy_partition", [False, True])
def test_confirmed_live_snapshot_tracks_later_correction(tmp_path, asset, action, legacy_partition):
    from app.indicators.pipeline import ENRICHED_STORAGE_COLS

    symbol = ASSETS[asset][0]
    live = _bar(symbol, DAY, 10.0)
    if legacy_partition:
        folder = tmp_path / enriched_dirname(asset) / f"date={DAY}"
        folder.mkdir(parents=True)
        live.select(c for c in ENRICHED_STORAGE_COLS if c in live.columns).write_parquet(folder / "part.parquet")
    store = DataStore(tmp_path)
    try:
        repo = KlineRepository(store)
        if action == "pending":
            repo.flush_live_enriched_asset(asset, live, persist=False)
            repo.persist_live_enriched_asset(asset, live, merge=False)
        else:
            write = getattr(repo, f"{action}_live_enriched_asset")
            write(asset, live)
            write(asset, live)  # 幂等写也必须保留已确认版本
        assert repo.get_enriched_latest_asset(asset, refresh=False)[0]["close"].item() == 10.0
        _publish(tmp_path, asset, 11.0)
        assert repo.get_enriched_latest_asset(asset, refresh=False)[0].is_empty()
    finally:
        store.close()
