#!/usr/bin/env python3
"""R561: PIT screen for dividend yield, cash safety, and their combinations."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.backtest import stats_v2  # noqa: E402
from app.factor_research.incremental import pairwise_cross_sectional_correlation  # noqa: E402
from app.factor_research.research_contract import (  # noqa: E402
    ResearchResultEnvelope,
    publish_research_artifacts,
)
from app.factor_research.signal_scan import calculate_rank_ic  # noqa: E402
from app.strategy.scoring import neutralize_scoring_columns  # noqa: E402

RESEARCH_TYPE = "statistical_screen"
RESEARCH_ID = "R561B"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r561b_dividend_cash_safety_preregistration.json"
)
RUNNER = "scripts/research_r561_dividend_cash_safety.py"
DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
CANDIDATE_ROOT = DATA / "factor_research" / "candidates" / "r561"
PREREG = RESEARCH / "r561b_dividend_cash_safety_preregistration.json"
RESULT = RESEARCH / "r561b_dividend_cash_safety_result.json"
MARKDOWN = RESEARCH / "r561b_dividend_cash_safety_result.md"
MEMBERSHIP = RESEARCH / "r526_unified_pit_bundle_window" / "daily_snapshots.parquet"
INDUSTRY = RESEARCH / "r526_unified_pit_bundle_window" / "industry_history.parquet"
ALT_CONFIG = DATA / "ext_data" / "alt_hs300" / "config.json"

START = date(2022, 5, 5)
TRAIN_END = date(2024, 12, 31)
VALIDATION_START = date(2025, 1, 1)
VALIDATION_END = date(2025, 10, 13)
RECENT_START = date(2025, 10, 14)
END = date(2026, 11, 5)
HORIZONS = (20, 60)
MINIMUM_CROSS_SECTION = 30
MINIMUM_COVERAGE = 0.75
MINIMUM_VALID_DATES = 500
MINIMUM_TRAIN_IC = 0.005
MAX_INCREMENTAL_P = 0.20
MAX_FDR_Q = 0.20
MAX_STABLE7_CORRELATION = 0.85
JOINT_GATE_QUANTILE = 0.70

EXPECTED_CANDIDATES = (
    "cf_r561_cash_safety",
    "cf_r561_dividend",
    "cf_r561_dividend_cash_additive",
    "cf_r561_dividend_cash_gate",
    "cf_r561_dividend_cash_interaction",
)
DIVIDEND_ID = "cf_r561_dividend"
CASH_SAFETY_ID = "cf_r561_cash_safety"
ADDITIVE_ID = "cf_r561_dividend_cash_additive"
INTERACTION_ID = "cf_r561_dividend_cash_interaction"
GATE_ID = "cf_r561_dividend_cash_gate"
SOURCE_RESULTS = {
    "r547_result": RESEARCH / "r547_incremental_factor_screen_result.json",
    "r547_preregistration": RESEARCH / "r547_incremental_factor_screen_preregistration.json",
    "r548_result": RESEARCH / "r548_multi_horizon_incremental_screen_result.json",
    "r548_preregistration": RESEARCH / "r548_multi_horizon_incremental_screen_preregistration.json",
    "r543_result": RESEARCH / "r543_stable_ic_subset_result.json",
    "r530_result": RESEARCH / "r530_unified_factor_library_mc_result.json",
}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_sidecar(path: Path) -> str:
    sidecar = path.with_name(path.name + ".sha256")
    if not sidecar.is_file():
        raise RuntimeError(f"missing sidecar: {path}")
    parts = sidecar.read_text(encoding="ascii").strip().split()
    if len(parts) != 2 or parts[1] != path.name or parts[0] != sha256(path):
        raise RuntimeError(f"invalid sidecar: {path}")
    return parts[0]


def _load_module(name: str) -> Any:
    path = ROOT / "scripts" / f"{name}.py"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _write_immutable(path: Path, raw: bytes) -> None:
    if path.exists():
        raise FileExistsError(f"immutable research artifact already exists: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
    path.with_name(path.name + ".sha256").write_text(
        f"{hashlib.sha256(raw).hexdigest()}  {path.name}\n", encoding="ascii"
    )


def policy_hash(value: dict[str, str]) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def _ext_timeseries_hash() -> str:
    root = DATA / "ext_data" / "alt_hs300" / "timeseries"
    if not root.is_dir():
        raise FileNotFoundError(root)
    digest = hashlib.sha256()
    for path in sorted(root.glob("date=*/part.parquet")):
        digest.update(path.relative_to(DATA).as_posix().encode("utf-8"))
        digest.update(b"\0")
        with path.open("rb") as stream:
            while chunk := stream.read(1024 * 1024):
                digest.update(chunk)
        digest.update(b"\0")
    return digest.hexdigest()


def _input_paths(root: Path) -> dict[str, Path]:
    return {
        "membership": root / MEMBERSHIP.relative_to(ROOT),
        "industry": root / INDUSTRY.relative_to(ROOT),
        "metrics": root / "data/financials/metrics/part.parquet",
        "income": root / "data/financials/income/part.parquet",
        "balance_sheet": root / "data/financials/balance_sheet/part.parquet",
        "cash_flow": root / "data/financials/cash_flow/part.parquet",
        "alt_config": root / ALT_CONFIG.relative_to(ROOT),
        **{name: root / path.relative_to(ROOT) for name, path in SOURCE_RESULTS.items()},
    }


def load_candidate_definitions(root: Path) -> dict[str, dict[str, Any]]:
    root = Path(root)
    candidate_root = root / CANDIDATE_ROOT.relative_to(ROOT)
    definitions: dict[str, dict[str, Any]] = {}
    for path in sorted(candidate_root.glob("*.json")):
        raw = json.loads(path.read_text(encoding="utf-8"))
        factor_id = str(raw.get("id") or "")
        if raw.get("kind") not in {"single", "composite", "interaction", "threshold"}:
            raise ValueError(f"R561 candidate has invalid kind: {path.name}")
        if raw.get("status") != "draft":
            raise ValueError(f"R561 candidate must remain draft: {path.name}")
        members = raw.get("members")
        if not isinstance(members, dict) or not members:
            raise ValueError(f"R561 candidate has no members: {path.name}")
        if raw["kind"] == "single" and len(members) != 1:
            raise ValueError(f"R561 single candidate must have one member: {path.name}")
        if raw["kind"] == "composite" and abs(
            sum(abs(float(weight)) for weight in members.values()) - 1.0
        ) > 1e-9:
            raise ValueError(f"R561 composite weights must sum to one: {path.name}")
        if raw["kind"] == "threshold" and float(raw.get("quantile", -1.0)) != JOINT_GATE_QUANTILE:
            raise ValueError(f"R561 gate quantile is not frozen: {path.name}")
        verify_sidecar(path)
        if factor_id in definitions:
            raise ValueError(f"duplicate R561 candidate: {factor_id}")
        definitions[factor_id] = raw
    if tuple(sorted(definitions)) != EXPECTED_CANDIDATES:
        raise RuntimeError(f"R561 candidates differ: {sorted(definitions)}")
    return definitions


def add_horizon_returns(frame: pl.DataFrame, horizons: tuple[int, ...]) -> pl.DataFrame:
    return frame.with_columns(
        [
            (pl.col("close").shift(-h).over("symbol") / pl.col("close") - 1.0).alias(
                f"forward_return_{h}d"
            )
            for h in horizons
        ]
    )


def _rank_pct(frame: pl.DataFrame, column: str, output: str) -> pl.DataFrame:
    denominator = pl.col(column).is_not_null().sum().over("date")
    return frame.with_columns(
        pl.when(denominator > 0)
        .then(pl.col(column).rank("average").over("date") / denominator)
        .otherwise(None)
        .alias(output)
    )


def add_interaction_score(
    frame: pl.DataFrame,
    dividend_column: str,
    cash_column: str,
    *,
    output_column: str = "_r561_interaction",
) -> pl.DataFrame:
    if dividend_column not in frame or cash_column not in frame:
        raise ValueError("interaction source columns missing")
    work = _rank_pct(frame, dividend_column, "_r561_dividend_pct")
    work = _rank_pct(work, cash_column, "_r561_cash_pct")
    return work.with_columns(
        pl.when(
            pl.col("_r561_dividend_pct").is_not_null()
            & pl.col("_r561_cash_pct").is_not_null()
        )
        .then(pl.col("_r561_dividend_pct") * pl.col("_r561_cash_pct"))
        .otherwise(None)
        .alias(output_column)
    )


def add_joint_gate_score(
    frame: pl.DataFrame,
    *,
    additive_column: str,
    dividend_column: str,
    cash_column: str,
    threshold: float,
    output_column: str,
) -> pl.DataFrame:
    if not 0.0 < threshold < 1.0:
        raise ValueError("joint gate threshold must be in (0, 1)")
    work = _rank_pct(frame, dividend_column, "_r561_gate_dividend_pct")
    work = _rank_pct(work, cash_column, "_r561_gate_cash_pct")
    return work.with_columns(
        pl.when(
            (pl.col("_r561_gate_dividend_pct") >= threshold)
            & (pl.col("_r561_gate_cash_pct") >= threshold)
            & pl.col(additive_column).is_not_null()
        )
        .then(pl.col(additive_column))
        .otherwise(None)
        .alias(output_column)
    )


def materialize_composite(frame: pl.DataFrame, definition: dict[str, Any]) -> pl.DataFrame:
    r547 = _load_module("research_r547_incremental_factor_screen")
    return r547.materialize_composite(frame, definition, minimum_weight_coverage=0.75)


def _add_sources(panel: pl.DataFrame, definitions: dict[str, dict[str, Any]]) -> pl.DataFrame:
    r547 = _load_module("research_r547_incremental_factor_screen")
    enriched = r547._add_candidate_sources(panel, {
        DIVIDEND_ID: definitions[DIVIDEND_ID],
        CASH_SAFETY_ID: definitions[CASH_SAFETY_ID],
    })
    if DIVIDEND_ID not in enriched.columns:
        enriched = materialize_composite(enriched, definitions[DIVIDEND_ID])
    if CASH_SAFETY_ID not in enriched.columns:
        enriched = materialize_composite(enriched, definitions[CASH_SAFETY_ID])
    if ADDITIVE_ID not in enriched.columns:
        enriched = materialize_composite(enriched, definitions[ADDITIVE_ID])
    enriched = add_interaction_score(
        enriched,
        DIVIDEND_ID,
        CASH_SAFETY_ID,
        output_column=INTERACTION_ID,
    )
    enriched = add_joint_gate_score(
        enriched,
        additive_column=ADDITIVE_ID,
        dividend_column=DIVIDEND_ID,
        cash_column=CASH_SAFETY_ID,
        threshold=JOINT_GATE_QUANTILE,
        output_column=GATE_ID,
    )
    missing = [factor_id for factor_id in EXPECTED_CANDIDATES if factor_id not in enriched.columns]
    if missing:
        raise RuntimeError(f"R561 dependencies missing: {missing}")
    return enriched


def _coverage(panel: pl.DataFrame, factor_id: str) -> dict[str, Any]:
    valid = panel.filter(pl.col(factor_id).is_not_null())
    widths = valid.group_by("date").len().sort("date")["len"]
    return {
        "rows": panel.height,
        "valid_factor_rows": valid.height,
        "factor_non_null_ratio": round(valid.height / panel.height, 6) if panel.height else 0.0,
        "valid_dates": widths.len(),
        "minimum_cross_section": int(widths.min()) if widths.len() else 0,
        "median_cross_section": round(float(widths.median()), 3) if widths.len() else 0.0,
    }


def _candidate_panel(panel: pl.DataFrame, factor_id: str, horizon: int) -> pl.DataFrame:
    denominator = pl.col(factor_id).is_not_null().sum().over("date")
    return panel.select(
        "symbol",
        "date",
        "industry_l1",
        "log_float_mv",
        pl.col(f"forward_return_{horizon}d").alias("forward_return"),
        pl.col(factor_id).alias("_candidate_score"),
        pl.when(denominator > 0)
        .then(pl.col(factor_id).rank("average").over("date") / denominator)
        .otherwise(None)
        .alias("_candidate_pct"),
    ).filter(pl.col("_candidate_score").is_not_null())


def _period(ic: pl.DataFrame, start: date, end: date, horizon: int) -> dict[str, Any]:
    from app.factor_research.parameter_mc import stats_for_period

    return stats_for_period(ic, start, end, 1, horizon=horizon, include_distribution=True)


def _delta(paired: pl.DataFrame, start: date, end: date, horizon: int) -> dict[str, Any]:
    values = (
        paired.filter((pl.col("date") >= start) & (pl.col("date") <= end))
        .select((pl.col("combined_ic") - pl.col("base_ic")).alias("delta"))["delta"]
        .to_numpy()
    )
    if values.size <= horizon + 2:
        return {"n_dates": int(values.size), "directional_delta": None, "nw_t": None, "p_value": None}
    nw = stats_v2.newey_west_t(values, lag=horizon)
    return {
        "n_dates": int(values.size),
        "directional_delta": round(float(values.mean()), 6),
        "nw_t": round(float(nw[0]), 6) if nw is not None else None,
        "p_value": round(float(stats_v2.normal_two_sided_p(nw[0])), 8) if nw is not None else None,
    }


def _evaluate_horizon(
    factor_id: str,
    base: pl.DataFrame,
    panel: pl.DataFrame,
    horizon: int,
) -> dict[str, Any]:
    candidate = _candidate_panel(panel, factor_id, horizon)
    work = (
        base.join(candidate, on=["symbol", "date"], how="inner")
        .filter(pl.col("forward_return").is_not_null())
        .sort(["date", "symbol"])
    )
    work = work.with_columns(
        (0.8 * pl.col("_base_pct") + 0.2 * pl.col("_candidate_pct")).alias("_combined_pct")
    )
    base_ic = calculate_rank_ic(work, "_base_pct", "forward_return", minimum=MINIMUM_CROSS_SECTION)
    candidate_ic = calculate_rank_ic(work, "_candidate_pct", "forward_return", minimum=MINIMUM_CROSS_SECTION)
    combined_ic = calculate_rank_ic(work, "_combined_pct", "forward_return", minimum=MINIMUM_CROSS_SECTION)
    paired = (
        base_ic.select(["date", pl.col("ic").alias("base_ic")])
        .join(combined_ic.select(["date", pl.col("ic").alias("combined_ic")]), on="date", how="inner")
        .sort("date")
    )
    _, correlations = pairwise_cross_sectional_correlation(
        work,
        {"stable7": "_base_pct", "candidate": "_candidate_pct"},
        minimum_symbols=MINIMUM_CROSS_SECTION,
    )
    corr = correlations.get("stable7|candidate") or correlations.get("candidate|stable7") or {}
    raw = {
        "train": _period(candidate_ic, START, TRAIN_END, horizon),
        "validation": _period(candidate_ic, VALIDATION_START, VALIDATION_END, horizon),
        "recent": _period(candidate_ic, RECENT_START, END, horizon),
        "full": _period(candidate_ic, START, END, horizon),
    }
    incremental = {
        "train": _delta(paired, START, TRAIN_END, horizon),
        "validation": _delta(paired, VALIDATION_START, VALIDATION_END, horizon),
        "recent": _delta(paired, RECENT_START, END, horizon),
        "full": _delta(paired, START, END, horizon),
    }
    neutral_panel = neutralize_scoring_columns(
        panel,
        [factor_id],
        {"industry": "industry_l1", "styles": ["log_float_mv"]},
        universe_col=None,
    )
    neutral_candidate = _candidate_panel(neutral_panel, factor_id, horizon)
    neutral_work = (
        base.join(neutral_candidate, on=["symbol", "date"], how="inner")
        .filter(pl.col("forward_return").is_not_null())
        .sort(["date", "symbol"])
    )
    neutral_ic = calculate_rank_ic(
        neutral_work, "_candidate_pct", "forward_return", minimum=MINIMUM_CROSS_SECTION
    )
    return {
        "horizon": horizon,
        "coverage": _coverage(panel, factor_id),
        "raw_ic": raw,
        "neutral_ic": {
            "train": _period(neutral_ic, START, TRAIN_END, horizon),
            "validation": _period(neutral_ic, VALIDATION_START, VALIDATION_END, horizon),
            "recent": _period(neutral_ic, RECENT_START, END, horizon),
            "full": _period(neutral_ic, START, END, horizon),
        },
        "incremental": incremental,
        "correlation_to_stable7": round(abs(float(corr["mean_abs"])), 6)
        if corr.get("mean_abs") is not None else None,
        "train_ic": raw["train"].get("directional_ic"),
        "validation_ic": raw["validation"].get("directional_ic"),
        "recent_ic": raw["recent"].get("directional_ic"),
        "q_value": None,
    }


def _horizon_gate(row: dict[str, Any], horizon: int) -> dict[str, Any]:
    coverage = row.get("coverage") or {}
    train_inc = (row.get("incremental") or {}).get("train") or {}
    p_value = train_inc.get("p_value")
    selection_checks = {
        "coverage_ge_0_75": float(coverage.get("factor_non_null_ratio") or 0.0) >= MINIMUM_COVERAGE,
        "valid_dates_ge_500": int(coverage.get("valid_dates") or 0) >= MINIMUM_VALID_DATES,
        "train_ic_ge_0_005": float(row.get("train_ic") or 0.0) >= MINIMUM_TRAIN_IC,
        "validation_ic_positive": float(row.get("validation_ic") or 0.0) > 0.0,
        "incremental_train_positive": float(train_inc.get("directional_delta") or 0.0) > 0.0,
        "incremental_nw_p_le_0_20": p_value is not None and float(p_value) <= MAX_INCREMENTAL_P,
        "fdr_q_le_0_20": row.get("q_value") is not None and float(row["q_value"]) <= MAX_FDR_Q,
        "stable7_corr_le_0_85": row.get("correlation_to_stable7") is None
        or float(row["correlation_to_stable7"]) <= MAX_STABLE7_CORRELATION,
    }
    recent_ic = row.get("recent_ic")
    diagnostics = {
        "recent_ic_positive": isinstance(recent_ic, (int, float)) and float(recent_ic) > 0.0,
        "recent_is_diagnostic_only": True,
    }
    return {
        "horizon": horizon,
        "checks": {**selection_checks, **diagnostics},
        "selection_checks": selection_checks,
        "diagnostics": diagnostics,
        "pass": all(selection_checks.values()),
    }


def candidate_gate(candidate: dict[str, Any]) -> dict[str, Any]:
    horizons = candidate.get("horizons") or {}
    checks = {str(h): _horizon_gate(row, h) for h, row in sorted(horizons.items())}
    passing = [int(h) for h, check in checks.items() if check["pass"]]
    primary = 60 if 60 in passing else None
    recent_ic = candidate.get("recent_ic")
    if recent_ic is None and primary is not None:
        recent_ic = (horizons[str(primary)].get("raw_ic") or {}).get("recent", {}).get("directional_ic")
    return {
        "horizon_checks": checks,
        "selection_pass": primary is not None,
        "primary_horizon": primary,
        "diagnostics": {
            "recent_ic_positive": isinstance(recent_ic, (int, float)) and float(recent_ic) > 0.0,
            "recent_is_diagnostic_only": True,
            "twenty_day_confirmation": bool(checks.get("20", {}).get("pass")),
            "selection_requires_60d": True,
        },
        "conclusion": "finalist" if primary is not None else "rejected",
    }


def interaction_dominance_checks(candidates: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    def values(factor_id: str, horizon: str) -> tuple[float | None, float | None]:
        row = ((candidates.get(factor_id) or {}).get("horizons") or {}).get(horizon) or {}
        return row.get("train_ic"), row.get("validation_ic")

    results: dict[str, dict[str, Any]] = {}
    for target, references in {
        INTERACTION_ID: (DIVIDEND_ID, CASH_SAFETY_ID),
        GATE_ID: (ADDITIVE_ID,),
    }.items():
        checks: dict[str, bool] = {}
        for horizon in ("20", "60"):
            target_train, target_validation = values(target, horizon)
            for reference in references:
                ref_train, ref_validation = values(reference, horizon)
                checks[f"{horizon}d_beats_{reference}_train"] = (
                    target_train is not None
                    and ref_train is not None
                    and float(target_train) > float(ref_train)
                )
                checks[f"{horizon}d_beats_{reference}_validation"] = (
                    target_validation is not None
                    and ref_validation is not None
                    and float(target_validation) > float(ref_validation)
                )
        results[target] = {"checks": checks, "pass": all(checks.values())}
    return results


def _assign_fdr(candidates: dict[str, dict[str, Any]]) -> None:
    trials = [
        (factor_id, horizon, row)
        for factor_id, candidate in candidates.items()
        for horizon, row in candidate["horizons"].items()
    ]
    qvalues = stats_v2.bh_fdr_qvalues(
        [((row.get("incremental") or {}).get("train") or {}).get("p_value") for _, _, row in trials]
    )
    for (_, _, row), qvalue in zip(trials, qvalues, strict=True):
        row["q_value"] = round(float(qvalue), 8) if qvalue is not None else None


def scientific_design() -> dict[str, Any]:
    return {
        "candidates": list(EXPECTED_CANDIDATES),
        "horizons": list(HORIZONS),
        "baseline": "stable7 rank-percentile composite from R547",
        "dividend_member": "ext_alt_hs300_dividend_yield",
        "cash_safety_members": {
            "ext_alt_hs300_cash_flow_stability_4q_low": 0.30,
            "debt_ratio_latest": -0.25,
            "ocf_debt": 0.25,
            "ocf_ni": 0.20,
        },
        "interaction": "dividend_rank_pct * cash_safety_rank_pct",
        "joint_gate": "additive_score when both daily ranks >= 0.70; otherwise null",
        "selection_policy": "60-day train+validation gates; 20-day confirmation; recent report-only",
        "windows": {
            "start": str(START),
            "train_end": str(TRAIN_END),
            "validation_start": str(VALIDATION_START),
            "validation_end": str(VALIDATION_END),
            "recent_start": str(RECENT_START),
            "end": str(END),
        },
        "execution": {
            "matching": "signal_close_to_horizon_close_return",
            "cost_multiplier": 2,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "cost_multipliers": [3, 5],
        "cost_policy": "2x baseline; 3x stress; 5x warning only",
        "gates": {
            "coverage_min": MINIMUM_COVERAGE,
            "valid_dates_min": MINIMUM_VALID_DATES,
            "minimum_cross_section": MINIMUM_CROSS_SECTION,
            "train_ic_min": MINIMUM_TRAIN_IC,
            "validation_ic_positive": True,
            "incremental_train_positive": True,
            "incremental_nw_p_max": MAX_INCREMENTAL_P,
            "fdr_q_max": MAX_FDR_Q,
            "stable7_correlation_max": MAX_STABLE7_CORRELATION,
            "interaction_must_beat_both_legs": True,
            "gate_must_beat_additive": True,
            "recent_policy": "report_only_not_used_for_selection",
        },
        "standard_validation": {
            "schema_version": 1,
            "suite_version": "v1",
            "gbm": {
                "required": False,
                "status": "not_applicable",
                "reason": "Statistical factor screen produces no portfolio path",
            },
            "parameter_mc": {
                "required": False,
                "status": "not_applicable",
                "reason": "Factor formulas are frozen before evaluation",
            },
        },
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    }


def freeze_preregistration(root: Path) -> Path:
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        raise FileExistsError(f"R561 preregistration already exists: {PREREG}")
    definitions = load_candidate_definitions(root)
    candidate_hashes = {
        factor_id: sha256(root / CANDIDATE_ROOT.relative_to(ROOT) / f"{factor_id}.json")
        for factor_id in definitions
    }
    design = scientific_design()
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": "Does dividend yield add independent incremental HS300 signal, and does cash-backed earnings and balance-sheet safety improve it through additive, multiplicative, or joint-threshold construction?",
        "hypothesis": "Dividend yield may be more persistent when backed by stable cash generation and lower leverage; a multiplicative interaction or joint threshold should beat both standalone legs if that condition matters.",
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "data_source": "project_data_with_r526_pit_membership",
        "input_hashes": {
            **{name: sha256(path) for name, path in _input_paths(root).items()},
            "alt_timeseries": _ext_timeseries_hash(),
            "candidate_definitions": policy_hash(candidate_hashes),
        },
        "parameters": {**design, "candidate_definitions": candidate_hashes},
        "sample": design["windows"],
        "execution": design["execution"],
        "gates": design["gates"],
        "falsification_checks": [
            "selection_uses_training_and_validation_only",
            "recent_not_used_for_selection",
            "interaction_is_rank_product_not_average",
            "missing_either_interaction_leg_is_null",
            "joint_gate_requires_both_quantiles",
            "financial_factors_use_announcement_t_plus_one_gate",
            "r526_pit_membership_and_industry_used",
            "industry_and_size_neutralization_reported",
            "no_portfolio_return_claim",
        ],
        "output_policy": design["output_policy"],
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    _write_immutable(PREREG, raw)
    return PREREG


def _verify_binding(root: Path) -> None:
    prereg = json.loads((root / RESEARCH_PREREGISTRATION).read_text(encoding="utf-8"))
    verify_sidecar(root / RESEARCH_PREREGISTRATION)
    if prereg["runner_sha256"] != sha256(Path(__file__).resolve()):
        raise RuntimeError("R561 runner hash no longer matches preregistration")
    definitions = load_candidate_definitions(root)
    hashes = {
        factor_id: sha256(root / CANDIDATE_ROOT.relative_to(ROOT) / f"{factor_id}.json")
        for factor_id in definitions
    }
    if prereg["parameters"]["candidate_definitions"] != hashes:
        raise RuntimeError("R561 candidate definitions changed")
    if prereg["input_hashes"]["candidate_definitions"] != policy_hash(hashes):
        raise RuntimeError("R561 candidate aggregate hash changed")
    for name, path in _input_paths(root).items():
        if sha256(path) != prereg["input_hashes"].get(name):
            raise RuntimeError(f"R561 input changed: {name}")
    if _ext_timeseries_hash() != prereg["input_hashes"].get("alt_timeseries"):
        raise RuntimeError("R561 extension timeseries changed")


def _negative_knowledge(candidates: dict[str, dict[str, Any]], finalists: list[dict[str, Any]]) -> list[str]:
    knowledge: list[str] = []
    if not finalists:
        knowledge.append(
            "The frozen dividend and cash-safety definitions did not pass the train-plus-validation 60-day gates; this does not invalidate the wider factor library."
        )
    for factor_id in (INTERACTION_ID, GATE_ID):
        row = candidates.get(factor_id) or {}
        dominance = row.get("dominance") or {}
        if dominance and not dominance.get("pass"):
            knowledge.append(
                f"{factor_id} failed its pre-registered dominance check; this is construction-specific negative knowledge."
            )
    return knowledge


def build_payload(*, base: pl.DataFrame, candidates: dict[str, dict[str, Any]], panel: pl.DataFrame) -> dict[str, Any]:
    _assign_fdr(candidates)
    dominance = interaction_dominance_checks(candidates)
    for factor_id, row in candidates.items():
        row["gate"] = candidate_gate(row)
        if factor_id in dominance:
            row["dominance"] = dominance[factor_id]
            if not dominance[factor_id]["pass"]:
                row["gate"]["selection_pass"] = False
                row["gate"]["conclusion"] = "rejected"
                row["gate"]["dominance_failed"] = True
    finalists = [
        {"factor_id": factor_id, "primary_horizon": row["gate"]["primary_horizon"]}
        for factor_id, row in sorted(candidates.items())
        if row["gate"]["selection_pass"]
    ]
    data_gaps = [
        factor_id
        for factor_id, row in sorted(candidates.items())
        if all(
            not check["checks"]["coverage_ge_0_75"] or not check["checks"]["valid_dates_ge_500"]
            for check in row["gate"]["horizon_checks"].values()
        )
    ]
    base_valid = base.with_columns(pl.col("_base_pct").alias("_base_valid"))
    baseline = {
        "members": list(_load_module("research_r547_incremental_factor_screen").STABLE7),
        "coverage": _coverage(base_valid, "_base_valid"),
        "dataset_rows": base.height,
    }
    conclusion = "watch_only" if finalists else "rejected"
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "design": scientific_design(),
        "baseline": baseline,
        "candidates": candidates,
        "finalists": finalists,
        "data_gaps": data_gaps,
        "conclusion": conclusion,
        "known_limits": [
            "This is a statistical incremental screen, not a portfolio backtest or trading recommendation.",
            "The 20/60-day forward returns overlap and use Newey-West lag equal to the horizon.",
            "Financial fields use project PIT announcement gating; dividend events use the project backward as-of cache.",
            "Recent-year values are diagnostic only; selection uses training and validation.",
            "Industry and size neutralization is a robustness disclosure and does not add a selection gate.",
            "The candidate definitions remain draft and no active version, orders or leverage are produced.",
        ],
        "negative_knowledge": _negative_knowledge(candidates, finalists),
        "standard_validation": scientific_design()["standard_validation"],
        "output_policy": scientific_design()["output_policy"],
    }


def render_markdown(payload: dict[str, Any]) -> str:
    lines = [
        "# R561 股息 × 现金安全",
        "",
        "> 统计因子筛选，不是组合收益或交易结论；20/60 日，训练与验证选参，近期仅披露。",
        "",
        "## 基线",
        "",
        f"- stable7 成员数：{len(payload['baseline']['members'])}",
        f"- 基线有效行：{payload['baseline']['coverage']['valid_factor_rows']:,}",
        f"- 结论：`{payload['conclusion']}`",
        "",
        "## 结果",
        "",
        "| 候选 | 周期 | 覆盖 | train IC | validation IC | recent IC | 增量 IC | 增量 p | q | stable7 相关 | 中性 train IC | 中性 validation IC | 门槛 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for factor_id, row in sorted(payload["candidates"].items()):
        for horizon, trial in sorted(row["horizons"].items()):
            gate = row["gate"]["horizon_checks"][horizon]
            inc = trial["incremental"]["train"]
            cov = trial["coverage"]
            neutral = trial.get("neutral_ic") or {}
            lines.append(
                f"| `{factor_id}` | {horizon}d | {cov['factor_non_null_ratio']:.2%} "
                f"| {trial['raw_ic']['train'].get('directional_ic')} "
                f"| {trial['raw_ic']['validation'].get('directional_ic')} "
                f"| {trial['raw_ic']['recent'].get('directional_ic')} "
                f"| {inc.get('directional_delta')} | {inc.get('p_value')} "
                f"| {trial.get('q_value')} | {trial.get('correlation_to_stable7')} "
                f"| {neutral.get('train', {}).get('directional_ic')} "
                f"| {neutral.get('validation', {}).get('directional_ic')} "
                f"| {'PASS' if gate['pass'] else 'reject'} |"
            )
    lines += [
        "",
        "## 入选与缺口",
        "",
        f"- finalists：{payload['finalists'] if payload['finalists'] else '无'}",
        f"- data gaps：{payload['data_gaps'] if payload['data_gaps'] else '无'}",
        "",
        "## 负知识",
        "",
        *[f"- {item}" for item in payload["negative_knowledge"]],
        "",
        "## 边界",
        "",
        *[f"- {item}" for item in payload["known_limits"]],
        "",
    ]
    return "\n".join(lines)


def publish_result(payload: dict[str, Any]) -> dict[str, Any]:
    prereg_hash = verify_sidecar(PREREG)
    prereg = json.loads(PREREG.read_text(encoding="utf-8"))
    result = ResearchResultEnvelope.model_validate(
        {
            "schema_version": 1,
            "research_id": RESEARCH_ID,
            "research_type": RESEARCH_TYPE,
            "runner": RUNNER,
            "runner_sha256": prereg["runner_sha256"],
            "preregistration_sha256": prereg_hash,
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "conclusion": payload["conclusion"],
            "gate_results": {
                "finalists": payload["finalists"],
                "data_gaps": payload["data_gaps"],
                "selection_uses_recent": False,
            },
            "metrics": {
                "design": payload["design"],
                "baseline": payload["baseline"],
                "candidates": payload["candidates"],
                "finalists": payload["finalists"],
                "data_gaps": payload["data_gaps"],
                "known_limits": payload["known_limits"],
                "standard_validation": payload["standard_validation"],
                "output_policy": payload["output_policy"],
            },
            "source_result_hashes": [
                sha256(path) for path in SOURCE_RESULTS.values()
            ],
            "formal_evidence": None,
            "known_limits": payload["known_limits"],
            "negative_knowledge": payload["negative_knowledge"],
            "output_policy": payload["output_policy"],
        }
    )
    return publish_research_artifacts(
        DATA,
        preregistration_path=PREREG,
        result=result,
        markdown=render_markdown(payload),
        operation="r561b_dividend_cash_safety_published",
    ).__dict__


def run_study(root: Path) -> dict[str, Any]:
    _verify_binding(root)
    r547 = _load_module("research_r547_incremental_factor_screen")
    definitions = load_candidate_definitions(root)
    membership = r547._load_membership(root)
    panel = r547._load_price_panel(root, membership)
    panel = add_horizon_returns(panel, HORIZONS)
    r530 = _load_module("research_r530_unified_factor_library_mc")
    context = r530._load_context(root, membership)
    context.prices = panel
    context.extended["prices"] = panel
    core = r547._stable_core(root, context, membership)
    base = core.with_columns(pl.col("factor_value").alias("_base_pct")).select(
        "symbol", "date", "_base_pct"
    )
    panel = _add_sources(panel, definitions)
    candidates: dict[str, dict[str, Any]] = {}
    for factor_id, definition in definitions.items():
        candidates[factor_id] = {
            "factor_id": factor_id,
            "label": definition["label"],
            "kind": definition["kind"],
            "members": definition["members"],
            "horizons": {
                str(horizon): _evaluate_horizon(factor_id, base, panel, horizon)
                for horizon in HORIZONS
            },
        }
    return build_payload(base=base, candidates=candidates, panel=panel)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    if args.freeze_preregistration:
        path = freeze_preregistration(ROOT)
        print(json.dumps({"preregistration": path.relative_to(ROOT).as_posix()}))
        return 0
    if args.preflight:
        print(json.dumps(scientific_design(), ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("R561 result already exists; refusing overwrite")
    payload = run_study(ROOT)
    published = publish_result(payload)
    print(
        json.dumps(
            {
                "conclusion": payload["conclusion"],
                "finalists": payload["finalists"],
                "data_gaps": payload["data_gaps"],
                "published_result": str(published.get("result_path")),
                "ledger_record_id": published.get("ledger_record_id"),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
