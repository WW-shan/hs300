"""HS300 v9 PIT 另类因子与核心研究包平台扩展。

挂载点：
- ``setup(registrar)``：注册 ``ExtCollector`` ``hs300_alt.daily_v9``，供扩展数据调度器
  (每日 15:45) 与前端「立即拉取」按钮统一触发增量更新；
- ``startup(context)``：在非 pytest 隔离环境下自动确保 ``alt_hs300`` 扩展表配置、
  HS300 核心研究自定义/复合因子、正式优选策略、策略池分组与研究候选方案幂等就绪。
"""
from __future__ import annotations

import logging
import os
from collections.abc import Mapping
from typing import Any, ClassVar

import polars as pl

from app.custom.hs300_alt.builder import (
    COLLECTOR_ID,
    DEFAULT_LOOKBACK_BARS,
    _alt_timeseries_dir,
    _resolve_enriched_dates,
    alt_fields,
    ensure_hs300_alt_config,
    sync_hs300_alt_incremental,
)
from app.custom.hs300_alt.seeds import seed_hs300_research_pack
from app.extensions import (
    BACKEND_EXTENSION_API_VERSION,
    BackendExtensionRegistrar,
    ExtCollector,
    ExtCollectorContext,
    ExtCollectorResult,
    ExtensionContext,
)

logger = logging.getLogger(__name__)

EXTENSION_ID = "hs300_alt"
EXTENSION_API_VERSION = BACKEND_EXTENSION_API_VERSION


def _default_field_dicts() -> tuple[dict[str, str], ...]:
    try:
        return tuple(
            {"name": f.name, "dtype": f.dtype, "label": f.label}
            for f in alt_fields()
        )
    except Exception:  # noqa: BLE001
        return ()


class HS300AltCollector(ExtCollector):
    """HS300 v9 PIT 另类因子每日增量采集与计算器。"""

    label = "HS300 v9 PIT 另类因子增量构建"
    description = (
        "基于本地日K复权面板、PIT财报、历史除权流通股本与公开龙虎榜/两融缓存，"
        "按交易日增量构建 109 项 HS300 v9 PIT 另类与风险质量因子"
    )
    default_mode = "timeseries"
    default_fields = _default_field_dicts()
    params_schema: ClassVar[Mapping[str, Any]] = {
        "lookback_bars": {
            "type": "int",
            "label": "滚动窗口回看交易日数",
            "default": DEFAULT_LOOKBACK_BARS,
            "min": 70,
            "max": 400,
        },
        "refresh_online": {
            "type": "bool",
            "label": "增量刷新公开龙虎榜/两融缓存",
            "default": True,
        },
    }

    def collect(self, context: ExtCollectorContext) -> ExtCollectorResult:
        if context.is_test:
            day = context.target_date.isoformat()
            path = _alt_timeseries_dir(context.data_dir) / f"date={day}" / "part.parquet"
            if not path.is_file():
                return ExtCollectorResult(skipped_reason=f"{day} 暂无已生成的另类因子分区，预览不会触发同步")
            frame = pl.read_parquet(path, glob=False)
            # 原始研究分区可能含 NaN 或无穷值，JSON 预览以空值表示。
            frame = frame.with_columns(
                pl.when(pl.col(name).is_finite()).then(pl.col(name)).otherwise(None).alias(name)
                for name, dtype in frame.schema.items() if dtype.is_float()
            )
            return ExtCollectorResult(
                rows=tuple(frame.to_dicts()),
                message=f"预览 {day} 已有另类因子分区，共 {frame.height} 行",
            )

        params = context.params or {}
        try:
            lookback_bars = max(70, int(params.get("lookback_bars", DEFAULT_LOOKBACK_BARS)))
        except (TypeError, ValueError):
            lookback_bars = DEFAULT_LOOKBACK_BARS
        refresh_online = bool(params.get("refresh_online", True))

        enriched_dates = _resolve_enriched_dates(context.data_dir)
        if not enriched_dates:
            return ExtCollectorResult(
                rows=(),
                skipped_reason="本地缺少 kline_daily_enriched 分区，请先同步日K数据",
            )

        if context.target_date not in enriched_dates:
            # 若在休市日或当日收盘同步前触发，仍自动补齐历史已收盘但尚未构建的缺失交易日，
            # 同时跳过非交易日分区写入，防止污染时序表。
            summary = sync_hs300_alt_incremental(
                context.data_dir,
                target_date=context.target_date,
                force_target_date=False,
                refresh_online=refresh_online,
                lookback_bars=lookback_bars,
            )
            caught_up = int(summary.get("written_days") or 0)
            extra = f"；已顺带补齐历史缺失 {caught_up} 个交易日" if caught_up > 0 else ""
            return ExtCollectorResult(
                rows=(),
                skipped_reason=(
                    f"{context.target_date.isoformat()} 非已落盘交易日"
                    f"（本地最新日K为 {enriched_dates[-1].isoformat()}），跳过当日写入{extra}"
                ),
                partial_errors=tuple(summary.get("partial_errors") or ()),
            )

        summary = sync_hs300_alt_incremental(
            context.data_dir,
            target_date=context.target_date,
            force_target_date=True,
            refresh_online=refresh_online,
            lookback_bars=lookback_bars,
        )
        part_path = (
            _alt_timeseries_dir(context.data_dir) / f"date={context.target_date.isoformat()}" / "part.parquet"
        )
        if not part_path.is_file():
            return ExtCollectorResult(
                rows=(),
                skipped_reason=summary.get("skipped_reason") or "目标日期未生成有效另类因子行",
                partial_errors=tuple(summary.get("partial_errors") or ()),
            )

        df = pl.read_parquet(part_path)
        rows = tuple(df.to_dicts())
        extra_count = len(summary.get("research_extra_symbols") or ())
        coverage = f"（含额外研究样本 {extra_count} 只）" if extra_count else ""
        msg = (
            f"已同步 HS300 v9 PIT 另类因子 {len(rows)} 只{coverage} @ {context.target_date.isoformat()}"
            f" (累计补齐 {summary.get('written_days', 0)} 个交易日)"
        )
        return ExtCollectorResult(
            rows=rows,
            message=msg,
            allow_empty=True,
            partial_errors=tuple(summary.get("partial_errors") or ()),
            replace_partition=True,
        )


def setup(registrar: BackendExtensionRegistrar) -> None:
    registrar.register_ext_collector(COLLECTOR_ID, HS300AltCollector())


def startup(context: ExtensionContext) -> None:
    if os.environ.get("PYTEST_CURRENT_TEST") and os.environ.get("HS300_FORCE_STARTUP_SEED") != "1":
        return
    ensure_hs300_alt_config(context.data_dir)
    strategy_engine = None
    try:
        from app.main import app as fastapi_app

        strategy_engine = getattr(fastapi_app.state, "strategy_engine", None)
    except Exception:  # noqa: BLE001
        strategy_engine = None
    seed_hs300_research_pack(context.data_dir, strategy_engine=strategy_engine)
