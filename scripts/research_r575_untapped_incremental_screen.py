#!/usr/bin/env python3
"""R575: untapped extension factor incremental screen."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.backtest import stats_v2  # noqa: E402
from app.factor_research.extended_parameter_data import (  # noqa: E402
    load_existing_ext_factors,
)
from app.factor_research.incremental import (  # noqa: E402
    pairwise_cross_sectional_correlation,
)
from app.factor_research.research_contract import (  # noqa: E402
    ResearchResultEnvelope,
    publish_research_artifacts,
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)
from app.factor_research.signal_scan import calculate_rank_ic  # noqa: E402

RESEARCH_TYPE = "statistical_screen"
RESEARCH_ID = "R575"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r575_untapped_incremental_screen_preregistration.json"
)
RUNNER = "scripts/research_r575_untapped_incremental_screen.py"
DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = RESEARCH / "r575_untapped_incremental_screen_preregistration.json"
RESULT = RESEARCH / "r575_untapped_incremental_screen_result.json"
MARKDOWN = RESEARCH / "r575_untapped_incremental_screen_result.md"
MEMBERSHIP = RESEARCH / "r526_unified_pit_bundle_window" / "daily_snapshots.parquet"
INDUSTRY = RESEARCH / "r526_unified_pit_bundle_window" / "industry_history.parquet"
EXT_ROOT = DATA / "ext_data" / "alt_hs300_v3_2026_12_02" / "timeseries"
R543_RESULT = RESEARCH / "r543_stable_ic_subset_result.json"
R530_RESULT = RESEARCH / "r530_unified_factor_library_mc_result.json"
START = date(2022, 5, 5)
TRAIN_END = date(2024, 12, 31)
VALIDATION_START = date(2025, 1, 1)
VALIDATION_END = date(2025, 10, 13)
RECENT_START = date(2025, 10, 14)
END = date(2026, 11, 5)
HORIZON = 5
MINIMUM_CROSS_SECTION = 30
MINIMUM_COVERAGE = 0.75
MINIMUM_VALID_DATES = 500
MINIMUM_TRAIN_IC = 0.005
MAX_INCREMENTAL_P = 0.20
MAX_FDR_Q = 0.20
MAX_STABLE7_CORRELATION = 0.85

# 33 stock-level cross-sectional candidates evaluated in R575.
CANDIDATES: tuple[str, ...] = (
    "ext_alt_hs300_capex_intensity_low",
    "ext_alt_hs300_cash_to_assets",
    "ext_alt_hs300_equity_supply_ratio_180d_low",
    "ext_alt_hs300_express_surprise_60d",
    "ext_alt_hs300_forecast_surprise_60d",
    "ext_alt_hs300_goodwill_ratio_low",
    "ext_alt_hs300_intangible_ratio_low",
    "ext_alt_hs300_rd_intensity",
    "ext_alt_hs300_holder_net_buy_count_90d",
    "ext_alt_hs300_holder_net_buy_ratio_90d",
    "ext_alt_hs300_insider_buy_20d",
    "ext_alt_hs300_insider_net_buy_20d",
    "ext_alt_hs300_insider_sell_20d_low",
    "ext_alt_hs300_margin_chg_1m_low",
    "ext_alt_hs300_industry_mom_60d",
    "ext_alt_hs300_mainline_leader_flag",
    "ext_alt_hs300_mainline_strength",
    "ext_alt_hs300_mainline_top1_flag",
    "ext_alt_hs300_cs_spread_60d",
    "ext_alt_hs300_idio_vol_20d_low",
    "ext_alt_hs300_idio_vol_60d_low",
    "ext_alt_hs300_vol_of_vol_20d_low",
    "ext_alt_hs300_cash_flow_stability_4q_low",
    "ext_alt_hs300_gross_margin_stability_4q_low",
    "ext_alt_hs300_gross_margin_yoy_improvement_q",
    "ext_alt_hs300_management_expense_ratio_4q_low",
    "ext_alt_hs300_net_financing_4q_low",
    "ext_alt_hs300_ocf_margin_4q",
    "ext_alt_hs300_sga_ratio_4q_industry_neutral",
    "ext_alt_hs300_sga_ratio_4q_low",
    "ext_alt_hs300_sga_ratio_4q_qoq_improvement",
    "ext_alt_hs300_sga_ratio_stability_4q_low",
    "ext_alt_hs300_pledge_ratio_chg_1m_low",
)

# Market-level factors cannot produce cross-sectional IC; deferred to R576.
DEFERRED_MARKET_LEVEL: tuple[str, ...] = (
    "ext_alt_hs300_etf_share_chg_1m",
    "ext_alt_hs300_etf_share_chg_3m",
    "ext_alt_hs300_hs300_turnover_chg_20d",
    "ext_alt_hs300_hs300_turnover_chg_20d_ext2017",
    "ext_alt_hs300_hs300_turnover_gate_flag_ext2017",
    "ext_alt_hs300_hs300_turnover_z",
    "ext_alt_hs300_hs300_turnover_z_ext2017",
    "ext_alt_hs300_if_net_short_chg_1m",
    "ext_alt_hs300_margin_safety_chg_20d",
    "ext_alt_hs300_margin_safety_z",
    "ext_alt_hs300_northbound_net_buy_20d",
    "ext_alt_hs300_top30_amount_share_z",
    "ext_alt_hs300_turnover_hhi_z",
    "ext_alt_hs300_ah_premium_chg_1m",
    "ext_alt_hs300_ah_premium_z",
    "ext_alt_hs300_bond_mom_20d",
    "ext_alt_hs300_bond_tf_mom_20d",
    "ext_alt_hs300_cpi_yoy",
    "ext_alt_hs300_credit_spread_5y_low",
    "ext_alt_hs300_equity_risk_premium",
    "ext_alt_hs300_equity_risk_premium_chg3m",
    "ext_alt_hs300_hsciei_mom_20d",
    "ext_alt_hs300_hsi_mom_20d",
    "ext_alt_hs300_hsi_rel_hs300_20d",
    "ext_alt_hs300_m1_m2_scissors",
    "ext_alt_hs300_m1_m2_scissors_chg_1m",
    "ext_alt_hs300_m2_yoy",
    "ext_alt_hs300_pmi",
    "ext_alt_hs300_ppi_yoy",
    "ext_alt_hs300_shibor_3m",
    "ext_alt_hs300_shibor_3m_chg_20d",
    "ext_alt_hs300_shibor_tightness_z",
    "ext_alt_hs300_term_spread_10y_2y",
    "ext_alt_hs300_market_skew_60d_low",
    "ext_alt_hs300_market_breadth_above_ma20",
    "ext_alt_hs300_market_emotion_score",
    "ext_alt_hs300_market_profit_score",
    "ext_alt_hs300_market_speculation_score",
    "ext_alt_hs300_market_trend_score",
    "ext_alt_hs300_nh_nl_diff_20d",
    "ext_alt_hs300_nh_nl_diff_z",
    "ext_alt_hs300_qvix_z_252",
)

# Auction scan fields require the 40-day event-sparse audit window first.
DEFERRED_AUCTION: tuple[str, ...] = (
    "ext_ext_auction_scan_auction_price",
    "ext_ext_auction_scan_auction_vol_ratio",
    "ext_ext_auction_scan_auction_volume",
    "ext_ext_auction_scan_open_gap_pct",
    "ext_ext_auction_scan_prev_close",
)

EXPECTED_CANDIDATES = CANDIDATES

CANDIDATE_LABELS: dict[str, str] = {
    "ext_alt_hs300_capex_intensity_low": "资本开支/营业收入反向",
    "ext_alt_hs300_cash_to_assets": "现金及等价物/总资产(高好)",
    "ext_alt_hs300_equity_supply_ratio_180d_low": "股权融资供给180日反向",
    "ext_alt_hs300_express_surprise_60d": "业绩快报净利润同比预期差60日衰减",
    "ext_alt_hs300_forecast_surprise_60d": "业绩预告预期差60日衰减",
    "ext_alt_hs300_goodwill_ratio_low": "商誉/总资产反向",
    "ext_alt_hs300_intangible_ratio_low": "无形资产/总资产反向",
    "ext_alt_hs300_rd_intensity": "研发费用/营业收入",
    "ext_alt_hs300_holder_net_buy_count_90d": "重要股东90日净增持事件数",
    "ext_alt_hs300_holder_net_buy_ratio_90d": "重要股东90日净增持比例",
    "ext_alt_hs300_insider_buy_20d": "董监高竞价增持事件强度(20日)",
    "ext_alt_hs300_insider_net_buy_20d": "董监高竞价净增持事件强度(20日)",
    "ext_alt_hs300_insider_sell_20d_low": "董监高竞价减持事件强度反向(20日)",
    "ext_alt_hs300_margin_chg_1m_low": "两融余额月度变化反向",
    "ext_alt_hs300_industry_mom_60d": "一级行业60日等权动量",
    "ext_alt_hs300_mainline_leader_flag": "当日主线龙头标记",
    "ext_alt_hs300_mainline_strength": "主线行业涨停强度",
    "ext_alt_hs300_mainline_top1_flag": "所属行业为当日主线第一标记",
    "ext_alt_hs300_cs_spread_60d": "Corwin-Schultz高低价估计买卖价差",
    "ext_alt_hs300_idio_vol_20d_low": "HS300市场模型20日残差波动率反向",
    "ext_alt_hs300_idio_vol_60d_low": "HS300市场模型60日残差波动率反向",
    "ext_alt_hs300_vol_of_vol_20d_low": "20日波动率的20日稳定性反向",
    "ext_alt_hs300_cash_flow_stability_4q_low": "经营现金流/总资产4季稳定性反向",
    "ext_alt_hs300_gross_margin_stability_4q_low": "毛利率4季稳定性反向",
    "ext_alt_hs300_gross_margin_yoy_improvement_q": "毛利率单季同比改善(高好)",
    "ext_alt_hs300_management_expense_ratio_4q_low": "管理费用/营收4季费用率反向",
    "ext_alt_hs300_net_financing_4q_low": "净筹资现金流/总资产4季强度反向",
    "ext_alt_hs300_ocf_margin_4q": "TTM经营现金流/营收(高好)",
    "ext_alt_hs300_sga_ratio_4q_industry_neutral": "销售+管理费用率4季行业内分位(高好)",
    "ext_alt_hs300_sga_ratio_4q_low": "销售+管理费用/营收4季费用率反向",
    "ext_alt_hs300_sga_ratio_4q_qoq_improvement": "销售+管理费用率TTM环比改善(高好)",
    "ext_alt_hs300_sga_ratio_stability_4q_low": "销售+管理费用率4季稳定性反向",
    "ext_alt_hs300_pledge_ratio_chg_1m_low": "股权质押比例月度变化反向",
}

CANDIDATE_DIRECTIONS: dict[str, str] = {
    factor_id: ("low" if factor_id == "ext_alt_hs300_cs_spread_60d" else "high")
    for factor_id in CANDIDATES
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


def ext_field(factor_id: str) -> str:
    prefix = "ext_alt_hs300_"
    if not factor_id.startswith(prefix):
        raise ValueError(f"not an extension factor: {factor_id}")
    return factor_id.removeprefix(prefix)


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
        f"{hashlib.sha256(raw).hexdigest()}  {path.name}\n",
        encoding="ascii",
    )


def _ext_timeseries_hash() -> str:
    if not EXT_ROOT.is_dir():
        raise FileNotFoundError(EXT_ROOT)
    digest = hashlib.sha256()
    for path in sorted(EXT_ROOT.glob("date=*/part.parquet")):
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
        "r543_result": root / R543_RESULT.relative_to(ROOT),
        "r530_result": root / R530_RESULT.relative_to(ROOT),
    }


def scientific_design() -> dict[str, Any]:
    return {
        "question": (
            "Do the untested stock-level extension factors add stable incremental "
            "information to the train+validation stable seven-factor baseline?"
        ),
        "hypothesis": (
            "At least one economically distinct extension factor will improve the "
            "stable7 composite signal in both training and validation without excessive "
            "correlation, while recent-year behavior is reported only as a risk diagnostic."
        ),
        "pre_freeze_exploratory_ic_observed": False,
        "blindness_status": "catalog_ic_only_incremental_unobserved",
        "protocol_status": "confirmatory_no_pre_freeze_incremental_ic_exposure",
        "pre_freeze_exposure_disclosure": (
            "Catalog raw 5-day IC and coverage were visible before the protocol freeze; "
            "no incremental IC, validation IC, recent IC, FDR result or portfolio return "
            "was computed for these candidates before freeze."
        ),
        "candidates": list(CANDIDATES),
        "deferred_market_level": list(DEFERRED_MARKET_LEVEL),
        "deferred_auction": list(DEFERRED_AUCTION),
        "deferral_reasons": {
            "market_level": (
                "Market-level series are constant within a date and cannot produce "
                "cross-sectional rank IC; reserved for R576 conditional-state screen."
            ),
            "auction": (
                "Auction scan has 1/40 valid event-sparse audit dates; no factor "
                "research is permitted until the sample gate matures."
            ),
        },
        "candidate_labels": CANDIDATE_LABELS,
        "candidate_directions": CANDIDATE_DIRECTIONS,
        "horizons": [HORIZON],
        "baseline": "stable7 rank-percentile composite from R547",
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
            "train_ic_min": MINIMUM_TRAIN_IC,
            "validation_ic_positive": True,
            "incremental_train_positive": True,
            "incremental_nw_p_max": MAX_INCREMENTAL_P,
            "fdr_q_max": MAX_FDR_Q,
            "stable7_correlation_max": MAX_STABLE7_CORRELATION,
            "recent_policy": "report_only_not_used_for_selection",
        },
        "execution": {
            "matching": "signal_close_to_t5_close_return",
            "cost_multiplier": 2,
            "leverage": "none",
            "max_exposure_pct": 1.0,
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
                "reason": "Candidate formulas are frozen before evaluation",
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
        raise FileExistsError(f"R575 preregistration already exists: {PREREG}")
    inputs = _input_paths(root)
    design = scientific_design()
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
        "input_hashes": {
            **{name: sha256(path) for name, path in inputs.items()},
            "alt_timeseries_v3": _ext_timeseries_hash(),
        },
        "parameters": design,
        "sample": design["windows"],
        "execution": design["execution"],
        "gates": design["gates"],
        "falsification_checks": [
            "selection_uses_training_and_validation_only",
            "recent_not_used_for_selection",
            "market_level_factors_deferred_not_evaluated",
            "auction_factors_deferred_not_evaluated",
            "all_80_untested_factors_explicitly_classified",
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
        raise RuntimeError("R575 runner hash no longer matches preregistration")
    for name, path in _input_paths(root).items():
        if sha256(path) != prereg["input_hashes"].get(name):
            raise RuntimeError(f"R575 input changed: {name}")
    if _ext_timeseries_hash() != prereg["input_hashes"].get("alt_timeseries_v3"):
        raise RuntimeError("R575 extension timeseries changed")
    if set(prereg["parameters"]["candidates"]) != set(CANDIDATES):
        raise RuntimeError("R575 candidate set changed")


def _load_membership(root: Path) -> pl.DataFrame:
    r547 = _load_module("research_r547_incremental_factor_screen")
    return r547._load_membership(root)


def _load_price_panel(root: Path, membership: pl.DataFrame) -> pl.DataFrame:
    r547 = _load_module("research_r547_incremental_factor_screen")
    return r547._load_price_panel(root, membership)


def _stable_core(root: Path, context: Any, membership: pl.DataFrame) -> pl.DataFrame:
    r547 = _load_module("research_r547_incremental_factor_screen")
    return r547._stable_core(root, context, membership)


def _ic_summary(ic: pl.DataFrame, start: date, end: date) -> dict[str, Any]:
    from app.factor_research.parameter_mc import stats_for_period

    return stats_for_period(
        ic,
        start,
        end,
        1,
        horizon=HORIZON,
        include_distribution=True,
    )


def _delta_summary(paired: pl.DataFrame, start: date, end: date) -> dict[str, Any]:
    values = paired.filter(
        (pl.col("date") >= start) & (pl.col("date") <= end)
    ).select((pl.col("combined_ic") - pl.col("base_ic")).alias("delta"))["delta"].to_numpy()
    if values.size <= HORIZON + 2:
        return {"n_dates": int(values.size), "directional_delta": None, "nw_t": None, "p_value": None}
    nw = stats_v2.newey_west_t(values, lag=HORIZON)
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


def _candidate_panel(
    panel: pl.DataFrame,
    factor_id: str,
    direction: str,
) -> pl.DataFrame:
    denominator = pl.col(factor_id).is_not_null().sum().over("date")
    # For a "low" direction factor, invert the raw value before ranking so a
    # higher percentile always means a more favourable economic exposure.
    score = (
        -pl.col(factor_id)
        if direction == "low"
        else pl.col(factor_id)
    )
    return panel.select(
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
    ).filter(pl.col("_candidate_score").is_not_null())


def _evaluate_candidate(
    factor_id: str,
    base: pl.DataFrame,
    panel: pl.DataFrame,
) -> dict[str, Any]:
    direction = CANDIDATE_DIRECTIONS[factor_id]
    candidate = _candidate_panel(panel, factor_id, direction)
    work = base.join(candidate, on=["symbol", "date"], how="inner").sort(["date", "symbol"])
    if work.is_empty():
        raise RuntimeError(f"R575 candidate has no overlapping rows: {factor_id}")
    work = work.with_columns(
        (0.8 * pl.col("_base_pct") + 0.2 * pl.col("_candidate_pct")).alias("_combined_pct")
    )
    base_ic = calculate_rank_ic(
        work,
        "_base_pct",
        "forward_return_5d",
        minimum=MINIMUM_CROSS_SECTION,
    )
    candidate_ic = calculate_rank_ic(
        work,
        "_candidate_pct",
        "forward_return_5d",
        minimum=MINIMUM_CROSS_SECTION,
    )
    combined_ic = calculate_rank_ic(
        work,
        "_combined_pct",
        "forward_return_5d",
        minimum=MINIMUM_CROSS_SECTION,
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
    raw = {
        "train": _ic_summary(candidate_ic, START, TRAIN_END),
        "validation": _ic_summary(candidate_ic, VALIDATION_START, VALIDATION_END),
        "recent": _ic_summary(candidate_ic, RECENT_START, END),
        "full": _ic_summary(candidate_ic, START, END),
    }
    incremental = {
        "train": _delta_summary(paired, START, TRAIN_END),
        "validation": _delta_summary(paired, VALIDATION_START, VALIDATION_END),
        "recent": _delta_summary(paired, RECENT_START, END),
        "full": _delta_summary(paired, START, END),
    }
    _, correlations = pairwise_cross_sectional_correlation(
        work,
        {"stable7": "_base_pct", "candidate": "_candidate_pct"},
        minimum_symbols=MINIMUM_CROSS_SECTION,
    )
    corr = correlations.get("stable7|candidate") or correlations.get("candidate|stable7") or {}
    return {
        "factor_id": factor_id,
        "label": CANDIDATE_LABELS[factor_id],
        "direction": direction,
        "field": ext_field(factor_id),
        "coverage": _coverage(panel, factor_id),
        "raw_ic": raw,
        "incremental": incremental,
        "correlation_to_stable7": (
            round(abs(float(corr["mean_abs"])), 6)
            if corr.get("mean_abs") is not None
            else None
        ),
        "train_ic": raw["train"].get("directional_ic"),
        "validation_ic": raw["validation"].get("directional_ic"),
        "recent_ic": raw["recent"].get("directional_ic"),
    }


def candidate_gate(candidate: dict[str, Any]) -> dict[str, Any]:
    coverage = candidate.get("coverage") or {}
    incremental = candidate.get("incremental") or {}
    train_inc = incremental.get("train") or {}
    checks = {
        "coverage_ge_0_75": float(coverage.get("factor_non_null_ratio") or 0.0) >= MINIMUM_COVERAGE,
        "valid_dates_ge_500": int(coverage.get("valid_dates") or 0) >= MINIMUM_VALID_DATES,
        "train_ic_ge_0_005": float(candidate.get("train_ic") or 0.0) >= MINIMUM_TRAIN_IC,
        "validation_ic_positive": float(candidate.get("validation_ic") or 0.0) > 0.0,
        "incremental_train_positive": float(train_inc.get("directional_delta") or 0.0) > 0.0,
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
            or float(candidate["correlation_to_stable7"]) <= MAX_STABLE7_CORRELATION
        ),
    }
    diagnostics = {
        "recent_ic_positive": float(candidate.get("recent_ic") or 0.0) > 0.0,
        "recent_incremental_positive": float(
            (incremental.get("recent") or {}).get("directional_delta") or 0.0
        ) > 0.0,
    }
    selection_pass = all(checks.values())
    return {
        "checks": {**checks, **diagnostics},
        "selection_checks": checks,
        "selection_pass": selection_pass,
        "recent_is_diagnostic_only": True,
        "conclusion": "finalist" if selection_pass else "rejected",
    }


def _assign_fdr(rows: dict[str, dict[str, Any]]) -> None:
    ids = sorted(rows)
    incremental_p = [
        (rows[factor_id]["incremental"].get("train") or {}).get("p_value")
        for factor_id in ids
    ]
    raw_p = [
        (rows[factor_id]["raw_ic"].get("train") or {}).get("p_value")
        for factor_id in ids
    ]
    incremental_q = stats_v2.bh_fdr_qvalues(incremental_p)
    raw_q = stats_v2.bh_fdr_qvalues(raw_p)
    for factor_id, inc_q, raw_q_value in zip(ids, incremental_q, raw_q, strict=True):
        rows[factor_id]["q_value"] = (
            round(float(inc_q), 8) if inc_q is not None else None
        )
        rows[factor_id]["raw_q_value"] = (
            round(float(raw_q_value), 8) if raw_q_value is not None else None
        )


def _as_public(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "design": payload["design"],
        "candidates": payload["candidates"],
        "finalists": payload["finalists"],
        "data_gaps": payload["data_gaps"],
        "baseline": payload["baseline"],
        "conclusion": payload["conclusion"],
        "known_limits": payload["known_limits"],
        "standard_validation": payload["standard_validation"],
        "output_policy": payload["output_policy"],
    }


def build_payload(
    *,
    base: pl.DataFrame,
    candidate_rows: dict[str, dict[str, Any]],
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
    base_coverage = _coverage(
        base.with_columns(pl.col("_base_pct").alias("_base_valid")),
        "_base_valid",
    )
    baseline = {
        "members": [row["family_id"] for row in STABLE7],
        "parameters": STABLE7,
        "coverage": base_coverage,
        "dataset_rows": base.height,
    }
    receipt = build_standard_validation_receipt(
        {
            "status": "not_applicable",
            "reason": "Statistical factor screen produces no portfolio path",
        },
        {
            "status": "not_applicable",
            "reason": "Candidate formulas are frozen before evaluation",
        },
        artifacts=[],
    )
    checked = check_standard_validation_constraints(
        receipt, research_type=RESEARCH_TYPE
    )
    if not checked["pass"]:
        raise RuntimeError(f"R575 standard validation failed: {checked['errors']}")
    conclusion = "watch_only" if finalists else "rejected"
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "design": scientific_design(),
        "baseline": baseline,
        "candidates": candidate_rows,
        "finalists": finalists,
        "data_gaps": data_gaps,
        "standard_validation": receipt,
        "conclusion": conclusion,
        "known_limits": [
            "Historical constituent and industry vintages are reconstructed project inputs, not provider publication snapshots.",
            "Extension fields are declared PIT, not independently byte-audited in this round.",
            "Catalog raw 5-day IC was visible before freeze; incremental, validation and recent results were not.",
            "Recent-year results are diagnostic only; finalist selection uses training and validation.",
            "A statistical incremental IC result is not a portfolio return, order instruction or production authorization.",
            "Market-level factors are deferred to R576; auction factors require the 40-day audit window.",
            "The research candidates remain draft definitions; no active version or leverage is produced.",
        ],
        "negative_knowledge": [],
        "output_policy": scientific_design()["output_policy"],
    }


def render_markdown(payload: dict[str, Any]) -> str:
    lines = [
        "# R575 未测扩展因子增量筛选",
        "",
        "> 这是项目数据上的统计筛选，不是组合收益或交易结论。finalist 只代表可以进入下一轮正式加一测试。",
        "> 80 个未测因子的完整分类：33 个股票横截面因子在本轮评估，42 个市场级因子推迟到 R576，5 个竞价因子等待 40 日审计窗口。",
        "",
        "## 基线",
        "",
        f"- stable7：{', '.join(f'`{item}`' for item in payload['baseline']['members'])}",
        f"- 基线覆盖行：{payload['baseline']['coverage']['valid_factor_rows']:,}",
        f"- 最终结论：`{payload['conclusion']}`",
        "",
        "## 候选结果",
        "",
        "| 候选 | 覆盖 | valid dates | train IC | validation IC | recent IC | 增量 IC | 增量 p | q | stable7 相关 | 筛选 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for factor_id, row in sorted(payload["candidates"].items()):
        cov = row["coverage"]
        raw = row["raw_ic"]
        inc = row["incremental"]["train"]
        gate = row["gate"]
        lines.append(
            f"| `{factor_id}` | {cov['factor_non_null_ratio']:.2%} | {cov['valid_dates']} "
            f"| {raw['train'].get('directional_ic')} | {raw['validation'].get('directional_ic')} "
            f"| {raw['recent'].get('directional_ic')} | {inc.get('directional_delta')} "
            f"| {inc.get('p_value')} | {row.get('q_value')} | "
            f"{row.get('correlation_to_stable7')} | "
            f"{'PASS' if gate['selection_pass'] else 'reject'} |"
        )
    lines += [
        "",
        "## 入选与数据缺口",
        "",
        f"- finalists：{', '.join(payload['finalists']) if payload['finalists'] else '无'}",
        f"- data gaps：{', '.join(payload['data_gaps']) if payload['data_gaps'] else '无'}",
        "",
        "## 推迟项",
        "",
        f"- 市场级因子（推迟到 R576）：{len(payload['design']['deferred_market_level'])} 个",
        f"- 竞价因子（等待 40 日审计）：{len(payload['design']['deferred_auction'])} 个",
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
            "metrics": _as_public(payload),
            "source_result_hashes": [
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
        operation="r575_untapped_incremental_screen_published",
    ).__dict__


def run_study(root: Path) -> dict[str, Any]:
    _verify_binding(root)
    membership = _load_membership(root)
    panel = _load_price_panel(root, membership)
    r530 = _load_module("research_r530_unified_factor_library_mc")
    context = r530._load_context(root, membership)
    context.prices = panel
    context.extended["prices"] = panel
    core = _stable_core(root, context, membership)
    base = core.with_columns(pl.col("factor_value").alias("_base_pct")).select(
        "symbol", "date", "_base_pct"
    )
    ext_map = {factor_id: ext_field(factor_id) for factor_id in CANDIDATES}
    ext = load_existing_ext_factors(DATA, ext_map)
    panel = panel.join(ext, on=["symbol", "date"], how="left")
    candidate_rows = {
        factor_id: _evaluate_candidate(factor_id, base, panel)
        for factor_id in CANDIDATES
    }
    return build_payload(base=base, candidate_rows=candidate_rows)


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
        raise FileExistsError("R575 result already exists; refusing overwrite")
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
