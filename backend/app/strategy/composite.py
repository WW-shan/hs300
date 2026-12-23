"""叠加策略合并器 — 策略与回测共用的纯函数。

为什么单独成模块: 策略(StrategyEngine._run_composite_strategy)和回测
(StrategyBacktestService)都要合并子策略结果, 必须共享同一套口径, 否则会出现
"策略与回测使用不同逻辑"的金融错误(CONTRIBUTING §5.1)。

两种合并入口:
- merge_results: 策略合并。输入各子 StrategyResult, 输出合并后的 StrategyResult。
- merge_signal_matrices: 回测合并。输入各子 SignalMatrix, 输出合并后的 SignalMatrix。

合并语义(首版):
- entry: union=OR(entries); intersect=Σ(entries) >= min_confirm
- score: 各子内部按 score 降序排名归一到 [0,1], 命中子策略间按权重加权。
         排名是相对位置, 跨子策略天然可比, 不依赖各子 per-strategy 的 min-max 量纲。
- exit(回测): 来源投影。每个子策略 i 的 exit 仅在它自己 entry 后的持仓窗口内生效,
              避免"B 的退出信号平掉 A 的仓位"。窗口由全局 max_hold 封顶。

退出投影的金融正确性: 现有撮合引擎(engine.py:993)读全局 matrix.exit, 不区分来源。
若直接 OR(exit) 会产生"幽灵平仓"(B 把 A 选的仓位卖掉)。来源投影在合并器(撮合前)
解决, 撮合层零改动。
"""
from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

import numpy as np
from tivelo_backtest.research.composite import _hold_masks_from_entries as _hold_masks_from_entries
from tivelo_backtest.research.composite import merge_entry_scores
from tivelo_backtest.research.composite import merge_signal_matrices as merge_signal_matrices

if TYPE_CHECKING:
    from app.strategy.engine import StrategyResult


def merge_results(
    results: list[StrategyResult],
    children_weights: list[float],
    merge_mode: str,
    min_confirm: int,
    *,
    as_of: date,
    strategy_id: str,
    elapsed_ms: float = 0.0,
) -> StrategyResult:
    """策略合并: 按 symbol 聚合各子结果, 标准化排名加权融合 score。

    Args:
        results: 各子策略的 StrategyResult(顺序与 children_weights 对齐)
        children_weights: 各子权重(顺序对齐)
        merge_mode: "union"(任一命中即入选) | "intersect"(至少 min_confirm 个命中)
        min_confirm: intersect 模式下命中的最少子策略数; <=0 视为全部子策略
        as_of / strategy_id: 合并结果归属(composite 自身)
    """
    from app.strategy.engine import StrategyResult

    if not results:
        return StrategyResult(as_of=as_of, strategy_id=strategy_id, elapsed_ms=elapsed_ms)

    # rows 也是命中凭证。矩阵子策略的非有限分在展示行清成 None，scores 中可能保留零占位。
    children = []
    for result in results:
        raw = dict(result.scores)
        for row in result.rows:
            if not row.get("symbol"):
                continue
            symbol = str(row["symbol"])
            if symbol not in raw or ("score" in row and row["score"] is None and raw[symbol] == 0):
                raw[symbol] = np.nan
        children.append(raw)

    # 矩阵的标的轴按代码升序。使最终同分时的稳定排序、截断也与回测一致。
    symbols = sorted(set().union(*children))
    entries = [np.array([[s in child for s in symbols]], dtype=bool) for child in children]
    raw_scores = [np.array([[child.get(s, np.nan) for s in symbols]], dtype=np.float64) for child in children]
    entry, blended = merge_entry_scores(entries, raw_scores, children_weights, merge_mode, min_confirm)
    scores = {symbols[i]: round(float(blended[0, i]), 4) for i in np.flatnonzero(entry[0])}

    total = len(scores)
    return StrategyResult(
        as_of=as_of,
        strategy_id=strategy_id,
        rows=[],
        total=total,
        elapsed_ms=elapsed_ms,
        scores=scores,
    )
