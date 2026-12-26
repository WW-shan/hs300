"""#223 回归: 盘后管道必须识别并重算覆盖不全的 enriched 分区。

自选实时路径 (merge_live_enriched_asset) 会在全市场 enriched 生成前提前
创建当日分区 (只有几只自选); 仅按日期目录计数比较会把它误判为完整分区
而跳过计算, 造成日K连续缺失与均线错误。_find_partial_enriched_partitions
按过滤停牌后的标的集合检查覆盖, 避免正确过滤的停牌记录导致反复重算。
"""
from __future__ import annotations

from datetime import date
from pathlib import Path
from types import SimpleNamespace

import polars as pl
import pytest

from app.indicators import pipeline
from app.jobs import daily_pipeline
from app.jobs.daily_pipeline import _find_partial_enriched_partitions
from app.parquet import date_partition_dirs
from app.services import data_integrity, preferences
from app.tickflow.capabilities import CapabilitySet


def _partial_dates(daily: Path, enriched: Path) -> list[str]:
    dates = {p.name[5:] for p in date_partition_dirs(daily)}
    dates.intersection_update(p.name[5:] for p in date_partition_dirs(enriched))
    return _find_partial_enriched_partitions(daily, enriched, dates)


def _write_partition(base: Path, day: str, symbols: list[str]) -> None:
    part = base / f"date={day}"
    part.mkdir(parents=True, exist_ok=True)
    pl.DataFrame({
        "symbol": symbols,
        "open": [1.0] * len(symbols),
        "high": [1.0] * len(symbols),
        "close": [1.0] * len(symbols),
        "volume": [100.0] * len(symbols),
        "amount": [100.0] * len(symbols),
    }).write_parquet(
        part / "part.parquet"
    )


def test_partial_partition_reported_without_removal(tmp_path) -> None:
    daily = tmp_path / "kline_daily"
    enriched = tmp_path / "kline_daily_enriched"
    # 2026-08-28: daily 全市场 100 只, enriched 只有实时写入的 5 只 (issue 实测形态)
    _write_partition(daily, "2026-08-28", [f"s{i:06d}" for i in range(100)])
    _write_partition(enriched, "2026-08-28", [f"s{i:06d}" for i in range(5)])
    # 前一日两边都是完整的 → 不动
    _write_partition(daily, "2026-08-27", ["a", "b"])
    _write_partition(enriched, "2026-08-27", ["a", "b"])

    detected = _partial_dates(daily, enriched)

    assert detected == ["2026-08-28"]
    assert (enriched / "date=2026-08-28" / "part.parquet").is_file()
    assert (enriched / "date=2026-08-27").exists()  # 完整分区保留


def test_complete_partitions_untouched(tmp_path) -> None:
    daily = tmp_path / "kline_daily"
    enriched = tmp_path / "kline_daily_enriched"
    syms = [f"s{i:06d}" for i in range(50)]
    _write_partition(daily, "2026-09-01", syms)
    _write_partition(enriched, "2026-09-01", syms)

    assert _partial_dates(daily, enriched) == []
    assert (enriched / "date=2026-09-01" / "part.parquet").exists()


def test_enriched_date_without_daily_is_left_alone(tmp_path) -> None:
    # 今日日K尚未同步时, 实时创建的当日分区留给当日正常流程处理
    daily = tmp_path / "kline_daily"
    enriched = tmp_path / "kline_daily_enriched"
    day = "2026-09-07"
    _write_partition(enriched, day, ["only_watchlist"])

    assert _partial_dates(daily, enriched) == []
    assert (enriched / f"date={day}").exists()


@pytest.mark.parametrize("legacy_halt", [False, True])
def test_computed_partition_with_halt_is_preserved_on_repeated_checks(tmp_path, monkeypatch, legacy_halt):
    monkeypatch.setattr(pipeline, "_custom_signal_exprs", {})
    daily = tmp_path / "kline_daily"
    enriched = tmp_path / "kline_daily_enriched"
    day = "2026-09-07"
    _write_partition(daily, day, ["600001.SH", "600002.SH"])
    raw_path = daily / f"date={day}" / "part.parquet"
    raw = pl.read_parquet(raw_path).with_columns(
        pl.lit(date.fromisoformat(day)).alias("date"),
        pl.lit(1.0).alias("low"),
        *[
            pl.when(pl.col("symbol") == "600002.SH").then(0.0).otherwise(pl.col(c)).alias(c)
            for c in (["volume", "amount"] if legacy_halt else ["open", "high", "volume", "amount"])
        ],
    )
    raw.write_parquet(raw_path)
    computed = pipeline._select_storage_cols(pipeline.compute_enriched(raw))
    assert computed["symbol"].to_list() == ["600001.SH"]
    target = enriched / f"date={day}" / "part.parquet"
    target.parent.mkdir(parents=True)
    computed.write_parquet(target)
    original = target.read_bytes()

    for _ in range(2):
        assert _partial_dates(daily, enriched) == []
        assert target.read_bytes() == original


@pytest.mark.parametrize("actual", [
    ["a"], ["a", "a"], ["a", "extra"], ["a", "extra", "other"], ["a", "b", "extra"],
])
def test_missing_active_symbol_is_not_hidden_by_counts(tmp_path, actual):
    daily = tmp_path / "daily"
    enriched = tmp_path / "enriched"
    _write_partition(daily, "2026-09-07", ["a", "b"])
    _write_partition(enriched, "2026-09-07", actual)

    assert _partial_dates(daily, enriched) == ["2026-09-07"]


def test_enriched_only_symbol_is_reported_for_removal(tmp_path):
    daily = tmp_path / "daily"
    enriched = tmp_path / "enriched"
    _write_partition(daily, "2026-09-07", ["a", "b"])
    _write_partition(enriched, "2026-09-07", ["a", "b", "delisted"])

    assert _partial_dates(daily, enriched) == ["2026-09-07"]


def test_duplicate_daily_rows_do_not_require_duplicate_enriched_rows(tmp_path):
    daily = tmp_path / "daily"
    enriched = tmp_path / "enriched"
    _write_partition(daily, "2026-09-07", ["a", "a", "b"])
    _write_partition(enriched, "2026-09-07", ["a", "b"])

    assert _partial_dates(daily, enriched) == []


@pytest.mark.parametrize("missing", ["symbol", "open", "high"])
def test_missing_daily_required_column_does_not_delete(tmp_path, missing):
    daily = tmp_path / "daily"
    enriched = tmp_path / "enriched"
    _write_partition(daily, "2026-09-07", ["a", "b"])
    _write_partition(enriched, "2026-09-07", ["a"])
    raw_path = daily / "date=2026-09-07" / "part.parquet"
    pl.read_parquet(raw_path).drop(missing).write_parquet(raw_path)

    assert _partial_dates(daily, enriched) == []
    assert (enriched / "date=2026-09-07" / "part.parquet").exists()


@pytest.mark.parametrize("broken_kind", ["daily", "enriched"])
def test_unreadable_daily_is_left_alone_but_corrupt_enriched_is_rebuilt(tmp_path, broken_kind):
    daily = tmp_path / "daily"
    enriched = tmp_path / "enriched"
    _write_partition(daily, "2026-09-07", ["a", "b"])
    _write_partition(enriched, "2026-09-07", ["a"])
    (tmp_path / broken_kind / "date=2026-09-07" / "broken.parquet").write_bytes(b"broken")

    assert _partial_dates(daily, enriched) == (["2026-09-07"] if broken_kind == "enriched" else [])
    assert (enriched / "date=2026-09-07" / "part.parquet").exists()


def test_recompute_rejects_daily_rows_from_a_different_partition(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "_custom_signal_exprs", {})
    daily = tmp_path / "kline_daily"
    enriched = tmp_path / "kline_daily_enriched"
    first, second = date(2026, 9, 7), date(2026, 9, 8)

    def write_daily(day, symbol):
        part = daily / f"date={day}"
        part.mkdir(parents=True)
        pl.DataFrame({
            "symbol": [symbol], "date": [day], "open": [10.0], "high": [11.0],
            "low": [9.0], "close": [10.0], "volume": [100.0], "amount": [1000.0],
        }).write_parquet(part / "part.parquet")

    write_daily(first, "600001.SH")
    write_daily(second, "600002.SH")
    pipeline.run_pipeline(data_dir=tmp_path)
    before = {
        part.name: (part / "part.parquet").read_bytes()
        for part in date_partition_dirs(enriched)
    }
    first_part = daily / f"date={first}" / "part.parquet"
    pl.read_parquet(first_part).with_columns(pl.lit(second).alias("date")).write_parquet(first_part)

    with pytest.raises(RuntimeError, match="分区日期"):
        pipeline.run_pipeline(data_dir=tmp_path, symbols=["600001.SH"])

    assert {
        part.name: (part / "part.parquet").read_bytes()
        for part in date_partition_dirs(enriched)
    } == before


def test_partition_files_are_checked_together(tmp_path):
    daily = tmp_path / "daily"
    enriched = tmp_path / "enriched"
    _write_partition(daily, "2026-09-07", ["a", "b"])
    _write_partition(enriched, "2026-09-07", ["a"])
    target = enriched / "date=2026-09-07" / "second.parquet"
    pl.DataFrame({"symbol": ["b"]}).write_parquet(target)

    assert _partial_dates(daily, enriched) == []


@pytest.mark.parametrize("incremental", [True, False])
def test_partition_date_is_taken_from_immediate_directory_only(tmp_path, incremental):
    root = tmp_path / "date=2026-09-01" / "restore"
    day = date(2026, 9, 7)
    daily = root / "kline_daily"
    _write_partition(daily, str(day), ["a"])
    part = daily / f"date={day}" / "part.parquet"
    pl.read_parquet(part).with_columns(date=pl.lit(day), low=pl.lit(1.)).write_parquet(part)

    assert pipeline.run_pipeline(root, new_dates_only=incremental) == 1
    result = pl.read_parquet(root / "kline_daily_enriched" / f"date={day}" / "part.parquet")
    assert result["date"].to_list() == [day]
    assert "_daily_source_path" not in result.columns


def test_bad_partition_name_cannot_publish_a_valid_row_date(tmp_path):
    daily = tmp_path / "kline_daily"
    _write_partition(daily, "2026-02-31", ["a"])
    part = daily / "date=2026-02-31" / "part.parquet"
    pl.read_parquet(part).with_columns(date=pl.lit(date(2026, 2, 27)), low=pl.lit(1.)).write_parquet(part)

    with pytest.raises(RuntimeError, match="分区日期"):
        pipeline.run_pipeline(tmp_path)
    assert not date_partition_dirs(tmp_path / "kline_daily_enriched")


def test_cross_day_shards_must_not_hide_a_misdated_row(tmp_path, monkeypatch):
    from app.enriched_generation import get_enriched_generation

    monkeypatch.setattr(pipeline, "_custom_signal_exprs", {})
    daily = tmp_path / "kline_daily"
    enriched = tmp_path / "kline_daily_enriched"
    first, second = date(2026, 9, 7), date(2026, 9, 8)
    for day in (first, second):
        _write_partition(daily, str(day), ["600001.SH"])
        main = daily / f"date={day}" / "part.parquet"
        row = pl.read_parquet(main).with_columns(date=pl.lit(day), low=pl.lit(1.0))
        row.write_parquet(main)
        row.with_columns(high=pl.lit(2.0), close=pl.lit(2.0)).write_parquet(main.with_name("old.parquet"))

    assert pipeline.run_pipeline(tmp_path) == 2
    before = {p: p.read_bytes() for p in enriched.glob("date=*/*.parquet")}
    assert len(before) == 2
    assert all(pl.read_parquet(p)["raw_close"].to_list() == [1.0] for p in before)
    generation = get_enriched_generation(tmp_path, "stock")

    # 前日旧分片的错误键恰好与次日主文件重合，不能在校验前被后者覆盖。
    old = daily / f"date={first}" / "old.parquet"
    pl.read_parquet(old).with_columns(date=pl.lit(second)).write_parquet(old)
    with pytest.raises(RuntimeError, match=r"600001.SH 2026-09-08.*分区日期 2026-09-07"):
        pipeline.run_pipeline(tmp_path)
    assert {p: p.read_bytes() for p in enriched.glob("date=*/*.parquet")} == before
    assert get_enriched_generation(tmp_path, "stock") == generation


def test_published_halt_supersedes_trading_row_in_old_shard(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "_custom_signal_exprs", {})
    daily = tmp_path / "kline_daily"
    enriched = tmp_path / "kline_daily_enriched"
    day = "2026-09-07"
    _write_partition(daily, day, ["a", "b"])
    part = daily / f"date={day}"
    main = part / "part.parquet"
    rows = pl.read_parquet(main).with_columns(date=pl.lit(date.fromisoformat(day)), low=pl.lit(1.0))
    rows.filter(pl.col("symbol") == "b").write_parquet(part / "stale.parquet")
    rows.with_columns([
        pl.when(pl.col("symbol") == "b").then(0.0).otherwise(pl.col(c)).alias(c)
        for c in ("open", "high", "low", "volume", "amount")
    ]).write_parquet(main)
    originals = {p: p.read_bytes() for p in part.glob("*.parquet")}
    pipeline.run_pipeline(data_dir=tmp_path)
    target = enriched / f"date={day}" / "part.parquet"
    assert pl.read_parquet(target)["symbol"].to_list() == ["a"]
    for _ in range(2):
        assert _partial_dates(daily, enriched) == []
        assert daily_pipeline._find_stale_price_partitions(daily, enriched, {day}) == []
    assert {p: p.read_bytes() for p in part.glob("*.parquet")} == originals


@pytest.mark.parametrize("missing", ["volume", "amount"])
def test_legacy_daily_without_optional_halt_column(tmp_path, missing):
    daily = tmp_path / "daily"
    enriched = tmp_path / "enriched"
    _write_partition(daily, "2026-09-07", ["a", "b"])
    _write_partition(enriched, "2026-09-07", ["a", "b"])
    path = daily / "date=2026-09-07" / "part.parquet"
    pl.read_parquet(path).drop(missing).write_parquet(path)
    assert _partial_dates(daily, enriched) == []


def test_all_halted_partition_does_not_require_active_rows(tmp_path):
    daily = tmp_path / "daily"
    enriched = tmp_path / "enriched"
    _write_partition(daily, "2026-09-07", ["a", "b"])
    _write_partition(enriched, "2026-09-07", [])
    path = daily / "date=2026-09-07" / "part.parquet"
    pl.read_parquet(path).with_columns(pl.lit(0.0).alias("open"), pl.lit(0.0).alias("high")).write_parquet(path)
    assert _partial_dates(daily, enriched) == []


def test_all_halted_partition_with_old_symbols_needs_repair(tmp_path):
    daily = tmp_path / "daily"
    enriched = tmp_path / "enriched"
    _write_partition(daily, "2026-09-07", ["a", "b"])
    _write_partition(enriched, "2026-09-07", ["a", "b", "previously_active"])
    path = daily / "date=2026-09-07" / "part.parquet"
    pl.read_parquet(path).with_columns(pl.lit(0.0).alias("open"), pl.lit(0.0).alias("high")).write_parquet(path)

    assert _partial_dates(daily, enriched) == ["2026-09-07"]


@pytest.mark.parametrize("mode", ["full", "repair", "append"])
def test_confirmed_all_halted_day_publishes_empty_partition_once(tmp_path, mode):
    daily = tmp_path / "kline_daily"
    enriched = tmp_path / "kline_daily_enriched"
    day = "2026-09-07"
    _write_partition(daily, day, ["a", "b"])
    path = daily / f"date={day}" / "part.parquet"
    pl.read_parquet(path).with_columns(
        date=pl.lit(date.fromisoformat(day)), low=pl.lit(0.0), open=pl.lit(0.0),
        high=pl.lit(0.0), volume=pl.lit(0.0), amount=pl.lit(0.0),
    ).write_parquet(path)
    if mode != "append":
        _write_partition(enriched, day, ["a", "previously_active"])
    pipeline.run_pipeline(
        data_dir=tmp_path, new_dates_only=mode != "full",
        rebuild_from=date.fromisoformat(day) if mode == "repair" else None,
    )
    stored = pl.read_parquet(enriched / f"date={day}" / "part.parquet")
    assert stored.is_empty()
    assert {"date", "symbol", "raw_close"} <= set(stored.columns)
    assert _partial_dates(daily, enriched) == []


@pytest.mark.parametrize("mode", ["full", "append"])
def test_unconfirmed_new_day_without_active_rows_is_rejected(tmp_path, mode):
    daily = tmp_path / "kline_daily"
    enriched = tmp_path / "kline_daily_enriched"
    day = "2026-09-07"
    _write_partition(daily, day, ["a", "b"])
    raw_path = daily / f"date={day}" / "part.parquet"
    pl.read_parquet(raw_path).with_columns(
        date=pl.lit(date.fromisoformat(day)), low=pl.lit(1.0), open=pl.lit(1.0),
        high=pl.lit(1.0), close=pl.lit(1.0), volume=pl.lit(0.0), amount=pl.lit(0.0),
    ).write_parquet(raw_path)
    original = raw_path.read_bytes()

    with pytest.raises(RuntimeError, match="缺少日K分区"):
        pipeline.run_pipeline(data_dir=tmp_path, new_dates_only=mode == "append")

    assert not (enriched / f"date={day}").exists()
    assert raw_path.read_bytes() == original


@pytest.mark.parametrize(("field", "reason"), [
    ("volume", "缺少日K分区"), ("amount", "原始日K无效或重复"),
    ("blank_symbol", "原始日K无效或重复"), ("inverted_prices", "原始日K无效或重复"),
])
def test_ambiguous_halt_preserves_published_history(tmp_path, field, reason):
    day = "2026-09-07"
    daily = tmp_path / "kline_daily"
    enriched = tmp_path / "kline_daily_enriched"
    for directory in (daily, enriched):
        _write_partition(directory, day, ["a"])
    raw = daily / f"date={day}" / "part.parquet"
    changes = {"open": pl.lit(0.0), "high": pl.lit(0.0), "low": pl.lit(0.0),
               "volume": pl.lit(0.0), "amount": pl.lit(0.0)}
    if field == "blank_symbol":
        changes["symbol"] = pl.lit("  ")
    elif field == "inverted_prices":
        changes["low"] = pl.lit(1.0)
    else:
        changes.pop("amount" if field == "volume" else "volume")
    pl.read_parquet(raw).with_columns(
        date=pl.lit(date.fromisoformat(day)), **changes,
    ).write_parquet(raw)
    existing = enriched / f"date={day}" / "part.parquet"
    before = existing.read_bytes()
    with pytest.raises(RuntimeError, match=reason):
        pipeline.run_pipeline(data_dir=tmp_path)
    assert existing.read_bytes() == before


def test_partial_interior_date_is_rebuilt_without_new_daily_or_factors(tmp_path, monkeypatch):
    daily = tmp_path / "kline_daily"
    enriched = tmp_path / "kline_daily_enriched"
    dates = ["2026-09-01", "2026-09-02", "2026-09-03"]
    for day in dates:
        _write_partition(daily, day, ["a", "b"])
        raw = daily / f"date={day}" / "part.parquet"
        pl.read_parquet(raw).with_columns(date=pl.lit(date.fromisoformat(day)), low=pl.lit(1.0)).write_parquet(raw)
        _write_partition(enriched, day, ["a"] if day == dates[1] else ["a", "b"])

    monkeypatch.setattr(pipeline, "_custom_signal_exprs", {})
    monkeypatch.setattr(daily_pipeline.settings, "data_dir", tmp_path)
    monkeypatch.setattr(preferences, "load", lambda: {
        "pipeline_pull_a_share": False, "pipeline_regime_enabled": False,
        "minute_sync_enabled": False, "adj_factor_provider": "tickflow",
    })
    monkeypatch.setattr(daily_pipeline.instrument_sync, "sync_instruments", lambda *_: 0)
    monkeypatch.setattr(daily_pipeline, "_resolve_universe", lambda *_: [])
    monkeypatch.setattr(daily_pipeline, "_invalidate", lambda *_: None)
    monkeypatch.setattr(daily_pipeline, "_refresh_single_view", lambda *_: None)
    monkeypatch.setattr(daily_pipeline, "_refresh_views", lambda *_: None)
    monkeypatch.setattr(data_integrity, "scan_recent_integrity", lambda *_, **__: [])
    calls = []

    def rebuild(**kwargs):
        calls.append(kwargs)
        assert kwargs["new_dates_only"] is True
        assert kwargs["symbols"] is None
        assert kwargs["rebuild_from"] == date.fromisoformat(dates[1])
        assert (enriched / f"date={dates[1]}" / "part.parquet").is_file()
        return pipeline.run_pipeline(**kwargs)

    monkeypatch.setattr(daily_pipeline, "run_pipeline", rebuild)
    repo = SimpleNamespace(store=SimpleNamespace(data_dir=tmp_path),
                           latest_daily_date=lambda: date.fromisoformat(dates[-1]))
    daily_pipeline.run_now(repo, CapabilitySet(set()))
    assert len(calls) == 1
    assert pl.read_parquet(enriched / f"date={dates[1]}" / "part.parquet")["symbol"].to_list() == ["a", "b"]
    daily_pipeline.run_now(repo, CapabilitySet(set()))
    assert len(calls) == 1
