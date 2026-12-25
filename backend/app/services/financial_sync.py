"""财务数据独立同步服务。

解耦于 K-line 管道, 自有调度 + 自有存储。
能力门控: Cap.FINANCIAL (Expert 套餐)
"""
from __future__ import annotations

import asyncio
import logging
import re
import threading
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import polars as pl
import psutil

from app.data_providers.capability_set import Cap, CapabilitySet, has_native_capability
from app.data_quality.report_dates import report_day, with_announcement_date
from app.factor_research.locking import FileLock, FileLockUnavailableError
from app.services.fs_utils import atomic_write_parquet

logger = logging.getLogger(__name__)

# 每个 API 请求最多 100 个标的
_BATCH_SIZE = 100

# 财务报表 + 历史股本表
FINANCIAL_TABLES = ("metrics", "income", "balance_sheet", "cash_flow", "shares")
_TASK_MARKER = re.compile(r"\.task-(clear|sync)-(\d{1,10})-(\d+\.\d+)-[0-9a-f]{32}")


class FinancialTaskBusyError(RuntimeError):
    """清空与财务任务互斥，调用方可直接提示稍后重试。"""


def _register_financial_task(data_dir: Path, *, clearing: bool = False) -> Path:
    """只在登记时持发布锁。根层的唯一标记在清空时保留，退出时可无锁删除。"""
    root = data_dir / "financials"
    kind = "clear" if clearing else "sync"
    owner = psutil.Process()
    marker = root / f".task-{kind}-{owner.pid}-{owner.create_time()}-{uuid.uuid4().hex}"
    try:
        with FileLock(root / ".write.lock"):
            for entry in root.iterdir():
                match = _TASK_MARKER.fullmatch(entry.name)
                if not match:
                    continue
                # PID 可能已复用。不能确定归属时保守拒绝，避免清掉仍在使用的数据。
                task, pid, created = match.groups()
                try:
                    alive = psutil.Process(int(pid)).create_time() == float(created)
                except psutil.NoSuchProcess:
                    alive = False
                except psutil.AccessDenied:
                    alive = True
                if not alive:
                    entry.unlink(missing_ok=True)
                elif task == "clear":
                    raise FinancialTaskBusyError("正在清空数据，请稍后重试")
                elif clearing:
                    raise FinancialTaskBusyError("财务数据正在同步或回填，请稍后再清空")
            marker.touch(exist_ok=False)
    except FileLockUnavailableError as exc:
        raise FinancialTaskBusyError("财务数据正在更新，请稍后重试") from exc
    return marker


@contextmanager
def financial_task(data_dir: Path, *, clearing: bool = False) -> Iterator[None]:
    marker = _register_financial_task(data_dir, clearing=clearing)
    try:
        yield
    finally:
        marker.unlink(missing_ok=True)


# ================================================================
# 同步函数
# ================================================================

def _get_symbols(data_dir: Path) -> list[str]:
    """从 instruments 表获取标的列表。"""
    inst_path = data_dir / "instruments" / "instruments.parquet"
    if not inst_path.exists():
        return []
    try:
        df = pl.read_parquet(inst_path, glob=False, columns=["symbol"])
        symbols = df["symbol"].drop_nulls().cast(pl.String).unique(maintain_order=True)
        valid = symbols.filter(symbols.str.contains(r"^[0-9]{6}\.(SH|SZ|BJ)$"))
        if df.height and valid.is_empty():
            raise RuntimeError("instruments 没有有效的标的代码，已保留原财务数据")
        return valid.to_list()
    except (OSError, pl.exceptions.PolarsError) as exc:
        raise RuntimeError("读取 instruments 失败，已保留原财务数据") from exc


def _selected_provider(provider_name: str | None = None) -> str:
    from app.services import preferences

    return provider_name or preferences.get_financial_provider()


def _financial_is_custom(provider_name: str | None = None) -> bool:
    """当前财务数据源是否走 custom (用于绕过 TickFlow Expert 套餐门槛)。"""
    provider = _selected_provider(provider_name)
    if provider == "tickflow":
        return False
    from app.data_providers import custom as custom_sources
    return custom_sources.provider_has_dataset(provider, "financial")


def financial_available(capset: CapabilitySet, provider_name: str | None = None) -> bool:
    """插件授权仅对已配置财务数据集的源有效。"""
    provider = _selected_provider(provider_name)
    if provider == "tickflow":
        return has_native_capability(capset, Cap.FINANCIAL)
    return _financial_is_custom(provider)


def _financial_capability_label() -> str:
    """门禁日志标签: "财务数据 ← fuyao" / "…(档位不足)", 便于判断该切哪个源。"""
    from app.data_providers.capabilities import capability_gate
    _, label = capability_gate("financial")
    return label


def _fetch_table(
    table: str,
    symbols: list[str],
    capset: CapabilitySet,
    latest_only: bool = True,
    *,
    provider_name: str | None = None,
) -> pl.DataFrame:
    """通过当前财务数据源拉取一张标准化财务表。"""
    provider_name = _selected_provider(provider_name)
    is_custom = provider_name != "tickflow"
    if not is_custom and not has_native_capability(capset, Cap.FINANCIAL):
        logger.info("sync_%s skipped: %s 不可用", table, _financial_capability_label())
        return pl.DataFrame()
    if not symbols:
        logger.warning("sync_%s skipped: no symbols", table)
        return pl.DataFrame()

    # 自定义数据源分流
    if is_custom:
        from app.data_providers import custom as custom_sources
        try:
            provider = custom_sources.get_provider(provider_name)
            options = custom_sources.requested_scope_kwargs(provider) if table == "shares" else {}
            df = provider.get_financials(table, symbols, latest_only=latest_only, **options)
        except Exception as e:
            raise RuntimeError(f"{table} 财务数据源请求失败") from e
        if not isinstance(df, pl.DataFrame) or (not df.is_empty() and "symbol" not in df.columns):
            raise ValueError(f"{table} 财务数据源返回格式错误")
        return df

    from app.tickflow.client import get_client
    tf = get_client()

    # 分批拉取
    api_method = {
        "metrics": tf.financials.metrics,
        "income": tf.financials.income,
        "balance_sheet": tf.financials.balance_sheet,
        "cash_flow": tf.financials.cash_flow,
        "shares": getattr(tf.financials, "shares", None),
    }[table]
    if api_method is None:
        logger.warning("sync_shares skipped: current TickFlow SDK does not support shares")
        return pl.DataFrame()

    all_records: list[dict] = []
    total_batches = (len(symbols) + _BATCH_SIZE - 1) // _BATCH_SIZE

    for i in range(0, len(symbols), _BATCH_SIZE):
        chunk = symbols[i : i + _BATCH_SIZE]
        batch_num = i // _BATCH_SIZE + 1
        try:
            data = api_method(chunk, latest=latest_only)
            # data 格式: { "600519.SH": [record, ...], ... }
            if not isinstance(data, dict):
                raise ValueError("财务数据源返回格式错误")
            for sym, records in data.items():
                if not isinstance(records, list) or not all(isinstance(rec, dict) for rec in records):
                    raise ValueError("财务记录格式错误")
                all_records.extend({**rec, "symbol": sym} for rec in records)
            logger.debug("sync_%s batch %d/%d: %d records", table, batch_num, total_batches, len(data))
        except Exception as e:
            raise RuntimeError(f"{table} 财务数据源请求失败 ({batch_num}/{total_batches})") from e

    if not all_records:
        return pl.DataFrame()

    df = pl.DataFrame(all_records, infer_schema_length=None)
    if df.is_empty() or "symbol" not in df.columns:
        return pl.DataFrame()
    return df


def _write_table(table: str, df: pl.DataFrame, data_dir: Path) -> int:
    if df.is_empty() or "symbol" not in df.columns:
        return 0

    df = _merge_report_history(df)
    if df.is_empty():
        return 0
    return _publish_table(table, df, data_dir)


def _publish_table(table: str, df: pl.DataFrame, data_dir: Path) -> int:
    out_dir = data_dir / "financials" / table
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / "part.parquet"
    atomic_write_parquet(df, out_file)

    logger.info("sync_%s done: %d records written", table, len(df))
    return len(df)


def financial_file_version(path: Path) -> tuple[int, int, int, int] | None:
    """同步和历史回填均以原子替换发布，用文件版本检测并发变更。"""
    try:
        info = path.stat()
    except FileNotFoundError:
        return None
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def _merge_report_history(*frames: pl.DataFrame, counts: dict[str, int] | None = None) -> pl.DataFrame:
    """按整行去重。不同公告及同日不同内容必须可追溯，选版留给读端。"""
    nonempty = [frame for frame in frames if not frame.is_empty()]
    if not nonempty:
        return pl.DataFrame()
    if any(not {"symbol", "period_end"} <= set(frame.columns) for frame in nonempty):
        raise ValueError("财务记录缺少标的或报告期，已保留原文件")
    merged = pl.concat(nonempty, how="diagonal_relaxed")
    # 只检查发生类型提升的数值列。整型转浮点可能在去重前合并不同的大整数。
    # 也不能因为上游某一批返回文本就把整列历史金额改成字符串。
    schema = merged.schema
    offset = 0
    for source in nonempty:
        for name, dtype in source.schema.items():
            if not dtype.is_numeric() or schema[name] == dtype:
                continue
            column = merged[name].slice(offset, source.height)
            if not schema[name].is_numeric() or not column.cast(dtype, strict=False).equals(source[name]):
                raise ValueError(f"财务列 {name} 合并时类型不兼容或会损失精度，已保留原文件")
        offset += source.height
    if counts is None:
        unique = merged.unique(maintain_order=True)
    else:
        # 旧行在前，同内容首次出现的位置用于识别真正增加的版本。旧库可能含重复行。
        previous_rows = frames[0].height
        index = "_sync_row"
        while index in merged.columns:
            index += "_"
        unique = merged.with_row_index(index).unique(subset=merged.columns, keep="first", maintain_order=True)
        old = unique[index] < previous_rows
        reports = unique.select("symbol", "period_end")
        added = reports.n_unique() - reports.filter(old).n_unique()
        counts.update(added=added, revised=unique.height - int(old.sum()) - added)
        unique = unique.drop(index)
    logger.info("财务记录 %d 行，去除完全重复 %d 行", merged.height, merged.height - unique.height)
    keys = ["symbol", "period_end"]
    if "announce_date" in unique.columns:
        keys.append("announce_date")
    return unique.sort(keys, nulls_last=True, maintain_order=True)


def _normalize_report_dates(df: pl.DataFrame, *, incoming: bool) -> pl.DataFrame:
    df = with_announcement_date(df)
    if "ann_date" in df.columns:
        # 仅保留冲突的别名。可解析日期统一格式，无法解析时保留原文，避免换源后误报修订。
        alias_day = report_day("ann_date")
        df = df.with_columns(
            pl.when(report_day("announce_date") == alias_day).then(None)
            .otherwise(pl.coalesce(alias_day.cast(pl.String), pl.col("ann_date").cast(pl.String))).alias("ann_date")
        )
        if df["ann_date"].null_count() == df.height:
            df = df.drop("ann_date")
    dates = [key for key in ("period_end", "announce_date", "first_announce_date", "initial_announce_date")
             if key in df.columns]
    if not incoming:
        # 旧库允许混合日期格式，不丢弃无法解析的原始值。没有新增版本时不重写文件。
        return df.with_columns(
            pl.coalesce(report_day(key).cast(pl.String), pl.col(key).cast(pl.String)).alias(key) for key in dates
        )
    normalized = df.with_columns(report_day(key).cast(pl.String).alias(key) for key in dates)
    if normalized["period_end"].null_count() or any(
        normalized[key].null_count() != df[key].null_count() for key in dates
    ):
        raise ValueError("财务记录的报告期或公告日期无效，已保留原文件")
    return normalized


def _incoming_reports(
    df: pl.DataFrame, batch: list[str], *, allow_disjoint: bool = False,
) -> pl.DataFrame:
    if not {"symbol", "period_end"} <= set(df.columns):
        raise ValueError("财务记录缺少标的或报告期，已保留原文件")
    if df["symbol"].null_count() or df.schema["symbol"] != pl.String:
        raise ValueError("财务记录的标的代码无效，已保留原文件")
    # 全市场源可能尚无新上市标的的历史报告，仍须校验来源以免掩盖格式错误。
    if not df["symbol"].str.contains(r"^[0-9]{6}\.(SH|SZ|BJ)$").all():
        raise ValueError("财务记录的标的代码无效，已保留原文件")
    matched = df.filter(pl.col("symbol").is_in(batch))
    if matched.is_empty():
        if not allow_disjoint:
            raise ValueError("财务数据源返回的标的与请求不匹配，已保留原文件")
        return _normalize_report_dates(df, incoming=True).head(0)
    return _normalize_report_dates(matched, incoming=True)


def _sync_history_table_for_symbols(
    table: str,
    symbols: list[str] | None,
    data_dir: Path,
    capset: CapabilitySet,
    *,
    provider_name: str | None = None,
    counts: dict[str, int] | None = None,
) -> int:
    with financial_task(data_dir):
        if symbols is None:
            symbols = _get_symbols(data_dir)
        return _sync_history_table(table, symbols, data_dir, capset, provider_name=provider_name, counts=counts)


def _sync_history_table(
    table: str,
    symbols: list[str],
    data_dir: Path,
    capset: CapabilitySet,
    *,
    provider_name: str | None = None,
    counts: dict[str, int] | None = None,
) -> int:
    """历史累积同步: 保留已有各期记录, 仅拉最新期 + 为新标的补全量历史。

    与 shares 同一模式。若改为 latest_only 全量覆盖, 历史各期会在每次同步时
    被冲掉, 财务因子将永远只有单期快照, 任何回测都是未来函数。
    """
    # 读取损坏不能当作首次同步，否则可能用不完整的远端结果覆盖历史。
    path = data_dir / "financials" / table / "part.parquet"
    if not symbols:
        return 0
    provider_name = _selected_provider(provider_name)
    version = financial_file_version(path)
    existing = pl.read_parquet(path, glob=False) if version else pl.DataFrame()
    existing_symbols = set(existing["symbol"].drop_nulls().to_list()) if not existing.is_empty() else set()
    missing = [sym for sym in symbols if sym not in existing_symbols]
    current = [sym for sym in symbols if sym in existing_symbols]
    incoming = []
    for batch, latest in ((missing, False), (current, True)):
        if batch:
            df = _fetch_table(table, batch, capset, latest_only=latest, provider_name=provider_name)
            if not df.is_empty():
                reports = _incoming_reports(df, batch, allow_disjoint=not latest and provider_name != "tickflow")
                if not reports.is_empty():
                    incoming.append(reports)
    if not incoming:
        return 0
    if counts is None:
        counts = {}
    merged = _merge_report_history(_normalize_report_dates(existing, incoming=False), *incoming, counts=counts)
    with FileLock(path.parents[1] / ".write.lock"):
        if financial_file_version(path) != version:
            raise RuntimeError(f"{table} 同步期间财务表发生变更，请重试")
        if not any(counts.values()):
            return existing.height
        if table != "shares":
            return _publish_table(table, merged, data_dir)
        # 写前标记。中断或重算失败时下次补做，写入失败时保留此前的待重算状态。
        pending = path.with_name(".recompute-pending")
        was_pending = pending.exists()
        path.parent.mkdir(parents=True, exist_ok=True)
        pending.touch()
        try:
            return _publish_table(table, merged, data_dir)
        except Exception:
            if not was_pending and financial_file_version(path) == version:
                pending.unlink(missing_ok=True)
            raise


def sync_metrics(
    data_dir: Path, capset: CapabilitySet, *, provider_name: str | None = None, counts: dict[str, int] | None = None,
) -> int:
    """同步核心财务指标 (metrics), 历史各期累积保留。"""
    return _sync_history_table_for_symbols(
        "metrics", None, data_dir, capset, provider_name=provider_name, counts=counts,
    )


def sync_income(
    data_dir: Path, capset: CapabilitySet, *, provider_name: str | None = None, counts: dict[str, int] | None = None,
) -> int:
    """同步利润表, 历史各期累积保留。"""
    return _sync_history_table_for_symbols(
        "income", None, data_dir, capset, provider_name=provider_name, counts=counts,
    )


def sync_balance_sheet(
    data_dir: Path, capset: CapabilitySet, *, provider_name: str | None = None, counts: dict[str, int] | None = None,
) -> int:
    """同步资产负债表, 历史各期累积保留。"""
    return _sync_history_table_for_symbols(
        "balance_sheet", None, data_dir, capset, provider_name=provider_name, counts=counts,
    )


def sync_cash_flow(
    data_dir: Path, capset: CapabilitySet, *, provider_name: str | None = None, counts: dict[str, int] | None = None,
) -> int:
    """同步现金流量表, 历史各期累积保留。"""
    return _sync_history_table_for_symbols(
        "cash_flow", None, data_dir, capset, provider_name=provider_name, counts=counts,
    )


def sync_shares(
    data_dir: Path, capset: CapabilitySet, *, provider_name: str | None = None, counts: dict[str, int] | None = None,
) -> int:
    """同步历史股本表。"""
    return _sync_history_table_for_symbols(
        "shares", None, data_dir, capset, provider_name=provider_name, counts=counts,
    )


def _recompute_share_dependents(data_dir: Path, repo: Any | None) -> None:
    shares = get_financial_df(data_dir, "shares")
    if shares.is_empty() or "symbol" not in shares.columns:
        raise RuntimeError("无法读取待重算的股本数据")
    symbols = sorted(set(shares["symbol"].drop_nulls().cast(pl.Utf8).to_list()))
    if not symbols:
        raise RuntimeError("待重算的股本数据没有可用标的")

    from app.indicators.pipeline import run_pipeline

    written = run_pipeline(data_dir=data_dir, symbols=symbols, recompute_shares=shares)
    logger.info(
        "shares sync recomputed enriched: %d symbols, %d rows",
        len(symbols),
        written,
    )
    if repo is not None and written:
        repo.rebuild_views()
        repo.refresh_cache(background=True)


def _finish_share_recompute(pending: Path, recompute: Callable[[], None]) -> None:
    target = pending.with_name("part.parquet")
    version = financial_file_version(target)
    recompute()
    with FileLock(pending.parents[1] / ".write.lock"):
        if financial_file_version(target) != version:
            raise RuntimeError("重算期间股本发生变更，请重试")
        pending.unlink(missing_ok=True)
    _invalidate_table_stats("enriched")


def sync_all(
    data_dir: Path, capset: CapabilitySet, *, repo: Any | None = None, provider_name: str | None = None,
) -> dict[str, int]:
    """同步所有财务表。返回 {table: rows}。"""
    provider_name = _selected_provider(provider_name)
    if not financial_available(capset, provider_name):
        logger.info("sync_all financials skipped: %s 不可用", _financial_capability_label())
        return {}

    with financial_task(data_dir):
        symbols = _get_symbols(data_dir)
        results: dict[str, int] = {}
        for table in FINANCIAL_TABLES:
            counts: dict[str, int] = {}
            results[table] = _sync_history_table(
                table, symbols, data_dir, capset, provider_name=provider_name, counts=counts,
            )
            pending = data_dir / "financials/shares/.recompute-pending"
            retry_shares = table == "shares" and pending.exists()
            if results[table] or retry_shares:
                _refresh_financials_views(repo, table, changed=any(counts.values()))
            if retry_shares:
                _finish_share_recompute(pending, lambda: _recompute_share_dependents(data_dir, repo))

    return results


# ================================================================
# DuckDB 视图
# ================================================================

def _invalidate_table_stats(table: str) -> None:
    from app.api.data import invalidate_data_cache

    invalidate_data_cache(table)
    invalidate_data_cache("storage")


def _refresh_financials_views(repo: Any | None, table: str, *, changed: bool) -> None:
    """文件已经发布，后续视图绑定或股本重算失败也不能继续沿用旧统计。"""
    if repo is None:
        return
    if changed:
        _invalidate_table_stats("financials")
    # 视图注册可能在上次写入后失败，数据相同的重试也要能恢复该表的查询。
    if not repo.refresh_financial_view(table):
        raise RuntimeError(f"财务表 {table} 已写入，刷新视图失败")


def financial_table_status(data_dir: Path) -> dict[str, dict]:
    """同步面板和数据画像共用统计口径。不存在的表为空，已有但不可读的表另行提示。"""
    tables = {}
    for table in FINANCIAL_TABLES:
        path = data_dir / "financials" / table / "part.parquet"
        try:
            df = pl.read_parquet(path, glob=False, columns=["symbol"])
            tables[table] = {"rows": df.height, "symbols": df["symbol"].drop_nulls().n_unique()}
        except FileNotFoundError:
            tables[table] = {"rows": 0, "symbols": 0}
        except (OSError, pl.exceptions.PolarsError) as exc:
            logger.warning("读取财务表 %s 统计失败: %s", table, type(exc).__name__)
            tables[table] = {"rows": 0, "symbols": 0, "read_error": "本地财务表读取失败，请检查数据文件"}
    return tables


def get_financial_df(data_dir: Path, table: str, *, symbol: str | None = None, strict: bool = False) -> pl.DataFrame:
    """读取本地财务 Parquet，可按标的下推过滤。缺表返回空，严格模式向调用方报告读取异常。"""
    path = data_dir / "financials" / table / "part.parquet"
    try:
        query = pl.scan_parquet(path, glob=False)
        if symbol:
            query = query.filter(pl.col("symbol") == symbol)
        df = query.collect()
        if strict and "symbol" not in df.columns:
            raise ValueError("财务表缺少标的列")
        return df
    except FileNotFoundError:
        return pl.DataFrame()
    except (OSError, ValueError, pl.exceptions.PolarsError) as exc:
        logger.warning("读取 financials/%s 失败: %s", table, type(exc).__name__)
        if strict:
            raise RuntimeError("本地财务表读取失败，请检查数据文件") from exc
        return pl.DataFrame()


# ================================================================
# 调度器
# ================================================================

class FinancialScheduler:
    """独立调度器: 每周同步 metrics, 财务表支持手动同步。"""

    def __init__(self) -> None:
        self._task: asyncio.Task | None = None
        self._running = False
        self._data_dir: Path | None = None
        self._capset: CapabilitySet | None = None
        self._lock = threading.Lock()
        self._sync_targets: tuple[str, ...] = ()
        self._last_attempt: dict[str, str] = {}
        self._sync_counts: dict[str, dict[str, int]] = {}
        self._sync_errors: dict[str, str] = {}
        self._sync_results: dict[str, str] = {}
        self._last_sync: dict[str, str] = {}  # {table: iso_timestamp}
        # 手动同步(run_now)是否正在进行。前端据此显示"同步中"并防重复点击。
        self._is_syncing = False
        self._sync_marker: Path | None = None
        self._repo: Any | None = None
        self._pending_views: set[str] = set()

    def start(
        self,
        data_dir: Path,
        capset: CapabilitySet,
        *,
        auto_schedule: bool = False,
        repo: Any | None = None,
    ) -> None:
        """初始化调度器，并按需启动周期同步后台任务。

        auto_schedule=False (默认): 仅初始化 (设置数据目录/能力 + 恢复 last_sync),
            供 /api/financials/sync/* 手动同步使用, 不启动自动调度。
        auto_schedule=True: 额外启动每周一次的 metrics 自动同步 (启动后 60s 首跑)。
        """
        # 先记录 data_dir/capset, 即使当前无 FINANCIAL 也保留引用:
        # 用户稍后在「设置」页升级到 Expert Key 时, update_capabilities() 会把新 capset
        # 推进来,trigger()/run_now() 才能用上 FINANCIAL。否则 _capset 永远是 None,
        # 即便 app.state.capabilities 已更新, 调度器仍报 "no FINANCIAL capability"。
        self._data_dir = data_dir
        self._capset = capset
        self._repo = repo
        if not financial_available(capset):
            logger.info("FinancialScheduler skipped: %s 不可用", _financial_capability_label())
            return
        # 从持久化恢复上次同步时间: 重启后前端仍能显示真实最后同步时间,而非"尚未同步"
        try:
            from app.services import preferences
            restored = dict(preferences.get_financial_sync_times())
            # 老用户迁移兜底: 若某表在 preferences 无记录但 parquet 已存在(升级前同步过),
            # 用 parquet 文件的修改时间作为同步时间并补写持久化。
            for table in FINANCIAL_TABLES:
                if table in restored or (
                    table == "shares" and (data_dir / "financials/shares/.recompute-pending").exists()
                ):
                    continue
                parquet = data_dir / "financials" / table / "part.parquet"
                if parquet.exists():
                    mtime = datetime.fromtimestamp(parquet.stat().st_mtime, tz=UTC).isoformat()
                    restored[table] = mtime
                    preferences.set_financial_sync_time(table, mtime)
                    logger.info("FinancialScheduler backfilled last_sync for %s from parquet mtime", table)
            self._last_sync = restored
            if self._last_sync:
                logger.info("FinancialScheduler restored last_sync: %s", list(self._last_sync.keys()))
        except Exception as e:  # noqa: BLE001
            logger.warning("restore financial_sync_times failed: %s", e)

        if not auto_schedule:
            # 仅初始化 (手动同步用), 不启动周期任务。
            logger.info("FinancialScheduler initialized (auto-schedule disabled; manual sync only)")
            return

        self._running = True
        self._task = asyncio.create_task(self._run_loop())
        logger.info("FinancialScheduler started (auto-schedule enabled)")

    def _record_sync(self, table: str) -> None:
        """记录一张表的同步完成时间: 更新内存 + 持久化到 preferences.json。

        持久化确保即使重启,前端 /status 仍返回真实的最后同步时间,
        不会错误地显示"尚未同步"。
        """
        ts = datetime.now(UTC).isoformat()
        with self._lock:
            self._last_sync[table] = ts
        try:
            from app.services import preferences
            preferences.set_financial_sync_time(table, ts)
        except Exception as e:  # noqa: BLE001
            logger.warning("persist financial_sync_time(%s) failed: %s", table, type(e).__name__)

    def _recompute_share_dependents(self) -> None:
        """Rebuild affected enriched rows so PIT shares take effect immediately."""
        if self._data_dir is None:
            return
        _recompute_share_dependents(self._data_dir, self._repo)

    def update_capabilities(self, capset: CapabilitySet) -> None:
        """刷新调度器持有的能力集。

        用户在「设置」页新增/清除 API Key 后, settings API 会重新探测能力并更新
        app.state.capabilities; 必须同步推给本调度器, 否则 trigger()/run_now() 仍读
        启动时的旧 capset, 即便 app.state 已含 FINANCIAL, 调度器仍报
        "no FINANCIAL capability" 而拒绝同步 (表现为前端「全部同步」按钮闪一下无动作)。
        """
        prev = self._capset
        self._capset = capset
        provider_name = _selected_provider()
        had = prev is not None and financial_available(prev, provider_name)
        now = financial_available(capset, provider_name)
        if had != now:
            logger.info(
                "FinancialScheduler capabilities updated: FINANCIAL %s -> %s", had, now
            )

    def stop(self) -> None:
        self._running = False
        if self._task:
            self._task.cancel()
            self._task = None
        logger.info("FinancialScheduler stopped")

    async def _run_loop(self) -> None:
        """每周执行一次 metrics 同步。"""
        try:
            while self._running:
                # 首次启动等 60s, 之后每 7 天执行一次
                await asyncio.sleep(60)
                if not self._running:
                    break

                # 每周: 只同步 metrics
                try:
                    await asyncio.to_thread(self.run_now, "metrics")
                except Exception as e:  # noqa: BLE001 - 单次同步错误不能中断后续调度
                    logger.warning("FinancialScheduler: metrics sync failed: %s", e)

                # 等待下一次 (7天)
                for _ in range(7 * 24 * 60):  # 每分钟检查一次 _running
                    if not self._running:
                        break
                    await asyncio.sleep(60)

        except asyncio.CancelledError:
            pass

    def _begin_sync(self, table: str | None) -> bool:
        targets = (table,) if table else FINANCIAL_TABLES
        with self._lock:
            if self._is_syncing:
                return False
            if self._data_dir is not None:
                self._sync_marker = _register_financial_task(self._data_dir)
            self._is_syncing = True
            self._sync_targets = targets
            for name in targets:
                self._sync_results[name] = "pending"
                self._sync_errors.pop(name, None)
                self._sync_counts.pop(name, None)
            return True

    def _end_sync(self) -> None:
        with self._lock:
            self._is_syncing = False
            self._sync_targets = ()
            marker, self._sync_marker = self._sync_marker, None
        if marker is not None:
            marker.unlink(missing_ok=True)

    def reset_after_clear(self) -> None:
        """清空成功后不再重试已删除的表，也不在面板展示旧任务结果。"""
        with self._lock:
            self._pending_views.clear()
            self._last_attempt.clear()
            self._sync_counts.clear()
            self._sync_results.clear()
            self._sync_errors.clear()

    def _run_body(self, table: str | None, provider_name: str | None = None) -> dict[str, int]:
        """依次同步选定的表，仅在数据变更且下游重算成功后更新 last_sync。"""
        functions = {
            "metrics": sync_metrics,
            "income": sync_income,
            "balance_sheet": sync_balance_sheet,
            "cash_flow": sync_cash_flow,
            "shares": sync_shares,
        }
        if table is not None and table not in functions:
            return {}
        result: dict[str, int] = {}
        provider_name = _selected_provider(provider_name)
        capset = self._capset
        for name in ([table] if table else FINANCIAL_TABLES):
            with self._lock:
                self._sync_results[name] = "running"
                self._last_attempt[name] = datetime.now(UTC).isoformat()
            counts: dict[str, int] = {}
            try:
                rows = functions[name](self._data_dir, capset, provider_name=provider_name, counts=counts)
                # 接口沿用非空响应返回存量行数的约定。变更与重算单独计数。
                changed = bool(rows) and (not counts or any(counts.values()))
                # 上次已落盘但绑定失败时，即使本次来源为空，也须先恢复视图再做股本重算。
                if changed or name in self._pending_views:
                    self._pending_views.add(name)
                    _refresh_financials_views(self._repo, name, changed=changed)
                    self._pending_views.remove(name)
                    changed = True
                if name == "shares":
                    pending = self._data_dir / "financials/shares/.recompute-pending"
                    if changed or pending.exists():
                        _finish_share_recompute(pending, self._recompute_share_dependents)
                        changed = True
                if changed:
                    self._record_sync(name)
                result[name] = rows
                with self._lock:
                    self._sync_counts[name] = counts or {"added": 0, "revised": 0}
                    self._sync_results[name] = "success" if changed else ("unchanged" if rows else "empty")
            except Exception as exc:
                with self._lock:
                    self._sync_results[name] = "failed"
                    self._sync_errors[name] = "同步失败，请检查数据源和服务日志"
                logger.warning("financial sync failed: %s (%s)", name, type(exc).__name__)
                if table:
                    raise
                result[name] = 0
        return result

    def run_now(self, table: str | None = None) -> dict[str, int]:
        """同步执行一次同步(阻塞调用线程)。

        ⚠ 全量同步需数分钟,务必在后台线程调用,不要直接在 HTTP 请求线程里阻塞,
        否则请求会长时间 pending 直至被浏览器/代理超时掐断(表现为"点击无反应")。
        HTTP 接口应调用 trigger() 立即返回,再让前端轮询 /status.syncing 看进度。

        用 _is_syncing 标志防并发:若已有同步在进行,本次直接跳过,
        避免重复请求拖慢服务端 / 触发上游限流。
        """
        provider_name = _selected_provider()
        if self._capset is None or not financial_available(self._capset, provider_name):
            return {}
        try:
            started = self._begin_sync(table)
        except FinancialTaskBusyError as exc:
            logger.info("financial sync skipped: %s", exc)
            return {"_skipped": 1}
        if not started:
            logger.info("financial sync skipped: already running")
            return {"_skipped": 1}
        try:
            return self._run_body(table, provider_name)
        finally:
            self._end_sync()

    def trigger(self, table: str | None = None) -> dict[str, str | bool]:
        """触发一次同步(非阻塞,立即返回)。

        在后台线程执行同步体,HTTP 请求无需等待。
        返回 {"started": True/False}:
          - False = 能力不足或已有同步在进行(被防并发跳过)
          - True  = 已在后台开始,前端应轮询 /status.syncing 观察进度

        ⚠ _is_syncing 在此处置 True(持锁),确保 trigger 返回时前端轮询
        /status 已能看到 syncing=True,无竞态窗口;同时防止快速重复点击
        启动多个后台线程。后台线程复用 _run_body 执行真正的同步逻辑。
        """
        provider_name = _selected_provider()
        if self._capset is None or not financial_available(self._capset, provider_name):
            return {"started": False, "reason": "no FINANCIAL capability"}
        try:
            started = self._begin_sync(table)
        except FinancialTaskBusyError as exc:
            return {"started": False, "reason": str(exc)}
        if not started:
            return {"started": False, "reason": "already running"}

        def _bg() -> None:
            try:
                self._run_body(table, provider_name)
            except Exception as e:
                logger.exception("background financial sync failed: %s", e)
            finally:
                self._end_sync()

        try:
            threading.Thread(target=_bg, name="financial-sync", daemon=True).start()
        except Exception:
            with self._lock:
                for name in self._sync_targets:
                    self._sync_results[name] = "failed"
                    self._sync_errors[name] = "同步线程启动失败，请稍后重试"
            self._end_sync()
            raise
        logger.info("financial sync triggered in background: table=%s", table or "all")
        return {"started": True}

    def status(self) -> dict:
        """一次获取同一轮的任务范围、进度及更新时间。"""
        with self._lock:
            return {
                "syncing": self._is_syncing,
                "sync_targets": list(self._sync_targets),
                "sync_results": dict(self._sync_results),
                "sync_errors": dict(self._sync_errors),
                "sync_counts": {k: dict(v) for k, v in self._sync_counts.items()},
                "last_attempt": dict(self._last_attempt),
                "last_sync": dict(self._last_sync),
            }

    @property
    def is_syncing(self) -> bool:
        """手动同步是否正在进行(供 /status 返回,前端据此显示"同步中")。"""
        with self._lock:
            return self._is_syncing

    @property
    def sync_results(self) -> dict[str, str]:
        return dict(self._sync_results)

    @property
    def sync_errors(self) -> dict[str, str]:
        return dict(self._sync_errors)

    @property
    def last_sync(self) -> dict[str, str]:
        return dict(self._last_sync)


# 全局单例
financial_scheduler = FinancialScheduler()
