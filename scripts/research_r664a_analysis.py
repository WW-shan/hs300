"""Pure analysis helpers for the R664A recovery study.

This module deliberately contains no backtest execution, manifest loading,
preregistration, recovery orchestration, Newey-West, or BH-FDR selection.  It
imports the frozen R664 module only for shared constants and the aligned
candidate-minus-base return helper.
"""

from __future__ import annotations

import copy
import importlib.util
import math
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

# Bound component of R664A, not an independent research result runner.
RESEARCH_CONTRACT_HELPER_FOR = "data/factor_research/research/r664a_factor_reuse_preregistration.json"


BASE_EXCESS_SHARPE_IS_PROXY = True
BASE_EXCESS_SHARPE_PROXY_DEFINITION = "r630_excess_hs300_annual_over_strategy_sharpe_vol_proxy"
BASE_EXCESS_SHARPE_PROXY_NOTE = (
    "Base-reference diagnostic only; risk_return profiles use R651 daily excess-return Sharpe."
)
RISK_RETURN_PARETO_DIMENSIONS = (
    "mean_incremental_excess_annual",
    "min_incremental_sharpe",
    "worst_fold_max_drawdown",
)
INCREMENTAL_SHARPE_DEFINITION = (
    "annualized_mean_over_sample_stdev_of_aligned_daily_candidate_minus_base_returns"
)


def _load_base() -> Any:
    name = "research_r664_factor_reuse"
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    path = Path(__file__).resolve().parents[1] / "scripts" / "research_r664_factor_reuse.py"
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load R664 base module: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


base = _load_base()


def _finite_or_none(value: Any) -> float | None:
    """Return a finite float, or None for None/bool/NaN/inf/non-numeric."""
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _int_or_none(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(number) or not number.is_integer():
        return None
    return int(number)


def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _compound(values: Sequence[float | None]) -> float | None:
    if any(value is None for value in values):
        return None
    result = 1.0
    for value in values:
        result *= 1.0 + float(value)
    return result - 1.0


def _mean(values: Sequence[float | None]) -> float | None:
    if any(value is None for value in values):
        return None
    return sum(float(value) for value in values) / len(values)


def _min(values: Sequence[float | None]) -> float | None:
    if any(value is None for value in values):
        return None
    return min(float(value) for value in values)


def _variant_spec(variant: str) -> dict[str, Any]:
    try:
        return next(item for item in base.variant_specs() if item["variant"] == variant)
    except StopIteration:
        return {
            "variant": variant,
            "source": variant,
            "kind": "unknown",
            "candidate_key": None,
            "mode": None,
            "candidate_weight": None,
            "max_positions": getattr(base, "BASE_MAX_POSITIONS", None),
            "industry_cap": getattr(base, "BASE_INDUSTRY_CAP", None),
        }


def _order(variant: str) -> int:
    try:
        return list(base.VARIANT_ORDER).index(variant)
    except ValueError:
        return len(tuple(base.VARIANT_ORDER))


def _require_run(all_runs: Mapping[str, Mapping[str, Any]], key: str) -> Mapping[str, Any]:
    run = all_runs.get(key)
    if not isinstance(run, Mapping):
        raise KeyError(f"R664A missing run: {key}")
    return run


def aggregate_fold_point(
    variant: str,
    all_runs: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    """Aggregate one variant's three train folds without forging missing values.

    The returned ``fold_excess_sharpe`` values are the R630 proxy used by the
    R664 base reference, not the R651 daily-excess Sharpe.  The proxy is marked
    explicitly in the returned dictionary.
    """
    spec = _variant_spec(variant)
    fold_rows: dict[str, dict[str, Any]] = {}
    fold_excess_annual: dict[str, float | None] = {}
    fold_excess_sharpe: dict[str, float | None] = {}
    unknown: dict[str, str] = {}
    total_returns: list[float | None] = []
    benchmark_returns: list[float | None] = []
    max_drawdowns: list[float | None] = []
    trade_counts: list[int | None] = []

    for fold in base.FOLDS:
        fold_id = str(fold["id"])
        run = _require_run(all_runs, f"{variant}|{fold_id}|2x")
        stats = _mapping(run.get("stats"))
        metrics = _mapping(run.get("metrics"))
        comparison = _mapping(metrics.get("comparison"))

        total_return = _finite_or_none(stats.get("total_return"))
        excess_annual = _finite_or_none(metrics.get("excess_hs300_annual"))
        excess_sharpe = _finite_or_none(metrics.get("excess_sharpe"))
        benchmark_return = _finite_or_none(comparison.get("hs300_return"))
        max_drawdown = _finite_or_none(stats.get("max_drawdown"))
        trade_count = _int_or_none(run.get("trade_count"))

        for key, value in (
            (f"{fold_id}.stats.total_return", total_return),
            (f"{fold_id}.metrics.excess_hs300_annual", excess_annual),
            (f"{fold_id}.metrics.excess_sharpe", excess_sharpe),
            (f"{fold_id}.metrics.comparison.hs300_return", benchmark_return),
            (f"{fold_id}.stats.max_drawdown", max_drawdown),
            (f"{fold_id}.trade_count", trade_count),
        ):
            if value is None:
                unknown[key] = "missing_or_nonfinite"

        fold_excess_annual[fold_id] = excess_annual
        fold_excess_sharpe[fold_id] = excess_sharpe
        total_returns.append(total_return)
        benchmark_returns.append(benchmark_return)
        max_drawdowns.append(max_drawdown)
        trade_counts.append(trade_count)
        fold_rows[fold_id] = {
            "label": str(fold_id).upper(),
            "start": str(fold["start"]),
            "end": str(fold["end"]),
            "run_id": run.get("run_id"),
            "manifest_path": run.get("manifest_path"),
            "manifest_sha256": run.get("manifest_sha256"),
            "stats": dict(stats),
            "metrics": dict(metrics),
            "trade_count": trade_count,
        }

    total_strategy_return = _compound(total_returns)
    total_hs300_return = _compound(benchmark_returns)
    total_excess_hs300 = (
        total_strategy_return - total_hs300_return
        if total_strategy_return is not None and total_hs300_return is not None
        else None
    )
    trade_count_total = (
        sum(int(value) for value in trade_counts)
        if all(value is not None for value in trade_counts)
        else None
    )

    return {
        "parameter": variant,
        "variant": variant,
        "slot": spec.get("source", variant),
        "label": variant,
        "order": _order(variant),
        "params": {
            "variant": variant,
            "max_positions": spec.get("max_positions"),
            "industry_cap": spec.get("industry_cap"),
            "candidate_key": spec.get("candidate_key"),
            "mode": spec.get("mode"),
            "candidate_weight": spec.get("candidate_weight"),
        },
        "fold_excess_hs300_annual": fold_excess_annual,
        "fold_excess_sharpe": fold_excess_sharpe,
        "min_excess_sharpe": _min(list(fold_excess_sharpe.values())),
        "mean_excess_sharpe": _mean(list(fold_excess_sharpe.values())),
        "mean_excess_hs300_annual": _mean(list(fold_excess_annual.values())),
        "total_strategy_return": total_strategy_return,
        "total_hs300_return": total_hs300_return,
        "total_excess_hs300": total_excess_hs300,
        "worst_fold_max_drawdown": _min(max_drawdowns),
        "trade_count": trade_count_total,
        "unknown_reasons": unknown,
        "fold_rows": fold_rows,
        "excess_sharpe_is_proxy": BASE_EXCESS_SHARPE_IS_PROXY,
        "excess_sharpe_definition": BASE_EXCESS_SHARPE_PROXY_DEFINITION,
        "excess_sharpe_note": BASE_EXCESS_SHARPE_PROXY_NOTE,
    }


def _incremental_sharpe(values: Sequence[float]) -> float | None:
    if len(values) < 2:
        return None
    if any(not math.isfinite(float(value)) for value in values):
        return None
    mean = sum(float(value) for value in values) / len(values)
    variance = sum((float(value) - mean) ** 2 for value in values) / (len(values) - 1)
    if variance <= 0.0 or not math.isfinite(variance):
        return None
    return mean / math.sqrt(variance) * math.sqrt(252.0)


def _selection_reasons(point: Mapping[str, Any]) -> tuple[float | None, list[str]]:
    folds = point.get("fold_incremental_excess_annual")
    folds = folds if isinstance(folds, Mapping) else {}
    fold_values = [_finite_or_none(folds.get(fold["id"])) for fold in base.FOLDS]
    mean_excess = _mean(fold_values)
    min_sharpe = _finite_or_none(point.get("min_incremental_sharpe"))
    compounded = _finite_or_none(point.get("compounded_incremental_return"))
    worst_mdd = _finite_or_none(point.get("worst_fold_max_drawdown"))

    reasons: list[str] = []
    if any(value is None for value in fold_values):
        reasons.append("unknown_fold_incremental_excess_annual")
    if mean_excess is None:
        reasons.append("unknown_mean_incremental_excess_annual")
    elif mean_excess <= 0.0:
        reasons.append("nonpositive_mean_incremental_excess")
    if min_sharpe is None:
        reasons.append("unknown_min_incremental_sharpe")
    elif min_sharpe <= 0.0:
        reasons.append("nonpositive_min_incremental_sharpe")
    if compounded is None:
        reasons.append("unknown_compounded_incremental_return")
    elif compounded <= 0.0:
        reasons.append("nonpositive_compounded_incremental_return")
    if worst_mdd is None:
        reasons.append("unknown_worst_fold_max_drawdown")
    return mean_excess, reasons


def aggregate_incremental_fold_point(
    variant: str,
    all_runs: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    """Aggregate candidate-minus-base increments with explicit unknowns."""
    spec = _variant_spec(variant)
    base_variant = str(base.BASE_VARIANT)
    fold_rows: dict[str, dict[str, Any]] = {}
    fold_delta_excess: dict[str, float | None] = {}
    fold_delta_total: dict[str, float | None] = {}
    fold_incremental_sharpe: dict[str, float | None] = {}
    unknown: dict[str, str] = {}
    candidate_totals: list[float | None] = []
    base_totals: list[float | None] = []
    candidate_max_drawdowns: list[float | None] = []
    candidate_trade_counts: list[int | None] = []
    base_trade_counts: list[int | None] = []

    for fold in base.FOLDS:
        fold_id = str(fold["id"])
        run = _require_run(all_runs, f"{variant}|{fold_id}|2x")
        base_run = _require_run(all_runs, f"{base_variant}|{fold_id}|2x")
        stats = _mapping(run.get("stats"))
        base_stats = _mapping(base_run.get("stats"))
        metrics = _mapping(run.get("metrics"))
        base_metrics = _mapping(base_run.get("metrics"))

        candidate_excess = _finite_or_none(metrics.get("excess_hs300_annual"))
        base_excess = _finite_or_none(base_metrics.get("excess_hs300_annual"))
        delta_excess = (
            candidate_excess - base_excess
            if candidate_excess is not None and base_excess is not None
            else None
        )
        if candidate_excess is None:
            unknown[f"{fold_id}.metrics.excess_hs300_annual"] = "missing_or_nonfinite"
        if base_excess is None:
            unknown[f"{fold_id}.base.metrics.excess_hs300_annual"] = "missing_or_nonfinite"

        candidate_total = _finite_or_none(stats.get("total_return"))
        base_total = _finite_or_none(base_stats.get("total_return"))
        delta_total = (
            candidate_total - base_total
            if candidate_total is not None and base_total is not None
            else None
        )
        if candidate_total is None:
            unknown[f"{fold_id}.stats.total_return"] = "missing_or_nonfinite"
        if base_total is None:
            unknown[f"{fold_id}.base.stats.total_return"] = "missing_or_nonfinite"

        candidate_mdd = _finite_or_none(stats.get("max_drawdown"))
        if candidate_mdd is None:
            unknown[f"{fold_id}.stats.max_drawdown"] = "missing_or_nonfinite"
        candidate_trades = _int_or_none(run.get("trade_count"))
        base_trades = _int_or_none(base_run.get("trade_count"))
        if candidate_trades is None:
            unknown[f"{fold_id}.trade_count"] = "missing_or_nonfinite"
        if base_trades is None:
            unknown[f"{fold_id}.base.trade_count"] = "missing_or_nonfinite"

        try:
            difference = base._aligned_daily_return_difference(run, base_run)
            incremental_sharpe = _incremental_sharpe(difference)
        except (KeyError, TypeError, ValueError, RuntimeError, AttributeError) as exc:
            incremental_sharpe = None
            unknown[f"{fold_id}.incremental_sharpe"] = f"curve_unavailable:{type(exc).__name__}"
        if incremental_sharpe is None and f"{fold_id}.incremental_sharpe" not in unknown:
            unknown[f"{fold_id}.incremental_sharpe"] = "missing_or_nonfinite"

        fold_delta_excess[fold_id] = delta_excess
        fold_delta_total[fold_id] = delta_total
        fold_incremental_sharpe[fold_id] = incremental_sharpe
        candidate_totals.append(candidate_total)
        base_totals.append(base_total)
        candidate_max_drawdowns.append(candidate_mdd)
        candidate_trade_counts.append(candidate_trades)
        base_trade_counts.append(base_trades)
        fold_rows[fold_id] = {
            "label": str(fold_id).upper(),
            "start": str(fold["start"]),
            "end": str(fold["end"]),
            "run_id": run.get("run_id"),
            "manifest_path": run.get("manifest_path"),
            "manifest_sha256": run.get("manifest_sha256"),
            "base_run_id": base_run.get("run_id"),
            "base_manifest_sha256": base_run.get("manifest_sha256"),
            "candidate_stats": dict(stats),
            "base_stats": dict(base_stats),
            "candidate_metrics": dict(metrics),
            "base_metrics": dict(base_metrics),
            "delta_excess_hs300_annual": delta_excess,
            "delta_total_return": delta_total,
            "incremental_sharpe": incremental_sharpe,
            "candidate_trade_count": candidate_trades,
            "base_trade_count": base_trades,
        }

    compounded_candidate = _compound(candidate_totals)
    compounded_base = _compound(base_totals)
    compounded_incremental = (
        compounded_candidate - compounded_base
        if compounded_candidate is not None and compounded_base is not None
        else None
    )
    point = {
        "parameter": variant,
        "variant": variant,
        "slot": spec.get("source", variant),
        "label": variant,
        "order": _order(variant),
        "params": {
            "variant": variant,
            "max_positions": spec.get("max_positions"),
            "industry_cap": spec.get("industry_cap"),
            "candidate_key": spec.get("candidate_key"),
            "mode": spec.get("mode"),
            "candidate_weight": spec.get("candidate_weight"),
        },
        "base_variant": base_variant,
        "fold_incremental_excess_annual": fold_delta_excess,
        "fold_incremental_total_return": fold_delta_total,
        "fold_incremental_sharpe": fold_incremental_sharpe,
        "min_incremental_sharpe": _min(list(fold_incremental_sharpe.values())),
        "mean_incremental_sharpe": _mean(list(fold_incremental_sharpe.values())),
        "mean_incremental_excess_annual": _mean(list(fold_delta_excess.values())),
        "total_incremental_return": (
            sum(float(value) for value in fold_delta_total.values())
            if all(value is not None for value in fold_delta_total.values())
            else None
        ),
        "compounded_incremental_return": compounded_incremental,
        "worst_fold_max_drawdown": _min(candidate_max_drawdowns),
        "trade_count": (
            sum(int(value) for value in candidate_trade_counts)
            if all(value is not None for value in candidate_trade_counts)
            else None
        ),
        "base_trade_count": (
            sum(int(value) for value in base_trade_counts)
            if all(value is not None for value in base_trade_counts)
            else None
        ),
        "unknown_reasons": unknown,
        "fold_rows": fold_rows,
        "incremental_sharpe_definition": INCREMENTAL_SHARPE_DEFINITION,
    }
    mean_excess, reasons = _selection_reasons(point)
    point["mean_incremental_excess_annual"] = mean_excess
    point["selection_eligible"] = not reasons
    point["exclusion_reasons"] = reasons
    return point


def _dominates(
    left: Mapping[str, Any], right: Mapping[str, Any], dimensions: Sequence[str]
) -> bool:
    left_values = [float(left[dimension]) for dimension in dimensions]
    right_values = [float(right[dimension]) for dimension in dimensions]
    return all(
        left_value >= right_value - 1e-12
        for left_value, right_value in zip(left_values, right_values, strict=True)
    ) and any(
        left_value > right_value + 1e-12
        for left_value, right_value in zip(left_values, right_values, strict=True)
    )


def _pareto_frontier(
    points: Sequence[Mapping[str, Any]],
    dimensions: Sequence[str],
) -> list[str]:
    frontier: list[str] = []
    for candidate in points:
        dominated = any(
            other["parameter"] != candidate["parameter"]
            and _dominates(other, candidate, dimensions)
            for other in points
        )
        if not dominated:
            frontier.append(str(candidate["parameter"]))
    return frontier


def _desc_metric(value: Any) -> float:
    number = _finite_or_none(value)
    return -number if number is not None else math.inf


def _selection_sort_key(point: Mapping[str, Any]) -> tuple[float, float, float, float, int]:
    return (
        _desc_metric(point.get("mean_incremental_excess_annual")),
        _desc_metric(point.get("min_incremental_sharpe")),
        _desc_metric(point.get("compounded_incremental_return")),
        _desc_metric(point.get("mean_incremental_sharpe")),
        int(point.get("order") or 0),
    )


def select_incremental_risk_return(points: list[dict[str, Any]]) -> dict[str, Any]:
    """Select with all-point eligibility followed by a risk-return Pareto.

    No return-only frontier is used as an eligibility filter.  The legacy
    return-only frontier is retained only as ``return_only_frontier`` for audit.
    """
    if not points:
        raise ValueError("R664A selection requires at least one point")
    names = [str(point.get("parameter") or point.get("variant") or "") for point in points]
    if any(not name for name in names):
        raise ValueError("R664A selection point requires a parameter")
    if len(names) != len(set(names)):
        raise ValueError("R664A duplicate selection parameter")

    points_copy = [copy.deepcopy(point) for point in points]
    for point in points_copy:
        name = str(point.get("parameter") or point.get("variant") or "")
        point["parameter"] = name
        point["variant"] = str(point.get("variant") or name)
        mean_excess, reasons = _selection_reasons(point)
        point["mean_incremental_excess_annual"] = mean_excess
        point["selection_eligible"] = not reasons
        point["exclusion_reasons"] = reasons
        point["selected"] = False
        point["selection_rank"] = None

    return_points: list[dict[str, Any]] = []
    for point in points_copy:
        folds = point.get("fold_incremental_excess_annual")
        folds = folds if isinstance(folds, Mapping) else {}
        values = [_finite_or_none(folds.get(fold["id"])) for fold in base.FOLDS]
        if all(value is not None for value in values):
            return_points.append(
                {
                    **point,
                    "delta_f1": values[0],
                    "delta_f2": values[1],
                    "delta_f3": values[2],
                }
            )
    return_only_frontier = _pareto_frontier(
        return_points,
        ("delta_f1", "delta_f2", "delta_f3"),
    )
    eligible = [point for point in points_copy if point["selection_eligible"]]
    risk_return_frontier = _pareto_frontier(eligible, RISK_RETURN_PARETO_DIMENSIONS)
    frontier_points = [point for point in eligible if point["parameter"] in risk_return_frontier]

    no_winner_reason: str | None = None
    selected_point: dict[str, Any] | None = None
    ranked: list[dict[str, Any]] = []
    if not eligible:
        no_winner_reason = "no_point_passed_incremental_risk_gate"
    elif not frontier_points:
        no_winner_reason = "no_risk_return_pareto_candidate"
    else:
        ranked = sorted(frontier_points, key=_selection_sort_key)
        selected_point = ranked[0]
        for rank, point in enumerate(ranked, start=1):
            point["selection_rank"] = rank
            point["selected"] = rank == 1

    return {
        "selection_policy": (
            "all_point_risk_gate_then_mean_return_min_sharpe_mdd_pareto_then_return_first"
        ),
        "base_variant": str(base.BASE_VARIANT),
        "base_role": "reference_control_not_selection_candidate",
        "return_only_frontier": return_only_frontier,
        # Compatibility alias for the recovery integration/report layer. Both
        # fields are audit-only and never participate in eligibility filtering.
        "return_pareto_frontier": return_only_frontier,
        "risk_return_pareto_frontier": risk_return_frontier,
        "eligible_points": [point["parameter"] for point in eligible],
        "selected_parameter": selected_point["parameter"] if selected_point else None,
        "selected_variant": selected_point["parameter"] if selected_point else None,
        "selected_point": selected_point,
        "no_winner_reason": no_winner_reason,
        "validation_confirmation": {
            "selected_variant": None,
            "validation_confirmed": False,
            "not_run_as_confirmation": True,
            "status": "not_run",
            "reselect_performed": False,
        },
        "ranking_within_frontier": [
            {
                "rank": rank,
                "variant": point["parameter"],
                "slot": point.get("slot"),
                "mean_incremental_excess_annual": point.get("mean_incremental_excess_annual"),
                "min_incremental_sharpe": point.get("min_incremental_sharpe"),
                "compounded_incremental_return": point.get("compounded_incremental_return"),
                "mean_incremental_sharpe": point.get("mean_incremental_sharpe"),
                "worst_fold_max_drawdown": point.get("worst_fold_max_drawdown"),
            }
            for rank, point in enumerate(ranked, start=1)
        ],
        "points": points_copy,
    }


def ranking_sort_key(row: Mapping[str, Any]) -> tuple[float, float, float, int]:
    """Descending ranking key: real zero is kept; missing values sort last."""
    try:
        grid_order = int(row.get("grid_order") or 0)
    except (TypeError, ValueError):
        grid_order = 0
    return (
        _desc_metric(row.get("annualized_excess")),
        _desc_metric(row.get("excess_sharpe")),
        _desc_metric(row.get("calmar")),
        grid_order,
    )


def disposition_status(
    *,
    variant: str,
    selected_variant: str | None,
    validation_confirmed: bool | None,
    incremental_excess: Any,
    incremental_sharpe: Any,
    base_variant: str | None = None,
) -> str:
    """Return a deterministic disposition label for one variant.

    A train-selected variant whose outer validation did not confirm is
    explicitly ``selected_unconfirmed``; it is never silently retained.
    """
    if variant == (base_variant or str(base.BASE_VARIANT)):
        return "reference_control"
    if selected_variant is None:
        return "diagnostic_frontier_ineligible"
    if variant == selected_variant:
        if validation_confirmed is not True:
            return "selected_unconfirmed"
        excess = _finite_or_none(incremental_excess)
        if excess is None:
            return "selected_metric_unknown"
        return "retain_incremental" if excess >= 0.0 else "retain_balanced"
    excess = _finite_or_none(incremental_excess)
    sharpe = _finite_or_none(incremental_sharpe)
    if excess is not None and excess >= 0.0 and sharpe is not None and sharpe >= 0.0:
        return "retain_balanced"
    return "watch_stateful"
