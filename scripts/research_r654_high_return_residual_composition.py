#!/usr/bin/env python3
"""R654 high-return base residual composition.

Current delivery covers the frozen design and score-construction layer:
8 variants over b6/b7, EP raw/residual/mix50, and the single
cash-quality residual w0.10. Backtest execution and publication remain
separate follow-up interfaces so score semantics can be reviewed first.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from datetime import date
from functools import cache
from pathlib import Path
from typing import Any

import polars as pl


def _project_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _ensure_backend_path() -> None:
    backend = str(_project_root() / "backend")
    if backend not in sys.path:
        sys.path.insert(0, backend)


_ensure_backend_path()

RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/"
    "r654_high_return_residual_composition_preregistration.json"
)


@cache
def _load_module(name: str) -> Any:
    path = _project_root() / "scripts" / f"{name}.py"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@cache
def _r650a() -> Any:
    return _load_module("research_r650a_ep_dividend_orthogonalization")


@cache
def _r652a() -> Any:
    return _load_module("research_r652a_factor_reuse_residual_grid")


@cache
def _folds() -> tuple[dict[str, Any], ...]:
    return (
        {
            "id": "f1",
            "label": "F1",
            "start": date(2022, 5, 5),
            "end": date(2022, 12, 31),
            "order": 0,
        },
        {
            "id": "f2",
            "label": "F2",
            "start": date(2023, 1, 1),
            "end": date(2023, 12, 31),
            "order": 1,
        },
        {
            "id": "f3",
            "label": "F3",
            "start": date(2024, 1, 1),
            "end": date(2024, 12, 31),
            "order": 2,
        },
    )


def _variant_grid() -> tuple[dict[str, Any], ...]:
    rows: list[dict[str, Any]] = []
    for base, k_value in (("b6", 6), ("b7", 7)):
        for slot, name, ep_mode, raw_weight, residual_weight, cq_weight in (
            ("A", "ep_raw", "raw", 1.0, 0.0, 0.0),
            ("B", "ep_residual", "residual", 0.0, 1.0, 0.0),
            ("C", "ep_mix50", "mix", 0.5, 0.5, 0.0),
            ("D", "ep_mix50_cq_w0p10", "mix", 0.5, 0.5, 0.10),
        ):
            method = "K6/w1.5 high-return base" if base == "b6" else "K7/w1.5 robustness base"
            rows.append(
                {
                    "variant": f"{base}__{name}",
                    "base": base,
                    "slot": slot,
                    "label": f"{base} {name}",
                    "ep_mode": ep_mode,
                    "ep_mix_raw": raw_weight,
                    "ep_mix_residual": residual_weight,
                    "cash_quality_weight": cq_weight,
                    "K": k_value,
                    "w_ep": 1.5,
                    "fallback_w": 0.0,
                    "base_description": method,
                    "order": len(rows),
                }
            )
    return tuple(rows)


def _constants() -> dict[str, Any]:
    grid = _variant_grid()
    variants = tuple(row["variant"] for row in grid)
    return {
        "research_id": "R654",
        "research_type": RESEARCH_TYPE,
        "standard_reference": (
            "docs/research-standard.md#11-收益目标风险预算与因子再利用2026-12-09-起"
        ),
        "runner": "scripts/research_r654_high_return_residual_composition.py",
        "start": date(2022, 5, 5),
        "train_end": date(2024, 12, 31),
        "validation_start": date(2025, 1, 1),
        "validation_end": date(2025, 10, 13),
        "recent_start": date(2025, 10, 14),
        "end": date(2026, 11, 5),
        "coverage_start": date(2022, 1, 5),
        "coverage_end": date(2024, 12, 31),
        "coverage_threshold": 0.95,
        "expected_fixed_symbols": 283,
        "expected_prepared_dates": {
            "full": 1169,
            "train": 725,
            "validation": 265,
            "recent": 338,
        },
        "windows": {
            "full": (date(2022, 5, 5), date(2026, 11, 5)),
            "train": (date(2022, 5, 5), date(2024, 12, 31)),
            "validation": (date(2025, 1, 1), date(2025, 10, 13)),
            "recent": (date(2025, 10, 14), date(2026, 11, 5)),
        },
        "costs": {
            "full": ("2x", "3x", "5x"),
            "train": ("2x", "3x"),
            "validation": ("2x", "3x"),
            "recent": ("2x", "3x"),
        },
        "bases": ("b6", "b7"),
        "base_params": {
            "b6": {"K": 6, "w_ep": 1.5, "fallback_w": 0.0, "primary": True},
            "b7": {"K": 7, "w_ep": 1.5, "fallback_w": 0.0, "primary": False},
        },
        "grid": grid,
        "variants": variants,
        "score_fields": {
            row["variant"]: f"r654_{row['variant']}_score" for row in grid
        },
        "base_variants": {
            base: tuple(row["variant"] for row in grid if row["base"] == base)
            for base in ("b6", "b7")
        },
        "base_ep_raw_variant": {"b6": "b6__ep_raw", "b7": "b7__ep_raw"},
        "cash_quality_weight": 0.10,
        "cash_quality_factor_id": "uf_cash_quality",
        "ep_factor_id": "uf_ep_roe_pb",
        "dividend_factor_id": "ext_alt_hs300_dividend_yield",
        "residual_min_cross_section": 30,
        "residual_orthogonality_tolerance": 1e-8,
        "residual_mean_zero_tolerance": 1e-10,
        "high_correlation_threshold": 0.85,
        "high_correlation_role": "diagnostic_duplicate_exposure_watch_stateful_only",
        "high_correlation_is_hard_gate": False,
        "nw_lag": 20,
        "bh_q_max": 0.20,
        "bootstrap_block": 20,
        "bootstrap_paths": 2000,
        "expected_outer_run_count": 72,
        "expected_fold_run_count": 24,
        "expected_total_run_count": 96,
        "selection_protocol": {
            "selection_scope": "train_only",
            "folds": ["f1", "f2", "f3"],
            "cost": "2x",
            "step_1": "three_fold_excess_return_pareto_frontier",
            "step_2": "maximize_min_excess_sharpe_within_frontier",
            "tie_breaker_1": "three_fold_total_excess_desc",
            "tie_breaker_2": "frozen_grid_order_asc",
            "validation_used_for_selection": False,
            "recent_used_for_selection": False,
            "full_used_for_selection": False,
            "bh_used_for_selection": False,
        },
        "allowed_dispositions": (
            "reference_control",
            "retain_high_return",
            "retain_balanced",
            "watch_stateful",
            "reverse_followup",
            "coverage_limited",
            "duplicate_exposure",
        ),
        "diagnostic_only": (
            "monthly",
            "bootstrap",
            "time_concentrated",
            "correlation_above_0p85",
        ),
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    }


def _run_matrix_document() -> list[dict[str, Any]]:
    c = _constants()
    rows: list[dict[str, Any]] = []
    for variant in c["variants"]:
        for window, costs in c["costs"].items():
            for cost in costs:
                rows.append(
                    {
                        "phase": "outer",
                        "variant": variant,
                        "window": window,
                        "cost": cost,
                    }
                )
    for variant in c["variants"]:
        for fold in _folds():
            rows.append(
                {
                    "phase": "train_fold",
                    "variant": variant,
                    "window": fold["id"],
                    "cost": "2x",
                }
            )
    if sum(row["phase"] == "outer" for row in rows) != c["expected_outer_run_count"]:
        raise RuntimeError("R654 outer run matrix changed")
    if sum(row["phase"] == "train_fold" for row in rows) != c["expected_fold_run_count"]:
        raise RuntimeError("R654 fold run matrix changed")
    return rows


def _score_expr(
    *,
    numerator: pl.Expr,
    denominator: pl.Expr,
    ep_weight: pl.Expr,
    ep_rank: pl.Expr,
    candidate_weight: float,
    candidate_rank: pl.Expr | None,
) -> pl.Expr:
    """Reuse the R652A composite-score implementation without semantic forks."""
    return _r652a()._score_expr(
        numerator=numerator,
        denominator=denominator,
        ep_weight=ep_weight,
        ep_rank=ep_rank,
        candidate_weight=candidate_weight,
        candidate_rank=candidate_rank,
    )


def _ep_weight_expr(fallback: pl.Expr, n_active: pl.Expr, *, k_value: int) -> pl.Expr:
    return (
        pl.when(fallback)
        .then(0.0)
        .otherwise(pl.when(n_active >= float(k_value)).then(1.5).otherwise(0.0))
    )


def _ep_mix_expr(raw_weight: float, residual_weight: float) -> pl.Expr:
    raw = pl.col("_r654_rank_ep_raw")
    residual = pl.col("_r654_rank_ep_residual")
    return (
        pl.when(raw.is_not_null() & residual.is_not_null())
        .then(float(raw_weight) * raw + float(residual_weight) * residual)
        .otherwise(None)
        .cast(pl.Float64)
    )


def _materialize_variant_scores(
    frame: pl.DataFrame,
    base: str,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    """Materialize one base's four score fields from already prepared ranks."""
    c = _constants()
    if base not in c["bases"]:
        raise ValueError(f"unknown R654 base: {base}")
    required = {
        "_n_active",
        "_fallback",
        "_core_numerator",
        "_core_denominator",
        "_r654_rank_ep_raw",
        "_r654_rank_ep_residual",
        "_r654_rank_cq_residual",
    }
    missing = sorted(required - set(frame.columns))
    if missing:
        raise ValueError(f"R654 score frame missing columns: {missing}")

    out = frame.with_columns(
        _ep_mix_expr(0.5, 0.5).alias("_r654_rank_ep_mix50")
    )
    fields: dict[str, str] = {}
    for row in c["grid"]:
        if row["base"] != base:
            continue
        mode = row["ep_mode"]
        if mode == "raw":
            ep_rank = pl.col("_r654_rank_ep_raw")
        elif mode == "residual":
            ep_rank = pl.col("_r654_rank_ep_residual")
        elif mode == "mix":
            ep_rank = pl.col("_r654_rank_ep_mix50")
        else:
            raise RuntimeError(f"unknown R654 EP mode: {mode}")
        ep_weight = _ep_weight_expr(
            pl.col("_fallback"),
            pl.col("_n_active"),
            k_value=int(row["K"]),
        )
        cq_weight = float(row["cash_quality_weight"])
        field = c["score_fields"][row["variant"]]
        fields[row["variant"]] = field
        out = out.with_columns(
            _score_expr(
                numerator=pl.col("_core_numerator"),
                denominator=pl.col("_core_denominator"),
                ep_weight=ep_weight,
                ep_rank=ep_rank,
                candidate_weight=cq_weight,
                candidate_rank=(
                    pl.col("_r654_rank_cq_residual") if cq_weight else None
                ),
            ).alias(field)
        )

    expected_mix_non_null = int(
        (
            out["_r654_rank_ep_raw"].is_not_null()
            & out["_r654_rank_ep_residual"].is_not_null()
        ).sum()
    )
    actual_mix_non_null = int(out["_r654_rank_ep_mix50"].is_not_null().sum())
    diagnostics = {
        "base": base,
        "score_fields": fields,
        "null_semantics": {
            "mix_null_if_either_component_null": (
                expected_mix_non_null == actual_mix_non_null
            ),
            "no_single_sided_mix_renormalization": True,
            "ep_null_skipped_from_numerator_and_denominator": True,
            "cash_null_skipped_from_numerator_and_denominator": True,
            "all_components_null_returns_nan": True,
        },
        "cash_quality_weight": c["cash_quality_weight"],
        "ep_weight_semantics": "fallback=0; n_active>=K -> 1.5; otherwise 0",
    }
    return out, diagnostics


def _residualize_ep_against_dividend(
    rank_frame: pl.DataFrame,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    """Adapt R650A's frozen EP-vs-dividend daily OLS residual helper."""
    required = {"_r654_rank_ep_raw", "_r654_rank_dividend_raw"}
    missing = sorted(required - set(rank_frame.columns))
    if missing:
        raise ValueError(f"R654 EP residual frame missing columns: {missing}")
    work = rank_frame.with_columns(
        pl.col("_r654_rank_ep_raw").alias("_r650_rank_ep"),
        pl.col("_r654_rank_dividend_raw").alias("_r650_rank_dividend_yield"),
    )
    work, diagnostics = _r650a()._residualize_ep_against_dividend(work)
    out = work.with_columns(
        pl.col("_r650_ep_residual_raw").alias("_r654_ep_residual_raw"),
        pl.col("_r650_rank_ep_residual").alias("_r654_rank_ep_residual"),
    )
    helper_columns = [
        "_r650_rank_ep",
        "_r650_rank_dividend_yield",
        "_r650_ep_residual_raw",
        "_r650_rank_ep_residual",
        "_ols_n",
        "_ols_mean_ep",
        "_ols_mean_dividend",
        "_ols_cov",
        "_ols_var_dividend",
        "_ols_corr",
        "_ols_beta",
        "_ols_intercept",
        "_ols_r2",
        "_residual_n",
        "_residual_mean",
        "_residual_std",
    ]
    out = out.drop([column for column in helper_columns if column in out.columns])
    return out, {**diagnostics, "reused_helper": "R650A._residualize_ep_against_dividend"}


def _residualize_cash_quality_against_core(
    rank_frame: pl.DataFrame,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    """Adapt R652A's frozen candidate-rank-vs-core daily OLS helper."""
    required = {"_r654_rank_cash_quality_raw", "core_score"}
    missing = sorted(required - set(rank_frame.columns))
    if missing:
        raise ValueError(f"R654 cash residual frame missing columns: {missing}")
    out, diagnostics = _r652a()._residualize_rank_against_core(
        rank_frame,
        "_r654_rank_cash_quality_raw",
        "_r654_cash_quality_residual_raw",
        "_r654_rank_cq_residual",
    )
    return out, {
        **diagnostics,
        "reused_helper": "R652A._residualize_rank_against_core",
    }


def design_check() -> dict[str, Any]:
    """Read-only interface for the current design/scoring delivery."""
    c = _constants()
    return {
        "research_id": c["research_id"],
        "research_type": c["research_type"],
        "bases": list(c["bases"]),
        "variants": list(c["variants"]),
        "grid": list(c["grid"]),
        "selection_protocol": c["selection_protocol"],
        "cash_quality_weight": c["cash_quality_weight"],
        "expected_outer_run_count": c["expected_outer_run_count"],
        "expected_fold_run_count": c["expected_fold_run_count"],
        "expected_total_run_count": c["expected_total_run_count"],
        "score_fields": c["score_fields"],
        "high_correlation_policy": {
            "threshold": c["high_correlation_threshold"],
            "hard_gate": c["high_correlation_is_hard_gate"],
            "role": c["high_correlation_role"],
        },
        "output_policy": c["output_policy"],
        "implementation_scope": "design_and_scoring_only",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--design-check", action="store_true")
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    if args.design_check:
        print(json.dumps(design_check(), ensure_ascii=False, indent=2, sort_keys=True, default=str))
        return 0
    raise SystemExit(
        "R654 freeze/preflight/run execution is intentionally deferred until the "
        "design and scoring layer has been reviewed."
    )


if __name__ == "__main__":
    raise SystemExit(main())
