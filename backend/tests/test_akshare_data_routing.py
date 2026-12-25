from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace

import polars as pl
import pytest

from app.services import index_sync, kline_sync


class _Provider:
    def __init__(self):
        self.calls = []

    def supports_asset_type(self, dataset: str, asset_type: str) -> bool:
        return dataset == "daily" and asset_type in {"index", "etf"}

    def get_daily(self, symbols, start_time, end_time, asset_type="stock", on_chunk_done=None):
        self.calls.append((symbols, start_time, end_time, asset_type))
        return pl.DataFrame({
            "symbol": symbols,
            "date": [datetime(2026, 9, 30).date()] * len(symbols),
            "open": [1.0] * len(symbols),
            "high": [1.0] * len(symbols),
            "low": [1.0] * len(symbols),
            "close": [1.0] * len(symbols),
            "volume": [10] * len(symbols),
            "amount": [None] * len(symbols),
        })


def _register_akshare(monkeypatch, provider):
    from app.data_providers import custom

    monkeypatch.setattr(
        custom,
        "provider_has_dataset",
        lambda name, dataset: name == "akshare" and dataset == "daily",
    )
    monkeypatch.setattr(custom, "get_provider", lambda name: provider)


def test_sync_daily_batch_routes_explicit_custom_asset_type(monkeypatch):
    provider = _Provider()
    _register_akshare(monkeypatch, provider)
    monkeypatch.setattr(kline_sync, "get_client", lambda: pytest.fail("must not use TickFlow"))

    frame = kline_sync.sync_daily_batch(
        ["000300.SH"],
        start_time=datetime(2026, 9, 30),
        end_time=datetime(2026, 9, 30),
        asset_type="index",
        provider_name="akshare",
    )

    assert provider.calls[0][0] == ["000300.SH"]
    assert provider.calls[0][3] == "index"
    assert frame["symbol"].to_list() == ["000300.SH"]


@pytest.mark.parametrize(
    ("sync_fn", "asset_type", "symbol"),
    [
        ("sync_and_persist_index_daily", "index", "000300.SH"),
        ("sync_and_persist_etf_daily", "etf", "510300.SH"),
    ],
)
def test_index_sync_uses_custom_capability_without_tickflow_tier(
    monkeypatch, tmp_path, sync_fn, asset_type, symbol
):
    provider = _Provider()
    _register_akshare(monkeypatch, provider)
    monkeypatch.setattr(index_sync.preferences, "get_daily_data_provider", lambda: "akshare")
    monkeypatch.setattr(
        index_sync,
        "resolve_limit",
        lambda *args, **kwargs: SimpleNamespace(batch=100, rpm=None),
    )
    monkeypatch.setattr(index_sync, "min_batch", lambda configured, limit: 100)
    monkeypatch.setattr(index_sync, "sleep_between_batches", lambda *args, **kwargs: None)
    class _Capset:
        @staticmethod
        def has(_cap):
            return False

    class _Repo:
        store = SimpleNamespace(data_dir=tmp_path)
        persisted = []

        @classmethod
        def append_index_daily(cls, frame):
            cls.persisted.append(("index", frame))

        @classmethod
        def append_etf_daily(cls, frame):
            cls.persisted.append(("etf", frame))

        @staticmethod
        def append_index_enriched(frame):
            return None

        @staticmethod
        def append_etf_enriched(frame):
            return None

        @staticmethod
        def refresh_index_views():
            return None

    sync = getattr(index_sync, sync_fn)
    sync(
        _Repo(),
        _Capset(),
        start_date=datetime(2026, 9, 30),
        end_date=datetime(2026, 9, 30),
        symbols_override=[symbol],
    )

    assert provider.calls[-1][0] == [symbol]
    assert provider.calls[-1][3] == asset_type
    assert _Repo.persisted and _Repo.persisted[-1][0] == asset_type
    assert _Repo.persisted[-1][1]["symbol"].to_list() == [symbol]


def test_index_and_etf_instrument_sync_use_custom_daily_provider(monkeypatch):
    class _InstrumentProvider(_Provider):
        def get_instruments(self, asset_type):
            code = "000300.SH" if asset_type == "index" else "510300.SH"
            return [{"symbol": code, "name": asset_type}]

    provider = _InstrumentProvider()
    _register_akshare(monkeypatch, provider)
    monkeypatch.setattr(index_sync.preferences, "get_daily_data_provider", lambda: "akshare")
    monkeypatch.setattr(
        index_sync,
        "get_client",
        lambda: pytest.fail("must not use TickFlow instruments"),
    )

    indexes = index_sync._fetch_instruments_by_type("index", "index")
    etfs = index_sync._fetch_instruments_by_type("etf", "etf")

    assert indexes.select("symbol", "asset_type").to_dicts() == [
        {"symbol": "000300.SH", "asset_type": "index"}
    ]
    assert etfs.select("symbol", "asset_type").to_dicts() == [
        {"symbol": "510300.SH", "asset_type": "etf"}
    ]


@pytest.mark.parametrize("source", ["polars", "pandas", "records"])
def test_index_supplement_handles_code_alias_and_nested_names(source):
    import pandas as pd

    rows = [{"ts_code": "000300.SH", "ext": {"name": "沪深300"}}, {"ts_code": None}]
    response = {
        "polars": pl.DataFrame(rows),
        "pandas": pd.DataFrame(rows).set_index("ts_code"),
        "records": rows,
    }[source]
    assert index_sync._quotes_to_index_instruments(response).to_dicts() == [
        {"symbol": "000300.SH", "name": "沪深300", "code": "000300", "asset_type": "index"},
    ]


def test_index_supplement_fills_missing_names_without_overwriting_primary(monkeypatch):
    from app.tickflow import policy

    def fetch(exchange, **kwargs):
        return {"SH": [{"symbol": "000300.SH", "name": "沪深300"}], "SZ": [{"symbol": "399001.SZ"}]}.get(exchange, [])

    quotes = [{"symbol": "000300.SH"}, {"symbol": "399001.SZ", "name": "深证成指"}, {"symbol": "000905.SH"}]
    client = SimpleNamespace(
        exchanges=SimpleNamespace(get_instruments=fetch), quotes=SimpleNamespace(get_by_universes=lambda **kw: quotes),
    )
    monkeypatch.setattr(index_sync.preferences, "get_daily_data_provider", lambda: "tickflow")
    monkeypatch.setattr(index_sync, "get_client", lambda: client)
    monkeypatch.setattr(policy, "detect_capabilities", lambda **kw: SimpleNamespace(has=lambda _: True))
    saved = []
    repo = SimpleNamespace(save_index_instruments=saved.append, refresh_index_views=lambda: None,
                           get_index_symbol_set=lambda: set())
    assert index_sync.sync_index_instruments(repo, pull_etf=False) == 3
    assert dict(saved[0].select("symbol", "name").iter_rows()) == {
        "000300.SH": "沪深300", "399001.SZ": "深证成指", "000905.SH": "000905.SH",
    }


def test_unavailable_supplement_client_cannot_block_provider_universes(monkeypatch):
    from app.tickflow import policy

    provider = _Provider()
    provider.get_instruments = lambda asset: [{"symbol": "000300.SH" if asset == "index" else "510300.SH"}]
    _register_akshare(monkeypatch, provider)
    monkeypatch.setattr(index_sync.preferences, "get_daily_data_provider", lambda: "akshare")
    monkeypatch.setattr(policy, "detect_capabilities", lambda **kw: SimpleNamespace(has=lambda _: True))

    def unavailable():
        raise RuntimeError("supplement client unavailable")

    monkeypatch.setattr(index_sync, "get_client", unavailable)
    saved = []
    repo = SimpleNamespace(
        get_index_symbol_set=set, get_etf_symbol_set=set,
        save_index_instruments=saved.append, save_etf_instruments=saved.append, refresh_index_views=lambda: None,
    )
    assert index_sync.sync_index_instruments(repo) == 2
    assert [frame["symbol"][0] for frame in saved] == ["000300.SH", "510300.SH"]


@pytest.mark.parametrize("asset", ["index", "etf"])
def test_instrument_provider_cannot_drop_an_existing_market(monkeypatch, asset):
    from app.tickflow import policy

    provider = _Provider()
    sh, sz = ("000300.SH", "399001.SZ") if asset == "index" else ("510300.SH", "159915.SZ")
    provider.get_instruments = lambda _: [{"symbol": sh}]
    _register_akshare(monkeypatch, provider)
    monkeypatch.setattr(index_sync.preferences, "get_daily_data_provider", lambda: "akshare")
    monkeypatch.setattr(policy, "detect_capabilities", lambda **kw: None)
    saved = []
    repo = SimpleNamespace(
        get_index_symbol_set=lambda: {sh, sz}, get_etf_symbol_set=lambda: {sh, sz},
        save_index_instruments=saved.append, save_etf_instruments=saved.append,
        refresh_index_views=lambda **kw: None,
    )
    if asset == "index":
        assert index_sync.sync_index_instruments(repo, pull_etf=False) == 0
    else:
        assert index_sync.sync_etf_instruments(repo) == 0
    assert not saved


@pytest.mark.parametrize("asset", ["index", "etf"])
def test_provider_malformed_row_does_not_publish_a_partial_table(monkeypatch, asset):
    provider = _Provider()
    provider.get_instruments = lambda _: [{"symbol": "000300.SH"}, {"name": "未提供代码"}]
    _register_akshare(monkeypatch, provider)
    monkeypatch.setattr(index_sync.preferences, "get_daily_data_provider", lambda: "akshare")
    monkeypatch.setattr(index_sync, "get_client", lambda: pytest.fail("malformed snapshot"))
    assert index_sync._fetch_instruments_by_type(asset, asset).is_empty()


@pytest.mark.parametrize("asset", ["index", "etf"])
@pytest.mark.parametrize("failure", ["error", "empty", "wrong_market", "missing_symbol", "bj_error", "bj_empty"])
def test_failed_exchange_cannot_replace_index_or_etf_table(tmp_path, monkeypatch, asset, failure):
    from contextlib import closing

    from app.repository import DataStore, KlineRepository
    from app.tickflow import policy

    codes = ["000300.SH", "399001.SZ"] if asset == "index" else ["510300.SH", "159919.SZ"]

    def fetch(exchange, **kwargs):
        if exchange == "SH":
            return [{"symbol": codes[0]}]
        if failure.startswith("bj_"):
            if exchange == "SZ":
                return [{"symbol": codes[1]}]
            if failure == "bj_error":
                raise RuntimeError("unavailable")
            return []
        if exchange == "BJ" or failure == "empty":
            return []
        if failure == "error":
            raise RuntimeError("unavailable")
        if failure == "missing_symbol":
            return [{"name": "无代码"}]
        return [{"symbol": codes[0]}]

    # The optional paid index supplement is not a replacement for a full snapshot.
    client = SimpleNamespace(
        exchanges=SimpleNamespace(get_instruments=fetch),
        quotes=SimpleNamespace(get_by_universes=lambda **kw: [{"symbol": codes[0]}]),
    )
    monkeypatch.setattr(index_sync.preferences, "get_daily_data_provider", lambda: "tickflow")
    monkeypatch.setattr(index_sync, "get_client", lambda: client)
    monkeypatch.setattr(policy, "detect_capabilities", lambda **kw: SimpleNamespace(has=lambda _: True))
    with closing(DataStore(tmp_path)) as store:
        repo = KlineRepository(store)
        if failure.startswith("bj_"):
            codes.append("899050.BJ" if asset == "index" else "159000.BJ")
        original = pl.DataFrame({"symbol": codes, "name": ["沪", "深", "京"][:len(codes)]})
        if asset == "index":
            repo.save_index_instruments(original)
        else:
            repo.save_etf_instruments(original)
        target = tmp_path / f"instruments_{asset}/instruments_{asset}.parquet"
        before = target.read_bytes()
        count = index_sync.sync_index_instruments(repo, pull_index=asset == "index", pull_etf=asset == "etf")
        assert count == 0
        assert target.read_bytes() == before
        assert set(repo.get_instruments_asset(asset)["symbol"]) == set(codes)
