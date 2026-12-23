"""旧库日线分片和中断发布的读取一致性。"""
from __future__ import annotations

import subprocess
import sys
from contextlib import closing
from datetime import date

import duckdb
import polars as pl
import pytest

from app.enriched_generation import EnrichedPublication
from app.parquet import PartitionPublishingError, read_parquet_partition, scan_daily_parquet
from app.repository import DataStore, KlineRepository, daily_dirname

DAY = date(2026, 9, 7)
A, B = "600000.SH", "000001.SZ"


def _bars(symbols, price):
    return pl.DataFrame({
        "symbol": symbols, "date": [DAY] * len(symbols),
        **{name: [price] * len(symbols) for name in ("open", "high", "low", "close")},
        "volume": [100.0] * len(symbols), "amount": [100.0 * price] * len(symbols),
    })


def _legacy(table):
    day = table / f"date={DAY}"
    day.mkdir(parents=True, exist_ok=True)
    _bars([A], 12.0).write_parquet(day / "part.parquet")
    _bars([A, B], 9.0).write_parquet(day / "quotes.parquet")
    return day


def test_raw_backtest_preserves_only_latest_quote_in_overlapping_shards(tmp_path):
    _legacy(tmp_path / "kline_daily")
    with closing(DataStore(tmp_path)) as store:
        prices = KlineRepository(store).get_backtest_raw_daily([A, B], DAY, DAY)
        assert sorted(prices.select("symbol", "raw_close").rows()) == [(B, 9.0), (A, 12.0)]


@pytest.mark.parametrize("asset", ["stock", "index", "etf"])
def test_raw_views_agree_with_indicators_for_overlapping_shards(tmp_path, asset):
    table = daily_dirname(asset)
    _legacy(tmp_path / table)
    with closing(DataStore(tmp_path)) as store:
        repo = KlineRepository(store)
        for view in (table, "kline_daily_all"):
            assert repo.execute_all(f"SELECT symbol, close FROM {view} ORDER BY symbol") == [(B, 9.0), (A, 12.0)]
        repo.append_daily_asset(asset, _bars([B], 13.0))
        assert repo.execute_all("SELECT symbol, close FROM kline_daily_all ORDER BY symbol") == [(B, 13.0), (A, 12.0)]


def test_enriched_scan_prefers_canonical_row_after_interrupted_merge(tmp_path):
    from app.parquet import scan_enriched_parquet
    root = tmp_path / "kline_daily_enriched/date=2026-09-07"
    root.mkdir(parents=True)
    def enriched(symbols, price):
        frame = _bars(symbols, price)
        return frame.with_columns(
            pl.col("close").alias("raw_close"), pl.col("high").alias("raw_high"),
            pl.col("low").alias("raw_low"), pl.lit(1.0).alias("turnover_rate"),
            pl.lit(0, dtype=pl.UInt32).alias("consecutive_limit_ups"),
            pl.lit(0, dtype=pl.UInt32).alias("consecutive_limit_downs"),
        )
    enriched([A], 12.0).write_parquet(root / "part.parquet")
    enriched([A, B], 9.0).write_parquet(root / "retired.parquet")
    got = scan_enriched_parquet(str(tmp_path / "kline_daily_enriched/**/*.parquet")).collect()
    assert sorted(got.select("symbol", "close").rows()) == [(B, 9.0), (A, 12.0)]


def test_crashed_overwrite_rejects_partial_reads_and_recovers_on_open(tmp_path):
    table = tmp_path / "kline_daily"
    directory = _legacy(table)
    new_data = tmp_path / "incoming.parquet"
    _bars([A], 14.0).write_parquet(new_data)
    program = """
import os
import sys
from pathlib import Path

from app.parquet import replace_partition_file

original = os.replace
def interrupt(source, destination):
    if Path(source).name == "quotes.parquet":
        os._exit(91)
    original(source, destination)

os.replace = interrupt
replace_partition_file(Path(sys.argv[1]), Path(sys.argv[2]), replace=original)
"""
    with closing(DataStore(tmp_path)) as store:
        repo = KlineRepository(store)
        assert repo.execute_one("SELECT count(*) FROM kline_daily") == (2,)
        result = subprocess.run(
            [sys.executable, "-c", program, str(new_data), str(directory / "part.parquet")],
            check=False, timeout=30,
        )
        assert result.returncode == 91
        with pytest.raises(PartitionPublishingError, match="发布尚未完成"):
            read_parquet_partition(directory)
        with pytest.raises(PartitionPublishingError, match="发布尚未完成"):
            scan_daily_parquet(str(table / "**/*.parquet")).collect()
        with pytest.raises(ValueError, match="无法读取完整的原始日 K"):
            repo.get_backtest_raw_daily([A], DAY, DAY)
        with pytest.raises(duckdb.Error, match="发布尚未完成"):
            repo.execute_one("SELECT count(*) FROM kline_daily")
    with closing(DataStore(tmp_path)) as store:
        repo = KlineRepository(store)
        assert repo.execute_all("SELECT symbol, close FROM kline_daily") == [(A, 14.0)]
        assert read_parquet_partition(directory).select("symbol", "close").rows() == [(A, 14.0)]
        assert [path.name for path in directory.iterdir()] == ["part.parquet"]


@pytest.mark.parametrize("kind", ["daily", "enriched"])
def test_row_repair_preserves_unrelated_canonical_quote(tmp_path, kind):
    _legacy(tmp_path / ("kline_daily" if kind == "daily" else "kline_daily_enriched"))
    with closing(DataStore(tmp_path)) as store:
        repo = KlineRepository(store)
        if kind == "daily":
            repo.replace_daily_rows("stock", DAY, _bars([B], 13.0), symbols=[B], backup_dir=tmp_path / "backup")
            view = "kline_daily"
        else:
            publication = EnrichedPublication(tmp_path)
            repo.replace_enriched_rows("stock", _bars([B], 13.0), covered={DAY: [B]}, publication=publication)
            publication.commit()
            view = "kline_enriched"
        assert repo.execute_all(f"SELECT symbol, close FROM {view} ORDER BY symbol") == [(B, 13.0), (A, 12.0)]
