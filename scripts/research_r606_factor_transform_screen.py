#!/usr/bin/env python3
"""R606: frozen statistical screen of three existing-factor transformations.

The study is defined by
``data/factor_research/research/notes/r606_factor_transform_feasibility_2026-12-06.md``.
It evaluates exactly three pre-registered transforms on the v4 extension data,
the r526 PIT HS300 membership and a clean price panel:

* a 20-trading-day log decline in the Corwin-Schultz spread;
* a 20-trading-day change in negated residual volatility;
* a 20/40/60-day residual-volatility term-structure flatness score.

Selection uses train plus validation only. Recent observations are diagnostic.
No portfolio path, parameter search, active version, order or paper target is
produced.
"""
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
from app.data_quality.kline_partitions import (  # noqa: E402
    FULL_MARKET_SNAPSHOT_PARTITIONS,
    NON_TRADING_DAY_PARTITIONS,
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

RESEARCH_TYPE = "statistical_screen"
RESEARCH_ID = "R606"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r606_factor_transform_screen_v2_preregistration.json"
)
RUNNER = "scripts/research_r606_factor_transform_screen.py"

DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r606_factor_transform_screen_v2_result.json"
MARKDOWN = RESEARCH / "r606_factor_transform_screen_v2_result.md"

EXT_CONFIG_ID = "alt_hs300_v4_2026_12_04"
EXT_ROOT = DATA / "ext_data" / EXT_CONFIG_ID / "timeseries"
KLINE_ROOT = DATA / "kline_daily_enriched"
MEMBERSHIP = RESEARCH / "r526_unified_pit_bundle_window" / "daily_snapshots.parquet"
INDUSTRY = RESEARCH / "r526_unified_pit_bundle_window" / "industry_history.parquet"
R530_RESULT = RESEARCH / "r530_unified_factor_library_mc_result.json"
R547_RESULT = RESEARCH / "r547_incremental_factor_screen_result.json"
R581_PREREG = RESEARCH / "r581_untested_factor_screen_preregistration.json"
R581_RESULT = RESEARCH / "r581_untested_factor_screen_result.json"
FEASIBILITY_NOTES = (
    RESEARCH / "notes" / "r606_factor_transform_feasibility_2026-12-06.md"
)
FAILED_ATTEMPT = RESEARCH / "r606_attempt1_contract_failure.json"

START = date(2022, 5, 5)
TRAIN_END = date(2024, 12, 31)
VALIDATION_START = date(2025, 1, 1)
VALIDATION_END = date(2025, 10, 13)
RECENT_START = date(2025, 10, 14)
END = date(2026, 11, 5)
LOAD_START = date(2019, 1, 1)

HORIZON = 5
NW_LAG_IC = 20
NW_LAG_INCREMENTAL = 5
MINIMUM_CROSS_SECTION = 30
MINIMUM_COVERAGE = 0.75
MINIMUM_VALID_DATES = 500
MAX_INCREMENTAL_P = 0.20
MAX_FDR_Q = 0.20
MAX_STABLE7_CORRELATION = 0.85
INCREMENTAL_WEIGHT = 0.20
PIT_MEMBERSHIP_GRID_ROWS = 1093 * 300

CANDIDATES: tuple[str, ...] = (
    "r606_cs_spread_60d_logdrop_20d",
    "r606_idio_vol_20d_low_chg_20d",
    "r606_idio_vol_curve_stability_20_40_60",
)

CANDIDATE_SPECS: dict[str, dict[str, Any]] = {
    "r606_cs_spread_60d_logdrop_20d": {
        "label": "Corwin-Schultz 价差 20 日对数收窄（高好）",
        "direction": "high",
        "formula": "log1p(cs_spread_60d[t-20]) - log1p(cs_spread_60d[t])",
        "source_columns": ["cs_spread_60d"],
        "window": "20 trading days; backward lag only",
        "null_rule": (
            "current and lag20 must be finite and non-negative; otherwise null; "
            "negative values are outside the economic/domain rule and fail closed"
        ),
        "notes_expected_coverage_full_member_grid": 0.831369,
        "notes_expected_max_r578_corr": 0.163520,
        "notes_expected_top_r578_factor": "cs_spread_60d",
    },
    "r606_idio_vol_20d_low_chg_20d": {
        "label": "20 日残差波动率反向因子变化（高好）",
        "direction": "high",
        "formula": "idio_vol_20d_low[t] - idio_vol_20d_low[t-20]",
        "source_columns": ["idio_vol_20d_low"],
        "window": "20 trading days; backward lag only",
        "null_rule": "current and lag20 must be finite; otherwise null",
        "notes_expected_coverage_full_member_grid": 0.831369,
        "notes_expected_max_r578_corr": 0.370105,
        "notes_expected_top_r578_factor": "idio_vol_20d_low",
    },
    "r606_idio_vol_curve_stability_20_40_60": {
        "label": "20/40/60 日残差波动期限结构平直度（高好）",
        "direction": "high",
        "formula": "-abs(idio_vol_20d_low - 2 * idio_vol_40d_low + idio_vol_60d_low)",
        "source_columns": [
            "idio_vol_20d_low",
            "idio_vol_40d_low",
            "idio_vol_60d_low",
        ],
        "window": "20/40/60 trading-day trailing residual volatility",
        "null_rule": "all three components must be finite; otherwise null",
        "notes_expected_coverage_full_member_grid": 0.832202,
        "notes_expected_max_r578_corr": 0.460464,
        "notes_expected_top_r578_factor": "vol_of_vol_60d_low",
    },
}

R578_FACTORS: tuple[str, ...] = (
    "dividend_yield",
    "fund_holding_ratio_low",
    "holder_top10_share_chg_qoq",
    "holder_top10_share_chg_yoy",
    "lhb_event_count_20d_low",
    "lhb_inst_net_buy_ratio_20d",
    "short_ratio_low",
    "idio_vol_20d_low",
    "idio_vol_40d_low",
    "idio_vol_60d_low",
    "vol_of_vol_20d_low",
    "vol_of_vol_60d_low",
    "cs_spread_60d",
)
R578_DIRECTIONS: dict[str, str] = {
    factor_id: ("low" if factor_id == "cs_spread_60d" else "high")
    for factor_id in R578_FACTORS
}

STABLE7: tuple[dict[str, Any], ...] = (
    {"family_id": "amount_level", "parameter": 120, "tier": "P2"},
    {"family_id": "bollinger_width", "parameter": 10, "tier": "P2"},
    {"family_id": "dividend_yield_quantile", "parameter": 0.7, "tier": "P4"},
    {"family_id": "fund_holding_ratio_absolute", "parameter": -0.05, "tier": "P3"},
    {"family_id": "max_return", "parameter": 60, "tier": "P2"},
    {"family_id": "turnover_level", "parameter": 120, "tier": "P2"},
    {"family_id": "vol_of_vol", "parameter": 20, "tier": "P1"},
)

DROPPED_PARTITIONS: tuple[str, ...] = tuple(
    f"date={value.date.isoformat()}" for value in NON_TRADING_DAY_PARTITIONS
)
FULL_MARKET_SNAPSHOT_DATES: tuple[str, ...] = tuple(
    value.date.isoformat() for value in FULL_MARKET_SNAPSHOT_PARTITIONS
)

PRICE_COLUMNS: tuple[str, ...] = (
    "symbol",
    "date",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "amount",
    "turnover_rate",
    "consecutive_limit_ups",
)
SOURCE_COLUMNS: tuple[str, ...] = tuple(
    sorted({column for spec in CANDIDATE_SPECS.values() for column in spec["source_columns"]})
)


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
    if name in sys.modules:
        return sys.modules[name]
    path = ROOT / "scripts" / f"{name}.py"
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


def _tree_hash(root_path: Path) -> str:
    if not root_path.is_dir():
        raise FileNotFoundError(root_path)
    digest = hashlib.sha256()
    paths = sorted(root_path.glob("date=*/part.parquet"))
    if not paths:
        raise FileNotFoundError(root_path)
    for path in paths:
        digest.update(path.relative_to(ROOT).as_posix().encode("utf-8"))
        digest.update(b"\0")
        with path.open("rb") as stream:
            while chunk := stream.read(1024 * 1024):
                digest.update(chunk)
        digest.update(b"\0")
    return digest.hexdigest()


def _input_file_paths() -> dict[str, Path]:
    return {
        "membership": MEMBERSHIP,
        "industry": INDUSTRY,
        "r530_result": R530_RESULT,
        "r547_result": R547_RESULT,
        "r581_preregistration": R581_PREREG,
        "r581_result": R581_RESULT,
        "r606_feasibility_notes": FEASIBILITY_NOTES,
        "r606_attempt1_failure": FAILED_ATTEMPT,
    }


def _input_hashes() -> dict[str, str]:
    hashes = {name: sha256(path) for name, path in _input_file_paths().items()}
    hashes["ext_v4_tree"] = _tree_hash(EXT_ROOT)
    hashes["kline_tree"] = _tree_hash(KLINE_ROOT)
    return hashes


def _scan_ext_fields(fields: tuple[str, ...]) -> pl.DataFrame:
    fields = tuple(dict.fromkeys(fields))
    paths = sorted(EXT_ROOT.glob("date=*/part.parquet"))
    if not paths:
        raise FileNotFoundError(EXT_ROOT)
    return (
        pl.scan_parquet(
            [str(path) for path in paths],
            include_file_paths="_source_path",
            extra_columns="ignore",
        )
        .select(
            [
                pl.col("symbol").cast(pl.String),
                pl.col("_source_path")
                .str.extract(r"date=(\d{4}-\d{2}-\d{2})", 1)
                .str.to_date(strict=False)
                .alias("date"),
                *[
                    pl.col(field).cast(pl.Float64).alias(field)
                    for field in fields
                ],
            ]
        )
        .filter((pl.col("date") >= LOAD_START) & (pl.col("date") <= END))
        .collect()
        .sort(["symbol", "date"])
    )


def materialize_transforms(frame: pl.DataFrame) -> pl.DataFrame:
    """Materialize the three frozen transforms on a v4 ext frame."""
    cs = pl.col("cs_spread_60d")
    cs_lag20 = cs.shift(20).over("symbol")
    cs_domain = (
        cs.is_not_null()
        & cs.is_finite()
        & cs_lag20.is_not_null()
        & cs_lag20.is_finite()
        & (cs >= 0.0)
        & (cs_lag20 >= 0.0)
    )
    x20 = pl.col("idio_vol_20d_low")
    x20_lag20 = x20.shift(20).over("symbol")
    x20_domain = (
        x20.is_not_null()
        & x20.is_finite()
        & x20_lag20.is_not_null()
        & x20_lag20.is_finite()
    )
    x40 = pl.col("idio_vol_40d_low")
    x60 = pl.col("idio_vol_60d_low")
    curve_domain = (
        x20.is_not_null()
        & x20.is_finite()
        & x40.is_not_null()
        & x40.is_finite()
        & x60.is_not_null()
        & x60.is_finite()
    )
    return frame.with_columns(
        [
            pl.when(cs_domain)
            .then(cs_lag20.log1p() - cs.log1p())
            .otherwise(None)
            .cast(pl.Float64)
            .alias("r606_cs_spread_60d_logdrop_20d"),
            pl.when(x20_domain)
            .then(x20 - x20_lag20)
            .otherwise(None)
            .cast(pl.Float64)
            .alias("r606_idio_vol_20d_low_chg_20d"),
            pl.when(curve_domain)
            .then(-(x20 - 2.0 * x40 + x60).abs())
            .otherwise(None)
            .cast(pl.Float64)
            .alias("r606_idio_vol_curve_stability_20_40_60"),
        ]
    )


def load_ext_panel() -> pl.DataFrame:
    frame = _scan_ext_fields((*SOURCE_COLUMNS, *R578_FACTORS))
    return materialize_transforms(frame)


def _cs_domain_audit() -> dict[str, Any]:
    frame = (
        _scan_ext_fields(("cs_spread_60d",))
        .sort(["symbol", "date"])
        .with_columns(pl.col("cs_spread_60d").shift(20).over("symbol").alias("_lag20"))
    )
    valid = frame.filter(pl.col("cs_spread_60d").is_not_null())
    paired = frame.filter(
        pl.col("cs_spread_60d").is_not_null() & pl.col("_lag20").is_not_null()
    )
    return {
        "field": "cs_spread_60d",
        "rows_loaded": frame.height,
        "non_null_rows": valid.height,
        "minimum": round(float(valid["cs_spread_60d"].min()), 12) if valid.height else None,
        "maximum": round(float(valid["cs_spread_60d"].max()), 12) if valid.height else None,
        "zero_rows": valid.filter(pl.col("cs_spread_60d") == 0.0).height,
        "negative_rows": valid.filter(pl.col("cs_spread_60d") < 0.0).height,
        "lag_pairs": paired.height,
        "lag_pairs_negative": paired.filter(
            (pl.col("cs_spread_60d") < 0.0) | (pl.col("_lag20") < 0.0)
        ).height,
        "domain_rule": (
            "current and lag20 must be finite and non-negative before log1p; "
            "negative values fail closed to null"
        ),
    }


def scientific_design() -> dict[str, Any]:
    return {
        "attempt_lineage": {
            "current_attempt": 2,
            "prior_attempt": 1,
            "prior_failure": FAILED_ATTEMPT.relative_to(ROOT).as_posix(),
            "prior_failure_reason": "duplicate extension-column projection before evaluation",
            "prior_result_published": False,
        },
        "question": (
            "Do three frozen transformations of already-consumed R578 factors "
            "carry independent or incremental cross-sectional information on the "
            "r526 PIT HS300 universe after direction is fixed from the feasibility note?"
        ),
        "hypothesis": (
            "At least one of spread decline, residual-volatility decline and "
            "residual-volatility term-structure flatness clears the frozen coverage, "
            "directional-IC, validation, incremental, correlation and BH gates. "
            "This is a statistical screen only."
        ),
        "candidates": list(CANDIDATES),
        "candidate_specs": CANDIDATE_SPECS,
        "windows": {
            "start": START.isoformat(),
            "train_end": TRAIN_END.isoformat(),
            "validation_start": VALIDATION_START.isoformat(),
            "validation_end": VALIDATION_END.isoformat(),
            "recent_start": RECENT_START.isoformat(),
            "end": END.isoformat(),
        },
        "execution": {
            "matching": "signal_close_to_t5_close_return",
            "cost_multiplier": 2,
            "leverage": "none",
            "max_exposure_pct": 1.0,
            "horizon": HORIZON,
            "forward_return": "close.shift(-5).over(symbol) / close - 1",
            "forward_return_label": "forward_return_5d",
        },
        "baseline": {
            "name": "stable7 rank-percentile composite from R547",
            "members": [row["family_id"] for row in STABLE7],
            "parameters": list(STABLE7),
            "incremental_weight": INCREMENTAL_WEIGHT,
            "incremental_rule": (
                "0.8 * stable7 percentile + 0.2 * candidate percentile; "
                "incremental IC is the daily combined-minus-base IC difference"
            ),
        },
        "orientation_protocol": {
            "rule": "feasibility_note_frozen_directions",
            "directions": {
                factor_id: CANDIDATE_SPECS[factor_id]["direction"]
                for factor_id in CANDIDATES
            },
            "train_ic_sign_used_for_orientation": False,
            "validation_and_recent_used_for_orientation": False,
            "rationale": (
                "The feasibility note fixes all three directions from economic priors "
                "before any R606 IC is computed. Validation only confirms the same sign."
            ),
        },
        "statistical_method": {
            "ic": "daily cross-sectional Spearman rank IC, direction already applied",
            "ic_nw_lag": NW_LAG_IC,
            "ic_p_value": "one-sided upper-tail p for directional IC > 0",
            "incremental_nw_lag": NW_LAG_INCREMENTAL,
            "incremental_p_value": "two-sided normal p from the daily combined-minus-base IC difference",
            "bh_family": list(CANDIDATES),
            "bh_tests": 3,
            "bh_p_value": "train incremental NW5 p",
            "raw_bh_p_value": "train NW20 one-sided directional IC p; diagnostic only",
            "permutation": "not_applicable_no_permutation",
            "seed": None,
        },
        "gates": {
            "coverage_min": MINIMUM_COVERAGE,
            "valid_dates_min": MINIMUM_VALID_DATES,
            "median_cross_section_min": MINIMUM_CROSS_SECTION,
            "train_directional_ic_gt": 0.0,
            "validation_ic_same_sign_positive": True,
            "incremental_train_positive": True,
            "incremental_nw_p_max": MAX_INCREMENTAL_P,
            "fdr_q_max": MAX_FDR_Q,
            "stable7_correlation_max": MAX_STABLE7_CORRELATION,
            "recent_policy": "report_only_not_used_for_selection",
        },
        "data_source": {
            "config_id": EXT_CONFIG_ID,
            "ext_root": EXT_ROOT.relative_to(ROOT).as_posix(),
            "membership": MEMBERSHIP.relative_to(ROOT).as_posix(),
            "industry": INDUSTRY.relative_to(ROOT).as_posix(),
            "kline_root": KLINE_ROOT.relative_to(ROOT).as_posix(),
        },
        "data_integrity": {
            "dropped_partitions": list(DROPPED_PARTITIONS),
            "full_market_snapshot_dates": list(FULL_MARKET_SNAPSHOT_DATES),
            "snapshot_handling": (
                "full-market snapshots are retained as real trading days but "
                "inner-joined row-wise to the r526 PIT snapshot for the same date"
            ),
            "non_trading_day_handling": (
                "2026-10-15 is dropped before any forward-return shift; no label is "
                "stretched across a deleted real trading day"
            ),
            "lag_calendar": "20 trading rows per symbol, never natural days",
            "maximum_evaluation_cross_section": 300,
        },
        "domain_audit": _cs_domain_audit(),
        "coverage_notes": {
            "clean_price_panel_denominator": (
                "coverage gate denominator is the clean-price factor panel rows "
                "following R579/R581/R604"
            ),
            "notes_comparison_denominator": PIT_MEMBERSHIP_GRID_ROWS,
            "notes_comparison_denominator_rule": (
                "notes-compatible coverage keeps the full 1093 x 300 PIT member-day "
                "grid as denominator and reports it separately from the gate coverage"
            ),
            "expected": {
                factor_id: CANDIDATE_SPECS[factor_id]["notes_expected_coverage_full_member_grid"]
                for factor_id in CANDIDATES
            },
        },
        "correlation_notes": {
            "comparison": "55 month-end raw-value cross-sectional Spearman versus R578 13 factors",
            "expected_max_abs_mean": {
                factor_id: CANDIDATE_SPECS[factor_id]["notes_expected_max_r578_corr"]
                for factor_id in CANDIDATES
            },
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
                "reason": "Candidate formulas, directions and windows are frozen before evaluation",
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
    root = Path(root)
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        raise FileExistsError("R606 preregistration already exists")
    design = scientific_design()
    execution = {
        key: design["execution"][key]
        for key in ("matching", "cost_multiplier", "leverage", "max_exposure_pct")
    }
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": design["question"],
        "hypothesis": design["hypothesis"],
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "data_source": "project_data_with_r526_pit_membership_and_v4_ext",
        "input_hashes": _input_hashes(),
        "parameters": design,
        "sample": design["windows"],
        "execution": execution,
        "gates": design["gates"],
        "falsification_checks": [
            "selection_uses_training_and_validation_only",
            "recent_not_used_for_selection",
            "directions_frozen_before_evaluation_from_feasibility_note",
            "candidate_formulas_frozen_before_evaluation",
            "cs_spread_log1p_domain_checked_before_freeze",
            "lag20_uses_trading_rows_not_natural_days",
            "non_trading_day_partition_dropped_before_labels",
            "full_market_snapshots_universe_normalised",
            "bh_family_is_exactly_three_candidates",
            "no_portfolio_return_claim",
        ],
        "output_policy": design["output_policy"],
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    _write_immutable(PREREG, raw)
    return PREREG


def _verify_binding(root: Path) -> str:
    prereg_path = root / RESEARCH_PREREGISTRATION
    prereg_hash = verify_sidecar(prereg_path)
    prereg = json.loads(prereg_path.read_text(encoding="utf-8"))
    if prereg["runner_sha256"] != sha256(Path(__file__).resolve()):
        raise RuntimeError("R606 runner hash no longer matches preregistration")
    expected_hashes = _input_hashes()
    for name, value in expected_hashes.items():
        if prereg["input_hashes"].get(name) != value:
            raise RuntimeError(f"R606 input changed: {name}")
    if set(prereg["parameters"]["candidates"]) != set(CANDIDATES):
        raise RuntimeError("R606 candidate set changed")
    if prereg["parameters"]["candidate_specs"] != CANDIDATE_SPECS:
        raise RuntimeError("R606 candidate definitions changed")
    return prereg_hash


def _load_membership(root: Path) -> pl.DataFrame:
    r530 = _load_module("research_r530_unified_factor_library_mc")
    return r530.load_pit_membership(root)


def _partition_paths() -> list[Path]:
    paths = sorted(KLINE_ROOT.glob("date=*/part.parquet"))
    if not paths:
        raise FileNotFoundError(KLINE_ROOT)
    keep = [path for path in paths if path.parent.name not in set(DROPPED_PARTITIONS)]
    if len(keep) != len(paths) - len(DROPPED_PARTITIONS):
        raise RuntimeError("R606 dropped partition is missing from the price store")
    return keep


def build_price_panel(membership: pl.DataFrame) -> tuple[pl.DataFrame, dict[str, Any]]:
    paths = _partition_paths()
    prices = (
        pl.scan_parquet(
            [str(path) for path in paths],
            missing_columns="insert",
            extra_columns="ignore",
            hive_partitioning=False,
        )
        .filter(pl.col("symbol").is_in(sorted(membership["symbol"].unique().to_list())))
        .filter((pl.col("date") >= LOAD_START) & (pl.col("date") <= END))
        .select(list(PRICE_COLUMNS))
        .collect()
        .sort(["symbol", "date"])
    )
    snapshot_dates = [date.fromisoformat(value) for value in FULL_MARKET_SNAPSHOT_DATES]
    ordinary = prices.filter(~pl.col("date").is_in(snapshot_dates))
    snapshots = (
        prices.filter(pl.col("date").is_in(snapshot_dates))
        .join(membership, on=["date", "symbol"], how="inner")
        .select(PRICE_COLUMNS)
    )
    prices = pl.concat([ordinary, snapshots], how="vertical").sort(["symbol", "date"])
    duplicates = prices.group_by(["symbol", "date"]).len().filter(pl.col("len") > 1)
    if duplicates.height:
        raise RuntimeError("R606 price panel has duplicate symbol/date rows")

    raw_widths = (
        prices.filter(pl.col("date").is_in(snapshot_dates))
        .group_by("date")
        .len()
        .sort("date")
    )
    prices = prices.with_columns(
        (
            pl.col("close").shift(-HORIZON).over("symbol") / pl.col("close") - 1.0
        ).alias("forward_return_5d"),
        pl.when((pl.col("turnover_rate") > 0) & (pl.col("volume") > 0))
        .then((pl.col("close") * pl.col("volume") / pl.col("turnover_rate")).log())
        .otherwise(None)
        .alias("log_float_mv"),
    )
    r530 = _load_module("research_r530_unified_factor_library_mc")
    industry = r530.load_pit_industry(ROOT)
    prices = r530.map_industry_asof(prices, industry).sort(["symbol", "date"])
    evidence = {
        "price_rows_after_universe_normalisation": prices.height,
        "snapshot_cross_sections_after_normalisation": {
            row["date"].isoformat(): int(row["len"]) for row in raw_widths.to_dicts()
        },
    }
    return prices, evidence


def _percentile_expr(column: str, direction: str) -> pl.Expr:
    denominator = pl.col(column).is_not_null().sum().over("date")
    rank = pl.col(column).rank("average").over("date") / denominator
    percentile = 1.0 - rank if direction == "low" else rank
    return (
        pl.when((denominator > 0) & pl.col(column).is_not_null())
        .then(percentile)
        .otherwise(None)
        .cast(pl.Float64)
        .alias(f"_r578_pct_{column}")
    )


def build_factor_panel(
    prices: pl.DataFrame,
    membership: pl.DataFrame,
) -> pl.DataFrame:
    ext = load_ext_panel()
    panel = (
        prices.join(ext, on=["symbol", "date"], how="left")
        .filter((pl.col("date") >= START) & (pl.col("date") <= END))
        .join(membership, on=["symbol", "date"], how="inner")
        .sort(["date", "symbol"])
    )
    duplicates = panel.group_by(["symbol", "date"]).len().filter(pl.col("len") > 1)
    if duplicates.height:
        raise RuntimeError("R606 factor panel has duplicate symbol/date rows")
    panel = panel.with_columns(
        [_percentile_expr(factor_id, R578_DIRECTIONS[factor_id]) for factor_id in R578_FACTORS]
    )
    if panel.is_empty():
        raise RuntimeError("R606 evaluation panel is empty")
    widths = panel.group_by("date").len()["len"]
    if widths.len() == 0 or int(widths.max()) > 300:
        raise RuntimeError("R606 daily cross-section exceeds 300 rows")
    return panel


def _build_base(
    root: Path,
    membership: pl.DataFrame,
    prices: pl.DataFrame,
) -> pl.DataFrame:
    r530 = _load_module("research_r530_unified_factor_library_mc")
    r547 = _load_module("research_r547_incremental_factor_screen")
    context = r530._load_context(root, membership)
    context.prices = prices
    context.extended["prices"] = prices
    core = r547._stable_core(root, context, membership)
    return (
        core.with_columns(pl.col("factor_value").alias("_base_pct"))
        .select("symbol", "date", "_base_pct")
        .filter((pl.col("date") >= START) & (pl.col("date") <= END))
    )


def _coverage(
    panel: pl.DataFrame,
    factor_id: str,
    *,
    notes_denominator: int = PIT_MEMBERSHIP_GRID_ROWS,
) -> dict[str, Any]:
    valid = panel.filter(pl.col(factor_id).is_not_null() & pl.col(factor_id).is_finite())
    widths = valid.group_by("date").len().sort("date")["len"]
    return {
        "rows": panel.height,
        "valid_factor_rows": valid.height,
        "factor_non_null_ratio": round(valid.height / panel.height, 6) if panel.height else 0.0,
        "notes_compatible_factor_non_null_ratio": (
            round(valid.height / notes_denominator, 6) if notes_denominator else 0.0
        ),
        "notes_compatible_denominator": notes_denominator,
        "valid_dates": widths.len(),
        "minimum_cross_section": int(widths.min()) if widths.len() else 0,
        "median_cross_section": round(float(widths.median()), 3) if widths.len() else 0.0,
        "maximum_cross_section": int(widths.max()) if widths.len() else 0,
        "first_valid_date": str(valid["date"].min()) if valid.height else None,
        "last_valid_date": str(valid["date"].max()) if valid.height else None,
    }


def _candidate_panel(panel: pl.DataFrame, factor_id: str) -> pl.DataFrame:
    denominator = pl.col(factor_id).is_not_null().sum().over("date")
    return (
        panel.select(
            "symbol",
            "date",
            "forward_return_5d",
            pl.col(factor_id).alias("_candidate_score"),
            pl.when(denominator > 0)
            .then(
                pl.col(factor_id).rank("average").over("date") / denominator
            )
            .otherwise(None)
            .alias("_candidate_pct"),
        )
        .filter(
            pl.col("_candidate_score").is_not_null()
            & pl.col("_candidate_score").is_finite()
        )
    )


def _ic_summary(ic: pl.DataFrame, start: date, end: date) -> dict[str, Any]:
    from app.factor_research.parameter_mc import stats_for_period

    result = stats_for_period(
        ic,
        start,
        end,
        1,
        horizon=NW_LAG_IC,
        include_distribution=True,
    )
    nw_t = result.get("nw_t")
    result["p_value_one_sided"] = (
        round(0.5 * math.erfc(float(nw_t) / math.sqrt(2.0)), 8)
        if nw_t is not None
        else None
    )
    result["p_value_two_sided"] = result.get("p_value")
    return result


def _delta_summary(paired: pl.DataFrame, start: date, end: date) -> dict[str, Any]:
    values = paired.filter(
        (pl.col("date") >= start) & (pl.col("date") <= end)
    ).select((pl.col("combined_ic") - pl.col("base_ic")).alias("delta"))["delta"].to_numpy()
    if values.size <= NW_LAG_INCREMENTAL + 2:
        return {
            "n_dates": int(values.size),
            "directional_delta": None,
            "nw_t": None,
            "p_value": None,
        }
    nw = stats_v2.newey_west_t(values, lag=NW_LAG_INCREMENTAL)
    return {
        "n_dates": int(values.size),
        "directional_delta": round(float(values.mean()), 6),
        "nw_t": round(float(nw[0]), 6) if nw is not None else None,
        "p_value": (
            round(float(stats_v2.normal_two_sided_p(nw[0])), 8)
            if nw is not None
            else None
        ),
    }


def _mean_abs_corr(
    frame: pl.DataFrame,
    left: str,
    right: str,
) -> tuple[float | None, float | None, int]:
    sub = frame.filter(
        pl.col(left).is_not_null()
        & pl.col(left).is_finite()
        & pl.col(right).is_not_null()
        & pl.col(right).is_finite()
    ).select(["date", left, right])
    daily = (
        sub.group_by("date")
        .agg(
            pl.len().alias("n"),
            pl.corr(pl.col(left), pl.col(right)).alias("corr"),
        )
        .filter(
            (pl.col("n") >= MINIMUM_CROSS_SECTION)
            & pl.col("corr").is_not_null()
            & pl.col("corr").is_finite()
        )
    )
    if daily.height == 0:
        return None, None, 0
    return (
        round(abs(float(daily["corr"].mean())), 6),
        round(float(daily["corr"].mean()), 6),
        daily.height,
    )


def month_end_dates(panel: pl.DataFrame) -> list[date]:
    return (
        panel.group_by(pl.col("date").dt.month_start().alias("month_start"))
        .agg(pl.col("date").max().alias("date"))
        .sort("date")["date"]
        .to_list()
    )


def _monthly_notes_correlation(panel: pl.DataFrame, factor_id: str) -> dict[str, Any]:
    month_ends = month_end_dates(panel)
    correlations: list[dict[str, Any]] = []
    for r578_factor in R578_FACTORS:
        values: list[float] = []
        for day in month_ends:
            sub = (
                panel.filter(pl.col("date") == day)
                .select([factor_id, r578_factor])
                .filter(
                    pl.col(factor_id).is_not_null()
                    & pl.col(factor_id).is_finite()
                    & pl.col(r578_factor).is_not_null()
                    & pl.col(r578_factor).is_finite()
                )
            )
            if sub.height < MINIMUM_CROSS_SECTION:
                continue
            ranked = sub.select(
                [
                    pl.col(factor_id).rank("average").alias("_rank_candidate"),
                    pl.col(r578_factor).rank("average").alias("_rank_factor"),
                ]
            )
            if ranked["_rank_candidate"].n_unique() < 2 or ranked["_rank_factor"].n_unique() < 2:
                continue
            value = ranked.select(
                pl.corr("_rank_candidate", "_rank_factor").alias("corr")
            ).item()
            if value is not None and math.isfinite(float(value)):
                values.append(float(value))
        if len(values) >= 30:
            array = pl.Series(values, dtype=pl.Float64)
            correlations.append(
                {
                    "factor_id": r578_factor,
                    "mean_signed": round(float(array.mean()), 6),
                    "mean_abs": round(float(array.abs().mean()), 6),
                    "n_months": len(values),
                }
            )
    correlations.sort(key=lambda row: abs(row["mean_signed"]), reverse=True)
    best = correlations[0] if correlations else {}
    return {
        "max_abs_mean_signed": abs(best["mean_signed"]) if best else None,
        "mean_signed": best.get("mean_signed"),
        "top_factor": best.get("factor_id"),
        "n_months": best.get("n_months", 0),
        "top_five": correlations[:5],
    }


def _evaluate_candidate(
    factor_id: str,
    base: pl.DataFrame,
    panel: pl.DataFrame,
) -> dict[str, Any]:
    spec = CANDIDATE_SPECS[factor_id]
    candidate = _candidate_panel(panel, factor_id)
    directional_ic = calculate_rank_ic(
        candidate,
        "_candidate_pct",
        "forward_return_5d",
        minimum=MINIMUM_CROSS_SECTION,
    )
    if directional_ic.is_empty():
        raise RuntimeError(f"R606 candidate has no rank IC: {factor_id}")

    raw_ic = {
        "train": _ic_summary(directional_ic, START, TRAIN_END),
        "validation": _ic_summary(directional_ic, VALIDATION_START, VALIDATION_END),
        "recent": _ic_summary(directional_ic, RECENT_START, END),
        "full": _ic_summary(directional_ic, START, END),
    }

    pct_columns = [f"_r578_pct_{factor}" for factor in R578_FACTORS]
    work = (
        base.join(
            candidate.select(
                "symbol",
                "date",
                "forward_return_5d",
                pl.col("_candidate_pct").alias("_candidate_pct"),
            ),
            on=["symbol", "date"],
            how="inner",
        )
        .join(
            panel.select(["symbol", "date", *pct_columns]),
            on=["symbol", "date"],
            how="left",
        )
        .sort(["date", "symbol"])
    )
    if work.is_empty():
        raise RuntimeError(f"R606 candidate has no overlap with stable7: {factor_id}")
    work = work.with_columns(
        (
            (1.0 - INCREMENTAL_WEIGHT) * pl.col("_base_pct")
            + INCREMENTAL_WEIGHT * pl.col("_candidate_pct")
        ).alias("_combined_pct")
    )
    base_ic = calculate_rank_ic(
        work, "_base_pct", "forward_return_5d", minimum=MINIMUM_CROSS_SECTION
    )
    combined_ic = calculate_rank_ic(
        work, "_combined_pct", "forward_return_5d", minimum=MINIMUM_CROSS_SECTION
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
    incremental = {
        "train": _delta_summary(paired, START, TRAIN_END),
        "validation": _delta_summary(paired, VALIDATION_START, VALIDATION_END),
        "recent": _delta_summary(paired, RECENT_START, END),
        "full": _delta_summary(paired, START, END),
    }

    stable_abs, stable_signed, stable_dates = _mean_abs_corr(
        work, "_base_pct", "_candidate_pct"
    )
    r578_corrs: list[dict[str, Any]] = []
    for r578_factor in R578_FACTORS:
        pct_column = f"_r578_pct_{r578_factor}"
        if pct_column not in work.columns:
            continue
        corr_abs, corr_signed, corr_dates = _mean_abs_corr(
            work, "_candidate_pct", pct_column
        )
        if corr_abs is not None:
            r578_corrs.append(
                {
                    "factor_id": r578_factor,
                    "mean_abs_corr": corr_abs,
                    "mean_signed_corr": corr_signed,
                    "n_dates": corr_dates,
                }
            )
    r578_corrs.sort(key=lambda row: row["mean_abs_corr"], reverse=True)
    notes_corr = _monthly_notes_correlation(panel, factor_id)
    effective = work.group_by("date").len()["len"]
    return {
        "factor_id": factor_id,
        "label": spec["label"],
        "direction": spec["direction"],
        "formula": spec["formula"],
        "source_columns": spec["source_columns"],
        "window": spec["window"],
        "null_rule": spec["null_rule"],
        "coverage": _coverage(panel, factor_id),
        "raw_ic": raw_ic,
        "train_ic": raw_ic["train"].get("directional_ic"),
        "validation_ic": raw_ic["validation"].get("directional_ic"),
        "recent_ic": raw_ic["recent"].get("directional_ic"),
        "full_ic": raw_ic["full"].get("directional_ic"),
        "train_nw20_one_sided_p": raw_ic["train"].get("p_value_one_sided"),
        "validation_nw20_one_sided_p": raw_ic["validation"].get("p_value_one_sided"),
        "incremental": incremental,
        "correlation_to_stable7": stable_abs,
        "correlation_to_stable7_signed": stable_signed,
        "stable7_corr_dates": stable_dates,
        "correlation_to_r578_13_max": (
            r578_corrs[0]["mean_abs_corr"] if r578_corrs else None
        ),
        "correlation_to_r578_13_top": r578_corrs[:5],
        "notes_correlation_check": notes_corr,
        "effective_cross_section": {
            "minimum": int(effective.min()) if effective.len() else 0,
            "median": round(float(effective.median()), 3) if effective.len() else 0.0,
            "maximum": int(effective.max()) if effective.len() else 0,
        },
    }


def _assign_fdr(rows: dict[str, dict[str, Any]]) -> None:
    ids = sorted(rows)
    incremental_p = [
        (rows[factor_id]["incremental"].get("train") or {}).get("p_value")
        for factor_id in ids
    ]
    raw_p = [rows[factor_id].get("train_nw20_one_sided_p") for factor_id in ids]
    incremental_q = stats_v2.bh_fdr_qvalues(incremental_p)
    raw_q = stats_v2.bh_fdr_qvalues(raw_p)
    for factor_id, inc_q, raw_q_value in zip(ids, incremental_q, raw_q, strict=True):
        rows[factor_id]["q_value"] = round(float(inc_q), 8) if inc_q is not None else None
        rows[factor_id]["raw_q_value"] = (
            round(float(raw_q_value), 8) if raw_q_value is not None else None
        )


def candidate_gate(candidate: dict[str, Any]) -> dict[str, Any]:
    coverage = candidate.get("coverage") or {}
    incremental = candidate.get("incremental") or {}
    train_incremental = incremental.get("train") or {}
    checks = {
        "coverage_ge_0_75": float(
            coverage.get("factor_non_null_ratio") or 0.0
        ) >= MINIMUM_COVERAGE,
        "valid_dates_ge_500": int(coverage.get("valid_dates") or 0)
        >= MINIMUM_VALID_DATES,
        "median_cross_section_ge_30": float(
            coverage.get("median_cross_section") or 0.0
        ) >= MINIMUM_CROSS_SECTION,
        "train_directional_ic_gt_0": float(candidate.get("train_ic") or 0.0) > 0.0,
        "validation_ic_same_sign_positive": float(
            candidate.get("validation_ic") or 0.0
        ) > 0.0,
        "incremental_train_positive": float(
            train_incremental.get("directional_delta") or 0.0
        ) > 0.0,
        "incremental_nw_p_le_0_20": (
            train_incremental.get("p_value") is not None
            and float(train_incremental["p_value"]) <= MAX_INCREMENTAL_P
        ),
        "fdr_q_le_0_20": (
            candidate.get("q_value") is not None
            and float(candidate["q_value"]) <= MAX_FDR_Q
        ),
        "stable7_corr_le_0_85": (
            candidate.get("correlation_to_stable7") is None
            or float(candidate["correlation_to_stable7"])
            <= MAX_STABLE7_CORRELATION
        ),
    }
    diagnostics = {
        "train_nw20_one_sided_p_le_0_20": (
            candidate.get("train_nw20_one_sided_p") is not None
            and float(candidate["train_nw20_one_sided_p"]) <= MAX_INCREMENTAL_P
        ),
        "recent_ic_positive": float(candidate.get("recent_ic") or 0.0) > 0.0,
        "recent_incremental_positive": float(
            (incremental.get("recent") or {}).get("directional_delta") or 0.0
        ) > 0.0,
        "raw_q_le_0_20": (
            candidate.get("raw_q_value") is not None
            and float(candidate["raw_q_value"]) <= MAX_FDR_Q
        ),
    }
    selection_pass = all(checks.values())
    return {
        "checks": {**checks, **diagnostics},
        "selection_checks": checks,
        "selection_pass": selection_pass,
        "recent_is_diagnostic_only": True,
        "conclusion": "finalist" if selection_pass else "rejected",
    }


def build_payload(
    *,
    base: pl.DataFrame,
    membership: pl.DataFrame,
    panel: pl.DataFrame,
    panel_evidence: dict[str, Any],
    domain_audit: dict[str, Any],
) -> dict[str, Any]:
    candidate_rows = {
        factor_id: _evaluate_candidate(factor_id, base, panel)
        for factor_id in CANDIDATES
    }
    _assign_fdr(candidate_rows)
    for factor_id in sorted(candidate_rows):
        candidate_rows[factor_id]["gate"] = candidate_gate(candidate_rows[factor_id])
    finalists = [
        factor_id
        for factor_id, row in sorted(candidate_rows.items())
        if row["gate"]["selection_pass"]
    ]
    data_gaps = [
        factor_id
        for factor_id, row in sorted(candidate_rows.items())
        if not row["gate"]["selection_checks"].get("coverage_ge_0_75", False)
        or not row["gate"]["selection_checks"].get("valid_dates_ge_500", False)
    ]
    rejected = sorted(factor_id for factor_id in candidate_rows if factor_id not in set(finalists))
    coverage_vs_notes: dict[str, dict[str, Any]] = {}
    correlation_vs_notes: dict[str, dict[str, Any]] = {}
    for factor_id, row in candidate_rows.items():
        spec = CANDIDATE_SPECS[factor_id]
        coverage_expected = float(spec["notes_expected_coverage_full_member_grid"])
        coverage_actual = float(row["coverage"]["notes_compatible_factor_non_null_ratio"])
        coverage_vs_notes[factor_id] = {
            "notes_expected": coverage_expected,
            "actual_full_member_grid": coverage_actual,
            "delta": round(coverage_actual - coverage_expected, 6),
            "clean_panel_actual": row["coverage"]["factor_non_null_ratio"],
            "clean_panel_rows": row["coverage"]["rows"],
        }
        correlation_expected = float(spec["notes_expected_max_r578_corr"])
        correlation_actual = row["notes_correlation_check"]["max_abs_mean_signed"]
        correlation_vs_notes[factor_id] = {
            "notes_expected": correlation_expected,
            "actual": correlation_actual,
            "delta": (
                round(float(correlation_actual) - correlation_expected, 6)
                if correlation_actual is not None
                else None
            ),
            "expected_top_factor": spec["notes_expected_top_r578_factor"],
            "actual_top_factor": row["notes_correlation_check"]["top_factor"],
            "n_months": row["notes_correlation_check"]["n_months"],
        }

    baseline_valid = base.with_columns(pl.col("_base_pct").alias("_base_valid"))
    baseline_coverage = _coverage(baseline_valid, "_base_valid")
    receipt = build_standard_validation_receipt(
        {
            "status": "not_applicable",
            "reason": "Statistical factor screen produces no portfolio path",
        },
        {
            "status": "not_applicable",
            "reason": "Candidate formulas, directions and windows are frozen before evaluation",
        },
        artifacts=[],
    )
    checked = check_standard_validation_constraints(
        receipt, research_type=RESEARCH_TYPE
    )
    if not checked["pass"]:
        raise RuntimeError(f"R606 standard validation failed: {checked['errors']}")

    conclusion = "admitted_for_research" if finalists else "rejected"
    negative_knowledge = []
    for factor_id in rejected:
        failed = [
            key
            for key, passed in candidate_rows[factor_id]["gate"]["selection_checks"].items()
            if not passed
        ]
        negative_knowledge.append(
            f"{factor_id}: " + (", ".join(failed) if failed else "rejected")
        )
    known_limits = [
        "This is a statistical screen, not a portfolio return or execution claim.",
        "Any finalist is only a candidate clue; independent portfolio and cost validation is required.",
        "Historical r526 membership and PIT industry are reconstructed project inputs, not provider publication vintages.",
        "The clean-price evaluation panel contains 422 symbols with usable K-line history out of 460 r526 ever-members.",
        "R578 13-factor correlations and stable7 correlations are diagnostics, not causal explanations.",
        "The cs_spread log1p rule fails closed on negative current or lagged values; v4 measured zero such rows through the study end.",
        "Recent observations are report-only and are not used for candidate selection.",
        "No active version, orders, paper target, leverage or production configuration is produced.",
        "GBM and parameter Monte Carlo are not applicable because there is no portfolio path and no parameter search.",
    ]
    inputs = {
        "config_id": EXT_CONFIG_ID,
        "dropped_partitions": list(DROPPED_PARTITIONS),
        "full_market_snapshot_dates": list(FULL_MARKET_SNAPSHOT_DATES),
        "domain_audit": domain_audit,
        "pit_membership_grid_rows": PIT_MEMBERSHIP_GRID_ROWS,
        "evaluation_rows": panel.height,
        "evaluation_dates": int(panel["date"].n_unique()),
        "evaluation_symbols": int(panel["symbol"].n_unique()),
        "month_ends": len(month_end_dates(panel)),
        **panel_evidence,
    }
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "design": scientific_design(),
        "inputs": inputs,
        "baseline": {
            "members": [row["family_id"] for row in STABLE7],
            "parameters": list(STABLE7),
            "coverage": baseline_coverage,
            "dataset_rows": base.height,
        },
        "candidates": candidate_rows,
        "finalists": finalists,
        "rejected": rejected,
        "data_gaps": data_gaps,
        "coverage_vs_notes": coverage_vs_notes,
        "correlation_vs_notes": correlation_vs_notes,
        "standard_validation": receipt,
        "conclusion": conclusion,
        "known_limits": known_limits,
        "negative_knowledge": negative_knowledge,
        "output_policy": scientific_design()["output_policy"],
    }


def render_markdown(payload: dict[str, Any]) -> str:
    lines = [
        "# R606 现有因子变换形式统计筛查",
        "",
        "> 这是项目数据上的 `statistical_screen`，不是组合收益、回撤或交易结论。",
        "> 三个公式、方向、窗口、gate 和 BH family 均按 R606 可行性预研笔记冻结；`active_version=null`。",
        "",
        "## 数据完整性与基线",
        "",
        f"- ext config：`{payload['inputs']['config_id']}`",
        f"- 丢弃非交易日：{', '.join(payload['inputs']['dropped_partitions'])}",
        f"- 全市场快照按 r526 PIT 横截面归一：{', '.join(payload['inputs']['full_market_snapshot_dates'])}",
        f"- 干净价格评估 panel：{payload['inputs']['evaluation_rows']:,} 行 / {payload['inputs']['evaluation_dates']:,} 个交易日 / {payload['inputs']['evaluation_symbols']} 个 symbol",
        f"- PIT 成员整整形网格：{payload['inputs']['pit_membership_grid_rows']:,} 行；月度相关：{payload['inputs']['month_ends']} 个月末",
        f"- stable7 成员：{', '.join(f'`{item}`' for item in payload['baseline']['members'])}",
        f"- `cs_spread_60d` 域审计：非空 {payload['inputs']['domain_audit']['non_null_rows']:,} 行，负值 {payload['inputs']['domain_audit']['negative_rows']} 行，零值 {payload['inputs']['domain_audit']['zero_rows']} 行",
        "",
        "## 候选结果",
        "",
        "| 候选 | 干净 panel 覆盖 | notes 口径覆盖 | valid dates | 中位横截面 | train IC | train NW20 单侧 p | validation IC | recent IC | 增量 IC | 增量 p | BH q | stable7 相关 | R578-13 最大相关 | 判定 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for factor_id, row in sorted(payload["candidates"].items()):
        coverage = row["coverage"]
        raw_ic = row["raw_ic"]
        incremental = row["incremental"]["train"]
        lines.append(
            f"| `{factor_id}` | {coverage['factor_non_null_ratio']:.2%} "
            f"| {coverage['notes_compatible_factor_non_null_ratio']:.2%} "
            f"| {coverage['valid_dates']} | {coverage['median_cross_section']} "
            f"| {raw_ic['train'].get('directional_ic')} "
            f"| {raw_ic['train'].get('p_value_one_sided')} "
            f"| {raw_ic['validation'].get('directional_ic')} "
            f"| {raw_ic['recent'].get('directional_ic')} "
            f"| {incremental.get('directional_delta')} "
            f"| {incremental.get('p_value')} | {row.get('q_value')} "
            f"| {row.get('correlation_to_stable7')} "
            f"| {row.get('correlation_to_r578_13_max')} "
            f"| {'PASS' if row['gate']['selection_pass'] else 'reject'} |"
        )
    lines += [
        "",
        "## 公式与方向",
        "",
        "| 候选 | 冻结方向 | 公式 |",
        "| --- | --- | --- |",
    ]
    for factor_id, row in sorted(payload["candidates"].items()):
        lines.append(f"| `{factor_id}` | {row['direction']} | `{row['formula']}` |")
    lines += [
        "",
        "## 入选、缺口与负知识",
        "",
        f"- 最终结论：`{payload['conclusion']}`",
        f"- finalists：{', '.join(payload['finalists']) if payload['finalists'] else '无'}",
        f"- data gaps：{', '.join(payload['data_gaps']) if payload['data_gaps'] else '无'}",
        f"- rejected：{', '.join(payload['rejected']) if payload['rejected'] else '无'}",
    ]
    if payload["negative_knowledge"]:
        lines.extend(f"- {item}" for item in payload["negative_knowledge"])
    lines += [
        "",
        "## 与 notes 预估的偏差",
        "",
        "覆盖率比较采用 notes 的 1,093 × 300 PIT 成员-日分母；gate 使用 R579/R581/R604 干净价格 panel 分母。",
        "",
        "| 候选 | notes 覆盖 | 实测 notes 口径覆盖 | 覆盖偏差 | notes 最大相关 | 实测最大相关 | 相关偏差 | 实测最大相关因子 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for factor_id in sorted(payload["candidates"]):
        coverage_row = payload["coverage_vs_notes"][factor_id]
        correlation_row = payload["correlation_vs_notes"][factor_id]
        lines.append(
            f"| `{factor_id}` | {coverage_row['notes_expected']:.6f} "
            f"| {coverage_row['actual_full_member_grid']:.6f} "
            f"| {coverage_row['delta']:+.6f} "
            f"| {correlation_row['notes_expected']:.6f} "
            f"| {correlation_row['actual']:.6f} "
            f"| {correlation_row['delta']:+.6f} "
            f"| `{correlation_row['actual_top_factor']}` |"
        )
    lines += [
        "",
        "## 边界",
        "",
        *[f"- {item}" for item in payload["known_limits"]],
        "",
        "## 结论上限",
        "",
        "- 通过者只代表可以进入下一轮独立加一或组合验证，不产生订单、纸面目标或生产启用。",
        "- BH family 固定为 3 个候选；20/60 日或其他窗口不得在本轮事后接入选择。",
        "",
    ]
    return "\n".join(lines).rstrip() + "\n"


def _source_result_hashes() -> list[str]:
    return [
        sha256(R530_RESULT),
        sha256(R547_RESULT),
        sha256(R581_PREREG),
        sha256(R581_RESULT),
        sha256(FEASIBILITY_NOTES),
        sha256(FAILED_ATTEMPT),
    ]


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
                "rejected": payload["rejected"],
                "data_gaps": payload["data_gaps"],
                "selection_uses_recent": False,
                "orientation_uses_validation": False,
                "research_gate_conclusion": payload["conclusion"],
            },
            "metrics": payload,
            "source_result_hashes": _source_result_hashes(),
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
        operation="r606_factor_transform_screen_v2_published",
    ).__dict__


def run_study(root: Path) -> dict[str, Any]:
    _verify_binding(root)
    membership = _load_membership(root)
    membership_grid = membership.filter(
        (pl.col("date") >= START) & (pl.col("date") <= END)
    )
    if membership_grid.height != PIT_MEMBERSHIP_GRID_ROWS:
        raise RuntimeError(
            "R606 PIT membership grid changed: "
            f"expected {PIT_MEMBERSHIP_GRID_ROWS}, got {membership_grid.height}"
        )
    prices, panel_evidence = build_price_panel(membership)
    panel = build_factor_panel(prices, membership)
    base = _build_base(root, membership, prices)
    panel_evidence = dict(panel_evidence)
    panel_evidence["factor_panel_rows"] = panel.height
    panel_evidence["factor_panel_dates"] = int(panel["date"].n_unique())
    panel_evidence["factor_panel_symbols"] = int(panel["symbol"].n_unique())
    domain_audit = _cs_domain_audit()
    return build_payload(
        base=base,
        membership=membership,
        panel=panel,
        panel_evidence=panel_evidence,
        domain_audit=domain_audit,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    if args.freeze_preregistration:
        path = freeze_preregistration(ROOT)
        print(
            json.dumps(
                {
                    "preregistration": path.relative_to(ROOT).as_posix(),
                    "preregistration_sha256": verify_sidecar(path),
                    "runner_sha256": sha256(Path(__file__).resolve()),
                    "input_hashes": _input_hashes(),
                },
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
        )
        return 0
    if args.preflight:
        prereg_hash = _verify_binding(ROOT)
        prereg = json.loads(PREREG.read_text(encoding="utf-8"))
        print(
            json.dumps(
                {
                    "preregistration_sha256": prereg_hash,
                    "preregistration_bound": True,
                    "input_hashes": prereg["input_hashes"],
                    "design": scientific_design(),
                },
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
        )
        return 0
    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("R606 result already exists; refusing overwrite")
    payload = run_study(ROOT)
    published = publish_result(payload)
    print(
        json.dumps(
            {
                "research_id": RESEARCH_ID,
                "preregistration_sha256": verify_sidecar(PREREG),
                "runner_sha256": sha256(Path(__file__).resolve()),
                "result_sha256": published.get("result_sha256"),
                "markdown_sha256": published.get("markdown_sha256"),
                "ledger_record_id": published.get("ledger_record_id"),
                "conclusion": payload["conclusion"],
                "finalists": payload["finalists"],
                "rejected": payload["rejected"],
                "data_gaps": payload["data_gaps"],
                "coverage_vs_notes": payload["coverage_vs_notes"],
                "correlation_vs_notes": payload["correlation_vs_notes"],
                "candidates": {
                    factor_id: {
                        "coverage_clean_panel": row["coverage"]["factor_non_null_ratio"],
                        "coverage_notes_denominator": row["coverage"]["notes_compatible_factor_non_null_ratio"],
                        "train_ic": row["train_ic"],
                        "validation_ic": row["validation_ic"],
                        "incremental_ic": row["incremental"]["train"].get("directional_delta"),
                        "incremental_p": row["incremental"]["train"].get("p_value"),
                        "q_value": row["q_value"],
                        "stable7_corr": row["correlation_to_stable7"],
                        "r578_13_max_corr": row["correlation_to_r578_13_max"],
                        "selection_pass": row["gate"]["selection_pass"],
                    }
                    for factor_id, row in payload["candidates"].items()
                },
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
