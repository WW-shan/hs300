#!/usr/bin/env python3
"""R674: fixed K7 equal p10/c3 stop-loss ablation on the v0.4.4 runtime."""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import sys
from collections.abc import Mapping
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np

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
from app.factor_research.standard_parameter_mc import (  # noqa: E402
    bootstrap_equity_curve,
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)

RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_ID = "R674"
RUNNER = "scripts/research_r674_k7_no_stop_ablation.py"
RESEARCH_PREREGISTRATION = "data/factor_research/research/r674_k7_no_stop_ablation_preregistration.json"
PREREG_PATH = ROOT / RESEARCH_PREREGISTRATION
RESULT_PATH = ROOT / "data/factor_research/research/r674_k7_no_stop_ablation_result.json"
MARKDOWN_PATH = RESULT_PATH.with_suffix(".md")
ATTEMPT_PATH = RESULT_PATH.with_name("r674_k7_no_stop_ablation_attempt.json")
SPEC_PATH = ROOT / "docs/superpowers/specs/2026-12-12-r674-k7-no-stop-ablation.md"
PLAN_PATH = ROOT / "docs/superpowers/plans/2026-12-12-r674-k7-no-stop-ablation.md"
CANDIDATE_VARIANT = "k7_equal_nostop_p10_c3_v044"
CONTROL_VARIANT = base.CONTROL_VARIANT
VARIANTS = (CONTROL_VARIANT, CANDIDATE_VARIANT)
FOLDS = base.FOLDS
OUTER_WINDOWS = base.OUTER_WINDOWS
ALL_WINDOWS = base.ALL_WINDOWS
_OUTER_COSTS = base._OUTER_COSTS
_COST_PROFILES = base._COST_PROFILES
_RUN_ID_RE = base._RUN_ID_RE
_SHA_RE = base._SHA_RE


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def canonical_sha256(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def output_policy() -> dict[str, Any]:
    return base.output_policy()


def candidate_spec() -> dict[str, Any]:
    return {
        "variant": CANDIDATE_VARIANT,
        "position_sizing": "equal",
        "score_field": base.SCORE_FIELD,
        "top_rank": 20,
        "max_positions": 10,
        "industry_cap": 3,
        "max_hold_days": 60,
        "stop_loss": None,
        "trailing_stop": None,
        "matching": "open_t+1",
        "max_exposure_pct": 1.0,
        "leverage": "none",
    }


def control_spec() -> dict[str, Any]:
    return {
        **candidate_spec(),
        "variant": CONTROL_VARIANT,
        "stop_loss": -0.12,
        "role": "R673 equal control replay",
    }


def run_plan() -> dict[str, Any]:
    new_runs: list[dict[str, Any]] = []
    reuse_runs: list[dict[str, Any]] = []
    for row in base.run_plan()["new_runs"]:
        if row["variant"] != base.CONTROL_VARIANT:
            continue
        new_runs.append({**row, "variant": CANDIDATE_VARIANT, "role": "candidate_formal"})
        reuse_runs.append({**row, "variant": CONTROL_VARIANT, "role": "control_manifest_replay"})
    counts = {
        "new": len(new_runs),
        "reuse": len(reuse_runs),
        "total": len(new_runs) + len(reuse_runs),
        "per_variant": {variant: 12 for variant in VARIANTS},
    }
    expected = {"new": 12, "reuse": 12, "total": 24, "per_variant": {variant: 12 for variant in VARIANTS}}
    if counts != expected:
        raise RuntimeError(f"R674 run budget changed: {counts}")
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
        "version": "r674_no_stop_return_first_v1",
        "selection_scope": "train_f1_f2_f3_2x_candidate_minus_R673_equal_control",
        "eligibility": {
            "mean_incremental_excess_annual": ">0",
            "compounded_incremental_return": ">0",
            "missing": "ineligible_not_zero",
        },
        "risk_missing_policy": "disclosed_unknown_no_veto",
        "min_incremental_sharpe_role": "disclosure_only_no_veto",
        "risk_dimensions": ["mean_incremental_sharpe", "min_incremental_sharpe", "worst_fold_max_drawdown"],
        "validation_policy": "selected_absolute_excess_and_candidate_minus_control_positive",
        "validation_used_for_selection": False,
        "recent_used_for_selection": False,
        "only_frozen_difference": "stop_loss -0.12 -> None",
    }


def _number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def select_no_stop_increment(point: Mapping[str, Any]) -> dict[str, Any]:
    copied = copy.deepcopy(dict(point))
    copied["variant"] = str(copied.get("variant") or CANDIDATE_VARIANT)
    copied["parameter"] = copied["variant"]
    if copied["variant"] != CANDIDATE_VARIANT:
        raise ValueError("R674 selection only accepts the fixed no-stop candidate")
    reasons: list[str] = []
    mean = _number(copied.get("mean_incremental_excess_annual"))
    compounded = _number(copied.get("compounded_incremental_return"))
    if mean is None or mean <= 0.0:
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
        "no_winner_reason": None if eligible else "no_stop_failed_positive_train_increment_eligibility",
        "selection_policy": selection_protocol()["version"],
        "selection_protocol_sha256": canonical_sha256(selection_protocol()),
        "risk_unknowns": risk_unknowns,
        "min_incremental_sharpe_role": "disclosure_only_no_veto",
    }


def validation_confirmation(selection: Mapping[str, Any], all_runs: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    selected = selection.get("selected_variant")
    if selected is None:
        return {"selected_variant": None, "validation_confirmed": False, "not_run_as_confirmation": True, "status": "not_run", "reselect_performed": False}
    selected_excess = _number(all_runs[f"{selected}|validation|2x"]["metrics"]["excess_hs300_annual"])
    control_excess = _number(all_runs[f"{CONTROL_VARIANT}|validation|2x"]["metrics"]["excess_hs300_annual"])
    if selected_excess is None or control_excess is None:
        raise RuntimeError("R674 validation excess is missing or non-finite")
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
    }


def result_conclusion(validation: Mapping[str, Any]) -> str:
    del validation
    return "diagnostic_only"


def _config_for(loaded: Mapping[str, Any], window: str, cost: str) -> Any:
    config = base._config_for(loaded, CONTROL_VARIANT, window, cost)
    config.overrides = {**(config.overrides or {}), "stop_loss": None}
    config.position_sizing = "equal"
    config.position_policy = None
    config.position_policy_params = None
    config.max_exposure_pct = 1.0
    config.hs300 = False
    return config


def _prepare_for_candidate(loaded: Mapping[str, Any], window: str, config: Any) -> Any:
    service = loaded["service"]
    base_prepared = loaded["prepared_by_window"][window]
    signature = service._matrix_prepare_signature(config)
    if base_prepared.signature == signature:
        return base_prepared
    prepared = service.prepare_matrix_optimization([config], market_data_override=base_prepared.market_data)
    if prepared.signature != signature:
        raise RuntimeError(f"R674:{window}: candidate prepared signature mismatch")
    if str(prepared.load_end) > str(base.base.CUTOFF):
        raise RuntimeError(f"R674:{window}: candidate prepared exceeds cutoff")
    r630 = shared._r644()._r630()
    preview = r630._prepared_preview(prepared)
    base_preview = r630._prepared_preview(base_prepared)
    if preview["symbols"] != 283 or preview["symbols_sha256"] != base_preview["symbols_sha256"]:
        raise RuntimeError(f"R674:{window}: candidate fixed universe changed")
    if preview["dates_sha256"] != base_preview["dates_sha256"] or preview["close_sha256"] != base_preview["close_sha256"]:
        raise RuntimeError(f"R674:{window}: candidate matrix axis/close changed")
    if r630.array_digest(prepared.market_data.fields[base.SCORE_FIELD]) != r630.array_digest(base_prepared.market_data.fields[base.SCORE_FIELD]):
        raise RuntimeError(f"R674:{window}: candidate score changed")
    return prepared


def prepare_candidate_bindings(loaded: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    output: dict[str, dict[str, Any]] = {}
    for row in run_plan()["new_runs"]:
        key = f"{row['variant']}|{row['window']}|{row['cost']}"
        config = _config_for(loaded, str(row["window"]), str(row["cost"]))
        prepared = _prepare_for_candidate(loaded, str(row["window"]), config)
        output[key] = {
            "config": config,
            "prepared": prepared,
            "config_signature": loaded["service"]._matrix_prepare_signature(config),
            "prepared_signature": prepared.signature,
        }
    if len(output) != 12:
        raise RuntimeError("R674 candidate prepared grid is incomplete")
    return output


def _config_checks(config: Any, prepared: Any, window: str, cost: str, service: Any) -> dict[str, bool]:
    fold = next((row for row in FOLDS if row["id"] == window), None)
    start, end = (fold["start"], fold["end"]) if fold else OUTER_WINDOWS[window]
    params = config.params or {}
    overrides = config.overrides or {}
    return {
        "window_start": config.start == start,
        "window_end": config.end == end,
        "position_sizing": config.position_sizing == "equal",
        "score_field": params.get("scoring") == {base.SCORE_FIELD: 1.0},
        "score_direction_high": (params.get("directions") or {}).get(base.SCORE_FIELD) == "high",
        "top_rank": params.get("top_rank") == 20,
        "max_positions": config.max_positions == 10,
        "industry_cap": params.get("max_industry_positions") == 3,
        "max_hold_days": overrides.get("max_hold_days") == 60,
        "stop_loss_none": overrides.get("stop_loss") is None,
        "trailing_stop_none": overrides.get("trailing_stop") is None,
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
    start, end = (fold["start"], fold["end"]) if fold else OUTER_WINDOWS[window]
    return {
        "window_start": config.get("start") == str(start),
        "window_end": config.get("end") == str(end),
        "position_sizing": config.get("position_sizing") == "equal",
        "score_field": params.get("scoring") == {base.SCORE_FIELD: 1.0},
        "score_direction_high": (params.get("directions") or {}).get(base.SCORE_FIELD) == "high",
        "top_rank": params.get("top_rank") == 20,
        "max_positions": config.get("max_positions") == 10,
        "industry_cap": params.get("max_industry_positions") == 3,
        "max_hold_days": overrides.get("max_hold_days") == 60,
        "stop_loss_none": "stop_loss" in overrides and overrides.get("stop_loss") is None,
        "trailing_stop_none": "trailing_stop" in overrides and overrides.get("trailing_stop") is None,
        "matching_open_t1": config.get("matching") == config.get("entry_fill") == config.get("exit_fill") == "open_t+1",
        "max_exposure": base.base._float_matches(config.get("max_exposure_pct"), 1.0),
        "hs300_false": config.get("hs300") is False,
        "no_policy": config.get("position_policy") is None and config.get("position_policy_params") is None,
        **{field: base.base._float_matches(config.get(field), expected) for field, expected in _COST_PROFILES[cost].items()},
    }


def _formal_run(binding: Mapping[str, Any], row: Mapping[str, Any], prepared_binding: Mapping[str, Any]) -> dict[str, Any]:
    label = f"r674_{row['variant']}_{row['window']}_{row['cost']}"
    config = prepared_binding["config"]
    prepared = prepared_binding["prepared"]
    checks = _config_checks(config, prepared, str(row["window"]), str(row["cost"]), binding["service"])
    if not all(checks.values()):
        raise RuntimeError(f"R674:{label}: typed config failed: {checks}")
    result = binding["service"].run_with_evidence(config, prepared=prepared)
    if result.error:
        raise RuntimeError(f"R674:{label}: {result.error}")
    base._require_formal_stats(getattr(result, "stats", None) or {}, label=label)
    formal = require_formal_evidence(result, label=f"R674:{label}")["formal_status"]
    manifest_path = str(formal.get("manifest_path") or "")
    manifest_file = Path(binding["root"]) / "data" / manifest_path
    if not manifest_path.startswith("backtest_runs/") or not manifest_file.is_file():
        raise RuntimeError(f"R674:{label}: manifest missing")
    manifest_sha = sha256(manifest_file)
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    if manifest_sha != formal.get("manifest_sha256") or manifest.get("run_id") != formal.get("run_id"):
        raise RuntimeError(f"R674:{label}: manifest identity mismatch")
    if not _RUN_ID_RE.fullmatch(str(formal.get("run_id") or "")) or not _SHA_RE.fullmatch(manifest_sha):
        raise RuntimeError(f"R674:{label}: malformed manifest identity")
    if ((manifest.get("persistence") or {}).get("status") != "saved"
            or (manifest.get("lookahead") or {}).get("status") != "passed"
            or (manifest.get("execution_timing") or {}).get("status") != "passed"):
        raise RuntimeError(f"R674:{label}: formal status failed")
    manifest_runtime = manifest.get("runtime") or {}
    runtime_binding = binding["current_runtime_binding"]
    if manifest_runtime.get("code_sha256") != runtime_binding["code_sha256"] or manifest_runtime.get("code_files") != runtime_binding["files"]:
        raise RuntimeError(f"R674:{label}: runtime differs")
    for field in ("application", "python", "polars", "numpy"):
        if manifest_runtime.get(field) != runtime_binding.get(field):
            raise RuntimeError(f"R674:{label}: runtime {field} differs")
    manifest_checks = _manifest_checks(manifest, str(row["window"]), str(row["cost"]))
    if not all(manifest_checks.values()):
        raise RuntimeError(f"R674:{label}: manifest config failed: {manifest_checks}")
    stats = binding["p5"]._select_stats(result.stats)
    summary_checks = base._manifest_result_checks(manifest, stats)
    if not all(summary_checks.values()):
        raise RuntimeError(f"R674:{label}: manifest summary failed: {summary_checks}")
    trades = [trade if isinstance(trade, dict) else binding["service"]._trade_to_dict(trade) for trade in result.trades]
    if any(str(trade.get("exit_reason") or "") == "stop_loss" for trade in trades):
        raise RuntimeError(f"R674:{label}: stop_loss exits present")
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
        "source": "R674 candidate formal no-stop run",
    }
    run["metrics"] = shared._r644()._r630()._run_metrics(run, binding["hs300"], binding["equal_weight"])
    return run


def _window_bounds(record: Mapping[str, Any]) -> tuple[date, date]:
    window = str(record["window"])
    fold = next((row for row in FOLDS if row["id"] == window), None)
    if fold is not None:
        return fold["start"], fold["end"]
    return OUTER_WINDOWS[window]


def control_records(root: Path | None = None) -> list[dict[str, Any]]:
    original = recovery.original_attempt(root or ROOT)
    records = [row for row in original["records"] if row["variant"] == CONTROL_VARIANT]
    if len(records) != 12:
        raise RuntimeError(f"R674 control record count changed: {len(records)}")
    if len({row["run_id"] for row in records}) != 12 or len({row["manifest_sha256"] for row in records}) != 12:
        raise RuntimeError("R674 control records are not unique")
    return records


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
            "windows": {f"{window}_2x": bootstrap_equity_curve(all_runs[f"{selected}|{window}|2x"]["curve"], block_size=20, bootstrap_paths=2000, seed=67400 + index) for index, window in enumerate(OUTER_WINDOWS, start=1)},
        }
    points = []
    for variant in VARIANTS:
        fold_runs = [all_runs[f"{variant}|{fold['id']}|2x"] for fold in FOLDS]
        mdd_values = [_number(run["stats"].get("max_drawdown")) for run in fold_runs]
        points.append({
            "parameter": variant,
            "params": {"variant": variant, "top_rank": 20, "max_positions": 10, "industry_cap": 3},
            "train": {"stats": {"annual_return": sum(float(run["stats"]["annual_return"]) for run in fold_runs) / 3, "max_drawdown": min(float(value) for value in mdd_values if value is not None) if all(value is not None for value in mdd_values) else None}, "metrics": {"excess_hs300_annual": sum(float(run["metrics"]["excess_hs300_annual"]) for run in fold_runs) / 3}, "unknown_reasons": {f"{fold['id']}.stats.max_drawdown": "missing_or_nonfinite" for fold, value in zip(FOLDS, mdd_values, strict=True) if value is None}},
            "validation": base._cost_view(all_runs[f"{variant}|validation|2x"], cost="2x"),
            "recent": base._cost_view(all_runs[f"{variant}|recent|2x"], cost="2x"),
            "full": base._cost_view(all_runs[f"{variant}|full|2x"], cost="2x"),
        })
    parameter_mc = {"status": "fixed_frozen", "reason": "R674 exactly two fixed stop variants.", "selection_policy": selection_protocol()["version"], "selection_protocol": selection_protocol(), "selection_protocol_sha256": canonical_sha256(selection_protocol()), "recent_used_for_selection": False, "grid_size": len(VARIANTS), "grid": points, "selected": selection.get("selected_point"), "chart_status": "no_selected_candidate" if selected is None else "selected_candidate", "constraints": {"validation_confirmed": bool(validation.get("validation_confirmed")), "validation_confirmation_status": str(validation.get("status")), "not_run_as_confirmation": bool(validation.get("not_run_as_confirmation")), "min_incremental_sharpe_not_veto": True}, "bootstrap": bootstrap, "artifacts": []}
    if artifact_directory is None:
        import tempfile
        with tempfile.TemporaryDirectory(prefix="r674_parameter_plots_") as raw:
            manifest, attachments = base._build_parameter_validation_artifacts(parameter_mc, Path(raw))
    else:
        manifest, attachments = base._build_parameter_validation_artifacts(parameter_mc, Path(artifact_directory))
    parameter_mc["artifacts"] = manifest
    receipt = build_standard_validation_receipt({"required": False, "status": "not_applicable", "reason": "R674 is a fixed historical diagnostic_simulation."}, parameter_mc, artifacts=manifest)
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"R674 standard validation failed: {checked['errors']}")
    return receipt, parameter_mc, attachments


def _preregistration_payload(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    loaded = base._load_prepared(root)
    candidate = prepare_candidate_bindings(loaded)
    records = control_records(root)
    control_subset = [
        {"key": f"{row['variant']}|{row['window']}|{row['cost']}", "run_id": row["run_id"], "manifest_path": row["manifest_path"], "manifest_sha256": row["manifest_sha256"]}
        for row in records
    ]
    payload = base._preregistration_payload(root)
    payload["research_id"] = RESEARCH_ID
    payload["runner"] = RUNNER
    payload["runner_sha256"] = sha256(Path(__file__).resolve())
    payload["question"] = "Does removing the fixed -12% stop loss improve cost-adjusted train return versus the R673 equal p10/c3 control on the current v0.4.4 runtime?"
    payload["hypothesis"] = "The negative stop-loss trade attribution may be a real drag, but only a fixed no-stop counterfactual can establish whether the higher return compensates larger drawdowns."
    payload["data_source"] = "project_local_fixed_283_K7_v044_R673_equal_control_no_network"
    payload["created_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    payload["input_hashes"] = {
        **payload["input_hashes"],
        "r673a_result_sha256": base.verify_sidecar(ROOT / "data/factor_research/research/r673a_runtime_score_weight_recovery_result.json"),
        "r673a_preregistration_sha256": base.verify_sidecar(ROOT / "data/factor_research/research/r673a_runtime_score_weight_recovery_preregistration.json"),
        "r674_control_subset_sha256": canonical_sha256(control_subset),
        "r674_spec_sha256": sha256(SPEC_PATH),
        "r674_plan_sha256": sha256(PLAN_PATH),
        "r674_test_sha256": sha256(ROOT / "backend/tests/test_research_r674_k7_no_stop_ablation.py"),
        "r674_runner_sha256": sha256(Path(__file__).resolve()),
    }
    payload["parameters"] = {
        **payload["parameters"],
        "portfolio_binding_required": True,
        "selection_protocol": selection_protocol(),
        "selection_protocol_sha256": canonical_sha256(selection_protocol()),
        "control_manifest_reuse": {"source_research_id": "R673", "records": control_subset, "subset_sha256": canonical_sha256(control_subset), "new_formal_run_count": 0},
        "candidate_prepared_matrix_binding": {key: {"config_signature": value["config_signature"], "prepared_signature": value["prepared_signature"]} for key, value in candidate.items()},
        "no_stop_policy": {"explicit_null": True, "stop_loss_grid": False, "trailing_stop": None},
    }
    payload["gates"] = {**(payload.get("gates") or {}), "selection_protocol": selection_protocol(), "selection_protocol_sha256": canonical_sha256(selection_protocol()), "known_limits": ["R674 reuses R673 equal manifests; fixed 283 survivorship remains.", "No winner stops no-stop axis; no active version."]}
    payload["falsification_checks"] = [
        "seed-free deterministic replay of 12 R673 equal manifests",
        "candidate vs control differs only by stop_loss=-0.12 -> null",
        "candidate manifest stop_loss is explicitly null and stop_loss exits are zero",
        "train mean and compounded incremental returns are the only selection gates",
        "no active, orders, paper targets, network collection or scheduled tasks",
    ]
    return ResearchPreregistration.model_validate(payload).model_dump(mode="json")


def freeze_preregistration(root: Path | None = None) -> Path:
    path = PREREG_PATH if root is None else Path(root) / RESEARCH_PREREGISTRATION
    raw = (json.dumps(_preregistration_payload(root), ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
    _write_immutable(path, raw)
    return path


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


def _verify_binding(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    if root != ROOT:
        raise ValueError("R674 must run against repository root")
    frozen = ResearchPreregistration.model_validate_json(PREREG_PATH.read_bytes())
    if frozen.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R674 runner changed after preregistration")
    expected = ResearchPreregistration.model_validate(_preregistration_payload(root))
    for field in ("input_hashes", "parameters", "sample", "execution", "gates", "falsification_checks"):
        if frozen.model_dump(mode="json")[field] != expected.model_dump(mode="json")[field]:
            raise RuntimeError(f"R674 frozen {field} changed")
    return {"preregistration": frozen, "preregistration_sha256": base.verify_sidecar(PREREG_PATH)}


def preflight(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    binding = _verify_binding(root)
    loaded = base._load_prepared(root)
    records = control_records(root)
    candidate = prepare_candidate_bindings(loaded)
    checks = {
        "counts_12_12": run_plan()["counts"] == {"new": 12, "reuse": 12, "total": 24, "per_variant": {CONTROL_VARIANT: 12, CANDIDATE_VARIANT: 12}},
        "control_12_unique": len(records) == 12 and len({row["run_id"] for row in records}) == 12,
        "control_no_score_weight": all(row["variant"] == CONTROL_VARIANT for row in records),
        "candidate_12_unique": len(candidate) == 12,
        "control_candidate_keys_disjoint": set(
            f"{row['variant']}|{row['window']}|{row['cost']}" for row in records
        ).isdisjoint(set(candidate)),
        "fixed_283": loaded["universe"]["summary"]["selected_count"] == 283,
        "score_exact": all(item["exact_match"] for rows in loaded["source_score_checks"].values() for item in rows.values()),
        "runtime_exact": loaded["current_runtime_binding"]["code_sha256"] == base.EXPECTED_CURRENT_RUNTIME_CODE_SHA256,
        "score_weight_implementation_exact": loaded["current_runtime_binding"]["score_weight_implementation"]["sha256"] == base.EXPECTED_SCORE_WEIGHT_IMPLEMENTATION_SHA256,
        "no_active": output_policy()["active_version"] is None,
    }
    if not all(checks.values()):
        raise RuntimeError(f"R674 preflight failed: {[key for key, value in checks.items() if not value]}")
    return {"research_id": RESEARCH_ID, "status": "pass", "preregistration_sha256": binding["preregistration_sha256"], "checks": checks, "counts": run_plan()["counts"]}


def _public_run(run: Mapping[str, Any]) -> dict[str, Any]:
    out = base._public_run(dict(run))
    out["score_weight_implementation"] = run.get("score_weight_implementation")
    return out


def _publish(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    if RESULT_PATH.exists() or MARKDOWN_PATH.exists() or ATTEMPT_PATH.exists():
        raise FileExistsError("R674 result or attempt already exists")
    binding = _verify_binding(root)
    loaded = base._load_prepared(root)
    loaded = {**loaded, "hs300": shared._r644()._r554()._load_hs300_returns(loaded["service"]), "equal_weight": shared._r644()._r554()._load_equal_weight_returns(loaded["candidate_panel"])}
    records = control_records(root)
    candidate_prepared = prepare_candidate_bindings(loaded)
    runs: dict[str, dict[str, Any]] = {}
    for record in records:
        runs[f"{CONTROL_VARIANT}|{record['window']}|{record['cost']}"] = recovery._replay_one(loaded, record)
    for row in run_plan()["new_runs"]:
        run = _formal_run(loaded, row, candidate_prepared[f"{row['variant']}|{row['window']}|{row['cost']}"])
        runs[f"{row['variant']}|{row['window']}|{row['cost']}"] = run
    if len(runs) != 24:
        raise RuntimeError("R674 evidence grid incomplete")
    point = aggregate_fold_point(runs)
    selection = select_no_stop_increment(point)
    validation = validation_confirmation(selection, runs)
    selection["validation_confirmation"] = validation
    manifest_ids = [str(run["run_id"]) for run in runs.values()]
    manifest_hashes = [str(run["manifest_sha256"]) for run in runs.values()]
    if len(set(manifest_ids)) != 24 or len(set(manifest_hashes)) != 24:
        raise RuntimeError("R674 manifest uniqueness failed")
    performance = performance_analysis(runs, loaded["hs300"], loaded["runtime_fixed"]["industries"])
    standard_validation, parameter_mc, attachments = standard_analysis(runs, selection, validation)
    conclusion = result_conclusion(validation)
    result_payload = {
        "schema_version": 1, "research_id": RESEARCH_ID, "research_type": RESEARCH_TYPE, "runner": RUNNER,
        "runner_sha256": _preregistration_payload(root)["runner_sha256"], "preregistration_sha256": binding["preregistration_sha256"],
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"), "conclusion": conclusion,
        "gate_results": {"active_version": None, "new_formal_run_count": 12, "reused_manifest_count": 12, "published_evidence_records": 24, "selected_variant": selection["selected_variant"], "selection_eligible": selection["selection_eligible"], "validation_confirmed": validation["validation_confirmed"], "validation_status": validation["status"], "not_run_as_confirmation": validation["not_run_as_confirmation"], "unique_run_ids": 24, "unique_manifest_sha256": 24},
        "metrics": {"design": _preregistration_payload(root)["parameters"], "runtime_binding": loaded["current_runtime_binding"], "recovery_control": {"records": records, "subset_sha256": canonical_sha256([{"key": f"{row['variant']}|{row['window']}|{row['cost']}", "run_id": row["run_id"], "manifest_path": row["manifest_path"], "manifest_sha256": row["manifest_sha256"]} for row in records])}, "selection": selection, "validation_confirmation": validation, "risk_return": performance, "standard_validation": standard_validation, "parameter_mc": parameter_mc, "run_budget": run_plan()["counts"], "runs": [_public_run(runs[key]) for key in sorted(runs)]},
        "source_result_hashes": [base.verify_sidecar(ROOT / "data/factor_research/research/r673a_runtime_score_weight_recovery_result.json"), base.verify_sidecar(ROOT / "data/factor_research/research/r657a_k6_cash_quality_result.json")],
        "formal_evidence": None, "known_limits": ["R674 reuses R673 equal manifests; no new control sample.", "R674 uses fixed current 283-symbol pool; historical_pit_claim=false and survivorship/selection bias remain.", "No-stop can increase tail drawdown; risk is disclosed, not gated.", "No active, orders, paper targets, network collection or scheduled task."],
        "negative_knowledge": ["R669 stop-loss attribution is a hypotheses source, not causal proof.", "No winner stops no-stop axis; no stop threshold grid."],
        "output_policy": output_policy(),
    }
    result = ResearchResultEnvelope.model_validate(result_payload)
    markdown = "\n".join(["# R674 K7 no-stop 机制消融", "", f"- 结论：`{conclusion}`；不是生产 alpha，不启用版本。", f"- winner：`{selection['selected_variant']}`；validation：`{validation['status']}`。", "- 12 条候选新正式 run，12 条 R673 equal control manifest 非证据 replay。", "## 限制", *[f"- {item}" for item in result_payload["known_limits"]]]) + "\n"
    published = publish_research_artifacts(root / "data", preregistration_path=PREREG_PATH, result=result, markdown=markdown, operation="r674_k7_no_stop_ablation_published", attachments=attachments)
    return {**result.model_dump(mode="json"), "published": {"result_path": str(published.result_path.relative_to(root)), "result_sha256": published.result_sha256, "markdown_path": str(published.markdown_path.relative_to(root)), "markdown_sha256": published.markdown_sha256, "ledger_record_id": published.ledger_record_id}}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--design-check", action="store_true")
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--run", action="store_true")
    args = parser.parse_args(argv)
    if args.design_check:
        print(json.dumps({"research_id": RESEARCH_ID, "research_type": RESEARCH_TYPE, "status": "design_only_no_portfolio_returns", "counts": run_plan()["counts"], "output_policy": output_policy()}, ensure_ascii=False, indent=2))
    elif args.freeze_preregistration:
        print(freeze_preregistration())
    elif args.preflight:
        print(json.dumps(preflight(), ensure_ascii=False, indent=2, default=str))
    elif args.run:
        try:
            print(json.dumps(_publish(), ensure_ascii=False, indent=2))
        except BaseException as exc:
            if not RESULT_PATH.exists() and not ATTEMPT_PATH.exists():
                attempt = {"research_id": RESEARCH_ID, "status": "attempt_1_failed_before_result_publication", "error": f"{type(exc).__name__}: {exc}", "preregistration_sha256": base.verify_sidecar(PREREG_PATH) if PREREG_PATH.exists() else None, "runner_sha256": sha256(Path(__file__).resolve()), "impact": {"result_published": False}, "created_at": datetime.now().astimezone().isoformat(timespec="seconds")}
                _write_immutable(ATTEMPT_PATH, (json.dumps(attempt, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode())
            raise
    else:
        parser.error("choose --design-check, --freeze-preregistration, --preflight or --run")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
