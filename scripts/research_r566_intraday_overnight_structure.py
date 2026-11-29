#!/usr/bin/env python3
"""R566: intraday/overnight return structure and volume-price confirmation screen."""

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
RESEARCH_ID = "R566"
RUNNER = "scripts/research_r566_intraday_overnight_structure.py"
DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
CANDIDATE_ROOT = DATA / "factor_research" / "candidates" / "r566"
PREREG = RESEARCH / "r566_intraday_overnight_structure_preregistration.json"
RESULT = RESEARCH / "r566_intraday_overnight_structure_result.json"
MARKDOWN = RESEARCH / "r566_intraday_overnight_structure_result.md"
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
CONFIRMATION_WEIGHTS = {"obv_trend": 0.60, "volume_price_corr": 0.40}
ADDITIVE_WEIGHTS = {
    "overnight_persistence": 0.35,
    "intraday_reversal": 0.30,
    "volume_price_confirmation": 0.35,
}
EXPECTED_CANDIDATES = (
    "cf_r566_overnight_persistence",
    "cf_r566_intraday_reversal",
    "cf_r566_volume_price_confirmation",
    "cf_r566_return_structure_additive",
    "cf_r566_overnight_confirmation_interaction",
)
OVERNIGHT_ID = EXPECTED_CANDIDATES[0]
INTRADAY_ID = EXPECTED_CANDIDATES[1]
CONFIRMATION_ID = EXPECTED_CANDIDATES[2]
ADDITIVE_ID = EXPECTED_CANDIDATES[3]
INTERACTION_ID = EXPECTED_CANDIDATES[4]
OVERNIGHT_CONTROL_ID = "cf_r566_overnight_control"
INTRADAY_CONTROL_ID = "cf_r566_intraday_control"
OBV_CONTROL_ID = "cf_r566_obv_control"
VOLUME_PRICE_CONTROL_ID = "cf_r566_volume_price_corr_control"
UP_DAY_CONTROL_ID = "cf_r566_up_day_control"
MAX_RETURN_CONTROL_ID = "cf_r566_max_return_control"
RETURN_SKEW_CONTROL_ID = "cf_r566_return_skew_control"
CONTROL_IDS = (
    OVERNIGHT_CONTROL_ID,
    INTRADAY_CONTROL_ID,
    OBV_CONTROL_ID,
    VOLUME_PRICE_CONTROL_ID,
    UP_DAY_CONTROL_ID,
    MAX_RETURN_CONTROL_ID,
    RETURN_SKEW_CONTROL_ID,
)
FAMILY_SPECS = (
    ("overnight_return", "high"),
    ("intraday_return", "low"),
    ("obv_trend", "high"),
    ("volume_price_corr", "high"),
    ("up_day_ratio", "high"),
    ("max_return", "low"),
    ("return_skew", "high"),
)
CONTROL_FAMILY = {
    OVERNIGHT_CONTROL_ID: ("overnight_return", "high"),
    INTRADAY_CONTROL_ID: ("intraday_return", "low"),
    OBV_CONTROL_ID: ("obv_trend", "high"),
    VOLUME_PRICE_CONTROL_ID: ("volume_price_corr", "high"),
    UP_DAY_CONTROL_ID: ("up_day_ratio", "high"),
    MAX_RETURN_CONTROL_ID: ("max_return", "low"),
    RETURN_SKEW_CONTROL_ID: ("return_skew", "high"),
}
CONTINUOUS_FIELDS = tuple(family_id for family_id, _ in FAMILY_SPECS)
EVENT_FIELDS: tuple[str, ...] = ()
PARAMETER_REGISTRY = DATA / "factor_research" / "parameters" / "families.json"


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
            raise ValueError(f"R566 candidate has invalid kind: {path.name}")
        if raw.get("status") != "draft":
            raise ValueError(f"R566 candidate must remain draft: {path.name}")
        if not isinstance(raw.get("members"), dict) or not raw["members"]:
            raise ValueError(f"R566 candidate has no members: {path.name}")
        verify_sidecar(path)
        if factor_id in definitions:
            raise ValueError(f"duplicate R566 candidate: {factor_id}")
        definitions[factor_id] = raw
    if set(definitions) != set(EXPECTED_CANDIDATES):
        raise RuntimeError(f"R566 candidates differ: {sorted(definitions)}")
    return {factor_id: definitions[factor_id] for factor_id in EXPECTED_CANDIDATES}


def _rank_pct(frame: pl.DataFrame, column: str, output: str) -> pl.DataFrame:
    valid_count = pl.col(column).count().over("date")
    return frame.with_columns(
        pl.when(valid_count > 0)
        .then(pl.col(column).rank("average").over("date") / valid_count)
        .otherwise(None)
        .alias(output)
    )


def _rank_weighted_composite(
    frame: pl.DataFrame,
    weights: dict[str, float],
    output: str,
    *,
    prefix: str,
) -> pl.DataFrame:
    required = {"date", *weights}
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"R566 {output} missing columns: {sorted(missing)}")
    work = frame
    score_columns: list[str] = []
    for index, (field, raw_weight) in enumerate(weights.items()):
        rank_column = f"_{prefix}_rank_{index}"
        work = _rank_pct(work, field, rank_column)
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


def add_volume_price_confirmation(frame: pl.DataFrame) -> pl.DataFrame:
    required = {"date", "obv_trend_20d", "vol_price_corr_20d"}
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"R566 confirmation missing columns: {sorted(missing)}")
    return _rank_weighted_composite(
        frame,
        {
            "obv_trend_20d": CONFIRMATION_WEIGHTS["obv_trend"],
            "vol_price_corr_20d": CONFIRMATION_WEIGHTS["volume_price_corr"],
        },
        CONFIRMATION_ID,
        prefix="r566_confirmation",
    )


def add_return_structure_additive(frame: pl.DataFrame) -> pl.DataFrame:
    required = {
        "date",
        OVERNIGHT_ID,
        INTRADAY_ID,
        CONFIRMATION_ID,
    }
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"R566 additive missing columns: {sorted(missing)}")
    return _rank_weighted_composite(
        frame,
        {
            OVERNIGHT_ID: ADDITIVE_WEIGHTS["overnight_persistence"],
            INTRADAY_ID: ADDITIVE_WEIGHTS["intraday_reversal"],
            CONFIRMATION_ID: ADDITIVE_WEIGHTS["volume_price_confirmation"],
        },
        ADDITIVE_ID,
        prefix="r566_additive",
    )


def add_overnight_confirmation_interaction(frame: pl.DataFrame) -> pl.DataFrame:
    required = {"date", OVERNIGHT_ID, CONFIRMATION_ID}
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"R566 interaction missing columns: {sorted(missing)}")
    work = _rank_pct(frame, OVERNIGHT_ID, "_r566_overnight_pct")
    work = _rank_pct(work, CONFIRMATION_ID, "_r566_confirmation_pct")
    return work.with_columns(
        pl.when(
            pl.col("_r566_overnight_pct").is_not_null()
            & pl.col("_r566_confirmation_pct").is_not_null()
        )
        .then(pl.col("_r566_overnight_pct") * pl.col("_r566_confirmation_pct"))
        .otherwise(None)
        .alias(INTERACTION_ID)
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
        stream.flush()
    path.with_name(path.name + ".sha256").write_text(
        f"{hashlib.sha256(raw).hexdigest()}  {path.name}\n", encoding="ascii"
    )


def _tree_hash(root: Path) -> str:
    digest = hashlib.sha256()
    paths = sorted(root.glob("date=*/part.parquet"))
    if not paths:
        raise FileNotFoundError(root)
    for path in paths:
        digest.update(path.relative_to(root).as_posix().encode("utf-8"))
        digest.update(b"\0")
        with path.open("rb") as stream:
            while chunk := stream.read(1024 * 1024):
                digest.update(chunk)
        digest.update(b"\0")
    return digest.hexdigest()


def _ext_timeseries_hash() -> str:
    return _tree_hash(DATA / "ext_data" / "alt_hs300" / "timeseries")


def _input_paths(root: Path) -> dict[str, Path]:
    root = Path(root)
    return {
        "membership": root / MEMBERSHIP.relative_to(ROOT),
        "industry": root / INDUSTRY.relative_to(ROOT),
        "r547_result": root / R547_RESULT.relative_to(ROOT),
        "r543_result": root / R543_RESULT.relative_to(ROOT),
        "r530_result": root / R530_RESULT.relative_to(ROOT),
        "parameter_registry": root / PARAMETER_REGISTRY.relative_to(ROOT),
    }


def scientific_design() -> dict[str, Any]:
    return {
        "question": (
            "Do overnight persistence, intraday reversal and volume-price confirmation add "
            "stable7 information, and do additive or interaction constructions dominate legs?"
        ),
        "hypothesis": (
            "Overnight and intraday returns capture different investor clienteles; requiring "
            "volume-price confirmation may separate persistent accumulation from fragile moves."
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
        "controls": list(CONTROL_IDS),
        "horizons": list(HORIZONS),
        "baseline": "stable7 rank-percentile composite from R547",
        "confirmation_weights": CONFIRMATION_WEIGHTS,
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
            "recent_policy": "report_only_not_used_for_selection",
            "dominance_horizon": 60,
            "additive_must_beat_all_components": True,
            "interaction_must_beat_overnight_confirmation_and_additive": True,
        },
        "execution": {
            "matching": "signal_close_to_horizon_close_return",
            "cost_multiplier": 2,
            "cost_stress_multiplier": 3,
            "cost_warning_multiplier": 5,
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
    if frame.is_empty() or "close" not in frame.columns:
        return frame
    return frame.with_columns(
        [
            (
                pl.col("close").shift(-h).over("symbol") / pl.col("close") - 1.0
            ).alias(f"forward_return_{h}d")
            for h in horizons
        ]
    )


def _materialize_family_sources(r530: Any, context: Any, panel: pl.DataFrame) -> pl.DataFrame:
    output = panel
    registry: dict[str, dict[str, Any]] = {}
    if hasattr(r530, "_registry"):
        registry, _ = r530._registry()
    for family_id, direction in FAMILY_SPECS:
        family = registry.get(
            family_id,
            {
                "family_id": family_id,
                "evaluator": (
                    "up_day_count" if family_id == "up_day_ratio" else family_id
                ),
                "direction": direction,
            },
        )
        for horizon in HORIZONS:
            candidate = r530.Candidate(
                source_tier="P2",
                source_result="",
                source_result_sha256="",
                family_id=family_id,
                family=family,
                parameter=horizon,
                source_recommended_parameter=horizon,
                source_recommended_trial={},
            )
            factor = r530._factor_frame(candidate, horizon, context)
            column = f"_r566_{family_id}_{horizon}d"
            if output.is_empty() or "symbol" not in output.columns or "date" not in output.columns:
                continue
            output = output.join(
                factor.select(
                    "symbol",
                    "date",
                    pl.col("factor_value").alias(column),
                ),
                on=["symbol", "date"],
                how="left",
            )
    return output


def _rank_score_column(frame: pl.DataFrame, column: str, direction: str, output: str) -> pl.DataFrame:
    work = _rank_pct(frame, column, f"_{output}_rank")
    expression = pl.col(f"_{output}_rank")
    if direction == "low":
        expression = 1.0 - expression
    return work.with_columns(expression.alias(output))


def _add_horizon_sources(frame: pl.DataFrame, horizon: int) -> pl.DataFrame:
    suffix = f"_{horizon}d"
    work = frame
    for control_id, (family_id, direction) in CONTROL_FAMILY.items():
        source = f"_r566_{family_id}{suffix}"
        if source not in work.columns:
            continue
        work = _rank_score_column(work, source, direction, f"{control_id}__{horizon}d")

    overnight_source = f"_r566_overnight_return{suffix}"
    intraday_source = f"_r566_intraday_return{suffix}"
    obv_source = f"_r566_obv_trend{suffix}"
    volume_price_source = f"_r566_volume_price_corr{suffix}"
    confirmation_column = f"{CONFIRMATION_ID}__{horizon}d"
    if {obv_source, volume_price_source} <= set(work.columns):
        confirmation_inputs = work.with_columns(
            pl.col(obv_source).alias(f"obv_trend_{horizon}d"),
            pl.col(volume_price_source).alias(f"vol_price_corr_{horizon}d"),
        )
        confirmation = _rank_weighted_composite(
            confirmation_inputs,
            {
                f"obv_trend_{horizon}d": CONFIRMATION_WEIGHTS["obv_trend"],
                f"vol_price_corr_{horizon}d": CONFIRMATION_WEIGHTS["volume_price_corr"],
            },
            confirmation_column,
            prefix=f"r566_confirmation_{horizon}d",
        )
        work = confirmation
    if overnight_source in work.columns:
        work = _rank_score_column(
            work,
            overnight_source,
            "high",
            f"{OVERNIGHT_ID}__{horizon}d",
        )
    if intraday_source in work.columns:
        work = _rank_score_column(
            work,
            intraday_source,
            "low",
            f"{INTRADAY_ID}__{horizon}d",
        )
    overnight_column = f"{OVERNIGHT_ID}__{horizon}d"
    intraday_column = f"{INTRADAY_ID}__{horizon}d"
    additive_column = f"{ADDITIVE_ID}__{horizon}d"
    interaction_column = f"{INTERACTION_ID}__{horizon}d"
    if {overnight_column, intraday_column, confirmation_column} <= set(work.columns):
        work = _rank_weighted_composite(
            work,
            {
                overnight_column: ADDITIVE_WEIGHTS["overnight_persistence"],
                intraday_column: ADDITIVE_WEIGHTS["intraday_reversal"],
                confirmation_column: ADDITIVE_WEIGHTS["volume_price_confirmation"],
            },
            additive_column,
            prefix=f"r566_additive_{horizon}d",
        )
    if {overnight_column, confirmation_column} <= set(work.columns):
        work = _rank_pct(work, overnight_column, f"_r566_overnight_pct_{horizon}d")
        work = _rank_pct(
            work,
            confirmation_column,
            f"_r566_confirmation_pct_{horizon}d",
        )
        work = work.with_columns(
            pl.when(
                pl.col(f"_r566_overnight_pct_{horizon}d").is_not_null()
                & pl.col(f"_r566_confirmation_pct_{horizon}d").is_not_null()
            )
            .then(
                pl.col(f"_r566_overnight_pct_{horizon}d")
                * pl.col(f"_r566_confirmation_pct_{horizon}d")
            )
            .otherwise(None)
            .alias(interaction_column)
        )
    return work


def _add_sources(root: Path, panel: pl.DataFrame) -> pl.DataFrame:
    load_candidate_definitions(root)
    work = panel
    for horizon in HORIZONS:
        work = _add_horizon_sources(work, horizon)
    return work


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


def _factor_column(factor_id: str, horizon: int) -> str:
    return f"{factor_id}__{horizon}d"


def _candidate_panel(panel: pl.DataFrame, factor_id: str, horizon: int) -> pl.DataFrame:
    column = _factor_column(factor_id, horizon)
    denominator = pl.col(column).is_not_null().sum().over("date")
    return panel.select(
        "symbol",
        "date",
        "industry_l1",
        "log_float_mv",
        pl.col(f"forward_return_{horizon}d").alias("forward_return"),
        pl.col(column).alias("_candidate_score"),
        pl.when(denominator > 0)
        .then(pl.col(column).rank("average").over("date") / denominator)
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
        raise RuntimeError(f"R566 candidate has no overlapping rows: {factor_id}")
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
    factor_column = _factor_column(factor_id, horizon)
    neutral_panel = neutralize_scoring_columns(
        panel,
        [factor_column],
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
        "coverage": _coverage(panel, factor_column),
        "raw_ic": raw,
        "neutral_ic": {
            "train": _period(neutral_ic, START, TRAIN_END, horizon),
            "validation": _period(neutral_ic, VALIDATION_START, VALIDATION_END, horizon),
            "recent": _period(neutral_ic, RECENT_START, END, horizon),
            "full": _period(neutral_ic, START, END, horizon),
        },
        "incremental": incremental,
        "correlation_to_stable7": (
            round(abs(float(corr["mean_abs"])), 6) if corr.get("mean_abs") is not None else None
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
        "coverage_ge_0_75": float(coverage.get("factor_non_null_ratio") or 0.0) >= MINIMUM_COVERAGE,
        "valid_dates_ge_500": int(coverage.get("valid_dates") or 0) >= MINIMUM_VALID_DATES,
        "minimum_cross_section_ge_30": int(coverage.get("minimum_cross_section") or 0) >= MINIMUM_CROSS_SECTION,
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
            "train": greater(left_h.get("60", {}).get("train_ic"), right_h.get("60", {}).get("train_ic")),
            "validation": greater(
                left_h.get("60", {}).get("validation_ic"), right_h.get("60", {}).get("validation_ic")
            ),
        }

    checks: dict[str, dict[str, Any]] = {}
    if ADDITIVE_ID in candidates:
        additive_checks: dict[str, bool] = {}
        for component_id in (OVERNIGHT_ID, INTRADAY_ID, CONFIRMATION_ID):
            additive_checks.update(
                {
                    f"vs_{component_id}_{key}": value
                    for key, value in beats_primary(ADDITIVE_ID, component_id).items()
                }
            )
        checks[ADDITIVE_ID] = {"horizon": 60, "checks": additive_checks}
    if INTERACTION_ID in candidates:
        interaction_checks: dict[str, bool] = {}
        for component_id in (OVERNIGHT_ID, CONFIRMATION_ID, ADDITIVE_ID):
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
            messages.append(f"{factor_id} failed its pre-registered 20-day confirmation: {', '.join(failed_20)}.")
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


def _data_gaps(candidates: dict[str, dict[str, Any]], event_diagnostics: dict[str, Any] | None = None) -> list[str]:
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
        for horizon in HORIZONS:
            diagnostic_key = f"{field}__{horizon}d"
            if (
                diagnostics.get(diagnostic_key, {}).get("non_null_ratio", 1.0)
                < MINIMUM_COVERAGE
            ):
                gaps.append(
                    f"{field} {horizon}d coverage is below the 75% selection threshold"
                )
    if gaps and not any("coverage" in gap.lower() for gap in gaps):
        gaps.append("candidate factor coverage is below the 75% selection threshold")
    return gaps


def load_event_diagnostics(frame: pl.DataFrame) -> dict[str, Any]:
    diagnostics: dict[str, Any] = {}
    rows = frame.height
    for field in (*EVENT_FIELDS, *CONTINUOUS_FIELDS):
        for horizon in HORIZONS:
            column = f"_r566_{field}_{horizon}d"
            if column not in frame.columns:
                continue
            nonnull = frame[column].drop_nulls()
            nonzero = int((nonnull != 0).sum())
            diagnostics[f"{field}__{horizon}d"] = {
                "rows": rows,
                "non_null_rows": len(nonnull),
                "non_null_ratio": round(len(nonnull) / rows, 6) if rows else 0.0,
                "nonzero_event_rows": nonzero,
                "nonzero_event_ratio": (
                    round(nonzero / len(nonnull), 6) if len(nonnull) else 0.0
                ),
                "nonzero_event_ratio_of_non_null": (
                    round(nonzero / len(nonnull), 6) if len(nonnull) else 0.0
                ),
                "nonzero_event_ratio_of_rows": (
                    round(nonzero / rows, 6) if rows else 0.0
                ),
                "interpretation": "continuous_price_structure_score",
            }
    return diagnostics


def build_payload(*, base: pl.DataFrame, candidates: dict[str, dict[str, Any]], panel: pl.DataFrame) -> dict[str, Any]:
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
        raise RuntimeError(f"R566 standard validation failed: {checked['errors']}")
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "design": scientific_design(),
        "baseline": baseline,
        "candidates": candidates,
        "controls": {control_id: candidates.get(control_id) for control_id in CONTROL_IDS},
        "event_diagnostics": event_diagnostics,
        "finalists": finalists,
        "data_gaps": data_gaps,
        "standard_validation": receipt,
        "conclusion": "watch_only" if finalists else "rejected",
        "known_limits": [
            "This is a statistical incremental screen, not a portfolio backtest or trading recommendation.",
            "Only field coverage was inspected before the protocol freeze; no candidate IC or return was used for design.",
            "The 20/60-day forward returns overlap and use Newey-West lag equal to the horizon.",
            "Overnight, intraday and volume-price factors are materialized by project R530 evaluators.",
            "Recent values are diagnostic only; selection uses training and validation.",
            "Industry and size neutralization is a robustness disclosure and does not add a selection gate.",
            "The candidate definitions remain draft and no active version, orders or leverage are produced.",
        ],
        "negative_knowledge": _negative_knowledge(candidates, finalists),
        "output_policy": scientific_design()["output_policy"],
    }


def render_markdown(payload: dict[str, Any]) -> str:
    lines = [
        "# R566 隔夜/日内收益分解 × 量价确认",
        "",
        "> 统计因子筛选，不是组合收益或交易结论；60 日主选，20 日确认，近期仅披露。",
        "> 预注册前只做字段覆盖诊断，没有计算候选 IC；本轮是未污染协议确认。",
        "",
        "## 覆盖诊断",
        "",
        "| 字段 | 非空覆盖 | 非零比例 | 解释 |",
        "| --- | ---: | ---: | --- |",
    ]
    for field, row in payload["event_diagnostics"].items():
        lines.append(
            f"| `{field}` | {row['non_null_ratio']:.2%} | {row['nonzero_event_ratio']:.2%} "
            f"| {row['interpretation']} |"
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
        raise RuntimeError("R566 runner hash no longer matches preregistration")
    for name, input_path in _input_paths(root).items():
        if sha256(input_path) != prereg["input_hashes"].get(name):
            raise RuntimeError(f"R566 input changed: {name}")
    if _ext_timeseries_hash() != prereg["input_hashes"].get("alt_timeseries"):
        raise RuntimeError("R566 extension panel changed")
    if _tree_hash(root / "data" / "kline_daily_enriched") != prereg["input_hashes"].get(
        "kline_daily_enriched"
    ):
        raise RuntimeError("R566 enriched price panel changed")
    for factor_id in EXPECTED_CANDIDATES:
        path = root / CANDIDATE_ROOT.relative_to(ROOT) / f"{factor_id}.json"
        if sha256(path) != prereg["parameters"]["candidate_definitions"].get(factor_id):
            raise RuntimeError(f"R566 candidate changed: {factor_id}")


def freeze_preregistration(root: Path) -> Path:
    root = Path(root)
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        raise FileExistsError(f"R566 preregistration already exists: {PREREG}")
    design = scientific_design()
    candidate_definitions = {
        factor_id: sha256(root / CANDIDATE_ROOT.relative_to(ROOT) / f"{factor_id}.json")
        for factor_id in EXPECTED_CANDIDATES
    }
    input_hashes = {name: sha256(path) for name, path in _input_paths(root).items()}
    input_hashes["alt_timeseries"] = _ext_timeseries_hash()
    input_hashes["kline_daily_enriched"] = _tree_hash(
        root / "data" / "kline_daily_enriched"
    )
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
            "additive_must_beat_all_three_components_at_60d",
            "interaction_must_beat_overnight_confirmation_and_additive_at_60d",
            "controls_cannot_become_finalists",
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
            "source_result_hashes": [sha256(R547_RESULT), sha256(R543_RESULT), sha256(R530_RESULT)],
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
        operation="r566_intraday_overnight_structure_published",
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
    panel = _materialize_family_sources(r530, context, panel)
    panel = _add_sources(root, panel)
    candidates: dict[str, dict[str, Any]] = {}
    for factor_id in (*EXPECTED_CANDIDATES, *CONTROL_IDS):
        candidates[factor_id] = {
            "factor_id": factor_id,
            "label": factor_id,
            "kind": "control" if factor_id in CONTROL_IDS else "candidate",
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
    parser.add_argument("--coverage-only", action="store_true")
    args = parser.parse_args()
    if args.freeze_preregistration:
        path = freeze_preregistration(ROOT)
        print(json.dumps({"preregistration": path.relative_to(ROOT).as_posix()}))
        return 0
    if args.preflight:
        print(json.dumps(scientific_design(), ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    if args.coverage_only:
        _verify_binding(ROOT) if PREREG.exists() else None
        r547 = _load_module("research_r547_incremental_factor_screen")
        membership = r547._load_membership(ROOT)
        panel = r547._load_price_panel(ROOT, membership)
        r530 = _load_module("research_r530_unified_factor_library_mc")
        context = r530._load_context(ROOT, membership)
        context.prices = panel
        context.extended["prices"] = panel
        panel = _materialize_family_sources(r530, context, panel)
        panel = _add_sources(ROOT, panel)
        family_coverage = {
            f"{family_id}__{horizon}d": _coverage(
                panel, f"_r566_{family_id}_{horizon}d"
            )
            for family_id, _ in FAMILY_SPECS
            for horizon in HORIZONS
        }
        candidate_coverage = {
            _factor_column(factor_id, horizon): _coverage(
                panel, _factor_column(factor_id, horizon)
            )
            for factor_id in (*EXPECTED_CANDIDATES, *CONTROL_IDS)
            for horizon in HORIZONS
        }
        print(json.dumps(
            {
                "dataset_rows": panel.height,
                "family_coverage": family_coverage,
                "candidate_coverage": candidate_coverage,
            },
            ensure_ascii=False,
            indent=2,
        ))
        return 0
    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("R566 result already exists; refusing overwrite")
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
