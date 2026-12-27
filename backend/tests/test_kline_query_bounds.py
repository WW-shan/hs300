"""K 线窗口只接受可查询的日期和标的，错误请求不能触发补拉。"""
from datetime import date
from types import SimpleNamespace

import polars as pl
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import kline
from app.data_providers.capability_set import Cap, CapabilitySet
from app.services import daily_bootstrap


@pytest.fixture
def client(tmp_path, monkeypatch):
    today = date(2026, 12, 25)
    monkeypatch.setattr(kline, "cn_today", lambda: today)
    monkeypatch.setattr(kline, "_compress_on", lambda *args: False)
    monkeypatch.setattr(kline.trading_day, "is_trading_day", lambda: True)
    app = FastAPI()
    app.include_router(kline.router)
    app.state.capabilities = CapabilitySet()
    app.state.capabilities.grant(Cap.INTRADAY_UNIVERSE)
    app.state.repo = SimpleNamespace(
        store=SimpleNamespace(data_dir=tmp_path),
        resolve_asset_type=lambda symbol: "stock",
        get_instruments=pl.DataFrame,
        get_daily_asset=lambda *args, **kwargs: pl.DataFrame(),
        get_daily_batch=lambda *args, **kwargs: pl.DataFrame(),
        get_etf_symbol_set=set,
        get_minute_batch=lambda *args, **kwargs: pl.DataFrame(),
        get_minute=lambda *args, **kwargs: pl.DataFrame(),
    )
    app.state.fetches = []

    def fetch(repo, caps, symbol, asset, start, end, **kwargs):
        app.state.fetches.append((symbol, start, end))
        return pl.DataFrame()

    monkeypatch.setattr(daily_bootstrap, "ensure_history", fetch)
    with TestClient(app, raise_server_exceptions=False) as http:
        yield http


@pytest.mark.parametrize("window", [
    {"start_date": "2026-02-29"},
    {"end_date": "invalid"},
    {"start_date": "2026-12-25", "end_date": "2026-12-24"},
    {"end_date": "0001-01-01"},
    {"start_date": "0001-01-01", "end_date": "2026-12-24"},
])
def test_daily_rejects_invalid_window_before_bootstrap(client, window):
    response = client.get("/api/kline/daily", params={"symbol": "600000.SH", **window})
    assert response.status_code == 400
    assert not client.app.state.fetches


def test_future_window_does_not_bootstrap_todays_history(client):
    response = client.get("/api/kline/daily", params={
        "symbol": "600000.SH", "start_date": "2026-12-28", "end_date": "2026-12-29",
    })
    assert response.status_code == 200
    assert response.json()["rows"] == []
    assert not client.app.state.fetches


def test_same_day_window_remains_inclusive(client):
    params = {"symbol": "600000.SH", "start_date": "2026-12-24", "end_date": "2026-12-24"}
    response = client.get("/api/kline/daily", params=params)
    assert response.status_code == 200
    assert client.app.state.fetches == [("600000.SH", date(2026, 12, 24), date(2026, 12, 24))]


@pytest.mark.parametrize("endpoint, payload", [
    ("minute-batch", {"date": "2026-02-29"}),
    ("minute-batch", {"date": 20261225}),
    ("daily-batch", {"as_of": "0001-01-01"}),
    ("daily-batch", {"as_of": "0001-06-01"}),
])
def test_invalid_batch_date_returns_validation_error(client, endpoint, payload):
    response = client.post(f"/api/kline/{endpoint}", json={"symbols": ["600000.SH"], **payload})
    assert response.status_code == 422


@pytest.mark.parametrize("endpoint", ["daily-batch", "minute-batch"])
@pytest.mark.parametrize("symbols", ["600000.SH", [["600000.SH"]], [None], [" "]])
def test_batch_requires_list_of_symbol_strings(client, endpoint, symbols):
    response = client.post(f"/api/kline/{endpoint}", json={"symbols": symbols})
    assert response.status_code == 422


def test_minute_range_rejects_underflow(client):
    response = client.get("/api/kline/minute-range", params={"symbol": "600000.SH", "as_of": "0001-01-01"})
    assert response.status_code == 422


def test_minute_rejects_underflow_before_previous_close(client):
    response = client.get("/api/kline/minute", params={"symbol": "600000.SH", "date": "0001-01-01"})
    assert response.status_code == 422


@pytest.mark.parametrize("since", ["bad-clock", "9999-12-31T23:59:00Z"])
def test_invalid_minute_cursor_falls_back_to_full_snapshot(client, since):
    response = client.post("/api/kline/minute-batch", json={
        "symbols": ["600000.SH"], "date": "2026-12-24", "since": since,
    })
    assert response.status_code == 200
    assert response.json()["incremental"] is False


@pytest.mark.parametrize("endpoint", ["daily-batch", "minute-batch"])
def test_empty_batch_keeps_empty_response(client, endpoint):
    response = client.post(f"/api/kline/{endpoint}", json={"symbols": []})
    assert response.status_code == 200
    assert response.json() == {"data": {}}


def test_unauthorized_minute_batch_still_requires_capability(client):
    client.app.state.capabilities = CapabilitySet()
    response = client.post("/api/kline/minute-batch", json={"symbols": ["600000.SH"], "date": "bad"})
    assert response.status_code == 403
