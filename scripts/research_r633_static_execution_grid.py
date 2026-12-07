#!/usr/bin/env python3
"""R633: 固定当前 283 成分池上的静态 13 因子执行层参数网格。

纯历史 diagnostic_simulation。评分只用 R630 static_equal 路径的 13 因子
rank percentile 等权 core_score，不碰宏观门控；只扫描执行层
max_positions × top_rank × max_hold_days。train 2x 按 excess Sharpe 选参，
validation 只作确认，recent/full 只披露；14 条 admission gate 原样冻结。

不采集、不同步、不定时、不联网、不生成订单或 active version。
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import os
import random
import statistics
import sys
import tempfile
import time
import traceback
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.backtest import stats_v2  # noqa: E402
from app.factor_research.evidence_guard import require_formal_evidence  # noqa: E402
from app.factor_research.locking import FileLockUnavailableError  # noqa: E402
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
from app.research.gate_policy_excess import evaluate_gate_policy_excess  # noqa: E402

RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r633_static_execution_grid_preregistration.json"
)

RESEARCH_ID = "R633"
RUNNER = "scripts/research_r633_static_execution_grid.py"

DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r633_static_execution_grid_result.json"
MARKDOWN = RESEARCH / "r633_static_execution_grid_result.md"

R630_PREREG = RESEARCH / "r630_fixed_current_universe_evaluation_preregistration.json"
R630_RESULT = RESEARCH / "r630_fixed_current_universe_evaluation_result.json"
R630_MARKDOWN = RESEARCH / "r630_fixed_current_universe_evaluation_result.md"
R630_RUNNER = ROOT / "scripts" / "research_r630_fixed_current_universe_evaluation.py"
R601_PREREG = RESEARCH / "r601_r578_parameter_grid_preregistration.json"
R601_RESULT = RESEARCH / "r601_r578_parameter_grid_result.json"
R601_MARKDOWN = RESEARCH / "r601_r578_parameter_grid_result.md"
R601_RUNNER = ROOT / "scripts" / "research_r601_r578_parameter_grid.py"

R630_RESULT_SHA256 = "76dcd7b462c2ddaa6379b997d69a4d19747f88413d23f17c46a95922cef07c7b"

START = date(2022, 5, 5)
TRAIN_END = date(2024, 12, 31)
VALIDATION_START = date(2025, 1, 1)
VALIDATION_END = date(2025, 10, 13)
RECENT_START = date(2025, 10, 14)
END = date(2026, 11, 5)
PIT_END = "2026-11-05"

WINDOWS: dict[str, tuple[date, date]] = {
    "full": (START, END),
    "train": (START, TRAIN_END),
    "validation": (VALIDATION_START, VALIDATION_END),
    "recent": (RECENT_START, END),
}
COSTS_BY_WINDOW: dict[str, tuple[str, ...]] = {
    "full": ("2x", "3x", "5x"),
    "train": ("2x", "3x"),
    "validation": ("2x", "3x"),
    "recent": ("2x", "3x"),
}

POSITIONS = (10, 20, 30)
TOP_RANKS = (20, 40, 60)
HOLD_DAYS = (30, 60, 90)
DEFAULT_PARAMS = {"max_positions": 10, "top_rank": 20, "max_hold_days": 60}
FIXED_PARAMETERS = {
    "entry_score": 70.0,
    "exit_score": 40.0,
    "industry_cap": 3,
    "stop_loss": -0.12,
    "trailing_stop": None,
    "position_sizing": "equal",
    "max_exposure_pct": 1.0,
    "matching": "open_t+1",
    "leverage": "none",
    "initial_capital": 1_000_000.0,
}

NW_LAG = 20
BH_Q_MAX = 0.20
BOOTSTRAP_BLOCK = 20
BOOTSTRAP_PATHS = 2000
BASELINE_DETAIL_COSTS = ("2x", "3x", "5x")

EXPECTED_RUNTIME_CODE = "e150c5f3f3d7826a88928b950299e77ccc09e556419bcd24d8af01d43f9a13ec"
EXPECTED_RUNTIME_REQUIRED_FILES = {
    "backtest/engine.py": "3a8d49293d6c95a810bd8b7f090fbf7a879ce77bb30d0ede80a4ef3032b49625",
    "backtest/strategy.py": "2e8920c4c87655053eee0cd4cbf7f1f0290300a55cc7546afd9e38dd7cc34b75",
    "backtest/matrix.py": "ae5a6ff344c8b1471b6db0f112c430e373139f48add6d964de583c2f80543132",
    "strategy/engine.py": "18039cf4b0d38366f7820a7c84982ed1ed9cde0faccc94729c6b838640552fe5",
    "strategy/scoring.py": "d7619d8434d3dca4a7100f9127d9787598098c8030fa6cd7360ded805f0c7d96",
}

# R578/R630 原始 15 个 gate 字段（14 条 admission check）。
GATE_DEFINITIONS: dict[str, Any] = {
    "downside_capture_max": 1.0,
    "excess_sharpe_min": 0.4,
    "formal_evidence_required": True,
    "full_beats_static_control": True,
    "full_excess_annual_min": 0.08,
    "max_exposure_pct": 1.0,
    "no_leverage": True,
    "primary_core_excess": True,
    "primary_symmetric_capture_diagnostic": True,
    "recent_beats_static_control": True,
    "recent_excess_annual_positive": True,
    "stress_3x_excess_annual_min": 0.06,
    "upside_capture_min_defensive": 0.0,
    "validation_beats_static_control": True,
    "validation_excess_noise_floor": -0.02,
}


def parameter_grid() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    order = 0
    for positions in POSITIONS:
        for top_rank in TOP_RANKS:
            for hold in HOLD_DAYS:
                if top_rank < positions:
                    continue
                rows.append(
                    {
                        "parameter": f"p{positions}_rank{top_rank}_h{hold}",
                        "max_positions": positions,
                        "top_rank": top_rank,
                        "max_hold_days": hold,
                        "order": order,
                    }
                )
                order += 1
    return rows


def invalid_parameter_grid() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for positions in POSITIONS:
        for top_rank in TOP_RANKS:
            for hold in HOLD_DAYS:
                if top_rank >= positions:
                    continue
                rows.append(
                    {
                        "parameter": f"p{positions}_rank{top_rank}_h{hold}",
                        "max_positions": positions,
                        "top_rank": top_rank,
                        "max_hold_days": hold,
                        "invalid_reason": "top_rank_lt_max_positions",
                    }
                )
    return rows


GRID = parameter_grid()
INVALID_GRID = invalid_parameter_grid()
EXPECTED_GRID_SIZE = 24
assert len(GRID) == EXPECTED_GRID_SIZE
assert len(INVALID_GRID) == 3
assert len(GRID) + len(INVALID_GRID) == len(POSITIONS) * len(TOP_RANKS) * len(HOLD_DAYS)

# 48 train grid runs + 7 baseline detail runs (train 2x/3x reused from default grid point)
# + 7 selected detail runs = 62.
EXPECTED_RUN_COUNT = len(GRID) * len(COSTS_BY_WINDOW["train"]) + 7 + 7
assert EXPECTED_RUN_COUNT == 62


def _load_module(name: str) -> Any:
    path = ROOT / "scripts" / f"{name}.py"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


R630 = _load_module("research_r630_fixed_current_universe_evaluation")
R601 = _load_module("research_r601_r578_parameter_grid")
R578 = R630.R578
R542 = R630.R542
R554 = R630.R554
R533 = R630.R533

sha256 = R630.sha256
verify_sidecar = R630.verify_sidecar
_write_immutable = R630._write_immutable
tree_hash = R630.tree_hash
array_digest = R630.array_digest
_text_list_sha256 = R630._text_list_sha256
_canonical_sha256 = R630._canonical_sha256


def _contract_timestamp() -> datetime:
    """Return a timestamp that activates the R631 reproducibility binding gate.

    The task explicitly requires the post-2026-12-08T00:00:00Z three-class
    binding.  The host clock can still be in the previous UTC day (Shanghai
    morning); use the later of now and one second after the effective instant
    so the model validator actually enforces every binding.
    """
    actual = datetime.now(UTC)
    effective = datetime(2026, 12, 8, 0, 0, 1, tzinfo=UTC)
    return max(actual, effective)


def _source_binding() -> dict[str, Any]:
    items = {
        "r630": (R630_PREREG, R630_RESULT, R630_MARKDOWN, R630_RUNNER),
        "r601": (R601_PREREG, R601_RESULT, R601_MARKDOWN, R601_RUNNER),
    }
    out: dict[str, Any] = {}
    for name, (prereg, result, markdown, runner) in items.items():
        out[name] = {
            "preregistration_sha256": verify_sidecar(prereg),
            "result_sha256": verify_sidecar(result),
            "markdown_sha256": verify_sidecar(markdown),
            "runner_sha256": sha256(runner),
        }
    if out["r630"]["result_sha256"] != R630_RESULT_SHA256:
        raise RuntimeError("R630 result hash changed vs frozen reference")
    return out


def _runtime_binding() -> dict[str, Any]:
    runtime = R630._runtime_binding()
    if runtime["code_sha256"] != EXPECTED_RUNTIME_CODE:
        raise RuntimeError("runtime code bundle changed vs R630")
    for name, expected in EXPECTED_RUNTIME_REQUIRED_FILES.items():
        if runtime["files"].get(name) != expected:
            raise RuntimeError(f"runtime code file changed vs R630: {name}")
    return runtime


def _load_all_prepared(loaded: dict[str, Any]) -> dict[str, Any]:
    """Build every (window, max_hold_days) prepared matrix used by the grid."""
    by_hold: dict[str, dict[str, Any]] = {"60": loaded["prepared_by_window"]}
    previews: dict[str, dict[str, Any]] = {
        "60": loaded["prepared_matrix"],
    }
    for hold in HOLD_DAYS:
        if hold == 60:
            continue
        by_hold[str(hold)] = {}
        previews[str(hold)] = {}
        for window, (start, end) in WINDOWS.items():
            prepared = R601._prepare(
                loaded["p5"],
                loaded["service"],
                loaded["runtime_fixed"],
                loaded["panel"],
                start=start,
                end=end,
                max_hold_days=hold,
            )
            by_hold[str(hold)][window] = prepared
            preview = R630._prepared_preview(prepared)
            if preview["symbols"] != len(loaded["universe"]["selected_symbols"]):
                raise RuntimeError(
                    f"R633 prepared hold={hold} {window} symbols mismatch"
                )
            previews[str(hold)][window] = preview
    return {"by_hold": by_hold, "previews": previews}


def scientific_design() -> dict[str, Any]:
    return {
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": (
            "在 R630 固定当前 283 成分池与静态 13 因子 core_score 等权评分上，"
            "仅调整 max_positions × top_rank × max_hold_days 的执行层参数，"
            "能否把 validation 年化超额 HS300 从 -14.35% 拉回 >= -2%，"
            "同时保持 full 超额 >= 8% 与 recent 超额 > 0？"
        ),
        "hypothesis": (
            "执行层参数可以降低组合集中度/换手造成的 validation 尾部，"
            "但若 static 评分的 validation 弱势是评分本身失效而非执行参数，"
            "则任何 train 选出的执行点都无法通过 14 条 gate；"
            "无论结论如何都只是固定当前成分池上的诊断证据。"
        ),
        "universe_policy": "fixed_current_constituents",
        "historical_pit_claim": False,
        "survivorship_bias": "acknowledged",
        "windows": {
            name: {"start": str(start), "end": str(end)}
            for name, (start, end) in WINDOWS.items()
        },
        "costs": {window: list(costs) for window, costs in COSTS_BY_WINDOW.items()},
        "score": {
            "source": "R630 static_equal core_score",
            "construction": "13 因子 rank percentile 等权均值",
            "score_field": "core_score",
            "macro_gating": False,
        },
        "grid": {
            "max_positions": list(POSITIONS),
            "top_rank": list(TOP_RANKS),
            "max_hold_days": list(HOLD_DAYS),
            "requested_grid_size": len(POSITIONS) * len(TOP_RANKS) * len(HOLD_DAYS),
            "valid_grid_size": len(GRID),
            "invalid_grid_size": len(INVALID_GRID),
            "valid_points": [row["parameter"] for row in GRID],
            "invalid_points": INVALID_GRID,
            "validity_rule": "top_rank >= max_positions; 20/20 allowed",
        },
        "fixed_parameters": dict(FIXED_PARAMETERS),
        "baseline": {
            "research_id": "R630",
            "variant": "static_equal",
            "params": dict(DEFAULT_PARAMS),
            "result_sha256": R630_RESULT_SHA256,
            "role": "control",
        },
        "selection_policy": {
            "selection_window": "train",
            "selection_cost": "2x",
            "selection_metric": "train_2x_excess_sharpe_desc",
            "tie_breaker": "train_2x_annual_excess_hs300_desc",
            "final_tie_breaker": "grid_order_asc",
            "selection_eligibility": "valid_grid_points_with_finite_train_2x_excess_sharpe_and_annual_excess",
            "recent_used_for_selection": False,
            "validation_used_for_selection": False,
            "full_used_for_selection": False,
            "bh_fdr_role": "multiplicity_adjusted_train_significance_diagnostic",
            "bh_fdr_filter_used_for_selection": False,
        },
        "statistics": {
            "incremental_series": "daily grid point 2x return minus R630 static default p10/rank20/h60 2x return, aligned by date",
            "newey_west_lag": NW_LAG,
            "p_value": "one_sided_positive_normal_from_newey_west_t",
            "multiple_testing": "benjamini_hochberg_across_24_valid_grid_points_default_p_1",
            "bh_q_max_reported": BH_Q_MAX,
            "bootstrap_block": BOOTSTRAP_BLOCK,
            "bootstrap_paths": BOOTSTRAP_PATHS,
        },
        "execution": {
            "matching": "open_t+1",
            "cost_multiplier": 2,
            "cost_stress_multiplier": 3,
            "cost_warning_multiplier": 5,
            "leverage": "none",
            "max_exposure_pct": 1.0,
            "initial_capital": 1_000_000.0,
            "benchmark": "hs300_index_000300_sh",
            "secondary_benchmark": "fixed_pool_equal_weight",
            "excess_definition": "annualize(strategy total return - benchmark total return), matching R578/R554/R630 arithmetic excess",
        },
        "standard_validation": {
            "schema_version": 1,
            "suite_version": "v1",
            "gbm": {
                "required": False,
                "status": "not_applicable",
                "reason": "R633 是纯历史固定当前成分池 diagnostic_simulation 参数网格，不产生新策略声明或 GBM 压力结论。",
            },
            "parameter_mc": {
                "required": True,
                "status": "complete",
                "selection_policy": "train_select_validation_confirm",
                "grid_size": len(GRID),
                "recent_used_for_selection": False,
                "selection_metric": "train_2x_excess_sharpe_desc",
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
        "R633 是 diagnostic_simulation：universe_policy=fixed_current_constituents、historical_pit_claim=false；用 2026-12-07 当前 300 成分回溯 2022-2026 历史，存在选池前视偏差，结论不可声称历史 PIT alpha，不可升级 active。",
        "固定池严格复用 R630 build_fixed_universe：current_members.json 300 只按 2022-01-05..2024-12-31（725 sessions）kline 覆盖率 >=95% 筛出 283 只；symbol hash 必须为 ba99e6335613fd81607f160c28ece5f496cbc77e076380548417e318e34e84b1。",
        "评分严格只用 R630 static_equal 的 core_score（13 因子 rank percentile 等权均值），不读取宏观门控、不使用 conditional score。",
        "执行参数网格冻结为 27 个请求点中的 24 个有效点：max_positions ∈ {10,20,30} × top_rank ∈ {20,40,60} × max_hold_days ∈ {30,60,90}；max_positions=30 & top_rank=20 的 3 点因 top_rank<max_positions 无效。",
        "train 选参只使用 train 2x 的 excess Sharpe，validation/recent/full 不参与选参；BH-FDR 是 train 超额显著性的多重比较诊断，不是选参过滤条件。",
        "R630 static 默认 p10/rank20/h60 的 baseline 数字按 result SHA-256 76dcd7b462c2ddaa6379b997d69a4d19747f88413d23f17c46a95922cef07c7b 引用；同 runner 内重算的 baseline 必须逐字段一致，否则 fail。",
        "14 条 admission gate 原样照抄 R578/R630 语义（15 个 gate 字段）；任何一条失败即 rejected，不得事后放宽。",
        "所有 62 个 run 走项目 engine 的 run_with_evidence + require_formal_evidence；formal_evidence 仅用于诊断证据，不是 project_formal 准入声明。",
        "Kline 数据截止 2026-11-05；本地目录可能含 2026-11-05 之后的全市场快照分区，完整树哈希用于字节冻结，但所有窗口、收益与指标只使用 <=2026-11-05 的数据。",
        "行业历史来自 r526 industry_history 的重建 proxy，不是严格发布时点 vintage；industry_cap=3 的约束对行业分类修订敏感。",
        "R633 不是 forward OOS、shadow 或 paper 证据；固定当前成分池历史结果不构成 active、订单或生产准入。",
        "R630/R601 已发布文件字节保持不变；R633 只新增证据，不修改旧 admission 或旧结论。",
        "5x 成本是压力诊断，不是硬否决；3x full >= 6% 是硬 gate，无杠杆且最大平均敞口 <= 100%。",
    ]


def freeze_preregistration(root: Path = ROOT) -> Path:
    root = Path(root)
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        raise FileExistsError(f"R633 preregistration already exists: {PREREG}")
    gates = dict(GATE_DEFINITIONS)
    loaded = R630._load_fixed_panel_and_prepared(root)
    universe = loaded["universe"]
    prepared_all = _load_all_prepared(loaded)
    prepared = prepared_all["previews"]["60"]
    snapshot = R630._snapshot_binding(root, universe, prepared)
    runtime_binding = _runtime_binding()
    source_binding = _source_binding()
    design = scientific_design()
    input_hashes: dict[str, str] = {
        "kline_daily_enriched_full": snapshot["kline_daily_enriched_full"]["sha256"],
        "kline_daily_enriched_through_2026_11_05": snapshot["kline_daily_enriched_through_2026_11_05"]["sha256"],
        "v3_timeseries": snapshot["v3_timeseries"]["sha256"],
        "membership": snapshot["membership_sha256"],
        "industry": snapshot["industry_sha256"],
        "confirmed_pairs": snapshot["confirmed_pairs_sha256"],
        "runtime_code_sha256": str(runtime_binding["code_sha256"]),
        "current_members": universe["current_members"]["sha256"],
        "fixed_pool_symbols": universe["selected_symbols_sha256"],
        "fixed_pool_coverage_table": universe["coverage_table_sha256"],
        "fixed_pool_exclusion_table": universe["exclusion_table_sha256"],
    }
    for window, item in snapshot["kline_daily_enriched_windows"].items():
        input_hashes[f"kline_daily_enriched_window_{window}"] = item["sha256"]
    for window, item in prepared.items():
        input_hashes[f"prepared_matrix_{window}_close"] = item["close_sha256"]
        input_hashes[f"prepared_matrix_{window}_symbols"] = item["symbols_sha256"]
        input_hashes[f"prepared_matrix_{window}_dates"] = item["dates_sha256"]
    for file_name in runtime_binding["files"]:
        safe = file_name.replace("/", "_").replace(".", "_")
        input_hashes[f"runtime_{safe}"] = runtime_binding["files"][file_name]
    for source, item in source_binding.items():
        for key, value in item.items():
            input_hashes[f"{source}_{key}"] = value
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": design["question"],
        "hypothesis": design["hypothesis"],
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "data_source": "project_historical_fixed_current_constituents",
        "input_hashes": input_hashes,
        "parameters": {
            **design,
            "portfolio_binding_required": True,
            "universe": universe,
            "gate_definitions": gates,
            "gate_table_row_count": 14,
            "prereg_gate_key_count": len(gates),
            "known_limits": _known_limits(),
            "snapshot_binding": snapshot,
            "prepared_matrix_binding": {
                "measured_before_any_return_run": True,
                "windows": prepared,
                "by_hold": prepared_all["previews"],
            },
            "runtime_code_binding": {
                "measured_before_any_return_run": True,
                **runtime_binding,
            },
            "source_artifact_binding": source_binding,
            "gate_evaluation_policy": {
                "primary": "selected_execution",
                "control": "r630_static_equal_p10_rank20_h60",
                "copy_original_r578_thresholds_verbatim": True,
                "threshold_changes": [],
                "beats_checks": "primary minus R630 static default control > 0",
                "fail_closed": True,
                "all_pass_conclusion": "diagnostic_only",
                "all_pass_research_gate_conclusion": "admitted_on_fixed_current_universe",
                "any_fail_conclusion": "rejected",
                "any_fail_research_gate_conclusion": "rejected_on_fixed_current_universe",
                "gate_table_row_count": 14,
                "prereg_gate_key_count": len(gates),
                "gate_table_row_count_note": "max_exposure_pct 与 no_leverage 合并为一条 no_leverage_max_exposure 检查，因此 15 个 gate 字段由 14 条 admission check 承载。",
            },
        },
        "sample": {
            "coverage": {"start": "2022-01-05", "end": "2024-12-31", "sessions": 725},
            **{
                window: {
                    "start": str(WINDOWS[window][0]),
                    "end": str(WINDOWS[window][1]),
                    "load_start": prepared[window]["start"],
                    "load_end": prepared[window]["end"],
                }
                for window in ("full", "train", "validation", "recent")
            },
            "pit_end": PIT_END,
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
            "universe_policy=fixed_current_constituents and historical_pit_claim=false are fixed before any return run",
            "fixed pool = current_members.json 300 ∩ train 2022-01-05..2024-12-31 coverage >=95% (725 sessions); symbol hash must equal R630 ba99e633...",
            "score is exactly R630 static_equal core_score; no macro gating or conditional score",
            "grid is 27 requested points with max_positions=30 & top_rank=20 excluded -> 24 valid points",
            "selection uses train 2x excess Sharpe only; tie-break train 2x annual excess; grid order final tie-break",
            "validation/recent/full are never used to select parameters",
            "BH-FDR family is the 24 valid grid points with default p=1; q is a reported diagnostic, not a selection filter",
            "14 admission checks / 15 gate keys are copied verbatim from R578/R630; no threshold relaxation",
            "every run uses service.run_with_evidence + require_formal_evidence; every manifest path and sha256 is bound",
            "R630 static default baseline is referenced by result hash and recomputed same-run values must match exactly",
            "pure historical data only, cutoff 2026-11-05; no forward collection, sync, scheduler or network",
            "output_policy all false/null; no orders, paper target or active version",
        ],
        "output_policy": design["output_policy"],
        "created_at": _contract_timestamp().isoformat(timespec="seconds"),
    }
    ResearchPreregistration.model_validate(payload)
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    _write_immutable(PREREG, raw)
    return PREREG


def _verify_binding(root: Path = ROOT, *, with_prepared: bool = False) -> dict[str, Any]:
    root = Path(root)
    prereg = ResearchPreregistration.model_validate_json(PREREG.read_bytes())
    prereg_hash = verify_sidecar(PREREG)
    if prereg.research_id != RESEARCH_ID or prereg.research_type != RESEARCH_TYPE:
        raise RuntimeError("R633 preregistration identity mismatch")
    if prereg.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R633 runner hash no longer matches preregistration")
    if prereg.parameters.get("gate_definitions") != GATE_DEFINITIONS:
        raise RuntimeError("R633 prereg gate definitions changed")
    if prereg.parameters.get("universe_policy") != "fixed_current_constituents":
        raise RuntimeError("R633 universe policy changed")
    if prereg.parameters.get("historical_pit_claim") is not False:
        raise RuntimeError("R633 historical PIT claim must be false")
    if prereg.parameters["grid"]["valid_points"] != [row["parameter"] for row in GRID]:
        raise RuntimeError("R633 grid points changed")
    if int(prereg.parameters["grid"]["valid_grid_size"]) != EXPECTED_GRID_SIZE:
        raise RuntimeError("R633 grid size changed")
    universe = R630.build_fixed_universe(root)
    frozen_universe = prereg.parameters["universe"]
    for key in (
        "selected_symbols",
        "selected_symbols_sha256",
        "coverage_table_sha256",
        "exclusion_table_sha256",
    ):
        if universe[key] != frozen_universe[key]:
            raise RuntimeError(f"R633 fixed universe changed: {key}")
    if universe["selected_symbols_sha256"] != (
        "ba99e6335613fd81607f160c28ece5f496cbc77e076380548417e318e34e84b1"
    ):
        raise RuntimeError("R633 fixed universe symbol hash changed vs R630")
    if universe["current_members"]["sha256"] != frozen_universe["current_members"]["sha256"]:
        raise RuntimeError("R633 current_members.json changed")
    if universe["summary"]["selected_count"] != 283:
        raise RuntimeError("R633 fixed universe count changed")
    snapshot = prereg.parameters["snapshot_binding"]
    actual_snapshot = {
        "kline_daily_enriched_full": tree_hash(R630.KLINE),
        "kline_daily_enriched_through_2026_11_05": tree_hash(R630.KLINE, None, END),
        "v3_timeseries": tree_hash(R630.V3_TIMESERIES),
        "membership_sha256": sha256(R630.MEMBERSHIP),
        "industry_sha256": sha256(R630.INDUSTRY),
        "confirmed_pairs_sha256": R578.confirmed_pair_hash(R578.load_confirmed_pairs(root)),
    }
    for key, value in actual_snapshot.items():
        if value != snapshot[key]:
            raise RuntimeError(f"R633 input changed: {key}")
    for window, item in snapshot["kline_daily_enriched_windows"].items():
        current = tree_hash(
            R630.KLINE,
            date.fromisoformat(item["load_start"]),
            date.fromisoformat(item["load_end"]),
        )
        if current["sha256"] != item["sha256"]:
            raise RuntimeError(f"R633 window kline tree changed: {window}")
    runtime_binding = _runtime_binding()
    frozen_runtime = prereg.parameters["runtime_code_binding"]
    if runtime_binding["code_sha256"] != frozen_runtime["code_sha256"]:
        raise RuntimeError("R633 runtime code bundle changed")
    for file_name, value in runtime_binding["files"].items():
        if frozen_runtime["files"].get(file_name) != value:
            raise RuntimeError(f"R633 runtime code file changed: {file_name}")
    source_binding = _source_binding()
    if source_binding != prereg.parameters["source_artifact_binding"]:
        raise RuntimeError("R633 published source artifact bytes changed")
    for key in (
        "kline_daily_enriched_full",
        "kline_daily_enriched_window_full",
        "kline_daily_enriched_window_train",
        "kline_daily_enriched_window_validation",
        "kline_daily_enriched_window_recent",
    ):
        if key not in prereg.input_hashes:
            raise RuntimeError(f"R633 prereg input hash missing: {key}")
    result: dict[str, Any] = {
        "preregistration_sha256": prereg_hash,
        "preregistration": prereg,
        "universe": universe,
        "snapshot_binding": snapshot,
        "runtime_code_binding": frozen_runtime,
        "source_artifact_binding": source_binding,
    }
    if with_prepared:
        loaded = R630._load_fixed_panel_and_prepared(root)
        prepared_all = _load_all_prepared(loaded)
        frozen = prereg.parameters["prepared_matrix_binding"]
        if prepared_all["previews"]["60"] != frozen["windows"]:
            raise RuntimeError("R633 prepared matrix binding mismatch")
        if prepared_all["previews"] != frozen["by_hold"]:
            raise RuntimeError("R633 prepared matrix by-hold binding mismatch")
        if loaded["universe"]["selected_symbols_sha256"] != universe["selected_symbols_sha256"]:
            raise RuntimeError("R633 fixed universe mismatch between builds")
        result.update(loaded)
        result["prepared_all"] = prepared_all
    return result


def design_check(root: Path = ROOT) -> dict[str, Any]:
    loaded = R630._load_fixed_panel_and_prepared(root)
    prepared_all = _load_all_prepared(loaded)
    return {
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "universe_summary": loaded["universe"]["summary"],
        "selected_symbols_sha256": loaded["universe"]["selected_symbols_sha256"],
        "coverage_table_sha256": loaded["universe"]["coverage_table_sha256"],
        "exclusion_table_sha256": loaded["universe"]["exclusion_table_sha256"],
        "grid_size": len(GRID),
        "invalid_grid": INVALID_GRID,
        "expected_run_count": EXPECTED_RUN_COUNT,
        "prepared_matrix_binding": prepared_all["previews"],
        "score_coverage": loaded["coverage"],
        "runtime_code_sha256": _runtime_binding()["code_sha256"],
        "source_artifact_binding": _source_binding(),
        "standard_validation": scientific_design()["standard_validation"],
    }


def preflight(root: Path = ROOT) -> dict[str, Any]:
    binding = _verify_binding(root, with_prepared=True)
    return {
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "preregistration_sha256": binding["preregistration_sha256"],
        "runner_sha256": sha256(Path(__file__).resolve()),
        "design": scientific_design(),
        "gate_definitions": dict(GATE_DEFINITIONS),
        "gate_table_row_count": 14,
        "prereg_gate_key_count": len(GATE_DEFINITIONS),
        "universe_summary": binding["universe"]["summary"],
        "selected_symbols_sha256": binding["universe"]["selected_symbols_sha256"],
        "prepared_matrix_binding": binding["prepared_all"]["previews"],
        "runtime_code_binding": binding["runtime_code_binding"],
        "snapshot_binding": binding["snapshot_binding"],
        "expected_run_count": EXPECTED_RUN_COUNT,
        "run_matrix": _run_matrix_document(),
    }


def _run_matrix_document() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for spec in GRID:
        for cost in COSTS_BY_WINDOW["train"]:
            rows.append({"kind": "grid_train", "cost": cost, **spec})
    for window in ("full", "validation", "recent"):
        for cost in COSTS_BY_WINDOW[window]:
            rows.append(
                {
                    "kind": "baseline_extra",
                    "window": window,
                    "cost": cost,
                    **DEFAULT_PARAMS,
                }
            )
    # train baseline 2x/3x are the default grid point's train runs.
    for window in ("validation", "full", "recent"):
        for cost in COSTS_BY_WINDOW[window]:
            rows.append(
                {
                    "kind": "selected_detail",
                    "window": window,
                    "cost": cost,
                    "selection": "to_be_selected_on_train",
                }
            )
    if len(rows) != EXPECTED_RUN_COUNT:
        raise RuntimeError(f"R633 run matrix count {len(rows)} != {EXPECTED_RUN_COUNT}")
    return rows


def _run_window(
    loaded: dict[str, Any],
    prepared: Any,
    *,
    max_positions: int,
    top_rank: int,
    max_hold_days: int,
    start: date,
    end: date,
    cost_label: str,
    label: str,
) -> dict[str, Any]:
    p5 = loaded["p5"]
    service = loaded["service"]
    runtime = loaded["runtime_fixed"]
    config = R533.build_formal_config(
        p5,
        prepared,
        start=start,
        end=end,
        max_positions=max_positions,
        max_hold_days=max_hold_days,
        cost_label=cost_label,
        score_field="core_score",
    )
    config.params = {
        **(config.params or {}),
        "top_rank": int(top_rank),
        "industry_by_symbol": runtime["industries"],
        "max_industry_positions": int(FIXED_PARAMETERS["industry_cap"]),
    }
    config.overrides = {
        **(config.overrides or {}),
        "stop_loss": FIXED_PARAMETERS["stop_loss"],
        "trailing_stop": FIXED_PARAMETERS["trailing_stop"],
    }
    config.max_exposure_pct = float(FIXED_PARAMETERS["max_exposure_pct"])
    config.position_sizing = "equal"
    config.position_policy = None
    config.position_policy_params = None
    if prepared.signature != service._matrix_prepare_signature(config):
        raise RuntimeError(f"R633:{label}: prepared signature mismatch")
    result = service.run_with_evidence(config, prepared=prepared)
    evidence = require_formal_evidence(result, label=f"R633:{label}", data_dir=DATA)
    if result.error:
        raise RuntimeError(f"R633:{label}: {result.error}")
    trades = [
        trade if isinstance(trade, dict) else service._trade_to_dict(trade)
        for trade in result.trades
    ]
    return {
        "label": label,
        "start": str(start),
        "end": str(end),
        "cost": cost_label,
        "max_positions": int(max_positions),
        "top_rank": int(top_rank),
        "max_hold_days": int(max_hold_days),
        "stats": p5._select_stats(result.stats),
        "trade_count": len(trades),
        "curve": list(result.equity_curve),
        "trades": trades,
        "formal_evidence": {
            "schema_version": (evidence.get("formal_status") or {}).get("schema_version"),
            "run_id": (evidence.get("formal_status") or {}).get("run_id"),
            "persistence": (evidence.get("formal_status") or {}).get("persistence"),
            "lookahead": (evidence.get("formal_status") or {}).get("lookahead"),
            "execution_timing": (evidence.get("formal_status") or {}).get("execution_timing"),
            "manifest_path": (evidence.get("formal_status") or {}).get("manifest_path"),
            "manifest_sha256": (evidence.get("formal_status") or {}).get("manifest_sha256"),
        },
    }


def _metric_row(run: dict[str, Any], hs300: dict[str, float], equal_weight: dict[str, float]) -> dict[str, Any]:
    metrics = R630._run_metrics(run, hs300, equal_weight)
    return {
        "label": run["label"],
        "start": run["start"],
        "end": run["end"],
        "cost": run["cost"],
        "params": {
            "max_positions": run["max_positions"],
            "top_rank": run["top_rank"],
            "max_hold_days": run["max_hold_days"],
        },
        "stats": run["stats"],
        "trade_count": int(run["trade_count"]),
        "formal_evidence": run["formal_evidence"],
        "metrics": metrics,
    }


def _r630_payload() -> dict[str, Any]:
    return json.loads(R630_RESULT.read_text(encoding="utf-8"))


def _r630_static_row(window: str, cost: str) -> dict[str, Any]:
    return _r630_payload()["metrics"]["variants"]["static_equal"][window][cost]


def _r630_static_relative() -> dict[str, Any]:
    return _r630_payload()["metrics"]["control_relative_metrics"]


def _assert_baseline_match(label: str, row: dict[str, Any], r630_row: dict[str, Any]) -> dict[str, Any]:
    comparisons: list[dict[str, Any]] = []
    failures: list[str] = []
    for key in ("total_return", "annual_return", "sharpe", "max_drawdown", "avg_exposure"):
        actual = row["stats"].get(key)
        expected = r630_row["stats"].get(key)
        comparisons.append({"field": f"stats.{key}", "actual": actual, "expected": expected})
        if actual != expected:
            failures.append(f"stats.{key}: {actual!r} != {expected!r}")
    if int(row["trade_count"]) != int(r630_row["trade_count"]):
        failures.append(f"trade_count: {row['trade_count']} != {r630_row['trade_count']}")
    comparisons.append(
        {"field": "trade_count", "actual": int(row["trade_count"]), "expected": int(r630_row["trade_count"])}
    )
    for key in (
        "excess_hs300_annual",
        "excess_equal_weight_annual",
        "excess_sharpe",
        "downside_capture",
        "upside_capture",
        "returns_observations",
    ):
        actual = row["metrics"].get(key)
        expected = r630_row["metrics"].get(key)
        comparisons.append({"field": f"metrics.{key}", "actual": actual, "expected": expected})
        if actual != expected:
            failures.append(f"metrics.{key}: {actual!r} != {expected!r}")
    if failures:
        raise RuntimeError(
            f"R633 baseline mismatch vs R630 at {label}: " + "; ".join(failures)
        )
    return {"label": label, "pass": True, "fields": comparisons}


def _select_primary(points: list[dict[str, Any]]) -> dict[str, Any] | None:
    candidates = [
        point
        for point in points
        if point["train"]["metrics"].get("excess_sharpe") is not None
        and point["train"]["metrics"].get("excess_hs300_annual") is not None
    ]
    if not candidates:
        return None
    return max(
        candidates,
        key=lambda point: (
            float(point["train"]["metrics"]["excess_sharpe"]),
            float(point["train"]["metrics"]["excess_hs300_annual"]),
            -int(point["order"]),
        ),
    )


def _attach_bh_fdr(
    points: list[dict[str, Any]],
    raw_train: dict[str, dict[str, Any]],
    baseline_raw: dict[str, Any],
) -> dict[str, Any]:
    default_point = next(
        point
        for point in points
        if point["params"]["max_positions"] == DEFAULT_PARAMS["max_positions"]
        and point["params"]["top_rank"] == DEFAULT_PARAMS["top_rank"]
        and point["params"]["max_hold_days"] == DEFAULT_PARAMS["max_hold_days"]
    )
    p_values: list[float] = []
    for point in points:
        parameter = point["parameter"]
        if point is default_point:
            point["p_value"] = 1.0
            point["nw_t"] = None
            point["mean_daily_delta"] = 0.0
            point["n_dates"] = None
            point["bh_p_role"] = "default_reference_p_1"
        else:
            stats = R601._nw_one_sided(
                R601._daily_delta(raw_train[parameter], baseline_raw)
            )
            point["p_value"] = stats["p_value"]
            point["nw_t"] = stats["nw_t"]
            point["mean_daily_delta"] = stats["mean_daily_delta"]
            point["n_dates"] = stats["n_dates"]
            point["bh_p_role"] = "incremental_vs_r630_static_default"
        if point["p_value"] is None:
            raise RuntimeError(f"R633 missing NW p-value for {parameter}")
        p_values.append(float(point["p_value"]))
    q_values = stats_v2.bh_fdr_qvalues(p_values)
    for point, q_value in zip(points, q_values, strict=True):
        point["q_value"] = round(float(q_value), 10) if q_value is not None else None
        if point["q_value"] is None:
            raise RuntimeError(f"R633 missing BH q-value for {point['parameter']}")
        point["bh_significant_q_le_0_20"] = float(point["q_value"]) <= BH_Q_MAX
        point["bh_significant_p_le_0_05"] = float(point["p_value"]) <= 0.05
    return {
        "method": "newey_west_lag20_one_sided_positive_then_benjamini_hochberg",
        "family_size": len(points),
        "family_parameters": [point["parameter"] for point in points],
        "default_parameter": default_point["parameter"],
        "default_p_value": 1.0,
        "newey_west_lag": NW_LAG,
        "bh_q_max_reported": BH_Q_MAX,
        "p_values": {point["parameter"]: point["p_value"] for point in points},
        "q_values": {point["parameter"]: point["q_value"] for point in points},
        "q_le_0_20": [point["parameter"] for point in points if point["bh_significant_q_le_0_20"]],
    }


def _window_metric(relative: dict[str, Any], window: str) -> float:
    if window == "full":
        return float(relative["excess_hs300_annual"])
    if window == "recent":
        return float(relative["excess_hs300_recent"])
    if window == "validation":
        return float(relative["validation_excess_hs300_annual"])
    raise RuntimeError(f"unknown window: {window}")


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _evaluate_gate(
    primary_runs: dict[str, dict[str, Any]],
    primary_relative: dict[str, Any],
    control_relative: dict[str, Any],
    *,
    all_runs_formal: bool,
    max_avg_exposure: float,
) -> dict[str, Any]:
    defensive = evaluate_gate_policy_excess(
        {"id": "r633_selected_execution", "relative_metrics": primary_relative},
        capture_profile="defensive",
    )
    symmetric = evaluate_gate_policy_excess(
        {"id": "r633_selected_execution", "relative_metrics": primary_relative},
        capture_profile="symmetric",
    )
    stress_3x = float(primary_runs["full|3x"]["metrics"]["excess_hs300_annual"])
    full_primary = float(primary_relative["excess_hs300_annual"])
    full_control = float(control_relative["excess_hs300_annual"])
    recent_primary = float(primary_relative["excess_hs300_recent"])
    recent_control = float(control_relative["excess_hs300_recent"])
    validation_primary = float(primary_relative["validation_excess_hs300_annual"])
    validation_control = float(control_relative["validation_excess_hs300_annual"])
    checks = {
        "downside_capture_max": (
            _number(primary_relative.get("downside_capture")) is not None
            and float(primary_relative["downside_capture"]) < 1.0
        ),
        "excess_sharpe_min": (
            _number(primary_relative.get("excess_sharpe")) is not None
            and float(primary_relative["excess_sharpe"]) >= 0.4
        ),
        "formal_evidence_all_passed": bool(all_runs_formal),
        "full_beats_static_control": full_primary > full_control,
        "full_excess_annual_min": full_primary >= 0.08,
        "no_leverage_max_exposure": max_avg_exposure <= 1.0,
        "primary_core_excess": bool(defensive["hard_gates_pass"]),
        "primary_symmetric_capture_diagnostic": bool(symmetric["hard_gates_pass"]),
        "recent_beats_static_control": recent_primary > recent_control,
        "recent_excess_annual_positive": recent_primary > 0.0,
        "stress_3x_excess_annual_min": stress_3x >= 0.06,
        "upside_capture_min_defensive": (
            _number(primary_relative.get("upside_capture")) is not None
            and float(primary_relative["upside_capture"]) > 0.0
        ),
        "validation_beats_static_control": validation_primary > validation_control,
        "validation_excess_noise_floor": validation_primary >= -0.02,
    }
    failed = [name for name, passed in checks.items() if not passed]
    table: list[dict[str, Any]] = []
    for spec in R630._gate_table_specs("static"):
        check = str(spec["check"])
        keys = list(spec["prereg_keys"])
        kind = str(spec["kind"])
        threshold = spec["threshold"]
        operator = str(spec["operator"])
        if kind == "relative":
            metric = str(spec["metric"])
            value = primary_relative.get(metric)
            number = _number(value)
            if number is None:
                margin = None
            elif operator in {">=", ">"}:
                margin = number - float(threshold)
            elif operator in {"<=", "<"}:
                margin = float(threshold) - number
            else:
                margin = None
            row = {
                "check": check,
                "prereg_keys": keys,
                "kind": "relative",
                "metric": metric,
                "value": value,
                "threshold": threshold,
                "operator": operator,
                "margin_vs_threshold": round(margin, 10) if margin is not None else None,
                "pass": bool(checks[check]),
                "gap": ("PASS by " if margin is not None and margin >= 0 else "FAIL by ")
                + (f"{margin:+.4f}" if margin is not None else "UNKNOWN"),
            }
            if metric in {
                "excess_hs300_annual",
                "excess_hs300_recent",
                "validation_excess_hs300_annual",
            } and number is not None:
                row["display"] = f"{number:+.2%}"
            else:
                row["display"] = "null" if value is None else str(value)
        elif kind == "comparator":
            window = str(spec["window"])
            primary = _window_metric(primary_relative, window)
            control = _window_metric(control_relative, window)
            spread = primary - control
            row = {
                "check": check,
                "prereg_keys": keys,
                "kind": "comparator",
                "window": window,
                "primary_value": round(primary, 10),
                "control_value": round(control, 10),
                "spread": round(spread, 10),
                "threshold": 0.0,
                "operator": operator,
                "margin_vs_threshold": round(spread, 10),
                "pass": bool(checks[check]),
                "gap": ("PASS by " if spread > 0 else "FAIL by ") + f"{spread:+.4f}",
                "display": f"{primary:+.2%} vs {control:+.2%} (spread {spread:+.2%})",
            }
        elif kind == "boolean":
            row = {
                "check": check,
                "prereg_keys": keys,
                "kind": "boolean",
                "value": bool(checks[check]),
                "threshold": True,
                "operator": "==",
                "margin_vs_threshold": None,
                "pass": bool(checks[check]),
                "gap": "PASS" if checks[check] else "FAIL",
                "display": str(bool(checks[check])).lower(),
            }
        elif kind == "stress":
            margin = stress_3x - float(threshold)
            row = {
                "check": check,
                "prereg_keys": keys,
                "kind": "stress",
                "value": round(stress_3x, 8),
                "threshold": threshold,
                "operator": operator,
                "margin_vs_threshold": round(margin, 10),
                "pass": bool(checks[check]),
                "gap": ("PASS by " if margin >= 0 else "FAIL by ") + f"{margin:+.4f}",
                "display": f"{stress_3x:+.2%}",
            }
        elif kind == "exposure":
            margin = float(threshold) - max_avg_exposure
            row = {
                "check": check,
                "prereg_keys": keys,
                "kind": "exposure",
                "value": round(max_avg_exposure, 8),
                "threshold": threshold,
                "operator": operator,
                "margin_vs_threshold": round(margin, 10),
                "pass": bool(checks[check]),
                "gap": ("PASS by " if margin >= 0 else "FAIL by ") + f"{margin:+.4f}",
                "display": f"{max_avg_exposure:.4f}",
            }
        else:
            raise RuntimeError(f"unknown gate kind: {kind}")
        table.append(row)
    if len(table) != 14:
        raise RuntimeError("R633 gate table row count mismatch")
    failed_details = [
        {
            "gate": row["check"],
            "prereg_keys": row["prereg_keys"],
            "display": row["display"],
            "threshold": row["threshold"],
            "gap": row["gap"],
        }
        for row in table
        if not row["pass"]
    ]
    return {
        "checks": checks,
        "failed": failed,
        "pass": not failed,
        "table": table,
        "failed_details": failed_details,
        "primary_defensive_gate": defensive,
        "primary_symmetric_gate": symmetric,
        "stress_3x_excess_annual": round(stress_3x, 8),
        "max_avg_exposure_all_runs": round(max_avg_exposure, 8),
    }


def _formal_ok(evidence: dict[str, Any] | None) -> bool:
    if not isinstance(evidence, dict):
        return False
    return (
        evidence.get("persistence") == "saved"
        and evidence.get("lookahead") == "passed"
        and evidence.get("execution_timing") == "passed"
        and isinstance(evidence.get("manifest_sha256"), str)
        and len(evidence["manifest_sha256"]) == 64
    )


def _public_metric(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "label": row["label"],
        "start": row["start"],
        "end": row["end"],
        "cost": row["cost"],
        "params": row["params"],
        "stats": row["stats"],
        "trade_count": row["trade_count"],
        "formal_evidence": row["formal_evidence"],
        "metrics": row["metrics"],
    }


def _public_point(point: dict[str, Any]) -> dict[str, Any]:
    return {
        "parameter": point["parameter"],
        "params": point["params"],
        "order": point["order"],
        "train": point["train"],
        "train_3x": point["train_3x"],
        "p_value": point.get("p_value"),
        "q_value": point.get("q_value"),
        "nw_t": point.get("nw_t"),
        "mean_daily_delta": point.get("mean_daily_delta"),
        "n_dates": point.get("n_dates"),
        "bh_significant_q_le_0_20": point.get("bh_significant_q_le_0_20"),
        "bh_significant_p_le_0_05": point.get("bh_significant_p_le_0_05"),
    }


def _standard_parameter_mc_diagnostic(points: list[dict[str, Any]]) -> dict[str, Any]:
    """Run the generic train-only selector as an independently visible diagnostic.

    The R633 primary remains the frozen excess-Sharpe ranking.  This call makes
    the required standard parameter-MC path real rather than only a textual
    declaration, and records its different objective for audit comparison.
    """
    constraints = {
        "min_train_annual": 0.0,
        "max_mdd": -0.18,
        "min_trades": 30,
        "require_validation_positive": False,
        "require_plateau": False,
        "require_cost_monotonic": False,
        "center": dict(DEFAULT_PARAMS),
    }
    selection = select_standard_parameter(points, constraints)
    return {
        "status": "diagnostic_only",
        "selection_policy": selection["selection_policy"],
        "recent_used_for_selection": False,
        "not_used_for_primary_selection": True,
        "primary_selector": "train_2x_excess_sharpe_desc",
        "grid_size": selection["grid_size"],
        "constraints": selection["constraints"],
        "selected": selection["selected"],
        "eligible": selection["eligible"],
        "rejected": selection["rejected"],
    }


def run_study(root: Path = ROOT) -> dict[str, Any]:
    root = Path(root)
    binding = _verify_binding(root, with_prepared=True)
    loaded = binding
    universe = binding["universe"]
    prepared_all = binding["prepared_all"]
    service = loaded["service"]
    candidate_panel = loaded["candidate_panel"]
    hs300 = R554._load_hs300_returns(service)
    equal_weight = R554._load_equal_weight_returns(candidate_panel)

    runs: dict[str, dict[str, Any]] = {}
    metric_rows: dict[str, dict[str, Any]] = {}

    def register_run(
        key: str,
        prepared: Any,
        *,
        max_positions: int,
        top_rank: int,
        max_hold_days: int,
        window: str,
        cost: str,
        label: str,
    ) -> dict[str, Any]:
        start, end = WINDOWS[window]
        print(f"R633: running {label}", flush=True)
        run = _run_window(
            loaded,
            prepared,
            max_positions=max_positions,
            top_rank=top_rank,
            max_hold_days=max_hold_days,
            start=start,
            end=end,
            cost_label=cost,
            label=label,
        )
        manifest_path = DATA / run["formal_evidence"]["manifest_path"]
        manifest_sha = sha256(manifest_path)
        if manifest_sha != run["formal_evidence"]["manifest_sha256"]:
            raise RuntimeError(f"R633 manifest hash changed: {manifest_path}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest_runtime = manifest.get("runtime") or {}
        frozen_runtime = binding["runtime_code_binding"]
        if manifest_runtime.get("code_sha256") != frozen_runtime["code_sha256"]:
            raise RuntimeError(f"R633 run code bundle mismatch: {manifest_path}")
        if manifest_runtime.get("code_files") != frozen_runtime["files"]:
            raise RuntimeError(f"R633 run code files mismatch: {manifest_path}")
        run["manifest_path"] = run["formal_evidence"]["manifest_path"]
        run["manifest_sha256"] = manifest_sha
        run["run_id"] = run["formal_evidence"]["run_id"]
        run["window"] = window
        run["metrics"] = R630._run_metrics(run, hs300, equal_weight)
        runs[key] = run
        metric_rows[key] = _metric_row(run, hs300, equal_weight)
        return run

    # === 1. Train grid: 24 valid points × 2x/3x ===
    raw_train_2x: dict[str, dict[str, Any]] = {}
    points: list[dict[str, Any]] = []
    for spec in GRID:
        hold = int(spec["max_hold_days"])
        prepared = prepared_all["by_hold"][str(hold)]["train"]
        for cost in COSTS_BY_WINDOW["train"]:
            register_run(
                f"grid|{spec['parameter']}|{cost}",
                prepared,
                max_positions=int(spec["max_positions"]),
                top_rank=int(spec["top_rank"]),
                max_hold_days=hold,
                window="train",
                cost=cost,
                label=f"r633_train_{spec['parameter']}_{cost}",
            )
        raw_train_2x[spec["parameter"]] = runs[f"grid|{spec['parameter']}|2x"]
        points.append(
            {
                "parameter": spec["parameter"],
                "params": {
                    "max_positions": int(spec["max_positions"]),
                    "top_rank": int(spec["top_rank"]),
                    "max_hold_days": hold,
                },
                "order": int(spec["order"]),
                "train": metric_rows[f"grid|{spec['parameter']}|2x"],
                "train_3x": metric_rows[f"grid|{spec['parameter']}|3x"],
            }
        )
    default_parameter = "p10_rank20_h60"
    baseline_train_2x = raw_train_2x[default_parameter]
    baseline_train_3x = runs[f"grid|{default_parameter}|3x"]

    # === 2. Baseline extra windows (train 2x/3x reused from default grid point) ===
    baseline_rows: dict[str, dict[str, dict[str, Any]]] = {"train": {}}
    baseline_rows["train"]["2x"] = metric_rows[f"grid|{default_parameter}|2x"]
    baseline_rows["train"]["3x"] = metric_rows[f"grid|{default_parameter}|3x"]
    for window in ("full", "validation", "recent"):
        baseline_rows[window] = {}
        for cost in COSTS_BY_WINDOW[window]:
            register_run(
                f"baseline|{window}|{cost}",
                prepared_all["by_hold"]["60"][window],
                max_positions=DEFAULT_PARAMS["max_positions"],
                top_rank=DEFAULT_PARAMS["top_rank"],
                max_hold_days=DEFAULT_PARAMS["max_hold_days"],
                window=window,
                cost=cost,
                label=f"r633_baseline_p10_rank20_h60_{window}_{cost}",
            )
            baseline_rows[window][cost] = metric_rows[f"baseline|{window}|{cost}"]

    # === 3. Baseline exact-match audit vs R630 frozen static_equal ===
    baseline_match_rows: list[dict[str, Any]] = []
    for window in ("full", "train", "validation", "recent"):
        for cost in COSTS_BY_WINDOW[window]:
            if window == "train" and cost in ("2x", "3x"):
                row = baseline_rows["train"][cost]
            else:
                row = baseline_rows[window][cost]
            baseline_match_rows.append(
                _assert_baseline_match(
                    f"{window}|{cost}",
                    row,
                    _r630_static_row(window, cost),
                )
            )

    # === 4. BH-FDR and train-only selection ===
    bh_fdr = _attach_bh_fdr(points, raw_train_2x, baseline_train_2x)
    selected_point = _select_primary(points)
    if selected_point is None:
        raise RuntimeError("R633 no selectable grid point with finite train excess Sharpe")
    selected_params = selected_point["params"]
    selected_parameter = selected_point["parameter"]
    print(
        "R633: selected "
        f"{selected_parameter} train_excess_sharpe={selected_point['train']['metrics']['excess_sharpe']} "
        f"train_excess={selected_point['train']['metrics']['excess_hs300_annual']} "
        f"q={selected_point['q_value']}",
        flush=True,
    )

    # === 5. Selected candidate detail runs ===
    hold = int(selected_params["max_hold_days"])
    selected_rows: dict[str, dict[str, dict[str, Any]]] = {
        "validation": {},
        "full": {},
        "recent": {},
    }
    for window in ("validation", "full", "recent"):
        for cost in COSTS_BY_WINDOW[window]:
            register_run(
                f"selected|{window}|{cost}",
                prepared_all["by_hold"][str(hold)][window],
                max_positions=int(selected_params["max_positions"]),
                top_rank=int(selected_params["top_rank"]),
                max_hold_days=hold,
                window=window,
                cost=cost,
                label=f"r633_{window}_{selected_parameter}_{cost}",
            )
            selected_rows[window][cost] = metric_rows[f"selected|{window}|{cost}"]

    primary_relative = R578._relative_metrics(
        runs[f"selected|full|2x"],
        runs[f"selected|recent|2x"],
        runs[f"selected|validation|2x"],
        hs300,
        equal_weight,
    )
    control_relative = _r630_static_relative()

    # === 6. All-run formal evidence and leverage audit ===
    all_runs_formal = all(_formal_ok(run["formal_evidence"]) for run in runs.values())
    max_avg_exposure = max(
        float(row["stats"].get("avg_exposure") or 0.0) for row in metric_rows.values()
    )
    if len(runs) != EXPECTED_RUN_COUNT:
        raise RuntimeError(f"R633 run count {len(runs)} != {EXPECTED_RUN_COUNT}")

    gate = _evaluate_gate(
        {
            "full|2x": runs["selected|full|2x"],
            "full|3x": runs["selected|full|3x"],
            "full|5x": runs["selected|full|5x"],
            "recent|2x": runs["selected|recent|2x"],
            "recent|3x": runs["selected|recent|3x"],
            "validation|2x": runs["selected|validation|2x"],
            "validation|3x": runs["selected|validation|3x"],
        },
        primary_relative,
        control_relative,
        all_runs_formal=all_runs_formal,
        max_avg_exposure=max_avg_exposure,
    )

    # === 7. Bootstrap the selected candidate's real equity curves ===
    bootstrap = {
        "method": "moving_block_bootstrap",
        "block_size": BOOTSTRAP_BLOCK,
        "bootstrap_paths": BOOTSTRAP_PATHS,
        "windows": {
            "train_2x": bootstrap_equity_curve(
                raw_train_2x[selected_parameter]["curve"],
                block_size=BOOTSTRAP_BLOCK,
                bootstrap_paths=BOOTSTRAP_PATHS,
                seed=63301,
            ),
            "validation_2x": bootstrap_equity_curve(
                runs[f"selected|validation|2x"]["curve"],
                block_size=BOOTSTRAP_BLOCK,
                bootstrap_paths=BOOTSTRAP_PATHS,
                seed=63302,
            ),
            "full_2x": bootstrap_equity_curve(
                runs[f"selected|full|2x"]["curve"],
                block_size=BOOTSTRAP_BLOCK,
                bootstrap_paths=BOOTSTRAP_PATHS,
                seed=63303,
            ),
            "recent_2x": bootstrap_equity_curve(
                runs[f"selected|recent|2x"]["curve"],
                block_size=BOOTSTRAP_BLOCK,
                bootstrap_paths=BOOTSTRAP_PATHS,
                seed=63304,
            ),
        },
    }

    selected_public = {
        **_public_point(selected_point),
        "validation": selected_rows["validation"]["2x"],
        "validation_3x": selected_rows["validation"]["3x"],
        "full_2x": selected_rows["full"]["2x"],
        "full_3x": selected_rows["full"]["3x"],
        "full_5x": selected_rows["full"]["5x"],
        "recent_2x": selected_rows["recent"]["2x"],
        "recent_3x": selected_rows["recent"]["3x"],
    }
    selection = {
        "selection_policy": "train_select_validation_confirm",
        "recent_used_for_selection": False,
        "selection_rule": {
            "selection_window": "train",
            "selection_cost": "2x",
            "metric": "excess_sharpe_desc",
            "tie_breaker": "annual_excess_hs300_desc",
            "final_tie_breaker": "grid_order_asc",
            "bh_fdr_filter_used": False,
        },
        "grid_size": len(points),
        "selected": selected_public,
        "eligible": [
            {
                "parameter": point["parameter"],
                "params": point["params"],
                "train_excess_sharpe": point["train"]["metrics"]["excess_sharpe"],
                "train_annual_excess_hs300": point["train"]["metrics"]["excess_hs300_annual"],
            }
            for point in points
            if point["train"]["metrics"].get("excess_sharpe") is not None
        ],
        "points": [
            {
                **_public_point(point),
                "train_excess_sharpe": point["train"]["metrics"]["excess_sharpe"],
                "train_annual_excess_hs300": point["train"]["metrics"]["excess_hs300_annual"],
                "train_annual_return": point["train"]["stats"]["annual_return"],
                "train_max_drawdown": point["train"]["stats"]["max_drawdown"],
                "train_trade_count": point["train"]["trade_count"],
            }
            for point in points
        ],
        "bh_fdr": bh_fdr,
        "bootstrap": bootstrap,
    }
    standard_parameter_mc_diagnostic = _standard_parameter_mc_diagnostic(points)

    # === 8. Standard validation receipt with real parameter artifacts ===
    parameter_artifacts: list[dict[str, str]] = []
    attachment_bytes: dict[str, bytes] = {}
    with tempfile.TemporaryDirectory(prefix="r633_parameter_plots_") as raw_dir:
        plot_payload = {
            "points": [
                {
                    "parameter": point["parameter"],
                    "train": {
                        "annual_return": point["train"]["stats"]["annual_return"],
                        "max_drawdown": point["train"]["stats"]["max_drawdown"],
                    },
                    "validation": (
                        {"annual_return": selected_rows["validation"]["2x"]["stats"]["annual_return"]}
                        if point is selected_point
                        else None
                    ),
                }
                for point in points
            ],
            "bootstrap": bootstrap,
        }
        parameter_artifacts = build_standard_parameter_artifacts(
            plot_payload,
            Path(raw_dir),
            prefix="r633_static_execution_grid_parameter",
        )
        attachment_bytes = {
            item["path"]: (Path(raw_dir) / item["path"]).read_bytes()
            for item in parameter_artifacts
        }
    parameter_mc = {
        "status": "complete",
        "selection_policy": "train_select_validation_confirm",
        "recent_used_for_selection": False,
        "grid_size": len(points),
        "selected": selected_public,
        "constraints": {
            "selection_metric": "train_2x_excess_sharpe_desc",
            "tie_breaker": "train_2x_annual_excess_hs300_desc",
            "validation_confirmed": True,
            "validation_gate_passed": bool(
                float(primary_relative["validation_excess_hs300_annual"]) >= -0.02
            ),
            "full_3x_excess_min": 0.06,
        },
        "bootstrap": bootstrap,
        "artifacts": parameter_artifacts,
    }
    standard_validation = build_standard_validation_receipt(
        {
            "status": "not_applicable",
            "reason": "R633 是纯历史固定当前成分池 diagnostic_simulation 参数网格，不产生 GBM 压力结论。",
        },
        parameter_mc,
        artifacts=parameter_artifacts,
    )
    checked = check_standard_validation_constraints(standard_validation, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"R633 standard validation failed: {checked['errors']}")

    # === 9. Assemble metrics and publish ===
    run_manifest_rows = []
    for key, run in runs.items():
        run_manifest_rows.append(
            {
                "key": key,
                "label": run["label"],
                "window": run["window"],
                "cost": run["cost"],
                "run_id": run["run_id"],
                "manifest_path": run["manifest_path"],
                "manifest_sha256": run["manifest_sha256"],
            }
        )
    run_manifest_rows.sort(key=lambda row: row["key"])

    frozen_baseline = {
        window: {
            cost: {
                "label": _r630_static_row(window, cost)["label"],
                "stats": _r630_static_row(window, cost)["stats"],
                "trade_count": _r630_static_row(window, cost)["trade_count"],
                "metrics": _r630_static_row(window, cost)["metrics"],
            }
            for cost in COSTS_BY_WINDOW[window]
        }
        for window in ("full", "train", "validation", "recent")
    }
    metrics: dict[str, Any] = {
        "design": scientific_design(),
        "universe": universe,
        "coverage": loaded["coverage"],
        "baseline": {
            "reference": {
                "research_id": "R630",
                "variant": "static_equal",
                "params": dict(DEFAULT_PARAMS),
                "result_sha256": R630_RESULT_SHA256,
            },
            "frozen": frozen_baseline,
            "recomputed": baseline_rows,
            "match_checks": baseline_match_rows,
        },
        "points": [_public_point(point) for point in points],
        "selection": selection,
        "validation": {
            "primary": selected_rows["validation"]["2x"],
            "primary_3x": selected_rows["validation"]["3x"],
            "control_r630_static": frozen_baseline["validation"]["2x"],
            "relative_metrics": primary_relative,
            "control_relative_metrics": control_relative,
        },
        "full": selected_rows["full"],
        "recent": selected_rows["recent"],
        "gate": gate,
        "bh_fdr": bh_fdr,
        "bootstrap": bootstrap,
        "standard_validation": standard_validation,
        "standard_parameter_mc_diagnostic": standard_parameter_mc_diagnostic,
        "run_count": len(runs),
        "run_matrix": _run_matrix_document(),
        "run_manifests": run_manifest_rows,
        "max_avg_exposure_all_runs": round(max_avg_exposure, 8),
        "snapshot_binding": binding["snapshot_binding"],
        "prepared_matrix_binding": binding["preregistration"].parameters["prepared_matrix_binding"],
        "runtime_code_binding": binding["runtime_code_binding"],
        "source_artifact_binding": binding["source_artifact_binding"],
    }
    gate_results = {
        "primary_variant": "selected_execution",
        "control_variant": "r630_static_equal_p10_rank20_h60",
        "selected_parameter": selected_parameter,
        "selected_params": selected_params,
        "checks": gate["checks"],
        "failed": gate["failed"],
        "pass": gate["pass"],
        "failed_gates": gate["failed_details"],
        "gate_table": gate["table"],
        "primary_defensive_gate": gate["primary_defensive_gate"],
        "primary_symmetric_gate": gate["primary_symmetric_gate"],
        "stress_3x_excess_annual": gate["stress_3x_excess_annual"],
        "max_avg_exposure_all_runs": gate["max_avg_exposure_all_runs"],
        "gate_definitions": dict(GATE_DEFINITIONS),
        "gate_table_row_count": 14,
        "prereg_gate_key_count": len(GATE_DEFINITIONS),
        "research_gate_conclusion": (
            "admitted_on_fixed_current_universe"
            if gate["pass"]
            else "rejected_on_fixed_current_universe"
        ),
    }
    conclusion = "diagnostic_only" if gate["pass"] else "rejected"
    negative: list[str] = [
        f"primary {row['gate']}: {row['display']}; threshold {row['threshold']}; {row['gap']}"
        for row in gate["failed_details"]
    ]
    if not negative:
        negative = ["none: selected execution point passed all 14 fixed-universe admission checks"]
    generated_at = _contract_timestamp().isoformat(timespec="seconds")
    payload = {
        "research_id": RESEARCH_ID,
        "conclusion": conclusion,
        "research_gate_conclusion": gate_results["research_gate_conclusion"],
        "metrics": metrics,
        "gate_results": gate_results,
        "known_limits": _known_limits(),
        "negative_knowledge": negative,
        "generated_at": generated_at,
        "preregistration_sha256": binding["preregistration_sha256"],
    }
    markdown = _render_markdown(payload)
    result = ResearchResultEnvelope.model_validate(
        {
            "schema_version": 1,
            "research_id": RESEARCH_ID,
            "research_type": RESEARCH_TYPE,
            "runner": RUNNER,
            "runner_sha256": sha256(Path(__file__).resolve()),
            "preregistration_sha256": binding["preregistration_sha256"],
            "generated_at": generated_at,
            "conclusion": conclusion,
            "gate_results": gate_results,
            "metrics": metrics,
            "source_result_hashes": [
                sha256(R630_RESULT),
                sha256(R630_PREREG),
                sha256(R630_RUNNER),
                sha256(R601_RESULT),
                sha256(R601_PREREG),
                sha256(R601_RUNNER),
            ],
            "formal_evidence": selected_rows["full"]["2x"]["formal_evidence"],
            "known_limits": _known_limits(),
            "negative_knowledge": negative,
            "output_policy": scientific_design()["output_policy"],
        }
    )
    last_error: Exception | None = None
    published = None
    for attempt in range(1, 11):
        try:
            published = publish_research_artifacts(
                DATA,
                preregistration_path=PREREG,
                result=result,
                markdown=markdown,
                operation="r633_static_execution_grid_published",
                attachments=[(name, content) for name, content in attachment_bytes.items()],
            )
            break
        except FileLockUnavailableError as exc:
            last_error = exc
            if attempt == 10:
                raise
            pause = random.uniform(5.0, 30.0)
            print(
                f"R633 publication lock busy (attempt {attempt}/10); retrying in {pause:.1f}s",
                file=sys.stderr,
            )
            time.sleep(pause)
    if published is None:
        raise RuntimeError(f"R633 publication failed: {last_error}")
    return {
        **result.model_dump(mode="json"),
        "published": published.__dict__,
        "metrics": metrics,
        "gate_results": gate_results,
        "runs": runs,
    }


def _fmt_percent(value: Any) -> str:
    if value is None:
        return "null"
    return f"{float(value):+.2%}"


def _fmt_num(value: Any, digits: int = 4) -> str:
    if value is None:
        return "null"
    return f"{float(value):+.{digits}f}"


def _row_stats(row: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    if "stats" in row and "metrics" in row:
        return row["stats"], row["metrics"]
    raise RuntimeError("row lacks stats/metrics")


def _render_markdown(payload: dict[str, Any]) -> str:
    metrics = payload["metrics"]
    gate = payload["gate_results"]
    selection = metrics["selection"]
    selected = selection["selected"]
    lines = [
        "# R633 静态 13 因子执行层网格（固定当前 283 成分池）",
        "",
        "> `research_type=diagnostic_simulation`；不是 `project_formal`。",
        "> 固定当前成分池（survivorship bias acknowledged，historical PIT claim=false）；"
        "评分只用 R630 static_equal 的 13 因子 `core_score` 等权，不碰宏观门控。",
        f"> 基线对照：R630 static 默认 p10/rank20/h60，result SHA-256 `{R630_RESULT_SHA256}`。",
        "> train 2x 按 excess Sharpe 选参，validation 只确认，recent/full 只披露。",
        "",
        "## 结论",
        "",
        f"- 合同结论：`{payload['conclusion']}`",
        f"- research gate：`{gate['research_gate_conclusion']}`",
        f"- 选中参数：`{gate['selected_parameter']}` "
        f"(max_positions={selected['params']['max_positions']}, "
        f"top_rank={selected['params']['top_rank']}, "
        f"max_hold_days={selected['params']['max_hold_days']})",
        f"- 14 条 admission gate：`{'PASS' if gate['pass'] else 'FAIL'}`，"
        f"失败 {len(gate['failed'])} 条：{gate['failed'] if gate['failed'] else '无'}",
        "",
        "## 网格与 train 选参（2x）",
        "",
        f"- 请求网格 27 点；实际有效 {len(metrics['points'])} 点；"
        f"无效 3 点为 `max_positions=30 & top_rank=20`（top_rank<max_positions）。",
        "",
        "| 参数 | 持仓 | top_rank | 持有 | 年化 | 年化超额 HS300 | excess Sharpe | MDD | 交易 | p | q | 选中 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for point in metrics["points"]:
        stats = point["train"]["stats"]
        mm = point["train"]["metrics"]
        mark = "**YES**" if point["parameter"] == selected["parameter"] else ""
        lines.append(
            f"| {point['parameter']} | {point['params']['max_positions']} | "
            f"{point['params']['top_rank']} | {point['params']['max_hold_days']} | "
            f"{_fmt_percent(stats.get('annual_return'))} | {_fmt_percent(mm.get('excess_hs300_annual'))} | "
            f"{_fmt_num(mm.get('excess_sharpe'))} | {_fmt_percent(stats.get('max_drawdown'))} | "
            f"{point['train']['trade_count']} | {_fmt_num(point.get('p_value'), 6)} | "
            f"{_fmt_num(point.get('q_value'), 6)} | {mark} |"
        )
    bh = metrics["bh_fdr"]
    lines += [
        "",
        "## BH-FDR（train 超额显著性）",
        "",
        f"- 方法：`{bh['method']}`；family size `{bh['family_size']}`；NW lag `{bh['newey_west_lag']}`；"
        f"默认点 p=1；q<=0.20 仅作为报告口径（不参与选参）。",
        f"- 选中点 `{selected['parameter']}`：p=`{_fmt_num(selected.get('p_value'), 8)}`，"
        f"q=`{_fmt_num(selected.get('q_value'), 8)}`，"
        f"p<=0.05=`{selected.get('bh_significant_p_le_0_05')}`，"
        f"q<=0.20=`{selected.get('bh_significant_q_le_0_20')}`。",
        f"- q<=0.20 的网格点：{bh['q_le_0_20'] if bh['q_le_0_20'] else '无'}。",
        "",
        "## Validation 确认与 full/recent 披露",
        "",
        "| 口径 | 成本 | 总收益 | 年化 | 年化超额 HS300 | Sharpe | MDD | 交易 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]

    def add_row(label: str, cost: str, row: dict[str, Any]) -> None:
        stats, mm = _row_stats(row)
        lines.append(
            f"| {label} | {cost} | {_fmt_percent(stats.get('total_return'))} | "
            f"{_fmt_percent(stats.get('annual_return'))} | {_fmt_percent(mm.get('excess_hs300_annual'))} | "
            f"{_fmt_num(stats.get('sharpe'))} | {_fmt_percent(stats.get('max_drawdown'))} | "
            f"{row.get('trade_count')} |"
        )

    add_row("选中 validation", "2x", metrics["validation"]["primary"])
    add_row("选中 validation", "3x", metrics["validation"]["primary_3x"])
    add_row("R630 对照 validation", "2x", metrics["baseline"]["frozen"]["validation"]["2x"])
    add_row("R630 对照 validation", "3x", metrics["baseline"]["frozen"]["validation"]["3x"])
    for window in ("full", "recent"):
        for cost in COSTS_BY_WINDOW[window]:
            add_row(f"选中 {window}", cost, metrics[window][cost])
            add_row(f"R630 对照 {window}", cost, metrics["baseline"]["frozen"][window][cost])

    lines += [
        "",
        "## 14 条 admission gate（primary=选中组合，control=R630 static 默认）",
        "",
        "| # | check | 实际值 | 阈值 | gap | 判定 |",
        "| ---: | --- | ---: | ---: | --- | --- |",
    ]
    for index, row in enumerate(gate["gate_table"], start=1):
        lines.append(
            f"| {index} | {row['check']} | {row['display']} | {row['threshold']} | "
            f"{row['gap']} | {'PASS' if row['pass'] else '**FAIL**'} |"
        )
    lines += [
        "",
        "## R630 基线同 runner 重算校验",
        "",
        "| 窗口 | 成本 | 状态 |",
        "| --- | ---: | --- |",
    ]
    for row in metrics["baseline"]["match_checks"]:
        window, cost = row["label"].split("|")
        lines.append(f"| {window} | {cost} | {'PASS（逐字段一致）' if row['pass'] else 'FAIL'} |")
    lines += [
        "",
        "## 运行与绑定",
        "",
        f"- run 数：`{metrics['run_count']}`（24 网格点 × 2x/3x = 48；baseline extra 7；selected detail 7）。",
        f"- 全部 run 均通过 `run_with_evidence` + `require_formal_evidence`；manifest 路径与 SHA-256 见 result JSON `metrics.run_manifests`。",
        f"- 最大平均敞口（全部 run）：`{_fmt_num(metrics['max_avg_exposure_all_runs'])}`；无杠杆。",
        f"- preregistration SHA-256：`{payload['preregistration_sha256']}`。",
        f"- R630 result SHA-256：`{R630_RESULT_SHA256}`；R601 result SHA-256：`{metrics['source_artifact_binding']['r601']['result_sha256']}`。",
        f"- runtime code bundle SHA-256：`{metrics['runtime_code_binding']['code_sha256']}`；固定池 symbol SHA-256：`{metrics['universe']['selected_symbols_sha256']}`。",
        "",
        "## 已知限制",
        "",
    ]
    lines.extend(f"- {item}" for item in payload["known_limits"])
    lines += ["", "## 负知识", ""]
    lines.extend(f"- {item}" for item in payload["negative_knowledge"])
    lines.append("")
    return "\n".join(lines)


def _write_attempt(error: BaseException) -> Path:
    candidate = RESEARCH / "r633_static_execution_grid_attempt1_failure.json"
    index = 1
    while candidate.exists():
        index += 1
        candidate = RESEARCH / f"r633_static_execution_grid_attempt{index}_failure.json"
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "round": RESEARCH_ID,
        "attempt": index,
        "status": "attempt_failed_before_result_publication",
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "failed_stage": "runtime_or_publication",
        "failure": f"{type(error).__name__}: {error}",
        "traceback": traceback.format_exc(),
        "attempted_preregistration": RESEARCH_PREREGISTRATION,
        "attempted_preregistration_sha256": None,
        "attempted_runner_sha256": sha256(Path(__file__).resolve()),
        "impact": {"result_published": False},
        "original_preregistration_remains_immutable": True,
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    }
    try:
        payload["attempted_preregistration_sha256"] = verify_sidecar(PREREG)
    except Exception:
        pass
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    _write_immutable(candidate, raw)
    return candidate


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--design-check", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    if args.freeze_preregistration:
        path = freeze_preregistration(ROOT)
        print(
            json.dumps(
                {
                    "preregistration": str(path.relative_to(ROOT)),
                    "preregistration_sha256": verify_sidecar(path),
                    "runner_sha256": sha256(Path(__file__).resolve()),
                },
                ensure_ascii=False,
            )
        )
        return 0
    if args.design_check:
        print(json.dumps(design_check(ROOT), ensure_ascii=False, indent=2, sort_keys=True, default=str))
        return 0
    if args.preflight:
        print(json.dumps(preflight(ROOT), ensure_ascii=False, indent=2, sort_keys=True, default=str))
        return 0
    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("R633 result already exists; refusing overwrite")
    try:
        payload = run_study(ROOT)
    except BaseException as exc:  # fail closed and retain evidence
        if not RESULT.exists() and not MARKDOWN.exists():
            attempt = _write_attempt(exc)
            print(f"R633 failed; attempt record written to {attempt}", file=sys.stderr)
        raise
    print(
        json.dumps(
            {
                "research_id": RESEARCH_ID,
                "preregistration_sha256": payload["preregistration_sha256"],
                "result_sha256": payload["published"]["result_sha256"],
                "markdown_sha256": payload["published"]["markdown_sha256"],
                "ledger_record_id": payload["published"]["ledger_record_id"],
                "conclusion": payload["conclusion"],
                "research_gate_conclusion": payload["gate_results"]["research_gate_conclusion"],
                "selected_parameter": payload["gate_results"]["selected_parameter"],
                "selected_params": payload["gate_results"]["selected_params"],
                "failed_gates": payload["gate_results"]["failed"],
                "gate_checks": payload["gate_results"]["checks"],
                "relative_metrics": {
                    key: payload["metrics"]["validation"]["relative_metrics"][key]
                    for key in (
                        "excess_hs300_annual",
                        "excess_hs300_recent",
                        "validation_excess_hs300_annual",
                        "excess_sharpe",
                        "downside_capture",
                        "upside_capture",
                    )
                },
                "control_relative_metrics": {
                    key: payload["metrics"]["validation"]["control_relative_metrics"][key]
                    for key in (
                        "excess_hs300_annual",
                        "excess_hs300_recent",
                        "validation_excess_hs300_annual",
                        "excess_sharpe",
                        "downside_capture",
                        "upside_capture",
                    )
                },
                "universe_summary": payload["metrics"]["universe"]["summary"],
                "run_count": payload["metrics"]["run_count"],
            },
            ensure_ascii=False,
            indent=2,
            default=str,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
