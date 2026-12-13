#!/usr/bin/env python3
"""R681 fixed net_debt_to_equity_improvement_yoy low raw 0.05 reversal mechanism test.

R681 reuses the stable R677A runtime/adapter chain and the frozen R675 raw
candidate-rank/materialization chain. It declares a new predeclared mechanism
hypothesis and does not inherit or validate R661A's posthoc state label.
"""

from __future__ import annotations

import copy
import hashlib
import importlib.util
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

import research_r677a_turnover_z_recovery as base_a  # noqa: E402

from app.factor_research.standard_parameter_mc import (  # noqa: E402
    build_standard_parameter_artifacts,
)

RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_ID = "R681"
RUNNER = "scripts/research_r681_net_debt_improvement_reverse.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r681_net_debt_improvement_preregistration.json"
)
PREREG_PATH = ROOT / RESEARCH_PREREGISTRATION
RESULT_PATH = ROOT / "data/factor_research/research/r681_net_debt_improvement_result.json"
MARKDOWN_PATH = RESULT_PATH.with_suffix(".md")
ATTEMPT_PATH = ROOT / "data/factor_research/research/r681_net_debt_improvement_attempt.json"
SPEC_PATH = ROOT / "docs/superpowers/specs/2026-12-13-r681-net-debt-improvement-reverse.md"
PLAN_PATH = ROOT / "docs/superpowers/plans/2026-12-13-r681-net-debt-improvement-reverse.md"
TEST_PATH = ROOT / "backend/tests/test_research_r681_net_debt_improvement_reverse.py"

ENGINE = base_a.base
V4_BASE = base_a.V4_BASE
runtime_base = V4_BASE.runtime_base
shared = V4_BASE.shared

FACTOR_ID = "net_debt_to_equity_improvement_yoy"
FACTOR_DIRECTION = "low"
FACTOR_MODE = "raw"
CANDIDATE_WEIGHT = 0.05
CANDIDATE_VARIANT = "net_debt_to_equity_improvement_low_raw_w0p05"
CONTROL_VARIANT = runtime_base.CONTROL_VARIANT
VARIANTS = (CONTROL_VARIANT, CANDIDATE_VARIANT)
SCORE_FIELD = "r681_net_debt_improvement_low_raw_w0p05_score"
RAW_RANK_FIELD = "_r681_net_debt_improvement_low_raw_rank"
BASE_NUMERATOR_FIELD = "_r681_base_numerator"
BASE_DENOMINATOR_FIELD = "_r681_base_denominator"
BASE_SCORE_CHECK_FIELD = "_r681_base_score_check"
MIN_CROSS_SECTION = 30
FOLDS = runtime_base.FOLDS
OUTER_WINDOWS = runtime_base.OUTER_WINDOWS
ALL_WINDOWS = runtime_base.ALL_WINDOWS

EXPECTED_FACTOR_DEFINITION = (
    "sha256:d270deae3853e3fe03235c274111b8d3b17875ef0e0ece1596f60c94c467ac14"
)
EXPECTED_FACTOR_COVERAGE = 0.926542
EXPECTED_FACTOR_COVERAGE_WINDOWS = {
    "full": 0.926542,
    "train": 0.876298,
    "validation": 1.0,
    "recent": 1.0,
}
EXPECTED_CANDIDATE_COVERAGE_WINDOWS = {
    "f1": 0.514485,
    "f2": 0.997692,
    "f3": 0.998889,
    "full": 0.925972,
    "train": 0.875339,
    "validation": 1.0,
    "recent": 1.0,
}
EXPECTED_CONSTANT_OR_SINGLE_DATES = {
    "full": 71,
    "train": 71,
    "validation": 0,
    "recent": 0,
}
EXPECTED_MIN_CROSS_SECTION = {
    "full": 30,
    "train": 30,
    "validation": 281,
    "recent": 281,
}
EXPECTED_ORIGINAL_TRAIN_PARTIAL_NW_T = -2.276400
EXPECTED_TRAIN_PARTIAL_NW_T = 2.276400
EXPECTED_FULL_PARTIAL_NW_T = 1.409771
EXPECTED_VALIDATION_PARTIAL_NW_T = 1.729098
EXPECTED_RECENT_PARTIAL_NW_T = -1.915742
EXPECTED_BASELINE_SIGNED_MEAN_CORR = -0.029819
EXPECTED_BASELINE_ABS_MEAN_CORR = 0.029819
MIN_EVENT_SPARSE_WINDOW_COVERAGE = 0.514485
MIN_SCORE_COVERAGE = 1.0
EXPECTED_MIN_WINDOW_CANDIDATE_COVERAGE = 0.514485
COVERAGE_LIMITED = True
MECHANISM_HYPOTHESIS = (
    "净负债权益比同比改善反向（低改善/恶化）在 K7 基线上可能提供杠杆/困境风险补偿增量。"
)
CANDIDATE_LINEAGE = {
    "r661a_disposition": "state_candidate",
    "r661a_disposition_reason": "train_positive_validation_or_recent_negative_posthoc_only",
    "r661a_candidate_eligible": False,
    "r661a_ineligibility_reason": "same_axis_prior_component:uf_merton_dd",
    "r661a_candidate_decision": None,
    "r661a_candidate_decision_reason": None,
    "r661a_state_alpha_status": "not_validated",
    "r661a_axis": {"axis": "merton_distance_to_default", "peer_to": "uf_merton_dd"},
    "r661a_baseline_signed_mean_corr": EXPECTED_BASELINE_SIGNED_MEAN_CORR,
    "r661a_baseline_abs_mean_corr": EXPECTED_BASELINE_ABS_MEAN_CORR,
    "r661a_train_partial_nw_t": EXPECTED_TRAIN_PARTIAL_NW_T,
    "r661a_full_partial_nw_t": EXPECTED_FULL_PARTIAL_NW_T,
    "r661a_validation_partial_nw_t": EXPECTED_VALIDATION_PARTIAL_NW_T,
    "r661a_recent_partial_nw_t": EXPECTED_RECENT_PARTIAL_NW_T,
    "r661a_selected_sign": -1,
    "r661a_selected_orientation": "reversed",
    "r661a_base_orientation_source": "declared_high",
    "r661a_declared_direction": "high",
    "r661a_validation_used_for_selection": False,
    "r661a_recent_used_for_selection": False,
    "r681_role": "new_predeclared_mechanism_hypothesis",
    "inherits_posthoc_state_label": False,
    "validates_posthoc_state_label": False,
    "promotes_posthoc_state_label": False,
}


def _load_r675_raw_runtime() -> Any:
    name = "research_r681_r675_raw_runtime"
    path = ROOT / "scripts/research_r675_vwap_bias_reverse.py"
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError("R681 could not load the frozen R675 raw runtime")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


R675_RAW = _load_r675_raw_runtime()
_R677A_PREREGISTRATION_PAYLOAD = base_a._preregistration_payload
_R677A_KNOWN_LIMITS = base_a.known_limits
_R677A_BINDING_SUMMARY = base_a.binding_summary


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def canonical_sha256(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def verify_sidecar(path: Path) -> str:
    return base_a.verify_sidecar(path)


def _relative(path: Path, root: Path) -> str:
    return str(Path(path).relative_to(root))


def output_policy() -> dict[str, Any]:
    return V4_BASE.output_policy()


def candidate_policy() -> dict[str, Any]:
    return {
        "factor_id": FACTOR_ID,
        "direction": FACTOR_DIRECTION,
        "mode": FACTOR_MODE,
        "candidate_weight": CANDIDATE_WEIGHT,
        "missing_policy": "skip_candidate_numerator_and_denominator_no_zero_fill",
        "raw_variant": True,
        "low_direction": True,
        "weight_grid": False,
        "blend": False,
        "state_gate": False,
        "state_candidate_claim": False,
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
        raise RuntimeError(f"R681 run budget changed: {counts}")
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
        "version": "r681_net_debt_improvement_reverse_return_first_v1",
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
            "candidate adds net_debt_to_equity_improvement_yoy direction=low raw weight=0.05"
        ),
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
        raise ValueError(
            "R681 selection only accepts the fixed net_debt_to_equity_improvement_yoy raw candidate"
        )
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
            else "net_debt_to_equity_improvement_yoy_failed_positive_train_increment_eligibility"
        ),
        "selection_policy": selection_protocol()["version"],
        "selection_protocol_sha256": canonical_sha256(selection_protocol()),
        "risk_unknowns": risk_unknowns,
        "risk_metrics_role": "disclosure_only_no_veto",
        "selection_uses_validation": False,
        "selection_uses_recent": False,
        "candidate_lineage": copy.deepcopy(CANDIDATE_LINEAGE),
    }


def candidate_rank_frame(frame: Any) -> Any:
    """Delegate to the frozen R675 low-direction daily percentile rank."""
    return R675_RAW.candidate_rank_frame(frame)


def _materialize_candidate_scores(panel: Any) -> tuple[Any, dict[str, Any]]:
    """Delegate to the frozen R675 raw candidate score materializer."""
    return R675_RAW._materialize_candidate_scores(panel)


def _load_candidate_prepared(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    loaded = runtime_base._load_prepared(root)
    binding = candidate_factor_binding(root)
    factor_panel, evidence = shared._r661a()._build_r661_factor_panel(root, cutoff=shared.CUTOFF)
    if FACTOR_ID not in factor_panel.columns:
        raise RuntimeError(f"R681 local historical panel lacks {FACTOR_ID}")
    panel = loaded["panel"].join(
        factor_panel.select(["date", "symbol", FACTOR_ID]),
        on=["date", "symbol"],
        how="left",
        validate="1:1",
    )
    if panel.height != loaded["panel"].height:
        raise RuntimeError(
            "R681 net_debt_to_equity_improvement_yoy factor join changed panel row count"
        )
    scored, diagnostics = _materialize_candidate_scores(panel)
    prepared_by_window, prepared_matrix, score_binding = V4_BASE.runner._extend_prepared(
        loaded, scored
    )
    research_coverage = float(diagnostics["windows"]["full"]["candidate_coverage"])
    panel_coverage = float(diagnostics["candidate_coverage_full"])
    window_coverages = {
        window: float(row["candidate_coverage"]) for window, row in diagnostics["windows"].items()
    }
    minimum_window_coverage = min(window_coverages.values())
    if not (MIN_EVENT_SPARSE_WINDOW_COVERAGE <= research_coverage <= 1.0):
        raise RuntimeError(
            f"R681 net-debt-improvement research coverage changed: {research_coverage}"
        )
    if abs(research_coverage - EXPECTED_CANDIDATE_COVERAGE_WINDOWS["full"]) > 1e-6:
        raise RuntimeError(
            f"R681 net-debt-improvement candidate full coverage changed: {research_coverage}"
        )
    for name, expected in EXPECTED_CANDIDATE_COVERAGE_WINDOWS.items():
        actual = float(window_coverages.get(name, -1.0))
        if abs(actual - expected) > 1e-6:
            raise RuntimeError(
                f"R681 net-debt-improvement candidate {name} coverage changed: "
                f"{actual} != {expected}"
            )
    if abs(minimum_window_coverage - EXPECTED_MIN_WINDOW_CANDIDATE_COVERAGE) > 1e-6:
        raise RuntimeError(
            "R681 net-debt-improvement minimum window coverage differs from expected: "
            f"{minimum_window_coverage}"
        )
    if minimum_window_coverage < MIN_EVENT_SPARSE_WINDOW_COVERAGE:
        raise RuntimeError(
            f"R681 net-debt-improvement event-sparse coverage too low: {window_coverages}"
        )
    if any(
        float(row["score_coverage"]) < MIN_SCORE_COVERAGE for row in diagnostics["windows"].values()
    ):
        raise RuntimeError("R681 net-debt-improvement score coverage below 1.0")
    return {
        **loaded,
        "root": root,
        "candidate_binding": binding,
        "factor_panel_evidence": evidence,
        "panel": scored,
        "score_diagnostics": diagnostics,
        "candidate_coverage": {
            "raw": research_coverage,
            "panel_coverage_full": panel_coverage,
            "source_factor_coverage_full": binding["coverage_full"],
            "source_factor_coverage_windows": dict(binding["coverage_windows"]),
            "coverage_limited": COVERAGE_LIMITED,
            "constant_or_single_dates": dict(binding["coverage_constant_or_single_dates"]),
            "minimum_window_candidate_coverage": minimum_window_coverage,
            "expected_minimum_window_candidate_coverage": (EXPECTED_MIN_WINDOW_CANDIDATE_COVERAGE),
            "window_candidate_coverage": window_coverages,
            "expected_window_candidate_coverage": dict(EXPECTED_CANDIDATE_COVERAGE_WINDOWS),
            "event_sparse_window_threshold": MIN_EVENT_SPARSE_WINDOW_COVERAGE,
            "score_coverage_threshold": MIN_SCORE_COVERAGE,
            "missing_policy": "null_no_zero_fill",
        },
        "prepared_by_window": prepared_by_window,
        "prepared_matrix": prepared_matrix,
        "score_binding": score_binding,
        "score_fingerprint": canonical_sha256(score_binding),
    }


class _ParentPayloadCompat(dict):
    """Answer legacy parent-only summary lookups without storing those fields."""

    def __missing__(self, key: str) -> Any:
        if isinstance(key, str) and "residual" in key.lower():
            return {
                "status": "not_applicable_raw_mode",
                "algorithm": "not_applicable_raw_mode",
                "control": None,
                "n_dates": 0,
                "valid_dates": 0,
                "status_counts": {},
                "mean": None,
                "mean_abs": None,
                "max_abs": None,
            }
        raise KeyError(key)


def _load_candidate_prepared_for_parent(root: Path | None = None) -> dict[str, Any]:
    """Feed inherited payload builders without adding raw-only fields to R681."""
    return _ParentPayloadCompat(_load_candidate_prepared(root))


def candidate_factor_binding(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    factor = V4_BASE.runner._read_r661a_factor_row(root)
    specs = shared._r661a().factor_specs()
    spec = specs.get(FACTOR_ID)
    if spec is None:
        raise RuntimeError(f"R681 {FACTOR_ID} is missing from the frozen factor library")
    if (
        factor.get("definition_fingerprint") != EXPECTED_FACTOR_DEFINITION
        or spec.get("definition_fingerprint") != EXPECTED_FACTOR_DEFINITION
    ):
        raise RuntimeError("R681 net-debt-improvement definition fingerprint changed")
    if not spec.get("computable"):
        raise RuntimeError("R681 net-debt-improvement is not computable")
    if (
        spec.get("pit_status") != "verified"
        or spec.get("future_data_status") != "clear"
        or bool(spec.get("lookahead_blocked"))
    ):
        raise RuntimeError("R681 net-debt-improvement spec PIT/future-data status changed")
    if spec.get("declared_direction") != "high":
        raise RuntimeError("R681 net-debt-improvement spec declared direction is not high")

    coverage = factor.get("coverage") or {}
    coverage_full = float(factor.get("coverage_ratio_full") or 0.0)
    if abs(coverage_full - EXPECTED_FACTOR_COVERAGE) > 1e-6:
        raise RuntimeError("R681 net-debt-improvement full coverage changed")
    coverage_windows: dict[str, float] = {}
    coverage_constant_or_single_dates: dict[str, int] = {}
    for name, expected in EXPECTED_FACTOR_COVERAGE_WINDOWS.items():
        row = coverage.get(name) or {}
        actual = _number(row.get("factor_non_null_ratio"))
        if actual is None or abs(actual - expected) > 1e-6:
            raise RuntimeError(f"R681 net-debt-improvement {name} coverage changed")
        constant_dates = row.get("constant_or_single_dates")
        if isinstance(constant_dates, bool) or not isinstance(constant_dates, int):
            raise RuntimeError(f"R681 net-debt-improvement {name} constant_or_single_dates changed")
        if constant_dates != EXPECTED_CONSTANT_OR_SINGLE_DATES[name]:
            raise RuntimeError(f"R681 net-debt-improvement {name} constant_or_single_dates changed")
        minimum_cross_section = row.get("minimum_cross_section")
        if minimum_cross_section != EXPECTED_MIN_CROSS_SECTION[name]:
            raise RuntimeError(f"R681 net-debt-improvement {name} minimum cross-section changed")
        coverage_windows[name] = actual
        coverage_constant_or_single_dates[name] = constant_dates

    orientation = factor.get("orientation") or {}
    original_train_t = _number(orientation.get("original_train_partial_nw_t"))
    reversed_train_t = _number(orientation.get("reversed_train_partial_nw_t"))
    if (
        original_train_t is None
        or abs(original_train_t - EXPECTED_ORIGINAL_TRAIN_PARTIAL_NW_T) > 1e-6
    ):
        raise RuntimeError("R681 net-debt-improvement original train partial NW t changed")
    if reversed_train_t is None or abs(reversed_train_t - EXPECTED_TRAIN_PARTIAL_NW_T) > 1e-6:
        raise RuntimeError("R681 net-debt-improvement reversed train partial NW t changed")
    if int(orientation.get("selected_sign") or 0) != -1:
        raise RuntimeError(
            "R681 net-debt-improvement selected sign is not the frozen low direction"
        )
    if orientation.get("selected_orientation") != "reversed":
        raise RuntimeError("R681 net-debt-improvement selected orientation is not reversed")
    if orientation.get("base_orientation_source") != "declared_high":
        raise RuntimeError("R681 net-debt-improvement base orientation source is not declared_high")
    if (
        orientation.get("validation_used") is not False
        or orientation.get("recent_used") is not False
    ):
        raise RuntimeError("R681 net-debt-improvement orientation used validation/recent")
    if factor.get("declared_direction") != "high":
        raise RuntimeError("R681 net-debt-improvement declared direction is not high")

    selected_ic = (factor.get("partial_ic") or {}).get("selected") or {}
    selected_t = {
        window: _number((selected_ic.get(window) or {}).get("nw_t_directional"))
        for window in ("train", "full", "validation", "recent")
    }
    expected_t = {
        "train": EXPECTED_TRAIN_PARTIAL_NW_T,
        "full": EXPECTED_FULL_PARTIAL_NW_T,
        "validation": EXPECTED_VALIDATION_PARTIAL_NW_T,
        "recent": EXPECTED_RECENT_PARTIAL_NW_T,
    }
    for window, expected in expected_t.items():
        actual = selected_t[window]
        if actual is None or abs(actual - expected) > 1e-6:
            raise RuntimeError(f"R681 net-debt-improvement {window} selected partial NW t changed")

    if (
        factor.get("disposition") != "state_candidate"
        or factor.get("disposition_reason")
        != "train_positive_validation_or_recent_negative_posthoc_only"
        or factor.get("candidate_eligible") is not False
        or factor.get("candidate_ineligibility_reason") != "same_axis_prior_component:uf_merton_dd"
        or factor.get("candidate_decision") is not None
        or factor.get("candidate_decision_reason") is not None
        or factor.get("state_alpha_status") != "not_validated"
    ):
        raise RuntimeError("R681 net-debt-improvement lineage or candidate decision changed")
    if factor.get("pit_status") != "verified" or factor.get("future_data_status") != "clear":
        raise RuntimeError("R681 net-debt-improvement PIT/future-data status changed")
    if bool(factor.get("lookahead_blocked")):
        raise RuntimeError("R681 net-debt-improvement lookahead_blocked is not false")

    baseline = factor.get("baseline_correlation") or {}
    baseline_corr = _number(baseline.get("mean_signed"))
    baseline_abs_corr = _number(baseline.get("abs_mean_signed"))
    if (
        baseline_corr is None
        or abs(baseline_corr - EXPECTED_BASELINE_SIGNED_MEAN_CORR) > 1e-6
        or baseline_abs_corr is None
        or abs(baseline_abs_corr - EXPECTED_BASELINE_ABS_MEAN_CORR) > 1e-6
    ):
        raise RuntimeError("R681 net-debt-improvement baseline correlation changed")
    max_abs_baseline_corr = _number(factor.get("max_abs_baseline_corr"))
    if (
        max_abs_baseline_corr is None
        or abs(max_abs_baseline_corr - EXPECTED_BASELINE_ABS_MEAN_CORR) > 1e-6
    ):
        raise RuntimeError("R681 net-debt-improvement max_abs_baseline_corr changed")

    axis = factor.get("axis")
    if axis != {"axis": "merton_distance_to_default", "peer_to": "uf_merton_dd"}:
        raise RuntimeError("R681 net-debt-improvement axis changed")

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
        raise RuntimeError("R681 net-debt-improvement lookahead audit did not pass")

    return {
        "factor_id": FACTOR_ID,
        "label": factor.get("label"),
        "direction": FACTOR_DIRECTION,
        "declared_direction": factor.get("declared_direction"),
        "selected_sign": int(orientation.get("selected_sign") or 0),
        "selected_orientation": orientation.get("selected_orientation"),
        "base_orientation_source": orientation.get("base_orientation_source"),
        "mode": FACTOR_MODE,
        "weight": CANDIDATE_WEIGHT,
        "score_field": SCORE_FIELD,
        "definition_fingerprint": EXPECTED_FACTOR_DEFINITION,
        "pit_status": factor.get("pit_status"),
        "pit_basis": "financial announcement-date PIT; missing quarters remain null",
        "future_data_status": factor.get("future_data_status"),
        "lookahead_blocked": bool(factor.get("lookahead_blocked")),
        "computable": bool(spec.get("computable")),
        "coverage_full": round(coverage_full, 6),
        "coverage_windows": {
            name: round(float(value), 6) for name, value in coverage_windows.items()
        },
        "coverage_constant_or_single_dates": coverage_constant_or_single_dates,
        "coverage_limited": COVERAGE_LIMITED,
        "coverage_min_cross_section": dict(EXPECTED_MIN_CROSS_SECTION),
        "train_partial_nw_t": selected_t["train"],
        "original_train_partial_nw_t": original_train_t,
        "reversed_train_partial_nw_t": reversed_train_t,
        "full_partial_nw_t": selected_t["full"],
        "validation_partial_nw_t": selected_t["validation"],
        "recent_partial_nw_t": selected_t["recent"],
        "baseline_abs_mean_corr": baseline_abs_corr,
        "baseline_signed_mean_corr": baseline_corr,
        "max_abs_baseline_corr": max_abs_baseline_corr,
        "axis": axis,
        "same_axis_peer": axis["peer_to"],
        "lookahead_prefix_pass": prefix_pass,
        "lookahead_static_pass": static_pass,
        "source_disposition": factor.get("disposition"),
        "source_disposition_reason": factor.get("disposition_reason"),
        "source_candidate_eligible": factor.get("candidate_eligible"),
        "source_ineligibility_reason": factor.get("candidate_ineligibility_reason"),
        "source_candidate_decision": factor.get("candidate_decision"),
        "source_candidate_decision_reason": factor.get("candidate_decision_reason"),
        "source_state_alpha_status": factor.get("state_alpha_status"),
        "source_is_state_candidate": True,
        "is_state_candidate": False,
        "posthoc_state_label_inherited": False,
        "mechanism_hypothesis": MECHANISM_HYPOTHESIS,
        "candidate_lineage": copy.deepcopy(CANDIDATE_LINEAGE),
    }


def _bind_prior_research(
    root: Path,
    *,
    prefix: str,
    expected_research_id: str,
    result_path: str,
    preregistration_path: str,
    runner_path: str,
) -> dict[str, Any]:
    result = root / result_path
    preregistration = root / preregistration_path
    runner = root / runner_path
    result_sha256 = verify_sidecar(result)
    preregistration_sha256 = verify_sidecar(preregistration)
    runner_sha256 = sha256(runner)
    result_payload = json.loads(result.read_text(encoding="utf-8"))
    preregistration_payload = json.loads(preregistration.read_text(encoding="utf-8"))
    expected_runner = _relative(runner, root)
    if result_payload.get("research_id") != expected_research_id:
        raise RuntimeError(f"R681 prior binding {prefix} result research_id changed")
    if preregistration_payload.get("research_id") != expected_research_id:
        raise RuntimeError(f"R681 prior binding {prefix} preregistration research_id changed")
    if result_payload.get("runner") != expected_runner:
        raise RuntimeError(f"R681 prior binding {prefix} result runner path changed")
    if preregistration_payload.get("runner") != expected_runner:
        raise RuntimeError(f"R681 prior binding {prefix} preregistration runner path changed")
    if result_payload.get("runner_sha256") != runner_sha256:
        raise RuntimeError(f"R681 prior binding {prefix} result runner hash changed")
    if preregistration_payload.get("runner_sha256") != runner_sha256:
        raise RuntimeError(f"R681 prior binding {prefix} prereg runner hash changed")
    return {
        f"{prefix}_result_path": result_path,
        f"{prefix}_result_sha256": result_sha256,
        f"{prefix}_result_conclusion": result_payload.get("conclusion"),
        f"{prefix}_preregistration_path": preregistration_path,
        f"{prefix}_preregistration_sha256": preregistration_sha256,
        f"{prefix}_runner_path": expected_runner,
        f"{prefix}_runner_sha256": runner_sha256,
    }


def prior_negative_binding(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    sources = (
        {
            "prefix": "r680",
            "expected_research_id": "R680",
            "result_path": "data/factor_research/research/r680_momentum_20d_result.json",
            "preregistration_path": (
                "data/factor_research/research/r680_momentum_20d_preregistration.json"
            ),
            "runner_path": "scripts/research_r680_momentum_20d_reverse.py",
        },
        {
            "prefix": "r679",
            "expected_research_id": "R679",
            "result_path": ("data/factor_research/research/r679_cash_flow_stability_result.json"),
            "preregistration_path": (
                "data/factor_research/research/r679_cash_flow_stability_preregistration.json"
            ),
            "runner_path": "scripts/research_r679_cash_flow_stability_residual.py",
        },
        {
            "prefix": "r678",
            "expected_research_id": "R678",
            "result_path": "data/factor_research/research/r678_analyst_rating_result.json",
            "preregistration_path": (
                "data/factor_research/research/r678_analyst_rating_preregistration.json"
            ),
            "runner_path": "scripts/research_r678_analyst_rating_change_residual.py",
        },
        {
            "prefix": "r677a",
            "expected_research_id": "R677A",
            "result_path": "data/factor_research/research/r677a_turnover_z_result.json",
            "preregistration_path": (
                "data/factor_research/research/r677a_turnover_z_preregistration.json"
            ),
            "runner_path": "scripts/research_r677a_turnover_z_recovery.py",
        },
        {
            "prefix": "r676v5",
            "expected_research_id": "R676V5",
            "result_path": (
                "data/factor_research/research/r676_vol_price_corr_residual_v5_result.json"
            ),
            "preregistration_path": (
                "data/factor_research/research/r676_vol_price_corr_residual_v5_preregistration.json"
            ),
            "runner_path": "scripts/research_r676_vol_price_corr_residual_v5.py",
        },
        {
            "prefix": "r661a",
            "expected_research_id": "R661A",
            "result_path": (
                "data/factor_research/research/r661a_full_library_incremental_screen_result.json"
            ),
            "preregistration_path": (
                "data/factor_research/research/"
                "r661a_full_library_incremental_screen_preregistration.json"
            ),
            "runner_path": "scripts/research_r661a_full_library_incremental_screen.py",
        },
        {
            "prefix": "r673a",
            "expected_research_id": "R673A",
            "result_path": (
                "data/factor_research/research/r673a_runtime_score_weight_recovery_result.json"
            ),
            "preregistration_path": (
                "data/factor_research/research/"
                "r673a_runtime_score_weight_recovery_preregistration.json"
            ),
            "runner_path": "scripts/research_r673a_runtime_score_weight_recovery.py",
        },
        {
            "prefix": "r657a",
            "expected_research_id": "R657A",
            "result_path": "data/factor_research/research/r657a_k6_cash_quality_result.json",
            "preregistration_path": (
                "data/factor_research/research/r657a_k6_cash_quality_preregistration.json"
            ),
            "runner_path": "scripts/research_r657a_k6_cash_quality.py",
        },
        {
            "prefix": "r570",
            "expected_research_id": "R570",
            "result_path": (
                "data/factor_research/research/r570_net_debt_to_equity_improvement_result.json"
            ),
            "preregistration_path": (
                "data/factor_research/research/"
                "r570_net_debt_to_equity_improvement_preregistration.json"
            ),
            "runner_path": "scripts/research_r570_net_debt_to_equity_improvement.py",
        },
    )
    binding: dict[str, Any] = {}
    for source in sources:
        binding.update(_bind_prior_research(root, **source))
    if binding["r680_result_conclusion"] != "diagnostic_only":
        raise RuntimeError("R681 R680 prior binding conclusion changed")
    if binding["r570_result_conclusion"] != "rejected":
        raise RuntimeError("R681 R570 prior binding conclusion changed")
    binding["r570_prior_negative_knowledge"] = {
        "research_id": "R570",
        "conclusion": "rejected",
        "role": "prior_negative_knowledge_only",
        "legacy_methodology": (
            "R570 used the older statistical screen requiring train and validation IC to be "
            "positive together with train/validation industry and size neutralization gates; "
            "it was not a portfolio return test."
        ),
        "does_not_validate_r681": True,
        "does_not_falsify_r681": True,
        "used_for_r681_selection": False,
    }
    return binding


def _source_result_hashes(root: Path) -> list[str]:
    prior = prior_negative_binding(root)
    return [
        prior[f"{prefix}_result_sha256"]
        for prefix in (
            "r680",
            "r679",
            "r678",
            "r677a",
            "r676v5",
            "r661a",
            "r673a",
            "r657a",
            "r570",
        )
    ]


def standard_validation_declaration() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "suite_version": "v1",
        "gbm": {
            "required": False,
            "status": "not_applicable",
            "reason": "R681 is a fixed historical diagnostic_simulation, not project_formal or synthetic_market_stress.",
        },
        "parameter_mc": {
            "required": False,
            "status": "fixed_frozen",
            "reason": "Exactly one fixed net_debt_to_equity_improvement_yoy low raw candidate plus the R673 equal control replay; no parameter search.",
        },
    }


def scientific_design() -> dict[str, Any]:
    return {
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": (
            "Does one predeclared net_debt_to_equity_improvement_yoy direction=low raw weight=0.05 "
            "mechanism hypothesis improve cost-adjusted train return versus the "
            "R673 equal p10/c3 control?"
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
        "related_tested_factor_disclosure": {
            "same_axis_peer": "uf_merton_dd",
            "axis": {"axis": "merton_distance_to_default", "peer_to": "uf_merton_dd"},
            "independent_confirmation_sample": False,
            "baseline_signed_mean_corr": EXPECTED_BASELINE_SIGNED_MEAN_CORR,
            "baseline_abs_mean_corr": EXPECTED_BASELINE_ABS_MEAN_CORR,
            "max_abs_baseline_corr": EXPECTED_BASELINE_ABS_MEAN_CORR,
            "source_disposition": "state_candidate",
            "source_state_alpha_status": "not_validated",
            "source_candidate_eligible": False,
            "source_ineligibility_reason": "same_axis_prior_component:uf_merton_dd",
            "source_candidate_decision": None,
            "source_candidate_decision_reason": None,
        },
        "coverage_disclosure": {
            "coverage_limited": COVERAGE_LIMITED,
            "factor_source_coverage_windows": dict(EXPECTED_FACTOR_COVERAGE_WINDOWS),
            "candidate_coverage_windows": dict(EXPECTED_CANDIDATE_COVERAGE_WINDOWS),
            "constant_or_single_dates": dict(EXPECTED_CONSTANT_OR_SINGLE_DATES),
            "minimum_cross_section": dict(EXPECTED_MIN_CROSS_SECTION),
            "event_sparse_window_threshold": MIN_EVENT_SPARSE_WINDOW_COVERAGE,
            "missing_policy": "null_no_zero_fill",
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
            "R661A classifies net_debt_to_equity_improvement_yoy as state_candidate with "
            "state_alpha_status=not_validated, candidate_eligible=false and "
            "candidate_ineligibility_reason=same_axis_prior_component:uf_merton_dd; "
            "candidate_decision and candidate_decision_reason are null. R681 is a new "
            "predeclared mechanism hypothesis; it does not inherit, validate or promote "
            "that posthoc state label."
        ),
        (
            "R661A selects direction=low from its train-only reversed orientation against "
            "declared_high; selected partial NW t is +2.276400 train, +1.409771 full, "
            "+1.729098 validation and -1.915742 recent. Validation and recent values are "
            "disclosed only and are not used for R681 selection or reorientation."
        ),
        (
            "R681 is a coverage-limited financial-factor diagnostic. Source factor non-null "
            "coverage is full/train/validation/recent=0.926542/0.876298/1.0/1.0, with "
            "constant_or_single_dates=71 in full and train. Candidate-rank coverage is "
            "f1/f2/f3/full/train/validation/recent="
            "0.514485/0.997692/0.998889/0.925972/0.875339/1.0/1.0. Missing values remain "
            "null and are never filled with zero. MIN_EVENT_SPARSE_WINDOW_COVERAGE="
            f"{MIN_EVENT_SPARSE_WINDOW_COVERAGE:.6f}."
        ),
        (
            "R661A axis is merton_distance_to_default with same-axis prior component "
            "uf_merton_dd, so R681 is not an independent confirmation sample. Baseline "
            "signed/absolute mean correlation is -0.029819 / 0.029819 and cannot be treated "
            "as independent evidence."
        ),
        (
            "R681 uses only the fixed direction=low raw weight=0.05 candidate; no residual, "
            "high, 0.10, blend, state-gate, horizon, weight or other grid is tested."
        ),
        (
            "Candidate rank is the daily low-direction percentile of "
            "net_debt_to_equity_improvement_yoy; missing values remain null and are never "
            "filled with zero."
        ),
        (
            "Selection uses only train mean incremental excess annual and compounded "
            "incremental return. Sharpe, MDD, bootstrap, concentration and "
            "single-month/single-window metrics are disclosure only and cannot veto."
        ),
        "Validation is confirmation only and recent is disclosure only; neither is used for selection.",
        (
            "R681 reuses 12 saved R673 equal control manifests as deterministic "
            "non-evidence replays and adds 12 new formal historical candidate runs."
        ),
        (
            "R681 uses the fixed current 283-symbol pool with hs300=False; "
            "historical_pit_claim=false and survivorship/selection bias remain."
        ),
        (
            "R680, R679, R678, R677A, R676V5, R661A, R673A and R657A are bound as prior "
            "research evidence, not R681 positive evidence. R570 is prior negative "
            "knowledge only: its old statistical screen required train and validation IC "
            "plus industry/size neutralization and concluded rejected; it neither validates "
            "nor falsifies R681 under the current research protocol."
        ),
        "No active version, orders, paper targets, network collection or scheduled task.",
    ]


def _strip_residual_fields(payload: dict[str, Any]) -> None:
    """Remove inherited parent-only residual keys from the R681 contract."""
    for container in (payload, payload.get("parameters") or {}, payload.get("gates") or {}):
        for key in [key for key in container if "residual" in str(key).lower()]:
            container.pop(key, None)


def _preregistration_payload(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    payload = _R677A_PREREGISTRATION_PAYLOAD(root)
    loaded = _load_candidate_prepared(root)
    prior = prior_negative_binding(root)
    design = scientific_design()
    raw_binding = {
        "semantics": "daily low-direction percentile rank of net_debt_to_equity_improvement_yoy",
        "candidate_direction": FACTOR_DIRECTION,
        "coverage_limited": COVERAGE_LIMITED,
        "factor_source_coverage_windows": dict(EXPECTED_FACTOR_COVERAGE_WINDOWS),
        "candidate_coverage_windows": dict(EXPECTED_CANDIDATE_COVERAGE_WINDOWS),
        "constant_or_single_dates": dict(EXPECTED_CONSTANT_OR_SINGLE_DATES),
        "missing_policy": "null_no_zero_fill",
        "event_sparse_window_threshold": MIN_EVENT_SPARSE_WINDOW_COVERAGE,
        "score_coverage_threshold": MIN_SCORE_COVERAGE,
        "minimum_window_candidate_coverage": EXPECTED_MIN_WINDOW_CANDIDATE_COVERAGE,
        "candidate_raw_rank_field": RAW_RANK_FIELD,
        "score_field": SCORE_FIELD,
        "min_cross_section": MIN_CROSS_SECTION,
        "helper": (
            "scripts/research_r675_vwap_bias_reverse.py:"
            "candidate_rank_frame/_materialize_candidate_scores"
        ),
        "helper_sha256": sha256(root / "scripts/research_r675_vwap_bias_reverse.py"),
        "coverage": loaded["candidate_coverage"],
    }
    payload["research_id"] = RESEARCH_ID
    payload["research_type"] = RESEARCH_TYPE
    payload["runner"] = RUNNER
    payload["runner_sha256"] = sha256(Path(__file__).resolve())
    payload["question"] = design["question"]
    payload["hypothesis"] = design["hypothesis"]
    payload["data_source"] = (
        "project_local_fixed_283_R659A_R657A_K7_cash_quality_net_debt_to_equity_improvement_yoy_low_raw_no_network"
    )
    payload["created_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    inputs = {
        key: value
        for key, value in (payload.get("input_hashes") or {}).items()
        if not key.startswith(("r677_", "r677a_", "recovery", "r679_"))
    }
    inputs.update(
        {
            "r681_runner_sha256": sha256(Path(__file__).resolve()),
            "r681_test_sha256": sha256(root / TEST_PATH.relative_to(ROOT)),
            "r681_spec_sha256": sha256(root / SPEC_PATH.relative_to(ROOT)),
            "r681_plan_sha256": sha256(root / PLAN_PATH.relative_to(ROOT)),
            "r681_run_plan_sha256": canonical_sha256(run_plan()),
            "r681_selection_protocol_sha256": canonical_sha256(selection_protocol()),
            "r681_scientific_design_sha256": canonical_sha256(design),
            "r681_prior_negative_binding_sha256": canonical_sha256(prior),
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
            "related_tested_factor_disclosure": design["related_tested_factor_disclosure"],
            "mechanism_hypothesis": MECHANISM_HYPOTHESIS,
            "candidate_policy": candidate_policy(),
            "candidate_factor_binding": loaded["candidate_binding"],
            "candidate_coverage": loaded["candidate_coverage"],
            "candidate_coverage_limited": COVERAGE_LIMITED,
            "candidate_score_field": SCORE_FIELD,
            "score_field": V4_BASE.BASELINE_SCORE_FIELD,
            "baseline_score_field": V4_BASE.BASELINE_SCORE_FIELD,
            "raw_binding": raw_binding,
            "prior_negative_binding": prior,
            "prior_negative_binding_sha256": canonical_sha256(prior),
            "known_limits": known_limits(),
        }
    )
    parameters.pop("recovery_binding", None)
    parameters.pop("recovery_binding_sha256", None)
    _strip_residual_fields(payload)
    helpers = {
        key: value
        for key, value in (parameters.get("bound_research_helpers") or {}).items()
        if "r677_turnover_z_rank_residual.py" not in key
        and "test_research_r677_turnover_z_rank_residual.py" not in key
        and "r677a_turnover_z_recovery.py" not in key
        and "test_research_r677a_turnover_z_recovery.py" not in key
        and "r679_cash_flow_stability" not in key
    }
    helpers[RUNNER] = {
        "owner_research_id": RESEARCH_ID,
        "role": "R681 net_debt_to_equity_improvement_yoy low raw runner",
        "sha256": sha256(Path(__file__).resolve()),
    }
    helpers[_relative(root / TEST_PATH.relative_to(ROOT), root)] = {
        "owner_research_id": RESEARCH_ID,
        "role": "R681 focused contract tests",
        "sha256": sha256(root / TEST_PATH.relative_to(ROOT)),
    }
    parameters["bound_research_helpers"] = helpers
    gates = payload.setdefault("gates", {})
    for key in ("recovery_binding", "recovery_binding_sha256", "recovery_scope"):
        gates.pop(key, None)
    gates.pop("r677_preflight_attempt_is_formal_result", None)
    gates.update(
        {
            "selection_protocol": selection_protocol(),
            "selection_protocol_sha256": canonical_sha256(selection_protocol()),
            "selection_scope": "train_only",
            "validation_used_for_selection": False,
            "recent_used_for_selection": False,
            "candidate_lineage": copy.deepcopy(CANDIDATE_LINEAGE),
            "candidate_coverage_limited": COVERAGE_LIMITED,
            "r570_prior_negative_binding": prior["r570_prior_negative_knowledge"],
            "prior_negative_binding": prior,
            "prior_negative_binding_sha256": canonical_sha256(prior),
            "known_limits": known_limits(),
        }
    )
    payload["falsification_checks"] = [
        "R681 is a new predeclared net-debt-improvement mechanism hypothesis, not inheritance or validation of R661A's posthoc state label",
        "R661A is state_candidate/not_validated with candidate_eligible=false, candidate_ineligibility_reason=same_axis_prior_component:uf_merton_dd, candidate_decision=null and candidate_decision_reason=null",
        "direction=low comes from R661A's train-only reversed orientation against declared_high, not validation/recent reselection",
        "selected partial NW t +2.276400 train, +1.409771 full, +1.729098 validation and -1.915742 recent are disclosed; validation and recent do not select",
        "R661A axis is merton_distance_to_default with peer_to uf_merton_dd; baseline signed/absolute mean corr -0.029819/0.029819 is not independent confirmation",
        "source factor coverage is full/train/validation/recent=0.926542/0.876298/1.0/1.0 with full/train constant_or_single_dates=71; candidate-rank coverage is f1/f2/f3/full/train/validation/recent=0.514485/0.997692/0.998889/0.925972/0.875339/1.0/1.0; missing remains null with no zero fill",
        "the only candidate is net_debt_to_equity_improvement_yoy direction=low raw weight=0.05",
        "no residual, high, 0.10, blend, state-gate, horizon, weight or other grid is tested",
        "train mean incremental excess and compounded incremental return are the only selection gates",
        "Sharpe, MDD, bootstrap, concentration and single-month/single-window metrics are disclosure only and cannot veto",
        "validation is confirmation-only and recent is never selected",
        "12 candidate formal runs plus 12 exact R673 equal control manifest replays only",
        "fixed 283 symbols, hs300=False, cutoff 2026-11-05, local historical data only, no network or scheduled task",
        "R680/R679/R678/R677A/R676V5/R661A/R673A/R657A are bound prior research evidence and are not reinterpreted as R681 positive evidence",
        "R570 rejected under its old statistical methodology is prior negative knowledge only and neither validates nor falsifies R681",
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
        raise ValueError("R681 must run against repository root")
    frozen = V4_BASE.runner.ResearchPreregistration.model_validate_json(PREREG_PATH.read_bytes())
    if frozen.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R681 runner changed after preregistration")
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
            raise RuntimeError(f"R681 frozen {field} changed")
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
        "prior_negative_binding": prior_negative_binding(root or ROOT),
        "output_policy": output_policy(),
    }


def _formal_run(
    binding: Mapping[str, Any],
    row: Mapping[str, Any],
    prepared_binding: Mapping[str, Any],
) -> dict[str, Any]:
    run = V4_BASE.runner._formal_run(binding, row, prepared_binding)
    run["label"] = f"r681_{row['variant']}_{row['window']}_{row['cost']}"
    run["source"] = "R681 candidate formal net_debt_to_equity_improvement_yoy low raw 0.05 run"
    return run


def _parameter_artifacts(
    parameter_mc: dict[str, Any], output_directory: Path
) -> tuple[list[dict[str, str]], list[tuple[str, bytes]]]:
    points = parameter_mc.get("grid") or []
    if not points:
        raise RuntimeError("R681 parameter artifacts require non-empty grid")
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
        prefix="r681_net_debt_improvement",
    )
    if len(built) != 3:
        raise RuntimeError("R681 requires exactly three parameter PNGs")
    paths = [output / str(item["path"]) for item in built]
    if any(not path.is_file() or path.stat().st_size == 0 for path in paths):
        raise RuntimeError("R681 parameter artifact missing or empty")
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
                    seed=68100 + index,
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
            "R681 tests exactly one fixed net_debt_to_equity_improvement_yoy low raw candidate "
            "against the R673 equal control replay."
        ),
        "selection_policy": selection_protocol()["version"],
        "selection_protocol": selection_protocol(),
        "selection_protocol_sha256": canonical_sha256(selection_protocol()),
        "recent_used_for_selection": False,
        "candidate_lineage": copy.deepcopy(CANDIDATE_LINEAGE),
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
        with tempfile.TemporaryDirectory(prefix="r681_parameter_plots_") as raw:
            manifest, attachments = _parameter_artifacts(parameter_mc, Path(raw))
    else:
        manifest, attachments = _parameter_artifacts(parameter_mc, Path(artifact_directory))
    parameter_mc["artifacts"] = manifest
    receipt = V4_BASE.runner.build_standard_validation_receipt(
        {
            "required": False,
            "status": "not_applicable",
            "reason": "R681 is a fixed historical diagnostic_simulation.",
        },
        parameter_mc,
        artifacts=manifest,
    )
    checked = V4_BASE.runner.check_standard_validation_constraints(
        receipt, research_type=RESEARCH_TYPE
    )
    if not checked["pass"]:
        raise RuntimeError(f"R681 standard validation failed: {checked['errors']}")
    return receipt, parameter_mc, attachments


def preflight(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    binding = _verify_binding(root)
    loaded = _load_candidate_prepared(root)
    records = V4_BASE.runner.control_records(root)
    candidate = V4_BASE.runner.prepare_candidate_bindings(loaded)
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
        "candidate_mode_raw": loaded["candidate_binding"]["mode"] == "raw",
        "candidate_weight_0p05": loaded["candidate_binding"]["weight"] == 0.05,
        "candidate_coverage_full": abs(
            float(loaded["candidate_coverage"]["raw"]) - EXPECTED_CANDIDATE_COVERAGE_WINDOWS["full"]
        )
        <= 1e-6,
        "candidate_coverage_windows_exact": all(
            abs(
                float(loaded["candidate_coverage"]["window_candidate_coverage"].get(name, -1.0))
                - expected
            )
            <= 1e-6
            for name, expected in EXPECTED_CANDIDATE_COVERAGE_WINDOWS.items()
        ),
        "candidate_constant_or_single_dates_exact": (
            loaded["candidate_coverage"]["constant_or_single_dates"]
            == EXPECTED_CONSTANT_OR_SINGLE_DATES
        ),
        "candidate_coverage_limited_disclosed": (
            loaded["candidate_coverage"]["coverage_limited"] is True
            and loaded["candidate_coverage"]["missing_policy"] == "null_no_zero_fill"
            and loaded["candidate_coverage"]["event_sparse_window_threshold"]
            == MIN_EVENT_SPARSE_WINDOW_COVERAGE
        ),
        "candidate_min_window_coverage": abs(
            float(loaded["candidate_coverage"]["minimum_window_candidate_coverage"])
            - EXPECTED_MIN_WINDOW_CANDIDATE_COVERAGE
        )
        <= 1e-6,
        "candidate_minimum_at_or_above_threshold": float(
            loaded["candidate_coverage"]["minimum_window_candidate_coverage"]
        )
        >= MIN_EVENT_SPARSE_WINDOW_COVERAGE,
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
        "lineage_state_candidate_disclosed": (
            loaded["candidate_binding"]["source_disposition"] == "state_candidate"
            and loaded["candidate_binding"]["source_disposition_reason"]
            == "train_positive_validation_or_recent_negative_posthoc_only"
            and loaded["candidate_binding"]["source_candidate_eligible"] is False
            and loaded["candidate_binding"]["source_ineligibility_reason"]
            == "same_axis_prior_component:uf_merton_dd"
            and loaded["candidate_binding"]["source_candidate_decision"] is None
            and loaded["candidate_binding"]["source_candidate_decision_reason"] is None
            and loaded["candidate_binding"]["source_state_alpha_status"] == "not_validated"
            and loaded["candidate_binding"]["axis"]
            == {"axis": "merton_distance_to_default", "peer_to": "uf_merton_dd"}
            and loaded["candidate_binding"]["source_is_state_candidate"] is True
            and loaded["candidate_binding"]["is_state_candidate"] is False
            and loaded["candidate_binding"]["posthoc_state_label_inherited"] is False
        ),
        "baseline_correlation_exact": (
            abs(
                float(loaded["candidate_binding"]["baseline_signed_mean_corr"])
                - EXPECTED_BASELINE_SIGNED_MEAN_CORR
            )
            <= 1e-6
            and abs(
                float(loaded["candidate_binding"]["baseline_abs_mean_corr"])
                - EXPECTED_BASELINE_ABS_MEAN_CORR
            )
            <= 1e-6
        ),
        "pit_verified_and_future_clear": (
            loaded["candidate_binding"]["pit_status"] == "verified"
            and loaded["candidate_binding"]["future_data_status"] == "clear"
            and loaded["candidate_binding"]["lookahead_blocked"] is False
        ),
        "raw_only_no_high_010_blend_state_gate": (
            candidate_policy()["raw_variant"] is True
            and candidate_policy()["low_direction"] is True
            and candidate_policy()["weight_grid"] is False
            and candidate_policy()["blend"] is False
            and candidate_policy()["state_gate"] is False
        ),
        "r570_prior_negative_bound": (
            prior_negative_binding(root)["r570_prior_negative_knowledge"]["used_for_r681_selection"]
            is False
        ),
        "no_active": output_policy()["active_version"] is None,
    }
    if not all(checks.values()):
        raise RuntimeError(
            f"R681 preflight failed: {[key for key, value in checks.items() if not value]}"
        )
    return {
        "research_id": RESEARCH_ID,
        "status": "pass",
        "preregistration_sha256": binding["preregistration_sha256"],
        "checks": checks,
        "counts": run_plan()["counts"],
        "score_fingerprint": loaded["score_fingerprint"],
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
        raise RuntimeError("R681 publication requires non-empty parameter artifacts")
    markdown = markdown.replace("# R677A ", "# R681 ", 1)
    markdown = markdown.replace("# R677 ", "# R681 ", 1)
    return V4_BASE.runner.publish_research_artifacts(
        data_dir,
        preregistration_path=PREREG_PATH,
        result=result,
        markdown=markdown,
        operation="r681_net_debt_improvement_published",
        attachments=attachments,
    )


def _negative_knowledge() -> list[str]:
    return [
        (
            "R680 momentum_20d raw reversal and R679 cash-flow-stability residual "
            "results are bound prior diagnostic_only evidence, not R681 positive evidence."
        ),
        (
            "R678 analyst-rating residual, R677A turnover residual and R676V5 "
            "vol-price residual are prior negative knowledge."
        ),
        (
            "R661A net_debt_to_equity_improvement_yoy is state_candidate / not_validated, "
            "candidate_eligible=false because same_axis_prior_component:uf_merton_dd, with "
            "candidate_decision and candidate_decision_reason null; its posthoc state label "
            "is not inherited, validated or promoted."
        ),
        (
            "R570 net_debt_to_equity_improvement was rejected under the older statistical "
            "protocol requiring train and validation IC plus industry/size neutralization. "
            "It is prior negative knowledge only and neither validates nor falsifies R681."
        ),
        (
            "R681 is coverage-limited: source factor coverage is full/train/validation/"
            "recent=0.926542/0.876298/1.0/1.0 with 71 constant_or_single_dates in full and "
            "train; candidate-rank coverage has minimum f1=0.514485 and full/train="
            "0.925972/0.875339. Missing values remain null and are never zero-filled."
        ),
        (
            "No winner stops the net-debt-improvement axis; no residual/high/0.10/blend/"
            "state-gate/horizon/weight grid follows."
        ),
    ]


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


def _publish(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    if RESULT_PATH.exists() or MARKDOWN_PATH.exists() or ATTEMPT_PATH.exists():
        raise FileExistsError("R681 result or attempt already exists")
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
    records = V4_BASE.runner.control_records(root)
    candidate_prepared = V4_BASE.runner.prepare_candidate_bindings(loaded)
    runs: dict[str, dict[str, Any]] = {}
    for record in records:
        runs[f"{CONTROL_VARIANT}|{record['window']}|{record['cost']}"] = (
            V4_BASE.recovery._replay_one(loaded, record)
        )
    for row in run_plan()["new_runs"]:
        key = f"{row['variant']}|{row['window']}|{row['cost']}"
        runs[key] = _formal_run(loaded, row, candidate_prepared[key])
    if len(runs) != 24:
        raise RuntimeError("R681 evidence grid incomplete")
    point = V4_BASE.runner.aggregate_fold_point(runs)
    selection = select_candidate_increment(point)
    validation = V4_BASE.runner.validation_confirmation(selection, runs)
    selection["validation_confirmation"] = validation
    manifest_ids = [str(run["run_id"]) for run in runs.values()]
    manifest_hashes = [str(run["manifest_sha256"]) for run in runs.values()]
    if len(set(manifest_ids)) != 24 or len(set(manifest_hashes)) != 24:
        raise RuntimeError("R681 manifest uniqueness failed")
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
            "candidate_coverage_limited": COVERAGE_LIMITED,
            "r570_prior_negative_binding": prior["r570_prior_negative_knowledge"],
            "prior_negative_binding": prior,
        },
        "metrics": {
            "design": prereg_payload["parameters"],
            "runtime_binding": loaded["current_runtime_binding"],
            "candidate_binding": loaded["candidate_binding"],
            "candidate_coverage": loaded["candidate_coverage"],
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
                "# R681 K7 net_debt_to_equity_improvement_yoy low raw 0.05 反向机制检验",
                "",
                f"- 结论：`{conclusion}`；不是生产 alpha，不启用版本。",
                f"- winner：`{selection['selected_variant']}`；validation：`{validation['status']}`。",
                "- 12 条候选新正式 run，12 条 R673 equal control manifest 非证据 replay。",
                "- R661A 的 `state_candidate / not_validated` 仅作血缘披露；其 `candidate_eligible=false`（`same_axis_prior_component:uf_merton_dd`），`candidate_decision=null`、`candidate_decision_reason=null`。本轮是新的预先声明机制假设，不继承、验证或晋升该 posthoc state 标签。",
                "- direction=low 来自 R661A 的 train-only reversed orientation（declared_high 的反向），不是 validation/recent 回选；validation `+1.729098`、recent `-1.915742` 仅披露。",
                "- R661A 与 `uf_merton_dd` 同属 `merton_distance_to_default` 轴，不是独立确认样本；baseline signed/abs mean corr 为 `-0.029819 / 0.029819`。",
                "- 覆盖受限：源因子 full/train/validation/recent `0.926542 / 0.876298 / 1.0 / 1.0`，full/train 各有 `71` 个 `constant_or_single_dates`；candidate-rank f1/f2/f3/full/train/validation/recent 为 `0.514485 / 0.997692 / 0.998889 / 0.925972 / 0.875339 / 1.0 / 1.0`，最低 f1 低于 0.80，阈值按实际设为 `0.514485`；缺失保持 null，不填零。",
                "- R570 旧统计筛选结论为 `rejected`，但采用旧口径（train+validation IC 与行业/规模中性化）；仅作 prior negative knowledge，不验证也不否证本假设。",
                "- 固定为 `net_debt_to_equity_improvement_yoy` direction=low raw weight=0.05；不测试 residual、high、0.10、blend、state gate、期限或其他权重网格。",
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
    runtime_base._cost_view = shared._cost_view
    runtime_base._build_parameter_validation_artifacts = _parameter_artifacts
    raw_runtime = R675_RAW
    raw_runtime.RESEARCH_ID = RESEARCH_ID
    raw_runtime.RUNNER = RUNNER
    raw_runtime.FACTOR_ID = FACTOR_ID
    raw_runtime.FACTOR_DIRECTION = FACTOR_DIRECTION
    raw_runtime.FACTOR_MODE = FACTOR_MODE
    raw_runtime.CANDIDATE_WEIGHT = CANDIDATE_WEIGHT
    raw_runtime.CANDIDATE_VARIANT = CANDIDATE_VARIANT
    raw_runtime.CONTROL_VARIANT = CONTROL_VARIANT
    raw_runtime.VARIANTS = VARIANTS
    raw_runtime.SCORE_FIELD = SCORE_FIELD
    raw_runtime.BASELINE_SCORE_FIELD = V4_BASE.BASELINE_SCORE_FIELD
    raw_runtime.RAW_RANK_FIELD = RAW_RANK_FIELD
    raw_runtime.BASE_NUMERATOR_FIELD = BASE_NUMERATOR_FIELD
    raw_runtime.BASE_DENOMINATOR_FIELD = BASE_DENOMINATOR_FIELD
    raw_runtime.BASE_SCORE_CHECK_FIELD = BASE_SCORE_CHECK_FIELD
    raw_runtime.EXPECTED_FACTOR_DEFINITION = EXPECTED_FACTOR_DEFINITION
    raw_runtime.EXPECTED_FACTOR_COVERAGE = EXPECTED_FACTOR_COVERAGE
    raw_runtime.EXPECTED_TRAIN_PARTIAL_NW_T = EXPECTED_TRAIN_PARTIAL_NW_T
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
    runner_globals.RAW_RANK_FIELD = RAW_RANK_FIELD
    runner_globals.BASE_NUMERATOR_FIELD = BASE_NUMERATOR_FIELD
    runner_globals.BASE_DENOMINATOR_FIELD = BASE_DENOMINATOR_FIELD
    runner_globals.BASE_SCORE_CHECK_FIELD = BASE_SCORE_CHECK_FIELD
    runner_globals.EXPECTED_FACTOR_DEFINITION = EXPECTED_FACTOR_DEFINITION
    runner_globals.EXPECTED_FACTOR_COVERAGE = EXPECTED_FACTOR_COVERAGE
    runner_globals.EXPECTED_TRAIN_PARTIAL_NW_T = EXPECTED_TRAIN_PARTIAL_NW_T
    ENGINE.RESEARCH_ID = RESEARCH_ID
    ENGINE.RUNNER = RUNNER
    ENGINE.RESEARCH_PREREGISTRATION = RESEARCH_PREREGISTRATION
    ENGINE.PREREG_PATH = PREREG_PATH
    ENGINE.RESULT_PATH = RESULT_PATH
    ENGINE.MARKDOWN_PATH = MARKDOWN_PATH
    ENGINE.ATTEMPT_PATH = ATTEMPT_PATH
    ENGINE.TEST_PATH = TEST_PATH
    ENGINE.FACTOR_ID = FACTOR_ID
    ENGINE.FACTOR_DIRECTION = FACTOR_DIRECTION
    ENGINE.FACTOR_MODE = FACTOR_MODE
    ENGINE.CANDIDATE_WEIGHT = CANDIDATE_WEIGHT
    ENGINE.CANDIDATE_VARIANT = CANDIDATE_VARIANT
    ENGINE.VARIANTS = VARIANTS
    ENGINE.SCORE_FIELD = SCORE_FIELD
    ENGINE.RAW_RANK_FIELD = RAW_RANK_FIELD
    ENGINE.BASE_NUMERATOR_FIELD = BASE_NUMERATOR_FIELD
    ENGINE.BASE_DENOMINATOR_FIELD = BASE_DENOMINATOR_FIELD
    ENGINE.BASE_SCORE_CHECK_FIELD = BASE_SCORE_CHECK_FIELD
    ENGINE.EXPECTED_FACTOR_DEFINITION = EXPECTED_FACTOR_DEFINITION
    ENGINE.EXPECTED_FACTOR_COVERAGE = EXPECTED_FACTOR_COVERAGE
    ENGINE.EXPECTED_TRAIN_PARTIAL_NW_T = EXPECTED_TRAIN_PARTIAL_NW_T
    ENGINE.EXPECTED_VALIDATION_PARTIAL_NW_T = EXPECTED_VALIDATION_PARTIAL_NW_T
    ENGINE.MECHANISM_HYPOTHESIS = MECHANISM_HYPOTHESIS
    ENGINE.CANDIDATE_LINEAGE = copy.deepcopy(CANDIDATE_LINEAGE)
    ENGINE.run_plan = run_plan
    ENGINE.candidate_policy = candidate_policy
    ENGINE.candidate_spec = candidate_spec
    ENGINE.control_spec = control_spec
    ENGINE.selection_protocol = selection_protocol
    ENGINE.select_vwap_bias_increment = select_candidate_increment
    ENGINE.candidate_factor_binding = candidate_factor_binding
    ENGINE.scientific_design = scientific_design
    ENGINE.standard_validation_declaration = standard_validation_declaration
    ENGINE.known_limits = known_limits
    ENGINE._source_result_hashes = _source_result_hashes
    ENGINE._preregistration_payload = _preregistration_payload
    ENGINE.preflight = preflight
    ENGINE._formal_run = _formal_run
    ENGINE.standard_analysis = standard_analysis
    ENGINE._publish_artifacts = _publish_artifacts
    ENGINE._publish = _publish
    V4_BASE.prepare_candidate_bindings = V4_BASE.runner.prepare_candidate_bindings
    V4_BASE._load_candidate_prepared = _load_candidate_prepared_for_parent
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
    V4_BASE.BASE_NUMERATOR_FIELD = BASE_NUMERATOR_FIELD
    V4_BASE.BASE_DENOMINATOR_FIELD = BASE_DENOMINATOR_FIELD
    V4_BASE.BASE_SCORE_CHECK_FIELD = BASE_SCORE_CHECK_FIELD
    V4_BASE.EXPECTED_FACTOR_DEFINITION = EXPECTED_FACTOR_DEFINITION
    V4_BASE.EXPECTED_FACTOR_COVERAGE = EXPECTED_FACTOR_COVERAGE
    V4_BASE.EXPECTED_TRAIN_PARTIAL_NW_T = EXPECTED_TRAIN_PARTIAL_NW_T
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
                    "coverage_limited": COVERAGE_LIMITED,
                    "coverage_disclosure": {
                        "factor_source_coverage_windows": dict(EXPECTED_FACTOR_COVERAGE_WINDOWS),
                        "candidate_coverage_windows": dict(EXPECTED_CANDIDATE_COVERAGE_WINDOWS),
                        "constant_or_single_dates": dict(EXPECTED_CONSTANT_OR_SINGLE_DATES),
                        "event_sparse_window_threshold": MIN_EVENT_SPARSE_WINDOW_COVERAGE,
                        "missing_policy": "null_no_zero_fill",
                    },
                    "prior_negative_binding": prior_negative_binding(ROOT),
                    "factor": {
                        "factor_id": FACTOR_ID,
                        "definition_fingerprint": factor.get("definition_fingerprint"),
                        "coverage_full": factor.get("coverage_ratio_full"),
                        "coverage_windows": {
                            name: (factor.get("coverage", {}).get(name) or {}).get(
                                "factor_non_null_ratio"
                            )
                            for name in ("full", "train", "validation", "recent")
                        },
                        "constant_or_single_dates": {
                            name: (factor.get("coverage", {}).get(name) or {}).get(
                                "constant_or_single_dates"
                            )
                            for name in ("full", "train", "validation", "recent")
                        },
                        "original_train_partial_nw_t": (factor.get("orientation") or {}).get(
                            "original_train_partial_nw_t"
                        ),
                        "train_partial_nw_t": (
                            ((factor.get("partial_ic") or {}).get("selected") or {}).get("train")
                            or {}
                        ).get("nw_t_directional"),
                        "full_partial_nw_t": (
                            ((factor.get("partial_ic") or {}).get("selected") or {}).get("full")
                            or {}
                        ).get("nw_t_directional"),
                        "validation_partial_nw_t": (
                            ((factor.get("partial_ic") or {}).get("selected") or {}).get(
                                "validation"
                            )
                            or {}
                        ).get("nw_t_directional"),
                        "recent_partial_nw_t": (
                            ((factor.get("partial_ic") or {}).get("selected") or {}).get("recent")
                            or {}
                        ).get("nw_t_directional"),
                        "selected_sign": (factor.get("orientation") or {}).get("selected_sign"),
                        "selected_orientation": (factor.get("orientation") or {}).get(
                            "selected_orientation"
                        ),
                        "base_orientation_source": (factor.get("orientation") or {}).get(
                            "base_orientation_source"
                        ),
                        "declared_direction": factor.get("declared_direction"),
                        "disposition": factor.get("disposition"),
                        "disposition_reason": factor.get("disposition_reason"),
                        "candidate_eligible": factor.get("candidate_eligible"),
                        "candidate_ineligibility_reason": factor.get(
                            "candidate_ineligibility_reason"
                        ),
                        "candidate_decision": factor.get("candidate_decision"),
                        "candidate_decision_reason": factor.get("candidate_decision_reason"),
                        "state_alpha_status": factor.get("state_alpha_status"),
                        "pit_status": factor.get("pit_status"),
                        "future_data_status": factor.get("future_data_status"),
                        "baseline_signed_mean_corr": (factor.get("baseline_correlation") or {}).get(
                            "mean_signed"
                        ),
                        "baseline_abs_mean_corr": (factor.get("baseline_correlation") or {}).get(
                            "abs_mean_signed"
                        ),
                        "max_abs_baseline_corr": factor.get("max_abs_baseline_corr"),
                        "axis": factor.get("axis"),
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
