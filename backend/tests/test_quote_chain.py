"""Provider -> per-asset merge -> cache -> list/detail/latest, with no reader fetches."""
import time
from datetime import date, datetime
from types import SimpleNamespace
from unittest.mock import Mock

import polars as pl
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import intraday, kline
from app.api import watchlist as watchlist_api
from app.enriched_generation import get_enriched_generation
from app.market_time import CN_TZ
from app.services import preferences, quote_service, watchlist
from app.services.heavy_job_limiter import HeavyJobLimitTimeoutError
from app.strategy.custom_signals import seed_if_empty
from app.tickflow.capabilities import CapabilitySet
from app.tickflow.repository import DataStore, KlineRepository


def test_unlisted_etf_follows_its_own_quote_and_read_paths(tmp_path, monkeypatch):
    repo = KlineRepository(DataStore(tmp_path))
    service = quote_service.QuoteService()
    service.set_repo(repo)
    monkeypatch.setattr(service._quote_demand, "symbols", lambda _: {"588490.SH"})
    assert service._wanted_quotes()["etf"] == {"588490.SH"}
    assert repo.resolve_asset_type("588490.SH") == "etf"


def test_quote_batch_can_mix_untimed_rows_with_late_non_null_columns(monkeypatch):
    now = datetime(2026, 11, 6, 10, tzinfo=CN_TZ)
    stamp = int(now.timestamp() * 1000)
    monkeypatch.setattr(quote_service, "cn_today", now.date)
    monkeypatch.setattr(quote_service, "cn_now", lambda: now)
    rows = [{"symbol": f"{i:06d}.SZ", "last_price": 10., "timestamp": None,
             "turnover_rate": None, "change_pct": None} for i in range(101)]
    rows[-1].update(timestamp=stamp, turnover_rate=.01, change_pct=.02)
    daily = quote_service.QuoteService._build_daily(rows)
    assert daily["quote_ts"].to_list() == [None] * 100 + [stamp]
    assert quote_service.QuoteService._build_quote_extra(rows)["turnover_rate"][-1] == 1.
    assert quote_service.QuoteService._build_index_quotes(rows)["change_pct"][-1] == 2.


@pytest.mark.parametrize("merge", [True, False])
def test_pending_writer_returns_only_current_rows_with_metadata(tmp_path, merge):
    repo = KlineRepository(DataStore(tmp_path))
    repo._instruments_cache = pl.DataFrame({"symbol": ["600519.SH"], "name": ["贵州茅台"]})
    today = date(2026, 11, 6)
    other = pl.DataFrame({"symbol": ["600000.SH"], "date": [today], "close": [9.]})
    assert repo.flush_live_enriched_asset("stock", other) is None
    update = pl.DataFrame({"symbol": ["600519.SH"] * 2, "date": [today] * 2, "close": [10., 11.]})
    write = repo.merge_live_enriched_asset if merge else repo.flush_live_enriched_asset
    current = write("stock", update, persist=False)
    assert current.to_dicts() == [{"symbol": "600519.SH", "name": "贵州茅台", "date": today, "close": 11.}]
    latest, _ = repo.get_enriched_latest(refresh=False)
    assert latest.height == (2 if merge else 1)
    assert latest.filter(pl.col("symbol") == "600519.SH").equals(current)
    assert write("stock", update) is None


@pytest.fixture
def intraday_round(tmp_path, monkeypatch):
    from app.strategy.monitor import MonitorRuleEngine

    now = datetime(2026, 11, 6, 10, 0, 10, tzinfo=CN_TZ)
    monkeypatch.setattr("app.config.settings.data_dir", tmp_path)
    monkeypatch.setattr(quote_service, "cn_today", now.date)
    monkeypatch.setattr(quote_service, "cn_now", lambda: now)
    monkeypatch.setattr(quote_service, "_persist_last_fetch", lambda *_: None)
    monkeypatch.setattr("app.strategy.paper.list_account_ids", lambda _: ["test"])
    submitted = []
    monkeypatch.setattr("app.strategy.paper.evaluate_intraday", lambda _, rows, **kw: submitted.append(rows) or [])
    monkeypatch.setattr("app.strategy.paper_auto.on_rule_events", lambda *a, **kw: [])
    service = quote_service.QuoteService()
    monkeypatch.setattr(service, "_maybe_send_system_notifications", lambda *_: None)
    monkeypatch.setattr(service, "_maybe_send_webhook", lambda *_: None)
    repo = KlineRepository(DataStore(tmp_path))
    repo._instruments_cache = pl.DataFrame({"symbol": ["600519.SH"]})
    repo.save_etf_instruments(pl.DataFrame({"symbol": ["510300.SH"], "name": ["ETF"]}))
    service.set_repo(repo)
    engine = MonitorRuleEngine()
    service.set_app_state(SimpleNamespace(repo=repo, monitor_engine=engine))
    assets = {"600519.SH": "stock", "600000.SH": "stock", "510300.SH": "etf", "000001.SH": "index"}
    records = {
        s: {"symbol": s, "last_price": 11., "open": 10., "high": 11., "low": 9., "volume": 200.,
            "prev_close": 10., "amount": 220000., "timestamp": int(now.timestamp() * 1000)}
        for s in assets
    }
    for asset in ("stock", "etf", "index"):
        bars = quote_service.QuoteService._build_daily([row for s, row in records.items() if assets[s] == asset])
        repo.append_daily_asset(asset, bars.with_columns(pl.lit(date(2026, 11, 5)).alias("date")))
    service._process_full_market_records(list(records.values()), t0=0., now_ts=0.)
    engine.set_rules([
        {"id": s, "name": s, "type": "price", "asset_type": kind, "scope": "symbols", "symbols": [s],
         "logic": "and", "conditions": [{"field": "close", "op": ">=", "value": 10.}],
         "cooldown_seconds": 0, "enabled": True}
        for s, kind in assets.items()
    ])
    return service, records, submitted


@pytest.mark.parametrize("symbol", ["000001.SH", "600519.SH", "510300.SH"])
def test_only_this_rounds_assets_and_symbols_may_alert_or_fill(intraday_round, symbol):
    service, records, submitted = intraday_round
    subscriber = service.subscribe()
    snapshot = service._process_full_market_records(
        [records[symbol]], t0=0., now_ts=0., partial_assets={"stock", "etf"}, replace_index_cache=symbol == "000001.SH",
    )
    service._evaluate_monitors(*snapshot)

    assert [item["symbol"] for item in subscriber.pop()["alerts"]] == [symbol]
    assert submitted == ([] if symbol == "000001.SH" else [{symbol: 11.}])
    # 历史报价依然可供展示。订阅补拉不应删掉未返回的标的。
    assert service.get_enriched_today()[0].height == 2


@pytest.mark.parametrize("cold_start", [False, True])
@pytest.mark.parametrize(("asset", "symbol", "other", "raw_table", "enriched_table"), [
    ("stock", "600519.SH", "600000.SH", "kline_daily", "kline_daily_enriched"),
    ("etf", "510300.SH", "159558.SZ", "kline_etf_daily", "kline_etf_enriched"),
])
def test_short_market_poll_keeps_unreturned_symbols(
    intraday_round, tmp_path, cold_start, asset, symbol, other, raw_table, enriched_table,
):
    service, records, _ = intraday_round
    second = dict(records[symbol], symbol=other)
    service._process_full_market_records([records[symbol], second], t0=0., now_ts=0.)
    assert service._flush_pending_to_disk(force=True)
    if cold_start:
        service = quote_service.QuoteService()
        service.set_repo(KlineRepository(DataStore(tmp_path)))
    snapshot = service._process_full_market_records([dict(records[symbol], last_price=10.5)], t0=0., now_ts=0.)
    assert snapshot[-1].enriched[asset]["symbol"].to_list() == [symbol]
    assert service._flush_pending_to_disk(force=True)
    for table, price in ((raw_table, "close"), (enriched_table, "raw_close")):
        path = tmp_path / table / "date=2026-11-06" / "part.parquet"
        assert pl.read_parquet(path).select("symbol", price).sort("symbol").rows() == sorted([
            (symbol, 10.5), (other, 11.),
        ])


def test_disjoint_market_polls_before_flush_preserve_both_updates(intraday_round, tmp_path):
    service, records, submitted = intraday_round
    for symbol, price in [("600519.SH", 10.5), ("600000.SH", 10.7)]:
        snapshot = service._process_full_market_records([dict(records[symbol], last_price=price)], t0=0., now_ts=0.)
        service._evaluate_monitors(*snapshot)
    assert submitted == [{"600519.SH": 10.5}, {"600000.SH": 10.7}]
    assert service._flush_pending_to_disk(force=True)
    for table, price_col in (("kline_daily", "close"), ("kline_daily_enriched", "raw_close")):
        path = tmp_path / table / "date=2026-11-06" / "part.parquet"
        assert pl.read_parquet(path).select("symbol", price_col).sort("symbol").rows() == [
            ("600000.SH", 10.7), ("600519.SH", 10.5),
        ]


def test_enrichment_failure_cannot_evaluate_with_previous_same_day_price(intraday_round, monkeypatch):
    service, records, submitted = intraday_round
    subscriber = service.subscribe()
    monkeypatch.setattr(service._repo, "get_live_agg", Mock(side_effect=OSError("unavailable")))
    snapshot = service._process_full_market_records(
        [dict(records["600519.SH"], last_price=9.)], t0=0., now_ts=0.,
    )
    service._evaluate_monitors(*snapshot)
    assert subscriber.pop()["alerts"] == []
    assert submitted == []


def test_slow_evaluation_uses_its_own_quotes_not_a_later_refresh(intraday_round):
    service, records, submitted = intraday_round
    subscriber = service.subscribe()
    snapshot = service._process_full_market_records([records["600519.SH"]], t0=0., now_ts=0.)
    service._process_full_market_records([dict(records["600519.SH"], last_price=9.)], t0=0., now_ts=0.)
    service._evaluate_monitors(*snapshot)
    assert [item["symbol"] for item in subscriber.pop()["alerts"]] == ["600519.SH"]
    assert submitted == [{"600519.SH": 11.}]


@pytest.mark.parametrize(("cached", "live", "expected"), [(.18, .10, []), (.10, .18, [11.])])
def test_abnormal_alert_uses_round_deviation_even_with_warm_overview_cache(
    intraday_round, monkeypatch, cached, live, expected,
):
    from app.services import abnormal_moves

    service, records, _ = intraday_round
    symbol = "600519.SH"
    engine = service._app_state.monitor_engine
    engine.set_rules([{"id": "edge", "name": "异动", "type": "abnormal", "scope": "all",
                       "threshold_pct": 70, "abnormal_window": "3d", "cooldown_seconds": 0}])
    # 先观测到阈值以下，下一轮仅在穿越 70% 接近度时告警。
    engine.evaluate_abnormal([{"symbol": symbol, "windows": {"3d": {"value": .10, "closeness": .50}}}])
    snapshot = service._process_full_market_records([records[symbol]], t0=0., now_ts=0.)
    current = snapshot[-1].enriched
    current["stock"] = current["stock"].with_columns(pl.lit(live).alias("deviate_3d"))
    previous = current["stock"].with_columns(pl.lit(cached).alias("deviate_3d"), pl.lit(12.).alias("close"))
    monkeypatch.setattr(abnormal_moves, "cn_today", quote_service.cn_today)
    monkeypatch.setattr(abnormal_moves, "_hist_cache", {})
    repo = SimpleNamespace(get_enriched_latest=lambda: (previous, quote_service.cn_today()))
    before = abnormal_moves.build_overview(repo)
    subscriber = service.subscribe()
    service._evaluate_monitors(*snapshot)
    assert [item["price"] for item in subscriber.pop()["alerts"]] == expected
    assert abnormal_moves.build_overview(repo)["rows"] == before["rows"]


def test_failed_final_enrichment_keeps_previous_pending_raw_and_enriched_together(intraday_round, monkeypatch):
    service, records, _ = intraday_round
    today = date(2026, 11, 6)
    path = service._repo.store.data_dir / "kline_daily_enriched" / f"date={today}" / "part.parquet"
    assert set(pl.read_parquet(path)["raw_close"]) == {11.}
    monkeypatch.setattr(quote_service, "cn_now", lambda: datetime(2026, 11, 6, 15, 1, tzinfo=CN_TZ))
    row = records["600519.SH"]
    service._process_full_market_records([dict(row, last_price=10.5)], t0=0., now_ts=0.)
    assert (today, "stock", True) in service._pending_live_writes
    monkeypatch.setattr(service._repo, "get_live_agg", Mock(side_effect=OSError("unavailable")))
    end = int(datetime(2026, 11, 6, 15, tzinfo=CN_TZ).timestamp() * 1000)
    service._process_full_market_records(
        [dict(row, last_price=9., timestamp=end)], t0=0., now_ts=0., final_boundary_ms=end,
    )
    raw = service._repo.store.data_dir / "kline_daily" / f"date={today}" / "part.parquet"
    expected = [("600000.SH", 11.), ("600519.SH", 10.5)]
    assert pl.read_parquet(path).select("symbol", "raw_close").sort("symbol").rows() == expected
    assert pl.read_parquet(raw).select("symbol", "close").sort("symbol").rows() == expected
    assert service._last_final_confirmed is False


def test_three_assets_share_publication_and_readers_preserve_other_symbols(tmp_path, monkeypatch):
    today, yesterday = date(2026, 11, 6), date(2026, 11, 5)
    now = datetime(2026, 11, 6, 10, 0, 10, tzinfo=CN_TZ)
    monkeypatch.setattr("app.config.settings.data_dir", tmp_path)
    monkeypatch.setattr(quote_service, "cn_today", lambda: today)
    monkeypatch.setattr(kline, "cn_today", lambda: today)
    monkeypatch.setattr("app.services.quote_freshness.cn_now", lambda: now)
    monkeypatch.setattr(preferences, "load", lambda: {"realtime_data_provider": "tickflow"})
    monkeypatch.setattr(preferences, "get_realtime_data_provider", lambda: "tickflow")
    monkeypatch.setattr(preferences, "get_realtime_pull_stock", lambda: False)
    monkeypatch.setattr(preferences, "get_realtime_pull_etf", lambda: False)
    monkeypatch.setattr(quote_service, "_persist_last_fetch", lambda *a: None)
    monkeypatch.setattr("app.services.trading_day.cached_verdict", lambda *a: True)
    targets = {"stock": "600519.SH", "etf": "159558.SZ", "index": "000985.SH"}
    others = {"stock": "600000.SH", "etf": "510300.SH", "index": "000001.SH"}
    monkeypatch.setattr(watchlist, "list_symbols", lambda: [{"symbol": s} for s in targets.values()])
    repo = KlineRepository(DataStore(tmp_path))
    repo.save_etf_instruments(pl.DataFrame({"symbol": [targets['etf'], others['etf']], "name": ["ETF", "other ETF"]}))
    repo.save_index_instruments(pl.DataFrame({"symbol": [targets['index'], others['index']], "name": ["index", "other index"], "asset_type": ["index", "index"]}))
    for asset, symbol in targets.items():
        rows = pl.DataFrame([
            {"symbol": symbol, "date": yesterday, "open": 9., "high": 9., "low": 9., "close": 9., "volume": 100., "amount": 900.},
            {"symbol": others[asset], "date": today, "open": 8., "high": 8., "low": 8., "close": 8., "volume": 100., "amount": 800.},
        ])
        repo.append_daily_asset(asset, rows)
        repo.append_enriched_asset(asset, rows)
    repo.refresh_index_views()
    old_partitions = {p: p.read_bytes() for p in tmp_path.glob("kline*/date=2026-11-05/*.parquet")}
    stamp = int(now.timestamp() * 1000) - 10_000
    records = [{"symbol": s, "last_price": 10., "prev_close": 9., "open": 9., "high": 10., "low": 9.,
                "volume": 200., "amount": 2000., "timestamp": stamp} for s in targets.values()]
    quotes = SimpleNamespace(get_by_universes=Mock(), get=Mock(return_value=records))
    monkeypatch.setattr("app.tickflow.client.get_paid_realtime_client", lambda: SimpleNamespace(quotes=quotes))
    service = quote_service.QuoteService()
    service.set_repo(repo)
    service._enabled = True
    assert service._fetch_quotes()
    app = FastAPI()
    app.include_router(intraday.router)
    app.include_router(kline.router)
    app.include_router(watchlist_api.router)
    app.state.repo, app.state.quote_service, app.state.capabilities = repo, service, CapabilitySet()
    client = TestClient(app)
    listed = client.get("/api/watchlist/enriched").json()["rows"]
    assert len(listed) == 3
    for asset, symbol in targets.items():
        row = next(r for r in listed if r['symbol'] == symbol)
        assert row['close'] == 10.
        assert row['asset_type'] == asset
        assert row['quote_freshness']['state'] == 'live'
        detail = client.get("/api/kline/daily", params={"symbol": symbol, "days": 10}).json()
        assert detail['rows'][-1]['date'] == str(today)
        assert detail['rows'][-1]['close'] == 10.
        assert detail['quote_freshness']['state'] == 'live'
        latest = client.get("/api/kline/daily/latest", params={"symbol": symbol}).json()
        assert latest['row']['quote_ts'] == stamp
        folder = {'stock': 'kline_daily_enriched', 'etf': 'kline_etf_enriched', 'index': 'kline_index_enriched'}[asset]
        current = pl.read_parquet(tmp_path / folder / f'date={today}' / 'part.parquet')
        assert current.filter(pl.col('symbol') == others[asset])['close'][0] == 8.
    quotes.get.assert_called_once()
    quotes.get_by_universes.assert_not_called()
    assert old_partitions and all(p.read_bytes() == content for p, content in old_partitions.items())

    next_records = [dict(row, last_price=10.5, high=10.5) for row in records]
    service._process_full_market_records(next_records, t0=0., now_ts=0., partial_assets={"stock", "etf"})
    for asset, symbol in targets.items():
        detail = repo.get_daily_asset(asset, symbol, yesterday, today, columns=["date", "close"])
        assert detail["close"].to_list() == [9., 10.5]
    saved_index = repo.get_index_daily(targets["index"], yesterday, today, columns=["close"], include_live=False)
    assert saved_index["close"].to_list() == [9., 10.]


@pytest.mark.parametrize("flush_by", ["interval", "final", "refresh", "pause", "stop"])
def test_live_quotes_read_from_memory_until_publication(tmp_path, monkeypatch, flush_by):
    today = date(2026, 11, 6)
    monkeypatch.setattr(quote_service, "cn_now", lambda: datetime(2026, 11, 6, 15, 1, tzinfo=CN_TZ))
    monkeypatch.setattr(quote_service, "cn_today", lambda: today)
    monkeypatch.setattr(quote_service, "_persist_last_fetch", lambda *_: None)
    repo = KlineRepository(DataStore(tmp_path))
    repo._instruments_cache = pl.DataFrame({"symbol": ["600519.SH"]})
    service = quote_service.QuoteService()
    service.set_repo(repo)
    symbol = "600519.SH"

    def publish(price, *, final_boundary=None, timestamp=None):
        record = {"symbol": symbol, "last_price": price, "open": price, "high": price,
                  "low": price, "volume": 200., "amount": price * 200., "timestamp": timestamp}
        service._process_full_market_records([record], t0=0., now_ts=0., final_boundary_ms=final_boundary)

    path = tmp_path / "kline_daily" / f"date={today}" / "part.parquet"
    publish(10.)
    generation = get_enriched_generation(tmp_path, "stock")
    publish(11.)
    assert pl.read_parquet(path)["close"].to_list() == [10.]
    assert repo.get_daily(symbol, today, today, columns=["close"])["close"].to_list() == [11.]
    assert get_enriched_generation(tmp_path, "stock") == generation

    if flush_by == "interval":
        service._last_disk_flush_at = time.monotonic() - 61
        publish(11.)
    elif flush_by == "final":
        boundary = int(datetime(2026, 11, 6, 15, tzinfo=CN_TZ).timestamp() * 1000)
        publish(12., final_boundary=boundary, timestamp=boundary - 6000)
        assert pl.read_parquet(path)["close"].to_list() == [10.]
        publish(11., final_boundary=boundary, timestamp=boundary)
    elif flush_by == "refresh":
        monkeypatch.setattr(service, "_fetch_quotes", lambda **kwargs: False)
        monkeypatch.setattr(service, "status", lambda: {})
        service.refresh()
    elif flush_by == "pause":
        with service.paused():
            assert not service._pending_live_writes
    else:
        service.stop()

    assert pl.read_parquet(path)["close"].to_list() == [11.]
    assert get_enriched_generation(tmp_path, "stock") != generation


def test_failed_raw_publish_keeps_enriched_pending_for_retry(tmp_path, monkeypatch):
    repo = KlineRepository(DataStore(tmp_path))
    service = quote_service.QuoteService()
    service.set_repo(repo)
    today = date(2026, 11, 6)
    frame = pl.DataFrame({"symbol": ["600519.SH"], "date": [today], "close": [11.]})
    service._stage_live_write("stock", frame, merge=False, enriched=False)
    service._stage_live_write("stock", frame, merge=False, enriched=True)
    with monkeypatch.context() as m:
        def fail(_frame):
            raise OSError("disk temporarily unavailable")

        m.setattr(repo, "flush_live_daily", fail)
        with pytest.raises(OSError, match="尚未落盘"):
            service.pause()
    assert not service.is_paused()
    assert len(service._pending_live_writes) == 2
    assert not list((tmp_path / "kline_daily_enriched").rglob("*.parquet"))
    with service.paused():
        assert not service._pending_live_writes
    assert (tmp_path / "kline_daily_enriched" / f"date={today}" / "part.parquet").is_file()


def test_busy_enriched_warmup_does_not_freeze_intraday_candle(tmp_path, monkeypatch):
    today, previous = date(2026, 12, 9), date(2026, 12, 8)
    symbol = "600255.SH"
    monkeypatch.setattr("app.config.settings.data_dir", tmp_path)
    monkeypatch.setattr(quote_service, "cn_today", lambda: today)
    monkeypatch.setattr(kline, "cn_today", lambda: today)
    monkeypatch.setattr("app.repository.cache_mixin.cn_today", lambda: today)
    monkeypatch.setattr(quote_service, "_persist_last_fetch", lambda *_: None)
    monkeypatch.setattr("app.indicators.pipeline._custom_signal_exprs", None)
    seed_if_empty(tmp_path)
    repo = KlineRepository(DataStore(tmp_path))
    repo._instruments_cache = pl.DataFrame({"symbol": [symbol], "name": ["鑫科材料"]})
    repo.append_daily(pl.DataFrame({
        "symbol": [symbol], "date": [previous], "open": [2.84], "high": [2.84],
        "low": [2.84], "close": [2.84], "volume": [2_000.], "amount": [5_680.],
    }))
    blocked = Mock(side_effect=HeavyJobLimitTimeoutError("exclusive slot occupied"))
    monkeypatch.setattr(repo, "_refresh_enriched", blocked)
    warmup = Mock()
    monkeypatch.setattr(repo, "start_enriched_warmup", warmup)
    service = quote_service.QuoteService()
    service.set_repo(repo)
    service._running = True
    app = FastAPI()
    app.include_router(kline.router)
    app.state.repo, app.state.quote_service = repo, service
    client = TestClient(app)

    for minute, price, sealed in [(14, 3.08, False), (16, 3.12, True)]:
        stamp = int(datetime(2026, 12, 9, 10, minute, tzinfo=CN_TZ).timestamp() * 1000)
        service._process_full_market_records([{
            "symbol": symbol, "last_price": price, "prev_close": 2.84, "open": 3.0,
            "high": 3.12, "low": 2.95, "volume": 6_000., "amount": 18_000., "timestamp": stamp,
        }], t0=0., now_ts=0.)
        response = client.get("/api/kline/daily/latest", params={"symbol": symbol})
        assert response.status_code == 200
        row = response.json()["row"]
        assert row is not None and row["date"] == str(today)
        assert (row["raw_close"], row["quote_ts"]) == (price, stamp)
        assert (row["signal_limit_up"], row["signal_broken_limit_up"]) == (sealed, not sealed)

    blocked.assert_not_called()
    warmup.assert_called_with(retry_after=quote_service._ENRICHED_WARMUP_RETRY_S)
