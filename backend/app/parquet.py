"""Polars parquet helpers."""
from __future__ import annotations

import logging
import os
import shutil
import uuid
from collections.abc import Callable, Iterable
from contextlib import suppress
from datetime import date
from glob import escape, glob, has_magic
from os.path import samestat
from pathlib import Path, PurePath
from typing import Any
from unicodedata import normalize

import polars as pl
from tivelo_data.legacy.repository_files import PARTITION_PUBLICATION_PENDING

from app.factor_research.locking import FileLock, FileLockUnavailableError, _fsync_directory

logger = logging.getLogger(__name__)

DAILY_STORAGE_SCHEMA: dict[str, pl.DataType] = {
    "symbol": pl.Utf8,
    "date": pl.Date,
    "open": pl.Float64,
    "high": pl.Float64,
    "low": pl.Float64,
    "close": pl.Float64,
    "volume": pl.Float64,
    "amount": pl.Float64,
    "quote_ts": pl.Int64,
}

ENRICHED_STORAGE_SCHEMA: dict[str, pl.DataType] = {
    "symbol": pl.Utf8,
    "date": pl.Date,
    "open": pl.Float64,
    "high": pl.Float64,
    "low": pl.Float64,
    "close": pl.Float64,
    "volume": pl.Float64,
    "amount": pl.Float64,
    "raw_close": pl.Float64,
    "raw_high": pl.Float64,
    "raw_low": pl.Float64,
    "turnover_rate": pl.Float64,
    "consecutive_limit_ups": pl.UInt32,
    "consecutive_limit_downs": pl.UInt32,
    "quote_ts": pl.Int64,
}


def date_partition_dirs(
    base: Path, *, start: date | None = None, end: date | None = None,
) -> list[Path]:
    """列出有数据文件的日期分区，忽略中断写入等留下的空目录。"""
    days = []
    for part in base.glob("date=????-??-??"):
        try:
            day = date.fromisoformat(part.name[5:])
        except ValueError:
            continue
        if (start is not None and day < start) or (end is not None and day > end):
            continue
        # 默认每个分区只有 part.parquet，优先直接检查，兼容旧库分片文件。
        _require_published_partition(part)
        if (part / "part.parquet").is_file() or any(p.is_file() for p in part.glob("*.parquet")):
            days.append(part)
    return sorted(days)


def partition_files(directory: Path) -> list[Path]:
    """只枚举单日已发布的文件，写入暂存文件不在其中。"""
    try:
        return sorted(p for p in directory.iterdir() if p.name.endswith(".parquet") and p.is_file())
    except FileNotFoundError:
        return []


def read_parquet_partition(directory: Path, *, files: Iterable[Path] | None = None) -> pl.DataFrame:
    """兼容旧库同日分片及可选字段差异。固定文件句柄避免单文件跨版本混读。"""
    _require_published_partition(directory)
    frames = []
    paths = partition_files(directory) if files is None else files
    # 主文件发布后、旧分片退役前可能崩溃。重叠行始终以已发布的主文件为准。
    for path in sorted(paths, key=lambda p: (p.name == "part.parquet", p.name)):
        with path.open("rb") as snapshot:
            frames.append(pl.read_parquet(snapshot))
    _require_published_partition(directory)
    if not frames:
        return pl.DataFrame()
    if len(frames) == 1:
        return frames[0]
    combined = pl.concat(frames, how="diagonal_relaxed")
    if {"symbol", "date"}.issubset(combined.columns):
        return combined.unique(["symbol", "date"], keep="last", maintain_order=True)
    return combined


class PartitionRollbackError(OSError):
    """日分区替换后旧分片未能完全恢复，不能继续使用原快照。"""


class PartitionPublishingError(OSError):
    """日分区的旧分片尚未全部退役。"""


def _require_published_partition(part: Path) -> None:
    if (part / PARTITION_PUBLICATION_PENDING).exists():
        raise PartitionPublishingError(f"日分区 {part.name} 发布尚未完成")


def recover_partition_publications(table: Path) -> None:
    """启动时恢复旧库多分片迁移。完整的新分区已保存在待发布文件中。"""
    if table.is_symlink():
        return
    pending_files = sorted(table.glob(f"date=*/{PARTITION_PUBLICATION_PENDING}"))
    if not pending_files:
        return
    try:
        with FileLock(table / ".partition-publication.lock"):
            for pending in pending_files:
                part = pending.parent
                if not pending.exists():
                    continue
                try:
                    paths = partition_files(part)
                    if part.is_symlink() or pending.is_symlink() or any(p.is_symlink() for p in paths):
                        raise ValueError("日分区包含链接，无法恢复发布")
                    pl.read_parquet_schema(pending)
                    out = part / "part.parquet"
                    for old in paths:
                        if old != out:
                            old.unlink()
                    # 先固化退役结果，避免断电后移除的旧行重新出现在历史中。
                    _fsync_directory(part)
                    os.replace(pending, out)
                    _fsync_directory(part)
                    for retired in part.glob("*.parquet.partition-retired.tmp"):
                        retired.unlink(missing_ok=True)
                except (OSError, ValueError, pl.exceptions.PolarsError):
                    logger.exception("日分区 %s 发布恢复失败", part.name)
    except FileLockUnavailableError:
        # 另一个进程仍在发布，读取方在事务完成前拒绝读取该分区。
        return


def replace_partition_file(
    temporary: Path, out: Path, *, replace: Callable[[Path, Path], None] = os.replace,
) -> None:
    """在调用者的写锁内发布完整日分区。新文件就绪后才收起旧分片，失败时回滚。"""
    part = out.parent
    if out.name != "part.parquet" or not part.name.startswith("date="):
        raise ValueError("日分区写入路径无效")
    paths = partition_files(part)
    if part.is_symlink() or part.parent.is_symlink() or any(p.is_symlink() for p in paths):
        raise ValueError("日分区包含链接，无法安全替换")
    extra = [p for p in paths if p != out]
    _require_published_partition(part)
    if not extra:
        replace(temporary, out)
        return

    with FileLock(part.parent / ".partition-publication.lock"):
        _require_published_partition(part)
        _replace_sharded_partition(temporary, out, extra, out in paths, replace)


def _replace_sharded_partition(
    temporary: Path, out: Path, extra: list[Path], has_main: bool,
    replace: Callable[[Path, Path], None],
) -> None:
    part = out.parent
    pending = part / PARTITION_PUBLICATION_PENDING
    # 先持久化完整的新分区。进程意外退出后可以重做，读取方也能区分旧库分片
    # 与正在退役的分片，避免已删除的旧记录重新出现。
    staged = temporary.with_name(f".{uuid.uuid4().hex}.tmp")
    try:
        shutil.copyfile(temporary, staged)
        with staged.open("r+b") as stream:
            os.fsync(stream.fileno())
        os.replace(staged, pending)
        _fsync_directory(part)
    finally:
        staged.unlink(missing_ok=True)

    # 正常单文件写入无需备份。仅在合并旧库分片时保留主文件以应对个别分片被占用。
    suffix = ".partition-retired.tmp"
    backup = out.with_name(out.name + suffix) if has_main else None
    retired: list[tuple[Path, Path]] = []
    try:
        if backup is not None:
            shutil.copy2(out, backup)
        replace(temporary, out)
    except BaseException:
        if backup is not None:
            backup.unlink(missing_ok=True)
        pending.unlink(missing_ok=True)
        _fsync_directory(part)
        raise
    try:
        for path in extra:
            saved = path.with_name(path.name + suffix)
            os.replace(path, saved)
            retired.append((path, saved))
    except BaseException:
        # 即使一个旧分片无法还原，仍应尝试恢复其他分片及主文件。
        restores = [(saved, path) for path, saved in reversed(retired)]
        restores.append((backup, out) if backup is not None else (out, temporary))
        errors = []
        for source, destination in restores:
            try:
                os.replace(source, destination)
            except OSError as exc:
                errors.append(exc)
        if errors:
            raise PartitionRollbackError(f"日分区 {part.name} 回滚失败: {errors[0]}") from errors[0]
        _fsync_directory(part)
        pending.unlink()
        _fsync_directory(part)
        raise
    _fsync_directory(part)
    pending.unlink()
    _fsync_directory(part)
    for path in [backup, *(saved for _, saved in retired)]:
        if path is not None:
            try:
                path.unlink()
            except OSError as exc:
                logger.warning("日分区已发布，清理临时备份失败: %s", exc)


def parquet_glob(directory: PurePath, pattern: str = "**/*.parquet") -> str:
    """Match a Parquet pattern beneath a literal directory on Windows and POSIX."""
    if isinstance(directory, Path):
        # Escaped components are still matched case-sensitively by the globber.
        parts = list(directory.parts)
        for index, part in enumerate(parts):
            if part == directory.anchor or escape(part) == part:
                continue
            parent = Path(*parts[:index])
            with suppress(OSError):
                expected = (parent / part).lstat()
                folded = normalize("NFC", part).casefold()
                for entry in parent.iterdir():
                    if entry.name == part:
                        break
                    if normalize("NFC", entry.name).casefold() == folded and samestat(
                        entry.lstat(), expected
                    ):
                        parts[index] = entry.name
                        break
        directory = Path(*parts)
    return f"{escape(directory.as_posix().rstrip('/'))}/{pattern}"


def scan_parquet_compat(source: Any, **kwargs: Any) -> pl.LazyFrame:
    """Scan partitioned parquet while tolerating additive schema changes."""
    kwargs.setdefault("missing_columns", "insert")
    kwargs.setdefault("extra_columns", "ignore")
    return pl.scan_parquet(source, **kwargs)


def _scan_daily_partitions(source: Any, **kwargs: Any) -> pl.LazyFrame:
    # 只对同日有多个文件的分区做去重，正常的多年扫描仍可直接下推谓词。
    if isinstance(source, (str, Path)) and kwargs.get("glob", True) and has_magic(str(source)):
        files = glob(str(source), recursive=True)
        if files:
            source, kwargs["glob"] = files, False
    if isinstance(source, (list, tuple)) and source and isinstance(source[0], (str, Path)):
        by_day: dict[Path, list[Path]] = {}
        for item in source:
            path = Path(item)
            by_day.setdefault(path.parent, []).append(path)
        for directory in by_day:
            if directory.name.startswith("date="):
                _require_published_partition(directory)
        if len(by_day) < len(source):
            singles = [paths[0] for paths in by_day.values() if len(paths) == 1]
            shards = [p for paths in by_day.values() if len(paths) > 1 for p in paths]
            shards.sort(key=lambda p: (p.name == "part.parquet", p.name))
            recovered = scan_parquet_compat(shards, **kwargs)
            keys = ["symbol", "date"]
            if path_column := kwargs.get("include_file_paths"):
                # 校验需要保留错日行，不能让另一分区的同键主文件提前覆盖它。
                directory = pl.col(path_column).str.replace(r"[/\\][^/\\]+$", "")
                recovered = recovered.with_columns(directory.alias("_shard_directory"))
                keys.append("_shard_directory")
            recovered = recovered.unique(keys, keep="last", maintain_order=True)
            if path_column:
                recovered = recovered.drop("_shard_directory")
            if not singles:
                return recovered
            return pl.concat([scan_parquet_compat(singles, **kwargs), recovered])
    elif isinstance(source, (str, Path)) and Path(source).parent.name.startswith("date="):
        _require_published_partition(Path(source).parent)
    return scan_parquet_compat(source, **kwargs)


def scan_daily_parquet(source: Any, **kwargs: Any) -> pl.LazyFrame:
    kwargs.setdefault("schema", DAILY_STORAGE_SCHEMA)
    kwargs.setdefault("cast_options", pl.ScanCastOptions(integer_cast="allow-float"))
    return _scan_daily_partitions(source, **kwargs)


def scan_enriched_parquet(source: Any, **kwargs: Any) -> pl.LazyFrame:
    kwargs.setdefault("schema", ENRICHED_STORAGE_SCHEMA)
    kwargs.setdefault("cast_options", pl.ScanCastOptions(integer_cast="allow-float"))
    return _scan_daily_partitions(source, **kwargs)
