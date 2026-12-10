#!/usr/bin/env python3
"""R662: fixed small-weight injection of R661A statistical candidates.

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
from collections.abc import Sequence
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

RESEARCH_ID = "R662"
RESEARCH_TYPE = "diagnostic_simulation"
RUNNER = "scripts/research_r662_incremental_factor_injection.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/"
    "r662_incremental_factor_injection_preregistration.json"
)

BASE_VARIANT = "base_k7_cq_w0p25_p10_c3"
NEW_VARIANTS = (
    "margin_raw_w0p10",
    "margin_residual_w0p10",
    "industry_raw_w0p10",
    "industry_residual_w0p10",
    "inventory_raw_w0p10",
    "inventory_residual_w0p10",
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
    "margin": {
        "factor_id": "ext_alt_hs300_margin_chg_1m_low",
        "label": "HS300另类因子·两融余额月度变化反向",
        "direction": "high",
        "axis": "margin_change",
        "definition_fingerprint": (
            "sha256:643b61a1e97685e422625a0f6fa2c8ab6fa598267d260f74acdb7eacbebd499b"
        ),
        "pit_status": "declared",
        "coverage_full": 0.986272,
        "coverage_limited": False,
    },
    "industry": {
        "factor_id": "ext_alt_hs300_industry_mom_20d",
        "label": "HS300另类因子·一级行业20日等权动量",
        "direction": "low",
        "axis": "industry_momentum",
        "definition_fingerprint": (
            "sha256:12a993f4d3d919327b306676ab17ebabf69a09abbe49661eaef3eea3310754e2"
        ),
        "pit_status": "not_applicable",
        "coverage_full": 1.0,
        "coverage_limited": False,
    },
    "inventory": {
        "factor_id": "inventory_growth_minus_cogs_growth",
        "label": "存货相对营业成本增速差",
        "direction": "low",
        "axis": "inventory_efficiency",
        "definition_fingerprint": (
            "sha256:2d9aa9ef3f92c65329e9c990ecc3a384d82d08e5d276c71f716acbcf453032dd"
        ),
        "pit_status": "verified",
        "coverage_full": 0.633902,
        "coverage_limited": True,
        "prior_negative_knowledge": {
            "path": "data/factor_research/research/r468_operating_efficiency_sleeve_2026-11-22.json",
            "sha256": "d0dbaf93cde3873224ceef8dc535e6f0fd149ef1589bc6f075c800d883fea812",
            "reason": "R468 operating-efficiency sleeve was rejected in its historical configuration.",
        },
    },
}

SCORE_FIELDS = {
    BASE_VARIANT: "r657_k7_cq_w0p25_source_score",
    "margin_raw_w0p10": "r662_margin_raw_w0p10_score",
    "margin_residual_w0p10": "r662_margin_residual_w0p10_score",
    "industry_raw_w0p10": "r662_industry_raw_w0p10_score",
    "industry_residual_w0p10": "r662_industry_residual_w0p10_score",
    "inventory_raw_w0p10": "r662_inventory_raw_w0p10_score",
    "inventory_residual_w0p10": "r662_inventory_residual_w0p10_score",
    "blend_raw_w0p10": "r662_blend_raw_w0p10_score",
}
NEW_SCORE_FIELDS = tuple(SCORE_FIELDS[variant] for variant in NEW_VARIANTS)
RANK_FIELDS = {
    key: {
        "raw": f"_r662_rank_{key}_raw",
        "residual_raw": f"_r662_{key}_residual_raw",
        "residual": f"_r662_rank_{key}_residual",
    }
    for key in CANDIDATES
}
BLEND_RANK_FIELD = "_r662_rank_blend_raw"
BASE_DENOMINATOR_FIELD = "_r662_base_denominator"
BASE_NUMERATOR_FIELD = "_r662_base_numerator"
BASE_SCORE_CHECK_FIELD = "_r662_base_score_check"
AVAILABLE_COUNT_FIELD = "_r662_available_candidate_count"

CANDIDATE_WEIGHT = 0.10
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
FACTOR_SET_ID = "research_ep_gated_v1"
FACTOR_SET_VERSION = 5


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
    if parts[1] != path.name:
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
        "result": research / "r662_incremental_factor_injection_result.json",
        "markdown": research / "r662_incremental_factor_injection_result.md",
        "attempt": research / "r662_incremental_factor_injection_attempt.json",
        "r661a_result": research / "r661a_full_library_incremental_screen_result.json",
        "r661a_prereg": research / "r661a_full_library_incremental_screen_preregistration.json",
        "r661a_markdown": research / "r661a_full_library_incremental_screen_result.md",
        "r659a_result": research / "r659a_cash_quality_execution_budget_result.json",
        "r659a_prereg": research / "r659a_cash_quality_execution_budget_preregistration.json",
        "r659a_markdown": research / "r659a_cash_quality_execution_budget_result.md",
        "r657a_result": research / "r657a_k6_cash_quality_result.json",
        "r657a_prereg": research / "r657a_k6_cash_quality_preregistration.json",
        "r652a_result": research / "r652a_factor_reuse_residual_grid_result.json",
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
    for key in ("margin", "industry", "inventory"):
        for mode in ("raw", "residual"):
            variant = f"{key}_{mode}_w0p10"
            specs.append(
                {
                    "variant": variant,
                    "kind": "single",
                    "source": f"R661A {key} {mode} fixed small-weight overlay",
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
            "source": "R661A available-candidate raw equal blend, total weight 0.10",
            "max_positions": BASE_MAX_POSITIONS,
            "industry_cap": BASE_INDUSTRY_CAP,
            "candidate_key": None,
            "mode": "blend_raw",
            "candidate_weight": CANDIDATE_WEIGHT,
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
        "candidate_weight": CANDIDATE_WEIGHT,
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
        "candidate_weight_grid": [CANDIDATE_WEIGHT],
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
        raise RuntimeError(f"R662 run plan changed: {counts}")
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
        "R662 是 diagnostic_simulation：固定当前 283 只 HS300 成分池，historical_pit_claim=false；存在选池前视/幸存者偏差。",
        "基线为 R659A p10/c3，评分固定复用 R657A K7/w1.5 cash-quality residual 0.25 prepared score；R662 不重估基线。",
        "三个候选方向和选择只用 R661A train-only 结果；validation/recent 只确认/披露，不是干净前向 OOS，也不得回选。",
        "margin 的 PIT 状态是 declared；industry 使用当前行业快照回填历史；inventory 的 PIT 为 verified 但全窗覆盖率仅 63.39%。",
        "inventory 为 coverage_limited；所有缺失保持缺失，不填零；raw blend 使用可用候选等权均值，总候选权重固定 0.10。",
        "R468 operating-efficiency sleeve 的历史负知识保留；R662 只做当前 K7 基线下的 coverage-limited 条件复验。",
        "R662 只测试固定 0.10 原始/残差增量和 available-candidate raw blend，不测试 high/low 双方向，不做权重网格扩张。",
        "新增 84 条正式回测并复用 base 12 条，共 96 条发布证据；base 12 条为确定性非证据 replay。",
        "5x 成本只在 full 窗提供压力披露；train/validation/recent 为 2x/3x。",
        "选择只用 F1/F2/F3 2x train 三折、相对 base 的增量收益 Pareto 与 max-min 增量 Sharpe；base 只作 reference control，validation 只确认、不回选。",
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
                "R662 is a fixed historical diagnostic_simulation; it is neither "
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
            "基线的前提下，R661A 三个 train-only 统计候选以固定 0.10 原始/残差"
            "小幅增量或 available-candidate raw blend 加入后，能否在成本后提高收益"
            "或改善风险补偿，而不是只增加换手和集中度？"
        ),
        "hypothesis": (
            "三个候选与 K7 cash-quality 基线的相关性较低；若固定小权重增量能在 "
            "train 三折上提供成本后收益补偿，则保留为 research-only watch；若只增加"
            "换手、回撤或成本敏感性，则记录负知识。"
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
            "new_policy": "seven new variants x twelve formal runs each",
        },
        "selection_protocol": {
            "selection_scope": "train_only",
            "selection_windows": ["f1", "f2", "f3"],
            "selection_cost": "2x",
            "base_role": "reference_control_not_selection_candidate",
            "comparison": "new_variant_minus_base",
            "stage_1": (
                "three-fold incremental annual excess return Pareto frontier; "
                "base excluded"
            ),
            "stage_2": (
                "maximize min fold incremental Sharpe, then total incremental return"
            ),
            "incremental_sharpe": (
                "annualized mean/sample-stdev of aligned daily candidate-minus-base returns"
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
            "blend": "available-candidate equal mean with total candidate weight 0.10",
            "report_per_variant": [
                "score_coverage",
                "candidate_coverage",
                "mean_effective_candidate_count",
                "mean_effective_candidate_weight",
                "mean_base_weight",
            ],
            "inventory_disposition": "coverage_limited",
        },
        "standard_validation": standard_validation_declaration(),
        "output_policy": output_policy(),
    }


def _verify_r661a(root: Path | None = None) -> dict[str, Any]:
    paths = _research_paths(root)
    result_hash = verify_sidecar(paths["r661a_result"])
    prereg_hash = verify_sidecar(paths["r661a_prereg"])
    markdown_hash = verify_sidecar(paths["r661a_markdown"])
    runner_hash = sha256(_project_root() / "scripts/research_r661a_full_library_incremental_screen.py")
    if result_hash != R661A_RESULT_SHA256:
        raise RuntimeError("R661A result hash changed")
    if prereg_hash != R661A_PREREGISTRATION_SHA256:
        raise RuntimeError("R661A preregistration hash changed")
    if markdown_hash != R661A_MARKDOWN_SHA256:
        raise RuntimeError("R661A Markdown hash changed")
    if runner_hash != R661A_RUNNER_SHA256:
        raise RuntimeError("R661A runner hash changed")
    result = json.loads(paths["r661a_result"].read_text(encoding="utf-8"))
    prereg = json.loads(paths["r661a_prereg"].read_text(encoding="utf-8"))
    if result.get("research_id") != "R661A" or prereg.get("research_id") != "R661A":
        raise RuntimeError("R661A identity mismatch")
    selection = (prereg.get("parameters") or {}).get("selection_protocol") or {}
    if selection.get("validation_used_for_selection") is not False:
        raise RuntimeError("R661A validation was used for selection")
    if selection.get("recent_used_for_selection") is not False:
        raise RuntimeError("R661A recent was used for selection")
    candidates = {
        str(row["factor_id"]): row for row in (result.get("metrics") or {}).get("candidates") or []
    }
    expected = {spec["factor_id"] for spec in CANDIDATES.values()}
    if set(candidates) != expected:
        raise RuntimeError(f"R661A candidate set changed: {sorted(candidates)}")
    for spec in CANDIDATES.values():
        row = candidates[spec["factor_id"]]
        if row.get("direction") != spec["direction"]:
            raise RuntimeError(
                f"R661A candidate direction mismatch: {spec['factor_id']} "
                f"{row.get('direction')} != {spec['direction']}"
            )
    return {
        "result": result,
        "preregistration": prereg,
        "result_sha256": result_hash,
        "preregistration_sha256": prereg_hash,
        "markdown_sha256": markdown_hash,
        "runner_sha256": runner_hash,
        "candidate_rows": candidates,
        "selection_protocol": selection,
    }


def _verify_factor_set(root: Path | None = None) -> dict[str, Any]:
    path = _research_paths(root)["factor_set"]
    if not path.is_file():
        raise FileNotFoundError(f"missing R662 factor set version: {path}")
    payload = json.loads(path.read_text(encoding="utf-8"))
    sidecar_hash = verify_sidecar(path)
    if payload.get("set_id") != FACTOR_SET_ID or int(payload.get("version") or 0) != FACTOR_SET_VERSION:
        raise RuntimeError("R662 factor set identity mismatch")
    if int(payload.get("parent_version") or 0) != 4:
        raise RuntimeError("R662 factor set parent version changed")
    scope = payload.get("scope") or {}
    if scope.get("research_only") != "true":
        raise RuntimeError("R662 factor set is not research-only")
    if scope.get("r662_candidate_weight") != "0.10":
        raise RuntimeError("R662 factor set candidate weight changed")
    if scope.get("r662_missing_policy") != "no_zero_fill":
        raise RuntimeError("R662 factor set missing policy changed")
    head_path = path.parents[1] / "head.json"
    if not head_path.is_file():
        raise FileNotFoundError(f"missing factor set head: {head_path}")
    head = json.loads(head_path.read_text(encoding="utf-8"))
    if head.get("active_version") is not None:
        raise RuntimeError("R662 factor set head must not be active")
    members = {str(row["factor_id"]): row for row in payload.get("members") or []}
    expected = {spec["factor_id"]: spec for spec in CANDIDATES.values()}
    if not set(expected).issubset(members):
        raise RuntimeError("R662 factor set is missing a candidate")
    for factor_id, spec in expected.items():
        member = members[factor_id]
        if member.get("direction") != spec["direction"]:
            raise RuntimeError(f"factor set direction mismatch: {factor_id}")
        if float(member.get("weight") or 0.0) != CANDIDATE_WEIGHT:
            raise RuntimeError(f"factor set nominal weight mismatch: {factor_id}")
        if member.get("membership_status") != "watch" or member.get("research_only") is not True:
            raise RuntimeError(f"factor set candidate is not watch/research-only: {factor_id}")
    return {
        "path": str(path.relative_to(_project_root())),
        "file_sha256": sidecar_hash,
        "content_sha256": str(payload.get("content_sha256") or ""),
        "version": FACTOR_SET_VERSION,
        "members": members,
        "payload": payload,
    }


def _candidate_binding(root: Path | None = None) -> dict[str, Any]:
    r661a = _verify_r661a(root)
    factor_set = _verify_factor_set(root)
    specs = _r661a().factor_specs()
    rows: list[dict[str, Any]] = []
    for key, spec in CANDIDATES.items():
        factor_id = spec["factor_id"]
        factor_spec = specs[factor_id]
        if factor_spec.get("future_data_status") != "clear":
            raise RuntimeError(f"R662 candidate is not future-data clear: {factor_id}")
        if factor_spec.get("lookahead_blocked"):
            raise RuntimeError(f"R662 candidate is lookahead blocked: {factor_id}")
        if factor_spec.get("definition_fingerprint") != spec["definition_fingerprint"]:
            raise RuntimeError(f"R662 candidate definition fingerprint changed: {factor_id}")
        member = factor_set["members"][factor_id]
        rows.append(
            {
                "candidate_key": key,
                "factor_id": factor_id,
                "label": spec["label"],
                "direction": spec["direction"],
                "axis": spec["axis"],
                "pit_status": spec["pit_status"],
                "coverage_full": float(spec["coverage_full"]),
                "coverage_limited": bool(spec["coverage_limited"]),
                "definition_fingerprint": spec["definition_fingerprint"],
                "factor_set_member_fingerprint": member.get("definition_fingerprint"),
                "factor_set_nominal_weight": CANDIDATE_WEIGHT,
                "r661a_candidate_direction": r661a["candidate_rows"][factor_id].get("direction"),
                "r661a_disposition": r661a["candidate_rows"][factor_id].get("disposition"),
                "r661a_train_partial_nw_t": r661a["candidate_rows"][factor_id].get(
                    "train_partial_nw_t"
                ),
                "prior_negative_knowledge": spec.get("prior_negative_knowledge"),
            }
        )
    return {
        "source_research_id": "R661A",
        "result_sha256": r661a["result_sha256"],
        "preregistration_sha256": r661a["preregistration_sha256"],
        "runner_sha256": r661a["runner_sha256"],
        "markdown_sha256": r661a["markdown_sha256"],
        "factor_set_id": FACTOR_SET_ID,
        "factor_set_version": FACTOR_SET_VERSION,
        "factor_set_file_sha256": factor_set["file_sha256"],
        "factor_set_content_sha256": factor_set["content_sha256"],
        "candidate_count": len(rows),
        "candidates": rows,
        "selection_scope": "train_only",
        "validation_used_for_selection": False,
        "recent_used_for_selection": False,
        "missing_policy": "no_zero_fill",
    }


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
        candidate_non_null = candidate_rank.is_not_null()
        num = num + pl.when(candidate_non_null).then(
            pl.lit(float(candidate_weight)) * candidate_rank
        ).otherwise(0.0)
        den = den + pl.when(candidate_non_null).then(
            pl.lit(float(candidate_weight))
        ).otherwise(0.0)
    return (
        pl.when(den > 0.0)
        .then(num / den * 100.0)
        .otherwise(pl.lit(float("nan")))
    )


def _available_blend_expr(columns: Sequence[str]) -> pl.Expr:
    count = pl.sum_horizontal(
        [pl.col(column).is_not_null().cast(pl.Int8) for column in columns]
    )
    total = pl.sum_horizontal(
        [
            pl.when(pl.col(column).is_not_null()).then(pl.col(column)).otherwise(0.0)
            for column in columns
        ]
    )
    return (
        pl.when(count > 0)
        .then(total / count.cast(pl.Float64))
        .otherwise(None)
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
        raise RuntimeError(f"R662 base panel missing columns: {missing}")
    for spec in CANDIDATES.values():
        if spec["factor_id"] not in panel.columns:
            raise RuntimeError(f"R662 factor panel missing candidate: {spec['factor_id']}")

    r652a = _r652a()
    rank_exprs = [
        r652a._directional_percentile_expr(
            spec["factor_id"], spec["direction"]
        ).cast(pl.Float64).alias(RANK_FIELDS[key]["raw"])
        for key, spec in CANDIDATES.items()
    ]
    scored = panel.with_columns(rank_exprs)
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
        raise RuntimeError(f"R662 base score reconstruction mismatch: {diff}")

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
                candidate_weight=CANDIDATE_WEIGHT,
            )
        else:
            raise RuntimeError(f"R662 unknown variant kind: {spec}")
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
                raise RuntimeError(f"R662 score diagnostics empty window: {variant}:{window}")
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
            candidate_weight_actual[covered] = CANDIDATE_WEIGHT / (
                base_den[covered] + CANDIDATE_WEIGHT
            )
            base_weight_actual[covered] = base_den[covered] / (
                base_den[covered] + CANDIDATE_WEIGHT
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
                raise RuntimeError(f"R662 prepared {window} changed {key}")
        for field in fields:
            if field not in prepared.market_data.fields:
                raise RuntimeError(f"R662 prepared {window} missing score field: {field}")
        base_field = SCORE_FIELDS[BASE_VARIANT]
        if r630.array_digest(prepared.market_data.fields[base_field]) != r630.array_digest(
            base_prepared.market_data.fields[base_field]
        ):
            raise RuntimeError(f"R662 prepared {window} baseline score digest changed")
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
                f"R662 candidate coverage mismatch: {key} raw={raw} residual={residual} expected={expected}"
            )
        if key == "inventory" and not raw < 0.75:
            raise RuntimeError("R662 inventory candidate must remain coverage_limited")
        out[key] = {
            "coverage_full": expected,
            "raw_coverage_full": raw,
            "residual_coverage_full": residual,
            "coverage_limited": bool(spec["coverage_limited"]),
        }
    full = diagnostics["full_window"]
    for variant in VARIANT_ORDER:
        if float(full[variant]["score_coverage"]) < 0.99:
            raise RuntimeError(f"R662 score coverage too low: {variant}")
    blend_coverage = float(full["blend_raw_w0p10"]["candidate_coverage"])
    if blend_coverage < 0.99:
        raise RuntimeError(f"R662 blend candidate coverage too low: {blend_coverage}")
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
        raise RuntimeError("R662 candidate join changed panel row count")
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
            "path": loaded["factor_set"]["path"],
            "file_sha256": loaded["factor_set"]["file_sha256"],
            "content_sha256": loaded["factor_set"]["content_sha256"],
            "version": loaded["factor_set"]["version"],
        },
        "coverage": loaded["candidate_coverage"],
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
        "counts": plan["counts"],
        "variants": list(variant_specs()),
        "execution": execution_contract(),
        "coverage_policy": scientific_design()["coverage_policy"],
        "standard_validation": standard_validation_declaration(),
        "output_policy": output_policy(),
    }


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
    input_hashes = dict(source["input_hashes"])
    input_hashes.update(
        {
            "r661a_preregistration_sha256": loaded["r661a"]["preregistration_sha256"],
            "r661a_result_sha256": loaded["r661a"]["result_sha256"],
            "r661a_runner_sha256": loaded["r661a"]["runner_sha256"],
            "r661a_markdown_sha256": loaded["r661a"]["markdown_sha256"],
            "r662_factor_set_file_sha256": loaded["factor_set"]["file_sha256"],
            "r662_factor_set_content_sha256": loaded["factor_set"]["content_sha256"],
            "r662_candidate_binding_sha256": canonical_sha256(loaded["candidate_binding"]),
            "r662_score_binding_sha256": loaded["score_fingerprint"],
            "r662_score_diagnostics_sha256": canonical_sha256(loaded["score_diagnostics"]),
            "r662_run_plan_sha256": canonical_sha256(run_plan()),
            "r662_variant_specs_sha256": canonical_sha256(list(variant_specs())),
            "r659a_result_sha256": verify_sidecar(paths["r659a_result"]),
            "r659a_preregistration_sha256": verify_sidecar(paths["r659a_prereg"]),
            "r659a_markdown_sha256": verify_sidecar(paths["r659a_markdown"]),
            "r657a_result_sha256": verify_sidecar(paths["r657a_result"]),
            "r657a_preregistration_sha256": verify_sidecar(paths["r657a_prereg"]),
            "r652a_result_sha256": verify_sidecar(paths["r652a_result"]),
        }
    )
    for key, value in r661a_hashes.items():
        if key not in input_hashes:
            input_hashes[key] = value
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
            "candidate directions are margin high, industry low, inventory low",
            "candidate values are never zero-filled",
            "blend uses available-candidate equal mean with total candidate weight 0.10",
            "inventory remains coverage_limited and is disclosed as such",
            "selection uses only F1/F2/F3 2x train folds and candidate-minus-base increments",
            "base is a reference control and is excluded from winner selection",
            "validation never reselects",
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
        raise FileExistsError(f"R662 preregistration already exists: {paths['prereg']}")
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
        raise RuntimeError("R662 preregistration identity mismatch")
    if prereg.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R662 runner hash no longer matches preregistration")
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
            raise RuntimeError(f"R662 preregistration {key} changed")
    source = _r659a().source_binding(root)
    if prereg.parameters.get("reuse_binding", {}).get(
        "manifest_set_sha256"
    ) != canonical_sha256(source["manifest_records"]):
        raise RuntimeError("R662 reuse manifest binding mismatch")
    for key in ("kline_daily_enriched_full", "runtime_code_sha256"):
        if prereg.input_hashes.get(key) != source["input_hashes"].get(key):
            raise RuntimeError(f"R662 input binding changed: {key}")
    for window in ALL_WINDOWS:
        key = f"kline_daily_enriched_window_{window}"
        if prereg.input_hashes.get(key) != source["input_hashes"].get(key):
            raise RuntimeError(f"R662 input binding changed: {key}")
    result: dict[str, Any] = {
        "preregistration_sha256": prereg_hash,
        "preregistration": prereg,
        "source_binding": source,
    }
    if with_prepared:
        loaded = _load_prepared(root)
        if loaded["prepared_matrix"] != prereg.parameters["prepared_matrix_binding"]["windows"]:
            raise RuntimeError("R662 prepared matrix binding mismatch")
        if loaded["score_binding"] != prereg.parameters["prepared_matrix_binding"]["score_binding"]:
            raise RuntimeError("R662 score binding mismatch")
        if loaded["score_fingerprint"] != prereg.parameters["prepared_matrix_binding"].get(
            "score_fingerprint"
        ):
            raise RuntimeError("R662 score fingerprint mismatch")
        if prereg.parameters.get("candidate_factor_binding") != loaded["candidate_binding"]:
            raise RuntimeError("R662 candidate binding mismatch")
        expected_hashes = {
            "r661a_result_sha256": loaded["r661a"]["result_sha256"],
            "r661a_preregistration_sha256": loaded["r661a"]["preregistration_sha256"],
            "r662_factor_set_file_sha256": loaded["factor_set"]["file_sha256"],
            "r662_factor_set_content_sha256": loaded["factor_set"]["content_sha256"],
            "r662_candidate_binding_sha256": canonical_sha256(loaded["candidate_binding"]),
            "r662_score_binding_sha256": loaded["score_fingerprint"],
            "r662_score_diagnostics_sha256": canonical_sha256(loaded["score_diagnostics"]),
        }
        for key, expected in expected_hashes.items():
            if prereg.input_hashes.get(key) != expected:
                raise RuntimeError(f"R662 input hash mismatch: {key}")
        result["prepared"] = loaded
    return result


def preflight(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or _project_root())
    binding = _verify_binding(root, with_prepared=True)
    loaded = binding["prepared"]
    checks = {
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
        "candidate_directions": {
            key: spec["direction"] for key, spec in CANDIDATES.items()
        }
        == {"margin": "high", "industry": "low", "inventory": "low"},
        "inventory_coverage_limited": loaded["candidate_coverage"]["inventory"][
            "coverage_full"
        ]
        < 0.75,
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
    }
    failed = [key for key, value in checks.items() if not value]
    if failed:
        raise RuntimeError(f"R662 preflight failed: {failed}")
    return {
        "research_id": RESEARCH_ID,
        "status": "pass",
        "preregistration_sha256": binding["preregistration_sha256"],
        "checks": checks,
        "counts": run_plan()["counts"],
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
        raise ValueError(f"R662 score field outside frozen set: {score_field}")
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
        raise RuntimeError(f"R662:{label}: formal evidence missing")
    if (
        formal.get("persistence") != "saved"
        or formal.get("lookahead") != "passed"
        or formal.get("execution_timing") != "passed"
    ):
        raise RuntimeError(f"R662:{label}: formal evidence failed")
    if not _RUN_ID_RE.fullmatch(str(formal.get("run_id") or "")):
        raise RuntimeError(f"R662:{label}: formal run_id invalid")
    if not re.fullmatch(r"[0-9a-f]{64}", str(formal.get("manifest_sha256") or "")):
        raise RuntimeError(f"R662:{label}: formal manifest hash invalid")
    return run


def _manifest_execution_gate(
    manifest: dict[str, Any], *, variant: str, label: str
) -> dict[str, Any]:
    spec = next(item for item in variant_specs() if item["variant"] == variant)
    config = manifest.get("config") or {}
    params = config.get("params") or {}
    overrides = config.get("overrides") or {}
    directions = params.get("directions") or {}
    checks = {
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
        "score_direction_high": directions.get(spec["score_field"]) == "high",
    }
    if not all(checks.values()):
        raise RuntimeError(f"R662:{label}: execution manifest gate failed: {checks}")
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
) -> dict[str, Any]:
    formal = run.get("formal_evidence") or {}
    manifest_path = str(formal.get("manifest_path") or "")
    manifest_file = _research_paths(binding["root"])["data"] / manifest_path
    if not manifest_path.startswith("backtest_runs/") or not manifest_file.is_file():
        raise RuntimeError(f"R662:{spec['variant']}:{window}:{cost}: manifest missing")
    manifest_sha = sha256(manifest_file)
    if manifest_sha != formal.get("manifest_sha256"):
        raise RuntimeError(f"R662:{spec['variant']}:{window}:{cost}: manifest hash invalid")
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    if manifest.get("run_id") != formal.get("run_id"):
        raise RuntimeError(f"R662:{spec['variant']}:{window}:{cost}: run id mismatch")
    if (
        (manifest.get("persistence") or {}).get("status") != "saved"
        or (manifest.get("lookahead") or {}).get("status") != "passed"
        or (manifest.get("execution_timing") or {}).get("status") != "passed"
    ):
        raise RuntimeError(
            f"R662:{spec['variant']}:{window}:{cost}: manifest formal status invalid"
        )
    execution_checks = _manifest_execution_gate(
        manifest,
        variant=str(spec["variant"]),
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


def replay_reused_curves(binding: dict[str, Any]) -> dict[str, dict[str, Any]]:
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
        label = f"r662_nonevidence_replay_base_{window}_{cost}"
        print(f"R662: replaying {label}", flush=True)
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
            raise RuntimeError(f"R662 replay error: {label}: {result.error}")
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
            raise RuntimeError(f"R662 replay mismatch: {key}: {checks}")
        run["metrics"] = metrics
        run["replay_checks"] = {
            **checks,
            "expected_curve_sha256": expected_curve,
            "actual_curve_sha256": curve_sha,
        }
        replayed[f"{BASE_VARIANT}|{window}|{cost}"] = run
    if len(replayed) != 12:
        raise RuntimeError(f"R662 base replay count changed: {len(replayed)}")
    return replayed


def run_new_formal_runs(binding: dict[str, Any]) -> dict[str, dict[str, Any]]:
    service = binding["service"]
    runtime_fixed = binding["runtime_fixed"]
    hs300 = _r644()._r554()._load_hs300_returns(service)
    equal_weight = _r644()._r554()._load_equal_weight_returns(binding["candidate_panel"])
    specs = {row["variant"]: row for row in variant_specs()}
    runs: dict[str, dict[str, Any]] = {}
    for variant in NEW_VARIANTS:
        spec = specs[variant]
        for fold in FOLDS:
            label = f"r662_{variant}_{fold['id']}_2x"
            print(f"R662: running {label}", flush=True)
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
            )
        for window, costs in _OUTER_COSTS.items():
            start, end = OUTER_WINDOWS[window]
            for cost in costs:
                label = f"r662_{variant}_{window}_{cost}"
                print(f"R662: running {label}", flush=True)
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
                )
    if len(runs) != 84:
        raise RuntimeError(f"R662 new formal run count changed: {len(runs)}")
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
        raise RuntimeError("R662 incremental selection has no aligned return days")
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
    if any(point["parameter"] == BASE_VARIANT for point in points):
        raise RuntimeError("R662 base variant must not enter incremental selection")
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
        raise RuntimeError("R662 no three-fold incremental excess Pareto candidate")
    selected = max(
        frontier_points,
        key=lambda point: (
            _selection_rank_value(point["min_incremental_sharpe"]),
            _selection_rank_value(point["total_incremental_return"]),
            -int(point["order"]),
        ),
    )
    for point in points:
        point["three_fold_incremental_excess_pareto_member"] = (
            point["parameter"] in frontier
        )
        point["selection_eligible"] = point["parameter"] in frontier
        point["selected"] = point["parameter"] == selected["parameter"]
        point["selection_rank"] = None
    ranked = sorted(
        frontier_points,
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
            "max_min_incremental_sharpe"
        ),
        "base_variant": BASE_VARIANT,
        "base_role": "reference_control_not_selection_candidate",
        "return_pareto_frontier": sorted(frontier),
        "selected_parameter": selected["parameter"],
        "selected_variant": selected["parameter"],
        "selected_point": selected,
        "ranking_within_frontier": [
            {
                "rank": rank,
                "variant": point["parameter"],
                "slot": point["slot"],
                "min_incremental_sharpe": point["min_incremental_sharpe"],
                "mean_incremental_sharpe": point["mean_incremental_sharpe"],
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
    selected = str(selection["selected_variant"])
    selected_excess = float(
        all_runs[f"{selected}|validation|2x"]["metrics"]["excess_hs300_annual"]
    )
    base_excess = float(
        all_runs[f"{BASE_VARIANT}|validation|2x"]["metrics"]["excess_hs300_annual"]
    )
    reasons: list[str] = []
    if selected_excess < -0.02:
        reasons.append("validation_excess_below_-2pp")
    if selected_excess - base_excess < -0.01:
        reasons.append("validation_shortfall_vs_base_below_-1pp")
    return {
        "selected_variant": selected,
        "selected_validation_excess": round(selected_excess, 10),
        "base_variant": BASE_VARIANT,
        "base_validation_excess": round(base_excess, 10),
        "selected_minus_base": round(selected_excess - base_excess, 10),
        "validation_confirmed": not reasons,
        "failure_reasons": reasons,
        "reselect_performed": False,
        "role": "confirm_only_no_reselection",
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


def standard_validation_analysis(
    all_runs: dict[str, dict[str, Any]],
    selection: dict[str, Any],
    validation: dict[str, Any],
) -> dict[str, Any]:
    selected = str(selection["selected_variant"])
    bootstrap = {
        "method": "moving_block_bootstrap",
        "block_size": 20,
        "bootstrap_paths": 2000,
        "not_gated": True,
        "windows": {
            f"{window}_2x": bootstrap_equity_curve(
                all_runs[f"{selected}|{window}|2x"]["curve"],
                block_size=20,
                bootstrap_paths=2000,
                seed=66200 + index,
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
        validation_stats = all_runs[f"{variant}|validation|2x"]["stats"]
        validation_metrics = all_runs[f"{variant}|validation|2x"]["metrics"]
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
                "validation": {
                    "stats": {
                        "annual_return": float(validation_stats["annual_return"]),
                        "max_drawdown": float(validation_stats["max_drawdown"]),
                    },
                    "metrics": {
                        "excess_hs300_annual": float(
                            validation_metrics["excess_hs300_annual"]
                        ),
                        "excess_sharpe": float(validation_metrics["excess_sharpe"]),
                    },
                    "trade_count": int(
                        all_runs[f"{variant}|validation|2x"]["trade_count"]
                    ),
                },
                "recent": None,
            }
        )
    parameter_mc = {
        "status": "fixed_frozen",
        "reason": (
            "R662 uses one frozen eight-variant research grid; it is not a searchable "
            "parameter family. Train-only Pareto selection is reported separately."
        ),
        "selection_policy": "fixed_frozen_train_pareto_disclosed",
        "recent_used_for_selection": False,
        "grid_size": len(VARIANT_ORDER),
        "grid": points,
        "selected": selection["selected_point"],
        "constraints": {
            "selection_metric": (
                "train_internal_three_fold_incremental_excess_pareto_then_"
                "max_min_incremental_sharpe_vs_base"
            ),
            "validation_confirmed": bool(validation["validation_confirmed"]),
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
        raise RuntimeError(f"R662 standard validation failed: {checked['errors']}")
    return receipt


def dispositions(
    selection: dict[str, Any],
    validation: dict[str, Any],
    performance: dict[str, Any],
    score_diagnostics: dict[str, Any],
) -> list[dict[str, Any]]:
    selected = str(selection["selected_variant"])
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
        elif spec.get("candidate_key") == "inventory":
            status = "coverage_limited_conditional"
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
                "selected": variant == selected,
                "validation_confirmed": (
                    validation["validation_confirmed"] if variant == selected else None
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
        "# R662 增量因子注入诊断",
        "",
        "> 研究类型：`diagnostic_simulation`；仅作历史诊断和负知识，不是前向 OOS，不激活策略、不生成订单或纸面目标。",
        "",
        "## 结论",
        "",
        f"- train-only 选择：`{selection['selected_variant']}`",
        f"- validation 确认：`{validation['validation_confirmed']}`，不回选",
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
        "> inventory 覆盖不足 75%，保留 `coverage_limited`；所有缺失保持缺失，不填零。raw blend 使用可用候选等权均值，总候选权重固定 0.10。",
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
        f"- validation：selected `{validation['selected_validation_excess']:.2%}`，base `{validation['base_validation_excess']:.2%}`，差 `{validation['selected_minus_base']:+.2%}`；不回选。",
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
                operation="r662_incremental_factor_injection_published",
                attachments=attachments,
            )
        except FileLockUnavailableError:
            if attempt == 9:
                raise
            delay = min(30, 5 * (attempt + 1))
            print(
                f"R662: ledger lock busy; retry {attempt + 2}/10 in {delay}s",
                file=sys.stderr,
                flush=True,
            )
            time.sleep(delay)
    raise RuntimeError("unreachable")


def _write_attempt(path: Path, exc: BaseException, *, preregistration_sha256: str) -> None:
    if path.exists():
        raise FileExistsError(f"R662 attempt record already exists: {path}")
    payload = {
        "research_id": RESEARCH_ID,
        "status": "failed",
        "error_type": type(exc).__name__,
        "error": str(exc),
        "preregistration_sha256": preregistration_sha256,
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode(
        "utf-8"
    )
    _write_immutable(path, raw)


def run_study(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or _project_root())
    paths = _research_paths(root)
    binding = _verify_binding(root, with_prepared=True)
    loaded = binding["prepared"]
    run_binding = {
        **loaded,
        "root": root,
        "source_binding": binding["source_binding"],
    }

    formal_new = run_new_formal_runs(run_binding)
    replayed = replay_reused_curves(run_binding)
    all_runs = {**replayed, **formal_new}
    if len(all_runs) != 96:
        raise RuntimeError(f"R662 assembled evidence run count changed: {len(all_runs)}")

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
        "selected_variant": selection["selected_variant"],
        "selection_policy": selection["selection_policy"],
        "return_pareto_frontier": selection["return_pareto_frontier"],
        "validation_confirmation": validation,
        "disposition_status_counts": status_counts,
        "candidate_coverage": loaded["candidate_coverage"],
        "score_diagnostics": loaded["score_diagnostics"],
        "standard_validation_status": standard_validation["parameter_mc"]["status"],
        "research_gate_conclusion": (
            "diagnostic_only_train_selected_validation_confirmation_disclosed"
        ),
    }
    negative = [
        "inventory_growth_minus_cogs_growth remains coverage_limited at 63.39%; no zero fill is used.",
        "R468 operating-efficiency sleeve remains historical negative knowledge; R662 is only a coverage-limited conditional retest under the current K7 baseline.",
        "raw blend renormalizes across available candidates; it is not a fixed three-factor equal blend.",
        "the base p10/c3 variant is a reference control and is excluded from incremental winner selection.",
        "validation and recent were already observed; they are not clean forward OOS and are never used for reselection.",
        "margin PIT is declared, not independently verified; industry uses a current-snapshot backfill.",
        "no active version, orders, paper targets, or production enablement are produced.",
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
        "run_budget": run_plan()["counts"],
        "runs": [
            _public_run(all_runs[key])
            for key in sorted(all_runs)
        ],
    }
    generated_at = datetime.now().astimezone().isoformat(timespec="seconds")
    source_hashes: list[str] = []
    for value in (
        loaded["r661a"]["result_sha256"],
        verify_sidecar(paths["r659a_result"]),
        verify_sidecar(paths["r657a_result"]),
        verify_sidecar(paths["r652a_result"]),
    ):
        if value and value not in source_hashes:
            source_hashes.append(str(value))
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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-diagnostic", action="store_true")
    parser.add_argument("--design-check", action="store_true")
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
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
    if not args.run:
        parser.error(
            "choose --dry-diagnostic, --design-check, --freeze-preregistration, --preflight, or --run"
        )
    if paths["result"].exists() or paths["markdown"].exists():
        raise FileExistsError("R662 result already exists; refusing overwrite")
    try:
        payload = run_study(root)
    except BaseException as exc:
        if paths["prereg"].is_file() and not paths["result"].exists():
            try:
                _write_attempt(
                    paths["attempt"],
                    exc,
                    preregistration_sha256=verify_sidecar(paths["prereg"]),
                )
                print(
                    f"R662 failed; attempt record written to {paths['attempt']}",
                    file=sys.stderr,
                )
            except FileExistsError:
                print(
                    "R662 failed; existing immutable attempt record retained",
                    file=sys.stderr,
                )
        raise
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
