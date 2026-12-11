"""Pure scoring and return-first selection for the R672 historical diagnostic."""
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
import research_r672_skew_reserve_config as config

RESEARCH_CONTRACT_HELPER_FOR = "data/factor_research/research/r672_skew_reserve_increment_preregistration.json"


def all_base_replays_exact(runs: dict[str, dict[str, Any]]) -> bool:
    if not runs:
        return False
    required = ("prepared_signature_match", "curve_sha_match", "stats_match", "trade_count_match")
    return all(isinstance(run.get("replay_checks"), dict) and all(run["replay_checks"].get(key) is True for key in required) for run in runs.values())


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


def candidate_rank_frame(frame: pl.DataFrame, output_field: str) -> pl.DataFrame:
    required = {"date", "symbol", config.FACTOR_ID}
    if not required.issubset(frame.columns):
        raise ValueError("candidate frame requires date, symbol and the frozen factor")
    value = pl.col(config.FACTOR_ID).cast(pl.Float64)
    finite = pl.when(value.is_not_null() & value.is_finite()).then(value).otherwise(None)
    return frame.with_columns(finite.alias("_r672_finite_candidate")).with_columns(
        r635._directional_percentile_expr("_r672_finite_candidate", config.DIRECTION)
        .cast(pl.Float64).alias(output_field)
    ).drop("_r672_finite_candidate")


def residualize_candidate_rank(
    frame: pl.DataFrame,
    raw_rank_field: str,
    residual_raw_field: str,
    residual_rank_field: str,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    """OLS against daily core *rank*, not the raw core_score/100 used by R668."""
    required = {"date", "symbol", "core_score", raw_rank_field}
    if not required.issubset(frame.columns):
        raise ValueError("residual frame requires date, symbol, core_score and directional rank")
    values = frame.select(["date", "symbol", "core_score", raw_rank_field]).sort(["date", "symbol"])
    pieces: list[pl.DataFrame] = []
    diagnostics: list[dict[str, Any]] = []
    for date_key, group in values.group_by("date", maintain_order=True):
        pairs = group.with_row_index("_r672_original_index").filter(
            pl.col("core_score").is_not_null() & pl.col("core_score").is_finite()
            & pl.col(raw_rank_field).is_not_null() & pl.col(raw_rank_field).is_finite()
        )
        group = group.with_columns(pl.Series(residual_raw_field, [None] * group.height, dtype=pl.Float64))
        if pairs.height < 30:
            pieces.append(group)
            diagnostics.append({"date": str(date_key[0] if isinstance(date_key, tuple) else date_key), "n": pairs.height, "status": "insufficient_cross_section"})
            continue
        core = pairs["core_score"].rank("average").to_numpy().astype(float)
        candidate = pairs[raw_rank_field].to_numpy().astype(float)
        design = np.column_stack([np.ones(pairs.height, dtype=float), core])
        coefficients, *_ = np.linalg.lstsq(design, candidate, rcond=None)
        fitted = design @ coefficients
        residual_values = candidate - fitted
        mean_error = abs(float(residual_values.mean()))
        orthogonal_error = abs(float(np.dot(core, residual_values)))
        if mean_error > 1e-10 or orthogonal_error > 1e-8:
            raise RuntimeError("R672 rank-core residual OLS is not orthogonal")
        indexes = pairs["_r672_original_index"].to_list()
        # Scatter writes only valid paired positions; unpaired candidate/core values stay null.
        positions = pl.Series("positions", indexes, dtype=pl.UInt32)
        group = group.with_columns(
            pl.Series(residual_raw_field, [None] * group.height, dtype=pl.Float64)
            .scatter(positions, pl.Series("residual_values", residual_values, dtype=pl.Float64))
            .alias(residual_raw_field)
        )
        pieces.append(group)
        diagnostics.append({"date": str(date_key[0] if isinstance(date_key, tuple) else date_key), "n": pairs.height, "intercept": float(coefficients[0]),
                            "slope": float(coefficients[1]), "mean_error": mean_error,
                            "orthogonal_error": orthogonal_error, "control": "daily_rank_core_score"})
    combined = frame.join(pl.concat(pieces, how="vertical_relaxed"), on=["date", "symbol"], how="left", validate="1:1", suffix="_r672_join")
    combined = combined.drop(["core_score_r672_join", f"{raw_rank_field}_r672_join"])
    finite = pl.when(pl.col(residual_raw_field).is_not_null() & pl.col(residual_raw_field).is_finite()).then(pl.col(residual_raw_field)).otherwise(None)
    ranked = combined.with_columns(finite.alias("_r672_finite_residual")).with_columns(
        r635._directional_percentile_expr("_r672_finite_residual", "high")
        .cast(pl.Float64).alias(residual_rank_field)
    ).drop("_r672_finite_residual")
    return ranked, {"algorithm": "daily_low_rank_on_rank_core_ols_then_high_rank", "control": "rank(core_score)", "min_cross_section": 30, "dates": diagnostics}


def selection_protocol() -> dict[str, Any]:
    return {
        "version": config.SELECTION_VERSION,
        "selection_scope": "train_f1_f2_f3_2x_candidate_minus_base",
        "eligibility": {"mean_incremental_excess_annual": ">0", "compounded_incremental_return": ">0", "missing": "ineligible_not_zero"},
        "min_incremental_sharpe_role": "disclosure_only_no_veto",
        "eligibility_before_frontier": True,
        "pareto_dimensions": ["mean_incremental_excess_annual", "mean_incremental_sharpe", "worst_fold_max_drawdown"],
        "pareto_sense": "maximize_all",
        "ranking": ["mean_incremental_excess_annual_desc", "compounded_incremental_return_desc", "mean_incremental_sharpe_desc", "worst_fold_max_drawdown_desc", "frozen_order_asc"],
        "return_only_prefilter": False,
        "validation_used_for_selection": False,
        "recent_used_for_selection": False,
    }


def _number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def select_incremental_risk_return(points: list[dict[str, Any]]) -> dict[str, Any]:
    copied = copy.deepcopy(points)
    names = [str(row.get("parameter") or row.get("variant") or "") for row in copied]
    if len(copied) != 2 or set(names) != set(config.NEW_VARIANTS):
        raise ValueError("R672 selection requires exactly the two frozen alternatives")
    for point, name in zip(copied, names, strict=True):
        point["parameter"] = name
        point["variant"] = name
        reasons = []
        for field, reason in (("mean_incremental_excess_annual", "mean_incremental_excess_not_positive"), ("compounded_incremental_return", "compounded_incremental_return_not_positive")):
            value = _number(point.get(field))
            if value is None or value <= 0.0:
                reasons.append(reason)
        for field in ("worst_fold_max_drawdown", "mean_incremental_sharpe"):
            if _number(point.get(field)) is None:
                reasons.append(f"{field}_missing_or_nonfinite")
        point["selection_eligible"] = not reasons
        point["exclusion_reasons"] = reasons
        point["selected"] = False
        point["selection_rank"] = None
    eligible = [row for row in copied if row["selection_eligible"]]
    def dominates(left: Mapping[str, Any], right: Mapping[str, Any]) -> bool:
        lhs = [_number(left.get(field)) for field in selection_protocol()["pareto_dimensions"]]
        rhs = [_number(right.get(field)) for field in selection_protocol()["pareto_dimensions"]]
        return all(a >= b for a, b in zip(lhs, rhs, strict=True)) and any(a > b for a, b in zip(lhs, rhs, strict=True))
    frontier = [row["parameter"] for row in eligible if not any(other["parameter"] != row["parameter"] and dominates(other, row) for other in eligible)]
    def sort_key(row: Mapping[str, Any]) -> tuple[float, float, float, float, int]:
        fields = ("mean_incremental_excess_annual", "compounded_incremental_return", "mean_incremental_sharpe", "worst_fold_max_drawdown")
        return (*[-float(row[field]) for field in fields], config.NEW_VARIANTS.index(row["parameter"]))
    ranked = sorted((row for row in eligible if row["parameter"] in frontier), key=sort_key)
    for rank, point in enumerate(ranked, start=1):
        point["selection_rank"] = rank
        point["selected"] = rank == 1
    selected = ranked[0] if ranked else None
    return {"points": copied, "eligible_points": [row["parameter"] for row in eligible],
            "risk_return_pareto_frontier": frontier, "selected_variant": selected["parameter"] if selected else None,
            "selected_point": selected, "no_winner_reason": None if selected else "no_point_passed_incremental_eligibility",
            "ranking_within_frontier": [{"variant": row["variant"], "rank": row["selection_rank"]} for row in ranked],
            "validation_confirmation": {"selected_variant": None, "validation_confirmed": False, "not_run_as_confirmation": True, "status": "not_run", "reselect_performed": False},
            "selection_policy": config.SELECTION_VERSION, "selection_protocol_sha256": canonical_sha256(selection_protocol())}
