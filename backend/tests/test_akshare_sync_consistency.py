"""单股补齐与批量同步共用标的、除权事件和历史股本。"""
from contextlib import closing
from datetime import date, datetime
from types import SimpleNamespace

import polars as pl
import pytest

from app.data_providers import custom
from app.data_providers.custom.managed import ManagedProvider
from app.indicators import pipeline
from app.plugins.akshare import provider
from app.services import daily_bootstrap, kline_sync, preferences
from app.tickflow.capabilities import CapabilitySet
from app.tickflow.repository import DataStore, KlineRepository


@pytest.fixture
def source(monkeypatch):
    endpoint = SimpleNamespace()
    managed = ManagedProvider(provider.AkShareProvider())
    monkeypatch.setattr(provider, "_akshare", lambda: endpoint)
    monkeypatch.setattr(provider, "_call_sina_symbol", lambda fn, **kw: fn(**kw))
    monkeypatch.setattr(provider, "_today_cn", lambda: date(2026, 10, 1))
    monkeypatch.setattr(provider, "_current_hs300_symbols", lambda: pytest.fail("系统已指定本次标的"))
    monkeypatch.setattr(custom, "get_provider", lambda name: managed)
    monkeypatch.setattr(custom, "provider_has_dataset", lambda *a: True)
    monkeypatch.setattr(preferences, "get_daily_data_provider", lambda: "akshare")
    monkeypatch.setattr(preferences, "get_adj_factor_provider", lambda: "akshare")
    return endpoint


def _raw():
    return pl.DataFrame({
        "date": ["2019-12-31", "2020-08-03", "2025-05-06"],
        **{field: [60., 20., 10.] for field in ("open", "high", "low", "close")},
        "volume": [10_000] * 3, "amount": [1e6] * 3,
    })


def _factors():
    return pl.DataFrame({
        "date": ["2019-01-01", "2020-07-01", "2025-03-01"], "qfq_factor": [6., 2., 1.],
    })


@pytest.mark.parametrize("symbol", ["920002.BJ", "430047.BJ", "833171.BJ"])
def test_beijing_factors_use_the_daily_exchange_and_keep_pre_2023_events(source, symbol):
    calls = []

    def fetch(**kw):
        calls.append(kw["symbol"])
        return _factors() if kw["adjust"] else _raw()

    source.stock_zh_a_daily = fetch
    raw = kline_sync.sync_daily_batch([symbol], start_time=datetime(2019, 1, 1), end_time=datetime(2025, 6, 1))
    factors = kline_sync.fetch_adj_factor_single(symbol, strict=True)
    assert calls == ["bj" + symbol[:6]] * 2
    assert factors["symbol"].to_list() == [symbol] * 2
    assert pipeline._apply_adj_factor(raw, factors)["close"].to_list() == [10.] * 3


def test_unavailable_beijing_factor_cannot_be_substituted_or_published(source, tmp_path):
    calls = []

    def fetch(**kw):
        calls.append(kw["symbol"])
        if kw["symbol"].startswith("bj"):
            raise ValueError("factor unavailable")
        return _factors()

    source.stock_zh_a_daily = fetch
    with closing(DataStore(tmp_path)) as store, pytest.raises(provider.AkShareProviderError, match=r"920002.BJ"):
        kline_sync.sync_adj_factor(["600000.SH", "920002.BJ"], KlineRepository(store), CapabilitySet())
    assert calls == ["sh600000", "bj920002"]
    assert not (tmp_path / "adj_factor" / "all.parquet").exists()


@pytest.mark.parametrize("reverse", [True, False])
def test_conflicting_cumulative_factor_rejected_before_publication(source, tmp_path, reverse):
    rows = _factors()
    duplicate = rows.tail(1)
    source.stock_zh_a_daily = lambda **kw: pl.concat([rows, duplicate])
    with closing(DataStore(tmp_path)) as store:
        repo = KlineRepository(store)
        symbols = ["000001.SZ"]
        assert kline_sync.sync_adj_factor(symbols, repo, CapabilitySet()) == (2, symbols)
        path = tmp_path / "adj_factor" / "all.parquet"
        previous = path.read_bytes()
        conflict = pl.concat([rows, duplicate.with_columns(pl.lit(1.25).alias("qfq_factor"))])
        source.stock_zh_a_daily = lambda **kw: conflict.reverse() if reverse else conflict
        with pytest.raises(provider.AkShareProviderError, match="冲突"):
            kline_sync.sync_adj_factor(symbols, repo, CapabilitySet())
        assert path.read_bytes() == previous


def test_stock_bootstrap_matches_recomputed_prices_and_turnover(source, tmp_path):
    calls = []

    def fetch(**kw):
        calls.append(kw)
        return _factors() if kw["adjust"] else _raw()

    source.stock_zh_a_daily = fetch
    symbol = "920002.BJ"
    start, end = date(2019, 1, 1), date(2020, 8, 3)
    with closing(DataStore(tmp_path)) as store:
        repo = KlineRepository(store)
        instruments = tmp_path / "instruments" / "instruments.parquet"
        instruments.parent.mkdir(parents=True, exist_ok=True)
        pl.DataFrame({
            "symbol": [symbol], "name": ["sample"], "total_shares": [1e6], "float_shares": [5e5],
        }).write_parquet(instruments)
        shares = tmp_path / "financials" / "shares" / "part.parquet"
        shares.parent.mkdir(parents=True, exist_ok=True)
        pl.DataFrame({
            "symbol": [symbol], "period_end": ["2018-12-30"],
            "announce_date": ["2019-02-01"], "float_shares": [2.5e5],
        }).write_parquet(shares)
        initial = daily_bootstrap.ensure_history(repo, CapabilitySet(), symbol, "stock", start, end)
        assert calls[1]["start_date"] == "20191231"
        # 历史详情要包含窗口结束日之后、截至今天的除权，才能与最新前复权基准一致。
        assert calls[1]["end_date"] == "20261001"
        assert initial["close"].to_list() == [10., 10.]
        assert initial["turnover_rate"].to_list() == [4., 4.]
        assert repo.execute_one("SELECT count(*) FROM adj_factor WHERE symbol = ?", [symbol]) == (2,)
        assert pipeline.run_pipeline(data_dir=tmp_path, symbols=[symbol]) == 2
    with closing(DataStore(tmp_path)) as store:
        reloaded = daily_bootstrap.ensure_history(KlineRepository(store), CapabilitySet(), symbol, "stock", start, end)
    compare = ["date", "raw_close", "close", "turnover_rate"]
    assert reloaded.select(compare).equals(initial.select(compare))
    assert len(calls) == 2


@pytest.mark.parametrize("persist", [False, True])
def test_daily_timeout_is_separate_from_successful_empty_window(source, tmp_path, persist):
    def fetch(symbol, **kw):
        if symbol == "sz000001":
            raise TimeoutError("offline")
        return _raw() if symbol == "sh600000" else pl.DataFrame()

    source.stock_zh_a_daily = fetch
    failed, zero, progress = [], [], []
    symbols = ["600000.SH", "000001.SZ", "000002.SZ"]
    start, end = datetime(2019, 1, 1), datetime(2026, 1, 1)
    options = {"failed_out": failed, "on_chunk_done": lambda i, n: progress.append((i, n))}
    if persist:
        with closing(DataStore(tmp_path)) as store:
            rows = kline_sync.sync_and_persist_daily_batch(
                symbols, KlineRepository(store), CapabilitySet(), start_date=start, end_date=end,
                zero_row_out=zero, **options,
            )
            assert rows == 3
            assert zero == ["000002.SZ"]
    else:
        raw = kline_sync.sync_daily_batch(symbols, start_time=start, end_time=end, **options)
        assert raw["symbol"].to_list() == ["600000.SH"] * 3
    assert failed == ["000001.SZ"]
    assert progress == [(1, 3), (2, 3), (3, 3)]


def test_empty_incremental_factor_window_does_not_touch_store(source, tmp_path):
    source.stock_zh_a_daily = lambda **kw: _factors()
    symbols = ["600000.SH"]
    repo = SimpleNamespace(store=SimpleNamespace(data_dir=tmp_path))
    assert kline_sync.sync_adj_factor(symbols, repo, CapabilitySet()) == (2, symbols)
    out = tmp_path / "adj_factor" / "all.parquet"
    before = out.stat().st_ino, out.read_bytes()
    assert kline_sync.sync_adj_factor(
        symbols, repo, CapabilitySet(), start_time=datetime(2026, 9, 1), end_time=datetime(2026, 10, 1),
    ) == (0, [])
    assert (out.stat().st_ino, out.read_bytes()) == before


def test_history_preparation_does_not_overwrite_batch_details(source, tmp_path):
    source.stock_zh_a_daily = lambda **kw: _factors() if kw["adjust"] else _raw()
    symbol = "000001.SZ"
    out = tmp_path / "adj_factor" / "all.parquet"
    kline_sync._merge_adj_factor_store(out, pl.DataFrame({
        "symbol": [symbol], "trade_date": [date(2020, 7, 1)], "ex_factor": [2.5], "dividend": [1.25],
    }))
    with closing(DataStore(tmp_path)) as store:
        prepared = daily_bootstrap.ensure_history(
            KlineRepository(store), CapabilitySet(), symbol, "stock", date(2019, 1, 1), date(2026, 1, 1),
        )
    assert prepared["close"].to_list() == [12., 10., 10.]
    assert pl.read_parquet(out)["dividend"].to_list() == [1.25, None]


@pytest.mark.parametrize("fetch_single", [False, True])
def test_foreign_stock_factor_rejected_before_publication(monkeypatch, tmp_path, fetch_single):
    def fetch(symbols, start_time, end_time, asset_type, on_chunk_done=None):
        return pl.DataFrame({"symbol": ["600000.SH"], "trade_date": [date(2025, 1, 1)], "ex_factor": [1.1]})

    monkeypatch.setattr(preferences, "get_adj_factor_provider", lambda: "legacy")
    monkeypatch.setattr(custom, "provider_has_dataset", lambda *a: True)
    monkeypatch.setattr(custom, "get_provider", lambda _: SimpleNamespace(get_adj_factors=fetch))
    repo = SimpleNamespace(store=SimpleNamespace(data_dir=tmp_path))
    with pytest.raises(kline_sync.ProviderRequestError, match="未请求"):
        if fetch_single:
            kline_sync.fetch_adj_factor_single("000001.SZ", strict=True)
        else:
            kline_sync.sync_adj_factor(["000001.SZ"], repo, CapabilitySet())
    assert not (tmp_path / "adj_factor" / "all.parquet").exists()


def test_partial_history_extension_refreshes_real_views_and_reprices_successes(source, monkeypatch, tmp_path):
    from app.services import extend_history

    symbols = ["000001.SZ", "600000.SH", "920002.BJ"]
    factor_calls = []

    def fetch(symbol, adjust, start_date, **kwargs):
        if adjust:
            factor_calls.append((symbol, start_date))
            return _factors()
        if symbol == "sz000001":
            raise TimeoutError("offline")
        return _raw() if symbol == "sh600000" else pl.DataFrame()

    source.stock_zh_a_daily = fetch
    monkeypatch.setattr(extend_history, "_resolve_universe", lambda *a: symbols)
    monkeypatch.setattr(extend_history, "_invalidate", lambda *a: None)
    monkeypatch.setattr(extend_history, "cn_today", lambda: date(2026, 10, 1))
    with closing(DataStore(tmp_path)) as store:
        repo = KlineRepository(store)
        seed = _raw().tail(1).with_columns(pl.lit(symbols[1]).alias("symbol"))
        repo.append_daily(kline_sync._normalize_daily(seed))
        extend_history._refresh_single_view(repo, "kline_daily")
        result = extend_history.run_extend_history(repo, CapabilitySet(), 6, "year")
        assert symbols[0] in result["error"]
        assert result["requested_start"] == "2019-05-08"
        assert result["earliest_after"] == "2019-12-31"
        assert result["symbols_failed"] == result["symbols_covered"] == 1
        assert factor_calls == [("sh600000", "20191231")]
        assert repo.execute_one("SELECT count(*) FROM adj_factor") == (2,)
        assert repo.execute_one("SELECT count(*) FROM kline_enriched") == (3,)
        frame = repo.get_daily(symbols[1], date(2019, 1, 1), date(2025, 5, 6), refresh_latest=False)
        assert frame["raw_close"].to_list() == [60., 20., 10.]
        assert frame["close"].to_list() == [10.] * 3
