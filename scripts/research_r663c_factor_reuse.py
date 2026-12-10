#!/usr/bin/env python3
"""R663C: R661A weak-factor reuse and incremental validation under the fixed K7 base.

The study starts from the frozen R657A K7/w1.5 cash-quality residual 0.25
prepared score and the R659A p10/c3 base.  It tests three train-selected
R661A candidates as raw and core-residual small-weight overlays, plus one
available-candidate raw blend.  Missing candidate values are never filled
with zero.  The study is diagnostic-only: it does not activate a factor set,
generate orders, create paper targets, or enable production.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import os
import re
import sys
import time
from collections.abc import Mapping, Sequence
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
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)

RESEARCH_ID = "R663C"
PREDECESSOR_RESEARCH_ID = "R663A"
RESEARCH_TYPE = "diagnostic_simulation"
RUNNER = "scripts/research_r663c_factor_reuse.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/"
    "r663c_factor_reuse_preregistration.json"
)
R663A_PREREGISTRATION = "data/factor_research/research/r663a_factor_reuse_preregistration.json"
R663A_ATTEMPT = "data/factor_research/research/r663a_factor_reuse_attempt.json"

BASE_VARIANT = "base_k7_cq_w0p25_p10_c3"
NEW_VARIANTS = (
    "volume_raw_w0p05",
    "volume_residual_w0p05",
    "beta_asymmetry_raw_w0p05",
    "beta_asymmetry_residual_w0p05",
    "holder_events_raw_w0p05",
    "holder_events_residual_w0p05",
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
RECOVERY_RUN_BUDGET = {
    "scope": "recovery_replay_only",
    "new_formal_run_count": 0,
    "reused_original_formal_run_count": 84,
    "reused_base_run_count": 12,
    "replay_count": 96,
    "new_return_runs_executed": 0,
}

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
    "volume": {
        "factor_id": "vol_trend_5_60",
        "label": "量能趋势(5/60)",
        "direction": "low",
        "axis": "volume_trend",
        "catalog_direction": "none",
        "orientation": "train_raw_ic",
        "r661a_disposition": "weak_diagnostic",
        "manifest_definition_fingerprint": (
            "sha256:4bce1e7e8ecd44d61c5f58d67a3183b51edd87adc2f7414e32bdf48c02b42114"
        ),
        "resolver_definition_fingerprint": (
            "sha256:7bf7261ad4055321eca3474ded8222a3c4e5a76b75199b87e7cac6d31e1790c1"
        ),
        "pit_status": "not_applicable",
        "coverage_full": 1.0,
        "coverage_limited": False,
        "weight": 0.05,
        "train_partial_nw_t": 1.437979,
        "baseline_corr": 0.012679,
        "max_tested_component_corr": 0.386670,
        "prior_negative_knowledge": {
            "research_id": "R579",
            "path": "data/factor_research/research/r579_untested_price_factor_screen_result.json",
            "sha256": "1940bdc812e90a3898d0342245bcfe5bc9985682f22c4279045f4d5c612f08ce",
            "reason": "R579 rejected the untested price/volume orientation before R661A.",
        },
    },
    "beta_asymmetry": {
        "factor_id": "ext_alt_hs300_beta_asymmetry_120d",
        "label": "HS300另类因子·HS300上行beta减下行beta（高好）",
        "direction": "low",
        "axis": "beta_asymmetry",
        "catalog_direction": "high",
        "orientation": "reversed",
        "r661a_disposition": "weak_diagnostic",
        "manifest_definition_fingerprint": (
            "sha256:e0f46a3eea784ea4b04b2a2f7da1df6d3c1fa29081f3fe44f59a9dc009c8be99"
        ),
        "resolver_definition_fingerprint": (
            "sha256:703feb7f0e9b5087a4db7f9fe0f5b9a64172848501520ef3454b587c6fd0dcdd"
        ),
        "pit_status": "not_applicable",
        "coverage_full": 0.999631,
        "coverage_limited": False,
        "weight": 0.05,
        "train_partial_nw_t": 1.023180,
        "baseline_corr": 0.011592,
        "max_tested_component_corr": 0.112848,
        "prior_negative_knowledge": {
            "research_id": "R634A",
            "path": "data/factor_research/research/r634a_core_orthogonality_screen_result.json",
            "sha256": "c24c2d2e989fed1bd63ebc6ad55085f5bf216eaa6a7bfbf5eb93aa82b90d9056",
            "reason": "R634A found only weak evidence in the catalog high direction.",
        },
    },
    "holder_events": {
        "factor_id": "ext_alt_hs300_holder_net_buy_count_90d",
        "label": "HS300另类因子·重要股东90日净增持事件数",
        "direction": "low",
        "axis": "holder_net_buy_events",
        "catalog_direction": "high",
        "orientation": "reversed",
        "r661a_disposition": "weak_diagnostic",
        "manifest_definition_fingerprint": (
            "sha256:73df1642a1113da43ba4287bfd548945f195f275d536916a54d37f37f5865284"
        ),
        "resolver_definition_fingerprint": (
            "sha256:23d5547b52967ef3edd89e2bb5ae6dfad761eb06162ec13cfadbd6b831b9ef9c"
        ),
        "pit_status": "declared",
        "coverage_full": 1.0,
        "coverage_limited": False,
        "zero_ratio_full": 0.857595,
        "zero_policy": "preserve_source_zero_no_extra_fill",
        "weight": 0.05,
        "train_partial_nw_t": 0.838501,
        "baseline_corr": 0.153118,
        "max_tested_component_corr": 0.146454,
        "prior_negative_knowledge": {
            "research_id": "R575",
            "path": "data/factor_research/research/r575_untapped_incremental_screen_result.json",
            "sha256": "69278c681e2a75d0168377aae0eb2ae3d142a943d4223967a610e6ce2bb7241b",
            "reason": "R575 found the catalog high orientation adverse; R661A froze train-only low reuse.",
        },
    },
}

SCORE_FIELDS = {
    BASE_VARIANT: "r657_k7_cq_w0p25_source_score",
    "volume_raw_w0p05": "r663_volume_raw_w0p05_score",
    "volume_residual_w0p05": "r663_volume_residual_w0p05_score",
    "beta_asymmetry_raw_w0p05": "r663_beta_asymmetry_raw_w0p05_score",
    "beta_asymmetry_residual_w0p05": "r663_beta_asymmetry_residual_w0p05_score",
    "holder_events_raw_w0p05": "r663_holder_events_raw_w0p05_score",
    "holder_events_residual_w0p05": "r663_holder_events_residual_w0p05_score",
    "blend_raw_w0p10": "r663_blend_raw_w0p10_score",
}
NEW_SCORE_FIELDS = tuple(SCORE_FIELDS[variant] for variant in NEW_VARIANTS)
RANK_FIELDS = {
    key: {
        "raw": f"_r663_rank_{key}_raw",
        "finite": f"_r663_{key}_finite",
        "residual_raw": f"_r663_{key}_residual_raw",
        "residual": f"_r663_rank_{key}_residual",
    }
    for key in CANDIDATES
}
BLEND_RANK_FIELD = "_r663_rank_blend_raw"
BASE_DENOMINATOR_FIELD = "_r663_base_denominator"
BASE_NUMERATOR_FIELD = "_r663_base_numerator"
BASE_SCORE_CHECK_FIELD = "_r663_base_score_check"
AVAILABLE_COUNT_FIELD = "_r663_available_candidate_count"

CANDIDATE_WEIGHT = 0.05
BLEND_CANDIDATE_WEIGHT = 0.10
BASE_MAX_POSITIONS = 10
BASE_INDUSTRY_CAP = 3
R661A_RESULT_SHA256 = (
    "972e2e54ec2e716f4f969a3545b63174a60f18cbf2adfaabbdc38438160b74b6"
)
R661A_PREREGISTRATION_SHA256 = (
    "f89c6949a1e3ce2b5021373e642c980170e9c413beaa282578de16945235485a"
)
R661A_RUNNER_SHA256 = (
    "81cf6ebf10028e3b2e37ef676f423d10c7f0a143dba6845d5bae42b0c569ce46"
)
R661A_MARKDOWN_SHA256 = (
    "04a941925596fb2422f92d7573bf613f1724b65a4088bf4ecdaced7b4764afe5"
)
R662R5_RESULT_SHA256 = (
    "5deb3391190203df57fa8158e04b22ad1aac9ec8639c829ccb9094d2a05ebee3"
)
R663_CANDIDATE_AUDIT_SHA256 = (
    "80d8635aa5d01b0ad8c019d2687156a2765c3167b5d1275e08f9f778694eb5b7"
)
R663_PRIOR_NEGATIVE_AUDIT_SHA256 = (
    "4b3fbcce9b59f76a0c413374a0c7e13b80324af210846b56d42a7b207be2e405"
)
FACTOR_SET_ID = "research_ep_gated_v1"
FACTOR_SET_VERSION = 6
FACTOR_SET_PARENT_VERSION = 4
R663_PREDECESSOR_RUNNER = "scripts/research_r663_factor_reuse.py"
R663_PREDECESSOR_RUNNER_SHA256 = (
    "77c345aafa3d93b4f41b75c810b4c932e4639564d4ba83738fb09e1fa9c31912"
)
R663_PREDECESSOR_PREREGISTRATION = (
    "data/factor_research/research/r663_factor_reuse_preregistration.json"
)
R663_PREDECESSOR_PREREGISTRATION_SHA256 = (
    "90629e6c47f9a583c78d6fc5de2527d05b1389c9293ee2d1628d9e9a3a570580"
)

PRIOR_NEGATIVE_EXCLUSIONS: tuple[dict[str, Any], ...] = (
    {
        "axis": "margin_change",
        "factor_ids": ["ext_alt_hs300_margin_chg_1m_low"],
        "tested_axes": ["margin_change"],
        "variants": ["margin_raw_w0p10", "margin_residual_w0p10"],
        "component_factor_ids": ["ext_alt_hs300_margin_chg_1m_low"],
        "variant_exclusion": "exact",
        "sources": [
            {
                "research_id": "R662R5",
                "path": "data/factor_research/research/r662r5_recovery_result.json",
                "sha256": (
                    "5deb3391190203df57fa8158e04b22ad1aac9ec8639c829ccb9094d2a05ebee3"
                ),
            }
        ],
        "source_result_sha256": (
            "5deb3391190203df57fa8158e04b22ad1aac9ec8639c829ccb9094d2a05ebee3"
        ),
        "action": "exclude_from_r663_new_axis",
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
                "sha256": (
                    "5deb3391190203df57fa8158e04b22ad1aac9ec8639c829ccb9094d2a05ebee3"
                ),
            }
        ],
        "source_result_sha256": (
            "5deb3391190203df57fa8158e04b22ad1aac9ec8639c829ccb9094d2a05ebee3"
        ),
        "action": "reference_only_for_drawdown_validation",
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
                "sha256": (
                    "5deb3391190203df57fa8158e04b22ad1aac9ec8639c829ccb9094d2a05ebee3"
                ),
            }
        ],
        "source_result_sha256": (
            "5deb3391190203df57fa8158e04b22ad1aac9ec8639c829ccb9094d2a05ebee3"
        ),
        "action": "coverage_limited_no_retest_before_full_coverage",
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
                "sha256": (
                    "5deb3391190203df57fa8158e04b22ad1aac9ec8639c829ccb9094d2a05ebee3"
                ),
            }
        ],
        "source_result_sha256": (
            "5deb3391190203df57fa8158e04b22ad1aac9ec8639c829ccb9094d2a05ebee3"
        ),
        "action": "exclude_as_high_return_candidate",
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
                "sha256": (
                    "1d08f9824a6dd51fc7cea25d11424516c80b6a4f8abf3397b85ecba7f717dd65"
                ),
            }
        ],
        "source_result_sha256": (
            "1d08f9824a6dd51fc7cea25d11424516c80b6a4f8abf3397b85ecba7f717dd65"
        ),
        "action": "exclude_from_r663_new_axis",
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
                "sha256": (
                    "1d08f9824a6dd51fc7cea25d11424516c80b6a4f8abf3397b85ecba7f717dd65"
                ),
            },
            {
                "research_id": "R656A",
                "path": "data/factor_research/research/r656a_state_conditioned_attribution_result.json",
                "sha256": (
                    "1aa214c80d8b616e02f4d135e2d6f12333955c9c1781ad93dd37d09793540f17"
                ),
            },
        ],
        "source_result_sha256": (
            "1d08f9824a6dd51fc7cea25d11424516c80b6a4f8abf3397b85ecba7f717dd65"
        ),
        "action": "exclude_from_r663_new_axis",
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
                "sha256": (
                    "1d08f9824a6dd51fc7cea25d11424516c80b6a4f8abf3397b85ecba7f717dd65"
                ),
            }
        ],
        "source_result_sha256": (
            "1d08f9824a6dd51fc7cea25d11424516c80b6a4f8abf3397b85ecba7f717dd65"
        ),
        "action": "exclude_from_r663_new_axis",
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
        "predecessor_prereg": root / R663_PREDECESSOR_PREREGISTRATION,
        "predecessor_result": research / "r663_factor_reuse_result.json",
        "predecessor_markdown": research / "r663_factor_reuse_result.md",
        "predecessor_attempt": research / "r663_preflight_attempt1_failure.json",
        "r663a_prereg": root / R663A_PREREGISTRATION,
        "r663a_attempt": root / R663A_ATTEMPT,
        "result": research / "r663c_factor_reuse_result.json",
        "markdown": research / "r663c_factor_reuse_result.md",
        "attempt": research / "r663c_factor_reuse_attempt.json",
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
        "r579_result": research / "r579_untested_price_factor_screen_result.json",
        "r634a_result": research / "r634a_core_orthogonality_screen_result.json",
        "r575_result": research / "r575_untapped_incremental_screen_result.json",
        "r663_candidate_audit": root
        / "docs"
        / "research-audits"
        / "2026-12-11-r663-candidate-review.md",
        "r663_prior_negative_audit": root
        / "docs"
        / "research-audits"
        / "2026-12-11-r663-prior-negative-knowledge.md",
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
    for key in ("volume", "beta_asymmetry", "holder_events"):
        for mode in ("raw", "residual"):
            variant = f"{key}_{mode}_w0p05"
            specs.append(
                {
                    "variant": variant,
                    "kind": "single",
                    "source": f"R661A weak_diagnostic {key} {mode} fixed 0.05 overlay",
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
            "source": "R661A weak candidates available raw equal blend, total weight 0.10",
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
        "candidate_directions": {
            key: spec["direction"] for key, spec in CANDIDATES.items()
        },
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
        raise RuntimeError(f"R663C run plan changed: {counts}")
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
        "R663C 是 diagnostic_simulation：固定当前 283 只 HS300 成分池，historical_pit_claim=false；存在选池前视/幸存者偏差。",
        "基线为 R659A p10/c3，评分固定复用 R657A K7/w1.5 cash-quality residual 0.25 prepared score；R663C 不重估基线。",
        "三个候选均来自 R661A weak_diagnostic；vol_trend_5_60 继承 R579 reject，beta_asymmetry 继承 R634A weak，holder_events 继承 R575 adverse orientation。",
        "R662 的 margin/industry/inventory 三轴及其 blend 只作为 prior-negative 排除与平衡参照，不作为 R663C 新轴。",
        "holder_events 全窗 85.7595% 行为源数据零值；零值表示无事件并原样保留，null/NaN 仍保持缺失且不填零。",
        "beta_asymmetry 与 holder_events 使用 train-only low 反向；权重仍为非负暴露预算，不是负权重或做空。",
        "单轴 raw/residual 固定 0.05，raw blend 固定总预算 0.10；不搜索权重，不根据 validation/recent 调整。",
        "原 R663A 设计的 84 条候选与 12 条 base 均已留下正式 manifest；本恢复轮不新增正式证据。",
        "train frontier 的每个点分别要求三折年化增量超额均值>0、compounded_incremental_return>0、min_incremental_sharpe>0；若全部排除则 selected_variant=null。",
        "无赢家时 validation_confirmation.status=not_run、not_run_as_confirmation=true；已运行的 validation/recent 网格只作诊断披露，不是确认。",
        "5x 成本只在 full 窗提供压力披露；train/validation/recent 为 2x/3x。",
        "R663C 是 R663A 的纯恢复轮：新增正式回测 0，复用候选 84 条与 base 12 条原 manifest，确定性 replay 96 条。",
        "R662R5 result 的原 validation 指标是历史负知识，只用于轴排除与预算边界；R663C 不复用它们作为确认，也不把本轮的 diagnostic validation 网格改写成确认。",
        "R663C 继承 R663 的冻结设计，但 R663 sample-only 在正式网格前失败；R663 只能由主代理登记为失败预注册与 attempt，R663C 不复用失败的正式证据。",
        "R659A 与 R661A 的输入哈希分开命名空间绑定；current_members 原始文件哈希若不同，双方哈希和比较结果都在预注册中披露，不静默覆盖。",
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
                "R663C is a fixed historical diagnostic_simulation; it is neither "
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
            "基线的前提下，R661A 三个 weak_diagnostic 候选以固定 0.05 原始/残差"
            "增量或 available-candidate raw blend 总权重 0.10 加入后，能否在成本后"
            "产生带正增量 Sharpe 的收益补偿，而不是重复 R662 已排除的轴？"
        ),
        "hypothesis": (
            "volume、beta asymmetry 与 holder events 是三个不同信息轴；若 train 三折"
            "同时出现正的年化增量超额、正复合增量收益和正的最低增量 Sharpe，则允许一个"
            "预注册变体进入 validation 确认；若所有前沿点都不满足，则正式保留无赢家结论。"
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
        "candidates": {
            key: {
                **spec,
                "factor_set_id": FACTOR_SET_ID,
                "factor_set_version": FACTOR_SET_VERSION,
                "nominal_weight": CANDIDATE_WEIGHT,
            }
            for key, spec in CANDIDATES.items()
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
            "new_policy": "seven new variants x twelve formal runs each; no R662R5 recovery budget inheritance",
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
            "holder_events_zero_ratio_full": CANDIDATES["holder_events"]["zero_ratio_full"],
        },
        "standard_validation": standard_validation_declaration(),
        "output_policy": output_policy(),
    }

def _verify_predecessor_binding(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or _project_root())
    paths = _research_paths(root)
    prereg_hash = verify_sidecar(paths["predecessor_prereg"])
    runner_hash = sha256(root / R663_PREDECESSOR_RUNNER)
    if prereg_hash != R663_PREDECESSOR_PREREGISTRATION_SHA256:
        raise RuntimeError("R663 predecessor preregistration hash changed")
    if runner_hash != R663_PREDECESSOR_RUNNER_SHA256:
        raise RuntimeError("R663 predecessor runner hash changed")
    if paths["predecessor_result"].exists() or paths["predecessor_markdown"].exists():
        raise RuntimeError("R663 predecessor has a published result; R663C must not absorb it")
    prereg = ResearchPreregistration.model_validate_json(
        paths["predecessor_prereg"].read_bytes()
    )
    if prereg.research_id != "R663" or prereg.runner != R663_PREDECESSOR_RUNNER:
        raise RuntimeError("R663 predecessor identity changed")
    if prereg.runner_sha256 != runner_hash:
        raise RuntimeError("R663 predecessor preregistration runner binding changed")
    design = scientific_design()
    for key in (
        "candidates",
        "selection_protocol",
        "validation_policy",
        "diagnostic_policy",
        "coverage_policy",
        "run_budget",
        "score",
        "execution",
    ):
        if prereg.parameters.get(key) != design[key]:
            raise RuntimeError(f"R663C design differs from predecessor: {key}")
    return {
        "research_id": "R663",
        "role": "preflight_failure_design_source",
        "preregistration_sha256": prereg_hash,
        "runner_sha256": runner_hash,
        "runner": R663_PREDECESSOR_RUNNER,
        "result_published": False,
    }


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
    if verify_sidecar(paths["r663_candidate_audit"]) != R663_CANDIDATE_AUDIT_SHA256:
        raise RuntimeError("R663C candidate audit hash changed")
    if (
        verify_sidecar(paths["r663_prior_negative_audit"])
        != R663_PRIOR_NEGATIVE_AUDIT_SHA256
    ):
        raise RuntimeError("R663C prior-negative audit hash changed")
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
    if not expected.issubset(factor_rows):
        raise RuntimeError(f"R661A factor table missing R663C candidates: {sorted(expected)}")
    for spec in CANDIDATES.values():
        row = factor_rows[spec["factor_id"]]
        checks = {
            "disposition": row.get("disposition") == spec["r661a_disposition"],
            "selected_direction": row.get("selected_direction") == spec["direction"],
            "selected_orientation": row.get("selected_orientation") == spec["orientation"],
            "declared_direction": row.get("declared_direction") == spec["catalog_direction"],
            "coverage": abs(float(row.get("coverage_full") or 0.0) - float(spec["coverage_full"]))
            <= 1e-12,
            "train_nw_t": abs(
                float(row.get("train_partial_nw_t") or 0.0)
                - float(spec["train_partial_nw_t"])
            )
            <= 1e-12,
        }
        if not all(checks.values()):
            raise RuntimeError(f"R661A candidate lineage changed: {spec['factor_id']}: {checks}")
        if spec["r661a_disposition"] != "weak_diagnostic":
            raise RuntimeError(f"R663C candidate is not weak_diagnostic: {spec['factor_id']}")
    prior_hashes = {
        "r579_result": CANDIDATES["volume"]["prior_negative_knowledge"]["sha256"],
        "r634a_result": CANDIDATES["beta_asymmetry"]["prior_negative_knowledge"][
            "sha256"
        ],
        "r575_result": CANDIDATES["holder_events"]["prior_negative_knowledge"][
            "sha256"
        ],
    }
    for name, expected_hash in prior_hashes.items():
        if verify_sidecar(paths[name]) != expected_hash:
            raise RuntimeError(f"R663 prior-negative evidence hash changed: {name}")
    return {
        "result": result,
        "preregistration": prereg,
        "result_sha256": result_hash,
        "preregistration_sha256": prereg_hash,
        "markdown_sha256": markdown_hash,
        "runner_sha256": runner_hash,
        "r662r5_result_sha256": R662R5_RESULT_SHA256,
        "candidate_rows": {factor_id: factor_rows[factor_id] for factor_id in expected},
        "selection_protocol": selection,
    }


def _verify_factor_set(root: Path | None = None) -> dict[str, Any]:
    path = _research_paths(root)["factor_set"]
    if not path.is_file():
        raise FileNotFoundError(f"missing R663C factor set version: {path}")
    payload = json.loads(path.read_text(encoding="utf-8"))
    sidecar_hash = verify_sidecar(path)
    if (
        payload.get("set_id") != FACTOR_SET_ID
        or int(payload.get("version") or 0) != FACTOR_SET_VERSION
    ):
        raise RuntimeError("R663C factor set identity mismatch")
    if int(payload.get("parent_version") or 0) != FACTOR_SET_PARENT_VERSION:
        raise RuntimeError("R663C factor set parent version changed")
    scope = payload.get("scope") or {}
    expected_scope = {
        "research_only": "true",
        "r663_candidate_weight_single": "0.05",
        "r663_candidate_weight_blend_total": "0.10",
        "r663_missing_policy": "no_zero_fill",
    }
    for key, expected in expected_scope.items():
        if scope.get(key) != expected:
            raise RuntimeError(f"R663C factor set scope changed: {key}")
    if scope.get("r663_source_zero_policy") != (
        "preserve_source_zero_no_extra_fill"
    ):
        raise RuntimeError("R663C factor set source-zero policy changed")
    head_path = path.parents[1] / "head.json"
    if not head_path.is_file():
        raise FileNotFoundError(f"missing factor set head: {head_path}")
    head = json.loads(head_path.read_text(encoding="utf-8"))
    if head.get("active_version") is not None:
        raise RuntimeError("R663C factor set head must not be active")
    if int(head.get("watch_version") or 0) != FACTOR_SET_PARENT_VERSION:
        raise RuntimeError("R663C factor set must not move the watch head")
    members = {str(row["factor_id"]): row for row in payload.get("members") or []}
    expected = {spec["factor_id"]: spec for spec in CANDIDATES.values()}
    if not set(expected).issubset(members):
        raise RuntimeError("R663C factor set is missing a candidate")
    for factor_id, spec in expected.items():
        member = members[factor_id]
        if member.get("direction") != spec["direction"]:
            raise RuntimeError(f"factor set direction mismatch: {factor_id}")
        if float(member.get("weight") or 0.0) != CANDIDATE_WEIGHT:
            raise RuntimeError(f"factor set nominal weight mismatch: {factor_id}")
        if member.get("definition_fingerprint") != spec["resolver_definition_fingerprint"]:
            raise RuntimeError(f"factor set resolver fingerprint mismatch: {factor_id}")
        if member.get("membership_status") != "watch" or member.get("research_only") is not True:
            raise RuntimeError(f"factor set candidate is not watch/research-only: {factor_id}")
    return {
        "path": str(path.relative_to(_project_root())),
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
            raise RuntimeError(f"R663C exclusion registry has no source: {row['axis']}")
        if sources[0]["sha256"] != row.get("source_result_sha256"):
            raise RuntimeError(f"R663C exclusion primary source mismatch: {row['axis']}")
        for source in sources:
            path = root / str(source["path"])
            actual = verify_sidecar(path)
            if actual != source["sha256"]:
                raise RuntimeError(
                    f"R663C exclusion source hash changed: {source['research_id']}:{path}"
                )
            existing = verified.get(str(source["research_id"]))
            current = {
                "path": str(source["path"]),
                "sha256": actual,
            }
            if existing is not None and existing != current:
                raise RuntimeError(
                    f"R663C exclusion source identity conflict: {source['research_id']}"
                )
            verified[str(source["research_id"])] = current
    return verified


def validate_candidate_binding(binding: dict[str, Any]) -> None:
    _verify_prior_negative_registry()
    candidates = list(binding.get("candidates") or [])
    factor_ids = [str(row.get("factor_id") or "") for row in candidates]
    axes = [str(row.get("axis") or "") for row in candidates]
    if any(not value for value in factor_ids + axes):
        raise RuntimeError("R663C candidate binding requires unique factor_id and axis")
    if len(factor_ids) != len(set(factor_ids)) or len(axes) != len(set(axes)):
        raise RuntimeError("R663 raw/residual candidates must map to unique factor/axis")
    excluded_ids = {
        factor_id
        for row in PRIOR_NEGATIVE_EXCLUSIONS
        for factor_id in row.get("factor_ids") or []
    }
    excluded_axes = {
        axis
        for row in PRIOR_NEGATIVE_EXCLUSIONS
        for axis in row.get("tested_axes") or [row.get("axis")]
    }
    for row in candidates:
        if row.get("factor_id") in excluded_ids or row.get("axis") in excluded_axes:
            raise RuntimeError(
                "R663C candidate must be novel relative to prior-negative axes: "
                f"{row.get('factor_id')} / {row.get('axis')}"
            )
        if row.get("direction") not in {"high", "low"}:
            raise RuntimeError("R663C candidate direction must be high or low")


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
                raise RuntimeError(
                    f"R663C variant must be novel: exact excluded variant {variant}"
                )
            if (
                excluded_components
                and components == excluded_components
                and (mode == "components" or variant in excluded_variants)
            ):
                raise RuntimeError(
                    f"R663C variant must be novel: excluded component set for {variant}"
                )

def _candidate_binding(root: Path | None = None) -> dict[str, Any]:
    r661a = _verify_r661a(root)
    factor_set = _verify_factor_set(root)
    specs = _r661a().factor_specs()
    rows: list[dict[str, Any]] = []
    for key, spec in CANDIDATES.items():
        factor_id = spec["factor_id"]
        factor_spec = specs[factor_id]
        if factor_spec.get("future_data_status") != "clear":
            raise RuntimeError(f"R663C candidate is not future-data clear: {factor_id}")
        if factor_spec.get("lookahead_blocked"):
            raise RuntimeError(f"R663C candidate is lookahead blocked: {factor_id}")
        if (
            factor_spec.get("definition_fingerprint")
            != spec["manifest_definition_fingerprint"]
        ):
            raise RuntimeError(f"R663 manifest definition fingerprint changed: {factor_id}")
        member = factor_set["members"][factor_id]
        row = r661a["candidate_rows"][factor_id]
        rows.append(
            {
                "candidate_key": key,
                "factor_id": factor_id,
                "label": spec["label"],
                "direction": spec["direction"],
                "axis": spec["axis"],
                "catalog_direction": spec["catalog_direction"],
                "orientation": spec["orientation"],
                "pit_status": spec["pit_status"],
                "coverage_full": float(spec["coverage_full"]),
                "coverage_limited": bool(spec["coverage_limited"]),
                "zero_ratio_full": spec.get("zero_ratio_full"),
                "zero_policy": spec.get("zero_policy"),
                "manifest_definition_fingerprint": spec[
                    "manifest_definition_fingerprint"
                ],
                "resolver_definition_fingerprint": spec[
                    "resolver_definition_fingerprint"
                ],
                "factor_set_member_fingerprint": member.get("definition_fingerprint"),
                "factor_set_nominal_weight": CANDIDATE_WEIGHT,
                "r661a_selected_direction": row.get("selected_direction"),
                "r661a_selected_orientation": row.get("selected_orientation"),
                "r661a_disposition": row.get("disposition"),
                "r661a_train_partial_nw_t": row.get("train_partial_nw_t"),
                "prior_negative_knowledge": spec.get("prior_negative_knowledge"),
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
        "candidate_audit_sha256": R663_CANDIDATE_AUDIT_SHA256,
        "prior_negative_audit_sha256": R663_PRIOR_NEGATIVE_AUDIT_SHA256,
        "factor_set_id": FACTOR_SET_ID,
        "factor_set_version": FACTOR_SET_VERSION,
        "factor_set_parent_version": factor_set["parent_version"],
        "factor_set_file_sha256": factor_set["file_sha256"],
        "factor_set_content_sha256": factor_set["content_sha256"],
        "candidate_count": len(rows),
        "candidates": rows,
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
        + pl.when(ep_non_null)
        .then(ep_weight * pl.col("_r657_rank_ep_raw"))
        .otherwise(0.0)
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
        den = den + pl.when(candidate_valid).then(
            pl.lit(float(candidate_weight))
        ).otherwise(0.0)
    return (
        pl.when(den > 0.0)
        .then(num / den * 100.0)
        .otherwise(pl.lit(float("nan")))
    )


def _available_blend_expr(columns: Sequence[str]) -> pl.Expr:
    valid = [pl.col(column).is_not_null() & pl.col(column).is_finite() for column in columns]
    count = pl.sum_horizontal([item.cast(pl.Int8) for item in valid])
    total = pl.sum_horizontal(
        [
            pl.when(item).then(pl.col(column)).otherwise(0.0)
            for item, column in zip(valid, columns, strict=True)
        ]
    )
    return (
        pl.when(count > 0)
        .then(total / count.cast(pl.Float64))
        .otherwise(None)
    )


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
        raise RuntimeError(f"R663 base panel missing columns: {missing}")
    for spec in CANDIDATES.values():
        if spec["factor_id"] not in panel.columns:
            raise RuntimeError(f"R663 factor panel missing candidate: {spec['factor_id']}")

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
        _available_blend_expr(
            [RANK_FIELDS[key]["raw"] for key in CANDIDATES]
        ).alias(BLEND_RANK_FIELD),
        pl.sum_horizontal(
            [
                pl.col(RANK_FIELDS[key]["raw"]).is_not_null().cast(pl.Int8)
                for key in CANDIDATES
            ]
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
        (pl.col(BASE_SCORE_CHECK_FIELD) - pl.col(SCORE_FIELDS[BASE_VARIANT]))
        .abs()
        .max()
    ).item()
    if diff is None or not math.isfinite(float(diff)) or float(diff) > 1e-9:
        raise RuntimeError(f"R663 base score reconstruction mismatch: {diff}")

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
            raise RuntimeError(f"R663 unknown variant kind: {spec}")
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
                raise RuntimeError(f"R663C score diagnostics empty window: {variant}:{window}")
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
            base_weight_actual[covered] = base_den[covered] / (
                base_den[covered] + candidate_weight
            )
            finite_score = np.isfinite(score)
            per_window[window] = {
                "rows": int(frame.height),
                "score_coverage": round(float(finite_score.sum()) / frame.height, 6),
                "candidate_coverage": (
                    0.0
                    if variant == BASE_VARIANT
                    else round(float(available.sum()) / frame.height, 6)
                ),
                "mean_effective_candidate_count": round(
                    float(effective_count.mean()), 6
                ),
                "mean_effective_candidate_weight": round(
                    float(candidate_weight_actual.mean()), 6
                ),
                "mean_base_weight": round(float(base_weight_actual.mean()), 6),
                "mean_effective_candidate_count_when_covered": (
                    round(float(effective_count[covered].mean()), 6)
                    if covered.any()
                    else None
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
        "full_window": {
            variant: rows[variant]["full"] for variant in VARIANT_ORDER
        },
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
        prepared = p5._extend_prepared_with_panel(
            base_prepared, panel, list(NEW_SCORE_FIELDS)
        )
        preview = r630._prepared_preview(prepared)
        base_preview = r630._prepared_preview(base_prepared)
        for key in ("symbols", "dates", "rows", "close_sha256", "symbols_sha256", "dates_sha256"):
            if preview.get(key) != base_preview.get(key):
                raise RuntimeError(f"R663C prepared {window} changed {key}")
        for field in fields:
            if field not in prepared.market_data.fields:
                raise RuntimeError(f"R663C prepared {window} missing score field: {field}")
        base_field = SCORE_FIELDS[BASE_VARIANT]
        if r630.array_digest(prepared.market_data.fields[base_field]) != r630.array_digest(
            base_prepared.market_data.fields[base_field]
        ):
            raise RuntimeError(f"R663C prepared {window} baseline score digest changed")
        prepared_by_window[window] = prepared
        prepared_matrix[window] = preview
        score_binding[window] = {
            field: r630.array_digest(prepared.market_data.fields[field])
            for field in fields
        }
    return prepared_by_window, prepared_matrix, score_binding


def _verify_candidate_coverage(panel: pl.DataFrame, diagnostics: dict[str, Any]) -> dict[str, Any]:
    coverage = diagnostics["candidate_coverage_full"]
    out: dict[str, Any] = {}
    for key, spec in CANDIDATES.items():
        raw = float(coverage[key]["raw"])
        residual = float(coverage[key]["residual"])
        expected = float(spec["coverage_full"])
        if abs(raw - expected) > 1e-6 or abs(residual - expected) > 1e-6:
            raise RuntimeError(
                f"R663C candidate coverage mismatch: {key} raw={raw} residual={residual} expected={expected}"
            )
        out[key] = {
            "coverage_full": expected,
            "raw_coverage_full": raw,
            "residual_coverage_full": residual,
            "coverage_limited": bool(spec["coverage_limited"]),
        }
    full = diagnostics["full_window"]
    for variant in VARIANT_ORDER:
        if float(full[variant]["score_coverage"]) < 0.99:
            raise RuntimeError(f"R663C score coverage too low: {variant}")
    blend_coverage = float(full["blend_raw_w0p10"]["candidate_coverage"])
    if blend_coverage < 0.99:
        raise RuntimeError(f"R663 blend candidate coverage too low: {blend_coverage}")
    return out


def _load_prepared(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or _project_root())
    base, source = _load_base_binding(root)
    r661a = _verify_r661a(root)
    factor_set = _verify_factor_set(root)
    candidate_binding = _candidate_binding(root)
    factor_panel, factor_panel_evidence = _r661a()._build_r661_factor_panel(
        root, cutoff=CUTOFF
    )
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
        raise RuntimeError("R663C candidate join changed panel row count")
    panel, materialization = _materialize_candidate_scores(joined)
    prepared_by_window, prepared_matrix, score_binding = _extend_prepared(base, panel)
    coverage = _verify_candidate_coverage(panel, materialization["score_diagnostics"])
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
        "predecessor_binding": _verify_predecessor_binding(root),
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
        "predecessor": _verify_predecessor_binding(root),
        "factor_set": {
            "path": loaded["factor_set"]["path"],
            "file_sha256": loaded["factor_set"]["file_sha256"],
            "content_sha256": loaded["factor_set"]["content_sha256"],
            "version": loaded["factor_set"]["version"],
        },
        "coverage": loaded["candidate_coverage"],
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
                f"R663C input hash conflict for shared key {key}: "
                f"{base[key]} != {r661a[key]}"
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
            "r663_factor_set_file_sha256": loaded["factor_set"]["file_sha256"],
            "r663_factor_set_content_sha256": loaded["factor_set"]["content_sha256"],
            "r663_candidate_binding_sha256": canonical_sha256(loaded["candidate_binding"]),
            "r663_score_binding_sha256": loaded["score_fingerprint"],
            "r663_score_diagnostics_sha256": canonical_sha256(loaded["score_diagnostics"]),
            "r663_run_plan_sha256": canonical_sha256(run_plan()),
            "r663_variant_specs_sha256": canonical_sha256(list(variant_specs())),
            "r662r5_result_sha256": R662R5_RESULT_SHA256,
            "r663_predecessor_preregistration_sha256": R663_PREDECESSOR_PREREGISTRATION_SHA256,
            "r663_predecessor_runner_sha256": R663_PREDECESSOR_RUNNER_SHA256,
            "r663_candidate_audit_sha256": R663_CANDIDATE_AUDIT_SHA256,
            "r663_prior_negative_audit_sha256": R663_PRIOR_NEGATIVE_AUDIT_SHA256,
            "r579_result_sha256": verify_sidecar(paths["r579_result"]),
            "r634a_result_sha256": verify_sidecar(paths["r634a_result"]),
            "r575_result_sha256": verify_sidecar(paths["r575_result"]),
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
    recovery = _load_recovery_binding(root)
    input_hashes.update({
        "r663a_preregistration_sha256": recovery["predecessor_preregistration_sha256"],
        "r663a_attempt_sha256": recovery["predecessor_attempt_sha256"],
        "r663a_manifest_set_sha256": recovery["manifest_set_sha256"],
    })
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
            "original_design_run_budget": design["run_budget"],
            "recovery_run_budget": dict(RECOVERY_RUN_BUDGET),
            "recovery_binding": _load_recovery_binding(root),
            "run_budget_semantics": {
                "parameters_run_budget": "original_design_only",
                "recovery_execution_budget": "recovery_run_budget",
                "new_formal_run_count": 0,
            },
            "portfolio_binding_required": True,
            "universe": source["universe"],
            "known_limits": known_limits(),
            "snapshot_binding": source["snapshot_binding"],
            "prepared_matrix_binding": {
                "measured_before_any_return_run": False,
                "measurement_role": "recovery_replay_only_no_new_formal_run",
                "windows": loaded["prepared_matrix"],
                "score_binding": loaded["score_binding"],
                "score_fingerprint": loaded["score_fingerprint"],
            },
            "runtime_code_binding": {
                "measured_before_any_return_run": False,
                "measurement_role": "recovery_replay_only_no_new_formal_run",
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
                "recovery_semantics": {
                    "source_research_id": "R662R5",
                    "result_sha256": R662R5_RESULT_SHA256,
                    "new_formal_run_count": 0,
                    "replayed_evidence_run_count": 96,
                    "inherits_recovery_budget": False,
                },
            },
            "input_hash_comparison": input_hash_comparison,
            "predecessor_binding": loaded["predecessor_binding"],
            "prior_negative_binding": {
                "registry": list(PRIOR_NEGATIVE_EXCLUSIONS),
                "candidate_audit_sha256": R663_CANDIDATE_AUDIT_SHA256,
                "prior_negative_audit_sha256": R663_PRIOR_NEGATIVE_AUDIT_SHA256,
                "r662r5_result_sha256": R662R5_RESULT_SHA256,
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
            "recovery replays 84 original candidate and 12 base manifests; zero new formal runs",
            "base p10/c3 manifests are hash-valid with saved/passed formal evidence",
            "base curves replay deterministically with curve SHA, stats and trade count exact",
            "candidate directions are volume low, beta asymmetry low, holder events low",
            "source zeros remain valid; null and non-finite candidate values are never zero-filled",
            "single-axis overlays use 0.05 and the available-candidate raw blend uses total weight 0.10",
            "R662 margin, industry, inventory and blend axes remain excluded",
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
    if paths["prereg"].exists() or paths["prereg"].with_name(
        paths["prereg"].name + ".sha256"
    ).exists():
        raise FileExistsError(f"R663C preregistration already exists: {paths['prereg']}")
    payload = _preregistration_payload(root)
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode(
        "utf-8"
    )
    _write_immutable(paths["prereg"], raw)
    return paths["prereg"]


def _verify_binding(root: Path | None = None, *, with_prepared: bool = False) -> dict[str, Any]:
    root = Path(root or _project_root())
    paths = _research_paths(root)
    prereg = ResearchPreregistration.model_validate_json(paths["prereg"].read_bytes())
    prereg_hash = verify_sidecar(paths["prereg"])
    if prereg.research_id != RESEARCH_ID or prereg.research_type != RESEARCH_TYPE:
        raise RuntimeError("R663C preregistration identity mismatch")
    if prereg.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R663 runner hash no longer matches preregistration")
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
    }
    for key, (actual, expected) in design_checks.items():
        if actual != expected:
            raise RuntimeError(f"R663C preregistration {key} changed")
    source = _r659a().source_binding(root)
    if prereg.parameters.get("reuse_binding", {}).get(
        "manifest_set_sha256"
    ) != canonical_sha256(source["manifest_records"]):
        raise RuntimeError("R663 reuse manifest binding mismatch")
    for key in ("kline_daily_enriched_full", "runtime_code_sha256"):
        if prereg.input_hashes.get(key) != source["input_hashes"].get(key):
            raise RuntimeError(f"R663C input binding changed: {key}")
    for window in ALL_WINDOWS:
        key = f"kline_daily_enriched_window_{window}"
        if prereg.input_hashes.get(key) != source["input_hashes"].get(key):
            raise RuntimeError(f"R663C input binding changed: {key}")
    recovery = _load_recovery_binding(root)
    if prereg.parameters.get("recovery_binding") != recovery:
        raise RuntimeError("R663C recovery binding mismatch")
    if prereg.parameters.get("recovery_run_budget") != RECOVERY_RUN_BUDGET:
        raise RuntimeError("R663C recovery run budget changed")
    result: dict[str, Any] = {
        "preregistration_sha256": prereg_hash,
        "preregistration": prereg,
        "source_binding": source,
        "recovery": recovery,
    }
    if with_prepared:
        loaded = _load_prepared(root)
        expected_input_hashes, expected_input_comparison = _merge_bound_input_hashes(
            source["input_hashes"], _r661a()._input_hashes(root)
        )
        for key, expected in expected_input_hashes.items():
            if prereg.input_hashes.get(key) != expected:
                raise RuntimeError(f"R663C namespaced input hash mismatch: {key}")
        if prereg.parameters.get("input_hash_comparison") != expected_input_comparison:
            raise RuntimeError("R663C input hash comparison disclosure changed")
        if prereg.parameters.get("predecessor_binding") != loaded["predecessor_binding"]:
            raise RuntimeError("R663 predecessor binding changed")
        predecessor_prereg = ResearchPreregistration.model_validate_json(
            paths["r663a_prereg"].read_bytes()
        )
        original_score = predecessor_prereg.parameters["prepared_matrix_binding"]
        if (
            loaded["score_binding"] != original_score["score_binding"]
            or loaded["score_fingerprint"] != original_score["score_fingerprint"]
            or recovery.get("score_binding") != original_score["score_binding"]
            or recovery.get("score_fingerprint") != original_score["score_fingerprint"]
        ):
            raise RuntimeError("R663C predecessor score arrays changed")
        for key, expected in {
            "r663_predecessor_preregistration_sha256": R663_PREDECESSOR_PREREGISTRATION_SHA256,
            "r663_predecessor_runner_sha256": R663_PREDECESSOR_RUNNER_SHA256,
        }.items():
            if prereg.input_hashes.get(key) != expected:
                raise RuntimeError(f"R663 predecessor input hash mismatch: {key}")
        if loaded["prepared_matrix"] != prereg.parameters["prepared_matrix_binding"]["windows"]:
            raise RuntimeError("R663C prepared matrix binding mismatch")
        if loaded["score_binding"] != prereg.parameters["prepared_matrix_binding"]["score_binding"]:
            raise RuntimeError("R663C score binding mismatch")
        if loaded["score_fingerprint"] != prereg.parameters["prepared_matrix_binding"].get(
            "score_fingerprint"
        ):
            raise RuntimeError("R663C score fingerprint mismatch")
        if prereg.parameters.get("candidate_factor_binding") != loaded["candidate_binding"]:
            raise RuntimeError("R663C candidate binding mismatch")
        expected_hashes = {
            "r661a_result_sha256": loaded["r661a"]["result_sha256"],
            "r661a_preregistration_sha256": loaded["r661a"]["preregistration_sha256"],
            "r663_factor_set_file_sha256": loaded["factor_set"]["file_sha256"],
            "r663_factor_set_content_sha256": loaded["factor_set"]["content_sha256"],
            "r663_candidate_binding_sha256": canonical_sha256(loaded["candidate_binding"]),
            "r663_score_binding_sha256": loaded["score_fingerprint"],
            "r663_score_diagnostics_sha256": canonical_sha256(loaded["score_diagnostics"]),
            "r662r5_result_sha256": R662R5_RESULT_SHA256,
            "r663_candidate_audit_sha256": R663_CANDIDATE_AUDIT_SHA256,
            "r663_prior_negative_audit_sha256": R663_PRIOR_NEGATIVE_AUDIT_SHA256,
            "r579_result_sha256": CANDIDATES["volume"]["prior_negative_knowledge"]["sha256"],
            "r634a_result_sha256": CANDIDATES["beta_asymmetry"]["prior_negative_knowledge"]["sha256"],
            "r575_result_sha256": CANDIDATES["holder_events"]["prior_negative_knowledge"]["sha256"],
        }
        for key, expected in expected_hashes.items():
            if prereg.input_hashes.get(key) != expected:
                raise RuntimeError(f"R663C input hash mismatch: {key}")
        result["prepared"] = loaded
    return result


def preflight(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or _project_root())
    binding = _verify_binding(root, with_prepared=True)
    recovery = binding["recovery"]
    loaded = binding["prepared"]
    checks = {
        "preregistration_sidecar": len(binding["preregistration_sha256"]) == 64,
        "recovery_binding_exact": recovery["unique_manifest_count"] == 96,
        "recovery_new_formal_zero": recovery["new_formal_run_count"] == 0,
        "seven_prepared_windows": set(loaded["prepared_by_window"]) == set(ALL_WINDOWS),
        "eight_variants": len(variant_specs()) == 8,
        "new_84_reuse_12_total_96": run_plan()["counts"]
        == {
            "new": 84,
            "reuse": 12,
            "total": 96,
            "per_variant": {variant: 12 for variant in VARIANT_ORDER},
        },
        "candidate_directions": {
            key: spec["direction"] for key, spec in CANDIDATES.items()
        }
        == {"volume": "low", "beta_asymmetry": "low", "holder_events": "low"},
        "prior_negative_axes_excluded": set(
            row["axis"] for row in PRIOR_NEGATIVE_EXCLUSIONS
        ).isdisjoint(spec["axis"] for spec in CANDIDATES.values()),
        "all_candidate_coverage_complete": all(
            item["coverage_full"] >= 0.99
            for item in loaded["candidate_coverage"].values()
        ),
        "base_score_reconstruction": loaded["materialization"][
            "base_score_reconstruction_max_abs_diff"
        ]
        <= 1e-9,
        "all_score_fields_present": all(
            field in loaded["prepared_by_window"]["full"].market_data.fields
            for field in SCORE_FIELDS.values()
        ),
        "score_fingerprint": len(loaded["score_fingerprint"]) == 64,
        "factor_set_watch_only": all(
            member.get("membership_status") == "watch"
            and member.get("research_only") is True
            for member in loaded["factor_set"]["members"].values()
            if member.get("factor_id") in {spec["factor_id"] for spec in CANDIDATES.values()}
        ),
        "no_active_version": output_policy()["active_version"] is None,
        "standard_validation_declared": standard_validation_declaration()["parameter_mc"][
            "status"
        ]
        == "fixed_frozen",
        "no_winner_contract_declared": scientific_design()["validation_policy"][
            "status_when_no_winner"
        ]
        == "not_run",
    }
    failed = [key for key, value in checks.items() if not value]
    if failed:
        raise RuntimeError(f"R663C preflight failed: {failed}")
    return {
        "research_id": RESEARCH_ID,
        "status": "pass",
        "preregistration_sha256": binding["preregistration_sha256"],
        "checks": checks,
        "original_design_counts": run_plan()["counts"],
        "recovery_run_budget": dict(RECOVERY_RUN_BUDGET),
        "candidates": loaded["candidate_binding"],
        "candidate_coverage": loaded["candidate_coverage"],
        "score_diagnostics": loaded["score_diagnostics"],
        "score_fingerprint": loaded["score_fingerprint"],
        "factor_set": {
            "path": loaded["factor_set"]["path"],
            "file_sha256": loaded["factor_set"]["file_sha256"],
            "content_sha256": loaded["factor_set"]["content_sha256"],
        },
        "output_policy": output_policy(),
    }



def _validate_base_sample_result(
    *,
    source: dict[str, Any],
    metrics: dict[str, Any],
    stats: dict[str, Any],
    trade_count: int,
    prepared_signature_match: bool,
) -> dict[str, Any]:
    expected_curve = source.get("curve_sha256")
    if expected_curve is None:
        expected_curve = (source.get("metrics") or {}).get("comparison", {}).get(
            "curve_sha256"
        )
    actual_curve = (metrics.get("comparison") or {}).get("curve_sha256")
    expected_trade_count = source.get("trade_count")
    checks = {
        "prepared_signature_match": bool(prepared_signature_match),
        "curve_sha_match": actual_curve == expected_curve,
        "stats_match": stats == source.get("stats"),
        "trade_count_match": (
            expected_trade_count is not None
            and int(trade_count) == int(expected_trade_count)
        ),
    }
    if not all(checks.values()):
        raise RuntimeError(f"R663C sample replay mismatch: {checks}")
    return {
        "status": "pass",
        "checks": checks,
        "curve_sha256": actual_curve,
        "trade_count": int(trade_count),
        "formal_evidence_saved": False,
        "result_published": False,
        "manifest_created": False,
    }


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
        raise RuntimeError(f"R663C sample source is unavailable: {sample_key}")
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
    prepared_signature_match = prepared.signature == service._matrix_prepare_signature(
        config
    )
    result = service.run(
        config,
        prepared=prepared,
        result_policy=BacktestResultPolicy(include_monte_carlo=False),
    )
    if result.error:
        raise RuntimeError(f"R663C sample replay error: {result.error}")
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
    equal_weight = _r644()._r554()._load_equal_weight_returns(
        binding["candidate_panel"]
    )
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
        prepared_signature_match=prepared_signature_match,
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


def _run_execution_sequence(
    binding: dict[str, Any],
    *,
    preflight_fn: Any,
    sample_fn: Any,
    replay_fn: Any,
    formal_fn: Any,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]:
    preflight_result = preflight_fn()
    sample_result = sample_fn()
    if not isinstance(preflight_result, dict) or preflight_result.get("status") != "pass":
        raise RuntimeError("R663C run requires a passing preflight")
    if (
        not isinstance(sample_result, dict)
        or sample_result.get("status") != "pass"
        or sample_result.get("formal_evidence_saved") is not False
    ):
        raise RuntimeError("R663C run requires a passing non-evidence base sample")
    replayed = replay_fn(binding)
    formal = formal_fn(binding)
    return preflight_result, sample_result, replayed, formal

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
        raise ValueError(f"R663C score field outside frozen set: {score_field}")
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
        raise RuntimeError(f"R663C:{label}: formal evidence missing")
    if (
        formal.get("persistence") != "saved"
        or formal.get("lookahead") != "passed"
        or formal.get("execution_timing") != "passed"
    ):
        raise RuntimeError(f"R663C:{label}: formal evidence failed")
    if not _RUN_ID_RE.fullmatch(str(formal.get("run_id") or "")):
        raise RuntimeError(f"R663C:{label}: formal run_id invalid")
    if not re.fullmatch(r"[0-9a-f]{64}", str(formal.get("manifest_sha256") or "")):
        raise RuntimeError(f"R663C:{label}: formal manifest hash invalid")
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
        raise RuntimeError(f"R663C:{label}: unknown cost label {cost}")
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
            config.get("position_policy") is None
            and config.get("position_policy_params") is None
        ),
        "score_direction_high": directions.get(
            "r652a_cash_quality_residual_w0p25_score" if variant == BASE_VARIANT else spec["score_field"]
        ) == "high",
        "score_weight_one": params.get("scoring") == {
            "r652a_cash_quality_residual_w0p25_score" if variant == BASE_VARIANT else spec["score_field"]: 1.0
        },
        **{
            field: _float_matches(config.get(field), expected)
            for field, expected in cost_profile.items()
        },
    }
    if not all(checks.values()):
        raise RuntimeError(f"R663C:{label}: execution manifest gate failed: {checks}")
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
        raise RuntimeError(f"R663C:{spec['variant']}:{window}:{cost}: manifest missing")
    manifest_sha = sha256(manifest_file)
    if manifest_sha != formal.get("manifest_sha256"):
        raise RuntimeError(f"R663C:{spec['variant']}:{window}:{cost}: manifest hash invalid")
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    if manifest.get("run_id") != formal.get("run_id"):
        raise RuntimeError(f"R663C:{spec['variant']}:{window}:{cost}: run id mismatch")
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
            f"R663C:{spec['variant']}:{window}:{cost}: manifest formal status invalid"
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
        label = f"r663b_nonevidence_replay_base_{window}_{cost}"
        print(f"R663C: replaying {label}", flush=True)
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
        config = _r659a()._build_replay_config(
            binding,
            binding["prepared_by_window"][window],
            start=start,
            end=end,
            cost=cost,
            max_positions=BASE_MAX_POSITIONS,
            industry_cap=BASE_INDUSTRY_CAP,
        )
        result = service.run(
            config,
            prepared=binding["prepared_by_window"][window],
            result_policy=BacktestResultPolicy(include_monte_carlo=False),
        )
        if result.error:
            raise RuntimeError(f"R663C replay error: {label}: {result.error}")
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
            "source": "published_R659A_base_deterministic_replay",
        }
        metrics = r630._run_metrics(run, hs300, equal_weight)
        expected_curve = source["metrics"]["comparison"]["curve_sha256"]
        curve_sha = metrics["comparison"]["curve_sha256"]
        checks = {
            "curve_sha_match": curve_sha == expected_curve,
            "stats_match": stats == source["stats"],
            "trade_count_match": len(trades) == int(source["trade_count"]),
        }
        if not all(checks.values()):
            raise RuntimeError(f"R663C replay mismatch: {key}: {checks}")
        run["metrics"] = metrics
        run["replay_checks"] = {
            **checks,
            "expected_curve_sha256": expected_curve,
            "actual_curve_sha256": curve_sha,
        }
        replayed[f"{BASE_VARIANT}|{window}|{cost}"] = run
    if len(replayed) != 12:
        raise RuntimeError(f"R663C base replay count changed: {len(replayed)}")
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
            label = f"r663b_{variant}_{fold['id']}_2x"
            print(f"R663C: running {label}", flush=True)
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
                label = f"r663b_{variant}_{window}_{cost}"
                print(f"R663C: running {label}", flush=True)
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
        raise RuntimeError(f"R663C new formal run count changed: {len(runs)}")
    return runs


def _curve_returns(run: dict[str, Any]) -> dict[str, float]:
    return _r644()._r554()._curve_returns(run["curve"])


def _aggregate_fold_point(
    variant: str, all_runs: dict[str, dict[str, Any]]
) -> dict[str, Any]:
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
    fold_excess_annual = {
        fold["id"]: float(fold_rows[fold["id"]]["metrics"]["excess_hs300_annual"])
        for fold in FOLDS
    }
    fold_excess_sharpe = {
        fold["id"]: float(fold_rows[fold["id"]]["metrics"]["excess_sharpe"])
        for fold in FOLDS
    }
    total_strategy = (
        math.prod(
            1.0 + float(fold_rows[fold["id"]]["stats"]["total_return"])
            for fold in FOLDS
        )
        - 1.0
    )
    total_hs300 = (
        math.prod(
            1.0 + float(fold_rows[fold["id"]]["metrics"]["comparison"]["hs300_return"])
            for fold in FOLDS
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
        "fold_excess_hs300_annual": fold_excess_annual,
        "fold_excess_sharpe": fold_excess_sharpe,
        "min_excess_sharpe": min(fold_excess_sharpe.values()),
        "mean_excess_sharpe": sum(fold_excess_sharpe.values()) / len(FOLDS),
        "mean_excess_hs300_annual": sum(fold_excess_annual.values()) / len(FOLDS),
        "total_strategy_return": total_strategy,
        "total_hs300_return": total_hs300,
        "total_excess_hs300": total_strategy - total_hs300,
        "worst_fold_max_drawdown": min(
            float(fold_rows[fold["id"]]["stats"]["max_drawdown"]) for fold in FOLDS
        ),
        "trade_count": sum(
            int(fold_rows[fold["id"]]["trade_count"]) for fold in FOLDS
        ),
        "fold_rows": fold_rows,
    }


def _aligned_daily_return_difference(
    candidate: dict[str, Any], base: dict[str, Any]
) -> np.ndarray:
    candidate_returns = _curve_returns(candidate)
    base_returns = _curve_returns(base)
    days = sorted(set(candidate_returns).intersection(base_returns))
    if not days:
        raise RuntimeError("R663C incremental selection has no aligned return days")
    return np.asarray(
        [
            float(candidate_returns[day]) - float(base_returns[day])
            for day in days
        ],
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
        delta_total = float(run["stats"]["total_return"]) - float(
            base_run["stats"]["total_return"]
        )
        incremental_sharpe = _incremental_sharpe(
            _aligned_daily_return_difference(run, base_run)
        )
        fold_delta_excess[fold["id"]] = round(delta_excess, 10)
        fold_delta_total_return[fold["id"]] = round(delta_total, 10)
        fold_incremental_sharpe[fold["id"]] = (
            round(incremental_sharpe, 10)
            if incremental_sharpe is not None
            else None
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
                round(incremental_sharpe, 10)
                if incremental_sharpe is not None
                else None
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
            1.0 + float(fold_rows[fold["id"]]["candidate_stats"]["total_return"])
            for fold in FOLDS
        )
        - 1.0
    )
    compounded_base = (
        math.prod(
            1.0 + float(fold_rows[fold["id"]]["base_stats"]["total_return"])
            for fold in FOLDS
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
        "compounded_incremental_return": round(
            compounded_candidate - compounded_base, 10
        ),
        "worst_fold_max_drawdown": min(
            float(fold_rows[fold["id"]]["candidate_stats"]["max_drawdown"])
            for fold in FOLDS
        ),
        "trade_count": sum(
            int(fold_rows[fold["id"]]["candidate_trade_count"]) for fold in FOLDS
        ),
        "base_trade_count": sum(
            int(fold_rows[fold["id"]]["base_trade_count"]) for fold in FOLDS
        ),
        "fold_rows": fold_rows,
    }


def _selection_rank_value(value: Any) -> float:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else -1e9


def _select_incremental_three_fold(points: list[dict[str, Any]]) -> dict[str, Any]:
    if any(point.get("parameter") == BASE_VARIANT for point in points):
        raise RuntimeError("R663C base variant must not enter winner selection")
    if not points:
        raise RuntimeError("R663C selection requires at least one frontier point")
    params = [str(point["parameter"]) for point in points]
    if len(params) != len(set(params)):
        raise RuntimeError("R663C duplicate selection parameter")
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
            raise RuntimeError("R663C selection point must contain f1/f2/f3")
        for fold in FOLDS:
            value = folds[fold["id"]]
            if value is None or not math.isfinite(float(value)):
                raise RuntimeError(
                    f"R663C selection point has non-finite fold_incremental_excess_annual.{fold['id']}"
                )
        for field in (
            "fold_incremental_total_return",
            "fold_incremental_sharpe",
            *numeric_fields,
        ):
            values = point.get(field)
            if isinstance(values, dict):
                if set(values) != {fold["id"] for fold in FOLDS}:
                    raise RuntimeError(f"R663C selection point missing {field} folds")
                iterable = values.values()
            else:
                iterable = (values,)
            for value in iterable:
                if value is not None and not math.isfinite(float(value)):
                    raise RuntimeError(f"R663C selection point has non-finite {field}")
    transformed = [
        {
            **point,
            "delta_f1": point["fold_incremental_excess_annual"]["f1"],
            "delta_f2": point["fold_incremental_excess_annual"]["f2"],
            "delta_f3": point["fold_incremental_excess_annual"]["f3"],
        }
        for point in points
    ]
    frontier = set(
        _r652a()._pareto_frontier(
            transformed, ("delta_f1", "delta_f2", "delta_f3")
        )
    )
    frontier_points = [point for point in points if point["parameter"] in frontier]
    if not frontier_points:
        raise RuntimeError("R663C no three-fold incremental excess Pareto candidate")

    eligible_points: list[dict[str, Any]] = []
    for point in points:
        folds = point["fold_incremental_excess_annual"]
        mean_incremental_excess = sum(float(folds[fold["id"]]) for fold in FOLDS) / len(
            FOLDS
        )
        min_incremental_sharpe = point.get("min_incremental_sharpe")
        compounded = point.get("compounded_incremental_return")
        checks = {
            "positive_mean_incremental_excess": mean_incremental_excess > 0.0,
            "positive_compounded_incremental_return": (
                compounded is not None and float(compounded) > 0.0
            ),
            "positive_min_incremental_sharpe": (
                min_incremental_sharpe is not None
                and math.isfinite(float(min_incremental_sharpe))
                and float(min_incremental_sharpe) > 0.0
            ),
        }
        point["mean_incremental_excess_annual"] = round(mean_incremental_excess, 10)
        point["eligibility_checks"] = checks
        reasons = [reason for reason, passed in checks.items() if not passed]
        point["exclusion_reasons"] = reasons
        point["three_fold_incremental_excess_pareto_member"] = (
            point["parameter"] in frontier
        )
        point["selection_eligible"] = (
            point["parameter"] in frontier and not reasons
        )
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
                "mean_incremental_excess_annual": point[
                    "mean_incremental_excess_annual"
                ],
                "total_incremental_return": point["total_incremental_return"],
                "compounded_incremental_return": point[
                    "compounded_incremental_return"
                ],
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
    points = [
        _aggregate_incremental_fold_point(variant, all_runs)
        for variant in NEW_VARIANTS
    ]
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
        point["bh_significant_q_le_0p20"] = (
            q_value is not None and float(q_value) <= 0.20
        )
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
    base_excess = float(
        all_runs[f"{BASE_VARIANT}|validation|2x"]["metrics"]["excess_hs300_annual"]
    )
    for label, value in (
        ("selected_validation_excess", selected_excess),
        ("base_validation_excess", base_excess),
    ):
        if not math.isfinite(value):
            raise RuntimeError(f"R663C validation confirmation has non-finite {label}")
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


def selection_gate(
    selection: dict[str, Any], validation: dict[str, Any]
) -> dict[str, Any]:
    selected = selection.get("selected_variant")
    no_winner = selected is None
    status = validation.get("status")
    if no_winner and status != "not_run":
        raise RuntimeError("R663C no-winner selection must not run validation confirmation")
    if not no_winner and status != "run":
        raise RuntimeError("R663C winner selection requires validation confirmation")
    return {
        "selected_variant": selected,
        "selection_completed": True,
        "no_winner": no_winner,
        "no_winner_reason": selection.get("no_winner_reason"),
        "validation_confirmation_status": status,
        "validation_confirmed": bool(validation.get("validation_confirmed")),
        "not_run_as_confirmation": bool(
            validation.get("not_run_as_confirmation")
        ),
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
    profile = _r658().build_profile(
        replay, benchmark_returns=hs300, industry_by_symbol=industries
    )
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
        "unrecovered_episode_count": sum(
            1 for row in episodes if not bool(row.get("recovered"))
        ),
        "monthly": monthly,
        "monthly_count": len(monthly),
        "monthly_positive_count": sum(
            1 for row in monthly if float(row["strategy_return"]) > 0.0
        ),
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
                    float(full[cost]["annualized_return"])
                    - float(full["2x"]["annualized_return"]),
                    10,
                ),
                "delta_annualized_excess_vs_2x": round(
                    float(full[cost]["annualized_excess"])
                    - float(full["2x"]["annualized_excess"]),
                    10,
                ),
                "delta_max_drawdown_vs_2x": round(
                    float(full[cost]["max_drawdown"])
                    - float(full["2x"]["max_drawdown"]),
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


def standard_validation_analysis(
    all_runs: dict[str, dict[str, Any]],
    selection: dict[str, Any],
    validation: dict[str, Any],
) -> dict[str, Any]:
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
                    seed=66300 + index,
                )
                for index, window in enumerate(OUTER_WINDOWS, start=1)
            },
        }
    points = []
    for variant in VARIANT_ORDER:
        fold_stats = [all_runs[f"{variant}|{fold['id']}|2x"]["stats"] for fold in FOLDS]
        fold_metrics = [
            all_runs[f"{variant}|{fold['id']}|2x"]["metrics"] for fold in FOLDS
        ]
        def cost_view(current_variant: str, window: str, cost: str) -> dict[str, Any]:
            return _cost_view(all_runs[f"{current_variant}|{window}|{cost}"], cost=cost)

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
                        "annual_return": sum(
                            float(stats["annual_return"]) for stats in fold_stats
                        )
                        / len(FOLDS),
                        "max_drawdown": min(
                            float(stats["max_drawdown"]) for stats in fold_stats
                        ),
                    },
                    "metrics": {
                        "excess_hs300_annual": sum(
                            float(metrics["excess_hs300_annual"])
                            for metrics in fold_metrics
                        )
                        / len(FOLDS),
                        "excess_sharpe": min(
                            float(metrics["excess_sharpe"]) for metrics in fold_metrics
                        ),
                    },
                    "trade_count": sum(
                        int(all_runs[f"{variant}|{fold['id']}|2x"]["trade_count"])
                        for fold in FOLDS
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
            "R663C uses one frozen eight-variant research grid; it is not a searchable "
            "parameter family. Train-only Pareto selection is reported separately."
        ),
        "selection_policy": "fixed_frozen_train_pareto_disclosed",
        "recent_used_for_selection": False,
        "grid_size": len(VARIANT_ORDER),
        "grid": points,
        "selected": selection.get("selected_point"),
        "constraints": {
            "selection_metric": (
                "train_internal_three_fold_incremental_excess_pareto_then_"
                "max_min_incremental_sharpe_vs_base"
            ),
            "validation_confirmed": bool(validation.get("validation_confirmed")),
            "validation_confirmation_status": str(validation.get("status")),
            "not_run_as_confirmation": bool(
                validation.get("not_run_as_confirmation")
            ),
            "validation_slot": "outer validation confirmation; no reselection",
            "recent_used_for_selection": False,
            "primary_rule_not_replaced": True,
        },
        "bootstrap": bootstrap,
        "artifacts": [],
    }
    receipt = build_standard_validation_receipt(
        standard_validation_declaration()["gbm"],
        parameter_mc,
        artifacts=[],
    )
    checked = check_standard_validation_constraints(
        receipt, research_type=RESEARCH_TYPE
    )
    if not checked["pass"]:
        raise RuntimeError(f"R663C standard validation failed: {checked['errors']}")
    return receipt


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
            performance.get("relative_to_base", {}).get(variant, {})
            .get("full", {})
            .get("2x", {})
        )
        relative_validation = (
            performance.get("relative_to_base", {}).get(variant, {})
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
                if isinstance(incremental_excess, (int, float))
                and float(incremental_excess) >= 0.0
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
                "full_2x_incremental_annualized_return": relative_full.get(
                    "annualized_return"
                ),
                "full_2x_incremental_annualized_excess": incremental_excess,
                "full_2x_incremental_excess_sharpe": incremental_sharpe,
                "validation_2x_incremental_annualized_excess": relative_validation.get(
                    "annualized_excess"
                ),
                "validation_2x_incremental_excess_sharpe": relative_validation.get(
                    "excess_sharpe"
                ),
                "full_2x_max_drawdown": profile["max_drawdown"],
                "full_2x_symbol_top1": profile["concentration"]["symbol"]["top1_share"],
                "full_2x_symbol_top5": profile["concentration"]["symbol"]["top5_share"],
                "full_2x_symbol_hhi": profile["concentration"]["symbol"]["hhi"],
                "full_2x_industry_top1": profile["concentration"]["industry"][
                    "top1_share"
                ],
                "full_2x_industry_hhi": profile["concentration"]["industry"]["hhi"],
                "full_2x_worst_drawdown_recovery_days": (
                    profile["worst_drawdown_episode"] or {}
                ).get("trading_days_to_recovery"),
                "score_coverage": full_score["score_coverage"],
                "candidate_coverage": full_score["candidate_coverage"],
                "mean_effective_candidate_count": full_score[
                    "mean_effective_candidate_count"
                ],
                "mean_effective_candidate_weight": full_score[
                    "mean_effective_candidate_weight"
                ],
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
        "# R663C 弱因子复用与增量验证诊断",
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
        f"- 恢复执行预算：新增正式 {metrics['recovery_run_budget']['new_formal_run_count']} 条；复用原候选 {metrics['recovery_run_budget']['reused_original_formal_run_count']} 条、base {metrics['recovery_run_budget']['reused_base_run_count']} 条；确定性 replay {metrics['recovery_run_budget']['replay_count']} 条。",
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
        "> 三个候选均来自 R661A `weak_diagnostic`；holder_events 的源零值表示无事件并原样保留，所有 null/NaN 保持缺失，不填零。raw blend 使用可用候选等权均值，总候选权重固定 0.10。",
        "",
        "## 全窗 2x 画像",
        "",
        "| 变体 | 年化收益 | 年化超额 | 相对基准年化差 | 相对基准 Sharpe | MDD | 超额 Sharpe | validation 超额 | 分数覆盖 | 平均有效候选权重 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in rows:
        validation_excess = (
            performance["profiles"][row["variant"]]["validation"]["2x"][
                "annualized_excess"
            ]
        )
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
    for attempt in range(10):
        try:
            return publish_research_artifacts(
                data_dir,
                preregistration_path=preregistration_path,
                result=result,
                markdown=markdown,
                operation="r663c_factor_reuse_recovery_published",
                attachments=attachments,
            )
        except FileLockUnavailableError:
            if attempt == 9:
                raise
            delay = min(30, 5 * (attempt + 1))
            print(
                f"R663C: ledger lock busy; retry {attempt + 2}/10 in {delay}s",
                file=sys.stderr,
                flush=True,
            )
            time.sleep(delay)
    raise RuntimeError("unreachable")


def _ensure_run_allowed(paths: dict[str, Path]) -> None:
    if paths["result"].exists() or paths["markdown"].exists():
        raise FileExistsError("R663C result already exists; refusing overwrite")
    if paths["attempt"].exists():
        raise RuntimeError(
            "R663C failed attempt already exists; recovery requires a new research id"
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
        raise FileExistsError(f"R663C attempt record already exists: {path}")
    payload = _attempt_payload(
        exc,
        preregistration_sha256=preregistration_sha256,
        runner_sha256=runner_sha256,
        run_plan_sha256=run_plan_sha256,
        observed_manifests=observed_manifests,
    )
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode(
        "utf-8"
    )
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
        paths["r663_candidate_audit"],
        paths["r663_prior_negative_audit"],
        paths["r663a_attempt"],
        paths["factor_set"],
        paths["r656a_result"],
    ]
    out: list[str] = []
    for path in values:
        digest = verify_sidecar(path)
        if digest not in out:
            out.append(digest)
    return out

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

    preflight_result = preflight(root)
    if preflight_result["status"] != "pass":
        raise RuntimeError("R663C recovery preflight did not pass")
    sample_result = {
        "status": "not_applicable_to_recovery",
        "formal_evidence_saved": False,
    }
    all_runs = _replay_recovery_grid(run_binding, binding["recovery"])
    if not all_replays_exact(all_runs):
        raise RuntimeError("R663C replay checks did not all pass")
    if len(all_runs) != 96:
        raise RuntimeError(f"R663C assembled evidence run count changed: {len(all_runs)}")

    hs300 = _r644()._r554()._load_hs300_returns(run_binding["service"])
    industries = run_binding["runtime_fixed"]["industries"]
    selection, selection_details = train_only_selection(all_runs)
    validation = validation_confirmation(selection, all_runs)
    performance = performance_analysis(all_runs, hs300, industries)
    standard_validation = standard_validation_analysis(all_runs, selection, validation)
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
    replays_exact = all_replays_exact(all_runs)
    gate_results = {
        "active_version": None,
        **RECOVERY_RUN_BUDGET,
        "reused_evidence_run_count": len(all_runs),
        "published_evidence_records": len(all_runs),
        "recovery_binding": binding["recovery"],
        "all_replays_exact": replays_exact,
        "original_summary_and_trade_count_checks": all(
            run["replay_checks"].get("stats_match") is True
            and run["replay_checks"].get("trade_count_match") is True
            for run in all_runs.values()
        ),
        "base_curve_sha_checks": all(
            run["replay_checks"].get("curve_sha_match") is True
            for key, run in all_runs.items()
            if key.startswith(f"{BASE_VARIANT}|")
        ),
        "preflight_status": preflight_result["status"],
        "sample_gate_status": sample_result["status"],
        "sample_formal_evidence_saved": sample_result[
            "formal_evidence_saved"
        ],
        "selection_policy": selection["selection_policy"],
        "return_pareto_frontier": selection["return_pareto_frontier"],
        "validation_confirmation": validation,
        **selection_gate(selection, validation),
        "disposition_status_counts": status_counts,
        "candidate_coverage": loaded["candidate_coverage"],
        "score_diagnostics": loaded["score_diagnostics"],
        "input_hash_comparison": binding["preregistration"].parameters.get(
            "input_hash_comparison"
        ),
        "standard_validation_status": standard_validation["parameter_mc"]["status"],
        "prior_negative_validation_role": "historical_negative_knowledge_not_confirmation",
        "research_gate_conclusion": (
            "diagnostic_only_no_train_winner_validation_not_run_grid_disclosed"
            if selection["selected_variant"] is None
            else "diagnostic_only_train_selected_validation_confirmation_disclosed"
        ),
    }
    negative = [
        "R662 margin/industry/inventory axes and the available-candidate blend remain excluded prior-negative knowledge.",
        "holder_events has 85.7595% source-zero rows; source zero means no event and is preserved, while null/NaN stays missing.",
        "raw blend renormalizes across available candidates; it is not a fixed three-factor equal blend.",
        "the base p10/c3 variant is a reference control and is excluded from incremental winner selection.",
        "validation and recent were already observed; their full grids are diagnostic disclosure only and are never used for confirmation when selected_variant=null.",
        "R662R5 original validation metrics remain historical negative knowledge and are not copied or reused as R663C confirmation evidence.",
        "a train frontier point must independently satisfy positive mean incremental excess, positive compounded incremental return, and positive min incremental Sharpe.",
        "no active version, orders, paper targets, or production enablement are produced.",
        "R663C recovers R663A saved manifests with zero new formal runs; original design budgets are not recovery execution counts.",
        "Nonfinite or absent report metrics remain null with unknown_reasons; they are not zero-filled or treated as selection evidence.",
    ]
    metrics = {
        "candidates": loaded["candidate_binding"],
        "score": score_contract(),
        "score_diagnostics": loaded["score_diagnostics"],
        "selection": selection,
        "selection_details": selection_details,
        "validation_confirmation": validation,
        "risk_return": performance,
        "dispositions": disposition_rows,
        "standard_validation": standard_validation,
        "original_design_run_budget": run_plan()["counts"],
        "recovery_run_budget": dict(RECOVERY_RUN_BUDGET),
        "run_budget_semantics": {"recovery_execution_budget": "recovery_run_budget", "original_design_not_execution": True},
        "recovery_binding": binding["recovery"],
        "runs": [
            _public_run(all_runs[key])
            for key in sorted(all_runs)
        ],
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
        attachments=[],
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
                    f"R663C failed; attempt record written to {paths['attempt']}",
                    file=sys.stderr,
                )
            except FileExistsError:
                print(
                    "R663C failed; existing immutable attempt record retained",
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
    parser.add_argument("--smoke-replay", action="store_true")
    parser.add_argument("--run", action="store_true")
    args = parser.parse_args()
    root = _project_root()
    paths = _research_paths(root)
    if args.dry_diagnostic:
        print(json.dumps(dry_diagnostic(root), ensure_ascii=False, indent=2, sort_keys=True, default=str))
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
        print(json.dumps(preflight(root), ensure_ascii=False, indent=2, sort_keys=True, default=str))
        return 0
    if args.sample_only or args.smoke_replay:
        recovery = _load_recovery_binding(root)
        record = next(row for row in recovery["manifest_records"] if row["kind"] == "new_formal")
        loaded = _load_prepared(root)
        binding = {**loaded, "root": root}
        run = _replay_saved_manifest(
            binding, record,
            _r644()._r554()._load_hs300_returns(loaded["service"]),
            _r644()._r554()._load_equal_weight_returns(loaded["candidate_panel"]),
        )
        print(json.dumps({"status": "pass", "key": record["key"], "run_id": run["run_id"], "replay_checks": run["replay_checks"], "new_formal_run_count": 0}, ensure_ascii=False, indent=2))
        return 0
    if not args.run:
        parser.error(
            "choose --dry-diagnostic, --design-check, --freeze-preregistration, "
            "--preflight, --sample-only, or --run"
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


# Recovery-only functions: no function below calls run_with_evidence or creates
# a new formal manifest. The predecessor's failed publication remains immutable.
def _load_recovery_binding(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or _project_root())
    paths = _research_paths(root)
    prereg_path = paths["r663a_prereg"]
    attempt_path = paths["r663a_attempt"]
    prereg_hash = verify_sidecar(prereg_path)
    attempt_hash = verify_sidecar(attempt_path)
    attempt = json.loads(attempt_path.read_text(encoding="utf-8"))
    predecessor = _load_module("research_r663a_factor_reuse")
    expected_identities = {
        "attempted_preregistration_sha256": "8c604fd0092b04648af6eb95c7058c44a8807c83a1b76e559455ecac353e91aa",
        "attempted_runner_sha256": "db7e3352beb1d8a224dd30ccf92a4c70c50a6471f794c0d369eda7eac4a2f888",
        "run_plan_sha256": "6b7e895356b1f3c34565b34d4ccac5954677a7a6c521fdd08fe7287bf54bbde2",
    }
    for key, expected in expected_identities.items():
        if attempt.get(key) != expected:
            raise RuntimeError(f"R663C predecessor identity mismatch: {key}")
    if attempt.get("status") != "attempt_1_failed_before_result_publication":
        raise RuntimeError("R663C predecessor failure status changed")
    predecessor_prereg = ResearchPreregistration.model_validate_json(prereg_path.read_bytes())
    original_score = predecessor_prereg.parameters["prepared_matrix_binding"]
    if attempt.get("run_plan_sha256") != canonical_sha256(predecessor.run_plan()):
        raise RuntimeError("R663C predecessor run plan mismatch")
    if attempt.get("research_id") != PREDECESSOR_RESEARCH_ID:
        raise RuntimeError("R663C predecessor attempt identity mismatch")
    if attempt.get("attempted_preregistration_sha256") != prereg_hash:
        raise RuntimeError("R663C predecessor preregistration hash mismatch")
    if attempt.get("impact", {}).get("result_published") is not False:
        raise RuntimeError("R663C predecessor result is not explicitly absent")
    predecessor_result = paths["research"] / "r663a_factor_reuse_result.json"
    predecessor_markdown = paths["research"] / "r663a_factor_reuse_result.md"
    if predecessor_result.exists() or predecessor_markdown.exists():
        raise RuntimeError("R663C predecessor unexpectedly published a result")
    if attempt.get("attempted_runner_sha256") != sha256(root / predecessor.RUNNER):
        raise RuntimeError("R663C predecessor runner hash mismatch")
    entries = attempt.get("observed_manifests") or []
    if len(entries) != 97:
        raise RuntimeError("R663C observed entry count changed")
    duplicate_paths = {
        key for key in {
            (entry.get("manifest_path"), entry.get("manifest_sha256"))
            for entry in entries
        }
        if sum(
            (row.get("manifest_path"), row.get("manifest_sha256")) == key
            for row in entries
        ) > 1
    }
    if duplicate_paths != {(
        "backtest_runs/232b7e1ca5.json",
        "6e8d82fb32d49bdd1c299cf3a128ae719952cec0336c46afff1935da1e095617",
    )}:
        raise RuntimeError("R663C unexpected duplicate manifest")
    duplicate = [
        entry for entry in entries
        if (entry.get("manifest_path"), entry.get("manifest_sha256")) in duplicate_paths
    ]
    if (
        len(duplicate) != 2
        or {entry.get("kind") for entry in duplicate} != {"base_sample_source", "base_replay_source"}
        or any(
            entry.get("variant") != BASE_VARIANT
            or entry.get("window") != "validation"
            or entry.get("cost") != "2x"
            for entry in duplicate
        )
    ):
        raise RuntimeError("R663C duplicate sample identity mismatch")
    unique = {}
    for entry in entries:
        key = (entry["manifest_path"], entry["manifest_sha256"])
        previous = unique.get(key)
        if previous is not None and previous["run_id"] != entry["run_id"]:
            raise RuntimeError("R663C manifest identity conflict")
        unique[key] = entry
    if len(unique) != 96:
        raise RuntimeError("R663C unique manifest count changed")
    records = []
    for entry in unique.values():
        if entry["kind"] == "base_sample_source":
            continue
        variant = entry["variant"]
        window = entry["window"]
        cost = entry["cost"]
        spec = next(row for row in variant_specs() if row["variant"] == variant)
        if window not in ALL_WINDOWS:
            raise RuntimeError("R663C unknown manifest window")
        if cost not in _OUTER_COSTS.get(window, ("2x",)):
            raise RuntimeError("R663C manifest cost not allowed in window")
        path = paths["data"] / entry["manifest_path"]
        if sha256(path) != entry["manifest_sha256"]:
            raise RuntimeError("R663C saved manifest bytes changed")
        manifest = json.loads(path.read_text(encoding="utf-8"))
        if manifest.get("run_id") != entry["run_id"]:
            raise RuntimeError("R663C saved manifest run_id mismatch")
        if (
            (manifest.get("persistence") or {}).get("status") != "saved"
            or (manifest.get("lookahead") or {}).get("status") != "passed"
            or (manifest.get("execution_timing") or {}).get("status") != "passed"
        ):
            raise RuntimeError("R663C saved manifest formal status invalid")
        _manifest_execution_gate(
            manifest, variant=variant, window=window, cost=cost,
            label=f"recovery:{variant}:{window}:{cost}",
        )
        records.append({
            **entry,
            "key": f"{variant}|{window}|{cost}",
            "phase": entry.get("phase") or ("train_fold" if window in {"f1", "f2", "f3"} else "outer"),
            "formal_evidence": {
                "run_id": entry["run_id"],
                "manifest_path": entry["manifest_path"],
                "manifest_sha256": entry["manifest_sha256"],
                "persistence": "saved",
                "lookahead": "passed",
                "execution_timing": "passed",
            },
            "result_summary": manifest.get("result_summary") or {},
            "source_spec": spec["source"],
        })
    expected = {
        f"{row['variant']}|{row['window']}|{row['cost']}"
        for row in run_plan()["runs"]
    }
    if {row["key"] for row in records} != expected:
        raise RuntimeError("R663C recovery grid mismatch")
    if (
        sum(row["kind"] == "new_formal" for row in records) != 84
        or sum(row["kind"] == "base_replay_source" for row in records) != 12
        or any(row["kind"] not in {"new_formal", "base_replay_source"} for row in records)
    ):
        raise RuntimeError("R663C original formal/base record counts changed")
    source_runs = _r659a().source_binding(root)["public_runs"]
    for record in records:
        if record["kind"] != "base_replay_source":
            continue
        source_key = f"p10_c3|{record['window']}|{record['cost']}"
        source = source_runs.get(source_key)
        if source is None or any(
            source[field] != record[field]
            for field in ("run_id", "manifest_path", "manifest_sha256")
        ):
            raise RuntimeError("R663C base recovery source mismatch")
    return {
        "predecessor_research_id": PREDECESSOR_RESEARCH_ID,
        "predecessor_runner": predecessor.RUNNER,
        "predecessor_runner_sha256": attempt["attempted_runner_sha256"],
        "predecessor_preregistration_sha256": prereg_hash,
        "predecessor_attempt_sha256": attempt_hash,
        "observed_entry_count": len(entries),
        "unique_manifest_count": len(records),
        "manifest_records": records,
        "manifest_set_sha256": canonical_sha256(records),
        "score_binding": original_score["score_binding"],
        "score_fingerprint": original_score["score_fingerprint"],
        "duplicate_sample_manifest": {
            "manifest_path": "backtest_runs/232b7e1ca5.json",
            "manifest_sha256": "6e8d82fb32d49bdd1c299cf3a128ae719952cec0336c46afff1935da1e095617",
            "kinds": ["base_sample_source", "base_replay_source"],
        },
        **RECOVERY_RUN_BUDGET,
    }


def _r662b() -> Any:
    return _load_module("research_r662b_incremental_factor_recovery")


def _replay_saved_manifest(binding: dict[str, Any], record: dict[str, Any], hs300: dict[str, float], equal_weight: dict[str, float]) -> dict[str, Any]:
    root = binding["root"]
    path = root / "data" / record["manifest_path"]
    if sha256(path) != record["manifest_sha256"]:
        raise RuntimeError("R663C saved manifest changed")
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if manifest.get("run_id") != record["run_id"]:
        raise RuntimeError("R663C replay manifest run_id mismatch")
    _manifest_execution_gate(
        manifest, variant=record["variant"], window=record["window"],
        cost=record["cost"], label=f"replay:{record['key']}",
    )
    prepared = binding["prepared_by_window"][record["window"]]
    if record["variant"] == BASE_VARIANT:
        window = ALL_WINDOWS[record["window"]]
        config = _r659a()._build_replay_config(
            binding, prepared, start=window["start"], end=window["end"],
            cost=record["cost"], max_positions=BASE_MAX_POSITIONS,
            industry_cap=BASE_INDUSTRY_CAP,
        )
    else:
        config = _r662b()._manifest_config(manifest["config"])
    if prepared.signature != binding["service"]._matrix_prepare_signature(config):
        raise RuntimeError("R663C replay prepared signature mismatch")
    result = binding["service"].run(
        config,
        prepared=prepared,
        result_policy=BacktestResultPolicy(include_monte_carlo=False),
    )
    if result.error:
        raise RuntimeError(f"R663C replay error: {record['key']}: {result.error}")
    trades = [trade if isinstance(trade, dict) else binding["service"]._trade_to_dict(trade) for trade in result.trades]
    stats = binding["p5"]._select_stats(result.stats)
    checks = _r662b()._compare_replay(manifest, result, trades=trades, stats=stats)
    window = record["window"]
    start, end = ALL_WINDOWS[window]["start"], ALL_WINDOWS[window]["end"]
    run = {
        "label": f"r663c_recovery_{record['key']}", "phase": record["phase"],
        "variant": record["variant"], "window": window, "cost": record["cost"],
        "start": str(start), "end": str(end), "curve": list(result.equity_curve),
        "stats": stats, "trades": trades, "trade_count": len(trades),
        "run_id": record["run_id"], "manifest_path": record["manifest_path"],
        "manifest_sha256": record["manifest_sha256"], "formal_evidence": record["formal_evidence"],
        "source": "r663a_saved_manifest_deterministic_replay",
        "replay_checks": {
            **checks,
            "prepared_signature_match": True,
            "original_curve_available": False,
        },
    }
    if record["variant"] == BASE_VARIANT:
        source = _r659a().source_binding(root)["public_runs"][
            f"p10_c3|{record['window']}|{record['cost']}"
        ]
        if stats != source["stats"] or len(trades) != int(source["trade_count"]):
            raise RuntimeError("R663C base source stats or trades changed")
        run["metrics"] = _r644()._r630()._run_metrics(run, hs300, equal_weight)
        expected_curve = source["metrics"]["comparison"]["curve_sha256"]
        actual_curve = run["metrics"]["comparison"]["curve_sha256"]
        if actual_curve != expected_curve:
            raise RuntimeError(f"R663C base source curve changed: {record['key']}")
        run["replay_checks"].update({
            "original_curve_available": True,
            "curve_sha_match": True,
            "expected_curve_sha256": expected_curve,
            "actual_curve_sha256": actual_curve,
        })
    if run.get("metrics") is None:
        run["metrics"] = _r644()._r630()._run_metrics(run, hs300, equal_weight)
    return run


def all_replays_exact(all_runs: dict[str, dict[str, Any]]) -> bool:
    for run in all_runs.values():
        checks = run.get("replay_checks") or {}
        required = ("stats_match", "trade_count_match", "prepared_signature_match")
        if any(checks.get(key) is not True for key in required):
            return False
        if run.get("variant") == BASE_VARIANT and checks.get("curve_sha_match") is not True:
            return False
        if checks.get("original_curve_available") is not (run.get("variant") == BASE_VARIANT):
            return False
    return len(all_runs) == 96


def _replay_recovery_grid(binding: dict[str, Any], recovery: dict[str, Any]) -> dict[str, dict[str, Any]]:
    hs300 = _r644()._r554()._load_hs300_returns(binding["service"])
    equal_weight = _r644()._r554()._load_equal_weight_returns(binding["candidate_panel"])
    out = {}
    for record in recovery["manifest_records"]:
        print(f"R663C: replaying saved {record['key']}", flush=True)
        out[record["key"]] = _replay_saved_manifest(binding, record, hs300, equal_weight)
    if len(out) != 96:
        raise RuntimeError("R663C replay count changed")
    return out

if __name__ == "__main__":
    raise SystemExit(main())
