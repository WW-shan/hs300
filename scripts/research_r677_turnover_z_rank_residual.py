#!/usr/bin/env python3
"""R677 fixed turnover_z_60d low rank-core-residual 0.05 mechanism test.

R677 is an experiment wrapper over the stable R676V5 runtime adapters and the
R676 base K7 experiment engine. It does not copy backtest, scoring or factor
library code and does not inherit R676V5's recovery attempts as its own.
"""

from __future__ import annotations

import copy
import hashlib
import json
import sys
import tempfile
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import research_r676_vol_price_corr_residual_v5 as v5  # noqa: E402

from app.factor_research.standard_parameter_mc import (  # noqa: E402
    build_standard_parameter_artifacts,
)

RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_ID = "R677"
RUNNER = "scripts/research_r677_turnover_z_rank_residual.py"
RESEARCH_PREREGISTRATION = "data/factor_research/research/r677_turnover_z_preregistration.json"
PREREG_PATH = ROOT / RESEARCH_PREREGISTRATION
RESULT_PATH = ROOT / "data/factor_research/research/r677_turnover_z_result.json"
MARKDOWN_PATH = RESULT_PATH.with_suffix(".md")
ATTEMPT_PATH = ROOT / "data/factor_research/research/r677_turnover_z_attempt.json"
SPEC_PATH = ROOT / "docs/superpowers/specs/2026-12-13-r677-turnover-z-rank-residual.md"
PLAN_PATH = ROOT / "docs/superpowers/plans/2026-12-13-r677-turnover-z-rank-residual.md"
TEST_PATH = ROOT / "backend/tests/test_research_r677_turnover_z_rank_residual.py"

V4_BASE = v5.V4_BASE
runtime_base = V4_BASE.runtime_base
shared = V4_BASE.shared

FACTOR_ID = "turnover_z_60d"
FACTOR_DIRECTION = "low"
FACTOR_MODE = "rank-core-residual"
CANDIDATE_WEIGHT = 0.05
CANDIDATE_VARIANT = "turnover_z_60d_rank_core_residual_w0p05"
CONTROL_VARIANT = runtime_base.CONTROL_VARIANT
VARIANTS = (CONTROL_VARIANT, CANDIDATE_VARIANT)
SCORE_FIELD = "r677_turnover_z_60d_low_rank_core_residual_w0p05_score"
RAW_RANK_FIELD = "_r677_turnover_z_60d_low_raw_rank"
RESIDUAL_RAW_FIELD = "_r677_turnover_z_60d_rank_core_residual_raw"
RESIDUAL_RANK_FIELD = "_r677_turnover_z_60d_rank_core_residual_rank"
BASE_NUMERATOR_FIELD = "_r677_base_numerator"
BASE_DENOMINATOR_FIELD = "_r677_base_denominator"
BASE_SCORE_CHECK_FIELD = "_r677_base_score_check"
MIN_CROSS_SECTION = 30
FOLDS = runtime_base.FOLDS
OUTER_WINDOWS = runtime_base.OUTER_WINDOWS
ALL_WINDOWS = runtime_base.ALL_WINDOWS
_OUTER_COSTS = runtime_base._OUTER_COSTS
_COST_PROFILES = runtime_base._COST_PROFILES

EXPECTED_FACTOR_DEFINITION = (
    "sha256:c68ebc8a98b77d78395ddbcb172fad421007e284f01e813e22e7dc15b4fcea7c"
)
EXPECTED_FACTOR_COVERAGE = 1.0
EXPECTED_TRAIN_PARTIAL_NW_T = 1.110875
EXPECTED_FULL_PARTIAL_NW_T = 2.089234
EXPECTED_VALIDATION_PARTIAL_NW_T = 1.205985
EXPECTED_RECENT_PARTIAL_NW_T = 1.412696
EXPECTED_BASELINE_ABS_CORR = 0.004793
VOL_TREND_5_60_HISTORICAL_CORRELATION = 0.663606
RESIDUAL_SEMANTICS = (
    "daily rank(candidate low percentile) OLS on rank(core_score) with intercept; "
    "then high percentile of the residual"
)
MECHANISM_HYPOTHESIS = (
    "A low 60-day turnover-surprise residual after daily rank(core_score) may "
    "capture liquidity-state variation not already represented by K7."
)
CANDIDATE_LINEAGE = {
    "r661a_disposition": "weak_diagnostic",
    "r661a_disposition_reason": "candidate_cap_reached",
    "r661a_candidate_eligible": True,
    "r661a_state_alpha_status": None,
    "r661a_axis": {},
    "r661a_train_partial_nw_t": EXPECTED_TRAIN_PARTIAL_NW_T,
    "r661a_full_partial_nw_t": EXPECTED_FULL_PARTIAL_NW_T,
    "r661a_validation_partial_nw_t": EXPECTED_VALIDATION_PARTIAL_NW_T,
    "r661a_recent_partial_nw_t": EXPECTED_RECENT_PARTIAL_NW_T,
    "r661a_validation_used_for_selection": False,
    "r661a_recent_used_for_selection": False,
    "r677_role": "new_predeclared_mechanism_hypothesis",
    "is_state_candidate": False,
    "inherits_state_label": False,
    "validates_state_label": False,
    "related_tested_factor": "vol_trend_5_60",
    "related_historical_correlation": VOL_TREND_5_60_HISTORICAL_CORRELATION,
    "independent_confirmation_sample": False,
}

V5_BASE_PAYLOAD = v5._preregistration_payload


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def canonical_sha256(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def verify_sidecar(path: Path) -> str:
    return v5.verify_sidecar(path)


def output_policy() -> dict[str, Any]:
    return V4_BASE.output_policy()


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
        "vol_trend_blend": False,
        "state_gate": False,
        "state_candidate_claim": False,
        "related_tested_factor": "vol_trend_5_60",
        "independent_confirmation_sample": False,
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
        raise RuntimeError(f"R677 run budget changed: {counts}")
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
        "version": "r677_turnover_z_residual_return_first_v1",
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
            "candidate adds turnover_z_60d direction=low rank-core-residual weight=0.05"
        ),
        "related_tested_factor_disclosure": {
            "factor_id": "vol_trend_5_60",
            "historical_correlation": VOL_TREND_5_60_HISTORICAL_CORRELATION,
            "independent_confirmation_sample": False,
        },
    }


def _number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if result == result and abs(result) != float("inf") else None


def select_candidate_increment(point: Mapping[str, Any]) -> dict[str, Any]:
    copied = copy.deepcopy(dict(point))
    copied["variant"] = str(copied.get("variant") or CANDIDATE_VARIANT)
    copied["parameter"] = copied["variant"]
    if copied["variant"] != CANDIDATE_VARIANT:
        raise ValueError("R677 selection only accepts the fixed residual candidate")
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
            else "turnover_z_60d_residual_failed_positive_train_increment_eligibility"
        ),
        "selection_policy": selection_protocol()["version"],
        "selection_protocol_sha256": canonical_sha256(selection_protocol()),
        "risk_unknowns": risk_unknowns,
        "risk_metrics_role": "disclosure_only_no_veto",
        "selection_uses_validation": False,
        "selection_uses_recent": False,
        "candidate_lineage": copy.deepcopy(CANDIDATE_LINEAGE),
    }


def candidate_factor_binding(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    factor = V4_BASE.runner._read_r661a_factor_row(root)
    specs = shared._r661a().factor_specs()
    spec = specs.get(FACTOR_ID)
    if spec is None:
        raise RuntimeError(f"R677 {FACTOR_ID} is missing from the frozen factor library")
    if (
        factor.get("definition_fingerprint") != EXPECTED_FACTOR_DEFINITION
        or spec.get("definition_fingerprint") != EXPECTED_FACTOR_DEFINITION
    ):
        raise RuntimeError("R677 turnover_z_60d definition fingerprint changed")
    if not spec.get("computable"):
        raise RuntimeError("R677 turnover_z_60d is not computable")
    if spec.get("future_data_status") != "clear":
        raise RuntimeError("R677 turnover_z_60d future-data status is not clear")
    if bool(spec.get("lookahead_blocked")):
        raise RuntimeError("R677 turnover_z_60d is lookahead-blocked")
    coverage = factor.get("coverage") or {}
    coverage_full = float(factor.get("coverage_ratio_full") or 0.0)
    if abs(coverage_full - EXPECTED_FACTOR_COVERAGE) > 1e-9:
        raise RuntimeError("R677 turnover_z_60d full coverage changed")
    orientation = factor.get("orientation") or {}
    train_t = _number(orientation.get("original_train_partial_nw_t"))
    if train_t is None or abs(train_t - EXPECTED_TRAIN_PARTIAL_NW_T) > 1e-6:
        raise RuntimeError("R677 turnover_z_60d train partial NW t changed")
    if int(orientation.get("selected_sign") or 0) != -1:
        raise RuntimeError("R677 turnover_z_60d selected sign is not low")
    selected_ic = (factor.get("partial_ic") or {}).get("selected") or {}
    full_t = _number((selected_ic.get("full") or {}).get("nw_t_directional"))
    validation_t = _number((selected_ic.get("validation") or {}).get("nw_t_directional"))
    recent_t = _number((selected_ic.get("recent") or {}).get("nw_t_directional"))
    if full_t is None or abs(full_t - EXPECTED_FULL_PARTIAL_NW_T) > 1e-6:
        raise RuntimeError("R677 turnover_z_60d full partial NW t changed")
    if validation_t is None or abs(validation_t - EXPECTED_VALIDATION_PARTIAL_NW_T) > 1e-6:
        raise RuntimeError("R677 turnover_z_60d validation partial NW t changed")
    if recent_t is None or abs(recent_t - EXPECTED_RECENT_PARTIAL_NW_T) > 1e-6:
        raise RuntimeError("R677 turnover_z_60d recent partial NW t changed")
    if (
        factor.get("disposition") != "weak_diagnostic"
        or factor.get("disposition_reason") != "candidate_cap_reached"
        or factor.get("candidate_eligible") is not True
        or factor.get("state_alpha_status") is not None
        or factor.get("axis") not in ({}, None)
    ):
        raise RuntimeError(
            "R677 turnover_z_60d lineage is not weak_diagnostic/candidate_cap_reached"
        )
    baseline_corr = _number((factor.get("baseline_correlation") or {}).get("abs_mean_signed"))
    if baseline_corr is None or abs(baseline_corr - EXPECTED_BASELINE_ABS_CORR) > 1e-6:
        raise RuntimeError("R677 turnover_z_60d baseline correlation changed")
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
        raise RuntimeError("R677 turnover_z_60d lookahead audit did not pass")
    return {
        "factor_id": FACTOR_ID,
        "label": factor.get("label"),
        "direction": FACTOR_DIRECTION,
        "mode": FACTOR_MODE,
        "weight": CANDIDATE_WEIGHT,
        "score_field": SCORE_FIELD,
        "definition_fingerprint": EXPECTED_FACTOR_DEFINITION,
        "pit_status": factor.get("pit_status"),
        "pit_basis": "turnover-rate history only; no announcement PIT",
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
        "full_partial_nw_t": full_t,
        "validation_partial_nw_t": validation_t,
        "recent_partial_nw_t": recent_t,
        "baseline_abs_mean_corr": baseline_corr,
        "lookahead_prefix_pass": prefix_pass,
        "lookahead_static_pass": static_pass,
        "source_disposition": factor.get("disposition"),
        "source_disposition_reason": factor.get("disposition_reason"),
        "source_candidate_eligible": factor.get("candidate_eligible"),
        "source_ineligibility_reason": factor.get("candidate_ineligibility_reason"),
        "source_state_alpha_status": factor.get("state_alpha_status"),
        "same_axis_peer": (factor.get("axis") or {}).get("peer_to"),
        "is_state_candidate": False,
        "related_tested_factor": "vol_trend_5_60",
        "related_historical_correlation": VOL_TREND_5_60_HISTORICAL_CORRELATION,
        "independent_confirmation_sample": False,
        "residual_semantics": RESIDUAL_SEMANTICS,
        "mechanism_hypothesis": MECHANISM_HYPOTHESIS,
        "candidate_lineage": copy.deepcopy(CANDIDATE_LINEAGE),
    }


def prior_negative_binding(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    r676v5_result = (
        root / "data/factor_research/research/r676_vol_price_corr_residual_v5_result.json"
    )
    r676v5_prereg = (
        root / "data/factor_research/research/r676_vol_price_corr_residual_v5_preregistration.json"
    )
    r676v5_runner = root / "scripts/research_r676_vol_price_corr_residual_v5.py"
    result_payload = json.loads(r676v5_result.read_text(encoding="utf-8"))
    return {
        "r676v5_result_path": str(r676v5_result.relative_to(root)),
        "r676v5_result_sha256": verify_sidecar(r676v5_result),
        "r676v5_result_conclusion": result_payload.get("conclusion"),
        "r676v5_preregistration_path": str(r676v5_prereg.relative_to(root)),
        "r676v5_preregistration_sha256": verify_sidecar(r676v5_prereg),
        "r676v5_runner_path": str(r676v5_runner.relative_to(root)),
        "r676v5_runner_sha256": sha256(r676v5_runner),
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
        "r657a_result_sha256": verify_sidecar(
            root / "data/factor_research/research/r657a_k6_cash_quality_result.json"
        ),
        "r657a_preregistration_sha256": verify_sidecar(
            root / "data/factor_research/research/r657a_k6_cash_quality_preregistration.json"
        ),
        "related_tested_factor": "vol_trend_5_60",
        "related_historical_correlation": VOL_TREND_5_60_HISTORICAL_CORRELATION,
        "independent_confirmation_sample": False,
    }


def _source_result_hashes(root: Path) -> list[str]:
    names = [
        "r676_vol_price_corr_residual_v5_result.json",
        "r661a_full_library_incremental_screen_result.json",
        "r673a_runtime_score_weight_recovery_result.json",
        "r657a_k6_cash_quality_result.json",
    ]
    return [verify_sidecar(Path(root) / "data/factor_research/research" / name) for name in names]


def standard_validation_declaration() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "suite_version": "v1",
        "gbm": {
            "required": False,
            "status": "not_applicable",
            "reason": "R677 is a fixed historical diagnostic_simulation, not project_formal or synthetic_market_stress.",
        },
        "parameter_mc": {
            "required": False,
            "status": "fixed_frozen",
            "reason": "Exactly one fixed turnover_z_60d residual candidate plus the R673 equal control replay; no parameter search.",
        },
    }


def scientific_design() -> dict[str, Any]:
    return {
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": (
            "Does one predeclared turnover_z_60d direction=low rank-core-residual "
            "weight=0.05 mechanism hypothesis improve cost-adjusted train return "
            "versus the R673 equal p10/c3 control?"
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
        "baseline_score_field": V4_BASE.BASELINE_SCORE_FIELD,
        "candidate": candidate_spec(),
        "candidate_policy": candidate_policy(),
        "residual_semantics": RESIDUAL_SEMANTICS,
        "related_tested_factor_disclosure": {
            "factor_id": "vol_trend_5_60",
            "historical_correlation": VOL_TREND_5_60_HISTORICAL_CORRELATION,
            "independent_confirmation_sample": False,
        },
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
            "R661A classifies turnover_z_60d as weak_diagnostic with "
            "candidate_cap_reached, candidate_eligible=true, no axis and no "
            "state_alpha_status. R677 is a new predeclared mechanism hypothesis, "
            "not a state candidate and not validated alpha."
        ),
        (
            "R677 uses only the fixed low rank-core-residual 0.05 candidate; no raw, "
            "high, 0.10, vol_trend blend, state-gate, horizon, weight or other grid is tested."
        ),
        (
            "turnover_z_60d has about 0.663606 historical correlation with already "
            "tested vol_trend_5_60; residual is not an independent confirmation sample."
        ),
        (
            "The residual is daily rank(candidate low percentile) OLS on rank(core_score) "
            "with intercept, then high percentile; raw/residual daily rank correlation "
            "is disclosed from the materialized panel."
        ),
        (
            "Selection uses only train mean incremental excess annual and compounded "
            "incremental return. Sharpe, MDD, bootstrap and concentration are disclosure only."
        ),
        "Validation is confirmation only and recent is disclosure only; neither is used for selection.",
        (
            "R677 reuses 12 saved R673 equal control manifests as deterministic "
            "non-evidence replays and adds 12 new formal historical candidate runs."
        ),
        (
            "R677 uses the fixed current 283-symbol pool with hs300=False; historical_pit_claim=false "
            "and survivorship/selection bias remain."
        ),
        "R676V5 is prior negative knowledge and is not reinterpreted as a positive R677 result.",
        "No active version, orders, paper targets, network collection or scheduled task.",
    ]


def _preregistration_payload(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    payload = V5_BASE_PAYLOAD(root)
    prior = prior_negative_binding(root)
    design = scientific_design()
    payload["research_id"] = RESEARCH_ID
    payload["research_type"] = RESEARCH_TYPE
    payload["runner"] = RUNNER
    payload["runner_sha256"] = sha256(Path(__file__).resolve())
    payload["question"] = design["question"]
    payload["hypothesis"] = design["hypothesis"]
    payload["data_source"] = (
        "project_local_fixed_283_K7_R673_equal_control_turnover_z_60d_rank_core_residual_no_network"
    )
    payload["created_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    removed_prefixes = (
        "r676_",
        "r676_v2_",
        "r676_v3_",
        "r676_v4_",
        "r676_v5_",
        "r676v2_",
        "r676v3_",
        "r676v4_",
        "r676v5_",
    )
    inputs = {
        key: value
        for key, value in (payload.get("input_hashes") or {}).items()
        if not key.startswith(removed_prefixes)
    }
    inputs.update(
        {
            "r677_runner_sha256": sha256(Path(__file__).resolve()),
            "r677_test_sha256": sha256(root / TEST_PATH.relative_to(ROOT)),
            "r677_spec_sha256": sha256(root / SPEC_PATH.relative_to(ROOT)),
            "r677_plan_sha256": sha256(root / PLAN_PATH.relative_to(ROOT)),
            "r677_run_plan_sha256": canonical_sha256(run_plan()),
            "r677_selection_protocol_sha256": canonical_sha256(selection_protocol()),
            "r677_scientific_design_sha256": canonical_sha256(design),
            "r677_prior_negative_binding_sha256": canonical_sha256(prior),
        }
    )
    payload["input_hashes"] = inputs
    parameters = payload.setdefault("parameters", {})
    parameters.update(
        {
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
            "selection": selection_protocol(),
            "candidate_lineage": copy.deepcopy(CANDIDATE_LINEAGE),
            "mechanism_hypothesis": MECHANISM_HYPOTHESIS,
            "candidate_policy": candidate_policy(),
            "candidate_factor_binding": candidate_factor_binding(root),
            "candidate_score_field": SCORE_FIELD,
            "baseline_score_field": V4_BASE.BASELINE_SCORE_FIELD,
            "prior_negative_binding": prior,
            "prior_negative_binding_sha256": canonical_sha256(prior),
            "related_tested_factor_disclosure": design["related_tested_factor_disclosure"],
            "known_limits": known_limits(),
        }
    )
    parameters.pop("recovery_binding", None)
    parameters.pop("recovery_binding_sha256", None)
    helpers = {
        key: value
        for key, value in (parameters.get("bound_research_helpers") or {}).items()
        if "_v2.py" not in key
        and "_v3.py" not in key
        and "_v4.py" not in key
        and "_v5.py" not in key
        and "test_research_r676_vol_price_corr_residual_v" not in key
        and "test_research_r676_vol_price_corr_residual.py" not in key
        and key != "scripts/research_r676_vol_price_corr_residual.py"
    }
    helpers["scripts/research_r676_vol_price_corr_residual.py"] = {
        "owner_research_id": RESEARCH_ID,
        "role": "R676 base K7 experiment engine",
        "sha256": sha256(root / "scripts/research_r676_vol_price_corr_residual.py"),
    }
    helpers[RUNNER] = {
        "owner_research_id": RESEARCH_ID,
        "role": "R677 turnover_z_60d residual runner",
        "sha256": sha256(Path(__file__).resolve()),
    }
    helpers[_relative(root / TEST_PATH.relative_to(ROOT), root)] = {
        "owner_research_id": RESEARCH_ID,
        "role": "R677 focused contract tests",
        "sha256": sha256(root / TEST_PATH.relative_to(ROOT)),
    }
    parameters["bound_research_helpers"] = helpers
    gates = payload.setdefault("gates", {})
    gates.pop("recovery_binding", None)
    gates.pop("recovery_binding_sha256", None)
    gates.pop("recovery_scope", None)
    gates.update(
        {
            "selection_protocol": selection_protocol(),
            "selection_protocol_sha256": canonical_sha256(selection_protocol()),
            "selection_scope": "train_only",
            "validation_used_for_selection": False,
            "recent_used_for_selection": False,
            "candidate_lineage": copy.deepcopy(CANDIDATE_LINEAGE),
            "prior_negative_binding": prior,
            "prior_negative_binding_sha256": canonical_sha256(prior),
            "known_limits": known_limits(),
        }
    )
    payload["falsification_checks"] = [
        "R677 is a new predeclared turnover_z_60d mechanism hypothesis, not a state candidate or validated alpha",
        "the only candidate is turnover_z_60d direction=low rank-core-residual weight=0.05",
        "residual is daily rank(candidate low percentile) OLS on rank(core_score) with intercept, then high percentile",
        "no raw, high, 0.10, vol_trend blend, state-gate, horizon, weight or other grid is tested",
        "train mean incremental excess and compounded incremental return are the only selection gates",
        "Sharpe, MDD, bootstrap and concentration are disclosure only and cannot veto",
        "validation is confirmation-only and recent is never selected",
        "12 candidate formal runs plus 12 exact R673 equal control manifest replays only",
        "fixed 283 symbols, hs300=False, local historical data only, no network or scheduled task",
        "R676V5 prior negative evidence is bound but not reinterpreted as R677 positive evidence",
        "no active version, orders or paper targets",
    ]
    return V4_BASE.runner.ResearchPreregistration.model_validate(payload).model_dump(mode="json")


def freeze_preregistration(root: Path | None = None) -> Path:
    path = PREREG_PATH if root is None else Path(root) / RESEARCH_PREREGISTRATION
    raw = (
        json.dumps(_preregistration_payload(root), ensure_ascii=False, sort_keys=True, indent=2)
        + "\n"
    ).encode()
    V4_BASE.runner._write_immutable(path, raw)
    return path


def _verify_binding(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    if root != ROOT:
        raise ValueError("R677 must run against repository root")
    frozen = V4_BASE.runner.ResearchPreregistration.model_validate_json(PREREG_PATH.read_bytes())
    if frozen.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R677 runner changed after preregistration")
    expected = V4_BASE.runner.ResearchPreregistration.model_validate(_preregistration_payload(root))
    for field in (
        "input_hashes",
        "parameters",
        "sample",
        "execution",
        "gates",
        "falsification_checks",
    ):
        if frozen.model_dump(mode="json")[field] != expected.model_dump(mode="json")[field]:
            raise RuntimeError(f"R677 frozen {field} changed")
    return {"preregistration": frozen, "preregistration_sha256": verify_sidecar(PREREG_PATH)}


def binding_summary(root: Path | None = None) -> dict[str, Any]:
    loaded = V4_BASE._load_candidate_prepared(root or ROOT)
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
        "prior_negative_binding": prior_negative_binding(root or ROOT),
        "output_policy": output_policy(),
    }


def _formal_run(
    binding: Mapping[str, Any],
    row: Mapping[str, Any],
    prepared_binding: Mapping[str, Any],
) -> dict[str, Any]:
    run = V4_BASE.runner._formal_run(binding, row, prepared_binding)
    run["label"] = f"r677_{row['variant']}_{row['window']}_{row['cost']}"
    run["source"] = "R677 candidate formal turnover_z_60d low rank-core-residual 0.05 run"
    return run


def _parameter_artifacts(
    parameter_mc: dict[str, Any], output_directory: Path
) -> tuple[list[dict[str, str]], list[tuple[str, bytes]]]:
    points = parameter_mc.get("grid") or []
    if not points:
        raise RuntimeError("R677 parameter artifacts require non-empty grid")
    display, _risk_unknown = runtime_base._parameter_display_points(points)
    plot_points = [
        {
            "parameter": row.get("parameter"),
            "train_return": ((row.get("train") or {}).get("stats") or {}).get("annual_return")
            or 0.0,
            "validation_return": ((row.get("validation") or {}).get("stats") or {}).get(
                "annual_return"
            )
            or 0.0,
            "mdd": ((row.get("train") or {}).get("stats") or {}).get("max_drawdown") or 0.0,
        }
        for row in display
    ]
    output = Path(output_directory)
    built = build_standard_parameter_artifacts(
        {"points": plot_points, "bootstrap": parameter_mc.get("bootstrap") or {}},
        output,
        prefix="r677_turnover_z",
    )
    if len(built) != 3:
        raise RuntimeError("R677 requires exactly three parameter PNGs")
    paths = [output / str(item["path"]) for item in built]
    if any(not path.is_file() or path.stat().st_size == 0 for path in paths):
        raise RuntimeError("R677 parameter artifact missing or empty")
    manifest = [
        {"kind": str(item["kind"]), "path": path.name, "sha256": sha256(path)}
        for item, path in zip(built, paths, strict=True)
    ]
    attachments = [
        (str(item["path"]), path.read_bytes()) for item, path in zip(manifest, paths, strict=True)
    ]
    return manifest, attachments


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
                f"{window}_2x": V4_BASE.runner.bootstrap_equity_curve(
                    all_runs[f"{selected}|{window}|2x"]["curve"],
                    block_size=20,
                    bootstrap_paths=2000,
                    seed=67700 + index,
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
                    "candidate_weight": CANDIDATE_WEIGHT if variant == CANDIDATE_VARIANT else 0.0,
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
            "R677 tests exactly one fixed turnover_z_60d rank-core-residual "
            "candidate against the R673 equal control replay."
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
        "chart_status": "no_selected_candidate" if selected is None else "selected_candidate",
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
        with tempfile.TemporaryDirectory(prefix="r677_parameter_plots_") as raw:
            manifest, attachments = _parameter_artifacts(parameter_mc, Path(raw))
    else:
        manifest, attachments = _parameter_artifacts(parameter_mc, Path(artifact_directory))
    parameter_mc["artifacts"] = manifest
    receipt = V4_BASE.runner.build_standard_validation_receipt(
        {
            "required": False,
            "status": "not_applicable",
            "reason": "R677 is a fixed historical diagnostic_simulation.",
        },
        parameter_mc,
        artifacts=manifest,
    )
    checked = V4_BASE.runner.check_standard_validation_constraints(
        receipt, research_type=RESEARCH_TYPE
    )
    if not checked["pass"]:
        raise RuntimeError(f"R677 standard validation failed: {checked['errors']}")
    return receipt, parameter_mc, attachments


def preflight(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    binding = _verify_binding(root)
    loaded = V4_BASE._load_candidate_prepared(root)
    records = V4_BASE.runner.control_records(root)
    candidate = V4_BASE.prepare_candidate_bindings(loaded)
    residual_summary = loaded["residual_diagnostics_summary"]
    checks = {
        "counts_12_12": run_plan()["counts"]
        == {
            "new": 12,
            "reuse": 12,
            "total": 24,
            "per_variant": {CONTROL_VARIANT: 12, CANDIDATE_VARIANT: 12},
        },
        "control_12_unique_exact": len(records) == 12
        and len({row["run_id"] for row in records}) == 12
        and all(
            V4_BASE.runner.control_manifest_checks(
                row["manifest"], str(row["window"]), str(row["cost"])
            ).get("explicit_stop_loss_minus_0p12")
            for row in records
        ),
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
        **V4_BASE._residual_preflight_checks(loaded),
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
        "lineage_weak_diagnostic_candidate_cap": (
            loaded["candidate_binding"]["source_disposition"] == "weak_diagnostic"
            and loaded["candidate_binding"]["source_disposition_reason"] == "candidate_cap_reached"
            and loaded["candidate_binding"]["source_candidate_eligible"] is True
            and loaded["candidate_binding"]["source_state_alpha_status"] is None
            and loaded["candidate_binding"]["is_state_candidate"] is False
            and loaded["candidate_binding"]["same_axis_peer"] is None
        ),
        "related_vol_trend_disclosed": (
            loaded["candidate_binding"]["related_tested_factor"] == "vol_trend_5_60"
            and abs(
                loaded["candidate_binding"]["related_historical_correlation"]
                - VOL_TREND_5_60_HISTORICAL_CORRELATION
            )
            <= 1e-9
            and loaded["candidate_binding"]["independent_confirmation_sample"] is False
        ),
        "no_raw_high_010_blend_state_gate": (
            candidate_policy()["raw_variant"] is False
            and candidate_policy()["high_direction"] is False
            and candidate_policy()["weight_grid"] is False
            and candidate_policy()["vol_trend_blend"] is False
            and candidate_policy()["state_gate"] is False
        ),
        "no_active": output_policy()["active_version"] is None,
    }
    if not all(checks.values()):
        raise RuntimeError(
            f"R677 preflight failed: {[key for key, value in checks.items() if not value]}"
        )
    return {
        "research_id": RESEARCH_ID,
        "status": "pass",
        "preregistration_sha256": binding["preregistration_sha256"],
        "checks": checks,
        "counts": run_plan()["counts"],
        "score_fingerprint": loaded["score_fingerprint"],
        "residual_diagnostics_summary": residual_summary,
        "prior_negative_binding": prior_negative_binding(root),
    }


def _publish_artifacts(
    *,
    data_dir: Path,
    result: Any,
    markdown: str,
    attachments: list[tuple[str, bytes]],
) -> Any:
    if not attachments:
        raise RuntimeError("R677 publication requires non-empty parameter artifacts")
    markdown = markdown.replace("# R676V5 ", "# R677 ", 1)
    markdown = markdown.replace("# R676 ", "# R677 ", 1)
    return V4_BASE.runner.publish_research_artifacts(
        data_dir,
        preregistration_path=PREREG_PATH,
        result=result,
        markdown=markdown,
        operation="r677_turnover_z_published",
        attachments=attachments,
    )


def _result_identity(
    prereg_payload: Mapping[str, Any], binding: Mapping[str, Any]
) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "runner": RUNNER,
        "runner_sha256": prereg_payload["runner_sha256"],
        "preregistration_sha256": binding["preregistration_sha256"],
    }


def _negative_knowledge() -> list[str]:
    return [
        "R676V5 vol_price_corr_20d is prior negative knowledge and is not reinterpreted as R677 evidence.",
        "R661A turnover_z_60d is weak_diagnostic/candidate_cap_reached, not state candidate or validated alpha.",
        "No winner stops the turnover_z_60d axis; no raw/high/0.10/vol_trend blend/state suffix follows.",
    ]


def _publish(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    if RESULT_PATH.exists() or MARKDOWN_PATH.exists() or ATTEMPT_PATH.exists():
        raise FileExistsError("R677 result or attempt already exists")
    binding = _verify_binding(root)
    prereg_payload = _preregistration_payload(root)
    loaded = V4_BASE._load_candidate_prepared(root)
    loaded = {
        **loaded,
        "hs300": shared._r644()._r554()._load_hs300_returns(loaded["service"]),
        "equal_weight": shared._r644()
        ._r554()
        ._load_equal_weight_returns(loaded["candidate_panel"]),
    }
    records = V4_BASE.runner.control_records(root)
    candidate_prepared = V4_BASE.prepare_candidate_bindings(loaded)
    runs: dict[str, dict[str, Any]] = {}
    for record in records:
        runs[f"{CONTROL_VARIANT}|{record['window']}|{record['cost']}"] = (
            V4_BASE.recovery._replay_one(loaded, record)
        )
    for row in run_plan()["new_runs"]:
        key = f"{row['variant']}|{row['window']}|{row['cost']}"
        runs[key] = _formal_run(loaded, row, candidate_prepared[key])
    if len(runs) != 24:
        raise RuntimeError("R677 evidence grid incomplete")
    point = V4_BASE.runner.aggregate_fold_point(runs)
    selection = select_candidate_increment(point)
    validation = V4_BASE.runner.validation_confirmation(selection, runs)
    selection["validation_confirmation"] = validation
    manifest_ids = [str(run["run_id"]) for run in runs.values()]
    manifest_hashes = [str(run["manifest_sha256"]) for run in runs.values()]
    if len(set(manifest_ids)) != 24 or len(set(manifest_hashes)) != 24:
        raise RuntimeError("R677 manifest uniqueness failed")
    performance = V4_BASE.runner.performance_analysis(
        runs, loaded["hs300"], loaded["runtime_fixed"]["industries"]
    )
    standard_validation, parameter_mc, attachments = standard_analysis(runs, selection, validation)
    conclusion = V4_BASE.runner.result_conclusion(validation)
    prior = prior_negative_binding(root)
    result_payload = {
        **_result_identity(prereg_payload, binding),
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
            "prior_negative_binding": prior,
        },
        "metrics": {
            "design": prereg_payload["parameters"],
            "runtime_binding": loaded["current_runtime_binding"],
            "candidate_binding": loaded["candidate_binding"],
            "candidate_coverage": loaded["candidate_coverage"],
            "residual_semantics": RESIDUAL_SEMANTICS,
            "residual_diagnostics_summary": loaded["residual_diagnostics_summary"],
            "raw_residual_daily_rank_correlation": loaded["raw_residual_daily_rank_correlation"],
            "related_tested_factor_disclosure": {
                "factor_id": "vol_trend_5_60",
                "historical_correlation": VOL_TREND_5_60_HISTORICAL_CORRELATION,
                "independent_confirmation_sample": False,
            },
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
            "runs": [V4_BASE.runner._public_run(runs[key]) for key in sorted(runs)],
        },
        "source_result_hashes": _source_result_hashes(root),
        "formal_evidence": None,
        "known_limits": known_limits(),
        "negative_knowledge": _negative_knowledge(),
        "output_policy": output_policy(),
    }
    result = V4_BASE.runner.ResearchResultEnvelope.model_validate(result_payload)
    markdown = (
        "\n".join(
            [
                "# R677 K7 turnover_z_60d low rank-core-residual 0.05 机制检验",
                "",
                f"- 结论：`{conclusion}`；不是生产 alpha，不启用版本。",
                f"- winner：`{selection['selected_variant']}`；validation：`{validation['status']}`。",
                "- 12 条候选新正式 run，12 条 R673 equal control manifest 非证据 replay。",
                "- R661A 仅把 `turnover_z_60d` 标为 `weak_diagnostic / candidate_cap_reached`，不是 state candidate。",
                "- residual 固定为每日 `rank(candidate low percentile)` 对 `rank(core_score)` 带截距 OLS，再取残差 high percentile。",
                "- 与已测 `vol_trend_5_60` 的历史相关约 `0.663606`，残差不是独立确认样本。",
                "- 不测试 raw、high、0.10、vol_trend blend、state gate 或其他网格。",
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


def _relative(path: Path, root: Path) -> str:
    return str(Path(path).relative_to(root))


def _activate() -> None:
    runtime_base._cost_view = shared._cost_view
    runtime_base._build_parameter_validation_artifacts = _parameter_artifacts
    runner_globals = V4_BASE.runner
    runner_globals.RESEARCH_ID = RESEARCH_ID
    runner_globals.RUNNER = RUNNER
    runner_globals.FACTOR_ID = FACTOR_ID
    runner_globals.FACTOR_DIRECTION = FACTOR_DIRECTION
    runner_globals.FACTOR_MODE = FACTOR_MODE
    runner_globals.CANDIDATE_WEIGHT = CANDIDATE_WEIGHT
    runner_globals.CANDIDATE_VARIANT = CANDIDATE_VARIANT
    runner_globals.CONTROL_VARIANT = CONTROL_VARIANT
    runner_globals.VARIANTS = VARIANTS
    runner_globals.SCORE_FIELD = SCORE_FIELD
    runner_globals.BASELINE_SCORE_FIELD = V4_BASE.BASELINE_SCORE_FIELD
    runner_globals.RAW_RANK_FIELD = RESIDUAL_RANK_FIELD
    runner_globals.BASE_NUMERATOR_FIELD = BASE_NUMERATOR_FIELD
    runner_globals.BASE_DENOMINATOR_FIELD = BASE_DENOMINATOR_FIELD
    runner_globals.BASE_SCORE_CHECK_FIELD = BASE_SCORE_CHECK_FIELD
    runner_globals.EXPECTED_FACTOR_DEFINITION = EXPECTED_FACTOR_DEFINITION
    runner_globals.EXPECTED_FACTOR_COVERAGE = EXPECTED_FACTOR_COVERAGE
    runner_globals.EXPECTED_TRAIN_PARTIAL_NW_T = EXPECTED_TRAIN_PARTIAL_NW_T
    V4_BASE.RESEARCH_ID = RESEARCH_ID
    V4_BASE.RUNNER = RUNNER
    V4_BASE.RESEARCH_PREREGISTRATION = RESEARCH_PREREGISTRATION
    V4_BASE.PREREG_PATH = PREREG_PATH
    V4_BASE.RESULT_PATH = RESULT_PATH
    V4_BASE.MARKDOWN_PATH = MARKDOWN_PATH
    V4_BASE.ATTEMPT_PATH = ATTEMPT_PATH
    V4_BASE.TEST_PATH = TEST_PATH
    V4_BASE.FACTOR_ID = FACTOR_ID
    V4_BASE.FACTOR_DIRECTION = FACTOR_DIRECTION
    V4_BASE.FACTOR_MODE = FACTOR_MODE
    V4_BASE.CANDIDATE_WEIGHT = CANDIDATE_WEIGHT
    V4_BASE.CANDIDATE_VARIANT = CANDIDATE_VARIANT
    V4_BASE.VARIANTS = VARIANTS
    V4_BASE.SCORE_FIELD = SCORE_FIELD
    V4_BASE.RAW_RANK_FIELD = RAW_RANK_FIELD
    V4_BASE.RESIDUAL_RAW_FIELD = RESIDUAL_RAW_FIELD
    V4_BASE.RESIDUAL_RANK_FIELD = RESIDUAL_RANK_FIELD
    V4_BASE.BASE_NUMERATOR_FIELD = BASE_NUMERATOR_FIELD
    V4_BASE.BASE_DENOMINATOR_FIELD = BASE_DENOMINATOR_FIELD
    V4_BASE.BASE_SCORE_CHECK_FIELD = BASE_SCORE_CHECK_FIELD
    V4_BASE.EXPECTED_FACTOR_DEFINITION = EXPECTED_FACTOR_DEFINITION
    V4_BASE.EXPECTED_FACTOR_COVERAGE = EXPECTED_FACTOR_COVERAGE
    V4_BASE.EXPECTED_TRAIN_PARTIAL_NW_T = EXPECTED_TRAIN_PARTIAL_NW_T
    V4_BASE.EXPECTED_VALIDATION_PARTIAL_NW_T = EXPECTED_VALIDATION_PARTIAL_NW_T
    V4_BASE.RESIDUAL_SEMANTICS = RESIDUAL_SEMANTICS
    V4_BASE.MECHANISM_HYPOTHESIS = MECHANISM_HYPOTHESIS
    V4_BASE.CANDIDATE_LINEAGE = copy.deepcopy(CANDIDATE_LINEAGE)
    V4_BASE.run_plan = run_plan
    V4_BASE.candidate_policy = candidate_policy
    V4_BASE.candidate_spec = candidate_spec
    V4_BASE.control_spec = control_spec
    V4_BASE.selection_protocol = selection_protocol
    V4_BASE.select_vwap_bias_increment = select_candidate_increment
    V4_BASE.candidate_factor_binding = candidate_factor_binding
    V4_BASE.scientific_design = scientific_design
    V4_BASE.standard_validation_declaration = standard_validation_declaration
    V4_BASE.known_limits = known_limits
    V4_BASE._source_result_hashes = _source_result_hashes
    V4_BASE._preregistration_payload = _preregistration_payload
    V4_BASE.preflight = preflight
    V4_BASE._formal_run = _formal_run
    V4_BASE.standard_analysis = standard_analysis
    V4_BASE._publish_artifacts = _publish_artifacts
    V4_BASE._publish = _publish


_activate()


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--design-check", action="store_true")
    parser.add_argument("--binding-check", action="store_true")
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--run", action="store_true")
    args = parser.parse_args(argv)
    if args.design_check:
        factor = V4_BASE.runner._read_r661a_factor_row(ROOT)
        print(
            json.dumps(
                {
                    "research_id": RESEARCH_ID,
                    "research_type": RESEARCH_TYPE,
                    "status": "design_only_no_portfolio_returns",
                    "counts": run_plan()["counts"],
                    "candidate": candidate_spec(),
                    "candidate_lineage": copy.deepcopy(CANDIDATE_LINEAGE),
                    "residual_semantics": RESIDUAL_SEMANTICS,
                    "prior_negative_binding": prior_negative_binding(ROOT),
                    "factor": {
                        "factor_id": FACTOR_ID,
                        "definition_fingerprint": factor.get("definition_fingerprint"),
                        "coverage_full": factor.get("coverage_ratio_full"),
                        "train_partial_nw_t": (factor.get("orientation") or {}).get(
                            "original_train_partial_nw_t"
                        ),
                        "disposition": factor.get("disposition"),
                        "disposition_reason": factor.get("disposition_reason"),
                        "candidate_eligible": factor.get("candidate_eligible"),
                        "state_alpha_status": factor.get("state_alpha_status"),
                    },
                    "output_policy": output_policy(),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    elif args.binding_check:
        print(json.dumps(binding_summary(ROOT), ensure_ascii=False, indent=2, default=str))
    elif args.freeze_preregistration:
        print(freeze_preregistration())
    elif args.preflight:
        print(json.dumps(preflight(ROOT), ensure_ascii=False, indent=2, default=str))
    elif args.run:
        try:
            print(json.dumps(_publish(ROOT), ensure_ascii=False, indent=2))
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
                V4_BASE.runner._write_immutable(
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
