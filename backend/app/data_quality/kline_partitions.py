"""K 线污染分区隔离 — 读取侧过滤，不改写任何磁盘字节。

背景（2026-12-04 实测）
------------------------
``data/kline_daily`` 与 ``data/kline_daily_enriched`` 的日期分区中，
有一部分分区的「宇宙口径」与正常 HS300 分区不一致：

- ``2026-10-15``：非交易日残留，仅 1 行 ``002294.SZ``（``quote_ts=null``）；
  ``data/kline_index_daily`` 无该分区，r526 名单当日 0 个成员。
- ``2026-10-16 / 19 / 20 / 21 / 22``：全市场快照，5563–5570 行，
  而正常分区只有 228–301 行（当前 HS300 名单）。
- ``2026-12-02 / 03 / 04``：研究截止日后的全市场快照（5574–5577 行）。
- ``2026-12-07``：研究截止日后的扩展成员快照（450 行，既非正常
  HS300 约 300 行宇宙，也非精确历史成员并集）。

后四日全部晚于固定历史研究截止日 ``2026-11-05``。它们仍保留在磁盘上，
但默认安全扫描必须排除，避免未来同步写入的分区回流到历史研究。

语义区分（关键）
----------------
这 5 个全市场快照**不是坏数据**：它们是全库唯一同时包含历史成分的完整 PIT
横截面（∩ 当前 300 名单 = 300；∩ r526 当日 PIT 成员 = 299/300/300/300/300）。
把它们删掉或过滤到当前 300 只会丢掉历史成分。

因此隔离语义是「**宇宙口径不一致，需显式 opt-in**」，不是「删除坏数据」：

- 默认 ``scan_kline_safe(...)`` 排除已登记的全部异常日期；
- 需要全市场横截面的下游必须显式 ``allow_quarantined=True``。

已知副作用：``kline_daily`` 的 2163 个分区里只有 ``2026-10-16`` 带 ``quote_ts``
列（多一列），其余 2162 个都是 8 列。这个 schema 异质性本身就是「不同写入路径」
的证据；扫描时用 ``missing_columns="insert" + extra_columns="ignore"`` 归一化。

硬红线
------
本模块**只提供读取侧过滤**，不提供任何删除/重写/移动分区的 API。
整树 manifest 哈希必须继续覆盖磁盘真实字节，不受本模块影响。
"""
from __future__ import annotations

import bisect
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import polars as pl

__all__ = [
    "FULL_MARKET_SNAPSHOT_PARTITIONS",
    "NON_TRADING_DAY_PARTITIONS",
    "NORMAL_ROW_BOUNDS",
    "POST_CUTOFF_UNIVERSE_PARTITIONS",
    "QUARANTINED",
    "QuarantinedPartition",
    "invariant_violations",
    "is_quarantined",
    "non_trading_day_filter",
    "normal_universe_symbols",
    "normalize_snapshot_universe",
    "partition_rows",
    "post_cutoff_universe_filter",
    "quarantine_filter",
    "quarantined_dates",
    "scan_kline_safe",
    "snapshot_dates",
]

# 实测正常分区行数区间为 228–301；留安全余量到 200–400。
NORMAL_ROW_BOUNDS: tuple[int, int] = (200, 400)

# 证据源（只读研究产物，不在本模块修改）。
_EVIDENCE_REF = "r579_kline_integrity_audit_2026-12-04_result.json"
_POST_CUTOFF_EVIDENCE_REF = (
    "2026-12-10-post-cutoff-kline-partition-anomalies.json"
)
_DISCOVERED_AT = date(2026, 12, 4)
_POST_CUTOFF_DISCOVERED_AT = date(2026, 12, 10)


@dataclass(frozen=True)
class QuarantinedPartition:
    """一个被隔离的日期分区及其证据。"""

    date: date
    kind: str
    reason: str
    discovered_at: date
    evidence_ref: str


NON_TRADING_DAY_PARTITIONS: tuple[QuarantinedPartition, ...] = (
    QuarantinedPartition(
        date=date(2026, 10, 15),
        kind="non_trading_day",
        reason=(
            "非交易日残留：kline_index_daily 无该分区；r526 当日 0 成员；"
            "单行 002294.SZ，quote_ts=null"
        ),
        discovered_at=_DISCOVERED_AT,
        evidence_ref=_EVIDENCE_REF,
    ),
)

FULL_MARKET_SNAPSHOT_PARTITIONS: tuple[QuarantinedPartition, ...] = (
    QuarantinedPartition(
        date=date(2026, 10, 16),
        kind="full_market_snapshot",
        reason="全市场快照 5570 行（正常约 300 行）；同时是唯一带 quote_ts 的 kline_daily 分区",
        discovered_at=_DISCOVERED_AT,
        evidence_ref=_EVIDENCE_REF,
    ),
    QuarantinedPartition(
        date=date(2026, 10, 19),
        kind="full_market_snapshot",
        reason="全市场快照 5563 行（正常约 300 行）",
        discovered_at=_DISCOVERED_AT,
        evidence_ref=_EVIDENCE_REF,
    ),
    QuarantinedPartition(
        date=date(2026, 10, 20),
        kind="full_market_snapshot",
        reason="全市场快照 5567 行（正常约 300 行）",
        discovered_at=_DISCOVERED_AT,
        evidence_ref=_EVIDENCE_REF,
    ),
    QuarantinedPartition(
        date=date(2026, 10, 21),
        kind="full_market_snapshot",
        reason="全市场快照 5566 行（正常约 300 行）",
        discovered_at=_DISCOVERED_AT,
        evidence_ref=_EVIDENCE_REF,
    ),
    QuarantinedPartition(
        date=date(2026, 10, 22),
        kind="full_market_snapshot",
        reason="全市场快照 5567 行（正常约 300 行）",
        discovered_at=_DISCOVERED_AT,
        evidence_ref=_EVIDENCE_REF,
    ),
)

# 固定历史研究截止日（2026-11-05）之后的非 HS300 宇宙分区。保留字节，
# 但默认读取排除；研究结果不得把这些未来分区回流到历史回测。
POST_CUTOFF_UNIVERSE_PARTITIONS: tuple[QuarantinedPartition, ...] = (
    QuarantinedPartition(
        date=date(2026, 12, 2),
        kind="full_market_snapshot",
        reason="研究截止日后的全市场快照 5574 行（正常约 300 行）",
        discovered_at=_POST_CUTOFF_DISCOVERED_AT,
        evidence_ref=_POST_CUTOFF_EVIDENCE_REF,
    ),
    QuarantinedPartition(
        date=date(2026, 12, 3),
        kind="full_market_snapshot",
        reason="研究截止日后的全市场快照 5575 行（正常约 300 行）",
        discovered_at=_POST_CUTOFF_DISCOVERED_AT,
        evidence_ref=_POST_CUTOFF_EVIDENCE_REF,
    ),
    QuarantinedPartition(
        date=date(2026, 12, 4),
        kind="full_market_snapshot",
        reason="研究截止日后的全市场快照 5577 行（正常约 300 行）",
        discovered_at=_POST_CUTOFF_DISCOVERED_AT,
        evidence_ref=_POST_CUTOFF_EVIDENCE_REF,
    ),
    QuarantinedPartition(
        date=date(2026, 12, 7),
        kind="extended_membership_snapshot",
        reason="研究截止日后的扩展成员快照 450 行（非正常 HS300 约 300 行宇宙，也非精确历史成员并集）",
        discovered_at=_POST_CUTOFF_DISCOVERED_AT,
        evidence_ref=_POST_CUTOFF_EVIDENCE_REF,
    ),
)

QUARANTINED: tuple[QuarantinedPartition, ...] = (
    NON_TRADING_DAY_PARTITIONS
    + FULL_MARKET_SNAPSHOT_PARTITIONS
    + POST_CUTOFF_UNIVERSE_PARTITIONS
)

# 调用别名 → 磁盘目录名。两表的异常分区集合与行数逐项一致，共用同一份清单。
_TABLE_DIRS: dict[str, str] = {
    "kline_daily": "kline_daily",
    "kline_daily_enriched": "kline_daily_enriched",
    "kline_enriched": "kline_daily_enriched",
}

SUPPORTED_TABLES: tuple[str, ...] = tuple(sorted(_TABLE_DIRS))


def _table_dir(table: str) -> str:
    """把调用别名解析为磁盘目录名；未知表名直接 raise，避免静默放行。"""
    try:
        return _TABLE_DIRS[table]
    except KeyError:
        raise ValueError(
            f"unsupported kline table: {table!r}; expected one of {SUPPORTED_TABLES}"
        ) from None


def quarantined_dates(table: str = "kline_daily_enriched") -> tuple[date, ...]:
    """返回该表需要隔离的日期（两表清单相同）。未知表名直接 raise。"""
    _table_dir(table)
    return tuple(entry.date for entry in QUARANTINED)


def is_quarantined(day: date, table: str = "kline_daily_enriched") -> bool:
    """``day`` 是否属于隔离日期。未知表名直接 raise。"""
    return day in quarantined_dates(table)


def quarantined_partitions(table: str = "kline_daily_enriched") -> tuple[QuarantinedPartition, ...]:
    """返回该表的隔离分区元数据（含 kind / reason / evidence_ref）。"""
    _table_dir(table)
    return QUARANTINED


def quarantine_filter(table: str = "kline_daily_enriched") -> pl.Expr:
    """``~pl.col("date").is_in(...)``，可与其他过滤条件组合。"""
    return ~pl.col("date").is_in(list(quarantined_dates(table)))


def non_trading_day_filter(table: str = "kline_daily_enriched") -> pl.Expr:
    """排除非交易日残留和截止日后的非 HS300 宇宙分区。

    为什么必须分两档（2026-12-05 实测）
    ----------------------------------
    全市场快照的 5 个日期是**真实交易日**（``kline_index_daily`` 有对应分区）。
    若把它们与 ``2026-10-15`` 一起整日丢弃，滚动窗口会出现空洞：

        warmup=40d 窗口 2026-09-26 .. 2026-11-05
          丢弃 6 个日期 → 只剩 18 个 session
          ma20 需要 >= 20 个 session → 全部为 null
          regime ``above_ma20_pct`` 从存档的 0.6667 退化为 None

    因此：非交易日整日丢弃；快照日保留日期、再用
    :func:`normalize_snapshot_universe` 按相邻正常分区收敛代码集合。

    2026-12-10 补充：``POST_CUTOFF_UNIVERSE_PARTITIONS`` 是截止日后的全市场或
    扩展成员宇宙，不属于冻结 HS300 研究历史，因此也在此整日排除。回测引擎和
    regime 主路径已经调用本谓词；新增过滤不改变其代码字节或历史 runtime bundle。
    """
    _table_dir(table)
    excluded = [
        *(entry.date for entry in NON_TRADING_DAY_PARTITIONS),
        *(entry.date for entry in POST_CUTOFF_UNIVERSE_PARTITIONS),
    ]
    return ~pl.col("date").is_in(excluded)


def post_cutoff_universe_filter(table: str = "kline_daily_enriched") -> pl.Expr:
    """排除固定历史截止日之后已登记的非 HS300 宇宙分区。

    这些日期是真实交易日，但对应全市场或历史成员并集口径。回测和 regime
    不能把它们整日保留后只做普通快照收敛，因为它们不属于截止日前的冻结
    HS300 研究宇宙。未知表名直接 raise，避免把谓词静默用于其他资产表。
    """
    _table_dir(table)
    return ~pl.col("date").is_in(
        [entry.date for entry in POST_CUTOFF_UNIVERSE_PARTITIONS]
    )


def snapshot_dates(table: str = "kline_daily_enriched") -> tuple[date, ...]:
    """全市场快照日（真实交易日，但宇宙口径是全市场）。未知表名直接 raise。"""
    _table_dir(table)
    return tuple(entry.date for entry in FULL_MARKET_SNAPSHOT_PARTITIONS)


def normal_universe_symbols(
    table: str, data_dir: Path, *, anchor: date
) -> tuple[str, ...]:
    """取 ``anchor`` 之前最近的正常分区代码集合，无可用分区时再向后查找。

    补数后同一分区可包含已调出的股票。当前 HS300 名单由成分服务独立解析。
    正常分区 = 不在隔离清单内、且行数落在 :data:`NORMAL_ROW_BOUNDS`。
    从 ``anchor`` 出发逐日向外走（先向前、再向后），只读少数分区的 parquet
    元数据 —— 不做全表 2163 次 ``partition_rows``。小样本夹具里若没有任何
    分区满足行数区间，则回退到最近的「非隔离」分区，避免整段读取报错。
    """
    directory = Path(data_dir) / _table_dir(table)
    quarantined = set(quarantined_dates(table))
    low, high = NORMAL_ROW_BOUNDS

    entries: list[tuple[date, Path]] = []
    for part in sorted(directory.glob("date=*/part.parquet")):
        try:
            day = date.fromisoformat(part.parent.name.removeprefix("date="))
        except ValueError:
            continue
        if day in quarantined:
            continue
        entries.append((day, part))
    if not entries:
        raise FileNotFoundError(
            f"no normal kline partition available to derive the HS300 universe for {anchor}"
        )

    days = [entry[0] for entry in entries]
    idx = bisect.bisect_right(days, anchor) - 1
    walk: list[tuple[date, Path]] = []
    i = idx
    while i >= 0:
        walk.append(entries[i])
        i -= 1
    i = idx + 1
    while i < len(entries):
        walk.append(entries[i])
        i += 1

    chosen: tuple[date, Path] | None = None
    for _day, part in walk:
        if low <= partition_rows(part.parent) <= high:
            chosen = (_day, part)
            break
    if chosen is None:
        chosen = walk[0]  # 回退：最近的「非隔离」分区

    symbols = (
        pl.scan_parquet(chosen[1])
        .select("symbol")
        .unique()
        .collect()["symbol"]
        .to_list()
    )
    return tuple(sorted(symbols))


def normalize_snapshot_universe(
    df: pl.DataFrame,
    table: str,
    data_dir: Path,
) -> pl.DataFrame:
    """按相邻正常分区裁剪全市场快照日的 symbol，保留交易日期。

    非快照日原样保留。``data_dir`` 是扩展数据根（``.../data``），
    必须由调用方提供 —— 该函数不猜测目录。
    """
    if df.is_empty() or "date" not in df.columns or "symbol" not in df.columns:
        return df
    snaps = set(snapshot_dates(table))
    present = {day for day in df["date"].unique().to_list() if day in snaps}
    if not present:
        return df
    # Build one predicate instead of materializing a non-snapshot frame plus
    # one filtered frame per snapshot day and concatenating them.  Apart from
    # lowering the peak RSS for long backtest panels, a single filter preserves
    # the caller's established symbol/date ordering.
    keep = ~pl.col("date").is_in(sorted(present))
    for day in sorted(present):
        universe = normal_universe_symbols(table, data_dir, anchor=day)
        keep = keep | (
            (pl.col("date") == day) & pl.col("symbol").is_in(list(universe))
        )
    return df.filter(keep)


def scan_kline_safe(
    table: str,
    data_dir: Path,
    *,
    allow_quarantined: bool = False,
) -> pl.LazyFrame:
    """安全扫描入口。

    默认排除 ``QUARANTINED`` 里的已登记日期；``allow_quarantined=True`` 显式取回
    全市场快照（下沉到 PIT 重建等确实需要完整横截面的场景）。

    只读取 ``part.parquet``，不改写任何字节。
    """
    directory = Path(data_dir) / _table_dir(table)
    parts = sorted(directory.glob("date=*/part.parquet"))
    if not parts:
        raise FileNotFoundError(f"no kline partitions under {directory}")

    # kline_daily 的 2026-10-16 多一个 quote_ts 列；用 insert/ignore 归一化。
    # 物理 date 列已实测与分区名逐项一致，故关闭 hive 推断避免歧义。
    frame = pl.scan_parquet(
        parts,
        missing_columns="insert",
        extra_columns="ignore",
        hive_partitioning=False,
    )
    if allow_quarantined:
        return frame
    return frame.filter(quarantine_filter(table))


def partition_rows(partition_dir: Path) -> int:
    """单分区行数。走 parquet 元数据，不加载全部列。"""
    path = Path(partition_dir) / "part.parquet"
    if not path.is_file():
        raise FileNotFoundError(f"partition file missing: {path}")
    return int(pl.scan_parquet(path).select(pl.len().alias("rows")).collect().item())


def invariant_violations(data_dir: Path, table: str) -> list[tuple[str, int]]:
    """返回「行数越界且不在隔离清单」的分区 ``(date_iso, rows)``。

    正常情况下必须返回空列表。新增污染分区会立刻在此暴露 —— 这是测试锚点，
    防止把清单硬编码成固定小集合而忽略磁盘真实状态。
    """
    directory = Path(data_dir) / _table_dir(table)
    quarantined = set(quarantined_dates(table))
    low, high = NORMAL_ROW_BOUNDS
    violations: list[tuple[str, int]] = []
    for part in sorted(directory.glob("date=*/part.parquet")):
        try:
            day = date.fromisoformat(part.parent.name.removeprefix("date="))
        except ValueError:  # 分区名不是 ISO 日期 → 本身就是异常，照常报出
            violations.append((part.parent.name.removeprefix("date="), -1))
            continue
        rows = partition_rows(part.parent)
        if low <= rows <= high:
            continue
        if day in quarantined:
            continue
        violations.append((day.isoformat(), rows))
    return violations
