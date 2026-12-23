"""股本同步须用可验证的原始行情重算，也允许先同步股本再导入行情。"""
from datetime import date
from types import SimpleNamespace

import polars as pl
import pytest

from app.enriched_generation import get_enriched_generation
from app.indicators import pipeline
from app.services import financial_sync, preferences

SYMBOL = "600000.SH"
OTHER = "600001.SH"
DAY = date(2024, 6, 3)


def _daily(root, symbols, day=DAY):
    path = root / "kline_daily" / f"date={day}" / "part.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    pl.DataFrame({"symbol": symbols}).with_columns(
        pl.lit(day).alias("date"),
        *[pl.lit(20.0).alias(c) for c in ("open", "high", "low", "close")],
        pl.lit(100.0).alias("volume"), pl.lit(200_000.0).alias("amount"),
    ).write_parquet(path)
    return path


def _enriched(root, day=DAY):
    return root / "kline_daily_enriched" / f"date={day}" / "part.parquet"


@pytest.fixture
def sync(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "cn_today", lambda: date(2024, 8, 1))
    monkeypatch.setattr(pipeline, "_custom_signal_exprs", {})
    monkeypatch.setattr(preferences, "get_financial_provider", lambda: "fixture")
    monkeypatch.setattr("app.data_providers.custom.provider_has_dataset",
                        lambda name, dataset: (name, dataset) == ("fixture", "financial"))
    monkeypatch.setattr(preferences, "get_financial_sync_times", dict)
    monkeypatch.setattr(preferences, "set_financial_sync_time", lambda *args: None)
    monkeypatch.setattr(preferences, "get_enriched_batch_size", lambda: 100)
    instruments = tmp_path / "instruments" / "instruments.parquet"
    instruments.parent.mkdir()
    pl.DataFrame({"symbol": [SYMBOL, OTHER], "float_shares": [500_000.0] * 2}).write_parquet(instruments)
    state = SimpleNamespace(
        instruments=instruments,
        pending=tmp_path / "financials/shares/.recompute-pending",
        service=financial_sync.FinancialScheduler(),
        shares=pl.DataFrame({
            "symbol": [SYMBOL], "period_end": ["2024-03-31"], "announce_date": ["2024-04-24"],
            "float_shares": [250_000.0],
        }),
    )

    def fetch(table, symbols, *args, **kwargs):
        assert table == "shares"
        return state.shares.filter(pl.col("symbol").is_in(symbols))

    monkeypatch.setattr(financial_sync, "_fetch_table", fetch)
    state.service.start(tmp_path, SimpleNamespace(has=lambda *_: True))
    return state


@pytest.mark.parametrize("problem", [
    "unreadable", "invalid_factor", "conflicting_factors", "lost_factors", "past_only", "partial_future",
    "missing_daily", "other_symbol", "partial_day", "halted_instead_of_daily",
    "damaged_price", "conflicting_price", "duplicated_daily", "missing_raw_close", "missing_raw_prices",
    "overflow", "underflow",
])
def test_failed_recompute_preserves_adjusted_rows_then_retries_identical_shares(tmp_path, sync, problem):
    other_day = date(2024, 6, 4)
    daily = _daily(tmp_path, [SYMBOL])
    if problem == "partial_day":
        _daily(tmp_path, [SYMBOL], other_day)
    factor = tmp_path / "adj_factor/all.parquet"
    factor.parent.mkdir()
    events = pl.DataFrame({
        "symbol": [SYMBOL] * 3,
        "trade_date": [DAY, date(2024, 7, 1), date(2024, 7, 2)],
        "ex_factor": [1.1, 1.25, 1.6],
    })
    events.write_parquet(factor)
    pipeline.run_pipeline(data_dir=tmp_path, symbols=[SYMBOL])
    current = _enriched(tmp_path)
    assert pl.read_parquet(current).select("close", "turnover_rate").row(0) == (10.0, 2.0)
    originals = {p: p.read_bytes() for p in (tmp_path / "kline_daily_enriched").rglob("*.parquet")}
    generation = get_enriched_generation(tmp_path, "stock")
    if problem == "unreadable":
        factor.write_bytes(b"corrupt")
    elif problem == "invalid_factor":
        events.with_columns(pl.lit(0.0).alias("ex_factor")).write_parquet(factor)
    elif problem in ("overflow", "underflow"):
        # 单个事件都是有限正数，但前向累计乘积溢出后无法得到正确的复权比。
        extreme = 1e200 if problem == "overflow" else 1e-200
        events.with_columns(pl.Series("ex_factor", [extreme, extreme, 2.0 / extreme])).write_parquet(factor)
    elif problem == "conflicting_factors":
        pl.concat([events, events.with_columns(pl.lit(3.0).alias("ex_factor"))]).write_parquet(factor)
    elif problem == "lost_factors":
        factor.unlink()
    elif problem in ("past_only", "partial_future"):
        events.head(1 if problem == "past_only" else 2).write_parquet(factor)
    elif problem == "other_symbol":
        _daily(tmp_path, [OTHER])
    elif problem == "halted_instead_of_daily":
        pl.read_parquet(daily).with_columns(volume=0.0, amount=0.0).write_parquet(daily)
    elif problem == "damaged_price":
        pl.read_parquet(daily).with_columns(close=float("nan")).write_parquet(daily)
    elif problem == "conflicting_price":
        pl.read_parquet(daily).with_columns(low=25.0).write_parquet(daily)
    elif problem == "duplicated_daily":
        row = pl.read_parquet(daily)
        pl.concat([row, row.with_columns(low=17.0, close=18.0)]).write_parquet(daily)
    elif problem in ("missing_raw_close", "missing_raw_prices"):
        removed = ["raw_close"] if problem == "missing_raw_close" else ["raw_close", "raw_low", "raw_high"]
        pl.read_parquet(current).drop(removed).write_parquet(current)
        originals[current] = current.read_bytes()
        factor.unlink()
    else:
        daily.unlink()

    for _ in range(2):
        with pytest.raises(RuntimeError, match=r"复权因子|原始日K"):
            sync.service.run_now("shares")
        assert sync.service.sync_results == {"shares": "failed"}
        assert sync.pending.exists() and not sync.service.last_sync
        assert {p: p.read_bytes() for p in originals} == originals
        assert get_enriched_generation(tmp_path, "stock") == generation

    _daily(tmp_path, [SYMBOL])
    events.write_parquet(factor)
    assert sync.service.run_now("shares") == {"shares": 1}
    assert sync.service.sync_results == {"shares": "success"}
    assert not sync.pending.exists() and sync.service.last_sync["shares"]
    assert get_enriched_generation(tmp_path, "stock") != generation
    for path in originals:
        assert pl.read_parquet(path).select("close", "raw_close", "turnover_rate").row(0) == (10.0, 20.0, 4.0)


@pytest.mark.parametrize("other_history", [True, False])
def test_new_share_history_without_matching_bars_can_precede_daily_import(tmp_path, sync, other_history):
    if other_history:
        _daily(tmp_path, [OTHER])
        pipeline.run_pipeline(tmp_path, symbols=[OTHER])
    assert sync.service.run_now("shares") == {"shares": 1}
    assert sync.service.sync_results == {"shares": "success"}
    assert not sync.pending.exists()
    _daily(tmp_path, [SYMBOL, OTHER])
    pipeline.run_pipeline(tmp_path, symbols=[SYMBOL, OTHER])
    frame = pl.read_parquet(_enriched(tmp_path)).sort("symbol")
    assert frame["turnover_rate"].to_list() == [4.0, 2.0]


def test_historical_shares_fill_missing_instrument_column_only_when_effective(tmp_path, sync):
    pl.read_parquet(sync.instruments).drop("float_shares").write_parquet(sync.instruments)
    days = [date(2024, 4, 23), date(2024, 4, 24), DAY, date(2024, 8, 1)]
    for day in days:
        _daily(tmp_path, [SYMBOL], day)
    assert sync.service.run_now("shares") == {"shares": 1}
    values = [pl.read_parquet(_enriched(tmp_path, day))["turnover_rate"].item() for day in days]
    assert values == [None, 4.0, 4.0, None]


def test_optional_share_columns_and_absent_factor_file_keep_instrument_fallback(tmp_path, sync):
    sync.shares = sync.shares.drop("float_shares").with_columns(pl.lit(1_000_000.0).alias("total_shares"))
    _daily(tmp_path, [SYMBOL])
    sync.service.run_now("shares")
    assert pl.read_parquet(_enriched(tmp_path)).select("close", "turnover_rate").row(0) == (20.0, 2.0)


def test_duplicate_identical_factors_do_not_block_recompute(tmp_path, sync):
    _daily(tmp_path, [SYMBOL])
    factor = tmp_path / "adj_factor/all.parquet"
    factor.parent.mkdir()
    pl.DataFrame({"symbol": [SYMBOL] * 2, "trade_date": [date(2024, 7, 1)] * 2, "ex_factor": [2.0] * 2}).write_parquet(factor)
    sync.service.run_now("shares")
    assert pl.read_parquet(_enriched(tmp_path)).select("close", "turnover_rate").row(0) == (10.0, 4.0)


@pytest.mark.parametrize("adjusted", [True, False])
def test_legacy_history_without_raw_prices_uses_daily_for_comparison(tmp_path, sync, adjusted):
    _daily(tmp_path, [SYMBOL])
    if adjusted:
        factor = tmp_path / "adj_factor/all.parquet"
        factor.parent.mkdir()
        pl.DataFrame({"symbol": [SYMBOL], "trade_date": [date(2024, 7, 1)], "ex_factor": [2.0]}).write_parquet(factor)
    pipeline.run_pipeline(tmp_path, symbols=[SYMBOL])
    old = _enriched(tmp_path)
    pl.read_parquet(old).drop("raw_close", "raw_low", "raw_high").write_parquet(old)
    assert sync.service.run_now("shares") == {"shares": 1}
    assert pl.read_parquet(old).select("close", "raw_close", "turnover_rate").row(0) == (
        10.0 if adjusted else 20.0, 20.0, 4.0,
    )


def test_share_recompute_verifies_the_factor_for_each_historical_date(tmp_path, sync):
    days = [DAY, date(2024, 7, 1), date(2024, 7, 2)]
    for day in days:
        _daily(tmp_path, [SYMBOL], day)
    factor = tmp_path / "adj_factor/all.parquet"
    factor.parent.mkdir()
    events = pl.DataFrame({"symbol": [SYMBOL] * 2, "trade_date": days[1:], "ex_factor": [1.25, 1.6]})
    events.write_parquet(factor)
    pipeline.run_pipeline(tmp_path, symbols=[SYMBOL])
    before = [_enriched(tmp_path, day).read_bytes() for day in days]
    # 总乘积不变，第二日的复权比例却丢失了。
    events.head(1).with_columns(ex_factor=pl.lit(2.0)).write_parquet(factor)
    with pytest.raises(RuntimeError, match=r"2024-07-01.*复权因子"):
        sync.service.run_now("shares")
    assert sync.pending.exists()
    assert [_enriched(tmp_path, day).read_bytes() for day in days] == before

    pl.concat([events.reverse(), events]).write_parquet(factor)
    assert sync.service.run_now("shares") == {"shares": 1}
    assert not sync.pending.exists()
    for day, price in zip(days, [10.0, 12.5, 20.0], strict=True):
        assert pl.read_parquet(_enriched(tmp_path, day)).select("close", "turnover_rate").row(0) == (price, 4.0)


@pytest.mark.parametrize("added", [1, 2])
def test_share_recompute_accepts_later_corporate_actions(tmp_path, sync, added):
    days = [DAY, date(2024, 6, 10), date(2024, 7, 1), date(2024, 7, 2)]
    for day in days:
        _daily(tmp_path, [SYMBOL], day)
    factor = tmp_path / "adj_factor/all.parquet"
    factor.parent.mkdir()
    events = pl.DataFrame({"symbol": [SYMBOL] * 3, "trade_date": days[1:], "ex_factor": [2.0, 1.25, 1.6]})
    events.head(3 - added).write_parquet(factor)
    pipeline.run_pipeline(tmp_path, symbols=[SYMBOL])
    events.write_parquet(factor)
    assert sync.service.run_now("shares") == {"shares": 1}
    assert not sync.pending.exists()
    for day, price in zip(days, [5.0, 10.0, 12.5, 20.0], strict=True):
        assert pl.read_parquet(_enriched(tmp_path, day)).select("close", "turnover_rate").row(0) == (price, 4.0)


def test_retry_after_symbol_leaves_instruments_still_rebuilds_historical_turnover(tmp_path, sync):
    _daily(tmp_path, [SYMBOL])
    sync.pending.parent.mkdir(parents=True)
    sync.shares.write_parquet(sync.pending.with_name("part.parquet"))
    sync.pending.touch()
    pl.read_parquet(sync.instruments).filter(pl.col("symbol") == OTHER).write_parquet(sync.instruments)
    assert sync.service.run_now("shares") == {"shares": 0}
    assert pl.read_parquet(_enriched(tmp_path))["turnover_rate"].item() == 4.0
    assert not sync.pending.exists()


def test_recompute_keeps_live_rows_for_today_while_partial_daily_is_available(tmp_path, sync):
    today = date(2024, 8, 1)
    sync.shares = pl.concat([sync.shares, sync.shares.with_columns(pl.lit(OTHER).alias("symbol"))])
    _daily(tmp_path, [SYMBOL, OTHER])
    _daily(tmp_path, [SYMBOL, OTHER], today)
    pipeline.run_pipeline(tmp_path, symbols=[SYMBOL, OTHER])
    _daily(tmp_path, [OTHER], today)
    sync.service.run_now("shares")
    assert pl.read_parquet(_enriched(tmp_path, today)).select("symbol", "turnover_rate").rows() == [
        (SYMBOL, 2.0), (OTHER, 2.0),
    ]
