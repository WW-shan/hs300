"""历史股本解析。

财务股本在公告日与有效日均到达后生效，历史缺失时回退 instruments 最新流通股本。
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

import polars as pl

from app.data_quality.report_dates import report_day, with_announcement_date


def load_share_history(data_dir: Path) -> pl.DataFrame:
    """读取本地财务股本表；未同步或损坏时返回空表。"""
    path = data_dir / "financials" / "shares" / "part.parquet"
    if not path.exists():
        return pl.DataFrame()
    try:
        shares = pl.read_parquet(path, glob=False)
        if not {"symbol", "period_end", "float_shares"} <= set(shares.columns):
            return pl.DataFrame()
        return shares
    except (OSError, pl.exceptions.PolarsError):
        return pl.DataFrame()


def apply_historical_float_shares(
    rows: pl.DataFrame,
    shares: pl.DataFrame | None,
    *,
    today: date,
) -> pl.DataFrame:
    """为行情行解析有效流通股本。

    当日保留 rows.float_shares。历史日期选已公告的最近变动日，再取该日的最新公告。
    缺少可用股本或同一公告存在冲突时使用 rows.float_shares。
    """
    required = {"symbol", "date"}
    if (
        rows.is_empty()
        or not required <= set(rows.columns)
        or shares is None
        or shares.is_empty()
        or not {"symbol", "period_end", "float_shares"} <= set(shares.columns)
    ):
        return rows

    # 股本变更既不能在公告前生效，也不能在约定的解禁/变更日之前生效。
    # 两个日期都必须有效；缺失任一日期的记录直接丢弃，避免 period_end 回退泄漏。
    shares = with_announcement_date(shares)
    if "announce_date" not in shares.columns:
        return rows
    announced = pl.col("_share_announce_date")
    effective = pl.col("_share_period_end")
    count = pl.col("_historical_float_shares")

    history = (
        shares
        .select(
            pl.col("symbol").cast(pl.Utf8),
            report_day("announce_date").alias("_share_announce_date"),
            report_day("period_end").alias("_share_period_end"),
            pl.col("float_shares").cast(pl.Float64, strict=False).alias("_historical_float_shares"),
        )
        .filter(
            pl.col("symbol").is_not_null()
            & announced.is_not_null()
            & effective.is_not_null()
            & count.is_finite()
            & (count > 0)
        )
        # 同日冲突保留空值，防止 asof 越过该公告继续沿用旧版本。
        .group_by("symbol", effective, announced)
        .agg(pl.when(count.min() == count.max()).then(count.first()).alias("_historical_float_shares"))
        .with_columns(pl.max_horizontal(announced, effective).alias("_share_available_date"))
        .sort(["symbol", "_share_available_date", "_share_period_end", "_share_announce_date"])
        .unique(subset=["symbol", "_share_available_date"], keep="last", maintain_order=True)
        # 较早变动日的迟发公告不能覆盖已经生效的较新变动。
        .filter(effective == effective.cum_max().over("symbol"))
    )
    if history.is_empty():
        return rows

    # 老维表可能只有标的代码。历史记录仍可生效，无可用历史及当日继续留空。
    if "float_shares" not in rows.columns:
        rows = rows.with_columns(pl.lit(None, dtype=pl.Float64).alias("float_shares"))
    resolved = (
        rows
        .with_row_index("_share_row_order")
        .with_columns(
            pl.col("symbol").cast(pl.Utf8),
            pl.col("date").cast(pl.Date, strict=False).alias("_share_trade_date"),
        )
        .sort(["symbol", "_share_trade_date"])
        .join_asof(
            history,
            left_on="_share_trade_date",
            right_on="_share_available_date",
            by="symbol",
            strategy="backward",
            check_sortedness=False,
        )
        .with_columns(
            pl.when(pl.col("_share_trade_date") == pl.lit(today))
            .then(pl.col("float_shares"))
            .otherwise(
                pl.coalesce("_historical_float_shares", "float_shares")
            )
            .alias("float_shares")
        )
        .sort("_share_row_order")
    )
    return resolved.drop(
        "_share_row_order",
        "_share_trade_date",
        "_share_available_date",
        "_share_announce_date",
        "_share_period_end",
        "_historical_float_shares",
    )
