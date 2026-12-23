from datetime import date, timedelta

import polars as pl
import pytest
from polars.testing import assert_frame_equal

from app.enriched_generation import get_enriched_generation
from app.indicators import pipeline
from app.services import preferences


@pytest.mark.parametrize("case", ["corporate_action", "old_append", "gap"])
def test_incremental_limit_streaks_match_full_rebuild(tmp_path, monkeypatch, case):
    monkeypatch.setattr(preferences, "get_enriched_batch_size", lambda: 2)
    monkeypatch.setattr(pipeline, "_custom_signal_exprs", {})
    symbol = "600000.SH"
    day = date.today() - timedelta(days=4) if case == "corporate_action" else date(2019, 6, 3)
    dates = [day + timedelta(days=i) for i in range(3)]
    prices = [20.0, 10.0, 11.0] if case == "corporate_action" else [10.0, 11.0, 12.1]
    raw = pl.DataFrame({"symbol": [symbol] * 3, "date": dates, "close": prices}).with_columns(
        open=pl.col("close"), low=pl.col("close"), high=pl.col("close"), volume=100.0, amount=100000.0,
    )
    instruments = pl.DataFrame({"symbol": [symbol], "name": ["stock"], "float_shares": [1000000.0]})
    (tmp_path / "instruments").mkdir()
    instruments.write_parquet(tmp_path / "instruments/all.parquet")
    factors = pl.DataFrame()
    if case == "corporate_action":
        factors = pl.DataFrame({"symbol": [symbol], "trade_date": [dates[1]], "ex_factor": [2.0]})
        (tmp_path / "adj_factor").mkdir()
        factors.write_parquet(tmp_path / "adj_factor/all.parquet")

    def put(index):
        directory = tmp_path / "kline_daily" / f"date={dates[index]}"
        directory.mkdir(parents=True)
        raw.slice(index, 1).write_parquet(directory / "part.parquet")

    put(0)
    if case == "gap":
        put(2)
    pipeline.run_pipeline(tmp_path)
    prefix = tmp_path / "kline_daily_enriched" / f"date={dates[0]}" / "part.parquet"
    untouched = prefix.stat().st_mtime_ns
    put(1)
    if case != "gap":
        put(2)
    pipeline.run_pipeline(tmp_path, new_dates_only=True)
    actual = pl.read_parquet(str(tmp_path / "kline_daily_enriched/**/*.parquet")).sort("date")
    assert prefix.stat().st_mtime_ns == untouched
    expected = pipeline.compute_enriched(raw, factors, instruments)
    cols = ["date", "raw_close", "close", "consecutive_limit_ups", "consecutive_limit_downs"]
    assert_frame_equal(actual.select(cols), expected.select(cols), check_exact=True)


def test_manual_factor_check_scopes_old_history_and_skips_orphans(tmp_path, sample):
    raw, *_ = sample
    symbols = sorted(raw["symbol"].unique())
    assert pipeline.find_stale_adjustments(tmp_path, symbols) == []
    pipeline.run_pipeline(tmp_path)
    assert pipeline.find_stale_adjustments(tmp_path, symbols) == []
    enriched = tmp_path / "kline_daily_enriched"
    day = date(2026, 8, 7)
    path = enriched / f"date={day}" / "part.parquet"
    # 存量原价与旧复权价都有可能是未重算的价格。
    affected = symbols[:2]
    rows = pl.read_parquet(path).with_columns(
        close=pl.when(pl.col("symbol") == affected[0]).then(pl.col("raw_close"))
        .when(pl.col("symbol") == affected[1]).then(pl.col("raw_close") / 1.2).otherwise(pl.col("close")),
    )
    rows.write_parquet(path)
    assert pipeline.find_stale_adjustments(tmp_path, []) == []
    assert pipeline.find_stale_adjustments(tmp_path, symbols[1:]) == [affected[1]]
    assert pipeline.find_stale_adjustments(tmp_path, symbols) == affected
    rows.drop("raw_close", "raw_low", "raw_high").write_parquet(path)
    assert pipeline.find_stale_adjustments(tmp_path, symbols) == affected
    daily = tmp_path / "kline_daily" / f"date={day}" / "part.parquet"
    pl.read_parquet(daily).filter(pl.col("symbol") != affected[0]).write_parquet(daily)
    assert pipeline.find_stale_adjustments(tmp_path, symbols) == [affected[1]]
    daily.unlink()
    assert pipeline.find_stale_adjustments(tmp_path, symbols) == []


def test_factor_update_with_new_dates_preserves_unmatched_live_history(tmp_path, sample):
    raw, *_ = sample
    symbol = raw["symbol"][0]
    pipeline.run_pipeline(tmp_path)
    base = tmp_path / "kline_daily_enriched"
    future = date(2026, 8, 13)
    live = base / f"date={future}" / "part.parquet"
    live.parent.mkdir()
    pl.read_parquet(base / "date=2026-08-12/part.parquet").with_columns(date=pl.lit(future)).write_parquet(live)
    before = live.read_bytes()
    pipeline.run_pipeline(tmp_path, new_dates_only=True, symbols=[symbol])
    assert live.read_bytes() == before


@pytest.mark.parametrize("incremental,symbols", [(False, None), (False, ["600000.SH"]), (True, ["600000.SH"])])
def test_corrupt_adjustments_never_publish_unadjusted_prices(tmp_path, sample, incremental, symbols):
    pipeline.run_pipeline(tmp_path)
    base = tmp_path / "kline_daily_enriched"
    before = {p: p.read_bytes() for p in base.rglob("*.parquet")}
    generation = get_enriched_generation(tmp_path)
    (tmp_path / "adj_factor/all.parquet").write_bytes(b"truncated")
    with pytest.raises(RuntimeError, match="复权因子"):
        pipeline.run_pipeline(tmp_path, symbols=symbols, new_dates_only=incremental)
    assert before == {p: p.read_bytes() for p in base.rglob("*.parquet")}
    assert get_enriched_generation(tmp_path) == generation


@pytest.mark.parametrize("incremental", [True, False])
def test_symbol_recompute_replaces_only_available_quotes_and_drops_halts(tmp_path, sample, incremental):
    pipeline.run_pipeline(tmp_path)
    daily = tmp_path / "kline_daily/date=2026-08-12/part.parquet"
    out = tmp_path / "kline_daily_enriched/date=2026-08-12/part.parquet"
    before = pl.read_parquet(out).sort("symbol")
    first, second = before["symbol"][:2]
    # 第一只股票只有盘中行情，第二只收盘改为停牌。
    pl.read_parquet(daily).filter(pl.col("symbol") != first).write_parquet(daily)
    pipeline.run_pipeline(tmp_path, symbols=[first, second], new_dates_only=incremental)
    assert_frame_equal(pl.read_parquet(out).sort("symbol"), before)
    pl.read_parquet(daily).with_columns(
        volume=pl.when(pl.col("symbol") == second).then(0.0).otherwise(pl.col("volume")),
        amount=pl.when(pl.col("symbol") == second).then(0.0).otherwise(pl.col("amount")),
    ).write_parquet(daily)
    pipeline.run_pipeline(tmp_path, symbols=[first, second], new_dates_only=incremental)
    assert_frame_equal(pl.read_parquet(out).sort("symbol"), before.filter(pl.col("symbol") != second))


def test_empty_partition_directories_do_not_hide_missing_history(tmp_path, sample):
    pipeline.run_pipeline(tmp_path)
    missing = tmp_path / "kline_daily_enriched/date=2026-08-07/part.parquet"
    expected = pl.read_parquet(missing)
    missing.unlink()
    (tmp_path / "kline_daily/date=2026-08-15").mkdir()
    pipeline.run_pipeline(tmp_path, new_dates_only=True)
    assert_frame_equal(pl.read_parquet(missing), expected)


@pytest.mark.parametrize("mode", ["full", "partial", "incremental", "shares"])
def test_rebuild_replaces_sharded_quotes_exactly_once(tmp_path, sample, mode):
    pipeline.run_pipeline(tmp_path)
    directory = tmp_path / "kline_daily_enriched/date=2026-08-07"
    out = directory / "part.parquet"
    expected = pl.read_parquet(out).sort("symbol")
    symbol = expected["symbol"][0]
    out.rename(directory / "part-0.parquet")
    # 第一个分片含旧价，第二个分片是未参与重算的股票。
    old = expected.head(2)
    if mode != "shares":
        old = old.with_columns(close=pl.when(pl.col("symbol") == symbol).then(1.0).otherwise(pl.col("close")))
    old.write_parquet(directory / "part-0.parquet")
    expected.slice(2).write_parquet(directory / "part-1.parquet")
    (directory / "part.parquet.tmp").write_bytes(b"pending")
    before = get_enriched_generation(tmp_path)
    pipeline.run_pipeline(
        tmp_path, symbols=None if mode == "full" else [symbol], new_dates_only=mode == "incremental",
        recompute_shares=sample[3] if mode == "shares" else None,
    )
    actual = pl.read_parquet(sorted(directory.glob("*.parquet")), glob=False).sort("symbol")
    assert_frame_equal(actual, expected, check_exact=True)
    assert get_enriched_generation(tmp_path) != before
    assert (directory / "part.parquet.tmp").read_bytes() == b"pending"


def test_rebuild_starts_at_earlier_gap_and_keeps_live_only_days(tmp_path, sample):
    pipeline.run_pipeline(tmp_path)
    base = tmp_path / "kline_daily_enriched"
    files = sorted(base.glob("date=*/part.parquet"))
    actual_before = pl.read_parquet(files, glob=False).sort("date", "symbol")
    untouched = files[0].stat().st_mtime_ns
    files[2].unlink()
    pl.read_parquet(files[-1]).with_columns(close=1.0).write_parquet(files[-1])
    live = base / "date=2026-08-13/part.parquet"
    live.parent.mkdir()
    pl.read_parquet(files[-1]).with_columns(date=pl.lit(date(2026, 8, 13))).write_parquet(live)
    snapshot = live.read_bytes()
    pipeline.run_pipeline(tmp_path, new_dates_only=True, rebuild_from=date(2026, 8, 12))
    assert_frame_equal(pl.read_parquet(files, glob=False).sort("date", "symbol"), actual_before)
    assert files[0].stat().st_mtime_ns == untouched
    assert live.read_bytes() == snapshot


@pytest.mark.parametrize("case", ["suspended", "empty"])
def test_empty_rebuild_rejects_loss_of_previously_published_days(tmp_path, sample, case):
    pipeline.run_pipeline(tmp_path)
    base = tmp_path / "kline_daily_enriched"
    before = {p: p.read_bytes() for p in base.rglob("*.parquet")}
    generation = get_enriched_generation(tmp_path)
    for p in (tmp_path / "kline_daily").glob("date=*/part.parquet"):
        raw = pl.read_parquet(p)
        raw = raw.head(0) if case == "empty" else raw.with_columns(volume=0.0, amount=0.0)
        raw.write_parquet(p)
    with pytest.raises(RuntimeError, match="缺少已有日期分区"):
        pipeline.run_pipeline(tmp_path)
    assert {p: p.read_bytes() for p in base.rglob("*.parquet")} == before
    assert get_enriched_generation(tmp_path) == generation


@pytest.mark.parametrize("flags", [{}, {"new_dates_only": True}])
def test_explicit_rebuild_replaces_existing_day_without_deleting_prefix(tmp_path, sample, flags):
    pipeline.run_pipeline(tmp_path)
    base = tmp_path / "kline_daily_enriched"
    previous = base / "date=2026-08-11/part.parquet"
    untouched = previous.stat().st_mtime_ns
    last = base / "date=2026-08-12/part.parquet"
    expected = pl.read_parquet(last)
    expected.head(1).write_parquet(last)
    pipeline.run_pipeline(tmp_path, rebuild_from=date(2026, 8, 12), **flags)
    assert_frame_equal(pl.read_parquet(last), expected)
    assert previous.stat().st_mtime_ns == untouched


@pytest.fixture
def sample(tmp_path, monkeypatch):
    monkeypatch.setattr(preferences, "get_enriched_batch_size", lambda: 2)
    monkeypatch.setattr(pipeline, "_custom_signal_exprs", {})
    monkeypatch.setattr(pipeline, "_adaptive_sym_batch", lambda default, rows: 2)
    symbols = [f"{600000 + i}.SH" for i in range(5)]
    rows = []
    for day in range(12):
        for i, symbol in enumerate(symbols):
            close = 10.0 + i + day * 0.1
            rows.append({
                "symbol": symbol, "date": date(2026, 8, 1) + timedelta(days=day),
                "open": close, "high": close + 0.1, "low": close - 0.1,
                "close": close, "volume": 0.0 if i == 4 else 1000.0 + day,
                "amount": 0.0 if i == 4 else 10000.0, "quote_ts": 0,
            })
    raw = pl.DataFrame(rows)
    for frame in raw.partition_by("date"):
        out = tmp_path / "kline_daily" / f"date={frame['date'][0]}" / "part.parquet"
        out.parent.mkdir(parents=True)
        frame.write_parquet(out)
    instruments = pl.DataFrame({
        "symbol": symbols, "name": ["stock"] * 5, "float_shares": [1000000.0] * 5,
    })
    factors = pl.DataFrame({
        "symbol": symbols[:3], "trade_date": [date(2026, 8, 8)] * 3, "ex_factor": [1.1] * 3,
    })
    shares = pl.DataFrame({
        "symbol": symbols[:2], "period_end": [date(2026, 6, 30)] * 2,
        "announce_date": [date(2026, 8, 5)] * 2, "float_shares": [800000.0] * 2,
    })
    for name, frame in (("instruments/all.parquet", instruments), ("adj_factor/all.parquet", factors),
                        ("financials/shares/part.parquet", shares)):
        out = tmp_path / name
        out.parent.mkdir(parents=True, exist_ok=True)
        frame.write_parquet(out)
    return raw, instruments, factors, shares


@pytest.mark.parametrize("adjustment_only", [False, True])
def test_incremental_batches_preserve_values_and_generation(sample, tmp_path, monkeypatch, adjustment_only):
    raw, instruments, factors, shares = sample
    expected = pipeline._select_storage_cols(pipeline.compute_enriched(
        raw, instruments=instruments, factors=factors, historical_shares=shares,
    )).sort("symbol", "date")
    if adjustment_only:
        for frame in raw.partition_by("date"):
            out = tmp_path / "kline_daily_enriched" / f"date={frame['date'][0]}" / "part.parquet"
            out.parent.mkdir(parents=True)
            frame.write_parquet(out)
    monkeypatch.setattr(pipeline, "_load_recent_history", lambda *args, **kwargs: pl.DataFrame())
    original_compute = pipeline.compute_enriched

    def bounded_compute(frame, **kwargs):
        assert frame["symbol"].n_unique() <= 2, "incremental wide compute must be batched"
        return original_compute(frame, **kwargs)

    monkeypatch.setattr(pipeline, "compute_enriched", bounded_compute)
    generation = get_enriched_generation(tmp_path)
    symbols = raw["symbol"].unique().to_list() if adjustment_only else None
    written = pipeline.run_pipeline(tmp_path, symbols=symbols, new_dates_only=True)
    actual = pl.read_parquet(str(tmp_path / "kline_daily_enriched/**/*.parquet"))
    if adjustment_only:
        actual = actual.select(expected.columns)
    assert written > 0
    assert_frame_equal(actual.sort("symbol", "date"), expected, check_exact=True)
    assert get_enriched_generation(tmp_path) != generation


def test_failed_compute_batch_publishes_no_partial_new_dates(sample, tmp_path, monkeypatch):
    original_compute = pipeline.compute_enriched
    calls = 0

    def fail_second(frame, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise RuntimeError("batch failed")
        return original_compute(frame, **kwargs)

    monkeypatch.setattr(pipeline, "compute_enriched", fail_second)
    monkeypatch.setattr(pipeline, "_load_recent_history", lambda *args, **kwargs: pl.DataFrame())
    generation = get_enriched_generation(tmp_path)
    with pytest.raises(RuntimeError, match="batch failed"):
        pipeline.run_pipeline(tmp_path, new_dates_only=True)
    assert not list((tmp_path / "kline_daily_enriched").rglob("*.parquet"))
    assert get_enriched_generation(tmp_path) == generation
