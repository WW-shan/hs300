"""盘中额外日期不掩盖历史缺口，除权合并后中断可恢复。全程使用本地合成行情。"""
from contextlib import closing
from datetime import date, timedelta
from types import SimpleNamespace

import polars as pl
import pytest

from app.data_providers import custom
from app.data_providers.capability_set import Cap, CapabilitySet
from app.enriched_generation import get_enriched_generation
from app.indicators import pipeline
from app.jobs import daily_pipeline
from app.repository import DataStore, KlineRepository
from app.services import data_integrity, integrity_check, kline_sync, preferences, trading_day
from app.strategy import paper

STOCK, OTHER = "600000.SH", "600001.SH"
DAYS = [date(2024, 6, i) for i in (3, 4, 5)]


def _part(root, day, table="kline_daily_enriched"):
    return root / table / f"date={day}" / "part.parquet"


def _prices(root):
    return pl.read_parquet(_part(root, DAYS[0])).sort("symbol")["close"].to_list()


def _event(symbol=STOCK, factor=2.0):
    return pl.DataFrame({"symbol": [symbol], "trade_date": [DAYS[-1]], "ex_factor": [factor]})


@pytest.fixture
def market(tmp_path, monkeypatch):
    monkeypatch.setattr(daily_pipeline.settings, "data_dir", tmp_path)
    monkeypatch.setattr(preferences, "load", lambda: {
        "pipeline_pull_a_share": False, "pipeline_pull_index": False, "pipeline_pull_etf": False,
        "pipeline_regime_enabled": False, "minute_sync_enabled": False,
    })
    monkeypatch.setattr(preferences, "get_adj_factor_provider", lambda: "fixture")
    monkeypatch.setattr(daily_pipeline.instrument_sync, "sync_instruments", lambda *_: 0)
    monkeypatch.setattr(daily_pipeline, "_resolve_universe", lambda *_: [STOCK, OTHER])
    monkeypatch.setattr(daily_pipeline, "_invalidate", lambda *_: None)
    monkeypatch.setattr(daily_pipeline, "_refresh_views", lambda *_: None)
    monkeypatch.setattr(trading_day, "trading_days_between", lambda *_: DAYS)
    monkeypatch.setattr(data_integrity, "scan_recent_integrity", lambda *_, **__: [])
    monkeypatch.setattr(integrity_check, "repair_known_data", lambda *_, **__: None)
    monkeypatch.setattr(paper, "list_account_ids", lambda *_: [])
    monkeypatch.setattr(pipeline, "_custom_signal_exprs", {})
    monkeypatch.setattr(pipeline, "cn_today", lambda: date(2024, 6, 6))
    instruments = tmp_path / "instruments/instruments.parquet"
    instruments.parent.mkdir()
    pl.DataFrame({"symbol": [STOCK, OTHER], "float_shares": [500_000.0] * 2}).write_parquet(instruments)
    for day in DAYS:
        target = _part(tmp_path, day, "kline_daily")
        target.parent.mkdir(parents=True)
        pl.DataFrame({"symbol": [STOCK, OTHER]}).with_columns(
            pl.lit(day).alias("date"),
            *[pl.lit(20.0).alias(c) for c in ("open", "high", "low", "close")],
            pl.lit(100.0).alias("volume"), pl.lit(200_000.0).alias("amount"),
        ).write_parquet(target)
    pipeline.run_pipeline(data_dir=tmp_path)
    state = SimpleNamespace(
        factors=pl.DataFrame(), caps=CapabilitySet(set()),
        repo=SimpleNamespace(store=SimpleNamespace(data_dir=tmp_path), refresh_view=lambda *_: True,
                             earliest_daily_date=lambda: DAYS[0], latest_daily_date=lambda: DAYS[-1]),
    )
    provider = SimpleNamespace(get_adj_factors=lambda *a, **kw: state.factors)
    monkeypatch.setattr(custom, "provider_has_dataset", lambda name, ds: ds == "adj_factor")
    monkeypatch.setattr(custom, "get_provider", lambda _: provider)
    return state


def _create_live_gap(tmp_path, gap):
    missing = _part(tmp_path, gap)
    live = _part(tmp_path, date(2024, 6, 6))
    live.parent.mkdir(parents=True)
    pl.read_parquet(missing).head(1).with_columns(date=pl.lit(date(2024, 6, 6))).write_parquet(live)
    missing.unlink()
    missing.parent.rmdir()
    return missing, live


@pytest.mark.parametrize("gap", DAYS)
def test_live_only_date_does_not_hide_daily_gap(tmp_path, market, gap):
    missing, live = _create_live_gap(tmp_path, gap)
    original_live = live.read_bytes()
    result = daily_pipeline.run_now(market.repo, market.caps)
    assert result["enriched_days"] > 0
    assert pl.read_parquet(missing)["symbol"].to_list() == [STOCK, OTHER]
    assert live.read_bytes() == original_live
    assert daily_pipeline.run_now(market.repo, market.caps)["enriched_days"] == 0


@pytest.mark.parametrize("gap", [DAYS[1], DAYS[-1]])
def test_duckdb_shows_recovered_prices_and_preserves_live_only_date(tmp_path, market, gap):
    _, live = _create_live_gap(tmp_path, gap)
    old = live.read_bytes()
    with closing(DataStore(tmp_path)) as store:
        repo = KlineRepository(store)
        kline_sync._merge_adj_factor_store(tmp_path / "adj_factor/all.parquet", _event())
        assert daily_pipeline.run_now(repo, market.caps)["adj_factor_symbols"] == 1
        assert repo.execute_one("SELECT ex_factor FROM adj_factor WHERE symbol = ?", [STOCK]) == (2.0,)
        assert repo.execute_all(
            "SELECT close FROM kline_enriched WHERE symbol = ? ORDER BY date", [STOCK],
        ) == [(10.0,), (10.0,), (20.0,), (20.0,)]
        assert live.read_bytes() == old
        assert daily_pipeline.run_now(repo, market.caps)["enriched_days"] == 0


@pytest.mark.parametrize("initial,retry", [
    (daily_pipeline.run_now, daily_pipeline.run_now),
    (daily_pipeline.run_adj_factor_sync, daily_pipeline.run_adj_factor_sync),
    (daily_pipeline.run_adj_factor_sync, daily_pipeline.run_now),
])
def test_retry_after_factor_publication_restores_adjusted_history(tmp_path, market, initial, retry):
    market.factors = _event()

    def cancel(stage, pct, message, **kwargs):
        if stage == "sync_adj" and pct >= 60:
            raise RuntimeError("cancelled after merge")

    with pytest.raises(RuntimeError, match="cancelled after merge"):
        initial(market.repo, market.caps, on_progress=cancel)
    assert pl.read_parquet(tmp_path / "adj_factor/all.parquet")["ex_factor"].item() == 2.0
    assert _prices(tmp_path) == [20.0, 20.0]
    result = retry(market.repo, market.caps)
    assert _prices(tmp_path) == [10.0, 20.0]
    assert result["adj_factor_symbols"] == 1
    assert retry(market.repo, market.caps)["enriched_days"] == 0


@pytest.mark.parametrize("retry", [daily_pipeline.run_now, daily_pipeline.run_adj_factor_sync])
def test_empty_retry_after_compute_failure_preserves_details_and_refreshes(tmp_path, market, monkeypatch, retry):
    market.factors = _event()
    path = tmp_path / "adj_factor/all.parquet"
    with monkeypatch.context() as fail:
        def interrupt(**kwargs):
            raise RuntimeError("compute interrupted")

        fail.setattr(daily_pipeline, "run_pipeline", interrupt)
        with pytest.raises(RuntimeError, match="compute interrupted"):
            daily_pipeline.run_now(market.repo, market.caps)
    detail = market.factors.with_columns(dividend=pl.lit(0.25))
    assert kline_sync._merge_adj_factor_store(path, detail, metadata={"coverage": "unchanged"}) == (0, [])
    market.factors = pl.DataFrame()
    views = []
    monkeypatch.setattr(daily_pipeline, "_refresh_single_view", lambda _, v: views.append(v))
    result = retry(market.repo, market.caps)
    assert result["adj_factor_symbols"] == 1
    assert _prices(tmp_path) == [10.0, 20.0]
    assert views.index("adj_factor") < views.index("kline_enriched")
    assert pl.read_parquet(path)["dividend"].item() == 0.25
    assert pl.read_parquet_metadata(path)["coverage"] == "unchanged"
    assert daily_pipeline.run_now(market.repo, market.caps)["enriched_days"] == 0


def test_failed_enriched_refresh_keeps_batch_and_combines_next_change(tmp_path, market, monkeypatch):
    market.factors = _event()
    with monkeypatch.context() as fail:
        def interrupt(_, name):
            if name == "kline_enriched":
                raise RuntimeError("refresh interrupted")

        fail.setattr(daily_pipeline, "_refresh_single_view", interrupt)
        with pytest.raises(RuntimeError, match="refresh interrupted"):
            daily_pipeline.run_adj_factor_sync(market.repo, market.caps)
    market.factors = _event(OTHER, 4.0)
    assert daily_pipeline.run_now(market.repo, market.caps)["adj_factor_symbols"] == 2
    assert _prices(tmp_path) == [10.0, 5.0]
    assert daily_pipeline.run_now(market.repo, market.caps)["enriched_days"] == 0


@pytest.mark.parametrize("raw", [None, "{", "null", '"600000.SH"', "{}", "[]", '["600000.SH", null]', '[" "]'])
def test_invalid_pending_metadata_recovers_all_factor_symbols(tmp_path, raw):
    path = tmp_path / "adj_factor/all.parquet"
    path.parent.mkdir()
    metadata = {"stock_adjustment_batch": "pending"}
    if raw is not None:
        metadata["stock_adjustment_symbols"] = raw
    pl.concat([_event(OTHER, 4.0), _event(), _event()]).write_parquet(path, metadata=metadata)
    assert kline_sync.pending_stock_adjustments(tmp_path) == ("pending", [STOCK, OTHER])


@pytest.mark.parametrize("merge_new", [False, True])
def test_damaged_pending_batch_rebuilds_prices_once_even_after_new_merge(tmp_path, market, merge_new):
    path = tmp_path / "adj_factor/all.parquet"
    path.parent.mkdir()
    _event().write_parquet(path, metadata={"stock_adjustment_batch": "pending"})
    if merge_new:
        market.factors = _event(OTHER, 4.0)
    result = daily_pipeline.run_now(market.repo, market.caps)
    assert result["adj_factor_symbols"] == (2 if merge_new else 1)
    assert _prices(tmp_path) == [10.0, 5.0 if merge_new else 20.0]
    assert kline_sync.pending_stock_adjustments(tmp_path) == ("", [])
    assert daily_pipeline.run_now(market.repo, market.caps)["enriched_days"] == 0


def test_invalid_pending_metadata_cannot_mask_missing_factor_symbol_column(tmp_path):
    path = tmp_path / "adj_factor/all.parquet"
    path.parent.mkdir()
    _event().drop("symbol").write_parquet(path, metadata={"stock_adjustment_batch": "pending"})
    with pytest.raises(pl.exceptions.ColumnNotFoundError, match="symbol"):
        kline_sync.pending_stock_adjustments(tmp_path)


@pytest.mark.parametrize("entry", [daily_pipeline.run_now, daily_pipeline.run_adj_factor_sync])
@pytest.mark.parametrize("failed_view", ["adj_factor", "kline_enriched"])
def test_failed_duckdb_refresh_cannot_confirm_adjustment_batch(tmp_path, market, entry, failed_view):
    market.factors = _event()
    market.repo.refresh_view = lambda name, path: name != failed_view
    with pytest.raises(RuntimeError, match=failed_view):
        entry(market.repo, market.caps)
    market.repo.refresh_view = lambda *_: True
    market.factors = pl.DataFrame()
    assert daily_pipeline.run_now(market.repo, market.caps)["adj_factor_symbols"] == 1
    assert _prices(tmp_path) == [10.0, 20.0]
    assert daily_pipeline.run_now(market.repo, market.caps)["enriched_days"] == 0


def test_zero_live_quote_rows_is_reported_as_daily_sync_failure(market, monkeypatch):
    market.caps.grant(Cap.QUOTE_POOL)
    monkeypatch.setattr(daily_pipeline, "cn_today", lambda: DAYS[-1] + timedelta(days=1))
    market.repo.latest_daily_date = lambda: DAYS[-1] + timedelta(days=1)
    market.repo.symbols_lagging = lambda *_args, **_kwargs: []
    monkeypatch.setattr(daily_pipeline._prefs, "get_pipeline_pull_a_share", lambda: True)
    monkeypatch.setattr(daily_pipeline._prefs, "get_daily_data_provider", lambda: "tickflow")
    monkeypatch.setattr(kline_sync, "sync_daily_by_quotes", lambda *_args, **_kwargs: 0)

    events = []
    with pytest.raises(daily_pipeline.PipelineStageError, match="实时日K同步未写入任何标的"):
        daily_pipeline.run_now(market.repo, market.caps, on_progress=lambda *args, **kw: events.append(args))
    daily_messages = [msg for stage, _, msg in events if stage == "sync_daily"]
    assert "失败" in daily_messages[-1]
    assert not any("日K 完成" in msg for msg in daily_messages)
    assert events[-1][:2] == ("done", 100) and "失败" in events[-1][2]


def test_repair_post_scan_exception_is_reported_as_stage_failure(market, monkeypatch):
    monkeypatch.setattr(
        kline_sync, "sync_and_persist_daily_batch", lambda *args, **kwargs: 1,
    )
    monkeypatch.setattr(
        data_integrity, "scan_recent_integrity",
        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("scan unavailable")),
    )

    events = []
    with pytest.raises(daily_pipeline.PipelineStageError, match=r"修复后完整性复验失败.*scan unavailable"):
        daily_pipeline.run_now(market.repo, market.caps, override_start_date=DAYS[-1],
                               on_progress=lambda *args, **kw: events.append(args))
    assert events[-1][:2] == ("done", 100) and "失败" in events[-1][2]


def test_concurrent_stock_update_is_not_acknowledged_by_previous_rebuild(tmp_path, market, monkeypatch):
    market.factors = _event()
    path = tmp_path / "adj_factor/all.parquet"
    with monkeypatch.context() as side:
        def publish(_, name):
            if name == "kline_enriched":
                kline_sync._merge_adj_factor_store(path, _event(factor=4.0))

        side.setattr(daily_pipeline, "_refresh_single_view", publish)
        daily_pipeline.run_now(market.repo, market.caps)
    assert _prices(tmp_path) == [10.0, 20.0]
    market.factors = pl.DataFrame()
    assert daily_pipeline.run_now(market.repo, market.caps)["adj_factor_symbols"] == 1
    assert _prices(tmp_path) == [5.0, 20.0]


def test_legacy_factor_store_reconciles_only_requested_stocks_on_explicit_sync(tmp_path, market, monkeypatch):
    path = tmp_path / "adj_factor/all.parquet"
    path.parent.mkdir()
    pl.concat([_event(), _event(OTHER, 4.0)]).write_parquet(path)
    monkeypatch.setattr(daily_pipeline, "_resolve_universe", lambda *_: [STOCK])
    market.factors = _event()
    assert daily_pipeline.run_now(market.repo, market.caps)["enriched_days"] == 0
    assert _prices(tmp_path) == [20.0, 20.0]
    assert daily_pipeline.run_adj_factor_sync(market.repo, market.caps)["adj_factor_symbols"] == 1
    assert _prices(tmp_path) == [10.0, 20.0]
    assert daily_pipeline.run_adj_factor_sync(market.repo, market.caps)["enriched_days"] == 0


def test_completion_marker_failure_keeps_published_factor_and_retries(tmp_path, market, monkeypatch):
    path = tmp_path / "adj_factor/all.parquet"
    kline_sync._merge_adj_factor_store(path, _event())
    before = path.read_bytes()

    def deny(*args):
        raise OSError("marker not writable")

    with monkeypatch.context() as fail:
        fail.setattr(kline_sync, "atomic_write_text", deny)
        with pytest.raises(OSError, match="marker not writable"):
            daily_pipeline.run_now(market.repo, market.caps)
    assert path.read_bytes() == before
    assert _prices(tmp_path) == [10.0, 20.0]
    assert daily_pipeline.run_now(market.repo, market.caps)["adj_factor_symbols"] == 1
    assert daily_pipeline.run_now(market.repo, market.caps)["enriched_days"] == 0


def test_factor_publication_failure_does_not_publish_new_pending_symbols(tmp_path, market, monkeypatch):
    path = tmp_path / "adj_factor/all.parquet"
    kline_sync._merge_adj_factor_store(path, _event())
    before = path.read_bytes()

    def deny(*args):
        raise OSError("replace interrupted")

    with monkeypatch.context() as fail:
        fail.setattr(kline_sync, "replace_with_retry", deny)
        with pytest.raises(OSError, match="replace interrupted"):
            kline_sync._merge_adj_factor_store(path, _event(OTHER, 4.0))
    assert path.read_bytes() == before
    assert daily_pipeline.run_now(market.repo, market.caps)["adj_factor_symbols"] == 1
    assert _prices(tmp_path) == [10.0, 20.0]


def test_single_stock_bootstrap_retains_coverage_and_only_rebuilds_that_stock(tmp_path, market, monkeypatch):
    path = tmp_path / "adj_factor/all.parquet"
    kline_sync._merge_adj_factor_store(path, _event(), metadata={"coverage": "original"})
    daily_pipeline.run_now(market.repo, market.caps)
    kline_sync._merge_adj_factor_store(path, _event(OTHER, 4.0), missing_only=True)
    assert pl.read_parquet_metadata(path)["coverage"] == "original"
    monkeypatch.setattr(preferences, "get_adj_factor_provider", lambda: "tickflow")
    calls = []

    def record(**kwargs):
        calls.append(kwargs.get("symbols"))
        return pipeline.run_pipeline(**kwargs)

    monkeypatch.setattr(daily_pipeline, "run_pipeline", record)
    assert daily_pipeline.run_now(market.repo, market.caps)["adj_factor_symbols"] == 1
    assert calls == [[OTHER]]
    assert _prices(tmp_path) == [10.0, 5.0]
    assert daily_pipeline.run_now(market.repo, market.caps)["enriched_days"] == 0


@pytest.mark.parametrize("empty_dirs", [False, True])
def test_no_enriched_yet_keeps_batch_for_first_daily_build(tmp_path, market, empty_dirs):
    market.factors = _event()
    for day in DAYS:
        part = _part(tmp_path, day)
        part.unlink()
        if not empty_dirs:
            part.parent.rmdir()
    assert daily_pipeline.run_adj_factor_sync(market.repo, market.caps)["enriched_days"] == 0
    market.factors = pl.DataFrame()
    assert daily_pipeline.run_now(market.repo, market.caps)["adj_factor_symbols"] == 1
    assert _prices(tmp_path) == [10.0, 20.0]
    assert daily_pipeline.run_now(market.repo, market.caps)["enriched_days"] == 0


def test_empty_daily_folder_does_not_trigger_backward_rebuild(tmp_path, market):
    _part(tmp_path, date(2024, 5, 31), "kline_daily").parent.mkdir()
    assert daily_pipeline.run_now(market.repo, market.caps)["enriched_days"] == 0


def test_empty_partitions_do_not_hide_stale_history(tmp_path, market):
    stale = _part(tmp_path, DAYS[-1])
    pl.read_parquet(stale).with_columns(raw_close=pl.lit(25.0)).write_parquet(stale)
    for day in range(6, 11):
        for table in ("kline_daily", "kline_daily_enriched"):
            _part(tmp_path, date(2024, 6, day), table).parent.mkdir()
    assert daily_pipeline.run_now(market.repo, market.caps)["enriched_days"] > 0
    assert pl.read_parquet(stale)["raw_close"].to_list() == [20.0, 20.0]


def test_unpublished_partition_is_not_pruned(tmp_path, market):
    target = _part(tmp_path, DAYS[-1])
    staging = target.with_suffix(".parquet.tmp")
    target.rename(staging)
    assert daily_pipeline.run_now(market.repo, market.caps)["enriched_days"] > 0
    assert staging.exists()
    assert target.is_file()


def test_incomplete_index_snapshot_is_reported_while_local_daily_sync_continues(market, monkeypatch):
    monkeypatch.setattr(preferences, "get_pipeline_pull_index", lambda: True)
    monkeypatch.setattr(kline_sync, "daily_batch_available", lambda *_: True)
    monkeypatch.setattr(daily_pipeline.index_sync, "sync_index_instruments", lambda *a, **kw: 0)
    monkeypatch.setattr(daily_pipeline.index_sync, "sync_and_persist_index_daily", lambda *a, **kw: 5)
    messages = []
    daily_pipeline.run_now(market.repo, market.caps, on_progress=lambda s, p, msg, **kw: messages.append(msg))
    assert "指数日K完成,5 行" in messages
    assert any("沿用本地指数列表" in msg for msg in messages)


def test_pipeline_reports_index_gaps_without_assuming_a_custom_source(market, monkeypatch):
    monkeypatch.setattr(preferences, "get_pipeline_pull_index", lambda: True)
    monkeypatch.setattr(kline_sync, "daily_batch_available", lambda *_: True)
    monkeypatch.setattr(daily_pipeline.index_sync, "sync_index_instruments", lambda *a, **kw: 2)

    def sync(*args, coverage, retry_gaps, **kwargs):
        assert retry_gaps
        coverage.update(requested=2, received=1, missing=1, missing_examples=["000300.SH"],
                        status="partial", missing_symbol_days=1, earliest_gap="2024-06-05")
        return 1

    monkeypatch.setattr(daily_pipeline.index_sync, "sync_and_persist_index_daily", sync)
    messages = []
    result = daily_pipeline.run_now(market.repo, market.caps, on_progress=lambda s, p, msg, **kw: messages.append(msg))
    assert result["index_custom_coverage"]["missing_symbol_days"] == 1
    assert any("2024-06-05" in msg for msg in messages)
    assert any("未返回 1 只" in msg for msg in messages)
    assert all("自定义" not in msg for msg in messages if "指数" in msg)


def test_index_and_etf_sync_start_at_last_published_partition(tmp_path, market, monkeypatch):
    for table in ("kline_index_enriched", "kline_etf_enriched"):
        target = _part(tmp_path, DAYS[0], table)
        target.parent.mkdir(parents=True)
        pl.DataFrame({"close": [20.0]}).write_parquet(target)
        _part(tmp_path, DAYS[-1], table).parent.mkdir()
    monkeypatch.setattr(preferences, "get_pipeline_pull_index", lambda: True)
    monkeypatch.setattr(preferences, "get_pipeline_pull_etf", lambda: True)
    monkeypatch.setattr(kline_sync, "daily_batch_available", lambda *_: True)
    index_sync = daily_pipeline.index_sync
    monkeypatch.setattr(index_sync, "sync_index_instruments", lambda *a, **kw: 1)
    monkeypatch.setattr(index_sync, "sync_etf_instruments", lambda *_: 1)
    monkeypatch.setattr(index_sync, "sync_etf_adj_factor", lambda *a, **kw: (0, []))
    market.repo.get_etf_instruments = lambda: pl.DataFrame({"symbol": ["510300.SH"]})
    starts = []

    def record(*args, start_date, **kwargs):
        starts.append(start_date.date())
        return 0

    monkeypatch.setattr(index_sync, "sync_and_persist_index_daily", record)
    monkeypatch.setattr(index_sync, "sync_and_persist_etf_daily", record)
    daily_pipeline.run_now(market.repo, market.caps)
    assert starts == [DAYS[0], DAYS[0]]


def _add_live_partition(root):
    live_date = date(2024, 6, 6)
    live = _part(root, live_date)
    live.parent.mkdir(parents=True)
    pl.read_parquet(_part(root, DAYS[0])).head(1).with_columns(date=pl.lit(live_date)).write_parquet(live)
    return live


def _fragment(root, day, *, partial=False):
    path = _part(root, day)
    frame = pl.read_parquet(path)
    path.unlink()
    frame.head(1).write_parquet(path.parent / "first.parquet")
    if not partial:
        frame.tail(1).with_columns(raw_close=pl.lit(25.0)).write_parquet(path.parent / "second.parquet")


def _published(root):
    return {p: p.read_bytes() for p in (root / "kline_daily_enriched").glob("date=*/*.parquet")}


@pytest.mark.parametrize("damage", ["duplicate", "nan", "infinite", "missing_close", "negative_amount", "null_symbol"])
@pytest.mark.parametrize("mode", ["full", "repair", "append"])
def test_invalid_daily_input_cannot_replace_published_history(tmp_path, market, damage, mode):
    day = date(2024, 6, 6) if mode == "append" else DAYS[-1]
    raw = _part(tmp_path, day, "kline_daily")
    raw.parent.mkdir(parents=True, exist_ok=True)
    frame = pl.read_parquet(_part(tmp_path, DAYS[-1], "kline_daily")).with_columns(date=pl.lit(day))
    if damage == "duplicate":
        frame = pl.concat([frame, frame.head(1)])
    elif damage == "missing_close":
        frame = frame.drop("close")
    else:
        field, value = {
            "nan": ("close", float("nan")), "infinite": ("volume", float("inf")),
            "negative_amount": ("amount", -1.), "null_symbol": ("symbol", None),
        }[damage]
        frame = frame.with_columns(
            pl.when(pl.col("symbol") == STOCK).then(pl.lit(value)).otherwise(pl.col(field)).alias(field)
        )
    frame.write_parquet(raw)
    before = _published(tmp_path)
    generation = get_enriched_generation(tmp_path, "stock")
    original = raw.read_bytes()
    with pytest.raises(RuntimeError, match="原始日K"):
        pipeline.run_pipeline(tmp_path, new_dates_only=mode != "full", rebuild_from=day if mode == "repair" else None)
    assert _published(tmp_path) == before
    assert get_enriched_generation(tmp_path, "stock") == generation
    assert raw.read_bytes() == original


@pytest.mark.parametrize("incremental", [False, True])
def test_invalid_later_symbol_batch_blocks_first_publication(tmp_path, market, monkeypatch, incremental):
    monkeypatch.setattr(pipeline, "_adaptive_sym_batch", lambda *_: 1)
    raw = _part(tmp_path, DAYS[-1], "kline_daily")
    pl.read_parquet(raw).with_columns(
        amount=pl.when(pl.col("symbol") == STOCK).then(250_000.).otherwise(float("inf")),
    ).write_parquet(raw)
    before = _published(tmp_path)
    generation = get_enriched_generation(tmp_path, "stock")
    with pytest.raises(RuntimeError, match="原始日K"):
        pipeline.run_pipeline(tmp_path, symbols=[STOCK, OTHER], new_dates_only=incremental)
    assert _published(tmp_path) == before
    assert get_enriched_generation(tmp_path, "stock") == generation


@pytest.mark.parametrize("manual", [False, True])
def test_already_scheduled_repair_does_not_shorten_close_check(tmp_path, market, monkeypatch, manual):
    # 最后一天已计划重算，仍要核对它之前最近五个完整交易日的收盘价。
    for day in (date(2024, 5, 29), date(2024, 5, 30), date(2024, 5, 31)):
        for table in ("kline_daily", "kline_daily_enriched"):
            path = _part(tmp_path, day, table)
            path.parent.mkdir()
            pl.read_parquet(_part(tmp_path, DAYS[0], table)).with_columns(date=pl.lit(day)).write_parquet(path)
    stale = _part(tmp_path, date(2024, 5, 29))
    pl.read_parquet(stale).with_columns(raw_close=pl.lit(25.0)).write_parquet(stale)
    if manual:
        monkeypatch.setattr(kline_sync, "sync_and_persist_daily_batch", lambda *a, **kw: 0)
    else:
        _fragment(tmp_path, DAYS[-1], partial=True)
    daily_pipeline.run_now(market.repo, market.caps, override_start_date=DAYS[-1] if manual else None)
    assert pl.read_parquet(stale)["raw_close"].to_list() == [20.0, 20.0]
    assert pl.read_parquet(_part(tmp_path, DAYS[-1]))["symbol"].to_list() == [STOCK, OTHER]


@pytest.mark.parametrize("field,value", [
    ("volume", 75.0), ("amount", 150_000.0), ("raw_high", 20.001), ("raw_low", 19.9),
    ("open", 19.9), ("quote_ts", 1_717_516_800_000), ("raw_close", None),
])
def test_same_close_batch_replaces_stale_intraday_fields_once(tmp_path, market, field, value):
    day = DAYS[-1]
    raw_path = _part(tmp_path, day, "kline_daily")
    path = _part(tmp_path, day)
    if field == "quote_ts":
        pl.read_parquet(raw_path).with_columns(pl.lit(None, dtype=pl.Int64).alias("quote_ts")).write_parquet(raw_path)
        pl.read_parquet(path).with_columns(pl.lit(None, dtype=pl.Int64).alias("quote_ts")).write_parquet(path)
    batch = raw_path.read_bytes()
    expected = pl.read_parquet(path).sort("symbol")
    expected.with_columns(
        pl.when(pl.col("symbol") == STOCK).then(pl.lit(value)).otherwise(pl.col(field)).alias(field)
    ).write_parquet(path)

    assert daily_pipeline.run_now(market.repo, market.caps)["enriched_days"] > 0
    assert pl.read_parquet(path).sort("symbol").equals(expected)
    assert raw_path.read_bytes() == batch
    assert daily_pipeline.run_now(market.repo, market.caps)["enriched_days"] == 0


@pytest.mark.parametrize("missing", ["raw", "enriched"])
def test_legacy_quote_stamp_mismatch_is_repaired_once(tmp_path, market, missing):
    day = DAYS[-1]
    raw_path = _part(tmp_path, day, "kline_daily")
    path = _part(tmp_path, day)
    timestamp = 1_717_516_800_000
    for side, part in [("raw", raw_path), ("enriched", path)]:
        frame = pl.read_parquet(part).drop("quote_ts", strict=False)
        if side != missing:
            frame = frame.with_columns(quote_ts=pl.lit(timestamp, dtype=pl.Int64))
        frame.write_parquet(part)
    batch = raw_path.read_bytes()

    assert daily_pipeline.run_now(market.repo, market.caps)["enriched_days"] > 0
    expected = None if missing == "raw" else timestamp
    assert pl.read_parquet(path)["quote_ts"].to_list() == [expected, expected]
    assert daily_pipeline.run_now(market.repo, market.caps)["enriched_days"] == 0
    assert raw_path.read_bytes() == batch


def test_repeated_enriched_symbol_is_repaired_once(tmp_path, market):
    raw_path = _part(tmp_path, DAYS[-1], "kline_daily")
    batch = raw_path.read_bytes()
    path = _part(tmp_path, DAYS[-1])
    expected = pl.read_parquet(path).sort("symbol")
    pl.concat([expected, expected.head(1)]).write_parquet(path)

    assert daily_pipeline.run_now(market.repo, market.caps)["enriched_days"] > 0
    assert pl.read_parquet(path).sort("symbol").equals(expected)
    assert daily_pipeline.run_now(market.repo, market.caps)["enriched_days"] == 0
    assert raw_path.read_bytes() == batch


@pytest.mark.parametrize("bad_date", [DAYS[1], None])
@pytest.mark.parametrize("sharded", [False, True])
def test_misdated_enriched_rows_rebuilt_even_outside_recent_price_window(tmp_path, market, bad_date, sharded):
    for day in (date(2024, 6, 6), date(2024, 6, 7), date(2024, 6, 11)):
        for table in ("kline_daily", "kline_daily_enriched"):
            path = _part(tmp_path, day, table)
            path.parent.mkdir()
            pl.read_parquet(_part(tmp_path, DAYS[-1], table)).with_columns(date=pl.lit(day)).write_parquet(path)
    target = _part(tmp_path, DAYS[0])
    expected = pl.read_parquet(target).sort("symbol")
    wrong = expected.head(1).with_columns(date=pl.lit(bad_date, dtype=pl.Date))
    if sharded:
        expected.tail(1).write_parquet(target)
        wrong.write_parquet(target.with_name("part-1.parquet"))
    else:
        pl.concat([wrong, expected.tail(1)]).write_parquet(target)
    before = _part(tmp_path, DAYS[0], "kline_daily").read_bytes()

    assert daily_pipeline.run_now(market.repo, market.caps)["enriched_days"] > 0
    assert pl.read_parquet(target).sort("symbol").equals(expected)
    assert daily_pipeline.run_now(market.repo, market.caps)["enriched_days"] == 0
    assert _part(tmp_path, DAYS[0], "kline_daily").read_bytes() == before


def test_misdated_raw_row_cannot_pass_coverage_of_published_history(tmp_path, market):
    raw = _part(tmp_path, DAYS[0], "kline_daily")
    pl.read_parquet(raw).with_columns(date=pl.lit(date(2024, 5, 31))).write_parquet(raw)
    before = _published(tmp_path)
    with pytest.raises(RuntimeError, match="分区日期"):
        daily_pipeline.run_now(market.repo, market.caps)
    assert _published(tmp_path) == before


@pytest.mark.parametrize("raw_close,stale", [(20.0, False), (25.0, True)])
def test_legacy_enriched_without_close_still_checks_raw_prices(tmp_path, market, raw_close, stale):
    day = DAYS[-1]
    path = _part(tmp_path, day)
    pl.read_parquet(path).drop("close").with_columns(raw_close=pl.lit(raw_close)).write_parquet(path)
    assert daily_pipeline._find_stale_price_partitions(
        tmp_path / "kline_daily", tmp_path / "kline_daily_enriched", {str(day)},
    ) == ([str(day)] if stale else [])


def test_adjusted_open_compared_in_raw_units(tmp_path, market):
    market.factors = _event()
    daily_pipeline.run_now(market.repo, market.caps)
    assert daily_pipeline.run_now(market.repo, market.caps)["enriched_days"] == 0
    path = _part(tmp_path, DAYS[0])
    expected = pl.read_parquet(path).sort("symbol")
    assert expected["open"].to_list() == [10.0, 20.0]
    expected.with_columns(
        pl.when(pl.col("symbol") == STOCK).then(9.9).otherwise(pl.col("open")).alias("open")
    ).write_parquet(path)
    assert daily_pipeline.run_now(market.repo, market.caps)["enriched_days"] > 0
    assert pl.read_parquet(path).sort("symbol").equals(expected)
    assert daily_pipeline.run_now(market.repo, market.caps)["enriched_days"] == 0


@pytest.mark.parametrize("trigger,stage", [
    ("manual", "sync_adj"), ("snapshot", "sync_adj"),
    ("manual", "compute_enriched"), ("snapshot", "compute_enriched"),
    ("missing_symbol", "compute_enriched"), ("stale_close", "compute_enriched"),
])
def test_repair_cancellation_preserves_published_history(tmp_path, market, monkeypatch, trigger, stage):
    _add_live_partition(tmp_path)
    monkeypatch.setattr(kline_sync, "sync_and_persist_daily_batch", lambda *a, **kw: 0)
    if trigger == "snapshot":
        monkeypatch.setattr(preferences, "get_pipeline_pull_a_share", lambda: True)
        issue = data_integrity.IntegrityIssue(DAYS[1], "kline_daily", "snapshot")
        monkeypatch.setattr(data_integrity, "scan_recent_integrity", lambda *a, **kw: [issue])
        market.repo.symbols_lagging = lambda *a, **kw: []
    if trigger in {"missing_symbol", "stale_close"}:
        _fragment(tmp_path, DAYS[1], partial=trigger == "missing_symbol")
    before = _published(tmp_path)

    def cancel(current, pct, message, **kwargs):
        if current == stage:
            raise RuntimeError("cancelled repair")

    with pytest.raises(RuntimeError, match="cancelled repair"):
        daily_pipeline.run_now(
            market.repo, market.caps, on_progress=cancel,
            override_start_date=DAYS[1] if trigger == "manual" else None,
        )
    assert _published(tmp_path) == before


def test_repair_computation_failure_preserves_old_shards(tmp_path, market, monkeypatch):
    _add_live_partition(tmp_path)
    _fragment(tmp_path, DAYS[1])
    before = _published(tmp_path)

    def fail(*args, **kwargs):
        raise ValueError("bad input")

    monkeypatch.setattr(pipeline, "compute_enriched", fail)
    with pytest.raises(ValueError, match="bad input"):
        daily_pipeline.run_now(market.repo, market.caps)
    assert _published(tmp_path) == before


@pytest.mark.parametrize("day", [DAYS[1], DAYS[-1]])
def test_repair_rejects_missing_day_before_replacing_history(tmp_path, market, monkeypatch, day):
    _add_live_partition(tmp_path)
    _fragment(tmp_path, day)
    before = _published(tmp_path)
    generation = get_enriched_generation(tmp_path, "stock")
    # 异常日 K 被停牌过滤整日剔除，覆盖校验应在发布前拦截。
    raw = _part(tmp_path, day, "kline_daily")
    pl.read_parquet(raw).with_columns(volume=pl.lit(0.0), amount=pl.lit(0.0)).write_parquet(raw)
    monkeypatch.setattr(kline_sync, "sync_and_persist_daily_batch", lambda *a, **kw: 0)
    with pytest.raises(RuntimeError, match="缺少日K分区"):
        daily_pipeline.run_now(market.repo, market.caps, override_start_date=day)
    assert _published(tmp_path) == before
    assert get_enriched_generation(tmp_path, "stock") == generation


def test_manual_repair_without_matching_daily_leaves_live_date_untouched(tmp_path, market, monkeypatch):
    _add_live_partition(tmp_path)
    before = _published(tmp_path)
    monkeypatch.setattr(kline_sync, "sync_and_persist_daily_batch", lambda *a, **kw: 0)
    result = daily_pipeline.run_now(market.repo, market.caps, override_start_date=date(2024, 6, 6))
    assert result["enriched_days"] == 0
    assert _published(tmp_path) == before


def test_manual_repair_uses_first_available_day_and_keeps_live_date(tmp_path, market, monkeypatch):
    live = _add_live_partition(tmp_path)
    live_before = live.read_bytes()
    monkeypatch.setattr(kline_sync, "sync_and_persist_daily_batch", lambda *a, **kw: 0)
    calls = []

    def record(**kwargs):
        calls.append(kwargs)
        return pipeline.run_pipeline(**kwargs)

    monkeypatch.setattr(daily_pipeline, "run_pipeline", record)
    result = daily_pipeline.run_now(market.repo, market.caps, override_start_date=date(2024, 6, 2))
    assert result["enriched_days"] > 0
    assert calls[0]["new_dates_only"] is True
    assert calls[0]["rebuild_from"] == DAYS[0]
    assert live.read_bytes() == live_before
    assert daily_pipeline.run_now(market.repo, market.caps)["enriched_days"] == 0


@pytest.mark.parametrize("gap,stale", [(DAYS[1], DAYS[-1]), (DAYS[-1], DAYS[1])])
def test_repair_with_gap_and_factor_change_replaces_stale_shards(tmp_path, market, monkeypatch, gap, stale):
    missing, live = _create_live_gap(tmp_path, gap)
    live_before = live.read_bytes()
    _fragment(tmp_path, stale)
    market.factors = _event()
    calls = []

    def record(**kwargs):
        calls.append(kwargs)
        return pipeline.run_pipeline(**kwargs)

    monkeypatch.setattr(daily_pipeline, "run_pipeline", record)
    result = daily_pipeline.run_now(market.repo, market.caps)
    assert result["adj_factor_symbols"] == 1
    assert calls[0]["new_dates_only"] is True
    assert calls[0]["rebuild_from"] == stale
    assert calls[0]["symbols"] == [STOCK]
    assert _prices(tmp_path) == [10.0, 20.0]
    prices = [10.0, 20.0] if gap == DAYS[1] else [20.0, 20.0]
    assert pl.read_parquet(missing).sort("symbol")["close"].to_list() == prices
    repaired = pl.read_parquet(str(_part(tmp_path, stale).parent / "*.parquet")).sort("symbol")
    assert repaired.select("symbol", "raw_close").rows() == [(STOCK, 20.0), (OTHER, 20.0)]
    assert live.read_bytes() == live_before
    assert daily_pipeline.run_now(market.repo, market.caps)["enriched_days"] == 0
