#!/usr/bin/env python3
"""R675: fixed K7 equal p10/c3 + vwap_bias low raw 0.05 historical diagnostic."""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import sys
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import research_r664_factor_reuse as shared  # noqa: E402
import research_r673_runtime_score_weight as base  # noqa: E402
import research_r673a_runtime_score_weight_recovery as recovery  # noqa: E402

from app.factor_research.evidence_guard import require_formal_evidence  # noqa: E402
from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
)
from app.factor_research.standard_parameter_mc import bootstrap_equity_curve  # noqa: E402
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)

RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_ID = "R675"
RUNNER = "scripts/research_r675_vwap_bias_reverse.py"
RESEARCH_PREREGISTRATION = "data/factor_research/research/r675_vwap_bias_reverse_preregistration.json"
PREREG_PATH = ROOT / RESEARCH_PREREGISTRATION
RESULT_PATH = ROOT / "data/factor_research/research/r675_vwap_bias_reverse_result.json"
MARKDOWN_PATH = RESULT_PATH.with_suffix(".md")
ATTEMPT_PATH = RESULT_PATH.with_name("r675_vwap_bias_reverse_attempt.json")
SPEC_PATH = ROOT / "docs/superpowers/specs/2026-12-12-r675-vwap-bias-reverse.md"
PLAN_PATH = ROOT / "docs/superpowers/plans/2026-12-12-r675-vwap-bias-reverse.md"
TEST_PATH = ROOT / "backend/tests/test_research_r675_vwap_bias_reverse.py"
FACTOR_ID = "vwap_bias"
FACTOR_DIRECTION = "low"
FACTOR_MODE = "raw"
CANDIDATE_WEIGHT = 0.05
MIN_CROSS_SECTION = 30
CANDIDATE_VARIANT = "k7_equal_vwap_bias_low_raw_w0p05_v044"
CONTROL_VARIANT = base.CONTROL_VARIANT
VARIANTS = (CONTROL_VARIANT, CANDIDATE_VARIANT)
SCORE_FIELD = "r675_vwap_bias_low_raw_w0p05_score"
BASELINE_SCORE_FIELD = base.SCORE_FIELD
RAW_RANK_FIELD = "_r675_vwap_bias_low_raw_rank"
BASE_NUMERATOR_FIELD = "_r675_base_numerator"
BASE_DENOMINATOR_FIELD = "_r675_base_denominator"
BASE_SCORE_CHECK_FIELD = "_r675_base_score_check"
FOLDS = base.FOLDS
OUTER_WINDOWS = base.OUTER_WINDOWS
ALL_WINDOWS = base.ALL_WINDOWS
_OUTER_COSTS = base._OUTER_COSTS
_COST_PROFILES = base._COST_PROFILES
_RUN_ID_RE = base._RUN_ID_RE
_SHA_RE = base._SHA_RE
EXPECTED_FACTOR_DEFINITION = "sha256:996e83aac2afa5f0025eedb21ea951dcb7fa493129cef3711581175f0a6719dc"
EXPECTED_FACTOR_COVERAGE = 1.0
EXPECTED_TRAIN_PARTIAL_NW_T = 2.277486


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def canonical_sha256(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def verify_sidecar(path: Path) -> str:
    return base.verify_sidecar(path)


def output_policy() -> dict[str, Any]:
    return base.output_policy()


def candidate_spec() -> dict[str, Any]:
    return {
        "variant": CANDIDATE_VARIANT,
        "position_sizing": "equal",
        "score_field": SCORE_FIELD,
        "factor_id": FACTOR_ID,
        "factor_direction": FACTOR_DIRECTION,
        "factor_mode": FACTOR_MODE,
        "candidate_weight": CANDIDATE_WEIGHT,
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
    }


def control_spec() -> dict[str, Any]:
    return {
        "variant": CONTROL_VARIANT,
        "position_sizing": "equal",
        "score_field": BASELINE_SCORE_FIELD,
        "top_rank": 20,
        "max_positions": 10,
        "industry_cap": 3,
        "max_hold_days": 60,
        "stop_loss": -0.12,
        "trailing_stop": None,
        "matching": "open_t+1",
        "max_exposure_pct": 1.0,
        "leverage": "none",
        "role": "R673 equal control manifest replay",
    }


def run_plan() -> dict[str, Any]:
    new_runs: list[dict[str, Any]] = []
    reuse_runs: list[dict[str, Any]] = []
    for row in base.run_plan()["new_runs"]:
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
    expected = {"new": 12, "reuse": 12, "total": 24, "per_variant": {CONTROL_VARIANT: 12, CANDIDATE_VARIANT: 12}}
    if counts != expected:
        raise RuntimeError(f"R675 run budget changed: {counts}")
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
        "version": "r675_vwap_bias_reverse_return_first_v1",
        "selection_scope": "train_f1_f2_f3_2x_candidate_minus_R673_equal_control",
        "eligibility": {
            "mean_incremental_excess_annual": ">0",
            "compounded_incremental_return": ">0",
            "missing": "ineligible_not_zero",
        },
        "risk_missing_policy": "disclosed_unknown_no_veto",
        "risk_dimensions": ["mean_incremental_sharpe", "min_incremental_sharpe", "worst_fold_max_drawdown"],
        "validation_policy": "selected_absolute_excess_and_candidate_minus_control_positive",
        "validation_used_for_selection": False,
        "recent_used_for_selection": False,
        "only_frozen_difference": "candidate adds vwap_bias direction=low raw weight=0.05",
    }


def _number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def directional_rank(values: Sequence[Any], direction: str, min_cross_section: int = MIN_CROSS_SECTION) -> list[float | None]:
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


def candidate_rank_frame(frame: pl.DataFrame) -> pl.DataFrame:
    if not {"date", "symbol", FACTOR_ID}.issubset(frame.columns):
        raise ValueError("candidate frame requires date, symbol and vwap_bias")
    value = pl.col(FACTOR_ID).cast(pl.Float64)
    finite = pl.when(value.is_not_null() & value.is_finite()).then(value).otherwise(None)
    ranked = frame.with_columns(finite.alias("_r675_finite_vwap_bias"))
    return ranked.with_columns(
        shared._r652a()._directional_percentile_expr("_r675_finite_vwap_bias", FACTOR_DIRECTION)
        .cast(pl.Float64)
        .alias(RAW_RANK_FIELD)
    ).drop("_r675_finite_vwap_bias")


def _read_r661a_factor_row(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    path = root / "data/factor_research/research/r661a_full_library_incremental_screen_result.json"
    verify_sidecar(path)
    result = json.loads(path.read_text(encoding="utf-8"))
    factor = result.get("metrics", {}).get("factors", {}).get(FACTOR_ID)
    if not isinstance(factor, dict):
        raise RuntimeError("R675 R661A vwap_bias row is missing")
    return factor


def candidate_factor_binding(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    factor = _read_r661a_factor_row(root)
    specs = shared._r661a().factor_specs()
    spec = specs.get(FACTOR_ID)
    if spec is None:
        raise RuntimeError("R675 vwap_bias is missing from the frozen factor library")
    if factor.get("definition_fingerprint") != EXPECTED_FACTOR_DEFINITION or spec.get("definition_fingerprint") != EXPECTED_FACTOR_DEFINITION:
        raise RuntimeError("R675 vwap_bias definition fingerprint changed")
    if not spec.get("computable") or spec.get("future_data_status") != "clear" or spec.get("lookahead_blocked"):
        raise RuntimeError("R675 vwap_bias is not computable/future-data clear")
    coverage = factor.get("coverage") or {}
    full = coverage.get("full") or {}
    coverage_full = float(factor.get("coverage_ratio_full") or 0.0)
    if not math.isfinite(coverage_full) or abs(coverage_full - EXPECTED_FACTOR_COVERAGE) > 1e-9:
        raise RuntimeError("R675 vwap_bias full coverage changed")
    orientation = factor.get("orientation") or {}
    train_t = _number(orientation.get("original_train_partial_nw_t"))
    if train_t is None or abs(train_t - EXPECTED_TRAIN_PARTIAL_NW_T) > 1e-6:
        raise RuntimeError("R675 vwap_bias train partial NW t changed")
    if int(orientation.get("selected_sign") or 0) != -1:
        raise RuntimeError("R675 vwap_bias selected sign is not the frozen low direction")
    audit = (json.loads((root / "data/factor_research/research/r661a_full_library_incremental_screen_result.json").read_text(encoding="utf-8"))
             .get("metrics", {}).get("lookahead_audit", {}))
    prefix_checks = ((audit.get("prefix_invariance") or {}).get("checks") or [])
    prefix_pass = [((row.get("factors") or {}).get(FACTOR_ID) or {}).get("pass") for row in prefix_checks]
    static_pass = (((audit.get("static_definition_audit") or {}).get("factors") or {}).get(FACTOR_ID) or {}).get("pass")
    if not prefix_pass or not all(value is True for value in prefix_pass) or static_pass is not True:
        raise RuntimeError("R675 vwap_bias lookahead audit did not pass")
    return {
        "factor_id": FACTOR_ID,
        "direction": FACTOR_DIRECTION,
        "mode": FACTOR_MODE,
        "weight": CANDIDATE_WEIGHT,
        "score_field": SCORE_FIELD,
        "definition_fingerprint": EXPECTED_FACTOR_DEFINITION,
        "pit_status": factor.get("pit_status"),
        "pit_basis": "price-only same-day close/amount/volume; no announce PIT",
        "future_data_status": factor.get("future_data_status"),
        "lookahead_blocked": bool(factor.get("lookahead_blocked")),
        "computable": bool(spec.get("computable")),
        "coverage_full": round(coverage_full, 6),
        "coverage_windows": {name: round(float((row or {}).get("factor_non_null_ratio") or 0.0), 6) for name, row in coverage.items()},
        "coverage_min_cross_section": full.get("minimum_cross_section"),
        "train_partial_nw_t": train_t,
        "baseline_abs_mean_corr": (factor.get("baseline_correlation") or {}).get("abs_mean_signed"),
        "lookahead_prefix_pass": prefix_pass,
        "lookahead_static_pass": static_pass,
        "disposition": factor.get("disposition"),
        "same_axis_peer": (factor.get("axis") or {}).get("peer_to"),
    }


def _materialize_candidate_scores(panel: pl.DataFrame) -> tuple[pl.DataFrame, dict[str, Any]]:
    required = {
        "date", "symbol", "core_score", FACTOR_ID,
        "_core_numerator", "_core_denominator",
        "_r657_rank_ep_raw", "_r657_rank_cash_quality_residual",
        BASELINE_SCORE_FIELD,
    }
    missing = sorted(required - set(panel.columns))
    if missing:
        raise RuntimeError(f"R675 base panel missing fields: {missing}")
    scored = candidate_rank_frame(panel)
    numerator, denominator = shared._base_terms_expr()
    scored = scored.with_columns(
        numerator.alias(BASE_NUMERATOR_FIELD),
        denominator.alias(BASE_DENOMINATOR_FIELD),
    )
    base_check = shared._composite_score_expr(numerator=pl.col(BASE_NUMERATOR_FIELD), denominator=pl.col(BASE_DENOMINATOR_FIELD))
    scored = scored.with_columns(base_check.alias(BASE_SCORE_CHECK_FIELD))
    difference = scored.select((pl.col(BASE_SCORE_CHECK_FIELD) - pl.col(BASELINE_SCORE_FIELD)).abs().max()).item()
    if difference is None or not math.isfinite(float(difference)) or float(difference) > 1e-9:
        raise RuntimeError(f"R675 base score reconstruction mismatch: {difference}")
    candidate = shared._composite_score_expr(
        numerator=pl.col(BASE_NUMERATOR_FIELD),
        denominator=pl.col(BASE_DENOMINATOR_FIELD),
        candidate_rank=pl.col(RAW_RANK_FIELD),
        candidate_weight=CANDIDATE_WEIGHT,
    )
    scored = scored.with_columns(candidate.alias(SCORE_FIELD)).sort(["date", "symbol"])
    diagnostics = _score_diagnostics(scored)
    diagnostics["base_score_reconstruction_max_abs_diff"] = float(difference)
    return scored, diagnostics


def _window_rows(panel: pl.DataFrame, start: date, end: date) -> pl.DataFrame:
    return panel.filter((pl.col("date") >= start) & (pl.col("date") <= end))


def _score_diagnostics(panel: pl.DataFrame) -> dict[str, Any]:
    windows = {**OUTER_WINDOWS, **{fold["id"]: (fold["start"], fold["end"]) for fold in FOLDS}}
    per_window: dict[str, Any] = {}
    for window, (start, end) in windows.items():
        frame = _window_rows(panel, start, end)
        if frame.height == 0:
            raise RuntimeError(f"R675 score diagnostics empty window: {window}")
        score = frame[SCORE_FIELD].to_numpy()
        rank = frame[RAW_RANK_FIELD].to_numpy()
        per_window[window] = {
            "rows": int(frame.height),
            "score_coverage": round(float(np.isfinite(score).sum()) / frame.height, 6),
            "candidate_coverage": round(float(np.isfinite(rank).sum()) / frame.height, 6),
            "valid_dates": int(frame.select(pl.col("date").n_unique()).item()),
        }
    full = _window_rows(panel, min(win[0] for win in windows.values()), max(win[1] for win in windows.values()))
    return {
        "windows": per_window,
        "candidate_coverage_full": round(float(panel[RAW_RANK_FIELD].is_not_null().sum()) / panel.height, 6) if panel.height else None,
        "full_window": per_window["full"],
        "full_rows": int(full.height),
    }


def _r630() -> Any:
    return shared._r644()._r630()


def _extend_prepared(loaded: Mapping[str, Any], panel: pl.DataFrame) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    p5 = loaded["p5"]
    r630 = _r630()
    prepared_by_window: dict[str, Any] = {}
    prepared_matrix: dict[str, Any] = {}
    score_binding: dict[str, Any] = {}
    fields = (BASELINE_SCORE_FIELD, SCORE_FIELD)
    for window in ALL_WINDOWS:
        base_prepared = loaded["prepared_by_window"][window]
        prepared = p5._extend_prepared_with_panel(base_prepared, panel, [SCORE_FIELD])
        preview = r630._prepared_preview(prepared)
        base_preview = r630._prepared_preview(base_prepared)
        for key in ("symbols", "dates", "rows", "close_sha256", "symbols_sha256", "dates_sha256"):
            if preview.get(key) != base_preview.get(key):
                raise RuntimeError(f"R675 prepared {window} changed {key}")
        if preview.get("symbols") != 283:
            raise RuntimeError(f"R675 prepared {window} is not fixed 283 symbols")
        for field in fields:
            if field not in prepared.market_data.fields:
                raise RuntimeError(f"R675 prepared {window} missing {field}")
        if r630.array_digest(prepared.market_data.fields[BASELINE_SCORE_FIELD]) != r630.array_digest(base_prepared.market_data.fields[BASELINE_SCORE_FIELD]):
            raise RuntimeError(f"R675 prepared {window} baseline score changed")
        prepared_by_window[window] = prepared
        prepared_matrix[window] = preview
        score_binding[window] = {field: r630.array_digest(prepared.market_data.fields[field]) for field in fields}
    return prepared_by_window, prepared_matrix, score_binding


def _load_candidate_prepared(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    loaded = base._load_prepared(root)
    binding = candidate_factor_binding(root)
    factor_panel, evidence = shared._r661a()._build_r661_factor_panel(root, cutoff=shared.CUTOFF)
    if FACTOR_ID not in factor_panel.columns:
        raise RuntimeError("R675 local historical panel lacks vwap_bias")
    panel = loaded["panel"].join(
        factor_panel.select(["date", "symbol", FACTOR_ID]),
        on=["date", "symbol"], how="left", validate="1:1",
    )
    if panel.height != loaded["panel"].height:
        raise RuntimeError("R675 vwap_bias join changed panel row count")
    scored, diagnostics = _materialize_candidate_scores(panel)
    prepared_by_window, prepared_matrix, score_binding = _extend_prepared(loaded, scored)
    coverage = float(diagnostics["candidate_coverage_full"])
    if not (0.99 <= coverage <= 1.0) or abs(coverage - binding["coverage_full"]) > 1e-3:
        raise RuntimeError(f"R675 vwap_bias runtime coverage changed: {coverage}")
    if any(float(row["score_coverage"]) < 0.99 for row in diagnostics["windows"].values()):
        raise RuntimeError("R675 candidate score coverage too low")
    return {
        **loaded,
        "root": root,
        "candidate_binding": binding,
        "factor_panel_evidence": evidence,
        "panel": scored,
        "score_diagnostics": diagnostics,
        "candidate_coverage": {"raw": coverage, "coverage_full": binding["coverage_full"]},
        "prepared_by_window": prepared_by_window,
        "prepared_matrix": prepared_matrix,
        "score_binding": score_binding,
        "score_fingerprint": canonical_sha256(score_binding),
    }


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
        "base_score_reconstruction_max_abs_diff": loaded["score_diagnostics"]["base_score_reconstruction_max_abs_diff"],
        "output_policy": output_policy(),
    }


def _window_bounds(record: Mapping[str, Any]) -> tuple[date, date]:
    window = str(record["window"])
    fold = next((row for row in FOLDS if row["id"] == window), None)
    if fold is not None:
        return fold["start"], fold["end"]
    return OUTER_WINDOWS[window]


def _config_for(loaded: Mapping[str, Any], variant: str, window: str, cost: str) -> Any:
    if variant == CONTROL_VARIANT:
        return base._config_for(dict(loaded), CONTROL_VARIANT, window, cost)
    if variant != CANDIDATE_VARIANT:
        raise ValueError(f"R675 unknown variant: {variant}")
    fold = next((row for row in FOLDS if row["id"] == window), None)
    start, end = (fold["start"], fold["end"]) if fold is not None else OUTER_WINDOWS[window]
    config = base.r533.build_formal_config(
        loaded["p5"], loaded["prepared_by_window"][window],
        start=start, end=end, max_positions=10, max_hold_days=60,
        cost_label=cost, score_field=SCORE_FIELD,
    )
    config.overrides = {**(config.overrides or {}), "stop_loss": -0.12, "trailing_stop": None}
    config.params = {
        **(config.params or {}),
        "industry_by_symbol": loaded["runtime_fixed"]["industries"],
        "max_industry_positions": 3,
        "top_rank": 20,
        "scoring": {SCORE_FIELD: 1.0},
        "directions": {SCORE_FIELD: "high"},
    }
    config.position_sizing = "equal"
    config.position_policy = None
    config.position_policy_params = None
    config.max_exposure_pct = 1.0
    config.hs300 = False
    prepared = loaded["prepared_by_window"][window]
    if prepared.signature != loaded["service"]._matrix_prepare_signature(config):
        raise RuntimeError(f"R675:{variant}:{window}:{cost}: prepared signature mismatch")
    return config


def prepare_candidate_bindings(loaded: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    output: dict[str, dict[str, Any]] = {}
    for row in run_plan()["new_runs"]:
        key = f"{row['variant']}|{row['window']}|{row['cost']}"
        config = _config_for(loaded, CANDIDATE_VARIANT, str(row["window"]), str(row["cost"]))
        prepared = loaded["prepared_by_window"][str(row["window"])]
        checks = _config_checks(config, prepared, str(row["window"]), str(row["cost"]), loaded["service"])
        if not all(checks.values()):
            raise RuntimeError(f"R675 candidate config failed: {key}: {checks}")
        output[key] = {
            "config": config,
            "prepared": prepared,
            "config_signature": loaded["service"]._matrix_prepare_signature(config),
            "prepared_signature": prepared.signature,
            "score_binding": loaded["score_binding"][str(row["window"])],
        }
    if len(output) != 12:
        raise RuntimeError("R675 candidate prepared grid is incomplete")
    return output


def _config_checks(config: Any, prepared: Any, window: str, cost: str, service: Any) -> dict[str, bool]:
    fold = next((row for row in FOLDS if row["id"] == window), None)
    start, end = (fold["start"], fold["end"]) if fold is not None else OUTER_WINDOWS[window]
    params = config.params or {}
    overrides = config.overrides or {}
    return {
        "window_start": config.start == start,
        "window_end": config.end == end,
        "position_sizing": config.position_sizing == "equal",
        "score_field": params.get("scoring") == {SCORE_FIELD: 1.0},
        "score_direction_high": (params.get("directions") or {}).get(SCORE_FIELD) == "high",
        "top_rank": params.get("top_rank") == 20,
        "max_positions": config.max_positions == 10,
        "industry_cap": params.get("max_industry_positions") == 3,
        "max_hold_days": overrides.get("max_hold_days") == 60,
        "stop_loss_minus_0p12": base.base._float_matches(overrides.get("stop_loss"), -0.12),
        "trailing_stop_none": "trailing_stop" in overrides and overrides.get("trailing_stop") is None,
        "matching_open_t1": config.matching == "open_t+1",
        "entry_fill_open_t1": config.entry_fill == "open_t+1",
        "exit_fill_open_t1": config.exit_fill == "open_t+1",
        "max_exposure": base.base._float_matches(config.max_exposure_pct, 1.0),
        "hs300_false": config.hs300 is False,
        "no_policy": config.position_policy is None and config.position_policy_params is None,
        "prepared_signature": prepared.signature == service._matrix_prepare_signature(config),
        **{field: base.base._float_matches(config.__dict__.get(field), expected) for field, expected in _COST_PROFILES[cost].items()},
    }


def _manifest_checks(manifest: Mapping[str, Any], window: str, cost: str) -> dict[str, bool]:
    config = manifest.get("config") or {}
    params = config.get("params") or {}
    overrides = config.get("overrides") or {}
    fold = next((row for row in FOLDS if row["id"] == window), None)
    start, end = (fold["start"], fold["end"]) if fold is not None else OUTER_WINDOWS[window]
    return {
        "window_start": config.get("start") == str(start),
        "window_end": config.get("end") == str(end),
        "position_sizing": config.get("position_sizing") == "equal",
        "score_field": params.get("scoring") == {SCORE_FIELD: 1.0},
        "score_direction_high": (params.get("directions") or {}).get(SCORE_FIELD) == "high",
        "top_rank": params.get("top_rank") == 20,
        "max_positions": config.get("max_positions") == 10,
        "industry_cap": params.get("max_industry_positions") == 3,
        "max_hold_days": overrides.get("max_hold_days") == 60,
        "stop_loss_minus_0p12": "stop_loss" in overrides and base.base._float_matches(overrides.get("stop_loss"), -0.12),
        "trailing_stop_none": "trailing_stop" in overrides and overrides.get("trailing_stop") is None,
        "matching_open_t1": config.get("matching") == config.get("entry_fill") == config.get("exit_fill") == "open_t+1",
        "max_exposure": base.base._float_matches(config.get("max_exposure_pct"), 1.0),
        "hs300_false": config.get("hs300") is False,
        "no_policy": config.get("position_policy") is None and config.get("position_policy_params") is None,
        **{field: base.base._float_matches(config.get(field), expected) for field, expected in _COST_PROFILES[cost].items()},
    }


def control_manifest_checks(manifest: Mapping[str, Any], window: str, cost: str) -> dict[str, bool]:
    spec = base.variant_specs()[0]
    checks = base._manifest_execution_checks(manifest, spec, window, cost)
    config = manifest.get("config") or {}
    overrides = config.get("overrides") or {}
    checks["explicit_stop_loss_minus_0p12"] = "stop_loss" in overrides and base.base._float_matches(overrides.get("stop_loss"), -0.12)
    checks["position_sizing_equal_control"] = config.get("position_sizing") == "equal"
    return checks


def control_records(root: Path | None = None) -> list[dict[str, Any]]:
    original = recovery.original_attempt(root or ROOT)
    records = [row for row in original["records"] if row["variant"] == CONTROL_VARIANT]
    if len(records) != 12:
        raise RuntimeError(f"R675 control record count changed: {len(records)}")
    if len({row["run_id"] for row in records}) != 12 or len({row["manifest_sha256"] for row in records}) != 12:
        raise RuntimeError("R675 control records are not unique")
    for row in records:
        checks = control_manifest_checks(row["manifest"], str(row["window"]), str(row["cost"]))
        if not all(checks.values()):
            raise RuntimeError(f"R675 control manifest failed: {row['key']}: {checks}")
    return records


def _formal_run(binding: Mapping[str, Any], row: Mapping[str, Any], prepared_binding: Mapping[str, Any]) -> dict[str, Any]:
    label = f"r675_{row['variant']}_{row['window']}_{row['cost']}"
    config = prepared_binding["config"]
    prepared = prepared_binding["prepared"]
    checks = _config_checks(config, prepared, str(row["window"]), str(row["cost"]), binding["service"])
    if not all(checks.values()):
        raise RuntimeError(f"R675:{label}: typed config failed: {checks}")
    result = binding["service"].run_with_evidence(config, prepared=prepared)
    if result.error:
        raise RuntimeError(f"R675:{label}: {result.error}")
    base._require_formal_stats(getattr(result, "stats", None) or {}, label=label)
    formal = require_formal_evidence(result, label=f"R675:{label}")["formal_status"]
    manifest_path = str(formal.get("manifest_path") or "")
    manifest_file = Path(binding["root"]) / "data" / manifest_path
    if not manifest_path.startswith("backtest_runs/") or not manifest_file.is_file():
        raise RuntimeError(f"R675:{label}: manifest missing")
    manifest_sha = sha256(manifest_file)
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    if manifest_sha != formal.get("manifest_sha256") or manifest.get("run_id") != formal.get("run_id"):
        raise RuntimeError(f"R675:{label}: manifest identity mismatch")
    if not _RUN_ID_RE.fullmatch(str(formal.get("run_id") or "")) or not _SHA_RE.fullmatch(manifest_sha):
        raise RuntimeError(f"R675:{label}: malformed manifest identity")
    if ((manifest.get("persistence") or {}).get("status") != "saved"
            or (manifest.get("lookahead") or {}).get("status") != "passed"
            or (manifest.get("execution_timing") or {}).get("status") != "passed"):
        raise RuntimeError(f"R675:{label}: formal status failed")
    manifest_runtime = manifest.get("runtime") or {}
    runtime_binding = binding["current_runtime_binding"]
    if manifest_runtime.get("code_sha256") != runtime_binding["code_sha256"] or manifest_runtime.get("code_files") != runtime_binding["files"]:
        raise RuntimeError(f"R675:{label}: runtime differs")
    for field in ("application", "python", "polars", "numpy"):
        if manifest_runtime.get(field) != runtime_binding.get(field):
            raise RuntimeError(f"R675:{label}: runtime {field} differs")
    manifest_checks = _manifest_checks(manifest, str(row["window"]), str(row["cost"]))
    if not all(manifest_checks.values()):
        raise RuntimeError(f"R675:{label}: manifest config failed: {manifest_checks}")
    stats = binding["p5"]._select_stats(result.stats)
    summary_checks = base._manifest_result_checks(manifest, stats)
    if not all(summary_checks.values()):
        raise RuntimeError(f"R675:{label}: manifest result_summary failed: {summary_checks}")
    trades = [trade if isinstance(trade, dict) else binding["service"]._trade_to_dict(trade) for trade in result.trades]
    start, end = _window_bounds(row)
    run = {
        "label": label,
        "phase": row["phase"],
        "variant": CANDIDATE_VARIANT,
        "window": row["window"],
        "cost": row["cost"],
        "start": str(start),
        "end": str(end),
        "curve": list(result.equity_curve),
        "stats": stats,
        "trades": trades,
        "trade_count": len(trades),
        "run_id": formal["run_id"],
        "manifest_path": manifest_path,
        "manifest_sha256": manifest_sha,
        "formal_evidence": formal,
        "execution_checks": {**checks, **{f"manifest_{key}": value for key, value in manifest_checks.items()}, **{f"summary_{key}": value for key, value in summary_checks.items()}},
        "score_binding": prepared_binding["score_binding"],
        "source": "R675 candidate formal vwap_bias low raw 0.05 run",
    }
    run["metrics"] = shared._r644()._r630()._run_metrics(run, binding["hs300"], binding["equal_weight"])
    return run


def aggregate_fold_point(all_runs: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    deltas: dict[str, float] = {}
    totals: dict[str, float] = {}
    sharpes: dict[str, float | None] = {}
    fold_rows: dict[str, Any] = {}
    for fold in FOLDS:
        candidate = all_runs[f"{CANDIDATE_VARIANT}|{fold['id']}|2x"]
        control = all_runs[f"{CONTROL_VARIANT}|{fold['id']}|2x"]
        delta = float(candidate["metrics"]["excess_hs300_annual"]) - float(control["metrics"]["excess_hs300_annual"])
        total_delta = float(candidate["stats"]["total_return"]) - float(control["stats"]["total_return"])
        sharpe = shared._incremental_sharpe(shared._aligned_daily_return_difference(dict(candidate), dict(control)))
        deltas[fold["id"]] = round(delta, 10)
        totals[fold["id"]] = round(total_delta, 10)
        sharpes[fold["id"]] = round(sharpe, 10) if sharpe is not None else None
        fold_rows[fold["id"]] = {"label": fold["id"].upper(), "delta_excess": deltas[fold["id"]], "delta_total_return": totals[fold["id"]], "incremental_sharpe": sharpes[fold["id"]]}
    candidate_compounded = float(np.prod([1.0 + float(all_runs[f"{CANDIDATE_VARIANT}|{fold['id']}|2x"]["stats"]["total_return"]) for fold in FOLDS]) - 1.0)
    control_compounded = float(np.prod([1.0 + float(all_runs[f"{CONTROL_VARIANT}|{fold['id']}|2x"]["stats"]["total_return"]) for fold in FOLDS]) - 1.0)
    valid = list(sharpes.values())
    return {
        "parameter": CANDIDATE_VARIANT,
        "variant": CANDIDATE_VARIANT,
        "factor_id": FACTOR_ID,
        "direction": FACTOR_DIRECTION,
        "mode": FACTOR_MODE,
        "candidate_weight": CANDIDATE_WEIGHT,
        "fold_incremental_excess_annual": deltas,
        "fold_incremental_total_return": totals,
        "fold_incremental_sharpe": sharpes,
        "mean_incremental_excess_annual": round(float(np.mean(list(deltas.values()))), 10),
        "compounded_incremental_return": round(candidate_compounded - control_compounded, 10),
        "mean_incremental_sharpe": round(float(np.mean(valid)), 10) if all(value is not None for value in valid) else None,
        "min_incremental_sharpe": round(float(min(valid)), 10) if all(value is not None for value in valid) else None,
        "worst_fold_max_drawdown": min(
            float(value) for value in (_number(all_runs[f"{CANDIDATE_VARIANT}|{fold['id']}|2x"]["stats"].get("max_drawdown")) for fold in FOLDS) if value is not None
        ) if all(_number(all_runs[f"{CANDIDATE_VARIANT}|{fold['id']}|2x"]["stats"].get("max_drawdown")) is not None for fold in FOLDS) else None,
        "trade_count": sum(int(all_runs[f"{CANDIDATE_VARIANT}|{fold['id']}|2x"]["trade_count"]) for fold in FOLDS),
        "control_trade_count": sum(int(all_runs[f"{CONTROL_VARIANT}|{fold['id']}|2x"]["trade_count"]) for fold in FOLDS),
        "fold_rows": fold_rows,
    }


def select_vwap_bias_increment(point: Mapping[str, Any]) -> dict[str, Any]:
    copied = copy.deepcopy(dict(point))
    copied["variant"] = str(copied.get("variant") or CANDIDATE_VARIANT)
    copied["parameter"] = copied["variant"]
    if copied["variant"] != CANDIDATE_VARIANT:
        raise ValueError("R675 selection only accepts the fixed vwap_bias candidate")
    reasons: list[str] = []
    mean = _number(copied.get("mean_incremental_excess_annual"))
    compounded = _number(copied.get("compounded_incremental_return"))
    if mean is None or mean <= 0.0:
        reasons.append("mean_incremental_excess_not_positive")
    if compounded is None or compounded <= 0.0:
        reasons.append("compounded_incremental_return_not_positive")
    risk_unknowns = [
        field for field in ("mean_incremental_sharpe", "min_incremental_sharpe", "worst_fold_max_drawdown")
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
        "no_winner_reason": None if eligible else "vwap_bias_failed_positive_train_increment_eligibility",
        "selection_policy": selection_protocol()["version"],
        "selection_protocol_sha256": canonical_sha256(selection_protocol()),
        "risk_unknowns": risk_unknowns,
        "min_incremental_sharpe_role": "disclosure_only_no_veto",
        "selection_uses_validation": False,
        "selection_uses_recent": False,
    }


def validation_confirmation(selection: Mapping[str, Any], all_runs: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    selected = selection.get("selected_variant")
    if selected is None:
        return {"selected_variant": None, "validation_confirmed": False, "not_run_as_confirmation": True, "status": "not_run", "reselect_performed": False}
    selected_excess = _number(all_runs[f"{selected}|validation|2x"]["metrics"]["excess_hs300_annual"])
    control_excess = _number(all_runs[f"{CONTROL_VARIANT}|validation|2x"]["metrics"]["excess_hs300_annual"])
    if selected_excess is None or control_excess is None:
        raise RuntimeError("R675 validation excess is missing or non-finite")
    difference = selected_excess - control_excess
    confirmed = selected_excess > 0.0 and difference > 0.0
    return {
        "selected_variant": selected,
        "selected_validation_excess": round(selected_excess, 10),
        "control_validation_excess": round(control_excess, 10),
        "selected_minus_control": round(difference, 10),
        "validation_confirmed": confirmed,
        "status": "confirmed_positive" if confirmed else "not_confirmed",
        "not_run_as_confirmation": False,
        "reselect_performed": False,
        "failure_reasons": [] if confirmed else ["validation_absolute_or_incremental_not_positive"],
        "recent_used_for_confirmation": False,
    }


def result_conclusion(validation: Mapping[str, Any]) -> str:
    del validation
    return "diagnostic_only"


def performance_analysis(all_runs: Mapping[str, Mapping[str, Any]], hs300: Mapping[str, float], industries: Mapping[str, str]) -> dict[str, Any]:
    profiles: dict[str, Any] = {}
    folds: dict[str, Any] = {}
    for variant in VARIANTS:
        profiles[variant] = {
            window: {cost: base.r664_risk_profile(all_runs[f"{variant}|{window}|{cost}"], hs300, industries, start, end) for cost in _OUTER_COSTS[window]}
            for window, (start, end) in OUTER_WINDOWS.items()
        }
        folds[variant] = {
            fold["id"]: {"2x": base.r664_risk_profile(all_runs[f"{variant}|{fold['id']}|2x"], hs300, industries, fold["start"], fold["end"])}
            for fold in FOLDS
        }
    relative = {
        window: {cost: shared._r651()._relative_to_baseline(profiles[CANDIDATE_VARIANT][window][cost], profiles[CONTROL_VARIANT][window][cost]) for cost in _OUTER_COSTS[window]}
        for window in OUTER_WINDOWS
    }
    return {"profiles": profiles, "fold_profiles": folds, "relative_candidate_to_control": relative, "diagnostic_only": True, "veto": False}


def standard_analysis(all_runs: Mapping[str, Mapping[str, Any]], selection: Mapping[str, Any], validation: Mapping[str, Any], artifact_directory: Path | None = None) -> Any:
    selected = selection.get("selected_variant")
    if selected is None:
        bootstrap = {"status": "not_run_as_confirmation", "selected_variant": None, "reason": "no_train_eligible_candidate"}
    else:
        bootstrap = {
            "status": "complete", "method": "moving_block_bootstrap", "block_size": 20, "bootstrap_paths": 2000, "not_gated": True, "selected_variant": selected,
            "windows": {f"{window}_2x": bootstrap_equity_curve(all_runs[f"{selected}|{window}|2x"]["curve"], block_size=20, bootstrap_paths=2000, seed=67500 + index) for index, window in enumerate(OUTER_WINDOWS, start=1)},
        }
    points = []
    for variant in VARIANTS:
        fold_runs = [all_runs[f"{variant}|{fold['id']}|2x"] for fold in FOLDS]
        mdd_values = [_number(run["stats"].get("max_drawdown")) for run in fold_runs]
        points.append({
            "parameter": variant,
            "params": {"variant": variant, "top_rank": 20, "max_positions": 10, "industry_cap": 3, "factor_id": FACTOR_ID if variant == CANDIDATE_VARIANT else None, "candidate_weight": CANDIDATE_WEIGHT if variant == CANDIDATE_VARIANT else 0.0},
            "train": {"stats": {"annual_return": sum(float(run["stats"]["annual_return"]) for run in fold_runs) / 3, "max_drawdown": min(float(value) for value in mdd_values if value is not None) if all(value is not None for value in mdd_values) else None}, "metrics": {"excess_hs300_annual": sum(float(run["metrics"]["excess_hs300_annual"]) for run in fold_runs) / 3}, "unknown_reasons": {f"{fold['id']}.stats.max_drawdown": "missing_or_nonfinite" for fold, value in zip(FOLDS, mdd_values, strict=True) if value is None}},
            "validation": base._cost_view(all_runs[f"{variant}|validation|2x"], cost="2x"),
            "recent": base._cost_view(all_runs[f"{variant}|recent|2x"], cost="2x"),
            "full": base._cost_view(all_runs[f"{variant}|full|2x"], cost="2x"),
        })
    parameter_mc = {
        "status": "fixed_frozen", "reason": "R675 exactly two fixed variants: R673 equal control replay and one vwap_bias low raw 0.05 candidate.",
        "selection_policy": selection_protocol()["version"], "selection_protocol": selection_protocol(), "selection_protocol_sha256": canonical_sha256(selection_protocol()),
        "recent_used_for_selection": False, "grid_size": len(VARIANTS), "grid": points, "selected": selection.get("selected_point"),
        "chart_status": "no_selected_candidate" if selected is None else "selected_candidate",
        "constraints": {"validation_confirmed": bool(validation.get("validation_confirmed")), "validation_confirmation_status": str(validation.get("status")), "not_run_as_confirmation": bool(validation.get("not_run_as_confirmation")), "min_incremental_sharpe_not_veto": True},
        "bootstrap": bootstrap, "artifacts": [],
    }
    if artifact_directory is None:
        import tempfile
        with tempfile.TemporaryDirectory(prefix="r675_parameter_plots_") as raw:
            manifest, attachments = base._build_parameter_validation_artifacts(parameter_mc, Path(raw))
    else:
        manifest, attachments = base._build_parameter_validation_artifacts(parameter_mc, Path(artifact_directory))
    parameter_mc["artifacts"] = manifest
    receipt = build_standard_validation_receipt({"required": False, "status": "not_applicable", "reason": "R675 is a fixed historical diagnostic_simulation."}, parameter_mc, artifacts=manifest)
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"R675 standard validation failed: {checked['errors']}")
    return receipt, parameter_mc, attachments


def scientific_design() -> dict[str, Any]:
    return {
        "research_id": RESEARCH_ID,
        "question": "Does a fixed vwap_bias direction=low raw weight 0.05 tilt improve cost-adjusted train return versus the R673 equal p10/c3 control on the current v0.4.4 runtime?",
        "hypothesis": "The R661A train partial NW t=2.277486 is weak evidence that avoiding short-term price extension may add value; only a fixed portfolio increment can establish whether it survives costs.",
        "control_variant": CONTROL_VARIANT,
        "candidate_variant": CANDIDATE_VARIANT,
        "fixed_universe": {"count": 283, "selected_symbols_sha256": base.FIXED_SYMBOLS_SHA256, "historical_pit_claim": False},
        "score_field": SCORE_FIELD,
        "baseline_score_field": BASELINE_SCORE_FIELD,
        "candidate": candidate_spec(),
        "execution": base.FROZEN_EXECUTION,
        "run_budget": run_plan()["counts"],
        "selection": selection_protocol(),
        "standard_validation": base.standard_validation_declaration(),
        "data_policy": {"cutoff": str(shared.CUTOFF), "local_only": True, "network": False, "schedule": False, "active_version": None, "fixed_symbols": 283},
    }


def _preregistration_payload(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    loaded = _load_candidate_prepared(root)
    records = control_records(root)
    control_subset = [
        {"key": f"{row['variant']}|{row['window']}|{row['cost']}", "run_id": row["run_id"], "manifest_path": row["manifest_path"], "manifest_sha256": row["manifest_sha256"]}
        for row in records
    ]
    payload = base._preregistration_payload(root)
    payload["research_id"] = RESEARCH_ID
    payload["runner"] = RUNNER
    payload["runner_sha256"] = sha256(Path(__file__).resolve())
    payload["question"] = scientific_design()["question"]
    payload["hypothesis"] = scientific_design()["hypothesis"]
    payload["data_source"] = "project_local_fixed_283_K7_v044_R673_equal_control_vwap_bias_no_network"
    payload["created_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    payload["input_hashes"] = {
        **payload["input_hashes"],
        "r661a_result_sha256": verify_sidecar(root / "data/factor_research/research/r661a_full_library_incremental_screen_result.json"),
        "r661a_preregistration_sha256": verify_sidecar(root / "data/factor_research/research/r661a_full_library_incremental_screen_preregistration.json"),
        "r673a_result_sha256": verify_sidecar(root / "data/factor_research/research/r673a_runtime_score_weight_recovery_result.json"),
        "r673a_preregistration_sha256": verify_sidecar(root / "data/factor_research/research/r673a_runtime_score_weight_recovery_preregistration.json"),
        "r673_attempt_sha256": verify_sidecar(root / "data/factor_research/research/r673_runtime_score_weight_attempt.json"),
        "r675_control_subset_sha256": canonical_sha256(control_subset),
        "r675_score_binding_sha256": loaded["score_fingerprint"],
        "r675_score_diagnostics_sha256": canonical_sha256(loaded["score_diagnostics"]),
        "r675_candidate_factor_binding_sha256": canonical_sha256(loaded["candidate_binding"]),
        "r675_run_plan_sha256": canonical_sha256(run_plan()),
        "r675_selection_protocol_sha256": canonical_sha256(selection_protocol()),
        "r675_scientific_design_sha256": canonical_sha256(scientific_design()),
        "r675_spec_sha256": sha256(SPEC_PATH),
        "r675_plan_sha256": sha256(PLAN_PATH),
        "r675_test_sha256": sha256(TEST_PATH),
        "r675_runner_sha256": sha256(Path(__file__).resolve()),
    }
    payload["parameters"] = {
        **payload["parameters"],
        "portfolio_binding_required": True,
        "run_budget": run_plan()["counts"],
        "run_plan": run_plan(),
        "control_variant": CONTROL_VARIANT,
        "candidate_variant": CANDIDATE_VARIANT,
        "selection_protocol": selection_protocol(),
        "selection_protocol_sha256": canonical_sha256(selection_protocol()),
        "control_manifest_reuse": {"source_research_id": "R673", "records": control_subset, "subset_sha256": canonical_sha256(control_subset), "new_formal_run_count": 0},
        "candidate_prepared_matrix_binding": {key: {"config_signature": value["config_signature"], "prepared_signature": value["prepared_signature"], "score_binding": value["score_binding"]} for key, value in prepare_candidate_bindings(loaded).items()},
        "candidate_score_binding": loaded["score_binding"],
        "candidate_score_fingerprint": loaded["score_fingerprint"],
        "candidate_factor_binding": loaded["candidate_binding"],
        "candidate_policy": {"factor_id": FACTOR_ID, "direction": FACTOR_DIRECTION, "mode": FACTOR_MODE, "weight": CANDIDATE_WEIGHT, "missing_policy": "skip_numerator_and_denominator_no_zero_fill", "stop_loss": -0.12, "weight_grid": False, "residual_variant": False, "high_direction": False, "blend": False, "state_gate": False},
        "vwap_bias_definition": {"factor_id": FACTOR_ID, "definition_fingerprint": EXPECTED_FACTOR_DEFINITION, "formula": "close/raw-close VWAP bias = quote / (amount/(volume*100)) - 1", "pit_status": "not_applicable", "pit_basis": "price-only same-day close/amount/volume", "coverage_full": EXPECTED_FACTOR_COVERAGE},
    }
    payload["gates"] = {
        **(payload.get("gates") or {}),
        "selection_protocol": selection_protocol(),
        "selection_protocol_sha256": canonical_sha256(selection_protocol()),
        "selection_scope": "train_only",
        "validation_used_for_selection": False,
        "recent_used_for_selection": False,
        "known_limits": known_limits(),
    }
    payload["falsification_checks"] = [
        "seed-free deterministic replay of 12 R673 equal manifests; no new control run or manifest",
        "candidate differs from the control only by the vwap_bias direction=low raw weight=0.05 score tilt",
        "vwap_bias definition/PIT/coverage and lookahead audit are bound before returns",
        "train mean incremental excess and compounded incremental return are the only selection gates",
        "risk metrics are disclosed and cannot veto; validation is confirmation-only; recent is never selected",
        "no active, orders, paper targets, network collection or scheduled tasks",
    ]
    return ResearchPreregistration.model_validate(payload).model_dump(mode="json")


def known_limits() -> list[str]:
    return [
        "R675 reuses R673 equal control manifests; there is no new control sample.",
        "R675 uses the fixed current 283-symbol pool; historical_pit_claim=false and survivorship/selection bias remain.",
        "vwap_bias is a weak R661A train-only diagnostic, same-axis as cf_price_position; not independent new alpha.",
        "No winner stops the vwap_bias axis; no high direction, 0.10 weight, residual, blend or state-gated grid.",
        "No active version, orders, paper targets, network collection or scheduled task.",
    ]


def _write_immutable(path: Path, raw: bytes) -> None:
    import os
    if path.exists() or path.with_name(path.name + ".sha256").exists():
        raise FileExistsError(f"immutable artifact already exists: {path}")
    tmp = path.with_name(f".{path.name}.tmp")
    with tmp.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    os.link(tmp, path)
    tmp.unlink()
    path.with_name(path.name + ".sha256").write_text(f"{sha256(path)}  {path.name}\n", encoding="ascii")


def freeze_preregistration(root: Path | None = None) -> Path:
    path = PREREG_PATH if root is None else Path(root) / RESEARCH_PREREGISTRATION
    raw = (json.dumps(_preregistration_payload(root), ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
    _write_immutable(path, raw)
    return path


def _verify_binding(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    if root != ROOT:
        raise ValueError("R675 must run against repository root")
    frozen = ResearchPreregistration.model_validate_json(PREREG_PATH.read_bytes())
    if frozen.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R675 runner changed after preregistration")
    expected = ResearchPreregistration.model_validate(_preregistration_payload(root))
    for field in ("input_hashes", "parameters", "sample", "execution", "gates", "falsification_checks"):
        if frozen.model_dump(mode="json")[field] != expected.model_dump(mode="json")[field]:
            raise RuntimeError(f"R675 frozen {field} changed")
    return {"preregistration": frozen, "preregistration_sha256": verify_sidecar(PREREG_PATH)}


def preflight(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    binding = _verify_binding(root)
    loaded = _load_candidate_prepared(root)
    records = control_records(root)
    candidate = prepare_candidate_bindings(loaded)
    checks = {
        "counts_12_12": run_plan()["counts"] == {"new": 12, "reuse": 12, "total": 24, "per_variant": {CONTROL_VARIANT: 12, CANDIDATE_VARIANT: 12}},
        "control_12_unique_exact": len(records) == 12 and len({row["run_id"] for row in records}) == 12 and all(control_manifest_checks(row["manifest"], str(row["window"]), str(row["cost"])).get("explicit_stop_loss_minus_0p12") for row in records),
        "control_no_score_weight": all(row["variant"] == CONTROL_VARIANT for row in records),
        "candidate_12_unique": len(candidate) == 12,
        "control_candidate_keys_disjoint": set(f"{row['variant']}|{row['window']}|{row['cost']}" for row in records).isdisjoint(set(candidate)),
        "fixed_283": all(int(row["symbols"]) == 283 for row in loaded["prepared_matrix"].values()),
        "score_exact": all(item["exact_match"] for rows in loaded["source_score_checks"].values() for item in rows.values()),
        "candidate_definition_exact": loaded["candidate_binding"]["definition_fingerprint"] == EXPECTED_FACTOR_DEFINITION,
        "candidate_direction_low": loaded["candidate_binding"]["direction"] == "low",
        "candidate_mode_raw": loaded["candidate_binding"]["mode"] == "raw",
        "candidate_weight_0p05": loaded["candidate_binding"]["weight"] == 0.05,
        "candidate_coverage_full": abs(float(loaded["candidate_coverage"]["raw"]) - 1.0) <= 1e-9,
        "base_score_reconstruction": float(loaded["score_diagnostics"]["base_score_reconstruction_max_abs_diff"]) <= 1e-9,
        "runtime_exact": loaded["current_runtime_binding"]["code_sha256"] == base.EXPECTED_CURRENT_RUNTIME_CODE_SHA256,
        "score_weight_implementation_exact": loaded["current_runtime_binding"]["score_weight_implementation"]["sha256"] == base.EXPECTED_SCORE_WEIGHT_IMPLEMENTATION_SHA256,
        "no_active": output_policy()["active_version"] is None,
    }
    if not all(checks.values()):
        raise RuntimeError(f"R675 preflight failed: {[key for key, value in checks.items() if not value]}")
    return {"research_id": RESEARCH_ID, "status": "pass", "preregistration_sha256": binding["preregistration_sha256"], "checks": checks, "counts": run_plan()["counts"], "score_fingerprint": loaded["score_fingerprint"]}


def _public_run(run: Mapping[str, Any]) -> dict[str, Any]:
    out = base._public_run(dict(run))
    out["score_binding"] = run.get("score_binding")
    return out


def _publish_artifacts(*, data_dir: Path, result: ResearchResultEnvelope, markdown: str, attachments: list[tuple[str, bytes]]) -> Any:
    if not attachments:
        raise RuntimeError("R675 publication requires non-empty parameter artifacts")
    return publish_research_artifacts(
        data_dir,
        preregistration_path=PREREG_PATH,
        result=result,
        markdown=markdown,
        operation="r675_vwap_bias_reverse_published",
        attachments=attachments,
    )


def _publish(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    if RESULT_PATH.exists() or MARKDOWN_PATH.exists() or ATTEMPT_PATH.exists():
        raise FileExistsError("R675 result or attempt already exists")
    binding = _verify_binding(root)
    prereg_payload = _preregistration_payload(root)
    loaded = _load_candidate_prepared(root)
    loaded = {**loaded, "hs300": shared._r644()._r554()._load_hs300_returns(loaded["service"]), "equal_weight": shared._r644()._r554()._load_equal_weight_returns(loaded["candidate_panel"])}
    records = control_records(root)
    candidate_prepared = prepare_candidate_bindings(loaded)
    runs: dict[str, dict[str, Any]] = {}
    for record in records:
        runs[f"{CONTROL_VARIANT}|{record['window']}|{record['cost']}"] = recovery._replay_one(loaded, record)
    for row in run_plan()["new_runs"]:
        runs[f"{row['variant']}|{row['window']}|{row['cost']}"] = _formal_run(loaded, row, candidate_prepared[f"{row['variant']}|{row['window']}|{row['cost']}"])
    if len(runs) != 24:
        raise RuntimeError("R675 evidence grid incomplete")
    point = aggregate_fold_point(runs)
    selection = select_vwap_bias_increment(point)
    validation = validation_confirmation(selection, runs)
    selection["validation_confirmation"] = validation
    manifest_ids = [str(run["run_id"]) for run in runs.values()]
    manifest_hashes = [str(run["manifest_sha256"]) for run in runs.values()]
    if len(set(manifest_ids)) != 24 or len(set(manifest_hashes)) != 24:
        raise RuntimeError("R675 manifest uniqueness failed")
    performance = performance_analysis(runs, loaded["hs300"], loaded["runtime_fixed"]["industries"])
    standard_validation, parameter_mc, attachments = standard_analysis(runs, selection, validation)
    conclusion = result_conclusion(validation)
    result_payload = {
        "schema_version": 1, "research_id": RESEARCH_ID, "research_type": RESEARCH_TYPE, "runner": RUNNER,
        "runner_sha256": prereg_payload["runner_sha256"], "preregistration_sha256": binding["preregistration_sha256"],
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"), "conclusion": conclusion,
        "gate_results": {"active_version": None, "new_formal_run_count": 12, "reused_manifest_count": 12, "published_evidence_records": 24, "selected_variant": selection["selected_variant"], "selection_eligible": selection["selection_eligible"], "validation_confirmed": validation["validation_confirmed"], "validation_status": validation["status"], "not_run_as_confirmation": validation["not_run_as_confirmation"], "unique_run_ids": 24, "unique_manifest_sha256": 24},
        "metrics": {"design": prereg_payload["parameters"], "runtime_binding": loaded["current_runtime_binding"], "candidate_binding": loaded["candidate_binding"], "candidate_coverage": loaded["candidate_coverage"], "score_fingerprint": loaded["score_fingerprint"], "recovery_control": {"records": records, "subset_sha256": canonical_sha256([{"key": f"{row['variant']}|{row['window']}|{row['cost']}", "run_id": row["run_id"], "manifest_path": row["manifest_path"], "manifest_sha256": row["manifest_sha256"]} for row in records])}, "selection": selection, "validation_confirmation": validation, "risk_return": performance, "standard_validation": standard_validation, "parameter_mc": parameter_mc, "run_budget": run_plan()["counts"], "runs": [_public_run(runs[key]) for key in sorted(runs)]},
        "source_result_hashes": [verify_sidecar(root / "data/factor_research/research/r673a_runtime_score_weight_recovery_result.json"), verify_sidecar(root / "data/factor_research/research/r661a_full_library_incremental_screen_result.json"), verify_sidecar(root / "data/factor_research/research/r657a_k6_cash_quality_result.json")],
        "formal_evidence": None, "known_limits": known_limits(),
        "negative_knowledge": ["No winner stops the vwap_bias axis; no high, 0.10, residual, blend or state-gated variant."],
        "output_policy": output_policy(),
    }
    result = ResearchResultEnvelope.model_validate(result_payload)
    markdown = "\n".join(["# R675 K7 vwap_bias low raw 0.05 反向诊断", "", f"- 结论：`{conclusion}`；不是生产 alpha，不启用版本。", f"- winner：`{selection['selected_variant']}`；validation：`{validation['status']}`。", "- 12 条候选新正式 run，12 条 R673 equal control manifest 非证据 replay。", "## 限制", *[f"- {item}" for item in known_limits()]]) + "\n"
    published = _publish_artifacts(data_dir=root / "data", result=result, markdown=markdown, attachments=attachments)
    return {**result.model_dump(mode="json"), "published": {"result_path": str(published.result_path.relative_to(root)), "result_sha256": published.result_sha256, "markdown_path": str(published.markdown_path.relative_to(root)), "markdown_sha256": published.markdown_sha256, "ledger_record_id": published.ledger_record_id}}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--design-check", action="store_true")
    parser.add_argument("--binding-check", action="store_true")
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--run", action="store_true")
    args = parser.parse_args(argv)
    if args.design_check:
        factor = _read_r661a_factor_row(ROOT)
        print(json.dumps({"research_id": RESEARCH_ID, "research_type": RESEARCH_TYPE, "status": "design_only_no_portfolio_returns", "counts": run_plan()["counts"], "candidate": candidate_spec(), "factor": {"factor_id": FACTOR_ID, "definition_fingerprint": factor.get("definition_fingerprint"), "coverage_full": factor.get("coverage_ratio_full"), "train_partial_nw_t": (factor.get("orientation") or {}).get("original_train_partial_nw_t"), "direction": FACTOR_DIRECTION, "mode": FACTOR_MODE, "weight": CANDIDATE_WEIGHT}, "output_policy": output_policy()}, ensure_ascii=False, indent=2))
    elif args.binding_check:
        print(json.dumps(binding_summary(ROOT), ensure_ascii=False, indent=2, default=str))
    elif args.freeze_preregistration:
        print(freeze_preregistration())
    elif args.preflight:
        print(json.dumps(preflight(), ensure_ascii=False, indent=2, default=str))
    elif args.run:
        try:
            print(json.dumps(_publish(), ensure_ascii=False, indent=2))
        except BaseException as exc:
            if not RESULT_PATH.exists() and not ATTEMPT_PATH.exists():
                attempt = {"research_id": RESEARCH_ID, "status": "attempt_1_failed_before_result_publication", "error": f"{type(exc).__name__}: {exc}", "preregistration_sha256": verify_sidecar(PREREG_PATH) if PREREG_PATH.exists() else None, "runner_sha256": sha256(Path(__file__).resolve()), "impact": {"result_published": False}, "created_at": datetime.now().astimezone().isoformat(timespec="seconds")}
                _write_immutable(ATTEMPT_PATH, (json.dumps(attempt, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode())
            raise
    else:
        parser.error("choose --design-check, --binding-check, --freeze-preregistration, --preflight or --run")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
