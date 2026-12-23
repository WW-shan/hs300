"""Screener 服务(§6.3)。

性能优化:
  - enriched parquet 仅存 14 列基础数据, 指标和信号即时计算
  - preset 策略: 从内存缓存或即时计算获取完整指标, ~10-50ms
  - custom SQL: DuckDB (用户传 SQL WHERE 字符串), ~10-50ms
"""
from __future__ import annotations

import logging
import threading
import time
from collections import OrderedDict
from collections.abc import Collection, Iterator
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

import polars as pl

from app.parquet import (
    date_partition_dirs,
    parquet_glob,
    read_parquet_partition,
    scan_enriched_parquet,
)
from app.repository import KlineRepository
from app.services.screener_work import enriched_version
from app.services.shared_work import WorkBusyError

logger = logging.getLogger(__name__)

# 常用指标 (MA5/10/20、BOLL(20)、量比等) 的近似最小暖机窗口。
# 用于没有精确回看需求的场景 (自定义 SQL 筛选、盘后管道) 的数据充足性提示 (#303);
# 策略运行用 engine.required_history_bars 的精确值。
MIN_INDICATOR_WARMUP_DAYS = 30


def enriched_history_days(data_dir, asset_type: str = "stock", as_of: date | None = None) -> int:
    """本地 enriched 在 as_of 及之前覆盖的交易日数 (#303)。

    仅统计已发布的日期分区，不读 Parquet 内容。空目录与写入中的临时文件均不计入。
    """
    from app.repository import enriched_dirname

    root = Path(data_dir) / enriched_dirname(asset_type)
    return len(date_partition_dirs(root, end=as_of))


# ── 进程级历史数据缓存 (避免 run_all 每次重新扫描 parquet + 计算指标) ──
_history_cache: dict[tuple[str, Path, date, int, bool, tuple[str, ...] | None], tuple[float, str, pl.DataFrame]] = {}
_history_lock = threading.Lock()
_history_epoch = 0
_HISTORY_CACHE_TTL = 120.0  # 秒

# load_prior_consecutive 最多回看多少个已存在的日分区 (缺列时继续往前找的上限)
_PRIOR_PARTITION_SCAN = 10

# 历史窗口 + instruments 的列附加结果复用: 盘中每轮监控都对同一份不变的几十万行窗口重做一次 join。
# 键用对象身份, 并同时持有两个输入的强引用保证 id 不被复用; 条数极小。
# 结果用 hstack 附加新列 (原列零拷贝), 额外内存只有几列的量。
_HISTORY_JOIN_CACHE_MAX = 4
_history_join_cache: OrderedDict[tuple[int, int], tuple[pl.DataFrame, pl.DataFrame, pl.DataFrame]] = OrderedDict()
_history_join_lock = threading.Lock()


def _attach_history_instruments(history: pl.DataFrame, instruments: pl.DataFrame) -> pl.DataFrame:
    """给历史窗口补 name/total_shares/float_shares; 结果与原 left join 等价。"""
    key = (id(history), id(instruments))
    with _history_join_lock:
        hit = _history_join_cache.get(key)
        if hit is not None and hit[0] is history and hit[1] is instruments:
            _history_join_cache.move_to_end(key)
            return hit[2]
    columns = [c for c in ["symbol", "name", "total_shares", "float_shares"] if c in instruments.columns]
    extra = [c for c in columns if c != "symbol"]
    if (
        not extra
        or "symbol" not in columns
        or any(name in history.columns for name in extra)
        or instruments["symbol"].n_unique() != instruments.height
    ):
        # 维表缺列 / 历史表已含同名列 (原 join 会加 _right 后缀) / symbol 不唯一 (原 join 会扩行):
        # 保持原语义, 不走复用路径。
        return history.join(instruments.select(columns), on="symbol", how="left")
    side = history.select("symbol").join(
        instruments.select(columns), on="symbol", how="left", maintain_order="left",
    ).select(extra)
    joined = history.hstack(side)
    from app.services.memory_budget import is_low_memory_budget

    max_entries = 1 if is_low_memory_budget() else _HISTORY_JOIN_CACHE_MAX
    with _history_join_lock:
        _history_join_cache[key] = (history, instruments, joined)
        _history_join_cache.move_to_end(key)
        while len(_history_join_cache) > max_entries:
            _history_join_cache.popitem(last=False)
    return joined


def _join_instruments(df: pl.DataFrame, instruments: pl.DataFrame) -> pl.DataFrame:
    if instruments.is_empty():
        return df
    if "name" not in df.columns:
        columns = [c for c in ["symbol", "name", "total_shares", "float_shares"] if c in instruments.columns]
        return df.join(instruments.select(columns), on="symbol", how="left")
    if "name" not in instruments.columns:
        return df
    missing = pl.col("name").is_null() | (pl.col("name").cast(pl.Utf8).str.strip_chars() == "")
    if not df.select(missing.any()).item():
        return df
    # 实时/历史缓存可能已有 name 列却只有部分名称，按行补齐且保持缓存本身不变。
    return (
        df.join(
            instruments.select("symbol", pl.col("name").alias("_instrument_name")),
            on="symbol", how="left", maintain_order="left",
        )
        .with_columns(
            pl.when(missing).then(
                pl.col("_instrument_name").cast(pl.Utf8).str.strip_chars().replace("", None)
            ).otherwise(pl.col("name")).alias("name")
        )
        .drop("_instrument_name")
    )


@dataclass
class ScreenerResult:
    as_of: date
    strategy: str | None
    rows: list[dict] = field(default_factory=list)
    total: int = 0
    elapsed_ms: float = 0.0


class ScreenerService:
    def __init__(self, repo: KlineRepository, asset_type: str = "stock") -> None:
        self.repo = repo
        self.asset_type = asset_type
        from app.repository import enriched_dirname
        self._enriched_dirname = enriched_dirname(asset_type)
        # 每次筛选请求新建服务。同一批策略共用日期统计，避免按策略重复遍历全部分区。
        self._coverage_days: dict[date, int] = {}

    @staticmethod
    def clear_history_cache(asset_type: str | None = None) -> None:
        """清空进程级 _history_cache (TTL 缓存)。

        清除数据后调用, 避免内存里的旧历史窗口残留导致策略/看板仍命中旧数据。
        """
        global _history_epoch
        with _history_lock:
            _history_epoch += 1
            for key in list(_history_cache):
                if asset_type is None or key[0] == asset_type:
                    del _history_cache[key]
        if asset_type is None or asset_type == "stock":
            with _history_join_lock:
                _history_join_cache.clear()

    def _assert_integrity(self, end: date, *, enriched_only=False) -> None:
        from app.services.daily_health import assert_usable

        root = getattr(getattr(self.repo, "store", None), "data_dir", None)
        if root is not None:
            assert_usable(root, self.asset_type, end=end, enriched_only=enriched_only)

    def _filter_enriched_quarantine(self, frame: pl.DataFrame) -> pl.DataFrame:
        if frame.is_empty() or self.asset_type != "stock":
            return frame
        from app.data_quality.kline_partitions import (
            non_trading_day_filter,
            normalize_snapshot_universe,
        )

        frame = frame.filter(non_trading_day_filter("kline_daily_enriched"))
        try:
            return normalize_snapshot_universe(
                frame,
                "kline_daily_enriched",
                self.repo.store.data_dir,
            )
        except FileNotFoundError:
            return frame

    def _load_enriched_for_date(self, target_date: date) -> pl.DataFrame:
        """从 enriched parquet 读取指定日期的基础数据并即时计算完整指标+信号。

        enriched parquet 仅存 14 列。读取后需要即时计算 ma/ema/macd/kdj/rsi/boll/momentum/signal 等列。
        对于最新日, 优先使用内存缓存 (已包含完整指标)。
        """
        self._assert_integrity(target_date, enriched_only=True)
        # 优先使用 repo 最新日缓存
        cache, cache_date = self.repo.get_enriched_latest_asset(self.asset_type)
        if cache is not None and not cache.is_empty() and cache_date == target_date:
            cache_check = getattr(self.repo, "is_enriched_latest_cache_complete", None)
            if not callable(cache_check) or cache_check(self.asset_type, cache, cache_date):
                return _join_instruments(cache, self.repo.get_instruments_asset(self.asset_type))
            # 失效 generation 只允许 pending quote 覆盖。先重建全市场指标，
            # 再把该目标日的缓存行覆盖回去，避免返回仅部分标的有指标的拼接帧。
            return self._compute_enriched_full(cache, target_date)

        # 尝试从 repo 级预计算历史缓存中提取目标日期 (仅 stock: 该缓存为股票专用)
        if self.asset_type == "stock":
            cached_hist = self.repo.get_enriched_history(target_date, 1)
            if cached_hist is not None and not cached_hist.is_empty() and "date" in cached_hist.columns:
                df = cached_hist.filter(pl.col("date") == target_date)
                if not df.is_empty():
                    logger.debug("_load_enriched_for_date: repo history cache for %s", target_date)
                    return _join_instruments(df, self.repo.get_instruments_asset(self.asset_type))

        # 历史日期: 从 parquet 读取 14 列, 即时计算指标 (慢路径)
        enriched_dir = self.repo.store.data_dir / self._enriched_dirname
        try:
            df = self._filter_enriched_quarantine(
                read_parquet_partition(enriched_dir / f"date={target_date.isoformat()}")
            )
        except Exception as e:  # noqa: BLE001
            logger.warning("load_enriched_for_date failed: %s", e)
            return pl.DataFrame()

        if df.is_empty():
            return df

        # 即时计算指标: 需要加载历史窗口作 warmup
        df_full = self._compute_enriched_full(df, target_date)
        return df_full

    def load_prior_consecutive(self, as_of: date, consec_col: str) -> pl.DataFrame:
        """窄读: 仅取前一交易日的 [symbol, consec_col] 两列 (谓词下推到单日 parquet)。

        consecutive_limit_ups / consecutive_limit_downs 是 enriched 的存储列,
        可直接从 parquet 读取, 无需 _load_enriched_for_date 的全量指标重算
        (历史日期该慢路径最坏会触发 9 次全市场 compute_enriched_full)。

        由近到远取 as_of 之前已存在的日分区 (即前一交易日), 读取其
        symbol + consec_col。存储列的值与重算值逐位一致 (连板计数为 run-length,
        150 天 warmup 完全覆盖 A 股最长连板, 二者相等)。

        返回列: symbol, prev_consec。找不到前一交易日时返回空 DataFrame。
        """
        for candidate, files in self._prior_partition_files(as_of, _PRIOR_PARTITION_SCAN):
            try:
                lf = pl.scan_parquet(files, glob=False)
                cols = lf.collect_schema().names()
            except Exception as e:  # noqa: BLE001
                logger.warning("load_prior_consecutive scan failed for %s: %s", candidate, e)
                return pl.DataFrame()
            # 存储列理论上必含 consec_col; 若该分区缺列则继续向前找 (与旧循环一致)
            if "symbol" not in cols or consec_col not in cols:
                continue
            try:
                return lf.select(
                    "symbol",
                    pl.col(consec_col).alias("prev_consec"),
                ).collect()
            except Exception as e:  # noqa: BLE001
                logger.warning("load_prior_consecutive read failed for %s: %s", candidate, e)
                return pl.DataFrame()
        return pl.DataFrame()

    def _prior_partition_files(self, as_of: date, limit: int) -> Iterator[tuple[date, list[Path]]]:
        """按交易日倒序寻找已发布分区，长假和未写完的目录均不占用回溯名额。"""
        enriched_dir = self.repo.store.data_dir / self._enriched_dirname
        # ISO 日期按目录名即可排序，按需访问最近几个交易日的文件。
        for part in sorted(enriched_dir.glob("date=????-??-??"), reverse=True):
            try:
                day = date.fromisoformat(part.name[5:])
            except ValueError:
                continue
            if day >= as_of:
                continue
            files = sorted(p for p in part.glob("*.parquet") if p.is_file())
            if files:
                yield day, files
                limit -= 1
                if limit <= 0:
                    break

    def _compute_enriched_full(self, df_target: pl.DataFrame, target_date: date) -> pl.DataFrame:
        """从 14 列基础数据即时计算完整 enriched (含全部指标和信号)。

        读取历史数据作为指标计算的 warmup, 计算完成后只返回目标日期的行。
        """
        from app.indicators.pipeline import (
            compute_indicators,
            compute_limit_signals,
            compute_signals,
        )

        df_target = self._filter_enriched_quarantine(df_target)
        if df_target.is_empty():
            return df_target

        # 加载 warmup 历史 (目标日期前 ~120 天)
        enriched_dir = self.repo.store.data_dir / self._enriched_dirname
        start = target_date - timedelta(days=150)
        # 换手率/连板是 enriched 存储列, 必须随行透传: 否则即时计算后该列
        # 丢失, 自定义 SQL 用它做条件会 Binder Error 被吞成空结果 (#187/#622)
        read_cols = ["symbol", "date", "open", "high", "low", "close", "volume",
                     "amount", "raw_close", "raw_high", "raw_low", "turnover_rate",
                     "consecutive_limit_ups", "consecutive_limit_downs"]

        try:
            lf = (
                scan_enriched_parquet(parquet_glob(enriched_dir))
                .filter(
                    (pl.col("date") >= start)
                    & (pl.col("date") <= target_date)
                )
                .sort(["symbol", "date"])
            )
            if self.asset_type == "stock":
                from app.data_quality.kline_partitions import non_trading_day_filter

                lf = lf.filter(non_trading_day_filter("kline_daily_enriched"))
            available = [c for c in read_cols if c in lf.collect_schema().names()]
            df_hist = lf.select(available).collect()
            df_hist = self._filter_enriched_quarantine(df_hist)
        except Exception as e:  # noqa: BLE001
            logger.warning("warmup history load failed: %s", e)
            df_hist = df_target

        if df_hist.is_empty():
            df_hist = df_target
        elif not df_target.is_empty():
            target_columns = [column for column in read_cols if column in df_target.columns]
            target_rows = df_target.filter(pl.col("date") == target_date).select(target_columns)
            df_hist = pl.concat(
                [df_hist.filter(pl.col("date") < target_date), target_rows],
                how="diagonal_relaxed",
            ).unique(["symbol", "date"], keep="last", maintain_order=True)

        # 计算指标
        df_full = compute_indicators(df_hist)
        del df_hist
        df_full = compute_signals(df_full)

        # 计算涨跌停信号 (需要 instruments; 涨停为股票专有, ETF 跳过)
        instruments = self.repo.get_instruments_asset(self.asset_type)
        if self.asset_type == "stock" and instruments is not None and not instruments.is_empty():
            df_full = compute_limit_signals(
                df_full,
                instruments,
                historical_shares=self.repo.get_historical_shares(),
            )

        # 只保留目标日期
        df_result = df_full.filter(pl.col("date") == target_date)
        del df_full
        from app.services.memory_budget import is_low_memory_budget, trim_native_heap

        if is_low_memory_budget():
            df_result = df_result.rechunk().shrink_to_fit()
            trim_native_heap()

        return _join_instruments(df_result, instruments)

    def _load_enriched_history(
        self, target_date: date, lookback_days: int, *, include_target: bool = True,
        symbols: Collection[str] | None = None,
    ) -> pl.DataFrame:
        """读取目标日期之前的基础行情数据, 供历史窗口策略使用。

        优先从 repo 内存缓存获取 (启动时已预计算), 命中时 0ms。
        缓存 miss 时走 scan_parquet + compute_indicators 慢路径。
        """
        self._assert_integrity(target_date, enriched_only=True)
        scope = tuple(sorted(set(symbols))) if symbols is not None else None
        # 优先级 1: repo 级预计算缓存 (启动时 _refresh_enriched 已计算完整历史; 仅 stock)
        t0 = time.perf_counter()
        if self.asset_type == "stock":
            cached = (
                self.repo.get_enriched_history(target_date, lookback_days) if include_target
                else self.repo.get_enriched_history(target_date, lookback_days, include_target=False)
            )
            if cached is not None and not cached.is_empty():
                if scope is not None:
                    cached = cached.filter(pl.col("symbol").is_in(scope))
                # JOIN instruments (repo 缓存不含 name 等列)
                instruments = self.repo.get_instruments_asset(self.asset_type)
                if instruments is not None and not instruments.is_empty() and "name" not in cached.columns:
                    cached = _attach_history_instruments(cached, instruments)
                elapsed = (time.perf_counter() - t0) * 1000
                logger.info("_load_enriched_history(%s, %d): repo cache hit, %.1fms, %d rows",
                            target_date, lookback_days, elapsed, len(cached))
                return cached

        # 优先级 2: 进程级 history_cache (之前的 TTL 缓存)
        # 监控另行追加当日快照，盘中刷价不应使截至昨日的历史窗口失效。
        cutoff = target_date if include_target else target_date - timedelta(days=1)
        version = enriched_version(self.repo, self.asset_type, cutoff)
        root = Path(self.repo.store.data_dir).resolve()
        cache_key = (self.asset_type, root, target_date, lookback_days, include_target, scope)
        now = time.monotonic()
        with _history_lock:
            epoch = _history_epoch
            ttl_cached = _history_cache.get(cache_key)
            if ttl_cached is not None:
                ts, cached_version, cached_df = ttl_cached
                if cached_version == version and now - ts < _HISTORY_CACHE_TTL:
                    return cached_df
                del _history_cache[cache_key]

        # 优先级 3: scan_parquet + compute_indicators (慢路径, ~5s)
        logger.warning("_load_enriched_history cache miss, computing indicators (%s, %d)...",
                       target_date, lookback_days)
        from app.indicators.pipeline import (
            compute_indicators,
            compute_limit_signals,
            compute_signals,
        )

        warmup = 60
        span_days = min(max(int((lookback_days + warmup) * 1.8) + 30, 180), 1500)
        start = target_date - timedelta(days=span_days)

        enriched_dir = self.repo.store.data_dir / self._enriched_dirname
        # 同 _compute_enriched_full: 换手率/连板存储列随行透传 (#187/#622)
        read_cols = ["symbol", "date", "open", "high", "low", "close", "volume",
                     "amount", "raw_close", "raw_high", "raw_low", "turnover_rate",
                     "consecutive_limit_ups", "consecutive_limit_downs"]

        try:
            lf = (
                scan_enriched_parquet(parquet_glob(enriched_dir))
                .filter((pl.col("date") >= start) & (pl.col("date") <= cutoff))
                .sort(["symbol", "date"])
            )
            if scope is not None:
                lf = lf.filter(pl.col("symbol").is_in(scope))
            if self.asset_type == "stock":
                from app.data_quality.kline_partitions import non_trading_day_filter

                lf = lf.filter(non_trading_day_filter("kline_daily_enriched"))
            available = [c for c in read_cols if c in lf.collect_schema().names()]
            df_hist = lf.select(available).collect()
            df_hist = self._filter_enriched_quarantine(df_hist)
        except Exception as e:  # noqa: BLE001
            logger.warning("load_enriched_history failed: %s", e)
            return pl.DataFrame()

        if df_hist.is_empty():
            return pl.DataFrame()

        df_full = compute_indicators(df_hist)
        del df_hist
        df_full = compute_signals(df_full)

        instruments = self.repo.get_instruments_asset(self.asset_type)
        if self.asset_type == "stock" and instruments is not None and not instruments.is_empty():
            df_full = compute_limit_signals(
                df_full,
                instruments,
                historical_shares=self.repo.get_historical_shares(),
            )

        if instruments is not None and not instruments.is_empty():
            inst_cols = [c for c in ["symbol", "name", "total_shares", "float_shares"] if c in instruments.columns]
            if "name" not in df_full.columns:
                df_full = df_full.join(instruments.select(inst_cols), on="symbol", how="left")

        # 裁剪掉 warmup 部分, 只保留 lookback 范围 (减少 group_by 开销)。
        # 按交易日计数: 从数据里实际存在的交易日序列取最后 lookback_days 个交易日,
        # 不能用 timedelta(days=N) (自然日), 否则周末/节假日会让窗口偏少, 与回测不一致。
        if "date" in df_full.columns:
            trading_dates = df_full["date"].unique().sort()
            window = lookback_days + int(include_target and trading_dates[-1] == target_date)
            if window <= 0:
                return df_full.clear()
            if len(trading_dates) > window:
                df_full = df_full.filter(pl.col("date") >= trading_dates[-window])

        df_full = df_full.sort(["symbol", "date"])

        elapsed = (time.perf_counter() - t0) * 1000
        logger.info("_load_enriched_history(%s, %d): computed in %.1fms, %d rows",
                    target_date, lookback_days, elapsed, len(df_full))

        from app.services.memory_budget import is_low_memory_budget, trim_native_heap

        low_memory = is_low_memory_budget()
        if low_memory:
            df_full = df_full.rechunk().shrink_to_fit()
            trim_native_heap()

        if version is None:
            return df_full
        if enriched_version(self.repo, self.asset_type, cutoff) != version:
            raise WorkBusyError("计算期间日线指标数据已更新，请重试")

        cacheable = not low_memory or df_full.estimated_size() <= 32 * 1024 * 1024
        with _history_lock:
            # 手动清缓存也可能只更新维表，不能让清理前开始的计算再写回。
            if epoch != _history_epoch:
                return df_full
            if low_memory:
                _history_cache.clear()
            if cacheable:
                _history_cache[cache_key] = (now, version, df_full)
            if len(_history_cache) > 10:
                for key, (ts, _, _) in list(_history_cache.items()):
                    if now - ts >= _HISTORY_CACHE_TTL:
                        del _history_cache[key]
                while len(_history_cache) > 10:
                    oldest = min(_history_cache, key=lambda k: _history_cache[k][0])
                    del _history_cache[oldest]

        return df_full

    def run(
        self,
        as_of: date,
        conditions: list[str],
        order_by: str | None = None,
        limit: int = 30,
        pool: list[str] | None = None,
    ) -> ScreenerResult:
        """自定义 SQL 条件筛选。

        先通过 Polars 即时计算完整指标, 再用 DuckDB 做 SQL WHERE 过滤。
        kline_enriched DuckDB 视图只有 14 列, 不能直接用于指标过滤。
        """
        self._assert_integrity(as_of)
        t0 = time.perf_counter()

        if not conditions:
            return ScreenerResult(as_of=as_of, strategy=None)

        # 从即时计算获取完整 enriched 数据
        version = enriched_version(self.repo, self.asset_type, as_of)
        df = self._load_enriched_for_date(as_of)
        if version is not None and enriched_version(self.repo, self.asset_type, as_of) != version:
            raise WorkBusyError("读取行情期间日线指标数据已更新，请重试")
        if df.is_empty():
            return ScreenerResult(as_of=as_of, strategy=None)

        # Pool 过滤
        if pool:
            df = df.filter(pl.col("symbol").is_in(pool))

        # 用 DuckDB 做 SQL 过滤 (注册临时视图)
        # 用独立的 :memory: 连接 (而非复用 repo 共享连接的 cursor): conditions 是用户
        # 传入的 SQL 片段, 隔离连接下注入至多能碰 read_csv/read_parquet 文件; 若复用共享
        # 连接则会把 app 已注册的真实业务表也暴露给注入, 扩大攻击面。隔离连接创建开销极低。
        # 再关闭 external_access, 让注入的文件读写函数 (read_parquet/COPY 等) 直接报错,
        # 视图数据仍通过 con.register 注入, 不受该开关影响 (#224)。
        con = None
        try:
            import os

            import duckdb

            from app.services.memory_budget import configure_duckdb_connection

            con = duckdb.connect(database=":memory:")
            raw_dir = getattr(getattr(self.repo, "store", None), "data_dir", None)
            data_dir = raw_dir if isinstance(raw_dir, (str, os.PathLike)) else None
            configure_duckdb_connection(
                con,
                data_dir=data_dir,
                disable_external_access=True,
            )
            con.register("enriched", df.to_arrow())
            where = " AND ".join(f"({c})" for c in conditions)
            sql = f"SELECT * FROM enriched WHERE {where}"
            if order_by:
                sql += f" ORDER BY {order_by}"
            if limit:
                sql += f" LIMIT {limit}"
            df_result = con.execute(sql).pl()
        except Exception as e:  # noqa: BLE001
            logger.warning("screener SQL query failed: %s", e)
            df_result = pl.DataFrame()
        finally:
            if con is not None:
                try:  # noqa: SIM105
                    con.close()
                except Exception:  # noqa: BLE001
                    pass

        rows = df_result.to_dicts() if not df_result.is_empty() else []
        elapsed = (time.perf_counter() - t0) * 1000

        return ScreenerResult(
            as_of=as_of,
            strategy=None,
            rows=rows,
            total=len(rows),
            elapsed_ms=elapsed,
        )

    def build_strategy_context(
        self,
        engine,
        as_of: date,
        strategy_ids: list[str],
        *,
        timeframe: str = "1d",
        params_map: dict[str, dict] | None = None,
        overrides_map: dict[str, dict] | None = None,
        current: pl.DataFrame | None = None,
        market=None,
        cache_key: str | None = None,
        scoped_pool: Collection[str] | None = None,
    ):
        """按调用方要求装配标准策略数据上下文，不解释策略公式。"""
        from app.strategy.engine import StrategyDataContext

        self._assert_integrity(as_of)
        data_generation = enriched_version(self.repo, self.asset_type, as_of) if timeframe == "1d" else None
        if current is None:
            current = self._load_enriched_for_date(as_of)
        history_kwargs = {}
        if scoped_pool is not None:
            history_kwargs["symbols"] = scoped_pool
            if not current.is_empty():
                current = current.filter(pl.col("symbol").is_in(scoped_pool))
        if timeframe == "1m":
            # 分钟策略数据源是本地当日分钟K分区 (单分区文件直读), 与日线
            # enriched 历史窗口无关, 不走 required_history_bars 日线路径。
            history = self._load_minute_history(as_of, current)
            # 策略声明 META["daily_history_bars"] 时额外装配日线 enriched 窗口,
            # 供分钟策略叠加日线维度条件 (如 N 日内涨停过)。
            daily_history = None
            if engine is not None:
                daily_bars = engine.minute_daily_history_bars(strategy_ids)
                # 与逐日回放一致，T 日分钟信号只能引用 T-1 截面及其之前的 N 根日线。
                prior = self._load_enriched_history(as_of, daily_bars + 1, include_target=False, **history_kwargs)
                current = prior if prior.is_empty() else prior.filter(pl.col("date") == prior["date"].max())
                if daily_bars > 0:
                    daily_history = prior
            return StrategyDataContext(
                asset_type=self.asset_type,
                timeframe=timeframe,
                as_of=as_of,
                current=current,
                history=history,
                daily_history=daily_history,
                market=None,
                cache_key=cache_key,
            )
        history_bars = engine.required_history_bars(
            strategy_ids,
            params_map=params_map,
            overrides_map=overrides_map,
        )
        history = None
        if history_bars > 1:
            history = self._load_enriched_history(as_of, history_bars, **history_kwargs)
        # 当前截面与历史窗口必须属于同一次发布，避免共享矩阵带着新版本缓存旧价格。
        if data_generation is not None and enriched_version(self.repo, self.asset_type, as_of) != data_generation:
            raise WorkBusyError("读取行情期间日线指标数据已更新，请重试")
        return StrategyDataContext(
            asset_type=self.asset_type,
            timeframe=timeframe,
            as_of=as_of,
            current=current,
            history=history,
            market=market,
            cache_key=cache_key,
            data_generation=data_generation,
        )

    def _load_minute_history(self, as_of: date, current: pl.DataFrame | None) -> pl.DataFrame:
        """只读取策略日的分钟分区，与当日标的池和日线条件对齐。"""
        if self.asset_type != "stock":
            raise ValueError("分钟策略当前仅支持 A 股")
        symbols: list[str] = []
        if current is not None and not current.is_empty():
            symbols = current["symbol"].cast(pl.Utf8).unique().to_list()
        if not symbols:
            return pl.DataFrame()
        reader = getattr(self.repo, "get_strategy_minutes", None)
        df = reader(symbols, as_of, self.asset_type) if callable(reader) else self.repo.get_minute_by_dates(symbols, [as_of])
        if df.is_empty():
            raise ValueError(f"{as_of} 暂无分钟K数据，请在「数据 → 分钟K」中同步该交易日")
        return df

    def latest_date(self) -> date | None:
        if self.asset_type != "stock":
            _, d = self.repo.get_enriched_latest_asset(self.asset_type)
            return d
        d = self.repo.enriched_latest_date()
        if d:
            return d
        # 回退 DuckDB
        try:
            res = self.repo.execute_one(
                "SELECT max(date) FROM kline_enriched",
            )
            if res and res[0]:
                d = res[0]
                return d if isinstance(d, date) else date.fromisoformat(str(d))
        except Exception:  # noqa: BLE001
            return None
        return None

    def coverage_warnings(
        self,
        as_of: date,
        *,
        required_bars: int | None = None,
        scoped_pool: list[str] | None = None,
    ) -> list[str]:
        """数据充足性提示 (#303): enriched 覆盖不足时返回用户可读警告, 充足返回 []。

        空库首跑只拉到 1 个交易日时, 均线/动量/量比等指标暖机不足, 策略会静默
        全 0 — 这里把"数据不够"显式说出来。required_bars 缺省用通用暖机窗口
        (自定义 SQL 筛选); 策略运行传 engine.required_history_bars 的精确值。
        available 为 0 时 enriched 为空, 上层 latest_date 已 400, 不重复提示。
        """
        data_dir = self.repo.store.data_dir
        if as_of not in self._coverage_days:
            self._coverage_days[as_of] = enriched_history_days(data_dir, self.asset_type, as_of)
        available = self._coverage_days[as_of]
        need = required_bars if required_bars and required_bars > 0 else MIN_INDICATOR_WARMUP_DAYS
        warnings: list[str] = []
        if available > 0 and available < need:
            warnings.append(
                f"本地数据仅覆盖 {available} 个交易日, 低于本次计算所需约 {need} 天暖机窗口 — "
                "指标可能失真或全部落空 (策略命中 0)。建议先全量回填日K并重算指标 "
                "(数据页「日K批量同步」, 符号需带交易所后缀)"
            )

        symbols = sorted({str(symbol).strip() for symbol in scoped_pool or [] if str(symbol).strip()})
        if not symbols or self.asset_type != "stock":
            return warnings

        enriched_dir = Path(data_dir) / self._enriched_dirname
        history_required = max(60, required_bars or 0)
        span_days = max(150, int(history_required * 1.8) + 30)
        start = as_of - timedelta(days=span_days)
        try:
            from app.data_quality.kline_partitions import non_trading_day_filter

            lf = scan_enriched_parquet(parquet_glob(enriched_dir)).filter(
                (pl.col("date") >= start)
                & (pl.col("date") <= as_of)
                & pl.col("symbol").is_in(symbols)
                & non_trading_day_filter("kline_daily_enriched")
            )
            coverage = self._filter_enriched_quarantine(
                lf.select("symbol", "date").collect()
            )
        except Exception as exc:  # noqa: BLE001
            logger.debug("pool coverage unavailable: %s", exc)
            return warnings

        if coverage.is_empty():
            present_symbols: set[str] = set()
            counts: dict[str, int] = {}
        else:
            present_symbols = set(
                coverage.filter(pl.col("date") == as_of)["symbol"].to_list()
            )
            counts = {
                str(row["symbol"]): int(row["len"])
                for row in coverage.group_by("symbol").len().iter_rows(named=True)
            }

        missing = set(symbols) - present_symbols
        if missing:
            warnings.append(
                f"当前股票池有 {len(missing)} 只标的缺少 {as_of.isoformat()} 日线数据，未参与本次筛选"
            )

        short_history = sum(
            1
            for symbol in set(symbols) & present_symbols
            if counts.get(symbol, 0) < history_required
        )
        if short_history:
            warnings.append(
                f"当前股票池有 {short_history} 只标的近 {span_days} 天历史不足 {history_required} 根日线，指标可能未充分预热"
            )
        return warnings
