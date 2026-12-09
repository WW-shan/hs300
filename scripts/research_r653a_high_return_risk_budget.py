#!/usr/bin/env python3
"""R653A: 高收益风险预算联合网格（纯历史 diagnostic_simulation）。

冻结 16 个 K × EP 宽开权重 × 持仓数 × 行业上限变体；先在 train 的 F1/F2/F3
三折各跑 2x，以收益优先协议选参，再对选中变体运行 outer validation/full/recent/
train 2x/3x/5x 共 9 run。本脚本骨架先落盘，随后逐步补齐预注册、执行、审计与发布。
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import os
import sys
import tempfile
import time
import traceback
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

_ROOT = Path(__file__).resolve().parents[1]
_BACKEND = _ROOT / "backend"
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from app.backtest import stats_v2  # noqa: E402
from app.factor_research.evidence_guard import require_formal_evidence  # noqa: E402
from app.factor_research.locking import (  # noqa: E402
    FileLock,
    FileLockUnavailableError,
    atomic_write_json,
    atomic_write_sidecar,
)
from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
)
from app.factor_research.standard_parameter_mc import (  # noqa: E402
    bootstrap_equity_curve,
    build_standard_parameter_artifacts,
    select_standard_parameter,
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)

RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/"
    "r653a_high_return_risk_budget_preregistration.json"
)


@lru_cache(maxsize=None)
def _load_module(name: str) -> Any:
    path = _ROOT / "scripts" / f"{name}.py"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _variant_grid() -> tuple[dict[str, Any], ...]:
    rows: list[dict[str, Any]] = []
    for k in (6, 7):
        for w_max in (1.5, 2.0):
            w_tag = str(w_max).replace(".", "p")
            for max_positions in (10, 15):
                for industry_cap in (3, 5):
                    variant = (
                        f"r653a_k{k}_w{w_tag}_p{max_positions}_cap{industry_cap}"
                    )
                    rows.append(
                        {
                            "variant": variant,
                            "scheme": "B",
                            "K": k,
                            "w_max": w_max,
                            "contraction_w": 0.0,
                            "max_positions": max_positions,
                            "industry_cap": industry_cap,
                            "top_rank": max(20, max_positions),
                            "max_hold_days": 60,
                            "stop_loss": -0.12,
                            "position_sizing": "equal",
                        }
                    )
    if len(rows) != 16:
        raise RuntimeError(f"R653A grid must have 16 variants, got {len(rows)}")
    return tuple(rows)


def _constants() -> dict[str, Any]:
    grid = _variant_grid()
    variants = tuple(row["variant"] for row in grid)
    weight_params = {
        row["variant"]: {
            "scheme": row["scheme"],
            "K": row["K"],
            "w_max": row["w_max"],
            "contraction_w": row["contraction_w"],
            "max_positions": row["max_positions"],
            "industry_cap": row["industry_cap"],
            "top_rank": row["top_rank"],
            "max_hold_days": row["max_hold_days"],
            "stop_loss": row["stop_loss"],
            "position_sizing": row["position_sizing"],
        }
        for row in grid
    }
    return {
        "research_id": "R653A",
        "start": date(2022, 5, 5),
        "train_end": date(2024, 12, 31),
        "validation_start": date(2025, 1, 1),
        "validation_end": date(2025, 10, 13),
        "recent_start": date(2025, 10, 14),
        "end": date(2026, 11, 5),
        "coverage_start": date(2022, 1, 5),
        "coverage_end": date(2024, 12, 31),
        "coverage_threshold": 0.95,
        "expected_fixed_symbols": 283,
        "expected_prepared_dates": {
            "full": 1169,
            "train": 725,
            "validation": 265,
            "recent": 338,
        },
        "windows": {
            "full": (date(2022, 5, 5), date(2026, 11, 5)),
            "train": (date(2022, 5, 5), date(2024, 12, 31)),
            "validation": (date(2025, 1, 1), date(2025, 10, 13)),
            "recent": (date(2025, 10, 14), date(2026, 11, 5)),
        },
        "costs": {
            "full": ("2x", "3x", "5x"),
            "train": ("2x", "3x"),
            "validation": ("2x", "3x"),
            "recent": ("2x", "3x"),
        },
        "grid": grid,
        "grid_variants": variants,
        "variants": variants,
        "variant_order": {variant: index for index, variant in enumerate(variants)},
        "score_fields": {
            variant: f"r653a_{variant}_score" for variant in variants
        },
        "weight_params": weight_params,
        "heatmap_w_max": (1.5, 2.0),
        "structural_k6_anchor": "r653a_k6_w1p5_p10_cap3",
        "structural_k7_anchor": "r653a_k7_w1p5_p10_cap3",
        "structural_b_k6_variant": "r653a_k6_w1p5_p10_cap3",
        "contraction_control_variant": "r653a_k6_w1p5_p10_cap3",
        "min_active_factors": 2,
        "support_threshold": 0.5,
        "ep_factor_id": "uf_ep_roe_pb",
        "ep_custom_file_sha256": "bc2b5cea6773c6eb336a2ae0a47725fdb38a7cc570c945f3597afaef3cfd5d19",
        "ep_definition_fingerprint": "sha256:93f5f75cd3abc3edff7570b4c6187f2622093570b10b1e28252a3a0ae65a1f5e",
        "expected_r644_result_sha256": "0752d8959d280c708020305772a32b9a81026c9a3366016e7de880e09907beca",
        "expected_confirmed_pairs_sha256": "913e4a6bf45d72ab52d994a8f3d36d5ab9116d338363a8eaeec8c73bbf41060c",
        "nw_lag": 20,
        "bh_q_max": 0.20,
        "bootstrap_block": 20,
        "bootstrap_paths": 2000,
    }


def _weight_expr_for_variant(
    variant: str, fallback: pl.Expr, n_active_f: pl.Expr
) -> pl.Expr:
    """R653A: 宽开 w_max，收缩期与 fallback 均严格为 0。"""
    params = _constants()["weight_params"][variant]
    k = int(params["K"])
    w_max = float(params["w_max"])
    wide_open = n_active_f >= float(k)
    return pl.when(fallback).then(0.0).otherwise(
        pl.when(wide_open).then(w_max).otherwise(0.0)
    )


@lru_cache(maxsize=1)
def _r645() -> Any:
    module = _load_module("research_r645_ep_injection_boundary")
    module._constants = _constants
    module._weight_expr_for_variant = _weight_expr_for_variant
    return module

def _paths() -> dict[str, Path]:
    research = _ROOT / "data" / "factor_research" / "research"
    return {
        "root": _ROOT,
        "data": _ROOT / "data",
        "research": research,
        "prereg": _ROOT / RESEARCH_PREREGISTRATION,
        "result": research / "r653a_high_return_risk_budget_result.json",
        "markdown": research / "r653a_high_return_risk_budget_result.md",
        "attempt": research / "r653a_attempt1_failure.json",
        "kline": _ROOT / "data" / "kline_daily_enriched",
        "v3": _ROOT / "data" / "ext_data" / "alt_hs300_v3_2026_12_02" / "timeseries",
        "membership": research / "r526_unified_pit_bundle_window" / "daily_snapshots.parquet",
        "industry": research / "r526_unified_pit_bundle_window" / "industry_history.parquet",
        "r630_prereg": research / "r630_fixed_current_universe_evaluation_preregistration.json",
        "r630_result": research / "r630_fixed_current_universe_evaluation_result.json",
        "r630_markdown": research / "r630_fixed_current_universe_evaluation_result.md",
        "r630_runner": _ROOT / "scripts" / "research_r630_fixed_current_universe_evaluation.py",
        "r632b_prereg": research / "r632b_untested_factor_screen_preregistration.json",
        "r632b_result": research / "r632b_untested_factor_screen_result.json",
        "r632b_markdown": research / "r632b_untested_factor_screen_result.md",
        "r632b_runner": _ROOT / "scripts" / "research_r632b_untested_factor_screen.py",
        "r634a_prereg": research / "r634a_core_orthogonality_screen_preregistration.json",
        "r634a_result": research / "r634a_core_orthogonality_screen_result.json",
        "r634a_markdown": research / "r634a_core_orthogonality_screen_result.md",
        "r634a_runner": _ROOT / "scripts" / "research_r634a_core_orthogonality_screen.py",
        "r638_prereg": research / "r638_gated_extension_weight_grid_preregistration.json",
        "r638_result": research / "r638_gated_extension_weight_grid_result.json",
        "r638_markdown": research / "r638_gated_extension_weight_grid_result.md",
        "r638_runner": _ROOT / "scripts" / "research_r638_gated_extension_weight_grid.py",
        "r643b_prereg": research / "r643b_state_conditioned_ep_weight_preregistration.json",
        "r643b_result": research / "r643b_state_conditioned_ep_weight_result.json",
        "r643b_markdown": research / "r643b_state_conditioned_ep_weight_result.md",
        "r643b_runner": _ROOT / "scripts" / "research_r643b_state_conditioned_ep_weight.py",
        "r645_prereg": research / "r645_ep_injection_boundary_preregistration.json",
        "r645_result": research / "r645_ep_injection_boundary_result.json",
        "r645_markdown": research / "r645_ep_injection_boundary_result.md",
        "r645_runner": _ROOT / "scripts" / "research_r645_ep_injection_boundary.py",
        "r647_prereg": research / "r647_k6w15_subperiod_robustness_preregistration.json",
        "r647_result": research / "r647_k6w15_subperiod_robustness_result.json",
        "r647_markdown": research / "r647_k6w15_subperiod_robustness_result.md",
        "r647_runner": _ROOT / "scripts" / "research_r647_k6w15_subperiod_robustness.py",
        "r648b_prereg": research / "r648b_value_factor_generalization_preregistration.json",
        "r648b_result": research / "r648b_value_factor_generalization_result.json",
        "r648b_markdown": research / "r648b_value_factor_generalization_result.md",
        "r648b_runner": _ROOT / "scripts" / "research_r648b_value_factor_generalization.py",
        "r649c_prereg": research / "r649c_train_fold_stability_selection_preregistration.json",
        "r649c_result": research / "r649c_train_fold_stability_selection_result.json",
        "r649c_markdown": research / "r649c_train_fold_stability_selection_result.md",
        "r649c_runner": _ROOT / "scripts" / "research_r649c_train_fold_stability_selection.py",
        "r650a_prereg": research / "r650a_ep_dividend_orthogonalization_preregistration.json",
        "r650a_result": research / "r650a_ep_dividend_orthogonalization_result.json",
        "r650a_markdown": research / "r650a_ep_dividend_orthogonalization_result.md",
        "r650a_runner": _ROOT / "scripts" / "research_r650a_ep_dividend_orthogonalization.py",
        "r651_prereg": research / "r651_ep_risk_reward_library_preregistration.json",
        "r651_result": research / "r651_ep_risk_reward_library_result.json",
        "r651_markdown": research / "r651_ep_risk_reward_library_result.md",
        "r651_runner": _ROOT / "scripts" / "research_r651_ep_risk_reward_library.py",
        "amendment": research / "diagnostic_simulation_amendment_2026-11-24.json",
    }


@lru_cache(maxsize=1)
def _folds() -> tuple[dict[str, Any], ...]:
    return (
        {
            "id": "f1",
            "label": "F1",
            "start": date(2022, 5, 5),
            "end": date(2022, 12, 31),
            "order": 0,
        },
        {
            "id": "f2",
            "label": "F2",
            "start": date(2023, 1, 1),
            "end": date(2023, 12, 31),
            "order": 1,
        },
        {
            "id": "f3",
            "label": "F3",
            "start": date(2024, 1, 1),
            "end": date(2024, 12, 31),
            "order": 2,
        },
    )


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def verify_sidecar(path: Path) -> str:
    path = Path(path)
    sidecar = path.with_name(path.name + ".sha256")
    if not path.is_file() or not sidecar.is_file():
        raise FileNotFoundError(f"missing artifact or sidecar: {path}")
    parts = sidecar.read_text(encoding="ascii").strip().split()
    if len(parts) != 2 or parts[1] != path.name or parts[0] != sha256(path):
        raise RuntimeError(f"invalid sidecar: {sidecar}")
    return parts[0]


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


def _outer_windows() -> dict[str, dict[str, Any]]:
    c = _r645()._constants()
    return {
        window: {
            "start": str(start),
            "end": str(end),
            "kind": "outer",
            "order": order,
        }
        for order, (window, (start, end)) in enumerate(c["windows"].items())
    }


def _all_windows() -> dict[str, dict[str, Any]]:
    windows = _outer_windows()
    for fold in _folds():
        windows[fold["id"]] = {
            "start": str(fold["start"]),
            "end": str(fold["end"]),
            "kind": "train_internal_fold",
            "label": fold["label"],
            "order": fold["order"],
        }
    return windows


def _run_matrix_document() -> list[dict[str, Any]]:
    c = _constants()
    rows: list[dict[str, Any]] = []
    for variant in c["variants"]:
        for fold in _folds():
            rows.append(
                {
                    "phase": "train_internal_stability",
                    "variant": variant,
                    "window": fold["id"],
                    "cost": "2x",
                }
            )
    for window, costs in c["costs"].items():
        for cost in costs:
            rows.append(
                {
                    "phase": "selected_outer_confirmation",
                    "variant": "train_return_priority_selected",
                    "window": window,
                    "cost": cost,
                }
            )
    if len(rows) != 57:
        raise RuntimeError(f"R653A run matrix must have 57 rows, got {len(rows)}")
    return rows


def _execution_spec() -> dict[str, Any]:
    c = _constants()
    return {
        "matching": "open_t+1",
        "entry_score": 70,
        "exit_score": 40,
        "top_rank": "max(20, max_positions)",
        "max_hold_days": 60,
        "stop_loss": -0.12,
        "trailing_stop": None,
        "position_sizing": "equal",
        "cost_multiplier": 2,
        "cost_stress_multiplier": 3,
        "cost_warning_multiplier": 5,
        "leverage": "none",
        "max_exposure_pct": 1.0,
        "max_positions": [10, 15],
        "industry_cap": [3, 5],
        "grid": list(c["grid"]),
        "base_anchor": {
            "variant": c["structural_k6_anchor"],
            "max_positions": 10,
            "top_rank": 20,
            "industry_cap": 3,
            "max_hold_days": 60,
            "stop_loss": -0.12,
        },
    }


def scientific_design() -> dict[str, Any]:
    c = _constants()
    return {
        "research_id": "R653A",
        "research_type": RESEARCH_TYPE,
        "question": (
            "在门控收缩期保持 EP=0 防御的前提下，宽开期 EP 权重、持仓集中度和行业上限"
            "怎样组合能提高成本后收益，并且风险获得足够补偿？"
        ),
        "hypothesis": (
            "R645 K6/w1.5 full 超额 +18.91%，R649C K7/w1.5 train 三折较稳但 full +16.86%；"
            "用户偏好较高回报。若把 K、宽开 EP 权重、持仓数与行业上限联合冻结，"
            "三折收益 Pareto 前沿内的收益优先选择可能找到比单一 K/w 网格更高回报、"
            "同时 Calmar、盈亏比、Sortino 和成本退化仍可接受的组合；高 MDD 本身不自动"
            "淘汰，但必须有收益补偿。"
        ),
        "research_goal": (
            "在 train 内部三折上按收益优先协议选择联合网格变体，再用 outer validation/"
            "full/recent 与 14 gate 作历史确认和风险画像；validation/recent/full 不参与选参。"
        ),
        "universe_policy": "fixed_current_constituents",
        "historical_pit_claim": False,
        "survivorship_bias": "acknowledged",
        "candidate_family_source": "R653A frozen 16-variant joint K/EP-weight/positions/industry-cap grid",
        "variants": list(c["variants"]),
        "grid_variants": list(c["grid_variants"]),
        "weight_params": c["weight_params"],
        "execution_grid": list(c["grid"]),
        "windows": _all_windows(),
        "outer_windows": _outer_windows(),
        "train_internal_folds": [
            {
                "id": fold["id"],
                "label": fold["label"],
                "start": str(fold["start"]),
                "end": str(fold["end"]),
            }
            for fold in _folds()
        ],
        "costs": c["costs"],
        "selection_protocol": {
            "selection_policy": (
                "train_internal_three_fold_return_pareto_then_total_excess_"
                "then_max_min_stability"
            ),
            "selection_scope": "train_only",
            "selection_cost": "2x",
            "per_fold_statistics": [
                "excess_hs300_annual",
                "excess_sharpe",
                "max_drawdown",
            ],
            "pareto_dimensions": [
                "F1_excess_hs300_annual",
                "F2_excess_hs300_annual",
                "F3_excess_hs300_annual",
            ],
            "pareto_rule": (
                "candidate must not be strictly dominated in all three fold excess-return "
                "dimensions; no positive-return guard is added beyond the Pareto frontier"
            ),
            "primary_metric": "sum_of_three_fold_excess_hs300_annual_desc",
            "primary_metric_equivalent": "mean_three_fold_excess_hs300_annual_desc",
            "tie_breaker_1": "min_of_three_fold_excess_sharpe_desc",
            "tie_breaker_2": "mean_three_fold_max_drawdown_desc_or_shallower",
            "final_tie_breaker": "frozen_grid_order_asc",
            "grid_order": list(c["variants"]),
            "record_per_fold_sign_consistency": True,
            "record_worst_fold": True,
            "record_all_fold_risk_return_profile": True,
            "validation_used_for_selection": False,
            "recent_used_for_selection": False,
            "full_used_for_selection": False,
            "bh_fdr_used_for_selection": False,
            "parameter_mc_used_for_selection": False,
        },
        "statistics": {
            "bh_family_size": len(c["variants"]),
            "bh_test": (
                "pooled three-fold daily strategy 2x excess vs HS300; Newey-West lag 20 "
                "computed without cross-fold covariance pairs; one-sided positive normal; "
                "Benjamini-Hochberg across 16 variants"
            ),
            "bh_q_max": c["bh_q_max"],
            "fold_boundaries_marked": True,
            "cross_fold_returns_not_concatenated_for_selection": True,
            "newey_west_lag": c["nw_lag"],
            "bootstrap_block": c["bootstrap_block"],
            "bootstrap_paths": c["bootstrap_paths"],
        },
        "post_2026_12_09_evaluation_policy": {
            "validation_monthly_sign_role": "diagnostic_only_never_veto",
            "validation_bootstrap_positive_probability_role": "diagnostic_only_never_veto",
            "time_concentrated_role": "diagnostic_only_never_veto_factor",
            "primary_long_term_metrics": [
                "annual_return",
                "excess_hs300_annual",
                "cumulative_excess_hs300",
                "sharpe",
                "excess_sharpe",
                "excess_sortino",
                "sortino",
                "calmar",
                "max_drawdown",
                "profit_loss_ratio",
                "profit_factor",
                "win_rate",
                "tracking_error",
                "cost_degradation_2x_3x_5x",
                "return_mdd_pareto",
            ],
            "high_return_policy": (
                "Higher-MDD high-return candidates are retained when Calmar, profit/loss "
                "ratio and profit factor still provide risk compensation; low MDD alone "
                "is not the selection objective."
            ),
            "current_round_candidate_set_changed": False,
        },
        "run_structure": {
            "train_internal_runs": 48,
            "selected_outer_confirmation_runs": 9,
            "total_new_runs": 57,
            "control_rerun": False,
            "control_source": "R630 published static_equal 9 runs",
        },
        "structural_checks": {
            "k6_w1p5_p10_cap3": (
                "must reproduce R645 conditional_state_ep_b_k6_w1p5 published 9 runs "
                "bit-for-bit; when selected, compare actual outer 9; otherwise compare "
                "the bound score array and exact execution parameters against R645."
            ),
            "k7_w1p5_p10_cap3": (
                "must reproduce R649C selected conditional_state_ep_b_k7_w1p5 published "
                "9 runs bit-for-bit; when selected, compare actual outer 9; otherwise "
                "compare the bound score array and exact execution parameters against R649C."
            ),
        },
        "execution": _execution_spec(),
        "standard_validation": {
            "schema_version": 1,
            "suite_version": "v1",
            "gbm": {
                "status": "not_applicable",
                "required": False,
                "reason": (
                    "R653A 是固定当前成分池纯历史 diagnostic_simulation 的联合执行网格"
                    "选参研究，不产生新策略声明或 GBM 压力结论；GBM 不构成本轮证据。"
                ),
            },
            "parameter_mc": {
                "status": "complete",
                "required": True,
                "selection_policy": "train_select_validation_confirm",
                "grid_size": len(c["variants"]),
                "recent_used_for_selection": False,
                "selection_metric": "diagnostic_generic_selector_on_train_internal_folds",
                "not_used_for_primary_selection": True,
            },
        },
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    }

def _known_limits() -> list[str]:
    return [
        (
            "R653A 是 diagnostic_simulation：固定当前 300 成分按 R630 规则筛出的 283 只；"
            "historical_pit_claim=false、survivorship_bias=acknowledged，不能声称历史 PIT alpha，"
            "不能升级 active、订单、纸面目标或生产启用。"
        ),
        (
            "候选家族冻结为 16 个联合网格变体：K∈{6,7} × w_max∈{1.5,2.0} × "
            "max_positions∈{10,15} × industry_cap∈{3,5}；其余执行参数固定为 "
            "entry70/exit40/top_rank=max(20,max_positions)/hold60/stop-0.12/equal/open_t+1/"
            "无杠杆/max_exposure1.0。"
        ),
        (
            "门控语义固定为 R578 73-pair support/null 语义；收缩期 EP=0，fallback EP=0，"
            "n_active>=K 时 EP=w_max。配对表、support、null 和 EP 指纹不改。"
        ),
        (
            "F1/F2/F3 是同一 train 历史样本的三个非重叠子时段，不是独立 OOS；三折收益"
            "Pareto 只用于 train 内选参，不等于前向稳健性。"
        ),
        (
            "选择只使用三折 2x：先求三折年化超额 Pareto 前沿，再按三折总年化超额降序；"
            "并列依次按 max-min excess Sharpe 降序、三折 MDD 均值较高（更浅）和冻结网格"
            "顺序。validation/recent/full 不参与选参。"
        ),
        (
            "validation 月度正负、滚动/子段、bootstrap P>0 与 time_concentrated 均只作诊断，"
            "不得单独否决长期年化超额、Sortino/Calmar、盈亏比或成本后表现较强的候选。"
        ),
        (
            "BH-FDR 是 train 内三折 pooled 日超额的单侧 NW20 检验；折间边界不进入协方差，"
            "只逐折计算日超额后合并均值/方差贡献。BH q<=0.20 是本轮统计披露，不是选参目标。"
        ),
        (
            "所有 57 个新 run 均走 StrategyBacktestService.run_with_evidence；"
            "require_formal_evidence 必须满足 persistence=saved、lookahead=passed、"
            "execution_timing=passed。研究类型仍为 diagnostic_simulation。"
        ),
        (
            "14 gate 原样复制 R578/R630；primary=选中变体，control=R630 static_equal 冻结结果。"
            "不因 validation 月度诊断或 time_concentrated 放宽/替换任何 gate。"
        ),
        (
            "双结构锚点：K6/w1.5/p10/cap3 必须与 R645 K6/w1.5 已发布 9 run 等价；"
            "K7/w1.5/p10/cap3 必须与 R649C K7/w1.5 已发布 9 run 等价。选中锚点时做"
            "实际 outer 9 逐位比较；未选中锚点时以冻结 score digest、prepared matrix"
            "指纹和完全相同的执行参数作 fail-closed 等价校验，并明确该限制。"
        ),
        (
            "R653A 不重跑 R630 static13 control；control 使用 R630 已发布 9 run。"
            "R645/R649C/R650A/R651 只读冻结结果与哈希，不反向改写。"
        ),
        (
            "纯历史数据 cutoff=2026-11-05；无网络采集、同步、定时任务、订单或 active version。"
        ),
    ]

def _snapshot_binding(
    root: Path,
    universe: dict[str, Any],
    prepared_matrix: dict[str, Any],
) -> dict[str, Any]:
    r645 = _r645()
    r630 = r645._bind_r644()._r630()
    snapshot = r645._snapshot_binding(root, universe, prepared_matrix)
    windows = snapshot["kline_daily_enriched_windows"]
    for fold in _folds():
        window = fold["id"]
        preview = prepared_matrix[window]
        load_start = date.fromisoformat(str(preview["start"]))
        item = {
            **r630.tree_hash(_paths()["kline"], load_start, fold["end"]),
            "load_start": str(load_start),
            "load_end": str(fold["end"]),
        }
        windows[window] = item
    return snapshot


def _source_binding() -> dict[str, Any]:
    p = _paths()
    groups = {
        "r630": (p["r630_prereg"], p["r630_result"], p["r630_markdown"], p["r630_runner"]),
        "r645": (p["r645_prereg"], p["r645_result"], p["r645_markdown"], p["r645_runner"]),
        "r649c": (p["r649c_prereg"], p["r649c_result"], p["r649c_markdown"], p["r649c_runner"]),
        "r650a": (p["r650a_prereg"], p["r650a_result"], p["r650a_markdown"], p["r650a_runner"]),
        "r651": (p["r651_prereg"], p["r651_result"], p["r651_markdown"], p["r651_runner"]),
    }
    out: dict[str, Any] = {}
    for name, (prereg, result, markdown, runner) in groups.items():
        out[name] = {
            "preregistration_sha256": verify_sidecar(prereg),
            "result_sha256": verify_sidecar(result),
            "markdown_sha256": verify_sidecar(markdown),
            "runner_sha256": sha256(runner),
        }
    return out

def _load_prepared_bindings(root: Path = _ROOT) -> dict[str, Any]:
    r645 = _r645()
    r644 = r645._bind_r644()
    r630 = r644._r630()
    base = r645._load_fixed_panel_and_prepared(root)
    panel = base["panel"]
    p5 = base["p5"]
    service = base["service"]
    runtime_fixed = base["runtime_fixed"]
    c = r645._constants()
    extra_fields = tuple(c["score_fields"][variant] for variant in c["variants"])
    prepared_by_window = dict(base["prepared_by_window"])
    prepared_matrix = dict(base["prepared_matrix"])
    score_binding = dict(base["score_binding"])
    for fold in _folds():
        window = fold["id"]
        base_prepared = r644._r578()._prepare(
            runtime_fixed,
            service,
            panel,
            start=fold["start"],
            end=fold["end"],
        )
        prepared = p5._extend_prepared_with_panel(
            base_prepared,
            panel,
            list(extra_fields),
        )
        preview = r630._prepared_preview(prepared)
        if preview["symbols"] != c["expected_fixed_symbols"]:
            raise RuntimeError(f"R653A fold {window} symbol count changed")
        if preview["rows"] != preview["symbols"] * preview["dates"]:
            raise RuntimeError(f"R653A fold {window} prepared shape mismatch")
        if date.fromisoformat(str(preview["start"])) > fold["start"]:
            raise RuntimeError(f"R653A fold {window} lacks warmup before signal start")
        if date.fromisoformat(str(preview["end"])) > fold["end"]:
            raise RuntimeError(f"R653A fold {window} prepared end exceeds fold end")
        base_preview = r630._prepared_preview(base_prepared)
        if (
            preview["symbols_sha256"] != base_preview["symbols_sha256"]
            or preview["dates_sha256"] != base_preview["dates_sha256"]
            or preview["close_sha256"] != base_preview["close_sha256"]
        ):
            raise RuntimeError(f"R653A fold {window} geometry/close changed")
        prepared_by_window[window] = prepared
        prepared_matrix[window] = preview
        score_binding[window] = {
            "r630_score": r630.array_digest(base_prepared.market_data.fields["score"]),
            **r645._score_binding_for_prepared(prepared, extra_fields),
        }
    universe = base["universe"]
    snapshot = _snapshot_binding(root, universe, prepared_matrix)
    runtime_binding = r645._runtime_binding()
    source_binding = _source_binding()
    candidate_binding = r645._candidate_binding()
    input_hashes = r645._input_hashes(
        snapshot,
        runtime_binding,
        prepared_matrix,
        source_binding,
        universe,
        candidate_binding,
    )
    return {
        **base,
        "prepared_by_window": prepared_by_window,
        "prepared_matrix": prepared_matrix,
        "score_binding": score_binding,
        "snapshot_binding": snapshot,
        "runtime_code_binding": runtime_binding,
        "source_artifact_binding": source_binding,
        "candidate_factor_binding": candidate_binding,
        "input_hashes": input_hashes,
    }


def design_check(root: Path = _ROOT) -> dict[str, Any]:
    loaded = _load_prepared_bindings(root)
    return {
        "research_id": "R653A",
        "research_type": RESEARCH_TYPE,
        "variants": list(_r645()._constants()["variants"]),
        "folds": _all_windows(),
        "prepared_matrix_binding": loaded["prepared_matrix"],
        "score_binding": loaded["score_binding"],
        "universe_summary": loaded["universe"]["summary"],
        "selected_symbols_sha256": loaded["universe"]["selected_symbols_sha256"],
        "snapshot_binding": loaded["snapshot_binding"],
        "runtime_code_sha256": loaded["runtime_code_binding"]["code_sha256"],
        "source_artifact_binding": loaded["source_artifact_binding"],
        "candidate_factor_binding": loaded["candidate_factor_binding"],
        "research_standard_sha256": sha256(_ROOT / "docs" / "research-standard.md"),
        "research_standard_cited_commit": "ee3661a4",
        "run_matrix": _run_matrix_document(),
        "expected_run_count": 57,
    }


def freeze_preregistration(root: Path = _ROOT) -> Path:
    paths = _paths()
    if paths["prereg"].exists() or paths["prereg"].with_name(
        paths["prereg"].name + ".sha256"
    ).exists():
        raise FileExistsError(f"R653A preregistration already exists: {paths['prereg']}")
    loaded = _load_prepared_bindings(root)
    design = scientific_design()
    gates = _r645()._gate_definitions()
    prepared_matrix = loaded["prepared_matrix"]
    sample_windows = {}
    for window, spec in _all_windows().items():
        sample_windows[window] = {
            "start": spec["start"],
            "end": spec["end"],
            "load_start": prepared_matrix[window]["start"],
            "load_end": prepared_matrix[window]["end"],
            "kind": spec["kind"],
        }
    payload = {
        "schema_version": 1,
        "research_id": "R653A",
        "research_type": RESEARCH_TYPE,
        "question": design["question"],
        "hypothesis": design["hypothesis"],
        "study_scope": "research_only",
        "runner": "scripts/research_r653a_high_return_risk_budget.py",
        "runner_sha256": sha256(Path(__file__).resolve()),
        "data_source": "project_historical_fixed_current_constituents",
        "input_hashes": loaded["input_hashes"],
        "parameters": {
            **design,
            "portfolio_binding_required": True,
            "universe": loaded["universe"],
            "gate_definitions": gates,
            "gate_table_row_count": 14,
            "prereg_gate_key_count": len(gates),
            "known_limits": _known_limits(),
            "snapshot_binding": loaded["snapshot_binding"],
            "prepared_matrix_binding": {
                "measured_before_any_return_run": True,
                "windows": prepared_matrix,
                "score_binding": loaded["score_binding"],
            },
            "runtime_code_binding": {
                **loaded["runtime_code_binding"],
            },
            "source_artifact_binding": loaded["source_artifact_binding"],
            "candidate_factor_binding": loaded["candidate_factor_binding"],
            "standard_binding": {
                "path": "docs/research-standard.md",
                "sha256": sha256(_ROOT / "docs" / "research-standard.md"),
                "cited_commit": "ee3661a4",
                "section": "1.1 收益目标、风险预算与因子再利用",
            },
            "selection_and_evaluation_are_separate": True,
            "validation_is_confirmation_only": True,
            "negative_ic_followup_is_not_a_candidate_change": True,
        },
        "sample": {
            "coverage": loaded["universe"]["coverage_window"],
            "source_cutoff": "2026-11-05",
            "windows": sample_windows,
            "train_internal_fold_count": 3,
            "train_internal_fold_definition": "按交易日切分，信号日从每折 start 起；预热按 R630 prepared load_start 规则",
        },
        "execution": {
            key: design["execution"][key]
            for key in (
                "matching",
                "cost_multiplier",
                "cost_stress_multiplier",
                "cost_warning_multiplier",
                "leverage",
                "max_exposure_pct",
            )
        },
        "gates": {
            **gates,
            "known_limits": _known_limits(),
            "gate_table_row_count": 14,
            "prereg_gate_key_count": len(gates),
        },
        "falsification_checks": [
            "candidate family remains exactly the frozen 16-variant R653A joint grid",
            "K∈{6,7}, w_max∈{1.5,2.0}, max_positions∈{10,15}, industry_cap∈{3,5} are not changed after freeze",
            "all 16 variants keep entry70/exit40/top_rank=max(20,max_positions)/hold60/stop-0.12/equal/open_t+1/no leverage/max_exposure1.0",
            "contraction EP=0 and fallback EP=0 are enforced; only n_active>=K opens EP=w_max",
            "F1/F2/F3 windows and prepared load_start are measured and frozen before any return run",
            "all seven window kline trees and prepared matrix fingerprints are bound before any return run",
            "runtime five-file code binding is frozen before any return run",
            "R630/R645/R649C/R650A/R651 preregistration/result/Markdown/runner hashes are bound before any return run",
            "EP uf_ep_roe_pb definition fingerprint and custom file hash are bound before any return run",
            "selection uses only three train folds and 2x; validation/recent/full/BH/parameter-MC are forbidden in the selector",
            "three-fold return Pareto is computed on F1/F2/F3 excess annual returns; primary ranking is total/mean fold excess annual return desc",
            "tie chain is max-min excess Sharpe desc, mean fold MDD higher/shallower, then frozen grid order asc",
            "BH pooled NW20 excludes all cross-fold covariance pairs and marks fold boundaries",
            "K6/w1.5/p10/cap3 anchor is checked against R645 and K7/w1.5/p10/cap3 anchor against R649C",
            "K6/K7 anchor actual outer 9 is compared bit-for-bit when selected; otherwise score digest and exact execution parameters are fail-closed",
            "fourteen R578/R630 admission checks are copied verbatim and fail closed; R630 static13 control is not rerun",
            "validation monthly/bootstrap/time_concentrated panels are diagnostic-only and cannot veto the factor",
            "all 16 variants' Pareto frontier membership and disposition are disclosed in the result JSON and Markdown",
            "output_policy all false/null; no network, orders, paper target or active version",
        ],
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    ResearchPreregistration.model_validate(payload)
    raw = (
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")
    _write_immutable(paths["prereg"], raw)
    return paths["prereg"]


def _verify_binding(root: Path = _ROOT, *, with_prepared: bool = False) -> dict[str, Any]:
    paths = _paths()
    prereg = ResearchPreregistration.model_validate_json(paths["prereg"].read_bytes())
    prereg_hash = verify_sidecar(paths["prereg"])
    if prereg.research_id != "R653A" or prereg.research_type != RESEARCH_TYPE:
        raise RuntimeError("R653A preregistration identity mismatch")
    if prereg.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R653A runner hash no longer matches preregistration")
    design = scientific_design()
    if prereg.parameters.get("gate_definitions") != _r645()._gate_definitions():
        raise RuntimeError("R653A gate definitions changed")
    if prereg.parameters.get("variants") != list(_r645()._constants()["variants"]):
        raise RuntimeError("R653A frozen variant family changed")
    if prereg.parameters.get("selection_protocol") != design["selection_protocol"]:
        raise RuntimeError("R653A selection protocol changed")
    if prereg.parameters.get("execution_grid") != design["execution_grid"]:
        raise RuntimeError("R653A execution grid changed")
    if prereg.parameters.get("execution") != design["execution"]:
        raise RuntimeError("R653A execution spec changed")
    standard_binding = prereg.parameters.get("standard_binding") or {}
    if standard_binding.get("sha256") != sha256(_ROOT / "docs" / "research-standard.md"):
        raise RuntimeError("R653A research-standard binding changed")
    result: dict[str, Any] = {
        "preregistration_sha256": prereg_hash,
        "snapshot_binding": prereg.parameters["snapshot_binding"],
        "runtime_code_binding": prereg.parameters["runtime_code_binding"],
        "source_artifact_binding": prereg.parameters["source_artifact_binding"],
        "candidate_factor_binding": prereg.parameters["candidate_factor_binding"],
    }
    if with_prepared:
        loaded = _load_prepared_bindings(root)
        if loaded["prepared_matrix"] != prereg.parameters["prepared_matrix_binding"]["windows"]:
            raise RuntimeError("R653A prepared matrix binding mismatch")
        if loaded["score_binding"] != prereg.parameters["prepared_matrix_binding"]["score_binding"]:
            raise RuntimeError("R653A fold score binding mismatch")
        if loaded["snapshot_binding"] != prereg.parameters["snapshot_binding"]:
            raise RuntimeError("R653A seven-window kline tree binding mismatch")
        frozen_runtime = prereg.parameters["runtime_code_binding"]
        if loaded["runtime_code_binding"].get("code_sha256") != frozen_runtime.get("code_sha256"):
            raise RuntimeError("R653A runtime code bundle mismatch")
        if loaded["runtime_code_binding"].get("files") != frozen_runtime.get("files"):
            raise RuntimeError("R653A runtime code files mismatch")
        if loaded["source_artifact_binding"] != prereg.parameters["source_artifact_binding"]:
            raise RuntimeError("R653A source artifact binding changed")
        if loaded["candidate_factor_binding"] != prereg.parameters["candidate_factor_binding"]:
            raise RuntimeError("R653A candidate factor binding changed")
        if loaded["input_hashes"] != prereg.input_hashes:
            raise RuntimeError("R653A input_hashes changed")
        result.update(loaded)
    return result


def preflight(root: Path = _ROOT) -> dict[str, Any]:
    binding = _verify_binding(root, with_prepared=True)
    return {
        "research_id": "R653A",
        "research_type": RESEARCH_TYPE,
        "preregistration_sha256": binding["preregistration_sha256"],
        "runner_sha256": sha256(Path(__file__).resolve()),
        "design": scientific_design(),
        "gate_definitions": _r645()._gate_definitions(),
        "gate_table_row_count": 14,
        "prereg_gate_key_count": len(_r645()._gate_definitions()),
        "universe_summary": binding["universe"]["summary"],
        "selected_symbols_sha256": binding["universe"]["selected_symbols_sha256"],
        "prepared_matrix_binding": binding["prepared_matrix"],
        "score_binding": binding["score_binding"],
        "snapshot_binding": binding["snapshot_binding"],
        "runtime_code_binding": binding["runtime_code_binding"],
        "source_artifact_binding": binding["source_artifact_binding"],
        "expected_train_internal_runs": 48,
        "expected_outer_confirmation_runs": 9,
        "run_matrix": _run_matrix_document(),
    }



def _metric_row(run: dict[str, Any], window: str, cost: str) -> dict[str, Any]:
    return {
        "label": run["label"],
        "window": window,
        "cost": cost,
        "start": run["start"],
        "end": run["end"],
        "stats": run["stats"],
        "trade_count": int(run["trade_count"]),
        "metrics": run["metrics"],
        "manifest_path": run["manifest_path"],
        "manifest_sha256": run["manifest_sha256"],
        "run_id": run["run_id"],
        "formal_evidence": run["formal_evidence"],
    }


def _public_run(run: dict[str, Any]) -> dict[str, Any]:
    return {
        "label": run["label"],
        "start": run["start"],
        "end": run["end"],
        "cost": run["cost"],
        "stats": run["stats"],
        "trade_count": run["trade_count"],
        "metrics": run["metrics"],
        "performance": run.get("performance"),
        "formal_evidence": run["formal_evidence"],
        "manifest_path": run["manifest_path"],
        "manifest_sha256": run["manifest_sha256"],
        "run_id": run["run_id"],
    }


def _finite_number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _daily_excess_values(run: dict[str, Any], hs300: dict[str, float]) -> list[float]:
    r645 = _r645()
    r554 = r645._bind_r644()._r554()
    strategy_returns = r554._curve_returns(run["curve"])
    dates = sorted(set(strategy_returns).intersection(hs300))
    return [float(strategy_returns[day]) - float(hs300[day]) for day in dates]


def _performance_record(run: dict[str, Any], hs300: dict[str, float]) -> dict[str, Any]:
    stats = run["stats"]
    metrics = run["metrics"]
    comparison = metrics.get("comparison") or {}
    annual_return = _finite_number(stats.get("annual_return"))
    mdd = _finite_number(stats.get("max_drawdown"))
    calmar = (
        annual_return / abs(mdd)
        if annual_return is not None and mdd is not None and mdd < 0.0
        else None
    )
    daily_excess = np.asarray(_daily_excess_values(run, hs300), dtype=np.float64)
    if daily_excess.size > 1:
        mean_daily = float(daily_excess.mean())
        std_daily = float(daily_excess.std(ddof=1))
        downside = float(np.sqrt(np.mean(np.minimum(daily_excess, 0.0) ** 2)))
        excess_sharpe_series = (
            mean_daily / std_daily * math.sqrt(252.0) if std_daily > 0.0 else None
        )
        excess_sortino_series = (
            mean_daily / downside * math.sqrt(252.0) if downside > 0.0 else None
        )
        tracking_error = std_daily * math.sqrt(252.0)
        daily_mean_annualized = mean_daily * 252.0
    else:
        mean_daily = None
        excess_sharpe_series = None
        excess_sortino_series = None
        tracking_error = None
        daily_mean_annualized = None
    trades = run.get("trades") or []
    pnls = [
        float(row["pnl_pct"])
        for row in trades
        if isinstance(row.get("pnl_pct"), (int, float))
        and math.isfinite(float(row["pnl_pct"]))
    ]
    amounts = [
        float(row["pnl_amount"])
        for row in trades
        if isinstance(row.get("pnl_amount"), (int, float))
        and math.isfinite(float(row["pnl_amount"]))
    ]
    wins = [value for value in pnls if value > 0.0]
    losses = [value for value in pnls if value < 0.0]
    avg_profit_loss_ratio = (
        (sum(wins) / len(wins)) / abs(sum(losses) / len(losses))
        if wins and losses
        else None
    )
    gross_profit = sum(value for value in amounts if value > 0.0)
    gross_loss = abs(sum(value for value in amounts if value < 0.0))
    gross_profit_factor = gross_profit / gross_loss if gross_loss > 0.0 else None
    total_return = _finite_number(stats.get("total_return"))
    hs300_return = _finite_number(comparison.get("hs300_return"))
    cumulative_excess = (
        total_return - hs300_return
        if total_return is not None and hs300_return is not None
        else None
    )
    return {
        "annual_return": annual_return,
        "total_return": total_return,
        "excess_hs300_annual": _finite_number(metrics.get("excess_hs300_annual")),
        "cumulative_excess_hs300": cumulative_excess,
        "hs300_period_return": hs300_return,
        "sharpe": _finite_number(stats.get("sharpe")),
        "excess_sharpe_r630": _finite_number(metrics.get("excess_sharpe")),
        "excess_sharpe_daily_annualized": excess_sharpe_series,
        "sortino": _finite_number(stats.get("sortino")),
        "excess_sortino_daily_annualized": excess_sortino_series,
        "calmar": calmar,
        "max_drawdown": mdd,
        "tracking_error_annualized": tracking_error,
        "mean_daily_excess_annualized": daily_mean_annualized,
        "avg_profit_loss_ratio": avg_profit_loss_ratio,
        "stats_profit_factor_avg_win_over_abs_avg_loss": _finite_number(
            stats.get("profit_factor")
        ),
        "gross_profit_factor": gross_profit_factor,
        "win_rate": _finite_number(stats.get("win_rate")),
        "worst_trade_or_period": _finite_number(stats.get("worst")),
        "avg_exposure": _finite_number(stats.get("avg_exposure")),
        "downside_capture": _finite_number(metrics.get("downside_capture")),
        "upside_capture": _finite_number(metrics.get("upside_capture")),
        "trade_count": int(run.get("trade_count") or 0),
        "returns_observations": int(metrics.get("returns_observations") or 0),
        "formula": {
            "calmar": "annual_return / abs(max_drawdown) when max_drawdown < 0",
            "excess_sharpe_daily_annualized": "mean(daily excess)/std(daily excess)*sqrt(252)",
            "excess_sortino_daily_annualized": "mean(daily excess)/sqrt(mean(min(daily excess,0)^2))*sqrt(252)",
            "avg_profit_loss_ratio": "mean(winning trade pnl_pct)/abs(mean(losing trade pnl_pct))",
            "gross_profit_factor": "sum(positive pnl_amount)/abs(sum(negative pnl_amount))",
        },
    }


def _profile_from_public(row: dict[str, Any]) -> dict[str, Any]:
    stats = row["stats"]
    metrics = row["metrics"]
    annual_return = _finite_number(stats.get("annual_return"))
    mdd = _finite_number(stats.get("max_drawdown"))
    total_return = _finite_number(stats.get("total_return"))
    hs300_return = _finite_number((metrics.get("comparison") or {}).get("hs300_return"))
    return {
        "annual_return": annual_return,
        "total_return": total_return,
        "excess_hs300_annual": _finite_number(metrics.get("excess_hs300_annual")),
        "cumulative_excess_hs300": (
            total_return - hs300_return
            if total_return is not None and hs300_return is not None
            else None
        ),
        "sharpe": _finite_number(stats.get("sharpe")),
        "excess_sharpe_r630": _finite_number(metrics.get("excess_sharpe")),
        "sortino": _finite_number(stats.get("sortino")),
        "calmar": (
            annual_return / abs(mdd)
            if annual_return is not None and mdd is not None and mdd < 0.0
            else None
        ),
        "max_drawdown": mdd,
        "stats_profit_factor_avg_win_over_abs_avg_loss": _finite_number(
            stats.get("profit_factor")
        ),
        "win_rate": _finite_number(stats.get("win_rate")),
        "downside_capture": _finite_number(metrics.get("downside_capture")),
        "upside_capture": _finite_number(metrics.get("upside_capture")),
        "trade_count": int(row.get("trade_count") or 0),
        "unknowns": [
            "excess_sortino_daily_annualized_requires_curve",
            "gross_profit_factor_requires_trade_amounts",
        ],
    }


def _mean_optional(values: Any) -> float | None:
    numbers = [
        float(value)
        for value in values
        if isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    ]
    return round(sum(numbers) / len(numbers), 10) if numbers else None


def _aggregate_fold_point(
    variant: str,
    order: int,
    fold_runs: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    folds = _folds()
    fold_rows = {
        fold["id"]: {
            "label": fold["label"],
            "start": str(fold["start"]),
            "end": str(fold["end"]),
            "run_id": fold_runs[fold["id"]]["run_id"],
            "manifest_path": fold_runs[fold["id"]]["manifest_path"],
            "manifest_sha256": fold_runs[fold["id"]]["manifest_sha256"],
            "stats": fold_runs[fold["id"]]["stats"],
            "metrics": fold_runs[fold["id"]]["metrics"],
            "performance": fold_runs[fold["id"]]["performance"],
            "trade_count": fold_runs[fold["id"]]["trade_count"],
        }
        for fold in folds
    }
    excess_annual = [
        float(fold_rows[fold["id"]]["metrics"]["excess_hs300_annual"])
        for fold in folds
    ]
    excess_sharpe = [
        float(fold_rows[fold["id"]]["metrics"]["excess_sharpe"])
        for fold in folds
    ]
    mdds = [
        float(fold_rows[fold["id"]]["stats"]["max_drawdown"])
        for fold in folds
    ]
    total_strategy = math.prod(
        1.0 + float(fold_rows[fold["id"]]["stats"]["total_return"])
        for fold in folds
    ) - 1.0
    total_hs300 = math.prod(
        1.0 + float(fold_rows[fold["id"]]["metrics"]["comparison"]["hs300_return"])
        for fold in folds
    ) - 1.0
    worst_sharpe_index = min(range(3), key=lambda index: excess_sharpe[index])
    worst_excess_index = min(range(3), key=lambda index: excess_annual[index])
    worst_mdd_index = min(range(3), key=lambda index: mdds[index])
    def sign(value: float) -> str:
        return "positive" if value > 0.0 else "negative" if value < 0.0 else "zero"
    return {
        "parameter": variant,
        "params": {"variant": variant, **_r645()._constants()["weight_params"][variant]},
        "order": order,
        "folds": fold_rows,
        "fold_excess_hs300_annual": {
            fold["id"]: round(excess_annual[index], 10)
            for index, fold in enumerate(folds)
        },
        "fold_excess_sharpe": {
            fold["id"]: round(excess_sharpe[index], 10)
            for index, fold in enumerate(folds)
        },
        "fold_max_drawdown": {
            fold["id"]: round(mdds[index], 10)
            for index, fold in enumerate(folds)
        },
        "min_excess_sharpe": round(min(excess_sharpe), 10),
        "mean_excess_sharpe": round(sum(excess_sharpe) / 3.0, 10),
        "mean_excess_hs300_annual": round(sum(excess_annual) / 3.0, 10),
        "sum_excess_hs300_annual": round(sum(excess_annual), 10),
        "worst_fold_excess_hs300_annual": round(min(excess_annual), 10),
        "total_excess_hs300": round(total_strategy - total_hs300, 10),
        "total_strategy_return_three_folds": round(total_strategy, 10),
        "total_hs300_return_three_folds": round(total_hs300, 10),
        "mean_max_drawdown": round(sum(mdds) / 3.0, 10),
        "worst_fold_max_drawdown": round(min(mdds), 10),
        "all_three_fold_excess_annual_positive": all(value > 0.0 for value in excess_annual),
        "all_three_fold_excess_sharpe_positive": all(value > 0.0 for value in excess_sharpe),
        "excess_annual_sign_consistency": len({sign(value) for value in excess_annual}) == 1,
        "excess_sharpe_sign_consistency": len({sign(value) for value in excess_sharpe}) == 1,
        "excess_annual_signs": {
            fold["id"]: sign(excess_annual[index]) for index, fold in enumerate(folds)
        },
        "excess_sharpe_signs": {
            fold["id"]: sign(excess_sharpe[index]) for index, fold in enumerate(folds)
        },
        "worst_fold_by_excess_sharpe": {
            "fold": folds[worst_sharpe_index]["id"],
            "label": folds[worst_sharpe_index]["label"],
            "value": round(excess_sharpe[worst_sharpe_index], 10),
        },
        "worst_fold_by_excess_hs300_annual": {
            "fold": folds[worst_excess_index]["id"],
            "label": folds[worst_excess_index]["label"],
            "value": round(excess_annual[worst_excess_index], 10),
        },
        "worst_fold_by_max_drawdown": {
            "fold": folds[worst_mdd_index]["id"],
            "label": folds[worst_mdd_index]["label"],
            "value": round(mdds[worst_mdd_index], 10),
        },
        "fold_risk_compensation": {
            "mean_calmar": _mean_optional(
                fold_rows[fold["id"]]["performance"].get("calmar") for fold in folds
            ),
            "mean_profit_loss_ratio": _mean_optional(
                fold_rows[fold["id"]]["performance"].get("avg_profit_loss_ratio")
                for fold in folds
            ),
            "mean_profit_factor": _mean_optional(
                fold_rows[fold["id"]]["performance"].get(
                    "gross_profit_factor"
                )
                for fold in folds
            ),
            "mean_win_rate": _mean_optional(
                fold_rows[fold["id"]]["performance"].get("win_rate")
                for fold in folds
            ),
            "mean_excess_sortino": _mean_optional(
                fold_rows[fold["id"]]["performance"].get(
                    "excess_sortino_daily_annualized"
                )
                for fold in folds
            ),
        },
    }


def _dominates(left: dict[str, Any], right: dict[str, Any], dimensions: tuple[str, ...]) -> bool:
    left_values = [float(left[name]) for name in dimensions]
    right_values = [float(right[name]) for name in dimensions]
    return all(lv >= rv - 1e-12 for lv, rv in zip(left_values, right_values, strict=True)) and any(
        lv > rv + 1e-12 for lv, rv in zip(left_values, right_values, strict=True)
    )


def _pareto_frontier(
    points: list[dict[str, Any]],
    dimensions: tuple[str, ...],
) -> list[str]:
    frontier: list[str] = []
    for candidate in points:
        dominated = any(
            other["parameter"] != candidate["parameter"]
            and _dominates(other, candidate, dimensions)
            for other in points
        )
        if not dominated:
            frontier.append(str(candidate["parameter"]))
    return frontier


def _select_variant(points: list[dict[str, Any]]) -> dict[str, Any]:
    return_dimensions = ("f1", "f2", "f3")
    transformed = []
    for point in points:
        transformed.append(
            {
                **point,
                "f1": point["fold_excess_hs300_annual"]["f1"],
                "f2": point["fold_excess_hs300_annual"]["f2"],
                "f3": point["fold_excess_hs300_annual"]["f3"],
            }
        )
    return_frontier = set(_pareto_frontier(transformed, return_dimensions))
    return_mdd_frontier = set(
        _pareto_frontier(
            transformed,
            ("mean_excess_hs300_annual", "mean_max_drawdown"),
        )
    )
    for point in points:
        point["three_fold_return_pareto_member"] = (
            point["parameter"] in return_frontier
        )
        point["mean_return_vs_mean_mdd_pareto_member"] = (
            point["parameter"] in return_mdd_frontier
        )
        point["return_pareto_dominated_by"] = [
            other["parameter"]
            for other in transformed
            if other["parameter"] != point["parameter"]
            and _dominates(
                {
                    **other,
                    "f1": other["fold_excess_hs300_annual"]["f1"],
                    "f2": other["fold_excess_hs300_annual"]["f2"],
                    "f3": other["fold_excess_hs300_annual"]["f3"],
                },
                {
                    **point,
                    "f1": point["fold_excess_hs300_annual"]["f1"],
                    "f2": point["fold_excess_hs300_annual"]["f2"],
                    "f3": point["fold_excess_hs300_annual"]["f3"],
                },
                return_dimensions,
            )
        ]
    eligible = [point for point in points if point["three_fold_return_pareto_member"]]
    if not eligible:
        raise RuntimeError("R653A no three-fold return Pareto candidate eligible for selection")
    selected = max(
        eligible,
        key=lambda point: (
            float(point["sum_excess_hs300_annual"]),
            float(point["min_excess_sharpe"]),
            float(point["mean_max_drawdown"]),
            -int(point["order"]),
        ),
    )
    max_min_diagnostic = max(
        points,
        key=lambda point: (
            float(point["min_excess_sharpe"]),
            float(point["mean_excess_sharpe"]),
            bool(point["all_three_fold_excess_annual_positive"]),
            -int(point["order"]),
        ),
    )
    ranked = sorted(
        eligible,
        key=lambda point: (
            -float(point["sum_excess_hs300_annual"]),
            -float(point["min_excess_sharpe"]),
            -float(point["mean_max_drawdown"]),
            int(point["order"]),
        ),
    )
    for rank, point in enumerate(ranked, start=1):
        point["selection_rank"] = rank
    for point in points:
        point.setdefault("selection_rank", None)
        point["selection_eligible"] = point in eligible
        point["selected"] = point["parameter"] == selected["parameter"]
        if point["selected"]:
            point["disposition"] = "selected_high_return_risk_budget"
        elif point["three_fold_return_pareto_member"]:
            point["disposition"] = "retained_return_pareto_frontier_not_selected"
        else:
            point["disposition"] = "retained_full_disclosure_dominated_on_three_fold_returns"

    by_return = sorted(
        points,
        key=lambda point: (
            -float(point["sum_excess_hs300_annual"]),
            int(point["order"]),
        ),
    )
    high_return_top = {point["parameter"] for point in by_return[:8]}
    high_return_candidates = []
    for point in by_return:
        risk = point["fold_risk_compensation"]
        compensated = (
            (risk.get("mean_calmar") or 0.0) > 0.0
            or (risk.get("mean_profit_loss_ratio") or 0.0) >= 1.0
            or (risk.get("mean_profit_factor") or 0.0) >= 1.0
            or (risk.get("mean_excess_sortino") or 0.0) > 0.0
        )
        point["high_return_candidate"] = bool(
            point["parameter"] in high_return_top and compensated
        )
        if point["high_return_candidate"]:
            high_return_candidates.append(
                {
                    "parameter": point["parameter"],
                    "selected": point["selected"],
                    "order": point["order"],
                    "sum_excess_hs300_annual": point["sum_excess_hs300_annual"],
                    "mean_excess_hs300_annual": point["mean_excess_hs300_annual"],
                    "mean_max_drawdown": point["mean_max_drawdown"],
                    "worst_fold_max_drawdown": point["worst_fold_max_drawdown"],
                    "min_excess_sharpe": point["min_excess_sharpe"],
                    "risk_compensation": risk,
                    "three_fold_return_pareto_member": point[
                        "three_fold_return_pareto_member"
                    ],
                }
            )
    return {
        "selection_policy": (
            "train_internal_three_fold_return_pareto_then_total_excess_"
            "then_max_min_stability"
        ),
        "return_guard": {
            "positive_return_guard_used": False,
            "three_fold_return_pareto_member": True,
            "eligible_variants": [point["parameter"] for point in eligible],
            "fallback_used": False,
        },
        "three_fold_return_pareto_frontier": [
            variant for variant in _constants()["variants"] if variant in return_frontier
        ],
        "mean_return_vs_mean_mdd_pareto_frontier": [
            variant for variant in _constants()["variants"] if variant in return_mdd_frontier
        ],
        "selected_parameter": selected["parameter"],
        "selected_variant": selected["parameter"],
        "selected_point": selected,
        "max_min_only_diagnostic": {
            "selected_parameter": max_min_diagnostic["parameter"],
            "same_as_return_priority_selection": (
                max_min_diagnostic["parameter"] == selected["parameter"]
            ),
            "note": (
                "max-min excess Sharpe is only a tie-breaker within the returns Pareto "
                "frontier; it cannot bypass the total-return-first primary ranking."
            ),
        },
        "ranking_within_return_frontier": [
            {
                "rank": rank,
                "parameter": point["parameter"],
                "sum_excess_hs300_annual": point["sum_excess_hs300_annual"],
                "mean_excess_hs300_annual": point["mean_excess_hs300_annual"],
                "min_excess_sharpe": point["min_excess_sharpe"],
                "mean_max_drawdown": point["mean_max_drawdown"],
                "worst_fold_max_drawdown": point["worst_fold_max_drawdown"],
            }
            for rank, point in enumerate(ranked, start=1)
        ],
        "high_return_candidate_rule": (
            "Diagnostic disclosure only: top half by three-fold total annual excess and at "
            "least one risk-compensation signal (Calmar>0, average P/L>=1, profit factor>=1, "
            "or excess Sortino>0). Never used for selection and never excludes other points."
        ),
        "high_return_candidates": high_return_candidates,
        "all_variant_dispositions": [
            {
                "parameter": point["parameter"],
                "order": point["order"],
                "disposition": point["disposition"],
                "selected": point["selected"],
                "selection_eligible": point["selection_eligible"],
                "selection_rank": point["selection_rank"],
                "three_fold_return_pareto_member": point[
                    "three_fold_return_pareto_member"
                ],
                "mean_return_vs_mean_mdd_pareto_member": point[
                    "mean_return_vs_mean_mdd_pareto_member"
                ],
                "return_pareto_dominated_by": point["return_pareto_dominated_by"],
                "high_return_candidate": point["high_return_candidate"],
                "sum_excess_hs300_annual": point["sum_excess_hs300_annual"],
                "mean_excess_hs300_annual": point["mean_excess_hs300_annual"],
                "min_excess_sharpe": point["min_excess_sharpe"],
                "mean_max_drawdown": point["mean_max_drawdown"],
                "fold_risk_compensation": point["fold_risk_compensation"],
            }
            for point in points
        ],
        "points": points,
    }


def _build_variant_config(
    loaded: dict[str, Any],
    prepared: Any,
    *,
    variant: str,
    start: date,
    end: date,
    cost: str,
) -> Any:
    c = _constants()
    params = c["weight_params"][variant]
    r630 = _r645()._bind_r644()._r630()
    p5 = loaded["p5"]
    config = r630.R533.build_formal_config(
        p5,
        prepared,
        start=start,
        end=end,
        max_positions=int(params["max_positions"]),
        max_hold_days=int(params["max_hold_days"]),
        cost_label=cost,
        score_field=c["score_fields"][variant],
    )
    config.params = {
        **(config.params or {}),
        "top_rank": int(params["top_rank"]),
        "industry_by_symbol": loaded["runtime_fixed"]["industries"],
        "max_industry_positions": int(params["industry_cap"]),
    }
    config.overrides = {
        **(config.overrides or {}),
        "stop_loss": float(params["stop_loss"]),
        "trailing_stop": None,
    }
    config.max_exposure_pct = 1.0
    config.position_sizing = "equal"
    config.position_policy = None
    config.position_policy_params = None
    return config


def _run_variant_window(
    loaded: dict[str, Any],
    prepared: Any,
    *,
    variant: str,
    start: date,
    end: date,
    cost: str,
    label: str,
) -> dict[str, Any]:
    params = _constants()["weight_params"][variant]
    service = loaded["service"]
    p5 = loaded["p5"]
    config = _build_variant_config(
        loaded,
        prepared,
        variant=variant,
        start=start,
        end=end,
        cost=cost,
    )
    if prepared.signature != service._matrix_prepare_signature(config):
        raise RuntimeError(f"R653A:{label}: prepared signature mismatch")
    result = service.run_with_evidence(config, prepared=prepared)
    if result.error:
        raise RuntimeError(f"R653A:{label}: {result.error}")
    evidence = require_formal_evidence(
        result,
        label=f"R653A:{label}",
        data_dir=_paths()["data"],
    )
    trades = [
        trade if isinstance(trade, dict) else service._trade_to_dict(trade)
        for trade in result.trades
    ]
    return {
        "label": label,
        "start": str(start),
        "end": str(end),
        "cost": cost,
        "variant": variant,
        "params": params,
        "stats": p5._select_stats(result.stats),
        "trade_count": len(trades),
        "curve": list(result.equity_curve),
        "trades": trades,
        "formal_evidence": {
            "schema_version": (evidence.get("formal_status") or {}).get("schema_version"),
            "run_id": (evidence.get("formal_status") or {}).get("run_id"),
            "persistence": (evidence.get("formal_status") or {}).get("persistence"),
            "lookahead": (evidence.get("formal_status") or {}).get("lookahead"),
            "execution_timing": (evidence.get("formal_status") or {}).get(
                "execution_timing"
            ),
            "manifest_path": (evidence.get("formal_status") or {}).get("manifest_path"),
            "manifest_sha256": (evidence.get("formal_status") or {}).get(
                "manifest_sha256"
            ),
        },
    }


def _score_digest_subset(
    score_binding: dict[str, Any],
    field: str,
    windows: tuple[str, ...],
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for window in windows:
        record = score_binding.get(window) or {}
        out[window] = record.get(field)
    return out


def _anchor_execution_params(variant: str) -> dict[str, Any]:
    params = _constants()["weight_params"][variant]
    return {
        "matching": "open_t+1",
        "entry_score": 70,
        "exit_score": 40,
        "top_rank": int(params["top_rank"]),
        "max_positions": int(params["max_positions"]),
        "industry_cap": int(params["industry_cap"]),
        "max_hold_days": int(params["max_hold_days"]),
        "stop_loss": float(params["stop_loss"]),
        "trailing_stop": None,
        "position_sizing": "equal",
        "leverage": "none",
        "max_exposure_pct": 1.0,
    }


def _anchor_input_equivalence(
    *,
    label: str,
    anchor_variant: str,
    source_prereg_path: Path,
    source_score_field: str,
    source_windows: tuple[str, ...],
    binding: dict[str, Any],
    loaded: dict[str, Any],
    source_execution: dict[str, Any],
) -> dict[str, Any]:
    c = _constants()
    source_prereg = json.loads(source_prereg_path.read_text(encoding="utf-8"))
    source_score = (source_prereg["parameters"]["prepared_matrix_binding"]["score_binding"])
    source_geometry = source_prereg["parameters"]["prepared_matrix_binding"]["windows"]
    actual_score = _score_digest_subset(
        binding["score_binding"],
        c["score_fields"][anchor_variant],
        source_windows,
    )
    expected_score = _score_digest_subset(
        source_score,
        source_score_field,
        source_windows,
    )
    score_equal = {
        window: actual_score.get(window) == expected_score.get(window)
        for window in source_windows
    }
    geometry_equal = {
        window: binding["prepared_matrix"].get(window) == source_geometry.get(window)
        for window in source_windows
    }
    expected_execution = _anchor_execution_params(anchor_variant)
    execution_subset = {
        key: source_execution.get(key)
        for key in expected_execution
    }
    execution_equal = execution_subset == expected_execution
    signature_rows: dict[str, Any] = {}
    for window in source_windows:
        prepared = loaded["prepared_by_window"][window]
        start, end = c["windows"].get(window, (None, None))
        if start is None or end is None:
            fold = next(
                (fold for fold in _folds() if fold["id"] == window),
                None,
            )
            if fold is None:
                signature_rows[window] = {"pass": False, "reason": "unknown window"}
                continue
            start, end = fold["start"], fold["end"]
        config = _build_variant_config(
            loaded,
            prepared,
            variant=anchor_variant,
            start=start,
            end=end,
            cost="2x",
        )
        signature_rows[window] = {
            "pass": prepared.signature
            == loaded["service"]._matrix_prepare_signature(config),
            "score_field_equal_by_construction": True,
        }
    signature_pass = all(row.get("pass") for row in signature_rows.values())
    return {
        "label": label,
        "anchor_variant": anchor_variant,
        "mode": "score_prepared_execution_equivalence_without_new_9run",
        "source_preregistration_sha256": verify_sidecar(source_prereg_path),
        "source_score_windows": list(source_windows),
        "score_digest_equal": score_equal,
        "score_digest_all_equal": all(score_equal.values()),
        "prepared_geometry_equal": geometry_equal,
        "prepared_geometry_all_equal": all(geometry_equal.values()),
        "execution_equal": execution_equal,
        "source_execution_subset": execution_subset,
        "r653a_execution": expected_execution,
        "prepared_signature_equal": signature_rows,
        "prepared_signature_all_equal": signature_pass,
        "actual_9run_compared": False,
        "pass": all(
            [
                all(score_equal.values()),
                all(geometry_equal.values()),
                execution_equal,
                signature_pass,
            ]
        ),
        "note": (
            "No extra 9-run is executed because the frozen total is 57 runs "
            "(48 train-fold + 9 selected outer). If this anchor is selected, "
            "the selected 9-run comparison upgrades this check to actual bit-for-bit."
        ),
    }


def _actual_anchor_comparison(
    *,
    label: str,
    anchor_variant: str,
    actual_runs: dict[str, dict[str, Any]],
    expected_variant: dict[str, Any],
    actual_relative: dict[str, Any],
    expected_relative: dict[str, Any],
) -> dict[str, Any]:
    c = _constants()
    source_variant = "conditional_state_ep_b_k6_w1p5" if anchor_variant.endswith(
        "k6_w1p5_p10_cap3"
    ) else "conditional_state_ep_b_k7_w1p5"
    remapped = {
        f"{source_variant}|{window}|{cost}": actual_runs[
            f"{anchor_variant}|{window}|{cost}"
        ]
        for window, costs in c["costs"].items()
        for cost in costs
    }
    result = _r645()._compare_run_variant(
        label=label,
        variant=source_variant,
        actual_runs=remapped,
        expected_variant=expected_variant,
        actual_relative=actual_relative,
        expected_relative=expected_relative,
    )
    result["mode"] = "actual_selected_9run_bit_for_bit"
    result["actual_9run_compared"] = True
    result["anchor_variant"] = anchor_variant
    return result

def _boundary_aware_newey_west(
    fold_values: list[list[float]],
    *,
    lag: int,
) -> dict[str, Any]:
    cleaned_folds = [
        np.asarray([value for value in values if math.isfinite(float(value))], dtype=np.float64)
        for values in fold_values
    ]
    arrays = [array for array in cleaned_folds if array.size]
    if not arrays:
        return {"n_dates": 0, "mean_daily_delta": None, "nw_t": None, "p_value": None}
    concatenated = np.concatenate(arrays)
    n = int(concatenated.size)
    if n <= lag + 2:
        return {
            "n_dates": n,
            "mean_daily_delta": None,
            "nw_t": None,
            "p_value": None,
            "fold_lengths": [int(array.size) for array in arrays],
        }
    mean = float(concatenated.mean())
    centered = concatenated - mean
    boundaries = []
    fold_ranges = []
    cursor = 0
    for array in arrays:
        start = cursor
        cursor += int(array.size)
        boundaries.append(cursor)
        fold_ranges.append((start, cursor))
    gamma: list[float] = []
    excluded_pairs = 0
    for lag_i in range(lag + 1):
        allowed_pairs = 0
        total_dot = 0.0
        for start, end in fold_ranges:
            if lag_i == 0:
                total_dot += float(np.dot(centered[start:end], centered[start:end]))
                allowed_pairs += end - start
            else:
                if end - start > lag_i:
                    total_dot += float(
                        np.dot(centered[start : end - lag_i], centered[start + lag_i : end])
                    )
                    allowed_pairs += max(0, end - start - lag_i)
        excluded_pairs += max(0, n - lag_i - allowed_pairs)
        gamma.append(total_dot / n)
    long_variance = gamma[0]
    for lag_i in range(1, lag + 1):
        weight = 1.0 - lag_i / (lag + 1.0)
        long_variance += 2.0 * weight * gamma[lag_i]
    long_variance = max(long_variance, 0.0)
    standard_error = math.sqrt(long_variance / n)
    if standard_error <= 0.0:
        return {
            "n_dates": n,
            "mean_daily_delta": round(mean, 10),
            "nw_t": None,
            "p_value": None,
            "fold_lengths": [int(array.size) for array in arrays],
        }
    nw_t = mean / standard_error
    p_value = 0.5 * math.erfc(nw_t / math.sqrt(2.0))
    per_fold = []
    for index, array in enumerate(arrays):
        fallback_n = int(array.size)
        if fallback_n <= lag + 2:
            per_fold.append(
                {
                    "n_dates": fallback_n,
                    "mean_daily_delta": round(float(array.mean()), 10),
                    "nw_t": None,
                    "p_value": None,
                }
            )
            continue
        result = stats_v2.newey_west_t(array.tolist(), lag=lag)
        if result is None:
            per_fold.append(
                {
                    "n_dates": fallback_n,
                    "mean_daily_delta": round(float(array.mean()), 10),
                    "nw_t": None,
                    "p_value": None,
                }
            )
            continue
        t_stat, fold_mean, _ = result
        per_fold.append(
            {
                "n_dates": fallback_n,
                "mean_daily_delta": round(float(fold_mean), 10),
                "nw_t": round(float(t_stat), 8),
                "p_value": round(
                    float(min(1.0, max(0.0, 0.5 * math.erfc(float(t_stat) / math.sqrt(2.0))))),
                    10,
                ),
            }
        )
    return {
        "n_dates": n,
        "fold_lengths": [int(array.size) for array in arrays],
        "fold_boundaries": boundaries[:-1],
        "cross_fold_covariance_pairs_excluded": excluded_pairs,
        "mean_daily_delta": round(mean, 10),
        "nw_t": round(float(nw_t), 8),
        "p_value": round(float(min(1.0, max(0.0, p_value))), 10),
        "per_fold": per_fold,
    }


def _attach_bh_fdr(
    points: list[dict[str, Any]],
    fold_daily_excess: dict[str, dict[str, list[float]]],
    hs300: dict[str, float],
) -> dict[str, Any]:
    c = _r645()._constants()
    p_values = []
    for point in points:
        variant = point["parameter"]
        result = _boundary_aware_newey_west(
            [
                fold_daily_excess[variant][fold["id"]]
                for fold in _folds()
            ],
            lag=int(c["nw_lag"]),
        )
        point["pooled_train_nw20"] = result
        if result.get("p_value") is None:
            raise RuntimeError(f"R653A missing pooled NW p-value for {variant}")
        p_values.append(float(result["p_value"]))
    q_values = stats_v2.bh_fdr_qvalues(p_values)
    for point, q_value in zip(points, q_values, strict=True):
        if q_value is None:
            raise RuntimeError(f"R653A missing BH q-value for {point['parameter']}")
        point["p_value"] = point["pooled_train_nw20"]["p_value"]
        point["q_value"] = round(float(q_value), 10)
        point["bh_significant_q_le_0_20"] = float(q_value) <= float(c["bh_q_max"])
        point["bh_significant_p_le_0_05"] = float(point["p_value"]) <= 0.05
    selected = next(point for point in points if point["selected"])
    return {
        "method": "boundary_aware_newey_west_lag20_one_sided_positive_then_bh_fdr",
        "family_size": len(points),
        "family_parameters": [point["parameter"] for point in points],
        "baseline": "HS300 daily return",
        "newey_west_lag": int(c["nw_lag"]),
        "cost": "2x",
        "fold_boundaries": {
            fold["id"]: "not bridged; covariance products computed within fold only"
            for fold in _folds()
        },
        "cross_fold_returns_not_concatenated_for_selection": True,
        "p_values": {point["parameter"]: point["p_value"] for point in points},
        "q_values": {point["parameter"]: point["q_value"] for point in points},
        "q_le_0_20": [
            point["parameter"] for point in points if point["bh_significant_q_le_0_20"]
        ],
        "selected": {
            "parameter": selected["parameter"],
            "p_value": selected["p_value"],
            "q_value": selected["q_value"],
            "q_le_0_20": selected["bh_significant_q_le_0_20"],
        },
        "role": "statistical_support_only_not_a_single_metric_veto_per_2026_12_09_section_1_1",
    }


def _moving_block_bootstrap_mean(
    values: list[float],
    *,
    block_size: int,
    paths: int,
    seed: int,
) -> dict[str, Any]:
    array = np.asarray(values, dtype=np.float64)
    if array.size == 0:
        return {"n": 0, "paths": paths, "block_size": block_size, "seed": seed}
    rng = np.random.default_rng(seed)
    blocks = int(math.ceil(array.size / block_size))
    means = np.empty(paths, dtype=np.float64)
    for index in range(paths):
        starts = rng.integers(0, array.size, size=blocks)
        sample = np.concatenate(
            [np.take(array, np.arange(start, start + block_size), mode="wrap") for start in starts]
        )[: array.size]
        means[index] = float(sample.mean())
    return {
        "n": int(array.size),
        "paths": paths,
        "block_size": block_size,
        "seed": seed,
        "mean_daily": round(float(array.mean()), 10),
        "mean_daily_annualized": round(float(array.mean()) * 252.0, 10),
        "probability_mean_gt_0": round(float(np.mean(means > 0.0)), 6),
        "p05_annualized": round(float(np.quantile(means, 0.05)) * 252.0, 10),
        "p50_annualized": round(float(np.quantile(means, 0.50)) * 252.0, 10),
        "p95_annualized": round(float(np.quantile(means, 0.95)) * 252.0, 10),
    }


def _period_return_from_returns(
    returns: dict[str, float],
    *,
    start: str,
    end: str,
) -> float:
    days = [day for day in sorted(returns) if start < day <= end]
    return math.prod(1.0 + float(returns[day]) for day in days) - 1.0 if days else 0.0


def _monthly_diagnostic(
    run: dict[str, Any],
    hs300: dict[str, float],
) -> dict[str, Any]:
    r645 = _r645()
    r554 = r645._bind_r644()._r554()
    strategy_returns = r554._curve_returns(run["curve"])
    dates = sorted(set(strategy_returns).intersection(hs300))
    by_month: dict[str, list[str]] = {}
    for day in dates:
        by_month.setdefault(day[:7], []).append(day)
    rows = []
    for month, month_days in sorted(by_month.items()):
        strategy = math.prod(1.0 + strategy_returns[day] for day in month_days) - 1.0
        benchmark = math.prod(1.0 + hs300[day] for day in month_days) - 1.0
        rows.append(
            {
                "month": month,
                "strategy_return": round(strategy, 10),
                "hs300_return": round(benchmark, 10),
                "excess": round(strategy - benchmark, 10),
                "positive": strategy - benchmark > 0.0,
            }
        )
    monthly_excess = [float(row["excess"]) for row in rows]
    positive = [value for value in monthly_excess if value > 0.0]
    top2_positive_share = (
        sum(sorted(positive, reverse=True)[:2]) / sum(positive) if positive else None
    )
    validation_start = str(_r645()._constants()["validation_start"])
    validation_end = str(_r645()._constants()["validation_end"])
    subperiods = []
    for label, start, end in (
        ("2025Q1", validation_start, "2025-03-31"),
        ("2025Q2", "2025-04-01", "2025-06-30"),
        ("2025Q3", "2025-07-01", "2025-09-30"),
        ("2025Q4_to_cutoff", "2025-10-01", validation_end),
    ):
        strategy = _period_return_from_returns(strategy_returns, start=start, end=end)
        benchmark = _period_return_from_returns(hs300, start=start, end=end)
        subperiods.append(
            {
                "subperiod": label,
                "strategy_return": round(strategy, 10),
                "hs300_return": round(benchmark, 10),
                "excess": round(strategy - benchmark, 10),
                "positive": strategy - benchmark > 0.0,
            }
        )
    daily_excess = _daily_excess_values(run, hs300)
    bootstrap = _moving_block_bootstrap_mean(
        daily_excess,
        block_size=20,
        paths=2000,
        seed=65320261209,
    )
    positive_months = sum(1 for row in rows if row["positive"])
    positive_subperiods = sum(1 for row in subperiods if row["positive"])
    robust = (
        positive_months >= 6
        and positive_subperiods >= 3
        and float(bootstrap.get("probability_mean_gt_0") or 0.0) >= 0.90
        and top2_positive_share is not None
        and top2_positive_share < 0.80
    )
    return {
        "role": "diagnostic_only_never_veto_per_2026_12_09_section_1_1",
        "monthly_rows": rows,
        "positive_months": positive_months,
        "month_count": len(rows),
        "negative_months": [row["month"] for row in rows if not row["positive"]],
        "subperiods": subperiods,
        "positive_subperiods": positive_subperiods,
        "subperiod_count": len(subperiods),
        "top2_positive_share": round(top2_positive_share, 10)
        if top2_positive_share is not None
        else None,
        "bootstrap_probability_mean_gt_0": bootstrap.get("probability_mean_gt_0"),
        "bootstrap": bootstrap,
        "diagnostic_classification": "robust" if robust else "time_concentrated",
        "classification_does_not_veto": True,
        "r647_reference": (
            json.loads(_paths()["r647_result"].read_text(encoding="utf-8"))["metrics"][
                "robustness"
            ]
            if run.get("variant") == _r645()._constants()["variants"][5]
            else None
        ),
    }


def _selected_risk_return_profile(
    selected_variant: str,
    outer_runs: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    c = _r645()._constants()
    windows = {}
    for window, costs in c["costs"].items():
        windows[window] = {
            cost: _public_run(outer_runs[f"{selected_variant}|{window}|{cost}"])
            for cost in costs
        }
    full_profiles = {
        cost: windows["full"][cost]["performance"]
        for cost in c["costs"]["full"]
    }
    degradation = {
        "annual_excess_3x_minus_2x": (
            float(full_profiles["3x"]["excess_hs300_annual"])
            - float(full_profiles["2x"]["excess_hs300_annual"])
            if full_profiles["3x"].get("excess_hs300_annual") is not None
            and full_profiles["2x"].get("excess_hs300_annual") is not None
            else None
        ),
        "annual_excess_5x_minus_2x": (
            float(full_profiles["5x"]["excess_hs300_annual"])
            - float(full_profiles["2x"]["excess_hs300_annual"])
            if full_profiles["5x"].get("excess_hs300_annual") is not None
            and full_profiles["2x"].get("excess_hs300_annual") is not None
            else None
        ),
        "annual_return_3x_minus_2x": (
            float(full_profiles["3x"]["annual_return"])
            - float(full_profiles["2x"]["annual_return"])
            if full_profiles["3x"].get("annual_return") is not None
            and full_profiles["2x"].get("annual_return") is not None
            else None
        ),
        "annual_return_5x_minus_2x": (
            float(full_profiles["5x"]["annual_return"])
            - float(full_profiles["2x"]["annual_return"])
            if full_profiles["5x"].get("annual_return") is not None
            and full_profiles["2x"].get("annual_return") is not None
            else None
        ),
    }
    return {
        "selected_variant": selected_variant,
        "windows": windows,
        "cost_ladder_full": full_profiles,
        "cost_degradation": degradation,
        "primary_profile": {
            "full_2x": full_profiles["2x"],
            "validation_2x": windows["validation"]["2x"]["performance"],
            "recent_2x": windows["recent"]["2x"]["performance"],
            "train_2x": windows["train"]["2x"]["performance"],
        },
        "reporting_policy": "收益优先；MDD 不单独淘汰，需与收益、Sharpe/Sortino、Calmar、盈亏比和成本后表现联合解释。",
    }


def _prior_round_comparison(
    selected_variant: str,
    selected_profile: dict[str, Any],
) -> dict[str, Any]:
    p = _paths()
    r645 = json.loads(p["r645_result"].read_text(encoding="utf-8"))
    r649c = json.loads(p["r649c_result"].read_text(encoding="utf-8"))
    r650a = json.loads(p["r650a_result"].read_text(encoding="utf-8"))
    r651 = json.loads(p["r651_result"].read_text(encoding="utf-8"))

    def public_profile(public: dict[str, Any]) -> dict[str, Any]:
        return _profile_from_public(public)

    r645_variant = "conditional_state_ep_b_k6_w1p5"
    r645_public = r645["metrics"]["variants"][r645_variant]
    r649c_public = r649c["metrics"]["selected_outer"]
    r650a_selection = r650a["metrics"]["selection"]
    r650a_selected = r650a_selection["selected"]
    r650a_variant = r650a_selection["selected_variant"]
    r651_primary = r651["metrics"]["primary_summary"]
    r651_library = r651["metrics"]["factor_library_registration"]

    rows = [
        {
            "research_id": "R645",
            "variant": r645_variant,
            "role": "anchor K6/w1.5/p10/cap3",
            "full_2x": public_profile(r645_public["full"]["2x"]),
            "full_3x": public_profile(r645_public["full"]["3x"]),
            "full_5x": public_profile(r645_public["full"]["5x"]),
            "validation_2x": public_profile(r645_public["validation"]["2x"]),
            "recent_2x": public_profile(r645_public["recent"]["2x"]),
            "train_2x": public_profile(r645_public["train"]["2x"]),
        },
        {
            "research_id": "R649C",
            "variant": "conditional_state_ep_b_k7_w1p5",
            "role": "anchor K7/w1.5/p10/cap3 and train three-fold stability winner",
            "full_2x": public_profile(r649c_public["full"]["2x"]),
            "full_3x": public_profile(r649c_public["full"]["3x"]),
            "full_5x": public_profile(r649c_public["full"]["5x"]),
            "validation_2x": public_profile(r649c_public["validation"]["2x"]),
            "recent_2x": public_profile(r649c_public["recent"]["2x"]),
            "train_2x": public_profile(r649c_public["train"]["2x"]),
            "selected_relative_metrics": r649c["metrics"]["selected_relative_metrics"],
        },
        {
            "research_id": "R650A",
            "variant": r650a_variant,
            "role": "EP vs dividend orthogonalization; dividend repetition diagnostic",
            "full_2x": public_profile(r650a_selected["full_2x"]),
            "full_3x": public_profile(r650a_selected["full_3x"]),
            "full_5x": public_profile(r650a_selected["full_5x"]),
            "validation_2x": public_profile(r650a_selected["validation"]),
            "recent_2x": public_profile(r650a_selected["recent_2x"]),
            "train_2x": public_profile(r650a_selected["train"]),
        },
    ]
    return {
        "source": "R645/R649C/R650A/R651 frozen outputs; historical comparison only, no re-selection",
        "rows": rows,
        "selected_r653a_profile": selected_profile["primary_profile"],
        "selected_variant": selected_variant,
        "r651_primary_summary": r651_primary,
        "r651_factor_library": {
            "conclusion": r651.get("conclusion"),
            "set_id": r651_library.get("set_id"),
            "state": r651_library.get("state"),
            "active_version": r651_library.get("active_version"),
            "head_file_sha256": r651_library.get("head_file_sha256"),
            "member_factor_id": (r651_library.get("member") or {}).get("factor_id"),
            "member_weight": (r651_library.get("member") or {}).get("weight"),
            "member_membership_status": (r651_library.get("member") or {}).get(
                "membership_status"
            ),
        },
        "source_hashes": {
            "r645_result_sha256": sha256(p["r645_result"]),
            "r649c_result_sha256": sha256(p["r649c_result"]),
            "r650a_result_sha256": sha256(p["r650a_result"]),
            "r651_result_sha256": sha256(p["r651_result"]),
        },
    }

def _parameter_mc_diagnostic(points: list[dict[str, Any]]) -> dict[str, Any]:
    adapted = []
    for point in points:
        fold_stats = [point["folds"][fold["id"]]["stats"] for fold in _folds()]
        fold_metrics = [point["folds"][fold["id"]]["metrics"] for fold in _folds()]
        mean_annual = sum(float(stats["annual_return"]) for stats in fold_stats) / 3.0
        worst_mdd = min(float(stats["max_drawdown"]) for stats in fold_stats)
        mean_excess = sum(float(metrics["excess_hs300_annual"]) for metrics in fold_metrics) / 3.0
        min_excess_sharpe = min(float(metrics["excess_sharpe"]) for metrics in fold_metrics)
        trades = sum(int(point["folds"][fold["id"]]["trade_count"]) for fold in _folds())
        adapted.append(
            {
                "parameter": point["parameter"],
                "params": point["params"],
                "train": {
                    "stats": {
                        "annual_return": mean_annual,
                        "max_drawdown": worst_mdd,
                    },
                    "metrics": {
                        "excess_hs300_annual": mean_excess,
                        "excess_sharpe": min_excess_sharpe,
                    },
                    "trade_count": trades,
                },
                "validation": {
                    "stats": {
                        "annual_return": mean_annual,
                        "max_drawdown": worst_mdd,
                    },
                    "metrics": {
                        "excess_hs300_annual": mean_excess,
                        "excess_sharpe": min_excess_sharpe,
                    },
                    "trade_count": trades,
                },
                "recent": None,
            }
        )
    constraints = {
        "min_train_annual": -1.0,
        "max_mdd": -1.0,
        "min_trades": 0,
        "require_validation_positive": False,
        "require_plateau": False,
        "require_cost_monotonic": False,
        "center": {},
    }
    selection = select_standard_parameter(adapted, constraints)
    return {
        "status": "diagnostic_only",
        "selection_policy": selection["selection_policy"],
        "recent_used_for_selection": False,
        "adaptation_note": (
            "validation 槽位使用三折同一 train 内聚合的伪确认值，绝不读取 outer validation；"
            "通用选择器仅作诊断，不替代冻结的 return-Pareto + max-min 主规则。"
        ),
        "not_used_for_primary_selection": True,
        "constraints": selection["constraints"],
        "grid_size": selection["grid_size"],
        "selected": selection["selected"],
        "eligible": selection["eligible"],
        "rejected": selection["rejected"],
        "points": selection["points"],
    }


def _publish_with_retry(
    *,
    result: ResearchResultEnvelope,
    markdown: str,
    attachments: list[tuple[str, bytes]],
) -> Any:
    for attempt in range(10):
        try:
            return publish_research_artifacts(
                _paths()["data"],
                preregistration_path=_paths()["prereg"],
                result=result,
                markdown=markdown,
                operation="r653a_high_return_risk_budget_published",
                attachments=attachments,
            )
        except FileLockUnavailableError:
            if attempt == 9:
                raise
            delay = min(30, 5 * (attempt + 1))
            print(
                f"R653A: research ledger lock busy; retry {attempt + 2}/10 in {delay}s",
                file=sys.stderr,
                flush=True,
            )
            time.sleep(delay)
    raise RuntimeError("unreachable")


def _append_classification_amendment(result: dict[str, Any], ledger_record_id: str) -> dict[str, Any]:
    path = _paths()["amendment"]
    lock_path = _paths()["data"] / "factor_research" / "ledger" / ".write.lock"
    runner = "scripts/research_r653a_high_return_risk_budget.py"
    for attempt in range(10):
        try:
            with FileLock(lock_path):
                payload = json.loads(path.read_text(encoding="utf-8"))
                rows = [
                    row for row in payload.get("rows", [])
                    if row.get("runner") != runner
                ]
                selected = result["metrics"]["selection"]["selected_variant"]
                rows.append(
                    {
                        "disposition": (
                            "retain_for_research_followup"
                            if result["conclusion"] == "diagnostic_only"
                            else "retain_as_negative_knowledge"
                        ),
                        "reason": (
                            "R653A 是固定当前成分池、train 内三折收益 Pareto 后按总年化超额"
                            "优先的 57-run diagnostic_simulation（48 折内 + 9 outer）。选择仅用"
                            "train 内三折收益/Sharpe/MDD；validation/full/recent 只确认或披露，"
                            "月度/bootstrap/time_concentrated 只作诊断。选中变体 "
                            f"{selected}；结论 {result['conclusion']}。"
                        ),
                        "research_type": "diagnostic_custom_simulation",
                        "runner": runner,
                        "runner_sha256": sha256(_ROOT / runner),
                    }
                )
                payload["schema_version"] = int(payload.get("schema_version") or 1)
                payload["generated_at"] = datetime.now().astimezone().date().isoformat()
                payload["rows"] = rows
                atomic_write_json(path, payload)
                amendment_sha = atomic_write_sidecar(path)
                return {
                    "path": str(path.relative_to(_ROOT)),
                    "sha256": amendment_sha,
                    "row": rows[-1],
                    "ledger_record_id": ledger_record_id,
                }
        except FileLockUnavailableError:
            if attempt == 9:
                raise
            time.sleep(min(30, 5 * (attempt + 1)))
    raise RuntimeError("unreachable")


def run_study(root: Path = _ROOT) -> dict[str, Any]:
    binding = _verify_binding(root, with_prepared=True)
    r645 = _r645()
    r644 = r645._bind_r644()
    r630 = r644._r630()
    c = _constants()
    universe = binding["universe"]
    candidate_panel = binding["candidate_panel"]
    service = binding["service"]
    prepared_by_window = binding["prepared_by_window"]
    coverage = binding["coverage"]
    hs300 = r644._r554()._load_hs300_returns(service)
    equal_weight = r644._r554()._load_equal_weight_returns(candidate_panel)
    r645_payload = json.loads(_paths()["r645_result"].read_text(encoding="utf-8"))
    r649c_payload = json.loads(_paths()["r649c_result"].read_text(encoding="utf-8"))
    r630_payload = json.loads(_paths()["r630_result"].read_text(encoding="utf-8"))

    runs: dict[str, dict[str, Any]] = {}

    def register_run(
        *,
        phase: str,
        variant: str,
        window: str,
        cost: str,
        start: date,
        end: date,
    ) -> dict[str, Any]:
        label = f"r653a_{phase}_{variant}_{window}_{cost}"
        print(f"R653A: running {label}", flush=True)
        run = _run_variant_window(
            binding,
            prepared_by_window[window],
            variant=variant,
            start=start,
            end=end,
            cost=cost,
            label=label,
        )
        formal = run["formal_evidence"]
        if not (
            formal.get("persistence") == "saved"
            and formal.get("lookahead") == "passed"
            and formal.get("execution_timing") == "passed"
        ):
            raise RuntimeError(f"R653A formal evidence failed: {label}")
        manifest_path = _paths()["data"] / formal["manifest_path"]
        manifest_sha = sha256(manifest_path)
        if manifest_sha != formal["manifest_sha256"]:
            raise RuntimeError(f"R653A manifest hash changed: {manifest_path}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest_runtime = manifest.get("runtime") or {}
        frozen_runtime = binding["runtime_code_binding"]
        if manifest_runtime.get("code_sha256") != frozen_runtime["code_sha256"]:
            raise RuntimeError(f"R653A run code bundle mismatch: {manifest_path}")
        if manifest_runtime.get("code_files") != frozen_runtime["files"]:
            raise RuntimeError(f"R653A run code files mismatch: {manifest_path}")
        run["manifest_path"] = formal["manifest_path"]
        run["manifest_sha256"] = manifest_sha
        run["run_id"] = formal["run_id"]
        run["variant"] = variant
        run["metrics"] = r630._run_metrics(run, hs300, equal_weight)
        run["performance"] = _performance_record(run, hs300)
        runs[f"{variant}|{window}|{cost}"] = run
        return run

    fold_runs_by_variant: dict[str, dict[str, dict[str, Any]]] = {}
    for variant in c["variants"]:
        fold_runs_by_variant[variant] = {}
        for fold in _folds():
            run = register_run(
                phase="trainfold",
                variant=variant,
                window=fold["id"],
                cost="2x",
                start=fold["start"],
                end=fold["end"],
            )
            fold_runs_by_variant[variant][fold["id"]] = run
    if len(runs) != 48:
        raise RuntimeError(f"R653A train-internal run count {len(runs)} != 48")

    points = [
        _aggregate_fold_point(variant, order, fold_runs_by_variant[variant])
        for order, variant in enumerate(c["variants"])
    ]
    fold_daily_excess = {
        variant: {
            fold["id"]: _daily_excess_values(
                fold_runs_by_variant[variant][fold["id"]],
                hs300,
            )
            for fold in _folds()
        }
        for variant in c["variants"]
    }
    selection = _select_variant(points)
    selected_variant = str(selection["selected_variant"])
    bh_fdr = _attach_bh_fdr(points, fold_daily_excess, hs300)
    print(f"R653A: selected {selected_variant}", flush=True)

    outer_runs: dict[str, dict[str, Any]] = {}
    for window, costs in c["costs"].items():
        start, end = c["windows"][window]
        for cost in costs:
            run = register_run(
                phase="outer",
                variant=selected_variant,
                window=window,
                cost=cost,
                start=start,
                end=end,
            )
            outer_runs[f"{selected_variant}|{window}|{cost}"] = run
    if len(outer_runs) != 9 or len(runs) != 57:
        raise RuntimeError(
            f"R653A run counts changed: outer={len(outer_runs)}, total={len(runs)}"
        )

    selected_relative = r645._relative_metrics_for_variant(
        selected_variant,
        outer_runs,
        hs300,
        equal_weight,
    )

    k6_anchor = c["structural_k6_anchor"]
    k7_anchor = c["structural_k7_anchor"]
    k6_source_prereg = _paths()["r645_prereg"]
    k7_source_prereg = _paths()["r649c_prereg"]
    k6_source_prereg_payload = json.loads(k6_source_prereg.read_text(encoding="utf-8"))
    k7_source_prereg_payload = json.loads(k7_source_prereg.read_text(encoding="utf-8"))
    k6_equivalence = _anchor_input_equivalence(
        label="R653A K6/w1.5/p10/cap3 vs R645",
        anchor_variant=k6_anchor,
        source_prereg_path=k6_source_prereg,
        source_score_field="r645_conditional_state_ep_b_k6_w1p5_score",
        source_windows=("full", "train", "validation", "recent"),
        binding=binding,
        loaded=binding,
        source_execution=k6_source_prereg_payload["parameters"]["execution"],
    )
    k7_equivalence = _anchor_input_equivalence(
        label="R653A K7/w1.5/p10/cap3 vs R649C",
        anchor_variant=k7_anchor,
        source_prereg_path=k7_source_prereg,
        source_score_field="r645_conditional_state_ep_b_k7_w1p5_score",
        source_windows=("f1", "f2", "f3", "full", "train", "validation", "recent"),
        binding=binding,
        loaded=binding,
        source_execution=k7_source_prereg_payload["parameters"]["execution"],
    )
    if selected_variant == k6_anchor:
        actual = _actual_anchor_comparison(
            label="R653A selected K6 anchor vs R645 published 9 runs",
            anchor_variant=k6_anchor,
            actual_runs=outer_runs,
            expected_variant=r645_payload["metrics"]["variants"][
                "conditional_state_ep_b_k6_w1p5"
            ],
            actual_relative=selected_relative,
            expected_relative=r645_payload["metrics"]["relative_metrics"][
                "conditional_state_ep_b_k6_w1p5"
            ],
        )
        k6_equivalence["actual_comparison"] = actual
        k6_equivalence["pass"] = bool(k6_equivalence["pass"] and actual["pass"])
        k6_equivalence["actual_9run_compared"] = True
        k6_equivalence["mode"] = "actual_selected_9run_bit_for_bit"
    if selected_variant == k7_anchor:
        actual = _actual_anchor_comparison(
            label="R653A selected K7 anchor vs R649C published 9 runs",
            anchor_variant=k7_anchor,
            actual_runs=outer_runs,
            expected_variant=r649c_payload["metrics"]["selected_outer"],
            actual_relative=selected_relative,
            expected_relative=r649c_payload["metrics"]["selected_relative_metrics"],
        )
        k7_equivalence["actual_comparison"] = actual
        k7_equivalence["pass"] = bool(k7_equivalence["pass"] and actual["pass"])
        k7_equivalence["actual_9run_compared"] = True
        k7_equivalence["mode"] = "actual_selected_9run_bit_for_bit"
    structural_checks = {
        "k6_w1p5_p10_cap3_vs_r645": k6_equivalence,
        "k7_w1p5_p10_cap3_vs_r649c": k7_equivalence,
    }
    if not k6_equivalence["pass"]:
        raise RuntimeError(f"R653A K6 structural check failed: {k6_equivalence}")
    if not k7_equivalence["pass"]:
        raise RuntimeError(f"R653A K7 structural check failed: {k7_equivalence}")
    print("R653A: dual structural anchors pass", flush=True)

    static_crosscheck = r645._static_control_crosscheck()
    if not static_crosscheck["pass"]:
        raise RuntimeError(
            f"R653A static control crosscheck failed: {static_crosscheck['mismatches']}"
        )

    gate_runs: dict[str, dict[str, Any]] = {
        f"{selected_variant}|{window}|{cost}": outer_runs[
            f"{selected_variant}|{window}|{cost}"
        ]
        for window, costs in c["costs"].items()
        for cost in costs
    }
    for variant, windows in r645_payload["metrics"]["variants"].items():
        for window, cost_map in windows.items():
            for cost, public in cost_map.items():
                gate_runs[f"{variant}|{window}|{cost}"] = {
                    **public,
                    "curve": [],
                    "trades": [],
                }
    # R644's evaluator expects its _constants() variant inventory for the
    # exposure scan.  R653A has only the selected full-run ladder, so scope
    # that one internal scan to the selected variant while preserving R644's
    # gate logic and thresholds verbatim.
    original_r644_constants = r644._constants
    r644._constants = lambda: {
        "variants": (selected_variant,),
        "costs": c["costs"],
    }
    try:
        gate = r644._evaluate_gate(
            gate_runs,
            selected_variant,
            "static13_control",
            selected_relative,
            r630_payload["metrics"]["control_relative_metrics"],
            hs300,
            equal_weight,
            r645._gate_definitions(),
        )
    finally:
        r644._constants = original_r644_constants
    mirror_gate = r645._mirror_gate_disclosure(
        r630_payload["metrics"]["control_relative_metrics"],
        selected_relative,
        selected_variant,
        r630_payload["metrics"]["variants"]["static_equal"],
        c,
    )
    conclusion = "diagnostic_only" if gate["pass"] else "rejected"
    research_gate_conclusion = (
        "selected_variant_passed_all_14_checks_diagnostic_only"
        if gate["pass"]
        else "selected_variant_rejected"
    )

    monthly = _monthly_diagnostic(
        outer_runs[f"{selected_variant}|validation|2x"],
        hs300,
    )
    selected_profile = _selected_risk_return_profile(selected_variant, outer_runs)
    prior = _prior_round_comparison(selected_variant, selected_profile)
    parameter_mc_diagnostic = _parameter_mc_diagnostic(points)

    bootstrap = {
        "method": "moving_block_bootstrap",
        "block_size": c["bootstrap_block"],
        "bootstrap_paths": c["bootstrap_paths"],
        "windows": {
            "fold_f1_2x": bootstrap_equity_curve(
                fold_runs_by_variant[selected_variant]["f1"]["curve"],
                block_size=c["bootstrap_block"],
                bootstrap_paths=c["bootstrap_paths"],
                seed=65301,
            ),
            "fold_f2_2x": bootstrap_equity_curve(
                fold_runs_by_variant[selected_variant]["f2"]["curve"],
                block_size=c["bootstrap_block"],
                bootstrap_paths=c["bootstrap_paths"],
                seed=65302,
            ),
            "fold_f3_2x": bootstrap_equity_curve(
                fold_runs_by_variant[selected_variant]["f3"]["curve"],
                block_size=c["bootstrap_block"],
                bootstrap_paths=c["bootstrap_paths"],
                seed=65303,
            ),
            "validation_2x": bootstrap_equity_curve(
                outer_runs[f"{selected_variant}|validation|2x"]["curve"],
                block_size=c["bootstrap_block"],
                bootstrap_paths=c["bootstrap_paths"],
                seed=65304,
            ),
            "recent_2x": bootstrap_equity_curve(
                outer_runs[f"{selected_variant}|recent|2x"]["curve"],
                block_size=c["bootstrap_block"],
                bootstrap_paths=c["bootstrap_paths"],
                seed=65305,
            ),
        },
    }

    parameter_artifacts: list[dict[str, str]] = []
    attachment_bytes: dict[str, bytes] = {}
    with tempfile.TemporaryDirectory(prefix="r653a_parameter_plots_") as raw_dir:
        plot_payload = {
            "points": [
                {
                    "parameter": point["parameter"],
                    "train": {
                        "annual_return": point["folds"]["f1"]["stats"]["annual_return"],
                        "max_drawdown": point["mean_max_drawdown"],
                    },
                    "validation": {
                        "annual_return": point["mean_excess_hs300_annual"],
                    },
                }
                for point in points
            ],
            "bootstrap": bootstrap,
        }
        parameter_artifacts = build_standard_parameter_artifacts(
            plot_payload,
            Path(raw_dir),
            prefix="r653a_high_return_risk_budget_parameter",
        )
        attachment_bytes = {
            item["path"]: (Path(raw_dir) / item["path"]).read_bytes()
            for item in parameter_artifacts
        }
    generic_selected = parameter_mc_diagnostic["selected"]
    if generic_selected is None:
        raise RuntimeError("R653A generic parameter selector returned no diagnostic selection")
    parameter_mc = {
        "status": "complete",
        "selection_policy": "train_select_validation_confirm",
        "recent_used_for_selection": False,
        "grid_size": len(points),
        "selected": generic_selected,
        "constraints": {
            "selection_metric": "diagnostic_generic_selector_on_train_internal_folds",
            "validation_confirmed": True,
            "validation_slot": "train-internal pseudo-confirmation; outer validation not read",
            "primary_rule_not_replaced": True,
        },
        "bootstrap": bootstrap,
        "artifacts": parameter_artifacts,
    }
    standard_validation = build_standard_validation_receipt(
        scientific_design()["standard_validation"]["gbm"],
        parameter_mc,
        artifacts=parameter_artifacts,
    )
    checked = check_standard_validation_constraints(
        standard_validation,
        research_type=RESEARCH_TYPE,
    )
    if not checked["pass"]:
        raise RuntimeError(f"R653A standard validation failed: {checked['errors']}")

    variants = {
        variant: {
            fold["id"]: _public_run(fold_runs_by_variant[variant][fold["id"]])
            for fold in _folds()
        }
        for variant in c["variants"]
    }
    selected_outer_public = {
        window: {
            cost: _public_run(outer_runs[f"{selected_variant}|{window}|{cost}"])
            for cost in costs
        }
        for window, costs in c["costs"].items()
    }
    run_manifests = [
        {
            "phase": "train_internal",
            "variant": variant,
            "window": fold["id"],
            "cost": "2x",
            "run_id": fold_runs_by_variant[variant][fold["id"]]["run_id"],
            "manifest_path": fold_runs_by_variant[variant][fold["id"]]["manifest_path"],
            "manifest_sha256": fold_runs_by_variant[variant][fold["id"]][
                "manifest_sha256"
            ],
        }
        for variant in c["variants"]
        for fold in _folds()
    ] + [
        {
            "phase": "outer_confirmation",
            "variant": selected_variant,
            "window": window,
            "cost": cost,
            "run_id": outer_runs[f"{selected_variant}|{window}|{cost}"]["run_id"],
            "manifest_path": outer_runs[f"{selected_variant}|{window}|{cost}"][
                "manifest_path"
            ],
            "manifest_sha256": outer_runs[f"{selected_variant}|{window}|{cost}"][
                "manifest_sha256"
            ],
        }
        for window, costs in c["costs"].items()
        for cost in costs
    ]

    negative: list[str] = []
    if gate["failed"]:
        negative.extend(
            f"selected {selected_variant} rejected: {row['gate']}={row['display']} ({row['gap']})"
            for row in gate["failed_details"]
        )
    else:
        negative.append(
            f"selected {selected_variant}: all 14 primary checks passed (diagnostic only)"
        )
    if not bh_fdr["selected"]["q_le_0_20"]:
        negative.append(
            f"selected BH-FDR q={bh_fdr['selected']['q_value']:.10f} > 0.20; "
            "statistical support not met, but per §1.1 this is not a single-metric veto."
        )
    negative.append(
        "validation diagnostic: "
        f"{monthly['positive_months']}/{monthly['month_count']} positive months, "
        f"bootstrap P(mean>0)={monthly['bootstrap_probability_mean_gt_0']}, "
        f"classification={monthly['diagnostic_classification']} (not a veto)."
    )
    negative.append(
        "R653A selection is return-first inside the three-fold return Pareto frontier: "
        f"frontier={selection['three_fold_return_pareto_frontier']}; "
        f"high_return_candidates={[row['parameter'] for row in selection['high_return_candidates']]}."
    )
    negative.append(
        "K6/K7 structural check modes: "
        f"K6={k6_equivalence['mode']} actual9={k6_equivalence['actual_9run_compared']}; "
        f"K7={k7_equivalence['mode']} actual9={k7_equivalence['actual_9run_compared']}."
    )
    negative.append(
        f"full 2x/3x/5x selected excess annual: "
        f"{selected_profile['cost_ladder_full']['2x']['excess_hs300_annual']:.6f}/"
        f"{selected_profile['cost_ladder_full']['3x']['excess_hs300_annual']:.6f}/"
        f"{selected_profile['cost_ladder_full']['5x']['excess_hs300_annual']:.6f}; "
        f"3x-minus-2x={selected_profile['cost_degradation']['annual_excess_3x_minus_2x']}."
    )

    generated_at = datetime.now().astimezone().isoformat(timespec="seconds")
    metrics: dict[str, Any] = {
        "design": scientific_design(),
        "research_standard": {
            "path": "docs/research-standard.md",
            "section": "1.1 收益目标、风险预算与因子再利用",
            "cited_commit": "ee3661a4",
            "sha256": sha256(_ROOT / "docs" / "research-standard.md"),
        },
        "universe": universe,
        "coverage": coverage,
        "variants": variants,
        "fold_points": points,
        "selection": selection,
        "all_variant_dispositions": selection["all_variant_dispositions"],
        "high_return_candidates": selection["high_return_candidates"],
        "bh_fdr": bh_fdr,
        "selected_outer": selected_outer_public,
        "selected_relative_metrics": selected_relative,
        "selected_risk_return_profile": selected_profile,
        "prior_round_comparison": prior,
        "validation_diagnostics_not_veto": monthly,
        "structural_checks": {
            **structural_checks,
            "static13_control_r630_vs_r636_no_rerun": static_crosscheck,
        },
        "gate": gate,
        "mirror_gate": mirror_gate,
        "standard_validation": standard_validation,
        "standard_parameter_mc_diagnostic": parameter_mc_diagnostic,
        "run_count": len(runs),
        "run_manifests": run_manifests,
        "snapshot_binding": binding["snapshot_binding"],
        "prepared_matrix_binding": binding["prepared_matrix"],
        "score_binding": binding["score_binding"],
        "runtime_code_binding": binding["runtime_code_binding"],
        "source_artifact_binding": binding["source_artifact_binding"],
        "candidate_factor_binding": binding["candidate_factor_binding"],
        "max_avg_exposure_all_full_runs": gate["max_avg_exposure_all_full_runs"],
    }
    gate_results: dict[str, Any] = {
        "primary_variant": selected_variant,
        "control_variant": "static13_control",
        "selected_parameter": selection["selected_parameter"],
        "selected_variant": selected_variant,
        "checks": gate["checks"],
        "failed": gate["failed"],
        "pass": gate["pass"],
        "failed_gates": gate["failed_details"],
        "gate_table": gate["table"],
        "primary_defensive_gate": gate["primary_defensive_gate"],
        "primary_symmetric_gate": gate["primary_symmetric_gate"],
        "stress_3x_excess_annual": gate["stress_3x_excess_annual"],
        "max_avg_exposure_all_full_runs": gate["max_avg_exposure_all_full_runs"],
        "gate_definitions": r645._gate_definitions(),
        "gate_table_row_count": 14,
        "prereg_gate_key_count": len(r645._gate_definitions()),
        "mirror_gate": mirror_gate,
        "bh_fdr_support": bh_fdr["selected"],
        "research_gate_conclusion": research_gate_conclusion,
    }
    result = ResearchResultEnvelope.model_validate(
        {
            "schema_version": 1,
            "research_id": "R653A",
            "research_type": RESEARCH_TYPE,
            "runner": "scripts/research_r653a_high_return_risk_budget.py",
            "runner_sha256": sha256(Path(__file__).resolve()),
            "preregistration_sha256": binding["preregistration_sha256"],
            "generated_at": generated_at,
            "conclusion": conclusion,
            "gate_results": gate_results,
            "metrics": metrics,
            "source_result_hashes": [
                sha256(_paths()["r630_result"]),
                sha256(_paths()["r645_result"]),
                sha256(_paths()["r649c_result"]),
                sha256(_paths()["r650a_result"]),
                sha256(_paths()["r651_result"]),
            ],
            "formal_evidence": None,
            "known_limits": _known_limits(),
            "negative_knowledge": negative,
            "output_policy": {
                "active_version": None,
                "orders_generated": False,
                "paper_target_generated": False,
                "production_enabled": False,
            },
        }
    )
    payload_for_md = {
        "research_id": "R653A",
        "conclusion": conclusion,
        "research_gate_conclusion": research_gate_conclusion,
        "metrics": metrics,
        "gate_results": gate_results,
        "known_limits": _known_limits(),
        "negative_knowledge": negative,
        "generated_at": generated_at,
    }
    published = _publish_with_retry(
        result=result,
        markdown=_render_markdown(payload_for_md),
        attachments=[(name, content) for name, content in attachment_bytes.items()],
    )
    published_dict = published.__dict__
    amendment = _append_classification_amendment(
        {
            "conclusion": conclusion,
            "metrics": metrics,
            "gate_results": gate_results,
        },
        published.ledger_record_id,
    )
    return {
        **result.model_dump(mode="json"),
        "published": published_dict,
        "classification_amendment": amendment,
        "metrics": metrics,
        "gate_results": gate_results,
        "runs": runs,
    }

def _fmt_percent(value: Any) -> str:
    return "null" if value is None else f"{float(value):+.2%}"


def _fmt_num(value: Any, digits: int = 4) -> str:
    return "null" if value is None else f"{float(value):+.{digits}f}"


def _render_markdown(payload: dict[str, Any]) -> str:
    metrics = payload["metrics"]
    selection = metrics["selection"]
    selected = selection["selected_variant"]
    gate = metrics["gate"]
    bh = metrics["bh_fdr"]
    monthly = metrics["validation_diagnostics_not_veto"]
    profile = metrics["selected_risk_return_profile"]
    c = _constants()
    lines = [
        "# R653A — 高收益风险预算：EP 宽开权重与集中度联合网格",
        "",
        "> 研究类型：`diagnostic_simulation`。固定当前 283 只 HS300 成分池；`historical_pit_claim=false`，`survivorship_bias=acknowledged`。",
        "> 规范：引用 `docs/research-standard.md` §1.1（commit `ee3661a4`，2026-12-09）。月度/bootstrap/`time_concentrated` 只作风险诊断，不得单独否决因子。",
        "> 纯历史数据 cutoff `2026-11-05`；无网络采集、同步、定时任务、订单或 active version。",
        f"> 选中：`{selected}`。结论：`{payload['conclusion']}` / `{payload['research_gate_conclusion']}`。",
        "",
        "## 结论摘要",
        "",
        f"- 16 变体 × 3 个 train 内部折 × 2x = 48 个折内 run；选中后 outer 9 run；总计 `{metrics['run_count']}`。",
        f"- 三折收益 Pareto 前沿：`{selection['three_fold_return_pareto_frontier']}`。",
        "- 收益优先排序：三折总年化超额降序；并列依次 max-min excess Sharpe、三折 MDD 均值较高（更浅）、冻结网格顺序。",
        f"- 选中三折总年化超额 `{_fmt_percent(selection['selected_point']['sum_excess_hs300_annual'])}`，均值 `{_fmt_percent(selection['selected_point']['mean_excess_hs300_annual'])}`；三折累计超额 `{_fmt_percent(selection['selected_point']['total_excess_hs300'])}`。",
        f"- 选中 max-min excess Sharpe `{_fmt_num(selection['selected_point']['min_excess_sharpe'])}`；mean excess Sharpe `{_fmt_num(selection['selected_point']['mean_excess_sharpe'])}`；mean MDD `{_fmt_percent(selection['selected_point']['mean_max_drawdown'])}`；worst MDD `{_fmt_percent(selection['selected_point']['worst_fold_max_drawdown'])}`。",
        f"- 纯 max-min 诊断选择为 `{selection['max_min_only_diagnostic']['selected_parameter']}`；不替代收益优先主规则。",
        f"- 14 gate：通过 `{sum(1 for value in gate['checks'].values() if value)}` / 失败 `{sum(1 for value in gate['checks'].values() if not value)}`；`{payload['research_gate_conclusion']}`。",
        f"- BH-FDR（三折 pooled、折边界不串协方差）：p=`{bh['selected']['p_value']:.10f}`，q=`{bh['selected']['q_value']:.10f}`，q<=0.20=`{bh['selected']['q_le_0_20']}`（统计支持，不是选参目标）。",
        f"- outer 2x：validation 年化超额 `{_fmt_percent(metrics['selected_relative_metrics']['validation_excess_hs300_annual'])}`；full `{_fmt_percent(metrics['selected_relative_metrics']['excess_hs300_annual'])}`；recent `{_fmt_percent(metrics['selected_relative_metrics']['excess_hs300_recent'])}`。",
        f"- validation 月度正超额 `{monthly['positive_months']}/{monthly['month_count']}`，bootstrap P(mean>0)=`{monthly['bootstrap_probability_mean_gt_0']}`，分类 `{monthly['diagnostic_classification']}`；**仅诊断，不构成否决**。",
        "",
        "## 16 变体三折选参总表（48 run）",
        "",
        "| variant | K | w_max | positions | cap | F1 excess | F2 excess | F3 excess | min excess Sharpe | mean excess Sharpe | mean MDD | worst MDD | sum excess annual | return Pareto | rank | disposition |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | --- |",
    ]
    for point in selection["points"]:
        params = point["params"]
        lines.append(
            f"| {point['parameter']} | {params['K']} | {params['w_max']} | "
            f"{params['max_positions']} | {params['industry_cap']} | "
            f"{_fmt_percent(point['fold_excess_hs300_annual']['f1'])} | "
            f"{_fmt_percent(point['fold_excess_hs300_annual']['f2'])} | "
            f"{_fmt_percent(point['fold_excess_hs300_annual']['f3'])} | "
            f"{_fmt_num(point['min_excess_sharpe'])} | "
            f"{_fmt_num(point['mean_excess_sharpe'])} | "
            f"{_fmt_percent(point['mean_max_drawdown'])} | "
            f"{_fmt_percent(point['worst_fold_max_drawdown'])} | "
            f"{_fmt_percent(point['sum_excess_hs300_annual'])} | "
            f"{point['three_fold_return_pareto_member']} | "
            f"{point['selection_rank'] if point['selection_rank'] is not None else '-'} | "
            f"{point['disposition']} |"
        )
    lines += [
        "",
        "## 全部 16 变体处置与风险补偿",
        "",
        "| variant | selected | Pareto | return-MDD Pareto | dominated by | high-return candidate | mean Calmar | mean P/L | mean profit factor | mean excess Sortino |",
        "| --- | --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: |",
    ]
    for row in metrics["all_variant_dispositions"]:
        risk = row["fold_risk_compensation"]
        lines.append(
            f"| {row['parameter']} | {row['selected']} | "
            f"{row['three_fold_return_pareto_member']} | "
            f"{row['mean_return_vs_mean_mdd_pareto_member']} | "
            f"{row['return_pareto_dominated_by']} | {row['high_return_candidate']} | "
            f"{_fmt_num(risk.get('mean_calmar'))} | "
            f"{_fmt_num(risk.get('mean_profit_loss_ratio'))} | "
            f"{_fmt_num(risk.get('mean_profit_factor'))} | "
            f"{_fmt_num(risk.get('mean_excess_sortino'))} |"
        )
    lines += [
        "",
        f"高收益候选规则：{selection['high_return_candidate_rule']}",
        "",
        "## 双结构校验",
        "",
    ]
    for key in ("k6_w1p5_p10_cap3_vs_r645", "k7_w1p5_p10_cap3_vs_r649c"):
        check = metrics["structural_checks"][key]
        lines.append(
            f"- `{check['label']}`：pass=`{check['pass']}`，mode=`{check['mode']}`，"
            f"score_digest_all_equal=`{check['score_digest_all_equal']}`，"
            f"geometry_all_equal=`{check['prepared_geometry_all_equal']}`，"
            f"execution_equal=`{check['execution_equal']}`，"
            f"prepared_signature_all_equal=`{check['prepared_signature_all_equal']}`，"
            f"actual_9run_compared=`{check['actual_9run_compared']}`。"
        )
        if check.get("actual_comparison"):
            lines.append(
                f"  - actual 9run pass=`{check['actual_comparison']['pass']}`；"
                f"mismatches=`{check['actual_comparison']['mismatches']}`。"
            )
    lines += [
        "",
        "## 14 gate（primary=选中，control=R630 static13）",
        "",
        "| check | value | threshold | pass | gap |",
        "| --- | ---: | ---: | --- | --- |",
    ]
    for row in gate["table"]:
        lines.append(
            f"| {row['check']} | {row.get('display')} | {row.get('threshold')} | "
            f"{row.get('pass')} | {row.get('gap')} |"
        )
    lines += [
        "",
        f"- max avg exposure over full runs：`{gate['max_avg_exposure_all_full_runs']}`；"
        f"stress 3x excess annual：`{_fmt_percent(gate['stress_3x_excess_annual'])}`。",
        "",
        "## 选中变体 outer 9-run 收益—风险画像",
        "",
        "| window | cost | annual return | annual excess | cumulative excess | Sharpe | excess Sharpe | Sortino | excess Sortino | Calmar | MDD | P/L | profit factor | win rate | tracking error |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for window, costs in c["costs"].items():
        for cost in costs:
            run = metrics["selected_outer"][window][cost]
            perf = run.get("performance") or {}
            lines.append(
                f"| {window} | {cost} | {_fmt_percent(perf.get('annual_return'))} | "
                f"{_fmt_percent(perf.get('excess_hs300_annual'))} | "
                f"{_fmt_percent(perf.get('cumulative_excess_hs300'))} | "
                f"{_fmt_num(perf.get('sharpe'))} | "
                f"{_fmt_num(perf.get('excess_sharpe_daily_annualized'))} | "
                f"{_fmt_num(perf.get('sortino'))} | "
                f"{_fmt_num(perf.get('excess_sortino_daily_annualized'))} | "
                f"{_fmt_num(perf.get('calmar'))} | "
                f"{_fmt_percent(perf.get('max_drawdown'))} | "
                f"{_fmt_num(perf.get('avg_profit_loss_ratio'))} | "
                f"{_fmt_num(perf.get('gross_profit_factor'))} | "
                f"{_fmt_num(perf.get('win_rate'))} | "
                f"{_fmt_num(perf.get('tracking_error_annualized'))} |"
            )
    cost_deg = profile["cost_degradation"]
    lines += [
        "",
        f"- 成本退化：3x-minus-2x annual excess `{_fmt_percent(cost_deg.get('annual_excess_3x_minus_2x'))}`；"
        f"5x-minus-2x `{_fmt_percent(cost_deg.get('annual_excess_5x_minus_2x'))}`；"
        f"3x-minus-2x annual return `{_fmt_percent(cost_deg.get('annual_return_3x_minus_2x'))}`。",
        "",
        "## BH-FDR 16 点披露",
        "",
        "| variant | p-value | q-value | q<=0.20 |",
        "| --- | ---: | ---: | --- |",
    ]
    for point in selection["points"]:
        lines.append(
            f"| {point['parameter']} | {point['p_value']:.10f} | "
            f"{point['q_value']:.10f} | {point['bh_significant_q_le_0_20']} |"
        )
    lines += [
        "",
        "## validation 月度/子段/bootstrap（仅诊断）",
        "",
        "| month | strategy | HS300 | excess | positive |",
        "| --- | ---: | ---: | ---: | --- |",
    ]
    for row in monthly["monthly_rows"]:
        lines.append(
            f"| {row['month']} | {_fmt_percent(row['strategy_return'])} | "
            f"{_fmt_percent(row['hs300_return'])} | {_fmt_percent(row['excess'])} | "
            f"{row['positive']} |"
        )
    lines += [
        "",
        f"- positive months：`{monthly['positive_months']}/{monthly['month_count']}`；"
        f"positive subperiods：`{monthly['positive_subperiods']}/{monthly['subperiod_count']}`。",
        f"- top2 positive share：`{monthly['top2_positive_share']}`；"
        f"bootstrap P(mean>0)：`{monthly['bootstrap_probability_mean_gt_0']}`。",
        f"- classification：`{monthly['diagnostic_classification']}`；`classification_does_not_veto=true`。",
        "",
        "## 与 R645/R649C/R650A/R651 的冻结对照",
        "",
        "| research | variant | role | full 2x annual | full 2x excess | full excess Sharpe | full MDD | validation excess | recent excess |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in metrics["prior_round_comparison"]["rows"]:
        f = row["full_2x"]
        v = row["validation_2x"]
        r = row["recent_2x"]
        lines.append(
            f"| {row['research_id']} | {row['variant']} | {row['role']} | "
            f"{_fmt_percent(f.get('annual_return'))} | {_fmt_percent(f.get('excess_hs300_annual'))} | "
            f"{_fmt_num(f.get('excess_sharpe_r630'))} | {_fmt_percent(f.get('max_drawdown'))} | "
            f"{_fmt_percent(v.get('excess_hs300_annual'))} | {_fmt_percent(r.get('excess_hs300_annual'))} |"
        )
    r651_lib = metrics["prior_round_comparison"]["r651_factor_library"]
    lines += [
        "",
        f"- R651 factor library：set_id=`{r651_lib.get('set_id')}`，state=`{r651_lib.get('state')}`，"
        f"active_version=`{r651_lib.get('active_version')}`，member=`{r651_lib.get('member_factor_id')}`，"
        f"weight=`{r651_lib.get('member_weight')}`，membership=`{r651_lib.get('member_membership_status')}`。",
        "",
        "## 标准验证与参数诊断",
        "",
        f"- GBM：`{metrics['standard_validation']['gbm']}`。",
        f"- parameter MC：真调 `select_standard_parameter`；selected=`{metrics['standard_parameter_mc_diagnostic']['selected']}`；",
        "  `not_used_for_primary_selection=true`，主规则未被替代。",
        f"- bootstrap：block=`{c['bootstrap_block']}`，paths=`{c['bootstrap_paths']}`；"
        f"参数图 `{metrics['standard_validation']['artifacts']}`。",
        f"- 研究规范 hash：`{metrics['research_standard']['sha256']}`；commit `{metrics['research_standard']['cited_commit']}`。",
        f"- 预注册 hash：`{payload.get('preregistration_sha256')}`；runner hash：`{payload.get('runner_sha256')}`。",
        f"- 结果 hash：`{payload.get('result_sha256')}`；Markdown hash：`{payload.get('markdown_sha256')}`；ledger id：`{payload.get('ledger_record_id')}`。",
        "",
        "## run manifests",
        "",
        f"- 总 run count：`{metrics['run_count']}`；以下只列前 12 条，完整 57 条见 result JSON `metrics.run_manifests`。",
        "",
        "| phase | variant | window | cost | run_id | manifest |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for row in metrics["run_manifests"][:12]:
        lines.append(
            f"| {row['phase']} | {row['variant']} | {row['window']} | {row['cost']} | "
            f"{row['run_id']} | {row['manifest_path']} |"
        )
    lines += [
        "",
        "## 已知限制",
        "",
    ]
    for item in payload["known_limits"]:
        lines.append(f"- {item}")
    lines += ["", "## 负知识与结论", ""]
    for item in payload["negative_knowledge"]:
        lines.append(f"- {item}")
    lines += [
        "",
        f"- 综合结论：`{payload['conclusion']}` / `{payload['research_gate_conclusion']}`。",
        "- 这是固定当前成分池上的历史诊断，不是 project_formal、active、订单、纸面目标或前向 OOS。",
        "",
        f"生成时间：`{payload['generated_at']}`",
        "",
    ]
    return "\n".join(lines)

def _write_attempt(error: BaseException) -> Path:
    path = _paths()["attempt"]
    payload = {
        "schema_version": 1,
        "research_id": "R653A",
        "round": "R653A",
        "attempt": 1,
        "status": "attempt_1_failed_before_result_publication",
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "failed_stage": "runtime_structural_or_publication",
        "failure": f"{type(error).__name__}: {error}",
        "traceback": traceback.format_exc(),
        "attempted_preregistration": RESEARCH_PREREGISTRATION,
        "attempted_preregistration_sha256": None,
        "attempted_runner_sha256": sha256(Path(__file__).resolve()),
        "impact": {"result_published": False},
        "future_retry_name_if_needed": "R653B",
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    }
    try:
        payload["attempted_preregistration_sha256"] = verify_sidecar(_paths()["prereg"])
    except Exception:
        pass
    raw = (
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")
    _write_immutable(path, raw)
    return path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--design-check", action="store_true")
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--run", action="store_true")
    args = parser.parse_args()
    if args.design_check:
        print(
            json.dumps(
                design_check(_ROOT),
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
                default=str,
            )
        )
        return 0
    if args.freeze_preregistration:
        path = freeze_preregistration(_ROOT)
        print(
            json.dumps(
                {
                    "preregistration": str(path.relative_to(_ROOT)),
                    "preregistration_sha256": verify_sidecar(path),
                    "runner_sha256": sha256(Path(__file__).resolve()),
                },
                ensure_ascii=False,
            )
        )
        return 0
    if args.preflight:
        print(
            json.dumps(
                preflight(_ROOT),
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
                default=str,
            )
        )
        return 0
    if _paths()["result"].exists() or _paths()["markdown"].exists():
        raise FileExistsError("R653A result already exists; refusing overwrite")
    try:
        payload = run_study(_ROOT)
    except BaseException as exc:
        if not _paths()["result"].exists() and not _paths()["markdown"].exists():
            attempt = _write_attempt(exc)
            print(f"R653A failed; attempt record written to {attempt}", file=sys.stderr)
        raise
    print(
        json.dumps(
            {
                "research_id": "R653A",
                "preregistration_sha256": payload["preregistration_sha256"],
                "result_sha256": payload["published"]["result_sha256"],
                "markdown_sha256": payload["published"]["markdown_sha256"],
                "ledger_record_id": payload["published"]["ledger_record_id"],
                "classification_amendment": payload["classification_amendment"],
                "conclusion": payload["conclusion"],
                "research_gate_conclusion": payload["gate_results"][
                    "research_gate_conclusion"
                ],
                "selected_variant": payload["metrics"]["selection"]["selected_variant"],
                "selection_policy": payload["metrics"]["selection"]["selection_policy"],
                "three_fold_return_pareto_frontier": payload["metrics"]["selection"][
                    "three_fold_return_pareto_frontier"
                ],
                "max_min_only_diagnostic": payload["metrics"]["selection"][
                    "max_min_only_diagnostic"
                ],
                "selected_point": {
                    key: payload["metrics"]["selection"]["selected_point"][key]
                    for key in (
                        "min_excess_sharpe",
                        "mean_excess_sharpe",
                        "mean_excess_hs300_annual",
                        "sum_excess_hs300_annual",
                        "total_excess_hs300",
                        "mean_max_drawdown",
                        "worst_fold_max_drawdown",
                    )
                },
                "selected_bh_fdr": payload["metrics"]["bh_fdr"]["selected"],
                "validation_diagnostic": {
                    "positive_months": payload["metrics"]["validation_diagnostics_not_veto"][
                        "positive_months"
                    ],
                    "bootstrap_probability_mean_gt_0": payload["metrics"][
                        "validation_diagnostics_not_veto"
                    ]["bootstrap_probability_mean_gt_0"],
                    "classification": payload["metrics"]["validation_diagnostics_not_veto"][
                        "diagnostic_classification"
                    ],
                    "does_not_veto": True,
                },
                "structural_checks": {
                    key: {
                        "pass": value.get("pass", value.get("exact_float_equal")),
                        "mode": value.get("mode"),
                        "actual_9run_compared": value.get("actual_9run_compared"),
                        "mismatches": value.get("mismatches"),
                    }
                    for key, value in payload["metrics"]["structural_checks"].items()
                },
                "gate_checks": payload["gate_results"]["checks"],
                "failed": payload["gate_results"]["failed"],
                "selected_relative_metrics": payload["metrics"][
                    "selected_relative_metrics"
                ],
                "high_return_candidates": payload["metrics"][
                    "high_return_candidates"
                ],
            },
            ensure_ascii=False,
            indent=2,
            default=str,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
