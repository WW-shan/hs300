"""因子回测服务 — IC/IR 分析 + 分层回测 + 多空组合。

纯 Polars 向量化实现，无 pandas 依赖。
"""
from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path
from typing import Any, Literal

import numpy as np
import polars as pl

from app.backtest import stats_v2
from app.backtest.engine import BacktestEngine, history_load_start
from app.backtest.fundamentals import (
    FUNDAMENTAL_FACTOR_NAMES,
    attach_fundamental_factors,
    load_fundamental_snapshot,
)
from app.factors.registry import (
    RAW_CLOSE_FACTORS,
    factor_calculation_order,
    factor_warmup_bars,
    get_factor,
)
from app.factors.registry import factor_columns_view as _factor_columns_view
from app.strategy.scoring import (
    VIRTUAL_SCORING_DEPENDENCIES as DERIVED_FACTOR_DEPENDENCIES,
)
from app.strategy.scoring import (
    materialize_scoring_columns,
)

logger = logging.getLogger(__name__)

# 可研究因子目录。保留历史 ID 兼容已有候选方案; 价格尺度相关指标优先提供归一化版本。
# P1 起目录元数据单一权威来源为 app/factors/registry.py, 本常量为兼容别名 (顺序与键不变)。
FACTOR_COLUMNS: list[dict] = _factor_columns_view()

FACTOR_WARMUP_DAYS = 120
FACTOR_METHODOLOGY_VERSION = "factor_v2"
_DAILY_FORWARD_HORIZONS = (1, 3, 5)
_LOW_MEMORY_DATE_CHUNK_DAYS = 90
_LOW_MEMORY_DATE_CHUNK_MIN_ROWS = 200_000
_LOW_MEMORY_SYMBOL_CHUNK_SIZE = 400


@dataclass
class FactorConfig:
    factor_name: str
    symbols: list[str] | None
    start: date
    end: date
    n_groups: int = 5
    rebalance: Literal["daily", "weekly", "monthly"] = "monthly"
    weight: Literal["equal", "factor_weight"] = "equal"
    fees_pct: float = 0.0002
    slippage_bps: float = 5.0
    asset_type: str = "stock"
    commission_pct: float | None = None
    stamp_tax_pct: float | None = None
    hs300: bool = False

    def __post_init__(self) -> None:
        if self.asset_type == "etf":
            self.stamp_tax_pct = 0.0


@dataclass
class GroupStats:
    group: int
    label: str
    total_return: float
    annual_return: float
    max_drawdown: float
    sharpe: float
    win_rate: float


@dataclass
class FactorResult:
    run_id: str
    config: dict
    # IC 分析
    ic_mean: float | None = None
    ic_std: float | None = None
    ir: float | None = None
    ic_win_rate: float | None = None
    ic_series: list[dict] = field(default_factory=list)
    # 分层
    group_stats: list[dict] = field(default_factory=list)
    group_nav: list[dict] = field(default_factory=list)
    # 多空
    long_short_stats: dict = field(default_factory=dict)
    long_short_nav: list[dict] = field(default_factory=list)
    # 元信息
    elapsed_ms: float = 0.0
    n_symbols: int = 0
    n_dates: int = 0
    error: str | None = None
    # factor_v2 兼容扩展字段必须追加在旧字段之后, 保留位置参数语义。
    methodology_version: str = FACTOR_METHODOLOGY_VERSION
    coverage: float | None = None
    turnover: float | None = None
    long_short_sharpe: float | None = None
    yearly_ic: list[dict] = field(default_factory=list)
    ic_decay: list[dict] = field(default_factory=list)
    regime_stats: list[dict] = field(default_factory=list)


@dataclass
class FactorBatchConfig:
    factor_names: list[str]
    symbols: list[str] | None
    start: date
    end: date
    n_groups: int = 5
    rebalance: Literal["daily", "weekly", "monthly"] = "monthly"
    weight: Literal["equal", "factor_weight"] = "equal"
    fees_pct: float = 0.0002
    slippage_bps: float = 5.0
    asset_type: str = "stock"
    commission_pct: float | None = None
    stamp_tax_pct: float | None = None
    hs300: bool = False

    def __post_init__(self) -> None:
        if self.asset_type == "etf":
            self.stamp_tax_pct = 0.0


@dataclass
class FactorBatchItem:
    factor_name: str
    label: str
    group: str
    ic_mean: float | None = None
    ir: float | None = None
    ic_win_rate: float | None = None
    long_short_return: float | None = None
    long_short_max_drawdown: float | None = None
    n_symbols: int = 0
    n_dates: int = 0
    elapsed_ms: float = 0.0
    error: str | None = None
    methodology_version: str = FACTOR_METHODOLOGY_VERSION
    coverage: float | None = None
    turnover: float | None = None
    long_short_sharpe: float | None = None
    yearly_ic: list[dict] = field(default_factory=list)
    ic_decay: list[dict] = field(default_factory=list)
    regime_stats: list[dict] = field(default_factory=list)
    # metrics_v2 (P3): NW HAC t 值 (滞后=1, 日频 1 日前瞻) 与 BH-FDR q 值; 样本不足为 None
    t_naive: float | None = None
    t_newey_west: float | None = None
    nw_lag: int | None = None
    p_value: float | None = None
    q_value: float | None = None


@dataclass
class FactorBatchResult:
    run_id: str
    config: dict
    results: list[FactorBatchItem] = field(default_factory=list)
    elapsed_ms: float = 0.0
    n_symbols: int = 0
    n_dates: int = 0
    error: str | None = None


def _factor_membership(config: FactorConfig | FactorBatchConfig) -> pl.DataFrame | None:
    """Resolve once outside market-data retries. Never store a snapshot on the service."""
    if not config.hs300:
        return None
    from app.backtest.strategy import _hs300_membership_frame

    return _hs300_membership_frame(config.start, config.end)


def _unresolved_factor_order(factor_cols, existing_columns) -> list[str]:
    """Post-order dependency list pruning subtrees already present in ``existing_columns``."""
    present = set(existing_columns)
    visited: set[str] = set()
    ordered: list[str] = []

    def _visit(fid: str) -> None:
        if fid in visited or fid in present:
            return
        visited.add(fid)
        spec = get_factor(fid)
        if spec is not None and spec.inputs:
            for dep in sorted(spec.inputs):
                _visit(str(dep))
        elif fid in DERIVED_FACTOR_DEPENDENCIES:
            for dep in sorted(DERIVED_FACTOR_DEPENDENCIES[fid]):
                _visit(str(dep))
        ordered.append(fid)

    for raw in factor_cols:
        _visit(str(raw))
    return ordered


def _fundamental_dependency_closure(factor_names) -> set[str]:
    """请求因子 (含 custom/composite 依赖闭包) 中属于 PIT 财务因子的集合。

    R22 回归: 财务列注入只认顶层因子名, 使引用 roe_latest/pb_latest 的
    自定义合成因子在因子回测里报 "因子列不存在于 enriched 数据中"。
    """
    from app.factors.registry import get_factor

    found: set[str] = set()
    seen: set[str] = set()
    stack = [str(name) for name in factor_names]
    while stack:
        name = stack.pop()
        if name in seen:
            continue
        seen.add(name)
        if name in FUNDAMENTAL_FACTOR_NAMES:
            found.add(name)
            continue
        spec = get_factor(name)
        if spec is not None:
            stack.extend(spec.dependencies or ())
    return found


class FactorBacktestService:
    def __init__(self, engine: BacktestEngine) -> None:
        self.engine = engine

    # 盘中实时刷新 (默认 ~6s 一轮) 每轮换新 generation, 快照式读取撞上发布属常态
    # (issue #517): 有界重读新世代整体重跑, 而不是 attempts=1 直接失败。
    _SNAPSHOT_MAX_ATTEMPTS = 3
    _SNAPSHOT_RETRY_SLEEP_S = 1.0

    def _with_snapshot_retry(self, body):
        from app.enriched_generation import EnrichedGenerationUnavailableError

        for attempt in range(self._SNAPSHOT_MAX_ATTEMPTS):
            if attempt:
                time.sleep(self._SNAPSHOT_RETRY_SLEEP_S)
            try:
                return body()
            except EnrichedGenerationUnavailableError:
                if attempt + 1 >= self._SNAPSHOT_MAX_ATTEMPTS:
                    raise

    def _release_low_memory_transient_caches(self, *, post_run: bool = False) -> None:
        import contextlib

        from app.services.memory_budget import is_low_memory_budget, trim_native_heap

        if is_low_memory_budget():
            from app.factors import ext_factors
            from app.factors.materialize_cache import clear_memory_cache

            ext_factors._frame_cache.clear()
            clear_memory_cache()
            if post_run and hasattr(self.engine, "clear_panel_cache"):
                self.engine.clear_panel_cache()
            if not post_run:
                repo = getattr(self.engine, "repo", None)
                if repo is not None and hasattr(repo, "_drop_history_slices"):
                    repo._drop_history_slices()
                with contextlib.suppress(Exception):
                    from app.services.screener import ScreenerService

                    ScreenerService.clear_history_cache()
        trim_native_heap()

    def run(
        self,
        config: FactorConfig,
        *,
        regime_by_date: Mapping[object, Any] | None = None,
    ) -> FactorResult:
        from app.services.heavy_job_limiter import shared_heavy_job_limiter

        with shared_heavy_job_limiter.slot("exclusive"):
            self._release_low_memory_transient_caches(post_run=False)
            try:
                t0 = time.perf_counter()
                try:
                    membership = _factor_membership(config)
                except ValueError as exc:
                    return self._error_result(config, uuid.uuid4().hex[:10], t0, str(exc))
                return self._with_snapshot_retry(
                    lambda: self._run(
                        config, hs300_membership=membership, regime_by_date=regime_by_date
                    )
                )
            finally:
                self._release_low_memory_transient_caches(post_run=True)

    def _run(
        self,
        config: FactorConfig,
        *,
        hs300_membership: pl.DataFrame | None,
        regime_by_date: Mapping[object, Any] | None = None,
    ) -> FactorResult:
        from app.services.memory_budget import is_low_memory_budget

        t0 = time.perf_counter()
        run_id = uuid.uuid4().hex[:10]
        if hs300_membership is not None and config.symbols is None:
            config = replace(config, symbols=hs300_membership.get_column("symbol").to_list())
        generation = self._data_generation(config.asset_type)
        if is_low_memory_budget():
            return self._run_low_memory(
                config,
                run_id=run_id,
                t0=t0,
                generation=generation,
                hs300_membership=hs300_membership,
                regime_by_date=regime_by_date,
            )
        panel = self._load_factor_panel(
            config,
            [config.factor_name],
            expected_generation=generation,
        )
        if panel.is_empty():
            return self._error_result(config, run_id, t0, "无数据, 请检查日期范围或先运行盘后管道")

        if _fundamental_dependency_closure([config.factor_name]) and self._fundamentals_missing():
            return self._error_result(
                config, run_id, t0,
                "本地没有财务数据: 请先在数据页同步财务数据后再使用财务因子",
            )

        trading_dates = self._global_trading_dates(config)
        self._assert_data_generation(config.asset_type, generation)
        panel = self._attach_shared_next_return(
            panel,
            config,
            trading_dates=trading_dates,
        )
        if config.hs300:
            try:
                panel = self._apply_hs300_membership(
                    panel, config, membership=hs300_membership
                )
            except ValueError as exc:
                return self._error_result(config, run_id, t0, str(exc))
        evaluate_kwargs = (
            {"regime_by_date": regime_by_date}
            if regime_by_date is not None
            else {}
        )
        return self._evaluate_panel(
            panel,
            config,
            run_id,
            t0,
            market_trading_dates=trading_dates,
            **evaluate_kwargs,
        )

    def run_batch(
        self,
        config: FactorBatchConfig,
        *,
        regime_by_date: Mapping[object, Any] | None = None,
    ) -> FactorBatchResult:
        from app.services.heavy_job_limiter import shared_heavy_job_limiter

        with shared_heavy_job_limiter.slot("exclusive"):
            self._release_low_memory_transient_caches(post_run=False)
            try:
                t0 = time.perf_counter()
                try:
                    membership = _factor_membership(config) if config.factor_names else None
                except ValueError as exc:
                    return FactorBatchResult(
                        run_id=uuid.uuid4().hex[:10],
                        config=self._batch_config_to_dict(config, list(dict.fromkeys(config.factor_names))),
                        error=str(exc),
                        elapsed_ms=round((time.perf_counter() - t0) * 1000, 1),
                    )
                return self._with_snapshot_retry(
                    lambda: self._run_batch(
                        config, hs300_membership=membership, regime_by_date=regime_by_date
                    )
                )
            finally:
                self._release_low_memory_transient_caches(post_run=True)

    def _run_batch(
        self,
        config: FactorBatchConfig,
        *,
        hs300_membership: pl.DataFrame | None,
        regime_by_date: Mapping[object, Any] | None = None,
    ) -> FactorBatchResult:
        """在同一份 Panel 上依次评估多个因子, 避免重复读取和计算指标。"""
        t0 = time.perf_counter()
        run_id = uuid.uuid4().hex[:10]
        factor_names = list(dict.fromkeys(config.factor_names))
        result_config = self._batch_config_to_dict(config, factor_names)
        if not factor_names:
            return FactorBatchResult(
                run_id=run_id,
                config=result_config,
                error="至少选择一个因子",
            )

        if hs300_membership is not None and config.symbols is None:
            config = replace(config, symbols=hs300_membership.get_column("symbol").to_list())
        generation = self._data_generation(config.asset_type)
        from app.services.memory_budget import is_low_memory_budget

        if is_low_memory_budget():
            return self._run_batch_low_memory(
                config,
                factor_names=factor_names,
                result_config=result_config,
                run_id=run_id,
                t0=t0,
                generation=generation,
                hs300_membership=hs300_membership,
                regime_by_date=regime_by_date,
            )
        panel = self._load_factor_panel(
            config,
            factor_names,
            expected_generation=generation,
        )
        if panel.is_empty():
            return FactorBatchResult(
                run_id=run_id,
                config=result_config,
                error="无数据, 请检查日期范围或先运行盘后管道",
                elapsed_ms=round((time.perf_counter() - t0) * 1000, 1),
            )

        # P1: 预计算共享下期收益 (仅依赖 close/date/symbol), 避免每个因子重复 shift/调仓日 JOIN。
        trading_dates = self._global_trading_dates(config)
        self._assert_data_generation(config.asset_type, generation)
        panel = self._attach_shared_next_return(
            panel,
            config,
            trading_dates=trading_dates,
        )
        if config.hs300:
            try:
                panel = self._apply_hs300_membership(
                    panel, config, membership=hs300_membership
                )
            except ValueError as exc:
                return FactorBatchResult(
                    run_id=run_id,
                    config=result_config,
                    error=str(exc),
                    elapsed_ms=round((time.perf_counter() - t0) * 1000, 1),
                )

        metadata = {item["id"]: item for item in _factor_columns_view()}
        fundamentals_missing = (
            bool(_fundamental_dependency_closure(factor_names))
            and self._fundamentals_missing()
        )
        items: list[FactorBatchItem] = []
        for factor_name in factor_names:
            item_t0 = time.perf_counter()
            factor_config = FactorConfig(
                factor_name=factor_name,
                symbols=config.symbols,
                start=config.start,
                end=config.end,
                n_groups=config.n_groups,
                rebalance=config.rebalance,
                weight=config.weight,
                fees_pct=config.fees_pct,
                commission_pct=config.commission_pct,
                stamp_tax_pct=config.stamp_tax_pct,
                slippage_bps=config.slippage_bps,
                asset_type=config.asset_type,
            )
            meta = metadata.get(factor_name, {})
            if factor_name in FUNDAMENTAL_FACTOR_NAMES and fundamentals_missing:
                items.append(FactorBatchItem(
                    factor_name=factor_name,
                    label=str(meta.get("label", factor_name)),
                    group=str(meta.get("group", "")),
                    elapsed_ms=round((time.perf_counter() - item_t0) * 1000, 1),
                    error="本地没有财务数据: 请先在数据页同步财务数据后再使用财务因子",
                ))
                continue
            try:
                evaluate_kwargs = (
                    {"regime_by_date": regime_by_date}
                    if regime_by_date is not None
                    else {}
                )
                result = self._evaluate_panel(
                    panel,
                    factor_config,
                    f"{run_id}-{len(items) + 1}",
                    item_t0,
                    market_trading_dates=trading_dates,
                    **evaluate_kwargs,
                )
                long_short = result.long_short_stats
                # metrics_v2: 由 IC 序列推导 NW HAC t 值与 p 值 (日频 1 日前瞻 → 滞后 1)
                ic_values = [row.get("ic") for row in result.ic_series]
                t_naive = stats_v2.naive_t(ic_values)
                nw = stats_v2.newey_west_t(ic_values, lag=1)
                items.append(FactorBatchItem(
                    factor_name=factor_name,
                    label=str(meta.get("label", factor_name)),
                    group=str(meta.get("group", "")),
                    ic_mean=result.ic_mean,
                    ir=result.ir,
                    ic_win_rate=result.ic_win_rate,
                    long_short_return=long_short.get("total_return"),
                    long_short_max_drawdown=long_short.get("max_drawdown"),
                    methodology_version=result.methodology_version,
                    coverage=result.coverage,
                    turnover=result.turnover,
                    long_short_sharpe=result.long_short_sharpe,
                    yearly_ic=result.yearly_ic,
                    ic_decay=result.ic_decay,
                    regime_stats=result.regime_stats,
                    n_symbols=result.n_symbols,
                    n_dates=result.n_dates,
                    elapsed_ms=result.elapsed_ms,
                    error=result.error,
                    t_naive=t_naive,
                    t_newey_west=nw[0] if nw else None,
                    nw_lag=1 if nw else None,
                    p_value=(
                        stats_v2.normal_two_sided_p(nw[0]) if nw
                        else stats_v2.normal_two_sided_p(t_naive) if t_naive is not None
                        else None
                    ),
                ))
            except Exception as exc:  # 单因子失败不能中止整个筛选批次
                logger.exception("factor batch item failed: %s", factor_name)
                items.append(FactorBatchItem(
                    factor_name=factor_name,
                    label=str(meta.get("label", factor_name)),
                    group=str(meta.get("group", "")),
                    elapsed_ms=round((time.perf_counter() - item_t0) * 1000, 1),
                    error=str(exc),
                ))

        n_symbols = max((item.n_symbols for item in items), default=0)
        n_dates = max((item.n_dates for item in items), default=0)
        # metrics_v2: 批内 BH-FDR q 值 (m = 可检验因子数, 计算失败项不计)
        q_values = stats_v2.bh_fdr_qvalues([item.p_value for item in items])
        for item, q_value in zip(items, q_values, strict=True):
            item.q_value = q_value
        return FactorBatchResult(
            run_id=run_id,
            config=result_config,
            results=items,
            elapsed_ms=round((time.perf_counter() - t0) * 1000, 1),
            n_symbols=n_symbols,
            n_dates=n_dates,
        )

    def _data_generation(self, asset_type: str) -> str | None:
        loader = getattr(self.engine, "data_generation", None)
        return loader(asset_type) if callable(loader) else None

    def _fundamentals_missing(self) -> bool:
        data_dir = self._fundamentals_data_dir()
        if data_dir is None:
            return True
        metrics_path = Path(data_dir) / "financials" / "metrics" / "part.parquet"
        if not metrics_path.is_file():
            return True
        try:
            return pl.scan_parquet(metrics_path, glob=False).head(1).collect().is_empty()
        except Exception:  # noqa: BLE001
            return True

    def _fundamentals_data_dir(self) -> Path | None:
        repo = getattr(self.engine, "repo", None)
        return getattr(getattr(repo, "store", None), "data_dir", None)

    def _assert_data_generation(
        self,
        asset_type: str,
        expected: str | None,
    ) -> None:
        verifier = getattr(self.engine, "assert_data_generation", None)
        if callable(verifier):
            verifier(asset_type, expected)

    @staticmethod
    def _required_base_panel_columns(factor_names: list[str]) -> list[str]:
        from app.factors.registry import factor_dependencies
        from app.indicators.pipeline import ENRICHED_STORAGE_COLS

        ordered = factor_calculation_order(factor_names)
        fund_closure = _fundamental_dependency_closure(factor_names)
        deps = set(factor_dependencies(factor_names))
        cols: set[str] = {"symbol", "date", "close"}
        if (set(ordered) | fund_closure | deps) & RAW_CLOSE_FACTORS:
            cols.add("raw_close")
        registry_names = {
            name for name in ordered
            if (spec := get_factor(name)) is not None and spec.kind in ("custom", "composite")
        }
        ext_names = {name for name in ordered if name.startswith("ext_")}
        missing_base = (
            set(ordered)
            - registry_names
            - ext_names
            - set(FUNDAMENTAL_FACTOR_NAMES)
            - set(ENRICHED_STORAGE_COLS)
        )
        derived = missing_base & set(DERIVED_FACTOR_DEPENDENCIES)
        indicator_columns = set(missing_base - derived)
        for fname in derived:
            indicator_columns.update(
                DERIVED_FACTOR_DEPENDENCIES[fname] - set(ENRICHED_STORAGE_COLS)
            )
        if indicator_columns:
            cols.update(("open", "high", "low", "close", "volume"))
        cols.update(deps & set(ENRICHED_STORAGE_COLS))
        canonical = [
            "symbol", "date", "open", "high", "low", "close", "volume", "amount",
            "turnover_rate", *ENRICHED_STORAGE_COLS,
        ]
        seen: set[str] = set()
        out: list[str] = []
        for col in canonical:
            if col in cols and col not in seen:
                seen.add(col)
                out.append(col)
        for col in sorted(cols - seen):
            out.append(col)
        return out

    @staticmethod
    def _narrow_fundamental_snapshot(
        snap: pl.DataFrame | None,
        fundamental_names: list[str],
    ) -> pl.DataFrame | None:
        if not isinstance(snap, pl.DataFrame) or snap.is_empty():
            return snap
        from app.backtest.fundamentals import FUNDAMENTAL_FACTORS

        keep: set[str] = {"symbol", "period_end", "_announce"}
        for name in fundamental_names:
            spec = FUNDAMENTAL_FACTORS.get(name)
            if spec is not None:
                keep.add(str(spec["column"]))
                keep.add(str(spec.get("announce_column", "_announce")))
        selected = [col for col in snap.columns if col in keep]
        return snap.select(selected).rechunk() if selected else snap

    def _load_fundamental_snapshot_for_factors(
        self,
        config: FactorConfig | FactorBatchConfig,
        fundamental_names: list[str],
    ) -> Any:
        if not fundamental_names:
            return None
        data_dir = self._fundamentals_data_dir()
        try:
            snap = (
                load_fundamental_snapshot(data_dir, symbols=config.symbols)
                if config.symbols
                else load_fundamental_snapshot(data_dir)
            )
        except TypeError:
            snap = load_fundamental_snapshot(data_dir)
        return self._narrow_fundamental_snapshot(snap, fundamental_names)

    @staticmethod
    def _clear_factor_transient_memory() -> None:
        from app.factors import ext_factors
        from app.factors.materialize_cache import clear_memory_cache
        from app.services.memory_budget import trim_native_heap

        ext_factors._frame_cache.clear()
        clear_memory_cache()
        trim_native_heap()

    def _load_low_memory_backbone(
        self,
        config: FactorConfig | FactorBatchConfig,
        factor_names: list[str],
        *,
        expected_generation: str | None = None,
    ) -> tuple[pl.DataFrame, list[date] | None]:
        panel_columns = self._required_base_panel_columns(factor_names)
        load_start = self._factor_load_start(config, factor_names)
        load_kwargs: dict[str, Any] = {
            "columns": panel_columns,
            "asset_type": config.asset_type,
        }
        if expected_generation is not None:
            load_kwargs["expected_generation"] = expected_generation
        panel = self.engine.load_panel(
            config.symbols,
            load_start,
            config.end,
            **load_kwargs,
        )
        if hasattr(self.engine, "clear_panel_cache"):
            self.engine.clear_panel_cache()
        if panel.is_empty():
            return panel, None
        trading_dates = self._global_trading_dates(config)
        self._assert_data_generation(config.asset_type, expected_generation)
        panel = panel.sort(["symbol", "date"]).rechunk()
        panel = self._attach_shared_next_return(
            panel,
            config,
            trading_dates=trading_dates,
        )
        return panel, trading_dates

    def _compute_date_chunked_series(
        self,
        frame: pl.DataFrame,
        factor_name: str,
        *,
        needed_cols: list[str],
        fundamental_names: list[str],
        snap: Any,
        data_dir: Path | None,
        extra_series: Mapping[str, pl.Series] | None = None,
    ) -> pl.Series | None:
        indexed = frame.select(needed_cols).with_row_index("_lm_row_idx")
        if extra_series:
            indexed = indexed.with_columns(
                [series.alias(col) for col, series in extra_series.items() if col not in indexed.columns]
            )
        unique_dates = indexed["date"].unique().sort().to_list()
        if not unique_dates:
            return None
        parts: list[pl.DataFrame] = []
        for idx in range(0, len(unique_dates), _LOW_MEMORY_DATE_CHUNK_DAYS):
            d_lo = unique_dates[idx]
            d_hi = unique_dates[min(idx + _LOW_MEMORY_DATE_CHUNK_DAYS, len(unique_dates)) - 1]
            chunk = indexed.filter((pl.col("date") >= d_lo) & (pl.col("date") <= d_hi))
            row_idx = chunk.get_column("_lm_row_idx")
            work = chunk.drop("_lm_row_idx")
            del chunk
            if fundamental_names:
                work = attach_fundamental_factors(work, snap, fundamental_names)
            if factor_name not in work.columns:
                work = self._compute_missing_factors(
                    work,
                    {factor_name},
                    assume_sorted=True,
                    data_dir=data_dir,
                )
            if factor_name not in work.columns:
                return None
            parts.append(pl.DataFrame({"_lm_row_idx": row_idx, factor_name: work.get_column(factor_name)}))
            del work, row_idx
            self._clear_factor_transient_memory()
        del indexed
        combined = pl.concat(parts, how="vertical").sort("_lm_row_idx")
        del parts
        return combined.get_column(factor_name)

    def _prepare_single_factor_eval_panel(
        self,
        base_panel: pl.DataFrame,
        factor_name: str,
        config: FactorConfig | FactorBatchConfig,
        *,
        snap: Any,
        data_dir: Path | None,
        hs300_membership: pl.DataFrame | None = None,
    ) -> pl.DataFrame:
        from app.factors import ext_factors

        return_cols = [
            col
            for col in (
                "_next_return",
                *(f"_forward_return_{h}d" for h in _DAILY_FORWARD_HORIZONS),
            )
            if col in base_panel.columns
        ]
        eval_keep = [c for c in ["symbol", "date", "close", *return_cols] if c in base_panel.columns]

        if factor_name in base_panel.columns:
            cols = list(dict.fromkeys([*eval_keep, factor_name]))
            out = base_panel.select(cols).filter(
                (pl.col("date") >= config.start) & (pl.col("date") <= config.end)
            )
            return self._apply_hs300_membership(out, config, membership=hs300_membership) if config.hs300 else out

        f_warmup = factor_warmup_bars([factor_name])
        f_ordered = factor_calculation_order([factor_name])
        f_funds = sorted(_fundamental_dependency_closure([factor_name]))
        f_registry = [
            name for name in f_ordered
            if (spec := get_factor(name)) is not None and spec.kind in ("custom", "composite")
        ]
        f_ext = {name for name in f_ordered if name.startswith("ext_")}
        f_missing_base = (
            set(f_ordered)
            - set(f_registry)
            - f_ext
            - set(FUNDAMENTAL_FACTOR_NAMES)
            - set(base_panel.columns)
        )
        f_derived = f_missing_base & set(DERIVED_FACTOR_DEPENDENCIES)
        f_indicators = set(f_missing_base - f_derived)
        for dname in f_derived:
            f_indicators.update(DERIVED_FACTOR_DEPENDENCIES[dname] - set(base_panel.columns))

        needed_base = [
            col for col in self._required_base_panel_columns([factor_name])
            if col in base_panel.columns
        ]

        # Mode 1: Pure cross-sectional / row-wise factor (warmup_bars <= 1, no indicator EWM)
        if f_warmup <= 1 and not f_indicators:
            formal = base_panel.filter(
                (pl.col("date") >= config.start) & (pl.col("date") <= config.end)
            )
            if formal.is_empty():
                return formal.select(eval_keep)
            if formal.height <= _LOW_MEMORY_DATE_CHUNK_MIN_ROWS:
                work = formal.select(needed_base)
                if f_funds:
                    work = attach_fundamental_factors(work, snap, f_funds)
                if factor_name not in work.columns:
                    work = self._compute_missing_factors(
                        work, {factor_name}, assume_sorted=True, data_dir=data_dir
                    )
                if factor_name not in work.columns:
                    return formal.select(eval_keep)
                series = work.get_column(factor_name)
                del work
            else:
                series = self._compute_date_chunked_series(
                    formal,
                    factor_name,
                    needed_cols=needed_base,
                    fundamental_names=f_funds,
                    snap=snap,
                    data_dir=data_dir,
                )
                if series is None:
                    return formal.select(eval_keep)
            out = formal.select(eval_keep).with_columns(series.alias(factor_name))
            del formal, series
            return self._apply_hs300_membership(out, config, membership=hs300_membership) if config.hs300 else out

        f_start = self._factor_load_start(config, [factor_name])
        work_all = base_panel.filter(
            (pl.col("date") >= f_start) & (pl.col("date") <= config.end)
        )
        if work_all.is_empty():
            return work_all.select(eval_keep)

        # Mode 2: Pure per-symbol indicator / virtual factor (no cross-sectional custom/composite)
        if not f_registry:
            if work_all.height <= _LOW_MEMORY_DATE_CHUNK_MIN_ROWS:
                work = work_all.select(needed_base)
                if f_funds:
                    work = attach_fundamental_factors(work, snap, f_funds)
                if factor_name not in work.columns:
                    work = self._compute_missing_factors(
                        work, {factor_name}, assume_sorted=True, data_dir=data_dir
                    )
                if factor_name not in work.columns:
                    return work_all.filter(pl.col("date") >= config.start).select(eval_keep)
                out = (
                    work_all.select(eval_keep)
                    .with_columns(work.get_column(factor_name).alias(factor_name))
                    .filter(pl.col("date") >= config.start)
                )
                del work, work_all
                return self._apply_hs300_membership(out, config, membership=hs300_membership) if config.hs300 else out

            all_syms = work_all["symbol"].unique(maintain_order=True).to_list()
            parts: list[pl.DataFrame] = []
            for s_idx in range(0, len(all_syms), _LOW_MEMORY_SYMBOL_CHUNK_SIZE):
                sym_batch = all_syms[s_idx : s_idx + _LOW_MEMORY_SYMBOL_CHUNK_SIZE]
                sub = work_all.filter(pl.col("symbol").is_in(sym_batch))
                sub_work = sub.select(needed_base)
                if f_funds:
                    sub_work = attach_fundamental_factors(sub_work, snap, f_funds)
                if factor_name not in sub_work.columns:
                    sub_work = self._compute_missing_factors(
                        sub_work, {factor_name}, assume_sorted=True, data_dir=data_dir
                    )
                if factor_name not in sub_work.columns:
                    return work_all.filter(pl.col("date") >= config.start).select(eval_keep)
                part = (
                    sub.select(eval_keep)
                    .with_columns(sub_work.get_column(factor_name).alias(factor_name))
                    .filter(pl.col("date") >= config.start)
                )
                if not part.is_empty():
                    parts.append(part)
                del sub, sub_work
            del work_all
            out = (
                pl.concat(parts, how="vertical")
                if parts
                else base_panel.head(0).select(eval_keep).with_columns(
                    pl.lit(None, dtype=pl.Float64).alias(factor_name)
                )
            )
            del parts
            return self._apply_hs300_membership(out, config, membership=hs300_membership) if config.hs300 else out

        # Mode 3: Custom/composite factor with lookback (e.g. uf_r814a_strict_past_r775)
        # Stage topological dependencies one by one and drop dead intermediate columns promptly.
        materialized: dict[str, pl.Series] = {}
        direct_registry_inputs: dict[str, set[str]] = {
            reg_id: set(spec.inputs) if (spec := get_factor(reg_id)) is not None else set()
            for reg_id in f_registry
        }
        all_reg_inputs = set().union(*direct_registry_inputs.values()) if direct_registry_inputs else set()
        needed_ts_features = (f_indicators | f_derived) & all_reg_inputs
        if needed_ts_features:
            if work_all.height <= _LOW_MEMORY_DATE_CHUNK_MIN_ROWS:
                ts_work = self._compute_missing_factors(
                    work_all.select(needed_base),
                    needed_ts_features,
                    assume_sorted=True,
                    data_dir=data_dir,
                )
                for col in needed_ts_features:
                    if col in ts_work.columns:
                        materialized[col] = ts_work.get_column(col)
                del ts_work
            else:
                all_syms = work_all["symbol"].unique(maintain_order=True).to_list()
                ts_parts: dict[str, list[pl.Series]] = {col: [] for col in needed_ts_features}
                for s_idx in range(0, len(all_syms), _LOW_MEMORY_SYMBOL_CHUNK_SIZE):
                    sym_batch = all_syms[s_idx : s_idx + _LOW_MEMORY_SYMBOL_CHUNK_SIZE]
                    sub_work = self._compute_missing_factors(
                        work_all.filter(pl.col("symbol").is_in(sym_batch)).select(needed_base),
                        needed_ts_features,
                        assume_sorted=True,
                        data_dir=data_dir,
                    )
                    for col in needed_ts_features:
                        if col in sub_work.columns:
                            ts_parts[col].append(sub_work.get_column(col))
                    del sub_work
                for col, s_list in ts_parts.items():
                    if s_list:
                        materialized[col] = pl.concat(s_list)
                del ts_parts

        for pos, reg_id in enumerate(f_registry):
            spec = get_factor(reg_id)
            if spec is None:
                continue
            direct_in = direct_registry_inputs[reg_id]
            can_date_chunk = (
                work_all.height > _LOW_MEMORY_DATE_CHUNK_MIN_ROWS
                and (
                    spec.kind == "composite"
                    or (
                        spec.warmup_bars <= 1
                        and max(dict(spec.input_windows).values(), default=0) == 0
                    )
                )
            )
            stage_base_cols = list(
                dict.fromkeys(["symbol", "date", *[c for c in direct_in if c in work_all.columns]])
            )
            stage_funds = sorted(
                (direct_in & set(FUNDAMENTAL_FACTOR_NAMES)) - set(stage_base_cols)
            )
            if stage_funds:
                quote_col = "raw_close" if "raw_close" in work_all.columns else "close"
                if quote_col in work_all.columns and quote_col not in stage_base_cols:
                    stage_base_cols.append(quote_col)
            stage_extra = {
                col: materialized[col]
                for col in direct_in
                if col in materialized and col not in stage_base_cols
            }
            if can_date_chunk:
                reg_series = self._compute_date_chunked_series(
                    work_all,
                    reg_id,
                    needed_cols=stage_base_cols,
                    fundamental_names=stage_funds,
                    snap=snap,
                    data_dir=data_dir,
                    extra_series=stage_extra,
                )
                if reg_series is None:
                    return work_all.filter(pl.col("date") >= config.start).select(eval_keep)
                materialized[reg_id] = reg_series
                del reg_series
            else:
                slim = work_all.select(stage_base_cols)
                if stage_extra:
                    slim = slim.with_columns(
                        [series.alias(col) for col, series in stage_extra.items()]
                    )
                if stage_funds:
                    slim = attach_fundamental_factors(slim, snap, stage_funds)
                stage_ext = frozenset(
                    col for col in direct_in if col.startswith("ext_") and col not in slim.columns
                )
                if stage_ext:
                    slim = ext_factors.attach_ext_columns(
                        slim, include_snapshot=False, data_dir=data_dir, names=stage_ext
                    )
                slim = self._compute_missing_factors(
                    slim, {reg_id}, assume_sorted=True, data_dir=data_dir
                )
                if reg_id not in slim.columns:
                    return work_all.filter(pl.col("date") >= config.start).select(eval_keep)
                materialized[reg_id] = slim.get_column(reg_id)
                del slim
                self._clear_factor_transient_memory()

            still_needed = {factor_name}
            for future_id in f_registry[pos + 1 :]:
                still_needed.update(direct_registry_inputs[future_id])
            for dead_col in [col for col in list(materialized) if col not in still_needed]:
                del materialized[dead_col]

        if factor_name not in materialized:
            return work_all.filter(pl.col("date") >= config.start).select(eval_keep)
        final_series = materialized.pop(factor_name)
        del materialized
        out = (
            work_all.select(eval_keep)
            .with_columns(final_series.alias(factor_name))
            .filter(pl.col("date") >= config.start)
        )
        del final_series, work_all
        return self._apply_hs300_membership(out, config, membership=hs300_membership) if config.hs300 else out

    def _run_low_memory(
        self,
        config: FactorConfig,
        *,
        run_id: str,
        t0: float,
        generation: str | None,
        hs300_membership: pl.DataFrame | None,
        regime_by_date: Mapping[object, Any] | None,
    ) -> FactorResult:
        base_panel, trading_dates = self._load_low_memory_backbone(
            config,
            [config.factor_name],
            expected_generation=generation,
        )
        if base_panel.is_empty():
            return self._error_result(config, run_id, t0, "无数据, 请检查日期范围或先运行盘后管道")

        needed_funds = sorted(_fundamental_dependency_closure([config.factor_name]))
        if needed_funds and self._fundamentals_missing():
            return self._error_result(
                config, run_id, t0,
                "本地没有财务数据: 请先在数据页同步财务数据后再使用财务因子",
            )
        snap = self._load_fundamental_snapshot_for_factors(config, needed_funds)
        try:
            eval_panel = self._prepare_single_factor_eval_panel(
                base_panel,
                config.factor_name,
                config,
                snap=snap,
                data_dir=self._fundamentals_data_dir(),
                hs300_membership=hs300_membership,
            )
        except ValueError as exc:
            return self._error_result(config, run_id, t0, str(exc))
        finally:
            del base_panel, snap
            self._clear_factor_transient_memory()

        evaluate_kwargs = (
            {"regime_by_date": regime_by_date}
            if regime_by_date is not None
            else {}
        )
        return self._evaluate_panel(
            eval_panel,
            config,
            run_id,
            t0,
            market_trading_dates=trading_dates,
            **evaluate_kwargs,
        )

    def _run_batch_low_memory(
        self,
        config: FactorBatchConfig,
        *,
        factor_names: list[str],
        result_config: dict[str, Any],
        run_id: str,
        t0: float,
        generation: str | None,
        hs300_membership: pl.DataFrame | None,
        regime_by_date: Mapping[object, Any] | None,
    ) -> FactorBatchResult:
        base_panel, trading_dates = self._load_low_memory_backbone(
            config,
            factor_names,
            expected_generation=generation,
        )
        if base_panel.is_empty():
            return FactorBatchResult(
                run_id=run_id,
                config=result_config,
                error="无数据, 请检查日期范围或先运行盘后管道",
                elapsed_ms=round((time.perf_counter() - t0) * 1000, 1),
            )
        metadata = {item["id"]: item for item in _factor_columns_view()}
        needed_funds = sorted(_fundamental_dependency_closure(factor_names))
        fundamentals_missing = bool(needed_funds) and self._fundamentals_missing()
        snap = (
            self._load_fundamental_snapshot_for_factors(config, needed_funds)
            if needed_funds and not fundamentals_missing
            else None
        )
        data_dir = self._fundamentals_data_dir()
        items: list[FactorBatchItem] = []
        for factor_name in factor_names:
            item_t0 = time.perf_counter()
            factor_config = FactorConfig(
                factor_name=factor_name,
                symbols=config.symbols,
                start=config.start,
                end=config.end,
                n_groups=config.n_groups,
                rebalance=config.rebalance,
                weight=config.weight,
                fees_pct=config.fees_pct,
                commission_pct=config.commission_pct,
                stamp_tax_pct=config.stamp_tax_pct,
                slippage_bps=config.slippage_bps,
                asset_type=config.asset_type,
                hs300=config.hs300,
            )
            meta = metadata.get(factor_name, {})
            if factor_name in FUNDAMENTAL_FACTOR_NAMES and fundamentals_missing:
                items.append(FactorBatchItem(
                    factor_name=factor_name,
                    label=str(meta.get("label", factor_name)),
                    group=str(meta.get("group", "")),
                    elapsed_ms=round((time.perf_counter() - item_t0) * 1000, 1),
                    error="本地没有财务数据: 请先在数据页同步财务数据后再使用财务因子",
                ))
                continue
            eval_panel: pl.DataFrame | None = None
            try:
                eval_panel = self._prepare_single_factor_eval_panel(
                    base_panel,
                    factor_name,
                    factor_config,
                    snap=snap,
                    data_dir=data_dir,
                    hs300_membership=hs300_membership,
                )
                evaluate_kwargs = (
                    {"regime_by_date": regime_by_date}
                    if regime_by_date is not None
                    else {}
                )
                result = self._evaluate_panel(
                    eval_panel,
                    factor_config,
                    f"{run_id}-{len(items) + 1}",
                    item_t0,
                    market_trading_dates=trading_dates,
                    **evaluate_kwargs,
                )
                long_short = result.long_short_stats
                ic_values = [row.get("ic") for row in result.ic_series]
                t_naive = stats_v2.naive_t(ic_values)
                nw = stats_v2.newey_west_t(ic_values, lag=1)
                items.append(FactorBatchItem(
                    factor_name=factor_name,
                    label=str(meta.get("label", factor_name)),
                    group=str(meta.get("group", "")),
                    ic_mean=result.ic_mean,
                    ir=result.ir,
                    ic_win_rate=result.ic_win_rate,
                    long_short_return=long_short.get("total_return"),
                    long_short_max_drawdown=long_short.get("max_drawdown"),
                    methodology_version=result.methodology_version,
                    coverage=result.coverage,
                    turnover=result.turnover,
                    long_short_sharpe=result.long_short_sharpe,
                    yearly_ic=result.yearly_ic,
                    ic_decay=result.ic_decay,
                    regime_stats=result.regime_stats,
                    n_symbols=result.n_symbols,
                    n_dates=result.n_dates,
                    elapsed_ms=result.elapsed_ms,
                    error=result.error,
                    t_naive=t_naive,
                    t_newey_west=nw[0] if nw else None,
                    nw_lag=1 if nw else None,
                    p_value=(
                        stats_v2.normal_two_sided_p(nw[0]) if nw
                        else stats_v2.normal_two_sided_p(t_naive) if t_naive is not None
                        else None
                    ),
                ))
            except Exception as exc:
                logger.exception("factor batch item failed: %s", factor_name)
                items.append(FactorBatchItem(
                    factor_name=factor_name,
                    label=str(meta.get("label", factor_name)),
                    group=str(meta.get("group", "")),
                    elapsed_ms=round((time.perf_counter() - item_t0) * 1000, 1),
                    error=str(exc),
                ))
            finally:
                eval_panel = None
                self._clear_factor_transient_memory()

        del base_panel, snap
        self._clear_factor_transient_memory()
        n_symbols = max((item.n_symbols for item in items), default=0)
        n_dates = max((item.n_dates for item in items), default=0)
        q_values = stats_v2.bh_fdr_qvalues([item.p_value for item in items])
        for item, q_value in zip(items, q_values, strict=True):
            item.q_value = q_value
        return FactorBatchResult(
            run_id=run_id,
            config=result_config,
            results=items,
            elapsed_ms=round((time.perf_counter() - t0) * 1000, 1),
            n_symbols=n_symbols,
            n_dates=n_dates,
        )

    def _load_factor_panel(
        self,
        config: FactorConfig | FactorBatchConfig,
        factor_names: list[str],
        *,
        expected_generation: str | None = None,
        warmup_bars: int = 1,
    ) -> pl.DataFrame:
        panel_columns = [
            "symbol", "date", "open", "high", "low", "close", "volume", "amount",
            "turnover_rate",
        ]
        from app.indicators.pipeline import ENRICHED_STORAGE_COLS

        required = set(factor_calculation_order(factor_names))
        if required & RAW_CLOSE_FACTORS:
            required.add("raw_close")
        panel_columns.extend(sorted((required & set(ENRICHED_STORAGE_COLS)) - set(panel_columns)))
        load_start = self._factor_load_start(config, factor_names, warmup_bars=warmup_bars)

        load_kwargs = {
            "columns": panel_columns,
            "asset_type": config.asset_type,
        }
        if expected_generation is not None:
            load_kwargs["expected_generation"] = expected_generation
        panel = self.engine.load_panel(
            config.symbols,
            load_start,
            config.end,
            **load_kwargs,
        )
        if panel.is_empty():
            return panel

        # 财务列必须先于自定义/复合因子的物化注入: 依赖闭包里出现的 PIT 财务因子
        # (如 roe_latest/pb_latest) 无法从行情列计算, 晚注入会让合成因子永久缺列。
        fundamental_names = sorted(_fundamental_dependency_closure(factor_names))
        if fundamental_names:
            # 点时财务因子: 公告日门控, 无数据标的保持 null (不参与该日截面)。
            data_dir = self._fundamentals_data_dir()
            try:
                snap = (
                    load_fundamental_snapshot(data_dir, symbols=config.symbols)
                    if config.symbols
                    else load_fundamental_snapshot(data_dir)
                )
            except TypeError:
                snap = load_fundamental_snapshot(data_dir)
            panel = attach_fundamental_factors(
                panel,
                snap,
                fundamental_names,
            )
        missing = set(factor_names) - set(panel.columns)
        if missing:
            panel = self._compute_missing_factors(
                panel, missing, data_dir=self._fundamentals_data_dir()
            )
        return panel

    def _factor_load_start(self, config, factor_names, *, warmup_bars: int = 1) -> date:
        warmup_bars = max(warmup_bars, factor_warmup_bars(factor_names))
        if set(factor_names) == {"turnover_rate"} and warmup_bars == 1:
            return config.start
        return history_load_start(
            self.engine,
            config.start,
            config.asset_type,
            warmup_bars,
            minimum_days=FACTOR_WARMUP_DAYS,
        )

    @staticmethod
    def _apply_hs300_membership(
        panel: pl.DataFrame,
        config: FactorConfig | FactorBatchConfig,
        *,
        membership: pl.DataFrame | None = None,
    ) -> pl.DataFrame:
        """只保留官方当前沪深300成分 (整段回测同一份名单)。

        必须在 _attach_shared_next_return 之后调用, 保证下期收益仍按调用方
        的完整价格轴计算。复用策略回测同一套当前成分解析与面板掩码, 禁止
        第二套成分口径; 历史回测中的幸存者偏差由调用方提示。运行入口应传入
        本轮已解析的快照; 缺省读取仅保留给独立直接调用。
        """
        from app.backtest.strategy import _hs300_panel_row_mask

        if membership is None:
            from app.backtest.strategy import _hs300_membership_frame

            membership = _hs300_membership_frame(config.start, config.end)
        return panel.filter(_hs300_panel_row_mask(panel, membership))

    def _global_trading_dates(
        self,
        config: FactorConfig | FactorBatchConfig,
    ) -> list[date] | None:
        """Read the market date axis from enriched partitions, independent of symbols."""
        repo = getattr(self.engine, "repo", None)
        data_dir = getattr(getattr(repo, "store", None), "data_dir", None)
        if data_dir is None:
            return None
        from app.repository import enriched_dirname

        values: list[date] = []
        root = data_dir / enriched_dirname(config.asset_type)
        for partition in root.glob("date=*"):
            try:
                value = date.fromisoformat(partition.name.removeprefix("date="))
            except ValueError:
                continue
            if value <= config.end and (partition / "part.parquet").is_file():
                values.append(value)
        ordered = sorted(set(values))
        formal = [value for value in ordered if value >= config.start]
        predecessor = next(
            (value for value in reversed(ordered) if value < config.start),
            None,
        )
        if predecessor is not None:
            formal.insert(0, predecessor)
        return formal or None

    @staticmethod
    def _attach_shared_next_return(
        panel: pl.DataFrame,
        config: FactorConfig | FactorBatchConfig,
        *,
        trading_dates: list[date] | None = None,
    ) -> pl.DataFrame:
        """Prepare returns once on the complete price axis before factor filtering."""
        forward_columns = [f"_forward_return_{horizon}d" for horizon in _DAILY_FORWARD_HORIZONS]
        prepared_columns = ["_next_return", *forward_columns]
        if all(column in panel.columns for column in prepared_columns):
            return panel
        existing_columns = [column for column in prepared_columns if column in panel.columns]
        if existing_columns:
            panel = panel.drop(existing_columns)

        base = (
            panel.filter((pl.col("date") >= config.start) & (pl.col("date") <= config.end))
            .filter(pl.col("close").is_not_null() & (pl.col("close") > 0))
            .select(["symbol", "date", "close"])
            .unique(subset=["symbol", "date"], keep="last")
            .sort(["symbol", "date"])
        )
        if base.is_empty():
            return panel.with_columns(
                [pl.lit(None).cast(pl.Float64).alias(column) for column in forward_columns]
                + [pl.lit(None).cast(pl.Float64).alias("_next_return")]
            )

        all_dates = sorted(
            value
            for value in (
                trading_dates if trading_dates is not None else base["date"].unique().to_list()
            )
            if config.start <= value <= config.end
        )
        date_dtype = base.schema["date"]
        price_base = base.select(["symbol", "date", "close"])
        for horizon, return_column in zip(
            _DAILY_FORWARD_HORIZONS,
            forward_columns,
            strict=True,
        ):
            if len(all_dates) <= horizon:
                base = base.with_columns(
                    pl.lit(None).cast(pl.Float64).alias(return_column)
                )
                continue
            target_column = f"_target_date_{horizon}d"
            target_close_column = f"_target_close_{horizon}d"
            date_map = pl.DataFrame({
                "date": all_dates[:-horizon],
                target_column: all_dates[horizon:],
            }).with_columns(
                pl.col("date").cast(date_dtype),
                pl.col(target_column).cast(date_dtype),
            )
            price_lookup = price_base.select(
                "symbol",
                pl.col("date").alias(target_column),
                pl.col("close").alias(target_close_column),
            )
            base = (
                base.join(date_map, on="date", how="left")
                .join(price_lookup, on=["symbol", target_column], how="left")
                .with_columns(
                    pl.when(pl.col(target_close_column).is_not_null())
                    .then(pl.col(target_close_column) / pl.col("close") - 1.0)
                    .otherwise(None)
                    .cast(pl.Float64)
                    .alias(return_column)
                )
                .drop([target_column, target_close_column])
            )
            del date_map, price_lookup
        del price_base

        if config.rebalance == "daily":
            base = base.with_columns(
                pl.col("_forward_return_1d").alias("_next_return")
            )
        else:
            base = FactorBacktestService._calc_period_return(base, config.rebalance)

        returns_lookup = base.select(["symbol", "date", "_next_return", *forward_columns])
        del base
        aligned_returns = (
            panel.select(["symbol", "date"])
            .join(returns_lookup, on=["symbol", "date"], how="left", maintain_order="left")
            .select(["_next_return", *forward_columns])
        )
        del returns_lookup
        return panel.hstack(aligned_returns)

    def _evaluate_panel(
        self,
        source_panel: pl.DataFrame,
        config: FactorConfig,
        run_id: str,
        t0: float,
        *,
        regime_by_date: Mapping[object, Any] | None = None,
        market_trading_dates: list[date] | None = None,
    ) -> FactorResult:
        def _err(msg: str) -> FactorResult:
            return self._error_result(config, run_id, t0, msg)

        factor_col = config.factor_name
        if factor_col not in source_panel.columns:
            return _err(f"因子列 '{factor_col}' 不存在于 enriched 数据中, 且无法从基础行情计算")
        if "close" not in source_panel.columns:
            return _err("enriched 数据缺少收盘价 close")
        if "_next_return" not in source_panel.columns:
            source_panel = self._attach_shared_next_return(source_panel, config)

        return_columns = [
            column
            for column in (
                "_next_return",
                *(f"_forward_return_{horizon}d" for horizon in _DAILY_FORWARD_HORIZONS),
            )
            if column in source_panel.columns
        ]
        price_panel = (
            source_panel.select(["symbol", "date", "close", factor_col, *return_columns])
            .filter((pl.col("date") >= config.start) & (pl.col("date") <= config.end))
            .filter(pl.col("close").is_not_null() & (pl.col("close") > 0))
        )
        total_price_rows = price_panel.height
        price_dates = sorted(price_panel["date"].unique().to_list()) if regime_by_date else []
        panel = price_panel.filter(
            pl.col(factor_col).is_not_null() & pl.col(factor_col).is_finite()
        )
        del price_panel
        if panel.is_empty():
            return _err("过滤后无有效数据")

        panel = panel.sort(["symbol", "date"])
        coverage = panel.height / total_price_rows if total_price_rows else None
        n_symbols = panel["symbol"].n_unique()
        n_dates = panel["date"].n_unique()

        # ── 1. IC 分析 ──
        ic_df = self._calc_ic(panel, factor_col)
        valid_ic_df = ic_df.filter(pl.col("ic").is_not_null() & pl.col("ic").is_finite())
        ic_rows = valid_ic_df.iter_rows(named=True)
        ic_series = [
            {"date": str(row["date"]), "ic": round(float(row["ic"]), 4)}
            for row in ic_rows
        ]
        ic_values = valid_ic_df["ic"].to_numpy() if not valid_ic_df.is_empty() else np.array([])
        ic_mean = float(np.mean(ic_values)) if ic_values.size else None
        ic_std = float(np.std(ic_values)) if ic_values.size else None
        ir = (ic_mean / ic_std) if (ic_mean is not None and ic_std and ic_std > 1e-8) else None
        ic_win_rate = float(np.mean(ic_values > 0)) if ic_values.size else None
        yearly_ic = self._calc_yearly_ic(valid_ic_df)
        ic_decay = self._calc_ic_decay(panel, factor_col)
        regime_stats = self._calc_regime_stats(
            valid_ic_df,
            price_dates,
            regime_by_date,
            config.start,
            config.end,
            market_trading_dates=market_trading_dates,
        )

        # ── 2. 分层回测 ──
        panel = self._add_groups(panel, factor_col, config.n_groups)
        group_nav = self._calc_group_nav(panel, config)
        group_stats = self._calc_group_stats(group_nav, config.start, config.end, config.rebalance)
        turnover = self._calc_turnover(panel, config)

        # ── 3. 理论因子多空组合 ──
        long_short_nav, long_short_stats = self._calc_long_short(group_nav, config)
        long_short_sharpe = long_short_stats.get("sharpe")

        elapsed = (time.perf_counter() - t0) * 1000
        return FactorResult(
            run_id=run_id,
            config=self._config_to_dict(config),
            ic_mean=round(ic_mean, 4) if ic_mean is not None else None,
            ic_std=round(ic_std, 4) if ic_std is not None else None,
            ir=round(ir, 4) if ir is not None else None,
            ic_win_rate=round(ic_win_rate, 4) if ic_win_rate is not None else None,
            ic_series=ic_series,
            group_stats=group_stats,
            group_nav=self._round_nav(group_nav),
            long_short_stats=long_short_stats,
            long_short_nav=long_short_nav,
            coverage=round(coverage, 4) if coverage is not None else None,
            turnover=round(turnover, 4) if turnover is not None else None,
            long_short_sharpe=long_short_sharpe,
            yearly_ic=yearly_ic,
            ic_decay=ic_decay,
            regime_stats=regime_stats,
            elapsed_ms=round(elapsed, 1),
            n_symbols=n_symbols,
            n_dates=n_dates,
        )

    @staticmethod
    def _compute_missing_factors(
        panel: pl.DataFrame,
        factor_cols: set[str],
        *,
        assume_sorted: bool = False,
        data_dir: Path | None = None,
    ) -> pl.DataFrame:
        from app.factors import ext_factors
        from app.indicators.pipeline import compute_indicators

        ordered = _unresolved_factor_order(factor_cols, panel.columns)
        ext_names = frozenset(name for name in ordered if name.startswith("ext_"))
        registry_names = {
            name for name in ordered
            if (spec := get_factor(name)) is not None and spec.kind in ("custom", "composite")
        }
        missing_base = (
            set(ordered)
            - registry_names
            - set(ext_names)
            - set(FUNDAMENTAL_FACTOR_NAMES)
            - set(panel.columns)
        )
        derived = missing_base & set(DERIVED_FACTOR_DEPENDENCIES)
        indicator_columns = set(missing_base - derived)
        for factor_name in derived:
            indicator_columns.update(
                DERIVED_FACTOR_DEPENDENCIES[factor_name] - set(panel.columns)
            )

        required = (
            {"symbol", "date", "open", "high", "low", "close", "volume"}
            if indicator_columns
            else {"symbol", "date"}
        )
        if not required.issubset(panel.columns):
            missing = sorted(required - set(panel.columns))
            logger.warning("factors %s cannot be computed, missing columns: %s", factor_cols, missing)
            return panel

        needs_symbol_sort = not assume_sorted and (
            bool(indicator_columns)
            or (bool(derived) and factor_warmup_bars(derived) > 1)
            or (bool(registry_names) and factor_warmup_bars(registry_names) > 1)
        )
        if needs_symbol_sort and not indicator_columns:
            panel = panel.sort(["symbol", "date"])
            assume_sorted = True

        # 扩展表因子 (ext_ base 条目) = 外部物化列, 指标补算管线不认识;
        # 请求的因子集合命中时在此按 (symbol, date) 时序对齐注入 (与
        # compute_signals 同一原语, 历史帧不含快照 → 无未来函数)。
        if ext_names:
            panel = ext_factors.attach_ext_columns(
                panel, include_snapshot=False, data_dir=data_dir, names=ext_names
            )

        if indicator_columns:
            panel = compute_indicators(
                panel,
                needed=indicator_columns,
                assume_sorted=assume_sorted,
            )
        elif needs_symbol_sort:
            panel = panel.sort(["symbol", "date"])
        if derived:
            panel = FactorBacktestService._compute_derived_factors(panel, derived)
        if registry_names:
            panel = materialize_scoring_columns(panel, registry_names)
        transient_ext = [c for c in ext_names if c not in factor_cols and c in panel.columns]
        return panel.drop(transient_ext) if transient_ext else panel

    @staticmethod
    def _compute_derived_factors(panel: pl.DataFrame, factor_cols: set[str]) -> pl.DataFrame:
        return materialize_scoring_columns(panel, factor_cols)

    @staticmethod
    def _error_result(
        config: FactorConfig,
        run_id: str,
        started_at: float,
        message: str,
    ) -> FactorResult:
        return FactorResult(
            run_id=run_id,
            config=FactorBacktestService._config_to_dict(config),
            error=message,
            elapsed_ms=round((time.perf_counter() - started_at) * 1000, 1),
        )

    # ── IC 计算 ──

    @staticmethod
    def _calc_ic(panel: pl.DataFrame, factor_col: str) -> pl.DataFrame:
        """计算截面 Rank IC (因子值 rank vs 下期收益 rank 的相关系数)。"""
        return (
            panel.filter(pl.col("_next_return").is_not_null())
            .group_by("date")
            .agg(
                pl.corr(
                    pl.col(factor_col).rank(method="average"),
                    pl.col("_next_return").rank(method="average"),
                ).alias("ic")
            )
            .sort("date")
        )

    @staticmethod
    def _calc_yearly_ic(ic_df: pl.DataFrame) -> list[dict]:
        if ic_df.is_empty():
            return []
        yearly = (
            ic_df.with_columns(pl.col("date").dt.year().alias("_year"))
            .group_by("_year")
            .agg(
                pl.col("ic").mean().alias("ic_mean"),
                pl.col("ic").std(ddof=0).alias("ic_std"),
                (pl.col("ic") > 0).mean().alias("win_rate"),
                pl.len().alias("n_dates"),
            )
            .sort("_year")
        )
        result: list[dict] = []
        for row in yearly.iter_rows(named=True):
            mean = float(row["ic_mean"])
            std = float(row["ic_std"] or 0.0)
            result.append({
                "year": int(row["_year"]),
                "ic_mean": round(mean, 4),
                "ir": round(mean / std, 4) if std > 1e-8 else None,
                "win_rate": round(float(row["win_rate"]), 4),
                "n_dates": int(row["n_dates"]),
            })
        return result

    @staticmethod
    def _calc_ic_decay(panel: pl.DataFrame, factor_col: str) -> list[dict]:
        columns = [
            (horizon, f"_forward_return_{horizon}d")
            for horizon in _DAILY_FORWARD_HORIZONS
            if f"_forward_return_{horizon}d" in panel.columns
        ]
        if not columns:
            return []
        decay_df = (
            panel.group_by("date")
            .agg([
                pl.corr(
                    pl.col(factor_col).rank(method="average"),
                    pl.col(return_column).rank(method="average"),
                ).alias(f"ic_{horizon}d")
                for horizon, return_column in columns
            ])
            .sort("date")
        )
        result: list[dict] = []
        for horizon, _ in columns:
            column = f"ic_{horizon}d"
            values = decay_df.filter(
                pl.col(column).is_not_null() & pl.col(column).is_finite()
            )[column]
            result.append({
                "horizon": horizon,
                "ic_mean": round(float(values.mean()), 4) if len(values) else None,
                "n_dates": len(values),
            })
        return result

    @staticmethod
    def _calc_regime_stats(
        ic_df: pl.DataFrame,
        price_panel: pl.DataFrame,
        regime_by_date: Mapping[object, Any] | None,
        required_start: date,
        required_end: date,
        *,
        market_trading_dates: list[date] | None = None,
    ) -> list[dict]:
        if not regime_by_date:
            return []

        from app.backtest.regime_alignment import (
            align_regime_t_minus_one,
            three_level_regime,
        )

        raw_dates = (
            price_panel["date"].unique().to_list()
            if isinstance(price_panel, pl.DataFrame)
            else list(price_panel)
        )
        formal_labels = tuple(
            str(value)[:10] for value in sorted(raw_dates)
        )
        if market_trading_dates:
            labels = tuple(
                str(value)[:10]
                for value in market_trading_dates
                if value <= required_end
            )
        else:
            predecessor = max(
                (
                    str(value)[:10]
                    for value in regime_by_date
                    if str(value)[:10] < str(required_start)
                ),
                default=None,
            )
            labels = (
                (predecessor, *formal_labels)
                if predecessor is not None
                else formal_labels
            )
        aligned = align_regime_t_minus_one(
            labels,
            regime_by_date,
            required_start,
            required_end,
            # 统计场景: 数据边界即正式首日 (如「全部」/「1年」范围起点=本地数据首日) 时,
            # 首日无 T-1 环境属正常, 跳过首日不参与环境分组即可, 不阻断回测;
            # 与策略回测 clamp_formal_start_for_regime 的「首日让渡」同口径。
            # 内部缺口 (次日 T-1 缺环境) 仍 fail-closed 报错。
            first_day_boundary_ok=True,
        )
        ic_by_date = {
            str(row["date"])[:10]: float(row["ic"])
            for row in ic_df.iter_rows(named=True)
        }
        grouped: dict[str, dict[str, list[float]]] = {}
        for label, point in zip(labels, aligned, strict=True):
            if label not in formal_labels or point is None:
                continue
            state, score = point
            bucket = grouped.setdefault(
                three_level_regime(state),
                {"scores": [], "ics": [], "dates": []},
            )
            bucket["scores"].append(score)
            bucket["dates"].append(label)
            if label in ic_by_date:
                bucket["ics"].append(ic_by_date[label])

        order = {"strong": 0, "range": 1, "weak": 2}
        result: list[dict] = []
        for state in sorted(grouped, key=lambda value: (order.get(value, 99), value)):
            values = np.asarray(grouped[state]["ics"], dtype=np.float64)
            scores = np.asarray(grouped[state]["scores"], dtype=np.float64)
            mean = float(np.mean(values)) if values.size else None
            std = float(np.std(values)) if values.size else None
            result.append({
                "state": state,
                "ic_mean": round(mean, 4) if mean is not None else None,
                "ir": (
                    round(mean / std, 4)
                    if mean is not None and std is not None and std > 1e-8
                    else None
                ),
                "win_rate": round(float(np.mean(values > 0)), 4) if values.size else None,
                "mean_score": round(float(np.mean(scores)), 2),
                "n_dates": len(grouped[state]["dates"]),
                "n_ic_dates": int(values.size),
            })
        return result

    # ── 调仓期收益 ──

    @staticmethod
    def _calc_period_return(panel: pl.DataFrame, rebalance: str) -> pl.DataFrame:
        """计算到下个调仓日的收益。

        weekly: 下个周调仓日 close / 今日 close - 1
        monthly: 下个月调仓日 close / 今日 close - 1
        只在调仓日标记行有效，其他行为 null。
        """
        all_dates = sorted(panel["date"].unique().to_list())
        if rebalance == "weekly":
            rebalance_dates = set()
            seen_weeks: set[tuple[int, int]] = set()
            for current_date in all_dates:
                normalized_date = (
                    current_date
                    if hasattr(current_date, "isocalendar")
                    else date.fromisoformat(str(current_date)[:10])
                )
                iso_year, iso_week, _ = normalized_date.isocalendar()
                week = (iso_year, iso_week)
                if week not in seen_weeks:
                    seen_weeks.add(week)
                    rebalance_dates.add(current_date)
        else:  # monthly
            # 调仓日 = 每月首个交易日
            seen_months: set[str] = set()
            rebalance_dates = set()
            for d in sorted(all_dates):
                m = str(d)[:7]  # "YYYY-MM"
                if m not in seen_months:
                    seen_months.add(m)
                    rebalance_dates.add(d)

        if not rebalance_dates:
            panel = panel.with_columns(pl.lit(None).cast(pl.Float64).alias("_next_return"))
            return panel

        # 对每个调仓日，找到下一个调仓日 (仅在 unique 日期上做, 成本极低)
        sorted_rebalance = sorted(rebalance_dates)
        reb_dates: list = []
        next_dates: list = []
        for i, d in enumerate(sorted_rebalance):
            if i + 1 < len(sorted_rebalance):
                reb_dates.append(d)
                next_dates.append(sorted_rebalance[i + 1])
            # 最后一个调仓日没有下一个，不计算收益

        if not reb_dates:
            panel = panel.with_columns(pl.lit(None).cast(pl.Float64).alias("_next_return"))
            return panel

        panel = panel.sort(["symbol", "date"])
        date_dtype = panel.schema["date"]

        # 调仓日 → 下一调仓日 的映射表 (向量化 JOIN, 替代 Python 逐行 price_map 循环)
        rebal_df = pl.DataFrame(
            {"date": reb_dates, "_next_reb_date": next_dates}
        ).with_columns(
            pl.col("date").cast(date_dtype),
            pl.col("_next_reb_date").cast(date_dtype),
        )

        # (symbol, 下一调仓日) → 该日 close 的查找表 (等价于原 price_map, 重复取 last)
        price_lookup = (
            panel.select(
                pl.col("symbol"),
                pl.col("date").alias("_next_reb_date"),
                pl.col("close").alias("_next_close"),
            )
            .unique(subset=["symbol", "_next_reb_date"], keep="last")
        )

        # 只在调仓日标记行有效: 下一调仓日该股 close / 当日 close - 1; 缺价或非调仓日为 null
        panel = (
            panel.join(rebal_df, on="date", how="left")
            .join(price_lookup, on=["symbol", "_next_reb_date"], how="left")
            .with_columns(
                pl.when(
                    pl.col("_next_reb_date").is_not_null()
                    & pl.col("_next_close").is_not_null()
                    & (pl.col("close") > 0)
                )
                .then(pl.col("_next_close") / pl.col("close") - 1.0)
                .otherwise(None)
                .cast(pl.Float64)
                .alias("_next_return")
            )
            .drop(["_next_reb_date", "_next_close"])
            .sort(["symbol", "date"])
        )
        return panel

    # ── 分组 ──

    @staticmethod
    def _add_groups(panel: pl.DataFrame, factor_col: str, n_groups: int) -> pl.DataFrame:
        """Tie-aware cross-sectional buckets; equal factor values never split."""
        return (
            panel.with_columns(
                pl.col(factor_col).rank(method="average").over("date").alias("_factor_rank"),
                pl.len().over("date").alias("_factor_count"),
            )
            .with_columns(
                (
                    pl.lit("Q")
                    + (
                        (
                            (pl.col("_factor_rank") - 1.0)
                            * n_groups
                            / pl.col("_factor_count")
                        )
                        .floor()
                        .cast(pl.Int64)
                        + 1
                    )
                    .clip(1, n_groups)
                    .cast(pl.Utf8)
                )
                .alias("_group"),
                (
                    pl.col("_factor_rank")
                    - (pl.col("_factor_count") + 1) / 2.0
                )
                .abs()
                .add(0.5)
                .alias("_factor_strength"),
            )
            .drop(["_factor_rank", "_factor_count"])
        )

    @staticmethod
    def _group_sort_key(group: str) -> int:
        if group.startswith("Q"):
            try:
                return int(group[1:])
            except ValueError:
                pass
        return 0

    # ── 分组净值 ──

    @staticmethod
    def _round_nav(group_nav: list[dict]) -> list[dict]:
        return [
            {
                key: value if key == "date" else round(float(value), 4)
                for key, value in row.items()
            }
            for row in group_nav
        ]

    @staticmethod
    def _round_trip_cost(config: FactorConfig) -> float:
        commission = (
            config.commission_pct
            if config.commission_pct is not None
            else config.fees_pct
        )
        stamp_tax = config.stamp_tax_pct or 0.0
        slippage = config.slippage_bps / 10_000.0
        return 2.0 * commission + stamp_tax + 2.0 * slippage

    @staticmethod
    def _calc_group_nav(panel: pl.DataFrame, config: FactorConfig) -> list[dict]:
        """Calculate group NAV with the configured cross-sectional weighting."""
        eligible = panel.filter(
            pl.col("_next_return").is_not_null() & pl.col("_group").is_not_null()
        )
        if config.weight == "factor_weight":
            group_ret = (
                eligible.with_columns(
                    pl.when(pl.col("_factor_strength") > 0)
                    .then(pl.col("_factor_strength"))
                    .otherwise(1.0)
                    .alias("_weight")
                )
                .group_by(["date", "_group"])
                .agg(
                    (
                        (pl.col("_next_return") * pl.col("_weight")).sum()
                        / pl.col("_weight").sum()
                    ).alias("group_return")
                )
            )
        else:
            group_ret = eligible.group_by(["date", "_group"]).agg(
                pl.col("_next_return").mean().alias("group_return")
            )
        group_ret = group_ret.with_columns(
            (pl.col("group_return") - FactorBacktestService._round_trip_cost(config))
            .alias("group_return")
        )

        pivot = group_ret.pivot(
            index="date",
            on="_group",
            values="group_return",
        ).sort("date")
        if pivot.is_empty():
            return []

        group_cols = sorted(
            [column for column in pivot.columns if column != "date"],
            key=FactorBacktestService._group_sort_key,
        )
        nav_df = pivot.with_columns(
            [(1.0 + pl.col(column).fill_null(0.0)).cum_prod().alias(column) for column in group_cols]
        )
        result: list[dict] = []
        for row in nav_df.iter_rows(named=True):
            entry: dict = {"date": str(row["date"])[:10]}
            for column in group_cols:
                entry[column] = float(row[column])
            result.append(entry)
        return result

    @staticmethod
    def _calc_turnover(panel: pl.DataFrame, config: FactorConfig) -> float | None:
        eligible = panel.filter(
            pl.col("_next_return").is_not_null() & pl.col("_group").is_not_null()
        )
        if eligible.is_empty():
            return None
        groups = sorted(
            eligible["_group"].unique().to_list(),
            key=FactorBacktestService._group_sort_key,
        )
        if not groups:
            return None
        top_group = groups[-1]
        weights = eligible.filter(pl.col("_group") == top_group)
        if config.weight == "factor_weight":
            weights = weights.with_columns(
                pl.when(pl.col("_factor_strength") > 0)
                .then(pl.col("_factor_strength"))
                .otherwise(1.0)
                .alias("_raw_weight")
            )
        else:
            weights = weights.with_columns(pl.lit(1.0).alias("_raw_weight"))
        weights = weights.with_columns(
            (pl.col("_raw_weight") / pl.col("_raw_weight").sum().over("date"))
            .alias("_weight")
        )

        weights = weights.select(["date", "symbol", "_weight"]).sort(
            "date", maintain_order=True
        )
        prev_map: dict[str, float] | None = None
        cur_map: dict[str, float] = {}
        cur_date: object = object()
        turnovers: list[float] = []
        n_dates = 0
        for d, sym, w in weights.iter_rows():
            if d != cur_date:
                if cur_map:
                    if prev_map is not None:
                        symbols = prev_map.keys() | cur_map.keys()
                        turnovers.append(
                            0.5 * sum(abs(cur_map.get(s, 0.0) - prev_map.get(s, 0.0)) for s in symbols)
                        )
                    prev_map = cur_map
                    cur_map = {}
                cur_date = d
                n_dates += 1
            cur_map[str(sym)] = float(w)
        if cur_map and prev_map is not None:
            symbols = prev_map.keys() | cur_map.keys()
            turnovers.append(
                0.5 * sum(abs(cur_map.get(s, 0.0) - prev_map.get(s, 0.0)) for s in symbols)
            )
        if n_dates < 2:
            return 0.0
        return float(np.mean(turnovers))

    # ── 分组统计 ──

    @staticmethod
    def _calc_group_stats(
        group_nav: list[dict], start: date, end: date,
        rebalance: str = "monthly",
    ) -> list[dict]:
        if not group_nav:
            return []

        group_cols = sorted(
            [k for k in group_nav[0] if k != "date"],
            key=FactorBacktestService._group_sort_key,
        )
        n_days = max((end - start).days, 1)
        years = n_days / 365.25
        # 夏普 — 年化系数必须匹配 group_nav 的调仓频率 (每个净值点 = 一个调仓周期收益);
        # 周/月频收益若乘 √252 会把 Sharpe 高估 √(252/期数) 倍 (月频 ≈4.6x, 周频 ≈2.2x)。
        _ann = {"daily": 252, "weekly": 52, "monthly": 12}.get(rebalance, 252)

        stats = []
        for i, c in enumerate(group_cols):
            values = [r[c] for r in group_nav if r.get(c) is not None]
            if not values:
                continue
            arr = np.asarray(values, dtype=np.float64)
            last = float(arr[-1])
            total_return = last - 1.0
            annual_return = last ** (1 / max(years, 0.01)) - 1 if last > 0 else 0.0

            # 最大回撤 (向量化): 峰值 = max(1.0, 历史最高), 与原 peak 初值 1.0 的逐行 max 一致
            peak = np.maximum(np.maximum.accumulate(arr), 1.0)
            max_dd = float(np.min((arr - peak) / peak))

            # 周期收益序列 (向量化): nav[t]/nav[t-1] - 1, 仅保留 nav[t-1] > 0 的样本
            prev = arr[:-1]
            with np.errstate(divide="ignore", invalid="ignore"):
                rets = arr[1:] / prev - 1.0
            rets = rets[prev > 0]
            if rets.size:
                # 样本标准差 (ddof=1), 与 engine 的 Sharpe 口径一致
                std = float(np.std(rets, ddof=1))
                sharpe = float(np.mean(rets) / std) * np.sqrt(_ann) if std > 0 else 0.0
                win_rate = float(np.mean(rets > 0))
            else:
                sharpe = 0.0
                win_rate = 0.0

            stats.append({
                "group": i + 1,
                "label": c,
                "total_return": round(total_return, 4),
                "annual_return": round(annual_return, 4),
                "max_drawdown": round(max_dd, 4),
                "sharpe": round(sharpe, 2),
                "win_rate": round(win_rate, 4),
            })

        return stats

    # ── 多空组合 ──

    @staticmethod
    def _calc_long_short(
        group_nav: list[dict], config: FactorConfig,
    ) -> tuple[list[dict], dict]:
        """多空组合: 做多最高组 + 做空最低组。"""
        if not group_nav:
            return [], {}

        group_cols = sorted(
            [k for k in group_nav[0] if k != "date"],
            key=FactorBacktestService._group_sort_key,
        )
        if len(group_cols) < 2:
            return [], {}

        top_col = group_cols[-1]  # Q5 (最高)
        bottom_col = group_cols[0]  # Q1 (最低)

        # 向量化: 各组净值 (null 视为 1.0), 前置 1.0 作为初值 prev_top/prev_bot,
        # 等价于原逐行 prev_top/prev_bot 初始 1.0 的累乘逻辑。
        top = np.array(
            [r[top_col] if r.get(top_col) is not None else 1.0 for r in group_nav],
            dtype=np.float64,
        )
        bot = np.array(
            [r[bottom_col] if r.get(bottom_col) is not None else 1.0 for r in group_nav],
            dtype=np.float64,
        )
        prev_top = np.concatenate(([1.0], top[:-1]))
        prev_bot = np.concatenate(([1.0], bot[:-1]))

        # 分组收益; prev <= 0 时按原逻辑置 0 (做多 top, 做空 bottom = 取反)
        with np.errstate(divide="ignore", invalid="ignore"):
            top_ret = np.where(prev_top > 0, top / prev_top - 1.0, 0.0)
            bot_ret = np.where(prev_bot > 0, bot / prev_bot - 1.0, 0.0)
        ls_ret = (
            (top_ret - bot_ret) / 2.0
            - FactorBacktestService._round_trip_cost(config)
        )  # 50/50 理论多空两腿
        ls_value = np.cumprod(1.0 + ls_ret)

        # 最大回撤: 峰值 = max(1.0, 历史最高), 与原 peak 初值 1.0 一致
        peak = np.maximum(np.maximum.accumulate(ls_value), 1.0)
        max_dd = float(np.min((ls_value - peak) / peak))

        ann_factor = {"daily": 252, "weekly": 52, "monthly": 12}.get(
            config.rebalance,
            252,
        )
        ls_std = float(np.std(ls_ret, ddof=1))  # 样本标准差, 与 engine 口径一致
        sharpe = (
            float(np.mean(ls_ret) / ls_std) * np.sqrt(ann_factor)
            if ls_std > 1e-8
            else 0.0
        )
        ls_nav = [
            {"date": group_nav[k]["date"], "value": round(float(ls_value[k]), 4)}
            for k in range(len(group_nav))
        ]
        ls_stats = {
            "total_return": round(float(ls_value[-1]) - 1.0, 4),
            "max_drawdown": round(max_dd, 4),
            "sharpe": round(sharpe, 4),
            "top_group": top_col,
            "bottom_group": bottom_col,
            "portfolio_type": "theoretical_factor_spread",
            "executable_short": False,
        }

        return ls_nav, ls_stats

    @staticmethod
    def _config_to_dict(c: FactorConfig) -> dict:
        return {
            "factor_name": c.factor_name,
            "symbols": c.symbols,
            "start": str(c.start),
            "end": str(c.end),
            "n_groups": c.n_groups,
            "rebalance": c.rebalance,
            "weight": c.weight,
            "fees_pct": c.fees_pct,
            "commission_pct": c.commission_pct,
            "stamp_tax_pct": c.stamp_tax_pct,
            "slippage_bps": c.slippage_bps,
            "asset_type": c.asset_type,
            "hs300": c.hs300,
            "hs300_scope": "current_official" if c.hs300 else None,
        }

    @staticmethod
    def _batch_config_to_dict(c: FactorBatchConfig, factor_names: list[str]) -> dict:
        return {
            "factor_names": factor_names,
            "symbols": c.symbols,
            "start": str(c.start),
            "end": str(c.end),
            "n_groups": c.n_groups,
            "rebalance": c.rebalance,
            "weight": c.weight,
            "fees_pct": c.fees_pct,
            "commission_pct": c.commission_pct,
            "stamp_tax_pct": c.stamp_tax_pct,
            "slippage_bps": c.slippage_bps,
            "asset_type": c.asset_type,
            "hs300": c.hs300,
            "hs300_scope": "current_official" if c.hs300 else None,
        }
