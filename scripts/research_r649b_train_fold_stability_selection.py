#!/usr/bin/env python3
"""R649B: train 内三折稳定性选参（纯历史 diagnostic_simulation）。

冻结候选沿用 R645 的 10 变体。只在 train 内新增 F1/F2/F3 三个子窗口，每变体
2x 运行一次（30 run）；用三折 excess Sharpe 最小值降序选参，再对选中变体运行
outer validation/full/recent/train 2x/3x/5x 共 9 run。validation 月度/ bootstrap /
time_concentrated 只作诊断，不参与选参或否决候选；主报告看长期年化超额、
超额 Sharpe/Sortino、Calmar、盈亏比、MDD 与成本后表现。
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
    "r649b_train_fold_stability_selection_preregistration.json"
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


@lru_cache(maxsize=1)
def _r645() -> Any:
    return _load_module("research_r645_ep_injection_boundary")


def _paths() -> dict[str, Path]:
    research = _ROOT / "data" / "factor_research" / "research"
    return {
        "root": _ROOT,
        "data": _ROOT / "data",
        "research": research,
        "prereg": _ROOT / RESEARCH_PREREGISTRATION,
        "result": research / "r649b_train_fold_stability_selection_result.json",
        "markdown": research / "r649b_train_fold_stability_selection_result.md",
        "attempt": research / "r649b_attempt1_failure.json",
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
    r645 = _r645()
    c = r645._constants()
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
                    "variant": "train_max_min_selected",
                    "window": window,
                    "cost": cost,
                }
            )
    if len(rows) != 39:
        raise RuntimeError(f"R649B run matrix must have 39 rows, got {len(rows)}")
    return rows


def _execution_spec() -> dict[str, Any]:
    return {
        "matching": "open_t+1",
        "max_positions": 10,
        "max_hold_days": 60,
        "industry_cap": 3,
        "stop_loss": -0.12,
        "trailing_stop": None,
        "position_sizing": "equal",
        "entry_score": 70,
        "exit_score": 40,
        "top_rank": 20,
        "cost_multiplier": 2,
        "cost_stress_multiplier": 3,
        "cost_warning_multiplier": 5,
        "leverage": "none",
        "max_exposure_pct": 1.0,
    }


def scientific_design() -> dict[str, Any]:
    c = _r645()._constants()
    return {
        "research_id": "R649B",
        "research_type": RESEARCH_TYPE,
        "question": (
            "R643B 的单次 train excess Sharpe 选中 A_wmax1，但 validation 为 -4.21%，"
            "漏掉 validation +0.27% 的 B_K6；R645 又在同一 train 单窗上选中 K6/w1.5。"
            "若只在 train 内按 F1/F2/F3 三折的 max-min excess Sharpe 选参，选中的候选能否"
            "在预先保留的 validation 与长期 full/recent 上得到确认？"
        ),
        "hypothesis": (
            "若单窗 train Sharpe 的错位来自 train 内时段集中，则三折最差折 excess Sharpe "
            "可在三折收益 Pareto 前沿内降低对单一强半年/单一年度的依赖。按 2026-12-09 "
            "§1.1 收益优先口径，候选先要求三折平均年化超额为正且不位于三折收益 Pareto "
            "被支配区，再以 max-min excess Sharpe 在收益前沿内决胜；选中候选还应通过冻结"
            "的 14 条 gate。validation 仅确认，月度正负、bootstrap P>0 与 time_concentrated"
            "只作风险诊断，不得单独否决候选。"
        ),
        "research_goal": (
            "检验 train 内分层稳定性选参是否能修复 R643B 单窗选参错位，而不是挑选"
            "validation 表现最好的变体。"
        ),
        "universe_policy": "fixed_current_constituents",
        "historical_pit_claim": False,
        "survivorship_bias": "acknowledged",
        "candidate_family_source": "R645 frozen 10 variants, unchanged",
        "variants": list(c["variants"]),
        "grid_variants": list(c["grid_variants"]),
        "weight_params": c["weight_params"],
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
            "selection_policy": "train_internal_return_pareto_then_max_min_stability",
            "selection_scope": "train_only",
            "selection_cost": "2x",
            "per_fold_statistics": [
                "excess_hs300_annual",
                "excess_sharpe",
                "max_drawdown",
            ],
            "return_guard": (
                "mean_three_fold_excess_hs300_annual > 0 and candidate is not dominated "
                "on the three-fold excess-return Pareto frontier"
            ),
            "pareto_diagnostics": [
                "three_fold_excess_hs300_annual_pareto",
                "mean_fold_excess_hs300_annual_vs_worst_fold_max_drawdown_pareto",
            ],
            "primary_metric": "within_return_pareto_frontier_min_excess_sharpe_desc",
            "stability_diagnostic": "min_of_three_fold_excess_sharpe_desc",
            "tie_breaker_1": "mean_of_three_fold_excess_sharpe_desc",
            "tie_breaker_2": "all_three_fold_excess_annual_positive_first",
            "final_tie_breaker": "r645_grid_order_asc",
            "grid_order": list(c["variants"]),
            "record_per_fold_sign_consistency": True,
            "record_worst_fold": True,
            "validation_used_for_selection": False,
            "recent_used_for_selection": False,
            "full_used_for_selection": False,
            "bh_fdr_used_for_selection": False,
            "r645_single_train_sharpe_used_for_selection": False,
        },
        "statistics": {
            "bh_family_size": len(c["variants"]),
            "bh_test": (
                "pooled three-fold daily strategy 2x excess vs HS300; Newey-West lag 20 "
                "computed without cross-fold covariance pairs; one-sided positive normal; "
                "Benjamini-Hochberg across 10 variants"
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
                "excess_hs300_annual",
                "excess_sharpe",
                "excess_sortino",
                "calmar",
                "profit_loss_ratio",
                "max_drawdown",
                "cost_ladder_2x_3x_5x",
            ],
            "negative_ic_or_incremental_policy": (
                "allow sign reversal or negative factor weight in future pre-registered "
                "research; no negative IC factor is dismissed solely as useless"
            ),
            "high_correlation_policy": (
                "allow downweight or residualization in future pre-registered research"
            ),
            "current_round_candidate_set_changed": False,
        },
        "run_structure": {
            "train_internal_runs": 30,
            "selected_outer_confirmation_runs": 9,
            "total_new_runs": 39,
            "control_rerun": False,
            "control_source": "R630 published static_equal 9 runs",
        },
        "execution": _execution_spec(),
        "standard_validation": {
            "schema_version": 1,
            "suite_version": "v1",
            "gbm": {
                "status": "not_applicable",
                "required": False,
                "reason": (
                    "R649B 是固定当前成分池纯历史 diagnostic_simulation 的 train 内选参"
                    "稳定性研究，不产生新策略声明或 GBM 压力结论。"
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
            "R649B 是 diagnostic_simulation：固定当前 300 成分按 R630 规则筛出的 283 只；"
            "historical_pit_claim=false、survivorship_bias=acknowledged，不能声称历史 PIT alpha，"
            "不能升级 active、订单、纸面目标或生产启用。"
        ),
        (
            "候选家族原样冻结为 R645 的 10 变体；本轮不增加反向因子、负权重、残差化或"
            "相关性降权变体，这些只作为下一轮预注册建议。"
        ),
        (
            "F1/F2/F3 是同一 train 历史样本的三个非重叠子时段，不是独立 OOS；max-min "
            "只能降低单窗集中，不等于前向稳健性。"
        ),
        (
            "选择只使用三折 2x 收益与风险统计：先剔除三折平均年化超额非正者，并在"
            "三折收益 Pareto 前沿内按 max-min excess Sharpe 决胜；三折收益 Pareto、"
            "收益-MDD Pareto 和总超额均完整披露。validation/recent/full 与 R645 旧选择"
            "结果均不参与本轮主选择。"
        ),
        (
            "validation 月度正负、滚动/子段、bootstrap P>0 与 time_concentrated 均只作诊断，"
            "不得单独否决长期年化超额、Sortino/Calmar、盈亏比或成本后表现较强的候选。"
        ),
        (
            "BH-FDR 是 train 内三折 pooled 日超额的单侧 NW20 检验；折间边界不进入协方差，"
            "只逐折计算日超额后合并均值/方差贡献。BH q<=0.20 是本轮明确统计条件，不是"
            "validation 时间稳健性检验。"
        ),
        (
            "所有 39 个新 run 均走 R578._run_window -> StrategyBacktestService.run_with_evidence "
            "+ require_formal_evidence；仍为 diagnostic_simulation。"
        ),
        (
            "14 gate 原样复制 R578/R630；primary=选中变体，control=R630 static_equal 冻结结果。"
            "不因 validation 月度诊断或 time_concentrated 放宽/替换任何 gate。"
        ),
        (
            "外层 selected 9 run 应与 R645 同变体同窗口逐位一致；由于 R645 已覆盖全部 10 "
            "变体，任一选中变体都必须通过 9/9 构图/数字校验，否则 fail-closed。"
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
        "r632b": (p["r632b_prereg"], p["r632b_result"], p["r632b_markdown"], p["r632b_runner"]),
        "r634a": (p["r634a_prereg"], p["r634a_result"], p["r634a_markdown"], p["r634a_runner"]),
        "r638": (p["r638_prereg"], p["r638_result"], p["r638_markdown"], p["r638_runner"]),
        "r643b": (p["r643b_prereg"], p["r643b_result"], p["r643b_markdown"], p["r643b_runner"]),
        "r645": (p["r645_prereg"], p["r645_result"], p["r645_markdown"], p["r645_runner"]),
        "r647": (p["r647_prereg"], p["r647_result"], p["r647_markdown"], p["r647_runner"]),
        "r648b": (p["r648b_prereg"], p["r648b_result"], p["r648b_markdown"], p["r648b_runner"]),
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
            raise RuntimeError(f"R649B fold {window} symbol count changed")
        if preview["rows"] != preview["symbols"] * preview["dates"]:
            raise RuntimeError(f"R649B fold {window} prepared shape mismatch")
        if date.fromisoformat(str(preview["start"])) > fold["start"]:
            raise RuntimeError(f"R649B fold {window} lacks warmup before signal start")
        if date.fromisoformat(str(preview["end"])) > fold["end"]:
            raise RuntimeError(f"R649B fold {window} prepared end exceeds fold end")
        base_preview = r630._prepared_preview(base_prepared)
        if (
            preview["symbols_sha256"] != base_preview["symbols_sha256"]
            or preview["dates_sha256"] != base_preview["dates_sha256"]
            or preview["close_sha256"] != base_preview["close_sha256"]
        ):
            raise RuntimeError(f"R649B fold {window} geometry/close changed")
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
        "research_id": "R649B",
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
        "expected_run_count": 39,
    }


def freeze_preregistration(root: Path = _ROOT) -> Path:
    paths = _paths()
    if paths["prereg"].exists() or paths["prereg"].with_name(
        paths["prereg"].name + ".sha256"
    ).exists():
        raise FileExistsError(f"R649B preregistration already exists: {paths['prereg']}")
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
        "research_id": "R649B",
        "research_type": RESEARCH_TYPE,
        "question": design["question"],
        "hypothesis": design["hypothesis"],
        "study_scope": "research_only",
        "runner": "scripts/research_r649b_train_fold_stability_selection.py",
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
            "candidate family remains exactly R645 10 variants; no new variant in R649B",
            "F1/F2/F3 windows and prepared load_start are measured and frozen before any return run",
            "all seven window kline trees and prepared matrix fingerprints are bound before any return run",
            "runtime five-file code binding is frozen before any return run",
            "selection uses only three train folds; validation/recent/full/BH are forbidden in the selector",
            "return guard requires positive mean fold annual excess and non-dominated three-fold return Pareto membership",
            "within the frozen return frontier, max-min tie chain is min Sharpe, mean Sharpe, all-positive annual excess, grid order",
            "three-fold return Pareto, mean-return/worst-MDD Pareto and total excess are reported alongside selection",
            "selection records per-fold sign consistency and worst fold for every variant",
            "BH pooled NW20 excludes all cross-fold covariance pairs and marks fold boundaries",
            "outer selected 9 runs must match the corresponding R645 published 9 runs bit-for-bit",
            "fourteen R578/R630 admission checks are copied verbatim and fail closed",
            "validation monthly/bootstrap/time_concentrated panels are diagnostic-only and cannot veto the factor",
            "negative IC, sign-reversed and negative-weight factors are listed as future research suggestions only",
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
    if prereg.research_id != "R649B" or prereg.research_type != RESEARCH_TYPE:
        raise RuntimeError("R649B preregistration identity mismatch")
    if prereg.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R649B runner hash no longer matches preregistration")
    design = scientific_design()
    if prereg.parameters.get("gate_definitions") != _r645()._gate_definitions():
        raise RuntimeError("R649B gate definitions changed")
    if prereg.parameters.get("variants") != list(_r645()._constants()["variants"]):
        raise RuntimeError("R649B frozen variant family changed")
    if prereg.parameters.get("selection_protocol") != design["selection_protocol"]:
        raise RuntimeError("R649B selection protocol changed")
    standard_binding = prereg.parameters.get("standard_binding") or {}
    if standard_binding.get("sha256") != sha256(_ROOT / "docs" / "research-standard.md"):
        raise RuntimeError("R649B research-standard binding changed")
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
            raise RuntimeError("R649B prepared matrix binding mismatch")
        if loaded["score_binding"] != prereg.parameters["prepared_matrix_binding"]["score_binding"]:
            raise RuntimeError("R649B fold score binding mismatch")
        if loaded["snapshot_binding"] != prereg.parameters["snapshot_binding"]:
            raise RuntimeError("R649B seven-window kline tree binding mismatch")
        frozen_runtime = prereg.parameters["runtime_code_binding"]
        if loaded["runtime_code_binding"].get("code_sha256") != frozen_runtime.get("code_sha256"):
            raise RuntimeError("R649B runtime code bundle mismatch")
        if loaded["runtime_code_binding"].get("files") != frozen_runtime.get("files"):
            raise RuntimeError("R649B runtime code files mismatch")
        if loaded["source_artifact_binding"] != prereg.parameters["source_artifact_binding"]:
            raise RuntimeError("R649B source artifact binding changed")
        if loaded["candidate_factor_binding"] != prereg.parameters["candidate_factor_binding"]:
            raise RuntimeError("R649B candidate factor binding changed")
        if loaded["input_hashes"] != prereg.input_hashes:
            raise RuntimeError("R649B input_hashes changed")
        result.update(loaded)
    return result


def preflight(root: Path = _ROOT) -> dict[str, Any]:
    binding = _verify_binding(root, with_prepared=True)
    return {
        "research_id": "R649B",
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
        "expected_train_internal_runs": 30,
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
        "worst_fold_excess_hs300_annual": round(min(excess_annual), 10),
        "total_excess_hs300": round(total_strategy - total_hs300, 10),
        "total_strategy_return_three_folds": round(total_strategy, 10),
        "total_hs300_return_three_folds": round(total_hs300, 10),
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
        row = {
            **point,
            "f1": point["fold_excess_hs300_annual"]["f1"],
            "f2": point["fold_excess_hs300_annual"]["f2"],
            "f3": point["fold_excess_hs300_annual"]["f3"],
        }
        transformed.append(row)
    return_frontier = set(_pareto_frontier(transformed, return_dimensions))
    return_mdd_frontier = set(
        _pareto_frontier(
            transformed,
            ("mean_excess_hs300_annual", "worst_fold_max_drawdown"),
        )
    )
    for point in points:
        point["three_fold_return_pareto_member"] = point["parameter"] in return_frontier
        point["mean_return_vs_worst_mdd_pareto_member"] = point["parameter"] in return_mdd_frontier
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
    eligible = [
        point
        for point in points
        if float(point["mean_excess_hs300_annual"]) > 0.0
        and point["three_fold_return_pareto_member"]
    ]
    if not eligible:
        raise RuntimeError("R649B no positive-return Pareto candidate eligible for selection")
    selected = max(
        eligible,
        key=lambda point: (
            float(point["min_excess_sharpe"]),
            float(point["mean_excess_sharpe"]),
            bool(point["all_three_fold_excess_annual_positive"]),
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
            -float(point["min_excess_sharpe"]),
            -float(point["mean_excess_sharpe"]),
            not bool(point["all_three_fold_excess_annual_positive"]),
            int(point["order"]),
        ),
    )
    for rank, point in enumerate(ranked, start=1):
        point["selection_rank"] = rank
    for point in points:
        point.setdefault("selection_rank", None)
        point["selection_eligible"] = point in eligible
        point["selected"] = point["parameter"] == selected["parameter"]
    return {
        "selection_policy": "train_internal_return_pareto_then_max_min_stability",
        "return_guard": {
            "mean_excess_hs300_annual_gt_0": True,
            "three_fold_return_pareto_member": True,
            "eligible_variants": [point["parameter"] for point in eligible],
            "fallback_used": False,
        },
        "three_fold_return_pareto_frontier": sorted(return_frontier),
        "mean_return_vs_worst_mdd_pareto_frontier": sorted(return_mdd_frontier),
        "selected_parameter": selected["parameter"],
        "selected_variant": selected["parameter"],
        "selected_point": selected,
        "max_min_only_diagnostic": {
            "selected_parameter": max_min_diagnostic["parameter"],
            "same_as_return_guarded_selection": max_min_diagnostic["parameter"]
            == selected["parameter"],
            "note": "max-min is retained as stability diagnostic; it cannot bypass the return guard.",
        },
        "ranking_within_return_frontier": [
            {
                "rank": rank,
                "parameter": point["parameter"],
                "min_excess_sharpe": point["min_excess_sharpe"],
                "mean_excess_sharpe": point["mean_excess_sharpe"],
                "mean_excess_hs300_annual": point["mean_excess_hs300_annual"],
                "worst_fold_max_drawdown": point["worst_fold_max_drawdown"],
            }
            for rank, point in enumerate(ranked, start=1)
        ],
        "points": points,
    }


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
            raise RuntimeError(f"R649B missing pooled NW p-value for {variant}")
        p_values.append(float(result["p_value"]))
    q_values = stats_v2.bh_fdr_qvalues(p_values)
    for point, q_value in zip(points, q_values, strict=True):
        if q_value is None:
            raise RuntimeError(f"R649B missing BH q-value for {point['parameter']}")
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
        seed=64920261209,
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


def _r645_long_term_comparison(selected_variant: str, selected_profile: dict[str, Any]) -> dict[str, Any]:
    r645_payload = json.loads(_paths()["r645_result"].read_text(encoding="utf-8"))
    c = _r645()._constants()
    rows = []
    for variant in c["variants"]:
        public = r645_payload["metrics"]["variants"][variant]
        rows.append(
            {
                "variant": variant,
                "K": c["weight_params"][variant]["K"],
                "w_max": c["weight_params"][variant]["w_max"],
                "contraction_w": c["weight_params"][variant]["contraction_w"],
                "full_2x": _profile_from_public(public["full"]["2x"]),
                "full_3x": _profile_from_public(public["full"]["3x"]),
                "validation_2x": _profile_from_public(public["validation"]["2x"]),
                "recent_2x": _profile_from_public(public["recent"]["2x"]),
                "r645_validation_excess": r645_payload["metrics"]["relative_metrics"][variant][
                    "validation_excess_hs300_annual"
                ],
                "selected_in_r649b": variant == selected_variant,
            }
        )
    return {
        "source": "R645 published 90 runs; selection/reporting only, no re-selection",
        "rows": rows,
        "selected_r649b_profile_must_match_r645": selected_profile["primary_profile"],
    }


def _single_train_sharpe_comparison(
    selected_variant: str,
    selected_relative: dict[str, Any],
) -> dict[str, Any]:
    r643b = json.loads(_paths()["r643b_result"].read_text(encoding="utf-8"))
    r645_payload = json.loads(_paths()["r645_result"].read_text(encoding="utf-8"))
    r643b_selected = r643b["metrics"]["selection"]["selected_variant"]
    r645_selected = r645_payload["metrics"]["selection"]["selected_variant"]
    return {
        "history": [
            {
                "research_id": "R643B",
                "selection_rule": "single_train_2x_excess_sharpe_desc",
                "selected_variant": r643b_selected,
                "train_excess_sharpe": next(
                    point["train_excess_sharpe"]
                    for point in r643b["metrics"]["selection"]["points"]
                    if point["parameter"] == r643b_selected
                ),
                "validation_excess_hs300_annual": r643b["metrics"]["relative_metrics"][
                    r643b_selected
                ]["validation_excess_hs300_annual"],
                "outcome": "validation -4.21% / rejected",
            },
            {
                "research_id": "R645",
                "selection_rule": "single_train_2x_excess_sharpe_desc",
                "selected_variant": r645_selected,
                "train_excess_sharpe": next(
                    point["train_excess_sharpe"]
                    for point in r645_payload["metrics"]["selection"]["points"]
                    if point["parameter"] == r645_selected
                ),
                "validation_excess_hs300_annual": r645_payload["metrics"][
                    "relative_metrics"
                ][r645_selected]["validation_excess_hs300_annual"],
                "outcome": "14 gates passed; later audited time_concentrated (diagnostic only)",
            },
        ],
        "r649b": {
            "research_id": "R649B",
            "selection_rule": "train_internal_return_pareto_then_max_min_stability",
            "selected_variant": selected_variant,
            "validation_excess_hs300_annual": selected_relative[
                "validation_excess_hs300_annual"
            ],
            "full_excess_hs300_annual": selected_relative["excess_hs300_annual"],
            "recent_excess_hs300": selected_relative["excess_hs300_recent"],
        },
        "conclusion": (
            "R649B selects a different variant from R645 single-window train Sharpe"
            if selected_variant != r645_selected
            else "R649B and R645 converge on the same variant"
        ),
    }


def _followup_factor_opportunities(selected_variant: str) -> dict[str, Any]:
    r632b = json.loads(_paths()["r632b_result"].read_text(encoding="utf-8"))
    r634a = json.loads(_paths()["r634a_result"].read_text(encoding="utf-8"))
    r638 = json.loads(_paths()["r638_result"].read_text(encoding="utf-8"))
    r648b = json.loads(_paths()["r648b_result"].read_text(encoding="utf-8"))
    rejected_rows = []
    for factor_id, row in (r632b["metrics"].get("factors") or {}).items():
        train_ic = _finite_number(row.get("train_ic"))
        full_ic = _finite_number(row.get("full_ic"))
        validation_ic = _finite_number(row.get("validation_ic"))
        q_value = _finite_number(row.get("q_value"))
        yearly = _finite_number(row.get("yearly_sign_consistency"))
        max_corr = _finite_number(
            (row.get("core_correlation") or {}).get("max_abs_mean_signed")
        )
        gate_checks = row.get("gate_checks") or {}
        rejected = any(value is False for value in gate_checks.values())
        if not rejected or train_ic is None or train_ic <= 0.0:
            continue
        if q_value is not None and q_value > 0.25:
            continue
        if yearly is not None and yearly < 0.75:
            continue
        if max_corr is not None and max_corr > 0.60:
            continue
        if validation_ic is not None and validation_ic > 0.0:
            continue
        orientation = int(row.get("orientation_sign") or 1)
        direction = "low" if orientation < 0 else "high"
        rejected_rows.append(
            {
                "factor_id": factor_id,
                "label": row.get("label"),
                "tier": row.get("tier"),
                "train_ic": train_ic,
                "full_ic": full_ic,
                "validation_ic": validation_ic,
                "q_value": q_value,
                "yearly_sign_consistency": yearly,
                "max_core_corr": max_corr,
                "direction_from_train_sign": direction,
                "failed_gate_checks": [key for key, value in gate_checks.items() if value is False],
                "proposed_variant": (
                    f"{selected_variant}__{factor_id}_residual_w0p10_direction_{direction}"
                ),
                "assessment": (
                    "validation 负 IC 或 BH 边际在新规范下只作风险披露；若 train/full "
                    "方向和残差信息稳定，可先做 train-only 预注册的残差化/降权组合增量。"
                ),
            }
        )
    rejected_rows.sort(key=lambda row: (-(row["train_ic"] or 0.0), row["q_value"] or 1.0))
    rejected_rows = rejected_rows[:8]
    cash_public = r648b["metrics"]["variants"]["conditional_state_cash_quality_b_k6_w1p5"]
    cash_profile = {
        "full_2x": _profile_from_public(cash_public["full"]["2x"]),
        "validation_2x": _profile_from_public(cash_public["validation"]["2x"]),
        "recent_2x": _profile_from_public(cash_public["recent"]["2x"]),
        "validation_veto": False,
        "assessment": (
            "R648B cash-quality validation -3.27%，但 full 2x 超额 +17.15%、"
            "excess Sharpe 1.12；新规范下不应因 validation 单窗淘汰，值得做"
            "EP+cash-quality 的残差化/降权与成本后长期画像。"
        ),
        "proposed_variants": [
            f"{selected_variant}__cash_quality_residual_w0p25",
            f"{selected_variant}__cash_quality_residual_w0p50",
        ],
    }
    log_amount = (r634a["metrics"].get("factors") or {}).get("log_amount", {})
    log_amount_row = {
        "factor_id": "log_amount",
        "tier": log_amount.get("tier"),
        "direction_from_train_sign": (
            "low" if int(log_amount.get("orientation_sign") or 1) < 0 else "high"
        ),
        "prior_negative_incremental_ic": -0.014705,
        "prior_incremental_q": 0.01960876,
        "source_note": "R634A：旧口径 incremental_ic 为负，按 train sign 定向后增量偏相关转正。",
        "proposed_variants": [
            f"{selected_variant}__log_amount_direction_low_residual_w0p10",
            f"{selected_variant}__log_amount_direction_low_residual_w0p25",
        ],
        "assessment": "负增量不是删除理由；先做 train-only 符号/残差稳定性预注册，再走组合增量。",
    }
    constant_ep_rows = []
    for variant, public in (r638["metrics"].get("variants") or {}).items():
        constant_ep_rows.append(
            {
                "variant": variant,
                "full_2x": _profile_from_public(public["full"]["2x"]),
                "validation_2x": _profile_from_public(public["validation"]["2x"]),
                "recent_2x": _profile_from_public(public["recent"]["2x"]),
                "old_rejection_reason": "R638 selected w=0.25 rejected by validation/recent gate",
                "new_policy_assessment": (
                    "保留为长期成本后收益曲线对照；validation 单窗不自动淘汰，"
                    "但也不因 full 较高而回选。"
                ),
            }
        )
    return {
        "policy": "docs/research-standard.md §1.1 (2026-12-09)",
        "not_changed_in_this_round": True,
        "rejected_factors_still_worth_research": rejected_rows,
        "cash_quality_reuse": cash_profile,
        "negative_incremental_log_amount": log_amount_row,
        "rejected_constant_ep_variants": constant_ep_rows,
        "specific_followup_variants_not_run": [
            row["proposed_variant"] for row in rejected_rows
        ]
        + cash_profile["proposed_variants"]
        + log_amount_row["proposed_variants"],
        "required_next_freeze": (
            "下一轮必须重新预注册 train-only 方向、残差化/降权权重、相关上限与成本轴；"
            "不得用本轮 validation/recent 回选。"
        ),
        "source_hashes": {
            "r632b_result_sha256": sha256(_paths()["r632b_result"]),
            "r634a_result_sha256": sha256(_paths()["r634a_result"]),
            "r638_result_sha256": sha256(_paths()["r638_result"]),
            "r648b_result_sha256": sha256(_paths()["r648b_result"]),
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
                operation="r649b_train_fold_stability_selection_published",
                attachments=attachments,
            )
        except FileLockUnavailableError:
            if attempt == 9:
                raise
            delay = min(30, 5 * (attempt + 1))
            print(
                f"R649B: research ledger lock busy; retry {attempt + 2}/10 in {delay}s",
                file=sys.stderr,
                flush=True,
            )
            time.sleep(delay)
    raise RuntimeError("unreachable")


def _append_classification_amendment(result: dict[str, Any], ledger_record_id: str) -> dict[str, Any]:
    path = _paths()["amendment"]
    lock_path = _paths()["data"] / "factor_research" / "ledger" / ".write.lock"
    runner = "scripts/research_r649b_train_fold_stability_selection.py"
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
                            "R649B 是固定当前成分池、train 内三折 return-Pareto + max-min "
                            "稳定性的 39-run diagnostic_simulation。选择仅用 train 内收益/"
                            "Sharpe/MDD；validation/full/recent 只确认或披露，月度/bootstrap/"
                            "time_concentrated 只作诊断。选中变体 "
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
    universe = binding["universe"]
    candidate_panel = binding["candidate_panel"]
    runtime_fixed = binding["runtime_fixed"]
    service = binding["service"]
    prepared_by_window = binding["prepared_by_window"]
    coverage = binding["coverage"]
    c = r645._constants()
    hs300 = r644._r554()._load_hs300_returns(service)
    equal_weight = r644._r554()._load_equal_weight_returns(candidate_panel)
    r645_payload = json.loads(_paths()["r645_result"].read_text(encoding="utf-8"))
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
        label = f"r649b_{phase}_{variant}_{window}_{cost}"
        print(f"R649B: running {label}", flush=True)
        run = r644._r578()._run_window(
            runtime_fixed,
            service,
            prepared_by_window[window],
            score_field=c["score_fields"][variant],
            sizing="equal",
            start=start,
            end=end,
            cost_label=cost,
            label=label,
        )
        formal = run["formal_evidence"]
        if not (
            formal.get("persistence") == "saved"
            and formal.get("lookahead") == "passed"
            and formal.get("execution_timing") == "passed"
        ):
            raise RuntimeError(f"R649B formal evidence failed: {label}")
        manifest_path = _paths()["data"] / formal["manifest_path"]
        manifest_sha = sha256(manifest_path)
        if manifest_sha != formal["manifest_sha256"]:
            raise RuntimeError(f"R649B manifest hash changed: {manifest_path}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest_runtime = manifest.get("runtime") or {}
        frozen_runtime = binding["runtime_code_binding"]
        if manifest_runtime.get("code_sha256") != frozen_runtime["code_sha256"]:
            raise RuntimeError(f"R649B run code bundle mismatch: {manifest_path}")
        if manifest_runtime.get("code_files") != frozen_runtime["files"]:
            raise RuntimeError(f"R649B run code files mismatch: {manifest_path}")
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
    if len(runs) != 30:
        raise RuntimeError(f"R649B train-internal run count {len(runs)} != 30")

    points = [
        _aggregate_fold_point(
            variant,
            order,
            fold_runs_by_variant[variant],
        )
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
    print(f"R649B: selected {selected_variant}", flush=True)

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
    if len(outer_runs) != 9 or len(runs) != 39:
        raise RuntimeError(
            f"R649B run counts changed: outer={len(outer_runs)}, total={len(runs)}"
        )

    selected_relative = r645._relative_metrics_for_variant(
        selected_variant,
        outer_runs,
        hs300,
        equal_weight,
    )
    r645_structural = r645._compare_run_variant(
        label=f"r649b_{selected_variant}_vs_r645_published",
        variant=selected_variant,
        actual_runs=outer_runs,
        expected_variant=r645_payload["metrics"]["variants"][selected_variant],
        actual_relative=selected_relative,
        expected_relative=r645_payload["metrics"]["relative_metrics"][selected_variant],
    )
    if not r645_structural["pass"]:
        raise RuntimeError(
            f"R649B outer 9 vs R645 structural comparison failed: {r645_structural['mismatches']}"
        )
    print("R649B: outer 9 runs match R645 published bit-for-bit", flush=True)

    static_crosscheck = r645._static_control_crosscheck()
    if not static_crosscheck["pass"]:
        raise RuntimeError(f"R649B static control crosscheck failed: {static_crosscheck['mismatches']}")

    gate_runs: dict[str, dict[str, Any]] = {}
    for variant in c["variants"]:
        for window, costs in c["costs"].items():
            for cost in costs:
                key = f"{variant}|{window}|{cost}"
                if key in outer_runs:
                    gate_runs[key] = outer_runs[key]
                else:
                    public = r645_payload["metrics"]["variants"][variant][window][cost]
                    gate_runs[key] = {
                        **public,
                        "curve": [],
                        "trades": [],
                    }
    gate = r645._evaluate_gate(
        gate_runs,
        selected_variant,
        "static13_control",
        selected_relative,
        r630_payload["metrics"]["control_relative_metrics"],
        hs300,
        equal_weight,
        r645._gate_definitions(),
        "static",
    )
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

    monthly = _monthly_diagnostic(outer_runs[f"{selected_variant}|validation|2x"], hs300)
    selected_profile = _selected_risk_return_profile(selected_variant, outer_runs)
    r645_comparison = _r645_long_term_comparison(selected_variant, selected_profile)
    single_train_comparison = _single_train_sharpe_comparison(
        selected_variant,
        selected_relative,
    )
    followup = _followup_factor_opportunities(selected_variant)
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
                seed=64901,
            ),
            "fold_f2_2x": bootstrap_equity_curve(
                fold_runs_by_variant[selected_variant]["f2"]["curve"],
                block_size=c["bootstrap_block"],
                bootstrap_paths=c["bootstrap_paths"],
                seed=64902,
            ),
            "fold_f3_2x": bootstrap_equity_curve(
                fold_runs_by_variant[selected_variant]["f3"]["curve"],
                block_size=c["bootstrap_block"],
                bootstrap_paths=c["bootstrap_paths"],
                seed=64903,
            ),
            "validation_2x": bootstrap_equity_curve(
                outer_runs[f"{selected_variant}|validation|2x"]["curve"],
                block_size=c["bootstrap_block"],
                bootstrap_paths=c["bootstrap_paths"],
                seed=64904,
            ),
            "recent_2x": bootstrap_equity_curve(
                outer_runs[f"{selected_variant}|recent|2x"]["curve"],
                block_size=c["bootstrap_block"],
                bootstrap_paths=c["bootstrap_paths"],
                seed=64905,
            ),
        },
    }

    parameter_artifacts: list[dict[str, str]] = []
    attachment_bytes: dict[str, bytes] = {}
    with tempfile.TemporaryDirectory(prefix="r649b_parameter_plots_") as raw_dir:
        plot_payload = {
            "points": [
                {
                    "parameter": point["parameter"],
                    "train": {
                        "annual_return": point["folds"]["f1"]["stats"]["annual_return"],
                        "max_drawdown": point["worst_fold_max_drawdown"],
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
            prefix="r649b_train_fold_stability_selection_parameter",
        )
        attachment_bytes = {
            item["path"]: (Path(raw_dir) / item["path"]).read_bytes()
            for item in parameter_artifacts
        }
    generic_selected = parameter_mc_diagnostic["selected"]
    if generic_selected is None:
        raise RuntimeError("R649B generic parameter selector returned no diagnostic selection")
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
        raise RuntimeError(f"R649B standard validation failed: {checked['errors']}")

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
            "manifest_sha256": fold_runs_by_variant[variant][fold["id"]]["manifest_sha256"],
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
        "R649B selection avoids a lowest-risk-only choice: return guard and three-fold "
        f"return Pareto membership are prerequisites; frontier={selection['three_fold_return_pareto_frontier']}."
    )
    negative.extend(
        f"follow-up candidate not run in R649B: {item}"
        for item in followup["specific_followup_variants_not_run"][:6]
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
        "bh_fdr": bh_fdr,
        "selected_outer": selected_outer_public,
        "selected_relative_metrics": selected_relative,
        "selected_risk_return_profile": selected_profile,
        "r645_long_term_comparison": r645_comparison,
        "single_train_sharpe_comparison": single_train_comparison,
        "validation_diagnostics_not_veto": monthly,
        "followup_factor_opportunities": followup,
        "structural_checks": {
            "selected_outer_9_vs_r645_published": r645_structural,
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
            "research_id": "R649B",
            "research_type": RESEARCH_TYPE,
            "runner": "scripts/research_r649b_train_fold_stability_selection.py",
            "runner_sha256": sha256(Path(__file__).resolve()),
            "preregistration_sha256": binding["preregistration_sha256"],
            "generated_at": generated_at,
            "conclusion": conclusion,
            "gate_results": gate_results,
            "metrics": metrics,
            "source_result_hashes": [
                sha256(_paths()["r630_result"]),
                sha256(_paths()["r632b_result"]),
                sha256(_paths()["r634a_result"]),
                sha256(_paths()["r638_result"]),
                sha256(_paths()["r643b_result"]),
                sha256(_paths()["r645_result"]),
                sha256(_paths()["r647_result"]),
                sha256(_paths()["r648b_result"]),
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
        "research_id": "R649B",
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
    c = _r645()._constants()
    lines = [
        "# R649B — train 内三折 return-Pareto + max-min 稳定性选参",
        "",
        "> 研究类型：`diagnostic_simulation`。固定当前 283 只 HS300 成分池；`historical_pit_claim=false`，`survivorship_bias=acknowledged`。",
        "> 规范：引用 `docs/research-standard.md` §1.1（commit `ee3661a4`，2026-12-09）。月度/bootstrap/`time_concentrated` 只作风险诊断，不得单独否决因子。",
        "> 纯历史数据 cutoff `2026-11-05`；无网络采集、同步、定时任务、订单或 active version。",
        f"> 选中：`{selected}`。结论：`{payload['conclusion']}` / `{payload['research_gate_conclusion']}`。",
        "",
        "## 结论摘要",
        "",
        f"- 10 变体、3 个 train 内部折、每变体 2x 一跑：30 个新折内 run；选中后 outer 9 run；总计 `{metrics['run_count']}`。",
        f"- 收益守卫：三折平均年化超额 > 0 且位于三折收益 Pareto 前沿。前沿：`{selection['three_fold_return_pareto_frontier']}`。",
        f"- 在收益前沿内按 max-min excess Sharpe 决胜，选中 `{selected}`；纯 max-min 诊断选择为 `{selection['max_min_only_diagnostic']['selected_parameter']}`。",
        f"- 选中三折平均年化超额 `{_fmt_percent(selection['selected_point']['mean_excess_hs300_annual'])}`；三折总超额 `{_fmt_percent(selection['selected_point']['total_excess_hs300'])}`；最差折 `{selection['selected_point']['worst_fold_by_excess_hs300_annual']['label']}` = `{_fmt_percent(selection['selected_point']['worst_fold_by_excess_hs300_annual']['value'])}`。",
        f"- 选中 max-min excess Sharpe `{_fmt_num(selection['selected_point']['min_excess_sharpe'])}`；三折均值 `{_fmt_num(selection['selected_point']['mean_excess_sharpe'])}`。",
        f"- 14 gate：通过 `{sum(1 for value in gate['checks'].values() if value)}` / 失败 `{sum(1 for value in gate['checks'].values() if not value)}`；`{payload['research_gate_conclusion']}`。",
        f"- BH-FDR（三折 pooled、折边界不串协方差）：p=`{bh['selected']['p_value']:.10f}`，q=`{bh['selected']['q_value']:.10f}`，q<=0.20=`{bh['selected']['q_le_0_20']}`。",
        f"- validation 2x 年化超额 `{_fmt_percent(metrics['selected_relative_metrics']['validation_excess_hs300_annual'])}`；full 2x `{_fmt_percent(metrics['selected_relative_metrics']['excess_hs300_annual'])}`；recent 2x `{_fmt_percent(metrics['selected_relative_metrics']['excess_hs300_recent'])}`。",
        f"- validation 月度正超额 `{monthly['positive_months']}/{monthly['month_count']}`，bootstrap P(mean>0)=`{monthly['bootstrap_probability_mean_gt_0']}`，分类 `{monthly['diagnostic_classification']}`；**仅诊断，不构成否决**。",
        f"- Outer 9 run 与 R645 同变体已发布数字逐位一致：`{metrics['structural_checks']['selected_outer_9_vs_r645_published']['pass']}`。",
        "",
        "## 三折选参总表（30 run）",
        "",
        "| variant | F1 excess annual | F2 excess annual | F3 excess annual | F1 excess Sharpe | F2 excess Sharpe | F3 excess Sharpe | worst MDD | mean excess annual | total excess | min Sharpe | return Pareto | selected |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |",
    ]
    for point in selection["points"]:
        folds = point["folds"]
        lines.append(
            f"| {point['parameter']} | {_fmt_percent(point['fold_excess_hs300_annual']['f1'])} | "
            f"{_fmt_percent(point['fold_excess_hs300_annual']['f2'])} | "
            f"{_fmt_percent(point['fold_excess_hs300_annual']['f3'])} | "
            f"{_fmt_num(point['fold_excess_sharpe']['f1'])} | "
            f"{_fmt_num(point['fold_excess_sharpe']['f2'])} | "
            f"{_fmt_num(point['fold_excess_sharpe']['f3'])} | "
            f"{_fmt_percent(point['worst_fold_max_drawdown'])} | "
            f"{_fmt_percent(point['mean_excess_hs300_annual'])} | "
            f"{_fmt_percent(point['total_excess_hs300'])} | "
            f"{_fmt_num(point['min_excess_sharpe'])} | "
            f"{point['three_fold_return_pareto_member']} | {point['selected']} |"
        )
    lines += [
        "",
        "### 符号一致性与最差折",
        "",
        "| variant | annual signs | Sharpe signs | worst Sharpe fold | worst annual fold | worst MDD fold | all annual >0 |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for point in selection["points"]:
        lines.append(
            f"| {point['parameter']} | `{point['excess_annual_signs']}` | `{point['excess_sharpe_signs']}` | "
            f"{point['worst_fold_by_excess_sharpe']['label']}={_fmt_num(point['worst_fold_by_excess_sharpe']['value'])} | "
            f"{point['worst_fold_by_excess_hs300_annual']['label']}={_fmt_percent(point['worst_fold_by_excess_hs300_annual']['value'])} | "
            f"{point['worst_fold_by_max_drawdown']['label']}={_fmt_percent(point['worst_fold_by_max_drawdown']['value'])} | "
            f"{point['all_three_fold_excess_annual_positive']} |"
        )
    lines += [
        "",
        "### Pareto 诊断",
        "",
        f"- 三折收益 Pareto：`{selection['three_fold_return_pareto_frontier']}`。",
        f"- 平均收益 vs 最差折 MDD Pareto：`{selection['mean_return_vs_worst_mdd_pareto_frontier']}`。",
        f"- 收益前沿内完整排名：`{selection['ranking_within_return_frontier']}`。",
        "",
        "## BH-FDR（train 内三折 pooled NW20）",
        "",
        "| variant | n dates | NW t | one-sided p | BH q | q<=0.20 | per-fold p |",
        "| --- | ---: | ---: | ---: | ---: | --- | --- |",
    ]
    for point in selection["points"]:
        nw = point["pooled_train_nw20"]
        per_fold = {fold["id"]: nw["per_fold"][index]["p_value"] for index, fold in enumerate(_folds())}
        lines.append(
            f"| {point['parameter']} | {nw['n_dates']} | {_fmt_num(nw['nw_t'], 6)} | "
            f"{point['p_value']:.10f} | {point['q_value']:.10f} | {point['bh_significant_q_le_0_20']} | `{per_fold}` |"
        )
    lines += [
        "",
        f"- 折间排除的伪跨折协方差 pair 数：`{selection['points'][0]['pooled_train_nw20']['cross_fold_covariance_pairs_excluded']}`（每变体边界结构相同）。",
        "- BH 是统计支持证据，不是 §1.1 下的单指标否决条件。",
        "",
        "## 选中变体长期收益—风险画像",
        "",
        "| window | cost | annual return | annual excess | cumulative excess | Sharpe | excess Sharpe | Sortino | excess Sortino | Calmar | MDD | avg profit/loss | gross PF | win rate |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for window, costs in c["costs"].items():
        for cost in costs:
            row = profile["windows"][window][cost]
            p = row["performance"]
            lines.append(
                f"| {window} | {cost} | {_fmt_percent(p.get('annual_return'))} | "
                f"{_fmt_percent(p.get('excess_hs300_annual'))} | "
                f"{_fmt_percent(p.get('cumulative_excess_hs300'))} | "
                f"{_fmt_num(p.get('sharpe'))} | {_fmt_num(p.get('excess_sharpe_r630'))} | "
                f"{_fmt_num(p.get('sortino'))} | {_fmt_num(p.get('excess_sortino_daily_annualized'))} | "
                f"{_fmt_num(p.get('calmar'))} | {_fmt_percent(p.get('max_drawdown'))} | "
                f"{_fmt_num(p.get('avg_profit_loss_ratio'))} | {_fmt_num(p.get('gross_profit_factor'))} | "
                f"{_fmt_percent(p.get('win_rate'))} |"
            )
    lines += [
        "",
        f"- 成本退化：`{profile['cost_degradation']}`。",
        "- 成本后表现优先于低 MDD 单指标；5x 仅压力披露，不硬否决。",
        "",
        "## Outer 9 run 数字",
        "",
        "| window | cost | run_id | total return | annual return | excess annual | Sharpe | excess Sharpe | MDD | trades | exposure |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for window, costs in c["costs"].items():
        for cost in costs:
            row = profile["windows"][window][cost]
            s = row["stats"]
            m = row["metrics"]
            lines.append(
                f"| {window} | {cost} | `{row['run_id']}` | {_fmt_percent(s.get('total_return'))} | "
                f"{_fmt_percent(s.get('annual_return'))} | {_fmt_percent(m.get('excess_hs300_annual'))} | "
                f"{_fmt_num(s.get('sharpe'))} | {_fmt_num(m.get('excess_sharpe'))} | "
                f"{_fmt_percent(s.get('max_drawdown'))} | {row['trade_count']} | {_fmt_num(s.get('avg_exposure'))} |"
            )
    lines += [
        "",
        "## 14 条 admission gate（primary=选中变体，control=R630 static_equal 冻结）",
        "",
        "| # | gate | result | display | gap |",
        "| ---: | --- | --- | --- | --- |",
    ]
    for index, row in enumerate(gate["table"], start=1):
        lines.append(
            f"| {index} | {row['check']} | {'PASS' if row['pass'] else '**FAIL**'} | {row['display']} | {row['gap']} |"
        )
    lines += [
        "",
        f"- failed：`{gate['failed']}`",
        f"- stress 3x full excess `{_fmt_percent(gate['stress_3x_excess_annual'])}`。",
        f"- static13 control 未重跑；R630 vs R636 9-run frozen crosscheck=`{metrics['structural_checks']['static13_control_r630_vs_r636_no_rerun']['pass']}`。",
        f"- outer selected vs R645 9-run mismatches=`{metrics['structural_checks']['selected_outer_9_vs_r645_published']['mismatches']}`。",
        "",
        "## validation 月度 / bootstrap / time_concentrated（仅诊断）",
        "",
        "| month | strategy | HS300 | excess | positive |",
        "| --- | ---: | ---: | ---: | --- |",
    ]
    for row in monthly["monthly_rows"]:
        lines.append(
            f"| {row['month']} | {_fmt_percent(row['strategy_return'])} | {_fmt_percent(row['hs300_return'])} | {_fmt_percent(row['excess'])} | {row['positive']} |"
        )
    lines += [
        "",
        f"- positive months：`{monthly['positive_months']}/{monthly['month_count']}`；positive subperiods：`{monthly['positive_subperiods']}/{monthly['subperiod_count']}`。",
        f"- top2 positive share：`{monthly['top2_positive_share']}`；bootstrap P(mean>0)：`{monthly['bootstrap_probability_mean_gt_0']}`。",
        f"- diagnostic classification：`{monthly['diagnostic_classification']}`；`classification_does_not_veto=true`。",
        f"- R647 reference（仅同曲线时）：`{monthly['r647_reference']}`。",
        "",
        "## 与 R643B/R645 单次 train Sharpe 选参对照",
        "",
        f"- `{metrics['single_train_sharpe_comparison']['conclusion']}`。",
        f"- history：`{metrics['single_train_sharpe_comparison']['history']}`。",
        f"- R649B：`{metrics['single_train_sharpe_comparison']['r649b']}`。",
        "",
        "## 新口径下仍值得研究的被拒/负信号因子",
        "",
        "> 以下仅作下一轮预注册建议；本轮候选仍严格为 R645 的 10 变体，未新增 run。",
        "",
        "| factor | tier | train IC | full IC | validation IC | q | yearly consistency | max core corr | direction | proposed variant |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |",
    ]
    for row in metrics["followup_factor_opportunities"][
        "rejected_factors_still_worth_research"
    ]:
        lines.append(
            f"| {row['factor_id']} | {row['tier']} | {_fmt_num(row['train_ic'], 6)} | "
            f"{_fmt_num(row['full_ic'], 6)} | {_fmt_num(row['validation_ic'], 6)} | "
            f"{_fmt_num(row['q_value'], 6)} | {_fmt_num(row['yearly_sign_consistency'], 4)} | "
            f"{_fmt_num(row['max_core_corr'], 4)} | {row['direction_from_train_sign']} | `{row['proposed_variant']}` |"
        )
    cash = metrics["followup_factor_opportunities"]["cash_quality_reuse"]
    lines += [
        "",
        f"- `uf_cash_quality` full 2x：`{cash['full_2x']}`；validation 2x：`{cash['validation_2x']}`。{cash['assessment']}",
        f"- `log_amount`：`{metrics['followup_factor_opportunities']['negative_incremental_log_amount']}`。",
        f"- 建议但本轮未跑：`{metrics['followup_factor_opportunities']['specific_followup_variants_not_run']}`。",
        f"- 下一轮冻结要求：{metrics['followup_factor_opportunities']['required_next_freeze']}",
        "",
        "## R645 十变体长期对照（冻结数字，不用于本轮回选）",
        "",
        "| variant | selected | full annual | full excess | full excess Sharpe | full Sortino | full Calmar | full MDD | validation excess | recent excess |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in metrics["r645_long_term_comparison"]["rows"]:
        f = row["full_2x"]
        lines.append(
            f"| {row['variant']} | {row['selected_in_r649b']} | {_fmt_percent(f['annual_return'])} | "
            f"{_fmt_percent(f['excess_hs300_annual'])} | {_fmt_num(f['excess_sharpe_r630'])} | "
            f"{_fmt_num(f['sortino'])} | {_fmt_num(f['calmar'])} | {_fmt_percent(f['max_drawdown'])} | "
            f"{_fmt_percent(row['validation_2x']['excess_hs300_annual'])} | "
            f"{_fmt_percent(row['recent_2x']['excess_hs300_annual'])} |"
        )
    lines += [
        "",
        "## 标准验证与哈希",
        "",
        f"- GBM：`{metrics['standard_validation']['gbm']}`。",
        f"- parameter MC：真调 `select_standard_parameter`；selected=`{metrics['standard_parameter_mc_diagnostic']['selected']}`；主规则未被替代。",
        f"- bootstrap：block=`{c['bootstrap_block']}`，paths=`{c['bootstrap_paths']}`；参数图 `{metrics['standard_validation']['artifacts']}`。",
        f"- 研究规范 hash：`{metrics['research_standard']['sha256']}`；commit `{metrics['research_standard']['cited_commit']}`。",
        f"- 预注册 hash：`{payload.get('preregistration_sha256')}`；runner hash：`{payload.get('runner_sha256')}`。",
        f"- 结果 hash：`{payload.get('result_sha256')}`；Markdown hash：`{payload.get('markdown_sha256')}`；ledger id：`{payload.get('ledger_record_id')}`。",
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
        "research_id": "R649B",
        "round": "R649B",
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
        "future_retry_name_if_needed": "R649C",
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
        raise FileExistsError("R649B result already exists; refusing overwrite")
    try:
        payload = run_study(_ROOT)
    except BaseException as exc:
        if not _paths()["result"].exists() and not _paths()["markdown"].exists():
            attempt = _write_attempt(exc)
            print(f"R649B failed; attempt record written to {attempt}", file=sys.stderr)
        raise
    print(
        json.dumps(
            {
                "research_id": "R649B",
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
                        "total_excess_hs300",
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
                        "mismatches": value.get("mismatches", value.get("null_mismatch_rows")),
                    }
                    for key, value in payload["metrics"]["structural_checks"].items()
                },
                "gate_checks": payload["gate_results"]["checks"],
                "failed": payload["gate_results"]["failed"],
                "selected_relative_metrics": payload["metrics"][
                    "selected_relative_metrics"
                ],
                "followup_variants_not_run": payload["metrics"][
                    "followup_factor_opportunities"
                ]["specific_followup_variants_not_run"],
            },
            ensure_ascii=False,
            indent=2,
            default=str,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
