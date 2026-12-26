"""final 定版确认回归: 午休/收盘定版必须校验快照时间戳, 未达边界不落盘。

实测 (2026-09-04): 收盘定版在 15:00:02 仅凭"拉取成功"即标记完成并落盘, 但
实时源当时仍返回 14:59:5x 的竞价前快照 (海鸥住工 7.07 而非官方收盘 7.10),
旧价被永久固化到当日分区; 且重启后的盘后手动刷新会再次写回旧价。修复后:

- _process_full_market_records 收到 final_boundary_ms 时，各资产当日有效快照
  均须达到边界且不晚于获取时间才可落盘，指数和订阅补拉不能替代全市场股票确认。
- _final_boundary_ms/_past_final_deadline 提供边界与重试窗口 (收盘 15:00/15:30)。
"""
from __future__ import annotations

from datetime import datetime
from datetime import time as dt_time
from types import SimpleNamespace

import pytest

import app.services.quote_service as qs_module
from app.market_time import CN_TZ, cn_today
from app.services.quote_service import QuoteService


def _beijing_ms(h: int, m: int, s: int = 0) -> int:
    return int(datetime.combine(cn_today(), dt_time(h, m, s), tzinfo=CN_TZ).timestamp() * 1000)


def _record(ts_ms: int) -> dict:
    return {
        "symbol": "002084.SZ",
        "last_price": 7.07,
        "open": 7.00, "high": 7.10, "low": 6.95,
        "volume": 100_000, "amount": 707_000.0,
        "timestamp": ts_ms,
    }


class _StubRepo:
    """记录写盘调用的最小仓库桩。"""

    def __init__(self) -> None:
        self.calls: list[str] = []

    def get_index_symbol_set(self) -> set:
        return set()

    def get_etf_instruments(self):
        import polars as pl
        return pl.DataFrame()

    def get_instruments(self):
        import polars as pl
        return pl.DataFrame({"symbol": ["002084.SZ"]})

    def flush_live_daily(self, df) -> None:
        self.daily = df
        self.calls.append("daily")

    def flush_live_daily_asset(self, asset_type: str, df) -> None:
        self.calls.append(f"daily:{asset_type}")

    def merge_live_daily_asset(self, asset_type: str, df) -> None:
        self.daily = df
        self.calls.append(f"merge:{asset_type}")


@pytest.fixture
def service(monkeypatch) -> tuple[QuoteService, _StubRepo, dict]:
    qs = QuoteService()
    repo = _StubRepo()
    qs._repo = repo
    events: dict[str, int] = {"broadcast": 0, "enriched": 0}
    monkeypatch.setattr(qs_module, "cn_now", lambda: datetime.combine(cn_today(), dt_time(15, 1), tzinfo=CN_TZ))
    monkeypatch.setattr(qs_module, "_persist_last_fetch", lambda ms: None)
    monkeypatch.setattr(qs, "_update_volume_delta", lambda *a, **k: None)
    monkeypatch.setattr(qs, "_evaluate_monitors", lambda *a, **k: None)
    monkeypatch.setattr(qs, "_broadcast_quote_updated", lambda: events.__setitem__("broadcast", events["broadcast"] + 1))

    def publish(frame, *args, **kwargs):
        events["enriched"] += 1
        return frame

    monkeypatch.setattr(qs, "_flush_live_enriched", publish)
    return qs, repo, events


def test_final_snapshot_before_boundary_skips_disk(service) -> None:
    """竞价前快照 (时间戳 < 15:00): 只更新展示缓存, 不写 daily/enriched。"""
    qs, repo, events = service
    boundary = _beijing_ms(15, 0)

    qs._process_full_market_records(
        [_record(boundary - 60_000)], t0=0.0, now_ts=0.0,
        final_boundary_ms=boundary,
    )

    assert qs._last_final_confirmed is False
    assert repo.calls == []          # 未写 kline_daily
    assert events["enriched"] == 0   # 未写 enriched
    assert events["broadcast"] == 1  # 展示缓存路径仍走通


def test_final_snapshot_after_boundary_writes(service) -> None:
    """边界后快照 (时间戳 ≥ 15:00): 定版落盘。"""
    qs, repo, events = service
    boundary = _beijing_ms(15, 0)

    qs._process_full_market_records(
        [_record(boundary + 30_000)], t0=0.0, now_ts=0.0,
        final_boundary_ms=boundary,
    )

    assert qs._last_final_confirmed is True
    assert repo.calls == ["merge:stock"]
    assert events["enriched"] == 1
    assert events["broadcast"] == 1


def test_partial_full_market_final_snapshot_does_not_replace_daily_partition(service) -> None:
    import polars as pl

    qs, repo, events = service
    repo.get_instruments = lambda: pl.DataFrame({
        "symbol": ["600000.SH", "600001.SH"]
    })
    boundary = _beijing_ms(15, 0)

    qs._process_full_market_records(
        [{**_record(boundary + 30_000), "symbol": "600000.SH"}], t0=0.0, now_ts=0.0,
        final_boundary_ms=boundary,
    )

    assert qs._last_final_confirmed is False
    assert repo.calls == []
    assert events["enriched"] == 0
    assert events["broadcast"] == 1


@pytest.mark.parametrize("missing_market", ["stale", "supplement", "absent"])
def test_missing_market_cannot_be_masked_by_valid_large_exchange(service, missing_market):
    import polars as pl

    qs, repo, _ = service
    symbols = [f"600{i:03d}.SH" for i in range(10)]
    repo.get_instruments = lambda: pl.DataFrame({"symbol": [*symbols, "002084.SZ"]})
    boundary = _beijing_ms(15, 0)
    records = [dict(_record(boundary), symbol=symbol) for symbol in symbols]
    if missing_market == "stale":
        records.append(_record(boundary - 86_400_000))
    elif missing_market == "supplement":
        records.append(_record(boundary))
    qs._process_full_market_records(
        records, t0=0., now_ts=0., final_boundary_ms=boundary,
        market_symbols=set(symbols) if missing_market == "supplement" else None,
    )
    assert qs._last_final_confirmed is False
    assert repo.calls == []


@pytest.mark.parametrize(("scope", "stock", "etf", "confirmed"), [
    ("declared_etf", False, True, True), ("configured_etf", False, True, True),
    ("both", True, False, False), ("both", True, True, True),
    ("stock", False, True, False), ("stock", True, False, True),
])
def test_custom_market_final_honors_asset_scope(service, monkeypatch, scope, stock, etf, confirmed):
    import polars as pl

    qs, repo, _ = service
    now = datetime(2026, 11, 6, 15, 1, tzinfo=CN_TZ)
    monkeypatch.setattr(qs_module, "cn_now", lambda: now)
    monkeypatch.setattr(qs_module, "cn_today", now.date)
    monkeypatch.setattr(repo, "get_etf_instruments", lambda: pl.DataFrame({"symbol": ["510300.SH"]}))
    monkeypatch.setattr("app.services.preferences.load", lambda: {
        "realtime_data_provider": "custom", "realtime_pull_stock": scope != "configured_etf",
        "realtime_pull_etf": scope in ("both", "configured_etf"),
    })
    monkeypatch.setattr("app.services.preferences.get_realtime_data_provider", lambda: "custom")
    row = _record(int(now.timestamp() * 1000))
    records = ([row] if stock else []) + ([dict(row, symbol="510300.SH")] if etf else [])
    provider = SimpleNamespace(get_realtime=lambda: records)
    if scope == "declared_etf":
        provider.supports_asset_type = lambda dataset, asset: dataset == "realtime" and asset == "etf"
    monkeypatch.setattr("app.data_providers.custom.provider_has_dataset", lambda *_: True)
    monkeypatch.setattr("app.data_providers.custom.get_provider", lambda _: provider)
    qs._fetch_full_market_quotes(final_boundary_ms=qs._final_boundary_ms("close_final"))
    assert qs._last_final_confirmed is confirmed
    assert qs._last_final_includes_stock is (confirmed and stock)
    assert bool(repo.calls) is confirmed


def test_final_snapshot_at_exchange_coverage_floor_is_accepted(service) -> None:
    import polars as pl

    qs, repo, _ = service
    symbols = [f"600{i:03d}.SH" for i in range(10)]
    repo.get_instruments = lambda: pl.DataFrame({"symbol": symbols})
    boundary = _beijing_ms(15, 0)
    records = [{**_record(boundary + 30_000), "symbol": symbol} for symbol in symbols[:9]]

    qs._process_full_market_records(records, t0=0.0, now_ts=0.0, final_boundary_ms=boundary)

    assert qs._last_final_confirmed is True
    assert repo.calls == ["merge:stock"]


def test_final_etf_snapshot_at_coverage_floor_merges_existing_partition(service) -> None:
    import polars as pl

    qs, repo, _ = service
    symbols = [f"510{i:03d}.SH" for i in range(10)]
    repo.get_etf_instruments = lambda: pl.DataFrame({"symbol": symbols})
    boundary = _beijing_ms(15, 0)
    records = [{**_record(boundary + 30_000), "symbol": symbol} for symbol in symbols[:9]]

    qs._process_full_market_records(
        records, t0=0.0, now_ts=0.0, final_boundary_ms=boundary,
        require_stock=False, require_etf=True,
    )

    assert qs._last_final_confirmed is True
    assert repo.calls == ["merge:etf"]


def test_final_merge_policy_is_not_lost_when_a_live_write_is_already_pending(service) -> None:
    import polars as pl

    qs, repo, _ = service
    frame = pl.DataFrame({
        "symbol": ["002084.SZ"], "date": [cn_today()], "open": [7.0],
        "high": [7.1], "low": [6.9], "close": [7.05], "volume": [100.0],
        "amount": [705.0],
    })
    qs._stage_live_write("stock", frame, merge=False, enriched=False)
    qs._stage_live_write("stock", frame.with_columns(pl.lit(7.06).alias("close")),
                         merge=True, enriched=False)

    qs._flush_pending_to_disk(force=True)

    assert repo.calls == ["merge:stock"]


def test_pending_merge_is_preserved_when_a_later_snapshot_requests_replace(service) -> None:
    import polars as pl

    qs, repo, _ = service
    day = cn_today()
    first = pl.DataFrame({"symbol": ["600000.SH"], "date": [day], "close": [10.0]})
    second = pl.DataFrame({"symbol": ["600001.SH"], "date": [day], "close": [11.0]})
    qs._stage_live_write("stock", first, merge=True, enriched=False)
    qs._stage_live_write("stock", second, merge=False, enriched=False)

    queued, merge = qs._pending_live_writes[(day, "stock", False)]
    assert set(queued["symbol"].to_list()) == {"600000.SH", "600001.SH"}
    assert merge is True

    qs._flush_pending_to_disk(force=True)

    assert repo.calls == ["merge:stock"]


def test_snapshot_without_timestamp_never_confirmed(service) -> None:
    """无时间戳的快照无法确认定版 → 不落盘 (交由盘后管道兜底)。"""
    qs, repo, events = service
    rec = _record(0)
    rec.pop("timestamp")

    qs._process_full_market_records(
        [rec], t0=0.0, now_ts=0.0, final_boundary_ms=_beijing_ms(15, 0),
    )

    assert qs._last_final_confirmed is False
    assert repo.calls == []
    assert events["enriched"] == 0


def test_normal_poll_ignores_boundary(service) -> None:
    """普通轮询 (无 final_boundary_ms): 时间戳在边界前也照常落盘。"""
    qs, repo, events = service

    qs._process_full_market_records(
        [_record(_beijing_ms(14, 59))], t0=0.0, now_ts=0.0,
    )

    assert qs._last_final_confirmed is None
    assert repo.calls == ["merge:stock"]
    assert events["enriched"] == 1


@pytest.mark.parametrize("no_time", [{"timestamp": None}, {}])
def test_normal_poll_keeps_untimed_current_quote_without_inventing_timestamp(service, no_time):
    qs, repo, _ = service
    record = _record(0)
    record.pop("timestamp")
    daily, *_ = qs._process_full_market_records([{**record, **no_time}], t0=0., now_ts=0.)
    assert daily["date"].to_list() == [cn_today()]
    assert "quote_ts" not in daily.columns or daily["quote_ts"].to_list() == [None]
    assert repo.calls == ["merge:stock"]
    # 盘中报价没有有效时间，落盘时也不能被下一轮自检或模拟结算误认成批量日线。
    assert repo.daily["quote_ts"].to_list() == [_beijing_ms(0, 0)]


@pytest.mark.parametrize("stamp", [(14, 59, 59), (15, 1, 1), (23, 0, 0)])
def test_final_rejects_quotes_before_close_and_in_the_future(service, stamp):
    qs, repo, _ = service
    qs._process_full_market_records([_record(_beijing_ms(*stamp))], t0=0., now_ts=0.,
                                    final_boundary_ms=_beijing_ms(15, 0))
    assert not qs._last_final_confirmed
    assert not repo.calls


def test_missing_etf_instrument_never_routes_to_stock_partition(service):
    qs, repo, _ = service
    stock, _, etfs, _ = qs._process_full_market_records(
        [dict(_record(_beijing_ms(14, 0)), symbol="588490.SH")], t0=0., now_ts=0.,
    )
    assert stock.is_empty()
    assert etfs["symbol"].to_list() == ["588490.SH"]
    assert repo.calls == ["merge:etf"]


def test_untimed_stock_supplement_does_not_block_etf_only_close(service, monkeypatch):
    import polars as pl
    qs, repo, _ = service
    monkeypatch.setattr(repo, "get_etf_instruments", lambda: pl.DataFrame({"symbol": ["510300.SH"]}))
    boundary = _beijing_ms(15, 0)
    qs._process_full_market_records(
        [dict(_record(boundary), symbol="510300.SH"), dict(_record(0), timestamp=None)],
        t0=0., now_ts=0., final_boundary_ms=boundary, require_stock=False, require_etf=True,
        partial_assets={"stock"}, market_symbols={"510300.SH"},
    )
    assert qs._last_final_confirmed
    assert repo.calls == ["merge:etf"]


def test_refresh_final_status_is_shared_with_worker_and_expires_on_next_day(service, monkeypatch):
    qs, repo, _ = service
    now = datetime(2026, 11, 6, 15, 1, tzinfo=CN_TZ)
    monkeypatch.setattr(qs_module, "cn_now", lambda: now)
    monkeypatch.setattr(qs_module, "cn_today", lambda: now.date())
    monkeypatch.setattr(qs, "_holiday_gate", lambda: True)
    monkeypatch.setattr(qs, "realtime_mode", lambda: "full_market")
    monkeypatch.setattr("app.services.preferences.data_source_stamp", lambda: ("test",))
    monkeypatch.setattr(qs, "_fetch_full_market_quotes", lambda **kw: qs._process_full_market_records(
        [_record(int(now.timestamp() * 1000))], t0=0, now_ts=0, **kw,
    ))
    status = qs.refresh()
    assert status["final_sync_done"] and status["final_sync_failed"] is None
    assert status["final_stock_confirmed"]
    assert not qs._should_fetch_for_phase("close_final")
    qs._last_quote_completed = 0.
    # 工作线程在手动刷新前已通过外层时段检查，等到取数锁时必须重验。
    qs._fetch_phase("close_final")
    qs.refresh()
    assert repo.calls == ["merge:stock"]

    now = now.replace(day=9)
    assert not qs.status()["final_sync_done"]
    assert not qs.status()["final_stock_confirmed"]
    assert qs.refresh()["final_sync_done"]
    assert repo.calls == ["merge:stock", "merge:stock"]
    assert qs._final_sync_done == {(now.date(), "close")}
    qs.clear_market_cache()
    assert not qs.status()["final_sync_done"] and not qs._final_sync_failed


@pytest.mark.parametrize("has_market_etf", [True, False, None])
def test_etf_only_final_cannot_confirm_stocks_or_use_index_instead_of_etf(service, monkeypatch, has_market_etf):
    import polars as pl

    qs, repo, _ = service
    monkeypatch.setattr(qs, "_market_phase", lambda: "close_final")
    monkeypatch.setattr(qs, "_holiday_gate", lambda: True)
    monkeypatch.setattr(qs, "realtime_mode", lambda: "full_market")
    if has_market_etf is not None:  # None 表示 ETF 主表也未同步
        monkeypatch.setattr(repo, "get_etf_instruments", lambda: pl.DataFrame({"symbol": ["510300.SH"]}))
    monkeypatch.setattr("app.services.preferences.load", lambda: {"realtime_data_provider": "tickflow"})
    monkeypatch.setattr("app.services.preferences.get_realtime_data_provider", lambda: "tickflow")
    monkeypatch.setattr("app.services.preferences.get_realtime_pull_stock", lambda: False)
    monkeypatch.setattr("app.services.preferences.get_realtime_pull_etf", lambda: True)
    index = dict(_record(_beijing_ms(15, 0)), symbol="000001.SH")
    etf = dict(index, symbol="510300.SH")
    quotes = SimpleNamespace(get_by_universes=lambda **kw: [etf] if has_market_etf else [], get=lambda **kw: [index])
    monkeypatch.setattr("app.tickflow.client.get_paid_realtime_client", lambda: SimpleNamespace(quotes=quotes))
    status = qs.refresh()
    assert status["final_sync_done"] is bool(has_market_etf)
    assert not status["final_stock_confirmed"]


def test_manual_untimed_final_signals_failure_until_deadline(service, monkeypatch):
    qs, repo, _ = service
    now = datetime(2026, 11, 6, 15, 10, tzinfo=CN_TZ)
    monkeypatch.setattr(qs_module, "cn_now", lambda: now)
    monkeypatch.setattr(qs_module, "cn_today", lambda: now.date())
    monkeypatch.setattr(qs, "_holiday_gate", lambda: True)
    monkeypatch.setattr(qs, "realtime_mode", lambda: "full_market")
    monkeypatch.setattr("app.services.preferences.data_source_stamp", lambda: ("test",))
    monkeypatch.setattr(qs, "_fetch_full_market_quotes", lambda **kw: qs._process_full_market_records(
        [dict(_record(0), timestamp=None)], t0=0, now_ts=0, **kw,
    ))
    status = qs.refresh()
    assert not status["final_sync_done"] and status["final_sync_failed"] == "unconfirmed_snapshot"
    assert status["is_polling_window"]
    now = now.replace(minute=30)
    status = qs.refresh()
    assert status["final_sync_done"] and status["final_sync_failed"] == "unconfirmed_snapshot"
    assert not status["is_polling_window"]
    assert not repo.calls


@pytest.mark.parametrize("source", ["tickflow", "custom"])
def test_targeted_supplement_cannot_confirm_failed_market_snapshot(service, monkeypatch, source):
    qs, repo, _ = service
    now = datetime(2026, 11, 6, 15, 1, tzinfo=CN_TZ)
    monkeypatch.setattr(qs_module, "cn_now", lambda: now)
    monkeypatch.setattr(qs_module, "cn_today", now.date)
    monkeypatch.setattr(qs, "_wanted_quotes", lambda: {"stock": {"002084.SZ"}, "etf": set(), "index": set()})
    monkeypatch.setattr("app.services.preferences.load", lambda: {"realtime_data_provider": source})
    monkeypatch.setattr("app.services.preferences.get_realtime_data_provider", lambda: source)
    monkeypatch.setattr("app.services.preferences.get_realtime_pull_stock", lambda: True)
    monkeypatch.setattr("app.services.preferences.get_realtime_pull_etf", lambda: False)
    record = _record(int(now.timestamp() * 1000))
    provider = SimpleNamespace(get_realtime=lambda: [], get_realtime_symbols=lambda *a, **kw: [record])
    monkeypatch.setattr("app.data_providers.custom.provider_has_dataset", lambda *_: True)
    monkeypatch.setattr("app.data_providers.custom.get_provider", lambda _: provider)
    quotes = SimpleNamespace(get_by_universes=lambda **kw: [], get=lambda **kw: [record])
    monkeypatch.setattr("app.tickflow.client.get_paid_realtime_client", lambda: SimpleNamespace(quotes=quotes))
    qs._fetch_full_market_quotes(final_boundary_ms=qs._final_boundary_ms("close_final"))
    assert qs._last_final_confirmed is False
    assert repo.calls == []


@pytest.mark.parametrize("stock", ["empty", "no_time", "before", "wrong_day", "halted"])
def test_current_index_cannot_confirm_missing_or_stale_stock_close(service, stock):
    qs, repo, _ = service
    boundary = _beijing_ms(15, 0)
    index = dict(_record(boundary), symbol="000001.SH")
    records = {
        "empty": [],
        "no_time": [dict(_record(boundary), timestamp=None)],
        "before": [_record(boundary - 6_000)],
        "wrong_day": [_record(boundary + 86_400_000)],
        "halted": [dict(_record(boundary), open=0, high=0, volume=0, amount=0)],
    }[stock]

    qs._process_full_market_records([*records, index], t0=0, now_ts=0, final_boundary_ms=boundary)

    assert qs._last_final_confirmed is False
    assert "daily" not in repo.calls
    assert qs.get_index_quotes()["symbol"].to_list() == ["000001.SH"]


def test_valid_stock_does_not_publish_untimed_index_at_close(service):
    qs, repo, events = service
    boundary = _beijing_ms(15, 0)
    index = dict(_record(boundary), symbol="000001.SH", timestamp=None)
    qs._process_full_market_records([_record(boundary), index], t0=0, now_ts=0, final_boundary_ms=boundary)

    assert qs._last_final_confirmed is True
    assert repo.calls == ["merge:stock"]
    assert events["enriched"] == 1
    assert not qs._pending_live_writes


@pytest.mark.parametrize("field, value", [
    ("last_price", None), ("last_price", 0), ("last_price", float("inf")),
    ("last_price", float("nan")), ("high", float("nan")), ("low", -1.),
    ("volume", -1.), ("amount", float("inf")),
])
def test_invalid_active_quote_prevents_full_close_and_is_excluded_from_poll(service, field, value):
    qs, repo, _ = service
    boundary = _beijing_ms(15, 0)
    rows = [_record(boundary), {**_record(boundary), "symbol": "600519.SH", field: value}]
    qs._process_full_market_records(rows, t0=0, now_ts=0, final_boundary_ms=boundary)
    assert qs._last_final_confirmed is False
    assert repo.calls == []
    assert qs._build_daily(rows)["symbol"].to_list() == ["002084.SZ"]


def test_price_field_missing_cannot_publish_an_active_quote(service):
    qs, repo, _ = service
    boundary = _beijing_ms(15, 0)
    row = _record(boundary)
    del row["last_price"]
    qs._process_full_market_records([row], t0=0, now_ts=0, final_boundary_ms=boundary)
    assert qs._last_final_confirmed is False
    assert not repo.calls


def test_malformed_symbol_does_not_drop_remaining_quotes(service):
    qs, repo, _ = service
    boundary = _beijing_ms(15, 0)
    rows = [dict(_record(boundary), symbol=123), dict(_record(boundary), symbol="  "), _record(boundary)]
    qs._process_full_market_records(rows, t0=0, now_ts=0, final_boundary_ms=boundary)
    assert qs._symbol_count == 1
    assert repo.calls == ["merge:stock"]


def test_partial_close_snapshot_cannot_overwrite_missing_rows(service):
    qs, repo, _ = service
    boundary = _beijing_ms(15, 0)
    rows = [_record(boundary), dict(_record(boundary - 6_000), symbol="600519.SH")]
    qs._process_full_market_records(rows, t0=0, now_ts=0, final_boundary_ms=boundary)

    assert qs._last_final_confirmed is False
    assert repo.calls == []


@pytest.mark.parametrize(("hour", "minute", "holiday"), [(8, 59, False), (10, 0, True), (12, 10, False), (15, 30, False)])
def test_late_restart_or_manual_refresh_cannot_overwrite_closed_market(service, monkeypatch, hour, minute, holiday):
    qs, repo, _ = service
    now = datetime(2026, 11, 6, hour, minute, tzinfo=CN_TZ)
    monkeypatch.setattr(qs_module, "cn_now", lambda: now)
    monkeypatch.setattr(qs_module, "cn_today", now.date)
    monkeypatch.setattr(qs, "_holiday_gate", lambda: not holiday)
    monkeypatch.setattr(qs, "realtime_mode", lambda: "full_market")
    monkeypatch.setattr(qs, "_fetch_full_market_quotes", lambda **kw: qs._process_full_market_records(
        [_record(int(now.timestamp() * 1000))], t0=0, now_ts=0, **kw,
    ))

    status = qs.refresh()

    assert repo.calls == []
    assert status["is_polling_window"] is False
    assert status["is_trading_hours"] is False


@pytest.mark.parametrize(("start_hour", "start_minute", "end_minute"), [(11, 29, 30), (15, 29, 30)])
def test_slow_provider_cannot_publish_across_session_boundary(
    service, monkeypatch, start_hour, start_minute, end_minute,
):
    qs, repo, _ = service
    clock = [datetime(2026, 11, 6, start_hour, start_minute, tzinfo=CN_TZ)]
    monkeypatch.setattr(qs_module, "cn_now", lambda: clock[0])
    monkeypatch.setattr(qs_module, "cn_today", lambda: clock[0].date())
    monkeypatch.setattr(qs, "_holiday_gate", lambda: True)
    monkeypatch.setattr("app.services.preferences.load", lambda: {"realtime_data_provider": "example"})
    monkeypatch.setattr("app.services.preferences.get_realtime_data_provider", lambda: "example")
    monkeypatch.setattr("app.data_providers.custom.provider_has_dataset", lambda *_: True)

    def slow_fetch():
        row = _record(int(clock[0].timestamp() * 1000))
        clock[0] = clock[0].replace(minute=end_minute)
        return [row]

    provider = SimpleNamespace(get_realtime=slow_fetch)
    monkeypatch.setattr("app.data_providers.custom.get_provider", lambda _: provider)
    qs.refresh()

    assert repo.calls == []


def test_final_boundary_ms_matches_beijing_close(monkeypatch) -> None:
    fake_now = datetime.combine(cn_today(), dt_time(15, 10), tzinfo=CN_TZ)
    monkeypatch.setattr(qs_module, "cn_now", lambda: fake_now)
    assert QuoteService._final_boundary_ms("close_final") == _beijing_ms(15, 0)
    assert QuoteService._final_boundary_ms("morning_final") == _beijing_ms(11, 30)
    assert QuoteService._final_boundary_ms("afternoon") is None


def test_past_final_deadline(monkeypatch) -> None:
    def _at(h: int, m: int):
        return datetime.combine(cn_today(), dt_time(h, m), tzinfo=CN_TZ)

    monkeypatch.setattr(qs_module, "cn_now", lambda: _at(15, 29))
    assert QuoteService._past_final_deadline("close_final") is False
    monkeypatch.setattr(qs_module, "cn_now", lambda: _at(15, 30))
    assert QuoteService._past_final_deadline("close_final") is True
    monkeypatch.setattr(qs_module, "cn_now", lambda: _at(12, 9))
    assert QuoteService._past_final_deadline("morning_final") is False
    monkeypatch.setattr(qs_module, "cn_now", lambda: _at(12, 11))
    assert QuoteService._past_final_deadline("morning_final") is True
