"""底层存储路径、原子写入与窗口工具函数。"""
from __future__ import annotations

import logging
import os
import time
from datetime import date
from pathlib import Path

import polars as pl
from tivelo_data.legacy.repository_files import PARTITION_PUBLICATION_PENDING

from app.data_quality.kline_partitions import quarantined_dates
from app.parquet import date_partition_dirs

logger = logging.getLogger(__name__)

# GH #480: 后台 warmup 因世代漂移被丢弃时的有界重建上限。
_ENRICHED_WARMUP_MAX_ATTEMPTS = 3
_ENRICHED_WARMUP_PUBLISH_WAIT_SECONDS = 5.0

# 盘中递推状态的最长窗口 (交易日): MA60 部分和 tail(59)、60 日动量 tail(60)
_LIVE_AGG_WINDOW_BARS = 60


# 只有这两张股票族视图对应的磁盘目录含 6 个污染分区。指数/ETF/分钟表无污染,
# 因此不施加隔离谓词 (也不在 kline_partitions.SUPPORTED_TABLES 白名单内)。
_QUARANTINED_VIEW_TABLES = {
    "kline_daily": "kline_daily",
    "kline_enriched": "kline_daily_enriched",
}

DAILY_VIEW_DIRECTORIES = {
    "kline_daily": "kline_daily",
    "kline_enriched": "kline_daily_enriched",
    "kline_index_daily": "kline_index_daily",
    "kline_index_enriched": "kline_index_enriched",
    "kline_etf_daily": "kline_etf_daily",
    "kline_etf_enriched": "kline_etf_enriched",
}


def _quarantine_sql_predicate(table: str) -> str:
    literals = ", ".join(f"DATE '{day.isoformat()}'" for day in quarantined_dates(table))
    return f"date NOT IN ({literals})"


def _parquet_view_sql(name: str, glob: str) -> str:
    # DuckDB cannot bind parameters in CREATE VIEW.
    literal = glob.replace("'", "''")
    # Legacy date partitions may contain both the canonical part.parquet and
    # retired shards after an interrupted merge. A daily table has one logical
    # row per (symbol, date), so prefer the canonical file and suppress duplicate
    # rows at the view boundary. Minute and dimension tables retain every row.
    source = f"read_parquet('{literal}', union_by_name=true, filename=true)"
    if name in DAILY_VIEW_DIRECTORIES:
        pending = literal.removesuffix("**/*.parquet") + f"date=*/{PARTITION_PUBLICATION_PENDING}"
        body = (
            "SELECT * EXCLUDE (__partition_row, filename) FROM ("
            "SELECT *, row_number() OVER ("
            "PARTITION BY symbol, date ORDER BY "
            "CASE WHEN filename LIKE '%/part.parquet' THEN 1 ELSE 0 END DESC, "
            "filename DESC"
            ") AS __partition_row FROM " + source +
            ") WHERE __partition_row = 1 AND CASE "
            f"WHEN EXISTS (SELECT 1 FROM glob('{pending}')) "
            "THEN error('日分区发布尚未完成') ELSE TRUE END"
        )
    else:
        body = f"SELECT * EXCLUDE (filename) FROM {source}"
    table = _QUARANTINED_VIEW_TABLES.get(name)
    if table is not None:
        body = f"SELECT * FROM ({body}) WHERE {_quarantine_sql_predicate(table)}"
    return f"CREATE OR REPLACE VIEW {name} AS {body}"

def replace_with_retry(src: Path, dst: Path, *, attempts: int = 10, delay_s: float = 0.5) -> None:
    """os.replace 的 Windows 读锁重试版。

    分区 parquet 的读端 (polars scan_parquet / DuckDB read_parquet 视图) 在扫描进行
    期间持有句柄; Windows 不允许替换"仍被读端打开"的目标文件 (PermissionError,
    WinError 5), Linux 的 inode 交换语义则无此限制。读端扫描通常亚秒级完成,
    短退避重试即可穿过并发读窗口; attempts 次仍被占用则原样抛出, 由上层记录失败。
    """
    last: PermissionError | None = None
    for i in range(attempts):
        try:
            src.replace(dst)
            if i:
                logger.info("parquet replace succeeded after %d blocked attempt(s): %s", i, dst)
            return
        except PermissionError as e:
            last = e
            if i == 0:
                logger.warning(
                    "parquet replace blocked by concurrent reader, retrying (total <= %.1fs): %s",
                    attempts * delay_s, dst,
                )
            if i < attempts - 1:
                time.sleep(delay_s)
    raise last  # type: ignore[misc]  # attempts >= 1 时 last 必已赋值

def enriched_dirname(asset_type: str) -> str:
    """asset_type → enriched parquet 目录名。ETF 走独立目录, 其余(stock)用日K enriched。"""
    return {"stock": "kline_daily_enriched", "etf": "kline_etf_enriched", "index": "kline_index_enriched"}[asset_type]

def daily_dirname(asset_type: str) -> str:
    return {"stock": "kline_daily", "etf": "kline_etf_daily", "index": "kline_index_daily"}[asset_type]

def enriched_partition_dates(
    data_dir: Path, asset_type: str, start: date | None = None, end: date | None = None,
) -> list[date]:
    """枚举已发布策略行情文件的日期，不扫描行情行。"""
    partitions = date_partition_dirs(data_dir / enriched_dirname(asset_type), start=start, end=end)
    return [date.fromisoformat(partition.name[5:]) for partition in partitions]

def _live_agg_window_start(dates: pl.Series, latest: date, calendar_start: date) -> date:
    """盘中递推历史窗口起点: 自然日起点与「最近 60 个交易日」起点取较早者。

    自然日 90 天通常含 62~65 个交易日, 但春节/国庆长假前后只有 57~59 个,
    tail(59)/tail(60) 会取到残缺窗口 (与 get_enriched_history 按交易日计数同理)。
    """
    trading = dates.filter(dates <= latest).unique().sort()
    if trading.len() >= _LIVE_AGG_WINDOW_BARS:
        return min(calendar_start, trading[-_LIVE_AGG_WINDOW_BARS])
    return calendar_start

def _last_available_rows(df: pl.DataFrame, cutoff: date) -> pl.DataFrame:
    """从已按 symbol/date 排序的数据中取每只标的最后一条有效状态。"""
    if df.is_empty():
        return df
    return (
        df.filter(pl.col("date") <= cutoff)
        .group_by("symbol", maintain_order=True)
        .last()
    )

def _read_concurrency_env() -> int:
    """DuckDB 并发读上限 (默认 3)。

    并发扫描各自持有缓冲, 上限过高会推高峰值内存 (#516 同因); 1 = 恢复
    完全串行的旧行为。
    """
    try:
        value = int(os.environ.get("TICK_DUCKDB_READ_CONCURRENCY", "3"))
    except ValueError:
        return 3
    return min(max(value, 1), 16)
