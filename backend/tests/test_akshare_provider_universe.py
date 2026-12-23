from __future__ import annotations

from datetime import date

import pandas as pd


def _provider_module():
    from app.plugins.akshare import provider

    return provider


def _patch_factor_endpoint(monkeypatch):
    provider = _provider_module()
    calls = []

    class FakeAkShare:
        @staticmethod
        def stock_zh_a_daily(**kwargs):
            calls.append(kwargs)
            return pd.DataFrame(
                {
                    "date": ["2023-07-01", "2023-07-03"],
                    "qfq_factor": [2.0, 1.0],
                }
            )

    monkeypatch.setattr(provider, "_akshare", lambda: FakeAkShare)
    monkeypatch.setattr(
        provider,
        "_call_sina_symbol",
        lambda function, **kwargs: function(**kwargs),
    )
    monkeypatch.setattr(provider, "_today_cn", lambda: date(2026, 10, 1))
    return provider, calls


def _patch_share_endpoint(monkeypatch):
    provider = _provider_module()
    calls = []

    class FakeAkShare:
        @staticmethod
        def stock_share_change_cninfo(**kwargs):
            calls.append(kwargs)
            code = kwargs["symbol"]
            return pd.DataFrame(
                [
                    {
                        "证券代码": code,
                        "变动日期": date(2020, 6, 30),
                        "公告日期": date(2020, 7, 29),
                        "总股本": 100_000,
                        "已流通股份": 90_000,
                    }
                ]
            )

    monkeypatch.setattr(provider, "_akshare", lambda: FakeAkShare)
    monkeypatch.setattr(provider, "_today_cn", lambda: date(2026, 10, 1))
    return provider, calls


def test_default_instance_keeps_hs300_factor_rate_limit_guard(monkeypatch):
    provider, calls = _patch_factor_endpoint(monkeypatch)
    monkeypatch.setattr(provider, "_current_hs300_symbols", lambda: {"600000.SH"})
    progress = []

    frame = provider.AkShareProvider().get_adj_factors(
        ["600000.SH", "000001.SZ"],
        date(2023, 7, 2),
        date(2023, 8, 31),
        on_chunk_done=lambda current, total: progress.append((current, total)),
    )

    assert len(calls) == 1
    assert calls[0]["symbol"] == "sh600000"
    assert set(frame["symbol"].to_list()) == {"600000.SH"}
    assert progress == [(1, 1)]


def test_factor_hs300_only_false_fetches_all_normalized_requests(monkeypatch):
    provider, calls = _patch_factor_endpoint(monkeypatch)
    monkeypatch.setattr(
        provider,
        "_current_hs300_symbols",
        lambda: (_ for _ in ()).throw(AssertionError("unexpected HS300 lookup")),
    )
    progress = []

    frame = provider.AkShareProvider().get_adj_factors(
        ["600000", "000001.sz", "bad-symbol", "000001.SZ"],
        date(2023, 7, 2),
        date(2023, 8, 31),
        on_chunk_done=lambda current, total: progress.append((current, total)),
        hs300_only=False,
    )

    assert [call["symbol"] for call in calls] == ["sz000001", "sh600000"]
    assert set(frame["symbol"].to_list()) == {"000001.SZ", "600000.SH"}
    assert progress == [(1, 2), (2, 2)]


def test_constructor_and_per_call_factor_modes_can_be_overridden(monkeypatch):
    provider, calls = _patch_factor_endpoint(monkeypatch)
    membership_calls = []

    def current_members():
        membership_calls.append(True)
        return {"600000.SH"}

    monkeypatch.setattr(provider, "_current_hs300_symbols", current_members)
    symbols = ["600000.SH", "000001.SZ"]

    provider.AkShareProvider(hs300_only=False).get_adj_factors(
        symbols, date(2023, 7, 2), date(2023, 8, 31)
    )
    provider.AkShareProvider(hs300_only=False).get_adj_factors(
        symbols, date(2023, 7, 2), date(2023, 8, 31), hs300_only=True
    )
    provider.AkShareProvider().get_adj_factors(
        symbols, date(2023, 7, 2), date(2023, 8, 31), hs300_only=False
    )

    assert len(calls) == 5
    assert len(membership_calls) == 1


def test_share_history_false_mode_skips_current_membership_filter(monkeypatch):
    provider, calls = _patch_share_endpoint(monkeypatch)
    monkeypatch.setattr(
        provider,
        "_current_hs300_symbols",
        lambda: (_ for _ in ()).throw(AssertionError("unexpected HS300 lookup")),
    )

    frame = provider.AkShareProvider()._get_share_history(
        ["600000", "000001.sz", "bad-symbol", "000001.SZ"],
        latest_only=False,
        hs300_only=False,
    )

    assert [call["symbol"] for call in calls] == ["000001", "600000"]
    assert set(frame["symbol"].to_list()) == {"000001.SZ", "600000.SH"}


def test_get_financials_routes_hs300_override_to_share_history(monkeypatch):
    provider, calls = _patch_share_endpoint(monkeypatch)
    monkeypatch.setattr(provider, "_current_hs300_symbols", lambda: {"600000.SH"})
    symbols = ["600000", "000001.SZ"]

    all_shares = provider.AkShareProvider().get_financials(
        "shares", symbols, latest_only=False, hs300_only=False
    )
    guarded_shares = provider.AkShareProvider().get_financials(
        "shares", symbols, latest_only=False
    )

    assert len(calls) == 3
    assert set(all_shares["symbol"].to_list()) == {"600000.SH", "000001.SZ"}
    assert set(guarded_shares["symbol"].to_list()) == {"600000.SH"}


def test_empty_symbols_return_empty_schema_without_membership_lookup(monkeypatch):
    provider, _calls = _patch_factor_endpoint(monkeypatch)
    monkeypatch.setattr(
        provider,
        "_current_hs300_symbols",
        lambda: (_ for _ in ()).throw(AssertionError("unexpected HS300 lookup")),
    )
    progress = []

    frame = provider.AkShareProvider().get_adj_factors(
        ["invalid"],
        date(2023, 7, 2),
        date(2023, 8, 31),
        on_chunk_done=lambda current, total: progress.append((current, total)),
    )

    assert frame.is_empty()
    assert frame.columns == ["symbol", "trade_date", "ex_factor"]
    assert progress == [(0, 0)]


def test_system_sync_uses_requested_universe_without_mutating_provider(tmp_path, monkeypatch):
    from types import SimpleNamespace

    import polars as pl

    from app.data_providers import custom
    from app.indicators.pipeline import _apply_adj_factor
    from app.services import financial_sync, kline_sync, preferences

    provider, _ = _patch_factor_endpoint(monkeypatch)
    from app.data_providers.custom.managed import ManagedProvider

    source = provider.AkShareProvider()
    managed = ManagedProvider(source)
    symbols = ["600000.SH", "000001.SZ"]
    monkeypatch.setattr(provider, "_current_hs300_symbols", lambda: {symbols[0]})
    monkeypatch.setattr(custom, "get_provider", lambda name: managed)
    monkeypatch.setattr(custom, "provider_has_dataset", lambda *a: True)
    monkeypatch.setattr(preferences, "get_adj_factor_provider", lambda: source.name)
    monkeypatch.setattr(preferences, "get_financial_provider", lambda: source.name)
    repo = SimpleNamespace(store=SimpleNamespace(data_dir=tmp_path))
    cap = SimpleNamespace(has=lambda *args: True)
    start, end = date(2023, 7, 1), date(2023, 7, 4)
    _, updated = kline_sync.sync_adj_factor(symbols, repo, cap, start_time=start, end_time=end)
    assert set(updated) == set(symbols)
    factors = pl.read_parquet(tmp_path / "adj_factor" / "all.parquet")
    raw = pl.DataFrame({"symbol": [s for s in symbols for _ in range(2)], "date": [start, end] * 2, "close": [20.0, 10.0] * 2})
    assert _apply_adj_factor(raw, factors)["close"].to_list() == [10.0] * 4
    assert kline_sync.fetch_adj_factor_single(symbols[1])["ex_factor"].item() == 2.0
    _patch_share_endpoint(monkeypatch)
    shares = financial_sync._fetch_table("shares", symbols, cap, latest_only=False)
    assert set(shares["symbol"]) == set(symbols)
    assert source.hs300_only is True
