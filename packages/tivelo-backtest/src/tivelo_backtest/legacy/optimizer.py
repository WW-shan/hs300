"""Shared parameter grid and scoring rules for TSP compatibility optimizers."""

from __future__ import annotations

import itertools
import math
from fractions import Fraction

# 组合数硬上限 — 防止参数网格爆炸 (每组一次回测, 过大直接拒绝)。
GRID_MAX_COMBINATIONS = 2000

# 需最小化的目标 (值越小越好); 其余默认最大化。
# 注意: max_drawdown / mc_maxdd_* 为负值, 最大化其带符号值 = 回撤越小越好, 故仍归为 max。
_MINIMIZE_OBJECTIVES = {"avg_holding_days"}

# 可作主目标的指标: 方向语义明确、跨参数组可比、不随交易数退化。
# max_drawdown / mc_maxdd_* 为负值, 最大化带符号值 = 回撤越小越好。
PRIMARY_OBJECTIVES: frozenset[str] = frozenset(
    {
        "sortino",
        "sharpe",
        "calmar",
        "annual_return",
        "total_return",
        "profit_factor",
        "max_drawdown",
        "mc_maxdd_p50",
        "mc_maxdd_p95",
        "avg_pnl",
        "median_pnl",
    }
)

# 退化目标: 交易数少时可被运气推到极端 (3 笔全胜 = win_rate 100%), 只作展示列
# 或约束条件, 不得作主排名目标。
DEGENERATE_OBJECTIVES: frozenset[str] = frozenset(
    {
        "win_rate",
        "avg_holding_days",
        "n_trades",
    }
)


def validate_primary_objective(objective: str) -> None:
    """主目标必须在白名单内, 否则抛 ValueError (端点转 400)。"""
    if objective not in PRIMARY_OBJECTIVES:
        raise ValueError(
            f"'{objective}' 不适合作稳健优化的主目标 (交易数少时会退化); "
            f"可选: {sorted(PRIMARY_OBJECTIVES)}"
        )


def trades_ok(stats: dict, min_trades: int) -> bool:
    """最小交易数门槛: stats 的 n_trades 达标才有效; min_trades<=0 表示关闭。

    缺失 n_trades 按不达标处理 (fail-closed: 宁可误杀也不让无交易组合登顶)。
    """
    if min_trades is None or min_trades <= 0:
        return True
    n = stats.get("n_trades")
    return isinstance(n, (int, float)) and n >= min_trades


def _number(param_id: str, field: str, value) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f"参数 '{param_id}' 的{field}必须为有限数字") from None
    if not math.isfinite(number):
        raise ValueError(f"参数 '{param_id}' 的{field}必须为有限数字")
    return number


def _boolean(param_id: str, value) -> bool:
    if isinstance(value, str):
        value = value.strip().lower()
    if value in (True, "true", "1", "on", "yes", "y", "t"):
        return True
    if value in (False, "false", "0", "off", "no", "n", "f"):
        return False
    raise ValueError(f"参数 '{param_id}' 的候选值 {value!r} 不是布尔值")


def _check_budget(total: int) -> None:
    if total > GRID_MAX_COMBINATIONS:
        raise ValueError(
            f"参数组合数 {total} 超过上限 {GRID_MAX_COMBINATIONS}, 请增大 step 或缩小范围"
        )


def _axis(param_id: str, spec, pmeta: dict, *, count_only: bool) -> tuple[int, list]:
    """校验单个参数，计数时不生成完整的数值范围。"""
    p_type = pmeta["type"]
    numeric = p_type in ("float", "int")
    lower = upper = None
    if numeric:
        if pmeta.get("min") is not None:
            lower = _number(param_id, "min", pmeta["min"])
        if pmeta.get("max") is not None:
            upper = _number(param_id, "max", pmeta["max"])

    def check_bounds(num):
        if lower is not None and num < lower - 1e-9:
            raise ValueError(f"参数 '{param_id}' 的候选值 {num} 超出范围 (< min {lower})")
        if upper is not None and num > upper + 1e-9:
            raise ValueError(f"参数 '{param_id}' 的候选值 {num} 超出范围 (> max {upper})")

    if isinstance(spec, dict) and "values" not in spec:
        if not numeric:
            raise ValueError(
                f"参数 '{param_id}' 为 {p_type} 型, 不支持 min/max/step 展开, 请给候选值列表"
            )

        # 按输入的十进制值计算步数，避免 0.1~0.3 丢端点和极小步长被固定精度抹平。
        def field(name, default):
            value = spec.get(name, pmeta.get(name, default))
            return Fraction(str(_number(param_id, name, value)))

        lo, hi, step = field("min", 0), field("max", 0), field("step", None)
        if step <= 0:
            raise ValueError(f"参数 '{param_id}' 的 step 必须为正数")
        if hi < lo:
            raise ValueError(f"参数 '{param_id}' 的 max < min")
        # 保留旧接口对浮点计算式端点的容差，但最后一项不得越过用户给出的上限。
        steps = math.floor((hi - lo) / step + Fraction(1, 10**9))
        last = min(lo + steps * step, hi)
        check_bounds(float(lo))
        check_bounds(float(last))
        # 整数轴沿用 round 的偶数舍入。小于 1 的步长覆盖连续整数，
        # 从半整数按 1 递增时只生成偶数。直接枚举去重结果，避免展开密集小数网格。
        if p_type == "int":
            if step < 1 or (step == 1 and lo.denominator == 2):
                step = 1 if step < 1 else 2
                lo = round(lo)
                steps = (round(last) - lo) // step
            size = steps + 1
            if count_only:
                return size, []
            _check_budget(size)
            return size, [round(lo + i * step) for i in range(size)]
        size = steps + 1
        if count_only and size > GRID_MAX_COMBINATIONS:
            return size, []
        _check_budget(size)
        values = list(dict.fromkeys(float(min(lo + i * step, last)) for i in range(size)))
        return len(values), values

    raw = spec["values"] if isinstance(spec, dict) else spec
    if not isinstance(raw, list):
        raise ValueError(f"参数 '{param_id}' 的网格 spec 必须是候选值列表或 {{min,max,step}} 字典")
    if not raw:
        raise ValueError(f"参数 '{param_id}' 的候选值为空")

    # 显式列表按归一化后的值去重保序，限制的是不同候选数。
    seen = set()
    values = []
    for value in raw:
        if numeric:
            num = _number(param_id, "候选值", value)
            check_bounds(num)
            value = round(num) if p_type == "int" else num
        elif p_type == "bool":
            value = _boolean(param_id, value)
        elif p_type == "select" and value not in pmeta.get("options", []):
            raise ValueError(
                f"参数 '{param_id}' 的候选值 {value!r} 不在 options {pmeta.get('options')} 中"
            )
        key = (type(value), value)
        try:
            if key in seen:
                continue
            seen.add(key)
        except TypeError:
            raise ValueError(f"参数 '{param_id}' 的候选值必须为标量") from None
        if not count_only:
            _check_budget(len(seen))
            values.append(value)
    return len(seen), values


def _candidates_for(param_id: str, spec, pmeta: dict) -> list:
    """解析显式列表、{values: [...]} 或 {min, max, step} 范围。"""
    return _axis(param_id, spec, pmeta, count_only=False)[1]


def _grid_axes(params_meta: list[dict], param_grid: dict):
    if not param_grid:
        raise ValueError("参数网格为空, 至少需要一个可扫参数")
    by_id = {p["id"]: p for p in params_meta}
    for pid, spec in param_grid.items():
        if pid not in by_id:
            raise ValueError(f"参数 '{pid}' 在该策略中不存在")
        yield pid, spec, by_id[pid]


def _grid_candidates(params_meta: list[dict], param_grid: dict) -> dict[str, list]:
    """校验整个 param_grid, 返回 {param_id: [候选值...]}。"""
    result: dict[str, list] = {}
    total = 1
    for pid, spec, meta in _grid_axes(params_meta, param_grid):
        result[pid] = _candidates_for(pid, spec, meta)
        total *= len(result[pid])
        _check_budget(total)
    return result


def count_combinations(params_meta: list[dict], param_grid: dict) -> int:
    """预判组合总数，允许返回超过执行上限的计数。"""
    return math.prod(
        _axis(pid, spec, meta, count_only=True)[0]
        for pid, spec, meta in _grid_axes(params_meta, param_grid)
    )


def expand_param_grid(params_meta: list[dict], param_grid: dict) -> list[dict]:
    """校验并展开为参数组合列表，超过 GRID_MAX_COMBINATIONS 直接拒绝。"""
    cands = _grid_candidates(params_meta, param_grid)
    return [dict(zip(cands, values, strict=True)) for values in itertools.product(*cands.values())]


def objective_value(stats: dict, objective: str, direction: str) -> float:
    """从 stats 提取目标值并转为"越大越好"的可比分数 (None/缺失 -> 最差)。"""
    raw = stats.get(objective)
    if raw is None:
        return float("-inf")
    try:
        v = float(raw)
    except (TypeError, ValueError):
        return float("-inf")
    if v != v or v in (float("inf"), float("-inf")):  # nan/inf
        return float("-inf")
    return -v if direction == "min" else v


def default_direction(objective: str) -> str:
    return "min" if objective in _MINIMIZE_OBJECTIVES else "max"
