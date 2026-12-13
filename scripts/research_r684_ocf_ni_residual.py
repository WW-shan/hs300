#!/usr/bin/env python3
"""R684 fixed ocf_ni high rank-core-residual 0.05 test.

R684 reuses the stable R677A runtime/adapter chain and the R677 experiment
engine. It declares a new mechanism hypothesis and does not inherit or validate
R661A's posthoc state label.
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

import research_r677a_turnover_z_recovery as base_a  # noqa: E402

from app.factor_research.standard_parameter_mc import (  # noqa: E402
    build_standard_parameter_artifacts,
)

RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_ID = "R684"
RUNNER = "scripts/research_r684_ocf_ni_residual.py"
RESEARCH_PREREGISTRATION = "data/factor_research/research/r684_ocf_ni_preregistration.json"
PREREG_PATH = ROOT / RESEARCH_PREREGISTRATION
RESULT_PATH = ROOT / "data/factor_research/research/r684_ocf_ni_result.json"
MARKDOWN_PATH = RESULT_PATH.with_suffix(".md")
ATTEMPT_PATH = ROOT / "data/factor_research/research/r684_ocf_ni_attempt.json"
SPEC_PATH = ROOT / "docs/superpowers/specs/2026-12-13-r684-ocf-ni-residual.md"
PLAN_PATH = ROOT / "docs/superpowers/plans/2026-12-13-r684-ocf-ni-residual.md"
TEST_PATH = ROOT / "backend/tests/test_research_r684_ocf_ni_residual.py"

ENGINE = base_a.base
V4_BASE = base_a.V4_BASE
runtime_base = V4_BASE.runtime_base
shared = V4_BASE.shared

FACTOR_ID = "ocf_ni"
FACTOR_DIRECTION = "high"
FACTOR_MODE = "rank-core-residual"
CANDIDATE_WEIGHT = 0.05
CANDIDATE_VARIANT = "ocf_ni_high_rank_core_residual_w0p05"
CONTROL_VARIANT = runtime_base.CONTROL_VARIANT
VARIANTS = (CONTROL_VARIANT, CANDIDATE_VARIANT)
SCORE_FIELD = "r684_ocf_ni_high_rank_core_residual_w0p05_score"
RAW_RANK_FIELD = "_r684_ocf_ni_high_raw_rank"
RESIDUAL_RAW_FIELD = "_r684_ocf_ni_rank_core_residual_raw"
RESIDUAL_RANK_FIELD = "_r684_ocf_ni_rank_core_residual_rank"
BASE_NUMERATOR_FIELD = "_r684_base_numerator"
BASE_DENOMINATOR_FIELD = "_r684_base_denominator"
BASE_SCORE_CHECK_FIELD = "_r684_base_score_check"
MIN_CROSS_SECTION = 30
FOLDS = runtime_base.FOLDS
OUTER_WINDOWS = runtime_base.OUTER_WINDOWS
ALL_WINDOWS = runtime_base.ALL_WINDOWS

EXPECTED_FACTOR_DEFINITION = (
    "sha256:d99fff09377684ea69a8f4a15145dbbc295b7fe68db67954616ab0c13962618c"
)
EXPECTED_FACTOR_COVERAGE = 0.937538
EXPECTED_FACTOR_COVERAGE_WINDOWS = {
    "full": 0.937538,
    "train": 0.940059,
    "validation": 0.934227,
    "recent": 0.933582,
}
EXPECTED_TRAIN_PARTIAL_NW_T = 2.462092
EXPECTED_FULL_PARTIAL_NW_T = 1.976643
EXPECTED_VALIDATION_PARTIAL_NW_T = -1.815417
EXPECTED_RECENT_PARTIAL_NW_T = 1.590442
EXPECTED_BASELINE_SIGNED_MEAN_CORR = 0.201015
EXPECTED_BASELINE_ABS_MEAN_CORR = 0.201015
MIN_EVENT_SPARSE_WINDOW_COVERAGE = 0.933582
MIN_SCORE_COVERAGE = 1.0
EXPECTED_MIN_WINDOW_CANDIDATE_COVERAGE = 0.933582
RESIDUAL_SEMANTICS = (
    "daily rank(candidate high percentile) OLS on rank(core_score) with intercept; "
    "then high percentile of the residual"
)
MECHANISM_HYPOTHESIS = (
    "经营现金流/净利润高（现金转换质量高）在 rank(core_score) 残差化后，"
    "可能提供 K7 之外的盈利质量增量。"
)
CANDIDATE_LINEAGE = {
    "r661a_disposition": "state_candidate",
    "r661a_disposition_reason": "train_positive_validation_or_recent_negative_posthoc_only",
    "r661a_candidate_eligible": False,
    "r661a_candidate_decision": None,
    "r661a_candidate_decision_reason": None,
    "r661a_ineligibility_reason": "same_axis_prior_component:uf_cash_quality",
    "r661a_state_alpha_status": "not_validated",
    "r661a_axis": {"axis": "cash_quality", "peer_to": "uf_cash_quality"},
    "r661a_selected_sign": 1,
    "r661a_selected_orientation": "declared_high",
    "r661a_base_orientation_source": "declared_high",
    "r661a_train_partial_nw_t": EXPECTED_TRAIN_PARTIAL_NW_T,
    "r661a_full_partial_nw_t": EXPECTED_FULL_PARTIAL_NW_T,
    "r661a_validation_partial_nw_t": EXPECTED_VALIDATION_PARTIAL_NW_T,
    "r661a_recent_partial_nw_t": EXPECTED_RECENT_PARTIAL_NW_T,
    "r661a_validation_used_for_selection": False,
    "r661a_recent_used_for_selection": False,
    "r684_role": "new_predeclared_mechanism_hypothesis",
    "inherits_posthoc_state_label": False,
    "validates_posthoc_state_label": False,
    "promotes_posthoc_state_label": False,
}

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
        "residual_semantics": RESIDUAL_SEMANTICS,
        "missing_policy": "skip_candidate_numerator_and_denominator_no_zero_fill",
        "raw_variant": False,
        "high_direction": True,
        "low_direction": False,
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
        raise RuntimeError(f"R684 run budget changed: {counts}")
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
        "version": "r684_ocf_ni_residual_return_first_v1",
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
            "candidate adds ocf_ni direction=high rank-core-residual weight=0.05"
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
        raise ValueError("R684 selection only accepts the fixed residual candidate")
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
            None if eligible else "ocf_ni_residual_failed_positive_train_increment_eligibility"
        ),
        "selection_policy": selection_protocol()["version"],
        "selection_protocol_sha256": canonical_sha256(selection_protocol()),
        "risk_unknowns": risk_unknowns,
        "risk_metrics_role": "disclosure_only_no_veto",
        "selection_uses_validation": False,
        "selection_uses_recent": False,
        "candidate_lineage": copy.deepcopy(CANDIDATE_LINEAGE),
    }


def _candidate_raw_rank_frame(frame: Any) -> Any:
    return V4_BASE._candidate_raw_rank_frame(frame)


def candidate_rank_frame(frame: Any) -> Any:
    return V4_BASE.candidate_rank_frame(frame)


def _materialize_candidate_scores(panel: Any) -> tuple[Any, dict[str, Any]]:
    return V4_BASE._materialize_candidate_scores(panel)


def _load_candidate_prepared(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    loaded = runtime_base._load_prepared(root)
    binding = candidate_factor_binding(root)
    factor_panel, evidence = shared._r661a()._build_r661_factor_panel(root, cutoff=shared.CUTOFF)
    if FACTOR_ID not in factor_panel.columns:
        raise RuntimeError(f"R684 local historical panel lacks {FACTOR_ID}")
    panel = loaded["panel"].join(
        factor_panel.select(["date", "symbol", FACTOR_ID]),
        on=["date", "symbol"],
        how="left",
        validate="1:1",
    )
    if panel.height != loaded["panel"].height:
        raise RuntimeError("R684 ocf_ni factor join changed panel row count")
    scored, diagnostics = V4_BASE._materialize_candidate_scores(panel)
    prepared_by_window, prepared_matrix, score_binding = V4_BASE.runner._extend_prepared(
        loaded, scored
    )
    research_coverage = float(diagnostics["windows"]["full"]["candidate_coverage"])
    panel_coverage = float(diagnostics["candidate_coverage_full"])
    window_coverages = {
        window: float(row["candidate_coverage"]) for window, row in diagnostics["windows"].items()
    }
    minimum_window_coverage = min(window_coverages.values())
    if abs(research_coverage - EXPECTED_FACTOR_COVERAGE) > 1e-9:
        raise RuntimeError(f"R684 ocf_ni research coverage changed: {research_coverage}")
    if abs(research_coverage - float(binding["coverage_full"])) > 1e-9:
        raise RuntimeError("R684 ocf_ni research coverage differs from frozen R661A")
    if abs(minimum_window_coverage - EXPECTED_MIN_WINDOW_CANDIDATE_COVERAGE) > 1e-9:
        raise RuntimeError(
            f"R684 ocf_ni minimum window coverage differs from expected: {minimum_window_coverage}"
        )
    if minimum_window_coverage < MIN_EVENT_SPARSE_WINDOW_COVERAGE:
        raise RuntimeError(f"R684 ocf_ni event-sparse coverage too low: {window_coverages}")
    if any(
        abs(float(row["score_coverage"]) - MIN_SCORE_COVERAGE) > 1e-9
        for row in diagnostics["windows"].values()
    ):
        raise RuntimeError("R684 ocf_ni score coverage below 1.0")
    coverage_limited = minimum_window_coverage < 1.0
    coverage_limited_below_0p90 = minimum_window_coverage < 0.90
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
            "minimum_window_candidate_coverage": minimum_window_coverage,
            "expected_minimum_window_candidate_coverage": (EXPECTED_MIN_WINDOW_CANDIDATE_COVERAGE),
            "window_candidate_coverage": window_coverages,
            "event_sparse_window_threshold": MIN_EVENT_SPARSE_WINDOW_COVERAGE,
            "score_coverage_threshold": MIN_SCORE_COVERAGE,
            "coverage_limited": coverage_limited,
            "coverage_limited_below_0p90": coverage_limited_below_0p90,
            "coverage_limited_reason": (
                "candidate window coverage is below 1.0; missing candidates are skipped "
                "without zero fill and all candidate coverage windows are disclosed"
                if coverage_limited
                else None
            ),
            "zero_fill": False,
            "missing_policy": "skip_candidate_numerator_and_denominator_no_zero_fill",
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
    factor = V4_BASE.runner._read_r661a_factor_row(root)
    specs = shared._r661a().factor_specs()
    spec = specs.get(FACTOR_ID)
    if spec is None:
        raise RuntimeError(f"R684 {FACTOR_ID} is missing from the frozen factor library")
    if (
        factor.get("definition_fingerprint") != EXPECTED_FACTOR_DEFINITION
        or spec.get("definition_fingerprint") != EXPECTED_FACTOR_DEFINITION
    ):
        raise RuntimeError("R684 ocf_ni definition fingerprint changed")
    if not spec.get("computable"):
        raise RuntimeError("R684 ocf_ni is not computable")
    if spec.get("future_data_status") != "clear":
        raise RuntimeError("R684 ocf_ni future-data status is not clear")
    if bool(spec.get("lookahead_blocked")):
        raise RuntimeError("R684 ocf_ni is lookahead-blocked")
    if spec.get("pit_status") != "verified" or spec.get("declared_direction") != "high":
        raise RuntimeError("R684 ocf_ni spec PIT/direction changed")
    if (spec.get("axis") or {}) != {"axis": "cash_quality", "peer_to": "uf_cash_quality"}:
        raise RuntimeError("R684 ocf_ni spec axis changed")
    coverage = factor.get("coverage") or {}
    coverage_full = _number(factor.get("coverage_ratio_full"))
    if coverage_full is None or abs(coverage_full - EXPECTED_FACTOR_COVERAGE) > 1e-9:
        raise RuntimeError("R684 ocf_ni full coverage changed")
    if set(coverage) != set(EXPECTED_FACTOR_COVERAGE_WINDOWS):
        raise RuntimeError("R684 ocf_ni coverage windows changed")
    coverage_windows = {
        name: _number((row or {}).get("factor_non_null_ratio")) for name, row in coverage.items()
    }
    for name, expected in EXPECTED_FACTOR_COVERAGE_WINDOWS.items():
        actual = coverage_windows.get(name)
        if actual is None or abs(actual - expected) > 1e-9:
            raise RuntimeError(f"R684 ocf_ni {name} coverage changed: {actual}")
    minimum_source_coverage = min(value for value in coverage_windows.values() if value is not None)
    orientation = factor.get("orientation") or {}
    train_t = _number(orientation.get("original_train_partial_nw_t"))
    if train_t is None or abs(train_t - EXPECTED_TRAIN_PARTIAL_NW_T) > 1e-6:
        raise RuntimeError("R684 ocf_ni train partial NW t changed")
    if int(orientation.get("selected_sign") or 0) != 1:
        raise RuntimeError("R684 ocf_ni selected sign is not 1")
    if orientation.get("selected_orientation") != "declared_high":
        raise RuntimeError("R684 ocf_ni selected orientation is not declared_high")
    if orientation.get("base_orientation_source") != "declared_high":
        raise RuntimeError("R684 ocf_ni base orientation source is not declared_high")
    if factor.get("declared_direction") != "high":
        raise RuntimeError("R684 ocf_ni declared direction is not high")
    selected_ic = (factor.get("partial_ic") or {}).get("selected") or {}
    selected_ts = {
        name: _number((selected_ic.get(name) or {}).get("nw_t_directional"))
        for name in ("train", "full", "validation", "recent")
    }
    expected_ts = {
        "train": EXPECTED_TRAIN_PARTIAL_NW_T,
        "full": EXPECTED_FULL_PARTIAL_NW_T,
        "validation": EXPECTED_VALIDATION_PARTIAL_NW_T,
        "recent": EXPECTED_RECENT_PARTIAL_NW_T,
    }
    for name, expected in expected_ts.items():
        actual = selected_ts[name]
        if actual is None or abs(actual - expected) > 1e-6:
            raise RuntimeError(f"R684 ocf_ni {name} partial NW t changed")
    if (
        factor.get("disposition") != "state_candidate"
        or factor.get("disposition_reason")
        != "train_positive_validation_or_recent_negative_posthoc_only"
        or factor.get("candidate_eligible") is not False
        or factor.get("candidate_ineligibility_reason")
        != "same_axis_prior_component:uf_cash_quality"
        or factor.get("candidate_decision") is not None
        or factor.get("candidate_decision_reason") is not None
        or factor.get("state_alpha_status") != "not_validated"
        or (factor.get("axis") or {}).get("axis") != "cash_quality"
        or (factor.get("axis") or {}).get("peer_to") != "uf_cash_quality"
    ):
        raise RuntimeError("R684 ocf_ni lineage or ineligibility changed")
    if factor.get("pit_status") != "verified" or factor.get("future_data_status") != "clear":
        raise RuntimeError("R684 ocf_ni PIT/future-data status changed")
    if bool(factor.get("lookahead_blocked")):
        raise RuntimeError("R684 ocf_ni lookahead_blocked is not false")
    baseline_corr = _number((factor.get("baseline_correlation") or {}).get("mean_signed"))
    baseline_abs_corr = _number((factor.get("baseline_correlation") or {}).get("abs_mean_signed"))
    max_abs_baseline_corr = _number(factor.get("max_abs_baseline_corr"))
    if (
        baseline_corr is None
        or abs(baseline_corr - EXPECTED_BASELINE_SIGNED_MEAN_CORR) > 1e-6
        or baseline_abs_corr is None
        or abs(baseline_abs_corr - EXPECTED_BASELINE_ABS_MEAN_CORR) > 1e-6
        or max_abs_baseline_corr is None
        or abs(max_abs_baseline_corr - EXPECTED_BASELINE_ABS_MEAN_CORR) > 1e-6
    ):
        raise RuntimeError("R684 ocf_ni baseline correlation changed")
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
        raise RuntimeError("R684 ocf_ni lookahead audit did not pass")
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
        "pit_basis": "verified_financial_statement_announcement_pit",
        "future_data_status": factor.get("future_data_status"),
        "lookahead_blocked": bool(factor.get("lookahead_blocked")),
        "computable": bool(spec.get("computable")),
        "coverage_full": round(coverage_full, 6),
        "coverage_windows": {
            name: round(float(value), 6) for name, value in coverage_windows.items()
        },
        "coverage_limited": minimum_source_coverage < 1.0,
        "coverage_limited_below_0p90": minimum_source_coverage < 0.90,
        "coverage_limited_reason": (
            "candidate factor coverage is below 1.0 in at least one research window; "
            "missing candidates are skipped without zero fill"
            if minimum_source_coverage < 1.0
            else None
        ),
        "coverage_missing_policy": "skip_candidate_numerator_and_denominator_no_zero_fill",
        "coverage_zero_fill": False,
        "coverage_min_cross_section": (coverage.get("full") or {}).get("minimum_cross_section"),
        "train_partial_nw_t": train_t,
        "full_partial_nw_t": selected_ts["full"],
        "validation_partial_nw_t": selected_ts["validation"],
        "recent_partial_nw_t": selected_ts["recent"],
        "baseline_abs_mean_corr": baseline_abs_corr,
        "baseline_signed_mean_corr": baseline_corr,
        "max_abs_baseline_corr": max_abs_baseline_corr,
        "lookahead_prefix_pass": prefix_pass,
        "lookahead_static_pass": static_pass,
        "source_disposition": factor.get("disposition"),
        "source_disposition_reason": factor.get("disposition_reason"),
        "source_candidate_eligible": factor.get("candidate_eligible"),
        "source_candidate_decision": factor.get("candidate_decision"),
        "source_candidate_decision_reason": factor.get("candidate_decision_reason"),
        "source_ineligibility_reason": factor.get("candidate_ineligibility_reason"),
        "source_state_alpha_status": factor.get("state_alpha_status"),
        "same_axis_peer": (factor.get("axis") or {}).get("peer_to"),
        "axis": factor.get("axis"),
        "source_is_state_candidate": True,
        "is_state_candidate": False,
        "posthoc_state_label_inherited": False,
        "residual_semantics": RESIDUAL_SEMANTICS,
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
        raise RuntimeError(f"R684 prior binding {prefix} result research_id changed")
    if preregistration_payload.get("research_id") != expected_research_id:
        raise RuntimeError(f"R684 prior binding {prefix} preregistration research_id changed")
    if result_payload.get("runner") != expected_runner:
        raise RuntimeError(f"R684 prior binding {prefix} result runner path changed")
    if preregistration_payload.get("runner") != expected_runner:
        raise RuntimeError(f"R684 prior binding {prefix} preregistration runner path changed")
    if result_payload.get("runner_sha256") != runner_sha256:
        raise RuntimeError(f"R684 prior binding {prefix} result runner hash changed")
    if preregistration_payload.get("runner_sha256") != runner_sha256:
        raise RuntimeError(f"R684 prior binding {prefix} prereg runner hash changed")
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
            "prefix": "r683",
            "expected_research_id": "R683",
            "result_path": "data/factor_research/research/r683_accrual_result.json",
            "preregistration_path": (
                "data/factor_research/research/r683_accrual_preregistration.json"
            ),
            "runner_path": "scripts/research_r683_accrual_residual.py",
        },
        {
            "prefix": "r682",
            "expected_research_id": "R682",
            "result_path": "data/factor_research/research/r682_log_amount_result.json",
            "preregistration_path": (
                "data/factor_research/research/r682_log_amount_preregistration.json"
            ),
            "runner_path": "scripts/research_r682_log_amount_residual.py",
        },
        {
            "prefix": "r681",
            "expected_research_id": "R681",
            "result_path": "data/factor_research/research/r681_net_debt_improvement_result.json",
            "preregistration_path": (
                "data/factor_research/research/r681_net_debt_improvement_preregistration.json"
            ),
            "runner_path": "scripts/research_r681_net_debt_improvement_reverse.py",
        },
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
            "result_path": "data/factor_research/research/r679_cash_flow_stability_result.json",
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
    )
    binding: dict[str, Any] = {}
    for source in sources:
        binding.update(_bind_prior_research(root, **source))
    expected_conclusions = {
        "r683": "diagnostic_only",
        "r682": "diagnostic_only",
        "r681": "diagnostic_only",
        "r680": "diagnostic_only",
        "r679": "diagnostic_only",
        "r678": "diagnostic_only",
        "r677a": "diagnostic_only",
        "r676v5": "diagnostic_only",
        "r661a": "admitted_for_research",
        "r673a": "diagnostic_only",
        "r657a": "diagnostic_only",
    }
    for prefix, expected in expected_conclusions.items():
        if binding[f"{prefix}_result_conclusion"] != expected:
            raise RuntimeError(f"R684 prior binding {prefix} conclusion changed")
    r683_result_payload = json.loads(
        (root / "data/factor_research/research/r683_accrual_result.json").read_text(
            encoding="utf-8"
        )
    )
    r683_gates = r683_result_payload.get("gate_results") or {}
    if (
        r683_gates.get("selected_variant") != "accrual_low_rank_core_residual_w0p05"
        or r683_gates.get("selection_eligible") is not True
        or r683_gates.get("validation_confirmed") is not False
        or r683_gates.get("validation_status") != "not_confirmed"
    ):
        raise RuntimeError("R683 watch-candidate gate facts changed")
    r683_negative_text = " ".join(r683_result_payload.get("negative_knowledge") or [])
    if "No winner" not in r683_negative_text:
        raise RuntimeError("R683 static negative_knowledge no-winner text is no longer observable")
    binding.update(
        {
            "r683_role": "prior_watch_candidate",
            "r683_watch_candidate": True,
            "r683_selection_eligible": True,
            "r683_selected_variant": "accrual_low_rank_core_residual_w0p05",
            "r683_validation_confirmed": False,
            "r683_validation_status": "not_confirmed",
            "r683_static_no_winner_text_present": True,
            "r683_static_no_winner_text_corrected": True,
            "r683_correction": (
                "R683 is a prior watch candidate: its gate_results show a train winner "
                "(selection_eligible=true) but validation not_confirmed. Its static "
                "negative_knowledge text is stale and must not be reused as R684 "
                "negative knowledge."
            ),
        }
    )
    binding["cash_quality_axis_disclosure"] = {
        "axis": "cash_quality",
        "same_axis_peer": "uf_cash_quality",
        "k7_cash_quality_baseline": "R659A p10/c3 + R657A K7 cash-quality residual 0.25",
        "independent_confirmation_sample": False,
        "r657a_role": "baseline_component_and_same_axis_prior_component",
        "does_not_validate_r684": True,
        "does_not_falsify_r684": True,
        "used_for_r684_selection": False,
    }
    return binding


def _source_result_hashes(root: Path) -> list[str]:
    prior = prior_negative_binding(root)
    return [
        prior[f"{prefix}_result_sha256"]
        for prefix in (
            "r683",
            "r682",
            "r681",
            "r680",
            "r679",
            "r678",
            "r677a",
            "r676v5",
            "r661a",
            "r673a",
            "r657a",
        )
    ]


def standard_validation_declaration() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "suite_version": "v1",
        "gbm": {
            "required": False,
            "status": "not_applicable",
            "reason": "R684 is a fixed historical diagnostic_simulation, not project_formal or synthetic_market_stress.",
        },
        "parameter_mc": {
            "required": False,
            "status": "fixed_frozen",
            "reason": "Exactly one fixed ocf_ni residual candidate plus the R673 equal control replay; no parameter search.",
        },
    }


def scientific_design() -> dict[str, Any]:
    return {
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": (
            "Does one predeclared ocf_ni direction=high "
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
        "baseline_score_field": V4_BASE.BASELINE_SCORE_FIELD,
        "candidate": candidate_spec(),
        "candidate_policy": candidate_policy(),
        "residual_semantics": RESIDUAL_SEMANTICS,
        "related_tested_factor_disclosure": {
            "same_axis_peer": "uf_cash_quality",
            "independent_confirmation_sample": False,
            "source_candidate_eligible": False,
            "source_candidate_decision": None,
            "source_candidate_decision_reason": None,
            "source_ineligibility_reason": "same_axis_prior_component:uf_cash_quality",
            "baseline_signed_mean_corr": EXPECTED_BASELINE_SIGNED_MEAN_CORR,
            "baseline_abs_mean_corr": EXPECTED_BASELINE_ABS_MEAN_CORR,
            "k7_cash_quality_baseline": "R659A p10/c3 + R657A K7 cash-quality residual 0.25",
            "r657a_role": "baseline_component_and_same_axis_prior_component",
            "raw_residual_daily_rank_correlation_disclosed": True,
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
            "R661A classifies ocf_ni as state_candidate with "
            "state_alpha_status=not_validated and candidate_eligible=false because "
            "same_axis_prior_component:uf_cash_quality; candidate_decision and "
            "candidate_decision_reason are null. Its axis is cash_quality (peer_to "
            "uf_cash_quality), PIT status is verified and future data status is clear. "
            "R684 is a new predeclared mechanism hypothesis; it does not inherit, validate "
            "or promote that posthoc state label."
        ),
        (
            "direction=high is R661A's declared_high orientation (selected_sign=+1; "
            "train-only selection basis); validation partial NW t=-1.815417 and recent "
            "partial NW t=1.590442 are disclosed only and are not used for selection."
        ),
        (
            "R684 shares the cash_quality axis with uf_cash_quality and the K7 cash-quality "
            "component in the R659A p10/c3 baseline; it is not an independent confirmation "
            "sample. R661A baseline signed mean correlation is 0.201015 (abs 0.201015). "
            "Raw/residual daily rank correlation is measured on the materialized panel and "
            "disclosed in the payload and result."
        ),
        (
            "R684 ocf_ni coverage is not 1.0: R661A source coverage is full/train/validation/"
            "recent=0.937538/0.940059/0.934227/0.933582 and the actual candidate window "
            "coverage is determined by binding-check. MIN_EVENT_SPARSE_WINDOW_COVERAGE is "
            "fixed to the actual minimum window coverage 0.933582; coverage is explicitly "
            "coverage-limited where below 1.0 and missing values are never zero-filled."
        ),
        (
            "R684 uses only the fixed high rank-core-residual 0.05 candidate; no raw, "
            "low, 0.10, blend, state-gate, horizon, weight or other grid is tested."
        ),
        (
            "The residual is daily rank(candidate high percentile) OLS on rank(core_score) "
            "with intercept, then high percentile; missing values remain null and are "
            "never filled with zero."
        ),
        (
            "Selection uses only train mean incremental excess annual and compounded "
            "incremental return. Sharpe, MDD, bootstrap, concentration and single "
            "month/window are disclosure only and cannot independently veto."
        ),
        "Validation is confirmation only and recent is disclosure only; neither is used for selection.",
        (
            "R684 reuses 12 saved R673 equal control manifests as deterministic "
            "non-evidence replays and adds 12 new formal historical candidate runs."
        ),
        (
            "R684 uses the fixed current 283-symbol pool with hs300=False, cutoff "
            "2026-11-05; historical_pit_claim=false and survivorship/selection bias remain."
        ),
        (
            "R683 accrual low rank-core-residual 0.05 is a prior watch candidate: "
            "selection_eligible=true (train winner) but validation not_confirmed, not prior "
            "negative or no-winner knowledge. Its published static negative_knowledge text "
            "is stale and is not reused."
        ),
        (
            "R682, R681, R680, R679, R678, R677A and R676V5 are prior negative "
            "knowledge; none is reinterpreted as R684 positive evidence."
        ),
        (
            "R673A is the equal p10/c3 control provenance, and R657A is both the K7 "
            "cash-quality baseline component and a same-axis prior component; neither "
            "makes R684 an independent confirmation sample."
        ),
        "No active version, orders, paper targets, network collection or scheduled task.",
    ]


def _preregistration_payload(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    payload = _R677A_PREREGISTRATION_PAYLOAD(root)
    loaded = _load_candidate_prepared(root)
    prior = prior_negative_binding(root)
    design = scientific_design()
    payload["research_id"] = RESEARCH_ID
    payload["research_type"] = RESEARCH_TYPE
    payload["runner"] = RUNNER
    payload["runner_sha256"] = sha256(Path(__file__).resolve())
    payload["question"] = design["question"]
    payload["hypothesis"] = design["hypothesis"]
    payload["data_source"] = (
        "project_local_fixed_283_R659A_R657A_K7_cash_quality_ocf_ni_high_rank_core_residual_no_network"
    )
    payload["created_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    inputs = {
        key: value
        for key, value in (payload.get("input_hashes") or {}).items()
        if not key.startswith(
            ("r677_", "r677a_", "recovery", "r679_", "r680_", "r681_", "r682_", "r683_", "r684_")
        )
    }
    inputs.update(
        {
            "r684_runner_sha256": sha256(Path(__file__).resolve()),
            "r684_test_sha256": sha256(root / TEST_PATH.relative_to(ROOT)),
            "r684_spec_sha256": sha256(root / SPEC_PATH.relative_to(ROOT)),
            "r684_plan_sha256": sha256(root / PLAN_PATH.relative_to(ROOT)),
            "r684_run_plan_sha256": canonical_sha256(run_plan()),
            "r684_selection_protocol_sha256": canonical_sha256(selection_protocol()),
            "r684_scientific_design_sha256": canonical_sha256(design),
            "r684_prior_negative_binding_sha256": canonical_sha256(prior),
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
            "candidate_score_field": SCORE_FIELD,
            "residual_semantics": RESIDUAL_SEMANTICS,
            "residual_diagnostics_summary": loaded["residual_diagnostics_summary"],
            "raw_residual_daily_rank_correlation": loaded["raw_residual_daily_rank_correlation"],
            "residual_binding": {
                "semantics": RESIDUAL_SEMANTICS,
                "candidate_direction": FACTOR_DIRECTION,
                "event_sparse_window_threshold": MIN_EVENT_SPARSE_WINDOW_COVERAGE,
                "score_coverage_threshold": MIN_SCORE_COVERAGE,
                "minimum_window_candidate_coverage": EXPECTED_MIN_WINDOW_CANDIDATE_COVERAGE,
                "coverage_limited": loaded["candidate_coverage"]["coverage_limited"],
                "coverage_limited_below_0p90": loaded["candidate_coverage"][
                    "coverage_limited_below_0p90"
                ],
                "coverage_missing_policy": "skip_candidate_numerator_and_denominator_no_zero_fill",
                "candidate_raw_rank_field": RAW_RANK_FIELD,
                "residual_raw_field": RESIDUAL_RAW_FIELD,
                "residual_rank_field": RESIDUAL_RANK_FIELD,
                "control": "daily rank(core_score)",
                "intercept": True,
                "min_cross_section": MIN_CROSS_SECTION,
                "helper": "scripts/research_r672_scoring.py:residualize_candidate_rank",
                "helper_algorithm_id": "daily_low_rank_on_rank_core_ols_then_high_rank",
                "helper_algorithm_id_note": "The helper identifier is a legacy name for daily rank(candidate percentile) OLS on rank(core_score) followed by a high residual percentile; it does not imply a low candidate direction.",
                "diagnostics_summary": loaded["residual_diagnostics_summary"],
                "raw_residual_daily_rank_correlation": loaded[
                    "raw_residual_daily_rank_correlation"
                ],
            },
            "baseline_score_field": V4_BASE.BASELINE_SCORE_FIELD,
            "prior_negative_binding": prior,
            "prior_negative_binding_sha256": canonical_sha256(prior),
            "known_limits": known_limits(),
        }
    )
    parameters.pop("recovery_binding", None)
    parameters.pop("recovery_binding_sha256", None)
    helpers = {
        key: value
        for key, value in (parameters.get("bound_research_helpers") or {}).items()
        if "r677_turnover_z_rank_residual.py" not in key
        and "test_research_r677_turnover_z_rank_residual.py" not in key
        and "r677a_turnover_z_recovery.py" not in key
        and "test_research_r677a_turnover_z_recovery.py" not in key
    }
    helpers[RUNNER] = {
        "owner_research_id": RESEARCH_ID,
        "role": "R684 ocf_ni residual runner",
        "sha256": sha256(Path(__file__).resolve()),
    }
    helpers[_relative(root / TEST_PATH.relative_to(ROOT), root)] = {
        "owner_research_id": RESEARCH_ID,
        "role": "R684 focused contract tests",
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
            "prior_negative_binding": prior,
            "prior_negative_binding_sha256": canonical_sha256(prior),
            "known_limits": known_limits(),
        }
    )
    payload["falsification_checks"] = [
        "R684 is a new predeclared ocf_ni mechanism hypothesis, not inheritance or validation of R661A's posthoc state label",
        "R661A is state_candidate/not_validated, candidate_eligible=false and candidate_decision=null because same_axis_prior_component:uf_cash_quality; R684 does not claim candidate eligibility",
        "R684 shares the cash_quality axis with uf_cash_quality and the K7 cash-quality component in the R659A p10/c3 baseline; it is not an independent confirmation sample",
        "the only candidate is ocf_ni direction=high rank-core-residual weight=0.05",
        "residual is daily rank(candidate high percentile) OLS on rank(core_score) with intercept, then high percentile",
        "no raw, low, 0.10, blend, state-gate, horizon, weight or other grid is tested",
        "train mean incremental excess and compounded incremental return are the only selection gates",
        "Sharpe, MDD, bootstrap, concentration and single month/window are disclosure only and cannot veto",
        "validation is confirmation-only and recent is never selected",
        "12 candidate formal runs plus 12 exact R673 equal control manifest replays only",
        "fixed 283 symbols, hs300=False, cutoff 2026-11-05, local historical data only, no network or scheduled task",
        "R683 accrual low rank-core-residual 0.05 is a prior watch candidate (train winner, validation not_confirmed), not prior negative or no-winner knowledge; its stale static negative_knowledge text is not reused",
        "R682/R681/R680/R679/R678/R677A/R676V5 diagnostic-only prior negative evidence is bound but not reinterpreted as R684 positive evidence",
        "ocf_ni candidate coverage is not 1.0; all windows are disclosed, the minimum observed window coverage 0.933582 is the event-sparse threshold, and missing values are never zero-filled",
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
        raise ValueError("R684 must run against repository root")
    frozen = V4_BASE.runner.ResearchPreregistration.model_validate_json(PREREG_PATH.read_bytes())
    if frozen.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R684 runner changed after preregistration")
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
            raise RuntimeError(f"R684 frozen {field} changed")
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
        "prior_negative_binding": prior_negative_binding(root or ROOT),
        "output_policy": output_policy(),
    }


def _formal_run(
    binding: Mapping[str, Any],
    row: Mapping[str, Any],
    prepared_binding: Mapping[str, Any],
) -> dict[str, Any]:
    run = V4_BASE.runner._formal_run(binding, row, prepared_binding)
    run["label"] = f"r684_{row['variant']}_{row['window']}_{row['cost']}"
    run["source"] = "R684 candidate formal ocf_ni high rank-core-residual 0.05 run"
    return run


def _parameter_artifacts(
    parameter_mc: dict[str, Any], output_directory: Path
) -> tuple[list[dict[str, str]], list[tuple[str, bytes]]]:
    points = parameter_mc.get("grid") or []
    if not points:
        raise RuntimeError("R684 parameter artifacts require non-empty grid")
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
        prefix="r684_ocf_ni",
    )
    if len(built) != 3:
        raise RuntimeError("R684 requires exactly three parameter PNGs")
    paths = [output / str(item["path"]) for item in built]
    if any(not path.is_file() or path.stat().st_size == 0 for path in paths):
        raise RuntimeError("R684 parameter artifact missing or empty")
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
                    seed=68300 + index,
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
            "R684 tests exactly one fixed ocf_ni high rank-core-residual "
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
        with tempfile.TemporaryDirectory(prefix="r684_parameter_plots_") as raw:
            manifest, attachments = _parameter_artifacts(parameter_mc, Path(raw))
    else:
        manifest, attachments = _parameter_artifacts(parameter_mc, Path(artifact_directory))
    parameter_mc["artifacts"] = manifest
    receipt = V4_BASE.runner.build_standard_validation_receipt(
        {
            "required": False,
            "status": "not_applicable",
            "reason": "R684 is a fixed historical diagnostic_simulation.",
        },
        parameter_mc,
        artifacts=manifest,
    )
    checked = V4_BASE.runner.check_standard_validation_constraints(
        receipt, research_type=RESEARCH_TYPE
    )
    if not checked["pass"]:
        raise RuntimeError(f"R684 standard validation failed: {checked['errors']}")
    return receipt, parameter_mc, attachments


def preflight(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    binding = _verify_binding(root)
    loaded = _load_candidate_prepared(root)
    records = V4_BASE.runner.control_records(root)
    candidate = V4_BASE.runner.prepare_candidate_bindings(loaded)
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
        "candidate_direction_high": loaded["candidate_binding"]["direction"] == "high",
        "candidate_mode_residual": loaded["candidate_binding"]["mode"] == "rank-core-residual",
        "candidate_weight_0p05": loaded["candidate_binding"]["weight"] == 0.05,
        "candidate_coverage_full": abs(
            float(loaded["candidate_coverage"]["rank_core_residual"]) - EXPECTED_FACTOR_COVERAGE
        )
        <= 1e-9,
        "candidate_min_window_coverage": abs(
            float(loaded["candidate_coverage"]["minimum_window_candidate_coverage"])
            - EXPECTED_MIN_WINDOW_CANDIDATE_COVERAGE
        )
        <= 1e-9,
        "residual_control_rank_core": residual_summary["control"] == "rank(core_score)",
        "residual_helper_algorithm_known": residual_summary["algorithm"]
        == "daily_low_rank_on_rank_core_ols_then_high_rank",
        **{
            **V4_BASE._residual_preflight_checks(loaded),
            "residual_research_windows_valid": all(
                float(row["score_coverage"]) >= MIN_SCORE_COVERAGE
                and float(row["candidate_coverage"]) >= MIN_EVENT_SPARSE_WINDOW_COVERAGE
                for row in loaded["score_diagnostics"]["windows"].values()
            ),
        },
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
            and loaded["candidate_binding"]["source_candidate_decision"] is None
            and loaded["candidate_binding"]["source_candidate_decision_reason"] is None
            and loaded["candidate_binding"]["source_ineligibility_reason"]
            == "same_axis_prior_component:uf_cash_quality"
            and loaded["candidate_binding"]["source_state_alpha_status"] == "not_validated"
            and loaded["candidate_binding"]["axis"]
            == {"axis": "cash_quality", "peer_to": "uf_cash_quality"}
            and loaded["candidate_binding"]["source_is_state_candidate"] is True
            and loaded["candidate_binding"]["is_state_candidate"] is False
            and loaded["candidate_binding"]["posthoc_state_label_inherited"] is False
        ),
        "pit_verified_and_future_clear": (
            loaded["candidate_binding"]["pit_status"] == "verified"
            and loaded["candidate_binding"]["future_data_status"] == "clear"
        ),
        "no_raw_low_010_blend_state_gate": (
            candidate_policy()["raw_variant"] is False
            and candidate_policy()["high_direction"] is True
            and candidate_policy()["low_direction"] is False
            and candidate_policy()["weight_grid"] is False
            and candidate_policy()["blend"] is False
            and candidate_policy()["state_gate"] is False
        ),
        "coverage_limited_disclosed": (
            loaded["candidate_coverage"]["coverage_limited"] is True
            and loaded["candidate_coverage"]["coverage_limited_below_0p90"] is False
            and loaded["candidate_coverage"]["zero_fill"] is False
            and loaded["candidate_coverage"]["minimum_window_candidate_coverage"]
            == MIN_EVENT_SPARSE_WINDOW_COVERAGE
        ),
        "no_active": output_policy()["active_version"] is None,
    }
    if not all(checks.values()):
        raise RuntimeError(
            f"R684 preflight failed: {[key for key, value in checks.items() if not value]}"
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
        raise RuntimeError("R684 publication requires non-empty parameter artifacts")
    markdown = markdown.replace("# R677A ", "# R684 ", 1)
    markdown = markdown.replace("# R677 ", "# R684 ", 1)
    return V4_BASE.runner.publish_research_artifacts(
        data_dir,
        preregistration_path=PREREG_PATH,
        result=result,
        markdown=markdown,
        operation="r684_ocf_ni_published",
        attachments=attachments,
    )


def _negative_knowledge(
    selection: Mapping[str, Any] | None = None,
    validation: Mapping[str, Any] | None = None,
) -> list[str]:
    items = [
        (
            "R682 log-amount, R681 net-debt improvement, R680 momentum reversal, "
            "R679 cash-flow stability and R678 analyst-rating residual results are "
            "diagnostic_only prior negative knowledge and are not reinterpreted as "
            "R684 evidence."
        ),
        "R677A turnover_z_60d residual is prior negative knowledge.",
        "R676V5 vol_price_corr_20d residual is prior negative knowledge.",
        (
            "R683 accrual low rank-core-residual 0.05 is a prior watch candidate: "
            "selection_eligible=true (train winner) but validation_status=not_confirmed; "
            "it is not prior negative knowledge and its stale static negative_knowledge "
            "text is not reused by R684."
        ),
        (
            "R661A ocf_ni is state_candidate, not_validated, candidate_eligible=false "
            "and candidate_decision=null because same_axis_prior_component:uf_cash_quality; "
            "its state label is not inherited, validated or promoted."
        ),
        (
            "R684 shares the cash_quality axis with uf_cash_quality and the K7 "
            "cash-quality component in the R659A p10/c3 baseline; it is not an "
            "independent confirmation sample. Baseline signed mean correlation is "
            "0.201015 (abs 0.201015); raw/residual daily rank correlation is measured "
            "on the materialized panel and disclosed in the result."
        ),
    ]
    if selection is None:
        items.append(
            "R684 selection outcome is not yet known at preregistration; negative "
            "knowledge is generated from the actual selection and validation result."
        )
        return items
    selected = selection.get("selected_variant")
    if selected is None:
        items.append(
            "No winner stops the ocf_ni axis; no raw/low/0.10/blend/state-gate/horizon/"
            "weight grid follows."
        )
        return items
    confirmed = (validation or {}).get("validation_confirmed") is True
    if confirmed:
        items.append(
            "R684 is a train winner with validation_confirmed=true; it remains a "
            "diagnostic research candidate, not production alpha, and no further "
            "ocf_ni grid follows."
        )
    else:
        items.append(
            "R684 is a train winner but validation_status=not_confirmed; it remains a "
            "watch candidate, not production alpha, and no further ocf_ni grid follows."
        )
    return items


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
        raise FileExistsError("R684 result or attempt already exists")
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
        raise RuntimeError("R684 evidence grid incomplete")
    point = V4_BASE.runner.aggregate_fold_point(runs)
    selection = select_candidate_increment(point)
    validation = V4_BASE.runner.validation_confirmation(selection, runs)
    selection["validation_confirmation"] = validation
    manifest_ids = [str(run["run_id"]) for run in runs.values()]
    manifest_hashes = [str(run["manifest_sha256"]) for run in runs.values()]
    if len(set(manifest_ids)) != 24 or len(set(manifest_hashes)) != 24:
        raise RuntimeError("R684 manifest uniqueness failed")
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
            "coverage_limited": loaded["candidate_coverage"]["coverage_limited"],
            "coverage_limited_below_0p90": loaded["candidate_coverage"][
                "coverage_limited_below_0p90"
            ],
            "minimum_window_candidate_coverage": loaded["candidate_coverage"][
                "minimum_window_candidate_coverage"
            ],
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
            "runs": [V4_BASE.runner._public_run(runs[key]) for key in sorted(runs)],
        },
        "source_result_hashes": _source_result_hashes(root),
        "formal_evidence": None,
        "known_limits": known_limits(),
        "negative_knowledge": _negative_knowledge(selection, validation),
        "output_policy": output_policy(),
    }
    result = V4_BASE.runner.ResearchResultEnvelope.model_validate(result_payload)
    markdown = (
        "\n".join(
            [
                "# R684 K7 经营现金流/净利润高 rank-core-residual 0.05 机制检验",
                "",
                f"- 结论：`{conclusion}`；不是生产 alpha，不启用版本。",
                f"- winner：`{selection['selected_variant']}`；validation：`{validation['status']}`。",
                "- 12 条候选新正式 run，12 条 R673 equal control manifest 非证据 replay。",
                "- R661A 的 `state_candidate / not_validated` 仅作血缘披露；其 `candidate_eligible=false`、`candidate_decision=null`（same_axis_prior_component:uf_cash_quality），本轮是新的预先声明机制假设，不继承、验证或晋升该 posthoc state 标签。",
                "- direction=high 是 R661A 的 `declared_high`（selected_sign=+1，train-only selection basis）；validation `-1.815417`、recent `1.590442` 仅披露。",
                "- R684 与 `uf_cash_quality` 及 R659A p10/c3 基线中的 K7 cash-quality 0.25 分量同属 cash_quality 轴，不是独立确认样本；raw/residual 日均 rank 相关为 "
                f"`{loaded['raw_residual_daily_rank_correlation']['mean']}`。",
                "- coverage 非 1.0：源因子 full/train/validation/recent=`0.937538/0.940059/0.934227/0.933582`，实际 candidate 窗口 coverage 由 binding-check 披露；最低窗口 coverage `0.933582` 作为 event-sparse 阈值，缺失不填零。",
                "- R683 应计低 rank-core-residual 0.05 是 prior watch candidate（train winner、validation not_confirmed），不是 negative/no-winner 知识；其静态 negative_knowledge 文案在本轮不重用。",
                "- residual 固定为每日 `rank(candidate high percentile)` 对 `rank(core_score)` 带截距 OLS，再取残差 high percentile。",
                "- 不测试 raw、low、0.10、blend、state gate 或其他网格。",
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
    ENGINE.RESIDUAL_RAW_FIELD = RESIDUAL_RAW_FIELD
    ENGINE.RESIDUAL_RANK_FIELD = RESIDUAL_RANK_FIELD
    ENGINE.BASE_NUMERATOR_FIELD = BASE_NUMERATOR_FIELD
    ENGINE.BASE_DENOMINATOR_FIELD = BASE_DENOMINATOR_FIELD
    ENGINE.BASE_SCORE_CHECK_FIELD = BASE_SCORE_CHECK_FIELD
    ENGINE.EXPECTED_FACTOR_DEFINITION = EXPECTED_FACTOR_DEFINITION
    ENGINE.EXPECTED_FACTOR_COVERAGE = EXPECTED_FACTOR_COVERAGE
    ENGINE.EXPECTED_TRAIN_PARTIAL_NW_T = EXPECTED_TRAIN_PARTIAL_NW_T
    ENGINE.EXPECTED_VALIDATION_PARTIAL_NW_T = EXPECTED_VALIDATION_PARTIAL_NW_T
    ENGINE.RESIDUAL_SEMANTICS = RESIDUAL_SEMANTICS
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
    V4_BASE._load_candidate_prepared = _load_candidate_prepared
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
                        "coverage_windows": {
                            name: (row or {}).get("factor_non_null_ratio")
                            for name, row in (factor.get("coverage") or {}).items()
                        },
                        "train_partial_nw_t": (factor.get("orientation") or {}).get(
                            "original_train_partial_nw_t"
                        ),
                        "selected_sign": (factor.get("orientation") or {}).get("selected_sign"),
                        "selected_orientation": (factor.get("orientation") or {}).get(
                            "selected_orientation"
                        ),
                        "declared_direction": factor.get("declared_direction"),
                        "disposition": factor.get("disposition"),
                        "disposition_reason": factor.get("disposition_reason"),
                        "candidate_eligible": factor.get("candidate_eligible"),
                        "candidate_decision": factor.get("candidate_decision"),
                        "candidate_decision_reason": factor.get("candidate_decision_reason"),
                        "state_alpha_status": factor.get("state_alpha_status"),
                        "pit_status": factor.get("pit_status"),
                        "future_data_status": factor.get("future_data_status"),
                        "lookahead_blocked": factor.get("lookahead_blocked"),
                        "baseline_signed_mean_corr": (factor.get("baseline_correlation") or {}).get(
                            "mean_signed"
                        ),
                        "baseline_abs_mean_corr": (factor.get("baseline_correlation") or {}).get(
                            "abs_mean_signed"
                        ),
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
