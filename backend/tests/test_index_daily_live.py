"""指数日 K 盘中必须注入当日实时蜡烛, 与股票/ETF 的 /api/kline/daily 同口径。

/api/index/daily 读完 parquet 直接返回, 不走 _maybe_inject_live_candle。
指数页和板块卡片用这个接口; 个股弹窗里的指数走 /api/kline/daily/latest,
而 _latest_live_candle 对 index 直接 return None。盘中指数日 K 停在上一交易日。
指数 live enriched 缓存由 quote_service 每轮 merge/flush 维护, 不依赖指数监控规则
(test_repository_index / test_quote_index_merge / test_index_live_write_without_monitor_rules)。
"""
from __future__ import annotations

from datetime import date
from types import SimpleNamespace
from unittest.mock import MagicMock

import polars as pl
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import indices
from app.api.kline import router as kline_router

# 钉死的北京日期 (#369 后读侧守卫是 cn_today, 测试必须与服务器本地 date.today() 解耦)
TODAY = date(2026, 3, 2)
YDAY = date(2026, 3, 1)


def _live_index_frame(day: date) -> pl.DataFrame:
    return pl.DataFrame({
        "symbol": ["000001.SH"],
        "date": [day],
        "open": [3010.0],
        "high": [3050.0],
        "low": [3008.0],
        "close": [3040.0],
        "volume": [2.0],
        "amount": [2.0],
        "change_pct": [0.0116],
    })


class _IndexRepo:
    def __init__(
        self,
        latest: tuple[pl.DataFrame, date | None] | None = None,
    ) -> None:
        self.latest_calls: list[tuple[str, bool]] = []
        self._latest = latest if latest is not None else (_live_index_frame(TODAY), TODAY)

    def get_index_instruments(self) -> pl.DataFrame:
        return pl.DataFrame({"symbol": ["000001.SH"], "name": ["上证指数"]})

    def get_index_daily(self, symbol, start, end, columns=None) -> pl.DataFrame:
        return pl.DataFrame({
            "symbol": ["000001.SH"],
            "date": [YDAY],
            "open": [3000.0],
            "high": [3010.0],
            "low": [2990.0],
            "close": [3005.0],
            "volume": [1.0],
            "amount": [1.0],
        })

    def get_enriched_latest_asset(self, asset_type: str, refresh: bool = True):
        self.latest_calls.append((asset_type, refresh))
        return self._latest

    def resolve_asset_type(self, symbol: str) -> str:
        return "index"


def _index_request(repo: _IndexRepo):
    return SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(repo=repo, capabilities=MagicMock())),
    )


# #369 已合入: 读侧守卫是 cn_today, 注入路径测试统一钉 kline_api.cn_today = TODAY


def test_index_daily_injects_live_candle(monkeypatch) -> None:
    from app.api import kline as kline_api

    monkeypatch.setattr(kline_api, "cn_today", lambda: TODAY)
    repo = _IndexRepo()
    result = indices.get_index_daily(
        _index_request(repo), symbol="000001.SH", days=5, start_date=None, end_date=None,
    )
    dates = [str(r["date"])[:10] for r in result["rows"]]
    assert TODAY.isoformat() in dates, f"盘中必须带上当日实时K, 实际 {dates}"
    live = next(r for r in result["rows"] if str(r["date"])[:10] == TODAY.isoformat())
    assert live["close"] == 3040.0
    assert live["change_pct"] == 0.0116
    assert ("index", True) in repo.latest_calls


@pytest.mark.parametrize(
    "latest",
    [
        (pl.DataFrame(), None),
        (_live_index_frame(YDAY), YDAY),
    ],
    ids=["empty", "stale"],
)
def test_index_daily_skips_live_candle_when_cache_unusable(monkeypatch, latest) -> None:
    """enriched 为空或日期非今日时, 历史行原样返回, 不追加蜡烛。"""
    from app.api import kline as kline_api

    monkeypatch.setattr(kline_api, "cn_today", lambda: TODAY)
    repo = _IndexRepo(latest=latest)
    result = indices.get_index_daily(
        _index_request(repo), symbol="000001.SH", days=5, start_date=None, end_date=None,
    )
    dates = [str(r["date"])[:10] for r in result["rows"]]
    assert dates == [YDAY.isoformat()]
    assert TODAY.isoformat() not in dates


def test_kline_daily_latest_reads_index_cache(monkeypatch) -> None:
    from app.api import kline as kline_api

    monkeypatch.setattr(kline_api, "cn_today", lambda: TODAY)
    repo = _IndexRepo()
    app = FastAPI()
    app.include_router(kline_router)
    app.state.repo = repo
    app.state.quote_service = SimpleNamespace(get_enriched_today=lambda: (pl.DataFrame(), None))
    client = TestClient(app)
    response = client.get("/api/kline/daily/latest", params={"symbol": "000001.SH"})
    assert response.status_code == 200
    body = response.json()
    assert body["source"] == "live"
    assert body["row"]["close"] == 3040.0
    assert repo.latest_calls == [("index", False)]


def test_index_daily_default_end_is_beijing_today(monkeypatch) -> None:
    """/api/index/daily 未传 end_date 时窗口右端必须是北京今天。

    #371 给指数日 K 补了实时注入, 但读 parquet 的默认截止日仍是 date.today()。
    缓存冷时注入为空, 窗口把北京当日的官方指数 K 排除。
    raising=False: 未修复代码没有在这条路径调用 cn_today。
    """
    from datetime import date as _date

    from app.api import kline as kline_api

    captured: list[tuple] = []
    repo = _IndexRepo()
    orig = repo.get_index_daily

    def _wrap(symbol, start, end, columns=None):
        captured.append((start, end))
        return orig(symbol, start, end, columns)

    repo.get_index_daily = _wrap  # type: ignore[method-assign]
    monkeypatch.setattr(kline_api, "cn_today", lambda: TODAY, raising=False)
    monkeypatch.setattr(indices, "cn_today", lambda: TODAY, raising=False)

    indices.get_index_daily(
        _index_request(repo), symbol="000001.SH", days=5, start_date=None, end_date=None,
    )
    assert captured, "应查询指数日K"
    _start, end = captured[0]
    assert end == TODAY, f"窗口右端必须是北京日期 {TODAY}, 实际 {end} (服务器本地 {_date.today()})"


def test_historical_index_request_excludes_todays_live_bar(monkeypatch):
    from app.api import kline as kline_api

    monkeypatch.setattr(indices, "cn_today", lambda: TODAY)
    monkeypatch.setattr(kline_api, "cn_today", lambda: TODAY)
    repo = _IndexRepo()
    result = indices.get_index_daily(
        _index_request(repo), symbol="000001.SH", days=10, start_date=None, end_date=YDAY.isoformat(),
    )
    assert [str(row["date"]) for row in result["rows"]] == [YDAY.isoformat()]
    assert not repo.latest_calls


def _daily_client(monkeypatch):
    from app.data_providers.capability_set import Cap, CapabilityLimits, CapabilitySet

    app = FastAPI()
    app.include_router(indices.router)
    app.state.repo = _IndexRepo()
    app.state.repo.get_index_daily = MagicMock(return_value=pl.DataFrame())
    app.state.capabilities = CapabilitySet({Cap.KLINE_DAILY_BATCH: CapabilityLimits(batch=100)})
    monkeypatch.setattr(indices.preferences, "get_daily_data_provider", lambda: "tickflow")
    monkeypatch.setattr(indices, "cn_today", lambda: TODAY)
    return TestClient(app, raise_server_exceptions=False)


def test_index_miss_uses_index_and_requested_historical_range(monkeypatch, caplog):
    from app.indicators import pipeline
    from app.market_time import CN_TZ

    client = _daily_client(monkeypatch)
    day = date(2020, 1, 3)
    bars = pl.DataFrame({
        "symbol": ["000001.SH", "000300.SH", "000300.SH", "000300.SH"],
        "date": [day, date(2020, 1, 2), day, TODAY],
        "open": 10., "high": 11., "low": 9., "close": 10., "volume": 200., "amount": 200000.,
    })
    fetch = MagicMock(return_value=bars)
    monkeypatch.setattr(indices.kline_sync, "sync_daily_batch", fetch)
    monkeypatch.setattr(pipeline, "_get_custom_signal_exprs", lambda: {
        "csg_close": pl.col("close") > 0,
        "csg_stock_only": pl.col("ext_stock_only") > 0,
    })
    response = client.get("/api/index/daily", params={
        "symbol": "000300.SH", "start_date": day.isoformat(), "end_date": day.isoformat(),
    })
    assert response.status_code == 200, response.text[:200]
    assert response.json()["source"] == "live"
    rows = response.json()["rows"]
    assert [(r["symbol"], r["date"]) for r in rows] == [("000300.SH", day.isoformat())]
    assert rows[0]["csg_close"] is True
    assert "csg_stock_only" not in rows[0]
    assert "csg_stock_only missing dependencies" not in caplog.text
    fetch.assert_called_once()
    opts = fetch.call_args.kwargs
    assert opts["asset_type"] == "index"
    assert opts["start_time"].tzinfo == opts["end_time"].tzinfo == CN_TZ
    assert opts["start_time"].date() < day == opts["end_time"].date()


def test_future_index_window_does_not_request_warmup_bars(monkeypatch):
    client = _daily_client(monkeypatch)
    fetch = MagicMock(side_effect=RuntimeError("unavailable provider"))
    monkeypatch.setattr(indices.kline_sync, "sync_daily_batch", fetch)
    response = client.get("/api/index/daily", params={
        "symbol": "000001.SH", "start_date": "2026-03-03", "end_date": "2026-03-04",
    })
    assert response.status_code == 200
    assert response.json()["rows"] == [] and response.json()["source"] == "none"
    assert response.json()["name"] == "上证指数"
    client.app.state.repo.get_index_daily.assert_not_called()
    fetch.assert_not_called()


@pytest.mark.parametrize("start,end", [("invalid", "2026-01-01"), ("2026-01-02", "2026-01-01")])
def test_invalid_index_window_returns_client_error_before_query(monkeypatch, start, end):
    client = _daily_client(monkeypatch)
    fetch = MagicMock(return_value=pl.DataFrame())
    monkeypatch.setattr(indices.kline_sync, "sync_daily_batch", fetch)
    response = client.get("/api/index/daily", params={"symbol": "000300.SH", "start_date": start, "end_date": end})
    assert response.status_code == 400
    client.app.state.repo.get_index_daily.assert_not_called()
    fetch.assert_not_called()


def test_index_miss_distinguishes_empty_and_failed_provider(monkeypatch):
    client = _daily_client(monkeypatch)
    params = {"symbol": "000300.SH", "end_date": "2024-01-01"}
    monkeypatch.setattr(indices.kline_sync, "sync_daily_batch", lambda *args, **kwargs: pl.DataFrame())
    empty = client.get("/api/index/daily", params=params)
    assert empty.status_code == 200 and empty.json()["source"] == "none"

    def fail(symbols, **kwargs):
        kwargs.get("failed_out", []).extend(symbols)
        return pl.DataFrame()

    monkeypatch.setattr(indices.kline_sync, "sync_daily_batch", fail)
    assert client.get("/api/index/daily", params=params).status_code == 502


def test_index_miss_respects_plugin_capability_and_empty_window(monkeypatch):
    from app.data_providers import custom
    from app.data_providers.capability_set import CapabilitySet

    client = _daily_client(monkeypatch)
    client.app.state.capabilities = CapabilitySet()
    native = MagicMock(return_value=pl.DataFrame())
    monkeypatch.setattr(indices.kline_sync, "sync_daily_batch", native)
    params = {"symbol": "000001.SH", "start_date": YDAY.isoformat(), "end_date": YDAY.isoformat()}
    assert client.get("/api/index/daily", params=params).json()["source"] == "none"
    provider = SimpleNamespace(
        supports_asset_type=lambda ds, asset: ds == "daily" and asset == "index",
        get_daily=MagicMock(return_value=_live_index_frame(YDAY)),
    )
    monkeypatch.setattr(indices.preferences, "get_daily_data_provider", lambda: "custom")
    monkeypatch.setattr(custom, "provider_has_dataset", lambda name, dataset: dataset == "daily")
    monkeypatch.setattr(custom, "get_provider", lambda _: provider)
    data = client.get("/api/index/daily", params=params).json()
    assert data["source"] == "live" and data["rows"][0]["close"] == 3040.
    assert provider.get_daily.call_args.kwargs["asset_type"] == "index"
    provider.get_daily.return_value = pl.DataFrame()
    assert client.get("/api/index/daily", params=params).json()["source"] == "none"
    provider.get_daily.side_effect = RuntimeError("private diagnostic text")
    error = client.get("/api/index/daily", params=params)
    assert error.status_code == 502 and "private diagnostic text" not in error.text
    native.assert_not_called()
