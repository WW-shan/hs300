#!/usr/bin/env python3
"""R562: industry-relative expectation, cash safety and T-1 regime adaptation."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import sys
from datetime import date, datetime
from itertools import pairwise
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
RESEARCH_ID = "R562"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r562_industry_relative_expectation_regime_preregistration.json"
)
RUNNER = "scripts/research_r562_industry_relative_expectation_regime.py"
DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
CANDIDATE_ROOT = DATA / "factor_research" / "candidates" / "r562"
PREREG = RESEARCH / "r562_industry_relative_expectation_regime_preregistration.json"
RESULT = RESEARCH / "r562_industry_relative_expectation_regime_result.json"
MARKDOWN = RESEARCH / "r562_industry_relative_expectation_regime_result.md"
MEMBERSHIP = RESEARCH / "r526_unified_pit_bundle_window" / "daily_snapshots.parquet"
INDUSTRY = RESEARCH / "r526_unified_pit_bundle_window" / "industry_history.parquet"
REGIME = DATA / "regime_history" / "part.parquet"
ALT_CONFIG = DATA / "ext_data" / "alt_hs300" / "config.json"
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
MINIMUM_INDUSTRY_SIZE = 3
EXPECTATION_WEIGHTS = {"change": 0.65, "level": 0.35}
EXPECTED_CANDIDATES = (
    "cf_r562_industry_relative_expectation",
    "cf_r562_expectation_cash_interaction",
    "cf_r562_regime_adaptive_expectation_cash",
)
INDUSTRY_EXPECTATION_ID = EXPECTED_CANDIDATES[0]
INTERACTION_ID = EXPECTED_CANDIDATES[1]
REGIME_ID = EXPECTED_CANDIDATES[2]
CASH_SAFETY_ID = "cf_r560_cash_quality_safety"
MARKET_CONTROL_ID = "cf_r562_market_relative_expectation_control"
ADDITIVE_ID = "cf_r562_expectation_cash_additive"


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
        raw = json.loads(path.read_text(encoding="utf-8"))
        factor_id = str(raw.get("id") or "")
        if raw.get("kind") not in {"composite", "interaction", "regime"}:
            raise ValueError(f"R562 candidate has invalid kind: {path.name}")
        if raw.get("status") != "draft":
            raise ValueError(f"R562 candidate must remain draft: {path.name}")
        if not isinstance(raw.get("members"), dict) or not raw["members"]:
            raise ValueError(f"R562 candidate has no members: {path.name}")
        verify_sidecar(path)
        if factor_id in definitions:
            raise ValueError(f"duplicate R562 candidate: {factor_id}")
        definitions[factor_id] = raw
    if set(definitions) != set(EXPECTED_CANDIDATES):
        raise RuntimeError(f"R562 candidates differ: {sorted(definitions)}")
    return {factor_id: definitions[factor_id] for factor_id in EXPECTED_CANDIDATES}


def _rank_pct(frame: pl.DataFrame, column: str, output: str) -> pl.DataFrame:
    denominator = pl.col(column).is_not_null().sum().over("date")
    return frame.with_columns(
        pl.when(denominator > 0)
        .then(pl.col(column).rank("average").over("date") / denominator)
        .otherwise(None)
        .alias(output)
    )


def _industry_rank_pct(frame: pl.DataFrame, column: str, output: str) -> pl.DataFrame:
    work = frame.with_columns(
        pl.col(column).is_not_null().sum().over(["date", "industry_l1"]).alias("_r562_n"),
    )
    eligible = pl.col("_r562_n") >= MINIMUM_INDUSTRY_SIZE
    industry_denom = pl.col("_r562_n")
    industry_rank = pl.when(eligible & pl.col(column).is_not_null()).then(
        pl.col(column).rank("average").over(["date", "industry_l1"]) / industry_denom
    ).otherwise(None)
    return _rank_pct(work.with_columns(industry_rank.alias("_r562_ind_rank")), column, "_r562_mkt_rank").with_columns(
        pl.when(pl.col("_r562_ind_rank").is_not_null())
        .then(pl.col("_r562_ind_rank"))
        .when(pl.col(column).is_not_null())
        .then(pl.col("_r562_mkt_rank"))
        .otherwise(None)
        .alias(output),
        (eligible & pl.col(column).is_not_null()).alias("_r562_industry_rank_used"),
    )


def add_market_relative_expectation(frame: pl.DataFrame) -> pl.DataFrame:
    required = {"date", "ext_alt_hs300_analyst_rating_change_20d", "ext_alt_hs300_analyst_rating_score_20d"}
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"market expectation missing columns: {sorted(missing)}")
    work = _rank_pct(frame, "ext_alt_hs300_analyst_rating_change_20d", "_r562_change_mkt")
    work = _rank_pct(work, "ext_alt_hs300_analyst_rating_score_20d", "_r562_level_mkt")
    return work.with_columns(
        pl.when(
            pl.col("_r562_change_mkt").is_not_null()
            & pl.col("_r562_level_mkt").is_not_null()
        )
        .then(
            EXPECTATION_WEIGHTS["change"] * pl.col("_r562_change_mkt")
            + EXPECTATION_WEIGHTS["level"] * pl.col("_r562_level_mkt")
        )
        .otherwise(None)
        .alias(MARKET_CONTROL_ID)
    )


def expectation_rank_diagnostics(frame: pl.DataFrame) -> dict[str, Any]:
    if "_r562_industry_rank_used" not in frame.columns:
        raise ValueError("expectation rank diagnostics require _r562_industry_rank_used")
    valid = frame.filter(pl.col(INDUSTRY_EXPECTATION_ID).is_not_null())
    if valid.is_empty():
        return {
            "valid_rows": 0,
            "industry_rank_ratio": 0.0,
            "market_fallback_ratio": 0.0,
            "valid_industry_groups": 0,
        }
    used = int(valid["_r562_industry_rank_used"].sum())
    industry_groups = (
        valid.filter(pl.col("_r562_industry_rank_used"))
        .select("date", "industry_l1")
        .unique()
        .height
    )
    return {
        "valid_rows": valid.height,
        "industry_rank_ratio": round(used / valid.height, 6),
        "market_fallback_ratio": round((valid.height - used) / valid.height, 6),
        "valid_industry_groups": industry_groups,
    }


def add_industry_relative_expectation(
    frame: pl.DataFrame, *, minimum_industry_size: int = MINIMUM_INDUSTRY_SIZE
) -> pl.DataFrame:
    if minimum_industry_size < 2:
        raise ValueError("minimum_industry_size must be at least 2")
    required = {
        "date",
        "industry_l1",
        "ext_alt_hs300_analyst_rating_change_20d",
        "ext_alt_hs300_analyst_rating_score_20d",
    }
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"industry expectation missing columns: {sorted(missing)}")
    work = frame.with_columns(
        pl.col("ext_alt_hs300_analyst_rating_change_20d")
        .is_not_null()
        .sum()
        .over(["date", "industry_l1"])
        .alias("_r562_change_n"),
        pl.col("ext_alt_hs300_analyst_rating_score_20d")
        .is_not_null()
        .sum()
        .over(["date", "industry_l1"])
        .alias("_r562_level_n"),
    )
    eligible = (
        (pl.col("_r562_change_n") >= minimum_industry_size)
        & (pl.col("_r562_level_n") >= minimum_industry_size)
    )
    change_ind = (
        pl.when(eligible & pl.col("ext_alt_hs300_analyst_rating_change_20d").is_not_null())
        .then(
            pl.col("ext_alt_hs300_analyst_rating_change_20d").rank("average").over(["date", "industry_l1"])
            / pl.col("_r562_change_n")
        )
        .otherwise(None)
    )
    level_ind = (
        pl.when(eligible & pl.col("ext_alt_hs300_analyst_rating_score_20d").is_not_null())
        .then(
            pl.col("ext_alt_hs300_analyst_rating_score_20d").rank("average").over(["date", "industry_l1"])
            / pl.col("_r562_level_n")
        )
        .otherwise(None)
    )
    work = _rank_pct(work, "ext_alt_hs300_analyst_rating_change_20d", "_r562_change_mkt")
    work = _rank_pct(work, "ext_alt_hs300_analyst_rating_score_20d", "_r562_level_mkt")
    work = work.with_columns(
        change_ind.alias("_r562_change_ind"),
        level_ind.alias("_r562_level_ind"),
    )
    change = (
        pl.when(pl.col("_r562_change_ind").is_not_null())
        .then(pl.col("_r562_change_ind"))
        .otherwise(pl.col("_r562_change_mkt"))
    )
    level = (
        pl.when(pl.col("_r562_level_ind").is_not_null())
        .then(pl.col("_r562_level_ind"))
        .otherwise(pl.col("_r562_level_mkt"))
    )
    score = (
        pl.when(
            pl.col("ext_alt_hs300_analyst_rating_change_20d").is_not_null()
            & pl.col("ext_alt_hs300_analyst_rating_score_20d").is_not_null()
            & change.is_not_null()
            & level.is_not_null()
        )
        .then(EXPECTATION_WEIGHTS["change"] * change + EXPECTATION_WEIGHTS["level"] * level)
        .otherwise(None)
    )
    return work.with_columns(
        score.alias(INDUSTRY_EXPECTATION_ID),
        (eligible & change.is_not_null() & level.is_not_null()).alias("_r562_industry_rank_used"),
    )


def add_expectation_cash_interaction(frame: pl.DataFrame) -> pl.DataFrame:
    required = {"date", INDUSTRY_EXPECTATION_ID, CASH_SAFETY_ID}
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"R562 interaction missing columns: {sorted(missing)}")
    work = _rank_pct(frame, INDUSTRY_EXPECTATION_ID, "_r562_expectation_pct")
    work = _rank_pct(work, CASH_SAFETY_ID, "_r562_cash_pct")
    return work.with_columns(
        pl.when(
            pl.col("_r562_expectation_pct").is_not_null()
            & pl.col("_r562_cash_pct").is_not_null()
        ).then(pl.col("_r562_expectation_pct") * pl.col("_r562_cash_pct"))
        .otherwise(None)
        .alias(INTERACTION_ID)
    )


def regime_weights(state: str) -> dict[str, float] | None:
    if state in {"strong", "lean_strong"}:
        return {"expectation": 0.75, "cash_safety": 0.25}
    if state == "range":
        return {"expectation": 0.60, "cash_safety": 0.40}
    if state in {"weak", "lean_weak"}:
        return {"expectation": 0.35, "cash_safety": 0.65}
    return None


def add_expectation_cash_additive(frame: pl.DataFrame) -> pl.DataFrame:
    required = {"date", INDUSTRY_EXPECTATION_ID, CASH_SAFETY_ID}
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"R562 additive input missing columns: {sorted(missing)}")
    work = _rank_pct(frame, INDUSTRY_EXPECTATION_ID, "_r562_expectation_pct")
    work = _rank_pct(work, CASH_SAFETY_ID, "_r562_cash_pct")
    return work.with_columns(
        pl.when(
            pl.col("_r562_expectation_pct").is_not_null()
            & pl.col("_r562_cash_pct").is_not_null()
        )
        .then(
            0.5 * pl.col("_r562_expectation_pct")
            + 0.5 * pl.col("_r562_cash_pct")
        )
        .otherwise(None)
        .alias(ADDITIVE_ID)
    )


def add_regime_adaptive_expectation_cash(
    frame: pl.DataFrame, regime: pl.DataFrame
) -> pl.DataFrame:
    required = {"date", INDUSTRY_EXPECTATION_ID, CASH_SAFETY_ID}
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"R562 regime input missing columns: {sorted(missing)}")
    if not {"date", "state"} <= set(regime.columns):
        raise ValueError("R562 regime history missing date/state")
    dates = frame["date"].unique().sort().to_list()
    states = dict(zip(regime["date"].to_list(), regime["state"].to_list(), strict=False))
    previous_state = {
        current: states.get(previous)
        for previous, current in pairwise(dates)
    }
    work = frame.with_columns(
        pl.col("date").replace_strict(previous_state, default=None).alias("_r562_prev_state")
    )
    strong = pl.col("_r562_prev_state").is_in(["strong", "lean_strong"])
    range_ = pl.col("_r562_prev_state") == "range"
    weak = pl.col("_r562_prev_state").is_in(["weak", "lean_weak"])
    score = (
        pl.when(strong).then(0.75 * pl.col(INDUSTRY_EXPECTATION_ID) + 0.25 * pl.col(CASH_SAFETY_ID))
        .when(range_).then(0.60 * pl.col(INDUSTRY_EXPECTATION_ID) + 0.40 * pl.col(CASH_SAFETY_ID))
        .when(weak).then(0.35 * pl.col(INDUSTRY_EXPECTATION_ID) + 0.65 * pl.col(CASH_SAFETY_ID))
        .otherwise(None)
    )
    return work.with_columns(
        pl.when(pl.col(INDUSTRY_EXPECTATION_ID).is_not_null() & pl.col(CASH_SAFETY_ID).is_not_null())
        .then(score)
        .otherwise(None)
        .alias(REGIME_ID)
    )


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
    path.with_name(path.name + ".sha256").write_text(
        f"{hashlib.sha256(raw).hexdigest()}  {path.name}\n", encoding="ascii"
    )


def _ext_timeseries_hash() -> str:
    root = DATA / "ext_data" / "alt_hs300" / "timeseries"
    digest = hashlib.sha256()
    for path in sorted(root.glob("date=*/part.parquet")):
        digest.update(path.relative_to(DATA).as_posix().encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def _input_paths(root: Path) -> dict[str, Path]:
    root = Path(root)
    return {
        "membership": root / MEMBERSHIP.relative_to(ROOT),
        "industry": root / INDUSTRY.relative_to(ROOT),
        "regime": root / REGIME.relative_to(ROOT),
        "metrics": root / "data/financials/metrics/part.parquet",
        "income": root / "data/financials/income/part.parquet",
        "balance_sheet": root / "data/financials/balance_sheet/part.parquet",
        "cash_flow": root / "data/financials/cash_flow/part.parquet",
        "alt_config": root / ALT_CONFIG.relative_to(ROOT),
        "r547_result": root / R547_RESULT.relative_to(ROOT),
        "r543_result": root / R543_RESULT.relative_to(ROOT),
        "r530_result": root / R530_RESULT.relative_to(ROOT),
    }


def scientific_design() -> dict[str, Any]:
    return {
        "question": "Does industry-relative analyst expectation add stable7 information, and does T-1 regime weighting dominate static expectation/cash combinations?",
        "hypothesis": "Industry-relative expectation reduces sector-level noise; cash safety is more useful in weak markets while expectation is more useful in strong markets.",
        "pre_freeze_exploratory_ic_observed": True,
        "blindness_status": "not_fully_blind_pre_freeze_ic_observed",
        "protocol_status": "confirmatory_with_disclosed_pre_freeze_exposure",
        "pre_freeze_exposure_disclosure": (
            "Exploratory 20/60-day ICs were observed before this protocol freeze. "
            "The frozen run is confirmatory under a disclosed contaminated protocol, "
            "not a virgin holdout."
        ),
        "candidates": list(EXPECTED_CANDIDATES),
        "controls": [MARKET_CONTROL_ID, ADDITIVE_ID],
        "horizons": list(HORIZONS),
        "baseline": "stable7 rank-percentile composite from R547",
        "expectation_weights": EXPECTATION_WEIGHTS,
        "minimum_industry_size": MINIMUM_INDUSTRY_SIZE,
        "regime_weights": {
            "strong": {"expectation": 0.75, "cash_safety": 0.25},
            "range": {"expectation": 0.60, "cash_safety": 0.40},
            "weak": {"expectation": 0.35, "cash_safety": 0.65},
        },
        "regime_timing": "previous_trading_day_state",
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
            "incremental_nw_p_max": MAX_INCREMENTAL_P,
            "fdr_q_max": MAX_FDR_Q,
            "stable7_correlation_max": MAX_STABLE7_CORRELATION,
            "recent_policy": "report_only_not_used_for_selection",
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


def load_cash_safety_frame(root: Path) -> pl.DataFrame:
    r560 = _load_module("research_r560b_expectation_quality_interaction")
    definitions = r560.load_candidate_definitions(root)
    definition = definitions["cf_r560_cash_quality_safety"]
    membership = r560._load_module("research_r547_incremental_factor_screen")._load_membership(root)
    r547 = r560._load_module("research_r547_incremental_factor_screen")
    panel = r547._load_price_panel(root, membership)
    panel = r547._add_candidate_sources(panel, {definition["id"]: definition})
    return panel.select("symbol", "date", CASH_SAFETY_ID)


def _add_sources(root: Path, panel: pl.DataFrame) -> pl.DataFrame:
    r547 = _load_module("research_r547_incremental_factor_screen")
    r530 = _load_module("research_r530_unified_factor_library_mc")
    membership = r547._load_membership(root)
    context = r530._load_context(root, membership)
    context.prices = panel
    context.extended["prices"] = panel
    definitions = load_candidate_definitions(root)
    ext = r547._add_candidate_sources(
        panel,
        {INDUSTRY_EXPECTATION_ID: definitions[INDUSTRY_EXPECTATION_ID]},
    )
    cash = load_cash_safety_frame(root)
    ext = ext.join(cash, on=["symbol", "date"], how="left")
    ext = add_market_relative_expectation(ext)
    ext = add_industry_relative_expectation(ext)
    ext = add_expectation_cash_interaction(ext)
    ext = add_expectation_cash_additive(ext)
    regime = pl.read_parquet(root / REGIME.relative_to(ROOT)).select(
        pl.col("date").cast(pl.Date), pl.col("state")
    )
    ext = add_regime_adaptive_expectation_cash(ext, regime)
    return ext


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
        work, {"stable7": "_base_pct", "candidate": "_candidate_pct"}, minimum_symbols=MINIMUM_CROSS_SECTION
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
        panel, [factor_id], {"industry": "industry_l1", "styles": ["log_float_mv"]}, universe_col=None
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
        "correlation_to_stable7": round(abs(float(corr["mean_abs"])), 6) if corr.get("mean_abs") is not None else None,
        "train_ic": raw["train"].get("directional_ic"),
        "validation_ic": raw["validation"].get("directional_ic"),
        "recent_ic": raw["recent"].get("directional_ic"),
        "q_value": None,
    }


def candidate_gate(candidate: dict[str, Any]) -> dict[str, Any]:
    horizons = candidate.get("horizons") or {}
    checks = {str(h): _horizon_gate(row, h) for h, row in sorted(horizons.items())}
    passing = [int(h) for h, check in checks.items() if check["pass"]]
    primary = 60 if 20 in passing and 60 in passing else None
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
        [((row.get("incremental") or {}).get("train") or {}).get("p_value") for _, _, row in trials]
    )
    for (_, _, row), qvalue in zip(trials, qvalues, strict=True):
        row["q_value"] = round(float(qvalue), 8) if qvalue is not None else None


def _horizon_gate(row: dict[str, Any], horizon: int) -> dict[str, Any]:
    coverage = row.get("coverage") or {}
    train_inc = (row.get("incremental") or {}).get("train") or {}
    p_value = train_inc.get("p_value")
    selection_checks = {
        "coverage_ge_0_75": float(coverage.get("factor_non_null_ratio") or 0.0) >= MINIMUM_COVERAGE,
        "valid_dates_ge_500": int(coverage.get("valid_dates") or 0) >= MINIMUM_VALID_DATES,
        "minimum_cross_section_ge_30": int(coverage.get("minimum_cross_section") or 0)
        >= MINIMUM_CROSS_SECTION,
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


def construction_dominance_checks(candidates: dict[str, dict[str, Any]]) -> dict[str, Any]:
    def horizon_values(factor_id: str) -> dict[str, dict[str, Any]]:
        return candidates.get(factor_id, {}).get("horizons") or {}

    def beats(left: str, right: str) -> dict[str, bool]:
        left_h = horizon_values(left)
        right_h = horizon_values(right)

        def greater(left_value: Any, right_value: Any) -> bool:
            if not all(
                isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
                for value in (left_value, right_value)
            ):
                return False
            return float(left_value) > float(right_value)

        result: dict[str, bool] = {}
        for h in ("20", "60"):
            result[f"{h}d_train"] = greater(
                left_h.get(h, {}).get("train_ic"),
                right_h.get(h, {}).get("train_ic"),
            )
            result[f"{h}d_validation"] = greater(
                left_h.get(h, {}).get("validation_ic"),
                right_h.get(h, {}).get("validation_ic"),
            )
        return result

    checks = {
        "cf_r562_industry_relative_expectation": {
            "checks": beats(
                "cf_r562_industry_relative_expectation",
                "cf_r562_market_relative_expectation_control",
            )
        },
        "cf_r562_expectation_cash_interaction": {
            "checks": beats("cf_r562_expectation_cash_interaction", "cf_r562_industry_relative_expectation")
        },
        "cf_r562_regime_adaptive_expectation_cash": {
            "checks": {
                **{
                    f"vs_additive_{key}": value
                    for key, value in beats(
                        "cf_r562_regime_adaptive_expectation_cash",
                        "cf_r562_expectation_cash_additive",
                    ).items()
                },
                **{
                    f"vs_interaction_{key}": value
                    for key, value in beats(
                        "cf_r562_regime_adaptive_expectation_cash",
                        "cf_r562_expectation_cash_interaction",
                    ).items()
                },
            }
        },
    }
    for row in checks.values():
        row["pass"] = all(row["checks"].values())
    return checks


def _negative_knowledge(candidates: dict[str, dict[str, Any]], finalists: list[dict[str, Any]]) -> list[str]:
    selected = {row["factor_id"] for row in finalists}
    messages: list[str] = []
    for factor_id, row in sorted(candidates.items()):
        if factor_id not in EXPECTED_CANDIDATES or factor_id in selected:
            continue
        gate = row.get("gate") or {}
        failed = [
            name
            for name, passed in (gate.get("horizon_checks", {}).get("60", {}).get("selection_checks") or {}).items()
            if not passed
        ]
        if failed:
            messages.append(f"{factor_id} failed 60-day gates: {', '.join(failed)}.")
        failed_20 = [
            name
            for name, passed in (gate.get("horizon_checks", {}).get("20", {}).get("selection_checks") or {}).items()
            if not passed
        ]
        if failed_20:
            messages.append(
                f"{factor_id} failed its pre-registered 20-day confirmation: {', '.join(failed_20)}."
            )
        dominance = row.get("dominance") or {}
        if dominance and not dominance.get("pass", True):
            messages.append(f"{factor_id} failed its pre-registered construction dominance check.")
    return messages


def _select_finalists(candidates: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {"factor_id": factor_id, "primary_horizon": row["gate"]["primary_horizon"]}
        for factor_id, row in candidates.items()
        if factor_id in EXPECTED_CANDIDATES and row["gate"]["selection_pass"]
    ]


def _data_gaps(candidates: dict[str, dict[str, Any]]) -> list[str]:
    return [
        factor_id
        for factor_id, row in candidates.items()
        if factor_id in EXPECTED_CANDIDATES
        and all(
            not check["selection_checks"]["coverage_ge_0_75"]
            or not check["selection_checks"]["valid_dates_ge_500"]
            for check in row["gate"]["horizon_checks"].values()
        )
    ]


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
    data_gaps = _data_gaps(candidates)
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
        raise RuntimeError(f"R562 standard validation failed: {checked['errors']}")
    expectation_diagnostics = expectation_rank_diagnostics(panel)
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "design": scientific_design(),
        "baseline": baseline,
        "candidates": candidates,
        "controls": {
            MARKET_CONTROL_ID: candidates.get(MARKET_CONTROL_ID),
            ADDITIVE_ID: candidates.get(ADDITIVE_ID),
        },
        "expectation_diagnostics": expectation_diagnostics,
        "finalists": finalists,
        "data_gaps": data_gaps,
        "standard_validation": receipt,
        "conclusion": "watch_only" if finalists else "rejected",
        "known_limits": [
            "This is a statistical incremental screen, not a portfolio backtest or trading recommendation.",
            "Pre-freeze exploratory IC was observed before this protocol freeze; results are confirmatory under a disclosed contaminated protocol, not a virgin holdout.",
            "The 20/60-day forward returns overlap and use Newey-West lag equal to the horizon.",
            "Financial fields use project PIT announcement gating; expectation fields use the project extension cache.",
            "The T-1 regime state is joined from the previous project trading day and never same-day backfilled.",
            "Recent values are diagnostic only; selection uses training and validation.",
            "Industry and size neutralization is a robustness disclosure and does not add a selection gate.",
            "The candidate definitions remain draft and no active version, orders or leverage are produced.",
        ],
        "negative_knowledge": _negative_knowledge(candidates, finalists),
        "output_policy": scientific_design()["output_policy"],
    }


def render_markdown(payload: dict[str, Any]) -> str:
    lines = [
        "# R562 行业内相对预期 × 现金安全 × T-1 市场状态",
        "",
        "> 统计因子筛选，不是组合收益或交易结论；60 日主选，20 日确认，近期仅披露。",
        "> 预注册前已观察探索性 IC：本轮是在披露污染的前提下做协议确认，不是原始盲测。",
        "",
        "## 数据",
        "",
        f"- stable7 成员数：{len(payload['baseline']['members'])}",
        f"- 基线有效行：{payload['baseline']['coverage']['valid_factor_rows']:,}",
        f"- 行业排名使用比例：{payload['expectation_diagnostics']['industry_rank_ratio']:.2%}",
        f"- 全市场回退比例：{payload['expectation_diagnostics']['market_fallback_ratio']:.2%}",
        f"- 有效行业组：{payload['expectation_diagnostics']['valid_industry_groups']}",
        "",
        "## 结果",
        "",
        "| 候选 | 周期 | 覆盖 | train IC | validation IC | recent IC | 中性 validation IC | 增量 IC | 增量 p | q | stable7 相关 | 门槛 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for factor_id, row in candidates_for_markdown(payload):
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


def candidates_for_markdown(payload: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    rows = dict(payload["candidates"])
    for factor_id, row in (payload.get("controls") or {}).items():
        if row is not None:
            rows[factor_id] = row
    return sorted(rows.items())


def _verify_binding(root: Path) -> None:
    verify_sidecar(PREREG)
    prereg = json.loads(PREREG.read_text(encoding="utf-8"))
    if prereg["runner_sha256"] != sha256(Path(__file__).resolve()):
        raise RuntimeError("R562 runner hash no longer matches preregistration")
    for name, input_path in _input_paths(root).items():
        if sha256(input_path) != prereg["input_hashes"].get(name):
            raise RuntimeError(f"R562 input changed: {name}")
    for factor_id in EXPECTED_CANDIDATES:
        path = root / CANDIDATE_ROOT.relative_to(ROOT) / f"{factor_id}.json"
        if sha256(path) != prereg["parameters"]["candidate_definitions"].get(factor_id):
            raise RuntimeError(f"R562 candidate changed: {factor_id}")


def freeze_preregistration(root: Path) -> Path:
    root = Path(root)
    path = root / RESEARCH_PREREGISTRATION
    if path.exists() or path.with_name(path.name + ".sha256").exists():
        raise FileExistsError(f"R562 preregistration already exists: {path}")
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
            "pre_freeze_exploratory_ic_disclosed",
            "industry_uses_r526_pit_history",
            "industry_fallback_requires_three_valid_symbols",
            "interaction_missing_leg_stays_null",
            "regime_uses_previous_trading_day_only",
            "industry_relative_must_beat_market_control",
            "interaction_must_beat_expectation_leg",
            "regime_must_beat_additive_and_interaction",
            "financial_factors_use_announcement_t_plus_one_gate",
            "industry_and_size_neutralization_reported",
            "no_portfolio_return_claim",
        ],
        "output_policy": design["output_policy"],
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    _write_immutable(path, raw)
    return path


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
                "expectation_diagnostics": payload["expectation_diagnostics"],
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
        operation="r562_industry_relative_expectation_regime_published",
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
    panel = _add_sources(root, panel)
    candidates: dict[str, dict[str, Any]] = {}
    all_ids = [*EXPECTED_CANDIDATES, MARKET_CONTROL_ID, ADDITIVE_ID]
    for factor_id in all_ids:
        definition = definitions.get(
            factor_id,
            {
                "label": "R562 market expectation control"
                if factor_id == MARKET_CONTROL_ID
                else "R562 expectation cash additive",
                "kind": "control",
                "members": {},
            },
        )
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
        raise FileExistsError("R562 result already exists; refusing overwrite")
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
