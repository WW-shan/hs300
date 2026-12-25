"""P0 隔离接线测试 — 已登记污染分区不得进入默认读取路径。

语义分两档（实测依据见 ``app/data_quality/kline_partitions``）：
- ``non_trading_day``（2026-10-15，仅 1 行 002294.SZ）：**任何**路径都排除。
  它不是交易日，进入日历会让 ``previous_date(2026-10-16)`` 指向伪日，
  进入 ``_prev_daily_close`` 会让其余 ~299 只 HS300 的 ``prev_close`` 全部缺失。
- ``full_market_snapshot``（2026-10-16/19/20/21/22）：仅在**宇宙级**聚合
  （regime 聚合、回测 panel、DuckDB 全量视图）排除；它们**是真实交易日**，
  因此日历 / 交易日计数 / 逐 symbol 前收必须保留。
- ``post_cutoff_universe``（2026-12-02/03/04/07）：固定历史截止日之后的
  全市场或扩展成员宇宙，同样不得进入回测/regime 默认读取。
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

import polars as pl

from app.backtest import engine as engine_module
from app.backtest.engine import BacktestEngine
from app.data_quality.kline_partitions import (
    FULL_MARKET_SNAPSHOT_PARTITIONS,
    NON_TRADING_DAY_PARTITIONS,
    POST_CUTOFF_UNIVERSE_PARTITIONS,
    quarantined_dates,
)
from app.services import regime_builder
from app.services.sector_rotation import _prev_daily_close
from app.tickflow.repository import _parquet_view_sql

_QUARANTINED = {d.isoformat() for d in quarantined_dates("kline_daily")}
_NON_TRADING = {entry.date.isoformat() for entry in NON_TRADING_DAY_PARTITIONS}
_SNAPSHOTS = {entry.date.isoformat() for entry in FULL_MARKET_SNAPSHOT_PARTITIONS}
_POST_CUTOFF = {
    entry.date.isoformat() for entry in POST_CUTOFF_UNIVERSE_PARTITIONS
}


def _write_partition(directory: Path, day: str, symbols: list[str], close: float = 10.0) -> None:
    part = directory / f"date={day}"
    part.mkdir(parents=True)
    pl.DataFrame(
        {
            "symbol": symbols,
            "date": [date.fromisoformat(day)] * len(symbols),
            "open": [close] * len(symbols),
            "high": [close] * len(symbols),
            "low": [close] * len(symbols),
            "close": [close] * len(symbols),
            "volume": [1] * len(symbols),
            "amount": [1.0] * len(symbols),
            "consecutive_limit_ups": [0] * len(symbols),
        },
        schema_overrides={"date": pl.Date},
    ).write_parquet(part / "part.parquet")


class _Store:
    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir


class _Repo:
    def __init__(self, data_dir: Path) -> None:
        self.store = _Store(data_dir)


class _RepoNoCache(_Repo):
    def get_enriched_range(self, *args, **kwargs):  # pragma: no cover - 本测试不命中缓存
        raise AssertionError("columns is not None 时不应访问 enriched 缓存")


# ── 1. regime 可计算日集合 ──────────────────────────────────────────────


def test_enriched_date_set_excludes_all_quarantine(tmp_path: Path) -> None:
    enriched = tmp_path / "kline_daily_enriched"
    for day in ("2026-10-14", "2026-10-15", "2026-10-16", "2026-10-19", "2026-10-23"):
        _write_partition(enriched, day, ["000001.SZ"])

    dates = regime_builder.enriched_date_set(_Repo(tmp_path))

    assert {d.isoformat() for d in dates} == {"2026-10-14", "2026-10-23"}
    assert date(2026, 10, 15) not in dates


# ── 2. 前收：只跳过伪交易日，保留全市场快照 ──────────────────────────────


def test_prev_daily_close_skips_non_trading_day(tmp_path: Path) -> None:
    daily = tmp_path / "kline_daily"
    _write_partition(daily, "2026-10-14", ["000001.SZ", "600000.SH", "300750.SZ"])
    _write_partition(daily, "2026-10-15", ["002294.SZ"])  # 伪日：单行

    frame = _prev_daily_close(tmp_path, "2026-10-16")

    assert frame is not None
    # 修复前 prevs[-1] = 2026-10-15 → 只剩 1 行；修复后应回到 2026-10-14 的 3 行。
    assert frame.height == 3
    assert set(frame["_bare"].to_list()) == {"000001", "600000", "300750"}


def test_prev_daily_close_keeps_full_market_snapshot(tmp_path: Path) -> None:
    daily = tmp_path / "kline_daily"
    _write_partition(daily, "2026-10-16", [f"{i:06d}.SZ" for i in range(5)])

    frame = _prev_daily_close(tmp_path, "2026-10-19")

    assert frame is not None
    # 10-16 是真实交易日 → 必须保留（而不是跳回更早的分区）。
    assert frame.height == 5


# ── 3. 交易日历：只排除伪交易日 ──────────────────────────────────────────


def test_calendar_excludes_non_trading_day(monkeypatch, tmp_path: Path) -> None:
    from app.backtest import entry_inputs as entry_module

    monkeypatch.setattr(
        "tivelo_market_cn.presets.installed_calendar_presets", lambda: []
    )
    for table in ("kline_daily", "kline_daily_enriched"):
        _write_partition(tmp_path / table, "2026-10-14", ["000001.SZ"])
        _write_partition(tmp_path / table, "2026-10-15", ["002294.SZ"])
        _write_partition(tmp_path / table, "2026-10-16", ["000001.SZ"])

    source = entry_module.EntryInputData(tmp_path)
    source.set_scope(date(2026, 10, 1), date(2026, 10, 31), None)
    frame = source.calendar()

    days = sorted(frame["date"].to_list())
    assert date(2026, 10, 15) not in days
    assert days == [date(2026, 10, 14), date(2026, 10, 16)]
    by_day = dict(
        zip(frame["date"].to_list(), frame["previous_date"].to_list(), strict=True)
    )
    # 10-16 的前一交易日必须是 10-14，不能是伪日 10-15。
    assert by_day[date(2026, 10, 16)] == date(2026, 10, 14)


# ── 4. DuckDB 视图：股票族加隔离谓词，ETF 不加 ────────────────────────────


def test_parquet_view_sql_quarantines_stock_views_only() -> None:
    glob = "/tmp/never-read/**/*.parquet"
    for name in ("kline_daily", "kline_enriched"):
        sql = _parquet_view_sql(name, glob)
        assert "NOT IN" in sql
        for day in _QUARANTINED:
            assert day in sql
    for name in ("kline_index_daily", "kline_etf_daily", "kline_etf_enriched", "kline_minute"):
        assert "NOT IN" not in _parquet_view_sql(name, glob)


# ── 5. 回测 panel：stock 路径排除全市场快照 ───────────────────────────────


def test_load_panel_inner_filters_stock_quarantine(tmp_path: Path, monkeypatch) -> None:
    enriched = tmp_path / "kline_daily_enriched"
    _write_partition(enriched, "2026-10-14", ["000001.SZ"])
    _write_partition(enriched, "2026-10-15", ["002294.SZ"])
    _write_partition(enriched, "2026-10-19", [f"{i:06d}.SZ" for i in range(7)])
    _write_partition(enriched, "2026-10-23", ["000001.SZ"])

    monkeypatch.setattr(
        engine_module,
        "scan_enriched_parquet",
        lambda source, **kwargs: pl.scan_parquet(source),
    )
    engine = BacktestEngine(_RepoNoCache(tmp_path))
    frame = engine._load_panel_inner(
        None, date(2026, 10, 1), date(2026, 10, 31), columns=["close"]
    )

    assert not frame.is_empty(), "隔离过滤不应把整段数据清空"
    # 2026-10-15 是非交易日 -> 整日丢弃。
    # 2026-10-19 是真实交易日（全市场快照）-> 保留日期，宇宙收敛到最近正常
    # 分区(2026-10-14)的 symbol，而不是把整日丢掉（整日丢会在滚动窗口留空洞）。
    assert {d.isoformat() for d in frame["date"].to_list()} == {
        "2026-10-14",
        "2026-10-19",
        "2026-10-23",
    }
    snapshot = frame.filter(pl.col("date") == date(2026, 10, 19))
    assert snapshot.height == 1, "快照日必须收敛到 HS300 口径（7 行 -> 1 行，而不是整日消失）"
    assert snapshot["symbol"].to_list() == ["000001.SZ"]


def test_load_panel_inner_filters_post_cutoff_universe_snapshots(
    tmp_path: Path, monkeypatch
) -> None:
    enriched = tmp_path / "kline_daily_enriched"
    _write_partition(enriched, "2026-12-01", ["000001.SZ"])
    _write_partition(enriched, "2026-12-02", [f"{i:06d}.SZ" for i in range(7)])
    _write_partition(enriched, "2026-12-07", [f"{i:06d}.SZ" for i in range(5)])

    monkeypatch.setattr(
        engine_module,
        "scan_enriched_parquet",
        lambda source, **kwargs: pl.scan_parquet(source),
    )
    engine = BacktestEngine(_RepoNoCache(tmp_path))
    frame = engine._load_panel_inner(
        None, date(2026, 12, 1), date(2026, 12, 7), columns=["close"]
    )

    assert frame["date"].unique().to_list() == [date(2026, 12, 1)]


def test_regime_batch_filters_post_cutoff_universe_snapshots(tmp_path: Path) -> None:
    enriched = tmp_path / "kline_daily_enriched"
    _write_partition(enriched, "2026-12-01", ["000001.SZ"])
    _write_partition(enriched, "2026-12-02", [f"{i:06d}.SZ" for i in range(7)])
    _write_partition(enriched, "2026-12-07", [f"{i:06d}.SZ" for i in range(5)])

    frame = regime_builder._compute_batch(
        _Repo(tmp_path),
        enriched,
        pl.DataFrame(),
        None,
        date(2026, 12, 1),
        date(2026, 12, 7),
        0,
    )

    assert frame["date"].unique().to_list() == [date(2026, 12, 1)]


def test_quarantine_sets_are_consistent() -> None:
    """隔离集合必须与模块常量一致，防止测试与实现漂移。"""
    assert {"2026-10-15"} == _NON_TRADING
    assert {
        "2026-10-16",
        "2026-10-19",
        "2026-10-20",
        "2026-10-21",
        "2026-10-22",
    } == _SNAPSHOTS
    assert {"2026-12-02", "2026-12-03", "2026-12-04", "2026-12-07"} == _POST_CUTOFF
    assert _QUARANTINED == _NON_TRADING | _SNAPSHOTS | _POST_CUTOFF


def test_resolved_current_hs300_panel_keeps_only_real_sessions_and_members(tmp_path, monkeypatch):
    import pytest

    root = tmp_path / "kline_daily_enriched"
    _write_partition(root, "2026-10-14", ["A"])
    _write_partition(root, "2026-10-15", ["A"])
    for day in ("2026-10-16", "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-07"):
        _write_partition(root, day, ["A", "B", "OUTSIDE"])
    monkeypatch.setattr(engine_module, "scan_enriched_parquet", lambda src: pl.scan_parquet(src))
    engine = BacktestEngine(_RepoNoCache(tmp_path))
    start, end = date(2026, 10, 14), date(2026, 12, 7)
    args = (["A", "B"], start, end, ["close"])
    safe = engine.load_panel(*args)
    current = engine.load_panel(*args, current_hs300=True)
    assert current.height == 11
    assert set(current["symbol"]) == {"A", "B"}
    assert date(2026, 10, 15) not in current["date"]
    assert engine.load_panel(*args).equals(safe)
    assert safe.height == 2
    with pytest.raises(ValueError, match="HS300"):
        engine.load_panel(None, start, end, ["close"], current_hs300=True)
