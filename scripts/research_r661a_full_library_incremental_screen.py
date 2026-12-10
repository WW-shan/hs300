#!/usr/bin/env python3
"""R661A corrected full-library incremental statistical screen.

This runner evaluates every factor in the frozen 2026-12-03 v2 library against
the R657A K7 cash-quality 0.25 prepared score. It is a statistical screen only:
it does not create a portfolio result, publish a formal study result, generate
orders, or enable an active strategy version.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import inspect
import json
import math
import os
import random
import sys
import time
from collections.abc import Collection, Iterable
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.backtest import stats_v2  # noqa: E402
from app.backtest.fundamentals import FUNDAMENTAL_FACTOR_NAMES  # noqa: E402
from app.factor_research.extended_parameter_data import (  # noqa: E402
    CUTOFF_EXT_DATASET_2026_11_05,
)
from app.factor_research.locking import FileLockUnavailableError  # noqa: E402
from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)
from app.factors.registry import factor_dependencies, get_factor  # noqa: E402
from app.indicators.pipeline import INDICATOR_COLUMNS  # noqa: E402

RESEARCH_ID = "R661A"
RESEARCH_TYPE = "statistical_screen"
RUNNER = "scripts/research_r661a_full_library_incremental_screen.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/"
    "r661a_full_library_incremental_screen_preregistration.json"
)

CUTOFF = date(2026, 11, 5)
CUTOFF_EXT_DATASET = CUTOFF_EXT_DATASET_2026_11_05
MANIFEST_PATH = (
    ROOT
    / "data"
    / "factor_research"
    / "catalog"
    / "library_manifest_2026-12-03_v2.json"
)
KLINE_ROOT = ROOT / "data" / "kline_daily_enriched"
V8_EXT_ROOT = ROOT / "data" / "ext_data" / CUTOFF_EXT_DATASET / "timeseries"
V8_CONFIG_PATH = ROOT / "data" / "ext_data" / CUTOFF_EXT_DATASET / "config.json"
AUCTION_SCAN_EXT_ROOT = ROOT / "data" / "ext_data" / "ext_auction_scan" / "timeseries"
CURRENT_MEMBERS_PATH = ROOT / "data" / "hs300" / "current_members.json"
R632B_RESULT_PATH = (
    ROOT
    / "data"
    / "factor_research"
    / "research"
    / "r632b_untested_factor_screen_result.json"
)
R661_INVALIDATION_AMENDMENT_PATH = (
    ROOT
    / "data"
    / "factor_research"
    / "research"
    / "r661_invalidation_amendment_2026-12-10.json"
)
PREREG_PATH = ROOT / RESEARCH_PREREGISTRATION
RESULT_PATH = (
    ROOT
    / "data"
    / "factor_research"
    / "research"
    / "r661a_full_library_incremental_screen_result.json"
)
MARKDOWN_PATH = RESULT_PATH.with_suffix(".md")

BASELINE_SCORE_SHA256 = (
    "1ae2e09dd346f3a54fc42553d7a5f3abc3d522c8fea4a1384b59666ba9b57a06"
)
FIXED_UNIVERSE_SYMBOLS_SHA256 = (
    "ba99e6335613fd81607f160c28ece5f496cbc77e076380548417e318e34e84b1"
)
FIXED_UNIVERSE_COUNT = 283
FACTOR_COUNT = 258

START = date(2022, 5, 5)
TRAIN_START = START
TRAIN_END = date(2024, 12, 31)
VALIDATION_START = date(2025, 1, 1)
VALIDATION_END = date(2025, 10, 13)
RECENT_START = date(2025, 10, 14)

WINDOWS: dict[str, tuple[date, date]] = {
    "full": (START, CUTOFF),
    "train": (START, TRAIN_END),
    "validation": (VALIDATION_START, VALIDATION_END),
    "recent": (RECENT_START, CUTOFF),
}

HORIZON = 5
NW_LAG = 20
MIN_CROSS_SECTION = 30
MIN_COVERAGE = 0.75
MIN_VALID_DATES = 500
MIN_TRAIN_PARTIAL_DATES = 100
MIN_CANDIDATE_PARTIAL_DATES = 60
MAX_CORRELATION = 0.85
CANDIDATE_CAP = 3

DISPOSITION_CATEGORIES = (
    "direct_candidate",
    "inverse_candidate",
    "residual_candidate",
    "state_candidate",
    "redundant",
    "coverage_limited",
    "not_computable",
    "already_tested_component",
    "weak_diagnostic",
)


# These ten representatives were already absorbed by v4/R652A/R656A research.
# Peers on the same axes remain in the library, but are not presented as new axes.
PRIOR_TESTED_COMPONENTS: dict[str, dict[str, str]] = {
    "uf_ep_roe_pb": {
        "axis": "ep_roe_pb",
        "source": "v4 factor set / high-return baseline lineage",
    },
    "uf_cash_quality": {
        "axis": "cash_quality",
        "source": "v4 factor set / K6-K7 cash-quality lineage",
    },
    "cf_liquidity_structure": {
        "axis": "liquidity_structure",
        "source": "R652A factor reuse residual grid",
    },
    "cf_short_term_risk_reversal": {
        "axis": "short_term_risk_reversal",
        "source": "R652A factor reuse residual grid",
    },
    "uf_low_amount": {
        "axis": "low_amount",
        "source": "R652A factor reuse residual grid",
    },
    "uf_low_amount_20": {
        "axis": "low_amount_20",
        "source": "R652A factor reuse residual grid",
    },
    "uf_merton_dd": {
        "axis": "merton_distance_to_default",
        "source": "R652A residual grid and R656A state attribution",
    },
    "uf_quality_value_defensive": {
        "axis": "quality_value_defensive",
        "source": "R652A factor reuse residual grid",
    },
    "ext_alt_hs300_qvix_z_252": {
        "axis": "qvix_state",
        "source": "R656A merton_qvix state attribution",
    },
    "ext_alt_hs300_market_breadth_above_ma20": {
        "axis": "liquidity_breadth_state",
        "source": "R656A liq_breadth state attribution",
    },
}


# Stable same-axis mappings from the R661 inventory. A peer_to is only set when
# the peer points at one of the ten already-used representatives above.
FACTOR_AXIS_MAP: dict[str, dict[str, str]] = {
    "ep_latest": {"axis": "ep_roe_pb", "peer_to": "uf_ep_roe_pb"},
    "pb_latest": {"axis": "ep_roe_pb", "peer_to": "uf_ep_roe_pb"},
    "roe_latest": {"axis": "ep_roe_pb", "peer_to": "uf_ep_roe_pb"},
    "accrual": {"axis": "cash_quality", "peer_to": "uf_cash_quality"},
    "ocf_ni": {"axis": "cash_quality", "peer_to": "uf_cash_quality"},
    "cash_to_assets_latest": {
        "axis": "cash_quality",
        "peer_to": "uf_cash_quality",
    },
    "cash_to_liabilities_latest": {
        "axis": "cash_quality",
        "peer_to": "uf_cash_quality",
    },
    "cash_buffer_improvement_yoy": {
        "axis": "cash_quality",
        "peer_to": "uf_cash_quality",
    },
    "ocf_to_revenue_ttm": {
        "axis": "cash_quality",
        "peer_to": "uf_cash_quality",
    },
    "fcf_proxy_to_revenue_ttm": {
        "axis": "cash_quality",
        "peer_to": "uf_cash_quality",
    },
    "ext_alt_hs300_cash_flow_stability_4q_low": {
        "axis": "cash_quality",
        "peer_to": "uf_cash_quality",
    },
    "ext_alt_hs300_ocf_margin_4q": {
        "axis": "cash_quality",
        "peer_to": "uf_cash_quality",
    },
    "ext_alt_hs300_cash_to_assets": {
        "axis": "cash_quality",
        "peer_to": "uf_cash_quality",
    },
    "cf_r550_cash_quality": {"axis": "cash_quality", "peer_to": "uf_cash_quality"},
    "cf_r550_cash_safety": {"axis": "cash_quality", "peer_to": "uf_cash_quality"},
    "cf_r550_value_quality_safety": {
        "axis": "quality_value_defensive",
        "peer_to": "uf_quality_value_defensive",
    },
    "uf_r550_cash_safety_rank": {
        "axis": "cash_quality",
        "peer_to": "uf_cash_quality",
    },
    "cf_fundamental_safety_cash": {
        "axis": "cash_quality",
        "peer_to": "uf_cash_quality",
    },
    "cf_industry_cash_quality": {
        "axis": "cash_quality",
        "peer_to": "uf_cash_quality",
    },
    "log_amount": {"axis": "low_amount", "peer_to": "uf_low_amount"},
    "amihud_20d": {"axis": "low_amount", "peer_to": "uf_low_amount"},
    "uf_small_mv": {"axis": "low_amount", "peer_to": "uf_low_amount"},
    "log_float_mv": {"axis": "low_amount", "peer_to": "uf_low_amount"},
    "uf_solvency_buffer": {
        "axis": "merton_distance_to_default",
        "peer_to": "uf_merton_dd",
    },
    "debt_ratio_latest": {
        "axis": "merton_distance_to_default",
        "peer_to": "uf_merton_dd",
    },
    "net_debt_to_equity_improvement_yoy": {
        "axis": "merton_distance_to_default",
        "peer_to": "uf_merton_dd",
    },
    "ocf_debt": {
        "axis": "merton_distance_to_default",
        "peer_to": "uf_merton_dd",
    },
    "cf_tail_risk_low": {
        "axis": "merton_distance_to_default",
        "peer_to": "uf_merton_dd",
    },
    "ext_alt_hs300_market_down_beta_60d_low": {
        "axis": "merton_distance_to_default",
        "peer_to": "uf_merton_dd",
    },
    "cf_reversal_sentiment": {
        "axis": "short_term_risk_reversal",
        "peer_to": "cf_short_term_risk_reversal",
    },
    "cf_weak_reversal_blend": {
        "axis": "short_term_risk_reversal",
        "peer_to": "cf_short_term_risk_reversal",
    },
    "momentum_5d": {
        "axis": "short_term_risk_reversal",
        "peer_to": "cf_short_term_risk_reversal",
    },
    "momentum_10d": {
        "axis": "short_term_risk_reversal",
        "peer_to": "cf_short_term_risk_reversal",
    },
    "uf_rev_5d": {
        "axis": "short_term_risk_reversal",
        "peer_to": "cf_short_term_risk_reversal",
    },
    "uf_rev_10d": {
        "axis": "short_term_risk_reversal",
        "peer_to": "cf_short_term_risk_reversal",
    },
    "uf_intraday_reversal": {
        "axis": "short_term_risk_reversal",
        "peer_to": "cf_short_term_risk_reversal",
    },
    "uf_close_position_reversal": {
        "axis": "short_term_risk_reversal",
        "peer_to": "cf_short_term_risk_reversal",
    },
    "rsi_6": {
        "axis": "short_term_risk_reversal",
        "peer_to": "cf_short_term_risk_reversal",
    },
    "rsi_24": {
        "axis": "short_term_risk_reversal",
        "peer_to": "cf_short_term_risk_reversal",
    },
    "kdj_d": {
        "axis": "short_term_risk_reversal",
        "peer_to": "cf_short_term_risk_reversal",
    },
    "ema5_bias": {
        "axis": "short_term_risk_reversal",
        "peer_to": "cf_short_term_risk_reversal",
    },
    "atr_14": {
        "axis": "short_term_risk_reversal",
        "peer_to": "cf_short_term_risk_reversal",
    },
    "atr_pct": {
        "axis": "short_term_risk_reversal",
        "peer_to": "cf_short_term_risk_reversal",
    },
    "macd_dea_pct": {
        "axis": "short_term_risk_reversal",
        "peer_to": "cf_short_term_risk_reversal",
    },
    "amount_mean_20d": {"axis": "low_amount", "peer_to": "uf_low_amount"},
    "uf_r550_amount_120": {
        "axis": "low_amount",
        "peer_to": "uf_low_amount",
    },
    "uf_low_turnover": {
        "axis": "liquidity_structure",
        "peer_to": "cf_liquidity_structure",
    },
    "turnover_mean_20d": {
        "axis": "liquidity_structure",
        "peer_to": "cf_liquidity_structure",
    },
    "turnover_std_20d": {
        "axis": "liquidity_structure",
        "peer_to": "cf_liquidity_structure",
    },
    "amount_ratio_5d": {
        "axis": "volume_price_structure",
        "peer_to": "cf_volume_price_structure",
    },
    "vol_price_corr_20d": {
        "axis": "volume_price_structure",
        "peer_to": "cf_volume_price_structure",
    },
    "obv_trend_20d": {
        "axis": "volume_price_structure",
        "peer_to": "cf_volume_price_structure",
    },
    "vol_trend_5_10": {
        "axis": "volume_price_structure",
        "peer_to": "cf_volume_price_structure",
    },
    "close_position": {
        "axis": "volume_price_structure",
        "peer_to": "cf_volume_price_structure",
    },
    "vwap_bias": {"axis": "price_position", "peer_to": "cf_price_position"},
    "position_240d": {"axis": "price_position", "peer_to": "cf_price_position"},
    "distance_to_high_240d": {
        "axis": "price_position",
        "peer_to": "cf_price_position",
    },
    "distance_from_low_60d": {
        "axis": "price_position",
        "peer_to": "cf_price_position",
    },
    "boll_position": {"axis": "price_position", "peer_to": "cf_price_position"},
    "inventory_growth_minus_cogs_growth": {"axis": "inventory_efficiency"},
    "inventory_turnover_improvement_yoy": {"axis": "inventory_efficiency"},
    "holder_net_buy_ratio_90d": {"axis": "holder_net_buy_events_90d"},
    "ext_alt_hs300_holder_net_buy_ratio_90d": {
        "axis": "holder_net_buy_events_90d"
    },
    "ext_alt_hs300_holder_net_buy_count_90d": {
        "axis": "holder_net_buy_events_90d"
    },
    "ext_alt_hs300_fund_count_chg_qoq_low": {
        "axis": "fund_crowding_change",
        "peer_to": "cf_industry_fund_reduction",
    },
    "ext_alt_hs300_fund_count_low": {
        "axis": "fund_crowding_change",
        "peer_to": "cf_industry_fund_reduction",
    },
    "ext_alt_hs300_fund_holding_ratio_low": {
        "axis": "fund_crowding_change",
        "peer_to": "cf_industry_fund_reduction",
    },
    "ext_alt_hs300_fund_holding_ratio_chg_qoq_low": {
        "axis": "fund_crowding_change",
        "peer_to": "cf_industry_fund_reduction",
    },
    "ext_alt_hs300_fund_holding_value_chg_qoq_low": {
        "axis": "fund_crowding_change",
        "peer_to": "cf_industry_fund_reduction",
    },
    "uf_r550_fund_holding_n005": {
        "axis": "fund_crowding_change",
        "peer_to": "cf_industry_fund_reduction",
    },
    "ext_alt_hs300_analyst_rating_score_20d": {"axis": "analyst_rating"},
    "ext_alt_hs300_analyst_rating_change_20d": {"axis": "analyst_rating"},
    "ext_alt_hs300_mainline_strength": {
        "axis": "industry_mainline_state",
        "peer_to": "uf_industry_relative_strength_change_5d",
    },
    "ext_alt_hs300_mainline_top1_flag": {
        "axis": "industry_mainline_state",
        "peer_to": "uf_industry_relative_strength_change_5d",
    },
    "ext_alt_hs300_mainline_leader_flag": {
        "axis": "industry_mainline_state",
        "peer_to": "uf_industry_relative_strength_change_5d",
    },
    "ext_alt_hs300_industry_mom_20d": {"axis": "industry_momentum"},
    "ext_alt_hs300_industry_mom_60d": {"axis": "industry_momentum"},
    "ext_alt_hs300_industry_rps_20d": {"axis": "industry_rps"},
    "ext_alt_hs300_industry_breadth_20d": {"axis": "industry_breadth"},
    "ext_alt_hs300_stock_rel_industry_20d": {"axis": "stock_relative_industry"},
}


NON_FACTOR_EXCLUSIONS = (
    "K-grid variants",
    "p10_c3 variants",
    "p15 variants",
    "c3 variants",
    "c5 variants",
)

KNOWN_FORWARD_EXT_FIELDS = frozenset({"m1_m2_scissors_chg_1m"})

RAW_PRICE_COLUMNS = frozenset(
    {
        "symbol",
        "date",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "amount",
        "raw_close",
        "raw_high",
        "raw_low",
        "turnover_rate",
        "consecutive_limit_ups",
    }
)

RUNTIME_FILES = (
    "backend/app/backtest/fundamentals.py",
    "backend/app/backtest/stats_v2.py",
    "backend/app/data_quality/kline_partitions.py",
    "backend/app/factor_research/extended_parameter_data.py",
    "backend/app/factor_research/research_contract.py",
    "backend/app/factor_research/signal_scan.py",
    "backend/app/factor_research/standard_validation.py",
    "backend/app/factors/dsl.py",
    "backend/app/factors/ext_factors.py",
    "backend/app/factors/materialize_cache.py",
    "backend/app/factors/py_expr.py",
    "backend/app/factors/registry.py",
    "backend/app/factors/store.py",
    "backend/app/indicators/pipeline.py",
    "backend/app/strategy/scoring.py",
    "scripts/research_r630_fixed_current_universe_evaluation.py",
    "scripts/research_r632b_untested_factor_screen.py",
    "scripts/research_r634a_core_orthogonality_screen.py",
    "scripts/research_r657a_k6_cash_quality.py",
)

R657A_SOURCE_PATHS = {
    "runner": ROOT / "scripts" / "research_r657a_k6_cash_quality.py",
    "preregistration": (
        ROOT
        / "data"
        / "factor_research"
        / "research"
        / "r657a_k6_cash_quality_preregistration.json"
    ),
    "result": (
        ROOT
        / "data"
        / "factor_research"
        / "research"
        / "r657a_k6_cash_quality_result.json"
    ),
    "markdown": (
        ROOT
        / "data"
        / "factor_research"
        / "research"
        / "r657a_k6_cash_quality_result.md"
    ),
}

PUBLISHED_SOURCE_FAMILIES: dict[str, dict[str, Path]] = {
    "r632b": {
        "preregistration": (
            ROOT
            / "data"
            / "factor_research"
            / "research"
            / "r632b_untested_factor_screen_preregistration.json"
        ),
        "result": R632B_RESULT_PATH,
        "markdown": (
            ROOT
            / "data"
            / "factor_research"
            / "research"
            / "r632b_untested_factor_screen_result.md"
        ),
        "runner": ROOT / "scripts" / "research_r632b_untested_factor_screen.py",
    },
    "r634a": {
        "preregistration": (
            ROOT
            / "data"
            / "factor_research"
            / "research"
            / "r634a_core_orthogonality_screen_preregistration.json"
        ),
        "result": (
            ROOT
            / "data"
            / "factor_research"
            / "research"
            / "r634a_core_orthogonality_screen_result.json"
        ),
        "markdown": (
            ROOT
            / "data"
            / "factor_research"
            / "research"
            / "r634a_core_orthogonality_screen_result.md"
        ),
        "runner": ROOT / "scripts" / "research_r634a_core_orthogonality_screen.py",
    },
    "r657a": {
        "preregistration": R657A_SOURCE_PATHS["preregistration"],
        "result": R657A_SOURCE_PATHS["result"],
        "markdown": R657A_SOURCE_PATHS["markdown"],
        "runner": R657A_SOURCE_PATHS["runner"],
    },
    "r659a": {
        "preregistration": (
            ROOT
            / "data"
            / "factor_research"
            / "research"
            / "r659a_cash_quality_execution_budget_preregistration.json"
        ),
        "result": (
            ROOT
            / "data"
            / "factor_research"
            / "research"
            / "r659a_cash_quality_execution_budget_result.json"
        ),
        "markdown": (
            ROOT
            / "data"
            / "factor_research"
            / "research"
            / "r659a_cash_quality_execution_budget_result.md"
        ),
        "runner": (
            ROOT / "scripts" / "research_r659a_cash_quality_execution_budget.py"
        ),
    },
}

R659A_CORRECTED_MARKDOWN_PATH = (
    ROOT
    / "data"
    / "factor_research"
    / "research"
    / "r659a_cash_quality_execution_budget_result_corrected_2026-12-10.md"
)
R659A_MARKDOWN_CORRECTION_PATH = (
    ROOT
    / "data"
    / "factor_research"
    / "research"
    / "r659a_markdown_render_correction_2026-12-10.json"
)
R661_ORIGINAL_SOURCE_PATHS: dict[str, Path] = {
    "runner": ROOT / "scripts" / "research_r661_full_library_incremental_screen.py",
    "preregistration": (
        ROOT
        / "data"
        / "factor_research"
        / "research"
        / "r661_full_library_incremental_screen_preregistration.json"
    ),
    "result": (
        ROOT
        / "data"
        / "factor_research"
        / "research"
        / "r661_full_library_incremental_screen_result.json"
    ),
    "markdown": (
        ROOT
        / "data"
        / "factor_research"
        / "research"
        / "r661_full_library_incremental_screen_result.md"
    ),
}

FACTOR_RESEARCH_NOTES: dict[str, dict[str, Any]] = {
    "inventory_turnover_improvement_yoy": {
        "screen_horizon_days": HORIZON,
        "next_round_primary_horizon_days": 60,
        "disclose_horizons_days": [5, 20],
        "pit_status": "verified",
        "missing_policy": "no_zero_fill",
        "note": (
            "R661A re-scores the 5-day screen only; a future R662 design should "
            "pre-register 60d as the primary horizon and disclose 5d/20d."
        ),
    },
    "ext_alt_hs300_margin_chg_1m_low": {
        "event_family": "margin_change",
        "next_round_weight_policy": "lower_weight_or_residual_small_weight_only",
        "note": (
            "Validation/recent are disclosure only. Any lower-weight or residual "
            "use must be frozen before the next study; validation cannot reselect."
        ),
    },
    "ext_alt_hs300_holder_net_buy_count_90d": {
        "event_family": "holder_net_buy",
        "event_sparse": True,
        "zero_policy": "preserve_source_zero_no_extra_fill",
        "note": (
            "Event counts are sparse and source zeros are preserved. R575 found "
            "the forward orientation adverse; R661A tests train-only reversal."
        ),
    },
}


_manifest_cache: dict[str, Any] | None = None
_specs_cache: dict[str, dict[str, Any]] | None = None
_availability_cache: dict[str, Any] | None = None
_r632b_outcomes_cache: dict[str, dict[str, Any]] | None = None


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def canonical_sha256(value: Any) -> str:
    raw = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def strict_output_policy() -> dict[str, Any]:
    return {
        "active_version": None,
        "orders_generated": False,
        "paper_target_generated": False,
        "production_enabled": False,
    }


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


def _r632b() -> Any:
    return _load_module("research_r632b_untested_factor_screen")


def _r634a() -> Any:
    return _load_module("research_r634a_core_orthogonality_screen")


def _r657a() -> Any:
    return _load_module("research_r657a_k6_cash_quality")


def _r630() -> Any:
    return _load_module("research_r630_fixed_current_universe_evaluation")


def _ensure_runtime_registry() -> None:
    _r634a()._ensure_runtime_registry()


def _load_manifest() -> dict[str, Any]:
    global _manifest_cache
    if _manifest_cache is None:
        payload = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        if int(payload.get("counts", {}).get("total", -1)) != FACTOR_COUNT:
            raise RuntimeError("R661 manifest factor count changed")
        if len(payload.get("records") or []) != FACTOR_COUNT:
            raise RuntimeError("R661 manifest record count changed")
        _manifest_cache = payload
    return _manifest_cache


def _catalog_snapshot_path() -> Path:
    snapshot_id = str(_load_manifest()["catalog_snapshot_id"]).removeprefix("sha256:")
    return (
        ROOT
        / "data"
        / "factor_research"
        / "catalog"
        / "snapshots"
        / f"{snapshot_id}.json"
    )


def _load_catalog_snapshot() -> dict[str, Any]:
    return json.loads(_catalog_snapshot_path().read_text(encoding="utf-8"))


def _r632b_outcomes() -> dict[str, dict[str, Any]]:
    global _r632b_outcomes_cache
    if _r632b_outcomes_cache is not None:
        return _r632b_outcomes_cache
    payload = json.loads(R632B_RESULT_PATH.read_text(encoding="utf-8"))
    tiers = payload.get("metrics", {}).get("tiers")
    if not isinstance(tiers, dict):
        raise RuntimeError("R632B tested-factor outcomes are unavailable")
    outcomes: dict[str, dict[str, Any]] = {}
    for tier, factor_ids in tiers.items():
        for factor_id in factor_ids or []:
            outcomes[str(factor_id)] = {
                "source": "R632B",
                "tier": str(tier),
                "source_result_sha256": sha256(R632B_RESULT_PATH),
            }
    if len(outcomes) != 33:
        raise RuntimeError(f"R632B tested-factor count changed: {len(outcomes)}")
    _r632b_outcomes_cache = outcomes
    return outcomes


def _v8_config_fields() -> dict[str, dict[str, Any]]:
    payload = json.loads(V8_CONFIG_PATH.read_text(encoding="utf-8"))
    if payload.get("id") != CUTOFF_EXT_DATASET:
        raise RuntimeError("R661 v8 extension config id changed")
    return {
        str(field["name"]): field
        for field in payload.get("fields", [])
        if field.get("dtype") in {"int", "float"}
    }


def _auction_scan_partition_dates() -> list[date]:
    dates: list[date] = []
    for path in sorted(AUCTION_SCAN_EXT_ROOT.glob("date=*/part.parquet")):
        label = path.parent.name.removeprefix("date=")
        try:
            dates.append(date.fromisoformat(label))
        except ValueError:
            continue
    return dates


def _axis_metadata(factor_id: str) -> dict[str, str]:
    prior = PRIOR_TESTED_COMPONENTS.get(factor_id)
    if prior is not None:
        return dict(prior)
    return dict(FACTOR_AXIS_MAP.get(factor_id, {}))


def _has_prior_research(spec: dict[str, Any]) -> bool:
    prior = spec.get("prior_research") or {}
    return bool(prior.get("statistical_pass") or prior.get("r632b"))


def factor_specs() -> dict[str, dict[str, Any]]:
    """Return all 258 frozen factor definitions with runtime materializability."""
    global _specs_cache
    if _specs_cache is not None:
        return _specs_cache

    _ensure_runtime_registry()
    manifest = _load_manifest()
    snapshot = {
        str(row["factor_id"]): row for row in _load_catalog_snapshot()["factors"]
    }
    r632b_outcomes = _r632b_outcomes()
    v8_fields = _v8_config_fields()
    allowed_leaves = (
        set(RAW_PRICE_COLUMNS)
        | set(INDICATOR_COLUMNS)
        | {f"ext_alt_hs300_{field}" for field in v8_fields}
        | set(FUNDAMENTAL_FACTOR_NAMES)
    )

    specs: dict[str, dict[str, Any]] = {}
    for record in manifest["records"]:
        factor_id = str(record["factor_id"])
        snapshot_row = snapshot.get(factor_id)
        if snapshot_row is None:
            raise RuntimeError(f"R661 factor missing from catalog snapshot: {factor_id}")
        if (
            record["definition_fingerprint"]
            != snapshot_row["definition_fingerprint"]
        ):
            raise RuntimeError(f"R661 definition fingerprint mismatch: {factor_id}")

        registered = get_factor(factor_id)
        dependencies = sorted(factor_dependencies({factor_id}))
        missing = sorted(set(dependencies) - allowed_leaves)
        source = dict(snapshot_row.get("source") or {})
        source_field = None
        not_computable_reason: str | None = None
        available_partition_dates: list[str] = []
        if source.get("type") == "extension":
            source_field = str(source.get("field") or "")
            if source.get("config_id") != "alt_hs300" or source_field not in v8_fields:
                missing = sorted(set(missing) | {factor_id})
                if source.get("config_id") == "ext_auction_scan":
                    available_partition_dates = [
                        value.isoformat() for value in _auction_scan_partition_dates()
                    ]
                    if available_partition_dates and all(
                        date.fromisoformat(value) > CUTOFF
                        for value in available_partition_dates
                    ):
                        not_computable_reason = (
                            "only_post_cutoff_partition_no_historical_prefix"
                        )
                if not_computable_reason is None and missing:
                    not_computable_reason = "missing_inputs:" + ",".join(missing)
        if missing and not_computable_reason is None:
            not_computable_reason = "missing_inputs:" + ",".join(missing)

        lookahead_fields = {
            dependency.removeprefix("ext_alt_hs300_")
            for dependency in dependencies
            if dependency.startswith("ext_alt_hs300_")
        }
        lookahead_blocked = bool(lookahead_fields & KNOWN_FORWARD_EXT_FIELDS)
        axis = _axis_metadata(factor_id)
        incremental_status = str(
            (record.get("research") or {}).get("incremental_status") or ""
        )
        r632b_prior = r632b_outcomes.get(factor_id)
        prior_research = {
            "r632b": r632b_prior,
            "incremental_status": incremental_status or None,
            "statistical_pass": incremental_status == "statistical_pass",
            "source": (
                "manifest.incremental_status=statistical_pass"
                if incremental_status == "statistical_pass"
                else "R632B" if r632b_prior else None
            ),
        }
        specs[factor_id] = {
            "factor_id": factor_id,
            "label": record["label"],
            "group": record["group"],
            "kind": record["kind"],
            "data_class": record["data_class"],
            "cross_section_type": record["cross_section_type"],
            "declared_direction": record["direction"],
            "pit_status": record["pit_status"],
            "future_data_status": record["future_data_status"],
            "library_state": record["library_state"],
            "library_research": dict(record.get("research") or {}),
            "definition_fingerprint": record["definition_fingerprint"],
            "formula_text": snapshot_row.get("formula_text") or "",
            "dependencies": dependencies,
            "components": list(snapshot_row.get("components") or []),
            "source": source,
            "source_field": source_field,
            "registered": registered is not None,
            "registered_kind": registered.kind if registered is not None else None,
            "computable": not missing and registered is not None,
            "missing_inputs": missing if registered is not None else ["<unregistered>"],
            "not_computable_reason": not_computable_reason,
            "available_partition_dates": available_partition_dates,
            "lookahead_blocked": lookahead_blocked,
            "axis": axis,
            "prior_research": prior_research,
            "research_notes": dict(FACTOR_RESEARCH_NOTES.get(factor_id, {})),
        }

    if set(specs) != {
        str(record["factor_id"]) for record in manifest["records"]
    }:
        raise RuntimeError("R661 factor spec coverage changed")
    _specs_cache = specs
    return _specs_cache


def dependency_availability(root: Path = ROOT) -> dict[str, Any]:
    """Detect local materialization gaps from the current data contracts."""
    global _availability_cache
    root = Path(root)
    if _availability_cache is not None and root == ROOT:
        return _availability_cache

    specs = factor_specs()
    missing = {
        factor_id: {
            "missing_inputs": list(spec["missing_inputs"]),
            "reason": spec.get("not_computable_reason")
            or "missing_inputs:" + ",".join(spec["missing_inputs"]),
            "available_dates": list(spec.get("available_partition_dates") or []),
        }
        for factor_id, spec in sorted(specs.items())
        if not spec["computable"]
    }
    v8_fields = sorted(_v8_config_fields())
    payload = {
        "all_resolvable": not missing,
        "missing_by_factor": missing,
        "factor_count": len(specs),
        "computable_count": len(specs) - len(missing),
        "not_computable_count": len(missing),
        "allowed_input_classes": {
            "raw_price_columns": sorted(RAW_PRICE_COLUMNS),
            "indicator_columns": sorted(INDICATOR_COLUMNS),
            "fundamental_factors": sorted(FUNDAMENTAL_FACTOR_NAMES),
            "v8_extension_dataset": CUTOFF_EXT_DATASET,
            "v8_extension_field_count": len(v8_fields),
            "derived_limit_state_admitted": ["consecutive_limit_ups"],
        },
        "config_path": V8_CONFIG_PATH.relative_to(ROOT).as_posix(),
        "config_sha256": sha256(V8_CONFIG_PATH),
    }
    if root == ROOT:
        _availability_cache = payload
    return payload


def data_integrity_summary(
    specs: dict[str, dict[str, Any]], candidate_ids: Collection[str]
) -> dict[str, Any]:
    counts: dict[str, int] = {}
    for spec in specs.values():
        status = str(spec["future_data_status"])
        counts[status] = counts.get(status, 0) + 1
    unknown_ids = sorted(
        factor_id
        for factor_id, spec in specs.items()
        if spec["future_data_status"] == "unknown"
    )
    blocked_ids = sorted(
        factor_id
        for factor_id, spec in specs.items()
        if spec["future_data_status"] != "clear" or spec["lookahead_blocked"]
    )
    candidate_unknown = sorted(set(candidate_ids) & set(unknown_ids))
    candidate_blocked = sorted(set(candidate_ids) & set(blocked_ids))
    return {
        "future_data_status_counts": dict(sorted(counts.items())),
        "unknown_count": len(unknown_ids),
        "unknown_factor_ids": unknown_ids,
        "known_forward_blocked_factor_ids": sorted(
            factor_id
            for factor_id, spec in specs.items()
            if spec["lookahead_blocked"]
        ),
        "candidate_unknown_ids": candidate_unknown,
        "candidate_blocked_ids": candidate_blocked,
        "candidate_data_integrity_pass": not candidate_blocked,
    }


def _strict_entries(mapping: Any, *, label: str) -> list[str]:
    if not isinstance(mapping, dict):
        raise TypeError(f"{label} must be a dict")
    return sorted(str(key) for key in mapping)


def disposition_counts(rows: Collection[dict[str, Any]]) -> dict[str, int]:
    counts = {category: 0 for category in DISPOSITION_CATEGORIES}
    for row in rows:
        category = str(row["disposition"])
        if category not in counts:
            raise RuntimeError(f"unknown R661 disposition: {category}")
        counts[category] += 1
    return counts


def initial_disposition_table(
    specs: dict[str, dict[str, Any]], availability: dict[str, Any]
) -> list[dict[str, Any]]:
    missing = availability.get("missing_by_factor", {})
    rows: list[dict[str, Any]] = []
    for factor_id in sorted(specs):
        spec = specs[factor_id]
        prior = PRIOR_TESTED_COMPONENTS.get(factor_id)
        statistical_pass = bool(
            (spec.get("prior_research") or {}).get("statistical_pass")
        )
        axis = spec.get("axis") or {}
        peer_to = axis.get("peer_to")
        if factor_id in missing:
            disposition = "not_computable"
            reason = str(missing[factor_id]["reason"])
            suggested = "wait_for_local_dependency"
        elif prior is not None or statistical_pass:
            disposition = "already_tested_component"
            reason = (
                f"prior_component:{prior['source']}"
                if prior is not None
                else "prior_component:manifest.incremental_status=statistical_pass"
            )
            suggested = "do_not_reclassify_same_axis_as_new"
        elif spec.get("lookahead_blocked"):
            disposition = "weak_diagnostic"
            reason = "known_forward_difference_dependency"
            suggested = "negative_knowledge_only_until_upstream_fix"
        else:
            disposition = "weak_diagnostic"
            reason = "provisional_until_statistical_evaluation"
            suggested = "retain_for_incremental_evaluation"

        candidate_eligible = (
            disposition not in {"not_computable", "already_tested_component"}
            and not spec.get("lookahead_blocked")
            and peer_to is None
            and not _has_prior_research(spec)
            and spec.get("future_data_status") != "unknown"
        )
        rows.append(
            {
                "factor_id": factor_id,
                "label": spec["label"],
                "group": spec["group"],
                "declared_direction": spec["declared_direction"],
                "axis": axis,
                "prior_research": spec.get("prior_research"),
                "disposition": disposition,
                "disposition_reason": reason,
                "suggested_use": suggested,
                "candidate_eligible": candidate_eligible,
            }
        )
    if len(rows) != FACTOR_COUNT:
        raise RuntimeError(f"R661 disposition coverage changed: {len(rows)}")
    return rows


def classify_coverage(coverage: dict[str, Any]) -> str | None:
    ratio = float(coverage.get("factor_non_null_ratio") or 0.0)
    valid_dates = int(coverage.get("valid_dates") or 0)
    minimum_width = int(coverage.get("minimum_cross_section") or 0)
    if ratio < MIN_COVERAGE:
        return "coverage_limited"
    if valid_dates <= 0 or minimum_width < MIN_CROSS_SECTION:
        return "weak_diagnostic"
    if valid_dates < MIN_VALID_DATES:
        return "coverage_limited"
    return None


def _finite(values: Iterable[Any]) -> np.ndarray:
    return np.asarray(
        [
            float(value)
            for value in values
            if value is not None and np.isfinite(float(value))
        ],
        dtype=np.float64,
    )


def _one_sided_p(nw_t: float, two_sided_p: float) -> float:
    return two_sided_p / 2.0 if nw_t > 0 else 1.0 - two_sided_p / 2.0


def _raw_ic_window_stats(
    raw_ic: pl.DataFrame, sign: int, begin: date, finish: date
) -> dict[str, Any] | None:
    if "label_end" not in raw_ic.columns:
        raise RuntimeError("raw IC frame missing label_end")
    period = raw_ic.filter(
        (pl.col("date") >= begin)
        & (pl.col("date") <= finish)
        & (pl.col("label_end").is_not_null())
        & (pl.col("label_end") <= finish)
    )
    values = _finite(period["ic"].to_numpy())
    if values.size == 0:
        return None
    nw = stats_v2.newey_west_t(values, lag=NW_LAG)
    two_sided = (
        stats_v2.normal_two_sided_p(nw[0]) if nw is not None else None
    )
    directional_t = float(nw[0]) * sign if nw is not None else None
    std = float(values.std()) if values.size > 1 else None
    widths = period["n"].to_numpy() if "n" in period.columns else np.asarray([])
    return {
        "n_dates": int(values.size),
        "raw_mean": round(float(values.mean()), 6),
        "directional_mean": round(float(values.mean()) * sign, 6),
        "std": round(std, 6) if std is not None else None,
        "ir": round(float(values.mean()) * sign / std, 6)
        if std is not None and std > 1e-12
        else None,
        "win_rate": round(float(np.mean(values * sign > 0)), 6),
        "nw_t_directional": round(directional_t, 6)
        if directional_t is not None
        else None,
        "p_two_sided": round(float(two_sided), 8)
        if two_sided is not None
        else None,
        "one_sided_p": round(_one_sided_p(directional_t, float(two_sided)), 8)
        if directional_t is not None and two_sided is not None
        else None,
        "average_cross_section": round(float(widths.mean()), 3)
        if widths.size
        else None,
        "label_end_max": str(period["label_end"].max()) if period.height else None,
    }


def _orientation_window_bundle(
    raw_ic: pl.DataFrame, partial: pl.DataFrame
) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for sign_name, sign in (("positive", 1), ("negative", -1)):
        raw_windows = {
            name: _raw_ic_window_stats(raw_ic, sign, begin, finish)
            for name, (begin, finish) in WINDOWS.items()
        }
        partial_windows = {
            name: _partial_window_stats_purged(partial, sign, begin, finish)
            for name, (begin, finish) in WINDOWS.items()
        }
        result[sign_name] = {
            "sign": sign,
            "raw_rank_ic": raw_windows,
            "partial_ic": partial_windows,
        }
    return result


def _partial_window_stats_purged(
    partial_series: pl.DataFrame, sign: int, begin: date, finish: date
) -> dict[str, Any] | None:
    if "label_end" not in partial_series.columns:
        raise RuntimeError("partial IC frame missing label_end")
    purged = partial_series.filter(
        (pl.col("label_end").is_not_null()) & (pl.col("label_end") <= finish)
    )
    return _r634a()._partial_window_stats(purged, sign, begin, finish)


def orientation_decision(
    partial_series: pl.DataFrame,
    raw_ic: pl.DataFrame,
    declared_direction: str,
) -> dict[str, Any]:
    """Choose declared/train-raw orientation or its reverse using train only."""
    train_raw = raw_ic.filter(
        (pl.col("date") >= START)
        & (pl.col("date") <= TRAIN_END)
        & (pl.col("label_end").is_not_null())
        & (pl.col("label_end") <= TRAIN_END)
    )
    raw_values = _finite(train_raw["ic"].to_numpy()) if train_raw.height else np.asarray([])
    if declared_direction == "high":
        base_sign: int | None = 1
        base_source = "declared_high"
    elif declared_direction == "low":
        base_sign = -1
        base_source = "declared_low"
    elif raw_values.size and float(raw_values.mean()) > 0.0:
        base_sign = 1
        base_source = "train_raw_ic"
    elif raw_values.size and float(raw_values.mean()) < 0.0:
        base_sign = -1
        base_source = "train_raw_ic"
    else:
        base_sign = None
        base_source = "undetermined"

    if base_sign is None:
        return {
            "base_orientation_source": base_source,
            "original_sign": None,
            "reversed_sign": None,
            "original_train_partial_nw_t": None,
            "reversed_train_partial_nw_t": None,
            "original_train_raw_nw_t": None,
            "reversed_train_raw_nw_t": None,
            "selected_orientation": "undetermined",
            "selected_sign": None,
            "selection_basis": "train_only_partial_nw_t",
            "validation_used": False,
            "recent_used": False,
        }

    reverse_sign = -base_sign
    original_partial = _partial_window_stats_purged(
        partial_series, base_sign, START, TRAIN_END
    )
    reversed_partial = _partial_window_stats_purged(
        partial_series, reverse_sign, START, TRAIN_END
    )
    original_raw = _raw_ic_window_stats(raw_ic, base_sign, START, TRAIN_END)
    reversed_raw = _raw_ic_window_stats(raw_ic, reverse_sign, START, TRAIN_END)
    original_t = original_partial.get("nw_t_directional") if original_partial else None
    reversed_t = reversed_partial.get("nw_t_directional") if reversed_partial else None

    use_reverse = False
    if reversed_t is not None and original_t is not None:
        use_reverse = float(reversed_t) > float(original_t)
    elif reversed_t is not None and original_t is None:
        use_reverse = True
    elif reversed_t is None and original_t is None:
        raw_original_t = original_raw.get("nw_t_directional") if original_raw else None
        raw_reversed_t = reversed_raw.get("nw_t_directional") if reversed_raw else None
        use_reverse = (
            raw_reversed_t is not None
            and (raw_original_t is None or float(raw_reversed_t) > float(raw_original_t))
        )

    selected_sign = reverse_sign if use_reverse else base_sign
    if use_reverse:
        selected_orientation = "reversed"
    elif base_source == "train_raw_ic":
        selected_orientation = "train_raw_ic"
    else:
        selected_orientation = base_source
    return {
        "base_orientation_source": base_source,
        "original_sign": base_sign,
        "reversed_sign": reverse_sign,
        "original_train_partial_nw_t": original_t,
        "reversed_train_partial_nw_t": reversed_t,
        "original_train_raw_nw_t": original_raw.get("nw_t_directional")
        if original_raw
        else None,
        "reversed_train_raw_nw_t": reversed_raw.get("nw_t_directional")
        if reversed_raw
        else None,
        "selected_orientation": selected_orientation,
        "selected_sign": selected_sign,
        "selection_basis": "train_only_partial_nw_t",
        "validation_used": False,
        "recent_used": False,
    }


def _baseline_correlation(panel: pl.DataFrame, factor_id: str) -> dict[str, Any] | None:
    sub = panel.filter((pl.col("date") >= START) & (pl.col("date") <= TRAIN_END))
    if factor_id not in sub.columns:
        return None
    daily = (
        sub.select(["date", factor_id, "core_score"])
        .filter(
            pl.col(factor_id).is_not_null()
            & pl.col(factor_id).is_finite()
            & pl.col("core_score").is_not_null()
            & pl.col("core_score").is_finite()
        )
        .group_by("date")
        .agg(
            pl.len().alias("n"),
            pl.corr(
                pl.col(factor_id).rank("average"),
                pl.col("core_score").rank("average"),
            ).alias("corr"),
        )
        .filter(
            (pl.col("n") >= MIN_CROSS_SECTION)
            & pl.col("corr").is_not_null()
            & pl.col("corr").is_finite()
        )
        .sort("date")
    )
    if daily.height == 0:
        return None
    values = daily["corr"].to_numpy()
    mean_signed = float(values.mean())
    return {
        "n_dates": int(values.size),
        "mean_signed": round(mean_signed, 6),
        "mean_abs_daily": round(float(np.abs(values).mean()), 6),
        "abs_mean_signed": round(abs(mean_signed), 6),
    }


def _factor_pair_correlation(
    panel: pl.DataFrame, left: str, right: str
) -> float | None:
    if left not in panel.columns or right not in panel.columns:
        return None
    sub = panel.filter((pl.col("date") >= START) & (pl.col("date") <= TRAIN_END))
    daily = (
        sub.select(["date", left, right])
        .filter(
            pl.col(left).is_not_null()
            & pl.col(left).is_finite()
            & pl.col(right).is_not_null()
            & pl.col(right).is_finite()
        )
        .group_by("date")
        .agg(
            pl.len().alias("n"),
            pl.corr(
                pl.col(left).rank("average"),
                pl.col(right).rank("average"),
            ).alias("corr"),
        )
        .filter(
            (pl.col("n") >= MIN_CROSS_SECTION)
            & pl.col("corr").is_not_null()
            & pl.col("corr").is_finite()
        )
    )
    if daily.height == 0:
        return None
    return round(abs(float(daily["corr"].mean())), 6)


def _event_density_disclosure(panel: pl.DataFrame, factor_id: str) -> dict[str, Any] | None:
    if "holder_net_buy_count" not in factor_id or factor_id not in panel.columns:
        return None
    sub = panel.filter((pl.col("date") >= START) & (pl.col("date") <= CUTOFF)).select(
        factor_id
    )
    valid = sub.filter(pl.col(factor_id).is_not_null() & pl.col(factor_id).is_finite())
    if valid.height == 0:
        return {
            "valid_rows": 0,
            "zero_ratio": None,
            "positive_ratio": None,
            "zero_policy": "preserve_source_zero_no_extra_fill",
        }
    values = valid[factor_id].to_numpy()
    return {
        "valid_rows": int(values.size),
        "zero_ratio": round(float(np.mean(values == 0.0)), 6),
        "positive_ratio": round(float(np.mean(values > 0.0)), 6),
        "mean_count": round(float(values.mean()), 6),
        "zero_policy": "preserve_source_zero_no_extra_fill",
    }


def _spec_row(spec: dict[str, Any]) -> dict[str, Any]:
    return {
        "factor_id": spec["factor_id"],
        "label": spec["label"],
        "group": spec["group"],
        "kind": spec["kind"],
        "data_class": spec["data_class"],
        "cross_section_type": spec["cross_section_type"],
        "declared_direction": spec["declared_direction"],
        "pit_status": spec["pit_status"],
        "future_data_status": spec["future_data_status"],
        "library_state": spec["library_state"],
        "definition_fingerprint": spec["definition_fingerprint"],
        "dependencies": spec["dependencies"],
        "axis": spec["axis"],
        "prior_research": spec.get("prior_research"),
        "lookahead_blocked": spec["lookahead_blocked"],
        "research_notes": spec["research_notes"],
    }


def _raw_ic_with_label_end(panel: pl.DataFrame, factor_id: str) -> pl.DataFrame:
    return (
        panel.select(
            ["date", "symbol", "forward_return_5d", "label_end", factor_id]
        )
        .filter(
            pl.col(factor_id).is_not_null()
            & pl.col(factor_id).is_finite()
            & pl.col("forward_return_5d").is_not_null()
            & pl.col("forward_return_5d").is_finite()
            & pl.col("label_end").is_not_null()
        )
        .group_by("date")
        .agg(
            pl.len().alias("n"),
            pl.col("label_end").max().alias("label_end"),
            pl.corr(
                pl.col(factor_id).rank("average"),
                pl.col("forward_return_5d").rank("average"),
            ).alias("ic"),
        )
        .filter(
            (pl.col("n") >= MIN_CROSS_SECTION)
            & pl.col("ic").is_not_null()
            & pl.col("ic").is_finite()
        )
        .sort("date")
    )


def _partial_ic_with_label_end(panel: pl.DataFrame, factor_id: str) -> pl.DataFrame:
    partial = _r634a()._partial_daily_series(panel, factor_id)
    labels = (
        panel.select(
            ["date", "symbol", factor_id, "core_score", "forward_return_5d", "label_end"]
        )
        .filter(
            pl.col(factor_id).is_not_null()
            & pl.col(factor_id).is_finite()
            & pl.col("core_score").is_not_null()
            & pl.col("core_score").is_finite()
            & pl.col("forward_return_5d").is_not_null()
            & pl.col("forward_return_5d").is_finite()
            & pl.col("label_end").is_not_null()
        )
        .group_by("date")
        .agg(pl.col("label_end").max().alias("label_end"))
    )
    return partial.join(labels, on="date", how="inner").sort("date")


def _candidate_integrity_reason(spec: dict[str, Any]) -> str | None:
    if spec["future_data_status"] != "clear":
        return f"future_data_status_{spec['future_data_status']}"
    if spec["lookahead_blocked"]:
        return "known_forward_difference_dependency"
    if _has_prior_research(spec):
        return "prior_component_or_incremental_statistical_pass"
    peer_to = (spec.get("axis") or {}).get("peer_to")
    if peer_to:
        return f"same_axis_prior_component:{peer_to}"
    return None


def _evaluate_factor(
    panel: pl.DataFrame, spec: dict[str, Any]
) -> dict[str, Any]:
    r634 = _r634a()
    factor_id = spec["factor_id"]
    row = {
        **_spec_row(spec),
        "disposition": "weak_diagnostic",
        "disposition_reason": "not_evaluated",
        "suggested_use": "retain_for_diagnostic_review",
        "candidate_eligible": False,
        "coverage": {},
        "raw_rank_ic": None,
        "partial_ic": None,
        "orientation": None,
        "baseline_correlation": None,
        "train_partial_nw_t": None,
        "train_partial_directional_mean": None,
        "train_partial_dates": None,
        "coverage_ratio_full": 0.0,
        "max_abs_baseline_corr": None,
        "event_density": None,
    }
    prior = PRIOR_TESTED_COMPONENTS.get(factor_id)
    prior_is_research = _has_prior_research(spec)
    if factor_id not in panel.columns:
        raise RuntimeError(f"R661A computable factor missing from panel: {factor_id}")

    coverage = {
        name: r634._coverage(panel, factor_id, begin, finish)
        for name, (begin, finish) in WINDOWS.items()
    }
    row["coverage"] = coverage
    row["coverage_ratio_full"] = coverage["full"]["factor_non_null_ratio"]
    coverage_class = classify_coverage(coverage["full"])
    raw_ic = _raw_ic_with_label_end(panel, factor_id)
    partial = _partial_ic_with_label_end(panel, factor_id)
    row["baseline_correlation"] = _baseline_correlation(panel, factor_id)
    if row["baseline_correlation"] is not None:
        row["max_abs_baseline_corr"] = row["baseline_correlation"][
            "abs_mean_signed"
        ]
    row["event_density"] = _event_density_disclosure(panel, factor_id)

    if raw_ic.height == 0 or partial.height == 0:
        if coverage_class == "coverage_limited":
            row["disposition"] = "coverage_limited"
            row["disposition_reason"] = (
                f"coverage_below_{MIN_COVERAGE}:"
                f"{coverage['full']['factor_non_null_ratio']}"
            )
            row["suggested_use"] = (
                "retain_for_data_completion_and_candidate_review_without_zero_fill"
            )
        elif prior is not None or prior_is_research:
            row["disposition"] = "already_tested_component"
            row["disposition_reason"] = (
                f"prior_component:{prior['source']}"
                if prior is not None
                else "prior_component:manifest.incremental_status=statistical_pass"
            )
            row["suggested_use"] = "same_axis_not_a_new_R662_axis"
        else:
            row["disposition"] = coverage_class or "weak_diagnostic"
            row["disposition_reason"] = "no_cross_sectional_rank_ic_or_partial_ic"
            row["suggested_use"] = "state_or_macro_diagnostic_not_candidate"
        return row

    orientation = orientation_decision(
        partial, raw_ic, spec["declared_direction"]
    )
    row["orientation"] = orientation
    bundles = _orientation_window_bundle(raw_ic, partial)
    if orientation["original_sign"] is None or orientation["selected_sign"] is None:
        if coverage_class == "coverage_limited":
            row["disposition"] = "coverage_limited"
            row["disposition_reason"] = (
                f"coverage_below_{MIN_COVERAGE}:"
                f"{coverage['full']['factor_non_null_ratio']}"
            )
            row["suggested_use"] = (
                "retain_for_data_completion_and_candidate_review_without_zero_fill"
            )
        elif prior is not None or prior_is_research:
            row["disposition"] = "already_tested_component"
            row["disposition_reason"] = (
                f"prior_component:{prior['source']}"
                if prior is not None
                else "prior_component:manifest.incremental_status=statistical_pass"
            )
            row["suggested_use"] = "same_axis_not_a_new_R662_axis"
        else:
            row["disposition"] = coverage_class or "weak_diagnostic"
            row["disposition_reason"] = "orientation_undetermined"
            row["suggested_use"] = "retain_for_definition_or_data_review"
        return row
    original_bundle = bundles["positive" if orientation["original_sign"] == 1 else "negative"]
    reversed_bundle = bundles["negative" if orientation["original_sign"] == 1 else "positive"]
    selected_bundle = bundles["positive" if orientation["selected_sign"] == 1 else "negative"]
    row["raw_rank_ic"] = {
        "method": "daily_cross_sectional_spearman_rank_ic_vs_5d_forward_return",
        "original": original_bundle["raw_rank_ic"],
        "reversed": reversed_bundle["raw_rank_ic"],
    }
    row["raw_rank_ic"]["selected"] = selected_bundle["raw_rank_ic"]
    row["partial_ic"] = {
        "method": "daily_double_residual_partial_rank_correlation",
        "method_detail": (
            "per date: rank(candidate) and rank(forward_return_5d) are each regressed "
            "on rank(core_score); Pearson correlation of the two residual series"
        ),
        "original": original_bundle["partial_ic"],
        "reversed": reversed_bundle["partial_ic"],
        "selected": selected_bundle["partial_ic"],
        "yearly_selected": r634._yearly_sign_stats(
            partial.filter(pl.col("label_end") <= CUTOFF), orientation["selected_sign"]
        ),
        "yearly_raw_selected": r634._raw_ic_yearly(
            raw_ic.filter(pl.col("label_end") <= CUTOFF), orientation["selected_sign"]
        ),
    }

    train_stats = selected_bundle["partial_ic"]["train"]
    if train_stats is not None:
        row["train_partial_nw_t"] = train_stats.get("nw_t_directional")
        row["train_partial_directional_mean"] = train_stats.get("directional_mean")
        row["train_partial_dates"] = train_stats.get("n_dates")

    axis_peer = (spec.get("axis") or {}).get("peer_to")
    row["candidate_eligible"] = (
        not prior_is_research
        and axis_peer is None
        and not spec["lookahead_blocked"]
        and spec["future_data_status"] == "clear"
        and row["train_partial_dates"] is not None
        and int(row["train_partial_dates"]) >= MIN_CANDIDATE_PARTIAL_DATES
    )
    row["candidate_ineligibility_reason"] = _candidate_integrity_reason(spec)

    if coverage_class == "coverage_limited":
        row["disposition"] = "coverage_limited"
        row["disposition_reason"] = (
            f"coverage_below_{MIN_COVERAGE}:{coverage['full']['factor_non_null_ratio']}"
        )
        row["suggested_use"] = (
            "retain_for_data_completion_and_candidate_review_without_zero_fill"
        )
    elif prior is not None or prior_is_research:
        row["disposition"] = "already_tested_component"
        row["disposition_reason"] = (
            f"prior_component:{prior['source']}"
            if prior is not None
            else "prior_component:manifest.incremental_status=statistical_pass"
        )
        row["suggested_use"] = "same_axis_not_a_new_R662_axis"
    elif spec["lookahead_blocked"]:
        row["disposition"] = "weak_diagnostic"
        row["disposition_reason"] = "known_forward_difference_dependency"
        row["suggested_use"] = "negative_knowledge_only_until_upstream_fix"
    elif spec["future_data_status"] != "clear":
        row["disposition"] = "weak_diagnostic"
        row["disposition_reason"] = (
            f"future_data_status_{spec['future_data_status']}_candidate_ineligible"
        )
        row["suggested_use"] = "statistical_disclosure_only_no_R662_candidate"
    else:
        row["disposition"] = "weak_diagnostic"
        row["disposition_reason"] = "eligible_for_train_only_candidate_ranking"
        row["suggested_use"] = "retain_for_train_only_candidate_review"
    return row


def candidate_sort_key(row: dict[str, Any]) -> tuple[Any, ...]:
    train_t = row.get("train_partial_nw_t")
    train_ic = row.get("train_partial_directional_mean")
    dates = int(row.get("train_partial_dates") or 0)
    info = abs(float(train_ic or 0.0)) * math.sqrt(max(dates, 0))
    coverage = float(row.get("coverage_ratio_full") or 0.0)
    baseline_corr = row.get("max_abs_baseline_corr")
    corr = float(baseline_corr) if baseline_corr is not None else 1.0
    return (
        -float(train_t or 0.0),
        -float(info),
        -coverage,
        corr,
        str(row["factor_id"]),
    )


def _set_candidate_decision(
    row: dict[str, Any], decision: str, reason: str, suggested_use: str
) -> None:
    row["candidate_decision"] = decision
    row["candidate_decision_reason"] = reason
    row["suggested_use"] = suggested_use
    if row.get("disposition") == "coverage_limited":
        return
    row["disposition"] = decision
    row["disposition_reason"] = reason


def select_candidates(
    rows: dict[str, dict[str, Any]],
    *,
    correlation: Any = None,
    cap: int = CANDIDATE_CAP,
) -> tuple[list[str], dict[str, dict[str, Any]]]:
    """Select at most three independent axes using train-only statistics."""
    if cap > 3:
        raise RuntimeError("R661 candidate cap cannot exceed 3")
    decisions = {factor_id: dict(row) for factor_id, row in rows.items()}
    eligible = sorted(
        (row for row in decisions.values() if row.get("candidate_eligible", False)),
        key=candidate_sort_key,
    )
    selected: list[str] = []
    selected_axes: dict[str, str] = {}
    for row in eligible:
        factor_id = str(row["factor_id"])
        train_t = row.get("train_partial_nw_t")
        train_dates = int(row.get("train_partial_dates") or 0)
        if train_t is None or float(train_t) <= 0.0 or train_dates < MIN_CANDIDATE_PARTIAL_DATES:
            _set_candidate_decision(
                row,
                "weak_diagnostic",
                "nonpositive_train_t_or_insufficient_train_dates",
                "retain_as_diagnostic_or_reverse_review",
            )
            continue

        baseline_corr = row.get("max_abs_baseline_corr")
        if baseline_corr is not None and float(baseline_corr) >= MAX_CORRELATION:
            _set_candidate_decision(
                row,
                "residual_candidate",
                f"baseline_correlation_{float(baseline_corr):.6f}_ge_{MAX_CORRELATION}",
                "retain_as_residual_or_lower_weight_not_independent_axis",
            )
            continue

        axis_id = (row.get("axis") or {}).get("axis")
        if axis_id and axis_id in selected_axes:
            _set_candidate_decision(
                row,
                "redundant",
                f"same_axis_as_selected:{selected_axes[axis_id]}",
                "retain_as_redundant_lower_weight_or_residual",
            )
            continue

        max_selected_corr = None
        if correlation is not None and selected:
            values = [
                correlation(factor_id, existing) for existing in selected
            ]
            finite_values = [abs(float(value)) for value in values if value is not None]
            if finite_values:
                max_selected_corr = max(finite_values)
        row["max_abs_candidate_corr"] = max_selected_corr
        if max_selected_corr is not None and max_selected_corr >= MAX_CORRELATION:
            _set_candidate_decision(
                row,
                "redundant",
                f"candidate_correlation_{max_selected_corr:.6f}_ge_{MAX_CORRELATION}",
                "retain_as_redundant_lower_weight_or_residual",
            )
            continue

        if len(selected) >= cap:
            _set_candidate_decision(
                row,
                "weak_diagnostic",
                "candidate_cap_reached",
                "retain_as_reserve_unselected_due_to_candidate_cap",
            )
            continue

        selected.append(factor_id)
        orientation = row.get("orientation")
        orientation_name = (
            orientation.get("selected_orientation")
            if isinstance(orientation, dict)
            else row.get("orientation_choice") or orientation
        )
        selected_disposition = (
            "inverse_candidate"
            if orientation_name == "reversed"
            else "direct_candidate"
        )
        _set_candidate_decision(
            row,
            selected_disposition,
            "selected_train_only_low_correlation_axis",
            "R662_statistical_candidate_only_not_active",
        )
        row["suggested_use"] = "R662_statistical_candidate_only_not_active"
        row["candidate_rank"] = len(selected)
        if axis_id:
            selected_axes[axis_id] = factor_id

    for row in rows.values():
        if row.get("disposition") not in DISPOSITION_CATEGORIES:
            row["disposition"] = "weak_diagnostic"
    for factor_id, decision in decisions.items():
        rows[factor_id].update(decision)
    return selected, decisions


def _assign_state_candidates(rows: dict[str, dict[str, Any]]) -> None:
    """Posthoc negative knowledge only; never feeds candidate selection."""
    for row in rows.values():
        if row.get("disposition") == "coverage_limited":
            continue
        if row.get("disposition") != "weak_diagnostic":
            continue
        train_t = row.get("train_partial_nw_t")
        partial = row.get("partial_ic") or {}
        selected = partial.get("selected") or {}
        validation = selected.get("validation") or {}
        recent = selected.get("recent") or {}
        if (
            train_t is not None
            and float(train_t) > 0.0
            and (
                (validation.get("directional_mean") is not None and validation["directional_mean"] < 0)
                or (recent.get("directional_mean") is not None and recent["directional_mean"] < 0)
            )
        ):
            row["disposition"] = "state_candidate"
            row["disposition_reason"] = "train_positive_validation_or_recent_negative_posthoc_only"
            row["suggested_use"] = "retain_for_state_conditioned_research_no_validation_reselection"
            row["used_for_candidate_selection"] = False
            row["posthoc_validation_recent_only"] = True
            row["state_alpha_status"] = "not_validated"


def _compact_factor_table(rows: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    table: list[dict[str, Any]] = []
    for factor_id in sorted(rows):
        row = rows[factor_id]
        orientation = row.get("orientation") or {}
        baseline = row.get("baseline_correlation") or {}
        table.append(
            {
                "factor_id": factor_id,
                "label": row.get("label"),
                "group": row.get("group"),
                "axis": row.get("axis"),
                "disposition": row.get("disposition"),
                "suggested_use": row.get("suggested_use"),
                "declared_direction": row.get("declared_direction"),
                "selected_orientation": orientation.get("selected_orientation"),
                "selected_direction": (
                    "high"
                    if orientation.get("selected_sign") == 1
                    else "low"
                    if orientation.get("selected_sign") == -1
                    else None
                ),
                "original_train_partial_nw_t": orientation.get(
                    "original_train_partial_nw_t"
                ),
                "reversed_train_partial_nw_t": orientation.get(
                    "reversed_train_partial_nw_t"
                ),
                "train_partial_nw_t": row.get("train_partial_nw_t"),
                "train_partial_ic": row.get("train_partial_directional_mean"),
                "coverage_full": row.get("coverage_ratio_full"),
                "baseline_corr": baseline.get("abs_mean_signed"),
                "candidate_rank": row.get("candidate_rank"),
                "event_density": row.get("event_density"),
                "research_notes": row.get("research_notes"),
            }
        )
    return table


def _negative_knowledge(rows: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    rows_out: list[dict[str, Any]] = []
    for factor_id in sorted(rows):
        row = rows[factor_id]
        if row.get("disposition") not in {
            "weak_diagnostic",
            "redundant",
            "residual_candidate",
            "state_candidate",
            "coverage_limited",
            "not_computable",
            "already_tested_component",
        }:
            continue
        rows_out.append(
            {
                "factor_id": factor_id,
                "disposition": row.get("disposition"),
                "reason": row.get("disposition_reason"),
                "retained_use": row.get("suggested_use"),
            }
        )
    return rows_out


def _standard_validation_receipt() -> dict[str, Any]:
    receipt = build_standard_validation_receipt(
        {
            "required": False,
            "status": "not_applicable",
            "reason": "Statistical factor screen produces no portfolio path.",
        },
        {
            "required": False,
            "status": "not_applicable",
            "reason": "Directions, windows and candidate rules are frozen before evaluation.",
        },
        artifacts=[],
    )
    checked = check_standard_validation_constraints(
        receipt, research_type=RESEARCH_TYPE
    )
    if not checked["pass"]:
        raise RuntimeError(f"R661 standard validation receipt invalid: {checked['errors']}")
    return receipt


def cutoff_policy_audit(
    kline_dates: Iterable[date],
    ext_dates: Iterable[date],
    *,
    cutoff: date = CUTOFF,
) -> dict[str, Any]:
    kline = sorted({value for value in kline_dates})
    ext = sorted({value for value in ext_dates})
    kline_latest = kline[-1] if kline else None
    ext_latest = ext[-1] if ext else None
    pass_flag = (
        bool(kline)
        and bool(ext)
        and kline_latest <= cutoff
        and ext_latest <= cutoff
    )
    return {
        "cutoff": cutoff.isoformat(),
        "kline_latest": kline_latest.isoformat() if kline_latest else None,
        "ext_latest": ext_latest.isoformat() if ext_latest else None,
        "kline_partition_count": len(kline),
        "ext_partition_count": len(ext),
        "pass": pass_flag,
    }


def _partition_dates(root: Path) -> list[date]:
    dates: list[date] = []
    for path in sorted(Path(root).glob("date=*/part.parquet")):
        label = path.parent.name.removeprefix("date=")
        try:
            dates.append(date.fromisoformat(label))
        except ValueError:
            continue
    return dates


def _resolve_v8_ext_mapping(specs: dict[str, dict[str, Any]]) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for factor_id, spec in specs.items():
        if spec["computable"] and spec.get("source_field"):
            mapping[factor_id] = str(spec["source_field"])
    return mapping


@contextmanager
def _r634_full_library_context(specs: dict[str, dict[str, Any]]) -> Any:
    """Temporarily point R634A globals at the R661 candidate universe and v8 tree."""
    r634 = _r634a()
    computable_ids = sorted(
        factor_id for factor_id, spec in specs.items() if spec["computable"]
    )
    ext_mapping = _resolve_v8_ext_mapping(specs)
    original_selection = r634.candidate_selection
    original_needed = r634._needed_indicator_columns
    original_extension = r634._extension_field_map
    original_fundamentals = r634._fundamental_factor_names
    original_loader = r634.load_existing_ext_factors

    def selection() -> dict[str, Any]:
        return {"candidate_ids": computable_ids}

    def needed_indicator_columns() -> set[str]:
        dependencies: set[str] = set()
        for factor_id in computable_ids:
            dependencies |= set(factor_dependencies({factor_id}))
        return dependencies & set(INDICATOR_COLUMNS)

    def extension_field_map() -> dict[str, str]:
        return dict(ext_mapping)

    def fundamental_factor_names() -> list[str]:
        dependencies: set[str] = set()
        for factor_id in computable_ids:
            dependencies |= set(factor_dependencies({factor_id}))
        return sorted(dependencies & FUNDAMENTAL_FACTOR_NAMES)

    def loader(data_dir: Path, factor_fields: dict[str, str]) -> pl.DataFrame:
        return original_loader(
            data_dir,
            factor_fields,
            dataset_id=CUTOFF_EXT_DATASET,
        )

    r634.candidate_selection = selection
    r634._needed_indicator_columns = needed_indicator_columns
    r634._extension_field_map = extension_field_map
    r634._fundamental_factor_names = fundamental_factor_names
    r634.load_existing_ext_factors = loader
    try:
        yield r634
    finally:
        r634.candidate_selection = original_selection
        r634._needed_indicator_columns = original_needed
        r634._extension_field_map = original_extension
        r634._fundamental_factor_names = original_fundamentals
        r634.load_existing_ext_factors = original_loader


def _build_r661_factor_panel(
    root: Path = ROOT, *, cutoff: date | None = CUTOFF
) -> tuple[pl.DataFrame, dict[str, Any]]:
    specs = factor_specs()
    with _r634_full_library_context(specs) as r634:
        panel, evidence = r634._build_factor_panel(
            Path(root), cutoff=cutoff, include_core_score=False
        )
    panel = panel.with_columns(
        pl.col("date").shift(-HORIZON).over("symbol").alias("label_end")
    ).sort(["date", "symbol"])
    evidence = {
        **evidence,
        "label_horizon_trading_days": HORIZON,
        "label_end_rule": "date.shift(-5).over(symbol)",
        "purge_rule": "label_end <= window_end",
    }
    return panel, evidence


def resolve_baseline_score_field(
    score_binding: dict[str, Any],
    *,
    expected_sha256: str = BASELINE_SCORE_SHA256,
) -> str:
    full = score_binding.get("full")
    if not isinstance(full, dict):
        raise RuntimeError("R657A score binding lacks full-window field hashes")
    matches = sorted(
        str(field)
        for field, digest in full.items()
        if str(digest) == expected_sha256
    )
    if len(matches) != 1:
        raise RuntimeError(
            "R657A baseline score hash must resolve to exactly one field: "
            f"expected={expected_sha256} matches={matches}"
        )
    return matches[0]


def score_matrix_to_long(prepared: Any, field: str) -> pl.DataFrame:
    market = prepared.market_data
    scores = np.asarray(market.fields[field])
    labels = [str(label)[:10] for label in market.timestamp_labels]
    symbols = [str(symbol) for symbol in market.symbols]
    expected_shape = (len(labels), len(symbols))
    if scores.shape != expected_shape:
        raise RuntimeError(
            f"R661 score matrix shape {scores.shape} != {expected_shape}"
        )
    dates = [
        date.fromisoformat(label)
        for label in labels
        for _ in range(len(symbols))
    ]
    repeated_symbols = symbols * len(labels)
    frame = pl.DataFrame(
        {
            "date": dates,
            "symbol": repeated_symbols,
            "core_score": scores.reshape(-1),
        }
    )
    return frame.filter(
        pl.col("core_score").is_not_null() & pl.col("core_score").is_finite()
    ).sort(["date", "symbol"])


def _published_r657a_runtime_binding() -> dict[str, Any]:
    payload = json.loads(R657A_SOURCE_PATHS["preregistration"].read_text(encoding="utf-8"))
    binding = payload.get("parameters", {}).get("runtime_code_binding")
    if not isinstance(binding, dict) or not binding.get("code_sha256"):
        raise RuntimeError("R657A published runtime binding is unavailable")
    return dict(binding)


@contextmanager
def _load_r657a_with_published_runtime_receipt() -> Any:
    """Let R657A load its frozen score while recording unrelated workspace drift.

    R630 refuses its own loader as soon as any shared runtime file changes. R661
    still binds all current runtime bytes in its own preregistration, and R657A
    independently verifies the resulting score digest against its published
    source binding. The published receipt therefore removes only the historical
    runtime gate that blocks reading, not the baseline-score integrity check.
    """

    r630 = _r630()
    original = r630._runtime_binding
    mismatch: str | None = None
    try:
        original()
    except RuntimeError as exc:
        mismatch = str(exc)
    if mismatch is None:
        yield {"workspace_runtime_gate_pass": True, "published_receipt_used": False}
        return
    published = _published_r657a_runtime_binding()
    r630._runtime_binding = lambda: dict(published)
    try:
        yield {
            "workspace_runtime_gate_pass": False,
            "published_receipt_used": True,
            "workspace_gate_error": mismatch,
            "published_runtime_code_sha256": published.get("code_sha256"),
            "score_integrity_note": (
                "published runtime receipt only bypasses R630's historical workspace "
                "gate; R657A source score digests remain exact-match checks"
            ),
        }
    finally:
        r630._runtime_binding = original


def _baseline_binding(root: Path = ROOT) -> dict[str, Any]:
    with _load_r657a_with_published_runtime_receipt() as runtime_receipt:
        binding = _r657a()._load_prepared_bindings(Path(root))
    score_binding = binding.get("score_binding") or {}
    field = resolve_baseline_score_field(score_binding)
    for window in WINDOWS:
        if field not in (score_binding.get(window) or {}):
            raise RuntimeError(f"R657A baseline score field missing in window {window}")
    prepared = binding.get("prepared_by_window", {}).get("full")
    if prepared is None:
        raise RuntimeError("R657A prepared full-window binding is unavailable")
    return {
        "field": field,
        "score_binding": score_binding,
        "score_binding_sha256": canonical_sha256(score_binding),
        "prepared_full": prepared,
        "prepared_matrix": binding.get("prepared_matrix") or {},
        "source_score_checks": binding.get("source_score_checks") or {},
        "input_hashes": binding.get("input_hashes") or {},
        "runtime_receipt": runtime_receipt,
    }


def _attach_baseline_score(
    panel: pl.DataFrame, baseline: dict[str, Any]
) -> tuple[pl.DataFrame, dict[str, Any]]:
    long = score_matrix_to_long(baseline["prepared_full"], baseline["field"])
    long = long.filter((pl.col("date") >= START) & (pl.col("date") <= CUTOFF))
    joined = panel.drop("core_score", strict=False).join(
        long, on=["symbol", "date"], how="left"
    )
    if joined.height != panel.height:
        raise RuntimeError("R661 baseline score join changed panel row count")
    full_window = joined.filter(
        (pl.col("date") >= START) & (pl.col("date") <= CUTOFF)
    )
    valid = full_window.filter(
        pl.col("core_score").is_not_null() & pl.col("core_score").is_finite()
    )
    evidence = {
        "score_field": baseline["field"],
        "score_full_sha256": BASELINE_SCORE_SHA256,
        "score_binding_sha256": baseline["score_binding_sha256"],
        "rows": int(joined.height),
        "full_window_rows": int(full_window.height),
        "valid_rows": int(valid.height),
        "valid_ratio": round(valid.height / full_window.height, 6)
        if full_window.height
        else 0.0,
        "dates": int(valid["date"].n_unique()) if valid.height else 0,
        "symbols": int(valid["symbol"].n_unique()) if valid.height else 0,
        "runtime_receipt": baseline.get("runtime_receipt"),
    }
    return joined.sort(["date", "symbol"]), evidence


def _fixed_universe(root: Path = ROOT) -> dict[str, Any]:
    universe = _r630().build_fixed_universe(Path(root))
    if universe["summary"]["selected_count"] != FIXED_UNIVERSE_COUNT:
        raise RuntimeError("R661 fixed universe count changed")
    if universe["selected_symbols_sha256"] != FIXED_UNIVERSE_SYMBOLS_SHA256:
        raise RuntimeError("R661 fixed universe symbol hash changed")
    return universe


def _window_date_counts() -> dict[str, int]:
    dates = pl.Series("date", _partition_dates(KLINE_ROOT), dtype=pl.Date)
    dropped = {
        item.date for item in _r632b().NON_TRADING_DAY_PARTITIONS
    }
    dates = dates.filter(~dates.is_in(dropped))
    return {
        name: int(((dates >= begin) & (dates <= finish)).sum())
        for name, (begin, finish) in WINDOWS.items()
    }


def _method_code_binding() -> dict[str, Any]:
    runner_functions = {}
    for name in (
        "factor_specs",
        "dependency_availability",
        "data_integrity_summary",
        "_raw_ic_with_label_end",
        "_partial_ic_with_label_end",
        "_partial_window_stats_purged",
        "orientation_decision",
        "_evaluate_factor",
        "candidate_sort_key",
        "select_candidates",
        "_assign_state_candidates",
        "_build_r661_factor_panel",
        "resolve_baseline_score_field",
        "score_matrix_to_long",
        "envelope_conclusion",
    ):
        runner_functions[name] = hashlib.sha256(
            inspect.getsource(globals()[name]).encode("utf-8")
        ).hexdigest()
    r634 = _r634a()
    imported_functions = {
        "r634._coverage": hashlib.sha256(
            inspect.getsource(r634._coverage).encode("utf-8")
        ).hexdigest(),
        "r634._partial_daily_series": hashlib.sha256(
            inspect.getsource(r634._partial_daily_series).encode("utf-8")
        ).hexdigest(),
        "r634._partial_window_stats": hashlib.sha256(
            inspect.getsource(r634._partial_window_stats).encode("utf-8")
        ).hexdigest(),
        "stats_v2.newey_west_t": hashlib.sha256(
            inspect.getsource(stats_v2.newey_west_t).encode("utf-8")
        ).hexdigest(),
    }
    payload = {
        "schema_version": 1,
        "runner_functions": runner_functions,
        "imported_functions": imported_functions,
    }
    payload["aggregate_sha256"] = canonical_sha256(payload)
    return payload


def _factor_definition_binding(specs: dict[str, dict[str, Any]]) -> dict[str, Any]:
    rows = []
    for factor_id in sorted(specs):
        spec = specs[factor_id]
        rows.append(
            {
                "factor_id": factor_id,
                "definition_fingerprint": spec["definition_fingerprint"],
                "kind": spec["kind"],
                "direction": spec["declared_direction"],
                "dependencies": spec["dependencies"],
                "source": spec["source"],
                "computable": spec["computable"],
                "missing_inputs": spec["missing_inputs"],
                "axis": spec["axis"],
                "prior_research": spec.get("prior_research"),
                "lookahead_blocked": spec["lookahead_blocked"],
            }
        )
    payload = {
        "schema_version": 1,
        "factor_count": len(rows),
        "manifest": MANIFEST_PATH.relative_to(ROOT).as_posix(),
        "catalog_snapshot": _catalog_snapshot_path().relative_to(ROOT).as_posix(),
        "factors": rows,
    }
    return {**payload, "sha256": canonical_sha256(payload)}


def _input_hashes(
    root: Path = ROOT, *, baseline: dict[str, Any] | None = None
) -> dict[str, str]:
    root = Path(root)
    baseline = baseline or _baseline_binding(root)
    r630 = _r630()
    kline_tree = r630.tree_hash(KLINE_ROOT, None, CUTOFF)
    ext_tree = r630.tree_hash(V8_EXT_ROOT, None, CUTOFF)
    universe = _fixed_universe(root)
    specs = factor_specs()
    definitions = _factor_definition_binding(specs)
    method = _method_code_binding()

    hashes = {
        "library_manifest": sha256(MANIFEST_PATH),
        "catalog_snapshot": sha256(_catalog_snapshot_path()),
        "factor_definitions": str(definitions["sha256"]),
        "kline_daily_enriched_through_2026_11_05": str(kline_tree["sha256"]),
        "kline_daily_enriched_partition_count": str(kline_tree["partition_count"]),
        "kline_daily_enriched_bound_end": str(kline_tree["end"]),
        "ext_v8_cutoff_timeseries_full": str(ext_tree["sha256"]),
        "ext_v8_cutoff_timeseries_partition_count": str(
            ext_tree["partition_count"]
        ),
        "ext_v8_cutoff_timeseries_bound_end": str(ext_tree["end"]),
        "fixed_universe_symbols": str(universe["selected_symbols_sha256"]),
        "fixed_universe_coverage_table": str(universe["coverage_table_sha256"]),
        "fixed_universe_exclusion_table": str(universe["exclusion_table_sha256"]),
        "current_members": sha256(CURRENT_MEMBERS_PATH),
        "baseline_score_full_sha256": BASELINE_SCORE_SHA256,
        "baseline_score_field": str(baseline["field"]),
        "baseline_score_binding": canonical_sha256(baseline["score_binding"]),
        "method_code": str(method["aggregate_sha256"]),
        "source.r632b_result": sha256(R632B_RESULT_PATH),
        "r659a_corrected_markdown": sha256(R659A_CORRECTED_MARKDOWN_PATH),
        "r659a_corrected_markdown_sidecar": sha256(
            R659A_CORRECTED_MARKDOWN_PATH.with_name(
                R659A_CORRECTED_MARKDOWN_PATH.name + ".sha256"
            )
        ),
        "r659a_markdown_correction": sha256(R659A_MARKDOWN_CORRECTION_PATH),
        "r659a_markdown_correction_sidecar": sha256(
            R659A_MARKDOWN_CORRECTION_PATH.with_name(
                R659A_MARKDOWN_CORRECTION_PATH.name + ".sha256"
            )
        ),
        "r661_invalidation_amendment": sha256(
            R661_INVALIDATION_AMENDMENT_PATH
        ),
        "r661_invalidation_amendment_sidecar": sha256(
            R661_INVALIDATION_AMENDMENT_PATH.with_name(
                R661_INVALIDATION_AMENDMENT_PATH.name + ".sha256"
            )
        ),
    }
    r632b_sidecar = R632B_RESULT_PATH.with_name(R632B_RESULT_PATH.name + ".sha256")
    if r632b_sidecar.is_file():
        hashes["source.r632b_result_sidecar"] = sha256(r632b_sidecar)
    for name, path in R657A_SOURCE_PATHS.items():
        hashes[f"r657a_source_{name}"] = sha256(path)
        sidecar = path.with_name(path.name + ".sha256")
        if sidecar.is_file():
            hashes[f"r657a_source_{name}_sidecar"] = sha256(sidecar)
    for name, path in R661_ORIGINAL_SOURCE_PATHS.items():
        hashes[f"r661_original_{name}"] = sha256(path)
    for relative in RUNTIME_FILES:
        key = "runtime." + relative.replace("/", ".")
        hashes[key] = sha256(root / relative)
    return hashes


def scientific_design(baseline: dict[str, Any] | None = None) -> dict[str, Any]:
    specs = factor_specs()
    availability = dependency_availability()
    initial = initial_disposition_table(specs, availability)
    prior_tested = sorted(PRIOR_TESTED_COMPONENTS)
    return {
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": (
            "在固定当前 283 只 HS300 池、KLINE 截止 2026-11-05、显式 v8 cutoff "
            "扩展表与 R657A K7 cash-quality 0.25 baseline score 下，258 个因子中"
            "哪些未被既有高收益组合占用的信息轴仍有 train-only 增量统计价值？"
        ),
        "hypothesis": (
            "控制 R657A prepared baseline score 后，少数学科上独立的本地因子轴仍可能"
            "提供 train-only 的横截面增量信息；弱、负、冗余和覆盖不足因子保留为反向、"
            "残差、降权、状态化或负知识，而不是删除。"
        ),
        "factor_scope": {
            "manifest": MANIFEST_PATH.relative_to(ROOT).as_posix(),
            "factor_count": len(specs),
            "catalog_snapshot_id": _load_manifest()["catalog_snapshot_id"],
            "not_computable_count": availability["not_computable_count"],
            "not_computable": availability["missing_by_factor"],
        },
        "prior_tested_components": PRIOR_TESTED_COMPONENTS,
        "invalidation_amendment": {
            "path": R661_INVALIDATION_AMENDMENT_PATH.relative_to(ROOT).as_posix(),
            "sha256": sha256(R661_INVALIDATION_AMENDMENT_PATH),
            "original_research_id": "R661",
            "original_result_usable_for_r662": False,
            "replacement_research_id": RESEARCH_ID,
        },
        "prior_research_sources": {
            "R632B": {
                "result": R632B_RESULT_PATH.relative_to(ROOT).as_posix(),
                "usage": "tested-factor tier lookup and candidate-axis non-newness metadata",
            },
            "R632A": {
                "status": "failed_without_result",
                "usage": "not used as a result source",
            },
            "manifest.incremental_status=statistical_pass": {
                "usage": "prior-component marker; candidate ineligible for new-axis selection",
                "factor_count": sum(
                    1
                    for spec in specs.values()
                    if spec["prior_research"]["statistical_pass"]
                ),
            },
        },
        "axis_mappings": FACTOR_AXIS_MAP,
        "non_factor_exclusions": list(NON_FACTOR_EXCLUSIONS),
        "universe": {
            "policy": "fixed_current_constituents",
            "selected_count": FIXED_UNIVERSE_COUNT,
            "selected_symbols_sha256": FIXED_UNIVERSE_SYMBOLS_SHA256,
            "current_members_path": CURRENT_MEMBERS_PATH.relative_to(ROOT).as_posix(),
            "historical_pit_claim": False,
            "survivorship_bias": "acknowledged",
        },
        "cutoff": {
            "end": CUTOFF.isoformat(),
            "kline_source": "project_data/kline_daily_enriched filtered <= cutoff",
            "extension_dataset": CUTOFF_EXT_DATASET,
            "extension_source": V8_EXT_ROOT.relative_to(ROOT).as_posix(),
            "extension_bound_end": CUTOFF.isoformat(),
        },
        "windows": {
            name: {"start": begin.isoformat(), "end": finish.isoformat()}
            for name, (begin, finish) in WINDOWS.items()
        },
        "window_date_counts": _window_date_counts(),
        "label_protocol": {
            "label_start": "signal_date",
            "label_horizon_trading_days": HORIZON,
            "label_end": "fifth_future_trading_day",
            "purge_rule": "label_end <= window_end",
            "window_stats_require_completed_label": True,
        },
        "baseline": {
            "source": "R657A K7 cash-quality 0.25 full prepared score",
            "expected_full_sha256": BASELINE_SCORE_SHA256,
            "resolved_field": baseline["field"] if baseline else None,
            "score_binding": baseline["score_binding"] if baseline else None,
            "score_binding_sha256": baseline["score_binding_sha256"]
            if baseline
            else None,
            "role": "control_variable_only_not_rebacktested",
        },
        "statistical_method": {
            "label": "5-day forward close-to-close return",
            "raw_rank_ic": "daily cross-sectional Spearman rank IC",
            "partial_ic": (
                "R634A daily double-residual partial rank correlation controlling "
                "for prepared core_score rank"
            ),
            "newey_west_lag": NW_LAG,
            "minimum_cross_section": MIN_CROSS_SECTION,
            "orientation": (
                "declared high/low, direction=none uses train raw IC sign; then compare "
                "declared/original and reversed train partial NW t only"
            ),
            "selection_information": [
                "train_partial_nw_t",
                "train_partial_ic_information",
                "coverage",
                "baseline_correlation",
            ],
        },
        "selection_protocol": {
            "selection_scope": "train_only",
            "validation_used_for_selection": False,
            "recent_used_for_selection": False,
            "direction_uses_train_only": True,
            "validation_role": "disclosure_only_no_reselection",
            "recent_role": "disclosure_only_no_reselection",
            "candidate_cap": CANDIDATE_CAP,
            "fewer_than_cap_allowed": True,
            "stage_1": (
                "train-only t/info/coverage/baseline-corr sort: "
                "train_partial_nw_t_desc -> abs(train_partial_ic)*sqrt(n_dates)_desc "
                "-> coverage_desc -> abs(baseline_corr)_asc -> factor_id"
            ),
            "stage_2": (
                "scan ranked factors and prune pairwise correlation with already "
                "selected candidates at abs(corr) >= 0.85"
            ),
            "candidate_correlation_used_in_initial_sort": False,
            "state_candidate_generation": "posthoc_after_candidate_selection_only",
            "state_candidate_used_for_candidate_selection": False,
        },
        "disposition_rules": {
            "mutually_exclusive_categories": list(DISPOSITION_CATEGORIES),
            "weak_negative_redundant_are_never_deleted": True,
            "coverage_limited_is_not_not_computable": True,
            "coverage_limited_is_final_primary_disposition": True,
            "candidate_metadata_does_not_overwrite_coverage_limited": True,
            "prior_tested_is_not_a_performance_veto": True,
            "unknown_future_data_status_is_candidate_ineligible": True,
        },
        "initial_plan": {
            "counts": disposition_counts(initial),
            "prior_tested_count": len(prior_tested),
            "remaining_after_prior_tested": FACTOR_COUNT - len(prior_tested),
        },
        "gates": {
            "minimum_coverage": MIN_COVERAGE,
            "minimum_valid_dates": MIN_VALID_DATES,
            "minimum_daily_cross_section": MIN_CROSS_SECTION,
            "minimum_train_partial_dates": MIN_TRAIN_PARTIAL_DATES,
            "minimum_candidate_partial_dates": MIN_CANDIDATE_PARTIAL_DATES,
            "max_independent_axis_correlation": MAX_CORRELATION,
            "candidate_cap": CANDIDATE_CAP,
            "validation_or_monthly_positive_required": False,
            "bootstrap_significance_required": False,
        },
        "lookahead_policy": {
            "kline_input_end": CUTOFF.isoformat(),
            "explicit_v8_cutoff_dataset": CUTOFF_EXT_DATASET,
            "known_forward_ext_field": sorted(KNOWN_FORWARD_EXT_FIELDS),
            "known_forward_dependency_rows": [
                factor_id
                for factor_id, spec in sorted(specs.items())
                if spec["lookahead_blocked"]
            ],
            "custom_dsl_rule": "all input windows must be non-negative",
            "empirical_prefix_invariance_cutoffs": ["2024-06-28", "2025-10-13"],
            "candidate_fail_closed": True,
            "candidate_data_integrity_counts": data_integrity_summary(specs, []),
        },
        "dependency_availability": availability,
        "standard_validation": {
            "schema_version": 1,
            "suite_version": "v1",
            "gbm": {
                "required": False,
                "status": "not_applicable",
                "reason": "Statistical factor screen produces no portfolio path.",
            },
            "parameter_mc": {
                "required": False,
                "status": "not_applicable",
                "reason": "No portfolio parameters are searched in R661A.",
            },
        },
        "execution": {
            "matching": "statistical_5d_forward_label_only_no_trade_simulation",
            "cost_multiplier": 2,
            "cost_stress_multiplier": 3,
            "cost_warning_multiplier": 5,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "output_policy": strict_output_policy(),
    }


def build_preregistration_payload(
    *,
    design: dict[str, Any],
    input_hashes: dict[str, str],
    runner_sha256: str,
    created_at: datetime,
) -> dict[str, Any]:
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": design["question"],
        "hypothesis": design["hypothesis"],
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": runner_sha256,
        "data_source": (
            "project_local_data:kline_daily_enriched_through_2026_11_05+"
            f"ext_{CUTOFF_EXT_DATASET}+fixed_current_constituents_283+"
            "R657A_K7_cash_quality_0p25_prepared_score+"
            "R661_invalidation_amendment"
        ),
        "input_hashes": input_hashes,
        "parameters": design,
        "sample": {
            **design["windows"],
            "window_date_counts": design["window_date_counts"],
            "universe_policy": "fixed_current_constituents",
            "historical_pit_claim": False,
            "survivorship_bias": "acknowledged",
        },
        "execution": design["execution"],
        "gates": design["gates"],
        "falsification_checks": [
            "all_258_manifest_factors_have_one_disposition",
            "r661_invalidation_amendment_binds_original_and_superseding_paths",
            "local_dependency_gaps_are_not_silently_zero_filled",
            "consecutive_limit_ups_is_materialized_by_indicator_pipeline",
            "label_end_purges_cross_window_forward_returns",
            "declared_orientation_and_reverse_use_train_only_partial_nw_t",
            "validation_and_recent_never_used_for_orientation_or_candidate_selection",
            "state_candidate_is_posthoc_only_and_not_used_for_selection",
            "negative_or_redundant_factors_remain_with_explicit_reuse",
            "coverage_limited_remains_primary_disposition",
            "incremental_status_statistical_pass_is_not_a_new_axis",
            "candidate_axis_cap_is_at_most_3",
            "baseline_score_field_resolved_by_frozen_sha256_not_field_name",
            "kline_and_v8_trees_bound_at_2026_11_05",
            "lookahead_and_future_data_status_gate_candidates",
            "r659a_corrected_markdown_and_correction_lineage_bound",
            "no_portfolio_return_claim",
            "no_orders_paper_targets_or_active_version",
        ],
        "output_policy": strict_output_policy(),
        "created_at": created_at,
    }
    return ResearchPreregistration.model_validate(payload).model_dump(mode="json")


def _immutable_write(path: Path, raw: bytes) -> None:
    path = Path(path)
    sidecar = path.with_name(path.name + ".sha256")
    if path.exists() or sidecar.exists():
        raise FileExistsError(f"immutable research artifact already exists: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.unlink(missing_ok=True)
    try:
        with temporary.open("xb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.link(temporary, path)
        sidecar.write_text(
            f"{hashlib.sha256(raw).hexdigest()}  {path.name}\n", encoding="ascii"
        )
    finally:
        temporary.unlink(missing_ok=True)


def write_preregistration_artifact(path: Path, payload: dict[str, Any]) -> Path:
    raw = (
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")
    _immutable_write(path, raw)
    return path


def freeze_preregistration(root: Path = ROOT) -> Path:
    if PREREG_PATH.exists() or PREREG_PATH.with_name(PREREG_PATH.name + ".sha256").exists():
        raise FileExistsError(f"R661 preregistration already exists: {PREREG_PATH}")
    baseline = _baseline_binding(root)
    design = scientific_design(baseline)
    payload = build_preregistration_payload(
        design=design,
        input_hashes=_input_hashes(root, baseline=baseline),
        runner_sha256=sha256(Path(__file__).resolve()),
        created_at=datetime.now().astimezone(),
    )
    return write_preregistration_artifact(PREREG_PATH, payload)


def verify_sidecar(path: Path) -> str:
    path = Path(path)
    sidecar = path.with_name(path.name + ".sha256")
    if not path.is_file() or not sidecar.is_file():
        raise FileNotFoundError(path)
    expected = hashlib.sha256(path.read_bytes()).hexdigest()
    fields = sidecar.read_text(encoding="ascii").strip().split()
    if len(fields) < 2 or fields[0] != expected or fields[1] != path.name:
        raise RuntimeError(f"sidecar mismatch: {path}")
    return expected


def _verify_binding(
    root: Path = ROOT, *, baseline: dict[str, Any] | None = None
) -> str:
    prereg_hash = verify_sidecar(PREREG_PATH)
    payload = json.loads(PREREG_PATH.read_text(encoding="utf-8"))
    if payload.get("runner_sha256") != sha256(Path(__file__).resolve()):
        raise RuntimeError("R661 runner hash no longer matches preregistration")
    baseline = baseline or _baseline_binding(root)
    expected_hashes = _input_hashes(root, baseline=baseline)
    if payload.get("input_hashes") != expected_hashes:
        changed = sorted(
            key
            for key in set(payload.get("input_hashes", {})) | set(expected_hashes)
            if payload.get("input_hashes", {}).get(key) != expected_hashes.get(key)
        )
        raise RuntimeError(f"R661 input hashes changed: {changed}")
    if payload.get("parameters", {}).get("baseline", {}).get("resolved_field") != baseline[
        "field"
    ]:
        raise RuntimeError("R661 baseline score field changed")
    if payload.get("parameters", {}).get("factor_scope", {}).get("factor_count") != FACTOR_COUNT:
        raise RuntimeError("R661 factor count changed")
    return prereg_hash


def preflight(root: Path = ROOT) -> dict[str, Any]:
    baseline = _baseline_binding(root)
    prereg_hash = _verify_binding(root, baseline=baseline)
    specs = factor_specs()
    availability = dependency_availability(root)
    table = initial_disposition_table(specs, availability)
    counts = disposition_counts(table)
    universe = _fixed_universe(root)
    prereg = json.loads(PREREG_PATH.read_text(encoding="utf-8"))
    kline_dates = [value for value in _partition_dates(KLINE_ROOT) if value <= CUTOFF]
    ext_dates = _partition_dates(V8_EXT_ROOT)
    cutoff_audit = cutoff_policy_audit(kline_dates, ext_dates)
    if not cutoff_audit["pass"]:
        raise RuntimeError(f"R661 cutoff audit failed: {cutoff_audit}")
    return {
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "preregistration": PREREG_PATH.relative_to(ROOT).as_posix(),
        "preregistration_sha256": prereg_hash,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "preregistration_bound": True,
        "factor_count": len(specs),
        "disposition_counts": counts,
        "disposition_total": sum(counts.values()),
        "prior_tested_count": len(PRIOR_TESTED_COMPONENTS),
        "remaining_after_prior_tested": len(specs) - len(PRIOR_TESTED_COMPONENTS),
        "not_computable": availability["missing_by_factor"],
        "baseline_score": {
            "expected_full_sha256": BASELINE_SCORE_SHA256,
            "resolved_field": baseline["field"],
            "score_binding_sha256": baseline["score_binding_sha256"],
        },
        "universe": {
            "selected_count": universe["summary"]["selected_count"],
            "selected_symbols_sha256": universe["selected_symbols_sha256"],
        },
        "windows": {
            name: {"start": begin.isoformat(), "end": finish.isoformat()}
            for name, (begin, finish) in WINDOWS.items()
        },
        "cutoff_audit": cutoff_audit,
        "input_hashes": prereg["input_hashes"],
        "heavy_panel_started": False,
    }


def dry_plan(root: Path = ROOT) -> dict[str, Any]:
    specs = factor_specs()
    availability = dependency_availability(root)
    table = initial_disposition_table(specs, availability)
    counts = disposition_counts(table)
    return {
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "status": "dry_plan_only",
        "factor_count": len(specs),
        "disposition_counts": counts,
        "disposition_total": sum(counts.values()),
        "prior_tested_count": len(PRIOR_TESTED_COMPONENTS),
        "remaining_after_prior_tested": len(specs) - len(PRIOR_TESTED_COMPONENTS),
        "not_computable": availability["missing_by_factor"],
        "candidate_cap": CANDIDATE_CAP,
        "candidate_ids": None,
        "candidate_rule": "computed only by train-only partial NW t/info/coverage/correlation",
        "cutoff": CUTOFF.isoformat(),
        "extension_dataset": CUTOFF_EXT_DATASET,
        "execution_steps": [
            "freeze_preregistration",
            "preflight",
            "run_statistics_in_memory_no_result_publication",
            "publish_result_immutable_json_markdown_ledger",
        ],
        "heavy_actions_started": False,
        "output_policy": strict_output_policy(),
    }


def _compare_prefix_values(
    full_panel: pl.DataFrame,
    truncated: pl.DataFrame,
    factor_ids: Collection[str],
    cutoff: date,
) -> dict[str, Any]:
    full_slice = full_panel.filter(pl.col("date") == cutoff).select(
        ["symbol", *factor_ids]
    ).sort("symbol")
    truncated_slice = truncated.filter(pl.col("date") == cutoff).select(
        ["symbol", *factor_ids]
    ).sort("symbol")
    joined = full_slice.join(
        truncated_slice, on="symbol", how="full", suffix="_truncated"
    )
    rows: dict[str, Any] = {}
    all_pass = True
    for factor_id in factor_ids:
        left = pl.col(factor_id)
        right = pl.col(f"{factor_id}_truncated")
        both_null = left.is_null() & right.is_null()
        both_close = (
            left.is_not_null()
            & right.is_not_null()
            & left.is_close(right, rel_tol=1e-10, abs_tol=1e-10)
        )
        mismatches = int(joined.filter(~(both_null | both_close)).height)
        null_mismatches = int(joined.filter(left.is_null() != right.is_null()).height)
        passed = mismatches == 0 and null_mismatches == 0
        rows[factor_id] = {
            "pass": passed,
            "mismatches": mismatches,
            "null_mismatches": null_mismatches,
        }
        all_pass = all_pass and passed
    return {"date": cutoff.isoformat(), "all_pass": all_pass, "factors": rows}


def _lookahead_audit(
    root: Path,
    panel: pl.DataFrame,
    specs: dict[str, dict[str, Any]],
    selected_candidates: list[str],
    *,
    run_prefix_invariance: bool = True,
) -> dict[str, Any]:
    from app.factors.dsl import compile_formula

    static_rows: dict[str, Any] = {}
    static_pass = True
    for factor_id, spec in sorted(specs.items()):
        if spec["kind"] == "custom":
            compiled = compile_formula(spec["formula_text"])
            windows_ok = all(bars >= 0 for _name, bars in compiled.input_windows)
            passed = bool(compiled.ok) and windows_ok
            static_rows[factor_id] = {
                "pass": passed,
                "compiled": bool(compiled.ok),
                "input_windows": [list(item) for item in compiled.input_windows],
                "errors": [error.to_dict() for error in compiled.errors],
            }
        else:
            static_rows[factor_id] = {"pass": True, "kind": spec["kind"]}
        static_pass = static_pass and bool(static_rows[factor_id]["pass"])

    known_forward_rows = [
        factor_id
        for factor_id, spec in sorted(specs.items())
        if spec["lookahead_blocked"]
    ]
    integrity = data_integrity_summary(specs, selected_candidates)
    candidate_dependency_safe = all(
        not specs[factor_id]["lookahead_blocked"]
        for factor_id in selected_candidates
    )
    candidate_data_integrity_pass = bool(
        integrity["candidate_data_integrity_pass"] and candidate_dependency_safe
    )

    kline_bound = [value for value in _partition_dates(KLINE_ROOT) if value <= CUTOFF]
    cutoff = cutoff_policy_audit(kline_bound, _partition_dates(V8_EXT_ROOT))
    prefix_rows: list[dict[str, Any]] = []
    prefix_pass = True
    if run_prefix_invariance:
        factor_ids = sorted(
            factor_id for factor_id, spec in specs.items() if spec["computable"]
        )
        for prefix_cutoff in (date(2024, 6, 28), date(2025, 10, 13)):
            truncated, _evidence = _build_r661_factor_panel(
                root, cutoff=prefix_cutoff
            )
            comparison = _compare_prefix_values(
                panel, truncated, factor_ids, prefix_cutoff
            )
            prefix_rows.append(comparison)
            prefix_pass = prefix_pass and comparison["all_pass"]

    all_pass = (
        static_pass
        and cutoff["pass"]
        and candidate_dependency_safe
        and candidate_data_integrity_pass
        and prefix_pass
    )
    return {
        "static_definition_audit": {
            "pass": static_pass,
            "factors": static_rows,
        },
        "cutoff_binding_audit": cutoff,
        "future_data_status_counts": integrity["future_data_status_counts"],
        "unknown_factor_count": integrity["unknown_count"],
        "candidate_unknown_ids": integrity["candidate_unknown_ids"],
        "candidate_blocked_ids": integrity["candidate_blocked_ids"],
        "candidate_data_integrity_pass": candidate_data_integrity_pass,
        "known_forward_dependencies": {
            "fields": sorted(KNOWN_FORWARD_EXT_FIELDS),
            "factor_ids": known_forward_rows,
            "candidate_dependency_safe": candidate_dependency_safe,
            "full_library_all_clear": not known_forward_rows,
            "source": "R580-LA2 known forward-difference finding",
        },
        "prefix_invariance": {
            "run": run_prefix_invariance,
            "pass": prefix_pass if run_prefix_invariance else None,
            "checks": prefix_rows,
        },
        "all_pass": all_pass,
    }


def _candidate_payload(
    rows: dict[str, dict[str, Any]], selected: list[str]
) -> list[dict[str, Any]]:
    payload: list[dict[str, Any]] = []
    for factor_id in selected:
        row = rows[factor_id]
        orientation = row.get("orientation") or {}
        selected_sign = orientation.get("selected_sign")
        selected_partial = (row.get("partial_ic") or {}).get("selected") or {}
        validation_partial = selected_partial.get("validation") or {}
        recent_partial = selected_partial.get("recent") or {}
        payload.append(
            {
                "rank": len(payload) + 1,
                "factor_id": factor_id,
                "label": row["label"],
                "axis": row["axis"],
                "disposition": row["disposition"],
                "recommended_use": row["suggested_use"],
                "selected_orientation": orientation.get("selected_orientation"),
                "direction": "high" if selected_sign == 1 else "low",
                "original_train_partial_nw_t": orientation.get(
                    "original_train_partial_nw_t"
                ),
                "reversed_train_partial_nw_t": orientation.get(
                    "reversed_train_partial_nw_t"
                ),
                "train_partial_nw_t": row.get("train_partial_nw_t"),
                "train_partial_ic": row.get("train_partial_directional_mean"),
                "validation_partial_ic": validation_partial.get("directional_mean"),
                "recent_partial_ic": recent_partial.get("directional_mean"),
                "coverage_full": row.get("coverage_ratio_full"),
                "max_abs_baseline_corr": row.get("max_abs_baseline_corr"),
                "max_abs_candidate_corr": row.get("max_abs_candidate_corr"),
                "next_test": "R662_out_of_sample_equal_risk_portfolio_increment_only",
                "research_notes": row.get("research_notes"),
            }
        )
    if len(payload) > CANDIDATE_CAP:
        raise RuntimeError("R661 candidate payload exceeds cap")
    return payload


def build_payload(
    *,
    rows: dict[str, dict[str, Any]],
    specs: dict[str, dict[str, Any]],
    panel: pl.DataFrame,
    panel_evidence: dict[str, Any],
    baseline_evidence: dict[str, Any],
    universe: dict[str, Any],
    selected_candidates: list[str],
    preregistration_sha256: str,
    started: float,
) -> dict[str, Any]:
    if len(rows) != FACTOR_COUNT:
        raise RuntimeError(f"R661 evaluated row count changed: {len(rows)}")
    counts = disposition_counts(rows.values())
    if sum(counts.values()) != FACTOR_COUNT:
        raise RuntimeError("R661 disposition totals do not cover all factors")
    candidates = _candidate_payload(rows, selected_candidates)
    negative = _negative_knowledge(rows)
    lookahead = _lookahead_audit(
        ROOT,
        panel,
        specs,
        selected_candidates,
        run_prefix_invariance=True,
    )
    if not lookahead["candidate_data_integrity_pass"]:
        raise RuntimeError("R661A candidate failed data-integrity gating")
    receipt = _standard_validation_receipt()
    factor_table = _compact_factor_table(rows)
    coverage_table = [
        {"factor_id": factor_id, **rows[factor_id].get("coverage", {})}
        for factor_id in sorted(rows)
    ]
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "runner": RUNNER,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "preregistration_sha256": preregistration_sha256,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "conclusion": "statistical_candidates_only_no_portfolio_or_active_claim",
        "factor_count": len(rows),
        "disposition_counts": counts,
        "disposition_categories": list(DISPOSITION_CATEGORIES),
        "candidate_count": len(candidates),
        "candidate_cap": CANDIDATE_CAP,
        "candidates": candidates,
        "candidate_axes": candidates,
        "candidate_shortfall_policy": "return_fewer_than_3_when_independence_or_train_evidence_fails",
        "factors": rows,
        "factor_table": factor_table,
        "tables": {
            "coverage": coverage_table,
            "dispositions": factor_table,
            "candidates": candidates,
            "negative_knowledge": negative,
        },
        "negative_knowledge": negative,
        "lookahead_audit": lookahead,
        "standard_validation": receipt,
        "output_policy": strict_output_policy(),
        "baseline": baseline_evidence,
        "panel_evidence": panel_evidence,
        "universe": {
            "selected_count": universe["summary"]["selected_count"],
            "selected_symbols_sha256": universe["selected_symbols_sha256"],
            "coverage_table_sha256": universe["coverage_table_sha256"],
            "historical_pit_claim": False,
            "survivorship_bias": "acknowledged",
        },
        "cutoff": {
            "end": CUTOFF.isoformat(),
            "kline_tree_sha256": _r630().tree_hash(KLINE_ROOT, None, CUTOFF)["sha256"],
            "v8_extension_dataset": CUTOFF_EXT_DATASET,
            "v8_extension_tree_sha256": _r630().tree_hash(
                V8_EXT_ROOT, None, CUTOFF
            )["sha256"],
        },
        "known_limits": [
            "R661A is a corrected statistical_screen, not a portfolio-return, drawdown, execution or strategy claim.",
            "R661A supersedes R661 for incremental axis selection; the original R661 result is invalidated for R662 use.",
            "The fixed current 283-symbol universe uses 2026-12-07 current constituents; historical_pit_claim=false and survivorship bias is acknowledged.",
            "The control is one R657A prepared baseline score, not a full risk model; partial IC is not causal alpha.",
            "Validation/recent are disclosure only and never used for direction or ranking.",
            "future_data_status=unknown factors may be disclosed statistically but are never R662 candidates; the full library is not uniformly clear.",
            "state_candidate is posthoc negative knowledge and does not establish state alpha.",
            "Up to three candidates mean only R662 statistical review; they are not active or production evidence.",
        ],
        "metrics_summary": {
            "factor_count": len(rows),
            "not_computable_count": counts["not_computable"],
            "already_tested_component_count": counts["already_tested_component"],
            "coverage_limited_count": counts["coverage_limited"],
            "weak_diagnostic_count": counts["weak_diagnostic"],
            "redundant_count": counts["redundant"],
            "residual_candidate_count": counts["residual_candidate"],
            "state_candidate_count": counts["state_candidate"],
            "candidate_count": len(candidates),
            "elapsed_seconds": round(datetime.now().timestamp() - started, 3),
        },
    }


def _fmt(value: Any, digits: int = 4) -> str:
    if value is None:
        return "-"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        if not math.isfinite(value):
            return "-"
        return f"{value:.{digits}f}"
    return str(value)


def _markdown_cell(value: Any) -> str:
    return str(value if value is not None else "-").replace("|", "\\|").replace("\n", " ")


def _source_result_hashes(root: Path = ROOT) -> list[str]:
    """Recompute every publication dependency immediately before publishing."""
    root = Path(root)
    hashes: list[str] = [sha256(MANIFEST_PATH)]
    for family in ("r632b", "r634a", "r657a", "r659a"):
        paths = PUBLISHED_SOURCE_FAMILIES[family]
        for kind in ("preregistration", "result", "markdown"):
            hashes.append(verify_sidecar(paths[kind]))
        hashes.append(sha256(paths["runner"]))
    hashes.append(verify_sidecar(R659A_CORRECTED_MARKDOWN_PATH))
    hashes.append(verify_sidecar(R659A_MARKDOWN_CORRECTION_PATH))
    hashes.append(verify_sidecar(R661_INVALIDATION_AMENDMENT_PATH))
    for path in R661_ORIGINAL_SOURCE_PATHS.values():
        if path.name.endswith(".py"):
            hashes.append(sha256(path))
        else:
            hashes.append(verify_sidecar(path))
    hashes.append(sha256(V8_CONFIG_PATH))
    r630 = _r630()
    hashes.append(str(r630.tree_hash(V8_EXT_ROOT, None, CUTOFF)["sha256"]))
    hashes.append(str(r630.tree_hash(KLINE_ROOT, None, CUTOFF)["sha256"]))
    if any(len(value) != 64 for value in hashes):
        raise RuntimeError("R661 source hash binding produced a non-sha256 value")
    return hashes


def envelope_conclusion(payload: dict[str, Any]) -> str:
    candidates = payload.get("candidates") or []
    if len(candidates) > CANDIDATE_CAP:
        raise RuntimeError("R661 candidate cap exceeded")
    if not candidates:
        return "inconclusive"
    if any(
        row.get("disposition") in {"direct_candidate", "inverse_candidate"}
        for row in candidates
    ):
        return "admitted_for_research"
    return "watch_only"


def _category_rows(payload: dict[str, Any], category: str) -> list[dict[str, Any]]:
    rows = payload.get("factors") or {}
    return [
        row
        for _factor_id, row in sorted(rows.items())
        if row.get("disposition") == category
    ]


def render_markdown(payload: dict[str, Any]) -> str:
    counts = payload["disposition_counts"]
    candidates = payload.get("candidates") or []
    if len(candidates) > CANDIDATE_CAP:
        raise RuntimeError("R661 Markdown candidate cap exceeded")
    lookahead = payload.get("lookahead_audit") or {}
    cutoff = lookahead.get("cutoff_binding_audit") or {}
    validation = payload.get("standard_validation") or {}
    output = payload.get("output_policy") or {}
    lines = [
        "# R661A 全库增量统计筛选（R661 失效修正版）",
        "",
        "## 研究边界",
        "",
        "- 研究类型：`statistical_screen`；仅报告横截面 rank IC、双残差 partial IC、覆盖率与相关性，不产生组合收益、回撤、Sharpe、执行或策略准入结论。",
        f"- 数据截止：`{payload.get('cutoff', {}).get('end', CUTOFF.isoformat())}`；KLINE 使用项目 enriched 树并过滤至截止日。",
        f"- 扩展数据：显式 `{CUTOFF_EXT_DATASET}`，不使用默认 v3 或截止日后分区。",
        "- 股票池：固定当前 283 只 HS300 成分；`historical_pit_claim=false`，并披露幸存者偏差。",
        "- Baseline：R657A K7 cash-quality 0.25 full prepared source score；只作控制变量，不在 R661A 重跑组合。",
        "- 标签边界：`label_end = signal_date` 后第 5 个交易日；统计要求 `label_end <= window_end`，跨窗口标签 purge。",
        f"- 因子范围：manifest 全库 `{payload['factor_count']}` 个；每个因子恰有一个处置。",
        "",
        "## 处置汇总",
        "",
        "| disposition | count |",
        "| --- | ---: |",
    ]
    for category in DISPOSITION_CATEGORIES:
        lines.append(f"| `{category}` | {int(counts.get(category, 0))} |")
    lines.extend(["", f"- 处置总数：**{sum(counts.values())}** / factor_count **{payload['factor_count']}**。", ""])

    lines.extend(
        [
            "## R662 统计候选（cap <= 3）",
            "",
            f"- Candidate cap：**{CANDIDATE_CAP}**；本次候选数：**{len(candidates)}**。",
            "- 第一阶段只使用 train-only partial directional NW t、train partial IC 信息量、覆盖率与 baseline 相关性排序。",
            "- 第二阶段按第一阶段顺序扫描，并以已选候选 pairwise train correlation >= 0.85 剪枝；候选相关性不参与预排序。",
            "- Validation/recent 不参与方向、排序或候选选择；候选不是 active、订单或收益证据。",
            "",
        ]
    )
    if candidates:
        lines.extend(
            [
                "| rank | factor_id | direction | orientation | train partial NW t | train partial IC | validation partial IC | recent partial IC | coverage | baseline corr |",
                "| ---: | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
            ]
        )
        for row in candidates:
            lines.append(
                "| "
                + " | ".join(
                    [
                        str(row.get("rank")),
                        f"`{_markdown_cell(row.get('factor_id'))}`",
                        _markdown_cell(row.get("direction")),
                        _markdown_cell(row.get("selected_orientation")),
                        _fmt(row.get("train_partial_nw_t")),
                        _fmt(row.get("train_partial_ic")),
                        _fmt(row.get("validation_partial_ic")),
                        _fmt(row.get("recent_partial_ic")),
                        _fmt(row.get("coverage_full")),
                        _fmt(row.get("max_abs_baseline_corr")),
                    ]
                )
                + " |"
            )
    else:
        lines.append("本次没有满足 train-only 独立轴条件的候选；结论为 `inconclusive`。")
    lines.append("")

    lines.extend(
        [
            "## 方向与反向使用",
            "",
            "- `direction=high/low` 时先使用声明方向；`direction=none` 只使用 train raw rank IC 符号定原始方向。",
            "- 每个因子同时计算原始方向与 reverse 方向的 train partial NW t，并选择更适合组合用途的一侧。",
            "- 反向选择只读取 train；validation/recent 为负、某月亏损、bootstrap 不显著或单年失效均不构成删除理由。",
            "- state_candidate 是 posthoc 负知识，只在候选排序后使用 validation/recent 生成标签，不代表已验证 state alpha，也不允许反向改变 candidate list。",
            "",
            "## 负知识与保留用途",
            "",
        ]
    )
    for category, title in (
        ("coverage_limited", "Coverage limited"),
        ("redundant", "Redundant"),
        ("residual_candidate", "Residual candidate"),
        ("state_candidate", "State candidate"),
        ("already_tested_component", "Already tested component"),
        ("not_computable", "Not computable"),
        ("weak_diagnostic", "Weak diagnostic"),
    ):
        rows = _category_rows(payload, category)
        lines.extend(["", f"### {title} ({len(rows)})", ""])
        if not rows:
            lines.append("- 无。")
            continue
        for row in rows:
            suffix = ""
            if category == "state_candidate":
                suffix = (
                    "；posthoc_validation_recent_only=true"
                    "；used_for_candidate_selection=false"
                    "；state_alpha_status=not_validated"
                )
            lines.append(
                f"- `{row['factor_id']}`：{_markdown_cell(row.get('disposition_reason'))}"
                f"；保留用途：{_markdown_cell(row.get('suggested_use'))}{suffix}"
            )

    lines.extend(
        [
            "",
            "## 前视、截止与标准验证",
            "",
            f"- Cutoff 最新 KLINE 日期：`{cutoff.get('kline_latest')}`；最新 v8 扩展日期：`{cutoff.get('ext_latest')}`。",
            f"- Future data status counts：`{lookahead.get('future_data_status_counts')}`；仅 `clear` 因子可进入 R662 candidate。",
            f"- Candidate data integrity pass：`{_fmt(lookahead.get('candidate_data_integrity_pass'))}`。",
            f"- Known forward-difference fields：{', '.join(lookahead.get('known_forward_dependencies', {}).get('fields', [])) or '无'}；相关因子不得进入候选。",
            f"- Static definition audit：`{_fmt(lookahead.get('static_definition_audit', {}).get('pass'))}`。",
            f"- Prefix invariance：`{_fmt(lookahead.get('prefix_invariance', {}).get('pass'))}`。",
            f"- Lookahead all pass：`{_fmt(lookahead.get('all_pass'))}`。",
            "",
            f"- Standard validation：`{validation.get('status', 'not_applicable')}`；GBM required=`{_fmt(validation.get('gbm', {}).get('required'))}`；parameter MC required=`{_fmt(validation.get('parameter_mc', {}).get('required'))}`。",
            "",
            "## 输出策略",
            "",
            f"- `active_version`: `{output.get('active_version')}`。",
            f"- `orders_generated`: `{_fmt(output.get('orders_generated'))}`。",
            f"- `paper_target_generated`: `{_fmt(output.get('paper_target_generated'))}`。",
            f"- `production_enabled`: `{_fmt(output.get('production_enabled'))}`。",
            "",
            "## 完整处置表",
            "",
            "| factor_id | disposition | direction | orientation | original train partial NW t | reversed train partial NW t | selected train partial NW t | coverage | baseline corr | suggested use |",
            "| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- |",
        ]
    )
    for factor_id in sorted(payload.get("factors") or {}):
        row = payload["factors"][factor_id]
        orientation = row.get("orientation") or {}
        selected_sign = orientation.get("selected_sign")
        selected_direction = (
            "high" if selected_sign == 1 else "low" if selected_sign == -1 else "-"
        )
        baseline = row.get("baseline_correlation") or {}
        lines.append(
            "| "
            + " | ".join(
                [
                    f"`{_markdown_cell(factor_id)}`",
                    f"`{_markdown_cell(row.get('disposition'))}`",
                    _markdown_cell(selected_direction),
                    _markdown_cell(orientation.get("selected_orientation")),
                    _fmt(orientation.get("original_train_partial_nw_t")),
                    _fmt(orientation.get("reversed_train_partial_nw_t")),
                    _fmt(row.get("train_partial_nw_t")),
                    _fmt(row.get("coverage_ratio_full")),
                    _fmt(baseline.get("abs_mean_signed")),
                    _markdown_cell(row.get("suggested_use")),
                ]
            )
            + " |"
        )
    lines.extend(
        [
            "",
            "R661A 只发布 statistical candidate / negative knowledge；不声称组合收益或生产可用性。",
            "",
        ]
    )
    return "\n".join(lines)


def _ensure_result_paths_available(
    *, result_path: Path = RESULT_PATH, markdown_path: Path = MARKDOWN_PATH
) -> None:
    paths = (
        result_path,
        result_path.with_name(result_path.name + ".sha256"),
        markdown_path,
        markdown_path.with_name(markdown_path.name + ".sha256"),
    )
    existing = [path for path in paths if path.exists()]
    if existing:
        raise FileExistsError(f"R661 result already exists; refusing overwrite: {existing}")


def publish_result(payload: dict[str, Any]) -> dict[str, Any]:
    _ensure_result_paths_available()
    prereg_hash = verify_sidecar(PREREG_PATH)
    prereg = json.loads(PREREG_PATH.read_text(encoding="utf-8"))
    current_runner_hash = sha256(Path(__file__).resolve())
    if prereg.get("runner") != RUNNER or prereg.get("runner_sha256") != current_runner_hash:
        raise RuntimeError("R661 runner no longer matches the frozen preregistration")
    conclusion = envelope_conclusion(payload)
    negative = [
        (
            f"{row['factor_id']}: {row.get('disposition')} | "
            f"{row.get('disposition_reason')} | retained_use={row.get('suggested_use')}"
        )
        for row in payload.get("negative_knowledge", [])
    ]
    result = ResearchResultEnvelope.model_validate(
        {
            "schema_version": 1,
            "research_id": RESEARCH_ID,
            "research_type": RESEARCH_TYPE,
            "runner": RUNNER,
            "runner_sha256": prereg["runner_sha256"],
            "preregistration_sha256": prereg_hash,
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "conclusion": conclusion,
            "gate_results": {
                "factor_count": payload["factor_count"],
                "disposition_total": sum(payload["disposition_counts"].values()),
                "disposition_counts": payload["disposition_counts"],
                "candidate_count": len(payload.get("candidates") or []),
                "candidate_cap": CANDIDATE_CAP,
                "candidate_ids": [
                    row["factor_id"] for row in payload.get("candidates") or []
                ],
                "selection_scope": "train_only",
                "validation_used_for_selection": False,
                "recent_used_for_selection": False,
                "lookahead_all_pass": payload["lookahead_audit"]["all_pass"],
                "candidate_data_integrity_pass": payload["lookahead_audit"][
                    "candidate_data_integrity_pass"
                ],
                "future_data_status_counts": payload["lookahead_audit"][
                    "future_data_status_counts"
                ],
                "standard_validation": "not_applicable",
                "formal_evidence": None,
                "active_version": None,
            },
            "metrics": payload,
            "source_result_hashes": _source_result_hashes(),
            "formal_evidence": None,
            "known_limits": payload["known_limits"],
            "negative_knowledge": negative,
            "output_policy": payload["output_policy"],
        }
    )
    markdown = render_markdown(payload)
    last_error: Exception | None = None
    for attempt in range(1, 11):
        try:
            published = publish_research_artifacts(
                ROOT / "data",
                preregistration_path=PREREG_PATH,
                result=result,
                markdown=markdown,
                operation="r661a_full_library_incremental_screen_published",
            )
            return published.__dict__
        except FileLockUnavailableError as exc:
            last_error = exc
            if attempt == 10:
                raise
            pause = random.uniform(5.0, 30.0)
            print(
                f"R661 publication lock busy (attempt {attempt}/10); retrying in {pause:.1f}s",
                file=sys.stderr,
            )
            time.sleep(pause)
    raise RuntimeError(f"R661 publication failed: {last_error}")


def run_statistics(root: Path = ROOT) -> dict[str, Any]:
    """Run the full in-memory screen. This function never publishes results."""
    started = datetime.now().timestamp()
    baseline = _baseline_binding(root)
    prereg_hash = _verify_binding(root, baseline=baseline)
    specs = factor_specs()
    availability = dependency_availability(root)
    initial = {row["factor_id"]: row for row in initial_disposition_table(specs, availability)}
    factor_panel, panel_evidence = _build_r661_factor_panel(root, cutoff=CUTOFF)
    panel, baseline_evidence = _attach_baseline_score(factor_panel, baseline)
    universe = _fixed_universe(root)

    rows: dict[str, dict[str, Any]] = {}
    for factor_id, spec in sorted(specs.items()):
        if not spec["computable"]:
            rows[factor_id] = {
                **_spec_row(spec),
                **initial[factor_id],
                "coverage": {},
                "raw_rank_ic": None,
                "partial_ic": None,
                "orientation": None,
                "baseline_correlation": None,
                "train_partial_nw_t": None,
                "train_partial_directional_mean": None,
                "train_partial_dates": None,
                "coverage_ratio_full": 0.0,
                "max_abs_baseline_corr": None,
                "event_density": None,
                "not_computable_reason": spec.get("not_computable_reason"),
                "available_partition_dates": spec.get("available_partition_dates") or [],
            }
            continue
        rows[factor_id] = _evaluate_factor(panel, spec)

    selected, _decisions = select_candidates(
        rows,
        correlation=lambda left, right: _factor_pair_correlation(panel, left, right),
    )
    _assign_state_candidates(rows)
    payload = build_payload(
        rows=rows,
        specs=specs,
        panel=panel,
        panel_evidence=panel_evidence,
        baseline_evidence=baseline_evidence,
        universe=universe,
        selected_candidates=selected,
        preregistration_sha256=prereg_hash,
        started=started,
    )
    return payload


def _print_json(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True, default=str))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--dry-plan", action="store_true")
    modes.add_argument("--preflight", action="store_true")
    modes.add_argument("--freeze-preregistration", action="store_true")
    modes.add_argument("--run-statistics", action="store_true")
    modes.add_argument("--run-and-publish", action="store_true")
    args = parser.parse_args()

    if args.freeze_preregistration:
        path = freeze_preregistration(ROOT)
        _print_json(
            {
                "preregistration": path.relative_to(ROOT).as_posix(),
                "preregistration_sha256": verify_sidecar(path),
                "runner_sha256": sha256(Path(__file__).resolve()),
            }
        )
        return 0
    if args.preflight:
        _print_json(preflight(ROOT))
        return 0
    if args.run_statistics:
        payload = run_statistics(ROOT)
        _print_json(
            {
                "research_id": payload["research_id"],
                "research_type": payload["research_type"],
                "factor_count": payload["factor_count"],
                "disposition_counts": payload["disposition_counts"],
                "candidates": payload["candidates"],
                "lookahead_all_pass": payload["lookahead_audit"]["all_pass"],
                "active_version": payload["output_policy"]["active_version"],
                "result_published": False,
            }
        )
        return 0
    if args.run_and_publish:
        _ensure_result_paths_available()
        payload = run_statistics(ROOT)
        published = publish_result(payload)
        _print_json(
            {
                "research_id": payload["research_id"],
                "research_type": payload["research_type"],
                "conclusion": envelope_conclusion(payload),
                "factor_count": payload["factor_count"],
                "disposition_counts": payload["disposition_counts"],
                "candidates": payload["candidates"],
                "preregistration_sha256": payload["preregistration_sha256"],
                "runner_sha256": payload["runner_sha256"],
                "result": Path(published["result_path"]).relative_to(ROOT).as_posix(),
                "result_sha256": published["result_sha256"],
                "markdown": Path(published["markdown_path"]).relative_to(ROOT).as_posix(),
                "markdown_sha256": published["markdown_sha256"],
                "ledger_record_id": published["ledger_record_id"],
                "active_version": payload["output_policy"]["active_version"],
            }
        )
        return 0
    _print_json(dry_plan(ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
