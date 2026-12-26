"""分钟 K 分区查询、复权投影与图表预热版本。"""
from __future__ import annotations

import logging
import time
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

import polars as pl

from app.backtest.native_minute import partition_engine
from app.parquet import parquet_glob
from app.polars_guard import guarded_collect
from app.services.minute_adjust import apply_minute_adjustment, minute_basis_is_raw

logger = logging.getLogger(__name__)
MINUTE_KEYS = ["symbol", "datetime"]
MINUTE_BAR_COLUMNS = [*MINUTE_KEYS, "open", "high", "low", "close", "volume", "amount"]


class PendingStockMinutes(NamedTuple):
    day: date
    raw_basis: bool
    bars: pl.DataFrame
    version: int


def merge_minute_rows(existing: pl.DataFrame, incoming: pl.DataFrame) -> pl.DataFrame:
    """Upsert by trading symbol and wall-clock minute, preserving unaffected symbols."""
    if incoming.is_empty():
        return existing
    if existing.is_empty():
        return incoming.unique(subset=MINUTE_KEYS, keep="last")
    touched = pl.col("symbol").is_in(incoming["symbol"].unique().to_list())
    updated = pl.concat([existing.filter(touched), incoming], how="diagonal_relaxed")
    return pl.concat(
        [existing.filter(~touched), updated.unique(subset=MINUTE_KEYS, keep="last")],
        how="diagonal_relaxed",
    )


def read_minute_partition(path: Path, columns: list[str], pending: pl.DataFrame | None) -> pl.DataFrame:
    """Read projected raw bars for intraday aggregates, overlaying buffered rows."""
    if pending is None or pending.is_empty():
        return pl.read_parquet(path, glob=False, columns=columns)
    live = pending.select(c for c in columns if c in pending.columns)
    if not path.is_file():
        return live
    return merge_minute_rows(pl.read_parquet(path, glob=False, columns=columns), live)


def _validate_minute_partition(path: Path, day: date, *, full_session: bool = False) -> None:
    """Check the market partition before symbol pushdown can mask a missing session."""
    import pyarrow.parquet as pq

    try:
        with pq.ParquetFile(path) as part:
            meta = part.metadata
            names = part.schema.names
            if not meta.num_rows or not set(MINUTE_BAR_COLUMNS[:6]).issubset(names):
                raise ValueError("空分区或缺少分钟行情列")
            if full_session:
                # 全时段核验同时检查日期和空值，旧文件缺少统计量时也只扫描一次。
                stat = path.stat()
                _validate_minute_session_coverage(path, day, stat.st_mtime_ns, stat.st_size, stat.st_ino)
                return
            idx = names.index("datetime")
            for group in range(meta.num_row_groups):
                stats = meta.row_group(group).column(idx).statistics
                if stats is None or not stats.has_min_max or not stats.has_null_count:
                    # Older writers may omit statistics. Only read the timestamp column then.
                    times = pl.read_parquet(path, glob=False, columns=["datetime"])["datetime"]
                    if times.null_count() or times.min().date() != day or times.max().date() != day:
                        raise ValueError("分钟时间与交易日不一致")
                    break
                if stats.null_count or stats.min.date() != day or stats.max.date() != day:
                    raise ValueError("分钟时间与交易日不一致")

    except Exception as exc:
        raise ValueError(f"{day} 分钟 K 分区缺失或无效") from exc


@lru_cache(maxsize=2048)
def _validate_minute_session_coverage(
    path: Path, day: date, modified_ns: int, size: int, inode: int,
) -> None:
    """Validate market-wide sessions once for each immutable partition revision."""
    from app.services.minute_gaps import FULL_DAY_BARS, session_bars

    stamp = pl.col("datetime")
    # 全市场通常有上百万行，但只有约 240 个不同时间戳。
    times = pl.scan_parquet(path, glob=False, hive_partitioning=False).select(stamp.unique())
    summary = guarded_collect(times.select(
        stamp.is_null().any().alias("has_null"),
        (stamp != stamp.dt.truncate("1m")).any().alias("off_minute"),
        stamp.dt.date().min().alias("first_day"),
        stamp.dt.date().max().alias("last_day"),
        session_bars(FULL_DAY_BARS).alias("covered"),
    ), engine="streaming")
    current = path.stat()
    if (modified_ns, size, inode) != (current.st_mtime_ns, current.st_size, current.st_ino):
        raise ValueError("分钟分区在核验过程中已更新，请重试")
    row = summary.row(0, named=True)
    if row["has_null"] or row["off_minute"] or row["first_day"] != day or row["last_day"] != day:
        raise ValueError("分钟时间与交易日不一致")
    if row["covered"] != FULL_DAY_BARS:
        raise ValueError("分钟分区未覆盖完整早盘和午后交易时段")


class MinuteQueryMixin:
    def stage_stock_minutes(self, day: date, incoming: pl.DataFrame, raw_basis: bool) -> None:
        """Keep only not-yet-persisted bars. Writers hold the repository write lock."""
        pending = self._pending_stock_minutes
        old = (
            pending.bars if pending is not None and pending.day == day and pending.raw_basis == raw_basis
            else pl.DataFrame()
        )
        bars = merge_minute_rows(old, incoming)
        self._pending_stock_minutes = PendingStockMinutes(day, raw_basis, bars, time.monotonic_ns())

    def invalidate_live_minute_cache(self) -> None:
        """Discard pre-clear/migration results, including requests still fetching them."""
        self._pending_stock_minutes = None
        self._minute_reset_version += 1

    def get_pending_stock_minutes(self, day: date) -> pl.DataFrame:
        pending = self._pending_stock_minutes
        if pending is None or pending.day != day or pending.raw_basis != minute_basis_is_raw(self.store.data_dir):
            return pl.DataFrame()
        return pending.bars

    def _pending_minutes_in_range(self, asset_type: str, start: date, end: date) -> pl.DataFrame:
        pending = self._pending_stock_minutes
        if asset_type != "stock" or pending is None or not start <= pending.day <= end:
            return pl.DataFrame()
        return self.get_pending_stock_minutes(pending.day)

    def chart_history_version(
        self, timeframe: str, asset_type: str, symbol: str, start: date, end: date,
    ) -> tuple | None:
        """Version a bounded chart warmup without scanning historical quotes.

        Daily warmup follows the enriched generation. Minute warmup depends on
        minute partitions, factors and the raw-basis marker. Legacy symbol
        partitions remain readable through the uncached path.
        """
        from datetime import timedelta

        root = self.store.data_dir
        if timeframe == "daily":
            return str(root.resolve()), self.get_matrix_data_generation(asset_type)

        def stamp(path: Path):
            try:
                stat = path.stat()
                return str(path), stat.st_mtime_ns, stat.st_size
            except FileNotFoundError:
                return str(path), None

        try:
            base = self._minute_dir_for(asset_type)
            if (base / f"symbol={symbol}").exists():
                return None
            parts = tuple(
                stamp(base / f"date={(start + timedelta(days=i)).isoformat()}" / "part.parquet")
                for i in range((end - start).days + 1)
            )
            factors = root / ("adj_factor_etf" if asset_type == "etf" else "adj_factor")
            pending = self._pending_stock_minutes
            version = pending.version if asset_type == "stock" and pending and start <= pending.day <= end else None
            return (
                str(root.resolve()),
                minute_basis_is_raw(root),
                parts,
                version,
                tuple(stamp(path) for path in sorted(factors.glob("*.parquet"))),
            )
        except OSError as exc:
            logger.warning("分时指标预热版本不可用，跳过历史缓存: %s", exc.strerror or type(exc).__name__)
            return None

    def _minute_dir_for(self, asset_type: str) -> Path:
        return self.store.data_dir / ("kline_etf_minute" if asset_type == "etf" else "kline_minute")

    def validate_minute_partitions(self, dates: list[date], asset_type: str) -> None:
        """按市场分区预检回放日期，不受标的过滤或盘中未落盘数据影响。"""
        base = self._minute_dir_for(asset_type)
        for day in dates:
            _validate_minute_partition(base / f"date={day.isoformat()}" / "part.parquet", day)

    def validate_minute_market_sessions(self, dates: list[date], asset_type: str) -> None:
        """严格回测前核实市场分区覆盖完整的早盘和午后交易时段。"""
        base = self._minute_dir_for(asset_type)
        for day in dates:
            _validate_minute_partition(
                base / f"date={day.isoformat()}" / "part.parquet", day, full_session=True,
            )

    def _minute_glob_for(self, asset_type: str) -> str:
        return parquet_glob(self._minute_dir_for(asset_type))

    def _maybe_adjust_minute(self, df: pl.DataFrame, asset_type: str) -> pl.DataFrame:
        """原始基准标记开启时应用读取时复权投影 (services/minute_adjust 三层架构)。

        标记未开启 (存量未迁移) 原样返回, 行为与旧版逐字节一致; 投影异常也按原样
        返回 (fail-open, 与日K缺因子语义一致), 不让复权层破坏数据可用性。
        """
        if df.is_empty() or not minute_basis_is_raw(self.store.data_dir):
            return df
        try:
            return apply_minute_adjustment(df, self.store.data_dir, asset_type)
        except Exception as e:  # noqa: BLE001 — 记录读取或投影错误，保留原有降级语义
            logger.warning("分钟复权投影失败, 按原始数据返回: %s", e)
            return df

    def _minute_partition_path(self, asset_type: str, trade_date: date) -> str | None:
        """单日分钟K分区文件路径; 不存在 (含存量未迁移的旧 symbol= 分区) 返回 None。"""
        path = self._minute_dir_for(asset_type) / f"date={trade_date.isoformat()}" / "part.parquet"
        return str(path) if path.exists() else None

    def get_minute(
        self,
        symbol: str,
        trade_date: date,
        asset_type: str = "stock",
    ) -> pl.DataFrame:
        """分钟K查询 — 优先直读当日分区文件 (免全树 footer IO), 分区缺失回退全树扫描。

        该查询在自选分时热路径上被每 tick、每客户端调用, 全树 glob 扫描成本随
        本地分钟历史线性增长; 单日数据按约定完整落在 date= 分区内, 谓词不变。
        """
        return self._minute_for_day(pl.col("symbol") == symbol, trade_date, asset_type, ["datetime"])

    def get_minute_batch(
        self,
        symbols: list[str],
        trade_date: date,
        asset_type: str = "stock",
    ) -> pl.DataFrame:
        """批量分钟K查询 — 多 symbol 一次 scan, 优先直读当日分区文件。

        用于自选列表分时图: 一次 predicate pushdown 读多只股票当日分钟K,
        避免逐只查询的 N 次 I/O; 单日直读避免全树扫描 (同 get_minute)。
        """
        if not symbols:
            return pl.DataFrame()
        return self._minute_for_day(pl.col("symbol").is_in(symbols), trade_date, asset_type, MINUTE_KEYS)

    def _minute_for_day(
        self, symbol_filter: pl.Expr, trade_date: date, asset_type: str, sort_cols: list[str],
    ) -> pl.DataFrame:
        try:
            pending = self._pending_minutes_in_range(asset_type, trade_date, trade_date)
            part = self._minute_partition_path(asset_type, trade_date)
            source = part if part is not None else self._minute_glob_for(asset_type)
            predicate = symbol_filter & (pl.col("datetime").dt.date() == trade_date)
            if part is None and not pending.is_empty() and not any(self._minute_dir_for(asset_type).rglob("*.parquet")):
                return self._maybe_adjust_minute(pending.filter(predicate).sort(sort_cols), asset_type)
            df = guarded_collect(pl.scan_parquet(source, glob=part is None).filter(predicate).sort(sort_cols))
            if not pending.is_empty():
                df = merge_minute_rows(df, pending.filter(predicate)).sort(sort_cols)
            return self._maybe_adjust_minute(df, asset_type)
        except Exception as e:  # noqa: BLE001 — 记录读取或投影错误，保留原有降级语义
            logger.warning("分钟K查询失败: %s", e)
            return pl.DataFrame()

    def get_minute_range(
        self,
        symbols: list[str],
        start: date,
        end: date,
        asset_type: str = "stock",
    ) -> pl.DataFrame:
        """多 symbol × 日期范围的分钟K查询 (分钟K精确回测用)。

        一次 scan_parquet + predicate pushdown 读多只股票在 [start, end] 内的所有分钟K。
        返回列: symbol, datetime, open, high, low, close, volume, amount。
        """
        if not symbols:
            return pl.DataFrame()
        try:
            pending = self._pending_minutes_in_range(asset_type, start, end)
            parts = self._date_partition_files(self._minute_dir_for(asset_type), start, end)
            if parts == []:
                return self._with_pending_minute_bars(pl.DataFrame(), pending, symbols, asset_type)
            if parts is not None:
                lf = pl.scan_parquet(parts, glob=False)
            else:
                lf = pl.scan_parquet(self._minute_glob_for(asset_type))
            available = set(lf.collect_schema().names())
            select_cols = [c for c in MINUTE_BAR_COLUMNS if c in available]
            df = guarded_collect(
                lf.select(select_cols)
                .filter(
                    pl.col("symbol").is_in(symbols)
                    & (pl.col("datetime").dt.date() >= start)
                    & (pl.col("datetime").dt.date() <= end)
                )
                .sort(["symbol", "datetime"]),
                streaming=True,
            )
            return self._with_pending_minute_bars(df, pending, symbols, asset_type)
        except Exception as e:  # noqa: BLE001 — 记录读取或投影错误，保留原有降级语义
            logger.warning("分钟K范围查询失败: %s", e)
            return pl.DataFrame()

    def get_strategy_minutes(
        self, symbols: list[str], day: date, asset_type: str = "stock", *, persisted: bool = False,
    ) -> pl.DataFrame:
        """单次读取策略日分钟，保留与复权行情同一行的成交原价。回放仅消费已落盘数据。"""
        from app.services.minute_adjust import with_legacy_minute_raw_close

        root = self.store.data_dir
        for _ in range(2):
            raw_basis = minute_basis_is_raw(root)
            bars = self._read_backtest_minute_dates(symbols, [day], asset_type, strict=persisted)
            if not persisted:
                pending = self._pending_minutes_in_range(asset_type, day, day)
                bars = self._merge_pending_minute_bars(bars, pending, symbols)
            if raw_basis != minute_basis_is_raw(root):
                continue  # 迁移切换了基准，重读分区，避免再对旧前复权价复权。
            if bars.is_empty():
                return bars
            if not raw_basis:
                return with_legacy_minute_raw_close(bars, root, day, asset_type)
            bars = bars.with_columns(pl.col("close").alias("raw_close"))
            try:
                return apply_minute_adjustment(bars, root, asset_type)
            except Exception as exc:
                raise ValueError("分钟 K 复权投影失败") from exc
        raise ValueError("读取期间分钟 K 价格基准发生变化，请重试")

    def get_minute_by_dates(
        self,
        symbols: list[str],
        dates: list[date],
        asset_type: str = "stock",
    ) -> pl.DataFrame:
        """按日期列表读取分钟分区并叠加盘中增量。

        与 get_minute_range 的区别: 后者扫描 [start, end] 区间全部日期的 parquet
        (触发日稀疏时会读大量无关日期 → 爆内存); 本方法只读 dates 里列出的日期
        对应的分区文件 (date=YYYY-MM-DD/part.parquet), 内存与回测区间长度解耦,
        只随触发日数量增长。

        缺少磁盘分区且没有盘中增量的日期直接跳过。
        返回列: symbol, datetime, open, high, low, close, volume, amount。
        """
        df = self._read_minute_dates(symbols, dates, asset_type)
        pending = pl.DataFrame()
        live = self._pending_stock_minutes
        if asset_type == "stock" and live is not None and live.day in dates:
            pending = self.get_pending_stock_minutes(live.day)
        return self._with_pending_minute_bars(df, pending, symbols, asset_type)

    @staticmethod
    def _merge_pending_minute_bars(df, pending, symbols) -> pl.DataFrame:
        if not pending.is_empty():
            live = pending.filter(pl.col("symbol").is_in(symbols))
            if not live.is_empty():
                df = merge_minute_rows(df, live.select(c for c in MINUTE_BAR_COLUMNS if c in live.columns)).sort(MINUTE_KEYS)
        return df

    def _with_pending_minute_bars(self, df, pending, symbols, asset_type) -> pl.DataFrame:
        return self._maybe_adjust_minute(self._merge_pending_minute_bars(df, pending, symbols), asset_type)

    def get_persisted_minute_by_dates(self, symbols, dates, asset_type="stock", *, strict=False) -> pl.DataFrame:
        """Read the saved minute partitions in their chart-adjusted basis for replay."""
        raw_basis = minute_basis_is_raw(self.store.data_dir)
        frame = self._read_backtest_minute_dates(symbols, dates, asset_type, strict=strict)
        if not raw_basis and minute_basis_is_raw(self.store.data_dir):
            frame = self._read_backtest_minute_dates(symbols, dates, asset_type, strict=strict)
        if strict and minute_basis_is_raw(self.store.data_dir):
            try:
                return apply_minute_adjustment(frame, self.store.data_dir, asset_type)
            except Exception as exc:
                raise ValueError("分钟 K 复权投影失败") from exc
        return self._maybe_adjust_minute(frame, asset_type)

    def get_minute_for_backtest(self, symbols, dates, asset_type="stock", *, strict=False) -> pl.DataFrame:
        """Return trade-date exchange prices for replay and fills."""
        from app.services.minute_adjust import legacy_minutes_at_trade_price

        raw_basis = minute_basis_is_raw(self.store.data_dir)
        frame = self._read_backtest_minute_dates(symbols, dates, asset_type, strict=strict)
        if not raw_basis and minute_basis_is_raw(self.store.data_dir):
            # Migration atomically replaced the partitions during our read.
            return self._read_backtest_minute_dates(symbols, dates, asset_type, strict=strict)
        if raw_basis:
            return frame
        return legacy_minutes_at_trade_price(frame, self.store.data_dir, asset_type)

    def _read_backtest_minute_dates(self, symbols, dates, asset_type, *, strict=False) -> pl.DataFrame:
        """Exclude confirmed pre-listing stock placeholders before adjustment or replay."""
        bars = None
        if not strict and partition_engine is not None and symbols and len(dates) == 1:
            path = self._minute_dir_for(asset_type) / f"date={dates[0].isoformat()}" / "part.parquet"
            if path.is_file():
                try:
                    bars = partition_engine.read_partition(path, symbols, collect=guarded_collect)
                except (OSError, pl.exceptions.PolarsError):
                    # The regular reader handles alternate codecs and reports corrupt files.
                    logger.debug("分钟分区转交标准读取器 %s", path, exc_info=True)
        if bars is None:
            bars = self._read_minute_dates(symbols, dates, asset_type, strict=strict)
        if asset_type != "stock" or bars.is_empty() or not {"volume", "amount"}.issubset(bars.columns):
            return bars
        get_instruments = getattr(self, "get_instruments", None)
        if get_instruments is None:
            return bars
        instruments = get_instruments()
        if not {"symbol", "listing_date"}.issubset(instruments.columns):
            return bars
        listings = instruments.select("symbol", pl.col("listing_date").cast(pl.Date, strict=False)).filter(
            pl.col("listing_date") > min(dates)
        )
        if listings.is_empty():
            return bars

        trade_day = pl.col("datetime").dt.date().alias("_day")
        zero_turnover = pl.all_horizontal(pl.col("volume", "amount").cast(pl.Float64, strict=False) == 0)
        placeholders = (
            bars.select("symbol", "datetime", "volume", "amount").join(listings, on="symbol", how="inner")
            .with_columns(trade_day)
            .filter(pl.col("_day") < pl.col("listing_date"))
            .group_by("symbol", "_day")
            .agg(zero_turnover.fill_null(False).all().alias("_untraded"))
            .filter(pl.col("_untraded"))
        )
        if placeholders.is_empty():
            return bars
        return bars.with_columns(trade_day).join(
            placeholders, on=["symbol", "_day"], how="anti", maintain_order="left"
        ).drop("_day")

    def _read_minute_dates(self, symbols, dates, asset_type, *, strict=False) -> pl.DataFrame:
        if not symbols or not dates:
            return pl.DataFrame()
        base = self._minute_dir_for(asset_type)
        # 收集存在的分区文件路径, 避免对不存在的文件 scan 报错
        parts: list[str] = []
        for d in dict.fromkeys(dates):
            path = base / f"date={d.isoformat()}" / "part.parquet"
            if strict:
                _validate_minute_partition(path, d)
            if strict or path.is_file():
                parts.append(str(path))
        if not parts:
            return pl.DataFrame()
        try:
            lf = pl.scan_parquet(parts, glob=False)
            available = set(lf.collect_schema().names())
            select_cols = [c for c in MINUTE_BAR_COLUMNS if c in available]
            df = guarded_collect(
                lf.select(select_cols)
                .filter(pl.col("symbol").is_in(symbols))
                .sort(["symbol", "datetime"]),
                streaming=True,
            )
            return df
        except Exception as e:
            if strict:
                raise ValueError(f"{min(dates)} 至 {max(dates)} 分钟 K 分区读取失败") from e
            logger.warning("分钟K按日期查询失败: %s", e)
            return pl.DataFrame()
