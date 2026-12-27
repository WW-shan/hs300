"""指数/ETF 日K同步的自定义数据源路由 (#502)。

修复前 sync_and_persist_index_daily / sync_and_persist_etf_daily 经
kline_sync.sync_daily_batch 硬编码走 TickFlow, 无视日K数据源偏好;
修复后与个股 sync_and_persist_daily_batch 同一路由语义:
声明了 daily 数据集的自定义源接管 (asset_type=index/etf), 空手而归回退 TickFlow。
"""
from datetime import date, datetime
from types import SimpleNamespace

import polars as pl
import pytest

from app.market_time import CN_TZ
from app.services import index_sync, kline_sync, preferences


class _Caps:
    """TickFlow 能力集替身: has() 恒返回配置值。"""

    def __init__(self, ok: bool) -> None:
        self.ok = ok

    def has(self, cap) -> bool:
        return self.ok


class _FakeProvider:
    """自定义源替身: iter_daily 记录入参并产出预置帧; frames 为空模拟「仅服务股票」。"""

    def __init__(self, frames: list[pl.DataFrame] | None = None, use_get_daily: bool = False) -> None:
        self.frames = frames or []
        self.use_get_daily = use_get_daily
        self.iter_calls: list[dict] = []

    def iter_daily(self, symbols, start_time=None, end_time=None, asset_type="stock", on_chunk_done=None):
        self.iter_calls.append({
            "symbols": list(symbols), "asset_type": asset_type,
            "start_time": start_time, "end_time": end_time,
        })
        yield from self.frames

    def get_daily(self, symbols, start_time=None, end_time=None, asset_type="stock", on_chunk_done=None):
        self.iter_calls.append({
            "symbols": list(symbols), "asset_type": asset_type,
            "start_time": start_time, "end_time": end_time,
        })
        return pl.concat(self.frames, how="diagonal_relaxed") if self.frames else pl.DataFrame()


class _FakeRepo:
    def __init__(self, tmp_path) -> None:
        self.tmp = tmp_path
        self.index_rows: list[pl.DataFrame] = []
        self.index_enriched: list[pl.DataFrame] = []
        self.etf_rows: list[pl.DataFrame] = []
        self.etf_enriched: list[pl.DataFrame] = []
        self.refreshed = 0

    @property
    def store(self):
        return SimpleNamespace(data_dir=self.tmp)

    def get_index_instruments(self):
        return pl.DataFrame({"symbol": ["000001.SH", "399001.SZ"]})

    def get_etf_instruments(self):
        return pl.DataFrame({"symbol": ["510300.SH"]})

    def append_index_daily(self, df):
        self.index_rows.append(df)

    def append_index_enriched(self, df):
        self.index_enriched.append(df)

    def append_etf_daily(self, df):
        self.etf_rows.append(df)

    def append_etf_enriched(self, df):
        self.etf_enriched.append(df)

    def refresh_index_views(self):
        self.refreshed += 1


@pytest.fixture
def harness(tmp_path, monkeypatch):
    """路由到 fake_src 并隔离 TickFlow 路径副作用; 返回可配置的测试上下文。"""
    monkeypatch.setattr(preferences, "get_daily_data_provider", lambda: "fake_src")
    # TickFlow 路径副作用隔离: 限速/批量计算与网络调用全部替身化
    tickflow_calls: list[list[str]] = []

    def _fake_sync_daily_batch(symbols, **kwargs):
        tickflow_calls.append(list(symbols))
        return pl.DataFrame()

    monkeypatch.setattr(kline_sync, "sync_daily_batch", _fake_sync_daily_batch)
    monkeypatch.setattr(index_sync, "compute_enriched", lambda df, factors=None, instruments=None: df)
    monkeypatch.setattr(index_sync, "resolve_limit", lambda capset, cap, **kw: SimpleNamespace(batch=100, rpm=600))
    monkeypatch.setattr(index_sync, "min_batch", lambda size, limit: 50)
    monkeypatch.setattr(index_sync, "sleep_between_batches", lambda i, rpm: None)
    return SimpleNamespace(tmp_path=tmp_path, monkeypatch=monkeypatch, tickflow_calls=tickflow_calls)


def _route(harness, provider):
    from app.data_providers import custom as custom_sources

    harness.monkeypatch.setattr(custom_sources, "provider_has_dataset", lambda name, ds: name == "fake_src" and ds == "daily")
    harness.monkeypatch.setattr(custom_sources, "get_provider", lambda name: provider)


def _index_df() -> pl.DataFrame:
    return pl.DataFrame({
        "symbol": ["000001.SH", "399001.SZ"],
        "date": ["2026-10-20", "2026-10-20"],
        "close": [3813.79, 13118.62],
    })


def _etf_df() -> pl.DataFrame:
    return pl.DataFrame({"symbol": ["510300.SH"], "date": ["2026-10-20"], "close": [4.236]})


# ---------------------------------------------------------------- 指数日K
def test_custom_provider_takes_over_index_daily(harness):
    provider = _FakeProvider(frames=[_index_df()])
    _route(harness, provider)
    repo = _FakeRepo(harness.tmp_path)

    # TickFlow 无 KLINE_DAILY_BATCH 能力 (纯自定义源部署) 也要能同步成功
    rows = index_sync.sync_and_persist_index_daily(repo, _Caps(ok=False))

    assert rows == 2
    assert provider.iter_calls[0]["asset_type"] == "index"
    assert provider.iter_calls[0]["symbols"] == ["000001.SH", "399001.SZ"]
    assert repo.index_rows and repo.index_rows[0].height == 2
    assert repo.index_enriched and repo.index_enriched[0].height == 2
    assert repo.refreshed == 1
    assert harness.tickflow_calls == []  # 不再走 TickFlow


def test_custom_daily_reports_partial_and_configured_empty(harness):
    provider = _FakeProvider(frames=[_index_df().head(1)])
    _route(harness, provider)
    repo = _FakeRepo(harness.tmp_path)
    coverage = {}
    index_sync.sync_and_persist_index_daily(repo, _Caps(ok=False), coverage=coverage)
    assert coverage == dict(requested=2, received=1, missing=1, missing_examples=["399001.SZ"], status="partial")
    empty = _FakeProvider(frames=[])
    empty.config = SimpleNamespace(datasets={"daily": SimpleNamespace(asset_type_param="kind")})
    _route(harness, empty)
    with pytest.raises(kline_sync.ProviderRequestError, match="核对资产参数"):
        index_sync.sync_and_persist_index_daily(repo, _Caps(ok=True))
    assert not harness.tickflow_calls


def test_custom_index_daily_via_get_daily_only_provider(harness):
    """仅实现 get_daily (无 iter_daily) 的源: 包装为单帧, 同样接管。"""
    provider = _FakeProvider(frames=[_index_df()], use_get_daily=True)
    _route(harness, provider)
    provider.iter_daily = None  # 摘掉 iter_daily, 强制走 get_daily 分支
    repo = _FakeRepo(harness.tmp_path)

    rows = index_sync.sync_and_persist_index_daily(repo, _Caps(ok=True))

    assert rows == 2
    assert provider.iter_calls[0]["asset_type"] == "index"
    assert harness.tickflow_calls == []


def test_custom_provider_stock_only_falls_back_to_tickflow(harness):
    """源对 asset_type=index 空手而归 (fuyao/amber 均如此) → 回退 TickFlow。"""
    provider = _FakeProvider(frames=[])
    _route(harness, provider)
    repo = _FakeRepo(harness.tmp_path)

    rows = index_sync.sync_and_persist_index_daily(repo, _Caps(ok=True))

    assert rows == 0
    assert repo.index_rows == []
    assert len(harness.tickflow_calls) >= 1  # 回退到 TickFlow 路径
    assert repo.refreshed == 1


def test_provider_without_daily_dataset_falls_back(harness):
    from app.data_providers import custom as custom_sources

    harness.monkeypatch.setattr(custom_sources, "provider_has_dataset", lambda name, ds: False)
    repo = _FakeRepo(harness.tmp_path)

    rows = index_sync.sync_and_persist_index_daily(repo, _Caps(ok=True))

    assert rows == 0
    assert len(harness.tickflow_calls) >= 1


def test_tickflow_provider_keeps_original_path(harness):
    harness.monkeypatch.setattr(preferences, "get_daily_data_provider", lambda: "tickflow")
    repo = _FakeRepo(harness.tmp_path)

    rows = index_sync.sync_and_persist_index_daily(repo, _Caps(ok=True))

    assert rows == 0
    assert len(harness.tickflow_calls) >= 1
    assert repo.index_rows == []


@pytest.fixture
def native_index_history(tmp_path, monkeypatch):
    """The intraday feed publishes a subset of the historical index universe."""
    from contextlib import closing

    from app.data_providers.capability_set import Cap, CapabilityLimits, CapabilitySet
    from app.indicators.pipeline import compute_enriched
    from app.repository import DataStore, KlineRepository

    monkeypatch.setattr(preferences, "get_daily_data_provider", lambda: "tickflow")
    monkeypatch.setattr(preferences, "get_index_daily_batch_size", lambda: 100)
    symbols = ["000001.SH", "000300.SH"]
    days = [date(2026, 12, d) for d in (21, 22, 23)]
    bars = pl.DataFrame({
        "date": days * 2, "symbol": [s for s in symbols for _ in days],
        "open": 10., "high": 11., "low": 9., "close": 10., "volume": 200., "amount": 200000.,
    })
    before = bars.filter((pl.col("symbol") == symbols[0]) | (pl.col("date") == days[0]))
    with closing(DataStore(tmp_path)) as store:
        repo = KlineRepository(store)
        repo.save_index_instruments(pl.DataFrame({"symbol": symbols, "name": ["上证指数", "沪深300"]}))
        repo.append_index_daily(before)
        repo.append_index_enriched(compute_enriched(before, factors=None, instruments=None))
        yield repo, CapabilitySet({Cap.KLINE_DAILY_BATCH: CapabilityLimits(batch=100)}), bars


def test_native_index_recovers_only_the_missing_historical_keys(native_index_history, monkeypatch):
    repo, caps, bars = native_index_history
    last = datetime(2026, 12, 23, tzinfo=CN_TZ)
    requests = []

    def fetch(symbols, *, start_time, end_time, asset_type, provider_name=None, **kwargs):
        requests.append((symbols, start_time.date(), end_time.date(), asset_type, provider_name))
        if start_time.date() == last.date():
            return bars.filter(pl.col("date") == last.date())
        # An overbroad reply must not change any already published index or day.
        return bars.with_columns(high=pl.lit(12.))

    monkeypatch.setattr(kline_sync, "sync_daily_batch", fetch)
    coverage = {"missing_symbol_days": 123, "earliest_gap": "2026-01-01"}
    for attempt in range(2):
        written = index_sync.sync_and_persist_index_daily(
            repo, caps, start_date=last, end_date=last, coverage=coverage, retry_gaps=True,
        )
        assert written == (3 if attempt == 0 else 2)
        assert not coverage.get("missing_symbol_days") and not coverage.get("earliest_gap")
        for table, field in (("kline_index_daily", "high"), ("kline_index_enriched", "raw_high")):
            rows = repo.execute_all(f"SELECT symbol, date, {field} FROM {table} ORDER BY symbol, date")
            assert len(rows) == 6
            assert [r for r in rows if r[2] != 11.] == [("000300.SH", date(2026, 12, 22), 12.)]
    assert len(requests) == 3
    assert requests[1] == (["000300.SH"], date(2026, 12, 22), date(2026, 12, 22), "index", "tickflow")


def test_empty_native_index_update_does_not_hide_or_block_yesterdays_gap(native_index_history, monkeypatch):
    repo, caps, bars = native_index_history
    last = datetime(2026, 12, 23, tzinfo=CN_TZ)

    def fetch(symbols, *, start_time, **kwargs):
        if start_time.date() == last.date():
            return pl.DataFrame()
        return bars.filter(pl.col("symbol").is_in(symbols))

    monkeypatch.setattr(kline_sync, "sync_daily_batch", fetch)
    coverage = {}
    with pytest.raises(kline_sync.ProviderRequestError, match="2026-12-23"):
        index_sync.sync_and_persist_index_daily(
            repo, caps, start_date=last, end_date=last, coverage=coverage, retry_gaps=True,
        )
    assert coverage["missing_symbol_days"] == 1 and coverage["earliest_gap"] == "2026-12-23"
    assert repo.execute_all("SELECT date FROM kline_index_enriched WHERE symbol = '000300.SH' ORDER BY date") == [
        (date(2026, 12, 21),), (date(2026, 12, 22),),
    ]


@pytest.mark.parametrize("failure", ["unavailable", "bad_price"])
def test_native_gap_failure_preserves_current_and_historical_bars(native_index_history, monkeypatch, failure):
    repo, caps, bars = native_index_history
    last = datetime(2026, 12, 23, tzinfo=CN_TZ)

    def fetch(symbols, *, start_time, failed_out, **kwargs):
        if start_time.date() == last.date():
            return bars.filter(pl.col("date") == last.date())
        if failure == "unavailable":
            failed_out.extend(symbols)
            return pl.DataFrame()
        return bars.with_columns(high=pl.lit(1.))

    monkeypatch.setattr(kline_sync, "sync_daily_batch", fetch)
    root = repo.store.data_dir
    before = {p: p.read_bytes() for p in root.glob("kline_index_*/date=*/*.parquet")}
    with pytest.raises(kline_sync.ProviderRequestError):
        index_sync.sync_and_persist_index_daily(repo, caps, start_date=last, end_date=last, retry_gaps=True)
    assert {p: p.read_bytes() for p in root.glob("kline_index_*/date=*/*.parquet")} == before


def test_native_index_preserves_legacy_shard_and_handles_closed_market(native_index_history, monkeypatch):
    repo, caps, bars = native_index_history
    day = date(2026, 12, 22)
    root = repo.store.data_dir
    shard = root / "kline_index_daily" / f"date={day}" / "part-1.parquet"
    prior = bars.filter((pl.col("symbol") == "000300.SH") & (pl.col("date") == day))
    prior.write_parquet(shard)
    repo.append_index_enriched(prior.with_columns(raw_high=pl.col("high"), raw_close=pl.col("close")))
    calls = []

    def fetch(symbols, *, start_time, **kwargs):
        calls.append(start_time.date())
        if start_time.weekday() >= 5:
            return pl.DataFrame()
        return bars.filter(pl.col("symbol").is_in(symbols)).with_columns(high=pl.lit(12.))

    monkeypatch.setattr(kline_sync, "sync_daily_batch", fetch)
    weekend = datetime(2026, 12, 26, tzinfo=CN_TZ)
    assert index_sync.sync_and_persist_index_daily(
        repo, caps, start_date=weekend, end_date=weekend, retry_gaps=True,
    ) == 1
    assert calls == [weekend.date(), date(2026, 12, 23)]
    assert shard.exists() and pl.read_parquet(shard).equals(prior)


@pytest.mark.parametrize("damage", ["symbol", "date", "bad_price", "missing_volume"])
def test_native_index_rejects_invalid_primary_batches(native_index_history, monkeypatch, damage):
    repo, caps, bars = native_index_history
    last = datetime(2026, 12, 23, tzinfo=CN_TZ)
    raw = bars.filter(pl.col("date") == last.date())
    corrupt = {"symbol": {"symbol": "600000.SH"}, "date": {"date": date(2026, 12, 22)}, "bad_price": {"low": 99.}}
    if damage == "missing_volume":
        raw = raw.drop("volume")
    else:
        raw = raw.with_columns(**{k: pl.lit(v) for k, v in corrupt[damage].items()})
    monkeypatch.setattr(kline_sync, "sync_daily_batch", lambda *a, **kw: raw)
    with pytest.raises(kline_sync.ProviderRequestError):
        index_sync.sync_and_persist_index_daily(repo, caps, start_date=last, end_date=last, retry_gaps=True)


def test_native_index_limits_each_repair_batch_to_its_own_window(native_index_history, monkeypatch):
    repo, caps, bars = native_index_history
    extra = bars.filter((pl.col("symbol") == "000001.SH") & (pl.col("date") < date(2026, 12, 23)))
    repo.append_index_daily(extra.with_columns(symbol=pl.lit("399001.SZ")))
    monkeypatch.setattr(preferences, "get_index_daily_batch_size", lambda: 1)
    weekend = datetime(2026, 12, 26, tzinfo=CN_TZ)
    calls = []

    def fetch(symbols, *, start_time, end_time, **kwargs):
        calls.append((symbols, start_time.day, end_time.day))
        return pl.DataFrame()

    monkeypatch.setattr(kline_sync, "sync_daily_batch", fetch)
    coverage = {}
    index_sync.sync_and_persist_index_daily(
        repo, caps, start_date=weekend, end_date=weekend, retry_gaps=True, coverage=coverage,
        symbols_override=["000300.SH", "399001.SZ"],
    )
    assert len(calls) == 4
    assert sorted(calls[2:]) == [(["000300.SH"], 22, 23), (["399001.SZ"], 23, 23)]
    assert coverage["missing_symbol_days"] == 3


def test_native_index_respects_manual_range_and_plugin_only_capability(native_index_history, monkeypatch):
    from app.data_providers.capability_set import Cap, CapabilitySet

    repo, caps, bars = native_index_history
    last = datetime(2026, 12, 23, tzinfo=CN_TZ)
    calls = []

    def fetch(symbols, *, start_time, **kwargs):
        calls.append(start_time.date())
        return bars.filter(pl.col("date") == last.date())

    monkeypatch.setattr(kline_sync, "sync_daily_batch", fetch)
    plugin_only = CapabilitySet()
    plugin_only.grant(Cap.KLINE_DAILY_BATCH)
    assert index_sync.sync_and_persist_index_daily(repo, plugin_only, start_date=last, end_date=last) == 0
    assert index_sync.sync_and_persist_index_daily(repo, caps, start_date=last, end_date=last) == 2
    assert calls == [last.date()]
    assert repo.execute_one("SELECT count(*) FROM kline_index_daily WHERE symbol = '000300.SH'") == (2,)


# ---------------------------------------------------------------- ETF 日K
def test_custom_provider_takes_over_etf_daily(harness):
    provider = _FakeProvider(frames=[_etf_df()])
    _route(harness, provider)
    repo = _FakeRepo(harness.tmp_path)

    rows = index_sync.sync_and_persist_etf_daily(repo, _Caps(ok=False))

    assert rows == 1
    assert provider.iter_calls[0]["asset_type"] == "etf"
    assert repo.etf_rows and repo.etf_rows[0].height == 1
    assert repo.etf_enriched and repo.etf_enriched[0].height == 1
    assert harness.tickflow_calls == []


def test_custom_etf_stock_only_falls_back_to_tickflow(harness):
    provider = _FakeProvider(frames=[])
    _route(harness, provider)
    repo = _FakeRepo(harness.tmp_path)

    rows = index_sync.sync_and_persist_etf_daily(repo, _Caps(ok=True))

    assert rows == 0
    assert len(harness.tickflow_calls) >= 1


def test_index_late_request_error_does_not_publish_earlier_batches(harness):
    class BrokenSource:
        def iter_daily(self, *args, **kwargs):
            yield _index_df().head(1)
            raise kline_sync.ProviderRequestError("last batch failed")

    _route(harness, BrokenSource())
    repo = _FakeRepo(harness.tmp_path)
    with pytest.raises(kline_sync.ProviderRequestError, match="last batch"):
        index_sync.sync_and_persist_index_daily(repo, _Caps(ok=False))
    assert not repo.index_rows and not repo.index_enriched and not harness.tickflow_calls


@pytest.mark.parametrize("miss_entire_symbol", [False, True])
def test_custom_etf_retry_only_missing_symbol_dates(harness, miss_entire_symbol):
    from app.repository import DataStore, KlineRepository

    syms = ["510300.SH", "518880.SH"]
    days = [date(2026, 12, d) for d in (14, 15, 16, 17)]
    bars = pl.DataFrame({
        "date": days * 2, "symbol": [s for s in syms for _ in days],
        "open": 3., "close": 3., "high": 3., "low": 3., "volume": 1., "amount": 300.,
    })
    repo = KlineRepository(DataStore(harness.tmp_path))
    repo.save_etf_instruments(pl.DataFrame({"symbol": syms, "name": ["A", "B"]}))
    repo.append_etf_daily(bars.filter(pl.col("date") == days[0]))
    folder = harness.tmp_path / "kline_etf_daily"
    first = datetime(2026, 12, 14, tzinfo=CN_TZ)
    last = datetime(2026, 12, 17, tzinfo=CN_TZ)
    missing = pl.col("symbol") == syms[1]
    if not miss_entire_symbol:
        missing = missing & (pl.col("date") == days[1])
    _route(harness, _FakeProvider([bars.filter(~missing)]))
    coverage = {}
    index_sync.sync_and_persist_etf_daily(repo, _Caps(False), start_date=first, end_date=last,
                                          coverage=coverage, retry_gaps=True)
    assert coverage["status"] == "partial"
    assert coverage["missing"] == int(miss_entire_symbol)
    assert coverage["missing_symbol_days"] == (3 if miss_entire_symbol else 1)
    assert coverage["earliest_gap"] == str(days[1])
    calls = []

    class Recovered:
        def iter_daily(self, symbols, *, asset_type, start_time, end_time, **kwargs):
            calls.append((symbols, start_time.date(), end_time.date()))
            assert asset_type == "etf"
            if len(calls) == 1:
                yield bars.filter(pl.col("date") == days[-1])
            else:
                # 源忽略请求范围，历史中已有的价格不能被重试结果改写。
                yield bars.with_columns(pl.lit(4.).alias("high"))

    _route(harness, Recovered())
    # 同一结果字典再次同步，旧的缺口数量和日期应清空。
    index_sync.sync_and_persist_etf_daily(repo, _Caps(False), start_date=last, end_date=last,
                                          coverage=coverage, retry_gaps=True)
    assert calls[1] == ([syms[1]], days[1], days[2] if miss_entire_symbol else days[1])
    assert coverage["status"] == "full" and not coverage.get("missing_symbol_days")
    saved = pl.read_parquet(folder / "date=*" / "part.parquet", hive_partitioning=False)
    assert saved.height == 8
    changed = saved.filter(pl.col("high") == 4)
    assert set(changed["symbol"]) == {syms[1]}
    assert set(changed["date"]) == set(days[1:3] if miss_entire_symbol else days[1:2])
    repo.store.close()
