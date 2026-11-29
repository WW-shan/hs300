#!/usr/bin/env python3
"""R565: industry-relative value, growth and quality factor screen."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.backtest import stats_v2  # noqa: E402
from app.factor_research.incremental import (  # noqa: E402
    pairwise_cross_sectional_correlation,
)
from app.factor_research.research_contract import (  # noqa: E402
    ResearchResultEnvelope,
    publish_research_artifacts,
)
from app.factor_research.signal_scan import calculate_rank_ic  # noqa: E402
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)
from app.strategy.scoring import neutralize_scoring_columns  # noqa: E402

RESEARCH_TYPE = "statistical_screen"
RESEARCH_ID = "R565"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r565_industry_relative_fundamentals_preregistration.json"
)
RUNNER = "scripts/research_r565_industry_relative_fundamentals.py"
DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
CANDIDATE_ROOT = DATA / "factor_research" / "candidates" / "r565"
PREREG = RESEARCH / "r565_industry_relative_fundamentals_preregistration.json"
RESULT = RESEARCH / "r565_industry_relative_fundamentals_result.json"
MARKDOWN = RESEARCH / "r565_industry_relative_fundamentals_result.md"
MEMBERSHIP = RESEARCH / "r526_unified_pit_bundle_window" / "daily_snapshots.parquet"
INDUSTRY = RESEARCH / "r526_unified_pit_bundle_window" / "industry_history.parquet"
R547_RESULT = RESEARCH / "r547_incremental_factor_screen_result.json"
R543_RESULT = RESEARCH / "r543_stable_ic_subset_result.json"
R530_RESULT = RESEARCH / "r530_unified_factor_library_mc_result.json"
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
MIN_INDUSTRY_MEMBERS = 5
VALUE_WEIGHTS = {"pb": 0.45, "ocf_debt": 0.35, "debt": 0.20}
GROWTH_WEIGHTS = {"revenue": 0.35, "net_income": 0.35, "gross_margin": 0.30}
QUALITY_WEIGHTS = {"roe": 0.40, "ocf_ni": 0.35, "debt": 0.25}
ADDITIVE_WEIGHTS = {
    "industry_value": 0.35,
    "industry_growth": 0.35,
    "industry_quality": 0.30,
}
EXPECTED_CANDIDATES = (
    "cf_r565_industry_value",
    "cf_r565_industry_growth",
    "cf_r565_industry_quality",
    "cf_r565_industry_fundamental_additive",
    "cf_r565_industry_value_quality_interaction",
)
VALUE_ID = EXPECTED_CANDIDATES[0]
GROWTH_ID = EXPECTED_CANDIDATES[1]
QUALITY_ID = EXPECTED_CANDIDATES[2]
ADDITIVE_ID = EXPECTED_CANDIDATES[3]
INTERACTION_ID = EXPECTED_CANDIDATES[4]
PB_CONTROL_ID = "cf_r565_pb_control"
OCF_DEBT_CONTROL_ID = "cf_r565_ocf_debt_control"
DEBT_CONTROL_ID = "cf_r565_debt_control"
REVENUE_GROWTH_CONTROL_ID = "cf_r565_revenue_growth_control"
NET_INCOME_GROWTH_CONTROL_ID = "cf_r565_net_income_growth_control"
GROSS_MARGIN_CONTROL_ID = "cf_r565_gross_margin_control"
ROE_CONTROL_ID = "cf_r565_roe_control"
OCF_NI_CONTROL_ID = "cf_r565_ocf_ni_control"
PB_FIELD = "pb_latest"
OCF_DEBT_FIELD = "ocf_debt"
DEBT_FIELD = "debt_ratio_latest"
REVENUE_FIELD = "revenue_yoy_latest"
NET_INCOME_FIELD = "net_income_yoy_latest"
GROSS_MARGIN_FIELD = "gross_margin_latest"
ROE_FIELD = "roe_latest"
OCF_NI_FIELD = "ocf_ni"
CONTINUOUS_FIELDS = (
    PB_FIELD,
    OCF_DEBT_FIELD,
    DEBT_FIELD,
    REVENUE_FIELD,
    NET_INCOME_FIELD,
    GROSS_MARGIN_FIELD,
    ROE_FIELD,
    OCF_NI_FIELD,
)
EVENT_FIELDS: tuple[str, ...] = ()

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


def load_candidate_definitions(root: Path) -> dict[str, dict[str, Any]]:
    root = Path(root)
    candidate_root = root / CANDIDATE_ROOT.relative_to(ROOT)
    definitions: dict[str, dict[str, Any]] = {}
    for path in sorted(candidate_root.glob("*.json")):
        if path.name.endswith(".sha256"):
            continue
        raw = json.loads(path.read_text(encoding="utf-8"))
        factor_id = str(raw.get("id") or "")
        if raw.get("kind") not in {"composite", "interaction"}:
            raise ValueError(f"R565 candidate has invalid kind: {path.name}")
        if raw.get("status") != "draft":
            raise ValueError(f"R565 candidate must remain draft: {path.name}")
        if not isinstance(raw.get("members"), dict) or not raw["members"]:
            raise ValueError(f"R565 candidate has no members: {path.name}")
        verify_sidecar(path)
        if factor_id in definitions:
            raise ValueError(f"duplicate R565 candidate: {factor_id}")
        definitions[factor_id] = raw
    if set(definitions) != set(EXPECTED_CANDIDATES):
        raise RuntimeError(f"R565 candidates differ: {sorted(definitions)}")
    return {factor_id: definitions[factor_id] for factor_id in EXPECTED_CANDIDATES}


def _industry_rank_pct(
    frame: pl.DataFrame,
    column: str,
    output: str,
    *,
    min_group: int = MIN_INDUSTRY_MEMBERS,
) -> pl.DataFrame:
    valid_count = pl.col(column).count().over(["date", "industry_l1"])
    rank = pl.col(column).rank("average").over(["date", "industry_l1"])
    eligible = pl.col(column).is_not_null() & (valid_count >= min_group)
    return frame.with_columns(
        pl.when(eligible)
        .then(rank / valid_count)
        .otherwise(None)
        .alias(output)
    )


def _industry_rank_weighted_composite(
    frame: pl.DataFrame,
    weights: dict[str, float],
    output: str,
    *,
    prefix: str,
) -> pl.DataFrame:
    required = {"date", "industry_l1", *weights}
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"R565 {output} missing columns: {sorted(missing)}")
    work = frame
    score_columns: list[str] = []
    for index, (field, raw_weight) in enumerate(weights.items()):
        rank_column = f"_{prefix}_rank_{index}"
        work = _industry_rank_pct(work, field, rank_column)
        if float(raw_weight) < 0:
            score_column = f"_{prefix}_score_{index}"
            work = work.with_columns((1.0 - pl.col(rank_column)).alias(score_column))
        else:
            score_column = rank_column
        score_columns.append(score_column)
    expression: pl.Expr | float = 0.0
    for raw_weight, score_column in zip(weights.values(), score_columns, strict=True):
        expression = expression + abs(float(raw_weight)) * pl.col(score_column)
    return work.with_columns(
        pl.when(pl.all_horizontal([pl.col(column).is_not_null() for column in score_columns]))
        .then(expression)
        .otherwise(None)
        .alias(output)
    )


def add_industry_value(frame: pl.DataFrame) -> pl.DataFrame:
    return _industry_rank_weighted_composite(
        frame,
        {
            PB_FIELD: -VALUE_WEIGHTS["pb"],
            OCF_DEBT_FIELD: VALUE_WEIGHTS["ocf_debt"],
            DEBT_FIELD: -VALUE_WEIGHTS["debt"],
        },
        VALUE_ID,
        prefix="r565_value",
    )


def add_industry_growth(frame: pl.DataFrame) -> pl.DataFrame:
    return _industry_rank_weighted_composite(
        frame,
        {
            REVENUE_FIELD: GROWTH_WEIGHTS["revenue"],
            NET_INCOME_FIELD: GROWTH_WEIGHTS["net_income"],
            GROSS_MARGIN_FIELD: GROWTH_WEIGHTS["gross_margin"],
        },
        GROWTH_ID,
        prefix="r565_growth",
    )


def add_industry_quality(frame: pl.DataFrame) -> pl.DataFrame:
    return _industry_rank_weighted_composite(
        frame,
        {
            ROE_FIELD: QUALITY_WEIGHTS["roe"],
            OCF_NI_FIELD: QUALITY_WEIGHTS["ocf_ni"],
            DEBT_FIELD: -QUALITY_WEIGHTS["debt"],
        },
        QUALITY_ID,
        prefix="r565_quality",
    )


def add_industry_fundamental_additive(frame: pl.DataFrame) -> pl.DataFrame:
    return _industry_rank_weighted_composite(
        frame,
        {
            VALUE_ID: ADDITIVE_WEIGHTS["industry_value"],
            GROWTH_ID: ADDITIVE_WEIGHTS["industry_growth"],
            QUALITY_ID: ADDITIVE_WEIGHTS["industry_quality"],
        },
        ADDITIVE_ID,
        prefix="r565_additive",
    )


def add_industry_value_quality_interaction(frame: pl.DataFrame) -> pl.DataFrame:
    required = {"date", "industry_l1", VALUE_ID, QUALITY_ID}
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"R565 interaction missing columns: {sorted(missing)}")
    work = frame
    work = _industry_rank_pct(work, VALUE_ID, "_r565_value_pct")
    work = _industry_rank_pct(work, QUALITY_ID, "_r565_quality_pct")
    return work.with_columns(
        pl.when(
            pl.col("_r565_value_pct").is_not_null()
            & pl.col("_r565_quality_pct").is_not_null()
        )
        .then(pl.col("_r565_value_pct") * pl.col("_r565_quality_pct"))
        .otherwise(None)
        .alias(INTERACTION_ID)
    )


def load_event_diagnostics(frame: pl.DataFrame) -> dict[str, Any]:
    diagnostics: dict[str, Any] = {}
    rows = frame.height
    for field in (*EVENT_FIELDS, *CONTINUOUS_FIELDS):
        if field not in frame.columns:
            continue
        nonnull = frame[field].drop_nulls()
        nonzero = int((nonnull != 0).sum())
        non_null_ratio = len(nonnull) / rows if rows else 0.0
        diagnostics[field] = {
            "rows": rows,
            "non_null_rows": len(nonnull),
            "non_null_ratio": round(non_null_ratio, 6),
            "nonzero_event_rows": nonzero,
            "nonzero_event_ratio": round(nonzero / len(nonnull), 6) if len(nonnull) else 0.0,
            "nonzero_event_ratio_of_non_null": (
                round(nonzero / len(nonnull), 6) if len(nonnull) else 0.0
            ),
            "nonzero_event_ratio_of_rows": round(nonzero / rows, 6) if rows else 0.0,
            "interpretation": "continuous_fundamental_score",
        }
    return diagnostics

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


def _ext_timeseries_hash() -> str:
    root = DATA / "ext_data" / "alt_hs300" / "timeseries"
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
    root = Path(root)
    return {
        "membership": root / MEMBERSHIP.relative_to(ROOT),
        "industry": root / INDUSTRY.relative_to(ROOT),
        "financial_metrics": root / "data" / "financials" / "metrics" / "part.parquet",
        "financial_income": root / "data" / "financials" / "income" / "part.parquet",
        "financial_balance_sheet": root / "data" / "financials" / "balance_sheet" / "part.parquet",
        "financial_cash_flow": root / "data" / "financials" / "cash_flow" / "part.parquet",
        "r547_result": root / R547_RESULT.relative_to(ROOT),
        "r543_result": root / R543_RESULT.relative_to(ROOT),
        "r530_result": root / R530_RESULT.relative_to(ROOT),
    }


def scientific_design() -> dict[str, Any]:
    return {
        "question": (
            "Do industry-relative value, growth and quality add stable7 information, "
            "and do their additive or interaction constructions dominate their component legs?"
        ),
        "hypothesis": (
            "Comparing valuation, growth and quality inside each PIT industry removes the "
            "industry-level level effect and leaves a cleaner stock-selection signal; the "
            "three legs should be complementary rather than substitutes."
        ),
        "pre_freeze_exploratory_ic_observed": False,
        "blindness_status": "coverage_only_no_ic_observed",
        "protocol_status": "confirmatory_no_pre_freeze_ic_exposure",
        "pre_freeze_exposure_disclosure": (
            "Only field coverage was inspected before the protocol freeze; no candidate IC "
            "or return was computed."
        ),
        "pre_freeze_exploratory_observations": [],
        "candidates": list(EXPECTED_CANDIDATES),
        "controls": [
            PB_CONTROL_ID,
            OCF_DEBT_CONTROL_ID,
            DEBT_CONTROL_ID,
            REVENUE_GROWTH_CONTROL_ID,
            NET_INCOME_GROWTH_CONTROL_ID,
            GROSS_MARGIN_CONTROL_ID,
            ROE_CONTROL_ID,
            OCF_NI_CONTROL_ID,
        ],
        "horizons": list(HORIZONS),
        "baseline": "stable7 rank-percentile composite from R547",
        "industry_value_weights": VALUE_WEIGHTS,
        "industry_growth_weights": GROWTH_WEIGHTS,
        "industry_quality_weights": QUALITY_WEIGHTS,
        "additive_weights": ADDITIVE_WEIGHTS,
        "continuous_fields": list(CONTINUOUS_FIELDS),
        "windows": {
            "start": str(START),
            "train_end": str(TRAIN_END),
            "validation_start": str(VALIDATION_START),
            "validation_end": str(VALIDATION_END),
            "recent_start": str(RECENT_START),
            "end": str(END),
        },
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
            "min_industry_members": MIN_INDUSTRY_MEMBERS,
            "recent_policy": "report_only_not_used_for_selection",
            "dominance_horizon": 60,
            "additive_must_beat_all_components": True,
            "interaction_must_beat_value_quality_and_additive": True,
        },
        "execution": {
            "matching": "signal_close_to_horizon_close_return",
            "cost_multiplier": 2,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "cost_policy": "2x baseline; 3x stress; 5x warning only",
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

def add_horizon_returns(frame: pl.DataFrame, horizons: tuple[int, ...]) -> pl.DataFrame:
    return frame.with_columns(
        [
            (
                pl.col("close").shift(-h).over("symbol") / pl.col("close") - 1.0
            ).alias(f"forward_return_{h}d")
            for h in horizons
        ]
    )


def _add_sources(root: Path, panel: pl.DataFrame) -> pl.DataFrame:
    r547 = _load_module("research_r547_incremental_factor_screen")
    control_specs = (
        (PB_CONTROL_ID, {PB_FIELD: 1.0}),
        (OCF_DEBT_CONTROL_ID, {OCF_DEBT_FIELD: 1.0}),
        (DEBT_CONTROL_ID, {DEBT_FIELD: 1.0}),
        (REVENUE_GROWTH_CONTROL_ID, {REVENUE_FIELD: 1.0}),
        (NET_INCOME_GROWTH_CONTROL_ID, {NET_INCOME_FIELD: 1.0}),
        (GROSS_MARGIN_CONTROL_ID, {GROSS_MARGIN_FIELD: 1.0}),
        (ROE_CONTROL_ID, {ROE_FIELD: 1.0}),
        (OCF_NI_CONTROL_ID, {OCF_NI_FIELD: 1.0}),
    )
    control_definitions = {
        factor_id: {
            "id": factor_id,
            "kind": "composite",
            "members": members,
            "label": factor_id,
        }
        for factor_id, members in control_specs
    }
    panel = r547._add_candidate_sources(panel, control_definitions)
    panel = add_industry_value(panel)
    panel = add_industry_growth(panel)
    panel = add_industry_quality(panel)
    panel = add_industry_fundamental_additive(panel)
    return add_industry_value_quality_interaction(panel)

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
    factor_id: str, base: pl.DataFrame, panel: pl.DataFrame, horizon: int
) -> dict[str, Any]:
    candidate = _candidate_panel(panel, factor_id, horizon)
    work = (
        base.join(candidate, on=["symbol", "date"], how="inner")
        .filter(pl.col("forward_return").is_not_null())
        .sort(["date", "symbol"])
    )
    if work.is_empty():
        raise RuntimeError(f"R565 candidate has no overlapping rows: {factor_id}")
    work = work.with_columns(
        (0.8 * pl.col("_base_pct") + 0.2 * pl.col("_candidate_pct")).alias("_combined_pct")
    )
    base_ic = calculate_rank_ic(
        work, "_base_pct", "forward_return", minimum=MINIMUM_CROSS_SECTION
    )
    candidate_ic = calculate_rank_ic(
        work, "_candidate_pct", "forward_return", minimum=MINIMUM_CROSS_SECTION
    )
    combined_ic = calculate_rank_ic(
        work, "_combined_pct", "forward_return", minimum=MINIMUM_CROSS_SECTION
    )
    paired = (
        base_ic.select(["date", pl.col("ic").alias("base_ic")])
        .join(
            combined_ic.select(["date", pl.col("ic").alias("combined_ic")]),
            on="date",
            how="inner",
        )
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
        neutral_work,
        "_candidate_pct",
        "forward_return",
        minimum=MINIMUM_CROSS_SECTION,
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
        "correlation_to_stable7": (
            round(abs(float(corr["mean_abs"])), 6)
            if corr.get("mean_abs") is not None
            else None
        ),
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
        "coverage_ge_0_75": float(coverage.get("factor_non_null_ratio") or 0.0)
        >= MINIMUM_COVERAGE,
        "valid_dates_ge_500": int(coverage.get("valid_dates") or 0) >= MINIMUM_VALID_DATES,
        "minimum_cross_section_ge_30": int(coverage.get("minimum_cross_section") or 0)
        >= MINIMUM_CROSS_SECTION,
        "train_ic_ge_0_005": float(row.get("train_ic") or 0.0) >= MINIMUM_TRAIN_IC,
        "validation_ic_positive": float(row.get("validation_ic") or 0.0) > 0.0,
        "incremental_train_positive": float(train_inc.get("directional_delta") or 0.0) > 0.0,
        "incremental_nw_p_le_0_20": p_value is not None and float(p_value) <= MAX_INCREMENTAL_P,
        "fdr_q_le_0_20": row.get("q_value") is not None
        and float(row["q_value"]) <= MAX_FDR_Q,
        "stable7_corr_le_0_85": row.get("correlation_to_stable7") is None
        or float(row["correlation_to_stable7"]) <= MAX_STABLE7_CORRELATION,
    }
    recent_ic = row.get("recent_ic")
    diagnostics = {
        "recent_ic_positive": isinstance(recent_ic, (int, float))
        and float(recent_ic) > 0.0,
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
    primary = 60 if 20 in passing and 60 in passing else None
    recent_ic = candidate.get("recent_ic")
    if recent_ic is None and primary is not None:
        recent_ic = (horizons[str(primary)].get("raw_ic") or {}).get(
            "recent", {}
        ).get("directional_ic")
    return {
        "horizon_checks": checks,
        "selection_pass": primary is not None,
        "primary_horizon": primary,
        "diagnostics": {
            "recent_ic_positive": isinstance(recent_ic, (int, float))
            and float(recent_ic) > 0.0,
            "recent_is_diagnostic_only": True,
            "twenty_day_confirmation": bool(checks.get("20", {}).get("pass")),
            "selection_requires_60d_and_20d_confirmation": True,
        },
        "conclusion": "finalist" if primary is not None else "rejected",
    }


def _assign_fdr(candidates: dict[str, dict[str, Any]]) -> None:
    trials = [
        (factor_id, horizon, row)
        for factor_id, candidate in candidates.items()
        for horizon, row in candidate["horizons"].items()
        if factor_id in EXPECTED_CANDIDATES
    ]
    qvalues = stats_v2.bh_fdr_qvalues(
        [
            ((row.get("incremental") or {}).get("train") or {}).get("p_value")
            for _, _, row in trials
        ]
    )
    for (_, _, row), qvalue in zip(trials, qvalues, strict=True):
        row["q_value"] = round(float(qvalue), 8) if qvalue is not None else None


def construction_dominance_checks(candidates: dict[str, dict[str, Any]]) -> dict[str, Any]:
    def horizon_values(factor_id: str) -> dict[str, dict[str, Any]]:
        return candidates.get(factor_id, {}).get("horizons") or {}

    def greater(left_value: Any, right_value: Any) -> bool:
        if not all(
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(value)
            for value in (left_value, right_value)
        ):
            return False
        return float(left_value) > float(right_value)

    def beats_primary(left: str, right: str) -> dict[str, bool]:
        left_h = horizon_values(left)
        right_h = horizon_values(right)
        return {
            "train": greater(
                left_h.get("60", {}).get("train_ic"),
                right_h.get("60", {}).get("train_ic"),
            ),
            "validation": greater(
                left_h.get("60", {}).get("validation_ic"),
                right_h.get("60", {}).get("validation_ic"),
            ),
        }

    checks: dict[str, dict[str, Any]] = {}
    if ADDITIVE_ID in candidates:
        additive_checks: dict[str, bool] = {}
        for component_id in (VALUE_ID, GROWTH_ID, QUALITY_ID):
            additive_checks.update(
                {
                    f"vs_{component_id}_{key}": value
                    for key, value in beats_primary(ADDITIVE_ID, component_id).items()
                }
            )
        checks[ADDITIVE_ID] = {"horizon": 60, "checks": additive_checks}
    if INTERACTION_ID in candidates:
        interaction_checks: dict[str, bool] = {}
        for component_id in (VALUE_ID, QUALITY_ID, ADDITIVE_ID):
            interaction_checks.update(
                {
                    f"vs_{component_id}_{key}": value
                    for key, value in beats_primary(INTERACTION_ID, component_id).items()
                }
            )
        checks[INTERACTION_ID] = {"horizon": 60, "checks": interaction_checks}
    for row in checks.values():
        row["pass"] = bool(row["checks"]) and all(row["checks"].values())
    return checks

def _negative_knowledge(
    candidates: dict[str, dict[str, Any]], finalists: list[dict[str, Any]]
) -> list[str]:
    selected = {row["factor_id"] for row in finalists}
    messages: list[str] = []
    for factor_id, row in sorted(candidates.items()):
        if factor_id not in EXPECTED_CANDIDATES or factor_id in selected:
            continue
        gate = row.get("gate") or {}
        failed = [
            name
            for name, passed in (
                gate.get("horizon_checks", {}).get("60", {}).get("selection_checks") or {}
            ).items()
            if not passed
        ]
        if failed:
            messages.append(f"{factor_id} failed 60-day gates: {', '.join(failed)}.")
        failed_20 = [
            name
            for name, passed in (
                gate.get("horizon_checks", {}).get("20", {}).get("selection_checks") or {}
            ).items()
            if not passed
        ]
        if failed_20:
            messages.append(
                f"{factor_id} failed its pre-registered 20-day confirmation: "
                f"{', '.join(failed_20)}."
            )
        dominance = row.get("dominance") or {}
        if dominance and not dominance.get("pass", True):
            messages.append(
                f"{factor_id} failed its pre-registered construction dominance check."
            )
    return messages


def _select_finalists(candidates: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {"factor_id": factor_id, "primary_horizon": row["gate"]["primary_horizon"]}
        for factor_id, row in candidates.items()
        if factor_id in EXPECTED_CANDIDATES and row["gate"]["selection_pass"]
    ]


def _data_gaps(
    candidates: dict[str, dict[str, Any]], event_diagnostics: dict[str, Any] | None = None
) -> list[str]:
    gaps = [
        factor_id
        for factor_id, row in candidates.items()
        if factor_id in EXPECTED_CANDIDATES
        and all(
            not check["selection_checks"]["coverage_ge_0_75"]
            or not check["selection_checks"]["valid_dates_ge_500"]
            for check in row["gate"]["horizon_checks"].values()
        )
    ]
    diagnostics = event_diagnostics or {}
    for field in CONTINUOUS_FIELDS:
        if diagnostics.get(field, {}).get("non_null_ratio", 1.0) < MINIMUM_COVERAGE:
            gaps.append(f"{field} coverage is below the 75% selection threshold")
    if gaps and not any("coverage" in gap.lower() for gap in gaps):
        gaps.append("candidate factor coverage is below the 75% selection threshold")
    return gaps

def build_payload(
    *, base: pl.DataFrame, candidates: dict[str, dict[str, Any]], panel: pl.DataFrame
) -> dict[str, Any]:
    _assign_fdr(candidates)
    dominance = construction_dominance_checks(candidates)
    for factor_id, row in candidates.items():
        row["gate"] = candidate_gate(row)
        if factor_id in dominance:
            row["dominance"] = dominance[factor_id]
            if not dominance[factor_id]["pass"]:
                row["gate"]["selection_pass"] = False
                row["gate"]["conclusion"] = "rejected"
                row["gate"]["dominance_failed"] = True
    finalists = _select_finalists(candidates)
    event_diagnostics = load_event_diagnostics(panel)
    data_gaps = _data_gaps(candidates, event_diagnostics)
    base_valid = base.with_columns(pl.col("_base_pct").alias("_base_valid"))
    baseline = {
        "members": list(_load_module("research_r547_incremental_factor_screen").STABLE7),
        "coverage": _coverage(base_valid, "_base_valid"),
        "dataset_rows": base.height,
    }
    receipt = build_standard_validation_receipt(
        {"status": "not_applicable", "reason": "Statistical factor screen produces no portfolio path"},
        {"status": "not_applicable", "reason": "Factor formulas are frozen before evaluation"},
        artifacts=[],
    )
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"R565 standard validation failed: {checked['errors']}")
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "design": scientific_design(),
        "baseline": baseline,
        "candidates": candidates,
        "controls": {
            control_id: candidates.get(control_id)
            for control_id in (
                PB_CONTROL_ID,
                OCF_DEBT_CONTROL_ID,
                DEBT_CONTROL_ID,
                REVENUE_GROWTH_CONTROL_ID,
                NET_INCOME_GROWTH_CONTROL_ID,
                GROSS_MARGIN_CONTROL_ID,
                ROE_CONTROL_ID,
                OCF_NI_CONTROL_ID,
            )
        },
        "event_diagnostics": event_diagnostics,
        "finalists": finalists,
        "data_gaps": data_gaps,
        "standard_validation": receipt,
        "conclusion": "watch_only" if finalists else "rejected",
        "known_limits": [
            "This is a statistical incremental screen, not a portfolio backtest or trading recommendation.",
            "Only field coverage was inspected before the protocol freeze; no candidate IC or return was used for design.",
            "The 20/60-day forward returns overlap and use Newey-West lag equal to the horizon.",
            "Financial fields use the project statutory-deadline fallback and T+1 publication gate; this proves timing, not alpha.",
            "Industry groups with fewer than five valid stocks remain null and are never backfilled from the full market.",
            "Recent values are diagnostic only; selection uses training and validation.",
            "Industry and size neutralization is a robustness disclosure and does not add a selection gate.",
            "The candidate definitions remain draft and no active version, orders or leverage are produced.",
        ],
        "negative_knowledge": _negative_knowledge(candidates, finalists),
        "output_policy": scientific_design()["output_policy"],
    }

def render_markdown(payload: dict[str, Any]) -> str:
    lines = [
        "# R565 行业内相对价值 × 成长 × 质量",
        "",
        "> 统计因子筛选，不是组合收益或交易结论；60 日主选，20 日确认，近期仅披露。",
        "> 预注册前只做字段覆盖诊断，没有计算候选 IC；本轮是未污染协议确认。",
        "",
        "## 事件与覆盖诊断",
        "",
        "| 字段 | 非空覆盖 | 非零事件率 | 非零/非空 | 解释 |",
        "| --- | ---: | ---: | ---: | --- |",
    ]
    for field, row in payload["event_diagnostics"].items():
        lines.append(
            f"| `{field}` | {row['non_null_ratio']:.2%} | {row['nonzero_event_ratio']:.2%} "
            f"| {row['nonzero_event_ratio_of_non_null']:.2%} | {row['interpretation']} |"
        )
    lines += [
        "",
        "## 结果",
        "",
        "| 候选 | 周期 | 覆盖 | train IC | validation IC | recent IC | 中性 validation IC | 增量 IC | 增量 p | q | stable7 相关 | 门槛 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    rows = dict(payload["candidates"])
    for factor_id, row in (payload.get("controls") or {}).items():
        if row is not None:
            rows[factor_id] = row
    for factor_id, row in sorted(rows.items()):
        for horizon, trial in sorted(row["horizons"].items()):
            gate = row["gate"]["horizon_checks"][horizon]
            inc = trial["incremental"]["train"]
            cov = trial["coverage"]
            lines.append(
                f"| `{factor_id}` | {horizon}d | {cov['factor_non_null_ratio']:.2%} "
                f"| {trial['raw_ic']['train'].get('directional_ic')} "
                f"| {trial['raw_ic']['validation'].get('directional_ic')} "
                f"| {trial['raw_ic']['recent'].get('directional_ic')} "
                f"| {trial['neutral_ic']['validation'].get('directional_ic')} "
                f"| {inc.get('directional_delta')} | {inc.get('p_value')} "
                f"| {trial.get('q_value')} | {trial.get('correlation_to_stable7')} "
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


def _verify_binding(root: Path) -> None:
    verify_sidecar(PREREG)
    prereg = json.loads(PREREG.read_text(encoding="utf-8"))
    if prereg["runner_sha256"] != sha256(Path(__file__).resolve()):
        raise RuntimeError("R565 runner hash no longer matches preregistration")
    for name, input_path in _input_paths(root).items():
        if sha256(input_path) != prereg["input_hashes"].get(name):
            raise RuntimeError(f"R565 input changed: {name}")
    if _ext_timeseries_hash() != prereg["input_hashes"].get("alt_timeseries"):
        raise RuntimeError("R565 extension panel changed")
    for factor_id in EXPECTED_CANDIDATES:
        path = root / CANDIDATE_ROOT.relative_to(ROOT) / f"{factor_id}.json"
        if sha256(path) != prereg["parameters"]["candidate_definitions"].get(factor_id):
            raise RuntimeError(f"R565 candidate changed: {factor_id}")


def freeze_preregistration(root: Path) -> Path:
    root = Path(root)
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        raise FileExistsError(f"R565 preregistration already exists: {PREREG}")
    design = scientific_design()
    candidate_definitions = {
        factor_id: sha256(root / CANDIDATE_ROOT.relative_to(ROOT) / f"{factor_id}.json")
        for factor_id in EXPECTED_CANDIDATES
    }
    input_hashes = {name: sha256(path) for name, path in _input_paths(root).items()}
    input_hashes["alt_timeseries"] = _ext_timeseries_hash()
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": design["question"],
        "hypothesis": design["hypothesis"],
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "data_source": "project_data_with_r526_pit_membership",
        "input_hashes": input_hashes,
        "parameters": {
            **design,
            "candidate_definitions": candidate_definitions,
            "candidates": list(EXPECTED_CANDIDATES),
        },
        "sample": design["windows"],
        "execution": design["execution"],
        "gates": design["gates"],
        "falsification_checks": [
            "selection_uses_training_and_validation_only",
            "recent_not_used_for_selection",
            "pre_freeze_only_coverage_diagnostics",
            "pit_membership_uses_r526_daily_snapshots",
            "missing_composite_leg_stays_null",
            "industry_group_below_five_stays_null",
            "additive_must_beat_all_three_components_at_60d",
            "interaction_must_beat_value_quality_and_additive_at_60d",
            "controls_cannot_become_finalists",
            "financial_pit_deadline_and_t1_gate_reported",
            "industry_and_size_neutralization_reported",
            "no_portfolio_return_claim",
        ],
        "output_policy": design["output_policy"],
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    _write_immutable(PREREG, raw)
    return PREREG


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
                "controls": payload["controls"],
                "event_diagnostics": payload["event_diagnostics"],
                "finalists": payload["finalists"],
                "data_gaps": payload["data_gaps"],
                "known_limits": payload["known_limits"],
                "standard_validation": payload["standard_validation"],
                "output_policy": payload["output_policy"],
            },
            "source_result_hashes": [
                sha256(R547_RESULT),
                sha256(R543_RESULT),
                sha256(R530_RESULT),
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
        operation="r565_industry_relative_fundamentals_published",
    ).__dict__


def run_study(root: Path) -> dict[str, Any]:
    _verify_binding(root)
    r547 = _load_module("research_r547_incremental_factor_screen")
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
    panel = _add_sources(root, panel)
    candidates: dict[str, dict[str, Any]] = {}
    all_ids = [
        *EXPECTED_CANDIDATES,
        PB_CONTROL_ID,
        OCF_DEBT_CONTROL_ID,
        DEBT_CONTROL_ID,
        REVENUE_GROWTH_CONTROL_ID,
        NET_INCOME_GROWTH_CONTROL_ID,
        GROSS_MARGIN_CONTROL_ID,
        ROE_CONTROL_ID,
        OCF_NI_CONTROL_ID,
    ]
    for factor_id in all_ids:
        candidates[factor_id] = {
            "factor_id": factor_id,
            "label": factor_id,
            "kind": (
                "control" if factor_id not in EXPECTED_CANDIDATES else "candidate"
            ),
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
        raise FileExistsError("R565 result already exists; refusing overwrite")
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
