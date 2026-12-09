#!/usr/bin/env python3
"""R655 state-conditioned old-factor reuse: scoring-layer implementation.

Frozen minimal design:
  B  base_ref              = R653A K7/w1.5/p10/cap3 base
  L  liq_breadth_low       = base + low_amount_20 residual when breadth T-1 <= 0.50
  M  merton_qvix_high      = base + merton_dd residual when qvix_z_252 T-1 > 0.0
  LM liq_merton_combo      = base + both state-conditioned residuals

This delivery intentionally stops at the fixed T-1 state and score layer.
Prepared bindings, preregistration, preflight and 36 new runs remain later
interfaces. No network, collection, scheduler, orders or active version.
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
    "r655_state_conditioned_reuse_preregistration.json"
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
def _r654() -> Any:
    return _load_module("research_r654_high_return_residual_composition")


@cache
def _r652a() -> Any:
    return _load_module("research_r652a_factor_reuse_residual_grid")


@cache
def _r644() -> Any:
    return _load_module("research_r644_bk6_confirmation")


@cache
def _folds() -> tuple[dict[str, Any], ...]:
    return (
        {"id": "f1", "label": "F1", "start": date(2022, 5, 5), "end": date(2022, 12, 31), "order": 0},
        {"id": "f2", "label": "F2", "start": date(2023, 1, 1), "end": date(2023, 12, 31), "order": 1},
        {"id": "f3", "label": "F3", "start": date(2024, 1, 1), "end": date(2024, 12, 31), "order": 2},
    )


def _state_specs() -> dict[str, Any]:
    """Return the frozen economic state definitions; never estimate thresholds."""
    return {
        "liquidity": {
            "name": "liquidity_breadth_low",
            "macro_id": "market_breadth_above_ma20",
            "threshold": 0.50,
            "direction": "low",
            "shift_days": 1,
            "threshold_method": "fixed_economic",
            "on_condition": "state_value <= 0.50",
            "missing_weight": 0.0,
            "state_on_column": "_r655_state_liq_on",
            "state_value_column": "_r655_state_liq_value",
            "factor_id": "uf_low_amount_20",
            "factor_direction": "high",
            "residual_rank_column": "_r655_rank_liq_residual",
            "weight": 0.10,
        },
        "merton": {
            "name": "merton_qvix_high",
            "macro_id": "qvix_z_252",
            "threshold": 0.0,
            "direction": "high",
            "shift_days": 1,
            "threshold_method": "fixed_economic",
            "on_condition": "state_value > 0.0",
            "missing_weight": 0.0,
            "state_on_column": "_r655_state_merton_on",
            "state_value_column": "_r655_state_merton_value",
            "factor_id": "uf_merton_dd",
            "factor_direction": "high",
            "residual_rank_column": "_r655_rank_merton_residual",
            "weight": 0.10,
        },
    }


def _variant_grid() -> tuple[dict[str, Any], ...]:
    return (
        {
            "variant": "base_ref",
            "slot": "B",
            "label": "R653A K7/w1.5/p10/cap3 base",
            "state_terms": (),
            "order": 0,
        },
        {
            "variant": "liq_breadth_low",
            "slot": "L",
            "label": "liquidity breadth-low state",
            "state_terms": ("liquidity",),
            "order": 1,
        },
        {
            "variant": "merton_qvix_high",
            "slot": "M",
            "label": "Merton QVIX-high state",
            "state_terms": ("merton",),
            "order": 2,
        },
        {
            "variant": "liq_merton_combo",
            "slot": "LM",
            "label": "liquidity + Merton state combo",
            "state_terms": ("liquidity", "merton"),
            "order": 3,
        },
    )


def _constants() -> dict[str, Any]:
    grid = _variant_grid()
    variants = tuple(row["variant"] for row in grid)
    return {
        "research_id": "R655",
        "research_type": RESEARCH_TYPE,
        "runner": "scripts/research_r655_state_conditioned_reuse.py",
        "standard_reference": "docs/research-standard.md#11-收益目标风险预算与因子再利用2026-12-09-起",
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
        "grid": grid,
        "variants": variants,
        "score_fields": {row["variant"]: f"r655_{row['variant']}_score" for row in grid},
        "slot_by_variant": {row["variant"]: row["slot"] for row in grid},
        "label_by_variant": {row["variant"]: row["label"] for row in grid},
        "state_terms_by_variant": {row["variant"]: row["state_terms"] for row in grid},
        "state_specs": _state_specs(),
        "state_weight": 0.10,
        "base_source_variant": "r653a_k7_w1p5_p10_cap3",
        "base_source_variant_effective": "r653a_k7_w1p5_p10_cap3",
        "base_ep_k": 7,
        "base_ep_w": 1.5,
        "base_fallback_w": 0.0,
        "top_rank": 10,
        "max_positions": 10,
        "industry_cap": 3,
        "max_hold_days": 60,
        "stop_loss": -0.12,
        "entry_score": 70,
        "exit_score": 40,
        "matching": "open_t+1",
        "leverage": "none",
        "max_exposure_pct": 1.0,
        "expected_outer_runs": 36,
        "expected_fold_runs": 12,
        "expected_new_runs": 36,
        "expected_evidence_runs": 48,
        "base_reuse_expected": True,
        "base_reuse_mode": "published_evidence_reuse",
        "residual_min_cross_section": 30,
        "residual_orthogonality_tolerance": 1e-8,
        "residual_mean_zero_tolerance": 1e-10,
        "nw_lag": 20,
        "bh_q_max": 0.20,
        "bootstrap_block": 20,
        "bootstrap_paths": 2000,
        "allowed_dispositions": (
            "retain_state_candidate",
            "retain_balanced",
            "watch_stateful",
            "state_tested_not_promoted",
            "reserve",
            "reference_control",
        ),
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    }


def _fixed_state_frame(
    macro: pl.DataFrame,
    macro_id: str,
    *,
    threshold: float,
    direction: str,
) -> pl.DataFrame:
    """Create a T-1 observable state at a pre-fixed economic threshold."""
    if direction not in {"low", "high"}:
        raise ValueError(f"unsupported state direction: {direction}")
    if set(macro.columns) < {"date", macro_id}:
        raise ValueError(f"macro frame missing columns: ['date', '{macro_id}']")
    working = (
        macro.select("date", pl.col(macro_id).cast(pl.Float64))
        .sort("date")
        .with_columns(pl.col(macro_id).shift(1).cast(pl.Float64).alias("_state_value"))
    )
    if direction == "low":
        on_expr = pl.col("_state_value") <= float(threshold)
    else:
        on_expr = pl.col("_state_value") > float(threshold)
    return working.select(
        "date",
        "_state_value",
        pl.lit(float(threshold), dtype=pl.Float64).alias("_threshold"),
        pl.when(pl.col("_state_value").is_null())
        .then(0)
        .when(on_expr)
        .then(1)
        .otherwise(0)
        .cast(pl.Int8)
        .alias("_state_on"),
    )


def _state_score_expr(
    *,
    core_numerator: pl.Expr,
    core_denominator: pl.Expr,
    ep_weight: pl.Expr,
    ep_rank: pl.Expr,
    state_terms: list[tuple[str, str, float]],
) -> pl.Expr:
    """Exact R652A score semantics extended with nonnegative state terms."""
    base_expr = _r654()._score_expr(
        numerator=core_numerator,
        denominator=core_denominator,
        ep_weight=ep_weight,
        ep_rank=ep_rank,
        candidate_weight=0.0,
        candidate_rank=None,
    )
    if not state_terms:
        return base_expr
    ep_non_null = ep_rank.is_not_null()
    numerator = core_numerator + pl.when(ep_non_null).then(ep_weight * ep_rank).otherwise(0.0)
    denominator = core_denominator + pl.when(ep_non_null).then(ep_weight).otherwise(0.0)
    active_conditions: list[pl.Expr] = []
    for state_on_column, rank_column, weight in state_terms:
        active = (pl.col(state_on_column) == 1) & pl.col(rank_column).is_not_null()
        active_conditions.append(active)
        numerator = numerator + pl.when(active).then(float(weight) * pl.col(rank_column)).otherwise(0.0)
        denominator = denominator + pl.when(active).then(float(weight)).otherwise(0.0)
    state_expr = (
        pl.when(denominator > 0.0)
        .then(numerator / denominator * 100.0)
        .otherwise(pl.lit(float("nan")))
    )
    active_any = pl.any_horizontal(active_conditions)
    return pl.when(active_any).then(state_expr).otherwise(base_expr)


def _materialize_state_variant_scores(
    frame: pl.DataFrame,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    """Materialize the B/L/M/LM score fields from prepared base and state ranks."""
    c = _constants()
    required = {
        "_n_active",
        "_fallback",
        "_core_numerator",
        "_core_denominator",
        "_r654_rank_ep_raw",
        "_r655_state_liq_on",
        "_r655_state_merton_on",
        "_r655_rank_liq_residual",
        "_r655_rank_merton_residual",
    }
    missing = sorted(required - set(frame.columns))
    if missing:
        raise ValueError(f"R655 score frame missing columns: {missing}")
    out = frame.with_columns(
        _r654()._ep_weight_expr(
            pl.col("_fallback"),
            pl.col("_n_active"),
            k_value=int(c["base_ep_k"]),
        ).alias("_r655_ep_weight")
    )
    terms = {
        "liquidity": (
            "_r655_state_liq_on",
            "_r655_rank_liq_residual",
            float(c["state_weight"]),
        ),
        "merton": (
            "_r655_state_merton_on",
            "_r655_rank_merton_residual",
            float(c["state_weight"]),
        ),
    }
    fields: dict[str, str] = {}
    for row in c["grid"]:
        variant = row["variant"]
        field = c["score_fields"][variant]
        fields[variant] = field
        out = out.with_columns(
            _state_score_expr(
                core_numerator=pl.col("_core_numerator"),
                core_denominator=pl.col("_core_denominator"),
                ep_weight=pl.col("_r655_ep_weight"),
                ep_rank=pl.col("_r654_rank_ep_raw"),
                state_terms=[terms[name] for name in row["state_terms"]],
            ).alias(field)
        )
    base_field = c["score_fields"]["base_ref"]
    for variant in ("liq_breadth_low", "merton_qvix_high", "liq_merton_combo"):
        field = c["score_fields"][variant]
        off_rows = out.filter(
            pl.col("_r655_state_liq_on") == 0
            if variant == "liq_breadth_low"
            else (
                pl.col("_r655_state_merton_on") == 0
                if variant == "merton_qvix_high"
                else (pl.col("_r655_state_liq_on") == 0) & (pl.col("_r655_state_merton_on") == 0)
            )
        )
        diff = float(
            off_rows.select(
                (pl.col(field).fill_nan(None) - pl.col(base_field).fill_nan(None)).abs().max()
            ).item()
            or 0.0
        )
        if diff != 0.0:
            raise RuntimeError(f"R655 state-off score differs from base: {variant} {diff}")
    diagnostics = {
        "off_or_missing_weight_zero": True,
        "state_terms_only_when_on_and_rank_non_null": True,
        "base_ep_gate_unchanged": "K7/w1.5; fallback EP=0",
        "state_weight": c["state_weight"],
        "score_fields": fields,
        "null_semantics": {
            "state_off_returns_exact_base": True,
            "missing_state_returns_exact_base": True,
            "state_on_null_rank_skips_term": True,
            "all_components_null_returns_nan": True,
        },
    }
    return out, diagnostics


def _state_overlap_diagnostics(
    frame: pl.DataFrame,
    *,
    start: date,
    end: date,
) -> dict[str, Any]:
    """Report state overlap for one window; never gate or select on overlap."""
    rows = (
        frame.filter((pl.col("date") >= start) & (pl.col("date") <= end))
        .select("date", "_r655_state_liq_on", "_r655_state_merton_on")
        .unique("date")
    )
    liq = rows["_r655_state_liq_on"].fill_null(0).cast(pl.Int8)
    merton = rows["_r655_state_merton_on"].fill_null(0).cast(pl.Int8)
    both_on = int(((liq == 1) & (merton == 1)).sum())
    both_off = int(((liq == 0) & (merton == 0)).sum())
    union_on = int(((liq == 1) | (merton == 1)).sum())
    overlap_share = both_on / union_on if union_on else None
    sessions = int(rows.height)
    return {
        "start": str(start),
        "end": str(end),
        "sessions": sessions,
        "liquidity_on": int((liq == 1).sum()),
        "merton_on": int((merton == 1).sum()),
        "both_on": both_on,
        "both_off": both_off,
        "overlap_share_of_union": round(overlap_share, 10) if overlap_share is not None else None,
        "overlap_gt_0p75": bool(overlap_share is not None and overlap_share > 0.75),
        "diagnostic_only": True,
        "hard_gate": False,
        "deleted": False,
        "status_if_high_overlap": "state_redundant_watch_only",
    }


def _state_coverage_diagnostics(frame: pl.DataFrame) -> dict[str, Any]:
    c = _constants()
    return {
        window: _state_overlap_diagnostics(frame, start=start, end=end)
        for window, (start, end) in c["windows"].items()
    }


def _build_state_conditioned_panel(
    panel: pl.DataFrame,
    candidate_panel: pl.DataFrame,
    universe: dict[str, Any],
) -> tuple[pl.DataFrame, dict[str, Any]]:
    """Build the real score panel by reusing R654's prepared core/EP framework."""
    c = _constants()
    r654 = _r654()
    base_panel, base_diagnostics = r654._build_injection_panel(
        panel, candidate_panel, universe
    )
    expected = panel.select("symbol", "date").sort(["date", "symbol"])
    if not base_panel.select("symbol", "date").sort(["date", "symbol"]).equals(expected):
        raise RuntimeError("R655 R654 base panel axis mismatch")

    r644 = _r644()
    r632 = r644._r632b()
    r635 = r644._r635()
    r632._ensure_runtime_registry()
    work_factor_ids = [spec["factor_id"] for spec in c["state_specs"].values()]
    work, work_evidence = r632.build_work_panel(
        list(universe["selected_symbols"]), cutoff=c["end"]
    )
    missing = sorted(set(work_factor_ids) - set(work.columns))
    if missing:
        raise RuntimeError(f"R655 R632B work panel missing factors: {missing}")
    frame = base_panel.join(
        work.select(["symbol", "date", *work_factor_ids]),
        on=["symbol", "date"],
        how="left",
    )
    if frame.height != base_panel.height:
        raise RuntimeError("R655 state factor join changed row count")

    residual_diagnostics: dict[str, Any] = {}
    for state_name, spec in c["state_specs"].items():
        raw_rank = f"_r655_rank_{state_name}_raw"
        raw_residual = f"_r655_{state_name}_residual_raw"
        frame = frame.with_columns(
            r635._directional_percentile_expr(
                str(spec["factor_id"]), str(spec["factor_direction"])
            )
            .cast(pl.Float64)
            .alias(raw_rank)
        )
        frame, diagnostics = _r652a()._residualize_rank_against_core(
            frame,
            raw_rank,
            raw_residual,
            str(spec["residual_rank_column"]),
        )
        residual_diagnostics[state_name] = {
            **diagnostics,
            "reused_helper": "R652A._residualize_rank_against_core",
        }

    macro = r644._r578()._load_macro_frame(_project_root())
    for state_name, spec in c["state_specs"].items():
        state = _fixed_state_frame(
            macro,
            str(spec["macro_id"]),
            threshold=float(spec["threshold"]),
            direction=str(spec["direction"]),
        ).select(
            "date",
            pl.col("_state_value").alias(str(spec["state_value_column"])),
            pl.col("_state_on").alias(str(spec["state_on_column"])),
            pl.col("_threshold").alias(f"_r655_{state_name}_threshold"),
        )
        frame = frame.join(state, on="date", how="left")
        frame = frame.with_columns(
            pl.col(str(spec["state_on_column"])).fill_null(0).cast(pl.Int8)
        )
    if frame.height != panel.height:
        raise RuntimeError("R655 state join changed row count")

    out, score_diagnostics = _materialize_state_variant_scores(frame)
    r654_base_field = r654._constants()["score_fields"]["b7__ep_raw"]
    comparison = out.select(
        "symbol", "date", c["score_fields"]["base_ref"], r654_base_field
    )
    null_mismatch = comparison.filter(
        (pl.col(c["score_fields"]["base_ref"]).is_null() | pl.col(c["score_fields"]["base_ref"]).is_nan())
        != (pl.col(r654_base_field).is_null() | pl.col(r654_base_field).is_nan())
    ).height
    max_abs = float(
        comparison.select(
            (
                pl.col(c["score_fields"]["base_ref"]).fill_nan(None)
                - pl.col(r654_base_field).fill_nan(None)
            ).abs().max()
        ).item()
        or 0.0
    )
    if null_mismatch or max_abs != 0.0:
        raise RuntimeError(
            f"R655 base_ref differs from R654 b7 EP raw: null={null_mismatch}, max_abs={max_abs}"
        )
    state_coverage = _state_coverage_diagnostics(out)
    diagnostics = {
        "r654_base_diagnostics": base_diagnostics,
        "r632b_work_panel_evidence": {
            key: value for key, value in work_evidence.items() if key != "build_seconds"
        },
        "residual_diagnostics": residual_diagnostics,
        "score_diagnostics": score_diagnostics,
        "state_coverage": state_coverage,
        "base_reconstruction": {
            "r654_base_field": r654_base_field,
            "r655_base_field": c["score_fields"]["base_ref"],
            "null_mismatch_rows": int(null_mismatch),
            "max_abs_difference": max_abs,
            "exact_float_equal": max_abs == 0.0,
        },
        "state_semantics": {
            "thresholds_fixed_economic": True,
            "thresholds_estimated_from_train": False,
            "expanding_median_used": False,
            "shift_days": 1,
            "missing_state_weight": 0.0,
            "overlap_is_diagnostic_only": True,
            "overlap_hard_gate": False,
        },
    }
    return out.sort(["date", "symbol"]), diagnostics


def design_check() -> dict[str, Any]:
    c = _constants()
    return {
        "research_id": c["research_id"],
        "research_type": c["research_type"],
        "variants": list(c["variants"]),
        "grid": list(c["grid"]),
        "state_specs": c["state_specs"],
        "score_fields": c["score_fields"],
        "expected_outer_runs": c["expected_outer_runs"],
        "expected_fold_runs": c["expected_fold_runs"],
        "expected_new_runs": c["expected_new_runs"],
        "expected_evidence_runs": c["expected_evidence_runs"],
        "base_reuse": {
            "expected": c["base_reuse_expected"],
            "source_variant": c["base_source_variant"],
            "source_variant_effective": c["base_source_variant_effective"],
            "mode": c["base_reuse_mode"],
        },
        "state_policy": {
            "fixed_thresholds": True,
            "expanding_median": False,
            "overlap_hard_gate": False,
            "off_or_missing_weight_zero": True,
        },
        "output_policy": c["output_policy"],
        "implementation_scope": "state_scoring_only",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--design-check", action="store_true")
    args = parser.parse_args()
    if args.design_check:
        print(json.dumps(design_check(), ensure_ascii=False, indent=2, sort_keys=True, default=str))
        return 0
    raise SystemExit(
        "R655 prepared binding, freeze, preflight and backtest execution are "
        "deferred until the state scoring layer is reviewed."
    )


if __name__ == "__main__":
    raise SystemExit(main())
