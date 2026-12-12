#!/usr/bin/env python3
"""R676 fixed vol_price_corr_20d low rank-core-residual 0.05 mechanism test.

R661A classified vol_price_corr_20d as a posthoc state_candidate with
state_alpha_status=not_validated. R676 does not inherit or validate that state
label. It declares one new mechanism hypothesis, fixes the candidate and run
budget, and reuses the existing R675/K7 formal, replay, binding and publication
chain without running any portfolio return before preregistration.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import json
import math
import sys
import tempfile
from collections.abc import Mapping
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import research_r672_scoring as scoring  # noqa: E402
import research_r673a_runtime_score_weight_recovery as recovery  # noqa: E402


def _load_r675_runtime() -> Any:
    """Load R675 under a private name so R676 activation cannot mutate its tests."""
    name = "research_r675_runtime_for_r676"
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    path = ROOT / "scripts/research_r675_vwap_bias_reverse.py"
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load R675 runtime: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


runner = _load_r675_runtime()
runtime_base = runner.base
shared = runner.shared

RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_ID = "R676"
RUNNER = "scripts/research_r676_vol_price_corr_residual.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r676_vol_price_corr_residual_preregistration.json"
)
PREREG_PATH = ROOT / RESEARCH_PREREGISTRATION
RESULT_PATH = ROOT / "data/factor_research/research/r676_vol_price_corr_residual_result.json"
MARKDOWN_PATH = RESULT_PATH.with_suffix(".md")
ATTEMPT_PATH = RESULT_PATH.with_name("r676_vol_price_corr_residual_attempt.json")
TEST_PATH = ROOT / "backend/tests/test_research_r676_vol_price_corr_residual.py"
SPEC_PATH = ROOT / "docs/superpowers/specs/2026-12-12-r676-vol-price-corr-residual.md"
PLAN_PATH = ROOT / "docs/superpowers/plans/2026-12-12-r676-vol-price-corr-residual.md"

FACTOR_ID = "vol_price_corr_20d"
FACTOR_DIRECTION = "low"
FACTOR_MODE = "rank-core-residual"
CANDIDATE_WEIGHT = 0.05
CANDIDATE_VARIANT = "vol_price_corr_20d_rank_core_residual_w0p05"
CONTROL_VARIANT = runtime_base.CONTROL_VARIANT
VARIANTS = (CONTROL_VARIANT, CANDIDATE_VARIANT)
SCORE_FIELD = "r676_vol_price_corr_20d_low_rank_core_residual_w0p05_score"
BASELINE_SCORE_FIELD = runtime_base.SCORE_FIELD
RAW_RANK_FIELD = "_r676_vol_price_corr_20d_low_raw_rank"
RESIDUAL_RAW_FIELD = "_r676_vol_price_corr_20d_rank_core_residual_raw"
RESIDUAL_RANK_FIELD = "_r676_vol_price_corr_20d_rank_core_residual_rank"
BASE_NUMERATOR_FIELD = "_r676_base_numerator"
BASE_DENOMINATOR_FIELD = "_r676_base_denominator"
BASE_SCORE_CHECK_FIELD = "_r676_base_score_check"
MIN_CROSS_SECTION = 30
FOLDS = runtime_base.FOLDS
OUTER_WINDOWS = runtime_base.OUTER_WINDOWS
ALL_WINDOWS = runtime_base.ALL_WINDOWS
_OUTER_COSTS = runtime_base._OUTER_COSTS
_COST_PROFILES = runtime_base._COST_PROFILES
_RUN_ID_RE = runtime_base._RUN_ID_RE
_SHA_RE = runtime_base._SHA_RE

EXPECTED_FACTOR_DEFINITION = (
    "sha256:518efbfce9150466c386288ddb537b00001d672e541ae662276349ab251d9817"
)
EXPECTED_FACTOR_COVERAGE = 1.0
EXPECTED_TRAIN_PARTIAL_NW_T = 2.759537
EXPECTED_VALIDATION_PARTIAL_NW_T = -0.477092
RESIDUAL_SEMANTICS = (
    "daily rank(candidate low percentile) OLS on rank(core_score) with intercept; "
    "then high percentile of the residual"
)
MECHANISM_HYPOTHESIS = (
    "A low 20-day volume-price-correlation residual after daily rank(core_score) "
    "may capture volume-price structure not already represented by K7."
)
CANDIDATE_LINEAGE = {
    "r661a_disposition": "state_candidate",
    "r661a_state_alpha_status": "not_validated",
    "r661a_candidate_eligible": False,
    "r661a_ineligibility_reason": "same_axis_prior_component:cf_volume_price_structure",
    "r661a_train_partial_nw_t": EXPECTED_TRAIN_PARTIAL_NW_T,
    "r661a_validation_partial_nw_t": EXPECTED_VALIDATION_PARTIAL_NW_T,
    "r661a_validation_used_for_selection": False,
    "r661a_recent_used_for_selection": False,
    "r676_role": "new_predeclared_mechanism_hypothesis",
    "inherits_posthoc_state_label": False,
    "validates_posthoc_state_label": False,
    "promotes_posthoc_state_label": False,
}


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def canonical_sha256(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def verify_sidecar(path: Path) -> str:
    return runner.verify_sidecar(path)


def output_policy() -> dict[str, Any]:
    return runner.output_policy()


def candidate_policy() -> dict[str, Any]:
    return {
        "factor_id": FACTOR_ID,
        "direction": FACTOR_DIRECTION,
        "mode": FACTOR_MODE,
        "candidate_weight": CANDIDATE_WEIGHT,
        "residual_semantics": RESIDUAL_SEMANTICS,
        "missing_policy": "skip_candidate_numerator_and_denominator_no_zero_fill",
        "raw_variant": False,
        "high_direction": False,
        "weight_grid": False,
        "blend": False,
        "state_gate": False,
        "inherits_posthoc_state_label": False,
        "validates_posthoc_state_label": False,
        "promotes_posthoc_state_label": False,
    }


def candidate_spec() -> dict[str, Any]:
    return {
        "variant": CANDIDATE_VARIANT,
        "position_sizing": "equal",
        "score_field": SCORE_FIELD,
        "factor_id": FACTOR_ID,
        "factor_direction": FACTOR_DIRECTION,
        "factor_mode": FACTOR_MODE,
        "candidate_weight": CANDIDATE_WEIGHT,
        "residual_semantics": RESIDUAL_SEMANTICS,
        "mechanism_hypothesis": MECHANISM_HYPOTHESIS,
        "candidate_lineage": copy.deepcopy(CANDIDATE_LINEAGE),
        "top_rank": 20,
        "max_positions": 10,
        "industry_cap": 3,
        "max_hold_days": 60,
        "stop_loss": -0.12,
        "trailing_stop": None,
        "matching": "open_t+1",
        "max_exposure_pct": 1.0,
        "leverage": "none",
        "missing_policy": "skip_candidate_numerator_and_denominator_no_zero_fill",
        **candidate_policy(),
    }


def control_spec() -> dict[str, Any]:
    spec = next(row for row in runtime_base.variant_specs() if row["variant"] == CONTROL_VARIANT)
    return {**spec, "role": "R673 equal control manifest replay"}


def run_plan() -> dict[str, Any]:
    new_runs: list[dict[str, Any]] = []
    reuse_runs: list[dict[str, Any]] = []
    for row in runtime_base.run_plan()["new_runs"]:
        if row["variant"] != CONTROL_VARIANT:
            continue
        reuse_runs.append({**row, "variant": CONTROL_VARIANT, "role": "control_manifest_replay"})
        new_runs.append({**row, "variant": CANDIDATE_VARIANT, "role": "candidate_formal"})
    counts = {
        "new": len(new_runs),
        "reuse": len(reuse_runs),
        "total": len(new_runs) + len(reuse_runs),
        "per_variant": {variant: 12 for variant in VARIANTS},
    }
    expected = {
        "new": 12,
        "reuse": 12,
        "total": 24,
        "per_variant": {CONTROL_VARIANT: 12, CANDIDATE_VARIANT: 12},
    }
    if counts != expected:
        raise RuntimeError(f"R676 run budget changed: {counts}")
    return {
        "research_id": RESEARCH_ID,
        "variants": VARIANTS,
        "control_variant": CONTROL_VARIANT,
        "candidate_variant": CANDIDATE_VARIANT,
        "new_runs": new_runs,
        "reuse_runs": reuse_runs,
        "runs": [*new_runs, *reuse_runs],
        "counts": counts,
    }


def selection_protocol() -> dict[str, Any]:
    return {
        "version": "r676_vol_price_corr_residual_return_first_v1",
        "selection_scope": "train_f1_f2_f3_2x_candidate_minus_R673_equal_control",
        "eligibility": {
            "mean_incremental_excess_annual": ">0",
            "compounded_incremental_return": ">0",
            "missing": "ineligible_not_zero",
        },
        "risk_missing_policy": "disclosed_unknown_no_veto",
        "risk_dimensions": [
            "mean_incremental_sharpe",
            "min_incremental_sharpe",
            "worst_fold_max_drawdown",
            "bootstrap",
            "concentration",
        ],
        "risk_metrics_role": "disclosure_only_no_veto",
        "validation_policy": "selected_absolute_excess_and_candidate_minus_control_positive",
        "validation_used_for_selection": False,
        "recent_used_for_selection": False,
        "candidate_lineage": copy.deepcopy(CANDIDATE_LINEAGE),
        "mechanism_hypothesis": MECHANISM_HYPOTHESIS,
        "only_frozen_difference": (
            "candidate adds vol_price_corr_20d direction=low rank-core-residual weight=0.05"
        ),
    }


def _number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _candidate_raw_rank_frame(frame: pl.DataFrame) -> pl.DataFrame:
    if not {"date", "symbol", FACTOR_ID}.issubset(frame.columns):
        raise ValueError(f"candidate frame requires date, symbol and {FACTOR_ID}")
    value = pl.col(FACTOR_ID).cast(pl.Float64)
    finite = pl.when(value.is_not_null() & value.is_finite()).then(value).otherwise(None)
    ranked = frame.with_columns(finite.alias("_r676_finite_candidate"))
    return ranked.with_columns(
        shared._r652a()
        ._directional_percentile_expr("_r676_finite_candidate", FACTOR_DIRECTION)
        .cast(pl.Float64)
        .alias(RAW_RANK_FIELD)
    ).drop("_r676_finite_candidate")


def candidate_rank_frame(frame: pl.DataFrame) -> pl.DataFrame:
    raw = _candidate_raw_rank_frame(frame)
    residualized, _diagnostics = scoring.residualize_candidate_rank(
        raw,
        RAW_RANK_FIELD,
        RESIDUAL_RAW_FIELD,
        RESIDUAL_RANK_FIELD,
    )
    return residualized


def _summarize_residual_diagnostics(diagnostics: Mapping[str, Any]) -> dict[str, Any]:
    rows = list(diagnostics.get("dates") or [])
    valid = [row for row in rows if row.get("status") != "insufficient_cross_section"]
    statuses: dict[str, int] = {}
    for row in rows:
        status = str(row.get("status") or "ok")
        statuses[status] = statuses.get(status, 0) + 1
    n_values = [int(row["n"]) for row in rows if isinstance(row.get("n"), int)]
    mean_errors = [
        float(row["mean_error"]) for row in valid if isinstance(row.get("mean_error"), (int, float))
    ]
    orthogonal_errors = [
        float(row["orthogonal_error"])
        for row in valid
        if isinstance(row.get("orthogonal_error"), (int, float))
    ]
    return {
        "algorithm": diagnostics.get("algorithm"),
        "control": diagnostics.get("control"),
        "min_cross_section": diagnostics.get("min_cross_section"),
        "n_dates": len(rows),
        "valid_dates": len(valid),
        "status_counts": statuses,
        "min_n": min(n_values) if n_values else None,
        "max_n": max(n_values) if n_values else None,
        "max_mean_error": max(mean_errors) if mean_errors else None,
        "max_orthogonal_error": max(orthogonal_errors) if orthogonal_errors else None,
    }


def _raw_residual_daily_rank_correlation(panel: pl.DataFrame) -> dict[str, Any]:
    rows = (
        panel.group_by("date")
        .agg(pl.corr(pl.col(RAW_RANK_FIELD), pl.col(RESIDUAL_RANK_FIELD)).alias("correlation"))
        .filter(pl.col("correlation").is_not_null() & pl.col("correlation").is_finite())
        .sort("date")
    )
    if rows.height == 0:
        return {"n_dates": 0, "mean": None, "mean_abs": None, "max_abs": None}
    values = rows["correlation"].to_numpy().astype(float)
    return {
        "n_dates": rows.height,
        "mean": float(np.mean(values)),
        "mean_abs": float(np.mean(np.abs(values))),
        "max_abs": float(np.max(np.abs(values))),
    }


def _score_diagnostics(panel: pl.DataFrame) -> dict[str, Any]:
    return runner._score_diagnostics(panel)


def _materialize_candidate_scores(
    panel: pl.DataFrame,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    required = {
        "date",
        "symbol",
        "core_score",
        FACTOR_ID,
        "_core_numerator",
        "_core_denominator",
        "_r657_rank_ep_raw",
        "_r657_rank_cash_quality_residual",
        BASELINE_SCORE_FIELD,
    }
    missing = sorted(required - set(panel.columns))
    if missing:
        raise RuntimeError(f"R676 base panel missing fields: {missing}")
    raw_ranked = _candidate_raw_rank_frame(panel)
    scored, residual_diagnostics = scoring.residualize_candidate_rank(
        raw_ranked,
        RAW_RANK_FIELD,
        RESIDUAL_RAW_FIELD,
        RESIDUAL_RANK_FIELD,
    )
    numerator, denominator = shared._base_terms_expr()
    scored = scored.with_columns(
        numerator.alias(BASE_NUMERATOR_FIELD),
        denominator.alias(BASE_DENOMINATOR_FIELD),
    )
    base_check = shared._composite_score_expr(
        numerator=pl.col(BASE_NUMERATOR_FIELD),
        denominator=pl.col(BASE_DENOMINATOR_FIELD),
    )
    scored = scored.with_columns(base_check.alias(BASE_SCORE_CHECK_FIELD))
    difference = scored.select(
        (pl.col(BASE_SCORE_CHECK_FIELD) - pl.col(BASELINE_SCORE_FIELD)).abs().max()
    ).item()
    if difference is None or not math.isfinite(float(difference)) or float(difference) > 1e-9:
        raise RuntimeError(f"R676 base score reconstruction mismatch: {difference}")
    candidate = shared._composite_score_expr(
        numerator=pl.col(BASE_NUMERATOR_FIELD),
        denominator=pl.col(BASE_DENOMINATOR_FIELD),
        candidate_rank=pl.col(RESIDUAL_RANK_FIELD),
        candidate_weight=CANDIDATE_WEIGHT,
    )
    scored = scored.with_columns(candidate.alias(SCORE_FIELD)).sort(["date", "symbol"])
    diagnostics = _score_diagnostics(scored)
    diagnostics["base_score_reconstruction_max_abs_diff"] = float(difference)
    diagnostics["residual"] = residual_diagnostics
    diagnostics["residual_summary"] = _summarize_residual_diagnostics(residual_diagnostics)
    diagnostics["residual_semantics"] = RESIDUAL_SEMANTICS
    diagnostics["raw_residual_daily_rank_correlation"] = _raw_residual_daily_rank_correlation(
        scored
    )
    return scored, diagnostics


def _load_candidate_prepared(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    loaded = runtime_base._load_prepared(root)
    binding = candidate_factor_binding(root)
    factor_panel, evidence = shared._r661a()._build_r661_factor_panel(root, cutoff=shared.CUTOFF)
    if FACTOR_ID not in factor_panel.columns:
        raise RuntimeError("R676 local historical panel lacks vol_price_corr_20d")
    panel = loaded["panel"].join(
        factor_panel.select(["date", "symbol", FACTOR_ID]),
        on=["date", "symbol"],
        how="left",
        validate="1:1",
    )
    if panel.height != loaded["panel"].height:
        raise RuntimeError("R676 vol_price_corr_20d join changed panel row count")
    scored, diagnostics = _materialize_candidate_scores(panel)
    prepared_by_window, prepared_matrix, score_binding = runner._extend_prepared(loaded, scored)
    research_coverage = float(diagnostics["windows"]["full"]["candidate_coverage"])
    panel_coverage = float(diagnostics["candidate_coverage_full"])
    if not (0.99 <= research_coverage <= 1.0):
        raise RuntimeError(
            f"R676 residual candidate research-window coverage changed: {research_coverage}"
        )
    if abs(research_coverage - float(binding["coverage_full"])) > 1e-3:
        raise RuntimeError("R676 residual candidate coverage differs from the frozen R661A window")
    if any(
        float(row["score_coverage"]) < 0.99 or float(row["candidate_coverage"]) < 0.99
        for row in diagnostics["windows"].values()
    ):
        raise RuntimeError("R676 residual candidate score coverage too low")
    return {
        **loaded,
        "root": root,
        "candidate_binding": binding,
        "factor_panel_evidence": evidence,
        "panel": scored,
        "score_diagnostics": diagnostics,
        "candidate_coverage": {
            "rank_core_residual": research_coverage,
            "panel_coverage_full": panel_coverage,
            "coverage_full": binding["coverage_full"],
        },
        "residual_semantics": RESIDUAL_SEMANTICS,
        "residual_diagnostics": diagnostics["residual"],
        "residual_diagnostics_summary": diagnostics["residual_summary"],
        "raw_residual_daily_rank_correlation": diagnostics["raw_residual_daily_rank_correlation"],
        "prepared_by_window": prepared_by_window,
        "prepared_matrix": prepared_matrix,
        "score_binding": score_binding,
        "score_fingerprint": canonical_sha256(score_binding),
    }


def candidate_factor_binding(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    factor = runner._read_r661a_factor_row(root)
    specs = shared._r661a().factor_specs()
    spec = specs.get(FACTOR_ID)
    if spec is None:
        raise RuntimeError(f"R676 {FACTOR_ID} is missing from the frozen factor library")
    if (
        factor.get("definition_fingerprint") != EXPECTED_FACTOR_DEFINITION
        or spec.get("definition_fingerprint") != EXPECTED_FACTOR_DEFINITION
    ):
        raise RuntimeError("R676 vol_price_corr_20d definition fingerprint changed")
    if not spec.get("computable"):
        raise RuntimeError("R676 vol_price_corr_20d is not computable")
    if spec.get("future_data_status") != "clear":
        raise RuntimeError("R676 vol_price_corr_20d future-data status is not clear")
    if bool(spec.get("lookahead_blocked")):
        raise RuntimeError("R676 vol_price_corr_20d is lookahead-blocked")
    coverage = factor.get("coverage") or {}
    coverage_full = float(factor.get("coverage_ratio_full") or 0.0)
    if not math.isfinite(coverage_full) or abs(coverage_full - EXPECTED_FACTOR_COVERAGE) > 1e-9:
        raise RuntimeError("R676 vol_price_corr_20d full coverage changed")
    orientation = factor.get("orientation") or {}
    train_t = _number(orientation.get("original_train_partial_nw_t"))
    if train_t is None or abs(train_t - EXPECTED_TRAIN_PARTIAL_NW_T) > 1e-6:
        raise RuntimeError("R676 vol_price_corr_20d train partial NW t changed")
    if int(orientation.get("selected_sign") or 0) != -1:
        raise RuntimeError("R676 vol_price_corr_20d selected sign is not low")
    if (
        factor.get("disposition") != "state_candidate"
        or factor.get("state_alpha_status") != "not_validated"
    ):
        raise RuntimeError("R676 vol_price_corr_20d lineage is not state_candidate/not_validated")
    validation = ((factor.get("partial_ic") or {}).get("selected") or {}).get("validation") or {}
    validation_t = _number(validation.get("nw_t_directional"))
    if validation_t is None or abs(validation_t - EXPECTED_VALIDATION_PARTIAL_NW_T) > 1e-6:
        raise RuntimeError("R676 vol_price_corr_20d validation disclosure changed")
    audit = (
        json.loads(
            (
                root
                / "data/factor_research/research/r661a_full_library_incremental_screen_result.json"
            ).read_text(encoding="utf-8")
        )
        .get("metrics", {})
        .get("lookahead_audit", {})
    )
    prefix_checks = (audit.get("prefix_invariance") or {}).get("checks") or []
    prefix_pass = [
        ((row.get("factors") or {}).get(FACTOR_ID) or {}).get("pass") for row in prefix_checks
    ]
    static_pass = (
        ((audit.get("static_definition_audit") or {}).get("factors") or {}).get(FACTOR_ID) or {}
    ).get("pass")
    if (
        not prefix_pass
        or not all(value is True for value in prefix_pass)
        or static_pass is not True
    ):
        raise RuntimeError("R676 vol_price_corr_20d lookahead audit did not pass")
    return {
        "factor_id": FACTOR_ID,
        "label": factor.get("label"),
        "direction": FACTOR_DIRECTION,
        "mode": FACTOR_MODE,
        "weight": CANDIDATE_WEIGHT,
        "score_field": SCORE_FIELD,
        "definition_fingerprint": EXPECTED_FACTOR_DEFINITION,
        "pit_status": factor.get("pit_status"),
        "pit_basis": "20-day close/volume only; no announcement PIT",
        "future_data_status": factor.get("future_data_status"),
        "lookahead_blocked": bool(factor.get("lookahead_blocked")),
        "computable": bool(spec.get("computable")),
        "coverage_full": round(coverage_full, 6),
        "coverage_windows": {
            name: round(float((row or {}).get("factor_non_null_ratio") or 0.0), 6)
            for name, row in coverage.items()
        },
        "coverage_min_cross_section": (coverage.get("full") or {}).get("minimum_cross_section"),
        "train_partial_nw_t": train_t,
        "validation_partial_nw_t": validation_t,
        "baseline_abs_mean_corr": (factor.get("baseline_correlation") or {}).get("abs_mean_signed"),
        "lookahead_prefix_pass": prefix_pass,
        "lookahead_static_pass": static_pass,
        "source_disposition": factor.get("disposition"),
        "source_state_alpha_status": factor.get("state_alpha_status"),
        "source_candidate_eligible": factor.get("candidate_eligible"),
        "source_ineligibility_reason": factor.get("candidate_ineligibility_reason"),
        "same_axis_peer": (factor.get("axis") or {}).get("peer_to"),
        "residual_semantics": RESIDUAL_SEMANTICS,
        "mechanism_hypothesis": MECHANISM_HYPOTHESIS,
        "candidate_lineage": copy.deepcopy(CANDIDATE_LINEAGE),
    }


def select_candidate_increment(point: Mapping[str, Any]) -> dict[str, Any]:
    copied = copy.deepcopy(dict(point))
    copied["variant"] = str(copied.get("variant") or CANDIDATE_VARIANT)
    copied["parameter"] = copied["variant"]
    if copied["variant"] != CANDIDATE_VARIANT:
        raise ValueError("R676 selection only accepts the fixed residual candidate")
    reasons: list[str] = []
    mean = _number(copied.get("mean_incremental_excess_annual"))
    compounded = _number(copied.get("compounded_incremental_return"))
    if mean is None or mean <= 0.0:
        reasons.append("mean_incremental_excess_not_positive")
    if compounded is None or compounded <= 0.0:
        reasons.append("compounded_incremental_return_not_positive")
    risk_unknowns = [
        field
        for field in (
            "mean_incremental_sharpe",
            "min_incremental_sharpe",
            "worst_fold_max_drawdown",
        )
        if _number(copied.get(field)) is None
    ]
    eligible = not reasons
    copied["selection_eligible"] = eligible
    copied["exclusion_reasons"] = reasons
    copied["risk_unknowns"] = risk_unknowns
    copied["selected"] = eligible
    return {
        "points": [copied],
        "selected_variant": CANDIDATE_VARIANT if eligible else None,
        "selected_point": copied if eligible else None,
        "selection_eligible": eligible,
        "no_winner_reason": (
            None
            if eligible
            else "vol_price_corr_20d_residual_failed_positive_train_increment_eligibility"
        ),
        "selection_policy": selection_protocol()["version"],
        "selection_protocol_sha256": canonical_sha256(selection_protocol()),
        "risk_unknowns": risk_unknowns,
        "risk_metrics_role": "disclosure_only_no_veto",
        "selection_uses_validation": False,
        "selection_uses_recent": False,
        "candidate_lineage": copy.deepcopy(CANDIDATE_LINEAGE),
    }


def standard_validation_declaration() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "suite_version": "v1",
        "gbm": {
            "required": False,
            "status": "not_applicable",
            "reason": "R676 is a fixed historical diagnostic_simulation, not project_formal or synthetic_market_stress.",
        },
        "parameter_mc": {
            "required": False,
            "status": "fixed_frozen",
            "reason": "Exactly one fixed residual mechanism candidate plus the R673 equal control replay; no parameter search.",
        },
    }


def scientific_design() -> dict[str, Any]:
    return {
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": (
            "Does one predeclared vol_price_corr_20d direction=low "
            "rank-core-residual weight=0.05 mechanism hypothesis improve "
            "cost-adjusted train return versus the R673 equal p10/c3 control?"
        ),
        "hypothesis": MECHANISM_HYPOTHESIS,
        "candidate_lineage": copy.deepcopy(CANDIDATE_LINEAGE),
        "control_variant": CONTROL_VARIANT,
        "candidate_variant": CANDIDATE_VARIANT,
        "fixed_universe": {
            "count": 283,
            "selected_symbols_sha256": runtime_base.FIXED_SYMBOLS_SHA256,
            "historical_pit_claim": False,
        },
        "score_field": SCORE_FIELD,
        "baseline_score_field": BASELINE_SCORE_FIELD,
        "candidate": candidate_spec(),
        "candidate_policy": candidate_policy(),
        "residual_semantics": RESIDUAL_SEMANTICS,
        "execution": runtime_base.FROZEN_EXECUTION,
        "run_budget": run_plan()["counts"],
        "selection": selection_protocol(),
        "validation_policy": {
            "selected_absolute_excess": ">0",
            "selected_minus_control": ">0",
            "selection_uses_validation": False,
            "selection_uses_recent": False,
        },
        "standard_validation": standard_validation_declaration(),
        "data_policy": {
            "cutoff": str(runtime_base.base.CUTOFF),
            "local_only": True,
            "network": False,
            "schedule": False,
            "fixed_symbols": 283,
            "hs300": False,
            "active_version": None,
        },
    }


def known_limits() -> list[str]:
    return [
        (
            "R661A classifies vol_price_corr_20d as state_candidate with "
            "state_alpha_status=not_validated (train-positive, validation-negative "
            "posthoc only). R676 is a new predeclared mechanism hypothesis; it "
            "does not inherit, validate, or promote that state label."
        ),
        (
            "R676 uses only the fixed low rank-core-residual 0.05 candidate; no raw, "
            "high, 0.10, blend, state-gate, horizon, weight, or other grid is tested."
        ),
        (
            "The residual and raw candidate ranks are highly correlated on this sample "
            "(daily rank correlation mean about 0.977); the residual is not an "
            "independent confirmation sample and may largely inherit raw factor behavior."
        ),
        (
            "The residual is daily rank(candidate low percentile) OLS on "
            "rank(core_score) with an intercept, followed by a high percentile of "
            "the residual. It is not a raw-core-score residual."
        ),
        (
            "Selection uses only train mean incremental excess annual and compounded "
            "incremental return. Sharpe, MDD, bootstrap, and concentration are "
            "disclosure only and cannot independently veto."
        ),
        "Validation is confirmation only and recent is disclosure only; neither is used for selection.",
        (
            "R676 reuses 12 saved R673 equal control manifests as deterministic "
            "non-evidence replays and adds 12 new formal historical candidate runs."
        ),
        (
            "R676 uses the fixed current 283-symbol pool with hs300=False; "
            "historical_pit_claim=false and survivorship/selection bias remain."
        ),
        "No active version, orders, paper targets, network collection, or scheduled task.",
    ]


def _source_result_hashes(root: Path) -> list[str]:
    names = [
        "r661a_full_library_incremental_screen_result.json",
        "r673a_runtime_score_weight_recovery_result.json",
        "r657a_k6_cash_quality_result.json",
    ]
    return [verify_sidecar(root / "data/factor_research/research" / name) for name in names]


def _preregistration_payload(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    loaded = _load_candidate_prepared(root)
    records = runner.control_records(root)
    design = scientific_design()
    control_subset = [
        {
            "key": f"{row['variant']}|{row['window']}|{row['cost']}",
            "run_id": row["run_id"],
            "manifest_path": row["manifest_path"],
            "manifest_sha256": row["manifest_sha256"],
        }
        for row in records
    ]
    candidate_prepared = runner.prepare_candidate_bindings(loaded)
    payload = runtime_base._preregistration_payload(root)
    payload["research_id"] = RESEARCH_ID
    payload["research_type"] = RESEARCH_TYPE
    payload["runner"] = RUNNER
    payload["runner_sha256"] = sha256(Path(__file__).resolve())
    payload["question"] = design["question"]
    payload["hypothesis"] = design["hypothesis"]
    payload["data_source"] = (
        "project_local_fixed_283_K7_R673_equal_control_"
        "vol_price_corr_20d_rank_core_residual_no_network"
    )
    payload["created_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    payload["input_hashes"] = {
        **payload["input_hashes"],
        "r661a_result_sha256": verify_sidecar(
            root / "data/factor_research/research/r661a_full_library_incremental_screen_result.json"
        ),
        "r661a_preregistration_sha256": verify_sidecar(
            root
            / "data/factor_research/research/r661a_full_library_incremental_screen_preregistration.json"
        ),
        "r673a_result_sha256": verify_sidecar(
            root / "data/factor_research/research/r673a_runtime_score_weight_recovery_result.json"
        ),
        "r673a_preregistration_sha256": verify_sidecar(
            root
            / "data/factor_research/research/r673a_runtime_score_weight_recovery_preregistration.json"
        ),
        "r673_attempt_sha256": verify_sidecar(
            root / "data/factor_research/research/r673_runtime_score_weight_attempt.json"
        ),
        "r675_runner_sha256": sha256(root / "scripts/research_r675_vwap_bias_reverse.py"),
        "r672_scoring_helper_sha256": sha256(root / "scripts/research_r672_scoring.py"),
        "r676_control_subset_sha256": canonical_sha256(control_subset),
        "r676_score_binding_sha256": loaded["score_fingerprint"],
        "r676_score_diagnostics_sha256": canonical_sha256(loaded["score_diagnostics"]),
        "r676_candidate_factor_binding_sha256": canonical_sha256(loaded["candidate_binding"]),
        "r676_run_plan_sha256": canonical_sha256(run_plan()),
        "r676_selection_protocol_sha256": canonical_sha256(selection_protocol()),
        "r676_scientific_design_sha256": canonical_sha256(design),
        "r676_runner_sha256": sha256(Path(__file__).resolve()),
        "r676_test_sha256": sha256(TEST_PATH),
        "r676_spec_sha256": sha256(SPEC_PATH),
        "r676_plan_sha256": sha256(PLAN_PATH),
    }
    payload["parameters"] = {
        **payload["parameters"],
        "research_id": RESEARCH_ID,
        "question": design["question"],
        "hypothesis": design["hypothesis"],
        "portfolio_binding_required": True,
        "run_budget": run_plan()["counts"],
        "run_plan": run_plan(),
        "control_variant": CONTROL_VARIANT,
        "candidate_variant": CANDIDATE_VARIANT,
        "selection_protocol": selection_protocol(),
        "selection_protocol_sha256": canonical_sha256(selection_protocol()),
        "candidate_lineage": copy.deepcopy(CANDIDATE_LINEAGE),
        "mechanism_hypothesis": MECHANISM_HYPOTHESIS,
        "control_manifest_reuse": {
            "source_research_id": "R673",
            "records": control_subset,
            "subset_sha256": canonical_sha256(control_subset),
            "new_formal_run_count": 0,
        },
        "candidate_prepared_matrix_binding": {
            key: {
                "config_signature": value["config_signature"],
                "prepared_signature": value["prepared_signature"],
                "score_binding": value["score_binding"],
            }
            for key, value in candidate_prepared.items()
        },
        "candidate_score_binding": loaded["score_binding"],
        "candidate_score_fingerprint": loaded["score_fingerprint"],
        "candidate_factor_binding": loaded["candidate_binding"],
        "candidate_policy": candidate_policy(),
        "candidate_score_field": SCORE_FIELD,
        "baseline_score_field": BASELINE_SCORE_FIELD,
        "score_weight_semantics": "not_applicable_equal_position_sizing",
        "selection": selection_protocol(),
        "standard_validation": standard_validation_declaration(),
        "data_policy": design["data_policy"],
        "published_runtime_receipt": {
            **(payload["parameters"].get("published_runtime_receipt") or {}),
            "applies_to_research_id": RESEARCH_ID,
            "score_integrity_note": "R676 candidate residual score binding is separately bound; baseline source score remains exact-match checked.",
        },
        "residual_binding": {
            "semantics": RESIDUAL_SEMANTICS,
            "candidate_direction": FACTOR_DIRECTION,
            "candidate_raw_rank_field": RAW_RANK_FIELD,
            "residual_raw_field": RESIDUAL_RAW_FIELD,
            "residual_rank_field": RESIDUAL_RANK_FIELD,
            "control": "daily rank(core_score)",
            "intercept": True,
            "min_cross_section": MIN_CROSS_SECTION,
            "helper": "scripts/research_r672_scoring.py:residualize_candidate_rank",
            "helper_sha256": sha256(root / "scripts/research_r672_scoring.py"),
            "diagnostics_summary": loaded["residual_diagnostics_summary"],
            "raw_residual_daily_rank_correlation": loaded["raw_residual_daily_rank_correlation"],
        },
        "bound_research_helpers": {
            **(payload["parameters"].get("bound_research_helpers") or {}),
            "scripts/research_r675_vwap_bias_reverse.py": {
                "owner_research_id": RESEARCH_ID,
                "role": "shared thin formal/replay/binding/publication chain",
                "sha256": sha256(root / "scripts/research_r675_vwap_bias_reverse.py"),
            },
            "scripts/research_r672_scoring.py": {
                "owner_research_id": RESEARCH_ID,
                "role": "daily rank-core OLS residual scoring",
                "sha256": sha256(root / "scripts/research_r672_scoring.py"),
            },
            "scripts/research_r676_vol_price_corr_residual.py": {
                "owner_research_id": RESEARCH_ID,
                "role": "R676 thin runner",
                "sha256": sha256(Path(__file__).resolve()),
            },
            "backend/tests/test_research_r676_vol_price_corr_residual.py": {
                "owner_research_id": RESEARCH_ID,
                "role": "R676 focused contract tests",
                "sha256": sha256(TEST_PATH),
            },
        },
        "known_limits": known_limits(),
    }
    payload["gates"] = {
        **(payload.get("gates") or {}),
        "selection_protocol": selection_protocol(),
        "selection_protocol_sha256": canonical_sha256(selection_protocol()),
        "selection_scope": "train_only",
        "validation_used_for_selection": False,
        "recent_used_for_selection": False,
        "candidate_lineage": copy.deepcopy(CANDIDATE_LINEAGE),
        "formal_chain": {
            "new_runs": 12,
            "base_replays": 12,
            "entrypoint": "StrategyBacktestService.run_with_evidence",
            "guard": "require_formal_evidence",
            "manifest_sha256_required": True,
            "run_id_required": True,
            "typed_config_required": True,
            "base_replay_checks_nonempty": True,
        },
        "known_limits": known_limits(),
    }
    payload["falsification_checks"] = [
        "R676 is a new predeclared mechanism hypothesis, not inheritance or validation of R661A's posthoc state_candidate label",
        "the only candidate is vol_price_corr_20d direction=low rank-core-residual weight=0.05",
        "residual is daily rank(candidate low percentile) OLS on rank(core_score) with intercept, then high percentile",
        "no raw, high, 0.10, blend, state-gate, horizon, weight or other grid is tested",
        "train mean incremental excess and compounded incremental return are the only selection gates",
        "Sharpe, MDD, bootstrap and concentration are disclosure only and cannot veto",
        "validation is confirmation-only and recent is never selected",
        "12 candidate formal runs plus 12 exact R673 equal control manifest replays only",
        "fixed 283 symbols, hs300=False, local historical data only, no network or scheduled task",
        "no active version, orders or paper targets",
    ]
    return runner.ResearchPreregistration.model_validate(payload).model_dump(mode="json")


def freeze_preregistration(root: Path | None = None) -> Path:
    path = PREREG_PATH if root is None else Path(root) / RESEARCH_PREREGISTRATION
    raw = (
        json.dumps(_preregistration_payload(root), ensure_ascii=False, sort_keys=True, indent=2)
        + "\n"
    ).encode()
    runner._write_immutable(path, raw)
    return path


def _verify_binding(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    if root != ROOT:
        raise ValueError("R676 must run against repository root")
    frozen = runner.ResearchPreregistration.model_validate_json(PREREG_PATH.read_bytes())
    if frozen.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R676 runner changed after preregistration")
    expected = runner.ResearchPreregistration.model_validate(_preregistration_payload(root))
    for field in (
        "input_hashes",
        "parameters",
        "sample",
        "execution",
        "gates",
        "falsification_checks",
    ):
        if frozen.model_dump(mode="json")[field] != expected.model_dump(mode="json")[field]:
            raise RuntimeError(f"R676 frozen {field} changed")
    return {"preregistration": frozen, "preregistration_sha256": verify_sidecar(PREREG_PATH)}


def binding_summary(root: Path | None = None) -> dict[str, Any]:
    loaded = _load_candidate_prepared(root or ROOT)
    return {
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "status": "binding_only_no_portfolio_returns",
        "counts": run_plan()["counts"],
        "candidate": loaded["candidate_binding"],
        "candidate_coverage": loaded["candidate_coverage"],
        "score_fingerprint": loaded["score_fingerprint"],
        "prepared_matrix": loaded["prepared_matrix"],
        "score_binding": loaded["score_binding"],
        "base_score_reconstruction_max_abs_diff": loaded["score_diagnostics"][
            "base_score_reconstruction_max_abs_diff"
        ],
        "residual_semantics": RESIDUAL_SEMANTICS,
        "residual_diagnostics_summary": loaded["residual_diagnostics_summary"],
        "raw_residual_daily_rank_correlation": loaded["raw_residual_daily_rank_correlation"],
        "output_policy": output_policy(),
    }


def _residual_preflight_checks(loaded: Mapping[str, Any]) -> dict[str, bool]:
    summary = loaded.get("residual_diagnostics_summary") or {}
    counts = summary.get("status_counts")
    n_dates = summary.get("n_dates")
    valid_dates = summary.get("valid_dates")
    windows = (loaded.get("score_diagnostics") or {}).get("windows") or {}
    date_rows = (loaded.get("residual_diagnostics") or {}).get("dates")
    taxonomy = {"ok", "insufficient_cross_section"}
    counts_valid = isinstance(counts, Mapping) and all(
        isinstance(value, int) and not isinstance(value, bool) and value >= 0
        for value in counts.values()
    )
    status_total = sum(counts.values()) if counts_valid and counts is not None else None
    window_rows = list(windows.values()) if isinstance(windows, Mapping) else []
    try:
        windows_valid = bool(window_rows) and all(
            float(row["score_coverage"]) >= 0.99 and float(row["candidate_coverage"]) >= 0.99
            for row in window_rows
        )
    except (KeyError, TypeError, ValueError):
        windows_valid = False

    dates_present = isinstance(date_rows, list) and len(date_rows) == n_dates
    date_status_counts: dict[str, int] = {}
    invalid_insufficient_dates: list[Any] = []
    if dates_present:
        for row in date_rows:
            if not isinstance(row, Mapping):
                invalid_insufficient_dates.append(row)
                continue
            status = row.get("status") or "ok"
            if isinstance(status, str):
                date_status_counts[status] = date_status_counts.get(status, 0) + 1
            raw_date = row.get("date")
            try:
                parsed_date = date.fromisoformat(str(raw_date))
            except (TypeError, ValueError):
                parsed_date = None
            if status == "insufficient_cross_section":
                in_research_window = parsed_date is not None and any(
                    start <= parsed_date <= end
                    for start, end in (
                        *OUTER_WINDOWS.values(),
                        *((fold["start"], fold["end"]) for fold in FOLDS),
                    )
                )
                if parsed_date is None or in_research_window:
                    invalid_insufficient_dates.append(row)

    date_counts_match = (
        dates_present
        and counts_valid
        and all(date_status_counts.get(status, 0) == counts.get(status, 0) for status in taxonomy)
        and set(date_status_counts).issubset(taxonomy)
    )
    return {
        "residual_status_taxonomy_closed": (
            isinstance(n_dates, int)
            and counts_valid
            and set(counts).issubset(taxonomy)
            and status_total == n_dates
        ),
        "residual_status_partition_complete": (
            isinstance(valid_dates, int)
            and counts_valid
            and counts.get("ok") == valid_dates
            and status_total == n_dates
        ),
        "residual_date_status_counts_match": date_counts_match,
        "residual_insufficient_dates_outside_research": dates_present
        and not invalid_insufficient_dates,
        "residual_research_windows_valid": windows_valid,
    }


def preflight(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    binding = _verify_binding(root)
    loaded = _load_candidate_prepared(root)
    records = runner.control_records(root)
    candidate = runner.prepare_candidate_bindings(loaded)
    residual_summary = loaded["residual_diagnostics_summary"]
    checks = {
        "counts_12_12": run_plan()["counts"]
        == {
            "new": 12,
            "reuse": 12,
            "total": 24,
            "per_variant": {CONTROL_VARIANT: 12, CANDIDATE_VARIANT: 12},
        },
        "control_12_unique_exact": (
            len(records) == 12
            and len({row["run_id"] for row in records}) == 12
            and all(
                runner.control_manifest_checks(
                    row["manifest"], str(row["window"]), str(row["cost"])
                ).get("explicit_stop_loss_minus_0p12")
                for row in records
            )
        ),
        "control_no_score_weight": all(row["variant"] == CONTROL_VARIANT for row in records),
        "candidate_12_unique": len(candidate) == 12,
        "control_candidate_keys_disjoint": set(
            f"{row['variant']}|{row['window']}|{row['cost']}" for row in records
        ).isdisjoint(set(candidate)),
        "fixed_283": all(int(row["symbols"]) == 283 for row in loaded["prepared_matrix"].values()),
        "score_exact": all(
            item["exact_match"]
            for rows in loaded["source_score_checks"].values()
            for item in rows.values()
        ),
        "candidate_definition_exact": loaded["candidate_binding"]["definition_fingerprint"]
        == EXPECTED_FACTOR_DEFINITION,
        "candidate_direction_low": loaded["candidate_binding"]["direction"] == "low",
        "candidate_mode_residual": loaded["candidate_binding"]["mode"] == "rank-core-residual",
        "candidate_weight_0p05": loaded["candidate_binding"]["weight"] == 0.05,
        "candidate_coverage_full": abs(
            float(loaded["candidate_coverage"]["rank_core_residual"]) - 1.0
        )
        <= 1e-9,
        "residual_control_rank_core": residual_summary["control"] == "rank(core_score)",
        "residual_semantics_exact": residual_summary["algorithm"]
        == "daily_low_rank_on_rank_core_ols_then_high_rank",
        **_residual_preflight_checks(loaded),
        "base_score_reconstruction": float(
            loaded["score_diagnostics"]["base_score_reconstruction_max_abs_diff"]
        )
        <= 1e-9,
        "runtime_exact": loaded["current_runtime_binding"]["code_sha256"]
        == runtime_base.EXPECTED_CURRENT_RUNTIME_CODE_SHA256,
        "score_weight_implementation_exact": loaded["current_runtime_binding"][
            "score_weight_implementation"
        ]["sha256"]
        == runtime_base.EXPECTED_SCORE_WEIGHT_IMPLEMENTATION_SHA256,
        "lineage_state_candidate_not_validated": (
            loaded["candidate_binding"]["source_disposition"] == "state_candidate"
            and loaded["candidate_binding"]["source_state_alpha_status"] == "not_validated"
            and loaded["candidate_binding"]["candidate_lineage"]["inherits_posthoc_state_label"]
            is False
        ),
        "no_raw_high_010_state_gate": (
            candidate_policy()["raw_variant"] is False
            and candidate_policy()["high_direction"] is False
            and candidate_policy()["weight_grid"] is False
            and candidate_policy()["state_gate"] is False
        ),
        "no_active": output_policy()["active_version"] is None,
    }
    if not all(checks.values()):
        raise RuntimeError(
            f"R676 preflight failed: {[key for key, value in checks.items() if not value]}"
        )
    return {
        "research_id": RESEARCH_ID,
        "status": "pass",
        "preregistration_sha256": binding["preregistration_sha256"],
        "checks": checks,
        "counts": run_plan()["counts"],
        "score_fingerprint": loaded["score_fingerprint"],
        "residual_diagnostics_summary": residual_summary,
    }


def _formal_run(
    binding: Mapping[str, Any],
    row: Mapping[str, Any],
    prepared_binding: Mapping[str, Any],
) -> dict[str, Any]:
    run = runner._formal_run(binding, row, prepared_binding)
    run["label"] = f"r676_{row['variant']}_{row['window']}_{row['cost']}"
    run["source"] = "R676 candidate formal vol_price_corr_20d low rank-core-residual 0.05 run"
    return run


def standard_analysis(
    all_runs: Mapping[str, Mapping[str, Any]],
    selection: Mapping[str, Any],
    validation: Mapping[str, Any],
    artifact_directory: Path | None = None,
) -> Any:
    selected = selection.get("selected_variant")
    if selected is None:
        bootstrap = {
            "status": "not_run_as_confirmation",
            "selected_variant": None,
            "reason": "no_train_eligible_candidate",
        }
    else:
        bootstrap = {
            "status": "complete",
            "method": "moving_block_bootstrap",
            "block_size": 20,
            "bootstrap_paths": 2000,
            "not_gated": True,
            "selected_variant": selected,
            "windows": {
                f"{window}_2x": runner.bootstrap_equity_curve(
                    all_runs[f"{selected}|{window}|2x"]["curve"],
                    block_size=20,
                    bootstrap_paths=2000,
                    seed=67600 + index,
                )
                for index, window in enumerate(OUTER_WINDOWS, start=1)
            },
        }
    points = []
    for variant in VARIANTS:
        fold_runs = [all_runs[f"{variant}|{fold['id']}|2x"] for fold in FOLDS]
        mdd_values = [_number(run["stats"].get("max_drawdown")) for run in fold_runs]
        points.append(
            {
                "parameter": variant,
                "params": {
                    "variant": variant,
                    "top_rank": 20,
                    "max_positions": 10,
                    "industry_cap": 3,
                    "factor_id": FACTOR_ID if variant == CANDIDATE_VARIANT else None,
                    "mode": FACTOR_MODE if variant == CANDIDATE_VARIANT else None,
                    "candidate_weight": (CANDIDATE_WEIGHT if variant == CANDIDATE_VARIANT else 0.0),
                },
                "train": {
                    "stats": {
                        "annual_return": sum(
                            float(run["stats"]["annual_return"]) for run in fold_runs
                        )
                        / 3,
                        "max_drawdown": (
                            min(float(value) for value in mdd_values if value is not None)
                            if all(value is not None for value in mdd_values)
                            else None
                        ),
                    },
                    "metrics": {
                        "excess_hs300_annual": sum(
                            float(run["metrics"]["excess_hs300_annual"]) for run in fold_runs
                        )
                        / 3
                    },
                    "unknown_reasons": {
                        f"{fold['id']}.stats.max_drawdown": "missing_or_nonfinite"
                        for fold, value in zip(FOLDS, mdd_values, strict=True)
                        if value is None
                    },
                },
                "validation": runtime_base._cost_view(
                    all_runs[f"{variant}|validation|2x"], cost="2x"
                ),
                "recent": runtime_base._cost_view(all_runs[f"{variant}|recent|2x"], cost="2x"),
                "full": runtime_base._cost_view(all_runs[f"{variant}|full|2x"], cost="2x"),
            }
        )
    parameter_mc = {
        "status": "fixed_frozen",
        "reason": (
            "R676 tests exactly one fixed rank-core-residual mechanism candidate "
            "against the R673 equal control replay."
        ),
        "selection_policy": selection_protocol()["version"],
        "selection_protocol": selection_protocol(),
        "selection_protocol_sha256": canonical_sha256(selection_protocol()),
        "recent_used_for_selection": False,
        "candidate_lineage": copy.deepcopy(CANDIDATE_LINEAGE),
        "residual_semantics": RESIDUAL_SEMANTICS,
        "grid_size": len(VARIANTS),
        "grid": points,
        "selected": selection.get("selected_point"),
        "chart_status": ("no_selected_candidate" if selected is None else "selected_candidate"),
        "constraints": {
            "validation_confirmed": bool(validation.get("validation_confirmed")),
            "validation_confirmation_status": str(validation.get("status")),
            "not_run_as_confirmation": bool(validation.get("not_run_as_confirmation")),
            "risk_metrics_not_veto": True,
        },
        "bootstrap": bootstrap,
        "artifacts": [],
    }
    if artifact_directory is None:
        with tempfile.TemporaryDirectory(prefix="r676_parameter_plots_") as raw:
            manifest, attachments = runtime_base._build_parameter_validation_artifacts(
                parameter_mc, Path(raw)
            )
    else:
        manifest, attachments = runtime_base._build_parameter_validation_artifacts(
            parameter_mc, Path(artifact_directory)
        )
    parameter_mc["artifacts"] = manifest
    receipt = runner.build_standard_validation_receipt(
        {
            "required": False,
            "status": "not_applicable",
            "reason": "R676 is a fixed historical diagnostic_simulation.",
        },
        parameter_mc,
        artifacts=manifest,
    )
    checked = runner.check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"R676 standard validation failed: {checked['errors']}")
    return receipt, parameter_mc, attachments


def _publish_artifacts(
    *,
    data_dir: Path,
    result: Any,
    markdown: str,
    attachments: list[tuple[str, bytes]],
) -> Any:
    if not attachments:
        raise RuntimeError("R676 publication requires non-empty parameter artifacts")
    return runner.publish_research_artifacts(
        data_dir,
        preregistration_path=PREREG_PATH,
        result=result,
        markdown=markdown,
        operation="r676_vol_price_corr_residual_published",
        attachments=attachments,
    )


def _publish(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    if RESULT_PATH.exists() or MARKDOWN_PATH.exists() or ATTEMPT_PATH.exists():
        raise FileExistsError("R676 result or attempt already exists")
    binding = _verify_binding(root)
    prereg_payload = _preregistration_payload(root)
    loaded = _load_candidate_prepared(root)
    loaded = {
        **loaded,
        "hs300": shared._r644()._r554()._load_hs300_returns(loaded["service"]),
        "equal_weight": shared._r644()
        ._r554()
        ._load_equal_weight_returns(loaded["candidate_panel"]),
    }
    records = runner.control_records(root)
    candidate_prepared = runner.prepare_candidate_bindings(loaded)
    runs: dict[str, dict[str, Any]] = {}
    for record in records:
        runs[f"{CONTROL_VARIANT}|{record['window']}|{record['cost']}"] = recovery._replay_one(
            loaded, record
        )
    for row in run_plan()["new_runs"]:
        key = f"{row['variant']}|{row['window']}|{row['cost']}"
        runs[key] = _formal_run(loaded, row, candidate_prepared[key])
    if len(runs) != 24:
        raise RuntimeError("R676 evidence grid incomplete")
    point = runner.aggregate_fold_point(runs)
    selection = select_candidate_increment(point)
    validation = runner.validation_confirmation(selection, runs)
    selection["validation_confirmation"] = validation
    manifest_ids = [str(run["run_id"]) for run in runs.values()]
    manifest_hashes = [str(run["manifest_sha256"]) for run in runs.values()]
    if len(set(manifest_ids)) != 24 or len(set(manifest_hashes)) != 24:
        raise RuntimeError("R676 manifest uniqueness failed")
    performance = runner.performance_analysis(
        runs, loaded["hs300"], loaded["runtime_fixed"]["industries"]
    )
    standard_validation, parameter_mc, attachments = standard_analysis(runs, selection, validation)
    conclusion = runner.result_conclusion(validation)
    result_payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "runner": RUNNER,
        "runner_sha256": prereg_payload["runner_sha256"],
        "preregistration_sha256": binding["preregistration_sha256"],
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "conclusion": conclusion,
        "gate_results": {
            "active_version": None,
            "new_formal_run_count": 12,
            "reused_manifest_count": 12,
            "published_evidence_records": 24,
            "selected_variant": selection["selected_variant"],
            "selection_eligible": selection["selection_eligible"],
            "validation_confirmed": validation["validation_confirmed"],
            "validation_status": validation["status"],
            "not_run_as_confirmation": validation["not_run_as_confirmation"],
            "unique_run_ids": 24,
            "unique_manifest_sha256": 24,
            "candidate_lineage": copy.deepcopy(CANDIDATE_LINEAGE),
        },
        "metrics": {
            "design": prereg_payload["parameters"],
            "runtime_binding": loaded["current_runtime_binding"],
            "candidate_binding": loaded["candidate_binding"],
            "candidate_coverage": loaded["candidate_coverage"],
            "residual_semantics": RESIDUAL_SEMANTICS,
            "residual_diagnostics_summary": loaded["residual_diagnostics_summary"],
            "raw_residual_daily_rank_correlation": loaded["raw_residual_daily_rank_correlation"],
            "score_fingerprint": loaded["score_fingerprint"],
            "recovery_control": {
                "records": records,
                "subset_sha256": canonical_sha256(
                    [
                        {
                            "key": f"{row['variant']}|{row['window']}|{row['cost']}",
                            "run_id": row["run_id"],
                            "manifest_path": row["manifest_path"],
                            "manifest_sha256": row["manifest_sha256"],
                        }
                        for row in records
                    ]
                ),
            },
            "selection": selection,
            "validation_confirmation": validation,
            "risk_return": performance,
            "standard_validation": standard_validation,
            "parameter_mc": parameter_mc,
            "run_budget": run_plan()["counts"],
            "runs": [runner._public_run(runs[key]) for key in sorted(runs)],
        },
        "source_result_hashes": _source_result_hashes(root),
        "formal_evidence": None,
        "known_limits": known_limits(),
        "negative_knowledge": [
            "R661A's posthoc state_candidate label remains not_validated and is not inherited.",
            "No winner stops this fixed residual mechanism test; no raw/high/0.10/blend/state suffix follows.",
        ],
        "output_policy": output_policy(),
    }
    result = runner.ResearchResultEnvelope.model_validate(result_payload)
    markdown = (
        "\n".join(
            [
                "# R676 K7 vol_price_corr_20d low rank-core-residual 0.05 机制检验",
                "",
                f"- 结论：`{conclusion}`；不是生产 alpha，不启用版本。",
                f"- winner：`{selection['selected_variant']}`；validation：`{validation['status']}`。",
                "- 12 条候选新正式 run，12 条 R673 equal control manifest 非证据 replay。",
                "- R661A 的 `state_candidate / not_validated` 仅作血缘披露；本轮是新的预先声明机制假设，不继承或验证该 posthoc state 标签。",
                "- residual 固定为每日 `rank(candidate low percentile)` 对 `rank(core_score)` 带截距 OLS，再取残差 high percentile。",
                "- 不测试 raw、high、0.10、blend、state gate 或其他网格。",
                "## 限制",
                *[f"- {item}" for item in known_limits()],
            ]
        )
        + "\n"
    )
    published = _publish_artifacts(
        data_dir=root / "data",
        result=result,
        markdown=markdown,
        attachments=attachments,
    )
    return {
        **result.model_dump(mode="json"),
        "published": {
            "result_path": str(published.result_path.relative_to(root)),
            "result_sha256": published.result_sha256,
            "markdown_path": str(published.markdown_path.relative_to(root)),
            "markdown_sha256": published.markdown_sha256,
            "ledger_record_id": published.ledger_record_id,
        },
    }


def _activate() -> None:
    runner.RESEARCH_TYPE = RESEARCH_TYPE
    runner.RESEARCH_ID = RESEARCH_ID
    runner.RUNNER = RUNNER
    runner.RESEARCH_PREREGISTRATION = RESEARCH_PREREGISTRATION
    runner.PREREG_PATH = PREREG_PATH
    runner.RESULT_PATH = RESULT_PATH
    runner.MARKDOWN_PATH = MARKDOWN_PATH
    runner.ATTEMPT_PATH = ATTEMPT_PATH
    runner.TEST_PATH = TEST_PATH
    runner.FACTOR_ID = FACTOR_ID
    runner.FACTOR_DIRECTION = FACTOR_DIRECTION
    runner.FACTOR_MODE = FACTOR_MODE
    runner.CANDIDATE_WEIGHT = CANDIDATE_WEIGHT
    runner.CANDIDATE_VARIANT = CANDIDATE_VARIANT
    runner.CONTROL_VARIANT = CONTROL_VARIANT
    runner.VARIANTS = VARIANTS
    runner.SCORE_FIELD = SCORE_FIELD
    runner.BASELINE_SCORE_FIELD = BASELINE_SCORE_FIELD
    runner.RAW_RANK_FIELD = RESIDUAL_RANK_FIELD
    runner.BASE_NUMERATOR_FIELD = BASE_NUMERATOR_FIELD
    runner.BASE_DENOMINATOR_FIELD = BASE_DENOMINATOR_FIELD
    runner.BASE_SCORE_CHECK_FIELD = BASE_SCORE_CHECK_FIELD
    runner.EXPECTED_FACTOR_DEFINITION = EXPECTED_FACTOR_DEFINITION
    runner.EXPECTED_FACTOR_COVERAGE = EXPECTED_FACTOR_COVERAGE
    runner.EXPECTED_TRAIN_PARTIAL_NW_T = EXPECTED_TRAIN_PARTIAL_NW_T
    runner.run_plan = run_plan
    runner.candidate_policy = candidate_policy
    runner.candidate_spec = candidate_spec
    runner.control_spec = control_spec
    runner.selection_protocol = selection_protocol
    runner.select_vwap_bias_increment = select_candidate_increment
    runner.candidate_factor_binding = candidate_factor_binding
    runner._materialize_candidate_scores = _materialize_candidate_scores
    runner._load_candidate_prepared = _load_candidate_prepared
    runner.scientific_design = scientific_design
    runner.known_limits = known_limits
    runner._preregistration_payload = _preregistration_payload
    runner.binding_summary = binding_summary
    runner.preflight = preflight
    runner._formal_run = _formal_run
    runner.standard_analysis = standard_analysis
    runner._publish_artifacts = _publish_artifacts
    runner._publish = _publish


_activate()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--design-check", action="store_true")
    parser.add_argument("--binding-check", action="store_true")
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--run", action="store_true")
    args = parser.parse_args(argv)
    if args.design_check:
        factor = runner._read_r661a_factor_row(ROOT)
        print(
            json.dumps(
                {
                    "research_id": RESEARCH_ID,
                    "research_type": RESEARCH_TYPE,
                    "status": "design_only_no_portfolio_returns",
                    "counts": run_plan()["counts"],
                    "candidate": candidate_spec(),
                    "candidate_lineage": CANDIDATE_LINEAGE,
                    "residual_semantics": RESIDUAL_SEMANTICS,
                    "factor": {
                        "factor_id": FACTOR_ID,
                        "definition_fingerprint": factor.get("definition_fingerprint"),
                        "coverage_full": factor.get("coverage_ratio_full"),
                        "train_partial_nw_t": (factor.get("orientation") or {}).get(
                            "original_train_partial_nw_t"
                        ),
                        "disposition": factor.get("disposition"),
                        "state_alpha_status": factor.get("state_alpha_status"),
                        "direction": FACTOR_DIRECTION,
                        "mode": FACTOR_MODE,
                        "weight": CANDIDATE_WEIGHT,
                    },
                    "output_policy": output_policy(),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    elif args.binding_check:
        print(
            json.dumps(
                binding_summary(ROOT),
                ensure_ascii=False,
                indent=2,
                default=str,
            )
        )
    elif args.freeze_preregistration:
        print(freeze_preregistration())
    elif args.preflight:
        print(json.dumps(preflight(), ensure_ascii=False, indent=2, default=str))
    elif args.run:
        try:
            print(json.dumps(_publish(), ensure_ascii=False, indent=2))
        except BaseException as exc:
            if not RESULT_PATH.exists() and not ATTEMPT_PATH.exists():
                attempt = {
                    "research_id": RESEARCH_ID,
                    "status": "attempt_1_failed_before_result_publication",
                    "error": f"{type(exc).__name__}: {exc}",
                    "preregistration_sha256": (
                        verify_sidecar(PREREG_PATH) if PREREG_PATH.exists() else None
                    ),
                    "runner_sha256": sha256(Path(__file__).resolve()),
                    "impact": {"result_published": False},
                    "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
                }
                runner._write_immutable(
                    ATTEMPT_PATH,
                    (
                        json.dumps(attempt, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
                    ).encode(),
                )
            raise
    else:
        parser.error(
            "choose --design-check, --binding-check, --freeze-preregistration, --preflight or --run"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
