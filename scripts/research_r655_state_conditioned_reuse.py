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
import traceback
from contextlib import suppress
from datetime import date, datetime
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



@cache
def _r653a() -> Any:
    return _load_module("research_r653a_high_return_risk_budget")


def _paths() -> dict[str, Path]:
    root = _project_root()
    research = root / "data" / "factor_research" / "research"
    return {
        "root": root,
        "data": root / "data",
        "research": research,
        "prereg": root / RESEARCH_PREREGISTRATION,
        "result": research / "r655_state_conditioned_reuse_result.json",
        "markdown": research / "r655_state_conditioned_reuse_result.md",
        "attempt": research / "r655_attempt1_failure.json",
        "r630_prereg": research / "r630_fixed_current_universe_evaluation_preregistration.json",
        "r630_result": research / "r630_fixed_current_universe_evaluation_result.json",
        "r630_markdown": research / "r630_fixed_current_universe_evaluation_result.md",
        "r630_runner": root / "scripts" / "research_r630_fixed_current_universe_evaluation.py",
        "r632b_prereg": research / "r632b_untested_factor_screen_preregistration.json",
        "r632b_result": research / "r632b_untested_factor_screen_result.json",
        "r632b_markdown": research / "r632b_untested_factor_screen_result.md",
        "r632b_runner": root / "scripts" / "research_r632b_untested_factor_screen.py",
        "r634a_prereg": research / "r634a_core_orthogonality_screen_preregistration.json",
        "r634a_result": research / "r634a_core_orthogonality_screen_result.json",
        "r634a_markdown": research / "r634a_core_orthogonality_screen_result.md",
        "r634a_runner": root / "scripts" / "research_r634a_core_orthogonality_screen.py",
        "r644_prereg": research / "r644_bk6_confirmation_preregistration.json",
        "r644_result": research / "r644_bk6_confirmation_result.json",
        "r644_markdown": research / "r644_bk6_confirmation_result.md",
        "r644_runner": root / "scripts" / "research_r644_bk6_confirmation.py",
        "r652a_prereg": research / "r652a_factor_reuse_residual_grid_preregistration.json",
        "r652a_result": research / "r652a_factor_reuse_residual_grid_result.json",
        "r652a_markdown": research / "r652a_factor_reuse_residual_grid_result.md",
        "r652a_runner": root / "scripts" / "research_r652a_factor_reuse_residual_grid.py",
        "r653a_prereg": research / "r653a_high_return_risk_budget_preregistration.json",
        "r653a_result": research / "r653a_high_return_risk_budget_result.json",
        "r653a_markdown": research / "r653a_high_return_risk_budget_result.md",
        "r653a_runner": root / "scripts" / "research_r653a_high_return_risk_budget.py",
        "r654_prereg": research / "r654_high_return_residual_composition_preregistration.json",
        "r654_result": research / "r654_high_return_residual_composition_result.json",
        "r654_markdown": research / "r654_high_return_residual_composition_result.md",
        "r654_runner": root / "scripts" / "research_r654_high_return_residual_composition.py",
    }


def _sha256(path: Path) -> str:
    return _r654().sha256(path)


def _verify_sidecar(path: Path) -> str:
    return _r654().verify_sidecar(path)


def _write_immutable(path: Path, raw: bytes) -> None:
    _r654()._write_immutable(path, raw)


def _canonical_digest(value: Any) -> str:
    return _r654()._canonical_digest(value)


def _r653a_base_variant() -> str:
    result = json.loads(_paths()["r653a_result"].read_text(encoding="utf-8"))
    variant = str(result["metrics"]["selection"]["selected_variant"])
    if not variant.endswith("k7_w1p5_p10_cap3"):
        raise RuntimeError(f"R653A selected base changed: {variant}")
    return variant


def _base_manifest_records() -> list[dict[str, Any]]:
    result = json.loads(_paths()["r653a_result"].read_text(encoding="utf-8"))
    base = _r653a_base_variant()
    records: list[dict[str, Any]] = []
    fold_map = result["metrics"]["variants"][base]
    for fold in _folds():
        record = fold_map[fold["id"]]
        records.append(
            {
                "phase": "train_fold",
                "window": fold["id"],
                "cost": "2x",
                **record,
            }
        )
    for window, cost_map in result["metrics"]["selected_outer"].items():
        for cost, record in cost_map.items():
            records.append(
                {
                    "phase": "outer",
                    "window": window,
                    "cost": cost,
                    **record,
                }
            )
    if len(records) != 12:
        raise RuntimeError(f"R653A base manifest records must be 12, got {len(records)}")
    for row in records:
        manifest = _paths()["data"] / str(row["manifest_path"])
        if not manifest.is_file() or _sha256(manifest) != row["manifest_sha256"]:
            raise RuntimeError(f"R653A base manifest hash invalid: {manifest}")
        formal = row.get("formal_evidence") or {}
        if not (
            formal.get("persistence") == "saved"
            and formal.get("lookahead") == "passed"
            and formal.get("execution_timing") == "passed"
        ):
            raise RuntimeError(f"R653A base formal evidence invalid: {manifest}")
    return records


def _source_binding() -> dict[str, Any]:
    out = dict(_r654()._source_binding())
    p = _paths()
    groups = {
        "r653a": (p["r653a_prereg"], p["r653a_result"], p["r653a_markdown"], p["r653a_runner"]),
        "r654": (p["r654_prereg"], p["r654_result"], p["r654_markdown"], p["r654_runner"]),
    }
    for name, (prereg, result, markdown, runner) in groups.items():
        out[name] = {
            "preregistration_sha256": _verify_sidecar(prereg),
            "result_sha256": _verify_sidecar(result),
            "markdown_sha256": _verify_sidecar(markdown),
            "runner_sha256": _sha256(runner),
        }
    return out


def _candidate_binding() -> dict[str, Any]:
    r652_binding = _r652a()._candidate_binding()
    r654_binding = _r654()._candidate_binding()
    found = {
        "uf_ep_roe_pb": r654_binding["factors"]["uf_ep_roe_pb"],
        "uf_low_amount_20": r652_binding["factors"]["uf_low_amount_20"],
        "uf_merton_dd": r652_binding["factors"]["uf_merton_dd"],
    }
    wanted = set(found)
    factors = {factor_id: row for factor_id, row in found.items() if factor_id in wanted}
    return {
        "r632b_factor_definition_bundle_sha256": r652_binding[
            "r632b_factor_definition_bundle_sha256"
        ],
        "catalog_snapshot_id": r652_binding.get("catalog_snapshot_id"),
        "catalog_snapshot_sha256": r652_binding.get("catalog_snapshot_sha256"),
        "factors": factors,
    }


def _helper_binding() -> dict[str, Any]:
    import inspect

    helper_functions = {
        "r654._build_injection_panel": _r654()._build_injection_panel,
        "r654._ep_weight_expr": _r654()._ep_weight_expr,
        "r654._score_expr": _r654()._score_expr,
        "r652a._residualize_rank_against_core": _r652a()._residualize_rank_against_core,
        "r653a._constants": _r653a()._constants,
        "r653a._build_variant_config": _r653a()._build_variant_config,
        "r630._run_metrics": _r644()._r630()._run_metrics,
    }
    helper_hashes = {
        name: _sha256_bytes(inspect.getsource(function).encode("utf-8"))
        for name, function in helper_functions.items()
    }
    document = {
        "helper_sha256": helper_hashes,
        "runner_sha256": {
            name: item["runner_sha256"] for name, item in _source_binding().items()
        },
        "state_semantics": {
            "thresholds": {"market_breadth_above_ma20": 0.50, "qvix_z_252": 0.0},
            "shift_days": 1,
            "expanding_median": False,
            "missing_weight": 0.0,
        },
        "base_reuse_semantics": (
            "R653A published 12 base run records and manifests are validated; curves are "
            "deterministically replayed with R653A's own prepared binding/config helper and "
            "must match source metrics.comparison.curve_sha256 without creating evidence runs."
        ),
    }
    return {**document, "combined_sha256": _canonical_digest(document)}


def _sha256_bytes(raw: bytes) -> str:
    import hashlib

    return hashlib.sha256(raw).hexdigest()


def _prepared_preview(prepared: Any) -> dict[str, Any]:
    return _r654()._prepared_preview(prepared)


def _score_binding_for_prepared(prepared: Any, fields: tuple[str, ...]) -> dict[str, str]:
    return _r654()._score_binding_for_prepared(prepared, fields)


def _snapshot_binding(
    root: Path,
    universe: dict[str, Any],
    prepared_matrix: dict[str, Any],
) -> dict[str, Any]:
    return _r654()._snapshot_binding(root, universe, prepared_matrix)


def _runtime_binding() -> dict[str, Any]:
    return _r654()._runtime_binding()


def _load_prepared_bindings(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or _project_root())
    r644 = _r644()
    r630 = r644._r630()
    base = r630._load_fixed_panel_and_prepared(root)
    universe = base["universe"]
    panel, diagnostics = _build_state_conditioned_panel(
        base["panel"], base["candidate_panel"], universe
    )
    p5 = base["p5"]
    service = base["service"]
    runtime_fixed = base["runtime_fixed"]
    c = _constants()
    fields = tuple(c["score_fields"][variant] for variant in c["variants"])
    prepared_by_window = dict(base["prepared_by_window"])
    prepared_matrix = dict(base["prepared_matrix"])
    score_binding: dict[str, Any] = {}
    for window in c["windows"]:
        base_prepared = base["prepared_by_window"][window]
        prepared = p5._extend_prepared_with_panel(base_prepared, panel, list(fields))
        preview = _prepared_preview(prepared)
        if preview["symbols"] != c["expected_fixed_symbols"]:
            raise RuntimeError(f"R655 prepared {window} symbol count changed")
        if preview["dates"] != c["expected_prepared_dates"][window]:
            raise RuntimeError(f"R655 prepared {window} dates changed")
        if preview["rows"] != preview["symbols"] * preview["dates"]:
            raise RuntimeError(f"R655 prepared {window} shape mismatch")
        base_preview = _prepared_preview(base_prepared)
        if (
            preview["symbols_sha256"] != base_preview["symbols_sha256"]
            or preview["dates_sha256"] != base_preview["dates_sha256"]
            or preview["close_sha256"] != base_preview["close_sha256"]
        ):
            raise RuntimeError(f"R655 prepared {window} geometry/close changed")
        prepared_by_window[window] = prepared
        prepared_matrix[window] = preview
        score_binding[window] = {
            "r630_score": r630.array_digest(base_prepared.market_data.fields["score"]),
            **_score_binding_for_prepared(prepared, fields),
        }
    for fold in _folds():
        window = fold["id"]
        base_prepared = r644._r578()._prepare(
            runtime_fixed,
            service,
            panel,
            start=fold["start"],
            end=fold["end"],
        )
        prepared = p5._extend_prepared_with_panel(base_prepared, panel, list(fields))
        preview = _prepared_preview(prepared)
        if preview["symbols"] != c["expected_fixed_symbols"]:
            raise RuntimeError(f"R655 fold {window} symbol count changed")
        if preview["rows"] != preview["symbols"] * preview["dates"]:
            raise RuntimeError(f"R655 fold {window} shape mismatch")
        if date.fromisoformat(str(preview["start"])) > fold["start"]:
            raise RuntimeError(f"R655 fold {window} lacks warmup")
        if date.fromisoformat(str(preview["end"])) > fold["end"]:
            raise RuntimeError(f"R655 fold {window} end exceeds fold")
        base_preview = _prepared_preview(base_prepared)
        if (
            preview["symbols_sha256"] != base_preview["symbols_sha256"]
            or preview["dates_sha256"] != base_preview["dates_sha256"]
            or preview["close_sha256"] != base_preview["close_sha256"]
        ):
            raise RuntimeError(f"R655 fold {window} geometry/close changed")
        prepared_by_window[window] = prepared
        prepared_matrix[window] = preview
        score_binding[window] = {
            "r630_score": r630.array_digest(base_prepared.market_data.fields["score"]),
            **_score_binding_for_prepared(prepared, fields),
        }

    r653a = json.loads(_paths()["r653a_result"].read_text(encoding="utf-8"))
    base_variant = _r653a_base_variant()
    base_field = f"r653a_{base_variant}_score"
    digest_checks: dict[str, Any] = {}
    for window in [*c["windows"], *[fold["id"] for fold in _folds()]]:
        expected = r653a["metrics"]["score_binding"][window][base_field]
        actual = score_binding[window][c["score_fields"]["base_ref"]]
        digest_checks[window] = {
            "expected_r653a": expected,
            "actual_r655": actual,
            "exact_match": actual == expected,
        }
    if not all(item["exact_match"] for item in digest_checks.values()):
        raise RuntimeError(f"R655 base score digest differs from R653A: {digest_checks}")
    diagnostics["base_score_digest_checks"] = digest_checks

    snapshot = _snapshot_binding(root, universe, prepared_matrix)
    runtime_binding = _runtime_binding()
    source_binding = _source_binding()
    candidate_binding = _candidate_binding()
    helper_binding = _helper_binding()
    input_hashes = r644._input_hashes(
        snapshot,
        runtime_binding,
        prepared_matrix,
        source_binding,
        universe,
        candidate_binding,
    )
    input_hashes["r655_helper_binding_sha256"] = helper_binding["combined_sha256"]
    return {
        **base,
        "panel": panel,
        "prepared_by_window": prepared_by_window,
        "prepared_matrix": prepared_matrix,
        "score_binding": score_binding,
        "score_diagnostics": diagnostics,
        "snapshot_binding": snapshot,
        "runtime_code_binding": runtime_binding,
        "source_artifact_binding": source_binding,
        "candidate_factor_binding": candidate_binding,
        "helper_binding": helper_binding,
        "base_variant": base_variant,
        "input_hashes": input_hashes,
    }


def _replay_base_curve(
    record: dict[str, Any],
    *,
    binding_653: dict[str, Any],
    prepared: Any,
    hs300: dict[str, float],
    equal_weight: dict[str, float],
) -> dict[str, Any]:
    from app.backtest.strategy import BacktestResultPolicy

    base_variant = _r653a_base_variant()
    c = _constants()
    if record["phase"] == "train_fold":
        fold = next(fold for fold in _folds() if fold["id"] == record["window"])
        start, end = fold["start"], fold["end"]
    else:
        start, end = c["windows"][record["window"]]
    config = _r653a()._build_variant_config(
        binding_653,
        prepared,
        variant=base_variant,
        start=start,
        end=end,
        cost=str(record["cost"]),
    )
    service = binding_653["service"]
    if prepared.signature != service._matrix_prepare_signature(config):
        raise RuntimeError(f"R655 base replay prepared signature mismatch: {record['window']}")
    result = service.run(
        config,
        prepared=prepared,
        result_policy=BacktestResultPolicy(include_monte_carlo=False),
    )
    if result.error:
        raise RuntimeError(f"R655 base replay error: {result.error}")
    trades = [trade if isinstance(trade, dict) else service._trade_to_dict(trade) for trade in result.trades]
    stats = binding_653["p5"]._select_stats(result.stats)
    run = {
        "label": f"r655_base_replay_{record['phase']}_{record['window']}_{record['cost']}",
        "start": str(start),
        "end": str(end),
        "curve": list(result.equity_curve),
        "stats": stats,
        "trades": trades,
        "trade_count": len(trades),
    }
    metrics = _r644()._r630()._run_metrics(run, hs300, equal_weight)
    curve_sha = metrics["comparison"]["curve_sha256"]
    expected_curve_sha = record["metrics"]["comparison"]["curve_sha256"]
    stats_equal = stats == record["stats"]
    trade_count_equal = len(trades) == int(record["trade_count"])
    return {
        "phase": record["phase"],
        "window": record["window"],
        "cost": record["cost"],
        "run_id": record["run_id"],
        "manifest_path": record["manifest_path"],
        "manifest_sha256": record["manifest_sha256"],
        "expected_curve_sha256": expected_curve_sha,
        "replayed_curve_sha256": curve_sha,
        "curve_exact_match": curve_sha == expected_curve_sha,
        "stats_exact_match": stats_equal,
        "trade_count_exact_match": trade_count_equal,
        "pass": bool(
            curve_sha == expected_curve_sha and stats_equal and trade_count_equal
        ),
    }


def _base_reuse_binding(loaded: dict[str, Any]) -> dict[str, Any]:
    records = _base_manifest_records()
    binding_653 = _r653a()._load_prepared_bindings(_project_root())
    service = loaded["service"]
    hs300 = _r644()._r554()._load_hs300_returns(service)
    equal_weight = _r644()._r554()._load_equal_weight_returns(loaded["candidate_panel"])
    rows = []
    for record in records:
        rows.append(
            _replay_base_curve(
                record,
                binding_653=binding_653,
                prepared=binding_653["prepared_by_window"][record["window"]],
                hs300=hs300,
                equal_weight=equal_weight,
            )
        )
    passed = all(row["pass"] for row in rows)
    return {
        "source": "R653A published base evidence",
        "source_variant": _r653a_base_variant(),
        "source_result_sha256": _verify_sidecar(_paths()["r653a_result"]),
        "record_count": len(records),
        "outer_count": sum(row["phase"] == "outer" for row in records),
        "fold_count": sum(row["phase"] == "train_fold" for row in records),
        "manifest_hashes_valid": True,
        "curve_replay_count": len(rows),
        "curve_exact_match_all": passed,
        "rows": rows,
        "new_evidence_runs": 0,
        "reuse_proven": passed,
        "reuse_mode": (
            "published_evidence_plus_deterministic_curve_replay"
            if passed
            else "reuse_not_proven_base_rerun_required"
        ),
    }



def _known_limits() -> list[str]:
    return [
        "R655 是 diagnostic_simulation：固定当前 283 只 HS300 成分池，historical_pit_claim=false；存在选池前视/幸存者偏差。",
        "仅 4 个变体：base_ref、liq_breadth_low、merton_qvix_high、liq_merton_combo；2 个固定状态，不做阈值或状态组合大网格。",
        "状态阈值固定为 market_breadth_above_ma20 <= 0.50 与 qvix_z_252 > 0.0，均只使用 T-1 shift；不使用 expanding median。",
        "状态 missing/off 时权重为 0；状态重叠仅诊断，不作选择硬门禁，也不删除 LM 变体。",
        "base 复用 R653A 已发布 9 outer + 3 fold run 记录；12 条 manifest 哈希已校验，12 条曲线由 R653A 自身 prepared/config helper 非 evidence 确定性重放并逐位匹配。",
        "新增 evidence run 仅 3 个状态变体 × 12 = 36；总证据 48 runs。若 base 复用证明失败，必须另行预注册 48 实跑，不得虚报复用。",
        "选择只用 F1/F2/F3 的 2x 三折收益 Pareto + max-min excess Sharpe；validation/recent/full/BH 不参与选择。",
        "validation 仅披露，若选中变体低于 base 1pp 或低于 -2pp 只标 validation_not_confirmed/watch_stateful，不回选。",
        "14 gate 与 BH-FDR 只作历史/统计支持，不是唯一淘汰标准；月度/bootstrap/time_concentrated 只作诊断。",
        "没有前向 OOS；active_version=null，不生成订单、纸面目标或生产启用。",
        "数据截止 2026-11-05；不联网、不采集、不同步、不定时。",
    ]


def scientific_design() -> dict[str, Any]:
    c = _constants()
    return {
        "research_id": c["research_id"],
        "research_type": RESEARCH_TYPE,
        "standard_reference": c["standard_reference"],
        "question": (
            "在 R653A 选中的 K7/w1.5/p10/cap3 底座上，低成交额 20 日与 Merton 违约距离"
            "两个旧因子，仅在预先固定的 T-1 市场状态开启时，能否提供 train 稳定的组合增量？"
        ),
        "hypothesis": (
            "liquidity breadth-low 与 Merton QVIX-high 状态分别提供不同信息轴；若状态化残差"
            "在 train 三折收益 Pareto 前沿内改善 max-min excess Sharpe，则保留状态候选；"
            "否则标记 state_tested_not_promoted，不再扩大状态网格。"
        ),
        "universe_policy": "fixed_current_constituents",
        "historical_pit_claim": False,
        "survivorship_bias": "acknowledged",
        "windows": {
            name: {"start": str(start), "end": str(end)}
            for name, (start, end) in c["windows"].items()
        },
        "all_windows": {
            **{
                name: {"start": str(start), "end": str(end), "kind": "outer"}
                for name, (start, end) in c["windows"].items()
            },
            **{
                fold["id"]: {
                    "start": str(fold["start"]),
                    "end": str(fold["end"]),
                    "kind": "train_internal_fold",
                    "label": fold["label"],
                }
                for fold in _folds()
            },
        },
        "coverage_window": {
            "start": str(c["coverage_start"]),
            "end": str(c["coverage_end"]),
        },
        "costs": {name: list(values) for name, values in c["costs"].items()},
        "variants": list(c["variants"]),
        "grid": list(c["grid"]),
        "state_specs": c["state_specs"],
        "state_weight": c["state_weight"],
        "base_reuse_policy": {
            "source": "R653A selected_outer 9 + variants[selected] F1/F2/F3 3",
            "expected_source_variant": _r653a_base_variant(),
            "manifest_count": 12,
            "manifest_hash_required": True,
            "curve_replay_required": True,
            "new_evidence_runs_for_base": 0,
            "failure_mode": "must_switch_to_explicit_48_run_preregistration",
        },
        "selection_protocol": {
            "selection_scope": "train_only",
            "selection_cost": "2x",
            "folds": ["f1", "f2", "f3"],
            "step_1": "three_fold_excess_return_pareto_frontier",
            "step_2": "maximize_min_excess_sharpe_within_frontier",
            "tie_breaker_1": "three_fold_total_excess_desc",
            "tie_breaker_2": "frozen_grid_order_asc",
            "validation_used_for_selection": False,
            "recent_used_for_selection": False,
            "full_used_for_selection": False,
            "bh_used_for_selection": False,
        },
        "validation_policy": {
            "role": "disclosure_only_no_reselection",
            "confirm_if_selected_excess_ge": -0.02,
            "confirm_if_selected_minus_base_ge": -0.01,
            "on_failure": "validation_not_confirmed_watch_stateful_no_reselection",
        },
        "run_budget": {
            "outer_runs": c["expected_outer_runs"],
            "fold_runs": c["expected_fold_runs"],
            "new_evidence_runs": c["expected_new_runs"],
            "base_reused_evidence_runs": 12,
            "total_evidence_runs": c["expected_evidence_runs"],
        },
        "execution": {
            "matching": c["matching"],
            "cost_multiplier": 2,
            "cost_stress_multiplier": 3,
            "cost_warning_multiplier": 5,
            "leverage": c["leverage"],
            "max_exposure_pct": c["max_exposure_pct"],
            "base_K": c["base_ep_k"],
            "base_w_ep": c["base_ep_w"],
            "base_fallback_w": c["base_fallback_w"],
            "top_rank": c["top_rank"],
            "max_positions": c["max_positions"],
            "industry_cap": c["industry_cap"],
            "max_hold_days": c["max_hold_days"],
            "stop_loss": c["stop_loss"],
            "entry_score": c["entry_score"],
            "exit_score": c["exit_score"],
        },
        "statistics": {
            "bh_family_size": 4,
            "bh_method": "three_fold_pooled_newey_west_lag20_boundary_aware_then_bh",
            "bh_role": "statistical_support_only_not_selection_or_gate",
            "bootstrap_block": c["bootstrap_block"],
            "bootstrap_paths": c["bootstrap_paths"],
        },
        "standard_validation": {
            "schema_version": 1,
            "suite_version": "v1",
            "gbm": {
                "status": "not_applicable",
                "required": False,
                "reason": "R655 是固定当前成分池纯历史 diagnostic_simulation，不是新策略声明或 GBM 压力结论。",
            },
            "parameter_mc": {
                "status": "complete",
                "required": True,
                "selection_policy": "train_select_validation_confirm",
                "grid_size": 4,
                "recent_used_for_selection": False,
                "selection_metric": "train_internal_three_fold_pareto_max_min_excess_sharpe",
                "tie_breaker": "three_fold_total_excess_desc_then_grid_order",
            },
        },
        "output_policy": c["output_policy"],
    }


def _score_diagnostics_binding(diagnostics: dict[str, Any]) -> dict[str, str]:
    return {
        "base_score_digest_checks": _canonical_digest(
            diagnostics["base_score_digest_checks"]
        ),
        "state_coverage": _canonical_digest(diagnostics["state_coverage"]),
        "residual_diagnostics": _canonical_digest(
            diagnostics["residual_diagnostics"]
        ),
        "score_diagnostics": _canonical_digest(diagnostics["score_diagnostics"]),
        "base_reconstruction": _canonical_digest(diagnostics["base_reconstruction"]),
        "state_semantics": _canonical_digest(diagnostics["state_semantics"]),
    }


def freeze_preregistration(root: Path | None = None) -> Path:
    root = Path(root or _project_root())
    paths = _paths()
    if paths["prereg"].exists() or paths["prereg"].with_name(
        paths["prereg"].name + ".sha256"
    ).exists():
        raise FileExistsError(f"R655 preregistration already exists: {paths['prereg']}")
    loaded = _load_prepared_bindings(root)
    reuse = _base_reuse_binding(loaded)
    if not reuse["reuse_proven"]:
        raise RuntimeError(
            "R655 base reuse not proven; explicit 48-run preregistration required"
        )
    c = _constants()
    design = scientific_design()
    gates = _r644()._gate_definitions()
    diagnostics = loaded["score_diagnostics"]
    base_reuse_sha = _canonical_digest(reuse)
    input_hashes = dict(loaded["input_hashes"])
    payload = {
        "schema_version": 1,
        "research_id": c["research_id"],
        "research_type": RESEARCH_TYPE,
        "question": design["question"],
        "hypothesis": design["hypothesis"],
        "study_scope": "research_only",
        "runner": c["runner"],
        "runner_sha256": _sha256(Path(__file__).resolve()),
        "data_source": "project_historical_fixed_current_constituents",
        "input_hashes": input_hashes,
        "parameters": {
            **design,
            "portfolio_binding_required": True,
            "universe": loaded["universe"],
            "gate_definitions": gates,
            "gate_table_row_count": 14,
            "prereg_gate_key_count": len(gates),
            "known_limits": _known_limits(),
            "snapshot_binding": loaded["snapshot_binding"],
            "prepared_matrix_binding": {
                "measured_before_any_return_run": True,
                "windows": loaded["prepared_matrix"],
                "score_binding": loaded["score_binding"],
            },
            "runtime_code_binding": {
                "measured_before_any_return_run": True,
                **loaded["runtime_code_binding"],
            },
            "source_artifact_binding": loaded["source_artifact_binding"],
            "candidate_factor_binding": loaded["candidate_factor_binding"],
            "helper_binding": loaded["helper_binding"],
            "score_diagnostics_binding": _score_diagnostics_binding(diagnostics),
            "base_reuse_binding": reuse,
            "base_reuse_binding_sha256": base_reuse_sha,
            "base_reuse_proven": True,
            "expected_new_evidence_runs": c["expected_new_runs"],
            "expected_total_evidence_runs": c["expected_evidence_runs"],
            "standard_binding": {
                "path": "docs/research-standard.md",
                "section": "1.1",
                "sha256": _sha256(_project_root() / "docs" / "research-standard.md"),
            },
        },
        "sample": {
            "coverage": {
                "start": str(c["coverage_start"]),
                "end": str(c["coverage_end"]),
                "sessions": 725,
            },
            "windows": {
                window: {
                    "start": spec["start"],
                    "end": spec["end"],
                    "load_start": loaded["prepared_matrix"][window]["start"],
                    "load_end": loaded["prepared_matrix"][window]["end"],
                    "kind": spec["kind"],
                }
                for window, spec in design["all_windows"].items()
            },
            "pit_end": "2026-11-05",
        },
        "execution": {
            key: design["execution"][key]
            for key in (
                "matching",
                "cost_multiplier",
                "cost_stress_multiplier",
                "cost_warning_multiplier",
                "leverage",
                "max_exposure_pct",
            )
        },
        "gates": {
            **gates,
            "known_limits": _known_limits(),
            "gate_table_row_count": 14,
            "prereg_gate_key_count": len(gates),
        },
        "falsification_checks": [
            "only four variants B/L/M/LM and two fixed states; no continuous threshold or grid search",
            "state thresholds remain 0.50 and 0.0 with shift(1); no expanding median",
            "missing/off state weight is exactly zero and score equals base",
            "state overlap is diagnostic only and cannot veto LM",
            "seven prepared windows bind all four score arrays before return runs",
            "base_ref score digest matches R653A on all seven windows",
            "R653A 12 base manifests are hash-valid and 12 replayed curves match source curve_sha256",
            "new evidence runs are exactly 36: L/M/LM x 9 outer + 3 folds",
            "selection uses only F1/F2/F3 2x; validation never reselects",
            "all four variants receive a disposition",
            "output policy all null/false; no active version, orders, paper target or production",
        ],
        "output_policy": c["output_policy"],
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    from app.factor_research.research_contract import ResearchPreregistration

    ResearchPreregistration.model_validate(payload)
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    _write_immutable(paths["prereg"], raw)
    return paths["prereg"]


def _verify_binding(root: Path | None = None, *, with_prepared: bool = False) -> dict[str, Any]:
    from app.factor_research.research_contract import ResearchPreregistration

    root = Path(root or _project_root())
    paths = _paths()
    prereg = ResearchPreregistration.model_validate_json(paths["prereg"].read_bytes())
    prereg_hash = _verify_sidecar(paths["prereg"])
    c = _constants()
    if prereg.research_id != c["research_id"] or prereg.research_type != RESEARCH_TYPE:
        raise RuntimeError("R655 preregistration identity mismatch")
    if prereg.runner_sha256 != _sha256(Path(__file__).resolve()):
        raise RuntimeError("R655 runner hash no longer matches preregistration")
    design = scientific_design()
    if prereg.parameters.get("variants") != list(c["variants"]):
        raise RuntimeError("R655 frozen variant family changed")
    if prereg.parameters.get("state_specs") != c["state_specs"]:
        raise RuntimeError("R655 frozen state specs changed")
    if prereg.parameters.get("selection_protocol") != design["selection_protocol"]:
        raise RuntimeError("R655 selection protocol changed")
    if prereg.parameters.get("base_reuse_proven") is not True:
        raise RuntimeError("R655 base reuse is not proven")
    standard_binding = prereg.parameters.get("standard_binding") or {}
    if standard_binding.get("sha256") != _sha256(_project_root() / "docs" / "research-standard.md"):
        raise RuntimeError("R655 research-standard binding changed")
    result: dict[str, Any] = {
        "preregistration_sha256": prereg_hash,
        "snapshot_binding": prereg.parameters["snapshot_binding"],
        "runtime_code_binding": prereg.parameters["runtime_code_binding"],
        "source_artifact_binding": prereg.parameters["source_artifact_binding"],
        "candidate_factor_binding": prereg.parameters["candidate_factor_binding"],
        "helper_binding": prereg.parameters["helper_binding"],
        "prepared_matrix_binding": prereg.parameters["prepared_matrix_binding"][
            "windows"
        ],
        "score_binding": prereg.parameters["prepared_matrix_binding"]["score_binding"],
    }
    if with_prepared:
        loaded = _load_prepared_bindings(root)
        if loaded["prepared_matrix"] != prereg.parameters["prepared_matrix_binding"]["windows"]:
            raise RuntimeError("R655 prepared matrix binding mismatch")
        if loaded["score_binding"] != prereg.parameters["prepared_matrix_binding"]["score_binding"]:
            raise RuntimeError("R655 score binding mismatch")
        if loaded["snapshot_binding"] != prereg.parameters["snapshot_binding"]:
            raise RuntimeError("R655 seven-window kline binding mismatch")
        if loaded["runtime_code_binding"] != prereg.parameters["runtime_code_binding"]:
            raise RuntimeError("R655 runtime code binding changed")
        if loaded["source_artifact_binding"] != prereg.parameters["source_artifact_binding"]:
            raise RuntimeError("R655 source artifact binding changed")
        if loaded["candidate_factor_binding"] != prereg.parameters["candidate_factor_binding"]:
            raise RuntimeError("R655 candidate factor binding changed")
        if loaded["helper_binding"] != prereg.parameters["helper_binding"]:
            raise RuntimeError("R655 helper binding changed")
        if loaded["input_hashes"] != prereg.input_hashes:
            raise RuntimeError("R655 input_hashes changed")
        current_binding = _score_diagnostics_binding(loaded["score_diagnostics"])
        if current_binding != prereg.parameters["score_diagnostics_binding"]:
            raise RuntimeError("R655 score diagnostics binding changed")
        result.update(loaded)
    return result


def preflight(root: Path | None = None) -> dict[str, Any]:
    binding = _verify_binding(root, with_prepared=True)
    diagnostics = binding["score_diagnostics"]
    reuse = _base_reuse_binding(binding)
    prereg = json.loads(_paths()["prereg"].read_text(encoding="utf-8"))
    prereg_reuse_sha = prereg["parameters"]["base_reuse_binding_sha256"]
    current_reuse_sha = _canonical_digest(reuse)
    checks = {
        "prepared_geometry_all_seven_windows": all(
            item["symbols"] == _constants()["expected_fixed_symbols"]
            and item["rows"] == item["symbols"] * item["dates"]
            for item in binding["prepared_matrix"].values()
        ),
        "base_score_digest_vs_r653a": all(
            item["exact_match"]
            for item in diagnostics["base_score_digest_checks"].values()
        ),
        "base_reuse_manifests_12_valid": reuse["manifest_hashes_valid"],
        "base_reuse_curves_12_exact": reuse["curve_exact_match_all"],
        "base_reuse_binding_sha256_match": current_reuse_sha == prereg_reuse_sha,
        "state_thresholds_fixed": (
            _state_specs()["liquidity"]["threshold"] == 0.50
            and _state_specs()["merton"]["threshold"] == 0.0
            and not diagnostics["state_semantics"]["expanding_median_used"]
        ),
        "state_missing_off_zero": diagnostics["state_semantics"]["missing_state_weight"] == 0.0,
        "state_overlap_diagnostic_only": (
            all(
                item["diagnostic_only"] is True and item["hard_gate"] is False
                for item in diagnostics["state_coverage"].values()
            )
        ),
        "base_reconstruction_exact": diagnostics["base_reconstruction"][
            "exact_float_equal"
        ],
        "residual_checks": all(
            all(value for by_window in item["checks"].values() for value in by_window.values())
            for item in diagnostics["residual_diagnostics"].values()
        ),
        "helper_hashes_present": bool(binding["helper_binding"].get("combined_sha256")),
        "expected_new_runs_36": prereg["parameters"]["expected_new_evidence_runs"] == 36,
        "expected_total_evidence_48": prereg["parameters"]["expected_total_evidence_runs"] == 48,
    }
    if not all(checks.values()):
        raise RuntimeError(f"R655 preflight failed: {checks}")
    return {
        "research_id": _constants()["research_id"],
        "preregistration_sha256": binding["preregistration_sha256"],
        "checks": checks,
        "prepared_matrix_binding": binding["prepared_matrix"],
        "score_binding": binding["score_binding"],
        "base_score_digest_checks": diagnostics["base_score_digest_checks"],
        "state_coverage": diagnostics["state_coverage"],
        "base_reuse": {
            "record_count": reuse["record_count"],
            "outer_count": reuse["outer_count"],
            "fold_count": reuse["fold_count"],
            "manifest_hashes_valid": reuse["manifest_hashes_valid"],
            "curve_exact_match_all": reuse["curve_exact_match_all"],
            "reuse_proven": reuse["reuse_proven"],
            "reuse_mode": reuse["reuse_mode"],
            "binding_sha256": current_reuse_sha,
        },
        "helper_binding": binding["helper_binding"],
        "expected_new_runs": 36,
        "expected_total_evidence_runs": 48,
    }


def design_check(root: Path | None = None) -> dict[str, Any]:
    c = _constants()
    loaded = _load_prepared_bindings(root)
    reuse = _base_reuse_binding(loaded)
    diagnostics = loaded["score_diagnostics"]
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
        "prepared_matrix_binding": loaded["prepared_matrix"],
        "score_binding": loaded["score_binding"],
        "base_score_digest_checks": diagnostics["base_score_digest_checks"],
        "state_coverage": diagnostics["state_coverage"],
        "base_reconstruction": diagnostics["base_reconstruction"],
        "base_reuse": {
            "record_count": reuse["record_count"],
            "outer_count": reuse["outer_count"],
            "fold_count": reuse["fold_count"],
            "manifest_hashes_valid": reuse["manifest_hashes_valid"],
            "curve_exact_match_all": reuse["curve_exact_match_all"],
            "reuse_proven": reuse["reuse_proven"],
            "reuse_mode": reuse["reuse_mode"],
            "binding_sha256": _canonical_digest(reuse),
        },
        "helper_binding": loaded["helper_binding"],
        "state_policy": {
            "fixed_thresholds": True,
            "expanding_median": False,
            "overlap_hard_gate": False,
            "off_or_missing_weight_zero": True,
        },
        "output_policy": c["output_policy"],
        "implementation_scope": "prepared_binding_ready_preflight_pending",
    }


def _write_attempt(error: BaseException) -> Path:
    path = _paths()["attempt"]
    payload = {
        "schema_version": 1,
        "research_id": "R655",
        "round": "R655",
        "attempt": 1,
        "status": "attempt_1_failed_before_result_publication",
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "failed_stage": "design_preflight_or_freeze",
        "failure": f"{type(error).__name__}: {error}",
        "traceback": traceback.format_exc(),
        "attempted_preregistration": RESEARCH_PREREGISTRATION,
        "attempted_preregistration_sha256": None,
        "attempted_runner_sha256": _sha256(Path(__file__).resolve()),
        "impact": {"result_published": False},
        "future_retry_name_if_needed": "R655A",
        "output_policy": _constants()["output_policy"],
    }
    with suppress(Exception):
        payload["attempted_preregistration_sha256"] = _verify_sidecar(
            _paths()["prereg"]
        )
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    _write_immutable(path, raw)
    return path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--design-check", action="store_true")
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    try:
        if args.design_check:
            print(json.dumps(design_check(_project_root()), ensure_ascii=False, indent=2, sort_keys=True, default=str))
            return 0
        if args.freeze_preregistration:
            path = freeze_preregistration(_project_root())
            print(
                json.dumps(
                    {
                        "preregistration": str(path.relative_to(_project_root())),
                        "preregistration_sha256": _verify_sidecar(path),
                        "runner_sha256": _sha256(Path(__file__).resolve()),
                    },
                    ensure_ascii=False,
                )
            )
            return 0
        if args.preflight:
            print(json.dumps(preflight(_project_root()), ensure_ascii=False, indent=2, sort_keys=True, default=str))
            return 0
        raise SystemExit("R655 backtest execution is deferred until preflight review.")
    except BaseException as exc:
        if not _paths()["result"].exists() and not _paths()["markdown"].exists():
            try:
                attempt = _write_attempt(exc)
                print(f"R655 failed; attempt record written to {attempt}", file=sys.stderr)
            except FileExistsError:
                print("R655 failed; existing immutable attempt record retained", file=sys.stderr)
        raise


if __name__ == "__main__":
    raise SystemExit(main())
