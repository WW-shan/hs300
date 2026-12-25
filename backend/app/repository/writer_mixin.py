"""Parquet 日分区写入、乐观锁 upsert 与实时行情落盘。"""
from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from pathlib import Path

import polars as pl

from app.enriched_generation import (
    EnrichedGenerationUnavailableError,
    EnrichedPublication,
    get_enriched_generation,
)
from app.parquet import (
    ENRICHED_STORAGE_SCHEMA,
    partition_files,
    read_parquet_partition,
    replace_partition_file,
)
from app.repository.storage import enriched_dirname, replace_with_retry

logger = logging.getLogger(__name__)


class _PartitionChangedError(RuntimeError):
    """分区在合并快照和取得发布权之间被其他写入方更新。"""


def _last_daily_quotes(frame: pl.DataFrame) -> pl.DataFrame:
    """同批重复行情也遵循 upsert 的最后一行优先规则。"""
    return frame.unique(subset=["symbol", "date"], keep="last").sort(["symbol", "date"])


def _matches_published_quotes(frame: pl.DataFrame, stored: pl.DataFrame, *, merge: bool) -> bool:
    """只比较存储列。两侧已按 symbol、date 去重排序，合并可只覆盖分区子集。"""
    if merge and stored.height > frame.height:
        stored = stored.filter(pl.col("symbol").is_in(frame["symbol"].to_list()))
    if frame.height != stored.height:
        return False
    # 旧库缺列等同于全空列。只取交集会漏掉另一侧新补的行情时间戳等有效值。
    cached_cols = ENRICHED_STORAGE_SCHEMA.keys() & frame.columns
    stored_cols = ENRICHED_STORAGE_SCHEMA.keys() & stored.columns
    for name in cached_cols ^ stored_cols:
        column = frame[name] if name in cached_cols else stored[name]
        if column.null_count() != len(column):
            return False
    columns = [name for name in stored.columns if name in cached_cols]
    return frame.select(columns).equals(stored.select(columns))


class WriterMixin:
    def append_daily(self, df: pl.DataFrame) -> None:
        """按日分区写入日K数据 (merge-upsert)。"""
        if df.is_empty():
            return
        self._write_daily_partition(df, "kline_daily")

    def append_enriched(self, df: pl.DataFrame) -> None:
        """按日分区写入 enriched 数据 (merge-upsert)。磁盘仅写入 14 列存储列。"""
        if df.is_empty():
            return
        from app.indicators.pipeline import ENRICHED_STORAGE_COLS
        storage_cols = [c for c in ENRICHED_STORAGE_COLS if c in df.columns]
        df_storage = df.select(storage_cols)
        self._write_daily_partition(df_storage, "kline_daily_enriched")

    def append_index_daily(self, df: pl.DataFrame) -> None:
        """按日分区写入指数日K数据 (merge-upsert)。"""
        if df.is_empty():
            return
        self._write_daily_partition(df, "kline_index_daily")

    def append_index_enriched(self, df: pl.DataFrame) -> None:
        """按日分区写入指数 enriched 数据。磁盘仅写入通用基础行情窄表。"""
        if df.is_empty():
            return
        from app.indicators.pipeline import ENRICHED_STORAGE_COLS
        storage_cols = [c for c in ENRICHED_STORAGE_COLS if c in df.columns]
        df_storage = df.select(storage_cols)
        self._write_daily_partition(df_storage, "kline_index_enriched")

    def append_etf_daily(self, df: pl.DataFrame) -> None:
        """按日分区写入 ETF 日K数据 (merge-upsert)。"""
        if df.is_empty():
            return
        self._write_daily_partition(df, "kline_etf_daily")

    def append_etf_enriched(self, df: pl.DataFrame) -> None:
        """按日分区写入 ETF enriched 数据。磁盘仅写入基础行情窄表。"""
        if df.is_empty():
            return
        from app.indicators.pipeline import ENRICHED_STORAGE_COLS
        storage_cols = [c for c in ENRICHED_STORAGE_COLS if c in df.columns]
        df_storage = df.select(storage_cols)
        self._write_daily_partition(df_storage, "kline_etf_enriched")

    def append_daily_asset(self, asset_type: str, df: pl.DataFrame) -> None:
        """按资产类型写入日K；stock/index 保持旧目录兼容。"""
        if asset_type == "stock":
            self.append_daily(df)
        elif asset_type == "index":
            self.append_index_daily(df)
        elif asset_type == "etf":
            self.append_etf_daily(df)

    def append_enriched_asset(self, asset_type: str, df: pl.DataFrame) -> None:
        """按资产类型写入 enriched；stock/index 保持旧目录兼容。"""
        if asset_type == "stock":
            self.append_enriched(df)
        elif asset_type == "index":
            self.append_index_enriched(df)
        elif asset_type == "etf":
            self.append_etf_enriched(df)

    def save_index_instruments(self, df: pl.DataFrame) -> None:
        """保存指数标的维表。"""
        if df.is_empty() or "symbol" not in df.columns:
            return
        out = self.store.data_dir / "instruments_index" / "instruments_index.parquet"
        out.parent.mkdir(parents=True, exist_ok=True)
        # 老库把两种资产放在同一文件。刷新指数前先迁出 ETF，优先保留独立表的更新值。
        if out.exists() and "asset_type" in pl.read_parquet_schema(out):
            legacy = pl.read_parquet(out, glob=False).filter(pl.col("asset_type") == "etf")
            if not legacy.is_empty():
                current = self.store.data_dir / "instruments_etf" / "instruments_etf.parquet"
                if current.exists():
                    legacy = pl.concat([legacy, pl.read_parquet(current, glob=False)], how="diagonal_relaxed")
                self.save_etf_instruments(legacy)
        self._atomic_write_parquet(df.unique(subset=["symbol"], keep="last").sort("symbol"), out)
        self._index_instruments_cache = None
        self._etf_instruments_cache = None
        self._etf_symbol_set_cache = None
        self._name_map_cache = None
        self._refresh_index_instruments()

    def save_etf_instruments(self, df: pl.DataFrame) -> None:
        """保存 ETF 标的维表到独立目录。"""
        if df.is_empty() or "symbol" not in df.columns:
            return
        if "asset_type" not in df.columns:
            df = df.with_columns(pl.lit("etf").alias("asset_type"))
        out = self.store.data_dir / "instruments_etf" / "instruments_etf.parquet"
        out.parent.mkdir(parents=True, exist_ok=True)
        self._atomic_write_parquet(df.unique(subset=["symbol"], keep="last").sort("symbol"), out)
        self._etf_instruments_cache = None
        self._name_map_cache = None
        self._refresh_etf_instruments()

    @staticmethod
    def _atomic_write_parquet(df: pl.DataFrame, out: Path, *, daily_partition: bool = False) -> None:
        """先写临时文件再原子替换, 避免进程中断留下损坏的 parquet。

        直接 write_parquet(out) 在进程被 kill (dev.sh 清端口用 kill -9)
        或断电时会留下半截文件, 之后 scan_parquet glob 整条链路报错。
        临时文件后缀 .tmp 不匹配 *.parquet glob, 不会被扫描误读。
        Windows 下目标正被并发读取时由 replace_with_retry 短退避穿过。
        """
        tmp = out.with_name(f".{out.name}.{uuid.uuid4().hex}.tmp")
        try:
            df.write_parquet(tmp)
            if daily_partition:
                replace_partition_file(tmp, out, replace=replace_with_retry)
            else:
                replace_with_retry(tmp, out)
        finally:
            tmp.unlink(missing_ok=True)

    def _write_daily_partition(self, df: pl.DataFrame, table: str) -> None:
        """按 date 分区写入 parquet，每个日期一个文件，支持 merge-upsert。"""
        base = self.store.data_dir / table
        generation_asset = {
            "kline_daily_enriched": "stock",
            "kline_etf_enriched": "etf",
            "kline_index_enriched": "index",
        }.get(table)
        # recover=True: 外部进程残留的僵死 publishing 标记不应阻塞实时/管道
        # enriched 落盘, 首次写入即接管自愈; 活进程的发布仍会抛错保护竞态。
        publication = (
            EnrichedPublication(self.store.data_dir, generation_asset, recover=True)
            if generation_asset is not None
            else None
        )
        for date_df in df.partition_by("date"):
            dt = date_df["date"][0]
            ds = dt.isoformat() if hasattr(dt, "isoformat") else str(dt)
            out = base / f"date={ds}" / "part.parquet"
            out.parent.mkdir(parents=True, exist_ok=True)
            self._optimistic_upsert_partition(out, date_df, publication)

    @staticmethod
    def _partition_fingerprint(path: Path) -> tuple[int, int, int, int] | None:
        """分区文件的 inode/版本指纹; 不存在返回 None。"""
        try:
            st = path.stat()
        except FileNotFoundError:
            return None
        return (st.st_dev, st.st_ino, st.st_mtime_ns, st.st_size)

    def _optimistic_upsert_partition(
        self,
        out: Path,
        incoming: pl.DataFrame,
        publication: EnrichedPublication | None,
        *,
        retries: int = 3,
    ) -> tuple[pl.DataFrame, str | None]:
        """单分区 merge-upsert: polars 读/合并/排序在 _write_lock 外, 锁内只做
        指纹校验 + 原子替换 + commit。

        背景: polars 并发执行存在死锁风险 (见 app.polars_guard), 重活若在
        _write_lock 内悬死, 全局写锁被永久持有, 所有写路径排队冻结。乐观模式
        把读/算移出锁外; 锁内用指纹确认基底未被其他写入者改动, 失配则重试,
        重试耗尽退回锁内直读直写 (正确性优先, 牺牲隔离性)。
        """
        def _merge(existing: pl.DataFrame) -> pl.DataFrame:
            rows = incoming if existing.is_empty() else pl.concat([existing, incoming], how="diagonal_relaxed")
            return _last_daily_quotes(rows)

        def _fingerprints():
            return {p: self._partition_fingerprint(p) for p in partition_files(out.parent)}

        def _validate_fingerprints(expected) -> None:
            if _fingerprints() != expected:
                raise _PartitionChangedError

        for _ in range(retries):
            base_fp = _fingerprints()
            try:
                existing = read_parquet_partition(out.parent, files=base_fp)
            except FileNotFoundError:
                continue  # 并发写刚刚合并了多个分片
            merged = _merge(existing)
            has_single_canonical_file = list(base_fp) == [out]
            unchanged = not existing.is_empty() and existing.equals(merged) and has_single_canonical_file
            temporary = None
            if not unchanged:
                temporary = (
                    publication.prepare_parquet(merged, out)
                    if publication is not None
                    else self._prepare_parquet_file(merged, out)
                )
            try:
                with self._write_lock:
                    if _fingerprints() != base_fp:
                        continue  # 基底被并发写入者改过, 出锁重读重算
                    # 指标流水线不持有仓库写锁。编码临时文件期间，它仍可提交新分区，
                    # 所以取得发布权后必须再核对一次合并基底。
                    try:
                        version = self._write_partition_locked(
                            out, merged, existing, publication, temporary_file=temporary,
                            before_replace=lambda expected=base_fp: _validate_fingerprints(expected),
                        )
                    except _PartitionChangedError:
                        continue
                return merged, version
            finally:
                if temporary is not None:
                    temporary.unlink(missing_ok=True)
        # 乐观重试耗尽时仍只把分区读取放在锁内。Parquet 编码和 fsync
        # 必须继续留在锁外，否则高频写入下的回退路径会重新造成全局阻塞。
        if publication is not None:
            publication.begin()
        try:
            for _ in range(3):
                fallback_fp = {
                    path: self._partition_fingerprint(path) for path in partition_files(out.parent)
                }
                try:
                    existing = read_parquet_partition(out.parent, files=fallback_fp)
                except FileNotFoundError:
                    continue
                merged = _merge(existing)
                temporary = None
                unchanged = (
                    not existing.is_empty()
                    and existing.equals(merged)
                    and list(fallback_fp) == [out]
                )
                if not unchanged:
                    temporary = (
                        publication.prepare_parquet(merged, out)
                        if publication is not None
                        else self._prepare_parquet_file(merged, out)
                    )
                try:
                    with self._write_lock:
                        if {p: self._partition_fingerprint(p) for p in partition_files(out.parent)} != fallback_fp:
                            continue
                        return merged, self._write_partition_locked(
                            out, merged, existing, publication, temporary_file=temporary,
                        )
                finally:
                    if temporary is not None:
                        temporary.unlink(missing_ok=True)
            raise _PartitionChangedError("partition changed during fallback write")
        finally:
            if publication is not None:
                publication.abandon()

    def _write_partition_locked(
        self,
        out: Path,
        merged: pl.DataFrame,
        existing: pl.DataFrame,
        publication: EnrichedPublication | None,
        *,
        temporary_file: Path | None = None,
        before_replace: Callable[[], None] | None = None,
    ) -> str | None:
        """锁内的纯文件阶段: 无变化跳过; 否则原子替换 + 提交 generation。"""
        # 即使行情未变化，也要完成上一次中断的分片合并。
        if not existing.is_empty() and existing.equals(merged) and partition_files(out.parent) == [out]:
            if publication is not None:
                publication.commit()  # 未写入时为无害空提交
            return None
        if publication is None:
            if temporary_file is None:
                temporary_file = self._prepare_parquet_file(merged, out)
            replace_partition_file(temporary_file, out, replace=replace_with_retry)
            return None
        else:
            # 写/提交失败必须结束发布会话, 否则一次瞬时失败会把 publishing
            # 标记挂到心跳超时, 期间所有读写都报"正在发布"。abandon 按是否
            # 已有分区落盘决定: 未写入 → 恢复 ready; 已写入 → 保持 fail-closed
            # (磁盘可能已换新内容, 不能沿用旧 generation 放行缓存)。
            try:
                if temporary_file is None:
                    publication.write_parquet(merged, out, before_replace=before_replace)
                else:
                    publication.publish_prepared_parquet(
                        temporary_file, out, merged, before_replace=before_replace,
                    )
                return publication.commit()
            except BaseException:
                publication.abandon()
                raise

    @staticmethod
    def _prepare_parquet_file(df: pl.DataFrame, out: Path) -> Path:
        out.parent.mkdir(parents=True, exist_ok=True)
        temporary = out.with_name(f".{out.name}.{uuid.uuid4().hex}.tmp")
        try:
            df.write_parquet(temporary)
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
        return temporary

    def merge_live_daily_asset(self, asset_type: str, df: pl.DataFrame) -> None:
        """按 symbol 合并当天指定资产日K分区。用于少量自选实时，不覆盖全市场。"""
        if df.is_empty() or "date" not in df.columns:
            return
        table = {
            "stock": "kline_daily",
            "index": "kline_index_daily",
            "etf": "kline_etf_daily",
        }.get(asset_type)
        if not table:
            return
        base = self.store.data_dir / table
        dt = df["date"][0]
        ds = dt.isoformat() if hasattr(dt, "isoformat") else str(dt)
        out = base / f"date={ds}" / "part.parquet"
        out.parent.mkdir(parents=True, exist_ok=True)
        self._optimistic_upsert_partition(out, df, None)

    def _with_instrument_metadata(self, asset_type: str, df: pl.DataFrame) -> pl.DataFrame:
        """补齐实时内存缓存所需的维表字段；这些字段不会写入 enriched 分区。"""
        if asset_type not in {"stock", "etf"} or df.is_empty():
            return df
        instruments = self.get_instruments_asset(asset_type)
        if instruments.is_empty() or "symbol" not in instruments.columns:
            return df
        metadata_cols = [
            c for c in ("name", "total_shares", "float_shares")
            if c in instruments.columns and c not in df.columns
        ]
        if not metadata_cols:
            return df
        metadata = instruments.select(["symbol", *metadata_cols]).unique(
            subset=["symbol"], keep="last",
        )
        return df.join(metadata, on="symbol", how="left")

    def merge_live_enriched_asset(self, asset_type: str, df: pl.DataFrame, *, persist: bool = True) -> pl.DataFrame | None:
        """按 symbol 合并当日 enriched。延迟写盘时返回本轮行，供监控独立于合并后的展示缓存使用。"""
        if df.is_empty() or "date" not in df.columns:
            return
        dt = df["date"][0]
        if asset_type not in {"stock", "etf", "index"}:
            return

        snapshot = self._latest_snapshot(asset_type)
        existing_cache, cache_date = self._cached_latest(asset_type, snapshot)
        cache_df = _last_daily_quotes(self._with_instrument_metadata(asset_type, df))
        merged_cache = cache_df
        generation, pending = None, None
        if cache_date == dt and existing_cache is not None and not existing_cache.is_empty():
            merged_cache = pl.concat([existing_cache, cache_df], how="diagonal_relaxed")
            if not persist and snapshot.generation is not None and existing_cache is snapshot.frame:
                # 只有新报价能跨磁盘版本使用。多次轮询可能分别更新不同的自选标的。
                generation = snapshot.generation
                pending = cache_df if snapshot.pending is None else pl.concat(
                    [snapshot.pending, cache_df], how="diagonal_relaxed",
                )
                pending = _last_daily_quotes(pending)
            merged_cache = _last_daily_quotes(merged_cache)

        if persist:
            stored, generation = self._persist_live_partition(asset_type, df, merge=True)
            if not _matches_published_quotes(merged_cache, stored, merge=False):
                # merge=True 只适用于确认本次写入的行情子集。用它验证整张
                # latest 快照会漏掉磁盘新增标的或把并发修订行排除在比较外，
                # 进而把不完整/过期缓存绑定到新 generation。无法证明整帧一致时
                # 清空快照，让后续读取从完整分区重新构建。
                self._set_latest_cache(asset_type, None, None, generation, snapshot.frame)
                return
        elif pending is None:
            pending = merged_cache
        self._set_latest_cache(asset_type, merged_cache, dt, generation, snapshot.frame, pending=pending)
        return None if persist else cache_df

    def flush_live_daily(self, df: pl.DataFrame) -> None:
        """覆写当天 kline_daily 分区 (实时行情落盘, 非merge)。"""
        if df.is_empty() or "date" not in df.columns:
            return
        self.flush_live_daily_asset("stock", df)

    def flush_live_daily_asset(self, asset_type: str, df: pl.DataFrame) -> None:
        """覆写当天指定资产日K分区 (实时行情落盘, 非merge)。"""
        if df.is_empty() or "date" not in df.columns:
            return
        table = {
            "stock": "kline_daily",
            "index": "kline_index_daily",
            "etf": "kline_etf_daily",
        }.get(asset_type)
        if not table:
            return
        base = self.store.data_dir / table
        dt = df["date"][0]
        ds = dt.isoformat() if hasattr(dt, "isoformat") else str(dt)
        out = base / f"date={ds}" / "part.parquet"
        out.parent.mkdir(parents=True, exist_ok=True)
        # 覆写语义: 排序在锁外, 锁内只做原子替换。
        df_sorted = _last_daily_quotes(df)
        fingerprints = {
            path: self._partition_fingerprint(path) for path in partition_files(out.parent)
        }
        # Parquet 编码可能覆盖数十秒的全市场快照。先在锁外准备临时文件，
        # 取得写锁后只做分区替换，避免读请求长时间等待全局锁。
        temporary = self._prepare_parquet_file(df_sorted, out)
        try:
            with self._write_lock:
                current = {
                    path: self._partition_fingerprint(path) for path in partition_files(out.parent)
                }
                if current != fingerprints:
                    raise _PartitionChangedError("daily partition changed during overwrite staging")
                replace_partition_file(temporary, out, replace=replace_with_retry)
        finally:
            temporary.unlink(missing_ok=True)

    def flush_live_enriched(self, df: pl.DataFrame) -> None:
        """覆写当天 kline_daily_enriched 分区 (实时 enriched 落盘, 非merge)。

        内存缓存保留完整指标列供各服务使用，磁盘仅写入 14 列存储列。
        """
        self.flush_live_enriched_asset("stock", df)

    def flush_live_enriched_asset(self, asset_type: str, df: pl.DataFrame, *, persist: bool = True) -> pl.DataFrame | None:
        """覆写当天指定资产 enriched 分区。延迟写盘时返回本轮带维表字段的行情。"""
        if df.is_empty() or "date" not in df.columns or asset_type not in {"stock", "etf", "index"}:
            return
        previous = self._latest_snapshot(asset_type).frame
        cache_df = _last_daily_quotes(self._with_instrument_metadata(asset_type, df))
        generation = self._persist_live_partition(asset_type, df, merge=False)[1] if persist else None
        self._set_latest_cache(
            asset_type, cache_df, df["date"][0], generation, previous, pending=None if persist else cache_df,
        )
        return None if persist else cache_df

    def persist_live_enriched_asset(self, asset_type: str, df: pl.DataFrame, *, merge: bool) -> None:
        """异步落盘只确认内容一致的原帧，不替换更新的盘中报价。"""
        if df.is_empty() or "date" not in df.columns or asset_type not in {"stock", "etf", "index"}:
            return
        frame, day, _, pending = self._latest_snapshot(asset_type)
        stored, generation = self._persist_live_partition(asset_type, df, merge=merge)
        if frame is None or pending is None or day != df["date"][0]:
            return
        if _matches_published_quotes(frame, stored, merge=False):
            self._set_latest_cache(asset_type, frame, day, generation, frame)
        elif _matches_published_quotes(pending, stored, merge=merge):
            # 冷缓存时整帧就是待写报价，也可能仅覆盖分区的一部分。写盘后
            # 使局部快照失效，避免遗漏其他标的或覆盖之后的行情修正。
            self._set_latest_cache(asset_type, None, None, generation, frame)

    def _persist_live_partition(
        self, asset_type: str, df: pl.DataFrame, *, merge: bool,
    ) -> tuple[pl.DataFrame, str]:
        from app.indicators.pipeline import ENRICHED_STORAGE_COLS

        storage_cols = [c for c in ENRICHED_STORAGE_COLS if c in df.columns]
        df_storage = df.select(storage_cols)
        base = self.store.data_dir / enriched_dirname(asset_type)
        dt = df["date"][0]
        ds = dt.isoformat() if hasattr(dt, "isoformat") else str(dt)
        out = base / f"date={ds}" / "part.parquet"
        out.parent.mkdir(parents=True, exist_ok=True)
        publication = EnrichedPublication(self.store.data_dir, asset_type, recover=True)
        # 幂等写入不会提交新版本。读基底前为无标记的旧库初始化版本，避免把
        # 已落盘的相同行情永久当作待写盘报价，也不能事后认领并发修订的版本。
        try:
            before = get_enriched_generation(self.store.data_dir, asset_type)
        except EnrichedGenerationUnavailableError:
            before = None
        if merge:
            stored, version = self._optimistic_upsert_partition(out, df_storage, publication)
        else:
            stored = _last_daily_quotes(df_storage)
            # 覆写时读旧内容只为跳过无变化的写。重活放在锁外。
            fingerprints = {
                path: self._partition_fingerprint(path) for path in partition_files(out.parent)
            }
            try:
                existing = read_parquet_partition(out.parent, files=fingerprints)
            except FileNotFoundError:
                existing = pl.DataFrame()  # 并发合并旧分片，完整行情仍按覆盖语义写入
            temporary = None
            if not (
                not existing.is_empty()
                and existing.equals(stored)
                and partition_files(out.parent) == [out]
            ):
                # 与 merge-upsert 一样，编码和 fsync 必须在仓库锁外完成。
                temporary = publication.prepare_parquet(stored, out)
            try:
                with self._write_lock:
                    def validate_base() -> None:
                        current = {
                            path: self._partition_fingerprint(path)
                            for path in partition_files(out.parent)
                        }
                        if current != fingerprints:
                            raise _PartitionChangedError(
                                "enriched partition changed during overwrite staging"
                            )

                    version = self._write_partition_locked(
                        out, stored, existing, publication, temporary_file=temporary,
                        before_replace=validate_base,
                    )
            finally:
                if temporary is not None:
                    temporary.unlink(missing_ok=True)
        confirmed = version or before
        if confirmed is None:
            # 读到相同内容时另一个发布尚未结束，调用方保留待写项，稍后重试。
            raise EnrichedGenerationUnavailableError("cannot confirm live quotes during publication")
        return stored, confirmed
