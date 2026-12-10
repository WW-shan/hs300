#!/usr/bin/env python3
"""R664: R661A weak-factor reuse and incremental validation under the fixed K7 base.

The study starts from the frozen R657A K7/w1.5 cash-quality residual 0.25
prepared score and the R659A p10/c3 base.  It tests three R661A research
candidates as raw and core-residual small-weight overlays, plus one
available-candidate raw blend: price delay is a reverse reuse of R209 high,
core earnings is a same-axis weak recheck of uf_core_earnings_quality, and
payables carries disclosed R393/R429/R431 statistical negatives.  Missing
candidate values are never filled with zero.  The study is diagnostic-only:
it does not activate a factor set, generate orders, create paper targets, or
enable production.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import numbers
import os
import re
import sys
import tempfile
import time
from collections.abc import Callable, Mapping, Sequence
from datetime import date, datetime
from functools import cache
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl


def _project_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _ensure_backend_path() -> None:
    backend = str(_project_root() / "backend")
    if backend not in sys.path:
        sys.path.insert(0, backend)


_ensure_backend_path()

from app.backtest import stats_v2  # noqa: E402
from app.backtest.strategy import BacktestResultPolicy  # noqa: E402
from app.factor_research.locking import FileLockUnavailableError  # noqa: E402
from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
)
from app.factor_research.standard_parameter_mc import (  # noqa: E402
    bootstrap_equity_curve,
    build_standard_parameter_artifacts,
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)

RESEARCH_ID = "R664"
RESEARCH_TYPE = "diagnostic_simulation"
RUNNER = "scripts/research_r664_factor_reuse.py"
RESEARCH_PREREGISTRATION = "data/factor_research/research/r664_factor_reuse_preregistration.json"

BASE_VARIANT = "base_k7_cq_w0p25_p10_c3"
NEW_VARIANTS = (
    "price_delay_raw_w0p05",
    "price_delay_residual_w0p05",
    "core_earnings_raw_w0p05",
    "core_earnings_residual_w0p05",
    "payables_raw_w0p05",
    "payables_residual_w0p05",
    "blend_raw_w0p10",
)
VARIANT_ORDER = (BASE_VARIANT, *NEW_VARIANTS)

FROZEN_EXECUTION = {
    "top_rank": 20,
    "max_hold_days": 60,
    "stop_loss": -0.12,
    "position_sizing": "equal",
    "matching": "open_t+1",
    "leverage": "none",
    "max_exposure_pct": 1.0,
}
_OUTER_COSTS = {
    "full": ("2x", "3x", "5x"),
    "train": ("2x", "3x"),
    "validation": ("2x", "3x"),
    "recent": ("2x", "3x"),
}
_COST_PROFILES = {
    "2x": {
        "commission_pct": 0.0004,
        "slippage_bps": 10.0,
        "fees_pct": 0.0004,
        "stamp_tax_pct": 0.0005,
    },
    "3x": {
        "commission_pct": 0.0006,
        "slippage_bps": 15.0,
        "fees_pct": 0.0006,
        "stamp_tax_pct": 0.0005,
    },
    "5x": {
        "commission_pct": 0.001,
        "slippage_bps": 25.0,
        "fees_pct": 0.001,
        "stamp_tax_pct": 0.0005,
    },
}
_RUN_ID_RE = re.compile(r"[0-9a-f]{10,32}\Z")
_SHA_RE = re.compile(r"[0-9a-f]{64}\Z")

START = date(2022, 5, 5)
TRAIN_END = date(2024, 12, 31)
VALIDATION_START = date(2025, 1, 1)
VALIDATION_END = date(2025, 10, 13)
RECENT_START = date(2025, 10, 14)
CUTOFF = date(2026, 11, 5)
FOLDS = (
    {"id": "f1", "start": date(2022, 5, 5), "end": date(2022, 12, 31)},
    {"id": "f2", "start": date(2023, 1, 1), "end": date(2023, 12, 31)},
    {"id": "f3", "start": date(2024, 1, 1), "end": date(2024, 12, 31)},
)
OUTER_WINDOWS = {
    "full": (START, CUTOFF),
    "train": (START, TRAIN_END),
    "validation": (VALIDATION_START, VALIDATION_END),
    "recent": (RECENT_START, CUTOFF),
}
ALL_WINDOWS = {
    **{
        name: {"start": start, "end": end, "kind": "outer", "order": order}
        for order, (name, (start, end)) in enumerate(OUTER_WINDOWS.items())
    },
    **{
        fold["id"]: {
            "start": fold["start"],
            "end": fold["end"],
            "kind": "train_internal_fold",
            "label": fold["id"].upper(),
            "order": len(OUTER_WINDOWS) + order,
        }
        for order, fold in enumerate(FOLDS)
    },
}

CANDIDATES: dict[str, dict[str, Any]] = {
    "price_delay": {
        "factor_id": "ext_alt_hs300_price_delay_60d",
        "label": "HS300另类因子·HS300市场信息60日价格延迟",
        "direction": "low",
        "axis": "price_delay",
        "catalog_direction": "low",
        "orientation": "declared_low_reverse_of_R209_high",
        "kind": "base",
        "factor_version": 1,
        "binding_status": "conditional_pass_reverse_reuse",
        "prior_negative": ["R209_high_delay", "R634A_weak"],
        "r661a_disposition": "state_candidate",
        "pit_status": "not_applicable",
        "zero_policy": "preserve_source_zero_no_extra_fill",
        "weight": 0.05,
        "prior_negative_note": (
            "R209 observed high price-delay adverse and R634A marked it weak; "
            "R664 only tests the frozen declared low orientation, not a new alpha claim."
        ),
    },
    "core_earnings": {
        "factor_id": "core_earnings_ratio",
        "label": "核心利润占比(TTM)",
        "direction": "high",
        "axis": "core_earnings_quality",
        "catalog_direction": "high",
        "orientation": "declared_high",
        "kind": "base",
        "factor_version": 1,
        "binding_status": "same_axis_retest",
        "same_axis_as": "uf_core_earnings_quality",
        "prior_negative": [
            "R632B_weak",
            "R661A_already_tested_component",
            "R429_no_qualified_period",
            "R431_no_qualified_period",
        ],
        "r661a_disposition": "weak_diagnostic",
        "pit_status": "verified",
        "zero_policy": "preserve_source_zero_no_extra_fill",
        "weight": 0.05,
        "prior_negative_note": (
            "R661A panel coverage is 93.41%; loss-making or incomplete-quarter values "
            "remain null and are never zero-filled."
        ),
    },
    "payables": {
        "factor_id": "payables_to_cogs_ttm",
        "label": "应付款/营业成本(TTM)",
        "direction": "low",
        "axis": "payables_intensity",
        "catalog_direction": "low",
        "orientation": "declared_low",
        "kind": "base",
        "factor_version": 1,
        "binding_status": "conditional_pass_prior_statistical_rejection_disclosed",
        "prior_negative": [
            "R393_statistical_rejected",
            "R429_no_qualified_period",
            "R431_no_qualified_period",
        ],
        "r661a_disposition": "weak_diagnostic",
        "pit_status": "verified",
        "zero_policy": "preserve_source_zero_no_extra_fill",
        "weight": 0.05,
        "prior_negative_note": (
            "R661A panel coverage is 83.68%; R393 old 300-stock sample coverage was "
            "50.61% with statistical_rejected. Null operating cost values remain null "
            "and are never zero-filled."
        ),
    },
}

SCORE_FIELDS = {
    BASE_VARIANT: "r657_k7_cq_w0p25_source_score",
    "price_delay_raw_w0p05": "r664_price_delay_raw_w0p05_score",
    "price_delay_residual_w0p05": "r664_price_delay_residual_w0p05_score",
    "core_earnings_raw_w0p05": "r664_core_earnings_raw_w0p05_score",
    "core_earnings_residual_w0p05": "r664_core_earnings_residual_w0p05_score",
    "payables_raw_w0p05": "r664_payables_raw_w0p05_score",
    "payables_residual_w0p05": "r664_payables_residual_w0p05_score",
    "blend_raw_w0p10": "r664_blend_raw_w0p10_score",
}
NEW_SCORE_FIELDS = tuple(SCORE_FIELDS[variant] for variant in NEW_VARIANTS)
RANK_FIELDS = {
    key: {
        "raw": f"_r664_rank_{key}_raw",
        "finite": f"_r664_{key}_finite",
        "residual_raw": f"_r664_{key}_residual_raw",
        "residual": f"_r664_rank_{key}_residual",
    }
    for key in CANDIDATES
}
BLEND_RANK_FIELD = "_r664_rank_blend_raw"
BASE_DENOMINATOR_FIELD = "_r664_base_denominator"
BASE_NUMERATOR_FIELD = "_r664_base_numerator"
BASE_SCORE_CHECK_FIELD = "_r664_base_score_check"
AVAILABLE_COUNT_FIELD = "_r664_available_candidate_count"

CANDIDATE_WEIGHT = 0.05
BLEND_CANDIDATE_WEIGHT = 0.10
COVERAGE_LIMITED_THRESHOLD = 0.75


def _coverage_limited(coverage: float) -> bool:
    """Use one 0.75 threshold for runtime coverage and preflight disclosure."""
    return float(coverage) < COVERAGE_LIMITED_THRESHOLD


def _coverage_limited_flags_match(candidate_coverage: dict[str, dict[str, Any]]) -> bool:
    return all(
        bool(item.get("coverage_limited")) == _coverage_limited(item["coverage_full"])
        for item in candidate_coverage.values()
    )


BASE_MAX_POSITIONS = 10
BASE_INDUSTRY_CAP = 3
R661A_RESULT_SHA256 = "972e2e54ec2e716f4f969a3545b63174a60f18cbf2adfaabbdc38438160b74b6"
R661A_PREREGISTRATION_SHA256 = "f89c6949a1e3ce2b5021373e642c980170e9c413beaa282578de16945235485a"
R661A_RUNNER_SHA256 = "81cf6ebf10028e3b2e37ef676f423d10c7f0a143dba6845d5bae42b0c569ce46"
R661A_MARKDOWN_SHA256 = "04a941925596fb2422f92d7573bf613f1724b65a4088bf4ecdaced7b4764afe5"
R662R5_RESULT_SHA256 = "5deb3391190203df57fa8158e04b22ad1aac9ec8639c829ccb9094d2a05ebee3"
R663C_RESULT_SHA256 = "0910eff51a8b1c5ced08ec113437921915ccb3b368cc9938a4fc25ea1944c297"
FACTOR_SET_ID = "research_ep_gated_v1"
FACTOR_SET_VERSION = 7
FACTOR_SET_PARENT_VERSION = 4
FROZEN_FACTOR_SET_FILE_SHA256 = {
    4: "99c9039b522ebf247102b9fa6359741032e424e0c78224423fc03aa60ed5bdd7",
    5: "896cd710e9272127b0c988cea9891a558dad82fc014cd0da60882855921685b8",
    6: "c782fb6ebf7c96d0c4ed6c820699e7e20fab625ad2de0d49b53511dfd17876de",
}

PRIOR_NEGATIVE_EXCLUSIONS: tuple[dict[str, Any], ...] = (
    {
        "axis": "margin_change",
        "factor_ids": ["ext_alt_hs300_margin_chg_1m_low"],
        "tested_axes": ["margin_change"],
        "variants": ["margin_raw_w0p05", "margin_residual_w0p10"],
        "component_factor_ids": ["ext_alt_hs300_margin_chg_1m_low"],
        "variant_exclusion": "exact",
        "sources": [
            {
                "research_id": "R662R5",
                "path": "data/factor_research/research/r662r5_recovery_result.json",
                "sha256": R662R5_RESULT_SHA256,
            }
        ],
        "source_result_sha256": R662R5_RESULT_SHA256,
        "action": "negative_knowledge_not_retested_in_r664",
    },
    {
        "axis": "industry_momentum",
        "factor_ids": ["ext_alt_hs300_industry_mom_20d"],
        "tested_axes": ["industry_momentum"],
        "variants": ["industry_raw_w0p10", "industry_residual_w0p10"],
        "component_factor_ids": ["ext_alt_hs300_industry_mom_20d"],
        "variant_exclusion": "exact",
        "sources": [
            {
                "research_id": "R662R5",
                "path": "data/factor_research/research/r662r5_recovery_result.json",
                "sha256": R662R5_RESULT_SHA256,
            }
        ],
        "source_result_sha256": R662R5_RESULT_SHA256,
        "action": "negative_knowledge_not_retested_in_r664",
    },
    {
        "axis": "inventory_efficiency",
        "factor_ids": ["inventory_growth_minus_cogs_growth"],
        "tested_axes": ["inventory_efficiency"],
        "variants": ["inventory_raw_w0p10", "inventory_residual_w0p10"],
        "component_factor_ids": ["inventory_growth_minus_cogs_growth"],
        "variant_exclusion": "exact",
        "sources": [
            {
                "research_id": "R662R5",
                "path": "data/factor_research/research/r662r5_recovery_result.json",
                "sha256": R662R5_RESULT_SHA256,
            }
        ],
        "source_result_sha256": R662R5_RESULT_SHA256,
        "action": "negative_knowledge_not_retested_in_r664",
    },
    {
        "axis": "available_candidate_blend",
        "factor_ids": [],
        "tested_axes": ["available_candidate_blend"],
        "variants": ["blend_raw_w0p10"],
        "component_factor_ids": [
            "ext_alt_hs300_margin_chg_1m_low",
            "ext_alt_hs300_industry_mom_20d",
            "inventory_growth_minus_cogs_growth",
        ],
        "variant_exclusion": "components",
        "sources": [
            {
                "research_id": "R662R5",
                "path": "data/factor_research/research/r662r5_recovery_result.json",
                "sha256": R662R5_RESULT_SHA256,
            }
        ],
        "source_result_sha256": R662R5_RESULT_SHA256,
        "action": "negative_knowledge_not_retested_in_r664",
    },
    {
        "axis": "short_term_risk_reversal",
        "factor_ids": ["cf_short_term_risk_reversal"],
        "tested_axes": ["short_term_risk_reversal"],
        "variants": ["short_term_risk_reversal_residual_w0p10"],
        "component_factor_ids": ["cf_short_term_risk_reversal"],
        "variant_exclusion": "exact",
        "sources": [
            {
                "research_id": "R652A",
                "path": "data/factor_research/research/r652a_factor_reuse_residual_grid_result.json",
                "sha256": ("1d08f9824a6dd51fc7cea25d11424516c80b6a4f8abf3397b85ecba7f717dd65"),
            }
        ],
        "source_result_sha256": (
            "1d08f9824a6dd51fc7cea25d11424516c80b6a4f8abf3397b85ecba7f717dd65"
        ),
        "action": "negative_knowledge_not_retested_in_r664",
    },
    {
        "axis": "merton_dd",
        "factor_ids": ["uf_merton_dd"],
        "tested_axes": ["merton_distance_to_default"],
        "variants": [
            "merton_dd_residual_w0p10",
            "liq_breadth_low",
            "merton_qvix_high",
            "liq_merton_combo",
        ],
        "component_factor_ids": ["uf_merton_dd"],
        "variant_exclusion": "exact",
        "sources": [
            {
                "research_id": "R652A",
                "path": "data/factor_research/research/r652a_factor_reuse_residual_grid_result.json",
                "sha256": ("1d08f9824a6dd51fc7cea25d11424516c80b6a4f8abf3397b85ecba7f717dd65"),
            },
            {
                "research_id": "R656A",
                "path": "data/factor_research/research/r656a_state_conditioned_attribution_result.json",
                "sha256": ("1aa214c80d8b616e02f4d135e2d6f12333955c9c1781ad93dd37d09793540f17"),
            },
        ],
        "source_result_sha256": (
            "1d08f9824a6dd51fc7cea25d11424516c80b6a4f8abf3397b85ecba7f717dd65"
        ),
        "action": "negative_knowledge_not_retested_in_r664",
    },
    {
        "axis": "low_amount",
        "factor_ids": ["uf_low_amount", "uf_low_amount_20", "log_amount"],
        "tested_axes": ["low_amount", "low_amount_20"],
        "variants": [
            "low_amount_residual_w0p10",
            "low_amount_20_residual_w0p10",
            "log_amount_low_residual_w0p10",
            "log_amount_low_residual_w0p25",
        ],
        "component_factor_ids": ["uf_low_amount", "uf_low_amount_20", "log_amount"],
        "variant_exclusion": "exact",
        "sources": [
            {
                "research_id": "R652A",
                "path": "data/factor_research/research/r652a_factor_reuse_residual_grid_result.json",
                "sha256": ("1d08f9824a6dd51fc7cea25d11424516c80b6a4f8abf3397b85ecba7f717dd65"),
            }
        ],
        "source_result_sha256": (
            "1d08f9824a6dd51fc7cea25d11424516c80b6a4f8abf3397b85ecba7f717dd65"
        ),
        "action": "negative_knowledge_not_retested_in_r664",
    },
    {
        "axis": "r663c_tested_weak_factor_axes",
        "factor_ids": [
            "vol_trend_5_60",
            "ext_alt_hs300_beta_asymmetry_120d",
            "ext_alt_hs300_holder_net_buy_count_90d",
        ],
        "tested_axes": [
            "volume_trend",
            "beta_asymmetry",
            "holder_net_buy_events",
            "r663c_available_candidate_blend",
        ],
        "variants": [
            "volume_raw_w0p05",
            "volume_residual_w0p05",
            "beta_asymmetry_raw_w0p05",
            "beta_asymmetry_residual_w0p05",
            "holder_events_raw_w0p05",
            "holder_events_residual_w0p05",
            "blend_raw_w0p10",
        ],
        "component_factor_ids": [
            "vol_trend_5_60",
            "ext_alt_hs300_beta_asymmetry_120d",
            "ext_alt_hs300_holder_net_buy_count_90d",
        ],
        "variant_exclusion": "components",
        "sources": [
            {
                "research_id": "R663C",
                "path": "data/factor_research/research/r663c_factor_reuse_result.json",
                "sha256": R663C_RESULT_SHA256,
            }
        ],
        "source_result_sha256": R663C_RESULT_SHA256,
        "action": "negative_knowledge_not_retested_in_r664",
    },
)


def _load_module(name: str) -> Any:
    path = _project_root() / "scripts" / f"{name}.py"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load script module: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@cache
def _r659a() -> Any:
    return _load_module("research_r659a_cash_quality_execution_budget")


@cache
def _r578() -> Any:
    return _r659a()._r578()


@cache
def _r661a() -> Any:
    return _load_module("research_r661a_full_library_incremental_screen")


@cache
def _r657a() -> Any:
    return _load_module("research_r657a_k6_cash_quality")


@cache
def _r652a() -> Any:
    return _load_module("research_r652a_factor_reuse_residual_grid")


@cache
def _r644() -> Any:
    return _load_module("research_r644_bk6_confirmation")


@cache
def _r651() -> Any:
    return _load_module("research_r651_ep_risk_reward_library")


@cache
def _r658() -> Any:
    return _load_module("research_r658_high_return_attribution")


@cache
def _r649c() -> Any:
    return _load_module("research_r649c_train_fold_stability_selection")


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def canonical_sha256(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()


def verify_sidecar(path: Path) -> str:
    path = Path(path)
    sidecar = path.with_name(path.name + ".sha256")
    if not sidecar.is_file():
        raise FileNotFoundError(f"missing sidecar: {sidecar}")
    parts = sidecar.read_text(encoding="ascii").split()
    if len(parts) < 2 or not _SHA_RE.fullmatch(parts[0]):
        raise ValueError(f"invalid sidecar: {sidecar}")
    if Path(parts[1]).name != path.name:
        raise ValueError(f"sidecar filename mismatch: {sidecar}")
    actual = sha256(path)
    if actual != parts[0]:
        raise ValueError(f"sidecar hash mismatch: {path}")
    return actual


def _research_paths(root: Path | None = None) -> dict[str, Path]:
    root = Path(root or _project_root())
    research = root / "data" / "factor_research" / "research"
    return {
        "root": root,
        "data": root / "data",
        "research": research,
        "prereg": root / RESEARCH_PREREGISTRATION,
        "result": research / "r664_factor_reuse_result.json",
        "markdown": research / "r664_factor_reuse_result.md",
        "attempt": research / "r664_factor_reuse_attempt.json",
        "r661a_result": research / "r661a_full_library_incremental_screen_result.json",
        "r661a_prereg": research / "r661a_full_library_incremental_screen_preregistration.json",
        "r661a_markdown": research / "r661a_full_library_incremental_screen_result.md",
        "r659a_result": research / "r659a_cash_quality_execution_budget_result.json",
        "r659a_prereg": research / "r659a_cash_quality_execution_budget_preregistration.json",
        "r659a_markdown": research / "r659a_cash_quality_execution_budget_result.md",
        "r657a_result": research / "r657a_k6_cash_quality_result.json",
        "r657a_prereg": research / "r657a_k6_cash_quality_preregistration.json",
        "r652a_result": research / "r652a_factor_reuse_residual_grid_result.json",
        "r656a_result": research / "r656a_state_conditioned_attribution_result.json",
        "r662r5_result": research / "r662r5_recovery_result.json",
        "r663c_result": research / "r663c_factor_reuse_result.json",
        "r579_result": research / "r579_untested_price_factor_screen_result.json",
        "r634a_result": research / "r634a_core_orthogonality_screen_result.json",
        "r575_result": research / "r575_untapped_incremental_screen_result.json",
        "r632b_result": research / "r632b_untested_factor_screen_result.json",
        "r393_result": research / "r393_financial_structure_2026-11-22.json",
        "r429_result": research / "r429_financial_quality_gap_2026-11-22.json",
        "r431_result": research / "r431_financial_marginal_ic_2026-11-22.json",
        "r209_result": (
            root
            / "data"
            / "strategies"
            / "ai"
            / ".iterations"
            / "ai_hs300_multi_factor_rank"
            / "evidence"
            / "r209_price_delay_quality.json"
        ),
        "factor_set": (
            root
            / "data"
            / "factor_research"
            / "sets"
            / FACTOR_SET_ID
            / "versions"
            / f"v{FACTOR_SET_VERSION:04d}.json"
        ),
    }


def variant_specs() -> tuple[dict[str, Any], ...]:
    specs: list[dict[str, Any]] = [
        {
            "variant": BASE_VARIANT,
            "kind": "base",
            "source": "R659A p10/c3 via R657A K7 cash-quality residual 0.25",
            "max_positions": BASE_MAX_POSITIONS,
            "industry_cap": BASE_INDUSTRY_CAP,
            "candidate_key": None,
            "mode": None,
            "candidate_weight": 0.0,
            "score_field": SCORE_FIELDS[BASE_VARIANT],
        }
    ]
    for key in CANDIDATES:
        for mode in ("raw", "residual"):
            variant = f"{key}_{mode}_w0p05"
            specs.append(
                {
                    "variant": variant,
                    "kind": "single",
                    "source": f"R661A candidate {key} {mode} fixed 0.05 overlay",
                    "max_positions": BASE_MAX_POSITIONS,
                    "industry_cap": BASE_INDUSTRY_CAP,
                    "candidate_key": key,
                    "mode": mode,
                    "candidate_weight": CANDIDATE_WEIGHT,
                    "score_field": SCORE_FIELDS[variant],
                }
            )
    specs.append(
        {
            "variant": "blend_raw_w0p10",
            "kind": "blend",
            "source": "R664 candidates available raw equal blend, total weight 0.10",
            "max_positions": BASE_MAX_POSITIONS,
            "industry_cap": BASE_INDUSTRY_CAP,
            "candidate_key": None,
            "mode": "blend_raw",
            "candidate_weight": BLEND_CANDIDATE_WEIGHT,
            "score_field": SCORE_FIELDS["blend_raw_w0p10"],
        }
    )
    return tuple(specs)


def score_contract() -> dict[str, Any]:
    return {
        "base_source_research_id": "R659A",
        "base_source_variant": "p10_c3",
        "base_score_research_id": "R657A",
        "base_score_variant": "k7_cq_w0p25",
        "base_score_field": SCORE_FIELDS[BASE_VARIANT],
        "K": 7,
        "w_ep": 1.5,
        "cash_quality_weight": 0.25,
        "candidate_weight_single": CANDIDATE_WEIGHT,
        "candidate_weight_blend_total": BLEND_CANDIDATE_WEIGHT,
        "candidate_directions": {key: spec["direction"] for key, spec in CANDIDATES.items()},
        "candidate_missing_policy": "no_zero_fill_skip_numerator_and_denominator",
        "blend_policy": "available_candidate_equal_mean_total_weight_0.10",
        "direction_adjustment": (
            "R652A directional percentile; low = 1 - percentile; candidate weight remains positive"
        ),
        "factor_set_scoring_adapter_used": False,
        "residual_regressor": "core_score/100",
        "score_fields": dict(SCORE_FIELDS),
    }


def execution_contract() -> dict[str, Any]:
    return {
        **FROZEN_EXECUTION,
        "max_positions": BASE_MAX_POSITIONS,
        "industry_cap": BASE_INDUSTRY_CAP,
        "varying_parameters": [
            "candidate_overlay",
            "candidate_mode",
            "candidate_weight",
        ],
        "candidate_weight_grid": [CANDIDATE_WEIGHT, BLEND_CANDIDATE_WEIGHT],
        "costs": {name: list(costs) for name, costs in _OUTER_COSTS.items()},
    }


def run_plan() -> dict[str, Any]:
    runs: list[dict[str, Any]] = []
    for spec in variant_specs():
        for fold in FOLDS:
            runs.append(
                {
                    "phase": "train_fold",
                    "variant": spec["variant"],
                    "window": fold["id"],
                    "cost": "2x",
                }
            )
        for window, costs in _OUTER_COSTS.items():
            for cost in costs:
                runs.append(
                    {
                        "phase": "outer",
                        "variant": spec["variant"],
                        "window": window,
                        "cost": cost,
                    }
                )
    new_runs = [row for row in runs if row["variant"] in NEW_VARIANTS]
    reuse_runs = [row for row in runs if row["variant"] == BASE_VARIANT]
    per_variant = {
        spec["variant"]: sum(row["variant"] == spec["variant"] for row in runs)
        for spec in variant_specs()
    }
    counts = {
        "new": len(new_runs),
        "reuse": len(reuse_runs),
        "total": len(runs),
        "per_variant": per_variant,
    }
    expected = {
        "new": 84,
        "reuse": 12,
        "total": 96,
        "per_variant": {variant: 12 for variant in VARIANT_ORDER},
    }
    if counts != expected:
        raise RuntimeError(f"R664 run plan changed: {counts}")
    return {
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "base_variant": BASE_VARIANT,
        "new_variants": NEW_VARIANTS,
        "runs": runs,
        "new_runs": new_runs,
        "reuse_runs": reuse_runs,
        "counts": counts,
    }


def output_policy() -> dict[str, Any]:
    return {
        "active_version": None,
        "orders_generated": False,
        "paper_target_generated": False,
        "production_enabled": False,
    }


def known_limits() -> list[str]:
    return [
        "R664 是 diagnostic_simulation：固定当前 283 只 HS300 成分池，historical_pit_claim=false；存在选池前视/幸存者偏差。",
        "基线为 R659A p10/c3，评分固定复用 R657A K7/w1.5 cash-quality residual 0.25 prepared score；R664 不重估基线。",
        "三个候选来自 R661A 只读候选表：price_delay 为 state_candidate，core_earnings/payables 为 weak_diagnostic；统计相关只作轴选择，不作收益结论。",
        "price_delay 是 R209 高 delay 失败的反向复用，并继承 R634A weak；只固定 declared low 方向，不声明新 alpha。",
        "core_earnings_ratio 与 uf_core_earnings_quality 公式相同，是同一经济轴的 weak 再检验（R632B weak / R661A already_tested_component），不得计为独立第三轴或首次检验。",
        "payables_to_cogs_ttm 需披露 R393 旧 300 股票样本 50.61% 覆盖率/statistical_rejected，以及 R429/R431 无合格周期的负边际 IC；当前 83.68% 是 R661A 固定 283 股票面板覆盖率。",
        "core_earnings_ratio 与 payables_to_cogs_ttm 的 93.41%/83.68% 覆盖均高于当前 0.75 coverage-limited 门槛；缺失值仍保留 null，不填零。",
        "所有候选零值按源数据原样保留；null/NaN 视为缺失并跳过分子和分母，不填零。",
        "low 方向只做非负暴露的反向 rank（1 - percentile），权重始终为正；不做空、不加杠杆。",
        "单轴 raw/residual 固定 0.05，available-candidate raw blend 固定总预算 0.10；不搜索权重，不根据 validation/recent 调整。",
        "残差按日对 core_score/100 做带截距 OLS；横截面不足 30 时保持 null。",
        "新增 84 条正式回测，base 12 条仅复用 R659A/R657A 原始证据并确定性 replay，不计新正式证据。",
        "train frontier 的每个点分别要求三折年化增量超额均值>0、compounded_incremental_return>0、min_incremental_sharpe>0；若全部排除则 selected_variant=null。",
        "无赢家时 validation_confirmation.status=not_run、not_run_as_confirmation=true；已运行的 validation/recent 网格只作诊断披露，不是确认。",
        "5x 成本只在 full 窗提供压力披露；train/validation/recent 为 2x/3x。",
        "R663C result 0910eff... 是已测同轴负知识源，只用于排除重复轴，不作为本轮确认证据或运行预算。",
        "R662R5 的 0 新增恢复预算不继承；R664 需要真实 84 条新正式回测。",
        "没有前向 OOS；结论最多 diagnostic_only，不生成 active version、订单、纸面目标或生产启用。",
        "数据截止 2026-11-05；不联网、不采集、不同步、不定时。",
    ]


def standard_validation_declaration() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "suite_version": "v1",
        "gbm": {
            "required": False,
            "status": "not_applicable",
            "reason": (
                "R664 is a fixed historical diagnostic_simulation; it is neither "
                "project_formal nor synthetic_market_stress, so the GBM suite is "
                "not applicable."
            ),
        },
        "parameter_mc": {
            "required": False,
            "status": "fixed_frozen",
            "reason": (
                "The eight variants are a frozen research grid, not a searchable "
                "parameter family. Train-only Pareto selection and a deterministic "
                "moving-block bootstrap are reported separately."
            ),
        },
    }


def scientific_design() -> dict[str, Any]:
    plan = run_plan()
    return {
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": (
            "在固定 R659A p10/c3 与 R657A K7/w1.5 cash-quality residual 0.25 "
            "基线的前提下，price delay、core earnings ratio 与 payables/cogs 三个"
            "候选信息轴以固定 0.05 原始/残差增量或 available-candidate raw blend "
            "总权重 0.10 加入后，能否在成本后产生带正增量 Sharpe 的收益补偿，"
            "而不是重复 R662/R663C 已测轴？其中 core earnings 与 "
            "uf_core_earnings_quality 同轴，只能作为 weak 再检验披露。"
        ),
        "hypothesis": (
            "三个候选来自 R661A 只读候选表；price_delay 为 R209 反向复用，"
            "core earnings 为 uf_core_earnings_quality 同轴 weak 再检验，payables "
            "披露 R393/R429/R431 先验统计负知识；若 train 三折同时出现"
            "正的年化增量超额、正复合增量收益和正的最低增量 Sharpe，则允许一个预注册"
            "变体进入 validation 确认；若所有前沿点都不满足，则正式保留无赢家结论。"
        ),
        "universe_policy": "fixed_current_constituents",
        "historical_pit_claim": False,
        "survivorship_bias": "acknowledged",
        "candidate_source": {
            "research_id": "R661A",
            "result_path": "data/factor_research/research/r661a_full_library_incremental_screen_result.json",
            "result_sha256": R661A_RESULT_SHA256,
            "preregistration_sha256": R661A_PREREGISTRATION_SHA256,
            "runner_sha256": R661A_RUNNER_SHA256,
            "markdown_sha256": R661A_MARKDOWN_SHA256,
            "selection_scope": "train_only",
            "validation_used_for_selection": False,
            "recent_used_for_selection": False,
        },
        "prior_negative_source": {
            "research_id": "R662R5",
            "result_path": "data/factor_research/research/r662r5_recovery_result.json",
            "result_sha256": R662R5_RESULT_SHA256,
            "reuse_semantics": "negative_knowledge_only_not_run_budget",
        },
        "same_axis_negative_source": {
            "research_id": "R663C",
            "result_path": "data/factor_research/research/r663c_factor_reuse_result.json",
            "result_sha256": R663C_RESULT_SHA256,
            "reuse_semantics": "same_axis_negative_knowledge_only",
        },
        "candidates": {
            key: {
                **spec,
                "factor_set_id": FACTOR_SET_ID,
                "factor_set_version": FACTOR_SET_VERSION,
                "nominal_weight": CANDIDATE_WEIGHT,
            }
            for key, spec in CANDIDATES.items()
        },
        "candidate_prior_negative_disclosure_policy": {
            "mode": "nonblocking_disclosure",
            "core_earnings_same_axis_as": "uf_core_earnings_quality",
            "core_earnings_is_not_an_independent_third_axis": True,
            "price_delay_is_reverse_reuse_of_R209_high": True,
            "payables_prior_statistical_negatives": ["R393", "R429", "R431"],
        },
        "windows": {
            name: {
                "start": str(start),
                "end": str(end),
                "kind": spec["kind"],
                "order": spec["order"],
            }
            for name, spec in ALL_WINDOWS.items()
            for start, end in [(spec["start"], spec["end"])]
        },
        "outer_windows": {
            name: {"start": str(start), "end": str(end)}
            for name, (start, end) in OUTER_WINDOWS.items()
        },
        "score": score_contract(),
        "execution": execution_contract(),
        "run_budget": {
            "counts": plan["counts"],
            "variants": list(variant_specs()),
            "costs": {name: list(costs) for name, costs in _OUTER_COSTS.items()},
            "reuse_policy": "base p10/c3 reuses 12 published R659A/R657A records and replays curves",
            "new_policy": "seven new variants x twelve formal runs each; no R662R5/R663C recovery budget inheritance",
        },
        "selection_protocol": {
            "selection_scope": "train_only",
            "selection_windows": ["f1", "f2", "f3"],
            "selection_cost": "2x",
            "base_role": "reference_control_not_selection_candidate",
            "comparison": "new_variant_minus_base",
            "stage_1": (
                "three-fold incremental annual excess return Pareto frontier; base excluded"
            ),
            "point_eligibility": (
                "mean incremental annual excess > 0 AND compounded_incremental_return > 0 "
                "AND min_incremental_sharpe > 0"
            ),
            "stage_2": (
                "among individually eligible frontier points, maximize min fold incremental "
                "Sharpe, then total incremental return; validation/recent not used"
            ),
            "incremental_sharpe": (
                "annualized mean/sample-stdev of aligned daily candidate-minus-base returns"
            ),
            "no_winner_reason": (
                "all_frontier_points_nonpositive_incremental_return_or_min_sharpe"
            ),
            "validation_role": "confirm_only_no_reselection",
            "recent_role": "disclosure_only_no_reselection",
            "validation_used_for_selection": False,
            "recent_used_for_selection": False,
            "candidate_direction_used_for_selection": False,
        },
        "validation_policy": {
            "selected_validation_floor": -0.02,
            "selected_minus_base_floor": -0.01,
            "reselect_on_validation": False,
            "recent_used_for_selection": False,
            "status_when_no_winner": "not_run",
            "not_run_as_confirmation_when_no_winner": True,
            "grid_role_when_no_winner": "diagnostic_disclosure",
        },
        "diagnostic_policy": {
            "monthly": "diagnostic_only_no_veto",
            "concentration": "diagnostic_only_no_veto",
            "bootstrap": "diagnostic_only_no_veto",
            "time_concentrated": "diagnostic_only_no_veto",
            "cost_3x": "cost_disclosure",
            "cost_5x": "stress_disclosure_full_window_only",
        },
        "coverage_policy": {
            "no_zero_fill": True,
            "candidate_null_skips_numerator_and_denominator": True,
            "candidate_nonfinite_treated_as_missing": True,
            "source_zero_policy": "preserve_source_zero_no_extra_fill",
            "blend": "available-candidate equal mean with total candidate weight 0.10",
            "coverage_limited_is_disclosed": True,
            "coverage_threshold_is_not_a_zero_fill_rule": True,
        },
        "standard_validation": standard_validation_declaration(),
        "output_policy": output_policy(),
    }


def _candidate_prior_negative_disclosures(root: Path) -> dict[str, dict[str, Any]]:
    paths = _research_paths(root)
    source_specs = {
        "price_delay": [
            ("R209", paths["r209_result"]),
            ("R634A", paths["r634a_result"]),
        ],
        "core_earnings": [
            ("R632B", paths["r632b_result"]),
            ("R661A", paths["r661a_result"]),
            ("R429", paths["r429_result"]),
            ("R431", paths["r431_result"]),
        ],
        "payables": [
            ("R393", paths["r393_result"]),
            ("R429", paths["r429_result"]),
            ("R431", paths["r431_result"]),
        ],
    }
    out: dict[str, dict[str, Any]] = {}
    for key, rows in source_specs.items():
        spec = CANDIDATES[key]
        out[key] = {
            "candidate_key": key,
            "factor_id": spec["factor_id"],
            "kind": "nonblocking_disclosure",
            "blocking": False,
            "same_axis_as": spec.get("same_axis_as"),
            "prior_negative": list(spec.get("prior_negative") or []),
            "sources": [
                {
                    "research_id": research_id,
                    "path": str(path.relative_to(root)),
                    "sha256": verify_sidecar(path),
                }
                for research_id, path in rows
            ],
        }
    return out


def _factor_resolver_fingerprints(root: Path, factor_ids: Sequence[str]) -> dict[str, str]:
    """Resolve each candidate without trusting ambient ext-factor registration.

    Extension specs are rebuilt from the tracked ext config and joined with the
    tracked taxonomy before fingerprinting, so a clean process cannot silently
    resolve `ext_alt_hs300_price_delay_60d` as dangling.
    """
    from app.factor_research.references import ReferenceResolver, load_field_taxonomy
    from app.factors.ext_factors import ext_factor_specs

    data_dir = root / "data"
    taxonomy = load_field_taxonomy(data_dir)
    extension_specs = {spec.id: spec for spec in ext_factor_specs(data_dir)}
    builtin_resolver: Any | None = None
    out: dict[str, str] = {}
    for factor_id in factor_ids:
        spec = extension_specs.get(factor_id)
        if spec is not None:
            resolver = ReferenceResolver(
                specs=[spec],
                taxonomy={factor_id: taxonomy.get(factor_id, {})},
            )
        else:
            if builtin_resolver is None:
                builtin_resolver = ReferenceResolver.from_current(data_dir)
            resolver = builtin_resolver
        resolved = resolver.resolve(factor_id)
        fingerprint = resolved.definition_fingerprint
        if not fingerprint:
            raise RuntimeError(f"R664 factor resolver fingerprint unavailable: {factor_id}")
        out[factor_id] = str(fingerprint)
    return out


def _verify_r661a(root: Path | None = None) -> dict[str, Any]:
    paths = _research_paths(root)
    result_hash = verify_sidecar(paths["r661a_result"])
    prereg_hash = verify_sidecar(paths["r661a_prereg"])
    markdown_hash = verify_sidecar(paths["r661a_markdown"])
    runner_hash = sha256(
        _project_root() / "scripts/research_r661a_full_library_incremental_screen.py"
    )
    if result_hash != R661A_RESULT_SHA256:
        raise RuntimeError("R661A result hash changed")
    if prereg_hash != R661A_PREREGISTRATION_SHA256:
        raise RuntimeError("R661A preregistration hash changed")
    if markdown_hash != R661A_MARKDOWN_SHA256:
        raise RuntimeError("R661A Markdown hash changed")
    if runner_hash != R661A_RUNNER_SHA256:
        raise RuntimeError("R661A runner hash changed")
    if verify_sidecar(paths["r662r5_result"]) != R662R5_RESULT_SHA256:
        raise RuntimeError("R662R5 prior-negative result hash changed")
    if verify_sidecar(paths["r663c_result"]) != R663C_RESULT_SHA256:
        raise RuntimeError("R663C same-axis negative result hash changed")
    result = json.loads(paths["r661a_result"].read_text(encoding="utf-8"))
    prereg = json.loads(paths["r661a_prereg"].read_text(encoding="utf-8"))
    if result.get("research_id") != "R661A" or prereg.get("research_id") != "R661A":
        raise RuntimeError("R661A identity mismatch")
    selection = (prereg.get("parameters") or {}).get("selection_protocol") or {}
    if selection.get("validation_used_for_selection") is not False:
        raise RuntimeError("R661A validation was used for selection")
    if selection.get("recent_used_for_selection") is not False:
        raise RuntimeError("R661A recent was used for selection")
    factor_rows = {
        str(row["factor_id"]): row
        for row in (result.get("metrics") or {}).get("factor_table") or []
    }
    expected = {spec["factor_id"] for spec in CANDIDATES.values()}
    missing = sorted(expected - set(factor_rows))
    if missing:
        raise RuntimeError(f"R661A factor table missing R664 candidates: {missing}")
    candidate_rows: dict[str, dict[str, Any]] = {}
    for spec in CANDIDATES.values():
        row = factor_rows[spec["factor_id"]]
        checks = {
            "disposition": row.get("disposition") == spec["r661a_disposition"],
            "selected_direction": row.get("selected_direction") == spec["direction"],
            "declared_direction": row.get("declared_direction") == spec["catalog_direction"],
            "coverage_present": row.get("coverage_full") is not None,
            "train_partial_ic_present": row.get("train_partial_ic") is not None,
            "train_partial_nw_t_present": row.get("train_partial_nw_t") is not None,
        }
        if not all(checks.values()):
            raise RuntimeError(f"R661A candidate lineage changed: {spec['factor_id']}: {checks}")
        candidate_rows[spec["factor_id"]] = row
    return {
        "result": result,
        "preregistration": prereg,
        "result_sha256": result_hash,
        "preregistration_sha256": prereg_hash,
        "markdown_sha256": markdown_hash,
        "runner_sha256": runner_hash,
        "r662r5_result_sha256": R662R5_RESULT_SHA256,
        "r663c_result_sha256": R663C_RESULT_SHA256,
        "candidate_rows": candidate_rows,
        "selection_protocol": selection,
    }


def _verify_factor_set(root: Path | None = None, *, required: bool = False) -> dict[str, Any]:
    root = Path(root or _project_root())
    versions = root / "data" / "factor_research" / "sets" / FACTOR_SET_ID / "versions"
    for version, expected in FROZEN_FACTOR_SET_FILE_SHA256.items():
        path = versions / f"v{version:04d}.json"
        if not path.is_file():
            raise FileNotFoundError(f"missing frozen R664 factor set version: {path}")
        actual = sha256(path)
        if actual != expected:
            raise RuntimeError(
                f"R664 must not modify frozen factor set v{version}: {actual} != {expected}"
            )
    path = _research_paths(root)["factor_set"]
    if not path.is_file():
        if required:
            raise FileNotFoundError(f"missing R664 factor set version: {path}")
        return {
            "status": "missing_pending_v7",
            "path": str(path.relative_to(root)),
            "version": FACTOR_SET_VERSION,
            "parent_version": FACTOR_SET_PARENT_VERSION,
            "file_sha256": None,
            "content_sha256": None,
            "members": {},
            "expected_candidates": {
                spec["factor_id"]: spec["direction"] for spec in CANDIDATES.values()
            },
        }
    payload = json.loads(path.read_text(encoding="utf-8"))
    sidecar_hash = verify_sidecar(path)
    if (
        payload.get("set_id") != FACTOR_SET_ID
        or int(payload.get("version") or 0) != FACTOR_SET_VERSION
    ):
        raise RuntimeError("R664 factor set identity mismatch")
    if int(payload.get("parent_version") or 0) != FACTOR_SET_PARENT_VERSION:
        raise RuntimeError("R664 factor set parent version changed")
    scope = payload.get("scope") or {}
    if scope.get("research_only") != "true":
        raise RuntimeError("R664 factor set scope must remain research-only")
    if scope.get("active_version") not in {None, "null"}:
        raise RuntimeError("R664 factor set scope must not contain an active version")
    if scope.get("r664_missing_policy") not in {None, "no_zero_fill"}:
        raise RuntimeError("R664 factor set missing policy changed")
    head_path = path.parents[1] / "head.json"
    if not head_path.is_file():
        raise FileNotFoundError(f"missing factor set head: {head_path}")
    head = json.loads(head_path.read_text(encoding="utf-8"))
    if head.get("active_version") is not None:
        raise RuntimeError("R664 factor set head must not be active")
    if int(head.get("watch_version") or 0) != FACTOR_SET_PARENT_VERSION:
        raise RuntimeError("R664 factor set must not move the watch head")
    members = {str(row["factor_id"]): row for row in payload.get("members") or []}
    expected = {spec["factor_id"]: spec for spec in CANDIDATES.values()}
    missing = sorted(set(expected) - set(members))
    if missing:
        raise RuntimeError(f"R664 factor set is missing candidates: {missing}")
    resolver_fingerprints = _factor_resolver_fingerprints(root, sorted(expected))
    for factor_id, spec in expected.items():
        member = members[factor_id]
        if member.get("direction") != spec["direction"]:
            raise RuntimeError(f"R664 factor set direction mismatch: {factor_id}")
        if float(member.get("weight") or 0.0) != CANDIDATE_WEIGHT:
            raise RuntimeError(f"R664 factor set nominal weight mismatch: {factor_id}")
        member_fingerprint = str(member.get("definition_fingerprint") or "")
        if member_fingerprint != resolver_fingerprints[factor_id]:
            raise RuntimeError(
                "R664 factor set resolver fingerprint mismatch: "
                f"{factor_id}: {member_fingerprint} != {resolver_fingerprints[factor_id]}"
            )
        if member.get("membership_status") != "watch" or member.get("research_only") is not True:
            raise RuntimeError(f"R664 factor set candidate is not watch/research-only: {factor_id}")
    return {
        "status": "verified",
        "path": str(path.relative_to(root)),
        "file_sha256": sidecar_hash,
        "content_sha256": str(payload.get("content_sha256") or ""),
        "version": FACTOR_SET_VERSION,
        "parent_version": int(payload.get("parent_version") or 0),
        "members": members,
        "payload": payload,
    }


def _verify_prior_negative_registry(root: Path | None = None) -> dict[str, dict[str, Any]]:
    root = Path(root or _project_root())
    verified: dict[str, dict[str, Any]] = {}
    for row in PRIOR_NEGATIVE_EXCLUSIONS:
        sources = list(row.get("sources") or [])
        if not sources:
            raise RuntimeError(f"R664 exclusion registry has no source: {row['axis']}")
        if sources[0]["sha256"] != row.get("source_result_sha256"):
            raise RuntimeError(f"R664 exclusion primary source mismatch: {row['axis']}")
        for source in sources:
            path = root / str(source["path"])
            actual = verify_sidecar(path)
            if actual != source["sha256"]:
                raise RuntimeError(
                    f"R664 exclusion source hash changed: {source['research_id']}:{path}"
                )
            existing = verified.get(str(source["research_id"]))
            current = {
                "path": str(source["path"]),
                "sha256": actual,
            }
            if existing is not None and existing != current:
                raise RuntimeError(
                    f"R664 exclusion source identity conflict: {source['research_id']}"
                )
            verified[str(source["research_id"])] = current
    return verified


def validate_candidate_binding(binding: dict[str, Any]) -> None:
    _verify_prior_negative_registry()
    candidates = list(binding.get("candidates") or [])
    factor_ids = [str(row.get("factor_id") or "") for row in candidates]
    axes = [str(row.get("axis") or "") for row in candidates]
    if any(not value for value in factor_ids + axes):
        raise RuntimeError("R664 candidate binding requires unique factor_id and axis")
    if len(factor_ids) != len(set(factor_ids)) or len(axes) != len(set(axes)):
        raise RuntimeError("R664 raw/residual candidates must map to unique factor/axis")
    excluded_ids = {
        factor_id for row in PRIOR_NEGATIVE_EXCLUSIONS for factor_id in row.get("factor_ids") or []
    }
    excluded_axes = {
        axis
        for row in PRIOR_NEGATIVE_EXCLUSIONS
        for axis in row.get("tested_axes") or [row.get("axis")]
    }
    for row in candidates:
        if row.get("factor_id") in excluded_ids or row.get("axis") in excluded_axes:
            raise RuntimeError(
                "R664 candidate must be novel relative to prior-negative axes: "
                f"{row.get('factor_id')} / {row.get('axis')}"
            )
        if row.get("direction") not in {"high", "low"}:
            raise RuntimeError("R664 candidate direction must be high or low")


def _variant_component_factor_ids(spec: dict[str, Any]) -> list[str]:
    explicit = [str(value) for value in spec.get("component_factor_ids") or []]
    if explicit:
        return explicit
    if spec.get("kind") == "single" and spec.get("candidate_key") in CANDIDATES:
        return [str(CANDIDATES[str(spec["candidate_key"])]["factor_id"])]
    if spec.get("kind") == "blend":
        return [str(spec["factor_id"]) for spec in CANDIDATES.values()]
    return []


def validate_variant_novelty(specs: Sequence[dict[str, Any]]) -> None:
    for spec in specs:
        variant = str(spec.get("variant") or "")
        components = set(_variant_component_factor_ids(spec))
        for excluded in PRIOR_NEGATIVE_EXCLUSIONS:
            excluded_variants = set(excluded.get("variants") or [])
            excluded_components = set(excluded.get("component_factor_ids") or [])
            mode = str(excluded.get("variant_exclusion") or "")
            if mode == "exact" and variant in excluded_variants:
                raise RuntimeError(f"R664 variant must be novel: exact excluded variant {variant}")
            if (
                excluded_components
                and components == excluded_components
                and (mode == "components" or variant in excluded_variants)
            ):
                raise RuntimeError(
                    f"R664 variant must be novel: excluded component set for {variant}"
                )


def _candidate_binding(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or _project_root())
    r661a = _verify_r661a(root)
    factor_set = _verify_factor_set(root, required=False)
    specs = _r661a().factor_specs()
    factor_ids = [spec["factor_id"] for spec in CANDIDATES.values()]
    resolver_fingerprints = _factor_resolver_fingerprints(root, factor_ids)
    rows: list[dict[str, Any]] = []
    for key, spec in CANDIDATES.items():
        factor_id = spec["factor_id"]
        factor_spec = specs.get(factor_id)
        if factor_spec is None:
            raise RuntimeError(f"R664 candidate missing from factor library: {factor_id}")
        if factor_spec.get("future_data_status") != "clear":
            raise RuntimeError(f"R664 candidate is not future-data clear: {factor_id}")
        if factor_spec.get("lookahead_blocked"):
            raise RuntimeError(f"R664 candidate is lookahead blocked: {factor_id}")
        if not factor_spec.get("computable"):
            raise RuntimeError(f"R664 candidate is not computable: {factor_id}")
        row = r661a["candidate_rows"][factor_id]
        coverage = float(row.get("coverage_full") or 0.0)
        if not math.isfinite(coverage) or coverage <= 0.0 or coverage > 1.0:
            raise RuntimeError(f"R664 candidate coverage invalid: {factor_id}: {coverage}")
        member = factor_set["members"].get(factor_id)
        rows.append(
            {
                "candidate_key": key,
                "factor_id": factor_id,
                "label": spec["label"],
                "direction": spec["direction"],
                "axis": spec["axis"],
                "catalog_direction": spec["catalog_direction"],
                "orientation": spec["orientation"],
                "pit_status": factor_spec.get("pit_status"),
                "coverage_full": round(coverage, 6),
                "coverage_limited": _coverage_limited(coverage),
                "zero_ratio_full": None,
                "zero_policy": spec["zero_policy"],
                "kind": spec.get("kind"),
                "factor_version": spec.get("factor_version"),
                "binding_status": spec.get("binding_status"),
                "same_axis_as": spec.get("same_axis_as"),
                "prior_negative": list(spec.get("prior_negative") or []),
                "manifest_definition_fingerprint": factor_spec.get("definition_fingerprint"),
                "resolver_definition_fingerprint": resolver_fingerprints[factor_id],
                "factor_set_member_fingerprint": (
                    member.get("definition_fingerprint") if member else None
                ),
                "factor_set_nominal_weight": CANDIDATE_WEIGHT,
                "r661a_selected_direction": row.get("selected_direction"),
                "r661a_selected_orientation": row.get("selected_orientation"),
                "r661a_disposition": row.get("disposition"),
                "r661a_train_partial_ic": row.get("train_partial_ic"),
                "r661a_train_partial_nw_t": row.get("train_partial_nw_t"),
                "baseline_corr": row.get("baseline_corr"),
                "prior_negative_note": spec.get("prior_negative_note"),
            }
        )
    binding = {
        "source_research_id": "R661A",
        "result_sha256": r661a["result_sha256"],
        "preregistration_sha256": r661a["preregistration_sha256"],
        "runner_sha256": r661a["runner_sha256"],
        "markdown_sha256": r661a["markdown_sha256"],
        "prior_negative_research_id": "R662R5",
        "prior_negative_result_sha256": r661a["r662r5_result_sha256"],
        "same_axis_negative_research_id": "R663C",
        "same_axis_negative_result_sha256": r661a["r663c_result_sha256"],
        "factor_set_id": FACTOR_SET_ID,
        "factor_set_version": FACTOR_SET_VERSION,
        "factor_set_status": factor_set["status"],
        "factor_set_parent_version": FACTOR_SET_PARENT_VERSION,
        "factor_set_file_sha256": factor_set["file_sha256"],
        "factor_set_content_sha256": factor_set["content_sha256"],
        "candidate_count": len(rows),
        "candidates": rows,
        "prior_negative_disclosures": _candidate_prior_negative_disclosures(root),
        "exclusion_registry": list(PRIOR_NEGATIVE_EXCLUSIONS),
        "selection_scope": "train_only",
        "validation_used_for_selection": False,
        "recent_used_for_selection": False,
        "missing_policy": "no_zero_fill",
        "source_zero_policy": "preserve_source_zero_no_extra_fill",
    }
    _verify_prior_negative_registry(root)
    validate_candidate_binding(binding)
    validate_variant_novelty(variant_specs())
    return binding


def _base_terms_expr() -> tuple[pl.Expr, pl.Expr]:
    r657a = _r657a()
    ep_weight = r657a._ep_weight_expr(7)
    ep_non_null = pl.col("_r657_rank_ep_raw").is_not_null()
    cash_non_null = pl.col("_r657_rank_cash_quality_residual").is_not_null()
    numerator = (
        pl.col("_core_numerator")
        + pl.when(ep_non_null).then(ep_weight * pl.col("_r657_rank_ep_raw")).otherwise(0.0)
        + pl.when(cash_non_null)
        .then(0.25 * pl.col("_r657_rank_cash_quality_residual"))
        .otherwise(0.0)
    )
    denominator = (
        pl.col("_core_denominator")
        + pl.when(ep_non_null).then(ep_weight).otherwise(0.0)
        + pl.when(cash_non_null).then(0.25).otherwise(0.0)
    )
    return numerator, denominator


def _composite_score_expr(
    *,
    numerator: pl.Expr,
    denominator: pl.Expr,
    candidate_rank: pl.Expr | None = None,
    candidate_weight: float = 0.0,
) -> pl.Expr:
    num = numerator
    den = denominator
    if candidate_rank is not None and candidate_weight != 0.0:
        candidate_valid = candidate_rank.is_not_null() & candidate_rank.is_finite()
        num = num + pl.when(candidate_valid).then(
            pl.lit(float(candidate_weight)) * candidate_rank
        ).otherwise(0.0)
        den = den + pl.when(candidate_valid).then(pl.lit(float(candidate_weight))).otherwise(0.0)
    return pl.when(den > 0.0).then(num / den * 100.0).otherwise(pl.lit(float("nan")))


def _available_blend_expr(columns: Sequence[str]) -> pl.Expr:
    valid = [pl.col(column).is_not_null() & pl.col(column).is_finite() for column in columns]
    count = pl.sum_horizontal([item.cast(pl.Int8) for item in valid])
    total = pl.sum_horizontal(
        [
            pl.when(item).then(pl.col(column)).otherwise(0.0)
            for item, column in zip(valid, columns, strict=True)
        ]
    )
    return pl.when(count > 0).then(total / count.cast(pl.Float64)).otherwise(None)


def _directional_candidate_rank_frame(frame: pl.DataFrame, key: str) -> pl.DataFrame:
    spec = CANDIDATES[key]
    raw_column = str(spec["factor_id"])
    finite_column = RANK_FIELDS[key]["finite"]
    raw_rank = RANK_FIELDS[key]["raw"]
    value = pl.col(raw_column).cast(pl.Float64)
    finite = pl.when(value.is_not_null() & value.is_finite()).then(value).otherwise(None)
    ranked = frame.with_columns(finite.alias(finite_column))
    return ranked.with_columns(
        _r652a()
        ._directional_percentile_expr(finite_column, str(spec["direction"]))
        .cast(pl.Float64)
        .alias(raw_rank)
    )


def _materialize_candidate_scores(panel: pl.DataFrame) -> tuple[pl.DataFrame, dict[str, Any]]:
    required = {
        "date",
        "symbol",
        "_core_numerator",
        "_core_denominator",
        "_r657_rank_ep_raw",
        "_r657_rank_cash_quality_residual",
        SCORE_FIELDS[BASE_VARIANT],
    }
    missing = sorted(required - set(panel.columns))
    if missing:
        raise RuntimeError(f"R664 base panel missing columns: {missing}")
    for spec in CANDIDATES.values():
        if spec["factor_id"] not in panel.columns:
            raise RuntimeError(f"R664 factor panel missing candidate: {spec['factor_id']}")

    r652a = _r652a()
    scored = panel
    for key in CANDIDATES:
        scored = _directional_candidate_rank_frame(scored, key)
    residual_diagnostics: dict[str, Any] = {}
    for key in CANDIDATES:
        scored, diagnostics = r652a._residualize_rank_against_core(
            scored,
            RANK_FIELDS[key]["raw"],
            RANK_FIELDS[key]["residual_raw"],
            RANK_FIELDS[key]["residual"],
        )
        residual_diagnostics[key] = diagnostics
    scored = scored.with_columns(
        _available_blend_expr([RANK_FIELDS[key]["raw"] for key in CANDIDATES]).alias(
            BLEND_RANK_FIELD
        ),
        pl.sum_horizontal(
            [pl.col(RANK_FIELDS[key]["raw"]).is_not_null().cast(pl.Int8) for key in CANDIDATES]
        ).alias(AVAILABLE_COUNT_FIELD),
    )

    numerator, denominator = _base_terms_expr()
    scored = scored.with_columns(
        numerator.alias(BASE_NUMERATOR_FIELD),
        denominator.alias(BASE_DENOMINATOR_FIELD),
    )
    base_check = _composite_score_expr(
        numerator=pl.col(BASE_NUMERATOR_FIELD),
        denominator=pl.col(BASE_DENOMINATOR_FIELD),
    )
    scored = scored.with_columns(base_check.alias(BASE_SCORE_CHECK_FIELD))
    diff = scored.select(
        (pl.col(BASE_SCORE_CHECK_FIELD) - pl.col(SCORE_FIELDS[BASE_VARIANT])).abs().max()
    ).item()
    if diff is None or not math.isfinite(float(diff)) or float(diff) > 1e-9:
        raise RuntimeError(f"R664 base score reconstruction mismatch: {diff}")

    score_exprs = []
    for spec in variant_specs():
        variant = spec["variant"]
        if variant == BASE_VARIANT:
            expr = _composite_score_expr(
                numerator=pl.col(BASE_NUMERATOR_FIELD),
                denominator=pl.col(BASE_DENOMINATOR_FIELD),
            )
        elif spec["kind"] == "single":
            key = str(spec["candidate_key"])
            mode = str(spec["mode"])
            expr = _composite_score_expr(
                numerator=pl.col(BASE_NUMERATOR_FIELD),
                denominator=pl.col(BASE_DENOMINATOR_FIELD),
                candidate_rank=pl.col(RANK_FIELDS[key][mode]),
                candidate_weight=CANDIDATE_WEIGHT,
            )
        elif spec["kind"] == "blend":
            expr = _composite_score_expr(
                numerator=pl.col(BASE_NUMERATOR_FIELD),
                denominator=pl.col(BASE_DENOMINATOR_FIELD),
                candidate_rank=pl.col(BLEND_RANK_FIELD),
                candidate_weight=BLEND_CANDIDATE_WEIGHT,
            )
        else:
            raise RuntimeError(f"R664 unknown variant kind: {spec}")
        score_exprs.append(expr.alias(SCORE_FIELDS[variant]))
    scored = scored.with_columns(score_exprs).sort(["date", "symbol"])
    diagnostics = _score_diagnostics(scored)
    return scored, {
        "residual_diagnostics": residual_diagnostics,
        "score_diagnostics": diagnostics,
        "base_score_reconstruction_max_abs_diff": float(diff),
        "blend_policy": "available_candidate_equal_mean_total_weight_0.10",
    }


def _window_rows(panel: pl.DataFrame, start: date, end: date) -> pl.DataFrame:
    return panel.filter((pl.col("date") >= start) & (pl.col("date") <= end))


def _score_diagnostics(panel: pl.DataFrame) -> dict[str, Any]:
    windows = {**OUTER_WINDOWS, **{fold["id"]: (fold["start"], fold["end"]) for fold in FOLDS}}
    rows: dict[str, dict[str, Any]] = {}
    for variant in VARIANT_ORDER:
        spec = next(item for item in variant_specs() if item["variant"] == variant)
        per_window: dict[str, Any] = {}
        for window, (start, end) in windows.items():
            frame = _window_rows(panel, start, end)
            if frame.height == 0:
                raise RuntimeError(f"R664 score diagnostics empty window: {variant}:{window}")
            base_den = frame[BASE_DENOMINATOR_FIELD].to_numpy()
            score = frame[SCORE_FIELDS[variant]].to_numpy()
            valid_base = np.isfinite(base_den) & (base_den > 0.0)
            if variant == BASE_VARIANT:
                available = np.ones(frame.height, dtype=bool)
                effective_count = np.zeros(frame.height, dtype=float)
                covered = np.zeros(frame.height, dtype=bool)
            elif spec["kind"] == "single":
                rank = frame[RANK_FIELDS[str(spec["candidate_key"])][str(spec["mode"])]].to_numpy()
                available = np.isfinite(rank)
                effective_count = available.astype(float)
                covered = valid_base & available
            else:
                count = frame[AVAILABLE_COUNT_FIELD].to_numpy()
                available = count > 0
                effective_count = count.astype(float)
                covered = valid_base & available
            candidate_weight_actual = np.zeros(frame.height, dtype=float)
            base_weight_actual = np.ones(frame.height, dtype=float)
            candidate_weight = float(spec["candidate_weight"])
            candidate_weight_actual[covered] = candidate_weight / (
                base_den[covered] + candidate_weight
            )
            base_weight_actual[covered] = base_den[covered] / (base_den[covered] + candidate_weight)
            finite_score = np.isfinite(score)
            per_window[window] = {
                "rows": int(frame.height),
                "score_coverage": round(float(finite_score.sum()) / frame.height, 6),
                "candidate_coverage": (
                    0.0
                    if variant == BASE_VARIANT
                    else round(float(available.sum()) / frame.height, 6)
                ),
                "mean_effective_candidate_count": round(float(effective_count.mean()), 6),
                "mean_effective_candidate_weight": round(float(candidate_weight_actual.mean()), 6),
                "mean_base_weight": round(float(base_weight_actual.mean()), 6),
                "mean_effective_candidate_count_when_covered": (
                    round(float(effective_count[covered].mean()), 6) if covered.any() else None
                ),
                "mean_effective_candidate_weight_when_covered": (
                    round(float(candidate_weight_actual[covered].mean()), 6)
                    if covered.any()
                    else None
                ),
                "covered_rows": int(covered.sum()),
            }
        rows[variant] = per_window
    candidate_coverage: dict[str, dict[str, float]] = {}
    for key in CANDIDATES:
        candidate_coverage[key] = {}
        for mode in ("raw", "residual"):
            field = RANK_FIELDS[key][mode]
            frame = _window_rows(panel, START, CUTOFF)
            candidate_coverage[key][mode] = round(
                float(frame[field].is_not_null().sum()) / frame.height, 6
            )
    return {
        "windows": rows,
        "candidate_coverage_full": candidate_coverage,
        "full_window": {variant: rows[variant]["full"] for variant in VARIANT_ORDER},
    }


def _load_base_binding(root: Path | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
    root = Path(root or _project_root())
    loaded = _r659a()._load_prepared(root)
    source = _r659a().source_binding(root)
    return loaded, source


def _extend_prepared(
    loaded: dict[str, Any],
    panel: pl.DataFrame,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    p5 = loaded["p5"]
    r630 = _r644()._r630()
    prepared_by_window: dict[str, Any] = {}
    prepared_matrix: dict[str, Any] = {}
    score_binding: dict[str, Any] = {}
    fields = (SCORE_FIELDS[BASE_VARIANT], *NEW_SCORE_FIELDS)
    for window in ALL_WINDOWS:
        base_prepared = loaded["prepared_by_window"][window]
        prepared = p5._extend_prepared_with_panel(base_prepared, panel, list(NEW_SCORE_FIELDS))
        preview = r630._prepared_preview(prepared)
        base_preview = r630._prepared_preview(base_prepared)
        for key in ("symbols", "dates", "rows", "close_sha256", "symbols_sha256", "dates_sha256"):
            if preview.get(key) != base_preview.get(key):
                raise RuntimeError(f"R664 prepared {window} changed {key}")
        for field in fields:
            if field not in prepared.market_data.fields:
                raise RuntimeError(f"R664 prepared {window} missing score field: {field}")
        base_field = SCORE_FIELDS[BASE_VARIANT]
        if r630.array_digest(prepared.market_data.fields[base_field]) != r630.array_digest(
            base_prepared.market_data.fields[base_field]
        ):
            raise RuntimeError(f"R664 prepared {window} baseline score digest changed")
        prepared_by_window[window] = prepared
        prepared_matrix[window] = preview
        score_binding[window] = {
            field: r630.array_digest(prepared.market_data.fields[field]) for field in fields
        }
    return prepared_by_window, prepared_matrix, score_binding


def _verify_candidate_coverage(panel: pl.DataFrame, diagnostics: dict[str, Any]) -> dict[str, Any]:
    coverage = diagnostics["candidate_coverage_full"]
    out: dict[str, Any] = {}
    for key in CANDIDATES:
        spec = CANDIDATES[key]
        raw = float(coverage[key]["raw"])
        residual = float(coverage[key]["residual"])
        if not math.isfinite(raw) or not math.isfinite(residual):
            raise RuntimeError(f"R664 candidate coverage is non-finite: {key}")
        if not (0.0 < raw <= 1.0) or not (0.0 <= residual <= 1.0):
            raise RuntimeError(f"R664 candidate coverage out of range: {key}")
        raw_values = panel[spec["factor_id"]].cast(pl.Float64).to_numpy()
        finite = np.isfinite(raw_values)
        zeros = finite & (raw_values == 0.0)
        zero_ratio = float(zeros.sum()) / panel.height if panel.height else None
        out[key] = {
            "coverage_full": round(raw, 6),
            "raw_coverage_full": round(raw, 6),
            "residual_coverage_full": round(residual, 6),
            "coverage_limited": _coverage_limited(raw),
            "zero_ratio_full": round(zero_ratio, 6) if zero_ratio is not None else None,
        }
    full = diagnostics["full_window"]
    for variant in VARIANT_ORDER:
        if float(full[variant]["score_coverage"]) < 0.99:
            raise RuntimeError(f"R664 score coverage too low: {variant}")
    return out


def _load_prepared(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or _project_root())
    base, source = _load_base_binding(root)
    r661a = _verify_r661a(root)
    factor_set = _verify_factor_set(root)
    candidate_binding = _candidate_binding(root)
    factor_panel, factor_panel_evidence = _r661a()._build_r661_factor_panel(root, cutoff=CUTOFF)
    candidate_columns = [spec["factor_id"] for spec in CANDIDATES.values()]
    missing = sorted(set(candidate_columns) - set(factor_panel.columns))
    if missing:
        raise RuntimeError(f"R661A factor panel missing candidates: {missing}")
    joined = base["panel"].join(
        factor_panel.select(["date", "symbol", *candidate_columns]),
        on=["date", "symbol"],
        how="left",
        validate="1:1",
    )
    if joined.height != base["panel"].height:
        raise RuntimeError("R664 candidate join changed panel row count")
    panel, materialization = _materialize_candidate_scores(joined)
    prepared_by_window, prepared_matrix, score_binding = _extend_prepared(base, panel)
    coverage = _verify_candidate_coverage(panel, materialization["score_diagnostics"])
    for row in candidate_binding["candidates"]:
        key = row["candidate_key"]
        row["zero_ratio_full"] = coverage[key]["zero_ratio_full"]
        row["coverage_limited"] = coverage[key]["coverage_limited"]
        row["runtime_coverage_full"] = coverage[key]["raw_coverage_full"]
    declared_coverage = {
        row["factor_id"]: float(row["coverage_full"]) for row in candidate_binding["candidates"]
    }
    coverage_comparison: dict[str, Any] = {}
    for key, spec in CANDIDATES.items():
        declared = declared_coverage[spec["factor_id"]]
        actual = float(coverage[key]["raw_coverage_full"])
        difference = abs(actual - declared)
        coverage_comparison[key] = {
            "r661a_declared_coverage_full": declared,
            "runtime_coverage_full": actual,
            "absolute_difference": round(difference, 9),
            "declared_limited": _coverage_limited(declared),
            "runtime_limited": _coverage_limited(actual),
        }
        if difference > 1e-3:
            raise RuntimeError(
                f"R664 runtime candidate coverage differs from R661A: "
                f"{key}: declared={declared} runtime={actual}"
            )
    score_fingerprint = canonical_sha256(score_binding)
    return {
        **base,
        "root": root,
        "source_binding": source,
        "base_loaded": base,
        "base_source_binding": source,
        "r661a": r661a,
        "factor_set": factor_set,
        "candidate_binding": candidate_binding,
        "coverage_comparison": coverage_comparison,
        "factor_panel_evidence": factor_panel_evidence,
        "panel": panel,
        "materialization": materialization,
        "score_diagnostics": materialization["score_diagnostics"],
        "candidate_coverage": coverage,
        "prepared_by_window": prepared_by_window,
        "prepared_matrix": prepared_matrix,
        "score_binding": score_binding,
        "score_fingerprint": score_fingerprint,
    }


def binding_summary(root: Path | None = None) -> dict[str, Any]:
    loaded = _load_prepared(root)
    return {
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "score": score_contract(),
        "candidates": loaded["candidate_binding"],
        "factor_set": {
            "status": loaded["factor_set"]["status"],
            "path": loaded["factor_set"]["path"],
            "file_sha256": loaded["factor_set"]["file_sha256"],
            "content_sha256": loaded["factor_set"]["content_sha256"],
            "version": loaded["factor_set"]["version"],
        },
        "coverage": loaded["candidate_coverage"],
        "coverage_comparison": loaded["coverage_comparison"],
        "prior_negative_exclusions": list(PRIOR_NEGATIVE_EXCLUSIONS),
        "selection_protocol": scientific_design()["selection_protocol"],
        "validation_policy": scientific_design()["validation_policy"],
        "score_diagnostics": loaded["score_diagnostics"],
        "prepared_windows": sorted(loaded["prepared_by_window"]),
        "score_fingerprint": loaded["score_fingerprint"],
        "counts": run_plan()["counts"],
        "variants": list(variant_specs()),
        "execution": execution_contract(),
        "output_policy": output_policy(),
    }


def dry_diagnostic(root: Path | None = None) -> dict[str, Any]:
    plan = run_plan()
    return {
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "status": "dry_diagnostic_only",
        "score": score_contract(),
        "candidates": CANDIDATES,
        "prior_negative_exclusions": list(PRIOR_NEGATIVE_EXCLUSIONS),
        "selection_protocol": scientific_design()["selection_protocol"],
        "validation_policy": scientific_design()["validation_policy"],
        "counts": plan["counts"],
        "variants": list(variant_specs()),
        "execution": execution_contract(),
        "coverage_policy": scientific_design()["coverage_policy"],
        "standard_validation": standard_validation_declaration(),
        "output_policy": output_policy(),
    }


def _merge_bound_input_hashes(
    r659a_hashes: Mapping[str, Any],
    r661a_hashes: Mapping[str, Any],
) -> tuple[dict[str, str], dict[str, dict[str, Any]]]:
    base = {str(key): str(value) for key, value in r659a_hashes.items()}
    r661a = {str(key): str(value) for key, value in r661a_hashes.items()}
    merged = {
        **{f"r659a_input_{key}": value for key, value in base.items()},
        **{f"r661a_input_{key}": value for key, value in r661a.items()},
        **base,
    }
    comparison: dict[str, dict[str, Any]] = {}
    allowed_differences = {"current_members"}
    for key in sorted(set(base).intersection(r661a)):
        equal = base[key] == r661a[key]
        disclosed = key == "current_members"
        comparison[key] = {
            "r659a_sha256": base[key],
            "r661a_sha256": r661a[key],
            "equal": equal,
            "disclosed": disclosed,
        }
        if not equal and key not in allowed_differences:
            raise RuntimeError(
                f"R664 input hash conflict for shared key {key}: {base[key]} != {r661a[key]}"
            )
    merged["r659a_input_current_members_sha256"] = base.get("current_members", "")
    merged["r661a_input_current_members_sha256"] = r661a.get("current_members", "")
    merged["current_members_hashes_match"] = str(
        base.get("current_members") == r661a.get("current_members")
    ).lower()
    merged["current_members_difference_disclosed"] = "true"
    return merged, comparison


def _source_binding_hash(binding: dict[str, Any]) -> str:
    return canonical_sha256(
        {
            key: value
            for key, value in binding.items()
            if key not in {"source_payloads", "public_runs", "score_binding"}
        }
    )


def _preregistration_payload(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or _project_root())
    paths = _research_paths(root)
    loaded = _load_prepared(root)
    source = loaded["source_binding"]
    design = scientific_design()
    r661a_hashes = _r661a()._input_hashes(root)
    input_hashes, input_hash_comparison = _merge_bound_input_hashes(
        source["input_hashes"], r661a_hashes
    )
    input_hashes.update(
        {
            "r661a_preregistration_sha256": loaded["r661a"]["preregistration_sha256"],
            "r661a_result_sha256": loaded["r661a"]["result_sha256"],
            "r661a_runner_sha256": loaded["r661a"]["runner_sha256"],
            "r661a_markdown_sha256": loaded["r661a"]["markdown_sha256"],
            "r664_factor_set_file_sha256": loaded["factor_set"]["file_sha256"],
            "r664_factor_set_content_sha256": loaded["factor_set"]["content_sha256"],
            "r664_candidate_binding_sha256": canonical_sha256(loaded["candidate_binding"]),
            "r664_score_binding_sha256": loaded["score_fingerprint"],
            "r664_score_diagnostics_sha256": canonical_sha256(loaded["score_diagnostics"]),
            "r664_run_plan_sha256": canonical_sha256(run_plan()),
            "r664_variant_specs_sha256": canonical_sha256(list(variant_specs())),
            "r662r5_result_sha256": R662R5_RESULT_SHA256,
            "r663c_result_sha256": R663C_RESULT_SHA256,
            "r663c_result_path": "data/factor_research/research/r663c_factor_reuse_result.json",
            "r579_result_sha256": verify_sidecar(paths["r579_result"]),
            "r634a_result_sha256": verify_sidecar(paths["r634a_result"]),
            "r575_result_sha256": verify_sidecar(paths["r575_result"]),
            "r632b_result_sha256": verify_sidecar(paths["r632b_result"]),
            "r393_result_sha256": verify_sidecar(paths["r393_result"]),
            "r429_result_sha256": verify_sidecar(paths["r429_result"]),
            "r431_result_sha256": verify_sidecar(paths["r431_result"]),
            "r209_result_sha256": verify_sidecar(paths["r209_result"]),
            "r659a_result_sha256": verify_sidecar(paths["r659a_result"]),
            "r659a_preregistration_sha256": verify_sidecar(paths["r659a_prereg"]),
            "r659a_markdown_sha256": verify_sidecar(paths["r659a_markdown"]),
            "r657a_result_sha256": verify_sidecar(paths["r657a_result"]),
            "r657a_preregistration_sha256": verify_sidecar(paths["r657a_prereg"]),
            "r652a_result_sha256": verify_sidecar(paths["r652a_result"]),
        }
    )
    sample_windows = {
        window: {
            "start": spec["start"],
            "end": spec["end"],
            "load_start": loaded["prepared_matrix"][window]["start"],
            "load_end": loaded["prepared_matrix"][window]["end"],
            "kind": spec["kind"],
        }
        for window, spec in ALL_WINDOWS.items()
    }
    gates = {
        "known_limits": known_limits(),
        "selection_protocol": design["selection_protocol"],
        "validation_policy": design["validation_policy"],
        "diagnostic_policy": design["diagnostic_policy"],
        "coverage_policy": design["coverage_policy"],
        "run_budget": design["run_budget"],
        "score_fixed": design["score"],
        "execution": design["execution"],
        "standard_validation": standard_validation_declaration(),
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
        "data_source": (
            "project_historical_fixed_current_constituents+"
            "R661A_statistical_candidates+R657A_K7_cash_quality_0p25_prepared_score"
        ),
        "input_hashes": input_hashes,
        "parameters": {
            **design,
            "portfolio_binding_required": True,
            "universe": source["universe"],
            "known_limits": known_limits(),
            "snapshot_binding": source["snapshot_binding"],
            "prepared_matrix_binding": {
                "measured_before_any_return_run": True,
                "windows": loaded["prepared_matrix"],
                "score_binding": loaded["score_binding"],
                "score_fingerprint": loaded["score_fingerprint"],
            },
            "runtime_code_binding": {
                "measured_before_any_return_run": True,
                **source["runtime_code_binding"],
            },
            "source_artifact_binding": _r657a()._source_binding(root),
            "candidate_factor_binding": loaded["candidate_binding"],
            "helper_binding": _r657a()._helper_binding(),
            "reuse_binding": {
                "source_research_id": "R659A",
                "source_variant": "p10_c3",
                "source_score_field": SCORE_FIELDS[BASE_VARIANT],
                "source_result_sha256": verify_sidecar(paths["r659a_result"]),
                "source_preregistration_sha256": verify_sidecar(paths["r659a_prereg"]),
                "manifest_records": source["manifest_records"],
                "manifest_set_sha256": canonical_sha256(source["manifest_records"]),
                "replay_policy": {
                    "base_variant": BASE_VARIANT,
                    "reused_formal_run_count": 12,
                    "new_formal_run_count": 84,
                    "new_formal_run_count_scope": "seven_new_variants_x_twelve_runs",
                    "base_replay_is_new_evidence": False,
                },
            },
            "input_hash_comparison": input_hash_comparison,
            "coverage_comparison": loaded["coverage_comparison"],
            "prior_negative_binding": {
                "registry": list(PRIOR_NEGATIVE_EXCLUSIONS),
                "candidate_disclosures": loaded["candidate_binding"]["prior_negative_disclosures"],
                "r662r5_result_sha256": R662R5_RESULT_SHA256,
                "r663c_result_sha256": R663C_RESULT_SHA256,
                "r663c_result_path": "data/factor_research/research/r663c_factor_reuse_result.json",
            },
            "score_binding": loaded["score_binding"],
            "score_diagnostics": loaded["score_diagnostics"],
            "standard_binding": {
                "path": "docs/research-standard.md",
                "section": "1.1",
                "sha256": sha256(root / "docs" / "research-standard.md"),
            },
            "standard_validation": standard_validation_declaration(),
        },
        "sample": {
            "coverage": source["universe"]["coverage_window"],
            "windows": sample_windows,
            "pit_end": CUTOFF.isoformat(),
            "universe_policy": "fixed_current_constituents",
            "historical_pit_claim": False,
            "survivorship_bias": "acknowledged",
        },
        "execution": {
            "matching": "open_t+1",
            "cost_multiplier": 2,
            "cost_stress_multiplier": 3,
            "cost_warning_multiplier": 5,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "gates": gates,
        "falsification_checks": [
            "exactly eight variants: base, three raw, three residual, one blend",
            "exactly 84 new formal runs and 12 reused base records",
            "base p10/c3 manifests are hash-valid with saved/passed formal evidence",
            "base curves replay deterministically with curve SHA, stats and trade count exact",
            "candidate directions are price delay low, core earnings high, payables low",
            "source zeros remain valid; null and non-finite candidate values are never zero-filled",
            "single-axis overlays use 0.05 and the available-candidate raw blend uses total weight 0.10",
            "R662 margin, industry, inventory and blend axes remain excluded; R663C weak-factor axes are not retested",
            "coverage-limited candidates are disclosed and never zero-filled",
            "selection uses only F1/F2/F3 2x train folds and candidate-minus-base increments",
            "each frontier point independently requires positive mean incremental excess, compounded incremental return and min incremental Sharpe",
            "base is a reference control and is excluded from winner selection",
            "if every frontier point is ineligible, selected_variant is null and validation status is not_run",
            "validation never reselects; grids are diagnostic disclosure when no winner exists",
            "recent is disclosure-only and never used for selection",
            "score digest matches the published R657A K7 cash-quality 0.25 field",
            "published evidence contains exactly 96 records",
            "output policy has active_version=null and no orders or production",
        ],
        "output_policy": output_policy(),
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    return ResearchPreregistration.model_validate(payload).model_dump(mode="json")


def _write_immutable(path: Path, raw: bytes) -> None:
    path = Path(path)
    if path.exists() or path.with_name(path.name + ".sha256").exists():
        raise FileExistsError(f"immutable research artifact already exists: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.unlink(missing_ok=True)
    with temporary.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    try:
        os.link(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    path.with_name(path.name + ".sha256").write_text(
        f"{hashlib.sha256(raw).hexdigest()}  {path.name}\n", encoding="ascii"
    )


def freeze_preregistration(root: Path | None = None) -> Path:
    root = Path(root or _project_root())
    paths = _research_paths(root)
    if (
        paths["prereg"].exists()
        or paths["prereg"].with_name(paths["prereg"].name + ".sha256").exists()
    ):
        raise FileExistsError(f"R664 preregistration already exists: {paths['prereg']}")
    payload = _preregistration_payload(root)
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    _write_immutable(paths["prereg"], raw)
    return paths["prereg"]


def _verify_binding(root: Path | None = None, *, with_prepared: bool = False) -> dict[str, Any]:
    root = Path(root or _project_root())
    paths = _research_paths(root)
    prereg = ResearchPreregistration.model_validate_json(paths["prereg"].read_bytes())
    prereg_hash = verify_sidecar(paths["prereg"])
    if prereg.research_id != RESEARCH_ID or prereg.research_type != RESEARCH_TYPE:
        raise RuntimeError("R664 preregistration identity mismatch")
    if prereg.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R664 runner hash no longer matches preregistration")
    design = scientific_design()
    design_checks = {
        "selection_protocol": (
            prereg.parameters.get("selection_protocol"),
            design["selection_protocol"],
        ),
        "validation_policy": (
            prereg.parameters.get("validation_policy"),
            design["validation_policy"],
        ),
        "diagnostic_policy": (
            prereg.parameters.get("diagnostic_policy"),
            design["diagnostic_policy"],
        ),
        "coverage_policy": (
            prereg.parameters.get("coverage_policy"),
            design["coverage_policy"],
        ),
        "run_budget": (prereg.parameters.get("run_budget"), design["run_budget"]),
        "execution": (prereg.parameters.get("execution"), design["execution"]),
        "score": (prereg.parameters.get("score"), design["score"]),
        "standard_validation": (
            prereg.parameters.get("standard_validation"),
            standard_validation_declaration(),
        ),
        "candidate_prior_negative_disclosure_policy": (
            prereg.parameters.get("candidate_prior_negative_disclosure_policy"),
            design["candidate_prior_negative_disclosure_policy"],
        ),
    }
    for key, (actual, expected) in design_checks.items():
        if actual != expected:
            raise RuntimeError(f"R664 preregistration {key} changed")
    source = _r659a().source_binding(root)
    if prereg.parameters.get("reuse_binding", {}).get("manifest_set_sha256") != canonical_sha256(
        source["manifest_records"]
    ):
        raise RuntimeError("R664 reuse manifest binding mismatch")
    for key in ("kline_daily_enriched_full", "runtime_code_sha256"):
        if prereg.input_hashes.get(key) != source["input_hashes"].get(key):
            raise RuntimeError(f"R664 input binding changed: {key}")
    for window in ALL_WINDOWS:
        key = f"kline_daily_enriched_window_{window}"
        if prereg.input_hashes.get(key) != source["input_hashes"].get(key):
            raise RuntimeError(f"R664 input binding changed: {key}")
    result: dict[str, Any] = {
        "preregistration_sha256": prereg_hash,
        "preregistration": prereg,
        "source_binding": source,
    }
    if with_prepared:
        loaded = _load_prepared(root)
        expected_input_hashes, expected_input_comparison = _merge_bound_input_hashes(
            source["input_hashes"], _r661a()._input_hashes(root)
        )
        for key, expected in expected_input_hashes.items():
            if prereg.input_hashes.get(key) != expected:
                raise RuntimeError(f"R664 namespaced input hash mismatch: {key}")
        if prereg.parameters.get("input_hash_comparison") != expected_input_comparison:
            raise RuntimeError("R664 input hash comparison disclosure changed")
        if prereg.parameters.get("coverage_comparison") != loaded["coverage_comparison"]:
            raise RuntimeError("R664 coverage comparison disclosure changed")
        if loaded["prepared_matrix"] != prereg.parameters["prepared_matrix_binding"]["windows"]:
            raise RuntimeError("R664 prepared matrix binding mismatch")
        if loaded["score_binding"] != prereg.parameters["prepared_matrix_binding"]["score_binding"]:
            raise RuntimeError("R664 score binding mismatch")
        if loaded["score_fingerprint"] != prereg.parameters["prepared_matrix_binding"].get(
            "score_fingerprint"
        ):
            raise RuntimeError("R664 score fingerprint mismatch")
        if prereg.parameters.get("candidate_factor_binding") != loaded["candidate_binding"]:
            raise RuntimeError("R664 candidate binding mismatch")
        expected_hashes = {
            "r661a_result_sha256": loaded["r661a"]["result_sha256"],
            "r661a_preregistration_sha256": loaded["r661a"]["preregistration_sha256"],
            "r664_factor_set_file_sha256": loaded["factor_set"]["file_sha256"],
            "r664_factor_set_content_sha256": loaded["factor_set"]["content_sha256"],
            "r664_candidate_binding_sha256": canonical_sha256(loaded["candidate_binding"]),
            "r664_score_binding_sha256": loaded["score_fingerprint"],
            "r664_score_diagnostics_sha256": canonical_sha256(loaded["score_diagnostics"]),
            "r662r5_result_sha256": R662R5_RESULT_SHA256,
            "r663c_result_sha256": R663C_RESULT_SHA256,
            "r634a_result_sha256": verify_sidecar(_research_paths(root)["r634a_result"]),
            "r579_result_sha256": verify_sidecar(_research_paths(root)["r579_result"]),
            "r575_result_sha256": verify_sidecar(_research_paths(root)["r575_result"]),
            "r632b_result_sha256": verify_sidecar(_research_paths(root)["r632b_result"]),
            "r393_result_sha256": verify_sidecar(_research_paths(root)["r393_result"]),
            "r429_result_sha256": verify_sidecar(_research_paths(root)["r429_result"]),
            "r431_result_sha256": verify_sidecar(_research_paths(root)["r431_result"]),
            "r209_result_sha256": verify_sidecar(_research_paths(root)["r209_result"]),
        }
        for key, expected in expected_hashes.items():
            if prereg.input_hashes.get(key) != expected:
                raise RuntimeError(f"R664 input hash mismatch: {key}")
        result["prepared"] = loaded
    return result


def preflight(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or _project_root())
    factor_set_required = _verify_factor_set(root, required=True)
    binding = _verify_binding(root, with_prepared=True)
    loaded = binding["prepared"]
    validation_start, validation_end = OUTER_WINDOWS["validation"]
    validation_prepared = loaded["prepared_by_window"]["validation"]
    base_config = _r659a()._build_replay_config(
        loaded,
        validation_prepared,
        start=validation_start,
        end=validation_end,
        cost="2x",
        max_positions=BASE_MAX_POSITIONS,
        industry_cap=BASE_INDUSTRY_CAP,
    )
    base_typed_checks = _typed_config_checks(
        base_config,
        prepared=validation_prepared,
        service=loaded["service"],
        score_field=SCORE_FIELDS[BASE_VARIANT],
        start=validation_start,
        end=validation_end,
        cost="2x",
        max_positions=BASE_MAX_POSITIONS,
        industry_cap=BASE_INDUSTRY_CAP,
        label="preflight:base:validation:2x",
    )
    candidate_spec = next(
        item for item in variant_specs() if item["variant"] == "price_delay_raw_w0p05"
    )
    candidate_config = _build_candidate_replay_config(
        loaded,
        validation_prepared,
        score_field=candidate_spec["score_field"],
        start=validation_start,
        end=validation_end,
        cost="2x",
        max_positions=BASE_MAX_POSITIONS,
        industry_cap=BASE_INDUSTRY_CAP,
    )
    candidate_typed_checks = _typed_config_checks(
        candidate_config,
        prepared=validation_prepared,
        service=loaded["service"],
        score_field=candidate_spec["score_field"],
        start=validation_start,
        end=validation_end,
        cost="2x",
        max_positions=BASE_MAX_POSITIONS,
        industry_cap=BASE_INDUSTRY_CAP,
        label="preflight:candidate:price_delay_raw_w0p05:validation:2x",
    )
    checks = {
        "base_typed_config_and_signature": all(base_typed_checks.values()),
        "candidate_typed_config_and_signature": all(candidate_typed_checks.values()),
        "preregistration_sidecar": len(binding["preregistration_sha256"]) == 64,
        "seven_prepared_windows": set(loaded["prepared_by_window"]) == set(ALL_WINDOWS),
        "eight_variants": len(variant_specs()) == 8,
        "new_84_reuse_12_total_96": run_plan()["counts"]
        == {
            "new": 84,
            "reuse": 12,
            "total": 96,
            "per_variant": {variant: 12 for variant in VARIANT_ORDER},
        },
        "candidate_directions": {key: spec["direction"] for key, spec in CANDIDATES.items()}
        == {"price_delay": "low", "core_earnings": "high", "payables": "low"},
        "prior_negative_axes_excluded": set(
            row["axis"] for row in PRIOR_NEGATIVE_EXCLUSIONS
        ).isdisjoint(spec["axis"] for spec in CANDIDATES.values()),
        "all_candidate_coverage_disclosed": all(
            0.0 < float(item["coverage_full"]) <= 1.0
            and "raw_coverage_full" in item
            and "residual_coverage_full" in item
            for item in loaded["candidate_coverage"].values()
        ),
        "coverage_limited_is_disclosed": _coverage_limited_flags_match(
            loaded["candidate_coverage"]
        ),
        "coverage_comparison_recorded": set(loaded["coverage_comparison"]) == set(CANDIDATES),
        "base_score_reconstruction": loaded["materialization"][
            "base_score_reconstruction_max_abs_diff"
        ]
        <= 1e-9,
        "all_score_fields_present": all(
            field in loaded["prepared_by_window"]["full"].market_data.fields
            for field in SCORE_FIELDS.values()
        ),
        "score_fingerprint": len(loaded["score_fingerprint"]) == 64,
        "factor_set_verified": factor_set_required["status"] == "verified",
        "factor_set_watch_only": all(
            member.get("membership_status") == "watch" and member.get("research_only") is True
            for member in factor_set_required["members"].values()
            if member.get("factor_id") in {spec["factor_id"] for spec in CANDIDATES.values()}
        ),
        "no_active_version": output_policy()["active_version"] is None,
        "standard_validation_declared": standard_validation_declaration()["parameter_mc"]["status"]
        == "fixed_frozen",
        "no_winner_contract_declared": scientific_design()["validation_policy"][
            "status_when_no_winner"
        ]
        == "not_run",
    }
    failed = [key for key, value in checks.items() if not value]
    if failed:
        raise RuntimeError(f"R664 preflight failed: {failed}")
    return {
        "research_id": RESEARCH_ID,
        "status": "pass",
        "preregistration_sha256": binding["preregistration_sha256"],
        "checks": checks,
        "counts": run_plan()["counts"],
        "candidates": loaded["candidate_binding"],
        "candidate_coverage": loaded["candidate_coverage"],
        "base_typed_config_checks": base_typed_checks,
        "candidate_typed_config_checks": candidate_typed_checks,
        "score_diagnostics": loaded["score_diagnostics"],
        "score_fingerprint": loaded["score_fingerprint"],
        "factor_set": {
            "status": factor_set_required["status"],
            "path": factor_set_required["path"],
            "file_sha256": factor_set_required["file_sha256"],
            "content_sha256": factor_set_required["content_sha256"],
        },
        "output_policy": output_policy(),
    }


def _typed_config_checks(
    config: Any,
    *,
    prepared: Any,
    service: Any,
    score_field: str,
    start: date,
    end: date,
    cost: str,
    max_positions: int,
    industry_cap: int,
    label: str,
) -> dict[str, Any]:
    if cost not in _COST_PROFILES:
        raise RuntimeError(f"R664:{label}: unknown cost label {cost}")
    params = getattr(config, "params", None) or {}
    overrides = getattr(config, "overrides", None) or {}
    scoring = params.get("scoring") or {}
    directions = params.get("directions") or {}
    cost_profile = _COST_PROFILES[cost]
    prepared_signature = prepared.signature == service._matrix_prepare_signature(config)
    checks = {
        "typed_config_start": str(getattr(config, "start", None)) == str(start),
        "typed_config_end": str(getattr(config, "end", None)) == str(end),
        "typed_config_max_positions": getattr(config, "max_positions", None) == max_positions,
        "typed_config_industry_cap": params.get("max_industry_positions") == industry_cap,
        "typed_config_top_rank": params.get("top_rank") == max(20, max_positions),
        "typed_config_max_hold_days": overrides.get("max_hold_days") == 60,
        "typed_config_stop_loss": _float_matches(overrides.get("stop_loss"), -0.12),
        "typed_config_trailing_stop_none": overrides.get("trailing_stop") is None,
        "typed_config_matching_open_t1": getattr(config, "matching", None) == "open_t+1",
        "typed_config_max_exposure": _float_matches(getattr(config, "max_exposure_pct", None), 1.0),
        "typed_config_equal_sizing": (
            getattr(config, "position_sizing", None) == "equal"
            and getattr(config, "position_policy", None) is None
            and getattr(config, "position_policy_params", None) is None
        ),
        "typed_config_single_score": scoring == {score_field: 1.0},
        "typed_config_direction_high": directions.get(score_field) == "high",
        "prepared_signature": bool(prepared_signature),
        **{
            f"typed_config_{field}": _float_matches(getattr(config, field, None), expected)
            for field, expected in cost_profile.items()
        },
    }
    if not all(checks.values()):
        failed = [key for key, value in checks.items() if not value]
        raise RuntimeError(f"R664:{label}: typed config gate failed: {failed}")
    return checks


def _validate_base_sample_result(
    *,
    source: dict[str, Any],
    metrics: dict[str, Any],
    stats: dict[str, Any],
    trade_count: int,
    typed_config_checks: dict[str, Any],
) -> dict[str, Any]:
    expected_curve = source.get("curve_sha256")
    if expected_curve is None:
        expected_curve = (source.get("metrics") or {}).get("comparison", {}).get("curve_sha256")
    actual_curve = (metrics.get("comparison") or {}).get("curve_sha256")
    expected_trade_count = source.get("trade_count")
    checks = {
        "typed_config_match": all(bool(value) for value in typed_config_checks.values()),
        "prepared_signature_match": bool(typed_config_checks.get("prepared_signature")),
        "curve_sha_match": actual_curve == expected_curve,
        "stats_match": stats == source.get("stats"),
        "trade_count_match": (
            expected_trade_count is not None and int(trade_count) == int(expected_trade_count)
        ),
    }
    if not all(checks.values()):
        raise RuntimeError(f"R664 sample replay mismatch: {checks}")
    return {
        "status": "pass",
        "checks": checks,
        "typed_config_checks": typed_config_checks,
        "curve_sha256": actual_curve,
        "trade_count": int(trade_count),
        "formal_evidence_saved": False,
        "result_published": False,
        "manifest_created": False,
    }


def _build_candidate_replay_config(
    binding: dict[str, Any],
    prepared: Any,
    *,
    score_field: str,
    start: date,
    end: date,
    cost: str,
    max_positions: int,
    industry_cap: int,
) -> Any:
    r533 = _r578()._load_module("research_r533_core_formal_portfolio")
    p5 = binding["p5"]
    config = r533.build_formal_config(
        p5,
        prepared,
        start=start,
        end=end,
        max_positions=max_positions,
        max_hold_days=60,
        cost_label=cost,
        score_field=score_field,
    )
    config.overrides = {
        **(config.overrides or {}),
        "stop_loss": -0.12,
        "trailing_stop": None,
    }
    config.params = {
        **(config.params or {}),
        "industry_by_symbol": binding["runtime_fixed"]["industries"],
        "max_industry_positions": industry_cap,
    }
    config.max_exposure_pct = 1.0
    config.position_sizing = "equal"
    config.position_policy = None
    config.position_policy_params = None
    return config


def sample_only(
    root: Path | None = None,
    *,
    sample_key: str = "p10_c3|validation|2x",
    observed_manifests: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    root = Path(root or _project_root())
    binding = _load_prepared(root)
    source = (binding["source_binding"].get("public_runs") or {}).get(sample_key)
    if not isinstance(source, dict):
        raise RuntimeError(f"R664 sample source is unavailable: {sample_key}")
    window = str(source["window"])
    cost = str(source["cost"])
    start, end = OUTER_WINDOWS[window]
    service = binding["service"]
    prepared = binding["prepared_by_window"][window]
    config = _r659a()._build_replay_config(
        binding,
        prepared,
        start=start,
        end=end,
        cost=cost,
        max_positions=BASE_MAX_POSITIONS,
        industry_cap=BASE_INDUSTRY_CAP,
    )
    typed_checks = _typed_config_checks(
        config,
        prepared=prepared,
        service=service,
        score_field=SCORE_FIELDS[BASE_VARIANT],
        start=start,
        end=end,
        cost=cost,
        max_positions=BASE_MAX_POSITIONS,
        industry_cap=BASE_INDUSTRY_CAP,
        label=f"base_sample:{sample_key}",
    )
    result = service.run(
        config,
        prepared=prepared,
        result_policy=BacktestResultPolicy(include_monte_carlo=False),
    )
    if result.error:
        raise RuntimeError(f"R664 sample replay error: {result.error}")
    trades = [
        trade if isinstance(trade, dict) else service._trade_to_dict(trade)
        for trade in result.trades
    ]
    stats = binding["p5"]._select_stats(result.stats)
    replay = {
        "variant": BASE_VARIANT,
        "window": window,
        "cost": cost,
        "start": str(start),
        "end": str(end),
        "curve": list(result.equity_curve),
        "trades": trades,
        "stats": stats,
    }
    hs300 = _r644()._r554()._load_hs300_returns(service)
    equal_weight = _r644()._r554()._load_equal_weight_returns(binding["candidate_panel"])
    metrics = _r644()._r630()._run_metrics(replay, hs300, equal_weight)
    if observed_manifests is not None:
        observed_manifests.append(
            {
                "kind": "base_sample_source",
                "phase": source["phase"],
                "variant": BASE_VARIANT,
                "window": window,
                "cost": cost,
                "run_id": source["run_id"],
                "manifest_path": source["manifest_path"],
                "manifest_sha256": source["manifest_sha256"],
            }
        )
    payload = _validate_base_sample_result(
        source=source,
        metrics=metrics,
        stats=stats,
        trade_count=len(trades),
        typed_config_checks=typed_checks,
    )
    return {
        **payload,
        "sample_key": sample_key,
        "start": str(start),
        "end": str(end),
        "source_run_id": source["run_id"],
        "source_manifest_path": source["manifest_path"],
        "source_manifest_sha256": source["manifest_sha256"],
        "evidence_source": "published_R659A_base_non_evidence_replay",
    }


def sample_candidate_only(
    root: Path | None = None,
    *,
    variant: str = "price_delay_raw_w0p05",
    window: str = "validation",
    cost: str = "2x",
) -> dict[str, Any]:
    if variant not in NEW_VARIANTS:
        raise ValueError(f"R664 candidate sample variant outside frozen set: {variant}")
    if window not in OUTER_WINDOWS:
        raise ValueError(f"R664 candidate sample window outside outer windows: {window}")
    root = Path(root or _project_root())
    binding = _load_prepared(root)
    spec = next(item for item in variant_specs() if item["variant"] == variant)
    start, end = OUTER_WINDOWS[window]
    prepared = binding["prepared_by_window"][window]
    config = _build_candidate_replay_config(
        binding,
        prepared,
        score_field=spec["score_field"],
        start=start,
        end=end,
        cost=cost,
        max_positions=BASE_MAX_POSITIONS,
        industry_cap=BASE_INDUSTRY_CAP,
    )
    typed_checks = _typed_config_checks(
        config,
        prepared=prepared,
        service=binding["service"],
        score_field=spec["score_field"],
        start=start,
        end=end,
        cost=cost,
        max_positions=BASE_MAX_POSITIONS,
        industry_cap=BASE_INDUSTRY_CAP,
        label=f"candidate_sample:{variant}:{window}:{cost}",
    )
    result = binding["service"].run(
        config,
        prepared=prepared,
        result_policy=BacktestResultPolicy(include_monte_carlo=False),
    )
    if result.error:
        raise RuntimeError(f"R664 candidate sample replay error: {result.error}")
    trades = [
        trade if isinstance(trade, dict) else binding["service"]._trade_to_dict(trade)
        for trade in result.trades
    ]
    return {
        "status": "pass",
        "variant": variant,
        "window": window,
        "cost": cost,
        "start": str(start),
        "end": str(end),
        "typed_config_checks": typed_checks,
        "prepared_signature_match": typed_checks["prepared_signature"],
        "trade_count": len(trades),
        "formal_evidence_saved": False,
        "manifest_created": False,
        "result_published": False,
    }


def _run_execution_sequence(
    binding: dict[str, Any],
    *,
    preflight_fn: Any,
    sample_fn: Any,
    candidate_sample_fn: Any,
    replay_fn: Any,
    formal_fn: Any,
) -> tuple[
    dict[str, Any],
    dict[str, Any],
    dict[str, Any],
    dict[str, Any],
    dict[str, Any],
]:
    preflight_result = preflight_fn()
    if not isinstance(preflight_result, dict) or preflight_result.get("status") != "pass":
        raise RuntimeError("R664 run requires a passing preflight")
    sample_result = sample_fn()
    if (
        not isinstance(sample_result, dict)
        or sample_result.get("status") != "pass"
        or sample_result.get("formal_evidence_saved") is not False
        or sample_result.get("manifest_created") is not False
        or sample_result.get("result_published") is not False
        or not all(
            bool(value) for value in (sample_result.get("typed_config_checks") or {}).values()
        )
    ):
        raise RuntimeError("R664 run requires a passing non-evidence base sample")
    candidate_sample = candidate_sample_fn()
    if (
        not isinstance(candidate_sample, dict)
        or candidate_sample.get("status") != "pass"
        or candidate_sample.get("formal_evidence_saved") is not False
        or candidate_sample.get("manifest_created") is not False
        or candidate_sample.get("result_published") is not False
        or candidate_sample.get("prepared_signature_match") is not True
        or not all(
            bool(value) for value in (candidate_sample.get("typed_config_checks") or {}).values()
        )
    ):
        raise RuntimeError("R664 run requires a passing non-evidence candidate sample")
    replayed = replay_fn(binding)
    if not isinstance(replayed, dict) or len(replayed) != 12:
        raise RuntimeError("R664 base replay must produce exactly 12 records")
    if not all(
        (run.get("replay_checks") or {}).get("prepared_signature_match") is True
        and (run.get("replay_checks") or {}).get("curve_sha_match") is True
        and (run.get("replay_checks") or {}).get("stats_match") is True
        and (run.get("replay_checks") or {}).get("trade_count_match") is True
        for run in replayed.values()
    ):
        raise RuntimeError("R664 base replay gate failed before formal grid")
    formal = formal_fn(binding)
    if not isinstance(formal, dict) or len(formal) != 84:
        raise RuntimeError("R664 new formal run must produce exactly 84 records")
    return preflight_result, sample_result, candidate_sample, replayed, formal


def _run_window(
    *,
    runtime: dict[str, Any],
    service: Any,
    prepared: Any,
    score_field: str,
    start: date,
    end: date,
    cost_label: str,
    label: str,
) -> dict[str, Any]:
    if score_field not in set(SCORE_FIELDS.values()):
        raise ValueError(f"R664 score field outside frozen set: {score_field}")
    r578 = _r578()
    old_positions = int(r578.MAX_POSITIONS)
    old_cap = int(r578.INDUSTRY_CAP)
    try:
        r578.MAX_POSITIONS = BASE_MAX_POSITIONS
        r578.INDUSTRY_CAP = BASE_INDUSTRY_CAP
        run = r578._run_window(
            runtime,
            service,
            prepared,
            score_field=score_field,
            sizing="equal",
            start=start,
            end=end,
            cost_label=cost_label,
            label=label,
        )
    finally:
        r578.MAX_POSITIONS = old_positions
        r578.INDUSTRY_CAP = old_cap
    formal = run.get("formal_evidence")
    if not isinstance(formal, dict):
        raise RuntimeError(f"R664:{label}: formal evidence missing")
    if (
        formal.get("persistence") != "saved"
        or formal.get("lookahead") != "passed"
        or formal.get("execution_timing") != "passed"
    ):
        raise RuntimeError(f"R664:{label}: formal evidence failed")
    if not _RUN_ID_RE.fullmatch(str(formal.get("run_id") or "")):
        raise RuntimeError(f"R664:{label}: formal run_id invalid")
    if not re.fullmatch(r"[0-9a-f]{64}", str(formal.get("manifest_sha256") or "")):
        raise RuntimeError(f"R664:{label}: formal manifest hash invalid")
    # r578._run_window raises before execution when the prepared signature differs
    # from the typed config; record the observed gate for publication.
    run["prepared_signature_match"] = True
    return run


def _float_matches(value: Any, expected: float) -> bool:
    try:
        actual = float(value)
    except (TypeError, ValueError):
        return False
    return math.isfinite(actual) and math.isclose(
        actual, float(expected), rel_tol=0.0, abs_tol=1e-12
    )


def _manifest_execution_gate(
    manifest: dict[str, Any], *, variant: str, window: str, cost: str, label: str
) -> dict[str, Any]:
    spec = next(item for item in variant_specs() if item["variant"] == variant)
    if cost not in _COST_PROFILES:
        raise RuntimeError(f"R664:{label}: unknown cost label {cost}")
    window_spec = ALL_WINDOWS[window]
    cost_profile = _COST_PROFILES[cost]
    config = manifest.get("config") or {}
    params = config.get("params") or {}
    overrides = config.get("overrides") or {}
    directions = params.get("directions") or {}
    checks = {
        "window_start": config.get("start") == str(window_spec["start"]),
        "window_end": config.get("end") == str(window_spec["end"]),
        "max_positions": config.get("max_positions") == BASE_MAX_POSITIONS,
        "industry_cap": params.get("max_industry_positions") == BASE_INDUSTRY_CAP,
        "top_rank": params.get("top_rank") == 20,
        "max_hold_days": overrides.get("max_hold_days") == 60,
        "stop_loss": overrides.get("stop_loss") == -0.12,
        "trailing_stop_none": overrides.get("trailing_stop") is None,
        "matching_open_t1": (
            config.get("matching") == "open_t+1"
            and config.get("entry_fill") == "open_t+1"
            and config.get("exit_fill") == "open_t+1"
        ),
        "max_exposure_1": config.get("max_exposure_pct") == 1.0,
        "equal_sizing": (
            config.get("position_sizing") == "equal"
            and config.get("position_policy") is None
            and config.get("position_policy_params") is None
        ),
        "score_direction_high": directions.get(spec["score_field"]) == "high",
        "score_weight_one": params.get("scoring") == {spec["score_field"]: 1.0},
        **{
            field: _float_matches(config.get(field), expected)
            for field, expected in cost_profile.items()
        },
    }
    if not all(checks.values()):
        raise RuntimeError(f"R664:{label}: execution manifest gate failed: {checks}")
    return checks


def _record_formal_run(
    binding: dict[str, Any],
    run: dict[str, Any],
    *,
    phase: str,
    spec: dict[str, Any],
    window: str,
    cost: str,
    hs300: dict[str, float],
    equal_weight: dict[str, float],
    observed_manifests: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    formal = run.get("formal_evidence") or {}
    manifest_path = str(formal.get("manifest_path") or "")
    manifest_file = _research_paths(binding["root"])["data"] / manifest_path
    if not manifest_path.startswith("backtest_runs/") or not manifest_file.is_file():
        raise RuntimeError(f"R664:{spec['variant']}:{window}:{cost}: manifest missing")
    manifest_sha = sha256(manifest_file)
    if manifest_sha != formal.get("manifest_sha256"):
        raise RuntimeError(f"R664:{spec['variant']}:{window}:{cost}: manifest hash invalid")
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    if manifest.get("run_id") != formal.get("run_id"):
        raise RuntimeError(f"R664:{spec['variant']}:{window}:{cost}: run id mismatch")
    if observed_manifests is not None:
        observed_manifests.append(
            {
                "kind": "new_formal",
                "phase": phase,
                "variant": str(spec["variant"]),
                "window": window,
                "cost": cost,
                "run_id": formal["run_id"],
                "manifest_path": manifest_path,
                "manifest_sha256": manifest_sha,
            }
        )
    if (
        (manifest.get("persistence") or {}).get("status") != "saved"
        or (manifest.get("lookahead") or {}).get("status") != "passed"
        or (manifest.get("execution_timing") or {}).get("status") != "passed"
    ):
        raise RuntimeError(
            f"R664:{spec['variant']}:{window}:{cost}: manifest formal status invalid"
        )
    execution_checks = _manifest_execution_gate(
        manifest,
        variant=str(spec["variant"]),
        window=window,
        cost=cost,
        label=f"{spec['variant']}:{window}:{cost}",
    )
    run["phase"] = phase
    run["variant"] = spec["variant"]
    run["window"] = window
    run["cost"] = cost
    run["max_positions"] = BASE_MAX_POSITIONS
    run["industry_cap"] = BASE_INDUSTRY_CAP
    run["run_id"] = formal["run_id"]
    run["manifest_path"] = manifest_path
    run["manifest_sha256"] = manifest_sha
    run["execution_checks"] = execution_checks
    run["metrics"] = _r644()._r630()._run_metrics(run, hs300, equal_weight)
    return run


def replay_reused_curves(
    binding: dict[str, Any],
    *,
    observed_manifests: list[dict[str, Any]] | None = None,
) -> dict[str, dict[str, Any]]:
    source_runs = binding["source_binding"]["public_runs"]
    service = binding["service"]
    p5 = binding["p5"]
    r630 = _r644()._r630()
    hs300 = _r644()._r554()._load_hs300_returns(service)
    equal_weight = _r644()._r554()._load_equal_weight_returns(binding["candidate_panel"])
    replayed: dict[str, dict[str, Any]] = {}
    for key, source in source_runs.items():
        window = str(source["window"])
        cost = str(source["cost"])
        if window in {fold["id"] for fold in FOLDS}:
            fold = next(item for item in FOLDS if item["id"] == window)
            start, end = fold["start"], fold["end"]
        else:
            start, end = OUTER_WINDOWS[window]
        label = f"r664_nonevidence_replay_base_{window}_{cost}"
        print(f"R664: replaying {label}", flush=True)
        if observed_manifests is not None:
            observed_manifests.append(
                {
                    "kind": "base_replay_source",
                    "phase": source["phase"],
                    "variant": BASE_VARIANT,
                    "window": window,
                    "cost": cost,
                    "run_id": source["run_id"],
                    "manifest_path": source["manifest_path"],
                    "manifest_sha256": source["manifest_sha256"],
                }
            )
        prepared = binding["prepared_by_window"][window]
        config = _r659a()._build_replay_config(
            binding,
            prepared,
            start=start,
            end=end,
            cost=cost,
            max_positions=BASE_MAX_POSITIONS,
            industry_cap=BASE_INDUSTRY_CAP,
        )
        typed_checks = _typed_config_checks(
            config,
            prepared=prepared,
            service=service,
            score_field=SCORE_FIELDS[BASE_VARIANT],
            start=start,
            end=end,
            cost=cost,
            max_positions=BASE_MAX_POSITIONS,
            industry_cap=BASE_INDUSTRY_CAP,
            label=label,
        )
        result = service.run(
            config,
            prepared=prepared,
            result_policy=BacktestResultPolicy(include_monte_carlo=False),
        )
        if result.error:
            raise RuntimeError(f"R664 replay error: {label}: {result.error}")
        trades = [
            trade if isinstance(trade, dict) else service._trade_to_dict(trade)
            for trade in result.trades
        ]
        stats = p5._select_stats(result.stats)
        run = {
            "label": label,
            "phase": source["phase"],
            "variant": BASE_VARIANT,
            "window": window,
            "cost": cost,
            "start": str(start),
            "end": str(end),
            "curve": list(result.equity_curve),
            "stats": stats,
            "trades": trades,
            "trade_count": len(trades),
            "run_id": source["run_id"],
            "manifest_path": source["manifest_path"],
            "manifest_sha256": source["manifest_sha256"],
            "formal_evidence": source["formal_evidence"],
            "typed_config_checks": typed_checks,
            "source": "published_R659A_base_deterministic_replay",
        }
        metrics = r630._run_metrics(run, hs300, equal_weight)
        expected_curve = source["metrics"]["comparison"]["curve_sha256"]
        curve_sha = metrics["comparison"]["curve_sha256"]
        checks = {
            "prepared_signature_match": bool(typed_checks["prepared_signature"]),
            "curve_sha_match": curve_sha == expected_curve,
            "stats_match": stats == source["stats"],
            "trade_count_match": len(trades) == int(source["trade_count"]),
        }
        if not all(checks.values()):
            raise RuntimeError(f"R664 replay mismatch: {key}: {checks}")
        run["metrics"] = metrics
        run["replay_checks"] = {
            **checks,
            "expected_curve_sha256": expected_curve,
            "actual_curve_sha256": curve_sha,
        }
        replayed[f"{BASE_VARIANT}|{window}|{cost}"] = run
    if len(replayed) != 12:
        raise RuntimeError(f"R664 base replay count changed: {len(replayed)}")
    return replayed


def run_new_formal_runs(
    binding: dict[str, Any],
    *,
    observed_manifests: list[dict[str, Any]] | None = None,
) -> dict[str, dict[str, Any]]:
    service = binding["service"]
    runtime_fixed = binding["runtime_fixed"]
    hs300 = _r644()._r554()._load_hs300_returns(service)
    equal_weight = _r644()._r554()._load_equal_weight_returns(binding["candidate_panel"])
    specs = {row["variant"]: row for row in variant_specs()}
    runs: dict[str, dict[str, Any]] = {}
    for variant in NEW_VARIANTS:
        spec = specs[variant]
        for fold in FOLDS:
            label = f"r664_{variant}_{fold['id']}_2x"
            print(f"R664: running {label}", flush=True)
            run = _run_window(
                runtime=runtime_fixed,
                service=service,
                prepared=binding["prepared_by_window"][fold["id"]],
                score_field=spec["score_field"],
                start=fold["start"],
                end=fold["end"],
                cost_label="2x",
                label=label,
            )
            runs[f"{variant}|{fold['id']}|2x"] = _record_formal_run(
                binding,
                run,
                phase="train_fold",
                spec=spec,
                window=fold["id"],
                cost="2x",
                hs300=hs300,
                equal_weight=equal_weight,
                observed_manifests=observed_manifests,
            )
        for window, costs in _OUTER_COSTS.items():
            start, end = OUTER_WINDOWS[window]
            for cost in costs:
                label = f"r664_{variant}_{window}_{cost}"
                print(f"R664: running {label}", flush=True)
                run = _run_window(
                    runtime=runtime_fixed,
                    service=service,
                    prepared=binding["prepared_by_window"][window],
                    score_field=spec["score_field"],
                    start=start,
                    end=end,
                    cost_label=cost,
                    label=label,
                )
                runs[f"{variant}|{window}|{cost}"] = _record_formal_run(
                    binding,
                    run,
                    phase="outer",
                    spec=spec,
                    window=window,
                    cost=cost,
                    hs300=hs300,
                    equal_weight=equal_weight,
                    observed_manifests=observed_manifests,
                )
    if len(runs) != 84:
        raise RuntimeError(f"R664 new formal run count changed: {len(runs)}")
    return runs


def _curve_returns(run: dict[str, Any]) -> dict[str, float]:
    return _r644()._r554()._curve_returns(run["curve"])


def _required_finite_value(value: Any, *, label: str) -> float:
    number = _finite_or_none(value)
    if number is None:
        raise RuntimeError(f"R664 {label} is missing or non-finite")
    return number


def _aggregate_fold_point(variant: str, all_runs: dict[str, dict[str, Any]]) -> dict[str, Any]:
    spec = next(item for item in variant_specs() if item["variant"] == variant)
    fold_rows = {
        fold["id"]: {
            "label": fold["id"].upper(),
            "start": str(fold["start"]),
            "end": str(fold["end"]),
            "run_id": all_runs[f"{variant}|{fold['id']}|2x"]["run_id"],
            "manifest_path": all_runs[f"{variant}|{fold['id']}|2x"]["manifest_path"],
            "manifest_sha256": all_runs[f"{variant}|{fold['id']}|2x"]["manifest_sha256"],
            "stats": all_runs[f"{variant}|{fold['id']}|2x"]["stats"],
            "metrics": all_runs[f"{variant}|{fold['id']}|2x"]["metrics"],
            "trade_count": all_runs[f"{variant}|{fold['id']}|2x"]["trade_count"],
        }
        for fold in FOLDS
    }
    fold_excess_annual: dict[str, float | None] = {}
    fold_excess_sharpe: dict[str, float | None] = {}
    unknown_reasons: dict[str, str] = {}
    for fold in FOLDS:
        fold_id = fold["id"]
        metrics = fold_rows[fold_id]["metrics"]
        excess_annual = _finite_or_none(metrics.get("excess_hs300_annual"))
        excess_sharpe = _finite_or_none(metrics.get("excess_sharpe"))
        fold_excess_annual[fold_id] = excess_annual
        fold_excess_sharpe[fold_id] = excess_sharpe
        if excess_annual is None:
            unknown_reasons[f"{fold_id}.metrics.excess_hs300_annual"] = "missing_or_nonfinite"
        if excess_sharpe is None:
            unknown_reasons[f"{fold_id}.metrics.excess_sharpe"] = "missing_or_nonfinite"
    total_strategy = (
        math.prod(
            1.0
            + _required_finite_value(
                fold_rows[fold["id"]]["stats"].get("total_return"),
                label=f"fold {fold['id']} stats.total_return",
            )
            for fold in FOLDS
        )
        - 1.0
    )
    total_hs300 = (
        math.prod(
            1.0
            + _required_finite_value(
                (fold_rows[fold["id"]]["metrics"].get("comparison") or {}).get("hs300_return"),
                label=f"fold {fold['id']} metrics.comparison.hs300_return",
            )
            for fold in FOLDS
        )
        - 1.0
    )
    annual_values = list(fold_excess_annual.values())
    sharpe_values = list(fold_excess_sharpe.values())
    return {
        "parameter": variant,
        "variant": variant,
        "slot": spec["source"],
        "label": variant,
        "order": VARIANT_ORDER.index(variant),
        "params": {
            "variant": variant,
            "max_positions": BASE_MAX_POSITIONS,
            "industry_cap": BASE_INDUSTRY_CAP,
            "candidate_key": spec.get("candidate_key"),
            "mode": spec.get("mode"),
            "candidate_weight": spec.get("candidate_weight"),
        },
        "fold_excess_hs300_annual": fold_excess_annual,
        "fold_excess_sharpe": fold_excess_sharpe,
        "min_excess_sharpe": (
            min(value for value in sharpe_values if value is not None)
            if all(value is not None for value in sharpe_values)
            else None
        ),
        "mean_excess_sharpe": (
            sum(value for value in sharpe_values if value is not None) / len(FOLDS)
            if all(value is not None for value in sharpe_values)
            else None
        ),
        "mean_excess_hs300_annual": (
            sum(value for value in annual_values if value is not None) / len(FOLDS)
            if all(value is not None for value in annual_values)
            else None
        ),
        "total_strategy_return": total_strategy,
        "total_hs300_return": total_hs300,
        "total_excess_hs300": total_strategy - total_hs300,
        "worst_fold_max_drawdown": min(
            _required_finite_value(
                fold_rows[fold["id"]]["stats"].get("max_drawdown"),
                label=f"fold {fold['id']} stats.max_drawdown",
            )
            for fold in FOLDS
        ),
        "trade_count": sum(int(fold_rows[fold["id"]]["trade_count"]) for fold in FOLDS),
        "unknown_reasons": unknown_reasons,
        "fold_rows": fold_rows,
    }


def _aligned_daily_return_difference(candidate: dict[str, Any], base: dict[str, Any]) -> np.ndarray:
    candidate_returns = _curve_returns(candidate)
    base_returns = _curve_returns(base)
    days = sorted(set(candidate_returns).intersection(base_returns))
    if not days:
        raise RuntimeError("R664 incremental selection has no aligned return days")
    return np.asarray(
        [float(candidate_returns[day]) - float(base_returns[day]) for day in days],
        dtype=np.float64,
    )


def _incremental_sharpe(values: np.ndarray) -> float | None:
    if values.size < 2:
        return None
    std = float(np.std(values, ddof=1))
    if not math.isfinite(std) or std <= 0.0:
        return None
    return float(np.mean(values) / std * math.sqrt(252.0))


def _aggregate_incremental_fold_point(
    variant: str, all_runs: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    spec = next(item for item in variant_specs() if item["variant"] == variant)
    fold_rows: dict[str, dict[str, Any]] = {}
    fold_delta_excess: dict[str, float] = {}
    fold_delta_total_return: dict[str, float] = {}
    fold_incremental_sharpe: dict[str, float | None] = {}
    for fold in FOLDS:
        key = f"{variant}|{fold['id']}|2x"
        base_key = f"{BASE_VARIANT}|{fold['id']}|2x"
        run = all_runs[key]
        base_run = all_runs[base_key]
        delta_excess = float(run["metrics"]["excess_hs300_annual"]) - float(
            base_run["metrics"]["excess_hs300_annual"]
        )
        delta_total = float(run["stats"]["total_return"]) - float(base_run["stats"]["total_return"])
        incremental_sharpe = _incremental_sharpe(_aligned_daily_return_difference(run, base_run))
        fold_delta_excess[fold["id"]] = round(delta_excess, 10)
        fold_delta_total_return[fold["id"]] = round(delta_total, 10)
        fold_incremental_sharpe[fold["id"]] = (
            round(incremental_sharpe, 10) if incremental_sharpe is not None else None
        )
        fold_rows[fold["id"]] = {
            "label": fold["id"].upper(),
            "start": str(fold["start"]),
            "end": str(fold["end"]),
            "run_id": run["run_id"],
            "manifest_path": run["manifest_path"],
            "manifest_sha256": run["manifest_sha256"],
            "base_run_id": base_run["run_id"],
            "base_manifest_sha256": base_run["manifest_sha256"],
            "candidate_stats": run["stats"],
            "base_stats": base_run["stats"],
            "candidate_metrics": run["metrics"],
            "base_metrics": base_run["metrics"],
            "delta_excess_hs300_annual": round(delta_excess, 10),
            "delta_total_return": round(delta_total, 10),
            "incremental_sharpe": (
                round(incremental_sharpe, 10) if incremental_sharpe is not None else None
            ),
            "candidate_trade_count": int(run["trade_count"]),
            "base_trade_count": int(base_run["trade_count"]),
        }

    incremental_sharpes = list(fold_incremental_sharpe.values())
    min_incremental_sharpe = (
        min(float(value) for value in incremental_sharpes)
        if all(value is not None for value in incremental_sharpes)
        else None
    )
    total_incremental_return = sum(fold_delta_total_return.values())
    compounded_candidate = (
        math.prod(
            1.0 + float(fold_rows[fold["id"]]["candidate_stats"]["total_return"]) for fold in FOLDS
        )
        - 1.0
    )
    compounded_base = (
        math.prod(
            1.0 + float(fold_rows[fold["id"]]["base_stats"]["total_return"]) for fold in FOLDS
        )
        - 1.0
    )
    return {
        "parameter": variant,
        "variant": variant,
        "slot": spec["source"],
        "label": variant,
        "order": VARIANT_ORDER.index(variant),
        "params": {
            "variant": variant,
            "max_positions": BASE_MAX_POSITIONS,
            "industry_cap": BASE_INDUSTRY_CAP,
            "candidate_key": spec.get("candidate_key"),
            "mode": spec.get("mode"),
            "candidate_weight": spec.get("candidate_weight"),
        },
        "base_variant": BASE_VARIANT,
        "fold_incremental_excess_annual": fold_delta_excess,
        "fold_incremental_total_return": fold_delta_total_return,
        "fold_incremental_sharpe": fold_incremental_sharpe,
        "min_incremental_sharpe": min_incremental_sharpe,
        "mean_incremental_sharpe": (
            round(
                sum(float(value) for value in incremental_sharpes if value is not None)
                / len(incremental_sharpes),
                10,
            )
            if all(value is not None for value in incremental_sharpes)
            else None
        ),
        "total_incremental_return": round(total_incremental_return, 10),
        "compounded_incremental_return": round(compounded_candidate - compounded_base, 10),
        "worst_fold_max_drawdown": min(
            float(fold_rows[fold["id"]]["candidate_stats"]["max_drawdown"]) for fold in FOLDS
        ),
        "trade_count": sum(int(fold_rows[fold["id"]]["candidate_trade_count"]) for fold in FOLDS),
        "base_trade_count": sum(int(fold_rows[fold["id"]]["base_trade_count"]) for fold in FOLDS),
        "fold_rows": fold_rows,
    }


def _selection_rank_value(value: Any) -> float:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else -1e9


def _select_incremental_three_fold(points: list[dict[str, Any]]) -> dict[str, Any]:
    if any(point.get("parameter") == BASE_VARIANT for point in points):
        raise RuntimeError("R664 base variant must not enter winner selection")
    if not points:
        raise RuntimeError("R664 selection requires at least one frontier point")
    params = [str(point["parameter"]) for point in points]
    if len(params) != len(set(params)):
        raise RuntimeError("R664 duplicate selection parameter")
    numeric_fields = (
        "min_incremental_sharpe",
        "mean_incremental_sharpe",
        "total_incremental_return",
        "compounded_incremental_return",
        "worst_fold_max_drawdown",
    )
    for point in points:
        folds = point.get("fold_incremental_excess_annual") or {}
        if set(folds) != {fold["id"] for fold in FOLDS}:
            raise RuntimeError("R664 selection point must contain f1/f2/f3")
        for fold in FOLDS:
            value = folds[fold["id"]]
            if value is None or not math.isfinite(float(value)):
                raise RuntimeError(
                    f"R664 selection point has non-finite fold_incremental_excess_annual.{fold['id']}"
                )
        for field in (
            "fold_incremental_total_return",
            "fold_incremental_sharpe",
            *numeric_fields,
        ):
            values = point.get(field)
            if isinstance(values, dict):
                if set(values) != {fold["id"] for fold in FOLDS}:
                    raise RuntimeError(f"R664 selection point missing {field} folds")
                iterable = values.values()
            else:
                iterable = (values,)
            for value in iterable:
                if value is not None and not math.isfinite(float(value)):
                    raise RuntimeError(f"R664 selection point has non-finite {field}")
    transformed = [
        {
            **point,
            "delta_f1": point["fold_incremental_excess_annual"]["f1"],
            "delta_f2": point["fold_incremental_excess_annual"]["f2"],
            "delta_f3": point["fold_incremental_excess_annual"]["f3"],
        }
        for point in points
    ]
    frontier = set(_r652a()._pareto_frontier(transformed, ("delta_f1", "delta_f2", "delta_f3")))
    frontier_points = [point for point in points if point["parameter"] in frontier]
    if not frontier_points:
        raise RuntimeError("R664 no three-fold incremental excess Pareto candidate")

    eligible_points: list[dict[str, Any]] = []
    for point in points:
        folds = point["fold_incremental_excess_annual"]
        mean_incremental_excess = sum(float(folds[fold["id"]]) for fold in FOLDS) / len(FOLDS)
        min_incremental_sharpe = point.get("min_incremental_sharpe")
        compounded = point.get("compounded_incremental_return")
        min_sharpe_available = min_incremental_sharpe is not None and math.isfinite(
            float(min_incremental_sharpe)
        )
        checks = {
            "positive_mean_incremental_excess": mean_incremental_excess > 0.0,
            "positive_compounded_incremental_return": (
                compounded is not None and float(compounded) > 0.0
            ),
            "min_incremental_sharpe_available": min_sharpe_available,
            "positive_min_incremental_sharpe": min_sharpe_available
            and float(min_incremental_sharpe) > 0.0,
        }
        point["mean_incremental_excess_annual"] = round(mean_incremental_excess, 10)
        point["eligibility_checks"] = checks
        reasons = [reason for reason, passed in checks.items() if not passed]
        point["exclusion_reasons"] = reasons
        point["three_fold_incremental_excess_pareto_member"] = point["parameter"] in frontier
        point["selection_eligible"] = point["parameter"] in frontier and not reasons
        point["selected"] = False
        point["selection_rank"] = None
        if point["selection_eligible"]:
            eligible_points.append(point)

    if not eligible_points:
        return {
            "selection_policy": (
                "train_internal_three_fold_incremental_excess_pareto_then_"
                "per_point_positive_return_and_min_sharpe_then_max_min_sharpe"
            ),
            "base_variant": BASE_VARIANT,
            "base_role": "reference_control_not_selection_candidate",
            "return_pareto_frontier": sorted(frontier),
            "eligible_points": [],
            "selected_parameter": None,
            "selected_variant": None,
            "selected_point": None,
            "no_winner_reason": (
                "all_frontier_points_nonpositive_incremental_return_or_min_sharpe"
            ),
            "validation_confirmation": {
                "selected_variant": None,
                "validation_confirmed": False,
                "not_run_as_confirmation": True,
                "status": "not_run",
                "reselect_performed": False,
            },
            "ranking_within_frontier": [],
            "points": points,
        }

    selected = max(
        eligible_points,
        key=lambda point: (
            _selection_rank_value(point["min_incremental_sharpe"]),
            _selection_rank_value(point["total_incremental_return"]),
            -int(point["order"]),
        ),
    )
    selected["selected"] = True
    ranked = sorted(
        eligible_points,
        key=lambda point: (
            -_selection_rank_value(point["min_incremental_sharpe"]),
            -_selection_rank_value(point["total_incremental_return"]),
            int(point["order"]),
        ),
    )
    for rank, point in enumerate(ranked, start=1):
        point["selection_rank"] = rank
    return {
        "selection_policy": (
            "train_internal_three_fold_incremental_excess_pareto_then_"
            "per_point_positive_return_and_min_sharpe_then_max_min_sharpe"
        ),
        "base_variant": BASE_VARIANT,
        "base_role": "reference_control_not_selection_candidate",
        "return_pareto_frontier": sorted(frontier),
        "eligible_points": [point["parameter"] for point in eligible_points],
        "selected_parameter": selected["parameter"],
        "selected_variant": selected["parameter"],
        "selected_point": selected,
        "no_winner_reason": None,
        "ranking_within_frontier": [
            {
                "rank": rank,
                "variant": point["parameter"],
                "slot": point["slot"],
                "min_incremental_sharpe": point["min_incremental_sharpe"],
                "mean_incremental_excess_annual": point["mean_incremental_excess_annual"],
                "total_incremental_return": point["total_incremental_return"],
                "compounded_incremental_return": point["compounded_incremental_return"],
                "worst_fold_max_drawdown": point["worst_fold_max_drawdown"],
            }
            for rank, point in enumerate(ranked, start=1)
        ],
        "points": points,
    }


def train_only_selection(
    all_runs: dict[str, dict[str, Any]],
) -> tuple[dict[str, Any], dict[str, Any]]:
    base_point = _aggregate_fold_point(BASE_VARIANT, all_runs)
    points = [_aggregate_incremental_fold_point(variant, all_runs) for variant in NEW_VARIANTS]
    selection = _select_incremental_three_fold(points)
    p_values: list[float] = []
    fold_daily: dict[str, dict[str, list[float]]] = {}
    for variant in NEW_VARIANTS:
        fold_daily[variant] = {
            fold["id"]: _aligned_daily_return_difference(
                all_runs[f"{variant}|{fold['id']}|2x"],
                all_runs[f"{BASE_VARIANT}|{fold['id']}|2x"],
            ).tolist()
            for fold in FOLDS
        }
        nw = _r649c()._boundary_aware_newey_west(
            [fold_daily[variant][fold["id"]] for fold in FOLDS], lag=20
        )
        p_values.append(float(nw["p_value"]))
    q_values = stats_v2.bh_fdr_qvalues(p_values)
    for point, p_value, q_value in zip(points, p_values, q_values, strict=True):
        point["p_value"] = round(p_value, 12)
        point["q_value"] = round(float(q_value), 12) if q_value is not None else None
        point["bh_significant_q_le_0p20"] = q_value is not None and float(q_value) <= 0.20
    bh = {
        "family_size": len(NEW_VARIANTS),
        "method": "boundary_aware_newwey_west_lag20_then_bh",
        "series": "aligned daily candidate-minus-base returns",
        "base_variant": BASE_VARIANT,
        "p_values": {point["parameter"]: point["p_value"] for point in points},
        "q_values": {point["parameter"]: point["q_value"] for point in points},
        "role": "diagnostic_only_no_veto",
    }
    return selection, {
        "points": points,
        "base_reference": base_point,
        "bh_fdr": bh,
    }


def validation_confirmation(
    selection: dict[str, Any], all_runs: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    selected = selection.get("selected_variant")
    if selected is None:
        return {
            "selected_variant": None,
            "validation_confirmed": False,
            "not_run_as_confirmation": True,
            "status": "not_run",
            "reselect_performed": False,
        }
    selected_name = str(selected)
    selected_excess = float(
        all_runs[f"{selected_name}|validation|2x"]["metrics"]["excess_hs300_annual"]
    )
    base_excess = float(all_runs[f"{BASE_VARIANT}|validation|2x"]["metrics"]["excess_hs300_annual"])
    for label, value in (
        ("selected_validation_excess", selected_excess),
        ("base_validation_excess", base_excess),
    ):
        if not math.isfinite(value):
            raise RuntimeError(f"R664 validation confirmation has non-finite {label}")
    reasons: list[str] = []
    if selected_excess < -0.02:
        reasons.append("validation_excess_below_-2pp")
    if selected_excess - base_excess < -0.01:
        reasons.append("validation_shortfall_vs_base_below_-1pp")
    return {
        "selected_variant": selected_name,
        "selected_validation_excess": round(selected_excess, 10),
        "base_variant": BASE_VARIANT,
        "base_validation_excess": round(base_excess, 10),
        "selected_minus_base": round(selected_excess - base_excess, 10),
        "validation_confirmed": not reasons,
        "failure_reasons": reasons,
        "reselect_performed": False,
        "not_run_as_confirmation": False,
        "status": "run",
        "role": "confirm_only_no_reselection",
    }


def selection_gate(selection: dict[str, Any], validation: dict[str, Any]) -> dict[str, Any]:
    selected = selection.get("selected_variant")
    no_winner = selected is None
    status = validation.get("status")
    if no_winner and status != "not_run":
        raise RuntimeError("R664 no-winner selection must not run validation confirmation")
    if not no_winner and status != "run":
        raise RuntimeError("R664 winner selection requires validation confirmation")
    return {
        "selected_variant": selected,
        "selection_completed": True,
        "no_winner": no_winner,
        "no_winner_reason": selection.get("no_winner_reason"),
        "validation_confirmation_status": status,
        "validation_confirmed": bool(validation.get("validation_confirmed")),
        "not_run_as_confirmation": bool(validation.get("not_run_as_confirmation")),
        "reselect_performed": bool(validation.get("reselect_performed")),
        "selection_uses_validation": False,
        "recent_used_for_selection": False,
        "all_variants_preserved": True,
    }


def risk_profile(
    run: dict[str, Any],
    *,
    hs300: dict[str, float],
    industries: dict[str, str],
    start: date,
    end: date,
) -> dict[str, Any]:
    performance = _r651()._performance_profile(
        run["curve"], run.get("trades") or [], hs300, start=start, end=end
    )
    replay = {
        "variant": run["variant"],
        "window": run["window"],
        "cost": run["cost"],
        "curve": run["curve"],
        "trades": run.get("trades") or [],
        "stats": run.get("stats") or {},
    }
    profile = _r658().build_profile(replay, benchmark_returns=hs300, industry_by_symbol=industries)
    episodes = _r658().drawdown_episodes(run["curve"])
    top_episodes = _r658().top_drawdown_episodes(episodes, limit=5)
    worst_episode = min(episodes, key=lambda row: row["max_drawdown"]) if episodes else None
    monthly = profile["periods"]["monthly"]
    worst_month = min(monthly, key=lambda row: row["strategy_return"]) if monthly else None
    return {
        **performance,
        "curve_sha256": profile["curve_sha256"],
        "concentration": {
            "symbol": profile["contributions"]["symbol"]["concentration"],
            "industry": profile["contributions"]["industry"]["concentration"],
        },
        "concentration_diagnostics": {
            "symbol": profile["contributions"]["symbol"],
            "industry": profile["contributions"]["industry"],
        },
        "drawdown_episode_count": len(episodes),
        "top_drawdown_episodes": top_episodes,
        "worst_drawdown_episode": worst_episode,
        "unrecovered_episode_count": sum(1 for row in episodes if not bool(row.get("recovered"))),
        "monthly": monthly,
        "monthly_count": len(monthly),
        "monthly_positive_count": sum(1 for row in monthly if float(row["strategy_return"]) > 0.0),
        "worst_month": worst_month,
        "diagnostic_only": True,
        "veto": False,
    }


def performance_analysis(
    all_runs: dict[str, dict[str, Any]],
    hs300: dict[str, float],
    industries: dict[str, str],
) -> dict[str, Any]:
    profiles: dict[str, dict[str, dict[str, dict[str, Any]]]] = {}
    fold_profiles: dict[str, dict[str, dict[str, Any]]] = {}
    for variant in VARIANT_ORDER:
        profiles[variant] = {}
        fold_profiles[variant] = {}
        for window, (start, end) in OUTER_WINDOWS.items():
            profiles[variant][window] = {}
            for cost in _OUTER_COSTS[window]:
                profiles[variant][window][cost] = risk_profile(
                    all_runs[f"{variant}|{window}|{cost}"],
                    hs300=hs300,
                    industries=industries,
                    start=start,
                    end=end,
                )
        for fold in FOLDS:
            fold_profiles[variant][fold["id"]] = {
                "2x": risk_profile(
                    all_runs[f"{variant}|{fold['id']}|2x"],
                    hs300=hs300,
                    industries=industries,
                    start=fold["start"],
                    end=fold["end"],
                )
            }
    relative_to_base = {
        variant: {
            window: {
                cost: _r651()._relative_to_baseline(
                    profiles[variant][window][cost],
                    profiles[BASE_VARIANT][window][cost],
                )
                for cost in _OUTER_COSTS[window]
            }
            for window in OUTER_WINDOWS
        }
        for variant in NEW_VARIANTS
    }
    ranking = []
    for order, variant in enumerate(VARIANT_ORDER):
        profile = profiles[variant]["full"]["2x"]
        ranking.append(
            {
                "variant": variant,
                "rank": None,
                "annualized_return": profile["annualized_return"],
                "annualized_excess": profile["annualized_excess"],
                "sharpe": profile["sharpe"],
                "excess_sharpe": profile["excess_sharpe"],
                "sortino": profile["sortino"],
                "calmar": profile["calmar"],
                "max_drawdown": profile["max_drawdown"],
                "symbol_top1": profile["concentration"]["symbol"]["top1_share"],
                "symbol_top5": profile["concentration"]["symbol"]["top5_share"],
                "symbol_hhi": profile["concentration"]["symbol"]["hhi"],
                "industry_top1": profile["concentration"]["industry"]["top1_share"],
                "industry_hhi": profile["concentration"]["industry"]["hhi"],
                "grid_order": order,
            }
        )
    ranking.sort(
        key=lambda row: (
            -float(row["annualized_excess"] or -1e9),
            -float(row["excess_sharpe"] or -1e9),
            -float(row["calmar"] or -1e9),
            int(row["grid_order"]),
        )
    )
    for rank, row in enumerate(ranking, start=1):
        row["rank"] = rank
    cost_stress = {}
    for variant in VARIANT_ORDER:
        full = profiles[variant]["full"]
        cost_stress[variant] = {
            cost: {
                "annualized_return": full[cost]["annualized_return"],
                "annualized_excess": full[cost]["annualized_excess"],
                "excess_sharpe": full[cost]["excess_sharpe"],
                "sharpe": full[cost]["sharpe"],
                "max_drawdown": full[cost]["max_drawdown"],
                "total_return": full[cost]["total_return"],
                "cumulative_excess": full[cost]["cumulative_excess"],
                "delta_annualized_return_vs_2x": round(
                    float(full[cost]["annualized_return"]) - float(full["2x"]["annualized_return"]),
                    10,
                ),
                "delta_annualized_excess_vs_2x": round(
                    float(full[cost]["annualized_excess"]) - float(full["2x"]["annualized_excess"]),
                    10,
                ),
                "delta_max_drawdown_vs_2x": round(
                    float(full[cost]["max_drawdown"]) - float(full["2x"]["max_drawdown"]),
                    10,
                ),
            }
            for cost in _OUTER_COSTS["full"]
        }
    return {
        "profiles": profiles,
        "fold_profiles": fold_profiles,
        "relative_to_base": relative_to_base,
        "full_2x_ranking": ranking,
        "cost_stress": cost_stress,
        "diagnostic_only": True,
        "veto": False,
    }


def _finite_or_none(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _cost_view(run: dict[str, Any], *, cost: str) -> dict[str, Any]:
    stats = run.get("stats") or {}
    metrics = run.get("metrics") or {}
    unknown: dict[str, str] = {}
    values: dict[str, float | None] = {}
    for group, source, fields in (
        ("stats", stats, ("annual_return", "max_drawdown")),
        ("metrics", metrics, ("excess_hs300_annual", "excess_sharpe")),
    ):
        for field in fields:
            value = _finite_or_none(source.get(field))
            values[f"{group}.{field}"] = value
            if value is None:
                unknown[f"{group}.{field}"] = "missing_or_nonfinite"
    trade_count_value = run.get("trade_count")
    trade_count = (
        int(trade_count_value)
        if isinstance(trade_count_value, (int, float))
        and not isinstance(trade_count_value, bool)
        and math.isfinite(float(trade_count_value))
        else None
    )
    if trade_count is None:
        unknown["trade_count"] = "missing_or_nonfinite"
    return {
        "cost": cost,
        "stats": {
            "annual_return": values["stats.annual_return"],
            "max_drawdown": values["stats.max_drawdown"],
        },
        "metrics": {
            "excess_hs300_annual": values["metrics.excess_hs300_annual"],
            "excess_sharpe": values["metrics.excess_sharpe"],
        },
        "trade_count": trade_count,
        "unknown_reasons": unknown,
    }


def _annotate_no_selected_candidate(paths: Sequence[Path]) -> None:
    from PIL import Image, ImageDraw

    label = "no selected candidate: bootstrap not_run_as_confirmation"
    for path in paths:
        with Image.open(path) as image:
            rgb = image.convert("RGB")
        draw = ImageDraw.Draw(rgb)
        _width, height = rgb.size
        draw.rectangle((14, height - 34, 690, height - 8), fill=(255, 255, 255))
        draw.text((18, height - 30), label, fill=(180, 30, 30))
        rgb.save(path, format="PNG")


def _aggregate_fold_metric(
    fold_runs: Sequence[dict[str, Any]],
    path: Sequence[str],
    reducer: Callable[[list[float]], float],
) -> tuple[float | None, dict[str, str]]:
    values: list[float] = []
    unknown: dict[str, str] = {}
    for fold, run in zip(FOLDS, fold_runs, strict=True):
        current: Any = run
        for key in path:
            if not isinstance(current, Mapping):
                current = None
                break
            current = current.get(key)
        value = _finite_or_none(current)
        metric_path = f"{fold['id']}.{'.'.join(path)}"
        if value is None:
            unknown[metric_path] = "missing_or_nonfinite"
        else:
            values.append(value)
    if unknown:
        return None, unknown
    return float(reducer(values)), {}


def _required_parameter_metric(point: Mapping[str, Any], path: Sequence[str]) -> float:
    current: Any = point
    for key in path:
        if not isinstance(current, Mapping):
            current = None
            break
        current = current.get(key)
    metric = ".".join(path)
    point_name = point.get("parameter")
    if current is None or isinstance(current, bool) or not isinstance(current, numbers.Real):
        raise RuntimeError(
            f"R664 parameter artifact point {point_name!r} requires numeric {metric}"
        )
    number = float(current)
    if not math.isfinite(number):
        raise RuntimeError(f"R664 parameter artifact point {point_name!r} requires finite {metric}")
    return number


def build_parameter_validation_artifacts(
    parameter_mc: dict[str, Any], output_directory: Path
) -> tuple[list[dict[str, str]], list[tuple[str, bytes]]]:
    """Render the standard parameter charts from the already-computed grid."""
    points = parameter_mc.get("grid") or []
    if not points:
        raise RuntimeError("R664 parameter artifacts require a non-empty grid")
    for point in points:
        if not isinstance(point, Mapping):
            raise RuntimeError("R664 parameter artifact grid point must be an object")
        for metric_path in (
            ("train", "stats", "annual_return"),
            ("train", "stats", "max_drawdown"),
            ("validation", "stats", "annual_return"),
        ):
            _required_parameter_metric(point, metric_path)
    output = Path(output_directory)
    built = build_standard_parameter_artifacts(
        {"points": points, "bootstrap": parameter_mc.get("bootstrap") or {}},
        output,
        prefix="r664_factor_reuse",
    )
    if len(built) != 3:
        raise RuntimeError("R664 standard parameter artifacts require exactly three PNGs")
    paths = [output / str(item["path"]) for item in built]
    if any(not path.is_file() or path.stat().st_size == 0 for path in paths):
        raise RuntimeError("R664 standard parameter artifact is missing or empty")
    if parameter_mc.get("selected") is None:
        _annotate_no_selected_candidate(paths)
    artifact_manifest = [
        {
            "kind": str(item["kind"]),
            "path": path.name,
            "sha256": sha256(path),
        }
        for item, path in zip(built, paths, strict=True)
    ]
    attachments = [
        (str(item["path"]), path.read_bytes())
        for item, path in zip(artifact_manifest, paths, strict=True)
    ]
    if any(not content.startswith(b"\x89PNG\r\n\x1a\n") for _, content in attachments):
        raise RuntimeError("R664 standard parameter artifact is not a PNG")
    return artifact_manifest, attachments


def standard_validation_analysis(
    all_runs: dict[str, dict[str, Any]],
    selection: dict[str, Any],
    validation: dict[str, Any],
    *,
    artifact_directory: Path | None = None,
) -> tuple[dict[str, Any], dict[str, Any], list[tuple[str, bytes]]]:
    selected = selection.get("selected_variant")
    if selected is None:
        bootstrap = {
            "status": "not_run_as_confirmation",
            "selected_variant": None,
            "reason": "no_train_eligible_frontier_point",
        }
    else:
        bootstrap = {
            "status": "complete",
            "method": "moving_block_bootstrap",
            "block_size": 20,
            "bootstrap_paths": 2000,
            "not_gated": True,
            "selected_variant": selected,
            "windows": {
                f"{window}_2x": bootstrap_equity_curve(
                    all_runs[f"{selected}|{window}|2x"]["curve"],
                    block_size=20,
                    bootstrap_paths=2000,
                    seed=66400 + index,
                )
                for index, window in enumerate(OUTER_WINDOWS, start=1)
            },
        }
    points = []
    for variant in VARIANT_ORDER:
        fold_runs = [all_runs[f"{variant}|{fold['id']}|2x"] for fold in FOLDS]

        def cost_view(current_variant: str, window: str, cost: str) -> dict[str, Any]:
            return _cost_view(all_runs[f"{current_variant}|{window}|{cost}"], cost=cost)

        train_annual_return, annual_unknown = _aggregate_fold_metric(
            fold_runs,
            ("stats", "annual_return"),
            lambda values: sum(values) / len(values),
        )
        train_max_drawdown, mdd_unknown = _aggregate_fold_metric(
            fold_runs,
            ("stats", "max_drawdown"),
            min,
        )
        train_excess_annual, excess_annual_unknown = _aggregate_fold_metric(
            fold_runs,
            ("metrics", "excess_hs300_annual"),
            lambda values: sum(values) / len(values),
        )
        train_excess_sharpe, excess_sharpe_unknown = _aggregate_fold_metric(
            fold_runs,
            ("metrics", "excess_sharpe"),
            min,
        )
        train_unknown_reasons = {
            **annual_unknown,
            **mdd_unknown,
            **excess_annual_unknown,
            **excess_sharpe_unknown,
        }
        validation_2x = cost_view(variant, "validation", "2x")
        validation_3x = cost_view(variant, "validation", "3x")
        recent_2x = cost_view(variant, "recent", "2x")
        recent_3x = cost_view(variant, "recent", "3x")
        points.append(
            {
                "parameter": variant,
                "params": {
                    "max_positions": BASE_MAX_POSITIONS,
                    "industry_cap": BASE_INDUSTRY_CAP,
                    "variant": variant,
                },
                "train": {
                    "stats": {
                        "annual_return": train_annual_return,
                        "max_drawdown": train_max_drawdown,
                    },
                    "metrics": {
                        "excess_hs300_annual": train_excess_annual,
                        "excess_sharpe": train_excess_sharpe,
                    },
                    "unknown_reasons": train_unknown_reasons,
                    "trade_count": sum(
                        int(all_runs[f"{variant}|{fold['id']}|2x"]["trade_count"]) for fold in FOLDS
                    ),
                },
                "validation": validation_2x,
                "validation_3x": validation_3x,
                "recent": recent_2x,
                "recent_3x": recent_3x,
            }
        )
    parameter_mc = {
        "status": "fixed_frozen",
        "reason": (
            "R664 uses one frozen eight-variant research grid; it is not a searchable "
            "parameter family. Train-only Pareto selection is reported separately."
        ),
        "selection_policy": "fixed_frozen_train_pareto_disclosed",
        "recent_used_for_selection": False,
        "grid_size": len(VARIANT_ORDER),
        "grid": points,
        "selected": selection.get("selected_point"),
        "chart_status": ("no_selected_candidate" if selected is None else "selected_candidate"),
        "constraints": {
            "selection_metric": (
                "train_internal_three_fold_incremental_excess_pareto_then_"
                "max_min_incremental_sharpe_vs_base"
            ),
            "validation_confirmed": bool(validation.get("validation_confirmed")),
            "validation_confirmation_status": str(validation.get("status")),
            "not_run_as_confirmation": bool(validation.get("not_run_as_confirmation")),
            "validation_slot": "outer validation confirmation; no reselection",
            "recent_used_for_selection": False,
            "primary_rule_not_replaced": True,
        },
        "bootstrap": bootstrap,
        "artifacts": [],
    }
    if artifact_directory is None:
        with tempfile.TemporaryDirectory(prefix="r664_parameter_plots_") as raw_dir:
            artifact_manifest, attachment_bytes = build_parameter_validation_artifacts(
                parameter_mc, Path(raw_dir)
            )
    else:
        artifact_manifest, attachment_bytes = build_parameter_validation_artifacts(
            parameter_mc, Path(artifact_directory)
        )
    parameter_mc["artifacts"] = artifact_manifest
    receipt = build_standard_validation_receipt(
        standard_validation_declaration()["gbm"],
        parameter_mc,
        artifacts=artifact_manifest,
    )
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"R664 standard validation failed: {checked['errors']}")
    return receipt, parameter_mc, attachment_bytes


def dispositions(
    selection: dict[str, Any],
    validation: dict[str, Any],
    performance: dict[str, Any],
    score_diagnostics: dict[str, Any],
) -> list[dict[str, Any]]:
    selected = selection.get("selected_variant")
    rows = []
    for variant in VARIANT_ORDER:
        profile = performance["profiles"][variant]["full"]["2x"]
        relative_full = (
            performance.get("relative_to_base", {}).get(variant, {}).get("full", {}).get("2x", {})
        )
        relative_validation = (
            performance.get("relative_to_base", {})
            .get(variant, {})
            .get("validation", {})
            .get("2x", {})
        )
        incremental_excess = relative_full.get("annualized_excess")
        incremental_sharpe = relative_full.get("excess_sharpe")
        spec = next(row for row in variant_specs() if row["variant"] == variant)
        if variant == BASE_VARIANT:
            status = "reference_control"
        elif selected is None:
            status = "diagnostic_frontier_ineligible"
        elif variant == selected:
            status = (
                "retain_incremental"
                if isinstance(incremental_excess, (int, float)) and float(incremental_excess) >= 0.0
                else "retain_balanced"
            )
        elif (
            isinstance(incremental_excess, (int, float))
            and float(incremental_excess) >= 0.0
            and isinstance(incremental_sharpe, (int, float))
            and float(incremental_sharpe) >= 0.0
        ):
            status = "retain_balanced"
        else:
            status = "watch_stateful"
        full_score = score_diagnostics["full_window"][variant]
        rows.append(
            {
                "variant": variant,
                "kind": spec["kind"],
                "candidate_key": spec.get("candidate_key"),
                "mode": spec.get("mode"),
                "candidate_weight_nominal": spec.get("candidate_weight"),
                "max_positions": BASE_MAX_POSITIONS,
                "industry_cap": BASE_INDUSTRY_CAP,
                "status": status,
                "selected": selected is not None and variant == selected,
                "validation_confirmed": (
                    validation["validation_confirmed"]
                    if selected is not None and variant == selected
                    else None
                ),
                "full_2x_annualized_return": profile["annualized_return"],
                "full_2x_annualized_excess": profile["annualized_excess"],
                "full_2x_excess_sharpe": profile["excess_sharpe"],
                "full_2x_incremental_annualized_return": relative_full.get("annualized_return"),
                "full_2x_incremental_annualized_excess": incremental_excess,
                "full_2x_incremental_excess_sharpe": incremental_sharpe,
                "validation_2x_incremental_annualized_excess": relative_validation.get(
                    "annualized_excess"
                ),
                "validation_2x_incremental_excess_sharpe": relative_validation.get("excess_sharpe"),
                "full_2x_max_drawdown": profile["max_drawdown"],
                "full_2x_symbol_top1": profile["concentration"]["symbol"]["top1_share"],
                "full_2x_symbol_top5": profile["concentration"]["symbol"]["top5_share"],
                "full_2x_symbol_hhi": profile["concentration"]["symbol"]["hhi"],
                "full_2x_industry_top1": profile["concentration"]["industry"]["top1_share"],
                "full_2x_industry_hhi": profile["concentration"]["industry"]["hhi"],
                "full_2x_worst_drawdown_recovery_days": (
                    profile["worst_drawdown_episode"] or {}
                ).get("trading_days_to_recovery"),
                "score_coverage": full_score["score_coverage"],
                "candidate_coverage": full_score["candidate_coverage"],
                "mean_effective_candidate_count": full_score["mean_effective_candidate_count"],
                "mean_effective_candidate_weight": full_score["mean_effective_candidate_weight"],
                "mean_base_weight": full_score["mean_base_weight"],
                "deleted": False,
                "hard_gate": False,
            }
        )
    return rows


def _public_run(run: dict[str, Any]) -> dict[str, Any]:
    return {
        "label": run.get("label"),
        "phase": run.get("phase"),
        "variant": run.get("variant"),
        "window": run.get("window"),
        "cost": run.get("cost"),
        "start": run.get("start"),
        "end": run.get("end"),
        "run_id": run.get("run_id"),
        "manifest_path": run.get("manifest_path"),
        "manifest_sha256": run.get("manifest_sha256"),
        "stats": run.get("stats"),
        "metrics": run.get("metrics"),
        "trade_count": run.get("trade_count"),
        "formal_evidence": run.get("formal_evidence"),
        "source": run.get("source"),
        "execution_checks": run.get("execution_checks"),
        "prepared_signature_match": run.get("prepared_signature_match"),
        "replay_checks": run.get("replay_checks"),
    }


def _fmt_pct(value: Any, digits: int = 2) -> str:
    if value is None:
        return "None"
    return f"{float(value):.{digits}%}"


def _fmt_pp(value: Any, digits: int = 2) -> str:
    if value is None:
        return "None"
    return f"{float(value) * 100:+.{digits}f}pp"


def _fmt_num(value: Any, digits: int = 3) -> str:
    if value is None:
        return "None"
    return f"{float(value):.{digits}f}"


def _render_markdown(payload: dict[str, Any]) -> str:
    metrics = payload["metrics"]
    selection = metrics["selection"]
    validation = metrics["validation_confirmation"]
    performance = metrics["risk_return"]
    rows = metrics["dispositions"]
    candidates = metrics["candidates"]["candidates"]
    lines = [
        "# R664 弱因子复用与增量验证诊断",
        "",
        "> 研究类型：`diagnostic_simulation`；仅作历史诊断和负知识，不是前向 OOS，不激活策略、不生成订单或纸面目标。",
        "",
        "## 结论",
        "",
        (
            "- train-only 选择：无赢家（`selected_variant=null`）"
            if selection.get("selected_variant") is None
            else f"- train-only 选择：`{selection['selected_variant']}`"
        ),
        (
            "- validation 确认：`not_run`；所有已运行 validation/recent 网格只是诊断披露，不是确认，且不回选"
            if validation.get("status") == "not_run"
            else f"- validation 确认：`{validation['validation_confirmed']}`，不回选"
        ),
        (
            f"- 无赢家原因：`{selection.get('no_winner_reason')}`"
            if selection.get("selected_variant") is None
            else "- 本轮存在可分派到 validation 确认的 train 前沿点"
        ),
        f"- 证据预算：新增 {metrics['run_budget']['counts']['new']} 条，复用 {metrics['run_budget']['counts']['reuse']} 条，总计 {metrics['run_budget']['counts']['total']} 条",
        "- `active_version=null`，无订单、无纸面目标、无生产启用。",
        "",
        "## 候选",
        "",
        "| 候选 | 方向 | 全窗覆盖 | PIT | 处置 |",
        "| --- | --- | ---: | --- | --- |",
    ]
    for row in candidates:
        lines.append(
            f"| `{row['factor_id']}` | {row['direction']} | {_fmt_pct(row['coverage_full'])} | "
            f"{row['pit_status']} | {row['r661a_disposition']} |"
        )
    lines += [
        "",
        "> 三个候选来自 R661A：price_delay 是 R209 高 delay 的反向复用；core_earnings 与 uf_core_earnings_quality 同轴，仅作 weak 再检验；payables 披露 R393/R429/R431 统计负知识。源零值原样保留，所有 null/NaN 保持缺失，不填零。raw blend 使用可用候选等权均值，总候选权重固定 0.10。",
        "",
        "## 全窗 2x 画像",
        "",
        "| 变体 | 年化收益 | 年化超额 | 相对基准年化差 | 相对基准 Sharpe | MDD | 超额 Sharpe | validation 超额 | 分数覆盖 | 平均有效候选权重 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in rows:
        validation_excess = performance["profiles"][row["variant"]]["validation"]["2x"][
            "annualized_excess"
        ]
        lines.append(
            f"| `{row['variant']}` | {_fmt_pct(row['full_2x_annualized_return'])} | "
            f"{_fmt_pct(row['full_2x_annualized_excess'])} | "
            f"{_fmt_pp(row['full_2x_incremental_annualized_excess'])} | "
            f"{_fmt_num(row['full_2x_incremental_excess_sharpe'])} | "
            f"{_fmt_pct(row['full_2x_max_drawdown'])} | "
            f"{_fmt_num(row['full_2x_excess_sharpe'])} | {_fmt_pct(validation_excess)} | "
            f"{_fmt_pct(row['score_coverage'])} | {_fmt_num(row['mean_effective_candidate_weight'], 4)} |"
        )
    lines += [
        "",
        "## 成本压力（全窗）",
        "",
        "| 变体 | 2x 年化 | 3x 年化 | 5x 年化 | 3x 超额变化 | 5x 超额变化 |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for variant in VARIANT_ORDER:
        stress = performance["cost_stress"][variant]
        lines.append(
            f"| `{variant}` | {_fmt_pct(stress['2x']['annualized_return'])} | "
            f"{_fmt_pct(stress['3x']['annualized_return'])} | {_fmt_pct(stress['5x']['annualized_return'])} | "
            f"{_fmt_pp(stress['3x']['delta_annualized_excess_vs_2x'])} | "
            f"{_fmt_pp(stress['5x']['delta_annualized_excess_vs_2x'])} |"
        )
    lines += [
        "",
        "## 选择与确认",
        "",
        f"- 基准：`{selection['base_variant']}` 仅作 reference control，不参与赢家选择。",
        f"- 选择规则：`{selection['selection_policy']}`",
        "- 增量指标：逐折年化超额差、累计收益差，以及候选减基准日收益的增量 Sharpe。",
        f"- train 增量 Pareto：{', '.join(f'`{item}`' for item in selection['return_pareto_frontier'])}",
        (
            "- validation 确认：`status=not_run`，`not_run_as_confirmation=true`；"
            "全部 validation 网格仍是所有变体的诊断披露，不是确认，不回选。"
            if validation.get("status") == "not_run"
            else (
                f"- validation：selected `{validation['selected_validation_excess']:.2%}`，"
                f"base `{validation['base_validation_excess']:.2%}`，"
                f"差 `{validation['selected_minus_base']:+.2%}`；不回选。"
            )
        ),
        (
            f"- 无赢家规则：`{selection.get('no_winner_reason')}`；"
            "无入选点不会触发 bootstrap 或 validation 确认。"
            if selection.get("selected_variant") is None
            else "- 无赢家规则：本轮存在 eligible train 前沿点。"
        ),
        "",
        "## 已知限制",
        "",
    ]
    lines.extend(f"- {item}" for item in payload["known_limits"])
    lines += ["", "## 负知识", ""]
    lines.extend(f"- {item}" for item in payload["negative_knowledge"])
    lines += ["", f"- 生成时间：`{payload['generated_at']}`", ""]
    return "\n".join(lines)


def _publish_with_retry(
    *,
    data_dir: Path,
    preregistration_path: Path,
    result: ResearchResultEnvelope,
    markdown: str,
    attachments: list[tuple[str, bytes]],
) -> Any:
    if not attachments:
        raise RuntimeError("R664 publication requires non-empty parameter artifacts")
    for attempt in range(10):
        try:
            return publish_research_artifacts(
                data_dir,
                preregistration_path=preregistration_path,
                result=result,
                markdown=markdown,
                operation="r664_factor_reuse_published",
                attachments=attachments,
            )
        except FileLockUnavailableError:
            if attempt == 9:
                raise
            delay = min(30, 5 * (attempt + 1))
            print(
                f"R664: ledger lock busy; retry {attempt + 2}/10 in {delay}s",
                file=sys.stderr,
                flush=True,
            )
            time.sleep(delay)
    raise RuntimeError("unreachable")


def _ensure_run_allowed(paths: dict[str, Path]) -> None:
    if paths["result"].exists() or paths["markdown"].exists():
        raise FileExistsError("R664 result already exists; refusing overwrite")
    if paths["attempt"].exists():
        raise RuntimeError(
            "R664 failed attempt already exists; recovery requires a new research id"
        )


def _attempt_payload(
    exc: BaseException,
    *,
    preregistration_sha256: str,
    runner_sha256: str,
    run_plan_sha256: str,
    observed_manifests: list[dict[str, Any]],
    created_at: str | None = None,
) -> dict[str, Any]:
    return {
        "research_id": RESEARCH_ID,
        "status": "attempt_1_failed_before_result_publication",
        "error_type": type(exc).__name__,
        "error": str(exc),
        "attempted_preregistration": RESEARCH_PREREGISTRATION,
        "attempted_preregistration_sha256": preregistration_sha256,
        "attempted_runner_sha256": runner_sha256,
        "run_plan_sha256": run_plan_sha256,
        "observed_manifests": list(observed_manifests),
        "impact": {"result_published": False},
        "created_at": created_at or datetime.now().astimezone().isoformat(timespec="seconds"),
    }


def _write_attempt(
    path: Path,
    exc: BaseException,
    *,
    preregistration_sha256: str,
    runner_sha256: str,
    run_plan_sha256: str,
    observed_manifests: list[dict[str, Any]],
) -> None:
    if path.exists() or path.with_name(path.name + ".sha256").exists():
        raise FileExistsError(f"R664 attempt record already exists: {path}")
    payload = _attempt_payload(
        exc,
        preregistration_sha256=preregistration_sha256,
        runner_sha256=runner_sha256,
        run_plan_sha256=run_plan_sha256,
        observed_manifests=observed_manifests,
    )
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    _write_immutable(path, raw)


def _result_source_hashes(root: Path | None = None) -> list[str]:
    root = Path(root or _project_root())
    paths = _research_paths(root)
    values = [
        paths["r661a_result"],
        paths["r659a_result"],
        paths["r657a_result"],
        paths["r652a_result"],
        paths["r662r5_result"],
        paths["r663c_result"],
        paths["r634a_result"],
        paths["r656a_result"],
        paths["r632b_result"],
        paths["r393_result"],
        paths["r429_result"],
        paths["r431_result"],
        paths["r209_result"],
        paths["factor_set"],
    ]
    out: list[str] = []
    for path in values:
        digest = verify_sidecar(path)
        if digest not in out:
            out.append(digest)
    return out


def _expected_run_keys() -> set[str]:
    keys = {f"{variant}|{fold['id']}|2x" for variant in VARIANT_ORDER for fold in FOLDS}
    for variant in VARIANT_ORDER:
        for window, costs in _OUTER_COSTS.items():
            for cost in costs:
                keys.add(f"{variant}|{window}|{cost}")
    return keys


def _assert_publish_gate(
    *,
    preflight_result: dict[str, Any],
    sample_result: dict[str, Any],
    candidate_sample: dict[str, Any],
    replayed: dict[str, dict[str, Any]],
    formal_new: dict[str, dict[str, Any]],
    all_runs: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    expected_keys = _expected_run_keys()
    actual_keys = set(all_runs)
    if actual_keys != expected_keys:
        raise RuntimeError(
            "R664 publish gate run grid mismatch: "
            f"missing={sorted(expected_keys - actual_keys)} "
            f"extra={sorted(actual_keys - expected_keys)}"
        )
    if len(replayed) != 12 or len(formal_new) != 84:
        raise RuntimeError(
            f"R664 publish gate count mismatch: replay={len(replayed)} new={len(formal_new)}"
        )
    base_signature = all(
        (run.get("replay_checks") or {}).get("prepared_signature_match") is True
        for run in replayed.values()
    )
    candidate_signature = all(
        run.get("prepared_signature_match") is True for run in formal_new.values()
    )
    formal_execution_checks = all(
        all(bool(value) for value in (run.get("execution_checks") or {}).values())
        for run in formal_new.values()
    )
    base_typed_config = all(
        all(bool(value) for value in (run.get("typed_config_checks") or {}).values())
        for run in replayed.values()
    )
    formal_saved = all(
        (run.get("formal_evidence") or {}).get("persistence") == "saved"
        for run in formal_new.values()
    )
    lookahead_passed = all(
        (run.get("formal_evidence") or {}).get("lookahead") == "passed"
        for run in formal_new.values()
    )
    execution_passed = all(
        (run.get("formal_evidence") or {}).get("execution_timing") == "passed"
        for run in formal_new.values()
    )
    manifest_hashes_valid = all(
        bool(re.fullmatch(r"[0-9a-f]{64}", str(run.get("manifest_sha256") or "")))
        for run in all_runs.values()
    )
    unique_manifests = len(
        {
            (str(run.get("run_id")), str(run.get("manifest_path")), str(run.get("manifest_sha256")))
            for run in all_runs.values()
        }
    ) == len(all_runs)
    checks = {
        "preflight_pass": preflight_result.get("status") == "pass",
        "base_sample_pass": sample_result.get("status") == "pass",
        "base_sample_non_evidence": (
            sample_result.get("formal_evidence_saved") is False
            and sample_result.get("manifest_created") is False
            and sample_result.get("result_published") is False
        ),
        "base_sample_typed_config": all(
            bool(value) for value in (sample_result.get("typed_config_checks") or {}).values()
        ),
        "candidate_sample_pass": candidate_sample.get("status") == "pass",
        "candidate_sample_non_evidence": (
            candidate_sample.get("formal_evidence_saved") is False
            and candidate_sample.get("manifest_created") is False
            and candidate_sample.get("result_published") is False
        ),
        "candidate_sample_prepared_signature": (
            candidate_sample.get("prepared_signature_match") is True
        ),
        "candidate_sample_typed_config": all(
            bool(value) for value in (candidate_sample.get("typed_config_checks") or {}).values()
        ),
        "base_replay_signature": bool(base_signature),
        "base_typed_config": bool(base_typed_config),
        "candidate_replay_signature": bool(candidate_signature),
        "formal_execution_checks": bool(formal_execution_checks),
        "formal_evidence_saved": bool(formal_saved),
        "formal_lookahead_passed": bool(lookahead_passed),
        "formal_execution_timing_passed": bool(execution_passed),
        "manifest_hashes_valid": bool(manifest_hashes_valid),
        "unique_manifests": bool(unique_manifests),
        "run_count_96": len(all_runs) == 96,
        "new_run_count_84": len(formal_new) == 84,
        "base_run_count_12": len(replayed) == 12,
    }
    failed = [key for key, value in checks.items() if not value]
    if failed:
        raise RuntimeError(f"R664 publish gate failed: {failed}")
    return checks


def _run_study_impl(
    root: Path | None = None,
    *,
    observed_manifests: list[dict[str, Any]],
) -> dict[str, Any]:
    root = Path(root or _project_root())
    paths = _research_paths(root)
    _ensure_run_allowed(paths)
    binding = _verify_binding(root, with_prepared=True)
    loaded = binding["prepared"]
    run_binding = {
        **loaded,
        "root": root,
        "source_binding": binding["source_binding"],
    }

    (
        preflight_result,
        sample_result,
        candidate_sample,
        replayed,
        formal_new,
    ) = _run_execution_sequence(
        run_binding,
        preflight_fn=lambda: preflight(root),
        sample_fn=lambda: sample_only(root, observed_manifests=observed_manifests),
        candidate_sample_fn=lambda: sample_candidate_only(
            root,
            variant=NEW_VARIANTS[0],
            window="validation",
            cost="2x",
        ),
        replay_fn=lambda current: replay_reused_curves(
            current, observed_manifests=observed_manifests
        ),
        formal_fn=lambda current: run_new_formal_runs(
            current, observed_manifests=observed_manifests
        ),
    )
    all_runs = {**replayed, **formal_new}
    publish_gate = _assert_publish_gate(
        preflight_result=preflight_result,
        sample_result=sample_result,
        candidate_sample=candidate_sample,
        replayed=replayed,
        formal_new=formal_new,
        all_runs=all_runs,
    )

    hs300 = _r644()._r554()._load_hs300_returns(run_binding["service"])
    industries = run_binding["runtime_fixed"]["industries"]
    selection, selection_details = train_only_selection(all_runs)
    validation = validation_confirmation(selection, all_runs)
    performance = performance_analysis(all_runs, hs300, industries)
    standard_validation, parameter_mc, parameter_attachments = standard_validation_analysis(
        all_runs, selection, validation
    )
    disposition_rows = dispositions(
        selection,
        validation,
        performance,
        loaded["score_diagnostics"],
    )
    status_counts: dict[str, int] = {}
    for row in disposition_rows:
        status = str(row["status"])
        status_counts[status] = status_counts.get(status, 0) + 1
    all_replays_exact = all(
        all(bool(value) for value in (run.get("replay_checks") or {}).values())
        for run in replayed.values()
    )
    gate_results = {
        "active_version": None,
        "new_formal_run_count": len(formal_new),
        "reused_evidence_run_count": len(replayed),
        "published_evidence_records": len(all_runs),
        "replay_count": len(replayed),
        "all_replays_exact": all_replays_exact,
        "publish_gate": publish_gate,
        "publish_gate_passed": all(publish_gate.values()),
        "formal_evidence_all_saved": publish_gate["formal_evidence_saved"],
        "formal_evidence_all_lookahead_passed": publish_gate["formal_lookahead_passed"],
        "formal_evidence_all_execution_timing_passed": publish_gate[
            "formal_execution_timing_passed"
        ],
        "base_prepared_signature_checks": publish_gate["base_replay_signature"],
        "candidate_prepared_signature_checks": publish_gate["candidate_replay_signature"],
        "preflight_status": preflight_result["status"],
        "sample_gate_status": sample_result["status"],
        "sample_formal_evidence_saved": sample_result["formal_evidence_saved"],
        "sample_typed_config_checks": sample_result.get("typed_config_checks"),
        "candidate_sample_gate_status": candidate_sample["status"],
        "candidate_sample_formal_evidence_saved": candidate_sample["formal_evidence_saved"],
        "candidate_sample_manifest_created": candidate_sample["manifest_created"],
        "candidate_sample_prepared_signature_match": candidate_sample["prepared_signature_match"],
        "candidate_sample_typed_config_checks": candidate_sample.get("typed_config_checks"),
        "selection_policy": selection["selection_policy"],
        "return_pareto_frontier": selection["return_pareto_frontier"],
        "validation_confirmation": validation,
        **selection_gate(selection, validation),
        "disposition_status_counts": status_counts,
        "candidate_coverage": loaded["candidate_coverage"],
        "score_diagnostics": loaded["score_diagnostics"],
        "input_hash_comparison": binding["preregistration"].parameters.get("input_hash_comparison"),
        "standard_validation_status": standard_validation["parameter_mc"]["status"],
        "standard_validation_artifact_count": len(parameter_mc["artifacts"]),
        "prior_negative_validation_role": "historical_negative_knowledge_not_confirmation",
        "research_gate_conclusion": (
            "diagnostic_only_no_train_winner_validation_not_run_grid_disclosed"
            if selection["selected_variant"] is None
            else "diagnostic_only_train_selected_validation_confirmation_disclosed"
        ),
    }
    negative = [
        "R662 margin/industry/inventory axes and the available-candidate blend remain excluded prior-negative knowledge.",
        "R663C volume_trend variants (volume_raw_w0p05, volume_residual_w0p05), beta_asymmetry variants (beta_asymmetry_raw_w0p05, beta_asymmetry_residual_w0p05), holder_net_buy_events variants (holder_events_raw_w0p05, holder_events_residual_w0p05) and blend_raw_w0p10 are same-axis negative knowledge and are not retested in R664.",
        "price_delay high orientation was adverse in R209 and weak in R634A; R664 only tests the frozen declared low orientation.",
        "core_earnings_ratio and payables_to_cogs_ttm have limited full-window coverage; missing values stay null and are never zero-filled.",
        "raw blend renormalizes across available candidates; it is not a fixed three-factor equal blend.",
        "the base p10/c3 variant is a reference control and is excluded from incremental winner selection.",
        "validation and recent were already observed; their full grids are diagnostic disclosure only and are never used for confirmation when selected_variant=null.",
        "R662R5 and R663C original metrics remain historical negative knowledge and are not copied or reused as R664 confirmation evidence.",
        "a train frontier point must independently satisfy positive mean incremental excess, positive compounded incremental return, and positive min incremental Sharpe.",
        "no active version, orders, paper targets, or production enablement are produced.",
    ]
    metrics = {
        "candidates": loaded["candidate_binding"],
        "candidate_coverage": loaded["candidate_coverage"],
        "coverage_comparison": loaded["coverage_comparison"],
        "score": score_contract(),
        "score_diagnostics": loaded["score_diagnostics"],
        "selection": selection,
        "selection_details": selection_details,
        "validation_confirmation": validation,
        "risk_return": performance,
        "dispositions": disposition_rows,
        "standard_validation": standard_validation,
        "parameter_mc": parameter_mc,
        "run_budget": run_plan()["counts"],
        "runs": [_public_run(all_runs[key]) for key in sorted(all_runs)],
    }
    generated_at = datetime.now().astimezone().isoformat(timespec="seconds")
    source_hashes = _result_source_hashes(root)
    result = ResearchResultEnvelope.model_validate(
        {
            "schema_version": 1,
            "research_id": RESEARCH_ID,
            "research_type": RESEARCH_TYPE,
            "runner": RUNNER,
            "runner_sha256": sha256(Path(__file__).resolve()),
            "preregistration_sha256": binding["preregistration_sha256"],
            "generated_at": generated_at,
            "conclusion": "diagnostic_only",
            "gate_results": gate_results,
            "metrics": metrics,
            "source_result_hashes": source_hashes,
            "formal_evidence": None,
            "known_limits": known_limits(),
            "negative_knowledge": negative,
            "output_policy": output_policy(),
        }
    )
    markdown_payload = {
        "research_id": RESEARCH_ID,
        "generated_at": generated_at,
        "metrics": metrics,
        "known_limits": known_limits(),
        "negative_knowledge": negative,
    }
    published = _publish_with_retry(
        data_dir=paths["data"],
        preregistration_path=paths["prereg"],
        result=result,
        markdown=_render_markdown(markdown_payload),
        attachments=parameter_attachments,
    )
    return {
        **result.model_dump(mode="json"),
        "published": {
            "result_path": str(published.result_path.relative_to(root)),
            "result_sha256": published.result_sha256,
            "markdown_path": str(published.markdown_path.relative_to(root)),
            "markdown_sha256": published.markdown_sha256,
            "ledger_record_id": published.ledger_record_id,
            "created": published.created,
        },
    }


def run_study(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or _project_root())
    paths = _research_paths(root)
    observed_manifests: list[dict[str, Any]] = []
    try:
        return _run_study_impl(root, observed_manifests=observed_manifests)
    except BaseException as exc:
        if paths["prereg"].is_file() and not paths["result"].exists():
            try:
                _write_attempt(
                    paths["attempt"],
                    exc,
                    preregistration_sha256=verify_sidecar(paths["prereg"]),
                    runner_sha256=sha256(Path(__file__).resolve()),
                    run_plan_sha256=canonical_sha256(run_plan()),
                    observed_manifests=observed_manifests,
                )
                print(
                    f"R664 failed; attempt record written to {paths['attempt']}",
                    file=sys.stderr,
                )
            except FileExistsError:
                print(
                    "R664 failed; existing immutable attempt record retained",
                    file=sys.stderr,
                )
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-diagnostic", action="store_true")
    parser.add_argument("--design-check", action="store_true")
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--sample-only", action="store_true")
    parser.add_argument("--sample-candidate", action="store_true")
    parser.add_argument("--run", action="store_true")
    args = parser.parse_args()
    root = _project_root()
    paths = _research_paths(root)
    if args.dry_diagnostic:
        print(
            json.dumps(
                dry_diagnostic(root), ensure_ascii=False, indent=2, sort_keys=True, default=str
            )
        )
        return 0
    if args.design_check:
        print(
            json.dumps(
                binding_summary(root),
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
                default=str,
            )
        )
        return 0
    if args.freeze_preregistration:
        path = freeze_preregistration(root)
        print(
            json.dumps(
                {
                    "research_id": RESEARCH_ID,
                    "preregistration": str(path.relative_to(root)),
                    "preregistration_sha256": verify_sidecar(path),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    if args.preflight:
        print(
            json.dumps(preflight(root), ensure_ascii=False, indent=2, sort_keys=True, default=str)
        )
        return 0
    if args.sample_only:
        print(
            json.dumps(sample_only(root), ensure_ascii=False, indent=2, sort_keys=True, default=str)
        )
        return 0
    if args.sample_candidate:
        print(
            json.dumps(
                sample_candidate_only(root),
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
                default=str,
            )
        )
        return 0
    if not args.run:
        parser.error(
            "choose --dry-diagnostic, --design-check, --freeze-preregistration, "
            "--preflight, --sample-only, --sample-candidate, or --run"
        )
    _ensure_run_allowed(paths)
    payload = run_study(root)
    print(
        json.dumps(
            {
                "research_id": RESEARCH_ID,
                "conclusion": payload["conclusion"],
                "selected_variant": payload["gate_results"]["selected_variant"],
                "published": payload["published"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
