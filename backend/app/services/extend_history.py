"""向前扩展历史数据 — 完全独立于 daily_pipeline 的盘后管道。

用户从日 K 卡片手动触发,指定往前补的时长 (x 天/月/年)。
流程:
  1. 获取当前最早日期
  2. 向前拉日 K batch (start = 最早日期 - offset, end = 最早日期)
  3. 拉取有日 K 的标的从首日到今天的除权因子
  4. 全量重算 enriched
  5. 刷新视图 + 缓存

⚠️ 本模块不导入 daily_pipeline 的任何函数,只复用基础设施:
  - kline_sync.sync_and_persist_daily_batch / sync_adj_factor
  - indicators.pipeline.run_pipeline
  - pipeline_jobs.JobStore
  - tickflow.repository.KlineRepository
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import date, datetime, timedelta

from app.data_providers.capability_set import Cap, CapabilitySet
from app.market_time import cn_today
from app.parquet import parquet_glob
from app.repository import KlineRepository, enriched_partition_dates
from app.services import kline_sync

logger = logging.getLogger(__name__)


def _noop(stage: str, pct: int, msg: str, **kwargs) -> None:
    pass


def _invalidate(table: str | None = None) -> None:
    from app.api.data import invalidate_data_cache
    invalidate_data_cache(table)


def _resolve_universe(capset: CapabilitySet, repo=None) -> list[str]:
    """解析标的池 — 与 daily_pipeline 同口径: instruments 维表 + 自选 (单一来源)。

    不再拉 CN_Equity_A 池 (含 SW1 聚合兜底); 维表由盘后管道同步维护。
    repo 传入时排除独立存储的指数和 ETF。
    """
    from pathlib import Path

    from app.config import settings
    from app.tickflow.pools import get_pool

    data_root = repo.store.data_dir if repo is not None else Path(settings.data_dir)
    return kline_sync.resolve_stock_universe(data_root, get_pool("watchlist"), repo=repo)


def _refresh_single_view(repo: KlineRepository, name: str) -> None:
    """刷新单个 DuckDB 视图。"""
    d = repo.store.data_dir
    paths = {
        "kline_daily": parquet_glob(d / "kline_daily"),
        "kline_enriched": parquet_glob(d / "kline_daily_enriched"),
        "kline_minute": parquet_glob(d / "kline_minute"),
        "adj_factor": parquet_glob(d / "adj_factor"),
        "instruments": parquet_glob(d / "instruments"),
    }
    path = paths.get(name)
    if not path:
        return
    repo.refresh_view(name, path)


def compute_offset(value: int, unit: str) -> timedelta:
    """将用户输入的 value + unit 转成 timedelta。"""
    if unit == "day":
        return timedelta(days=value)
    elif unit == "month":
        return timedelta(days=value * 30)
    elif unit == "year":
        return timedelta(days=value * 365)
    else:
        raise ValueError(f"不支持的单位: {unit}")


def run_extend_history(
    repo: KlineRepository,
    capset: CapabilitySet,
    value: int,
    unit: str,
    on_progress: Callable | None = None,
) -> dict:
    """向前扩展历史数据的主函数。

    完全独立于 daily_pipeline.run_now(),不调用其任何逻辑。
    返回结果 dict 供 job_store 记录。
    """
    emit = on_progress or _noop

    # 0. 计算时间偏移
    offset = compute_offset(value, unit)
    today = cn_today()

    # 1. 获取当前最早日期
    emit("extend_history", 2, "检查当前数据范围…")
    earliest = repo.earliest_daily_date()

    if not earliest:
        return {"error": "本地无日K数据,请先执行一次完整同步"}

    new_start = earliest - offset
    # 不能超过今天
    if new_start >= earliest:
        return {"error": "扩展范围无效,请增大时间跨度"}

    # 2. 解析标的池
    emit("extend_history", 5, "解析标的池…")
    universe = _resolve_universe(capset, repo)
    if not universe:
        return {"error": "标的池为空"}
    emit("extend_history", 8, f"标的池: {len(universe)} 只")

    start_str = new_start.strftime("%Y-%m-%d")
    end_str = earliest.strftime("%Y-%m-%d")

    # 3. 拉日 K
    emit("extend_history", 10, f"获取日K [{start_str} ~ {end_str}]…")
    logger.info("extend_history: daily K [%s ~ %s], %d symbols", start_str, end_str, len(universe))

    def progress(label: str, base: int, width: int):
        def report(cur: int, total: int) -> None:
            # 即使本批次为空也要回调，保留取消检查点。
            fraction = cur / total if total > 0 else 1
            emit("extend_history", base + int(width * fraction), f"{label}批次 {cur}/{total}",
                 stage_pct=int(100 * fraction), skip_log=True)
        return report

    failed: list[str] = []
    empty: list[str] = []
    written_daily = kline_sync.sync_and_persist_daily_batch(
        universe, repo, capset,
        start_date=datetime.combine(new_start, datetime.min.time()),
        end_date=datetime.combine(earliest, datetime.min.time()),
        on_chunk_done=progress("日K ", 10, 35), failed_out=failed, zero_row_out=empty,
    )
    missing = set(failed) | set(empty)
    covered = [s for s in universe if s not in missing] if written_daily else []
    result = {
        "asset_type": "stock", "requested_start": start_str, "earliest_before": end_str,
        "earliest_after": end_str, "history_unchanged": True, "daily_rows": written_daily,
        "universe_size": len(universe), "symbols_covered": len(covered),
        "symbols_missing": len(universe) - len(covered), "symbols_failed": len(failed),
    }
    if failed:
        result["error"] = f"日K扩展有 {len(failed)} 只标的拉取失败: {', '.join(failed[:10])}"
    if not written_daily:
        result.setdefault("error", f"{start_str} 至 {end_str} 未返回日K，历史起点未变")
        return result
    logger.info("extend_history: daily K done, %d rows", written_daily)
    _refresh_single_view(repo, "kline_daily")
    _invalidate("daily")
    stored_start = repo.earliest_daily_date()
    if not stored_start:
        raise RuntimeError("历史扩展写入后无法确认日K起点，请检查本地数据")
    result.update(earliest_after=stored_start.isoformat(), history_unchanged=stored_start >= earliest)
    emit("extend_history", 45, f"日K 写入 {written_daily} 行，覆盖 {len(covered)}/{len(universe)} 只")

    # 4. 拉除权因子 (新范围)
    written_adj = 0
    adj_start = datetime.combine(stored_start, datetime.min.time())
    adj_end = datetime.combine(today, datetime.min.time())
    adj_start_str = stored_start.isoformat()
    adj_end_str = today.strftime("%Y-%m-%d")

    from app.services import preferences as _prefs
    adj_provider = _prefs.get_adj_factor_provider()
    can_sync_adj = capset.has(Cap.ADJ_FACTOR) or adj_provider != "tickflow"
    if can_sync_adj:
        emit("extend_history", 48, f"获取除权因子 [{adj_start_str} ~ {adj_end_str}]…")
        logger.info("extend_history: adj_factor [%s ~ %s]", adj_start_str, adj_end_str)

        written_adj, _affected = kline_sync.sync_adj_factor(
            covered, repo, capset,
            start_time=adj_start, end_time=adj_end,
            on_chunk_done=progress("除权因子", 48, 10),
        )
        logger.info("extend_history: adj_factor done, %d rows", written_adj)
        _refresh_single_view(repo, "adj_factor")
        _invalidate("adj_factor")
        emit("extend_history", 60, f"除权因子完成,{written_adj} 行")
    else:
        emit("extend_history", 60, "除权因子跳过(无权限)")
        logger.info("extend_history: adj_factor skipped, no ADJ_FACTOR capability")

    # 5. 全量重算 enriched
    emit("extend_history", 65, "全量计算 enriched…")
    logger.info("extend_history: full enriched rebuild start")

    from app.indicators.pipeline import run_pipeline
    written_enriched = run_pipeline(data_dir=repo.store.data_dir, on_batch_done=progress("指标", 65, 26))

    enriched_days = len(enriched_partition_dates(repo.store.data_dir, "stock"))
    logger.info("extend_history: enriched done, %d rows over %d days", written_enriched, enriched_days)
    _refresh_single_view(repo, "kline_enriched")
    _invalidate(None)

    # File-backed rebuilds do not update KlineRepository's in-memory history cache.
    repo.clear_cache()
    repo.refresh_cache()
    emit("extend_history", 95, f"已刷新视图和缓存，增强数据覆盖 {enriched_days} 天")

    # 部分成功时先完成已入库标的的增强计算与缓存刷新，再向任务层报告失败。
    result.update(
        daily_days=sum(1 for _ in (repo.store.data_dir / "kline_daily").glob("date=*/part.parquet")),
        adj_factor_rows=written_adj, enriched_days=enriched_days,
    )
    summary = f"请求自 {start_str} 起，本地日K自 {stored_start} 起"
    if failed:
        result["error"] = f"{result['error']}。{summary}"
    emit("extend_history", 100, result.get("error", summary))
    return result


ETF_HISTORY_START = date(1990, 1, 1)


def run_etf_history(
    repo: KlineRepository, capset: CapabilitySet, *, start: date | None = None,
    offset: timedelta | None = None, on_progress: Callable | None = None,
) -> dict:
    """只同步 ETF。时长从已发布的最早日向前补，指定起点则更新到今天。"""
    import polars as pl

    from app.indicators.pipeline import recompute_daily_symbols
    from app.market_time import CN_TZ, cn_now
    from app.services import data_integrity, etf_adjustment, index_sync, preferences
    from app.services.screener import ScreenerService

    emit = on_progress or _noop
    root = repo.store.data_dir
    now = cn_now()
    today = now.date()
    dates = enriched_partition_dates(root, "etf")
    earliest = dates[0] if dates else None
    end = today
    if offset is not None:
        start = max(ETF_HISTORY_START, (earliest or today) - offset)
        if earliest:
            end = earliest - timedelta(days=1)
    if start is None or not ETF_HISTORY_START <= start <= end:
        raise ValueError("ETF 历史日期范围无效")
    emit("sync_etf", 2, "检查 ETF 标的和本地历史")
    symbols = sorted(repo.get_etf_symbol_set())
    if not symbols:
        index_sync.sync_etf_instruments(repo)
        _invalidate("etf_instruments")
        symbols = sorted(repo.get_etf_symbol_set())
    if not symbols:
        raise ValueError("ETF 标的列表为空，请检查标的信息来源")
    source = preferences.data_source_stamp()
    since = datetime.combine(start, datetime.min.time(), CN_TZ)
    through = datetime.combine(end, datetime.max.time(), CN_TZ)
    seen: set[str] = set()
    affected: list[str] = []
    can_adjust = capset.has(Cap.ADJ_FACTOR) or preferences.get_adj_factor_provider() != "tickflow"

    def progress(label, base, width):
        def report(cur, total):
            pct = int(100 * cur / total) if total else 0
            emit("sync_etf", base + width * pct // 100, f"{label} {cur}/{total}",
                 stage_pct=pct, skip_log=cur < total)
        return report

    def fetch():
        emit("sync_etf", 4, f"获取 {len(symbols)} 只 ETF 日K，{start} 至 {end}")
        for frame in kline_sync.iter_daily_frames(
            symbols, capset, asset_type="etf", start_time=since, end_time=through,
            on_chunk_done=progress("获取 ETF 日K", 4, 40), history=True,
        ):
            frame = kline_sync._normalize_daily(frame)
            if frame.is_empty():
                continue
            if not data_integrity.invalid_daily_rows(frame).is_empty():
                raise ValueError("ETF 日K校验失败，请检查数据源")
            if not frame["symbol"].is_in(symbols).all():
                raise ValueError("数据源返回了未请求的 ETF 标的")
            frame = frame.filter(pl.col("date").is_between(start, end))
            if not frame.is_empty():
                seen.update(frame["symbol"].unique().to_list())
                yield frame

    def prepare_factors():
        if source != preferences.data_source_stamp():
            raise ValueError("同步期间数据源配置发生变化，请重新获取 ETF 历史")
        if can_adjust:
            emit("sync_etf", 45, "同步 ETF 除权因子至今天")
            _, changed = index_sync.sync_etf_adj_factor(
                symbols, repo, capset, start_time=since, end_time=now,
                on_chunk_done=progress("同步 ETF 除权因子", 45, 14),
            )
            affected.extend(changed)
        else:
            emit("sync_etf", 59, "无可用除权因子源，仅使用本地已有因子，历史复权可能不完整")
        if source != preferences.data_source_stamp():
            raise ValueError("同步期间数据源配置发生变化，请重新获取 ETF 历史")

    try:
        written = kline_sync._persist_daily_chunks(
            fetch(), repo, asset_type="etf", before_publish=prepare_factors,
            on_month_done=progress("写入 ETF 日K", 60, 14),
        )
        if not written:
            raise ValueError("指定区间没有返回 ETF 日K，请检查数据源的 ETF 支持及历史范围")
        # 早期事件会改变现有价格。重算整段，覆盖上次中断后已入库但尚未发布的因子。
        emit("sync_etf", 75, "重算 ETF 复权日K和指标")
        etf_adjustment.supplement_local(repo, symbols, today)
        recompute_daily_symbols(
            repo, "etf", start=ETF_HISTORY_START, symbols=symbols, preserve_missing=True,
            on_batch_done=progress("重算 ETF", 75, 24),
        )
    finally:
        repo.invalidate_enriched_asset("etf")
        ScreenerService.clear_history_cache(asset_type="etf")
        repo.refresh_index_views(etf_only=True)
        for key in ("etf_daily", "etf_enriched", "storage"):
            _invalidate(key)

    dates = enriched_partition_dates(root, "etf")
    if not dates:
        raise ValueError("未生成可用的 ETF 历史，请检查日K数据")
    unchanged = bool(earliest and start < earliest and dates[0] >= earliest)
    if unchanged:
        emit("sync_etf", 99, "数据源未返回更早的 ETF 日K，历史起点未变")
    emit("sync_etf", 100, f"本地 ETF 历史自 {dates[0]} 起，共 {len(dates)} 个交易日，本次返回 {len(seen)}/{len(symbols)} 只")
    return {
        "asset_type": "etf", "earliest_before": earliest.isoformat() if earliest else None,
        "earliest_after": dates[0].isoformat(), "daily_days": len(dates), "daily_rows": written,
        "requested_start": start.isoformat(), "history_unchanged": unchanged,
        "symbols_missing": len(symbols) - len(seen),
        "universe_size": len(symbols), "symbols_covered": len(seen), "etf_adj_factor_symbols": len(affected),
        "skipped_stages": [] if can_adjust else ["sync_adj"],
    }
