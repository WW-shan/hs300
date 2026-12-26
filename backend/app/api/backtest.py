"""回测 API — 信号回测 + 因子回测 + 策略回测。"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import threading
import time
import weakref
from dataclasses import asdict
from datetime import date, timedelta
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field, PositiveInt, TypeAdapter, ValidationError, model_validator
from tivelo_contracts.base import Digest

from app.api.auth import COOKIE_NAME
from app.backtest.entry_inputs import EntryFilters
from app.backtest.price_basis import BacktestPriceBasis
from app.config import settings
from app.enriched_generation import EnrichedGenerationUnavailableError, get_enriched_generation
from app.market_time import cn_today
from app.services.backtest import BacktestConfig, BacktestService
from app.services.daily_health import DailyIntegrityError
from app.services.engine_jobs.daily_snapshot import DailySnapshotRef
from app.services.workload import admit_request, workload

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/backtest", tags=["backtest"])

FACTOR_DEFAULT_DAYS = 180
STRATEGY_DEFAULT_DAYS = 365 * 3
BACKTEST_MAX_SERVER_DAYS = 186
FACTOR_MAX_SYMBOLS = 1000
_SSE_KEEPALIVE_TICKS = 30  # 30 * 0.5s = 15s 无新进度时发送 SSE 注释保活
_LOW_MEMORY_QUEUE_TIMEOUT_S = 600.0
BACKTEST_SERVER_GUARD_MESSAGE = (
    "当前服务器内存约 1.8GB，回测区间最多支持 6 个月；"
    "更长周期容易触发 OOM，建议在 8GB 以上内存环境或本机运行。"
)


def _request_data_dir(request: Request) -> Path:
    repo = getattr(request.app.state, "repo", None)
    return Path(getattr(getattr(repo, "store", None), "data_dir", None) or settings.data_dir)


def _get_engine(request: Request):
    """获取或创建 BacktestEngine (单例，PanelCache 跨请求生效)。"""
    from app.backtest.engine import BacktestEngine
    engine = getattr(request.app.state, "backtest_engine", None)
    if engine is None:
        engine = BacktestEngine(request.app.state.repo)
        request.app.state.backtest_engine = engine
    return engine


def _strategy_worker_slot_kind():
    """Serialize spawned backtest workers inside <2.5 GiB cgroup/host budgets."""
    from app.services.memory_budget import is_low_memory_budget

    return "exclusive" if is_low_memory_budget() else "normal"


def _strategy_worker_slot_timeout() -> float | None:
    """Allow longer queue waits on low-memory hosts where 1-thread 9-year runs take 2--5 min."""
    from app.services.memory_budget import is_low_memory_budget

    return _LOW_MEMORY_QUEUE_TIMEOUT_S if is_low_memory_budget() else None


def _effective_opt_matrix_cache_mb(configured_mb: int) -> int:
    """Clamp optimizer/walk-forward MatrixComputeCache budget on <2.5 GiB hosts."""
    from app.services.memory_budget import is_low_memory_budget

    mb = int(configured_mb)
    if is_low_memory_budget():
        return max(8, min(mb, int(settings.backtest_matrix_cache_max_mb), 32))
    return mb


def _release_low_memory_parent_caches(app_state, *, clear_panel_cache: bool) -> None:
    """Drop evictable parent-process caches before heavy backtest execution on <2.5 GiB hosts."""
    import contextlib

    from app.services.memory_budget import is_low_memory_budget, trim_native_heap

    if not is_low_memory_budget():
        return
    if clear_panel_cache and app_state is not None:
        bt_engine = getattr(app_state, "backtest_engine", None)
        if bt_engine is not None and hasattr(bt_engine, "clear_panel_cache"):
            bt_engine.clear_panel_cache()
    if app_state is not None:
        repo = getattr(app_state, "repo", None)
        if repo is not None:
            if hasattr(repo, "_drop_history_slices"):
                repo._drop_history_slices()
            if clear_panel_cache:
                repo._enriched_history_cache = None
                repo._enriched_history_snapshot = None
                repo._enriched_history_start = None
        strat_engine = getattr(app_state, "strategy_engine", None)
        lock = getattr(strat_engine, "_realtime_matrix_lock", None)
        if strat_engine is not None and lock is not None:
            with lock:
                strat_engine._realtime_matrices.clear()
                strat_engine._shared_matrix_cache.clear()
    with contextlib.suppress(Exception):
        from app.services.screener import ScreenerService

        ScreenerService.clear_history_cache()
    with contextlib.suppress(Exception):
        from app.factors import ext_factors
        from app.factors.materialize_cache import clear_memory_cache

        ext_factors._frame_cache.clear()
        clear_memory_cache()
    trim_native_heap()


def _query_bool(value: str) -> bool:
    """Parse the truthy spellings accepted by FastAPI/Pydantic boolean query params."""
    return value.strip().lower() in {"1", "true", "t", "yes", "y", "on"}


def _resolve_start(req: BaseModel, end: date, default_days: int) -> date:
    """未传 start 使用默认区间；显式传 null/空值表示全部历史。"""
    start = req.start
    if start is not None:
        return start
    if "start" in req.model_fields_set:
        return date(1900, 1, 1)
    return _default_start(end, default_days)


def _default_start(end: date, days: int) -> date:
    try:
        return end - timedelta(days=days)
    except OverflowError as exc:
        raise HTTPException(400, "结束日期过早，无法计算默认回测区间") from exc


def _validate_dates(start: date, end: date) -> None:
    if start > end:
        raise HTTPException(400, "开始日期不能晚于结束日期")


def _guard_server_backtest_range(start: date, end: date):
    _validate_dates(start, end)
    if not settings.backtest_range_guard:
        return
    days = (end - start).days + 1
    if days > BACKTEST_MAX_SERVER_DAYS:
        raise HTTPException(status_code=400, detail=BACKTEST_SERVER_GUARD_MESSAGE)


# ================================================================
# 状态
# ================================================================

@router.get("/status")
def status():
    """前端可用此接口判断回测页是否要灰显。"""
    return {"available": True}


# ================================================================
# 信号回测 (现有接口，保持不变)
# ================================================================

# HTTP 与 SSE 共用资金和费率约束。百分比使用小数，滑点使用基点。
_FeeRate = Annotated[float, Field(ge=0, lt=1, allow_inf_nan=False)]
_SlippageBps = Annotated[float, Field(ge=0, lt=10_000, allow_inf_nan=False)]
_Exposure = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]
_Capital = Annotated[float, Field(gt=0, allow_inf_nan=False)]


def _check_json_numbers(field: str, value: object) -> None:
    if value is not None:
        try:
            # Python 调用方还可能传递已经解析的 date 和快照模型。
            json.dumps(value, allow_nan=False, default=str)
        except (ValueError, RecursionError) as exc:
            raise HTTPException(400, f"{field} 必须是有效的 JSON 对象，数值必须有限") from exc


class _BacktestInput(BaseModel):
    @model_validator(mode="before")
    @classmethod
    def _validate_json_numbers(cls, data):
        # 先于字段校验拦截原始非有限数。否则 FastAPI 的 422 响应也会因回显原值而序列化失败。
        _check_json_numbers("回测请求", data)
        return data


class BacktestRequest(_BacktestInput):
    symbols: list[str] = Field(..., min_length=1)
    start: date | None = None
    end: date | None = None
    entries: list[str] = []
    exits: list[str] = []
    stop_loss_pct: float | None = Field(default=None, allow_inf_nan=False)
    max_hold_days: int | None = None
    fees_pct: _FeeRate = 0.0002
    slippage_bps: _SlippageBps = 5
    matching: Literal["close_t", "open_t", "open_t+1"] = "close_t"
    asset_type: str = "stock"


@router.post("/run")
def run(req: BacktestRequest, request: Request):
    """信号回测 — 现有接口，向后兼容。"""
    repo = request.app.state.repo
    svc = BacktestService(repo)
    end = req.end or cn_today()
    # 保留本地三年默认值，开启区间保护时与策略、因子端点采用相同的短窗口。
    default_days = FACTOR_DEFAULT_DAYS if settings.backtest_range_guard else STRATEGY_DEFAULT_DAYS
    start = req.start or _default_start(end, default_days)
    _guard_server_backtest_range(start, end)

    cfg = BacktestConfig(
        symbols=req.symbols,
        start=start,
        end=end,
        entries=req.entries,
        exits=req.exits,
        stop_loss_pct=req.stop_loss_pct,
        max_hold_days=req.max_hold_days,
        fees_pct=req.fees_pct,
        slippage_bps=req.slippage_bps,
        matching=req.matching,
        asset_type=req.asset_type,
    )
    admit_request(request, COOKIE_NAME)
    from app.services.heavy_job_limiter import shared_heavy_job_limiter
    from app.services.memory_budget import is_low_memory_budget, trim_native_heap

    if shared_heavy_job_limiter.in_use == 0:
        _release_low_memory_parent_caches(request.app.state, clear_panel_cache=True)
    data_dir = _request_data_dir(request)
    revisions = _capture_backtest_revisions(data_dir)
    try:
        result = svc.run(cfg)
    finally:
        if is_low_memory_budget():
            trim_native_heap()
    return _stamp_backtest_revisions(result, data_dir, revisions)


# ================================================================
# 因子回测
# ================================================================

class FactorColumnsResponse(BaseModel):
    columns: list[dict]


@router.get("/factor/columns")
def factor_columns(request: Request):
    """返回可用的因子列列表 (含运行期注册的自定义/复合因子)。"""
    from app.factors import store
    from app.factors.registry import factor_columns_view

    archived = {item["id"]: item.get("archived") is True
                for item in store.load_all(request.app.state.repo.store.data_dir)}
    return {"columns": [{**item, "archived": archived.get(item["id"], False)}
                        for item in factor_columns_view()]}


def _requested_symbols(symbols: list[str] | str | None, hs300: bool) -> list[str] | None:
    """省略股票池代表使用默认范围。显式空交集不能扩大成整个当前名单。"""
    if isinstance(symbols, str):
        symbols = [s.strip() for s in symbols.split(",") if s.strip()]
    if hs300 and symbols is not None and not any(s.strip() for s in symbols):
        raise HTTPException(422, "指定股票池为空，使用全部当前成分时请省略 symbols")
    return symbols or None


class FactorBacktestRequest(_BacktestInput):
    factor_name: str = Field(..., min_length=1, max_length=64)
    symbols: list[str] | None = None
    start: date | None = None
    end: date | None = None
    n_groups: int = Field(5, ge=2, le=10)
    rebalance: Literal["daily", "weekly", "monthly"] = "monthly"
    weight: Literal["equal", "factor_weight"] = "equal"
    fees_pct: _FeeRate = 0.0002
    commission_pct: _FeeRate | None = None
    stamp_tax_pct: _FeeRate | None = None
    slippage_bps: _SlippageBps = 5.0
    asset_type: str = "stock"
    hs300: bool = False


@router.post("/factor/run")
def factor_run(req: FactorBacktestRequest, request: Request):
    """因子回测 — IC/IR 分析 + 分层回测。"""
    from app.backtest.factor import FactorBacktestService, FactorConfig
    from app.factors.registry import missing_factor_ids

    invalid = missing_factor_ids([req.factor_name])
    if invalid:
        raise HTTPException(status_code=400, detail=f"不支持的因子: {', '.join(invalid)}")

    engine = _get_engine(request)
    svc = FactorBacktestService(engine)

    end = req.end or cn_today()
    start = _resolve_start(req, end, FACTOR_DEFAULT_DAYS)
    _guard_server_backtest_range(start, end)
    symbols = _requested_symbols(req.symbols, req.hs300)
    if symbols is not None and len(symbols) > FACTOR_MAX_SYMBOLS:
        raise HTTPException(
            status_code=400,
            detail=f"指定标的最多支持 {FACTOR_MAX_SYMBOLS} 只，请缩小标的范围。",
        )

    cfg = FactorConfig(
        factor_name=req.factor_name,
        symbols=symbols,
        start=start,
        end=end,
        n_groups=req.n_groups,
        rebalance=req.rebalance,
        weight=req.weight,
        fees_pct=req.fees_pct,
        commission_pct=req.commission_pct,
        stamp_tax_pct=req.stamp_tax_pct,
        slippage_bps=req.slippage_bps,
        asset_type=req.asset_type,
        hs300=req.hs300,
    )
    try:
        admit_request(request, COOKIE_NAME)
        _release_low_memory_parent_caches(request.app.state, clear_panel_cache=False)
        data_dir = _request_data_dir(request)
        revisions = _capture_backtest_revisions(data_dir)
        result = svc.run(cfg)
    except DailyIntegrityError:
        raise
    except EnrichedGenerationUnavailableError as exc:
        # 盘中实时刷新换新 generation, 重试后仍撞上发布 (api/mining.py 同款映射)
        raise HTTPException(
            status_code=400,
            detail="行情数据正在更新(盘中实时刷新), 请稍后重试",
        ) from exc
    finally:
        from app.services.memory_budget import is_low_memory_budget, trim_native_heap

        if is_low_memory_budget():
            trim_native_heap()
    return _stamp_backtest_revisions(result, data_dir, revisions)


class FactorBatchRequest(_BacktestInput):
    factor_names: list[str] = Field(..., min_length=1, max_length=128)  # 目录增长上限，给未来因子和自定义余量留空间
    symbols: list[str] | None = None
    start: date | None = None
    end: date | None = None
    n_groups: int = Field(5, ge=2, le=10)
    rebalance: Literal["daily", "weekly", "monthly"] = "monthly"
    weight: Literal["equal", "factor_weight"] = "equal"
    fees_pct: _FeeRate = 0.0002
    commission_pct: _FeeRate | None = None
    stamp_tax_pct: _FeeRate | None = None
    slippage_bps: _SlippageBps = 5.0
    asset_type: str = "stock"
    hs300: bool = False


@router.post("/factor/batch")
def factor_batch(req: FactorBatchRequest, request: Request):
    """批量筛选因子, 同一批次只加载并计算一次数据面板。"""
    from app.backtest.factor import (
        FactorBacktestService,
        FactorBatchConfig,
    )
    from app.factors.registry import missing_factor_ids

    factor_names = list(dict.fromkeys(req.factor_names))
    invalid = missing_factor_ids(factor_names)
    if invalid:
        raise HTTPException(status_code=400, detail=f"不支持的因子: {', '.join(invalid)}")

    end = req.end or cn_today()
    start = _resolve_start(req, end, FACTOR_DEFAULT_DAYS)
    _guard_server_backtest_range(start, end)
    symbols = _requested_symbols(req.symbols, req.hs300)
    if symbols is not None and len(symbols) > FACTOR_MAX_SYMBOLS:
        raise HTTPException(
            status_code=400,
            detail=f"指定标的最多支持 {FACTOR_MAX_SYMBOLS} 只, 请缩小标的范围。",
        )

    svc = FactorBacktestService(_get_engine(request))
    try:
        admit_request(request, COOKIE_NAME)
        _release_low_memory_parent_caches(request.app.state, clear_panel_cache=False)
        data_dir = _request_data_dir(request)
        revisions = _capture_backtest_revisions(data_dir)
        result = svc.run_batch(FactorBatchConfig(
            factor_names=factor_names,
            symbols=symbols,
            start=start,
            end=end,
            n_groups=req.n_groups,
            rebalance=req.rebalance,
            weight=req.weight,
            fees_pct=req.fees_pct,
            commission_pct=req.commission_pct,
            stamp_tax_pct=req.stamp_tax_pct,
            slippage_bps=req.slippage_bps,
            asset_type=req.asset_type,
            hs300=req.hs300,
        ))
    except DailyIntegrityError:
        raise
    except EnrichedGenerationUnavailableError as exc:
        raise HTTPException(
            status_code=400,
            detail="行情数据正在更新(盘中实时刷新), 请稍后重试",
        ) from exc
    finally:
        from app.services.memory_budget import is_low_memory_budget, trim_native_heap

        if is_low_memory_budget():
            trim_native_heap()
    return _stamp_backtest_revisions(result, data_dir, revisions)


# ================================================================
# 研究候选方案
# ================================================================

class CandidateCreateRequest(_BacktestInput):
    kind: Literal["factor", "strategy"]
    name: str = Field(..., min_length=1, max_length=80)
    source_id: str = Field(..., min_length=1, max_length=120)
    config: dict = Field(default_factory=dict)
    metrics: dict = Field(default_factory=dict)
    data_as_of: date | None = None
    status: Literal["pending", "validated", "rejected"] = "pending"


class CandidateUpdateRequest(_BacktestInput):
    name: str | None = Field(None, min_length=1, max_length=80)
    status: Literal["pending", "validated", "rejected"] | None = None


def _candidate_store():
    from app.backtest.candidates import CandidateStore

    return CandidateStore(settings.data_dir)


def _candidate_error(exc: Exception) -> HTTPException:
    from app.backtest.candidates import CandidateValidationError

    status_code = 400 if isinstance(exc, CandidateValidationError) else 500
    return HTTPException(status_code=status_code, detail=str(exc))


@router.get("/candidates")
def candidates_list():
    try:
        return {"items": _candidate_store().list()}
    except Exception as exc:
        raise _candidate_error(exc) from exc


@router.post("/candidates")
def candidate_create(req: CandidateCreateRequest):
    try:
        return _candidate_store().create(
            kind=req.kind,
            name=req.name,
            source_id=req.source_id,
            config=req.config,
            metrics=req.metrics,
            data_as_of=req.data_as_of.isoformat() if req.data_as_of else None,
            status=req.status,
        )
    except Exception as exc:
        raise _candidate_error(exc) from exc


@router.patch("/candidates/{candidate_id}")
def candidate_update(candidate_id: str, req: CandidateUpdateRequest):
    if req.name is None and req.status is None:
        raise HTTPException(status_code=400, detail="至少提供一个需要更新的字段")
    try:
        return _candidate_store().update(candidate_id, name=req.name, status=req.status)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="候选方案不存在") from exc
    except Exception as exc:
        raise _candidate_error(exc) from exc


@router.delete("/candidates/{candidate_id}")
def candidate_delete(candidate_id: str):
    try:
        _candidate_store().delete(candidate_id)
        return {"ok": True}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="候选方案不存在") from exc
    except Exception as exc:
        raise _candidate_error(exc) from exc


# ================================================================
# 策略回测
# ================================================================

class StrategyBacktestRequest(_BacktestInput):
    strategy_id: str
    symbols: list[str] | None = None
    start: date | None = None
    end: date | None = None
    params: dict | None = None
    overrides: dict | None = None
    # matching 向后兼容; 显式传 entry_fill/exit_fill 时以二者为准。
    matching: Literal["close_t", "open_t", "open_t+1"] = "open_t+1"
    entry_fill: Literal["close_t", "open_t", "open_t+1"] | None = None
    exit_fill: Literal["close_t", "open_t+1", "signal_next_minute"] | None = None
    fees_pct: _FeeRate = 0.0002
    commission_pct: _FeeRate | None = None
    stamp_tax_pct: _FeeRate | None = None
    stamp_tax_schedule: Literal["ashare_statutory"] | None = None
    slippage_bps: _SlippageBps = 5.0
    max_positions: PositiveInt = 10
    max_new_positions_per_day: int | None = Field(default=None, strict=True, ge=0)
    max_exposure_pct: _Exposure = 1.0
    initial_capital: _Capital = 1_000_000.0
    position_sizing: Literal["equal", "score_weight", "policy"] = "equal"
    # 自定义仓位策略: 注册表 id + 请求级参数覆盖 (不存在时 400, 不静默回退)
    position_policy: str | None = None
    position_policy_params: dict[str, float | int | bool | str] | None = None
    mode: Literal["position", "full"] = "position"
    holding_days: PositiveInt = 5
    asset_type: str = "stock"
    minute_fill: bool = False
    regime_filter: dict | None = None
    hs300: bool = False
    price_basis: BacktestPriceBasis = "qfq"
    snapshot: DailySnapshotRef | None = None
    entry_filters: EntryFilters | None = None
    filter_data_version: Digest | None = None
    audit_future_leak: bool = True


def _etf_minute_start(request: Request, strategy_id: str, end: date) -> date | None:
    """只在未给出起点时使用基金分钟分区，避免从股票日线推断可回测区间。"""
    engine = getattr(request.app.state, "strategy_engine", None)
    if engine is None:
        return None
    try:
        strategy = engine.get(strategy_id)
    except ValueError:
        return None
    if strategy is None or strategy.execution_backend != "minute_filter":
        return None
    dates = request.app.state.repo.list_minute_dates(date.min, end, "etf")
    if not dates:
        raise HTTPException(400, "回测区间内无 ETF 分钟K数据，请先同步 ETF 分钟K")
    return dates[0]


def _guard_minute_strategy_backtest(
    request: Request, strategy_id: str, start: date, asset_type: str, end: date | None = None,
) -> None:
    """按所选资产检查已落盘的分钟K覆盖范围。"""
    engine = getattr(request.app.state, "strategy_engine", None)
    if engine is None:
        return
    try:
        s = engine.get(strategy_id)
    except ValueError:
        return
    if s is None or s.execution_backend != "minute_filter":
        return
    from app.backtest.strategy import validate_minute_backtest_coverage

    try:
        validate_minute_backtest_coverage(
            s, request.app.state.repo, start, asset_type, end=end,
        )
    except ValueError as exc:
        raise HTTPException(400, detail=str(exc)) from exc


def _guard_snapshot_request(snapshot, start, end, asset_type, price_basis, minute_fill, exit_fill):
    if snapshot is None:
        return
    if not start or not end:
        raise HTTPException(400, "快照回测需要明确的开始和结束日期")
    if asset_type != "stock" or price_basis != "qfq":
        raise HTTPException(400, "此快照支持 A 股前复权日线回测")
    if minute_fill or exit_fill == "signal_next_minute":
        raise HTTPException(400, "日线快照缺少分钟K，请选择日线成交方式")


def _minute_fill_error(
    request: Request, start: date, end: date, asset_type: str, *, current_hs300: bool = False,
) -> str | None:
    """日线成交细化要求同资产的市场交易日均有分钟分区，允许个股停牌。"""
    from app.backtest.strategy import checked_minute_market_days
    from app.data_providers.capability_set import Cap

    if not request.app.state.capabilities.has(Cap.KLINE_MINUTE_BATCH):
        return "分钟K精确回测需要分钟批量数据权限 (kline.minute.batch)"
    if asset_type not in {"stock", "etf"}:
        return "分钟K精确回测仅支持 A 股和 ETF"
    repo = request.app.state.repo
    label = "ETF 分钟K" if asset_type == "etf" else "分钟K"
    if getattr(getattr(repo, "store", None), "data_dir", None) is not None:
        try:
            if checked_minute_market_days(repo, start, end, asset_type, current_hs300=current_hs300):
                return None
        except ValueError as exc:
            return str(exc)

    # 没有可用日线日期轴时，仍保留原有的分钟历史起点提示。
    if asset_type == "etf":
        dates = repo.list_minute_dates(date.min, end, "etf")
        earliest = dates[0] if dates else None
    else:
        earliest = repo.earliest_minute_date()
    if earliest is None or start < earliest:
        coverage = f"最早到 {earliest}" if earliest else "暂无数据"
        return f"本地{label}历史{coverage}，无法覆盖回测起始日 {start}。请先同步数据或缩小回测区间。"
    return None


def _guard_position_policy(position_sizing: str, policy_id: str | None) -> None:
    if position_sizing != "policy":
        return
    from app.backtest import position_policies

    if not policy_id or position_policies.get_policy(settings.data_dir, policy_id) is None:
        raise HTTPException(400, f"仓位策略不存在或不可用: {policy_id!r}")


@router.post("/strategy/run")
def strategy_run(req: StrategyBacktestRequest, request: Request):
    """策略回测 — 复用 StrategyDef 体系做全周期回测。"""
    from app.backtest.strategy import StrategyBacktestConfig
    from app.backtest.worker import BacktestWorkerError, make_worker_task, run_worker_task

    _guard_snapshot_request(
        req.snapshot, req.start, req.end, req.asset_type, req.price_basis, req.minute_fill, req.exit_fill,
    )
    end = req.end or cn_today()
    start = _resolve_start(req, end, FACTOR_DEFAULT_DAYS)
    if req.asset_type == "etf" and not req.start:
        start = _etf_minute_start(request, req.strategy_id, end) or start
    _guard_server_backtest_range(start, end)
    if req.snapshot is None:
        _guard_minute_strategy_backtest(request, req.strategy_id, start, req.asset_type, end)

    if req.minute_fill and (message := _minute_fill_error(request, start, end, req.asset_type, current_hs300=req.hs300)):
        raise HTTPException(400, message)
    _guard_position_policy(req.position_sizing, req.position_policy)
    cfg = StrategyBacktestConfig(
        strategy_id=req.strategy_id,
        symbols=_requested_symbols(req.symbols, req.hs300),
        start=start,
        end=end,
        params=req.params,
        overrides=req.overrides,
        matching=req.matching,
        entry_fill=req.entry_fill,
        exit_fill=req.exit_fill,
        fees_pct=req.fees_pct,
        commission_pct=req.commission_pct,
        stamp_tax_pct=req.stamp_tax_pct,
        stamp_tax_schedule=req.stamp_tax_schedule,
        slippage_bps=req.slippage_bps,
        max_positions=req.max_positions,
        max_new_positions_per_day=req.max_new_positions_per_day,
        max_exposure_pct=req.max_exposure_pct,
        initial_capital=req.initial_capital,
        position_sizing=req.position_sizing,
        position_policy=req.position_policy,
        position_policy_params=req.position_policy_params,
        mode=req.mode,
        holding_days=req.holding_days,
        asset_type=req.asset_type,
        minute_fill=req.minute_fill,
        regime_filter=req.regime_filter,
        hs300=req.hs300,
        price_basis=req.price_basis,
        snapshot=req.snapshot,
        entry_filters=req.entry_filters,
        filter_data_version=req.filter_data_version,
        audit_future_leak=req.audit_future_leak,
    )
    data_dir = _request_data_dir(request)
    task = make_worker_task("backtest", data_dir, cfg)
    from app.services.heavy_job_limiter import shared_heavy_job_limiter

    admit_request(request, COOKIE_NAME)
    if shared_heavy_job_limiter.in_use == 0:
        _release_low_memory_parent_caches(request.app.state, clear_panel_cache=True)
    with shared_heavy_job_limiter.slot(
        _strategy_worker_slot_kind(),
        timeout=_strategy_worker_slot_timeout(),
    ):
        _release_low_memory_parent_caches(request.app.state, clear_panel_cache=True)
        workload.record("backtest.task", "executed")
        revisions = None if req.snapshot else _capture_backtest_revisions(data_dir)
        try:
            result = run_worker_task(task)
        except BacktestWorkerError as exc:
            if exc.code in {"SNAPSHOT_UNAVAILABLE", "ENRICHED_GENERATION_UNAVAILABLE"}:
                raise HTTPException(409, str(exc)) from exc
            raise
        return _stamp_backtest_revisions(result, data_dir, revisions)


# ── SSE 流式回测 (实时进度 + 可取消 + 支持重连) ───────────────────


def _daily_data_revisions(data_dir: Path | None = None) -> dict[str, str]:
    from app.services.daily_health import ASSET_LABELS, revision

    return {asset: revision(data_dir or settings.data_dir, asset) for asset in ASSET_LABELS}


_BacktestRevisions = tuple[dict[str, str], dict[str, str]]


def _capture_backtest_revisions(data_dir: Path) -> _BacktestRevisions:
    daily = _daily_data_revisions(data_dir)
    try:
        enriched = {asset: get_enriched_generation(data_dir, asset) for asset in daily}
    except EnrichedGenerationUnavailableError as exc:
        raise HTTPException(409, "行情数据正在更新，请稍后重试") from exc
    return daily, enriched


def _stamp_backtest_revisions(result, data_dir: Path, revisions: _BacktestRevisions | None) -> dict:
    if revisions is not None and _capture_backtest_revisions(data_dir) != revisions:
        raise HTTPException(409, "日K数据已变更，请重新运行回测")
    return _stamp_result_revisions(result, revisions)


def _stamp_result_revisions(result, revisions: _BacktestRevisions | None) -> dict:
    if revisions is None:
        return _stamp_daily_data(result, {})
    daily, enriched = revisions
    return {**_stamp_daily_data(result, daily), "enriched_data_revisions": enriched}


def _stamp_daily_data(result, revisions=None) -> dict:
    payload = result if isinstance(result, dict) else asdict(result)
    return _json_safe({**payload, "daily_data_revisions": revisions if revisions is not None else _daily_data_revisions()})


@router.get("/strategy/runs/{run_id}/evidence")
def strategy_run_evidence(run_id: str):
    from app.backtest.evidence import load_evidence

    try:
        return load_evidence(settings.data_dir, run_id)
    except FileNotFoundError as exc:
        raise HTTPException(404, detail="该回测没有版本记录，旧结果可重新回测生成") from exc
    except ValueError as exc:
        raise HTTPException(400, detail=str(exc)) from exc
    except OSError as exc:
        raise HTTPException(503, detail="暂时无法读取回测版本记录") from exc


class _BacktestJob:
    """单个回测任务的状态, 存模块级供重连使用。"""
    __slots__ = (
        "__weakref__",
        "cancel_event",
        "data_dir",
        "done",
        "error",
        "expiry_timer",
        "finish_ts",
        "hs300_members",
        "key",
        "progress",
        "request_id",
        "result",
        "revisions",
        "started",
    )

    def __init__(
        self, key: str, *, pinned_daily: bool = False, data_dir: Path | None = None, request_id: str | None = None,
    ):
        self.key = key
        self.hs300_members: frozenset[str] | None = None
        self.cancel_event = threading.Event()
        self.progress: list[dict] = []   # 进度历史 (新连接可回放)
        self.result = None               # 完成后的结果
        self.error: str | None = None
        self.done = False
        self.started = False
        self.expiry_timer = None
        self.finish_ts: float = 0.0
        self.data_dir = Path(data_dir or settings.data_dir)
        self.request_id = request_id
        self.revisions = None if pinned_daily else _capture_backtest_revisions(self.data_dir)


# 模块级任务表: key -> _BacktestJob
_running_jobs: dict[str, _BacktestJob] = {}
_jobs_lock = threading.Lock()
_JOB_TTL = 300  # 完成后保留 5 分钟
_MAX_ACTIVE_JOBS = 32
_MAX_FINISHED_JOBS = 16


def _drop_job(key: str) -> None:
    """Caller holds _jobs_lock; evict timers along with their cache entries."""
    job = _running_jobs.pop(key, None)
    if job is not None and job.expiry_timer is not None:
        job.expiry_timer.cancel()


def _cleanup_stale_jobs(*, check_daily: bool = True):
    """按 TTL 和容量清理。日线修订只影响同一数据目录的普通结果缓存。"""
    now = time.time()
    root = Path(settings.data_dir)
    daily = _daily_data_revisions(root) if check_daily else None
    with _jobs_lock:
        stale = [k for k, j in _running_jobs.items() if j.done and (
            now - j.finish_ts > _JOB_TTL
            or (daily is not None and j.data_dir == root and j.request_id is None
                and j.revisions is not None and j.revisions[0] != daily)
        )]
        for k in stale:
            _drop_job(k)
        completed = sorted((j.finish_ts, k) for k, j in _running_jobs.items() if j.done)
        for _, key in completed[:-_MAX_FINISHED_JOBS]:
            _drop_job(key)


def _prepare_job(
    job_key: str, *, data_dir: Path | None, request_id: str | None, hs300: bool, pinned_daily: bool,
) -> tuple[_BacktestJob, bool]:
    """只准备输入，不占用队列。连接在读取版本时取消也不会留下无人启动的任务。"""
    root = Path(data_dir or settings.data_dir)
    # 正在运行的任务及同 ID 重连使用原始输入。发布期间也允许订阅已有任务。
    with _jobs_lock:
        job = _running_jobs.get(job_key)
        if job is not None and job.data_dir == root and (
            not job.done or (request_id is not None and not job.cancel_event.is_set())
        ):
            workload.record("backtest.task", "cache_hit" if job.done else "shared")
            return job, False

    # 读取版本和成分缓存涉及磁盘 I/O，必须在任务表锁之外完成，入锁后复查同 key。
    candidate = _BacktestJob(job_key, pinned_daily=pinned_daily, data_dir=root, request_id=request_id)
    if hs300:
        from app.hs300.current import read_cached_members

        cached = read_cached_members(root / "hs300" / "current_members.json")
        candidate.hs300_members = frozenset(cached.symbols) if cached else None
    return candidate, True


def _acquire_or_evict_job(
    job_key: str, *, force: bool, on_submit=None, pinned_daily: bool = False, hs300: bool = False,
    data_dir: Path | None = None, request_id: str | None = None,
    prepared: tuple[_BacktestJob, bool] | None = None,
) -> tuple[_BacktestJob, bool]:
    """获取或创建任务, 返回 (job, is_new)。

    force 强制重跑: 同 key 已完成任务 (5 分钟 TTL 内) 直接丢弃重建, 不回放旧
    结果/旧报错 — force 任务自己的结果同样进任务缓存, 不丢弃的话 TTL 内重复
    强制重跑只是重放上一次。运行中的任务仍允许订阅 (重连/取消按同 key 对齐,
    语义不变)。携带 request_id 时同 key 表示重连，新的强制重跑使用新 ID。
    """
    candidate, needs_admission = prepared or _prepare_job(
        job_key, data_dir=data_dir, request_id=request_id, hs300=hs300, pinned_daily=pinned_daily,
    )
    if not needs_admission:
        return candidate, False
    root, members, request_id = candidate.data_dir, candidate.hs300_members, candidate.request_id
    with _jobs_lock:
        job = _running_jobs.get(job_key)
        # request_id 已参与 job_key，同一请求重连时继续使用该任务自己的名单。
        stale_membership = hs300 and request_id is None and (
            members is None or (job is not None and job.hs300_members != members)
        )
        if job is not None and not job.done and job.data_dir != root:
            raise HTTPException(409, "数据目录已变更，请等待原任务结束后重试")
        if job is not None and job.done and (
            job.data_dir != root or job.cancel_event.is_set() or stale_membership
            or (request_id is None and (force or job.revisions != candidate.revisions))
        ):
            job = None
        if job is None:
            if sum(not current.done for current in _running_jobs.values()) >= _MAX_ACTIVE_JOBS:
                from app.services.shared_work import WorkBusyError

                workload.record("backtest.task", "rejected")
                raise WorkBusyError("回测与优化等待队列已满，请稍后重试")
            if on_submit is not None:
                on_submit()
            _drop_job(job_key)
            _running_jobs[job_key] = candidate
            return candidate, True
        workload.record("backtest.task", "cache_hit" if job.done else "shared")
        return job, False


async def _acquire_stream_job(
    request: Request, job_key: str, *, force: bool, hs300: bool,
    pinned_daily: bool = False, request_id: str | None = None,
) -> tuple[_BacktestJob, bool]:
    data_dir = _request_data_dir(request)
    _cleanup_stale_jobs(check_daily=False)
    prepared = await asyncio.to_thread(
        _prepare_job, job_key, data_dir=data_dir, request_id=request_id, hs300=hs300, pinned_daily=pinned_daily,
    )
    return _acquire_or_evict_job(
        job_key, force=force, on_submit=lambda: admit_request(request, COOKIE_NAME), hs300=hs300,
        prepared=prepared,
    )


def _claim_job_start(job: _BacktestJob) -> bool:
    """A disconnected creator must not prevent another subscriber starting the job."""
    with _jobs_lock:
        if job.done or job.started:
            return False
        job.started = True
        return True


def _start_job_thread(job: _BacktestJob, target) -> None:
    try:
        threading.Thread(target=target, daemon=True).start()
    except RuntimeError:
        _finish_job(job, error="无法启动计算任务，请稍后重试")


def _finish_job(job: _BacktestJob, *, result=None, error: str | None = None) -> None:
    """Publish the terminal state and proactively drop the reconnect entry after TTL."""
    finished_at = time.time()
    invalidated = False
    if result is not None and job.revisions is not None:
        try:
            if _capture_backtest_revisions(job.data_dir) != job.revisions:
                error = "日K数据已变更，请重新运行计算"
        except HTTPException as exc:
            error = exc.detail
        except DailyIntegrityError as exc:
            error = str(exc)
        if error:
            result = None
            invalidated = True
    with _jobs_lock:
        # 显式股票池可以是名单子集。若实际回测范围包含新成员，入队时的名单已过期。
        resolved = result.get("resolved_symbols") if isinstance(result, dict) else None
        if resolved and (job.hs300_members is None or not job.hs300_members.issuperset(resolved)):
            job.hs300_members = frozenset(resolved)
        job.result = result
        job.error = error
        job.done = True
        job.finish_ts = finished_at
        if invalidated and job.request_id is None and _running_jobs.get(job.key) is job:
            _drop_job(job.key)
    workload.record("backtest.task", "failed" if error else "completed")

    reference, key = weakref.ref(job), job.key

    def _expire() -> None:
        with _jobs_lock:
            current = _running_jobs.get(key)
            if current is not None and current is reference() and current.done and current.finish_ts == finished_at:
                _running_jobs.pop(key, None)

    timer = threading.Timer(_JOB_TTL, _expire)
    timer.daemon = True
    with _jobs_lock:
        if _running_jobs.get(key) is not job:
            return
        if job.expiry_timer is not None:
            job.expiry_timer.cancel()
        job.expiry_timer = timer
    try:
        timer.start()
    except RuntimeError:
        # 线程耗尽时连过期定时器都可能启动失败。已有订阅仍可读终态，新请求可重试。
        with _jobs_lock:
            if _running_jobs.get(key) is job:
                _drop_job(key)
    _cleanup_stale_jobs(check_daily=False)


_POLICY_PARAMS = TypeAdapter(dict[str, float | int | bool | str])


def _optional_query(value: str | None) -> str | None:
    return (value or "").strip() or None


def _json_object(field: str, raw: str | None) -> dict | None:
    """SSE 与 POST 使用同样的对象形状，入队前拒绝无效参数。"""
    raw = _optional_query(raw)
    if raw is None:
        return None
    try:
        value = json.loads(raw)
        if not isinstance(value, dict):
            raise ValueError
        _check_json_numbers(field, value)
        if field == "position_policy_params":
            return _POLICY_PARAMS.validate_python(value)
        return value
    except (ValueError, RecursionError) as exc:
        raise HTTPException(400, f"{field} 必须是有效的 JSON 对象") from exc


def _optimization_inputs(param_grid: str, params: str | None, overrides: str | None) -> tuple[dict, dict, dict | None]:
    grid = _json_object("param_grid", param_grid)
    if not grid:
        raise HTTPException(400, "param_grid 必须是非空的参数网格对象")
    return grid, _json_object("params", params) or {}, _json_object("overrides", overrides)


def _make_job_key(
    strategy_id: str, symbols: str | None, start: str | None, end: str | None,
    matching: str, entry_fill: str | None, exit_fill: str | None,
    fees_pct: float, slippage_bps: float,
    max_positions: int, max_exposure_pct: float, initial_capital: float, position_sizing: str,
    params: str | None, overrides: str | None,
    mode: str = "position", holding_days: int = 5,
    commission_pct: _FeeRate | None = None, stamp_tax_pct: float | None = None,
    asset_type: str = "stock",
    minute_fill: bool = False,
    regime_filter: str | None = None,
    hs300: bool = False,
    position_policy: str | None = None,
    position_policy_params: str | None = None,
    force: bool = False,
    price_basis: BacktestPriceBasis = "qfq",
    snapshot: str | None = None,
    entry_filters: str | None = None,
    filter_data_version: str | None = None,
    request_id: str | None = None,
    audit_future_leak: bool = True,
    stamp_tax_schedule: str | None = None,
    max_new_positions_per_day: int | None = None,
) -> str:
    raw = f"{strategy_id}|{symbols}|{start}|{end}|{matching}|{entry_fill}|{exit_fill}|{fees_pct}|{slippage_bps}|{max_positions}|{max_exposure_pct}|{initial_capital}|{position_sizing}|{params}|{overrides}|{mode}|{holding_days}|{commission_pct}|{stamp_tax_pct}|{asset_type}|{minute_fill}|{regime_filter}|{hs300}|{position_policy}|{position_policy_params}|force={force}"
    if asset_type == "etf":
        from app.etf_rules import etf_rules

        raw += f"|etf_rules={etf_rules().fingerprint}"
    if price_basis != "qfq":
        raw += f"|price_basis={price_basis}"
    if stamp_tax_schedule:
        raw += f"|stamp_tax_schedule={stamp_tax_schedule}"
    if max_new_positions_per_day is not None:
        raw += f"|max_new_positions_per_day={max_new_positions_per_day}"
    if not audit_future_leak:
        raw += "|audit_future_leak=0"
    if snapshot:
        raw += f"|snapshot={snapshot}"
    if entry_filters or filter_data_version or request_id:
        raw += "|" + json.dumps([entry_filters, filter_data_version, request_id])
    return hashlib.md5(raw.encode()).hexdigest()[:12]


@router.get("/strategy/stream")
async def strategy_stream(
    request: Request,
    strategy_id: str,
    symbols: str | None = None,
    start: str | None = None,
    end: str | None = None,
    matching: Literal["close_t", "open_t", "open_t+1"] = "open_t+1",
    entry_fill: Literal["close_t", "open_t", "open_t+1"] | None = None,
    exit_fill: Literal["close_t", "open_t+1", "signal_next_minute"] | None = None,
    fees_pct: _FeeRate = 0.0002,
    commission_pct: _FeeRate | None = None,
    stamp_tax_pct: _FeeRate | None = None,
    stamp_tax_schedule: Literal["ashare_statutory"] | None = None,
    slippage_bps: _SlippageBps = 5.0,
    max_positions: PositiveInt = 10,
    max_new_positions_per_day: Annotated[int | None, Query(ge=0)] = None,
    max_exposure_pct: _Exposure = 1.0,
    initial_capital: _Capital = 1_000_000.0,
    position_sizing: Literal["equal", "score_weight", "policy"] = "equal",
    position_policy: str | None = None,
    position_policy_params: str | None = None,
    params: str | None = None,
    overrides: str | None = None,
    mode: Literal["position", "full"] = "position",
    holding_days: PositiveInt = 5,
    asset_type: str = "stock",
    minute_fill: bool = False,
    regime_filter: str | None = None,
    hs300: bool = False,
    force: bool = False,
    price_basis: BacktestPriceBasis = "qfq",
    snapshot: str | None = None,
    entry_filters: str | None = None,
    filter_data_version: Digest | None = None,
    request_id: Annotated[str | None, Query(pattern=r"^[a-zA-Z0-9_-]{1,80}$")] = None,
    audit_future_leak: bool = True,
):
    """SSE 流式策略回测: 实时推送进度, 完成后推送结果, 支持重连 (刷新/切页后恢复)。

    hs300=True 时按官方最新沪深300成分过滤整段回测; 不再读取月度快照归档。
    历史回测使用当前成分会存在幸存者偏差, 调用方需在 UI 明确提示。

    - 相同参数的任务只启动一次, 多次连接订阅同一个任务
    - 断开连接不会取消任务 (除非显式调用 cancel)
    - 结果保留 5 分钟供重连
    - force=1: 掺入 job_key 使其不命中普通 (非 force) 参数的结果缓存;
      有 request_id 时同 ID 继续订阅原任务，新 ID 发起重算。
      未传 request_id 的旧客户端仍在完成后重新计算。

    事件类型:
      - progress: {day, total, date, equity}
      - done: {result} (完整回测结果)
      - error: {message}
    """
    from app.backtest.strategy import StrategyBacktestConfig
    from app.backtest.worker import make_worker_task, run_worker_task

    requested_symbols = _requested_symbols(symbols, hs300)
    # 先拒绝显式空的 HS300 股票池，再按取消端点相同的规则构建任务键。
    symbols = _optional_query(symbols)
    start = _optional_query(start)
    end = _optional_query(end)
    snapshot = _optional_query(snapshot)
    entry_filters = _optional_query(entry_filters)
    filter_data_version = _optional_query(filter_data_version)
    params = _optional_query(params)
    overrides = _optional_query(overrides)
    regime_filter = _optional_query(regime_filter)
    position_policy = _optional_query(position_policy)
    position_policy_params = _optional_query(position_policy_params)
    _guard_position_policy(position_sizing, position_policy)
    try:
        snapshot_ref = DailySnapshotRef.model_validate_json(snapshot) if snapshot else None
    except ValidationError as exc:
        raise HTTPException(400, "回测快照标识无效") from exc
    try:
        extension_filters = EntryFilters.model_validate_json(entry_filters) if entry_filters else None
    except ValidationError as exc:
        raise HTTPException(400, "扩展回测过滤条件无效") from exc
    _guard_snapshot_request(snapshot_ref, start, end, asset_type, price_basis, minute_fill, exit_fill)
    try:
        end_date = date.fromisoformat(end) if end else cn_today()
        start_date = date.fromisoformat(start) if start else None
    except ValueError as e:
        raise HTTPException(status_code=400, detail=f"日期格式错误: {e}") from e
    if start_date is None and asset_type == "etf":
        start_date = await asyncio.to_thread(_etf_minute_start, request, strategy_id, end_date)
    if start_date is None:
        # 空 start = 全部历史: 用本地最早日K日期, 查不到再回退到默认窗口
        earliest = await asyncio.to_thread(request.app.state.repo.earliest_daily_date)
        start_date = earliest or _default_start(end_date, FACTOR_DEFAULT_DAYS)
    _validate_dates(start_date, end_date)

    # 服务端范围保护
    guard_violated = False
    if settings.backtest_range_guard:
        days = (end_date - start_date).days + 1
        if days > BACKTEST_MAX_SERVER_DAYS:
            guard_violated = True

    parsed_params = _json_object("params", params)
    parsed_overrides = _json_object("overrides", overrides)
    parsed_regime = _json_object("regime_filter", regime_filter)
    parsed_policy = _json_object("position_policy_params", position_policy_params)
    job_key = _make_job_key(
        strategy_id, symbols, start, end,
        matching, entry_fill, exit_fill,
        fees_pct, slippage_bps, max_positions, max_exposure_pct, initial_capital, position_sizing,
        params, overrides,
        mode, holding_days,
        commission_pct, stamp_tax_pct,
        asset_type=asset_type,
        minute_fill=minute_fill,
        regime_filter=regime_filter,
        hs300=hs300,
        position_policy=position_policy or None,
        position_policy_params=position_policy_params,
        force=force,
        price_basis=price_basis,
        snapshot=snapshot,
        entry_filters=entry_filters or None,
        filter_data_version=filter_data_version,
        request_id=request_id,
        audit_future_leak=audit_future_leak,
        stamp_tax_schedule=stamp_tax_schedule,
        max_new_positions_per_day=max_new_positions_per_day,
    )

    guard_error = BACKTEST_SERVER_GUARD_MESSAGE if guard_violated else None
    if not guard_error and snapshot_ref is None:
        await asyncio.to_thread(
            _guard_minute_strategy_backtest, request, strategy_id, start_date, asset_type, end_date,
        )
    if minute_fill and guard_error is None:
        guard_error = await asyncio.to_thread(
            _minute_fill_error, request, start_date, end_date, asset_type, current_hs300=hs300,
        )
    if not guard_error:
        job, _ = await _acquire_stream_job(
            request, job_key, force=force, pinned_daily=snapshot_ref is not None,
            hs300=hs300, request_id=request_id,
        )

    if not guard_error and _claim_job_start(job):
        cfg = StrategyBacktestConfig(
            strategy_id=strategy_id,
            symbols=requested_symbols,
            start=start_date,
            end=end_date,
            params=parsed_params,
            overrides=parsed_overrides,
            matching=matching,
            entry_fill=entry_fill,
            exit_fill=exit_fill,
            fees_pct=fees_pct,
            commission_pct=commission_pct,
            stamp_tax_pct=stamp_tax_pct,
            stamp_tax_schedule=stamp_tax_schedule,
            slippage_bps=slippage_bps,
            max_positions=int(max_positions),
            max_new_positions_per_day=max_new_positions_per_day,
            max_exposure_pct=float(max_exposure_pct),
            initial_capital=float(initial_capital),
            position_sizing=position_sizing,
            position_policy=position_policy,
            position_policy_params=parsed_policy,
            mode=mode,
            holding_days=int(holding_days),
            asset_type=asset_type,
            minute_fill=minute_fill,
            regime_filter=parsed_regime,
            hs300=hs300,
            price_basis=price_basis,
            snapshot=snapshot_ref,
            entry_filters=extension_filters,
            filter_data_version=filter_data_version,
            audit_future_leak=audit_future_leak,
        )

        app_state = request.app.state

        def _run_backtest():
            from app.services.heavy_job_limiter import (
                HeavyJobCancelledError,
                shared_heavy_job_limiter,
            )

            try:
                if shared_heavy_job_limiter.in_use == 0:
                    _release_low_memory_parent_caches(app_state, clear_panel_cache=True)
                with shared_heavy_job_limiter.slot(
                    _strategy_worker_slot_kind(),
                    timeout=_strategy_worker_slot_timeout(),
                    cancel_event=job.cancel_event,
                ):
                    _release_low_memory_parent_caches(app_state, clear_panel_cache=True)
                    task = make_worker_task("backtest", job.data_dir, cfg)
                    workload.record("backtest.task", "executed")
                    result = run_worker_task(
                        task,
                        lambda d: job.progress.append(d),
                        job.cancel_event,
                    )
                _finish_job(job, result=result)
            except HeavyJobCancelledError:
                _finish_job(job, error="回测已取消")
            except Exception as e:  # noqa: BLE001
                _finish_job(job, error=str(e))

        # 启动后台线程 (不阻塞事件循环)
        _start_job_thread(job, _run_backtest)

    async def event_generator():
        if guard_error:
            yield f"event: error\ndata: {json.dumps({'message': guard_error}, ensure_ascii=False)}\n\n"
            return

        # 立即刷出首个 SSE 注释块, 使前端预检 fetch / EventSource 即时收到 200 响应头,
        # 避免排队等待独占槽或单线程长区间加载期间阻塞在等待响应头阶段。
        if not job.done:
            yield ": connected\n\n"

        # 订阅进度: 用读指针读 job.progress 列表 (多连接互不干扰)
        cursor = 0
        tick = 0
        idle_ticks = 0

        try:
            while True:
                # 已完成: 推送最终结果/错误并退出
                if job.done:
                    if job.error:
                        yield f"event: error\ndata: {json.dumps({'message': job.error}, ensure_ascii=False)}\n\n"
                    elif job.cancel_event.is_set():
                        yield f"event: error\ndata: {json.dumps({'message': '回测已取消'}, ensure_ascii=False)}\n\n"
                    elif job.result is not None:
                        r = job.result
                        error = r.get("error") if isinstance(r, dict) else getattr(r, "error", None)
                        if error == "cancelled":
                            yield f"event: error\ndata: {json.dumps({'message': '回测已取消'}, ensure_ascii=False)}\n\n"
                        elif error:
                            yield f"event: error\ndata: {json.dumps({'message': error}, ensure_ascii=False)}\n\n"
                        else:
                            payload = _stamp_result_revisions(r, job.revisions)
                            yield f"event: done\ndata: {json.dumps(payload, ensure_ascii=False, default=str)}\n\n"
                    return

                # 断开检测: 每 4 轮检查一次 (降低 GIL 抢占频率)
                tick += 1
                if tick % 4 == 0 and await request.is_disconnected():
                    break

                # 推送新进度 (从 cursor 开始读)
                prog_list = job.progress
                sent = False
                while cursor < len(prog_list):
                    msg = prog_list[cursor]
                    cursor += 1
                    sent = True
                    yield f"event: progress\ndata: {json.dumps(_json_safe(msg), ensure_ascii=False, default=str)}\n\n"

                if sent:
                    idle_ticks = 0
                else:
                    idle_ticks += 1
                    if idle_ticks >= _SSE_KEEPALIVE_TICKS:
                        idle_ticks = 0
                        yield ": keepalive\n\n"

                await asyncio.sleep(0.5)

        except asyncio.CancelledError:
            raise

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.post("/strategy/cancel")
async def strategy_cancel(request: Request):
    """取消正在运行的回测任务 (前端传 query string, 后端算 job_key)。"""
    try:
        body = await request.json()
        if not isinstance(body, dict) or not isinstance(body.get("qs"), str):
            raise ValueError
        job_key = _strategy_cancel_job_key(body["qs"])
    except (ValueError, OverflowError) as exc:
        raise HTTPException(status_code=422, detail="回测取消参数无效") from exc
    return _cancel_job(job_key)


def _cancel_job(job_key: str) -> dict:
    with _jobs_lock:
        job = _running_jobs.get(job_key)
        if job and not job.done:
            job.cancel_event.set()
            return {"ok": True}
    return {"ok": False, "message": "任务不存在或已完成"}


def _strategy_cancel_job_key(qs: str) -> str:
    from urllib.parse import parse_qs

    p = parse_qs(qs, keep_blank_values=True)

    def _get(key: str, default: str = "") -> str:
        return p.get(key, [default])[-1]

    def _get_opt_float(key: str) -> float | None:
        # 可选成本参数: 缺省或空串 → None (与 stream 侧 float | None 口径一致, 保证 job_key 对齐)。
        v = _optional_query(_get(key))
        return float(v) if v else None

    cap = int(value) if (value := _optional_query(_get("max_new_positions_per_day"))) else None
    if cap is not None and cap < 0:
        raise ValueError
    return _make_job_key(
        _get("strategy_id"),
        _optional_query(_get("symbols")),
        _optional_query(_get("start")),
        _optional_query(_get("end")),
        _get("matching", "open_t+1"),
        _optional_query(_get("entry_fill")),
        _optional_query(_get("exit_fill")),
        float(_get("fees_pct", "0.0002")),
        float(_get("slippage_bps", "5")),
        int(_get("max_positions", "10")),
        float(_get("max_exposure_pct", "1")),
        float(_get("initial_capital", "1000000")),
        _get("position_sizing", "equal"),
        _optional_query(_get("params")),
        _optional_query(_get("overrides")),
        _get("mode", "position"),
        int(_get("holding_days", "5")),
        commission_pct=_get_opt_float("commission_pct"),
        stamp_tax_pct=_get_opt_float("stamp_tax_pct"),
        asset_type=_get("asset_type", "stock"),
        minute_fill=_query_bool(_get("minute_fill")),
        regime_filter=_optional_query(_get("regime_filter")),
        hs300=_query_bool(_get("hs300")),
        position_policy=_optional_query(_get("position_policy")),
        position_policy_params=_optional_query(_get("position_policy_params")),
        force=_query_bool(_get("force")),
        price_basis=_get("price_basis", "qfq"),
        snapshot=_optional_query(_get("snapshot")),
        entry_filters=_optional_query(_get("entry_filters")),
        filter_data_version=_optional_query(_get("filter_data_version")),
        request_id=_optional_query(_get("request_id")),
        audit_future_leak=_query_bool(_get("audit_future_leak", "true")),
        stamp_tax_schedule=_optional_query(_get("stamp_tax_schedule")),
        max_new_positions_per_day=cap,
    )


# ══════════════════════════════════════════════════════════════
# 参数网格优化器 — 复用 _BacktestJob SSE 框架 (多组参数并行回测 + 排序)
# ══════════════════════════════════════════════════════════════

def _json_safe(obj):
    """递归把 nan/inf 置 None —— json.dumps(default=str) 处理不了它们, 会输出非法 JSON
    字面量 NaN/Infinity 让前端 JSON.parse 崩。优化器/WF 结果嵌套深 (逐组/逐折的
    sortino 等零波动场景可能算出 nan), 序列化前统一清洗。"""
    import math
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, dict):
        return {k: _json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_json_safe(v) for v in obj]
    return obj


# 透传给每组回测的 StrategyBacktestConfig 字段 (作为 backtest_kwargs)。
_OPT_BT_FIELDS = [
    "matching", "fees_pct", "commission_pct", "stamp_tax_pct", "slippage_bps",
    "max_positions", "max_exposure_pct", "initial_capital", "position_sizing",
    "mode", "holding_days",
]


def _make_opt_job_key(
    strategy_id,
    symbols,
    start,
    end,
    param_grid,
    objective,
    direction,
    bt_sig,
    params=None,
    overrides=None,
    matrix_cache_max_mb=512,
    run_id=None,
) -> str:
    raw = (
        f"OPT|{strategy_id}|{symbols}|{start}|{end}|{param_grid}|{objective}|"
        f"{direction}|{bt_sig}|{params}|{overrides}|cache={matrix_cache_max_mb}"
    )
    if run_id:
        raw += f"|run={run_id}"
    return hashlib.md5(raw.encode()).hexdigest()[:12]


def _opt_backtest_kwargs(
    matching, fees_pct, commission_pct, stamp_tax_pct, slippage_bps,
    max_positions, max_exposure_pct, initial_capital, position_sizing, mode, holding_days,
    stamp_tax_schedule=None,
    hs300: bool = False,
    max_new_positions_per_day: int | None = None,
) -> dict:
    kwargs = {
        "matching": matching,
        "fees_pct": fees_pct,
        "commission_pct": commission_pct,
        "stamp_tax_pct": stamp_tax_pct,
        "slippage_bps": slippage_bps,
        "max_positions": int(max_positions),
        "max_exposure_pct": float(max_exposure_pct),
        "initial_capital": float(initial_capital),
        "position_sizing": position_sizing,
        "mode": mode,
        "holding_days": int(holding_days),
    }
    if stamp_tax_schedule:
        kwargs["stamp_tax_schedule"] = stamp_tax_schedule
    if max_new_positions_per_day is not None:
        kwargs["max_new_positions_per_day"] = max_new_positions_per_day
    if hs300:
        kwargs["hs300"] = True
    return kwargs


@router.get("/optimize-robust/preview")
async def optimize_robust_preview(
    start: str,
    end: str,
    k_segments: int = 4,
):
    """稳健优化折预览: 运行前查看 K 段验证窗切分与告警 (不回测)。"""
    from app.backtest.robust_optimizer import split_validation_windows

    try:
        start_date = date.fromisoformat(start)
        end_date = date.fromisoformat(end)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=f"日期格式错误: {e}") from e
    if end_date < start_date:
        raise HTTPException(status_code=400, detail="结束日期不能早于起始日期")
    try:
        windows = split_validation_windows(start_date, end_date, int(k_segments))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    # 稳健优化按完整区间加载矩阵，预览和执行都受总跨度限制。
    _guard_server_backtest_range(start_date, end_date)
    warnings: list[str] = []
    if len(windows) < 3:
        warnings.append(f"验证段数 {len(windows)} < 3, 稳健分统计意义不足, 建议扩大区间")
    return {
        "k_segments": len(windows),
        "windows": [
            {"start": ws.isoformat(), "end": we.isoformat(), "days": (we - ws).days + 1}
            for ws, we in windows
        ],
        "warnings": warnings,
    }


async def _walkforward_plan(
    request: Request, start: date, end: date, train_days: int, test_days: int, step_days: int,
    *, current_hs300: bool = False,
):
    from app.backtest.walkforward import plan_folds

    try:
        sessions, folds = await asyncio.to_thread(
            plan_folds, _request_data_dir(request), start, end, train_days, test_days, step_days,
            current_hs300=current_hs300,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except OSError as e:
        raise HTTPException(status_code=409, detail="本地日K交易日分区暂不可用，请稍后重试") from e
    # 内存限制按每段实际的日期跨度核对，训练和测试分开加载。
    guard_error = None
    if settings.backtest_range_guard and any(
        max((f.train_end - f.train_start).days, (f.test_end - f.test_start).days) + 1 > BACKTEST_MAX_SERVER_DAYS
        for f in folds
    ):
        guard_error = f"单折训练或测试窗口跨度最多 {BACKTEST_MAX_SERVER_DAYS} 个自然日，请减小窗口或在更大内存环境运行。"
    return sessions, folds, guard_error


@router.get("/walkforward/preview")
async def walkforward_preview(
    request: Request,
    start: str,
    end: str,
    train_days: PositiveInt = 252,
    test_days: PositiveInt = 63,
    step_days: PositiveInt = 63,
    hs300: bool = False,
):
    """滚动样本外检验折预览，训练、测试和步进均按交易日计。"""
    try:
        start_date = date.fromisoformat(start)
        end_date = date.fromisoformat(end)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=f"日期格式错误: {e}") from e
    if end_date < start_date:
        raise HTTPException(status_code=400, detail="结束日期不能早于起始日期")
    _, folds, guard_error = await _walkforward_plan(
        request, start_date, end_date, train_days, test_days, step_days, current_hs300=hs300,
    )
    if guard_error:
        raise HTTPException(400, guard_error)
    warnings: list[str] = []
    if len(folds) < 3:
        warnings.append(f"折数 {len(folds)} < 3, 聚合统计意义不足, 建议扩大区间或减小 step")
    return {
        "n_folds": len(folds),
        "folds": [
            {
                "index": f.index,
                "train_start": f.train_start.isoformat(),
                "train_end": f.train_end.isoformat(),
                "test_start": f.test_start.isoformat(),
                "test_end": f.test_end.isoformat(),
            }
            for f in folds
        ],
        "warnings": warnings,
    }


@router.get("/optimize-robust/stream")
async def optimize_robust_stream(
    request: Request,
    strategy_id: str,
    param_grid: str,
    objective: str = "sortino",
    direction: Literal["max", "min", ""] | None = None,
    k_segments: int = 4,
    min_trades_total: int = 30,
    stage2_top_n: int = 20,
    max_workers: int = 4,
    matrix_cache_max_mb: PositiveInt = 512,
    params: str | None = None,
    overrides: str | None = None,
    symbols: str | None = None,
    start: str | None = None,
    end: str | None = None,
    matching: Literal["close_t", "open_t", "open_t+1"] = "open_t+1",
    fees_pct: _FeeRate = 0.0002,
    commission_pct: _FeeRate | None = None,
    stamp_tax_pct: _FeeRate | None = None,
    stamp_tax_schedule: Literal["ashare_statutory"] | None = None,
    slippage_bps: _SlippageBps = 5.0,
    max_positions: PositiveInt = 10,
    max_new_positions_per_day: Annotated[int | None, Query(ge=0)] = None,
    max_exposure_pct: _Exposure = 1.0,
    initial_capital: _Capital = 1_000_000.0,
    position_sizing: Literal["equal", "score_weight"] = "equal",
    mode: Literal["position", "full"] = "position",
    holding_days: PositiveInt = 5,
    hs300: bool = False,
    run_id: Annotated[str | None, Query(pattern=r"^[a-zA-Z0-9_-]{1,80}$")] = None,
    validate_only: bool = False,
):
    """SSE 流式稳健优化: 每组参数在 K 个互不重叠验证段上评估, 按稳健分排名。

    设计: docs/robust-optimizer-plan.md。事件类型与 /optimize/stream 同形:
      - job / progress(robust_optimizer_progress) / done / error
    validate_only 仅校验输入与范围，成功返回 204，不创建或重连任务。
    """
    from app.backtest.robust_optimizer import RobustOptimizeConfig
    from app.backtest.worker import make_worker_task, run_worker_task

    requested_symbols = _requested_symbols(symbols, hs300)
    try:
        end_date = date.fromisoformat(end) if end else cn_today()
        start_date = date.fromisoformat(start) if start else None
    except ValueError as e:
        raise HTTPException(status_code=400, detail=f"日期格式错误: {e}") from e
    if start_date is None:
        earliest = await asyncio.to_thread(request.app.state.repo.earliest_daily_date)
        start_date = earliest or _default_start(end_date, FACTOR_DEFAULT_DAYS)

    # 主目标白名单 (护栏): 稳健排名不容退化目标
    try:
        from app.backtest.guards import validate_primary_objective
        validate_primary_objective(objective)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    from app.backtest.robust_optimizer import split_validation_windows

    try:
        split_validation_windows(start_date, end_date, int(k_segments))  # 仅校验可切窗
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

    guard_violated = False
    if settings.backtest_range_guard and (end_date - start_date).days + 1 > BACKTEST_MAX_SERVER_DAYS:
        guard_violated = True

    direction = direction or None
    _validate_dates(start_date, end_date)
    grid, base_params, ov = _optimization_inputs(param_grid, params, overrides)
    if validate_only:
        if guard_violated:
            raise HTTPException(400, BACKTEST_SERVER_GUARD_MESSAGE)
        return Response(status_code=204)
    bt_kwargs = _opt_backtest_kwargs(
        matching, fees_pct, commission_pct, stamp_tax_pct, slippage_bps,
        max_positions, max_exposure_pct, initial_capital, position_sizing, mode, holding_days,
        stamp_tax_schedule=stamp_tax_schedule,
        max_new_positions_per_day=max_new_positions_per_day,
        hs300=hs300,
    )
    bt_sig = "|".join(f"{k}={bt_kwargs[k]}" for k in _OPT_BT_FIELDS)
    if stamp_tax_schedule:
        bt_sig += f"|stamp_tax_schedule={stamp_tax_schedule}"
    if max_new_positions_per_day is not None:
        bt_sig += f"|max_new_positions_per_day={max_new_positions_per_day}"
    if hs300:
        bt_sig += "|hs300=1"
    job_key = "robust:" + _make_opt_job_key(
        strategy_id, symbols, start_date, end_date, param_grid, objective, direction,
        bt_sig, params, overrides, matrix_cache_max_mb, run_id,
    ) + f"|k={int(k_segments)}|mt={int(min_trades_total)}|s2={int(stage2_top_n)}"

    if not guard_violated:
        job, _ = await _acquire_stream_job(request, job_key, force=False, hs300=hs300)

    if not guard_violated and _claim_job_start(job):
        rcfg = RobustOptimizeConfig(
            strategy_id=strategy_id,
            symbols=requested_symbols,
            start=start_date,
            end=end_date,
            param_grid=grid,
            objective=objective,
            direction=direction,
            k_segments=int(k_segments),
            min_trades_total=int(min_trades_total),
            stage2_top_n=int(stage2_top_n),
            max_workers=1 if _strategy_worker_slot_kind() == "exclusive" else int(max_workers),
            matrix_cache_max_mb=_effective_opt_matrix_cache_mb(matrix_cache_max_mb),
            base_params=base_params,
            overrides=ov,
            backtest_kwargs=bt_kwargs,
        )

        app_state = request.app.state

        def _run_robust():
            from app.services.heavy_job_limiter import (
                HeavyJobCancelledError,
                shared_heavy_job_limiter,
            )

            try:
                if shared_heavy_job_limiter.in_use == 0:
                    _release_low_memory_parent_caches(app_state, clear_panel_cache=True)
                with shared_heavy_job_limiter.slot(
                    _strategy_worker_slot_kind(),
                    timeout=_strategy_worker_slot_timeout(),
                    cancel_event=job.cancel_event,
                ):
                    _release_low_memory_parent_caches(app_state, clear_panel_cache=True)
                    task = make_worker_task("robust_optimize", job.data_dir, rcfg)
                    workload.record("backtest.task", "executed")
                    result = run_worker_task(
                        task,
                        lambda d: job.progress.append(d),
                        job.cancel_event,
                    )
                _finish_job(job, result=result)
            except HeavyJobCancelledError:
                _finish_job(job, error="优化已取消")
            except Exception as e:  # noqa: BLE001
                _finish_job(job, error=str(e))

        _start_job_thread(job, _run_robust)

    async def event_generator():
        if guard_violated:
            yield f"event: job\ndata: {json.dumps({'key': job_key}, ensure_ascii=False)}\n\n"
            yield f"event: error\ndata: {json.dumps({'message': BACKTEST_SERVER_GUARD_MESSAGE}, ensure_ascii=False)}\n\n"
            return

        yield f"event: job\ndata: {json.dumps({'key': job_key}, ensure_ascii=False)}\n\n"

        cursor = 0
        tick = 0
        idle_ticks = 0
        try:
            while True:
                if job.done:
                    if job.error:
                        yield f"event: error\ndata: {json.dumps({'message': job.error}, ensure_ascii=False)}\n\n"
                    elif job.cancel_event.is_set():
                        yield f"event: error\ndata: {json.dumps({'message': '优化已取消'}, ensure_ascii=False)}\n\n"
                    elif job.result is not None:
                        yield f"event: done\ndata: {json.dumps(_stamp_result_revisions(job.result, job.revisions), ensure_ascii=False, default=str)}\n\n"
                    return
                tick += 1
                if tick % 4 == 0 and await request.is_disconnected():
                    break
                sent = False
                while cursor < len(job.progress):
                    msg = job.progress[cursor]
                    cursor += 1
                    sent = True
                    yield f"event: progress\ndata: {json.dumps(_json_safe(msg), ensure_ascii=False, default=str)}\n\n"
                if sent:
                    idle_ticks = 0
                else:
                    idle_ticks += 1
                    if idle_ticks >= _SSE_KEEPALIVE_TICKS:
                        idle_ticks = 0
                        yield ": keepalive\n\n"
                await asyncio.sleep(0.5)
        except asyncio.CancelledError:
            raise

    return StreamingResponse(event_generator(), media_type="text/event-stream")


def _make_wf_job_key(
    strategy_id,
    symbols,
    start,
    end,
    param_grid,
    objective,
    direction,
    windows,
    bt_sig,
    params=None,
    overrides=None,
    matrix_cache_max_mb=512,
    run_id=None,
) -> str:
    raw = (
        f"WF|{strategy_id}|{symbols}|{start}|{end}|{param_grid}|{objective}|"
        f"{direction}|{windows}|{bt_sig}|{params}|{overrides}|cache={matrix_cache_max_mb}"
    )
    if run_id:
        raw += f"|run={run_id}"
    return hashlib.md5(raw.encode()).hexdigest()[:12]


@router.get("/walkforward/stream")
async def walkforward_stream(
    request: Request,
    strategy_id: str,
    param_grid: str,
    objective: str = "sortino",
    direction: Literal["max", "min", ""] | None = None,
    train_days: PositiveInt = 252,
    test_days: PositiveInt = 63,
    step_days: PositiveInt = 63,
    max_workers: int = 4,
    matrix_cache_max_mb: PositiveInt = 512,
    params: str | None = None,       # JSON: 未扫描参数固定为用户当前值 (base_params)
    overrides: str | None = None,    # JSON: 策略当前的 basic_filter/signals/风控等覆盖
    symbols: str | None = None,
    start: str | None = None,
    end: str | None = None,
    matching: Literal["close_t", "open_t", "open_t+1"] = "open_t+1",
    fees_pct: _FeeRate = 0.0002,
    commission_pct: _FeeRate | None = None,
    stamp_tax_pct: _FeeRate | None = None,
    stamp_tax_schedule: Literal["ashare_statutory"] | None = None,
    slippage_bps: _SlippageBps = 5.0,
    max_positions: PositiveInt = 10,
    max_new_positions_per_day: Annotated[int | None, Query(ge=0)] = None,
    max_exposure_pct: _Exposure = 1.0,
    initial_capital: _Capital = 1_000_000.0,
    position_sizing: Literal["equal", "score_weight"] = "equal",
    mode: Literal["position", "full"] = "position",
    holding_days: PositiveInt = 5,
    hs300: bool = False,
    run_id: Annotated[str | None, Query(pattern=r"^[a-zA-Z0-9_-]{1,80}$")] = None,
    validate_only: bool = False,
):
    """SSE 流式 walk-forward: 每折训练区间网格优化 -> 测试区间 OOS 回测。

    事件: job {key} / progress {type:walkforward_progress,done,total,fold} / done {result} / error {message}
    validate_only 仅校验输入与窗口，成功返回 204，不创建或重连任务。
    """
    from app.backtest.walkforward import WalkForwardConfig
    from app.backtest.worker import make_worker_task, run_worker_task

    requested_symbols = _requested_symbols(symbols, hs300)
    direction = direction or None

    # 主目标白名单 (共享护栏): 与稳健优化同口径, 退化目标不作滚动检验主目标
    from app.backtest.guards import validate_primary_objective

    try:
        validate_primary_objective(objective)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

    try:
        end_date = date.fromisoformat(end) if end else cn_today()
        start_date = date.fromisoformat(start) if start else None
    except ValueError as e:
        raise HTTPException(status_code=400, detail=f"日期格式错误: {e}") from e
    if start_date is None:
        earliest = await asyncio.to_thread(request.app.state.repo.earliest_daily_date)
        start_date = earliest or _default_start(end_date, STRATEGY_DEFAULT_DAYS)

    _validate_dates(start_date, end_date)
    grid, base_params, ov = _optimization_inputs(param_grid, params, overrides)
    bt_kwargs = _opt_backtest_kwargs(
        matching, fees_pct, commission_pct, stamp_tax_pct, slippage_bps,
        max_positions, max_exposure_pct, initial_capital, position_sizing, mode, holding_days,
        stamp_tax_schedule=stamp_tax_schedule,
        max_new_positions_per_day=max_new_positions_per_day,
        hs300=hs300,
    )
    bt_sig = "|".join(f"{k}={bt_kwargs[k]}" for k in _OPT_BT_FIELDS)
    if stamp_tax_schedule:
        bt_sig += f"|stamp_tax_schedule={stamp_tax_schedule}"
    if max_new_positions_per_day is not None:
        bt_sig += f"|max_new_positions_per_day={max_new_positions_per_day}"
    if hs300:
        bt_sig += "|hs300=1"
    sessions, _, guard_error = await _walkforward_plan(
        request, start_date, end_date, train_days, test_days, step_days, current_hs300=hs300,
    )
    if validate_only:
        if guard_error:
            raise HTTPException(400, guard_error)
        return Response(status_code=204)
    windows = f"{train_days}/{test_days}/{step_days}|sessions=" + ",".join(map(str, sessions))
    job_key = _make_wf_job_key(
        strategy_id,
        symbols,
        start_date,
        end_date,
        param_grid,
        objective,
        direction,
        windows,
        bt_sig,
        params,
        overrides,
        matrix_cache_max_mb,
        run_id,
    )

    if not guard_error:
        job, _ = await _acquire_stream_job(request, job_key, force=False, hs300=hs300)

    if not guard_error and _claim_job_start(job):
        wf_cfg = WalkForwardConfig(
            strategy_id=strategy_id,
            symbols=requested_symbols,
            start=start_date,
            end=end_date,
            param_grid=grid,
            objective=objective,
            direction=direction,
            train_days=int(train_days),
            test_days=int(test_days),
            step_days=int(step_days),
            sessions=sessions,
            max_workers=1 if _strategy_worker_slot_kind() == "exclusive" else int(max_workers),
            base_params=base_params,
            overrides=ov,
            backtest_kwargs=bt_kwargs,
            matrix_cache_max_mb=_effective_opt_matrix_cache_mb(matrix_cache_max_mb),
        )

        app_state = request.app.state

        def _run_wf():
            from app.services.heavy_job_limiter import (
                HeavyJobCancelledError,
                shared_heavy_job_limiter,
            )

            try:
                if shared_heavy_job_limiter.in_use == 0:
                    _release_low_memory_parent_caches(app_state, clear_panel_cache=True)
                with shared_heavy_job_limiter.slot(
                    _strategy_worker_slot_kind(),
                    timeout=_strategy_worker_slot_timeout(),
                    cancel_event=job.cancel_event,
                ):
                    _release_low_memory_parent_caches(app_state, clear_panel_cache=True)
                    task = make_worker_task("walkforward", job.data_dir, wf_cfg)
                    workload.record("backtest.task", "executed")
                    result = run_worker_task(
                        task,
                        lambda d: job.progress.append(d),
                        job.cancel_event,
                    )
                _finish_job(job, result=result)
            except HeavyJobCancelledError:
                _finish_job(job, error="walk-forward 已取消")
            except Exception as e:  # noqa: BLE001
                _finish_job(job, error=str(e))

        _start_job_thread(job, _run_wf)

    async def event_generator():
        if guard_error:
            yield f"event: job\ndata: {json.dumps({'key': job_key}, ensure_ascii=False)}\n\n"
            yield f"event: error\ndata: {json.dumps({'message': guard_error}, ensure_ascii=False)}\n\n"
            return

        yield f"event: job\ndata: {json.dumps({'key': job_key}, ensure_ascii=False)}\n\n"

        cursor = 0
        tick = 0
        idle_ticks = 0
        try:
            while True:
                if job.done:
                    if job.error:
                        yield f"event: error\ndata: {json.dumps({'message': job.error}, ensure_ascii=False)}\n\n"
                    elif job.cancel_event.is_set():
                        yield f"event: error\ndata: {json.dumps({'message': 'walk-forward 已取消'}, ensure_ascii=False)}\n\n"
                    elif job.result is not None:
                        yield f"event: done\ndata: {json.dumps(_stamp_result_revisions(job.result, job.revisions), ensure_ascii=False, default=str)}\n\n"
                    return
                tick += 1
                if tick % 4 == 0 and await request.is_disconnected():
                    break
                sent = False
                while cursor < len(job.progress):
                    msg = job.progress[cursor]
                    cursor += 1
                    sent = True
                    yield f"event: progress\ndata: {json.dumps(_json_safe(msg), ensure_ascii=False, default=str)}\n\n"
                if sent:
                    idle_ticks = 0
                else:
                    idle_ticks += 1
                    if idle_ticks >= _SSE_KEEPALIVE_TICKS:
                        idle_ticks = 0
                        yield ": keepalive\n\n"
                await asyncio.sleep(0.5)
        except asyncio.CancelledError:
            raise

    return StreamingResponse(event_generator(), media_type="text/event-stream")


async def _cancel_optimization(request: Request) -> dict:
    try:
        body = await request.json()
        if not isinstance(body, dict) or not isinstance(body.get("job_key"), str) or not body["job_key"].strip():
            raise ValueError
    except ValueError as exc:
        raise HTTPException(422, "优化任务标识无效") from exc
    return _cancel_job(body["job_key"])


@router.post("/optimize-robust/cancel")
async def optimize_robust_cancel(request: Request):
    """按 SSE 首个事件返回的任务标识取消稳健优化。"""
    return await _cancel_optimization(request)


@router.post("/walkforward/cancel")
async def walkforward_cancel(request: Request):
    """按 SSE 首个事件返回的任务标识取消滚动检验。"""
    return await _cancel_optimization(request)
