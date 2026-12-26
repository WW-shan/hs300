"""Walk-forward 优化 — 滚动窗口的样本内优化 + 样本外验证。

每折在训练区间用参数网格优化选出最优参数, 再在紧邻的测试区间用该参数做样本外(OOS)
回测。滚动前移。核心产出是 OOS 拼接净值 + 每折 IS-vs-OOS 退化 —— 样本内漂亮、样本外
崩溃即过拟合信号, 单次样本内回测看不到。

依赖 PR2a 的 StrategyOptimizer 做每折训练区间的网格优化。
"""
from __future__ import annotations

import logging
import time
from bisect import bisect_left
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from app.backtest.guards import trades_ok
from app.backtest.market_sessions import market_sessions

logger = logging.getLogger(__name__)


@dataclass
class Fold:
    index: int
    train_start: date
    train_end: date
    test_start: date
    test_end: date


def generate_folds(
    start: date,
    end: date,
    train_days: int,
    test_days: int,
    step_days: int,
    *,
    sessions: tuple[date, ...] | None = None,
) -> list[Fold]:
    """按交易日切分闭区间，训练和测试各含指定数量的交易日，按 step_days 前移。

    测试区间超出 end 即停止。数据区间放不下一折则抛错。
    """
    if train_days <= 0 or test_days <= 0 or step_days <= 0:
        raise ValueError("train_days / test_days / step_days 必须为正")

    if sessions is None:
        sessions = market_sessions(start, end, ())
    available = len(sessions)
    required = train_days + test_days
    if available < required:
        raise ValueError(f"数据区间不足以切出至少一折，需 {required} 个交易日，实有 {available} 个交易日")

    folds: list[Fold] = []
    for i, offset in enumerate(range(0, available - required + 1, step_days)):
        # 闭区间各占 N 根，训练末日不能进入 OOS。
        split = offset + train_days
        folds.append(Fold(i, sessions[offset], sessions[split - 1], sessions[split], sessions[split + test_days - 1]))
    return folds


def plan_folds(
    data_dir: Path | None, start: date, end: date, train_days: int, test_days: int, step_days: int,
    asset_type: str = "stock", current_hs300: bool = False,
) -> tuple[tuple[date, ...], list[Fold]]:
    """只查一次分区元数据。行情缺失不能隐式缩短已知交易日历。"""
    from app.repository import enriched_partition_dates

    published = set(enriched_partition_dates(data_dir, asset_type, start, end)) if data_dir is not None else set()
    sessions = market_sessions(start, end, published, asset_type, current_hs300=current_hs300)
    folds = generate_folds(start, end, train_days, test_days, step_days, sessions=sessions)
    if data_dir is not None:
        missing = sorted(set(sessions) - published)
        for fold in folds:
            index = bisect_left(missing, fold.train_start)
            if index < len(missing) and missing[index] <= fold.test_end:
                raise ValueError(f"本地日K缺少交易日 {missing[index]} 的行情，请先同步数据或调整窗口")
    return sessions, folds


def _norm(v: float, direction: str) -> float:
    """把目标值归一到"越大越好"空间, 以便跨目标一致地算退化 (min 类目标取负)。"""
    return -v if direction == "min" else v


_OPEN, _INTRADAY, _CLOSE = range(3)
_SESSION_NAMES = ("开盘", "盘中", "收盘")
_ReturnPoint = tuple[str, int]


def _oos_return_window(result, config) -> tuple[_ReturnPoint, _ReturnPoint] | None:
    """首笔入场至最后离场或期末估值。同一时点交接不重复计收益。"""
    first = None
    last = None
    entry_session = _CLOSE if config.entry_fill == "close_t" else _OPEN
    scheduled_exit = _OPEN if config.exit_fill in {"open_t", "open_t+1"} else _CLOSE
    for trade in getattr(result, "trades", ()):
        entry = (str(trade["entry_date"])[:10], entry_session)
        # 日线风控退出可能发生在盘中，不能当作开盘前已平仓。
        scheduled = trade.get("exit_reason") in {"signal", "max_hold", "end"} and not config.minute_fill
        exit_at = (str(trade["exit_date"])[:10], scheduled_exit if scheduled else _INTRADAY)
        first = min(first, entry) if first else entry
        last = max(last, exit_at) if last else exit_at
    for position in result.stats.get("terminal_valuations", ()):
        entry = (str(position["entry_date"])[:10], entry_session)
        mark = (str(position["valuation_date"])[:10], _CLOSE)
        first = min(first, entry) if first else entry
        last = max(last, mark) if last else mark
    if first and last:
        return first, last
    if not result.stats.get("n_trades"):
        return None
    # 旧引擎只返回汇总时，以上报的净值截止日和测试边界为准。
    curve = getattr(result, "equity_curve", ())
    end = str(curve[-1]["date"])[:10] if curve else str(config.end)
    return (str(config.start), _OPEN if config.entry_fill == "open_t" else _CLOSE), (end, _CLOSE)


def aggregate_oos(
    fold_records: list[dict], objective: str, direction: str = "max", *, compounding_warning: str | None = None,
) -> dict:
    """从**有效折** (IS 与 OOS 都成功) 聚合: 复利净值 / IS-OOS 退化 / 一致性。

    调用方只传有效折 (best_params 非空且 OOS 未 error), 故此处每折 is_score/oos_objective
    均有值, 无需 .get 默认兜底 —— 无效折被伪装成 0 收益混入曾是 H1/H2 的根因。

    - compounded_oos_return: 各折 OOS 总收益复利，跨折收益区间重叠时为空
    - degradation: 归一空间下 IS 目标均值 - OOS 目标均值, 正值 = 样本外退化 (过拟合信号),
      对"越小越好"目标 (max_drawdown 等) 方向也正确
    - consistency: OOS 总收益 > 0 的折占比 (与目标方向无关, 直观)
    """
    n = len(fold_records)
    if n == 0:
        return {
            "n_folds": 0,
            "compounded_oos_return": 0.0,
            "avg_is_objective": None,
            "avg_oos_objective": None,
            "degradation": None,
            "consistency": 0.0,
            "oos_equity_curve": [],
        }

    equity = 1.0
    curve: list[dict] = []
    n_positive = 0
    for f in fold_records:
        r = float(f["oos_stats"].get("total_return", 0.0) or 0.0)
        if r > 0:
            n_positive += 1
        if not compounding_warning:
            equity *= (1 + r)
            curve.append({"fold": f["index"], "date": f.get("oos_end", str(f["test_end"])), "value": round(equity, 4)})

    is_vals = [f["is_score"] for f in fold_records if f["is_score"] is not None]
    oos_vals = [f["oos_objective"] for f in fold_records if f["oos_objective"] is not None]
    avg_is = round(float(sum(is_vals) / len(is_vals)), 4) if is_vals else None
    avg_oos = round(float(sum(oos_vals) / len(oos_vals)), 4) if oos_vals else None
    degradation = (
        round(_norm(avg_is, direction) - _norm(avg_oos, direction), 4)
        if (avg_is is not None and avg_oos is not None) else None
    )

    return {
        "n_folds": n,
        "compounded_oos_return": None if compounding_warning else round(equity - 1.0, 4),
        "compounding_warning": compounding_warning,
        "avg_is_objective": avg_is,
        "avg_oos_objective": avg_oos,
        "degradation": degradation,
        "consistency": round(n_positive / n, 4),
        "oos_equity_curve": curve,
    }


def _selected_symbols_halted(
    data_dir: Path | None, asset_type: str, day: date, symbols: list[str] | None,
) -> bool:
    """仅在矩阵缺日时核实原始分区，缺行、错日或未知状态均不能证明停牌。"""
    if not symbols or data_dir is None:
        return False
    import polars as pl
    from tivelo_data.legacy.daily_validation import invalid_daily_rows
    from tivelo_data.legacy.frame import halted_day

    from app.parquet import read_parquet_partition
    from app.repository import daily_dirname

    try:
        raw = read_parquet_partition(data_dir / daily_dirname(asset_type) / f"date={day}")
        if raw.is_empty():
            return False
        rows = raw.filter(pl.col("symbol").is_in(symbols))
        if rows.height != len(set(symbols)) or rows["symbol"].n_unique() != rows.height:
            return False
        return invalid_daily_rows(rows, day).is_empty() and rows.select(halted_day(rows).fill_null(False).all()).item()
    except (OSError, ValueError, pl.exceptions.PolarsError):
        logger.warning("无法核实 %s 的停牌记录，按缺失行情处理", day)
        return False


@dataclass
class WalkForwardConfig:
    strategy_id: str
    symbols: list[str] | None
    start: date
    end: date
    param_grid: dict
    objective: str = "sortino"
    train_days: int = 252
    test_days: int = 63
    step_days: int = 63
    direction: str | None = None
    min_trades_oos: int = 10            # 每折 OOS 段最小交易数 (<=0 关闭)
    max_workers: int = 4
    base_params: dict = field(default_factory=dict)
    overrides: dict | None = None
    backtest_kwargs: dict = field(default_factory=dict)
    matrix_cache_max_mb: int = 512
    # API 入队时固定的交易日轴，直接运行的任务从自己的仓库解析。
    sessions: tuple[date, ...] | None = None


class WalkForwardService:
    """滚动窗口 walk-forward: 每折训练区间优化 -> 测试区间 OOS 验证 -> 聚合。"""

    def __init__(self, optimizer, service, strategy_engine) -> None:
        self.optimizer = optimizer
        self.service = service
        self.strategy_engine = strategy_engine

    @staticmethod
    def _effective_cache_mb(configured_mb: int) -> int:
        from app.config import settings
        from app.services.memory_budget import is_low_memory_budget

        mb = max(1, int(configured_mb))
        if is_low_memory_budget():
            return max(8, min(mb, int(settings.backtest_matrix_cache_max_mb), 32))
        return mb

    def _prepare_shared_matrix(self, cfg: WalkForwardConfig, folds: list[Fold]):
        """Build one immutable superset matrix for every matrix-native fold.

        返回 None 时 run() 走通用路径: 每折独立优化 + OOS 回测, 正确但无共享矩阵加速。
        python_history_legacy (filter_history) 与 polars_expr (内置) 策略无法装入
        共享矩阵, 走通用路径; composite / minute_filter 仍不支持, 保持 fail-closed。
        低内存主机上若全市场跨度超过 2 年且未限定 HS300/小股票池, 退回逐折按需加载,
        避免整段超集矩阵长期挤占内存导致折内优化 OOM。
        """
        if self.strategy_engine is None or not folds:
            return None
        strategy = self.strategy_engine.get(cfg.strategy_id)
        if strategy.execution_backend != "matrix_native":
            if strategy.execution_backend in ("python_history_legacy", "polars_expr"):
                return None
            raise ValueError(
                f"步进优化暂仅支持矩阵(matrix_native)/日线历史(python_history_legacy/"
                f"polars_expr)策略; {cfg.strategy_id} 是 {strategy.execution_backend}"
            )

        from app.backtest.optimizer import expand_param_grid
        from app.backtest.strategy import StrategyBacktestConfig
        from app.services.memory_budget import is_low_memory_budget

        shared_start = min(fold.train_start for fold in folds)
        shared_end = max(fold.test_end for fold in folds)
        bounded_universe = bool(cfg.backtest_kwargs.get("hs300")) or (
            cfg.symbols is not None and len(cfg.symbols) <= 500
        )
        if (
            is_low_memory_budget()
            and not bounded_universe
            and (shared_end - shared_start).days > 730
        ):
            return None

        combos = expand_param_grid(strategy.meta.get("params", []), cfg.param_grid)
        configs = [
            StrategyBacktestConfig(
                strategy_id=cfg.strategy_id,
                symbols=cfg.symbols,
                start=shared_start,
                end=shared_end,
                params={**cfg.base_params, **combo},
                overrides=cfg.overrides,
                **cfg.backtest_kwargs,
            )
            for combo in combos
        ]
        effective_cache_mb = self._effective_cache_mb(cfg.matrix_cache_max_mb)
        prepared = self.service.prepare_matrix_optimization(
            configs,
            matrix_cache_max_bytes=effective_cache_mb * 1024 * 1024,
        )
        # 超集矩阵只需保留只读行情数组; 各折会按自身窗口创建有界计算缓存。
        prepared.compute_cache.close()
        return prepared

    def run(
        self,
        cfg: WalkForwardConfig,
        progress_cb=None,
        cancel_event=None,
    ) -> dict:
        from app.backtest.strategy import optimization_universe

        with optimization_universe(cfg) as symbols:
            result = self._run_windows(cfg, progress_cb, cancel_event, symbols if symbols is not None else cfg.symbols)
            if symbols is not None:
                result["resolved_symbols"] = symbols
            return result

    def _run_windows(self, cfg, progress_cb, cancel_event, selected_symbols) -> dict:
        from app.backtest.optimizer import OptimizeConfig, default_direction
        from app.backtest.strategy import StrategyBacktestConfig

        t0 = time.perf_counter()
        direction = cfg.direction or default_direction(cfg.objective)
        windows = (cfg.start, cfg.end, cfg.train_days, cfg.test_days, cfg.step_days)
        repo = getattr(self.service.engine, "repo", None)
        data_dir = getattr(getattr(repo, "store", None), "data_dir", None)
        asset_type = cfg.backtest_kwargs.get("asset_type", "stock")
        if asset_type not in {"stock", "etf", "index"}:
            raise ValueError(f"不支持的 walk-forward 资产类型: {asset_type}")
        sessions = cfg.sessions
        if sessions is None:
            sessions, folds = plan_folds(
                data_dir, *windows,
                asset_type=asset_type, current_hs300=bool(cfg.backtest_kwargs.get("hs300")),
            )
        else:
            folds = generate_folds(*windows, sessions=sessions)
        n_total = len(folds)

        from app.services.memory_budget import is_low_memory_budget, trim_native_heap

        low_memory = is_low_memory_budget()
        effective_cache_mb = self._effective_cache_mb(cfg.matrix_cache_max_mb)
        shared_prepared = self._prepare_shared_matrix(cfg, folds)
        shared_market_data = (
            shared_prepared.market_data if shared_prepared is not None else None
        )
        shared_matrix_bytes = (
            shared_market_data.nbytes if shared_market_data is not None else 0
        )
        shared_matrix_status = (
            shared_market_data.cache_status if shared_market_data is not None else "none"
        )
        has_shared_matrix = shared_prepared is not None
        if shared_market_data is not None:
            labels = {date.fromisoformat(label[:10]) for label in shared_market_data.timestamp_labels}
            ordered_labels = sorted(labels)
            mismatches = sorted(labels.symmetric_difference(sessions))
            halted: dict[date, bool] = {}

        def _window_error(start: date, end: date, name: str) -> str | None:
            at = bisect_left(ordered_labels, start)
            if at == len(ordered_labels) or ordered_labels[at] > end:
                return f"{name}区间无可用行情数据"
            at = bisect_left(mismatches, start)
            while at < len(mismatches) and mismatches[at] <= end:
                day = mismatches[at]
                if day in labels:
                    return f"{name}区间存在非交易日行情 ({day})"
                # 重叠的训练、测试窗口共用同一天的核验结果，正常矩阵不重读日K。
                if day not in halted:
                    halted[day] = _selected_symbols_halted(data_dir, asset_type, day, selected_symbols)
                if not halted[day]:
                    return f"{name}区间缺少交易日行情 ({day})"
                at += 1
            return None

        def _release_between_folds() -> None:
            if not low_memory:
                return
            clear_cache = getattr(getattr(self.service, "engine", None), "clear_panel_cache", None)
            if callable(clear_cache):
                clear_cache()
            trim_native_heap()

        # 遥测: 首尾快照 PanelCache, 量化跨折重叠区间重复扫盘的 IO 占比 (是否值得进一步优化)。
        cache_before = self.service.engine.cache_stats()

        valid_records: list[dict] = []   # IS 与 OOS 都成功, 计入聚合
        previous_window: tuple[int, _ReturnPoint] | None = None
        compounding_warning = None
        skipped: list[dict] = []          # 无优化结果 或 OOS 失败, 不计入聚合 (避免伪装成有效折)
        done = 0

        # IS 训练区间强制 position 模式: full 模式会让训练折未平仓持仓用 train_end 之后
        # (即 OOS 区间) 的真实 K 线平仓, IS 分数被未来数据污染 -> 优化选参乐观偏移, 使过拟合
        # 被掩盖。OOS 回测保留用户所选 mode。参数扫描优化只看正式区间内的表现即可。
        is_backtest_kwargs = {**cfg.backtest_kwargs, "mode": "position"}

        try:
            for f in folds:
                if cancel_event is not None and cancel_event.is_set():
                    break

                base = {
                    "index": f.index,
                    "train_start": str(f.train_start),
                    "train_end": str(f.train_end),
                    "test_start": str(f.test_start),
                    "test_end": str(f.test_end),
                }
                missing_window = None
                if shared_market_data is not None:
                    missing_window = _window_error(f.train_start, f.train_end, "训练") or _window_error(
                        f.test_start, f.test_end, "测试",
                    )
                if missing_window is not None:
                    skipped.append({**base, "reason": missing_window})
                    done += 1
                    if progress_cb is not None:
                        progress_cb({"type": "walkforward_progress", "done": done, "total": n_total, "fold": f.index})
                    continue

                # 训练区间: 网格优化选最优参数
                opt_cfg = OptimizeConfig(
                    strategy_id=cfg.strategy_id,
                    symbols=cfg.symbols,
                    start=f.train_start,
                    end=f.train_end,
                    param_grid=cfg.param_grid,
                    objective=cfg.objective,
                    direction=cfg.direction,
                    max_workers=1 if low_memory else cfg.max_workers,
                    base_params=cfg.base_params,
                    overrides=cfg.overrides,
                    backtest_kwargs=is_backtest_kwargs,  # IS 强制 position, 堵前视泄漏
                    matrix_cache_max_mb=effective_cache_mb,
                )
                if shared_market_data is None:
                    opt_res = self.optimizer.optimize(opt_cfg, cancel_event=cancel_event)
                else:
                    opt_res = self.optimizer.optimize(
                        opt_cfg,
                        cancel_event=cancel_event,
                        prepared_market_data=shared_market_data,
                    )
                best_params = opt_res.get("best_params")
                is_score = opt_res.get("best_score")
                del opt_res
                done += 1

                # 训练区间没优化出参数 (全组失败/取消) -> 跳过, 不用默认参数硬跑 OOS 伪装成有效折
                if best_params is None:
                    skipped.append({**base, "reason": "训练区间未优化出参数"})
                    _release_between_folds()
                    if progress_cb is not None:
                        progress_cb({"type": "walkforward_progress", "done": done, "total": n_total, "fold": f.index})
                    continue

                # 测试区间: 用最优参数做样本外回测
                merged = {**cfg.base_params, **best_params}
                oos_cfg = StrategyBacktestConfig(
                    strategy_id=cfg.strategy_id,
                    symbols=cfg.symbols,
                    start=f.test_start,
                    end=f.test_end,
                    params=merged,
                    overrides=cfg.overrides,
                    **cfg.backtest_kwargs,
                )
                oos_prepared = None
                try:
                    if shared_market_data is not None:
                        oos_prepared = self.service.prepare_matrix_optimization(
                            [oos_cfg],
                            matrix_cache_max_bytes=effective_cache_mb * 1024 * 1024,
                            market_data_override=shared_market_data,
                        )
                    if oos_prepared is None:
                        oos_res = self.service.run(
                            oos_cfg,
                            cancel_event=cancel_event,
                        )
                    else:
                        oos_res = self.service.run(
                            oos_cfg,
                            cancel_event=cancel_event,
                            prepared=oos_prepared,
                        )
                finally:
                    if oos_prepared is not None:
                        oos_prepared.compute_cache.close()
                    oos_prepared = None

                # OOS 失败 (含 cancelled) -> 跳过, 不把空/0 收益混入复利曲线
                if oos_res.error:
                    skipped.append({**base, "best_params": best_params, "reason": f"OOS 回测失败: {oos_res.error}"})
                    _release_between_folds()
                    if progress_cb is not None:
                        progress_cb({"type": "walkforward_progress", "done": done, "total": n_total, "fold": f.index})
                    continue

                # 交易数门槛 (共享护栏): 少数几笔的 OOS 段统计意义不足, 混入复利曲线
                # 会被运气主导 —— 标记无效折跳过, 与数据缺口折同一透明处理。
                if not trades_ok(oos_res.stats, cfg.min_trades_oos):
                    skipped.append({
                        **base, "best_params": best_params,
                        "reason": f"OOS 交易数不足 ({oos_res.stats.get('n_trades') or 0} < {cfg.min_trades_oos})",
                    })
                    _release_between_folds()
                    if progress_cb is not None:
                        progress_cb({"type": "walkforward_progress", "done": done, "total": n_total, "fold": f.index})
                    continue

                oos_objective = oos_res.stats.get(cfg.objective)
                # 该折 OOS 是否较 IS 退化 (方向感知: min 类目标数值更大才是退化)
                oos_degraded = (
                    _norm(oos_objective, direction) < _norm(is_score, direction)
                    if (oos_objective is not None and is_score is not None) else None
                )
                # 比较有效折的实际持仓时段。全量独立的平仓日可以晚于测试截止日，
                # 组合模式即便两折共用一天，也可能仅交接或次日才发生首笔成交。
                window = _oos_return_window(oos_res, oos_cfg)
                if window:
                    first, last = window
                    if previous_window and first < previous_window[1] and not compounding_warning:
                        previous_index, previous_end = previous_window
                        compounding_warning = (
                            f"第 {previous_index + 1} 折收益计算至 {previous_end[0]} {_SESSION_NAMES[previous_end[1]]}，"
                            f"第 {f.index + 1} 折从 {first[0]} {_SESSION_NAMES[first[1]]} 起持仓。"
                            "两折收益区间重叠。为避免重复计算，本次不展示复利收益和拼接净值曲线。"
                        )
                    previous_window = f.index, last
                    if last[0] > base["test_end"]:
                        base["oos_end"] = last[0]
                valid_records.append({
                    **base,
                    "best_params": best_params,
                    "is_score": is_score,
                    "oos_objective": oos_objective,
                    "oos_degraded": oos_degraded,
                    "oos_stats": oos_res.stats,
                })
                del oos_res
                _release_between_folds()

                if progress_cb is not None:
                    progress_cb({"type": "walkforward_progress", "done": done, "total": n_total, "fold": f.index})
        finally:
            if shared_prepared is not None:
                shared_prepared.compute_cache.close()
            shared_prepared = None
            shared_market_data = None
            _release_between_folds()

        summary = aggregate_oos(valid_records, cfg.objective, direction, compounding_warning=compounding_warning)

        # 遥测收尾: 本次 WF 累计扫盘耗时 / 命中 / 复用, 与总耗时对比得出 load_panel 占比。
        cache_after = self.service.engine.cache_stats()
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
        io_seconds = round(cache_after["compute_seconds"] - cache_before["compute_seconds"], 4)
        io_pct = round(io_seconds * 1000 / elapsed_ms * 100, 1) if elapsed_ms > 0 else 0.0
        cache_telemetry = {
            "load_panel_seconds": io_seconds,
            "load_panel_pct": io_pct,  # 扫盘耗时 / WF 总耗时
            "scans": cache_after["compute_count"] - cache_before["compute_count"],
            "hits": cache_after["hit_count"] - cache_before["hit_count"],
            "single_flight_reuses": cache_after["reuse_count"] - cache_before["reuse_count"],
        }
        logger.info(
            "walk-forward IO 占比: load_panel %.3fs (%.1f%% of %.1fms) | 扫盘 %d 次 命中 %d 复用 %d",
            io_seconds, io_pct, elapsed_ms,
            cache_telemetry["scans"], cache_telemetry["hits"], cache_telemetry["single_flight_reuses"],
        )

        return {
            "objective": cfg.objective,
            "direction": direction,
            "n_folds": len(valid_records),
            "n_skipped": len(skipped),
            "n_planned_folds": n_total,
            "folds": valid_records,
            "skipped": skipped,
            "summary": summary,
            "cache_telemetry": cache_telemetry,
            "shared_market_data": has_shared_matrix,
            "shared_market_data_bytes": shared_matrix_bytes,
            "shared_market_data_status": shared_matrix_status,
            "elapsed_ms": elapsed_ms,
        }
