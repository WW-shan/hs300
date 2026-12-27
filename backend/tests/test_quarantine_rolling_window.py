"""滚动窗口回归锚点 — 全市场快照日是真实交易日，必须保留日期、只收敛宇宙。

背景（2026-12-05 实测）
------------------------
把 6 个隔离日期**整日丢弃**会让滚动窗口出现空洞：

    warmup=40d 窗口 2026-09-26 .. 2026-11-05
      丢弃 6 个 → 只剩 18 个 session
      ma20 需要 >= 20 个 → 全部 null
      regime ``above_ma20_pct`` 从存档 0.6667 退化为 None

正确语义：``2026-10-15``（非交易日）整日丢弃；5 个全市场快照日
（``2026-10-16/19/20/21/22``，``kline_index_daily`` 有对应分区）**保留日期**，
按最近正常分区的代码集合裁剪。历史行情可包含现已调出的股票。
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

import polars as pl
import pytest

from app.data_quality.kline_partitions import (
    non_trading_day_filter,
    normal_universe_symbols,
    normalize_snapshot_universe,
    snapshot_dates,
)

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
ENRICHED = DATA / "kline_daily_enriched"

SNAPSHOTS = (
    date(2026, 10, 16),
    date(2026, 10, 19),
    date(2026, 10, 20),
    date(2026, 10, 21),
    date(2026, 10, 22),
)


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
        },
        schema_overrides={"date": pl.Date},
    ).write_parquet(part / "part.parquet")


# ── 1. 过滤谓词：丢伪交易日和截止日后异常宇宙，不丢已登记真实快照 ─────────


def test_non_trading_day_filter_drops_fake_and_post_cutoff_universe_days() -> None:
    df = pl.DataFrame(
        {
            "date": [
                date(2026, 10, 15),
                date(2026, 10, 16),
                date(2026, 10, 19),
                date(2026, 10, 23),
                date(2026, 12, 2),
                date(2026, 12, 7),
            ],
            "symbol": ["002294.SZ"] * 6,
        },
        schema_overrides={"date": pl.Date},
    )

    kept = df.filter(non_trading_day_filter("kline_daily_enriched"))

    assert {d.isoformat() for d in kept["date"].to_list()} == {
        "2026-10-16",
        "2026-10-19",
        "2026-10-23",
    }
    assert snapshot_dates("kline_daily_enriched") == SNAPSHOTS


# ── 2. 宇宙收敛：快照日裁到最近正常分区的 symbol 集合 ─────────────────────


def test_normalize_snapshot_universe_compresses_to_normal_universe(tmp_path: Path) -> None:
    enriched = tmp_path / "kline_daily_enriched"
    _write_partition(enriched, "2026-10-14", ["000001.SZ", "000002.SZ"])
    _write_partition(enriched, "2026-10-19", [f"{i:06d}.SZ" for i in range(7)])

    raw = pl.read_parquet(
        enriched / "date=2026-10-19" / "part.parquet", columns=["date", "symbol"]
    )
    out = normalize_snapshot_universe(raw, "kline_daily_enriched", tmp_path)

    assert out.height == 2, "7 只全市场快照必须收敛到最近正常分区的 2 只"
    assert sorted(out["symbol"].to_list()) == ["000001.SZ", "000002.SZ"]
    assert out["date"].unique().to_list() == [date(2026, 10, 19)]


def test_normalize_leaves_non_snapshot_days_untouched(tmp_path: Path) -> None:
    enriched = tmp_path / "kline_daily_enriched"
    _write_partition(enriched, "2026-10-14", ["000001.SZ", "600000.SH"])
    raw = pl.read_parquet(
        enriched / "date=2026-10-14" / "part.parquet", columns=["date", "symbol"]
    )

    out = normalize_snapshot_universe(raw, "kline_daily_enriched", tmp_path)

    assert out.equals(raw)


def test_normalize_preserves_input_order_across_snapshot_days(tmp_path: Path) -> None:
    enriched = tmp_path / "kline_daily_enriched"
    _write_partition(enriched, "2026-10-14", ["000001.SZ", "000002.SZ"])
    _write_partition(enriched, "2026-10-23", ["000001.SZ", "000002.SZ"])
    raw = pl.DataFrame(
        {
            "date": [date(2026, 10, 14), date(2026, 10, 19), date(2026, 10, 23)],
            "symbol": ["000001.SZ", "000001.SZ", "000001.SZ"],
        },
        schema_overrides={"date": pl.Date},
    )

    out = normalize_snapshot_universe(raw, "kline_daily_enriched", tmp_path)

    assert out.select("date").to_series().to_list() == raw["date"].to_list()


def test_normal_universe_falls_back_when_no_partition_in_bounds(tmp_path: Path) -> None:
    """小样本夹具里所有分区都低于 NORMAL_ROW_BOUNDS —— 必须回退而非报错。"""
    enriched = tmp_path / "kline_daily_enriched"
    _write_partition(enriched, "2026-10-14", ["000001.SZ"])

    symbols = normal_universe_symbols("kline_daily_enriched", tmp_path, anchor=date(2026, 10, 19))

    assert symbols == ("000001.SZ",)


# ── 3. 真实数据回归锚点 ──────────────────────────────────────────────────


@pytest.mark.skipif(not ENRICHED.exists(), reason="real enriched data absent")
def test_real_snapshot_uses_exact_previous_normal_symbols() -> None:
    previous = pl.read_parquet(ENRICHED / "date=2026-10-14/part.parquet", columns=["symbol"])
    expected = sorted(previous["symbol"].to_list())
    assert 300 <= len(expected) <= 400
    symbols = normal_universe_symbols(
        "kline_daily_enriched", DATA, anchor=date(2026, 10, 19)
    )
    assert list(symbols) == expected
    snapshot = pl.read_parquet(ENRICHED / "date=2026-10-19/part.parquet", columns=["date", "symbol"])
    actual = normalize_snapshot_universe(snapshot, "kline_daily_enriched", DATA)
    assert sorted(actual["symbol"].to_list()) == sorted(set(expected).intersection(snapshot["symbol"]))


@pytest.mark.skipif(not ENRICHED.exists(), reason="real enriched data absent")
def test_compute_batch_keeps_rolling_window_across_snapshot_gap() -> None:
    """回归锚点：修前 ma20 非空 = 0，修后必须 > 0 且 above_ma20_pct 回到存档量级。"""
    from app.services import regime_builder as rb
    from app.tickflow.repository import DataStore, KlineRepository

    repo = KlineRepository(DataStore(DATA))
    frame = rb._compute_batch(
        repo,
        ENRICHED,
        repo.get_instruments(),
        repo.get_historical_shares() if hasattr(repo, "get_historical_shares") else None,
        date(2026, 11, 5),
        date(2026, 11, 5),
        40,
    )

    assert frame.height > 0
    valid = frame.filter(pl.col("ma20").is_not_null() & (pl.col("ma20") > 0))
    assert valid.height > 0, "整日丢弃快照日会留下 18 session 空洞 -> ma20 全 null"
    above = valid.filter(pl.col("close") > pl.col("ma20")).height
    ratio = above / valid.height
    # 存档 2026-11-05 的 above_ma20_pct = 0.6667
    assert 0.60 <= ratio <= 0.72, f"above_ma20_pct 偏离存档量级: {ratio:.4f}"


@pytest.mark.skipif(not ENRICHED.exists(), reason="real enriched data absent")
def test_compute_batch_still_drops_fake_trading_day() -> None:
    from app.services import regime_builder as rb
    from app.tickflow.repository import DataStore, KlineRepository

    repo = KlineRepository(DataStore(DATA))
    frame = rb._compute_batch(
        repo,
        ENRICHED,
        repo.get_instruments(),
        repo.get_historical_shares() if hasattr(repo, "get_historical_shares") else None,
        date(2026, 10, 15),
        date(2026, 10, 16),
        5,
    )

    dates = {d.isoformat() for d in frame["date"].to_list()}
    assert "2026-10-15" not in dates, "伪交易日不得进入 regime 结果"
    assert "2026-10-16" in dates
