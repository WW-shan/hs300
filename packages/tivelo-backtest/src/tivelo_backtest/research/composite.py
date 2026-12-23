"""Legacy daily composite declarations and signal merging."""

from dataclasses import dataclass
from typing import Any

import numpy as np

from .matrix import SignalMatrix, make_signal_matrix

MAX_COMPOSITE_CHILDREN = 8
_NEUTRAL_NORM = 0.5


@dataclass(frozen=True)
class CompositeChild:
    """叠加策略的一个子策略引用。"""

    strategy_id: str
    weight: float


@dataclass(frozen=True)
class CompositeSpec:
    """叠加策略的子策略声明（无业务代码，仅引用与权重）。

    引用合法性与一致性由 _load_all 两阶段校验保证：子策略必须存在、
    非嵌套、asset_types 一致、数量 ≤ MAX_COMPOSITE_CHILDREN。
    """

    children: tuple[CompositeChild, ...]


def parse_composite_children(raw: Any) -> CompositeSpec:
    """解析 META["children"] 为 CompositeSpec。

    每项形如 {"strategy_id": "xxx", "weight": 0.4}。仅做结构和权重校验:
    - 非空 list, 每项含合法 strategy_id 与非负 weight
    - 数量 <= MAX_COMPOSITE_CHILDREN (超出在加载期拒绝, 避免信号计算成本爆炸)
    子策略的存在性/非嵌套/asset_types 一致性由 _load_all 两阶段校验保证。
    """
    if not isinstance(raw, list) or not raw:
        raise ValueError("composite strategy META['children'] must be a non-empty list")
    if len(raw) > MAX_COMPOSITE_CHILDREN:
        raise ValueError(
            f"composite strategy children count {len(raw)} exceeds limit {MAX_COMPOSITE_CHILDREN}"
        )
    children: list[CompositeChild] = []
    seen: set[str] = set()
    for i, item in enumerate(raw):
        if not isinstance(item, dict):
            raise ValueError(f"composite children[{i}] must be a dict")
        cid = item.get("strategy_id")
        if not isinstance(cid, str) or not cid:
            raise ValueError(f"composite children[{i}] missing non-empty 'strategy_id'")
        if cid in seen:
            raise ValueError(f"composite children[{i}] duplicate strategy_id {cid!r}")
        seen.add(cid)
        weight = item.get("weight", 1.0)
        if isinstance(weight, bool):
            raise ValueError(f"composite children[{i}] weight must be a number")
        try:
            weight = float(weight)
        except (TypeError, ValueError, OverflowError) as e:
            raise ValueError(f"composite children[{i}] weight must be a number") from e
        if not np.isfinite(weight) or weight < 0:
            raise ValueError(f"composite children[{i}] weight must be finite and >= 0")
        children.append(CompositeChild(strategy_id=cid, weight=weight))
    return CompositeSpec(children=tuple(children))


def _hold_masks_from_entries(entries: list[np.ndarray], max_hold: int) -> list[np.ndarray]:
    """计算每个子策略的持仓窗口掩码。

    hold_mask_i[t, a] = True 当且仅当存在 t' <= t 使 entry_i[t', a] 触发,
    且 t - t' < max_hold(即仍在最长持仓期内, 未被 max_hold 强制平仓)。
    实现用前向填充: 从每个 entry 起向前扩展 max_hold-1 个 bar 为 True。
    """
    if max_hold <= 0:
        max_hold = 1
    masks: list[np.ndarray] = []
    for entry in entries:
        raw = entry.astype(bool, copy=False)
        # 对每个 asset 列, 把 True 向前传播 max_hold 个 bar。
        # 用按行位移 OR 实现: mask[t] |= raw[t-k] for k in [0, max_hold-1]
        mask = np.zeros_like(raw)
        window = raw.copy()
        mask |= window
        for _k in range(1, max_hold):
            window = np.roll(window, 1, axis=0)
            window[0, :] = False  # roll 会在顶部环绕, 置零防未来泄漏
            mask |= window
        masks.append(mask)
    return masks


def _normalized_ranks(values: np.ndarray) -> np.ndarray:
    """只在有分的命中项间排名。并列取平均名次，缺分或无法排名时取中性分。"""
    n = values.size
    if n <= 1:
        return np.full(n, _NEUTRAL_NORM)
    finite = np.isfinite(values)
    if not finite.all():
        norm = np.full(n, _NEUTRAL_NORM)
        norm[finite] = _normalized_ranks(values[finite])
        return norm
    order = np.argsort(-values, kind="stable")
    ordered = values[order]
    ties = ordered[1:] == ordered[:-1]
    if ties.any():
        bounds = np.concatenate(([0], np.flatnonzero(~ties) + 1, [n]))
        ranks = np.repeat((bounds[:-1] + bounds[1:] - 1) / 2, np.diff(bounds))
    else:
        ranks = np.arange(n, dtype=np.float64)
    norm = np.empty(n, dtype=np.float64)
    norm[order] = 1 - ranks / (n - 1)
    return norm


def merge_entry_scores(
    entries: list[np.ndarray],
    scores: list[np.ndarray],
    weights: list[float],
    merge_mode: str,
    min_confirm: int,
) -> tuple[np.ndarray, np.ndarray]:
    """选股与回测共用。各子先按当日全部命中项排名，再对入围标的分别加权。"""
    shape = entries[0].shape
    if merge_mode == "intersect":
        required = min_confirm if min_confirm and min_confirm > 0 else len(entries)
        merged_entry = np.sum(entries, axis=0, dtype=np.int32) >= required
    else:
        merged_entry = np.logical_or.reduce(entries)

    # 常规正权重可直接累加。只在零权重或可能溢出、下溢时才按各自命中项缩放。
    limits = np.finfo(np.float64)
    max_weight = None
    if any(w < limits.tiny or w >= limits.max / len(entries) for w in weights):
        max_weight = np.zeros(shape, dtype=np.float64)
        for hits, weight in zip(entries, weights, strict=True):
            np.maximum(max_weight, weight, out=max_weight, where=hits)

    # 逐个子策略累加，不分配 (子策略数, 日期数, 标的数) 的浮点矩阵。
    blended = np.zeros(shape, dtype=np.float64)
    weight_sum = np.zeros(shape, dtype=np.float64)
    for hits, raw, weight in zip(entries, scores, weights, strict=True):
        raw = np.asarray(raw)
        relative = hits * float(weight)
        if max_weight is not None:
            # 本标的命中项权重全为零时，各自按 1 计，退化为等权。
            relative = np.divide(relative, max_weight, out=hits.astype(float), where=max_weight > 0)
        weight_sum += relative
        for t in np.flatnonzero(hits.any(axis=1)):
            idx = np.flatnonzero(hits[t])
            relative[t, idx] *= _normalized_ranks(np.asarray(raw[t, idx], dtype=np.float64))
        blended += relative
    np.divide(blended, weight_sum, out=blended, where=merged_entry)
    blended[~merged_entry] = 0.0
    blended *= 100
    return merged_entry, blended


def merge_signal_matrices(
    shape: tuple[int, int],
    sigs: list[SignalMatrix],
    children: list[tuple[str, float]],
    merge_mode: str,
    min_confirm: int,
    max_hold: int,
) -> SignalMatrix:
    """回测合并: 产出合并 entry/exit/score/entry_signal_code 矩阵。

    Args:
        shape: (n_times, n_assets)
        sigs: 各子策略 SignalMatrix(顺序与 children 对齐)
        children: [(strategy_id, weight), ...]
        merge_mode / min_confirm: union 或 intersect，非正交集阈值表示全部
        max_hold: 全局最长持仓天数, 用于退出投影窗口封顶

    返回合并后的 SignalMatrix。
    """
    n_children = len(sigs)
    if n_children == 0:
        return make_signal_matrix(shape)

    entries = [np.asarray(s.entry, dtype=bool) for s in sigs]
    merged_entry, merged_score = merge_entry_scores(
        entries, [s.score for s in sigs], [w for _, w in children], merge_mode, min_confirm,
    )

    # ── exit 来源投影 ──
    # 每个子策略的 exit 仅在自己持仓窗口内生效, 不串平其他子的仓位。
    hold_masks = _hold_masks_from_entries(entries, max_hold)
    merged_exit = np.zeros(shape, dtype=bool)
    for i, s in enumerate(sigs):
        child_exit = np.asarray(s.exit, dtype=bool)
        merged_exit |= child_exit & hold_masks[i]

    # ── entry_signal_code: 来源标记 ──
    # code = 命中的第一个子策略索引; -1 表示无命中。归因用。
    entry_codes = np.full(shape, -1, dtype=np.int16)
    for i in range(n_children):
        # 只给尚未标记的命中点打 code(第一个命中优先), 避免覆盖。
        untagged = (entry_codes == -1) & entries[i]
        entry_codes[untagged] = i

    # exit_signal_code 沿用 -1(无独立信号来源); 回测按 "signal" reason 归因即可。
    exit_codes = np.full(shape, -1, dtype=np.int16)

    # entry_signal_ids 映射表: code i → "composite:child_id"
    entry_signal_ids = tuple(f"composite:{cid}" for cid, _ in children)

    return make_signal_matrix(
        shape,
        entry=merged_entry.astype(np.uint8),
        exit=merged_exit.astype(np.uint8),
        score=merged_score.astype(np.float32),
        entry_signal_code=entry_codes,
        exit_signal_code=exit_codes,
        entry_signal_ids=entry_signal_ids,
    )
