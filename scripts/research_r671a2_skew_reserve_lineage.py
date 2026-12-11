#!/usr/bin/env python3
"""R671A2: corrected lineage review of the fixed 20-day low-skew reserve.

This module recomputes local historical cross-sectional statistics only. It
does not create portfolio returns, formal backtests, active versions, orders,
paper targets, network collection or scheduled work.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import inspect
import json
import math
import numbers
import random
import sys
import time
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT / "backend", ROOT / "scripts"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import research_r661a_full_library_incremental_screen as r661a  # noqa: E402

from app.factor_research.locking import FileLockUnavailableError  # noqa: E402
from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    validate_result_for_preregistration,
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)

RESEARCH_ID = "R671A2"
RESEARCH_TYPE = "statistical_screen"
RUNNER = "scripts/research_r671a2_skew_reserve_lineage.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r671a2_skew_reserve_lineage_preregistration.json"
)
PREREG_PATH = ROOT / RESEARCH_PREREGISTRATION
RESULT_PATH = PREREG_PATH.with_name("r671a2_skew_reserve_lineage_result.json")
MARKDOWN_PATH = RESULT_PATH.with_suffix(".md")
ATTEMPT_PATH = RESULT_PATH.with_name("r671a2_skew_reserve_lineage_attempt.json")
SPEC_PATH = ROOT / "docs/superpowers/specs/2026-12-11-r671a2-skew-reserve-lineage.md"
PLAN_PATH = ROOT / "docs/superpowers/plans/2026-12-11-r671a2-skew-reserve-lineage.md"
FACTOR_ID = "ret_skew_20d"
DIRECTION = "low"
SIGN = -1
SKEW_WINDOW = 20
HORIZON = 5
BASELINE_FIELD = "r657_k7_cq_w0p25_source_score"
DEFINITION_FINGERPRINT = (
    "sha256:8af4dea72315e40dee73b52fbd58b111b9bc87b8ff391702f4c9e6555bb7fda6"
)
CUTOFF = r661a.CUTOFF
WINDOWS = r661a.WINDOWS
MIN_COVERAGE = 0.99
MIN_TRAIN_DATES = 100
MIN_TRAIN_NW_T = 1.0
EVIDENCE_ROOT = (
    ROOT / "data/strategies/ai/.iterations/ai_hs300_multi_factor_rank/evidence"
)
R661A_RESULT = ROOT / "data/factor_research/research/r661a_full_library_incremental_screen_result.json"
R661A_PREREG = ROOT / r661a.RESEARCH_PREREGISTRATION
R670_RESULT = ROOT / "data/factor_research/research/r670_k7_holding_period_result.json"
R663_REVIEW = ROOT / "docs/research-audits/2026-12-11-r663-candidate-review.md"
R249_RESULT = EVIDENCE_ROOT / "r249_low_stock_skew.json"
R249_PREREG = EVIDENCE_ROOT / "r249_preregistration.json"
R261_RESULT = EVIDENCE_ROOT / "r261_quality_low_lottery.json"
R261_PREREG = EVIDENCE_ROOT / "r261_preregistration.json"
R671_RESULT = ROOT / "data/factor_research/research/r671_skew_reserve_lineage_result.json"
R671_MARKDOWN = R671_RESULT.with_suffix(".md")
ORIGINAL_RECORD_ID = "lr_48454e1e2fb840493918f49f"
SUPERSEDED_PREREGISTRATIONS = (
    ROOT / "data/factor_research/research/r671a_skew_reserve_lineage_preregistration.json",
)


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def canonical_sha256(value: Any) -> str:
    return r661a.canonical_sha256(value)


def verify_sidecar(path: Path) -> str:
    return r661a.verify_sidecar(Path(path))


def output_policy() -> dict[str, Any]:
    return {
        "active_version": None,
        "orders_generated": False,
        "paper_target_generated": False,
        "production_enabled": False,
    }


def _finite(value: Any) -> float | None:
    if value is None or isinstance(value, bool) or not isinstance(value, numbers.Real):
        return None
    result = float(value)
    return result if math.isfinite(result) else None


def _round(value: Any, digits: int = 6) -> float | None:
    number = _finite(value)
    return round(number, digits) if number is not None else None


def recompute_skew_20d(panel: pl.DataFrame) -> pl.DataFrame:
    """Use the latest 20 observed valid close-to-close returns.

    Missing prices invalidate both adjacent returns. A later window can recover,
    but a null return inside that window is never skipped or replaced by zero.
    """
    required = {"date", "symbol", "close"}
    if not required.issubset(panel.columns):
        raise ValueError("skew recomputation requires date, symbol and close")
    if panel.schema["date"] != pl.Date:
        raise ValueError("skew recomputation requires a Date column")
    if panel.group_by(["date", "symbol"]).len().filter(pl.col("len") > 1).height:
        raise ValueError("skew recomputation requires unique (date,symbol) rows")
    if panel["date"].max() is not None and panel["date"].max() > CUTOFF:
        raise ValueError("skew recomputation exceeds the historical cutoff")
    close = pl.col("close").cast(pl.Float64)
    valid_close = close.is_not_null() & close.is_finite() & (close > 0.0)
    returns = (
        pl.when(valid_close & valid_close.shift(1).over("symbol"))
        .then(close / close.shift(1).over("symbol") - 1.0)
        .otherwise(None)
    )
    return_column = "_r671_daily_return"
    return panel.sort(["symbol", "date"]).with_columns(
        returns.alias(return_column)
    ).with_columns(
        pl.when(
            pl.col(return_column)
            .is_not_null()
            .cast(pl.Int8)
            .rolling_min(SKEW_WINDOW, min_samples=SKEW_WINDOW)
            .over("symbol")
            == 1
        )
        .then(pl.col(return_column).rolling_skew(SKEW_WINDOW, bias=True).over("symbol"))
        .otherwise(None)
        .alias("recomputed_skew_20d")
    ).drop(return_column).with_columns(
        pl.when(pl.col("recomputed_skew_20d").is_finite())
        .then(pl.col("recomputed_skew_20d"))
        .otherwise(None)
        .alias("recomputed_skew_20d")
    )


def compare_recomputed_factor(
    panel: pl.DataFrame, *, raise_on_mismatch: bool = False
) -> dict[str, Any]:
    required = {"date", "symbol", FACTOR_ID, "recomputed_skew_20d"}
    if not required.issubset(panel.columns):
        raise ValueError("factor comparison requires source and recomputed columns")
    source = pl.col(FACTOR_ID).cast(pl.Float64)
    computed = pl.col("recomputed_skew_20d").cast(pl.Float64)
    compared = panel.with_columns(
        (source.is_null() & computed.is_null()).alias("_both_null"),
        (source - computed).abs().alias("_absolute_difference"),
    )
    mismatch = compared.filter(
        (~pl.col("_both_null"))
        & (
            pl.col("_absolute_difference").is_null()
            | ~pl.col("_absolute_difference").is_finite()
            | (pl.col("_absolute_difference") > 1e-10)
        )
    )
    valid_difference = compared["_absolute_difference"].drop_nulls().to_numpy()
    result = {
        "rows": compared.height,
        "mismatch_rows": mismatch.height,
        "maximum_absolute_difference": (
            float(np.max(valid_difference)) if valid_difference.size else 0.0
        ),
        "tolerance": 1e-10,
        "exact_match": mismatch.height == 0,
        "examples": mismatch.select(
            ["date", "symbol", FACTOR_ID, "recomputed_skew_20d"]
        ).head(5).to_dicts(),
    }
    if raise_on_mismatch and not result["exact_match"]:
        raise ValueError(f"skew maximum absolute mismatch: {result}")
    return result


def purge_label_window(frame: pl.DataFrame, start: date, end: date) -> pl.DataFrame:
    if "label_end" not in frame.columns:
        return frame.head(0)
    return frame.filter(
        (pl.col("date") >= start)
        & (pl.col("date") <= end)
        & pl.col("label_end").is_not_null()
        & (pl.col("label_end") <= end)
    ).sort("date")


def _n_dates(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def _train_stats(values: Any) -> dict[str, float | int | None]:
    row = values.get("train") if isinstance(values, dict) else None
    if not isinstance(row, dict):
        return {"directional_mean": None, "nw_t_directional": None, "n_dates": None}
    return {
        "directional_mean": _finite(row.get("directional_mean")),
        "nw_t_directional": _finite(row.get("nw_t_directional")),
        "n_dates": _n_dates(row.get("n_dates")),
    }


def pit_clear(candidate: Any, recompute_exact: Any) -> bool:
    if not isinstance(candidate, dict) or not isinstance(recompute_exact, bool):
        return False
    prefix = candidate.get("source_prefix_invariance")
    return (
        candidate.get("future_data_status") == "clear"
        and candidate.get("lookahead_blocked") is False
        and candidate.get("dependencies") == ["close"]
        and candidate.get("source_computable") is True
        and isinstance(prefix, dict)
        and set(prefix) == {"2024-06-28", "2025-10-13"}
        and all(
            isinstance(row, dict)
            and row.get("pass") is True
            and row.get("mismatches") == 0
            and row.get("null_mismatches") == 0
            for row in prefix.values()
        )
        and recompute_exact
    )


def watch_disposition(
    integrity: dict[str, Any], raw: dict[str, Any], partial: dict[str, Any]
) -> dict[str, Any]:
    reasons: list[str] = []
    inconclusive = False
    coverage = _finite(integrity.get("coverage_ratio_full"))
    if coverage is None or coverage < MIN_COVERAGE:
        reasons.append("coverage_below_0.99")
        inconclusive = True
    for field in ("factor_recompute_exact", "label_purge_valid", "pit_clear"):
        if integrity.get(field) is not True:
            reasons.append(field)
            inconclusive = True
    raw_train = _train_stats(raw)
    partial_train = _train_stats(partial)
    for name, row in (("raw", raw_train), ("partial", partial_train)):
        for metric in ("directional_mean", "nw_t_directional"):
            if row[metric] is None:
                reasons.append(f"{name}_{metric}_missing_or_nonfinite")
                inconclusive = True
        if row["n_dates"] is None:
            reasons.append(f"{name}_train_dates_missing_or_invalid")
            inconclusive = True
        elif row["n_dates"] < MIN_TRAIN_DATES:
            reasons.append(f"{name}_train_dates_below_100")
            inconclusive = True
        if row["directional_mean"] is not None and row["directional_mean"] <= 0.0:
            reasons.append(f"{name}_directional_mean_not_positive")
        if row["nw_t_directional"] is not None and row["nw_t_directional"] < MIN_TRAIN_NW_T:
            reasons.append(f"{name}_nw_t_below_1")
    watch = not reasons
    status = "watch_only" if watch else "inconclusive" if inconclusive else "rejected"
    return {
        "status": status,
        "watch_candidate": watch,
        "reasons": reasons,
        "train_raw": raw_train,
        "train_partial": partial_train,
        "selection_scope": "train_only",
        "validation_recent_full_used_for_selection": False,
        "automatic_portfolio": False,
        "automatic_r672": False,
        "followup_preregistration_required": watch,
        "future_use": (
            "fixed_small_weight_diagnostic_requires_new_preregistration"
            if watch else "retain_negative_knowledge_no_deletion"
        ),
    }


def prior_lineage() -> dict[str, Any]:
    r249 = json.loads(R249_RESULT.read_text(encoding="utf-8"))
    r261 = json.loads(R261_RESULT.read_text(encoding="utf-8"))
    return {
        "r249": {
            "factor_id": r249["factor"]["id"],
            "window": 60,
            "universe": "historical_nonfinancial_hs300",
            "execution_failed": not r249["decision"]["all_pass"],
            "same_as_ret_skew_20d_k7": False,
            "interpretation": "important negative evidence, not an identical 20-day K7 factor test",
        },
        "r261": {
            "factor_id": r261["factor"]["id"],
            "formula_summary": "min(quality_relative_strength_min_rank, -max_ret_20d rank)",
            "execution_failed": not r261["decision"]["all_pass"],
            "same_as_ret_skew_20d_k7": False,
            "interpretation": "low-lottery composite failure, not skew plus maximum-return composite",
        },
        "r663": {
            "path": str(R663_REVIEW.relative_to(ROOT)),
            "sha256": sha256(R663_REVIEW),
            "retained_negative_knowledge": True,
            "disposition": "excluded due to R249/R261; R671 independently distinguishes horizon/factor/portfolio semantics",
        },
        "cf_tail_risk_low": "already tested composite; not a new independent factor",
    }


def scientific_design() -> dict[str, Any]:
    return {
        "research_id": RESEARCH_ID,
        "question": "固定 20 日 ret_skew low 在 K7 控制下的 train-only 横截面残差信息是否值得另写固定小权重组合诊断？",
        "hypothesis": "R249/R261 是有差异的历史负知识，不能删除候选，也不能以高 train t 绕过当前 K7 增量检验。",
        "factor": {
            "factor_id": FACTOR_ID, "direction": DIRECTION, "sign": SIGN,
            "window": SKEW_WINDOW, "definition_fingerprint": DEFINITION_FINGERPRINT,
            "dependencies": ["close"], "alternative_directions_or_windows": "not_tested",
        },
        "baseline": {
            "field": BASELINE_FIELD, "source": "R657A K7 via R661A",
            "role": "cross_sectional_rank_control_only",
            "expected_full_array_sha256": r661a.BASELINE_SCORE_SHA256,
        },
        "windows": {
            name: {"start": str(start), "end": str(end)}
            for name, (start, end) in WINDOWS.items()
        },
        "label_protocol": {
            "horizon": HORIZON, "definition": "R661A close-to-close forward_return_5d",
            "label_end": "R661A fifth later observed row for the same symbol; no forward fill or global-calendar substitution",
            "purge": "row-level label_end <= evaluation window end before each daily cross-sectional statistic; do not discard a whole date for one suspended symbol",
            "not_tradable_portfolio_return": True,
        },
        "statistics": {
            "raw": "daily Spearman rank IC", "partial": "daily double-residual Pearson on K7 rank",
            "minimum_cross_section": 30, "newey_west_lag": 20,
            "minimum_train_dates": MIN_TRAIN_DATES, "no_zero_fill": True,
            "recompute": "latest 20 observed valid close-to-close returns; rolling skew bias=True; no continuity claim beyond no missing return within a window",
            "recompute_tolerance": 1e-10,
            "coverage_minimum": MIN_COVERAGE,
            "multiple_testing": "single fixed factor, direction, horizon and control; no multiplicity-based promotion or additional threshold search",
            "historical_comparison": "R661A values disclosed as lineage only; row-purged R671 need not reproduce them",
        },
        "selection": {
            "scope": "train_only", "direction": "frozen_low_no_reorientation",
            "train_rule": "raw and partial mean>0, n_dates>=100, directional NW t>=1.0",
            "p_values": "descriptive_no_threshold_fishing",
            "validation_recent_full_used_for_selection": False,
            "broad_vetoes_forbidden": ["monthly_profit", "single_window_mdd", "bootstrap", "concentration", "validation_sign"],
        },
        "followup": {
            "watch_only": "only authorize a separately preregistered fixed small-weight K7 diagnostic",
            "rejected": "retain negative knowledge; no portfolio test",
            "inconclusive": "data or nonfinite evidence; no portfolio test",
            "automatic_r672": False, "automatic_weight_or_factor_set": False,
        },
        "prior_lineage": prior_lineage(),
        "data_policy": {
            "cutoff": str(CUTOFF), "local_only": True, "network_collection": False,
            "scheduled_tasks": False, "fixed_symbols": 283,
            "universe_policy": "fixed_current_constituents",
            "historical_pit_claim": False, "survivorship_bias": "acknowledged",
        },
        "standard_validation": {
            "suite_version": "v1",
            "gbm": {"required": False, "status": "not_applicable", "reason": "No portfolio path is created."},
            "parameter_mc": {"required": False, "status": "not_applicable", "reason": "Fixed factor, direction, horizon and statistics; no parameter search."},
        },
    }


def known_limits() -> list[str]:
    return [
        "R671 is statistical_screen only, not portfolio alpha, tradable execution, causal inference or production readiness.",
        "Fixed current 283-symbol pool has survivorship/selection bias; historical_pit_claim=false.",
        "R661A already computed K7-partial statistics; R671 is independent lineage/recompute, not a first-ever K7 control.",
        "R661A used per-date max(label_end) before purging; R671 correctly purges individual symbol labels first, so numerical equality is not required or claimed.",
        "R671A's label-end purge is intentionally narrower than R661A's historical whole-date rule; both statistical values and any differences are disclosed without requiring equality.",
        "R671A corrects only the audit of window starts on already end-purged daily frames; it retains R671's inconclusive result and does not alter any computed statistic or watch threshold.",
        "The two R661A prefix-invariance dates are sampled historical checks, not an all-date PIT proof; the fixed current pool retains survivorship bias.",
        "R249 is 60-day nonfinancial low-skew failure; R261 is quality plus low max_ret_20d composite failure; neither is an identical current 20-day K7 test.",
        "R663 exclusion and cf_tail_risk_low tested composite remain negative knowledge, not erased evidence.",
        "Only low/20d/h5 are tested; no high direction, window, weight, stop, holding-period or state grid.",
        "Close-to-close forward labels with purge are not T+1 executable returns; validation/recent/full do not select.",
        "Train NW t>=1 is a permissive watch precheck, not statistical or production proof; no automatic R672.",
        "No forward OOS, network collection, scheduled task, active version, order, paper target or production enablement.",
        "DeepSeek read-only reviews and primary-agent recomputation remain distinct; a missing review is not counted as passed.",
    ]


def _source_bindings() -> dict[str, Any]:
    paths = {
        "r661a_result": R661A_RESULT, "r661a_prereg": R661A_PREREG,
        "r663_review": R663_REVIEW, "r670_result": R670_RESULT,
        "r249_result": R249_RESULT, "r249_prereg": R249_PREREG,
        "r261_result": R261_RESULT, "r261_prereg": R261_PREREG,
        "r657a_result": ROOT / "data/factor_research/research/r657a_k6_cash_quality_result.json",
    }
    return {
        key: {"path": str(path.relative_to(ROOT)), "sha256": verify_sidecar(path)}
        for key, path in paths.items()
    }


def _candidate_binding() -> dict[str, Any]:
    payload = json.loads(R661A_RESULT.read_text(encoding="utf-8"))
    row = payload["metrics"]["factors"][FACTOR_ID]
    if row["definition_fingerprint"] != DEFINITION_FINGERPRINT:
        raise RuntimeError("R671 factor definition fingerprint changed")
    if row["future_data_status"] != "clear" or row["lookahead_blocked"]:
        raise RuntimeError("R671 source factor is not PIT clear")
    if row["dependencies"] != ["close"]:
        raise RuntimeError("R671 factor dependency contract changed")
    if row["orientation"]["selected_sign"] != SIGN:
        raise RuntimeError("R671 low direction lineage changed")
    if row["candidate_decision_reason"] != "candidate_cap_reached":
        raise RuntimeError("R671 reserve disposition changed")
    spec = r661a.factor_specs()[FACTOR_ID]
    if spec["future_data_status"] != "clear" or spec["computable"] is not True:
        raise RuntimeError("R671 current factor materialization is not available")
    prefix_checks = payload["metrics"]["lookahead_audit"]["prefix_invariance"]["checks"]
    factor_prefix_checks = {
        str(check["date"]): check["factors"].get(FACTOR_ID)
        for check in prefix_checks
        if check.get("date") in {"2024-06-28", "2025-10-13"}
    }
    source_row = dict(row)
    source_row["source_prefix_invariance"] = factor_prefix_checks
    source_row["source_computable"] = spec["computable"]
    if not pit_clear(source_row, True):
        raise RuntimeError("R671 source prefix-invariance evidence is missing or failed")
    return {
        "factor_id": FACTOR_ID, "direction": DIRECTION,
        "definition_fingerprint": DEFINITION_FINGERPRINT,
        "source_disposition": row["disposition"],
        "source_decision_reason": row["candidate_decision_reason"],
        "source_prior_research": row["prior_research"],
        "future_data_status": row["future_data_status"],
        "lookahead_blocked": row["lookahead_blocked"],
        "dependencies": row["dependencies"],
        "source_computable": spec["computable"],
        "source_prefix_invariance": factor_prefix_checks,
        "source_orientation": row["orientation"],
        "source_coverage_ratio_full": row["coverage_ratio_full"],
        "source_baseline_correlation": row["baseline_correlation"],
        "source_train_partial_nw_t": row["train_partial_nw_t"],
        "source_validation_partial_nw_t": row["partial_ic"]["selected"]["validation"]["nw_t_directional"],
        "source_train_raw_nw_t": row["raw_rank_ic"]["selected"]["train"]["nw_t_directional"],
        "source_result_sha256": verify_sidecar(R661A_RESULT),
    }


def _build_panel() -> tuple[pl.DataFrame, dict[str, Any]]:
    factor_panel, factor_evidence = r661a._build_r661_factor_panel(ROOT, cutoff=CUTOFF)
    if FACTOR_ID not in factor_panel.columns:
        raise RuntimeError("R671 factor missing from local panel")
    baseline = r661a._baseline_binding(ROOT)
    panel, baseline_evidence = r661a._attach_baseline_score(factor_panel, baseline)
    if panel["date"].max() != CUTOFF:
        raise RuntimeError("R671 local panel does not end at the frozen cutoff")
    # Recompute before the research-window filter so the first rows retain the
    # same pre-start close history used by R661A's materialized factor column.
    panel = recompute_skew_20d(panel)
    recompute = compare_recomputed_factor(panel, raise_on_mismatch=True)
    panel = panel.filter((pl.col("date") >= r661a.START) & (pl.col("date") <= CUTOFF))
    coverage = {
        name: r661a._r634a()._coverage(panel, FACTOR_ID, start, end)
        for name, (start, end) in WINDOWS.items()
    }
    source = json.loads(R661A_RESULT.read_text(encoding="utf-8"))["metrics"]["factors"][FACTOR_ID]
    if coverage["full"]["factor_non_null_ratio"] != source["coverage_ratio_full"]:
        raise RuntimeError("R671 coverage differs from frozen R661A evidence")
    return panel, {
        "factor_panel": factor_evidence, "baseline": baseline_evidence,
        "recompute": recompute, "coverage": coverage,
        "rows": panel.height, "cutoff": str(CUTOFF),
        "label_end_max": str(panel["label_end"].max()),
    }


def _purged_daily_frame(frame: pl.DataFrame, end: date, kind: str) -> pl.DataFrame:
    required = {"date", "symbol", FACTOR_ID, "forward_return_5d", "label_end"}
    if kind == "partial":
        required.add("core_score")
    selected = frame.select(sorted(required)).filter(
        (pl.col("date") <= end)
        & pl.col("label_end").is_not_null()
        & (pl.col("label_end") <= end)
        & (pl.col("label_end") > pl.col("date"))
        & pl.col(FACTOR_ID).is_finite()
        & pl.col("forward_return_5d").is_finite()
    )
    if kind == "partial":
        selected = selected.filter(pl.col("core_score").is_finite())
    return selected


def _raw_ic_with_label_end(panel: pl.DataFrame, end: date) -> pl.DataFrame:
    selected = _purged_daily_frame(panel, end, "raw")
    return (
        selected.group_by("date").agg(
            pl.len().alias("n"),
            pl.col("label_end").max().alias("label_end"),
            pl.corr(
                pl.col(FACTOR_ID).rank("average"),
                pl.col("forward_return_5d").rank("average"),
            ).alias("ic"),
        )
        .filter((pl.col("n") >= 30) & pl.col("ic").is_finite())
        .sort("date")
    )


def _partial_ic_with_label_end(panel: pl.DataFrame, end: date) -> pl.DataFrame:
    selected = _purged_daily_frame(panel, end, "partial")
    partial = r661a._r634a()._partial_daily_series(selected, FACTOR_ID)
    labels = selected.group_by("date").agg(pl.col("label_end").max().alias("label_end"))
    return partial.join(labels, on="date", how="inner").sort("date")


def _window_stats(
    panel: pl.DataFrame,
) -> tuple[dict[str, Any], dict[str, pl.DataFrame], dict[str, pl.DataFrame]]:
    raw_frames: dict[str, pl.DataFrame] = {}
    partial_frames: dict[str, pl.DataFrame] = {}
    raw_stats: dict[str, Any] = {}
    partial_stats: dict[str, Any] = {}
    for name, (start, end) in WINDOWS.items():
        raw_frames[name] = _raw_ic_with_label_end(panel, end)
        partial_frames[name] = _partial_ic_with_label_end(panel, end)
        raw_stats[name] = r661a._raw_ic_window_stats(raw_frames[name], SIGN, start, end)
        partial_stats[name] = r661a._partial_window_stats_purged(
            partial_frames[name], SIGN, start, end
        )
    return {"raw": raw_stats, "partial": partial_stats}, raw_frames, partial_frames


def _label_purge_audit(
    panel: pl.DataFrame,
    raw_frames: dict[str, pl.DataFrame],
    partial_frames: dict[str, pl.DataFrame],
) -> dict[str, Any]:
    checks: dict[str, Any] = {}
    for name, (start, end) in WINDOWS.items():
        if name not in raw_frames or name not in partial_frames:
            return {"pass": False, "reason": f"missing_{name}_daily_frames"}
        selected_frames = {
            "raw": purge_label_window(raw_frames[name], start, end),
            "partial": purge_label_window(partial_frames[name], start, end),
        }
        source_counts = {}
        raw_eligible = _purged_daily_frame(panel, end, "raw").filter(
            (pl.col("date") >= start) & (pl.col("date") <= end)
        )
        for kind, frame in selected_frames.items():
            source = _purged_daily_frame(panel, end, kind).filter(
                (pl.col("date") >= start) & (pl.col("date") <= end)
            )
            source_counts[kind] = source.height
            if frame["date"].is_duplicated().any() or frame["date"].null_count():
                return {"pass": False, "reason": f"{kind}:{name}_duplicate_dates"}
            expected = r661a._raw_ic_with_label_end(panel, FACTOR_ID) if kind == "raw" else r661a._partial_ic_with_label_end(panel, FACTOR_ID)
            expected = expected.filter(
                (pl.col("date") >= start) & (pl.col("date") <= end)
                & (pl.col("label_end") <= end)
            )
            if (
                frame.height == 0
                or frame["label_end"].is_null().any()
                or frame.filter(
                    (pl.col("date") < start) | (pl.col("date") > end)
                    | (pl.col("label_end") > end) | (pl.col("label_end") <= pl.col("date"))
                ).height
            ):
                return {"pass": False, "reason": f"{kind}:{name}_purge_mismatch"}
            historical_dates = set(expected["date"].to_list())
            corrected_dates = set(frame["date"].to_list())
            source_counts[f"{kind}_r661a_whole_date_purge_removed"] = len(historical_dates - corrected_dates)
        checks[name] = {
            "start": str(start), "end": str(end),
            "raw_dates": selected_frames["raw"].height,
            "partial_dates": selected_frames["partial"].height,
            "raw_label_end_max": str(selected_frames["raw"]["label_end"].max()),
            "partial_label_end_max": str(selected_frames["partial"]["label_end"].max()),
            "raw_eligible_rows_after_row_purge": source_counts["raw"],
            "partial_eligible_rows_after_row_purge": source_counts["partial"],
            "raw_rows_removed_by_row_purge": (
                panel.filter(
                    (pl.col("date") >= start) & (pl.col("date") <= end)
                    & pl.col("label_end").is_not_null()
                    & (pl.col("label_end") > pl.col("date"))
                    & pl.col(FACTOR_ID).is_finite()
                    & pl.col("forward_return_5d").is_finite()
                ).height - raw_eligible.height
            ),
            "raw_r661a_whole_date_purge_removed": source_counts["raw_r661a_whole_date_purge_removed"],
            "partial_r661a_whole_date_purge_removed": source_counts["partial_r661a_whole_date_purge_removed"],
        }
    return {"pass": True, "checks": checks}


def _source_statistic_comparison(stats: dict[str, Any]) -> dict[str, Any]:
    source = json.loads(R661A_RESULT.read_text(encoding="utf-8"))["metrics"]["factors"][FACTOR_ID]
    comparisons: dict[str, Any] = {}
    for kind in ("raw", "partial"):
        source_key = "raw_rank_ic" if kind == "raw" else "partial_ic"
        for window in WINDOWS:
            expected = source[source_key]["selected"][window]
            actual = stats[kind][window]
            if actual is None:
                raise RuntimeError(f"R671 {kind}:{window} is unavailable")
            fields = ("directional_mean", "nw_t_directional", "n_dates")
            comparisons[f"{kind}:{window}"] = {
                field: {"expected": expected.get(field), "actual": actual.get(field), "match": expected.get(field) == actual.get(field)}
                for field in fields
            }
    return {
        "all_match": all(
            row["match"]
            for comparison in comparisons.values()
            for row in comparison.values()
        ),
        "comparisons": comparisons,
        "interpretation": (
            "Differences are disclosed, not used to change the factor or watch rule. "
            "R671 purges individual symbol labels before computing daily IC; R661A "
            "attached a per-date maximum label_end and then discarded the whole date."
        ),
    }


def _correlation_disclosure(panel: pl.DataFrame) -> dict[str, Any]:
    peers = [factor for factor in ("max_ret_20d", "annual_vol_20d", "downside_vol_20d", "turnover_z_60d", "vol_trend_5_60") if factor in panel.columns]
    result = {}
    train = panel.filter((pl.col("date") >= r661a.START) & (pl.col("date") <= r661a.TRAIN_END))
    for peer in peers:
        daily = (
            train.select(["date", FACTOR_ID, peer])
            .filter(pl.col(FACTOR_ID).is_finite() & pl.col(peer).is_finite())
            .group_by("date").agg(
                pl.len().alias("n"),
                pl.corr(pl.col(FACTOR_ID).rank("average"), pl.col(peer).rank("average")).alias("corr"),
            )
            .filter((pl.col("n") >= 30) & pl.col("corr").is_finite()).sort("date")
        )
        values = daily["corr"].to_numpy()
        result[peer] = {
            "n_dates": int(values.size),
            "mean_signed": _round(values.mean()) if values.size else None,
            "mean_abs_daily": _round(np.abs(values).mean()) if values.size else None,
            "max_abs_daily": _round(np.abs(values).max()) if values.size else None,
            "disclosure_only": True,
        }
    return result


def _metrics() -> dict[str, Any]:
    panel, panel_evidence = _build_panel()
    candidate = _candidate_binding()
    stats, raw_frames, partial_frames = _window_stats(panel)
    reproduction = _source_statistic_comparison(stats)
    label_purge = _label_purge_audit(panel, raw_frames, partial_frames)
    integrity = {
        "coverage_ratio_full": panel_evidence["coverage"]["full"]["factor_non_null_ratio"],
        "factor_recompute_exact": panel_evidence["recompute"]["exact_match"],
        "label_purge_valid": label_purge["pass"],
        "pit_clear": pit_clear(candidate, panel_evidence["recompute"]["exact_match"]),
        "source_prior_research_present": candidate["source_prior_research"] is not None,
    }
    disposition = watch_disposition(integrity, stats["raw"], stats["partial"])
    return {
        "design": scientific_design(), "candidate": candidate,
        "prior_lineage": prior_lineage(), "panel_evidence": panel_evidence,
        "statistics": stats, "source_statistic_comparison": reproduction,
        "original_r671": {
            "path": R671_RESULT.relative_to(ROOT).as_posix(),
            "sha256": verify_sidecar(R671_RESULT),
            "ledger_record_id": ORIGINAL_RECORD_ID,
            "conclusion": "inconclusive",
        },
        "label_purge_audit": label_purge,
        "correlation_disclosure": _correlation_disclosure(panel),
        "integrity": integrity, "disposition": disposition,
        "standard_validation": standard_validation_receipt(),
        "source_bindings": _source_bindings(),
        "new_formal_runs": 0, "portfolio_backtests": 0,
        "output_policy": output_policy(), "known_limits": known_limits(),
    }


def standard_validation_receipt() -> dict[str, Any]:
    declaration = scientific_design()["standard_validation"]
    receipt = build_standard_validation_receipt(
        declaration["gbm"], declaration["parameter_mc"], artifacts=[]
    )
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"R671 standard validation receipt invalid: {checked['errors']}")
    return receipt


def _method_code_binding() -> dict[str, Any]:
    local_functions = {
        name: hashlib.sha256(inspect.getsource(globals()[name]).encode()).hexdigest()
        for name in (
            "recompute_skew_20d", "compare_recomputed_factor", "purge_label_window",
            "_purged_daily_frame", "_raw_ic_with_label_end", "_partial_ic_with_label_end",
            "_window_stats", "_label_purge_audit", "_source_statistic_comparison",
            "watch_disposition", "_candidate_binding", "pit_clear",
        )
    }
    r634 = r661a._r634a()
    imported_functions = {
        "r661a._raw_ic_window_stats": r661a._raw_ic_window_stats,
        "r661a._partial_window_stats_purged": r661a._partial_window_stats_purged,
        "r634a._partial_daily_series": r634._partial_daily_series,
        "r634a._partial_window_stats": r634._partial_window_stats,
        "r661a.stats_v2.newey_west_t": r661a.stats_v2.newey_west_t,
    }
    payload = {
        "schema_version": 1,
        "local_functions": local_functions,
        "imported_functions": {
            name: hashlib.sha256(inspect.getsource(function).encode()).hexdigest()
            for name, function in imported_functions.items()
        },
        "files": {
            path: sha256(ROOT / path)
            for path in (
                r661a.RUNNER, "scripts/research_r634a_core_orthogonality_screen.py",
                "scripts/research_r657a_k6_cash_quality.py", "backend/app/backtest/stats_v2.py",
            )
        },
        "input_paths": {
            "kline": r661a.KLINE_ROOT.relative_to(ROOT).as_posix(),
            "extension": r661a.V8_EXT_ROOT.relative_to(ROOT).as_posix(),
            "current_members": r661a.CURRENT_MEMBERS_PATH.relative_to(ROOT).as_posix(),
            "factor_manifest": r661a.MANIFEST_PATH.relative_to(ROOT).as_posix(),
            "catalog_snapshot": r661a._catalog_snapshot_path().relative_to(ROOT).as_posix(),
            "extension_config": r661a.V8_CONFIG_PATH.relative_to(ROOT).as_posix(),
        },
        "input_file_hashes": {
            name: sha256(ROOT / path)
            for name, path in {
                "current_members": r661a.CURRENT_MEMBERS_PATH.relative_to(ROOT).as_posix(),
                "factor_manifest": r661a.MANIFEST_PATH.relative_to(ROOT).as_posix(),
                "catalog_snapshot": r661a._catalog_snapshot_path().relative_to(ROOT).as_posix(),
                "extension_config": r661a.V8_CONFIG_PATH.relative_to(ROOT).as_posix(),
            }.items()
        },
        "runtime": {
            "python": sys.version.split()[0],
            "polars": importlib.metadata.version("polars"),
            "numpy": importlib.metadata.version("numpy"),
        },
    }
    payload["aggregate_sha256"] = canonical_sha256(payload)
    return payload


def _preregistration_payload() -> dict[str, Any]:
    baseline = r661a._baseline_binding(ROOT)
    universe = r661a._fixed_universe(ROOT)
    if baseline["field"] != BASELINE_FIELD:
        raise RuntimeError("R671 baseline field changed")
    candidate = _candidate_binding()
    design = scientific_design()
    method_binding = _method_code_binding()
    hashes = r661a._input_hashes(ROOT, baseline=baseline)
    hashes.update({
        "r671_run_design_sha256": canonical_sha256(design),
        "r671_candidate_binding_sha256": canonical_sha256(candidate),
        "r671_prior_lineage_sha256": canonical_sha256(prior_lineage()),
        "r670_result_sha256": verify_sidecar(R670_RESULT),
        "r663_review_sha256": sha256(R663_REVIEW),
        "r249_result_sha256": verify_sidecar(R249_RESULT),
        "r249_preregistration_sha256": verify_sidecar(R249_PREREG),
        "r261_result_sha256": verify_sidecar(R261_RESULT),
        "r261_preregistration_sha256": verify_sidecar(R261_PREREG),
        "r671_tests_sha256": sha256(ROOT / "backend/tests/test_research_r671a_skew_reserve_lineage.py"),
        "r671_original_result_sha256": verify_sidecar(R671_RESULT),
        "r671_original_markdown_sha256": verify_sidecar(R671_MARKDOWN),
        **{
            f"superseded_r671a_preregistration_{index}_sha256": verify_sidecar(path)
            for index, path in enumerate(SUPERSEDED_PREREGISTRATIONS)
            if path.is_file()
        },
        "r671_spec_sha256": sha256(SPEC_PATH), "r671_plan_sha256": sha256(PLAN_PATH),
        "r671_method_code_binding_sha256": method_binding["aggregate_sha256"],
    })
    return ResearchPreregistration.model_validate({
        "schema_version": 1, "research_id": RESEARCH_ID, "research_type": RESEARCH_TYPE,
        "question": design["question"], "hypothesis": design["hypothesis"],
        "study_scope": "research_only", "runner": RUNNER,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "data_source": "project_local_R671_R661A_R249_R261_R663_R670_fixed_283_cutoff_2026_11_05_no_network",
        "input_hashes": hashes,
        "parameters": {
            **design, "known_limits": known_limits(),
            "candidate_binding": candidate,
            "prepared_matrix_binding": {
                "windows": baseline["prepared_matrix"], "score_binding": baseline["score_binding"],
                "score_binding_sha256": baseline["score_binding_sha256"],
            },
            "runtime_receipt": baseline["runtime_receipt"],
            "runtime_code_binding": method_binding,
            "supersedes": {
                "research_id": "R671", "record_id": ORIGINAL_RECORD_ID,
                "result_sha256": verify_sidecar(R671_RESULT),
                "scope": "audit_window_slicing_only",
                "original_conclusion_preserved": "inconclusive",
                "superseded_preregistration_hashes": {
                    path.name: verify_sidecar(path) for path in SUPERSEDED_PREREGISTRATIONS if path.is_file()
                },
                "replacement_reason": "R671A was frozen with an inherited R671 output filename before execution; no R671A result or ledger record was created. R671A2 binds independent runner, preregistration and result paths.",
            },
            "universe": {
                "policy": "fixed_current_constituents", "count": universe["summary"]["selected_count"],
                "symbols_sha256": universe["selected_symbols_sha256"], "historical_pit_claim": False,
            },
            "output_policy": output_policy(),
        },
        "sample": {
            "start": str(r661a.START), "end": str(CUTOFF), "windows": design["windows"],
            "universe_policy": "fixed_current_constituents", "historical_pit_claim": False,
            "survivorship_bias": "acknowledged", "label_end_purge": True,
        },
        "execution": {
            "matching": "statistical_close_to_close_forward_labels_no_trade_simulation",
            "cost_multiplier": 2, "cost_stress_multiplier": None,
            "cost_warning_multiplier": None, "leverage": "none", "max_exposure_pct": 1.0,
        },
        "gates": {
            "selection": design["selection"], "statistics": design["statistics"],
            "data_integrity": "20-return recompute exact, PIT clear, full coverage>=0.99, label purge",
            "known_limits": known_limits(), "standard_validation": design["standard_validation"],
        },
        "falsification_checks": [
            "R661A, R249, R261 and R670 evidence sidecars match; R663 exact SHA matches",
            "20-day low direction and h=5 are frozen; no high/window/weight grid",
            "independent close-return skew recomputation matches the factor column within 1e-10",
            "K7 score resolves uniquely and partial labels purge label_end beyond each window",
            "minimum cross-section is 30 and missing/nonfinite values are never zero-filled",
            "no portfolio return or new formal backtest; no automatic followup or active version",
            "a missing DeepSeek review is not counted as passed; any returned review is read-only and does not replace independent statistical recomputation",
            "R671 remains immutable and inconclusive; R671A checks only each selected window, not earlier rows intentionally removed by its start bound",
        ],
        "output_policy": output_policy(),
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }).model_dump(mode="json")


def _write_immutable(path: Path, raw: bytes) -> None:
    if path.exists():
        raise FileExistsError(f"R671 immutable artifact already exists: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(raw)
    path.with_name(path.name + ".sha256").write_text(
        f"{hashlib.sha256(raw).hexdigest()}  {path.name}\n", encoding="ascii"
    )


def freeze_preregistration() -> Path:
    payload = _preregistration_payload()
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    _write_immutable(PREREG_PATH, raw)
    return PREREG_PATH


def _verify_preregistration() -> dict[str, Any]:
    digest = verify_sidecar(PREREG_PATH)
    prereg = ResearchPreregistration.model_validate_json(PREREG_PATH.read_bytes())
    if prereg.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R671 runner bytes changed after freezing")
    expected = ResearchPreregistration.model_validate(_preregistration_payload())
    for field in ("input_hashes", "parameters", "sample", "execution", "gates", "falsification_checks"):
        if prereg.model_dump(mode="json")[field] != expected.model_dump(mode="json")[field]:
            raise RuntimeError(f"R671 frozen {field} changed")
    return {"preregistration": prereg, "preregistration_sha256": digest}


def preflight() -> dict[str, Any]:
    binding = _verify_preregistration()
    panel, evidence = _build_panel()
    return {
        "status": "pass", "preregistration_sha256": binding["preregistration_sha256"],
        "panel": evidence, "rows": panel.height, "dates": panel["date"].n_unique(),
        "statistics_computed": False, "result_published": False,
        "new_formal_runs": 0, "portfolio_backtests": 0, "output_policy": output_policy(),
    }


def _attempt_payload(exc: Exception, preregistration_sha256: str, runner_sha256: str) -> dict[str, Any]:
    return {
        "research_id": RESEARCH_ID, "status": "attempt_1_failed_before_result_publication",
        "attempted_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "attempted_preregistration": RESEARCH_PREREGISTRATION,
        "attempted_preregistration_sha256": preregistration_sha256,
        "attempted_runner_sha256": runner_sha256,
        "error_type": type(exc).__name__, "error": str(exc)[:4000],
        "impact": {
            "result_published": False, "statistics_computed": False,
            "new_formal_runs": 0, "portfolio_backtests": 0, "active_version": None,
        },
    }


def _record_attempt(exc: Exception) -> None:
    if not PREREG_PATH.exists() or RESULT_PATH.exists() or ATTEMPT_PATH.exists():
        return
    payload = _attempt_payload(exc, sha256(PREREG_PATH), sha256(Path(__file__).resolve()))
    _write_immutable(
        ATTEMPT_PATH,
        (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode(),
    )


def _markdown(metrics: dict[str, Any]) -> str:
    disposition = metrics["disposition"]
    lines = [
        "# R671A2 20 日低偏度储备因子统计复核修正版", "",
        f"- 原 R671 结果保持 inconclusive；ledger `{ORIGINAL_RECORD_ID}`；本修正版只修窗口审计切片。",
        f"- 结论：`{disposition['status']}`；train-only 横截面统计，不是组合收益或生产证据。",
        f"- watch candidate：`{disposition['watch_candidate']}`；自动组合/自动 R672：false。",
        "- 只测试 ret_skew_20d low/h=5；R249/R261/R663 的历史负知识保留。",
        "- 不联网采集、不新增定时任务、不生成订单或 active。", "",
        "| 口径 | 窗口 | directional IC | NW t | 有效日 |",
        "| --- | --- | ---: | ---: | ---: |",
    ]
    for kind in ("raw", "partial"):
        for window, row in metrics["statistics"][kind].items():
            if row is not None:
                lines.append(
                    f"| {kind} | {window} | {row['directional_mean']} | "
                    f"{row['nw_t_directional']} | {row['n_dates']} |"
                )
    lines.extend([
        "", "## 处置与限制", "",
        f"- 原因：`{disposition['reasons']}`。",
        "- watch 只授权另写固定小权重组合预注册，不自动决定 raw/residual 权重。",
        "- R249 是 60 日非金融低偏度失败；R261 是质量+低 max_ret_20d 复合失败，不等同当前因子。",
        *[f"- {item}" for item in metrics["known_limits"]],
    ])
    return "\n".join(lines) + "\n"


def run_and_publish() -> dict[str, Any]:
    binding = _verify_preregistration()
    metrics = _metrics()
    status = metrics["disposition"]["status"]
    result = ResearchResultEnvelope.model_validate({
        "schema_version": 1, "research_id": RESEARCH_ID, "research_type": RESEARCH_TYPE,
        "runner": RUNNER, "runner_sha256": binding["preregistration"].runner_sha256,
        "preregistration_sha256": binding["preregistration_sha256"],
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "conclusion": status,
        "gate_results": {
            "watch_candidate": metrics["disposition"]["watch_candidate"],
            "selection_scope": "train_only", "validation_recent_full_used_for_selection": False,
            "new_formal_runs": 0, "portfolio_backtests": 0,
            "followup_preregistration_required": metrics["disposition"]["watch_candidate"],
            "formal_evidence": None, "active_version": None,
        },
        "metrics": metrics,
        "source_result_hashes": sorted({
            *(value["sha256"] for value in _source_bindings().values()),
            verify_sidecar(R671_RESULT), verify_sidecar(R671_MARKDOWN),
        }),
        "formal_evidence": None, "known_limits": known_limits(),
        "negative_knowledge": [
            "R249 60-day nonfinancial low-skew and R261 low-max-return quality composite failed; retained, not identical to current factor.",
            "R663 excluded ret_skew_20d due to those failures; R671 retains this negative lineage and distinguishes semantics.",
            f"R671 train disposition={status}; no automatic portfolio or active factor set.",
        ],
        "output_policy": output_policy(),
    })
    markdown = _markdown(metrics)
    errors = validate_result_for_preregistration(
        binding["preregistration"], result,
        preregistration_sha256=binding["preregistration_sha256"],
    )
    if errors:
        raise RuntimeError(f"R671A result/preregistration mismatch: {errors}")
    last_error: Exception | None = None
    for attempt in range(1, 11):
        try:
            return publish_supersession(result, markdown)
        except FileLockUnavailableError as exc:
            last_error = exc
            if attempt == 10:
                raise
            time.sleep(random.uniform(5.0, 30.0))
    raise RuntimeError(f"R671 publication failed: {last_error}")


def publish_supersession(result: ResearchResultEnvelope, markdown: str) -> dict[str, Any]:
    from app.factor_research.ledger import ResearchLedger

    result_raw = (json.dumps(result.model_dump(mode="json"), ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    markdown_raw = markdown.encode()
    for path, raw in ((RESULT_PATH, result_raw), (MARKDOWN_PATH, markdown_raw)):
        if path.exists():
            if verify_sidecar(path) != hashlib.sha256(raw).hexdigest():
                raise RuntimeError(f"R671A immutable artifact differs: {path}")
        else:
            _write_immutable(path, raw)
    record = ResearchLedger(ROOT / "data").append(
        "r671a2_skew_reserve_lineage_published",
        payload={
            "verdict": result.conclusion,
            "reason": "Correct the window-start audit while preserving R671's immutable inconclusive result.",
            "supersedes_record_id": ORIGINAL_RECORD_ID,
            "evidence_refs": [
                {"kind": "research_evidence", "path": RESULT_PATH.relative_to(ROOT / "data").as_posix()},
                {"kind": "research_evidence", "path": MARKDOWN_PATH.relative_to(ROOT / "data").as_posix()},
            ],
            "input_fingerprints": {
                "research_type": RESEARCH_TYPE, "research_id": RESEARCH_ID,
                "preregistration_sha256": result.preregistration_sha256,
                "runner_sha256": result.runner_sha256,
                "result_sha256": sha256(RESULT_PATH),
                "markdown_sha256": sha256(MARKDOWN_PATH),
                "original_record_id": ORIGINAL_RECORD_ID,
            },
            "metrics": result.metrics,
        },
    )
    return {
        "result": RESULT_PATH.relative_to(ROOT).as_posix(),
        "result_sha256": sha256(RESULT_PATH), "markdown_sha256": sha256(MARKDOWN_PATH),
        "ledger_record_id": record.record_id, "conclusion": result.conclusion,
        "output_policy": output_policy(),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--design-check", action="store_true")
    modes.add_argument("--freeze-preregistration", action="store_true")
    modes.add_argument("--preflight", action="store_true")
    modes.add_argument("--run-and-publish", action="store_true")
    args = parser.parse_args()
    try:
        if args.design_check:
            print(json.dumps({
                "research_id": RESEARCH_ID, "research_type": RESEARCH_TYPE,
                "status": "design_only_no_statistics", "design": scientific_design(),
                "output_policy": output_policy(),
            }, ensure_ascii=False, indent=2))
        elif args.freeze_preregistration:
            print(freeze_preregistration())
        elif args.preflight:
            print(json.dumps(preflight(), ensure_ascii=False, indent=2))
        else:
            print(json.dumps(run_and_publish(), ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        if args.run_and_publish:
            _record_attempt(exc)
        raise


if __name__ == "__main__":
    raise SystemExit(main())
