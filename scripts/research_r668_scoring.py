"""Pure, fixed scoring and selection helpers for the R668 historical diagnostic."""
from __future__ import annotations

import copy
import hashlib
import json
import math
from collections.abc import Mapping
from typing import Any

import numpy as np
import polars as pl
import research_r635_core_extension_portfolio as r635

RESEARCH_CONTRACT_HELPER_FOR = "data/factor_research/research/r668_revenue_growth_increment_preregistration.json"


def canonical_sha256(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def directional_rank(values: list[Any], direction: str, min_cross_section: int = 30) -> list[float | None]:
    if direction not in {"high", "low"}:
        raise ValueError("direction must be high or low")
    valid: list[tuple[int, float]] = []
    for index, value in enumerate(values):
        if value is None or isinstance(value, bool):
            continue
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        if math.isfinite(number):
            valid.append((index, number))
    if len(valid) < min_cross_section:
        return [None] * len(values)
    order = sorted(valid, key=lambda item: (item[1], item[0]))
    result: list[float | None] = [None] * len(values)
    denominator = max(len(valid) - 1, 1)
    cursor = 0
    while cursor < len(order):
        end = cursor + 1
        while end < len(order) and order[end][1] == order[cursor][1]:
            end += 1
        average_rank = (cursor + 1 + end) / 2.0
        high = min(max((average_rank - 1.0) / denominator, 0.0), 1.0)
        rank = high if direction == "high" else 1.0 - high
        for original_index, _ in order[cursor:end]:
            result[original_index] = rank
        cursor = end
    return result


def candidate_rank_frame(frame: pl.DataFrame, factor_id: str, output_field: str) -> pl.DataFrame:
    if not {"date", "symbol", factor_id}.issubset(frame.columns):
        raise ValueError("candidate frame requires date, symbol and the factor")
    value = pl.col(factor_id).cast(pl.Float64)
    finite = pl.when(value.is_not_null() & value.is_finite()).then(value).otherwise(None)
    ranked = frame.with_columns(finite.alias("_r668_finite_candidate"))
    return ranked.with_columns(
        r635._directional_percentile_expr("_r668_finite_candidate", "low")
        .cast(pl.Float64)
        .alias(output_field)
    ).drop("_r668_finite_candidate")


def residualize_candidate_rank(
    frame: pl.DataFrame,
    raw_rank_field: str,
    residual_raw_field: str,
    residual_rank_field: str,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    if not {"date", "symbol", "core_score", raw_rank_field}.issubset(frame.columns):
        raise ValueError("residual frame requires date, symbol, core_score and directional rank")
    values = frame.select(["date", "symbol", "core_score", raw_rank_field]).sort(["date", "symbol"])
    pieces: list[pl.DataFrame] = []
    diagnostics: list[dict[str, Any]] = []
    for day, group in values.group_by("date", maintain_order=True):
        raw = group[raw_rank_field].to_numpy().astype(float)
        core = group["core_score"].to_numpy().astype(float) / 100.0
        raw[~np.isfinite(raw)] = np.nan
        core[~np.isfinite(core)] = np.nan
        valid = np.isfinite(raw) & np.isfinite(core)
        n = int(valid.sum())
        variance = float(np.var(core[valid])) if n else 0.0
        residual = np.full(group.height, np.nan)
        if n >= 30 and variance > 0.0:
            design = np.column_stack((np.ones(n), core[valid]))
            beta, *_ = np.linalg.lstsq(design, raw[valid], rcond=None)
            residual[valid] = raw[valid] - design @ beta
        ranked = directional_rank([None if not math.isfinite(float(value)) else float(value) for value in residual], "high")
        pieces.append(group.with_columns(
            pl.Series(residual_raw_field, [None if not math.isfinite(float(value)) else float(value) for value in residual], dtype=pl.Float64),
            pl.Series(residual_rank_field, ranked, dtype=pl.Float64),
        ))
        diagnostics.append({"date": str(day), "n": n, "variance": variance})
    if not pieces:
        return frame.with_columns(pl.lit(None, dtype=pl.Float64).alias(residual_raw_field), pl.lit(None, dtype=pl.Float64).alias(residual_rank_field)), {"n_dates": 0, "minimum_cross_section": 0}
    joined = pl.concat(pieces, how="vertical_relaxed").drop(["core_score", raw_rank_field])
    result = frame.join(joined, on=["date", "symbol"], how="left", validate="1:1")
    return result, {"n_dates": len(pieces), "minimum_cross_section": min(row["n"] for row in diagnostics), "dates": diagnostics}


def selection_protocol() -> dict[str, Any]:
    return {
        "version": "r668_canonical_v1",
        "selection_scope": "train_f1_f2_f3_2x_candidate_minus_base",
        "eligibility": {"mean_incremental_excess_annual": ">0", "compounded_incremental_return": ">0", "min_incremental_sharpe": ">0", "missing": "ineligible_not_zero"},
        "eligibility_before_frontier": True,
        "pareto_dimensions": ["mean_incremental_excess_annual", "min_incremental_sharpe", "worst_fold_max_drawdown"],
        "pareto_sense": "maximize_all",
        "ranking": ["mean_incremental_excess_annual_desc", "min_incremental_sharpe_desc", "compounded_incremental_return_desc", "mean_incremental_sharpe_desc", "frozen_order_asc"],
        "return_only_prefilter": False,
        "validation_used_for_selection": False,
        "recent_used_for_selection": False,
    }


def _number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _dominates(left: Mapping[str, Any], right: Mapping[str, Any], dimensions: list[str]) -> bool:
    lhs = [_number(left.get(key)) for key in dimensions]
    rhs = [_number(right.get(key)) for key in dimensions]
    if any(value is None for value in lhs + rhs):
        return False
    return all(a >= b for a, b in zip(lhs, rhs, strict=True)) and any(a > b for a, b in zip(lhs, rhs, strict=True))


def select_incremental_risk_return(points: list[dict[str, Any]]) -> dict[str, Any]:
    if not points:
        raise ValueError("R668 selection requires points")
    names = [str(row.get("parameter") or row.get("variant") or "") for row in points]
    if any(not name for name in names) or len(names) != len(set(names)):
        raise ValueError("R668 selection point names must be nonempty and unique")
    copied = copy.deepcopy(points)
    for point, name in zip(copied, names, strict=True):
        point["parameter"] = name
        point["variant"] = str(point.get("variant") or name)
        reasons = []
        for field, label in (("mean_incremental_excess_annual", "mean_incremental_excess_not_positive"), ("compounded_incremental_return", "compounded_incremental_return_not_positive"), ("min_incremental_sharpe", "min_incremental_sharpe_not_positive")):
            value = _number(point.get(field))
            if value is None or value <= 0.0:
                reasons.append(label)
        for field in ("worst_fold_max_drawdown", "mean_incremental_sharpe"):
            if _number(point.get(field)) is None:
                reasons.append(f"{field}_missing_or_nonfinite")
        point["selection_eligible"] = not reasons
        point["exclusion_reasons"] = reasons
        point["selected"] = False
        point["selection_rank"] = None
    eligible = [row for row in copied if row["selection_eligible"]]
    dimensions = selection_protocol()["pareto_dimensions"]
    frontier = [row["parameter"] for row in eligible if not any(other["parameter"] != row["parameter"] and _dominates(other, row, dimensions) for other in eligible)]
    def sort_key(row: Mapping[str, Any]) -> tuple[float, float, float, float, int]:
        return (*[(-_number(row.get(field)) if _number(row.get(field)) is not None else math.inf) for field in ("mean_incremental_excess_annual", "min_incremental_sharpe", "compounded_incremental_return", "mean_incremental_sharpe")], int(row.get("order") or 0))
    ranked = sorted((row for row in eligible if row["parameter"] in frontier), key=sort_key)
    selected = ranked[0] if ranked else None
    for index, point in enumerate(ranked, start=1):
        point["selection_rank"] = index
        point["selected"] = index == 1
    return {
        "points": copied,
        "eligible_points": [row["parameter"] for row in eligible],
        "risk_return_pareto_frontier": frontier,
        "selected_variant": selected["parameter"] if selected else None,
        "selected_point": selected,
        "no_winner_reason": None if selected else "no_point_passed_incremental_eligibility",
        "ranking_within_frontier": [{"variant": row["variant"], "rank": row["selection_rank"]} for row in ranked],
        "validation_confirmation": {"selected_variant": None, "validation_confirmed": False, "not_run_as_confirmation": True, "status": "not_run", "reselect_performed": False},
        "selection_policy": "r668_all_point_eligibility_then_risk_return_pareto_then_return_first",
        "selection_protocol_sha256": canonical_sha256(selection_protocol()),
    }


def all_base_replays_exact(runs: dict[str, dict[str, Any]]) -> bool:
    if not runs:
        return False
    for run in runs.values():
        checks = run.get("replay_checks")
        required = (
            "prepared_signature_match",
            "curve_sha_match",
            "stats_match",
            "trade_count_match",
        )
        if not isinstance(checks, dict) or not all(checks.get(key) is True for key in required):
            return False
    return True
