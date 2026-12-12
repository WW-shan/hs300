#!/usr/bin/env python3
"""R673: v0.4.4 K7 equal versus native score-weight historical diagnostic."""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import re
import sys
import tempfile
import time
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import research_r533_core_formal_portfolio as r533  # noqa: E402
import research_r657a_k6_cash_quality as r657  # noqa: E402
import research_r661a_full_library_incremental_screen as r661  # noqa: E402
import research_r664_factor_reuse as base  # noqa: E402

from app.backtest.evidence import runtime_version  # noqa: E402
from app.factor_research.evidence_guard import require_formal_evidence  # noqa: E402
from app.factor_research.locking import FileLockUnavailableError  # noqa: E402
from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
)
from app.factor_research.standard_parameter_mc import (  # noqa: E402
    bootstrap_equity_curve,
    build_standard_parameter_artifacts,
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)

RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_ID = "R673"
RUNNER = "scripts/research_r673_runtime_score_weight.py"
RESEARCH_PREREGISTRATION = "data/factor_research/research/r673_runtime_score_weight_preregistration.json"
PREREG_PATH = ROOT / RESEARCH_PREREGISTRATION
RESULT_PATH = ROOT / "data/factor_research/research/r673_runtime_score_weight_result.json"
MARKDOWN_PATH = RESULT_PATH.with_suffix(".md")
ATTEMPT_PATH = RESULT_PATH.with_name("r673_runtime_score_weight_attempt.json")
SPEC_PATH = ROOT / "docs/superpowers/specs/2026-12-12-r673-runtime-score-weight.md"
PLAN_PATH = ROOT / "docs/superpowers/plans/2026-12-12-r673-runtime-score-weight.md"

SCORE_FIELD = "r657_k7_cq_w0p25_source_score"
BASELINE_SCORE_SHA256 = "1ae2e09dd346f3a54fc42553d7a5f3abc3d522c8fea4a1384b59666ba9b57a06"
FIXED_SYMBOLS_SHA256 = "ba99e6335613fd81607f160c28ece5f496cbc77e076380548417e318e34e84b1"
OLD_RUNTIME_CODE_SHA256 = "e150c5f3f3d7826a88928b950299e77ccc09e556419bcd24d8af01d43f9a13ec"
EXPECTED_CURRENT_RUNTIME_CODE_SHA256 = "467a2889fd70dfe988bb4194b377721f7afa4e0fccd0164ce8c82d3e980430ed"
SCORE_WEIGHT_IMPLEMENTATION = "packages/tivelo-backtest/src/tivelo_backtest/legacy/simulator.py"
EXPECTED_SCORE_WEIGHT_IMPLEMENTATION_SHA256 = "4f613fafd11601855d265be5b44d893b7a73c61e7fb8ef7b2eb0096569fbae67"
VARIANTS = ("k7_equal_p10_c3_v044", "k7_score_weight_p10_c3_v044")
CONTROL_VARIANT = VARIANTS[0]
CANDIDATE_VARIANT = VARIANTS[1]
FOLDS = base.FOLDS
OUTER_WINDOWS = base.OUTER_WINDOWS
ALL_WINDOWS = base.ALL_WINDOWS
_OUTER_COSTS = base._OUTER_COSTS
_COST_PROFILES = base._COST_PROFILES
_RUN_ID_RE = re.compile(r"[0-9a-f]{10,32}\Z")
_SHA_RE = re.compile(r"[0-9a-f]{64}\Z")
FROZEN_EXECUTION = {
    "top_rank": 20,
    "max_positions": 10,
    "industry_cap": 3,
    "max_hold_days": 60,
    "stop_loss": -0.12,
    "trailing_stop": None,
    "matching": "open_t+1",
    "max_exposure_pct": 1.0,
    "leverage": "none",
}


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def canonical_sha256(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def verify_sidecar(path: Path) -> str:
    sidecar = Path(path).with_name(Path(path).name + ".sha256")
    if not sidecar.is_file():
        raise RuntimeError(f"missing sidecar: {sidecar}")
    parts = sidecar.read_text(encoding="ascii").split()
    digest = sha256(path)
    if len(parts) < 2 or parts[0] != digest or parts[1] != Path(path).name:
        raise RuntimeError(f"sidecar mismatch: {path}")
    return digest


def output_policy() -> dict[str, Any]:
    return {"active_version": None, "orders_generated": False, "paper_target_generated": False, "production_enabled": False}


def variant_specs() -> tuple[dict[str, Any], ...]:
    return (
        {
            "variant": CONTROL_VARIANT,
            "position_sizing": "equal",
            **FROZEN_EXECUTION,
            "score_field": SCORE_FIELD,
            "role": "new_runtime_reference_control",
        },
        {
            "variant": CANDIDATE_VARIANT,
            "position_sizing": "score_weight",
            **FROZEN_EXECUTION,
            "score_field": SCORE_FIELD,
            "role": "fixed_execution_candidate",
        },
    )


def run_plan() -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    for spec in variant_specs():
        for fold in FOLDS:
            rows.append({"phase": "train_fold", "variant": spec["variant"], "window": fold["id"], "cost": "2x"})
        for window, costs in _OUTER_COSTS.items():
            for cost in costs:
                rows.append({"phase": "outer", "variant": spec["variant"], "window": window, "cost": cost})
    counts = {
        "new": len(rows),
        "reuse": 0,
        "total": len(rows),
        "per_variant": {spec["variant"]: sum(row["variant"] == spec["variant"] for row in rows) for spec in variant_specs()},
    }
    expected = {"new": 24, "reuse": 0, "total": 24, "per_variant": {variant: 12 for variant in VARIANTS}}
    if counts != expected:
        raise RuntimeError(f"R673 run budget changed: {counts}")
    return {"research_id": RESEARCH_ID, "variants": VARIANTS, "control_variant": CONTROL_VARIANT,
            "candidate_variant": CANDIDATE_VARIANT, "runs": rows, "new_runs": rows, "reuse_runs": [], "counts": counts}


def selection_protocol() -> dict[str, Any]:
    return {
        "version": "r673_score_weight_v044_v1",
        "selection_scope": "train_f1_f2_f3_2x_candidate_minus_new_runtime_equal_control",
        "eligibility": {
            "mean_incremental_excess_annual": ">0",
            "compounded_incremental_return": ">0",
            "missing": "ineligible_not_zero",
        },
        "min_incremental_sharpe_role": "disclosure_only_no_veto",
        "risk_dimensions": ["mean_incremental_sharpe", "min_incremental_sharpe", "worst_fold_max_drawdown"],
        "risk_missing_policy": "disclosed_unknown_no_veto",
        "score_weight_semantics": "normalized_score_tilt_with_per_position_cap",
        "uses_old_runtime_manifest": False,
        "validation_used_for_selection": False,
        "recent_used_for_selection": False,
        "validation_policy": "selected_absolute_excess_and_candidate_minus_control_both_positive",
    }


def _number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def select_score_weight_increment(point: dict[str, Any]) -> dict[str, Any]:
    copied = copy.deepcopy(point)
    copied["parameter"] = str(copied.get("parameter") or CANDIDATE_VARIANT)
    copied["variant"] = str(copied.get("variant") or CANDIDATE_VARIANT)
    if copied["variant"] != CANDIDATE_VARIANT:
        raise ValueError("R673 selection only accepts the fixed score_weight candidate")
    reasons: list[str] = []
    mean_return = _number(copied.get("mean_incremental_excess_annual"))
    compounded = _number(copied.get("compounded_incremental_return"))
    if mean_return is None or mean_return <= 0.0:
        reasons.append("mean_incremental_excess_not_positive")
    if compounded is None or compounded <= 0.0:
        reasons.append("compounded_incremental_return_not_positive")
    risk_unknowns = [
        field
        for field in ("mean_incremental_sharpe", "min_incremental_sharpe", "worst_fold_max_drawdown")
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
        "no_winner_reason": None if eligible else "score_weight_failed_positive_train_increment_eligibility",
        "selection_policy": selection_protocol()["version"],
        "selection_protocol_sha256": canonical_sha256(selection_protocol()),
        "min_incremental_sharpe_role": "disclosure_only_no_veto",
        "risk_unknowns": risk_unknowns,
        "validation_confirmation": {"selected_variant": None, "validation_confirmed": False,
                                     "not_run_as_confirmation": True, "status": "not_run", "reselect_performed": False},
    }


def validation_confirmation(selection: dict[str, Any], all_runs: dict[str, dict[str, Any]]) -> dict[str, Any]:
    selected = selection.get("selected_variant")
    if selected is None:
        return {"selected_variant": None, "validation_confirmed": False,
                "not_run_as_confirmation": True, "status": "not_run", "reselect_performed": False}
    selected_excess = float(all_runs[f"{selected}|validation|2x"]["metrics"]["excess_hs300_annual"])
    control_excess = float(all_runs[f"{CONTROL_VARIANT}|validation|2x"]["metrics"]["excess_hs300_annual"])
    if not math.isfinite(selected_excess) or not math.isfinite(control_excess):
        raise RuntimeError("R673 validation excess is non-finite")
    difference = selected_excess - control_excess
    confirmed = selected_excess > 0.0 and difference > 0.0
    return {
        "selected_variant": selected,
        "selected_validation_excess": round(selected_excess, 10),
        "control_variant": CONTROL_VARIANT,
        "control_validation_excess": round(control_excess, 10),
        "selected_minus_control": round(difference, 10),
        "validation_confirmed": confirmed,
        "status": "confirmed_positive" if confirmed else "not_confirmed",
        "failure_reasons": [] if confirmed else ["validation_absolute_excess_or_increment_not_positive"],
        "not_run_as_confirmation": False,
        "reselect_performed": False,
        "role": "confirm_only_no_reselection",
    }


def result_conclusion(validation: Mapping[str, Any]) -> str:
    del validation
    return "diagnostic_only"


def standard_validation_declaration() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "suite_version": "v1",
        "gbm": {"required": False, "status": "not_applicable",
                "reason": "R673 is a fixed historical diagnostic_simulation, not project_formal or synthetic_market_stress."},
        "parameter_mc": {"required": False, "status": "fixed_frozen",
                         "reason": "Exactly two fixed sizing variants on a new runtime; no parameter search."},
    }


def current_runtime_binding() -> dict[str, Any]:
    current = runtime_version()
    if current.get("code_sha256") != EXPECTED_CURRENT_RUNTIME_CODE_SHA256:
        raise RuntimeError("R673 current runtime code digest is not the frozen v0.4.4 runtime")
    implementation = ROOT / SCORE_WEIGHT_IMPLEMENTATION
    if not implementation.is_file():
        raise RuntimeError(f"R673 score_weight implementation is missing: {implementation}")
    implementation_sha = sha256(implementation)
    if implementation_sha != EXPECTED_SCORE_WEIGHT_IMPLEMENTATION_SHA256:
        raise RuntimeError("R673 Tivelo score_weight implementation is not the frozen v0.4.4 implementation")
    files = dict(current.get("code_files") or {})
    required = ("backtest/engine.py", "backtest/strategy.py", "backtest/matrix.py", "strategy/engine.py", "strategy/scoring.py")
    missing = [name for name in required if name not in files]
    if missing:
        raise RuntimeError(f"R673 current runtime binding missing files: {missing}")
    return {"code_sha256": current["code_sha256"], "files": files, "required_files": list(required),
            "application": current.get("application"), "python": current.get("python"),
            "polars": current.get("polars"), "numpy": current.get("numpy"),
            "score_weight_implementation": {"path": SCORE_WEIGHT_IMPLEMENTATION, "sha256": implementation_sha}}


def _load_prepared(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    for relative in ("preregistration", "result", "markdown"):
        verify_sidecar(r661.R657A_SOURCE_PATHS[relative])
    published_runtime = r661._published_r657a_runtime_binding()
    if published_runtime.get("code_sha256") != OLD_RUNTIME_CODE_SHA256:
        raise RuntimeError("R673 published R657A runtime receipt differs from the frozen old digest")
    with r661._load_r657a_with_published_runtime_receipt() as receipt:
        loaded = r657._load_prepared_bindings(root)
    universe = loaded["universe"]
    if universe["summary"]["selected_count"] != 283 or universe["selected_symbols_sha256"] != FIXED_SYMBOLS_SHA256:
        raise RuntimeError("R673 fixed universe changed")
    if not all(item["exact_match"] for variant in loaded["source_score_checks"].values() for item in variant.values()):
        raise RuntimeError("R673 frozen K7 score digest differs from published source")
    current_runtime = current_runtime_binding()
    prepared_matrix: dict[str, Any] = {}
    prepared_by_window: dict[str, Any] = {}
    r630 = base._r644()._r630()
    for window, _points in base.ALL_WINDOWS.items():
        prepared = loaded["prepared_by_window"][window]
        preview = r630._prepared_preview(prepared)
        if preview["symbols"] != 283:
            raise RuntimeError(f"R673 prepared {window} is not fixed 283 symbols")
        if preview["symbols_sha256"] != FIXED_SYMBOLS_SHA256:
            raise RuntimeError(f"R673 prepared {window} symbol hash changed")
        prepared_matrix[window] = preview
        prepared_by_window[window] = prepared
    return {**loaded, "root": root, "runtime_receipt": receipt, "published_runtime_binding": published_runtime,
            "current_runtime_binding": current_runtime, "prepared_by_window": prepared_by_window,
            "prepared_matrix": prepared_matrix}


def _config_for(loaded: dict[str, Any], variant: str, window: str, cost: str) -> Any:
    spec = next(row for row in variant_specs() if row["variant"] == variant)
    if window in {fold["id"] for fold in FOLDS}:
        fold = next(row for row in FOLDS if row["id"] == window)
        start, end = fold["start"], fold["end"]
    else:
        start, end = OUTER_WINDOWS[window]
    config = r533.build_formal_config(
        loaded["p5"], loaded["prepared_by_window"][window],
        start=start, end=end, max_positions=10, max_hold_days=60,
        cost_label=cost, score_field=SCORE_FIELD,
    )
    config.overrides = {**(config.overrides or {}), "stop_loss": -0.12, "trailing_stop": None}
    config.params = {**(config.params or {}), "industry_by_symbol": loaded["runtime_fixed"]["industries"],
                     "max_industry_positions": 3, "top_rank": 20}
    config.position_sizing = spec["position_sizing"]
    config.position_policy = None
    config.position_policy_params = None
    config.max_exposure_pct = 1.0
    config.hs300 = False
    prepared = loaded["prepared_by_window"][window]
    if prepared.signature != loaded["service"]._matrix_prepare_signature(config):
        raise RuntimeError(f"R673:{variant}:{window}:{cost}: prepared signature mismatch")
    return config


def _typed_config_checks(config: Any, spec: Mapping[str, Any], window: str, cost: str) -> dict[str, bool]:
    if window in {fold["id"] for fold in FOLDS}:
        fold = next(row for row in FOLDS if row["id"] == window)
        start, end = fold["start"], fold["end"]
    else:
        start, end = OUTER_WINDOWS[window]
    overrides = config.overrides or {}
    params = config.params or {}
    return {
        "window_start": config.start == start,
        "window_end": config.end == end,
        "position_sizing": config.position_sizing == spec["position_sizing"],
        "score_field": params.get("scoring") == {SCORE_FIELD: 1.0},
        "score_direction_high": (params.get("directions") or {}).get(SCORE_FIELD) == "high",
        "top_rank": params.get("top_rank") == 20,
        "max_positions": config.max_positions == 10,
        "industry_cap": params.get("max_industry_positions") == 3,
        "max_hold_days": overrides.get("max_hold_days") == 60,
        "matching_open_t1": config.matching == "open_t+1",
        "entry_fill_open_t1": config.entry_fill == "open_t+1",
        "exit_fill_open_t1": config.exit_fill == "open_t+1",
        "trailing_stop_none": overrides.get("trailing_stop") is None,
        "stop_loss": base._float_matches(overrides.get("stop_loss"), -0.12),
        "max_exposure": base._float_matches(config.max_exposure_pct, 1.0),
        "hs300_false": config.hs300 is False,
        "no_policy": config.position_policy is None and config.position_policy_params is None,
        **{field: base._float_matches(config.__dict__.get(field), expected) for field, expected in _COST_PROFILES[cost].items()},
    }


def _manifest_execution_checks(manifest: Mapping[str, Any], spec: Mapping[str, Any], window: str, cost: str) -> dict[str, bool]:
    if window in {fold["id"] for fold in FOLDS}:
        fold = next(row for row in FOLDS if row["id"] == window)
        start, end = fold["start"], fold["end"]
    else:
        start, end = OUTER_WINDOWS[window]
    config = manifest.get("config") or {}
    params = config.get("params") or {}
    overrides = config.get("overrides") or {}
    directions = params.get("directions") or {}
    return {
        "window_start": config.get("start") == str(start),
        "window_end": config.get("end") == str(end),
        "position_sizing": config.get("position_sizing") == spec["position_sizing"],
        "score_field": params.get("scoring") == {SCORE_FIELD: 1.0},
        "score_direction_high": directions.get(SCORE_FIELD) == "high",
        "top_rank": params.get("top_rank") == 20,
        "max_positions": config.get("max_positions") == 10,
        "industry_cap": params.get("max_industry_positions") == 3,
        "max_hold_days": overrides.get("max_hold_days") == 60,
        "matching_open_t1": (
            config.get("matching") == "open_t+1"
            and config.get("entry_fill") == "open_t+1"
            and config.get("exit_fill") == "open_t+1"
        ),
        "trailing_stop_none": overrides.get("trailing_stop") is None,
        "stop_loss": base._float_matches(overrides.get("stop_loss"), -0.12),
        "max_exposure": base._float_matches(config.get("max_exposure_pct"), 1.0),
        "hs300_false": config.get("hs300") is False,
        "no_policy": config.get("position_policy") is None and config.get("position_policy_params") is None,
        **{field: base._float_matches(config.get(field), expected) for field, expected in _COST_PROFILES[cost].items()},
    }


def _require_formal_stats(stats: Mapping[str, Any], *, label: str) -> dict[str, float]:
    values: dict[str, float] = {}
    for field in ("total_return", "annual_return", "sharpe"):
        value = _number(stats.get(field))
        if value is None:
            raise RuntimeError(f"R673:{label}: formal stats missing finite {field}")
        values[field] = value
    return values


def _manifest_result_checks(manifest: Mapping[str, Any], stats: Mapping[str, Any]) -> dict[str, bool]:
    summary = manifest.get("result_summary") or {}
    checks: dict[str, bool] = {}
    for field in ("total_return", "annual_return", "sharpe"):
        actual = _number(stats.get(field))
        expected = _number(summary.get(field))
        checks[f"result_summary_{field}"] = (
            actual is not None and expected is not None and math.isclose(actual, expected, rel_tol=0.0, abs_tol=1e-4)
        )
    for field in ("max_drawdown", "win_rate"):
        actual = _number(stats.get(field))
        expected = _number(summary.get(field))
        if actual is not None or expected is not None:
            checks[f"result_summary_{field}"] = (
                actual is not None and expected is not None and math.isclose(actual, expected, rel_tol=0.0, abs_tol=1e-4)
            )
    actual_trades = _number(stats.get("n_trades"))
    expected_trades = _number(summary.get("n_trades"))
    checks["result_summary_n_trades"] = actual_trades is not None and expected_trades is not None and int(actual_trades) == int(expected_trades)
    return checks


def _run_formal(loaded: dict[str, Any], *, variant: str, window: str, cost: str,
                observed_manifests: list[dict[str, Any]], runtime_binding: Mapping[str, Any],
                hs300: Mapping[str, float], equal_weight: Mapping[str, float]) -> dict[str, Any]:
    spec = next(row for row in variant_specs() if row["variant"] == variant)
    config = _config_for(loaded, variant, window, cost)
    checks = _typed_config_checks(config, spec, window, cost)
    if not all(checks.values()):
        raise RuntimeError(f"R673:{variant}:{window}:{cost}: typed config failed: {checks}")
    label = f"r673_{variant}_{window}_{cost}"
    if window in {fold["id"] for fold in FOLDS}:
        fold = next(row for row in FOLDS if row["id"] == window)
        start, end = fold["start"], fold["end"]
        phase = "train_fold"
    else:
        start, end = OUTER_WINDOWS[window]
        phase = "outer"
    implementation = ROOT / SCORE_WEIGHT_IMPLEMENTATION
    expected_implementation_sha = str((runtime_binding.get("score_weight_implementation") or {}).get("sha256") or "")
    if not expected_implementation_sha or sha256(implementation) != expected_implementation_sha:
        raise RuntimeError(f"R673:{label}: score_weight implementation changed before run")
    print(f"R673: running {label}", flush=True)
    result = loaded["service"].run_with_evidence(config, prepared=loaded["prepared_by_window"][window])
    if sha256(implementation) != expected_implementation_sha:
        raise RuntimeError(f"R673:{label}: score_weight implementation changed during run")
    if result.error:
        raise RuntimeError(f"R673:{label}: {result.error}")
    _require_formal_stats(getattr(result, "stats", None) or {}, label=label)
    formal = require_formal_evidence(result, label=f"R673:{label}")["formal_status"]
    manifest_path = str(formal.get("manifest_path") or "")
    manifest_file = loaded["root"] / "data" / manifest_path
    if not manifest_path.startswith("backtest_runs/") or not manifest_file.is_file():
        raise RuntimeError(f"R673:{label}: manifest missing")
    manifest_sha = sha256(manifest_file)
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    if not _RUN_ID_RE.fullmatch(str(formal.get("run_id") or "")) or not _SHA_RE.fullmatch(manifest_sha):
        raise RuntimeError(f"R673:{label}: manifest identity is malformed")
    if manifest_sha != formal.get("manifest_sha256") or manifest.get("run_id") != formal.get("run_id"):
        raise RuntimeError(f"R673:{label}: manifest identity mismatch")
    if ((manifest.get("persistence") or {}).get("status") != "saved"
            or (manifest.get("lookahead") or {}).get("status") != "passed"
            or (manifest.get("execution_timing") or {}).get("status") != "passed"):
        raise RuntimeError(f"R673:{label}: formal manifest status failed")
    manifest_runtime = manifest.get("runtime") or {}
    if manifest_runtime.get("code_sha256") != runtime_binding["code_sha256"] or manifest_runtime.get("code_files") != runtime_binding["files"]:
        raise RuntimeError(f"R673:{label}: manifest runtime differs from frozen current runtime")
    for runtime_field in ("application", "python", "polars", "numpy"):
        if manifest_runtime.get(runtime_field) != runtime_binding.get(runtime_field):
            raise RuntimeError(f"R673:{label}: manifest runtime {runtime_field} differs from frozen current runtime")
    manifest_checks = _manifest_execution_checks(manifest, spec, window, cost)
    stats = loaded["p5"]._select_stats(result.stats)
    manifest_result_checks = _manifest_result_checks(manifest, stats)
    if not all(manifest_result_checks.values()):
        raise RuntimeError(f"R673:{label}: manifest result_summary checks failed: {manifest_result_checks}")
    bunny = list(result.equity_curve)
    trades = [trade if isinstance(trade, dict) else loaded["service"]._trade_to_dict(trade) for trade in result.trades]
    run = {"label": label, "phase": phase, "variant": variant, "window": window, "cost": cost,
           "start": str(start), "end": str(end), "run_id": formal["run_id"],
           "stats": stats, "trade_count": len(trades), "curve": bunny,
           "trades": trades, "formal_evidence": formal, "typed_config_checks": checks,
           "execution_checks": {
               **checks,
               **{f"manifest_{key}": value for key, value in manifest_checks.items()},
               **{f"manifest_{key}": value for key, value in manifest_result_checks.items()},
           },
           "manifest_path": manifest_path, "manifest_sha256": manifest_sha,
           "runtime_code_sha256": manifest_runtime["code_sha256"],
           "score_weight_implementation": dict(runtime_binding["score_weight_implementation"])}
    run["metrics"] = base._r644()._r630()._run_metrics(run, hs300, equal_weight)
    observed_manifests.append({"kind": "new_formal", "phase": phase, "variant": variant, "window": window, "cost": cost,
                               "run_id": formal["run_id"], "manifest_path": manifest_path, "manifest_sha256": manifest_sha,
                               "score_weight_implementation": dict(runtime_binding["score_weight_implementation"])})
    return run


def _aggregate_fold_point(all_runs: dict[str, dict[str, Any]]) -> dict[str, Any]:
    deltas: dict[str, float] = {}
    total_deltas: dict[str, float] = {}
    sharpes: dict[str, float | None] = {}
    fold_rows: dict[str, Any] = {}
    for fold in FOLDS:
        candidate = all_runs[f"{CANDIDATE_VARIANT}|{fold['id']}|2x"]
        control = all_runs[f"{CONTROL_VARIANT}|{fold['id']}|2x"]
        delta = float(candidate["metrics"]["excess_hs300_annual"]) - float(control["metrics"]["excess_hs300_annual"])
        total_delta = float(candidate["stats"]["total_return"]) - float(control["stats"]["total_return"])
        sharpe = base._incremental_sharpe(base._aligned_daily_return_difference(candidate, control))
        deltas[fold["id"]] = round(delta, 10)
        total_deltas[fold["id"]] = round(total_delta, 10)
        sharpes[fold["id"]] = round(sharpe, 10) if sharpe is not None else None
        fold_rows[fold["id"]] = {"label": fold.get("label", fold["id"].upper()), "delta_excess": round(delta, 10),
                                 "delta_total_return": round(total_delta, 10), "incremental_sharpe": sharpes[fold["id"]]}
    candidate_compounded = float(np.prod([1.0 + float(all_runs[f"{CANDIDATE_VARIANT}|{fold['id']}|2x"]["stats"]["total_return"]) for fold in FOLDS]) - 1.0)
    control_compounded = float(np.prod([1.0 + float(all_runs[f"{CONTROL_VARIANT}|{fold['id']}|2x"]["stats"]["total_return"]) for fold in FOLDS]) - 1.0)
    valid_sharpes = [value for value in sharpes.values() if value is not None]
    return {
        "parameter": CANDIDATE_VARIANT,
        "variant": CANDIDATE_VARIANT,
        "fold_incremental_excess_annual": deltas,
        "fold_incremental_total_return": total_deltas,
        "fold_incremental_sharpe": sharpes,
        "mean_incremental_excess_annual": round(float(np.mean(list(deltas.values()))), 10),
        "compounded_incremental_return": round(candidate_compounded - control_compounded, 10),
        "mean_incremental_sharpe": round(float(np.mean(valid_sharpes)), 10) if len(valid_sharpes) == len(FOLDS) else None,
        "min_incremental_sharpe": round(min(valid_sharpes), 10) if len(valid_sharpes) == len(FOLDS) else None,
        "worst_fold_max_drawdown": (
            min(float(value) for value in (
                _number(all_runs[f"{CANDIDATE_VARIANT}|{fold['id']}|2x"]["stats"].get("max_drawdown"))
                for fold in FOLDS
            ) if value is not None)
            if all(
                _number(all_runs[f"{CANDIDATE_VARIANT}|{fold['id']}|2x"]["stats"].get("max_drawdown")) is not None
                for fold in FOLDS
            )
            else None
        ),
        "trade_count": sum(int(all_runs[f"{CANDIDATE_VARIANT}|{fold['id']}|2x"]["trade_count"]) for fold in FOLDS),
        "control_trade_count": sum(int(all_runs[f"{CONTROL_VARIANT}|{fold['id']}|2x"]["trade_count"]) for fold in FOLDS),
        "fold_rows": fold_rows,
    }


def _independent_curve_returns(curve: Sequence[Mapping[str, Any]]) -> dict[str, float]:
    result: dict[str, float] = {}
    for index in range(1, len(curve)):
        previous = _number(curve[index - 1].get("value"))
        current = _number(curve[index].get("value"))
        if previous is None or current is None or previous <= 0.0 or current <= 0.0:
            raise RuntimeError("R673 independent metrics require positive finite curve values")
        day = str(curve[index].get("date") or "")[:10]
        date.fromisoformat(day)
        result[day] = current / previous - 1.0
    return result


def _independent_period_return(returns: Mapping[str, float], start: date, end: date) -> float:
    values: list[float] = []
    for day in sorted(returns):
        parsed = date.fromisoformat(day)
        if not (start < parsed <= end):
            continue
        value = _number(returns[day])
        if value is None:
            raise RuntimeError("R673 independent metrics require finite benchmark values")
        values.append(float(value))
    if len(values) < 2:
        raise RuntimeError("R673 independent metrics require at least two benchmark observations in the study window")
    return round(float(np.prod([1.0 + value for value in values]) - 1.0), 8)


def _independent_run_metrics(
    run: Mapping[str, Any],
    hs300: Mapping[str, float],
    equal_weight: Mapping[str, float],
) -> dict[str, Any]:
    curve_returns = _independent_curve_returns(run["curve"])
    start = date.fromisoformat(str(run["start"]))
    end = date.fromisoformat(str(run["end"]))
    stats = run.get("stats") or {}
    total_return = _number(stats.get("total_return"))
    strategy_annual = _number(stats.get("annual_return"))
    strategy_sharpe = _number(stats.get("sharpe"))
    if total_return is None or strategy_annual is None or strategy_sharpe is None:
        raise RuntimeError("R673 independent metrics require finite total_return, annual_return and sharpe")
    curve_values = np.asarray([row.get("value") for row in run["curve"]], dtype=np.float64)
    if curve_values.size < 3 or not np.isfinite(curve_values).all() or np.any(curve_values <= 0.0):
        raise RuntimeError("R673 independent metrics require at least three positive finite curve values")
    curve_total = float(curve_values[-1] / curve_values[0] - 1.0)
    observations = len(curve_returns)
    if observations <= 0:
        raise RuntimeError("R673 independent metrics require at least one curve return")
    curve_annual = float((1.0 + curve_total) ** (252.0 / observations) - 1.0)
    curve_daily = np.asarray(list(curve_returns.values()), dtype=np.float64)
    curve_std = float(np.std(curve_daily, ddof=1)) if curve_daily.size >= 2 else 0.0
    curve_sharpe = float(np.mean(curve_daily) / curve_std * np.sqrt(252.0)) if curve_std > 0.0 else 0.0
    if abs(curve_total - float(total_return)) > 1e-3:
        raise RuntimeError("R673 independent stats total_return differs from the equity curve")
    if abs(curve_sharpe - float(strategy_sharpe)) > 1e-3:
        raise RuntimeError("R673 independent stats sharpe differs from the equity curve")
    strategy_return = curve_total
    strategy_annual = curve_annual
    strategy_sharpe = curve_sharpe
    hs_return = _independent_period_return(hs300, start, end)
    equal_return = _independent_period_return(equal_weight, start, end)

    def annualize(excess: float) -> float:
        if observations <= 0 or excess <= -1.0:
            raise RuntimeError("R673 independent annualization requires positive observations and bounded return")
        return (1.0 + excess) ** (252.0 / observations) - 1.0

    raw_annual_excess = annualize(round(strategy_return - hs_return, 8))
    annual_equal = round(annualize(round(strategy_return - equal_return, 8)), 8)
    vol_proxy = strategy_annual / strategy_sharpe if strategy_sharpe > 0.0 else None
    excess_sharpe = round(raw_annual_excess / vol_proxy, 8) if vol_proxy and vol_proxy > 0.0 else None
    annual_excess = round(raw_annual_excess, 8)
    return {
        "excess_hs300_annual": annual_excess,
        "excess_equal_weight_annual": annual_equal,
        "excess_sharpe": excess_sharpe,
        "returns_observations": observations,
        "strategy_return": round(strategy_return, 8),
        "hs300_return": hs_return,
        "equal_weight_return": equal_return,
    }


def _independent_bootstrap(
    curve: Sequence[Mapping[str, Any]],
    *,
    block_size: int = 20,
    bootstrap_paths: int = 2000,
    seed: int,
) -> dict[str, Any]:
    values = np.asarray([row.get("value") for row in curve], dtype=np.float64)
    if values.size < 2 or not np.isfinite(values).all() or np.any(values <= 0.0):
        raise RuntimeError("R673 independent bootstrap requires a positive finite curve")
    returns = values[1:] / values[:-1] - 1.0
    observations = int(returns.size)
    block_size = min(int(block_size), observations)
    if block_size <= 0 or bootstrap_paths <= 0:
        raise RuntimeError("R673 independent bootstrap configuration invalid")
    blocks_per_path = int(np.ceil(observations / block_size))
    rng = np.random.default_rng(seed)
    starts = rng.integers(0, observations, size=(int(bootstrap_paths), blocks_per_path))
    indices = (starts[..., None] + np.arange(block_size)) % observations
    sampled = returns[indices].reshape(int(bootstrap_paths), -1)[:, :observations]
    path_values = np.cumprod(1.0 + sampled, axis=1)
    totals = path_values[:, -1] - 1.0
    peaks = np.maximum.accumulate(np.concatenate([np.ones((path_values.shape[0], 1)), path_values], axis=1), axis=1)
    drawdowns = path_values / peaks[:, 1:] - 1.0
    max_drawdowns = drawdowns.min(axis=1)
    means = sampled.mean(axis=1)
    volatility = sampled.std(axis=1, ddof=0)
    sharpes = np.divide(means, volatility, out=np.zeros_like(means), where=volatility > 1e-12) * np.sqrt(252.0)
    years = observations / 252.0

    def quantile(data: np.ndarray, probability: float) -> float:
        return round(float(np.quantile(data, probability)), 8)

    return {
        "method": "moving_block_bootstrap",
        "block_size": block_size,
        "bootstrap_paths": int(bootstrap_paths),
        "seed": int(seed),
        "observations": observations,
        "total_p05": quantile(totals, 0.05),
        "total_p50": quantile(totals, 0.50),
        "total_p95": quantile(totals, 0.95),
        "annualized_p05": round(float(np.quantile((1.0 + totals) ** (1.0 / years) - 1.0, 0.05)), 8),
        "annualized_p50": round(float(np.quantile((1.0 + totals) ** (1.0 / years) - 1.0, 0.50)), 8),
        "annualized_p95": round(float(np.quantile((1.0 + totals) ** (1.0 / years) - 1.0, 0.95)), 8),
        "sharpe_p50": quantile(sharpes, 0.50),
        "mdd_p05": quantile(max_drawdowns, 0.05),
        "mdd_p50": quantile(max_drawdowns, 0.50),
        "prob_positive": round(float(np.mean(totals > 0.0)), 6),
    }


def manifest_uniqueness_receipt(
    all_runs: Mapping[str, Mapping[str, Any]],
    loaded: Mapping[str, Any],
) -> dict[str, Any]:
    run_ids = [str(run.get("run_id") or "") for run in all_runs.values()]
    manifest_hashes = [str(run.get("manifest_sha256") or "") for run in all_runs.values()]
    manifest_paths = [str(run.get("manifest_path") or "") for run in all_runs.values()]
    old_ids: set[str] = set()
    old_hashes: set[str] = set()
    for binding in (loaded.get("reuse_binding") or {}).values():
        for record in binding.get("manifest_records") or []:
            old_ids.add(str(record.get("run_id") or ""))
            old_hashes.add(str(record.get("manifest_sha256") or ""))
    checks = {
        "run_count_24": len(all_runs) == 24,
        "run_id_nonempty": all(run_ids),
        "run_id_unique_24": len(set(run_ids)) == 24,
        "manifest_sha_nonempty": all(manifest_hashes),
        "manifest_sha_unique_24": len(set(manifest_hashes)) == 24,
        "manifest_path_nonempty": all(manifest_paths),
        "manifest_path_unique_24": len(set(manifest_paths)) == 24,
        "no_old_run_id_reuse": not (set(run_ids) & old_ids),
        "no_old_manifest_hash_reuse": not (set(manifest_hashes) & old_hashes),
    }
    return {
        "status": "pass" if all(checks.values()) else "fail",
        "checks": checks,
        "run_id_count": len(set(run_ids)),
        "manifest_sha256_count": len(set(manifest_hashes)),
        "old_manifest_records_checked": len(old_ids),
        "reselect_performed": False,
    }


def independent_recalculation_receipt(
    all_runs: dict[str, dict[str, Any]],
    point: Mapping[str, Any],
    selection: Mapping[str, Any],
    validation: Mapping[str, Any],
    *,
    hs300: Mapping[str, float],
    equal_weight: Mapping[str, float],
    require_manifest_spotchecks: bool = True,
) -> dict[str, Any]:
    errors: list[str] = []
    independent_metrics: dict[str, dict[str, Any]] = {}
    for fold in FOLDS:
        for variant in (CONTROL_VARIANT, CANDIDATE_VARIANT):
            key = f"{variant}|{fold['id']}|2x"
            independent_metrics[key] = _independent_run_metrics(all_runs[key], hs300, equal_weight)
    fold_deltas = {
        fold["id"]: round(
            float(independent_metrics[f"{CANDIDATE_VARIANT}|{fold['id']}|2x"]["excess_hs300_annual"])
            - float(independent_metrics[f"{CONTROL_VARIANT}|{fold['id']}|2x"]["excess_hs300_annual"]),
            10,
        )
        for fold in FOLDS
    }
    mean_delta = round(float(np.mean(list(fold_deltas.values()))), 10)
    candidate_compounded = float(
        np.prod(
            [
                1.0 + float(all_runs[f"{CANDIDATE_VARIANT}|{fold['id']}|2x"]["stats"]["total_return"])
                for fold in FOLDS
            ]
        )
        - 1.0
    )
    control_compounded = float(
        np.prod(
            [
                1.0 + float(all_runs[f"{CONTROL_VARIANT}|{fold['id']}|2x"]["stats"]["total_return"])
                for fold in FOLDS
            ]
        )
        - 1.0
    )
    compounded_delta = round(candidate_compounded - control_compounded, 10)
    if not math.isclose(mean_delta, float(point["mean_incremental_excess_annual"]), rel_tol=0.0, abs_tol=1e-9):
        errors.append("mean incremental excess recomputation differs")
    if not math.isclose(compounded_delta, float(point["compounded_incremental_return"]), rel_tol=0.0, abs_tol=1e-9):
        errors.append("compounded incremental return recomputation differs")
    expected_selected = CANDIDATE_VARIANT if mean_delta > 0.0 and compounded_delta > 0.0 else None
    if expected_selected != selection.get("selected_variant"):
        errors.append("train selection recomputation differs")
    if expected_selected is None:
        expected_validation = {
            "status": "not_run",
            "validation_confirmed": False,
            "not_run_as_confirmation": True,
        }
    else:
        validation_key = f"{expected_selected}|validation|2x"
        independent_metrics[validation_key] = _independent_run_metrics(all_runs[validation_key], hs300, equal_weight)
        control_key = f"{CONTROL_VARIANT}|validation|2x"
        independent_metrics[control_key] = _independent_run_metrics(all_runs[control_key], hs300, equal_weight)
        selected_excess = float(independent_metrics[validation_key]["excess_hs300_annual"])
        control_excess = float(independent_metrics[control_key]["excess_hs300_annual"])
        confirmed = selected_excess > 0.0 and selected_excess > control_excess
        expected_validation = {
            "status": "confirmed_positive" if confirmed else "not_confirmed",
            "validation_confirmed": confirmed,
            "not_run_as_confirmation": False,
        }
    if any(validation.get(key) != value for key, value in expected_validation.items()):
        errors.append("validation confirmation recomputation differs")
    metrics_spotchecks: dict[str, bool] = {}
    for variant, window, cost in ((CONTROL_VARIANT, "f1", "2x"), (CANDIDATE_VARIANT, "f1", "2x")):
        key = f"{variant}|{window}|{cost}"
        run = all_runs[key]
        recomputed = _independent_run_metrics(run, hs300, equal_weight)
        stored = run.get("metrics") or {}
        compared = ("excess_hs300_annual", "excess_equal_weight_annual", "excess_sharpe", "returns_observations")
        metrics_spotchecks[key] = all(
            stored.get(field) == recomputed.get(field) for field in compared
        )
        if not metrics_spotchecks[key]:
            errors.append(f"metrics spotcheck differs: {key}")
    manifest_spotchecks: dict[str, bool | None] = {}
    if require_manifest_spotchecks:
        for variant, window, cost in ((CONTROL_VARIANT, "f1", "2x"), (CANDIDATE_VARIANT, "full", "2x")):
            run = all_runs[f"{variant}|{window}|{cost}"]
            key = f"{variant}|{window}|{cost}"
            manifest_path = ROOT / "data" / str(run.get("manifest_path") or "")
            if not run.get("manifest_path"):
                manifest_spotchecks[key] = False
                errors.append(f"manifest spotcheck missing path: {key}")
                continue
            if manifest_path.is_file():
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                manifest_spotchecks[key] = (
                    sha256(manifest_path) == run["manifest_sha256"]
                    and manifest.get("run_id") == run["run_id"] == (run.get("formal_evidence") or {}).get("run_id")
                    and all(_manifest_execution_checks(manifest, next(row for row in variant_specs() if row["variant"] == variant), window, cost).values())
                )
            else:
                manifest_spotchecks[key] = False
            if not manifest_spotchecks[key]:
                errors.append(f"manifest spotcheck differs: {key}")
    return {
        "status": "pass" if not errors else "fail",
        "errors": errors,
        "selection_recomputed": {
            "mean_incremental_excess_annual": round(mean_delta, 10),
            "compounded_incremental_return": round(compounded_delta, 10),
            "selected_variant": expected_selected,
        },
        "validation_recomputed": expected_validation,
        "metrics_spotchecks": metrics_spotchecks,
        "manifest_spotchecks": manifest_spotchecks,
        "independent_implementation": "runner-local formula and moving-block bootstrap",
        "reselect_performed": False,
    }

def independent_bootstrap_receipt(
    parameter_mc: Mapping[str, Any],
    all_runs: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    selected = parameter_mc.get("selected")
    if not isinstance(selected, Mapping):
        return {"status": "not_run_as_confirmation", "reason": "no_train_eligible_candidate"}
    variant = str(selected.get("variant") or selected.get("parameter"))
    expected = ((parameter_mc.get("bootstrap") or {}).get("windows") or {}).get("full_2x")
    if variant not in VARIANTS or not isinstance(expected, Mapping):
        return {"status": "fail", "errors": ["selected bootstrap receipt missing"]}
    full_index = list(OUTER_WINDOWS).index("full") + 1
    # This is an independent implementation, not a second call into the
    # shared bootstrap used to produce the published distribution.
    recomputed = _independent_bootstrap(
        all_runs[f"{variant}|full|2x"]["curve"],
        block_size=20,
        bootstrap_paths=2000,
        seed=67300 + full_index,
    )
    matches = canonical_sha256(recomputed) == canonical_sha256(expected)
    return {
        "status": "pass" if matches else "fail",
        "selected_variant": variant,
        "window": "full_2x",
        "bootstrap_paths": 2000,
        "deterministic_match": matches,
        "errors": [] if matches else ["published bootstrap recomputation differs"],
    }


def performance_analysis(all_runs: dict[str, dict[str, Any]], hs300: Mapping[str, float],
                         industries: Mapping[str, str]) -> dict[str, Any]:
    profiles: dict[str, Any] = {}
    fold_profiles: dict[str, Any] = {}
    for variant in VARIANTS:
        profiles[variant] = {
            window: {cost: r664_risk_profile(all_runs[f"{variant}|{window}|{cost}"], hs300, industries, start, end)
                     for cost in _OUTER_COSTS[window]}
            for window, (start, end) in OUTER_WINDOWS.items()
        }
        fold_profiles[variant] = {
            fold["id"]: {"2x": r664_risk_profile(all_runs[f"{variant}|{fold['id']}|2x"], hs300, industries, fold["start"], fold["end"])}
            for fold in FOLDS
        }
    relative = {
        window: {cost: base._r651()._relative_to_baseline(profiles[CANDIDATE_VARIANT][window][cost], profiles[CONTROL_VARIANT][window][cost])
                 for cost in _OUTER_COSTS[window]}
        for window in OUTER_WINDOWS
    }
    cost_stress = {
        cost: {
            "annualized_return": profiles[CANDIDATE_VARIANT]["full"][cost]["annualized_return"],
            "annualized_excess": profiles[CANDIDATE_VARIANT]["full"][cost]["annualized_excess"],
            "max_drawdown": profiles[CANDIDATE_VARIANT]["full"][cost]["max_drawdown"],
            "delta_annualized_return_vs_2x": round(float(profiles[CANDIDATE_VARIANT]["full"][cost]["annualized_return"]) - float(profiles[CANDIDATE_VARIANT]["full"]["2x"]["annualized_return"]), 10),
            "delta_annualized_excess_vs_2x": round(float(profiles[CANDIDATE_VARIANT]["full"][cost]["annualized_excess"]) - float(profiles[CANDIDATE_VARIANT]["full"]["2x"]["annualized_excess"]), 10),
        }
        for cost in _OUTER_COSTS["full"]
    }
    return {"profiles": profiles, "fold_profiles": fold_profiles, "relative_candidate_to_control": relative,
            "candidate_cost_stress": cost_stress, "diagnostic_only": True, "veto": False}


def r664_risk_profile(run: Mapping[str, Any], hs300: Mapping[str, float], industries: Mapping[str, str],
                      start: date, end: date) -> dict[str, Any]:
    return base.risk_profile(run, hs300=hs300, industries=industries, start=start, end=end)


def _train_mdd_unknown_reasons(fold_runs: Sequence[Mapping[str, Any]]) -> dict[str, str]:
    return {
        f"{fold['id']}.stats.max_drawdown": "missing_or_nonfinite"
        for fold, run in zip(FOLDS, fold_runs, strict=True)
        if _number((run.get("stats") or {}).get("max_drawdown")) is None
    }


def _standard_validation_analysis(all_runs: dict[str, dict[str, Any]], selection: dict[str, Any],
                                  validation: dict[str, Any], artifact_directory: Path | None = None) -> Any:
    selected = selection.get("selected_variant")
    if selected is None:
        bootstrap = {"status": "not_run_as_confirmation", "selected_variant": None, "reason": "no_train_eligible_candidate"}
    else:
        bootstrap = {"status": "complete", "method": "moving_block_bootstrap", "block_size": 20,
                     "bootstrap_paths": 2000, "not_gated": True, "selected_variant": selected,
                     "windows": {f"{window}_2x": bootstrap_equity_curve(all_runs[f"{selected}|{window}|2x"]["curve"],
                                                                          block_size=20, bootstrap_paths=2000, seed=67300 + index)
                                 for index, window in enumerate(OUTER_WINDOWS, start=1)}}
    points = []
    for variant in VARIANTS:
        fold_runs = [all_runs[f"{variant}|{fold['id']}|2x"] for fold in FOLDS]
        train_annual = sum(float(run["stats"]["annual_return"]) for run in fold_runs) / len(fold_runs)
        fold_mdds = [_number(run["stats"].get("max_drawdown")) for run in fold_runs]
        train_mdd = min(float(value) for value in fold_mdds if value is not None) if all(value is not None for value in fold_mdds) else None
        train_excess = sum(float(run["metrics"]["excess_hs300_annual"]) for run in fold_runs) / len(fold_runs)
        unknown_reasons = _train_mdd_unknown_reasons(fold_runs)
        points.append({
            "parameter": variant,
            "params": {"variant": variant, "top_rank": 20, "max_positions": 10, "industry_cap": 3},
            "train": {"stats": {"annual_return": train_annual, "max_drawdown": train_mdd},
                      "metrics": {"excess_hs300_annual": train_excess}, "unknown_reasons": unknown_reasons},
            "validation": base._cost_view(all_runs[f"{variant}|validation|2x"], cost="2x"),
            "recent": base._cost_view(all_runs[f"{variant}|recent|2x"], cost="2x"),
            "full": base._cost_view(all_runs[f"{variant}|full|2x"], cost="2x"),
        })
    parameter_mc = {"status": "fixed_frozen", "reason": "R673 exactly two fixed sizing variants on v0.4.4 runtime.",
                    "selection_policy": selection_protocol()["version"], "selection_protocol": selection_protocol(),
                    "selection_protocol_sha256": canonical_sha256(selection_protocol()), "recent_used_for_selection": False,
                    "grid_size": len(VARIANTS), "grid": points, "selected": selection.get("selected_point"),
                    "chart_status": "no_selected_candidate" if selected is None else "selected_candidate",
                    "constraints": {"validation_confirmed": bool(validation.get("validation_confirmed")),
                                    "validation_confirmation_status": str(validation.get("status")),
                                    "not_run_as_confirmation": bool(validation.get("not_run_as_confirmation")),
                                    "min_incremental_sharpe_not_veto": True, "uses_old_runtime_manifest": False},
                    "bootstrap": bootstrap, "artifacts": []}
    if artifact_directory is None:
        with tempfile.TemporaryDirectory(prefix="r673_parameter_plots_") as raw_dir:
            artifact_manifest, attachments = _build_parameter_validation_artifacts(parameter_mc, Path(raw_dir))
    else:
        artifact_manifest, attachments = _build_parameter_validation_artifacts(parameter_mc, Path(artifact_directory))
    parameter_mc["artifacts"] = artifact_manifest
    receipt = build_standard_validation_receipt(standard_validation_declaration()["gbm"], parameter_mc, artifacts=artifact_manifest)
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"R673 standard validation failed: {checked['errors']}")
    return receipt, parameter_mc, attachments


def _required_metric(point: Mapping[str, Any], path: Sequence[str]) -> float:
    value: Any = point
    for key in path:
        if not isinstance(value, Mapping):
            value = None
            break
        value = value.get(key)
    if value is None or isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        raise RuntimeError(f"R673 parameter artifact requires numeric {'.'.join(path)}")
    return float(value)


def _annotate_parameter_artifacts(paths: Sequence[Path], label: str) -> None:
    from PIL import Image, ImageDraw

    for path in paths:
        with Image.open(path) as image:
            rgb = image.convert("RGB")
        draw = ImageDraw.Draw(rgb)
        _width, height = rgb.size
        draw.rectangle((14, height - 34, 860, height - 8), fill="white")
        draw.text((18, height - 30), label, fill=(180, 30, 30))
        rgb.save(path, format="PNG")


def _parameter_display_points(points: Sequence[Mapping[str, Any]]) -> tuple[list[dict[str, Any]], bool]:
    display_points = copy.deepcopy(list(points))
    risk_unknown = False
    for point in display_points:
        train = point.setdefault("train", {})
        stats = train.setdefault("stats", {})
        if _number(stats.get("max_drawdown")) is None:
            stats["max_drawdown"] = 0.0
            risk_unknown = True
    return display_points, risk_unknown


def _build_parameter_validation_artifacts(parameter_mc: dict[str, Any], output_directory: Path) -> tuple[list[dict[str, str]], list[tuple[str, bytes]]]:
    points = parameter_mc.get("grid") or []
    if not points:
        raise RuntimeError("R673 parameter artifacts require non-empty grid")
    for point in points:
        for path in (("train", "stats", "annual_return"), ("validation", "stats", "annual_return")):
            _required_metric(point, path)
    output = Path(output_directory)
    display_points, risk_unknown = _parameter_display_points(points)
    built = build_standard_parameter_artifacts({"points": display_points, "bootstrap": parameter_mc.get("bootstrap") or {}},
                                               output, prefix="r673_runtime_score_weight")
    if len(built) != 3:
        raise RuntimeError("R673 requires exactly three parameter PNGs")
    paths = [output / str(item["path"]) for item in built]
    if any(not path.is_file() or path.stat().st_size == 0 for path in paths):
        raise RuntimeError("R673 parameter artifact missing or empty")
    if risk_unknown:
        _annotate_parameter_artifacts(paths, "risk unknown: MDD display 0 placeholder; risk is not zero-filled")
    elif parameter_mc.get("selected") is None:
        base._annotate_no_selected_candidate(paths)
    manifest = [{"kind": str(item["kind"]), "path": path.name, "sha256": sha256(path)} for item, path in zip(built, paths, strict=True)]
    attachments = [(str(item["path"]), path.read_bytes()) for item, path in zip(manifest, paths, strict=True)]
    return manifest, attachments


def scientific_design() -> dict[str, Any]:
    return {
        "research_id": RESEARCH_ID,
        "question": "On current v0.4.4 runtime, does native score_weight improve net return and risk compensation versus a new equal control using the same fixed K7 score?",
        "hypothesis": "A low-score underweight tilt may improve return only if lower-K7 slots are disproportionately harmful; old runtime manifests cannot be used as the current control.",
        "control_variant": CONTROL_VARIANT,
        "candidate_variant": CANDIDATE_VARIANT,
        "fixed_universe": {"count": 283, "selected_symbols_sha256": FIXED_SYMBOLS_SHA256, "historical_pit_claim": False},
        "score_field": SCORE_FIELD,
        "score_full_sha256": BASELINE_SCORE_SHA256,
        "score_weight_semantics": selection_protocol()["score_weight_semantics"],
        "execution": FROZEN_EXECUTION,
        "run_budget": run_plan()["counts"],
        "selection": selection_protocol(),
        "standard_validation": standard_validation_declaration(),
        "data_policy": {"cutoff": str(base.CUTOFF), "local_only": True, "network": False, "schedule": False,
                        "uses_old_runtime_manifest": False, "active_version": None},
    }


def _preregistration_payload(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    loaded = _load_prepared(root)
    current_runtime = loaded["current_runtime_binding"]
    hashes = dict(loaded["input_hashes"])
    for key in [key for key in hashes if key.startswith("runtime_")]:
        del hashes[key]
    for relative, digest in current_runtime["files"].items():
        hashes["runtime_" + relative.replace("/", "_").replace(".", "_")] = digest
    hashes.update({
        "runtime_code_sha256": current_runtime["code_sha256"],
        "r657a_published_runtime_code_sha256": OLD_RUNTIME_CODE_SHA256,
        "tivelo_legacy_simulator_sha256": current_runtime["score_weight_implementation"]["sha256"],
        "fixed_universe_symbols_sha256": loaded["universe"]["selected_symbols_sha256"],
        "r672_result_sha256": verify_sidecar(ROOT / "data/factor_research/research/r672_skew_reserve_increment_result.json"),
        "r673_spec_sha256": sha256(SPEC_PATH),
        "r673_plan_sha256": sha256(PLAN_PATH),
        "r673_test_sha256": sha256(ROOT / "backend/tests/test_research_r673_runtime_score_weight.py"),
        "r673_runner_sha256": sha256(Path(__file__).resolve()),
        "r673_run_plan_sha256": canonical_sha256(run_plan()),
        "r673_selection_protocol_sha256": canonical_sha256(selection_protocol()),
        "r673_scientific_design_sha256": canonical_sha256(scientific_design()),
    })
    gate = {
        "selection_protocol": selection_protocol(),
        "selection_protocol_sha256": canonical_sha256(selection_protocol()),
        "selection_scope": "train_only",
        "validation_used_for_selection": False,
        "recent_used_for_selection": False,
        "uses_old_runtime_manifest": False,
        "formal_chain": {"new_runs": 24, "reuse": 0, "entrypoint": "StrategyBacktestService.run_with_evidence",
                         "guard": "require_formal_evidence", "runtime_code_sha256_required": current_runtime["code_sha256"]},
        "score_integrity": {"source_score_exact_checks": loaded["source_score_checks"],
                            "published_runtime_receipt": loaded["runtime_receipt"],
                           "published_runtime_binding": loaded["published_runtime_binding"]},
        "known_limits": known_limits(),
    }
    sample = {
        "pit_end": str(base.CUTOFF),
        "symbols": 283,
        "fixed_universe_symbols_sha256": FIXED_SYMBOLS_SHA256,
        "current_members_sha256": loaded["input_hashes"]["current_members"],
        "historical_pit_claim": False,
        "survivorship_bias": "acknowledged",
        "runtime_rebase": True,
        "old_runtime_manifest_reused": False,
        "windows": {window: {"start": str(spec["start"]), "end": str(spec["end"])} for window, spec in ALL_WINDOWS.items()},
    }
    return ResearchPreregistration.model_validate({
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": scientific_design()["question"],
        "hypothesis": scientific_design()["hypothesis"],
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "data_source": "project_local_fixed_283_K7_v044_runtime_cutoff_2026_11_05_no_network",
        "input_hashes": hashes,
        "parameters": {**scientific_design(), "selection_protocol": selection_protocol(),
                       "selection_protocol_sha256": canonical_sha256(selection_protocol()),
                       "bound_research_helpers": {
                           "scripts/research_r673_runtime_score_weight.py": {"owner_research_id": RESEARCH_ID, "role": "R673 runner", "sha256": sha256(ROOT / RUNNER)},
                           "scripts/research_r657a_k6_cash_quality.py": {"owner_research_id": RESEARCH_ID, "role": "fixed K7 score loader", "sha256": sha256(ROOT / "scripts/research_r657a_k6_cash_quality.py")},
                           "scripts/research_r661a_full_library_incremental_screen.py": {"owner_research_id": RESEARCH_ID, "role": "published runtime receipt context", "sha256": sha256(ROOT / "scripts/research_r661a_full_library_incremental_screen.py")},
                           "scripts/research_r533_core_formal_portfolio.py": {"owner_research_id": RESEARCH_ID, "role": "shared formal config builder", "sha256": sha256(ROOT / "scripts/research_r533_core_formal_portfolio.py")},
                           "scripts/research_r664_factor_reuse.py": {"owner_research_id": RESEARCH_ID, "role": "shared risk and return helpers", "sha256": sha256(ROOT / "scripts/research_r664_factor_reuse.py")},
                       },
                       "portfolio_binding_required": True,
                       "runtime_code_binding": current_runtime,
                       "published_runtime_receipt": loaded["runtime_receipt"],
                       "prepared_matrix_binding": {"windows": loaded["prepared_matrix"], "score_binding": loaded["score_binding"]},
                       "score_field": SCORE_FIELD, "score_full_sha256": BASELINE_SCORE_SHA256,
                       "output_policy": output_policy()},
        "sample": sample,
        "execution": {"matching": "open_t+1", "cost_multiplier": 2, "cost_stress_multiplier": 3,
                      "cost_warning_multiplier": 5, "leverage": "none", "max_exposure_pct": 1.0},
        "gates": gate,
        "falsification_checks": [
            "equal is a new v0.4.4 control; no old runtime manifest is reused",
            "score_weight and equal use identical fixed K7 score, fixed 283, windows and execution constraints",
            "old score digests remain exact while current runtime is independently bound",
            "mean and compounded positive train incremental return are the only return eligibility gates",
            "min-fold Sharpe, monthly return, single-window MDD, bootstrap and concentration cannot veto",
            "validation requires selected absolute excess and increment both positive",
            "no active version, orders, paper targets, network collection or scheduled tasks",
        ],
        "output_policy": output_policy(),
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }).model_dump(mode="json")


def known_limits() -> list[str]:
    return [
        "R673 diagnostic_simulation uses a fixed current 283-symbol pool; historical_pit_claim=false and survivorship bias remain.",
        "v0.4.4 runtime supersedes the old R659A/K7 runtime; old manifests are not reused as the current control.",
        "score_weight is native normalized weighting with a per-position cap; it cannot lever or exceed max exposure.",
        "Only equal and score_weight are tested; no sizing strength, position count, industry cap, stop or hold grid.",
        "Old R657A runtime receipt bypasses only the historical workspace gate; all seven score arrays remain exact-match.",
        "Backend runtime manifests and the Tivelo score_weight implementation are bound together in the R673 preregistration/result; each run repeats the package hash.",
        "No forward OOS, active version, orders, paper targets, production enablement, network collection or scheduled task.",
    ]


def _public_run(run: Mapping[str, Any]) -> dict[str, Any]:
    payload = base._public_run(dict(run))
    payload["score_weight_implementation"] = run.get("score_weight_implementation")
    return payload


def _render_markdown(result: Mapping[str, Any]) -> str:
    metrics = result["metrics"]
    selection = metrics["selection"]
    profile = metrics["risk_return"]["profiles"]
    rows = []
    for variant in VARIANTS:
        p = profile[variant]["full"]["2x"]
        rows.append(f"| {variant} | {p['annualized_return']:.4f} | {p['annualized_excess']:.4f} | {p['sharpe']:.4f} | {p['excess_sharpe']:.4f} | {p['max_drawdown']:.4f} |")
    return "\n".join([
        "# R673 v0.4.4 K7 score_weight 执行诊断", "",
        f"- 结论：`{result['conclusion']}`；不是生产 alpha，不启用版本。",
        f"- train winner：`{selection['selected_variant']}`；validation：`{metrics['validation_confirmation']['status']}`。",
        "- 24 条新正式回测，不复用旧 runtime manifest；固定 283、截止 2026-11-05。",
        "- score_weight 是高 score 保持满额、低 score 减仓的原生倾斜，不是杠杆。", "",
        "| variant | full 2x 年化收益 | full 2x 年化超额 | Sharpe | excess Sharpe | MDD |",
        "| --- | ---: | ---: | ---: | ---: | ---: |", *rows, "",
        "## 限制", *[f"- {item}" for item in result["known_limits"]],
    ]) + "\n"


def _publish_with_retry(*, result: ResearchResultEnvelope, markdown: str, attachments: list[tuple[str, bytes]]) -> Any:
    if not attachments:
        raise RuntimeError("R673 publication requires parameter artifacts")
    for attempt in range(10):
        try:
            return publish_research_artifacts(ROOT / "data", preregistration_path=PREREG_PATH, result=result,
                                              markdown=markdown, operation="r673_runtime_score_weight_published", attachments=attachments)
        except FileLockUnavailableError:
            if attempt == 9:
                raise
            time.sleep(min(30, 5 * (attempt + 1)))
    raise RuntimeError("unreachable")


def _attempt(exc: BaseException, *, prereg_sha: str, observed: list[dict[str, Any]], run_plan_sha: str, statistics_computed: bool) -> None:
    payload = {"research_id": RESEARCH_ID, "status": "attempt_1_failed_before_result_publication",
               "error_type": type(exc).__name__, "error": str(exc), "preregistration_sha256": prereg_sha,
               "runner_sha256": sha256(Path(__file__).resolve()), "run_plan_sha256": run_plan_sha,
               "observed_manifests": observed, "statistics_computed": statistics_computed,
               "impact": {"result_published": False}, "created_at": datetime.now().astimezone().isoformat(timespec="seconds")}
    raw = (json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
    base._write_immutable(ATTEMPT_PATH, raw)


def dry_diagnostic() -> dict[str, Any]:
    return {"research_id": RESEARCH_ID, "research_type": RESEARCH_TYPE, "status": "design_only_no_portfolio_returns",
            "design": scientific_design(), "counts": run_plan()["counts"], "output_policy": output_policy()}


def binding_summary(root: Path | None = None) -> dict[str, Any]:
    loaded = _load_prepared(root or ROOT)
    return {"research_id": RESEARCH_ID, "status": "binding_only_no_portfolio_returns",
            "universe": {"count": loaded["universe"]["summary"]["selected_count"], "symbols_sha256": loaded["universe"]["selected_symbols_sha256"]},
            "runtime_receipt": loaded["runtime_receipt"], "current_runtime": loaded["current_runtime_binding"],
            "score_checks_exact": all(item["exact_match"] for rows in loaded["source_score_checks"].values() for item in rows.values()),
            "prepared_matrix": loaded["prepared_matrix"], "counts": run_plan()["counts"], "output_policy": output_policy()}


def freeze_preregistration(root: Path | None = None) -> Path:
    payload = _preregistration_payload(root)
    raw = (json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
    base._write_immutable(PREREG_PATH, raw)
    return PREREG_PATH


def _verify_binding(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    if root != ROOT:
        raise ValueError("R673 frozen study must run against repository root")
    prereg_sha = verify_sidecar(PREREG_PATH)
    frozen = ResearchPreregistration.model_validate_json(PREREG_PATH.read_bytes())
    if frozen.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R673 runner changed after preregistration")
    expected = ResearchPreregistration.model_validate(_preregistration_payload(ROOT))
    for field in ("input_hashes", "parameters", "sample", "execution", "gates", "falsification_checks"):
        if frozen.model_dump(mode="json")[field] != expected.model_dump(mode="json")[field]:
            raise RuntimeError(f"R673 frozen {field} changed")
    return {"preregistration": frozen, "preregistration_sha256": prereg_sha}


def preflight(root: Path | None = None) -> dict[str, Any]:
    binding = _verify_binding(root or ROOT)
    loaded = _load_prepared(root or ROOT)
    checks = {
        "counts_24_0": run_plan()["counts"]["new"] == 24 and run_plan()["counts"]["reuse"] == 0,
        "fixed_283": loaded["universe"]["summary"]["selected_count"] == 283,
        "fixed_symbols_hash": loaded["universe"]["selected_symbols_sha256"] == FIXED_SYMBOLS_SHA256,
        "score_exact": all(item["exact_match"] for rows in loaded["source_score_checks"].values() for item in rows.values()),
        "old_runtime_receipt_used": loaded["runtime_receipt"]["published_receipt_used"] is True,
        "old_runtime_digest_exact": loaded["published_runtime_binding"].get("code_sha256") == OLD_RUNTIME_CODE_SHA256,
        "score_weight_implementation_exact": (
            loaded["current_runtime_binding"]["score_weight_implementation"]["sha256"]
            == sha256(ROOT / SCORE_WEIGHT_IMPLEMENTATION)
        ),
        "equal_signature": loaded["prepared_by_window"]["f1"].signature == loaded["service"]._matrix_prepare_signature(_config_for(loaded, CONTROL_VARIANT, "f1", "2x")),
        "score_weight_signature": loaded["prepared_by_window"]["f1"].signature == loaded["service"]._matrix_prepare_signature(_config_for(loaded, CANDIDATE_VARIANT, "f1", "2x")),
        "no_active": output_policy()["active_version"] is None,
    }
    if not all(checks.values()):
        raise RuntimeError(f"R673 preflight failed: {[key for key, value in checks.items() if not value]}")
    return {"research_id": RESEARCH_ID, "status": "pass", "preregistration_sha256": binding["preregistration_sha256"],
            "checks": checks, "runtime_code_sha256": loaded["current_runtime_binding"]["code_sha256"],
            "score_weight_implementation": loaded["current_runtime_binding"]["score_weight_implementation"],
            "counts": run_plan()["counts"]}


def run_study(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    if RESULT_PATH.exists() or MARKDOWN_PATH.exists() or ATTEMPT_PATH.exists():
        raise FileExistsError("R673 result or attempt already exists")
    binding = _verify_binding(root)
    loaded = _load_prepared(root)
    observed: list[dict[str, Any]] = []
    statistics_computed = False
    try:
        checks = preflight(root)
        hs300 = base._r644()._r554()._load_hs300_returns(loaded["service"])
        equal_weight = base._r644()._r554()._load_equal_weight_returns(loaded["candidate_panel"])
        runs: dict[str, dict[str, Any]] = {}
        for row in run_plan()["new_runs"]:
            run = _run_formal(loaded, variant=row["variant"], window=row["window"], cost=row["cost"],
                              observed_manifests=observed, runtime_binding=loaded["current_runtime_binding"],
                              hs300=hs300, equal_weight=equal_weight)
            runs[f"{row['variant']}|{row['window']}|{row['cost']}"] = run
        statistics_computed = True
        if len(runs) != 24 or set(runs) != {f"{row['variant']}|{row['window']}|{row['cost']}" for row in run_plan()["new_runs"]}:
            raise RuntimeError("R673 run grid incomplete")
        manifest_uniqueness = manifest_uniqueness_receipt(runs, loaded)
        if manifest_uniqueness["status"] != "pass":
            raise RuntimeError(f"R673 manifest uniqueness gate failed: {manifest_uniqueness['checks']}")
        point = _aggregate_fold_point(runs)
        selection = select_score_weight_increment(point)
        validation = validation_confirmation(selection, runs)
        selection["validation_confirmation"] = validation
        independent = independent_recalculation_receipt(
            runs,
            point,
            selection,
            validation,
            hs300=hs300,
            equal_weight=equal_weight,
        )
        if independent["status"] != "pass":
            raise RuntimeError(f"R673 independent selection/metrics recalculation failed: {independent['errors']}")
        performance = performance_analysis(runs, hs300, loaded["runtime_fixed"]["industries"])
        standard_validation, parameter_mc, attachments = _standard_validation_analysis(runs, selection, validation)
        bootstrap_recalculation = independent_bootstrap_receipt(parameter_mc, runs)
        if bootstrap_recalculation["status"] == "fail":
            raise RuntimeError(
                "R673 independent bootstrap recalculation failed: "
                f"{bootstrap_recalculation['errors']}"
            )
        independent["bootstrap"] = bootstrap_recalculation
        if sha256(ROOT / SCORE_WEIGHT_IMPLEMENTATION) != loaded["current_runtime_binding"]["score_weight_implementation"]["sha256"]:
            raise RuntimeError("R673 score_weight implementation changed before publication")
        if current_runtime_binding()["code_sha256"] != loaded["current_runtime_binding"]["code_sha256"]:
            raise RuntimeError("R673 backend runtime changed before publication")
        conclusion = result_conclusion(validation)
        gate_results = {
            "new_formal_run_count": 24, "reused_old_runtime_run_count": 0, "published_evidence_records": 24,
            "selected_variant": selection["selected_variant"], "selection_eligible": selection["selection_eligible"],
            "validation_confirmation_status": validation["status"], "validation_confirmed": validation["validation_confirmed"],
            "not_run_as_confirmation": validation["not_run_as_confirmation"], "active_version": None,
            "runtime_code_sha256": loaded["current_runtime_binding"]["code_sha256"],
            "score_weight_implementation_sha256": loaded["current_runtime_binding"]["score_weight_implementation"]["sha256"],
            "old_score_integrity_exact": checks["score_exact"], "fixed_symbols_sha256": FIXED_SYMBOLS_SHA256,
            "standard_validation_artifact_count": len(parameter_mc["artifacts"]), "all_variants_preserved": True,
            "independent_recalculation_pass": independent["status"] == "pass",
            "independent_bootstrap_status": bootstrap_recalculation["status"],
            "manifest_uniqueness_pass": manifest_uniqueness["status"] == "pass",
            "unique_new_run_ids": manifest_uniqueness["run_id_count"],
            "unique_new_manifest_sha256": manifest_uniqueness["manifest_sha256_count"],
        }
        metrics = {"design": scientific_design(), "runtime_receipt": loaded["runtime_receipt"],
                   "current_runtime_binding": loaded["current_runtime_binding"],
                   "runtime_used_old_manifest": False, "selection": selection, "validation_confirmation": validation,
                   "risk_return": performance, "standard_validation": standard_validation, "parameter_mc": parameter_mc,
                   "independent_recalculation": independent, "manifest_uniqueness": manifest_uniqueness,
                   "run_budget": run_plan()["counts"], "runs": [_public_run(runs[key]) for key in sorted(runs)]}
        result_payload = {
            "schema_version": 1, "research_id": RESEARCH_ID, "research_type": RESEARCH_TYPE, "runner": RUNNER,
            "runner_sha256": sha256(Path(__file__).resolve()), "preregistration_sha256": binding["preregistration_sha256"],
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"), "conclusion": conclusion,
            "gate_results": gate_results, "metrics": metrics,
            "source_result_hashes": [
                verify_sidecar(ROOT / "data/factor_research/research/r657a_k6_cash_quality_result.json"),
                verify_sidecar(ROOT / "data/factor_research/research/r661a_full_library_incremental_screen_result.json"),
                verify_sidecar(ROOT / "data/factor_research/research/r672_skew_reserve_increment_result.json"),
            ],
            "formal_evidence": "mixed", "known_limits": known_limits(),
            "negative_knowledge": ["Old runtime manifests are not a current control.", "No winner would stop score-weight sizing expansion."],
            "output_policy": output_policy(),
        }
        result_payload["formal_evidence"] = None
        result = ResearchResultEnvelope.model_validate(result_payload)
        markdown = _render_markdown(result.model_dump(mode="json"))
        published = _publish_with_retry(result=result, markdown=markdown, attachments=attachments)
        return {**result.model_dump(mode="json"), "published": {"result_path": str(published.result_path.relative_to(ROOT)),
                                                                   "result_sha256": published.result_sha256,
                                                                   "markdown_path": str(published.markdown_path.relative_to(ROOT)),
                                                                   "markdown_sha256": published.markdown_sha256,
                                                                   "ledger_record_id": published.ledger_record_id}}
    except BaseException as exc:
        if not RESULT_PATH.exists() and not ATTEMPT_PATH.exists():
            _attempt(exc, prereg_sha=binding["preregistration_sha256"], observed=observed,
                     run_plan_sha=canonical_sha256(run_plan()), statistics_computed=statistics_computed)
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--design-check", action="store_true")
    parser.add_argument("--binding-summary", action="store_true")
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--run", action="store_true")
    args = parser.parse_args(argv)
    if args.design_check:
        print(json.dumps(dry_diagnostic(), ensure_ascii=False, indent=2))
    elif args.binding_summary:
        print(json.dumps(binding_summary(), ensure_ascii=False, indent=2, default=str))
    elif args.freeze_preregistration:
        print(freeze_preregistration())
    elif args.preflight:
        print(json.dumps(preflight(), ensure_ascii=False, indent=2))
    elif args.run:
        print(json.dumps(run_study(), ensure_ascii=False, indent=2))
    else:
        parser.error("only --design-check is allowed before independent review and freezing")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
