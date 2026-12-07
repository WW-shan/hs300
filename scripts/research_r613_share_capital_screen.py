#!/usr/bin/env python3
"""R613-S: statistical screen of share-capital structure factors.

This runner implements the R613 design frozen in
``data/factor_research/research/notes/r613_share_capital_feasibility_2026-12-07.md``.

Scope:
* four pre-registered candidates: free-float ratio level, one-year change,
  20-day total-share dilution, and 20-day float-unlock excess;
* 5-day forward rank IC, stable7 80/20 incremental sleeve (R581/R604);
* train/validation selection, recent reported diagnostically only;
* no portfolio path, no active version, no orders.

Share-capital PIT construction:
* change_date = END_DATE;
* notice_date = NOTICE_DATE (missing / 1900-01-01 -> null);
* listing_date = LISTING_DATE (missing -> change_date);
* pit_date = max(change_date, notice_date, listing_date);
* usable only when trade_date > pit_date;
* records with missing notice_date are excluded from the PIT factor panel and
  are never replaced by change_date;
* same (symbol, pit_date) keeps the latest change_date.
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
RESEARCH_ID = "R613"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r613_share_capital_screen_preregistration.json"
)
RUNNER = "scripts/research_r613_share_capital_screen.py"

DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = RESEARCH / "r613_share_capital_screen_preregistration.json"
RESULT = RESEARCH / "r613_share_capital_screen_result.json"
MARKDOWN = RESEARCH / "r613_share_capital_screen_result.md"
MEMBERSHIP = RESEARCH / "r526_unified_pit_bundle_window" / "daily_snapshots.parquet"
INDUSTRY = RESEARCH / "r526_unified_pit_bundle_window" / "industry_history.parquet"
SHARE_EVENTS = DATA / "research" / "r613_share_history" / "share_events.parquet"
SHARE_QA = DATA / "research" / "r613_share_history" / "qa_report.json"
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
FFR_LOOKBACK = 252
EVENT_LOOKBACK = 20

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
    "sc613_ffr_low",
    "sc613_ffr_yoy_low",
    "sc613_dilution_20d_low",
    "sc613_unlock_excess_20d_low",
)

CANDIDATE_SPECS: dict[str, dict[str, Any]] = {
    "sc613_ffr_low": {
        "label": "流通比例水平（低流通盘溢价，低好）",
        "direction": "low",
        "formula": (
            "float_shares / total_shares; float_shares = UNLIMITED_SHARES, "
            "else LISTED_A_SHARES+B_FREE_SHARE+H_FREE_SHARE+OTHER_FREE_SHARES; "
            "FREE_SHARES is never used; 0 < ratio <= 1"
        ),
        "null_rule": "total_shares > 0 and 0 < float_shares <= total_shares",
        "winsorize": "cross-sectional 1%/99% by date",
    },
    "sc613_ffr_yoy_low": {
        "label": "流通比例一年变化（低好）",
        "direction": "low",
        "formula": "ffr_t - ffr_{t-252 trading days}; both values are PIT as-of",
        "null_rule": "both PIT values non-null; 252 panel trading days required",
        "winsorize": "cross-sectional 1%/99% by date",
    },
    "sc613_dilution_20d_low": {
        "label": "20 日总股本稀释（低好）",
        "direction": "low",
        "formula": "max(0, TOTAL_SHARES_t / TOTAL_SHARES_{t-20 trading days} - 1)",
        "null_rule": "both PIT values non-null; split/bonus windows nulled",
        "winsorize": "cross-sectional 1%/99% by date",
    },
    "sc613_unlock_excess_20d_low": {
        "label": "20 日解禁超额供给（低好）",
        "direction": "low",
        "formula": (
            "max(0, FLOAT_GROWTH_20d - max(0, TOTAL_GROWTH_20d)); "
            "FLOAT_GROWTH_20d = FLOAT_t / FLOAT_{t-20} - 1; "
            "TOTAL_GROWTH_20d = TOTAL_t / TOTAL_{t-20} - 1"
        ),
        "null_rule": "both PIT values non-null; split/bonus windows nulled",
        "winsorize": "cross-sectional 1%/99% by date",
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

SPLIT_REASON_REGEX = "送股|转增|拆股|股票拆分|红股|送转|股本拆细|拆细"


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
        "share_events": SHARE_EVENTS,
        "share_qa": SHARE_QA,
        "membership": MEMBERSHIP,
        "industry": INDUSTRY,
    }


def _pit_rules() -> dict[str, Any]:
    return {
        "change_date": "END_DATE",
        "notice_date": "NOTICE_DATE; missing or 1900-01-01 => null",
        "listing_date": "LISTING_DATE; missing => change_date",
        "pit_date": "max(change_date, notice_date, listing_date_fallback_change_date)",
        "usable_date": "pit_date + 1 natural day; panel requires trade_date > pit_date",
        "dedupe": "same (symbol, pit_date) keeps latest change_date with deterministic tie-break",
        "missing_notice": "record excluded from PIT factors; never substitute change_date",
        "split_events": "event factors null when a split/bonus event becomes PIT-visible inside the 20d window",
    }


def scientific_design() -> dict[str, Any]:
    return {
        "question": (
            "Do share-capital structure factors built from Eastmoney's raw "
            "RPT_F10_EH_EQUITY history carry stable, incremental cross-sectional "
            "information on the R526 PIT HS300 panel over 2022-05-05..2026-11-05?"
        ),
        "hypothesis": (
            "At least one of free-float ratio level, one-year free-float ratio "
            "change, 20-day total-share dilution, and 20-day float-unlock excess "
            "clears the frozen coverage, IC, validation, incremental, BH and "
            "stable7-correlation gates. This is a statistical screen only; no "
            "portfolio path is produced."
        ),
        "candidates": list(CANDIDATES),
        "candidate_specs": CANDIDATE_SPECS,
        "pit_rules": _pit_rules(),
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
            "train_ic_positive": True,
            "train_ic_min_notes": MINIMUM_TRAIN_IC,
            "validation_ic_positive": True,
            "incremental_train_positive": True,
            "incremental_nw_p_max": MAX_INCREMENTAL_P,
            "fdr_q_max": MAX_FDR_Q,
            "stable7_corr_max": MAX_CORRELATION,
            "source_symbol_coverage_min": 0.95,
            "pit_violations": 0,
        },
        "statistical_method": {
            "ic": "daily cross-sectional Spearman rank IC, direction already applied",
            "ic_nw_lag": NW_LAG_IC,
            "ic_p_value": "one-sided upper-tail p for directional IC > 0",
            "incremental_nw_lag": NW_LAG_INCREMENTAL,
            "incremental_p_value": "two-sided normal p from R575/R581-style daily incremental IC series",
            "bh_family": list(CANDIDATES),
            "bh_tests": len(CANDIDATES),
            "bh_p_value": "train incremental NW5 p",
            "winsorize": "cross-sectional 1%/99% by date",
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
        raise FileExistsError(f"R613 preregistration already exists: {PREREG}")
    if not SHARE_QA.is_file():
        raise FileNotFoundError(SHARE_QA)
    qa = json.loads(SHARE_QA.read_text(encoding="utf-8"))
    if qa.get("status") != "passed":
        raise RuntimeError("R613-D QA gate failed; refusing to freeze R613-S")
    qa_share_hash = (qa.get("inputs") or {}).get("share_events", {}).get("sha256")
    actual_share_hash = sha256(SHARE_EVENTS)
    if qa_share_hash != actual_share_hash:
        raise RuntimeError("R613-D qa_report share_events hash mismatch")

    design = scientific_design()
    input_hashes = {name: sha256(path) for name, path in _input_paths().items()}
    input_hashes["kline_tree"] = _kline_tree_hash()
    contract_execution = {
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
        "data_source": "eastmoney_RPT_F10_EH_EQUITY_research_cache_plus_r526_pit",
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
            "pit_rules_frozen_before_evaluation",
            "missing_notice_never_replaced_by_change_date",
            "split_bonus_event_windows_nulled",
            "single_share_source_eastmoney",
            "non_trading_day_partition_dropped_before_labels",
            "full_market_snapshots_universe_normalised",
            "no_portfolio_return_claim",
            "bh_family_is_exactly_four_candidates",
            "qa_gate_must_pass_before_freeze",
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
        raise RuntimeError("R613 runner hash no longer matches preregistration")
    for name, path in _input_paths().items():
        if sha256(path) != prereg["input_hashes"].get(name):
            raise RuntimeError(f"R613 input changed: {name}")
    if _kline_tree_hash() != prereg["input_hashes"].get("kline_tree"):
        raise RuntimeError("R613 kline tree changed")
    if set(prereg["parameters"]["candidates"]) != set(CANDIDATES):
        raise RuntimeError("R613 candidate set changed")
    if prereg["parameters"]["candidate_specs"] != CANDIDATE_SPECS:
        raise RuntimeError("R613 candidate definitions changed")
    qa = json.loads(SHARE_QA.read_text(encoding="utf-8"))
    if qa.get("status") != "passed":
        raise RuntimeError("R613-D QA gate is not passed")
    if (qa.get("inputs") or {}).get("share_events", {}).get("sha256") != prereg["input_hashes"]["share_events"]:
        raise RuntimeError("R613-D QA share_events hash does not match preregistration")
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
        raise RuntimeError("R613 dropped partition is missing from the price store")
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
        raise RuntimeError("R613 price panel has duplicate symbol/date rows")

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

    panel = prices.join(membership, on=["symbol", "date"], how="inner").sort(["date", "symbol"])
    widths = panel.group_by("date").len()["len"]
    if widths.len() == 0:
        raise RuntimeError("R613 evaluation panel is empty")
    if int(widths.max()) > 300:
        raise RuntimeError(f"R613 daily cross-section exceeds 300 rows: {int(widths.max())}")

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


def _load_share_events() -> pl.DataFrame:
    required = {
        "symbol", "change_date", "notice_date", "listing_date",
        "total_shares", "unlimited_shares", "float_shares", "change_reason",
    }
    frame = pl.read_parquet(SHARE_EVENTS)
    missing = required - set(frame.columns)
    if missing:
        raise RuntimeError(f"R613 share_events missing columns: {sorted(missing)}")
    return frame


def build_share_pit(frame: pl.DataFrame) -> pl.DataFrame:
    """Deterministic PIT event table; missing notice is excluded, never replaced."""
    valid = frame.filter(
        pl.col("change_date").is_not_null()
        & pl.col("notice_date").is_not_null()
        & pl.col("total_shares").is_not_null()
        & (pl.col("total_shares") > 0)
        & pl.col("float_shares").is_not_null()
        & (pl.col("float_shares") > 0)
        & (pl.col("float_shares") <= pl.col("total_shares"))
    ).with_columns(
        pl.max_horizontal(
            "change_date",
            "notice_date",
            pl.col("listing_date").fill_null(pl.col("change_date")),
        ).alias("pit_date")
    )
    return (
        valid.sort(
            ["symbol", "pit_date", "change_date", "notice_date", "total_shares", "float_shares"]
        )
        .unique(subset=["symbol", "pit_date"], keep="last", maintain_order=True)
        .sort(["symbol", "pit_date"])
    )


def _attach_share_state(panel: pl.DataFrame, pit: pl.DataFrame) -> pl.DataFrame:
    right = pit.select(
        "symbol",
        pl.col("pit_date").alias("_effective"),
        pl.col("total_shares").alias("_share_total_raw"),
        pl.col("float_shares").alias("_share_float_raw"),
    ).sort(["symbol", "_effective"])
    joined = panel.sort(["symbol", "date"]).join_asof(
        right,
        left_on="date",
        right_on="_effective",
        by="symbol",
        strategy="backward",
        check_sortedness=False,
    )
    valid = pl.col("date") > pl.col("_effective")
    joined = joined.with_columns(
        pl.when(valid).then(pl.col("_share_total_raw")).otherwise(None).alias("_share_total"),
        pl.when(valid).then(pl.col("_share_float_raw")).otherwise(None).alias("_share_float"),
        pl.when(valid).then(pl.col("_effective")).otherwise(None).alias("_share_pit_date"),
    ).drop(["_share_total_raw", "_share_float_raw", "_effective"])
    joined = joined.with_columns(
        pl.when(
            pl.col("_share_total").is_not_null()
            & (pl.col("_share_total") > 0)
            & pl.col("_share_float").is_not_null()
            & (pl.col("_share_float") > 0)
            & (pl.col("_share_float") <= pl.col("_share_total"))
        )
        .then(pl.col("_share_float") / pl.col("_share_total"))
        .otherwise(None)
        .alias("_ffr")
    )

    split = pit.filter(
        pl.col("change_reason").is_not_null()
        & pl.col("change_reason").str.contains(SPLIT_REASON_REGEX)
    ).select(
        "symbol",
        pl.col("pit_date").alias("_split_pit"),
    ).sort(["symbol", "_split_pit"])
    if split.height:
        joined = joined.sort(["symbol", "date"]).join_asof(
            split,
            left_on="date",
            right_on="_split_pit",
            by="symbol",
            strategy="backward",
            check_sortedness=False,
        )
        joined = joined.with_columns(
            pl.when((pl.col("_split_pit").is_not_null()) & (pl.col("_split_pit") < pl.col("date")))
            .then(pl.col("_split_pit"))
            .otherwise(None)
            .alias("_last_split_pit")
        ).drop("_split_pit")
    else:
        joined = joined.with_columns(pl.lit(None, dtype=pl.Date).alias("_last_split_pit"))
    return joined.sort(["symbol", "date"])


def _add_trading_day_lags(panel: pl.DataFrame) -> pl.DataFrame:
    calendar = panel.select("date").unique().sort("date").with_row_index("_date_rank")
    frame = panel.join(calendar, on="date", how="left")
    for lag in (EVENT_LOOKBACK, FFR_LOOKBACK):
        lagged = frame.select(
            "symbol",
            pl.col("_date_rank").alias("_lag_rank"),
            pl.col("_ffr").alias(f"_ffr_l{lag}"),
            pl.col("_share_total").alias(f"_share_total_l{lag}"),
            pl.col("_share_float").alias(f"_share_float_l{lag}"),
            pl.col("date").alias(f"_date_l{lag}"),
        )
        frame = frame.with_columns((pl.col("_date_rank") - lag).alias("_lag_rank")).join(
            lagged, on=["symbol", "_lag_rank"], how="left"
        ).drop("_lag_rank")
    return frame


def _winsorize(frame: pl.DataFrame, column: str) -> pl.DataFrame:
    lower = pl.col(column).quantile(0.01).over("date")
    upper = pl.col(column).quantile(0.99).over("date")
    return frame.with_columns(
        pl.when(pl.col(column).is_not_null() & (upper > lower))
        .then(pl.min_horizontal(pl.max_horizontal(pl.col(column), lower), upper))
        .otherwise(pl.col(column))
        .alias(column)
    )


def _percentile_expr(column: str, direction: str) -> pl.Expr:
    denominator = pl.col(column).is_not_null().sum().over("date")
    percentile = pl.col(column).rank("average").over("date") / denominator
    if direction == "low":
        percentile = 1.0 - percentile
    return pl.when(denominator > 0).then(percentile).otherwise(None)


def build_factor_panel(panel: pl.DataFrame, membership: pl.DataFrame) -> tuple[pl.DataFrame, dict[str, Any]]:
    frame = _attach_share_state(panel, build_share_pit(_load_share_events()))
    frame = _add_trading_day_lags(frame)

    split_window = (
        pl.col("_last_split_pit").is_not_null()
        & pl.col("_date_l20").is_not_null()
        & (pl.col("_last_split_pit") >= pl.col("_date_l20"))
    )
    total_growth = pl.col("_share_total") / pl.col("_share_total_l20") - 1.0
    float_growth = pl.col("_share_float") / pl.col("_share_float_l20") - 1.0
    dilution_raw = (
        pl.when(total_growth > 0.0).then(total_growth).otherwise(0.0)
    )
    unlock_raw = (
        pl.when(float_growth - pl.when(total_growth > 0.0).then(total_growth).otherwise(0.0) > 0.0)
        .then(float_growth - pl.when(total_growth > 0.0).then(total_growth).otherwise(0.0))
        .otherwise(0.0)
    )

    frame = frame.with_columns(
        pl.when(
            pl.col("_share_total").is_not_null()
            & (pl.col("_share_total") > 0)
            & pl.col("_share_float").is_not_null()
            & (pl.col("_share_float") > 0)
            & (pl.col("_share_float") <= pl.col("_share_total"))
        )
        .then(pl.col("_share_float") / pl.col("_share_total"))
        .otherwise(None)
        .alias("sc613_ffr_low"),
        pl.when(
            pl.col("_ffr").is_not_null()
            & pl.col("_ffr_l252").is_not_null()
        )
        .then(pl.col("_ffr") - pl.col("_ffr_l252"))
        .otherwise(None)
        .alias("sc613_ffr_yoy_low"),
        pl.when(
            ~split_window
            & pl.col("_share_total").is_not_null()
            & (pl.col("_share_total") > 0)
            & pl.col("_share_total_l20").is_not_null()
            & (pl.col("_share_total_l20") > 0)
        )
        .then(dilution_raw)
        .otherwise(None)
        .alias("sc613_dilution_20d_low"),
        pl.when(
            ~split_window
            & pl.col("_share_total").is_not_null()
            & (pl.col("_share_total") > 0)
            & pl.col("_share_total_l20").is_not_null()
            & (pl.col("_share_total_l20") > 0)
            & pl.col("_share_float").is_not_null()
            & (pl.col("_share_float") > 0)
            & pl.col("_share_float_l20").is_not_null()
            & (pl.col("_share_float_l20") > 0)
        )
        .then(unlock_raw)
        .otherwise(None)
        .alias("sc613_unlock_excess_20d_low"),
    )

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

    evidence = {
        "share_events_rows": _load_share_events().height,
        "share_pit_rows": build_share_pit(_load_share_events()).height,
        "factor_panel_rows": frame.filter((pl.col("date") >= START) & (pl.col("date") <= END)).height,
        "factor_panel_dates": int(frame.filter((pl.col("date") >= START) & (pl.col("date") <= END))["date"].n_unique()),
        "factor_panel_symbols": int(frame.filter((pl.col("date") >= START) & (pl.col("date") <= END))["symbol"].n_unique()),
        "split_event_count": build_share_pit(_load_share_events()).filter(
            pl.col("change_reason").is_not_null()
            & pl.col("change_reason").str.contains(SPLIT_REASON_REGEX)
        ).height,
    }
    return frame.filter((pl.col("date") >= START) & (pl.col("date") <= END)).sort(
        ["date", "symbol"]
    ), evidence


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


def _coverage(panel: pl.DataFrame, factor_id: str, nominal_rows: int | None = None) -> dict[str, Any]:
    valid = panel.filter(
        pl.col(factor_id).is_not_null() & pl.col(factor_id).is_finite()
    )
    widths = valid.group_by("date").len().sort("date")["len"]
    valid_dates = int(widths.filter(widths >= MINIMUM_CROSS_SECTION).len()) if widths.len() else 0
    result = {
        "rows": panel.height,
        "valid_factor_rows": valid.height,
        "factor_non_null_ratio": round(valid.height / panel.height, 6) if panel.height else 0.0,
        "valid_dates": valid_dates,
        "dates_any_valid": int(widths.len()),
        "minimum_cross_section": int(widths.min()) if widths.len() else 0,
        "median_cross_section": round(float(widths.median()), 3) if widths.len() else 0.0,
        "maximum_cross_section": int(widths.max()) if widths.len() else 0,
        "first_valid_date": str(valid["date"].min()) if valid.height else None,
        "last_valid_date": str(valid["date"].max()) if valid.height else None,
    }
    if nominal_rows:
        result["r526_member_day_coverage"] = round(valid.height / nominal_rows, 6)
    return result


def _candidate_panel(panel: pl.DataFrame, factor_id: str, direction: str) -> pl.DataFrame:
    denominator = pl.col(factor_id).is_not_null().sum().over("date")
    score = -pl.col(factor_id) if direction == "low" else pl.col(factor_id)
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
    *,
    nominal_rows: int | None = None,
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
        raise RuntimeError(f"R613 candidate has no rank IC: {factor_id}")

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
    r578_pct_columns = [column for column in panel.columns if column.startswith("_r578_pct_")]
    if r578_pct_columns:
        work = work.join(
            panel.select(["symbol", "date", *r578_pct_columns]),
            on=["symbol", "date"],
            how="left",
        )
    work = work.sort(["date", "symbol"])
    if work.is_empty():
        raise RuntimeError(f"R613 candidate has no overlap with stable7: {factor_id}")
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
        "coverage": _coverage(panel, factor_id, nominal_rows=nominal_rows),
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
        "train_ic_positive": float(candidate.get("train_ic") or 0.0) > 0.0,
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
        "stable7_corr_le_0_85": (
            candidate.get("correlation_to_stable7") is None
            or float(candidate["correlation_to_stable7"]) <= MAX_CORRELATION
        ),
    }
    diagnostics = {
        "train_ic_ge_0_005": float(candidate.get("train_ic") or 0.0)
        >= MINIMUM_TRAIN_IC,
        "train_nw20_one_sided_p_le_0_20": (
            candidate.get("train_nw20_one_sided_p") is not None
            and float(candidate["train_nw20_one_sided_p"]) <= MAX_INCREMENTAL_P
        ),
        "r578_corr_le_0_85": (
            candidate.get("correlation_to_r578_13_max") is None
            or float(candidate["correlation_to_r578_13_max"]) <= MAX_CORRELATION
        ),
        "neutral_train_ic_positive": float(candidate.get("neutral_train_ic") or 0.0)
        > 0.0,
        "neutral_validation_ic_positive": float(
            candidate.get("neutral_validation_ic") or 0.0
        )
        > 0.0,
        "recent_ic_positive": float(candidate.get("recent_ic") or 0.0) > 0.0,
        "recent_incremental_positive": float(
            (incremental.get("recent") or {}).get("directional_delta") or 0.0
        )
        > 0.0,
    }
    selection_pass = all(checks.values())
    return {
        "checks": {**checks, **diagnostics},
        "selection_checks": checks,
        "notes_diagnostic_checks": diagnostics,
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
    base_coverage = _coverage(
        base.with_columns(pl.col("_base_pct").alias("_base_valid")), "_base_valid"
    )
    receipt = build_standard_validation_receipt(
        {"status": "not_applicable", "reason": "Statistical factor screen produces no portfolio path"},
        {"status": "not_applicable", "reason": "Candidate formulas and directions are frozen before evaluation"},
        artifacts=[],
    )
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"R613 standard validation failed: {checked['errors']}")

    if finalists:
        conclusion = "admitted_for_research"
    elif data_gaps and len(data_gaps) == len(candidate_rows):
        conclusion = "data_gap"
    else:
        conclusion = "rejected"

    qa = json.loads(SHARE_QA.read_text(encoding="utf-8"))
    known_limits = [
        "R613 is a statistical factor screen, not a portfolio return, drawdown, Sharpe or trading conclusion.",
        "The statistical_screen contract upper bound is admitted_for_research/watch_only for a candidate clue; portfolio validation requires an independent round.",
        "Share-capital history is a research cache from Eastmoney raw RPT_F10_EH_EQUITY; float shares use UNLIMITED_SHARES or LISTED_A+B_FREE+H_FREE+OTHER_FREE components, never FREE_SHARES.",
        "PIT uses max(END_DATE, NOTICE_DATE, LISTING_DATE) and strict trade_date > pit_date; missing NOTICE_DATE records are excluded, not backfilled with change_date.",
        "R526 membership and industry are reconstructed research inputs, not provider publication vintages.",
        "The R613-D cache covers all 460 R526 ever-members, but R157-only historical members are out of scope.",
        "The 20-day event factors are nulled when a split/bonus event becomes PIT-visible inside the window; this is a conservative mechanical-share-change treatment.",
        "The R613-D shares-table overlap check passes at a 0.1% CNINFO rounding tolerance; residual cross-source total-share differences in the overlap are documented in qa_report.json and are not mixed into R613 factors.",
        f"R613-D QA: symbol coverage {qa['symbol_coverage']['coverage_ratio']:.2%}, notice-date coverage {qa['record_validity']['notice_date_coverage']:.2%} on valid numeric records, PIT violations {qa['pit']['pit_violations']}, float>total violations {qa['record_validity']['float_gt_total']}, unlimited>total violations {qa['record_validity']['unlimited_gt_total']}.",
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
        "standard_validation": receipt,
        "conclusion": conclusion,
        "known_limits": known_limits,
        "negative_knowledge": negative_knowledge,
        "output_policy": scientific_design()["output_policy"],
    }


def render_markdown(payload: dict[str, Any]) -> str:
    lines = [
        "# R613 股本结构因子统计筛查",
        "",
        "> 这是项目数据上的统计筛选，不是组合收益或交易结论。finalists 只代表可以进入后续独立轮次的候选线索。",
        "> R613 按可行性笔记冻结的 4 个候选、5 日主口径、stable7 80/20 增量口径、PIT=max(END_DATE,NOTICE_DATE,LISTING_DATE)+1 自然日和 BH family=4 执行。",
        "",
        "## 数据与 PIT",
        "",
        "- 股本来源：东方财富原始 `RPT_F10_EH_EQUITY`（研究缓存，单一来源）。",
        "- `float_shares`：`UNLIMITED_SHARES`；缺失时仅用 `LISTED_A_SHARES + B_FREE_SHARE + H_FREE_SHARE + OTHER_FREE_SHARES` 重算；不使用 `FREE_SHARES`。",
        "- `pit_date = max(END_DATE, NOTICE_DATE, LISTING_DATE)`；`trade_date > pit_date`；`NOTICE_DATE` 缺失的记录不进入 PIT 因子。",
        "- 同一 `(symbol, pit_date)` 保留 `change_date` 最晚的一条。",
        "",
        "## R613-D QA",
        "",
    ]
    qa = json.loads(SHARE_QA.read_text(encoding="utf-8"))
    lines += [
        f"- 460 只有效历史：{qa['symbol_coverage']['symbols_with_valid_history']}/{qa['symbol_coverage']['total_symbols']}（{qa['symbol_coverage']['coverage_ratio']:.2%}）",
        f"- NOTICE_DATE 覆盖（有效数值记录）：{qa['record_validity']['notice_date_coverage']:.2%}",
        f"- PIT 违规：{qa['pit']['pit_violations']}",
        f"- float>total：{qa['record_validity']['float_gt_total']}；UNLIMITED_SHARES>total：{qa['record_validity']['unlimited_gt_total']}",
        f"- shares 表重叠（0.1% 容差）总股本一致率：{qa['shares_overlap']['total_match_ratio_rel_1e_3']:.2%}",
        "",
        "## 基线与数据完整性",
        "",
        f"- stable7：{', '.join(f'`{item}`' for item in payload['baseline']['members'])}",
        f"- 基线覆盖行：{payload['baseline']['coverage']['valid_factor_rows']:,}",
        f"- 价格 panel：{payload['inputs']['evaluation_rows']:,} 行 / {payload['inputs']['evaluation_dates']:,} 个交易日 / {payload['inputs']['evaluation_symbols']} 个 symbol；因子评估 panel 为 {payload['inputs'].get('factor_panel_rows', 0):,} 行 / {payload['inputs'].get('factor_panel_dates', 0):,} 个交易日 / {payload['inputs'].get('factor_panel_symbols', 0)} 个 symbol",
        f"- 最终结论：`{payload['conclusion']}`",
        "",
        "## 候选结果",
        "",
        "| 候选 | 覆盖 | valid dates | 中位横截面 | train IC | train NW20 单侧 p | validation IC | recent IC | 增量 IC | 增量 p | BH q | stable7 相关 | 中性 train IC | 中性 validation IC | 筛选 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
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
            f"| {inc.get('p_value')} | {row.get('q_value')} | {row.get('correlation_to_stable7')} "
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
        "## 负知识",
        "",
    ]
    lines += [f"- {item}" for item in payload["negative_knowledge"]] if payload["negative_knowledge"] else ["- 无"]
    lines += [
        "",
        "## 边界",
        "",
        *[f"- {item}" for item in payload["known_limits"]],
        "",
        "## 结论上限",
        "",
        "- R613 是 statistical_screen；即使结果通过，也只能进入后续独立轮次，不能直接组合、下单或生产启用。",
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
        operation="r613_share_capital_screen_published",
    ).__dict__


def _build_base(root: Path, membership: pl.DataFrame, factor_panel: pl.DataFrame) -> pl.DataFrame:
    r575 = _load_module("research_r575_untapped_incremental_screen")
    r530 = _load_module("research_r530_unified_factor_library_mc")
    context = r530._load_context(root, membership)
    context.prices = factor_panel
    context.extended["prices"] = factor_panel
    core = r575._stable_core(root, context, membership)
    return core.with_columns(pl.col("factor_value").alias("_base_pct")).select(
        "symbol", "date", "_base_pct"
    )


def run_study(root: Path) -> dict[str, Any]:
    _verify_binding(root)
    membership = _load_membership(root)
    panel, panel_evidence = build_price_panel(membership)
    factor_panel, share_evidence = build_factor_panel(panel, membership)
    nominal_rows = (
        pl.read_parquet(MEMBERSHIP, columns=["query_date", "symbol"])
        .filter((pl.col("query_date") >= START) & (pl.col("query_date") <= END))
        .height
    )
    panel_evidence = dict(panel_evidence)
    panel_evidence.update(share_evidence)
    panel_evidence["factor_panel_rows"] = factor_panel.height
    panel_evidence["factor_panel_dates"] = int(factor_panel["date"].n_unique())
    panel_evidence["factor_panel_symbols"] = int(factor_panel["symbol"].n_unique())
    panel_evidence["r526_nominal_member_days"] = nominal_rows
    base = _build_base(root, membership, factor_panel)
    candidate_rows = {
        factor_id: _evaluate_candidate(
            factor_id, base, factor_panel, nominal_rows=nominal_rows
        )
        for factor_id in CANDIDATES
    }
    return build_payload(
        base=base, candidate_rows=candidate_rows, panel_evidence=panel_evidence
    )


def _coverage_only(root: Path) -> dict[str, Any]:
    membership = _load_membership(root)
    panel, evidence = build_price_panel(membership)
    factor_panel, share_evidence = build_factor_panel(panel, membership)
    nominal_rows = (
        pl.read_parquet(MEMBERSHIP, columns=["query_date", "symbol"])
        .filter((pl.col("query_date") >= START) & (pl.col("query_date") <= END))
        .height
    )
    return {
        "research_id": RESEARCH_ID,
        "inputs": {**evidence, **share_evidence},
        "coverage": {
            factor_id: _coverage(factor_panel, factor_id, nominal_rows=nominal_rows)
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
        raise FileExistsError("R613 result already exists; refusing overwrite")
    payload = run_study(ROOT)
    published = publish_result(payload)
    print(
        json.dumps(
            {
                "conclusion": payload["conclusion"],
                "finalists": payload["finalists"],
                "data_gaps": payload["data_gaps"],
                "result": str(published["result_path"].relative_to(ROOT)),
                "result_sha256": published["result_sha256"],
                "markdown_sha256": published["markdown_sha256"],
                "ledger_record_id": published["ledger_record_id"],
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
