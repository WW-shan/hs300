#!/usr/bin/env python3
"""R604: statistical screen of the cash-flow composition factor family.

This runner implements the R604 design frozen in
``data/factor_research/research/notes/r604_new_factor_family_feasibility_2026-12-06.md``.

The screen is deliberately narrow and pre-registered:

* three candidates only: cash-flow mix, financing-flow share, and OCF yield;
* 5-day forward rank IC;
* stable7 80/20 incremental sleeve (the R575/R581 convention);
* train/validation selection, recent reported diagnostically only;
* no portfolio path, no active version, no orders.

Data integrity follows R579/R581: the non-trading-day 2026-10-15 partition is
dropped before labels are built, and the five full-market snapshot dates are
universe-normalised to the r526 PIT membership for the same session.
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
from app.backtest.fundamentals import _pit_expr, _quarterly_flow  # noqa: E402
from app.data_quality.kline_partitions import (  # noqa: E402
    FULL_MARKET_SNAPSHOT_PARTITIONS,
    NON_TRADING_DAY_PARTITIONS,
)
from app.factor_research.extended_parameter_data import (  # noqa: E402
    load_existing_ext_factors,
)
from app.factor_research.neutralization import industry_size_neutral_score  # noqa: E402
from app.factor_research.research_contract import (  # noqa: E402
    ResearchResultEnvelope,
    publish_research_artifacts,
)
from app.factor_research.research_windows import add_forward_return_label  # noqa: E402
from app.factor_research.signal_scan import calculate_rank_ic  # noqa: E402
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)

RESEARCH_TYPE = "statistical_screen"
RESEARCH_ID = "R604"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r604_cash_flow_composition_screen_preregistration.json"
)
RUNNER = "scripts/research_r604_cash_flow_composition_screen.py"

DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = RESEARCH / "r604_cash_flow_composition_screen_preregistration.json"
RESULT = RESEARCH / "r604_cash_flow_composition_screen_result.json"
MARKDOWN = RESEARCH / "r604_cash_flow_composition_screen_result.md"
MEMBERSHIP = RESEARCH / "r526_unified_pit_bundle_window" / "daily_snapshots.parquet"
INDUSTRY = RESEARCH / "r526_unified_pit_bundle_window" / "industry_history.parquet"
CASH_FLOW = DATA / "financials" / "cash_flow" / "part.parquet"
BALANCE_SHEET = DATA / "financials" / "balance_sheet" / "part.parquet"
METRICS = DATA / "financials" / "metrics" / "part.parquet"
KLINE_ROOT = DATA / "kline_daily_enriched"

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
MINIMUM_TRAIN_IC = 0.005
MAX_INCREMENTAL_P = 0.20
MAX_FDR_Q = 0.20
MAX_CORRELATION = 0.85
INCREMENTAL_WEIGHT = 0.20

DROPPED_PARTITIONS = tuple(
    f"date={value.date.isoformat()}" for value in NON_TRADING_DAY_PARTITIONS
)
FULL_MARKET_SNAPSHOT_DATES = tuple(
    value.date.isoformat() for value in FULL_MARKET_SNAPSHOT_PARTITIONS
)

PRICE_COLUMNS: tuple[str, ...] = (
    "symbol",
    "date",
    "open",
    "high",
    "low",
    "close",
    "raw_close",
    "volume",
    "amount",
    "turnover_rate",
    "consecutive_limit_ups",
)

CANDIDATES: tuple[str, ...] = (
    "cf_r604_cash_flow_mix",
    "cf_r604_financing_flow_share_low",
    "cf_r604_ocfps_yield_ttm",
)

CANDIDATE_SPECS: dict[str, dict[str, Any]] = {
    "cf_r604_cash_flow_mix": {
        "label": "现金流经营主导度（高好）",
        "direction": "high",
        "formula": (
            "TTM(OCF) / (abs(TTM(OCF)) + abs(TTM(ICF)) + abs(TTM(FIN))); "
            "OCF=net_operating_cash_flow, ICF=net_investing_cash_flow, "
            "FIN=net_financing_cash_flow"
        ),
        "null_rule": "gross_abs_sum < 1% x total_assets => null; four consecutive quarters required",
        "winsorize": "cross-sectional 1%/99% by date",
        "notes_expected_coverage": 0.9848,
    },
    "cf_r604_financing_flow_share_low": {
        "label": "融资现金流依赖度（低好）",
        "direction": "low",
        "formula": (
            "abs(TTM(FIN)) / (abs(TTM(OCF)) + abs(TTM(ICF)) + abs(TTM(FIN))); "
            "FIN=net_financing_cash_flow"
        ),
        "null_rule": "gross_abs_sum < 1% x total_assets => null; four consecutive quarters required",
        "winsorize": "cross-sectional 1%/99% by date",
        "notes_expected_coverage": 0.9848,
    },
    "cf_r604_ocfps_yield_ttm": {
        "label": "每股经营现金流收益率（高好）",
        "direction": "high",
        "formula": (
            "TTM(operating_cash_per_share) / raw_close; OCFPS is a YTD cumulative "
            "flow and is differenced to single quarters before a 4-quarter rolling sum"
        ),
        "null_rule": "four consecutive quarters required; raw_close > 0",
        "winsorize": "cross-sectional 1%/99% by date",
        "notes_expected_coverage": 0.8251,
    },
}

STABLE7 = (
    {"family_id": "amount_level", "parameter": 120, "tier": "P2"},
    {"family_id": "bollinger_width", "parameter": 10, "tier": "P2"},
    {"family_id": "dividend_yield_quantile", "parameter": 0.7, "tier": "P4"},
    {"family_id": "fund_holding_ratio_absolute", "parameter": -0.05, "tier": "P3"},
    {"family_id": "max_return", "parameter": 60, "tier": "P2"},
    {"family_id": "turnover_level", "parameter": 120, "tier": "P2"},
    {"family_id": "vol_of_vol", "parameter": 20, "tier": "P1"},
)

R578_FACTORS: tuple[str, ...] = (
    "ext_alt_hs300_cs_spread_60d",
    "ext_alt_hs300_dividend_yield",
    "ext_alt_hs300_fund_holding_ratio_low",
    "ext_alt_hs300_holder_top10_share_chg_qoq",
    "ext_alt_hs300_holder_top10_share_chg_yoy",
    "ext_alt_hs300_idio_vol_20d_low",
    "ext_alt_hs300_idio_vol_40d_low",
    "ext_alt_hs300_idio_vol_60d_low",
    "ext_alt_hs300_lhb_event_count_20d_low",
    "ext_alt_hs300_lhb_inst_net_buy_ratio_20d",
    "ext_alt_hs300_short_ratio_low",
    "ext_alt_hs300_vol_of_vol_20d_low",
    "ext_alt_hs300_vol_of_vol_60d_low",
)
R578_DIRECTIONS: dict[str, str] = {
    factor_id: ("low" if factor_id == "ext_alt_hs300_cs_spread_60d" else "high")
    for factor_id in R578_FACTORS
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


def _kline_tree_hash() -> str:
    if not KLINE_ROOT.is_dir():
        raise FileNotFoundError(KLINE_ROOT)
    digest = hashlib.sha256()
    paths = sorted(KLINE_ROOT.glob("date=*/part.parquet"))
    if not paths:
        raise FileNotFoundError(KLINE_ROOT)
    for path in paths:
        digest.update(path.relative_to(DATA).as_posix().encode("utf-8"))
        digest.update(b"\0")
        with path.open("rb") as stream:
            while chunk := stream.read(1024 * 1024):
                digest.update(chunk)
        digest.update(b"\0")
    return digest.hexdigest()


def _input_paths() -> dict[str, Path]:
    return {
        "cash_flow": CASH_FLOW,
        "balance_sheet": BALANCE_SHEET,
        "metrics": METRICS,
        "membership": MEMBERSHIP,
        "industry": INDUSTRY,
    }


def scientific_design() -> dict[str, Any]:
    return {
        "question": (
            "Do the three R604 residual cash-flow composition / valuation factors "
            "carry stable, incremental cross-sectional information on the r526 PIT "
            "HS300 panel after the R578 factor library has been exhausted?"
        ),
        "hypothesis": (
            "At least one of cash_flow_mix, financing_flow_share_low and "
            "ocfps_yield_ttm clears the frozen coverage, training-IC, validation, "
            "incremental, correlation and BH gates. This is a statistical screen "
            "only; no portfolio path is produced."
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
            "forward_return": "add_forward_return_label(horizon=5, price_column='close')",
            "forward_return_label": "forward_return_5d",
        },
        "baseline": {
            "name": "stable7 rank-percentile composite from R547",
            "members": [row["family_id"] for row in STABLE7],
            "incremental_weight": INCREMENTAL_WEIGHT,
            "incremental_rule": (
                "candidate percentile is blended with the stable7 percentile as "
                "0.8 * stable7 + 0.2 * candidate; incremental IC is the daily "
                "combined-vs-base IC difference"
            ),
        },
        "gates": {
            "coverage_min": MINIMUM_COVERAGE,
            "valid_dates_min": MINIMUM_VALID_DATES,
            "median_cross_section_min": MINIMUM_CROSS_SECTION,
            "train_ic_min": MINIMUM_TRAIN_IC,
            "train_nw20_one_sided_p_max": MAX_INCREMENTAL_P,
            "validation_ic_positive": True,
            "validation_same_sign": True,
            "incremental_train_positive": True,
            "incremental_nw_p_max": MAX_INCREMENTAL_P,
            "fdr_q_max": MAX_FDR_Q,
            "max_corr_r578_13": MAX_CORRELATION,
            "max_corr_stable7": MAX_CORRELATION,
            "neutral_train_positive": True,
            "neutral_validation_positive": True,
            "recent_policy": "report_only_not_used_for_selection",
        },
        "statistical_method": {
            "ic": "daily cross-sectional Spearman rank IC, direction already applied",
            "ic_nw_lag": NW_LAG_IC,
            "ic_p_value": "one-sided upper-tail p for directional IC > 0",
            "incremental_nw_lag": NW_LAG_INCREMENTAL,
            "incremental_p_value": "two-sided normal p from R575/R581 _delta_summary",
            "bh_family": list(CANDIDATES),
            "bh_tests": 3,
            "bh_p_value": "train incremental NW5 p",
            "raw_bh_p_value": "train NW20 one-sided IC p (reported, not selection gate)",
            "permutation": "not_applicable_no_permutation",
            "seed": None,
        },
        "source_columns": {
            "cash_flow": {
                "net_operating_cash_flow": "net_operating_cash_flow",
                "net_investing_cash_flow": "net_investing_cash_flow",
                "net_financing_cash_flow": "net_financing_cash_flow",
            },
            "balance_sheet": {"total_assets": "total_assets"},
            "metrics": {"operating_cash_per_share": "operating_cash_per_share"},
            "kline": {"raw_close": "raw_close", "close": "close"},
        },
        "data_integrity": {
            "dropped_partitions": list(DROPPED_PARTITIONS),
            "full_market_snapshot_dates": list(FULL_MARKET_SNAPSHOT_DATES),
            "snapshot_handling": (
                "full-market snapshots are retained as real trading days but "
                "inner-joined row-wise to the r526 PIT snapshot for the same date"
            ),
            "maximum_evaluation_cross_section": 300,
        },
        "coverage_notes": {
            "cash_flow_mix": 0.9848,
            "financing_flow_share_low": 0.9848,
            "ocfps_yield_ttm": 0.8251,
            "note": (
                "Expected coverages are copied from the R604 feasibility note. "
                "Actual coverage is measured on the 2022-05-05..2026-11-05 r526 "
                "evaluation panel and reported against these values."
            ),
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
                "reason": "Candidate formulas and directions are frozen before evaluation",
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
        raise FileExistsError(f"R604 preregistration already exists: {PREREG}")
    design = scientific_design()
    input_hashes = {name: sha256(path) for name, path in _input_paths().items()}
    input_hashes["kline_tree"] = _kline_tree_hash()
    contract_execution = {
        key: design["execution"][key]
        for key in (
            "matching",
            "cost_multiplier",
            "leverage",
            "max_exposure_pct",
        )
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
        "data_source": "project_data_with_r526_pit_membership",
        "input_hashes": input_hashes,
        "parameters": design,
        "sample": design["windows"],
        "execution": contract_execution,
        "gates": design["gates"],
        "falsification_checks": [
            "selection_uses_training_and_validation_only",
            "recent_not_used_for_selection",
            "directions_frozen_before_evaluation",
            "candidate_formulas_frozen_before_evaluation",
            "winsorization_and_null_rules_frozen_before_evaluation",
            "non_trading_day_partition_dropped_before_labels",
            "full_market_snapshots_universe_normalised",
            "no_portfolio_return_claim",
            "bh_family_is_exactly_three_candidates",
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
        raise RuntimeError("R604 runner hash no longer matches preregistration")
    for name, path in _input_paths().items():
        if sha256(path) != prereg["input_hashes"].get(name):
            raise RuntimeError(f"R604 input changed: {name}")
    if _kline_tree_hash() != prereg["input_hashes"].get("kline_tree"):
        raise RuntimeError("R604 kline tree changed")
    if set(prereg["parameters"]["candidates"]) != set(CANDIDATES):
        raise RuntimeError("R604 candidate set changed")
    if prereg["parameters"]["candidate_specs"] != CANDIDATE_SPECS:
        raise RuntimeError("R604 candidate definitions changed")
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
        raise RuntimeError("R604 dropped partition is missing from the price store")
    return keep


def build_price_panel(membership: pl.DataFrame) -> tuple[pl.DataFrame, dict[str, Any]]:
    """Clean price panel with forward labels, size proxy and PIT industry."""
    paths = _partition_paths()
    prices = (
        pl.scan_parquet([str(path) for path in paths], extra_columns="ignore")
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
        raise RuntimeError("R604 price panel has duplicate symbol/date rows")

    prices = prices.with_columns(
        pl.when((pl.col("turnover_rate") > 0) & (pl.col("volume") > 0))
        .then((pl.col("close") * pl.col("volume") / pl.col("turnover_rate")).log())
        .otherwise(None)
        .alias("log_float_mv")
    )

    r530 = _load_module("research_r530_unified_factor_library_mc")
    industry = r530.load_pit_industry(ROOT)
    prices = r530.map_industry_asof(prices, industry).sort(["symbol", "date"])

    prices = add_forward_return_label(
        prices,
        horizon=HORIZON,
        price_column="close",
        label_column="forward_return_5d",
        label_end_column="label_end",
    ).drop("label_end")

    panel = prices.join(membership, on=["symbol", "date"], how="inner").sort(
        ["date", "symbol"]
    )
    widths = panel.group_by("date").len()["len"]
    if widths.len() == 0:
        raise RuntimeError("R604 evaluation panel is empty")
    if int(widths.max()) > 300:
        raise RuntimeError(f"R604 daily cross-section exceeds 300 rows: {int(widths.max())}")

    snapshot_widths = (
        panel.filter(pl.col("date").is_in(snapshot_dates))
        .group_by("date")
        .len()
        .sort("date")
    )
    evidence = {
        "price_rows_after_universe_normalisation": prices.height,
        "evaluation_rows": panel.height,
        "evaluation_dates": int(panel["date"].n_unique()),
        "evaluation_symbols": int(panel["symbol"].n_unique()),
        "snapshot_cross_sections_after_normalisation": {
            row["date"].isoformat(): int(row["len"]) for row in snapshot_widths.to_dicts()
        },
        "dropped_partitions": list(DROPPED_PARTITIONS),
        "full_market_snapshot_dates": list(FULL_MARKET_SNAPSHOT_DATES),
    }
    return panel, evidence


def _load_fin_table(path: Path, table: str, columns: list[str]) -> pl.DataFrame:
    frame = pl.read_parquet(path)
    required = {"symbol", "period_end", "announce_date", *columns}
    missing = required - set(frame.columns)
    if missing:
        raise RuntimeError(f"R604 {table} missing columns: {sorted(missing)}")
    selected = frame.select(
        [
            pl.col("symbol").cast(pl.String),
            pl.col("period_end"),
            pl.col("announce_date"),
            *[pl.col(column).cast(pl.Float64) for column in columns],
        ]
    )
    selected = selected.filter(
        pl.col("symbol").is_not_null()
        & pl.col("period_end").is_not_null()
        & pl.col("announce_date").is_not_null()
    )
    selected = selected.with_columns(
        pl.col("period_end").cast(pl.Utf8).str.slice(0, 10).str.to_date(),
        pl.col("announce_date")
        .cast(pl.Utf8)
        .str.slice(0, 10)
        .str.to_date()
        .alias("_raw_announce"),
    )
    selected = selected.with_columns(
        _pit_expr("_raw_announce").alias("_effective")
    ).drop("_raw_announce")
    return (
        selected.sort(["symbol", "period_end", "announce_date"])
        .unique(subset=["symbol", "period_end"], keep="last", maintain_order=True)
        .sort(["symbol", "period_end"])
    )


def _add_ttm(frame: pl.DataFrame, columns: list[str]) -> pl.DataFrame:
    """Add single-quarter flows, 4-quarter TTM sums and TTM effective dates."""
    frame = frame.with_columns(
        (pl.col("period_end").dt.year() * 4 + pl.col("period_end").dt.quarter()).alias(
            "_period_index"
        )
    )
    frame = frame.with_columns(
        [_quarterly_flow(column).alias(f"_q_{column}") for column in columns]
    )
    expressions: list[pl.Expr] = []
    for column in columns:
        quarterly = pl.col(f"_q_{column}")
        valid = (
            quarterly.is_not_null().cast(pl.Int32).rolling_sum(4, min_samples=4).over("symbol")
            == 4
        ) & (
            (
                pl.col("_period_index")
                - pl.col("_period_index").shift(4).over("symbol")
            )
            == 4
        )
        expressions.extend(
            [
                pl.when(valid)
                .then(quarterly.rolling_sum(4, min_samples=4).over("symbol"))
                .otherwise(None)
                .alias(f"_ttm_{column}"),
                pl.when(valid)
                .then(pl.col("_effective").rolling_max(4, min_samples=4).over("symbol"))
                .otherwise(None)
                .alias(f"_eff_ttm_{column}"),
            ]
        )
    return frame.with_columns(expressions)


def _attach_asof(
    panel: pl.DataFrame,
    frame: pl.DataFrame,
    value_column: str,
    effective_column: str,
    output_column: str,
) -> pl.DataFrame:
    right = (
        frame.filter(
            pl.col(value_column).is_not_null() & pl.col(effective_column).is_not_null()
        )
        .select(
            [
                "symbol",
                pl.col(effective_column).alias("_effective"),
                pl.col(value_column).alias("_value"),
            ]
        )
        .sort(["symbol", "_effective"])
        .unique(subset=["symbol", "_effective"], keep="last", maintain_order=True)
        .sort(["symbol", "_effective"])
    )
    joined = panel.join_asof(
        right,
        left_on="date",
        right_on="_effective",
        by="symbol",
        strategy="backward",
        check_sortedness=False,
    )
    return joined.with_columns(
        pl.when(pl.col("date") > pl.col("_effective"))
        .then(pl.col("_value"))
        .otherwise(None)
        .alias(output_column)
    ).drop("_effective", "_value")


def _winsorize(frame: pl.DataFrame, column: str) -> pl.DataFrame:
    lower = pl.col(column).quantile(0.01).over("date")
    upper = pl.col(column).quantile(0.99).over("date")
    return frame.with_columns(
        pl.when(pl.col(column).is_not_null() & (upper > lower))
        .then(pl.min_horizontal(pl.max_horizontal(pl.col(column), lower), upper))
        .otherwise(pl.col(column))
        .alias(column)
    )


def _load_period_factors(symbols: list[str]) -> tuple[pl.DataFrame, pl.DataFrame, dict[str, str]]:
    cash = _load_fin_table(
        CASH_FLOW,
        "cash_flow",
        [
            "net_operating_cash_flow",
            "net_investing_cash_flow",
            "net_financing_cash_flow",
        ],
    ).filter(pl.col("symbol").is_in(symbols))
    balance = _load_fin_table(BALANCE_SHEET, "balance_sheet", ["total_assets"]).filter(
        pl.col("symbol").is_in(symbols)
    )
    metrics = _load_fin_table(
        METRICS, "metrics", ["operating_cash_per_share"]
    ).filter(pl.col("symbol").is_in(symbols))

    cash = _add_ttm(
        cash,
        [
            "net_operating_cash_flow",
            "net_investing_cash_flow",
            "net_financing_cash_flow",
        ],
    )
    metrics = _add_ttm(metrics, ["operating_cash_per_share"])
    balance = balance.rename({"_effective": "_eff_balance"})

    period = cash.select(
        [
            "symbol",
            "period_end",
            "_eff_ttm_net_operating_cash_flow",
            "_eff_ttm_net_investing_cash_flow",
            "_eff_ttm_net_financing_cash_flow",
            "_ttm_net_operating_cash_flow",
            "_ttm_net_investing_cash_flow",
            "_ttm_net_financing_cash_flow",
        ]
    ).join(
        balance.select(["symbol", "period_end", "_eff_balance", "total_assets"]),
        on=["symbol", "period_end"],
        how="left",
    )
    period = period.with_columns(
        (
            pl.col("_ttm_net_operating_cash_flow").abs()
            + pl.col("_ttm_net_investing_cash_flow").abs()
            + pl.col("_ttm_net_financing_cash_flow").abs()
        ).alias("_gross_abs_sum"),
        pl.max_horizontal(
            "_eff_ttm_net_operating_cash_flow",
            "_eff_ttm_net_investing_cash_flow",
            "_eff_ttm_net_financing_cash_flow",
            "_eff_balance",
        ).alias("_cash_effective"),
    )
    valid_gross = (pl.col("total_assets") > 0) & (
        pl.col("_gross_abs_sum") >= 0.01 * pl.col("total_assets")
    )
    period = period.with_columns(
        pl.when(valid_gross)
        .then(pl.col("_ttm_net_operating_cash_flow") / pl.col("_gross_abs_sum"))
        .otherwise(None)
        .alias("cf_r604_cash_flow_mix"),
        pl.when(valid_gross)
        .then(pl.col("_ttm_net_financing_cash_flow").abs() / pl.col("_gross_abs_sum"))
        .otherwise(None)
        .alias("cf_r604_financing_flow_share_low"),
    )

    metrics = metrics.select(
        [
            "symbol",
            "period_end",
            "_eff_ttm_operating_cash_per_share",
            "_ttm_operating_cash_per_share",
        ]
    )
    mapping = {
        "net_operating_cash_flow": "net_operating_cash_flow",
        "net_investing_cash_flow": "net_investing_cash_flow",
        "net_financing_cash_flow": "net_financing_cash_flow",
    }
    return period, metrics, mapping


def _percentile_expr(column: str, direction: str) -> pl.Expr:
    denominator = pl.col(column).is_not_null().sum().over("date")
    percentile = pl.col(column).rank("average").over("date") / denominator
    if direction == "low":
        percentile = 1.0 - percentile
    return pl.when(denominator > 0).then(percentile).otherwise(None)


def build_factor_panel(panel: pl.DataFrame, membership: pl.DataFrame) -> pl.DataFrame:
    symbols = sorted(membership["symbol"].unique().to_list())
    period, metrics, _mapping = _load_period_factors(symbols)

    frame = _attach_asof(
        panel, period, "cf_r604_cash_flow_mix", "_cash_effective", "cf_r604_cash_flow_mix"
    )
    frame = _attach_asof(
        frame,
        period,
        "cf_r604_financing_flow_share_low",
        "_cash_effective",
        "cf_r604_financing_flow_share_low",
    )
    frame = _attach_asof(
        frame,
        metrics,
        "_ttm_operating_cash_per_share",
        "_eff_ttm_operating_cash_per_share",
        "_ttm_operating_cash_per_share",
    )
    frame = frame.with_columns(
        pl.when((pl.col("raw_close") > 0) & pl.col("_ttm_operating_cash_per_share").is_not_null())
        .then(pl.col("_ttm_operating_cash_per_share") / pl.col("raw_close"))
        .otherwise(None)
        .alias("cf_r604_ocfps_yield_ttm")
    ).drop("_ttm_operating_cash_per_share")

    for column in CANDIDATES:
        frame = _winsorize(frame, column)

    ext_map = {
        factor_id: factor_id.removeprefix("ext_alt_hs300_") for factor_id in R578_FACTORS
    }
    ext = load_existing_ext_factors(DATA, ext_map)
    frame = frame.join(ext, on=["symbol", "date"], how="left")
    for factor_id in R578_FACTORS:
        direction = R578_DIRECTIONS[factor_id]
        frame = frame.with_columns(
            _percentile_expr(factor_id, direction).alias(f"_r578_pct_{factor_id}")
        )
    pct_columns = [f"_r578_pct_{factor_id}" for factor_id in R578_FACTORS]
    frame = frame.with_columns(
        (
            pl.sum_horizontal([pl.col(column).fill_null(0.0) for column in pct_columns])
            / pl.sum_horizontal(
                [pl.col(column).is_not_null().cast(pl.Float64) for column in pct_columns]
            )
        ).alias("_r578_pct_composite")
    )
    return frame.filter((pl.col("date") >= START) & (pl.col("date") <= END)).sort(
        ["date", "symbol"]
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
    if nw_t is None:
        result["p_value_one_sided"] = None
    else:
        # Upper-tail p for directional IC > 0.  erfc(-x) > 1 is allowed and
        # yields a p above 0.5 for negative t, exactly as a one-sided test should.
        result["p_value_one_sided"] = round(
            0.5 * math.erfc(float(nw_t) / math.sqrt(2.0)), 8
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


def _coverage(panel: pl.DataFrame, factor_id: str) -> dict[str, Any]:
    valid = panel.filter(
        pl.col(factor_id).is_not_null() & pl.col(factor_id).is_finite()
    )
    widths = valid.group_by("date").len().sort("date")["len"]
    return {
        "rows": panel.height,
        "valid_factor_rows": valid.height,
        "factor_non_null_ratio": round(valid.height / panel.height, 6) if panel.height else 0.0,
        "valid_dates": widths.len(),
        "minimum_cross_section": int(widths.min()) if widths.len() else 0,
        "median_cross_section": round(float(widths.median()), 3) if widths.len() else 0.0,
        "maximum_cross_section": int(widths.max()) if widths.len() else 0,
        "first_valid_date": str(valid["date"].min()) if valid.height else None,
        "last_valid_date": str(valid["date"].max()) if valid.height else None,
    }


def _candidate_panel(
    panel: pl.DataFrame, factor_id: str, direction: str
) -> pl.DataFrame:
    denominator = pl.col(factor_id).is_not_null().sum().over("date")
    score = (
        -pl.col(factor_id)
        if direction == "low"
        else pl.col(factor_id)
    )
    return (
        panel.select(
            "symbol",
            "date",
            "forward_return_5d",
            "industry_l1",
            "log_float_mv",
            pl.col(factor_id).alias("_candidate_score"),
            pl.when(denominator > 0)
            .then(score.rank("average").over("date") / denominator)
            .otherwise(None)
            .alias("_candidate_pct"),
        )
        .filter(
            pl.col("_candidate_score").is_not_null()
            & pl.col("_candidate_score").is_finite()
        )
    )


def _mean_abs_corr(
    frame: pl.DataFrame,
    left: str,
    right: str,
    *,
    minimum_symbols: int = MINIMUM_CROSS_SECTION,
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
            (pl.col("n") >= minimum_symbols)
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


def _evaluate_candidate(
    factor_id: str,
    base: pl.DataFrame,
    panel: pl.DataFrame,
) -> dict[str, Any]:
    spec = CANDIDATE_SPECS[factor_id]
    candidate = _candidate_panel(panel, factor_id, spec["direction"])
    directional_ic = calculate_rank_ic(
        candidate,
        "_candidate_pct",
        "forward_return_5d",
        minimum=MINIMUM_CROSS_SECTION,
    )
    if directional_ic.is_empty():
        raise RuntimeError(f"R604 candidate has no rank IC: {factor_id}")

    neutralized = industry_size_neutral_score(
        candidate,
        score_column="_candidate_pct",
        industry_column="industry_l1",
        size_column="log_float_mv",
        output_column="_candidate_neutral",
        minimum_cross_section=MINIMUM_CROSS_SECTION,
    )
    neutral_ic = calculate_rank_ic(
        neutralized,
        "_candidate_neutral",
        "forward_return_5d",
        minimum=MINIMUM_CROSS_SECTION,
    )

    work = base.join(
        candidate.select(
            "symbol",
            "date",
            "forward_return_5d",
            pl.col("_candidate_pct").alias("_candidate_pct"),
        ),
        on=["symbol", "date"],
        how="inner",
    )
    r578_pct_columns = [
        column for column in panel.columns if column.startswith("_r578_pct_")
    ]
    if r578_pct_columns:
        work = work.join(
            panel.select(["symbol", "date", *r578_pct_columns]),
            on=["symbol", "date"],
            how="left",
        )
    work = work.sort(["date", "symbol"])
    if work.is_empty():
        raise RuntimeError(f"R604 candidate has no overlap with stable7: {factor_id}")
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

    stable_corr_abs, stable_corr_signed, stable_corr_dates = _mean_abs_corr(
        work, "_base_pct", "_candidate_pct"
    )
    r578_corrs = []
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
    composite_corr_abs, composite_corr_signed, composite_corr_dates = _mean_abs_corr(
        work, "_candidate_pct", "_r578_pct_composite"
    ) if "_r578_pct_composite" in work.columns else (None, None, 0)

    raw = {
        "train": _ic_summary(directional_ic, START, TRAIN_END),
        "validation": _ic_summary(directional_ic, VALIDATION_START, VALIDATION_END),
        "recent": _ic_summary(directional_ic, RECENT_START, END),
        "full": _ic_summary(directional_ic, START, END),
    }
    neutral = {
        "train": _ic_summary(neutral_ic, START, TRAIN_END),
        "validation": _ic_summary(neutral_ic, VALIDATION_START, VALIDATION_END),
        "recent": _ic_summary(neutral_ic, RECENT_START, END),
        "full": _ic_summary(neutral_ic, START, END),
    }
    incremental = {
        "train": _delta_summary(paired, START, TRAIN_END),
        "validation": _delta_summary(paired, VALIDATION_START, VALIDATION_END),
        "recent": _delta_summary(paired, RECENT_START, END),
        "full": _delta_summary(paired, START, END),
    }
    effective = work.group_by("date").len()["len"]
    return {
        "factor_id": factor_id,
        "label": spec["label"],
        "direction": spec["direction"],
        "formula": spec["formula"],
        "null_rule": spec["null_rule"],
        "winsorize": spec["winsorize"],
        "coverage": _coverage(panel, factor_id),
        "raw_ic": raw,
        "neutralized_ic": neutral,
        "incremental": incremental,
        "train_ic": raw["train"].get("directional_ic"),
        "validation_ic": raw["validation"].get("directional_ic"),
        "recent_ic": raw["recent"].get("directional_ic"),
        "full_ic": raw["full"].get("directional_ic"),
        "train_nw20_one_sided_p": raw["train"].get("p_value_one_sided"),
        "validation_nw20_one_sided_p": raw["validation"].get("p_value_one_sided"),
        "neutral_train_ic": neutral["train"].get("directional_ic"),
        "neutral_validation_ic": neutral["validation"].get("directional_ic"),
        "correlation_to_stable7": stable_corr_abs,
        "correlation_to_stable7_signed": stable_corr_signed,
        "stable7_corr_dates": stable_corr_dates,
        "correlation_to_r578_13_max": (
            r578_corrs[0]["mean_abs_corr"] if r578_corrs else None
        ),
        "correlation_to_r578_13_top": r578_corrs[:5],
        "correlation_to_r578_composite": composite_corr_abs,
        "correlation_to_r578_composite_signed": composite_corr_signed,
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
    raw_p = [
        (rows[factor_id].get("raw_ic", {}).get("train") or {}).get("p_value_one_sided")
        for factor_id in ids
    ]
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
    train_inc = incremental.get("train") or {}
    checks = {
        "coverage_ge_0_75": float(coverage.get("factor_non_null_ratio") or 0.0)
        >= MINIMUM_COVERAGE,
        "valid_dates_ge_500": int(coverage.get("valid_dates") or 0)
        >= MINIMUM_VALID_DATES,
        "median_cross_section_ge_30": float(
            coverage.get("median_cross_section") or 0.0
        )
        >= MINIMUM_CROSS_SECTION,
        "train_ic_ge_0_005": float(candidate.get("train_ic") or 0.0)
        >= MINIMUM_TRAIN_IC,
        "train_nw20_one_sided_p_le_0_20": (
            candidate.get("train_nw20_one_sided_p") is not None
            and float(candidate["train_nw20_one_sided_p"]) <= MAX_INCREMENTAL_P
        ),
        "validation_ic_positive": float(candidate.get("validation_ic") or 0.0) > 0.0,
        "incremental_train_positive": float(
            train_inc.get("directional_delta") or 0.0
        )
        > 0.0,
        "incremental_nw_p_le_0_20": (
            train_inc.get("p_value") is not None
            and float(train_inc["p_value"]) <= MAX_INCREMENTAL_P
        ),
        "fdr_q_le_0_20": (
            candidate.get("q_value") is not None
            and float(candidate["q_value"]) <= MAX_FDR_Q
        ),
        "r578_corr_le_0_85": (
            candidate.get("correlation_to_r578_13_max") is None
            or float(candidate["correlation_to_r578_13_max"]) <= MAX_CORRELATION
        ),
        "stable7_corr_le_0_85": (
            candidate.get("correlation_to_stable7") is None
            or float(candidate["correlation_to_stable7"]) <= MAX_CORRELATION
        ),
        "neutral_train_ic_positive": float(candidate.get("neutral_train_ic") or 0.0)
        > 0.0,
        "neutral_validation_ic_positive": float(
            candidate.get("neutral_validation_ic") or 0.0
        )
        > 0.0,
    }
    diagnostics = {
        "recent_ic_positive": float(candidate.get("recent_ic") or 0.0) > 0.0,
        "recent_incremental_positive": float(
            (incremental.get("recent") or {}).get("directional_delta") or 0.0
        )
        > 0.0,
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
    candidate_rows: dict[str, dict[str, Any]],
    panel_evidence: dict[str, Any],
) -> dict[str, Any]:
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
    rejected = sorted(
        factor_id for factor_id in candidate_rows if factor_id not in set(finalists)
    )
    base_coverage = _coverage(base.with_columns(pl.col("_base_pct").alias("_base_valid")), "_base_valid")
    receipt = build_standard_validation_receipt(
        {"status": "not_applicable", "reason": "Statistical factor screen produces no portfolio path"},
        {"status": "not_applicable", "reason": "Candidate formulas and directions are frozen before evaluation"},
        artifacts=[],
    )
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"R604 standard validation failed: {checked['errors']}")

    coverage_vs_notes = {}
    for factor_id, row in candidate_rows.items():
        expected = CANDIDATE_SPECS[factor_id]["notes_expected_coverage"]
        actual = row["coverage"]["factor_non_null_ratio"]
        coverage_vs_notes[factor_id] = {
            "notes_expected": expected,
            "actual": actual,
            "delta": round(float(actual) - float(expected), 6),
        }

    if finalists:
        conclusion = "admitted_for_research"
    elif data_gaps and len(data_gaps) == len(candidate_rows):
        conclusion = "data_gap"
    else:
        conclusion = "rejected"

    known_limits = [
        "R604 is a statistical factor screen, not a portfolio return, drawdown, Sharpe or trading conclusion.",
        "The statistical_screen contract can only return admitted_for_research/rejected/data_gap; the research upper bound is watch_only and portfolio validation requires an independent round.",
        "Financial statements are current snapshots with restatement risk; announce_date is normalised by the project statutory-deadline fallback and strict T+1 gate.",
        "r526 membership and industry are reconstructed research inputs, not provider publication vintages.",
        "The evaluation cross-section contains 422 symbols with clean K-line history out of 460 r526 ever-members; survivorship remains explicit.",
        "The 2022 warm-up period has lower financial coverage for OCFPS and is reported rather than backfilled.",
        "No active version, orders, paper target, leverage or production configuration is produced.",
    ]
    negative_knowledge = []
    for factor_id in rejected:
        failed = [
            key
            for key, passed in candidate_rows[factor_id]["gate"]["selection_checks"].items()
            if not passed
        ]
        negative_knowledge.append(
            f"{factor_id}: " + (", ".join(failed) if failed else "rejected by data gap")
        )
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "design": scientific_design(),
        "inputs": panel_evidence,
        "baseline": {
            "members": [row["family_id"] for row in STABLE7],
            "parameters": STABLE7,
            "coverage": base_coverage,
            "dataset_rows": base.height,
        },
        "candidates": candidate_rows,
        "finalists": finalists,
        "data_gaps": data_gaps,
        "rejected": rejected,
        "coverage_vs_notes": coverage_vs_notes,
        "standard_validation": receipt,
        "conclusion": conclusion,
        "known_limits": known_limits,
        "negative_knowledge": negative_knowledge,
        "output_policy": scientific_design()["output_policy"],
    }


def render_markdown(payload: dict[str, Any]) -> str:
    lines = [
        "# R604 现金流构成新因子家族统计筛查",
        "",
        "> 这是项目数据上的统计筛选，不是组合收益或交易结论。finalists 只代表可以进入后续独立轮次的候选线索。",
        "> R604 按 R604 可行性预研笔记冻结的 3 个候选、5 日主口径、stable7 80/20 增量口径和 BH family 执行。",
        "",
        "## 基线与数据完整性",
        "",
        f"- stable7：{', '.join(f'`{item}`' for item in payload['baseline']['members'])}",
        f"- 基线覆盖行：{payload['baseline']['coverage']['valid_factor_rows']:,}",
        f"- 价格 panel：{payload['inputs']['evaluation_rows']:,} 行 / {payload['inputs']['evaluation_dates']:,} 个交易日 / {payload['inputs']['evaluation_symbols']} 个 symbol；因 159/460 个历史成员缺少干净价格历史，因子评估 panel 为 {payload['inputs'].get('factor_panel_rows', 0):,} 行 / {payload['inputs'].get('factor_panel_dates', 0):,} 个交易日 / {payload['inputs'].get('factor_panel_symbols', 0)} 个 symbol",
        f"- 最终结论：`{payload['conclusion']}`",
        "",
        "## 候选结果",
        "",
        "| 候选 | 覆盖 | valid dates | 中位横截面 | train IC | train NW20 单侧 p | validation IC | recent IC | 增量 IC | 增量 p | q | 原始 q | R578-13 最大相关 | stable7 相关 | 中性 train IC | 中性 validation IC | 筛选 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for factor_id, row in sorted(payload["candidates"].items()):
        cov = row["coverage"]
        raw = row["raw_ic"]
        inc = row["incremental"]["train"]
        neutral = row["neutralized_ic"]
        lines.append(
            f"| `{factor_id}` | {cov['factor_non_null_ratio']:.2%} | {cov['valid_dates']} "
            f"| {cov['median_cross_section']} | {raw['train'].get('directional_ic')} "
            f"| {raw['train'].get('p_value_one_sided')} | {raw['validation'].get('directional_ic')} "
            f"| {raw['recent'].get('directional_ic')} | {inc.get('directional_delta')} "
            f"| {inc.get('p_value')} | {row.get('q_value')} | {row.get('raw_q_value')} "
            f"| {row.get('correlation_to_r578_13_max')} | {row.get('correlation_to_stable7')} "
            f"| {neutral['train'].get('directional_ic')} | {neutral['validation'].get('directional_ic')} "
            f"| {'PASS' if row['gate']['selection_pass'] else 'reject'} |"
        )
    lines += [
        "",
        "## 入选、数据缺口与负知识",
        "",
        f"- finalists：{', '.join(payload['finalists']) if payload['finalists'] else '无'}",
        f"- data gaps：{', '.join(payload['data_gaps']) if payload['data_gaps'] else '无'}",
        f"- rejected：{', '.join(payload['rejected']) if payload['rejected'] else '无'}",
        "",
        "### 覆盖率与 notes 预估的偏差",
        "",
        "| 候选 | notes 预估 | 实测 | 偏差 |",
        "| --- | ---: | ---: | ---: |",
    ]
    for factor_id, row in sorted(payload["coverage_vs_notes"].items()):
        lines.append(
            f"| `{factor_id}` | {row['notes_expected']:.4f} | {row['actual']:.4f} | {row['delta']:+.4f} |"
        )
    negative_lines = (
        [f"- {item}" for item in payload["negative_knowledge"]]
        if payload["negative_knowledge"]
        else ["- 无"]
    )
    lines += [
        "",
        "## 负知识",
        "",
        *negative_lines,
        "",
        "## 边界",
        "",
        *[f"- {item}" for item in payload["known_limits"]],
        "",
        "## 结论上限",
        "",
        "- R604 是 statistical_screen；即使结果通过，也只能进入后续独立轮次，不能直接组合、下单或生产启用。",
        "- `active_version=null`，不生成订单、纸面目标或生产配置。",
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
                "rejected": payload["rejected"],
                "data_gaps": payload["data_gaps"],
                "selection_uses_recent": False,
                "orientation_uses_validation": False,
                "research_gate_conclusion": payload["conclusion"],
            },
            "metrics": payload,
            "source_result_hashes": [],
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
        operation="r604_cash_flow_composition_screen_published",
    ).__dict__


def run_study(root: Path) -> dict[str, Any]:
    _verify_binding(root)
    membership = _load_membership(root)
    panel, panel_evidence = build_price_panel(membership)
    factor_panel = build_factor_panel(panel, membership)
    panel_evidence = dict(panel_evidence)
    panel_evidence["factor_panel_rows"] = factor_panel.height
    panel_evidence["factor_panel_dates"] = int(factor_panel["date"].n_unique())
    panel_evidence["factor_panel_symbols"] = int(factor_panel["symbol"].n_unique())
    base = _build_base(root, membership, factor_panel)
    candidate_rows = {
        factor_id: _evaluate_candidate(factor_id, base, factor_panel)
        for factor_id in CANDIDATES
    }
    return build_payload(
        base=base, candidate_rows=candidate_rows, panel_evidence=panel_evidence
    )


def _build_base(
    root: Path, membership: pl.DataFrame, factor_panel: pl.DataFrame
) -> pl.DataFrame:
    r575 = _load_module("research_r575_untapped_incremental_screen")
    r530 = _load_module("research_r530_unified_factor_library_mc")
    context = r530._load_context(root, membership)
    context.prices = factor_panel
    context.extended["prices"] = factor_panel
    core = r575._stable_core(root, context, membership)
    return core.with_columns(pl.col("factor_value").alias("_base_pct")).select(
        "symbol", "date", "_base_pct"
    )


def _coverage_only(root: Path) -> dict[str, Any]:
    membership = _load_membership(root)
    panel, evidence = build_price_panel(membership)
    factor_panel = build_factor_panel(panel, membership)
    return {
        "research_id": RESEARCH_ID,
        "inputs": evidence,
        "coverage": {factor_id: _coverage(factor_panel, factor_id) for factor_id in CANDIDATES},
        "coverage_vs_notes": {
            factor_id: {
                "notes_expected": CANDIDATE_SPECS[factor_id]["notes_expected_coverage"],
                "actual": _coverage(factor_panel, factor_id)["factor_non_null_ratio"],
                "delta": round(
                    _coverage(factor_panel, factor_id)["factor_non_null_ratio"]
                    - CANDIDATE_SPECS[factor_id]["notes_expected_coverage"],
                    6,
                ),
            }
            for factor_id in CANDIDATES
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--coverage-only", action="store_true")
    args = parser.parse_args()
    if args.freeze_preregistration:
        path = freeze_preregistration(ROOT)
        print(
            json.dumps(
                {
                    "preregistration": path.relative_to(ROOT).as_posix(),
                    "preregistration_sha256": verify_sidecar(path),
                },
                ensure_ascii=False,
            )
        )
        return 0
    if args.preflight:
        design = scientific_design()
        design["preregistration_sha256"] = verify_sidecar(PREREG)
        design["preregistration_bound"] = _verify_binding(ROOT)
        print(json.dumps(design, ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    if args.coverage_only:
        print(json.dumps(_coverage_only(ROOT), ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("R604 result already exists; refusing overwrite")
    payload = run_study(ROOT)
    published = publish_result(payload)
    print(
        json.dumps(
            {
                "research_id": RESEARCH_ID,
                "preregistration_sha256": verify_sidecar(PREREG),
                "result_sha256": published.get("result_sha256"),
                "markdown_sha256": published.get("markdown_sha256"),
                "ledger_record_id": published.get("ledger_record_id"),
                "conclusion": payload["conclusion"],
                "finalists": payload["finalists"],
                "rejected": payload["rejected"],
                "data_gaps": payload["data_gaps"],
                "coverage_vs_notes": payload["coverage_vs_notes"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
