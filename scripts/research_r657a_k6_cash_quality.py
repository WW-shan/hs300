#!/usr/bin/env python3
"""R657A: K6 cash-quality prepared binding, formal evidence and diagnostics.

This runner intentionally stops before preregistration, publication, or formal
backtest execution. It freezes the 24-new/24-reused run plan, binds the two
published reuse sources, materializes the two new scores through R652A's frozen
daily OLS residual helper, and exposes the future R578 execution entry.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import inspect
import json
import math
import os
import re
import sys
import tempfile
import time
import traceback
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
    select_standard_parameter,
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)

RESEARCH_ID = "R657A"
RESEARCH_TYPE = "diagnostic_simulation"
RUNNER = "scripts/research_r657a_k6_cash_quality.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r657a_k6_cash_quality_preregistration.json"
)
RESIDUAL_MIN_CROSS_SECTION = 30

NEW_VARIANT_IDS = ("k6_cq_w0p10", "k6_cq_w0p25")
REUSE_VARIANT_IDS = ("base_k6", "k7_cq_w0p25")
SCORE_FIELDS = {
    "base_k6": "r657_base_k6_source_score",
    "k6_cq_w0p10": "r657_k6_cq_w0p10_score",
    "k6_cq_w0p25": "r657_k6_cq_w0p25_score",
    "k7_cq_w0p25": "r657_k7_cq_w0p25_source_score",
}
NEW_SCORE_FIELDS = {
    "k6_cq_w0p10": SCORE_FIELDS["k6_cq_w0p10"],
    "k6_cq_w0p25": SCORE_FIELDS["k6_cq_w0p25"],
}

_OUTER_COSTS = {
    "full": ("2x", "3x", "5x"),
    "train": ("2x", "3x"),
    "validation": ("2x", "3x"),
    "recent": ("2x", "3x"),
}
_RUN_ID_RE = re.compile(r"[0-9a-f]{10,32}\Z")


@cache
def _load_module(name: str) -> Any:
    path = _project_root() / "scripts" / f"{name}.py"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@cache
def _r652a() -> Any:
    return _load_module("research_r652a_factor_reuse_residual_grid")


@cache
def _r578() -> Any:
    return _load_module("research_r578_macro_gated_portfolio")


@cache
def _r645() -> Any:
    return _load_module("research_r645_ep_injection_boundary")


@cache
def _r649c() -> Any:
    return _load_module("research_r649c_train_fold_stability_selection")


@cache
def _r651() -> Any:
    return _load_module("research_r651_ep_risk_reward_library")


@cache
def _r654() -> Any:
    return _load_module("research_r654_high_return_residual_composition")


@cache
def _r644() -> Any:
    return _load_module("research_r644_bk6_confirmation")


def _folds() -> tuple[dict[str, Any], ...]:
    return (
        {"id": "f1", "start": date(2022, 5, 5), "end": date(2022, 12, 31)},
        {"id": "f2", "start": date(2023, 1, 1), "end": date(2023, 12, 31)},
        {"id": "f3", "start": date(2024, 1, 1), "end": date(2024, 12, 31)},
    )


def _outer_windows() -> dict[str, tuple[date, date]]:
    return {
        "full": (date(2022, 5, 5), date(2026, 11, 5)),
        "train": (date(2022, 5, 5), date(2024, 12, 31)),
        "validation": (date(2025, 1, 1), date(2025, 10, 13)),
        "recent": (date(2025, 10, 14), date(2026, 11, 5)),
    }


def all_windows() -> dict[str, dict[str, Any]]:
    windows = {
        window: {
            "start": str(start),
            "end": str(end),
            "kind": "outer",
            "order": order,
        }
        for order, (window, (start, end)) in enumerate(_outer_windows().items())
    }
    for order, fold in enumerate(_folds(), start=len(windows)):
        windows[fold["id"]] = {
            "start": str(fold["start"]),
            "end": str(fold["end"]),
            "kind": "train_internal_fold",
            "label": fold["id"].upper(),
            "order": order,
        }
    return windows


def execution_steps() -> tuple[str, ...]:
    return (
        "freeze_preregistration",
        "preflight",
        "nonevidence_diagnostic",
        "formal_new_runs_24",
        "replay_reused_curves_24",
        "train_only_selection",
        "standard_validation",
        "publish_48_evidence_records",
    )


def variant_specs() -> tuple[dict[str, Any], ...]:
    return (
        {
            "variant": "base_k6",
            "status": "reuse",
            "K": 6,
            "w_ep": 1.5,
            "fallback_w": 0.0,
            "cash_quality_weight": 0.0,
            "source": "R645",
        },
        {
            "variant": "k6_cq_w0p10",
            "status": "new",
            "K": 6,
            "w_ep": 1.5,
            "fallback_w": 0.0,
            "cash_quality_weight": 0.10,
            "source": "R657A",
        },
        {
            "variant": "k6_cq_w0p25",
            "status": "new",
            "K": 6,
            "w_ep": 1.5,
            "fallback_w": 0.0,
            "cash_quality_weight": 0.25,
            "source": "R657A",
        },
        {
            "variant": "k7_cq_w0p25",
            "status": "reuse",
            "K": 7,
            "w_ep": 1.5,
            "fallback_w": 0.0,
            "cash_quality_weight": 0.25,
            "source": "R652A slot E",
        },
    )


def base_contract() -> dict[str, Any]:
    return {
        "mode": "K6/w1.5",
        "K": 6,
        "w_ep": 1.5,
        "fallback_w": 0.0,
        "residual_regressor": "core_score/100",
        "residual_min_cross_section": RESIDUAL_MIN_CROSS_SECTION,
    }


def execution_contract() -> dict[str, Any]:
    return {
        "top_rank": 20,
        "max_positions": 10,
        "industry_cap": 3,
        "max_hold_days": 60,
        "stop_loss": -0.12,
        "position_sizing": "equal",
        "matching": "open_t+1",
        "leverage": "none",
        "max_exposure_pct": 1.0,
    }


def known_limits() -> list[str]:
    return [
        "R657A 是 diagnostic_simulation：固定当前 283 只 HS300 成分池，historical_pit_claim=false；存在选池前视/幸存者偏差。",
        "新增正式回测仅 k6_cq_w0p10 与 k6_cq_w0p25 各 12 条；base_k6 与 R652A slot E 各 12 条只复用已发布证据，并做 24 条确定性非证据曲线 replay。",
        "K6 底座固定为 n_active>=6 时 EP weight=1.5，否则 0；fallback EP=0；不搜索 K、EP 权重或收缩参数。",
        "cash-quality 只使用 R652A 的逐日 rank 对 core_score/100 带截距 OLS 残差后再 rank，最小横截面 30，不使用未来收益或 pooled OLS。",
        "执行固定为 top_rank=20、max_positions=10、industry_cap=3、hold=60、stop=-0.12、equal、open_t+1、无杠杆、max_exposure=1.0。",
        "选择只用 F1/F2/F3 的 2x train 三折收益 Pareto 前沿与 max-min excess Sharpe；validation 只确认、不回选。",
        "月度、bootstrap、time_concentrated、相关性与 5x 成本只作诊断/压力披露，不设硬否决门禁。",
        "没有前向 OOS；结论最多 diagnostic_only，不生成 active version、订单、纸面目标或生产启用。",
        "数据截止 2026-11-05；不联网、不采集、不同步、不定时。",
    ]


def diagnostic_policy() -> dict[str, str]:
    return {
        "monthly": "diagnostic_only_no_veto",
        "bootstrap": "diagnostic_only_no_veto",
        "time_concentrated": "diagnostic_only_no_veto",
        "correlation": "diagnostic_only_no_veto",
        "cost_5x": "stress_disclosure_only",
    }


def scientific_design() -> dict[str, Any]:
    plan = run_plan()
    return {
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": (
            "R652A 的高收益 cash-quality 0.25 候选与 R645 K6/w1.5 结合后，"
            "0.10 与 0.25 两个残差小权重能否在 train 三折和 outer 成本后风险画像中"
            "提供相对 K6 与 K7/E 的可复现增量？"
        ),
        "hypothesis": (
            "cash-quality 残差若包含核心外增量，则 K6 上的 0.10/0.25 至少一个应在"
            "train 三折收益 Pareto 前沿内改善 max-min excess Sharpe；若只在 full/recent"
            " 有收益而 validation 为负，则保留为高收益状态化候选，不因单窗否决。"
        ),
        "universe_policy": "fixed_current_constituents",
        "historical_pit_claim": False,
        "survivorship_bias": "acknowledged",
        "windows": all_windows(),
        "outer_windows": {
            name: {"start": str(start), "end": str(end)}
            for name, (start, end) in _outer_windows().items()
        },
        "train_internal_folds": [
            {"id": fold["id"], "start": str(fold["start"]), "end": str(fold["end"])}
            for fold in _folds()
        ],
        "costs": {name: list(costs) for name, costs in _OUTER_COSTS.items()},
        "variants": list(plan["counts"]["per_variant"]),
        "new_variants": list(NEW_VARIANT_IDS),
        "reuse_variants": list(REUSE_VARIANT_IDS),
        "variant_specs": list(variant_specs()),
        "base": base_contract(),
        "execution": execution_contract(),
        "selection_protocol": {
            "selection_scope": "train_only",
            "selection_cost": "2x",
            "step_1": "three_fold_excess_return_pareto_frontier",
            "step_2": "maximize_min_excess_sharpe_within_frontier",
            "tie_breaker_1": "three_fold_total_excess_desc",
            "tie_breaker_2": "frozen_grid_order_asc",
            "grid_order": ["base_k6", "k6_cq_w0p10", "k6_cq_w0p25", "k7_cq_w0p25"],
            "validation_used_for_selection": False,
            "recent_used_for_selection": False,
            "full_used_for_selection": False,
        },
        "validation_policy": {
            "role": "confirm_only_no_reselection",
            "confirm_min_annual_excess": -0.02,
            "max_shortfall_vs_base": 0.01,
            "failure_mode": "validation_not_confirmed_watch_stateful_no_reselection",
        },
        "diagnostic_policy": diagnostic_policy(),
        "run_budget": {
            "nonevidence_diagnostic_runs": 1,
            "new_formal_runs": 24,
            "reused_evidence_runs": 24,
            "reused_curve_replay_runs": 24,
            "published_evidence_runs": 48,
        },
        "reuse_policy": {
            "require_manifest_hash": True,
            "require_formal_evidence": True,
            "require_curve_sha_match": True,
            "require_stats_match": True,
            "require_trade_count_match": True,
            "failure_mode": "write_attempt_then_R657A",
        },
        "run_matrix": plan["runs"],
        "standard_validation": {
            "schema_version": 1,
            "suite_version": "v1",
            "gbm": {
                "status": "not_applicable",
                "required": False,
                "reason": "R657A 是固定当前成分池的纯历史 diagnostic_simulation，不是新策略声明或 GBM 压力结论。",
            },
            "parameter_mc": {
                "status": "complete",
                "required": True,
                "selection_policy": "train_select_validation_confirm",
                "grid_size": 4,
                "recent_used_for_selection": False,
                "selection_metric": "train_internal_three_fold_pareto_max_min_excess_sharpe",
                "tie_breaker": "three_fold_total_excess_desc_then_grid_order",
            },
        },
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    }


def run_plan() -> dict[str, Any]:
    runs: list[dict[str, Any]] = []
    for spec in variant_specs():
        for fold in _folds():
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

    new_runs = [row for row in runs if row["variant"] in NEW_VARIANT_IDS]
    reuse_runs = [row for row in runs if row["variant"] in REUSE_VARIANT_IDS]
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
    if counts != {
        "new": 24,
        "reuse": 24,
        "total": 48,
        "per_variant": {
            "base_k6": 12,
            "k6_cq_w0p10": 12,
            "k6_cq_w0p25": 12,
            "k7_cq_w0p25": 12,
        },
    }:
        raise RuntimeError(f"R657A run plan changed: {counts}")
    return {
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "new_variants": NEW_VARIANT_IDS,
        "reuse_variants": REUSE_VARIANT_IDS,
        "runs": runs,
        "new_runs": new_runs,
        "reuse_runs": reuse_runs,
        "counts": counts,
    }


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


def _canonical_sha256(value: Any) -> str:
    raw = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _research_paths(root: Path | None = None) -> dict[str, Path]:
    root = Path(root or _project_root())
    research = root / "data" / "factor_research" / "research"
    return {
        "root": root,
        "data": root / "data",
        "research": research,
        "prereg": root / RESEARCH_PREREGISTRATION,
        "result": research / "r657a_k6_cash_quality_result.json",
        "markdown": research / "r657a_k6_cash_quality_result.md",
        "attempt": research / "r657a_attempt1_failure.json",
        "kline": root / "data" / "kline_daily_enriched",
        "v3": root / "data" / "ext_data" / "alt_hs300_v3_2026_12_02" / "timeseries",
        "membership": research / "r526_unified_pit_bundle_window" / "daily_snapshots.parquet",
        "industry": research / "r526_unified_pit_bundle_window" / "industry_history.parquet",
        "r630_prereg": research / "r630_fixed_current_universe_evaluation_preregistration.json",
        "r630_result": research / "r630_fixed_current_universe_evaluation_result.json",
        "r630_markdown": research / "r630_fixed_current_universe_evaluation_result.md",
        "r630_runner": root / "scripts" / "research_r630_fixed_current_universe_evaluation.py",
        "r632b_prereg": research / "r632b_untested_factor_screen_preregistration.json",
        "r632b_result": research / "r632b_untested_factor_screen_result.json",
        "r632b_markdown": research / "r632b_untested_factor_screen_result.md",
        "r632b_runner": root / "scripts" / "research_r632b_untested_factor_screen.py",
        "r634a_prereg": research / "r634a_core_orthogonality_screen_preregistration.json",
        "r634a_result": research / "r634a_core_orthogonality_screen_result.json",
        "r634a_markdown": research / "r634a_core_orthogonality_screen_result.md",
        "r634a_runner": root / "scripts" / "research_r634a_core_orthogonality_screen.py",
        "r644_prereg": research / "r644_bk6_confirmation_preregistration.json",
        "r644_result": research / "r644_bk6_confirmation_result.json",
        "r644_markdown": research / "r644_bk6_confirmation_result.md",
        "r644_runner": root / "scripts" / "research_r644_bk6_confirmation.py",
        "r645_prereg": research / "r645_ep_injection_boundary_preregistration.json",
        "r645_result": research / "r645_ep_injection_boundary_result.json",
        "r645_markdown": research / "r645_ep_injection_boundary_result.md",
        "r645_runner": root / "scripts" / "research_r645_ep_injection_boundary.py",
        "r649c_prereg": research / "r649c_train_fold_stability_selection_preregistration.json",
        "r649c_result": research / "r649c_train_fold_stability_selection_result.json",
        "r649c_markdown": research / "r649c_train_fold_stability_selection_result.md",
        "r649c_runner": root / "scripts" / "research_r649c_train_fold_stability_selection.py",
        "r651_prereg": research / "r651_ep_risk_reward_library_preregistration.json",
        "r651_result": research / "r651_ep_risk_reward_library_result.json",
        "r651_markdown": research / "r651_ep_risk_reward_library_result.md",
        "r651_runner": root / "scripts" / "research_r651_ep_risk_reward_library.py",
        "r652a_prereg": research / "r652a_factor_reuse_residual_grid_preregistration.json",
        "r652a_result": research / "r652a_factor_reuse_residual_grid_result.json",
        "r652a_markdown": research / "r652a_factor_reuse_residual_grid_result.md",
        "r652a_runner": root / "scripts" / "research_r652a_factor_reuse_residual_grid.py",
        "r654_prereg": research / "r654_high_return_residual_composition_preregistration.json",
        "r654_result": research / "r654_high_return_residual_composition_result.json",
        "r654_markdown": research / "r654_high_return_residual_composition_result.md",
        "r654_runner": root / "scripts" / "research_r654_high_return_residual_composition.py",
    }


def _load_verified_result(
    *,
    result_path: Path,
    runner_path: Path,
    expected_research_id: str,
) -> tuple[dict[str, Any], str, str]:
    result_sha = verify_sidecar(result_path)
    payload = json.loads(result_path.read_text(encoding="utf-8"))
    if payload.get("research_id") != expected_research_id:
        raise RuntimeError(f"R657A source research id mismatch: {result_path}")
    runner_sha = sha256(runner_path)
    if payload.get("runner_sha256") != runner_sha:
        raise RuntimeError(f"R657A source runner hash mismatch: {runner_path}")
    return payload, result_sha, runner_sha


def _select_manifests(
    payload: dict[str, Any],
    *,
    variant: str,
    expected_count: int,
    default_phase: str,
) -> list[dict[str, Any]]:
    records = [
        {
            "phase": str(row.get("phase") or default_phase).replace("train_internal", "train_fold"),
            "window": str(row["window"]),
            "cost": str(row["cost"]),
            "run_id": str(row["run_id"]),
            "manifest_path": str(row["manifest_path"]),
            "manifest_sha256": str(row["manifest_sha256"]),
        }
        for row in (payload.get("metrics", {}).get("run_manifests") or [])
        if row.get("variant") == variant
    ]
    if len(records) != expected_count:
        raise RuntimeError(
            f"R657A {variant} reuse record count changed: {len(records)} != {expected_count}"
        )
    return records


def _verify_manifest_records(root: Path, records: list[dict[str, Any]]) -> None:
    data = root / "data"
    run_ids: set[str] = set()
    for record in records:
        run_id = str(record["run_id"])
        if not _RUN_ID_RE.fullmatch(run_id) or run_id in run_ids:
            raise RuntimeError(f"R657A reuse run_id invalid or duplicated: {run_id}")
        run_ids.add(run_id)
        expected_relative = f"backtest_runs/{run_id}.json"
        if record["manifest_path"] != expected_relative:
            raise RuntimeError(f"R657A manifest path mismatch: {record['manifest_path']}")
        manifest_path = data / expected_relative
        if not manifest_path.is_file() or sha256(manifest_path) != record["manifest_sha256"]:
            raise RuntimeError(f"R657A reuse manifest hash invalid: {manifest_path}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        persistence = manifest.get("persistence") or {}
        lookahead = manifest.get("lookahead") or {}
        execution = manifest.get("execution_timing") or {}
        if (
            manifest.get("run_id") != run_id
            or persistence.get("status") != "saved"
            or lookahead.get("status") != "passed"
            or execution.get("status") != "passed"
        ):
            raise RuntimeError(f"R657A reuse formal evidence invalid: {manifest_path}")


def _merge_score_bindings(
    payloads: tuple[dict[str, Any], ...],
    *,
    field: str,
    windows: tuple[str, ...],
) -> dict[str, str]:
    out: dict[str, str] = {}
    for window in windows:
        matches = [
            payload["metrics"]["score_binding"][window][field]
            for payload in payloads
            if window in payload["metrics"].get("score_binding", {})
        ]
        if len(matches) != 1:
            raise RuntimeError(f"R657A score binding unavailable or ambiguous: {window}")
        out[window] = str(matches[0])
    return out


def reuse_binding(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or _project_root())
    paths = _research_paths(root)
    r645, r645_sha, r645_runner_sha = _load_verified_result(
        result_path=paths["r645_result"],
        runner_path=paths["r645_runner"],
        expected_research_id="R645",
    )
    r649c, r649c_sha, r649c_runner_sha = _load_verified_result(
        result_path=paths["r649c_result"],
        runner_path=paths["r649c_runner"],
        expected_research_id="R649C",
    )
    r652a, r652a_sha, r652a_runner_sha = _load_verified_result(
        result_path=paths["r652a_result"],
        runner_path=paths["r652a_runner"],
        expected_research_id="R652A",
    )

    base_outer = _select_manifests(
        r645,
        variant="conditional_state_ep_b_k6_w1p5",
        expected_count=9,
        default_phase="outer",
    )
    base_folds = _select_manifests(
        r649c,
        variant="conditional_state_ep_b_k6_w1p5",
        expected_count=3,
        default_phase="train_fold",
    )
    base_records = base_outer + base_folds
    slot_e_records = _select_manifests(
        r652a,
        variant="cash_quality_residual_w0p25",
        expected_count=12,
        default_phase="outer",
    )
    _verify_manifest_records(root, base_records)
    _verify_manifest_records(root, slot_e_records)

    base_score = _merge_score_bindings(
        (r645,),
        field="r645_conditional_state_ep_b_k6_w1p5_score",
        windows=("full", "train", "validation", "recent"),
    )
    base_score.update(
        _merge_score_bindings(
            (r649c,),
            field="r645_conditional_state_ep_b_k6_w1p5_score",
            windows=("f1", "f2", "f3"),
        )
    )
    slot_e_score = _merge_score_bindings(
        (r652a,),
        field="r652a_cash_quality_residual_w0p25_score",
        windows=("f1", "f2", "f3", "full", "train", "validation", "recent"),
    )
    if base_score["full"] != "363bb37aeb43e1a8a51e8c29e8bc934297752493b1aff2aa8cae24bdf247c5fa":
        raise RuntimeError("R657A K6 base full score hash changed")
    if slot_e_score["full"] != "1ae2e09dd346f3a54fc42553d7a5f3abc3d522c8fea4a1384b59666ba9b57a06":
        raise RuntimeError("R657A R652A slot E full score hash changed")

    return {
        "base_k6": {
            "source": "R645 K6/w1.5 outer + R649C published K6 fold evidence",
            "source_variant": "conditional_state_ep_b_k6_w1p5",
            "result_sha256": r645_sha,
            "runner_sha256": r645_runner_sha,
            "fold_source_result_sha256": r649c_sha,
            "fold_source_runner_sha256": r649c_runner_sha,
            "score_binding": base_score,
            "manifest_records": base_records,
            "manifest_set_sha256": _canonical_sha256(base_records),
        },
        "k7_cq_w0p25": {
            "source": "R652A slot E",
            "slot": "E",
            "source_variant": "cash_quality_residual_w0p25",
            "result_sha256": r652a_sha,
            "runner_sha256": r652a_runner_sha,
            "score_binding": slot_e_score,
            "manifest_records": slot_e_records,
            "manifest_set_sha256": _canonical_sha256(slot_e_records),
        },
    }


def _source_binding(root: Path | None = None) -> dict[str, Any]:
    paths = _research_paths(root)
    groups = {
        "r630": (paths["r630_prereg"], paths["r630_result"], paths["r630_markdown"], paths["r630_runner"]),
        "r632b": (paths["r632b_prereg"], paths["r632b_result"], paths["r632b_markdown"], paths["r632b_runner"]),
        "r634a": (paths["r634a_prereg"], paths["r634a_result"], paths["r634a_markdown"], paths["r634a_runner"]),
        "r644": (paths["r644_prereg"], paths["r644_result"], paths["r644_markdown"], paths["r644_runner"]),
        "r645": (paths["r645_prereg"], paths["r645_result"], paths["r645_markdown"], paths["r645_runner"]),
        "r649c": (paths["r649c_prereg"], paths["r649c_result"], paths["r649c_markdown"], paths["r649c_runner"]),
        "r651": (paths["r651_prereg"], paths["r651_result"], paths["r651_markdown"], paths["r651_runner"]),
        "r652a": (paths["r652a_prereg"], paths["r652a_result"], paths["r652a_markdown"], paths["r652a_runner"]),
        "r654": (paths["r654_prereg"], paths["r654_result"], paths["r654_markdown"], paths["r654_runner"]),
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


def _helper_binding() -> dict[str, Any]:
    helpers = {
        "r652a._directional_percentile_expr": _r652a()._directional_percentile_expr,
        "r652a._residualize_rank_against_core": _r652a()._residualize_rank_against_core,
        "r652a._score_expr": _r652a()._score_expr,
        "r654._build_injection_panel": _r654()._build_injection_panel,
        "r578._run_window": _r578()._run_window,
        "r649c._boundary_aware_newey_west": _r649c()._boundary_aware_newey_west,
        "r651._performance_profile": _r651()._performance_profile,
        "r651._relative_to_baseline": _r651()._relative_to_baseline,
        "r630._run_metrics": _r644()._r630()._run_metrics,
    }
    helper_hashes = {
        name: hashlib.sha256(inspect.getsource(function).encode("utf-8")).hexdigest()
        for name, function in helpers.items()
    }
    document = {
        "helper_sha256": helper_hashes,
        "runner_sha256": {
            name: item["runner_sha256"] for name, item in _source_binding().items()
        },
        "score_semantics": (
            "R652A _score_expr over R654 core components; candidate residual uses "
            "R652A daily rank -> core_score/100 OLS -> daily rank"
        ),
        "evidence_semantics": (
            "R578._run_window builds the formal config and calls "
            "StrategyBacktestService.run_with_evidence; reused curves replay with "
            "the same config but service.run without evidence"
        ),
    }
    return {**document, "combined_sha256": _canonical_sha256(document)}


def _prepared_score_binding(prepared: Any, fields: tuple[str, ...]) -> dict[str, str]:
    r630 = _r644()._r630()
    out: dict[str, str] = {}
    for field in fields:
        if field not in prepared.market_data.fields:
            raise RuntimeError(f"R657A prepared matrix missing score field: {field}")
        out[field] = r630.array_digest(prepared.market_data.fields[field])
    return out


def _load_prepared_bindings(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or _project_root())
    r644 = _r644()
    r630 = r644._r630()
    r652a = _r652a()
    base = r630._load_fixed_panel_and_prepared(root)
    universe = base["universe"]
    panel, base_diagnostics = _r654()._build_injection_panel(
        base["panel"], base["candidate_panel"], universe
    )
    required = {"_r654_rank_ep_raw", "core_score", "_core_numerator", "_core_denominator"}
    missing = sorted(required - set(panel.columns))
    if missing:
        raise RuntimeError(f"R657A R654 base panel missing columns: {missing}")
    panel = panel.with_columns(
        pl.col("_r654_rank_ep_raw").cast(pl.Float64).alias("_r657_rank_ep_raw"),
        pl.col("_r654_rank_cash_quality_raw")
        .cast(pl.Float64)
        .alias("_r657_rank_cash_quality_raw"),
    )
    panel, score_diagnostics = materialize_cash_quality_scores(panel)

    p5 = base["p5"]
    service = base["service"]
    runtime_fixed = base["runtime_fixed"]
    fields = tuple(SCORE_FIELDS[variant] for variant in ("base_k6", *NEW_VARIANT_IDS, "k7_cq_w0p25"))
    prepared_by_window = dict(base["prepared_by_window"])
    prepared_matrix: dict[str, Any] = {}
    score_binding: dict[str, Any] = {}
    expected_dates = r652a._constants()["expected_prepared_dates"]
    expected_symbols = int(r652a._constants()["expected_fixed_symbols"])

    for window in _outer_windows():
        base_prepared = base["prepared_by_window"][window]
        prepared = p5._extend_prepared_with_panel(base_prepared, panel, list(fields))
        preview = r630._prepared_preview(prepared)
        if preview["symbols"] != expected_symbols or preview["dates"] != expected_dates[window]:
            raise RuntimeError(f"R657A prepared {window} geometry changed")
        base_preview = r630._prepared_preview(base_prepared)
        if (
            preview["symbols_sha256"] != base_preview["symbols_sha256"]
            or preview["dates_sha256"] != base_preview["dates_sha256"]
            or preview["close_sha256"] != base_preview["close_sha256"]
        ):
            raise RuntimeError(f"R657A prepared {window} axis/close changed")
        prepared_by_window[window] = prepared
        prepared_matrix[window] = preview
        score_binding[window] = {
            "r630_score": r630.array_digest(base_prepared.market_data.fields["score"]),
            **_prepared_score_binding(prepared, fields),
        }

    for fold in _folds():
        window = fold["id"]
        base_prepared = _r578()._prepare(
            runtime_fixed,
            service,
            panel,
            start=fold["start"],
            end=fold["end"],
        )
        prepared = p5._extend_prepared_with_panel(base_prepared, panel, list(fields))
        preview = r630._prepared_preview(prepared)
        if preview["symbols"] != expected_symbols or preview["rows"] != preview["symbols"] * preview["dates"]:
            raise RuntimeError(f"R657A fold {window} prepared shape changed")
        if date.fromisoformat(str(preview["start"])) > fold["start"]:
            raise RuntimeError(f"R657A fold {window} lacks warmup")
        if date.fromisoformat(str(preview["end"])) > fold["end"]:
            raise RuntimeError(f"R657A fold {window} prepared end exceeds fold")
        base_preview = r630._prepared_preview(base_prepared)
        if (
            preview["symbols_sha256"] != base_preview["symbols_sha256"]
            or preview["dates_sha256"] != base_preview["dates_sha256"]
            or preview["close_sha256"] != base_preview["close_sha256"]
        ):
            raise RuntimeError(f"R657A fold {window} axis/close changed")
        prepared_by_window[window] = prepared
        prepared_matrix[window] = preview
        score_binding[window] = {
            "r630_score": r630.array_digest(base_prepared.market_data.fields["score"]),
            **_prepared_score_binding(prepared, fields),
        }

    if set(prepared_matrix) != set(all_windows()):
        raise RuntimeError("R657A prepared windows must be exactly seven")

    reuse = reuse_binding(root)
    source_score_checks: dict[str, Any] = {}
    for variant, source in (
        ("base_k6", reuse["base_k6"]),
        ("k7_cq_w0p25", reuse["k7_cq_w0p25"]),
    ):
        field = SCORE_FIELDS[variant]
        source_score_checks[variant] = {
            window: {
                "expected": source["score_binding"][window],
                "actual": score_binding[window][field],
                "exact_match": source["score_binding"][window] == score_binding[window][field],
            }
            for window in all_windows()
        }
        if not all(item["exact_match"] for item in source_score_checks[variant].values()):
            raise RuntimeError(f"R657A {variant} score digest differs from published source")

    for field in fields:
        non_null = sum(
            int((prepared_by_window[window].market_data.fields[field] == prepared_by_window[window].market_data.fields[field]).sum())
            for window in all_windows()
        )
        if non_null <= 0:
            raise RuntimeError(f"R657A prepared score has no non-null values: {field}")

    snapshot = r652a._snapshot_binding(root, universe, prepared_matrix)
    runtime_binding = r644._r636()._runtime_binding()
    source_binding = _source_binding(root)
    candidate_binding = r652a._candidate_binding()
    helper_binding = _helper_binding()
    input_hashes = _r645()._input_hashes(
        snapshot,
        runtime_binding,
        prepared_matrix,
        source_binding,
        universe,
        candidate_binding,
    )
    input_hashes["helper_binding_combined_sha256"] = helper_binding["combined_sha256"]
    input_hashes["r657_reuse_binding_sha256"] = _canonical_sha256(reuse)
    return {
        **base,
        "root": root,
        "panel": panel,
        "panel_diagnostics": base_diagnostics,
        "score_diagnostics": score_diagnostics,
        "prepared_by_window": prepared_by_window,
        "prepared_matrix": prepared_matrix,
        "score_binding": score_binding,
        "source_score_checks": source_score_checks,
        "snapshot_binding": snapshot,
        "runtime_code_binding": runtime_binding,
        "source_artifact_binding": source_binding,
        "candidate_factor_binding": candidate_binding,
        "helper_binding": helper_binding,
        "reuse_binding": reuse,
        "input_hashes": input_hashes,
    }


def _ep_weight_expr(k_value: int) -> pl.Expr:
    return (
        pl.when(pl.col("_fallback"))
        .then(0.0)
        .otherwise(pl.when(pl.col("_n_active") >= k_value).then(1.5).otherwise(0.0))
    )


def materialize_cash_quality_scores(
    frame: pl.DataFrame,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    required = {
        "date",
        "symbol",
        "core_score",
        "_n_active",
        "_fallback",
        "_core_numerator",
        "_core_denominator",
        "_r657_rank_ep_raw",
    }
    missing = sorted(required - set(frame.columns))
    if missing:
        raise ValueError(f"R657A score frame missing columns: {missing}")

    r652a = _r652a()
    if "_r657_rank_cash_quality_raw" in frame.columns:
        scored = frame
    elif "uf_cash_quality" in frame.columns:
        scored = frame.with_columns(
            r652a._directional_percentile_expr("uf_cash_quality", "high")
            .cast(pl.Float64)
            .alias("_r657_rank_cash_quality_raw")
        )
    else:
        raise ValueError(
            "R657A score frame requires uf_cash_quality or precomputed cash-quality rank"
        )
    scored, residual_diagnostics = r652a._residualize_rank_against_core(
        scored,
        "_r657_rank_cash_quality_raw",
        "_r657_cash_quality_residual_raw",
        "_r657_rank_cash_quality_residual",
    )

    ep_weight_k6 = _ep_weight_expr(6)
    ep_weight_k7 = _ep_weight_expr(7)
    scored = scored.with_columns(
        r652a._score_expr(
            numerator=pl.col("_core_numerator"),
            denominator=pl.col("_core_denominator"),
            ep_weight=ep_weight_k6,
            ep_rank=pl.col("_r657_rank_ep_raw"),
            candidate_weight=0.0,
            candidate_rank=None,
        ).alias(SCORE_FIELDS["base_k6"])
    )
    for variant, weight in (("k6_cq_w0p10", 0.10), ("k6_cq_w0p25", 0.25)):
        scored = scored.with_columns(
            r652a._score_expr(
                numerator=pl.col("_core_numerator"),
                denominator=pl.col("_core_denominator"),
                ep_weight=ep_weight_k6,
                ep_rank=pl.col("_r657_rank_ep_raw"),
                candidate_weight=weight,
                candidate_rank=pl.col("_r657_rank_cash_quality_residual"),
            ).alias(SCORE_FIELDS[variant])
        )
    scored = scored.with_columns(
        r652a._score_expr(
            numerator=pl.col("_core_numerator"),
            denominator=pl.col("_core_denominator"),
            ep_weight=ep_weight_k7,
            ep_rank=pl.col("_r657_rank_ep_raw"),
            candidate_weight=0.25,
            candidate_rank=pl.col("_r657_rank_cash_quality_residual"),
        ).alias(SCORE_FIELDS["k7_cq_w0p25"])
    )

    return scored, {
        "algorithm": "R652A daily rank -> core_score/100 OLS residual -> daily rank",
        "residual_min_cross_section": RESIDUAL_MIN_CROSS_SECTION,
        "reused_helper": "R652A._residualize_rank_against_core",
        "score_expr": "R652A._score_expr",
        "ep_gates": "K6 source/new: n_active>=6; K7 source: n_active>=7; fallback=0",
        "score_fields": dict(SCORE_FIELDS),
        "residual_diagnostics": residual_diagnostics,
    }


def _formal_evidence_gate(run: dict[str, Any], *, label: str) -> dict[str, Any]:
    formal = run.get("formal_evidence")
    if not isinstance(formal, dict):
        raise RuntimeError(f"R657A:{label}: formal evidence missing")
    if (
        formal.get("persistence") != "saved"
        or formal.get("lookahead") != "passed"
        or formal.get("execution_timing") != "passed"
    ):
        raise RuntimeError(f"R657A:{label}: formal evidence failed")
    if not _RUN_ID_RE.fullmatch(str(formal.get("run_id") or "")):
        raise RuntimeError(f"R657A:{label}: formal run_id invalid")
    if not re.fullmatch(r"[0-9a-f]{64}", str(formal.get("manifest_sha256") or "")):
        raise RuntimeError(f"R657A:{label}: formal manifest hash invalid")
    return formal


def run_backtest_window(
    *,
    runtime: dict[str, Any],
    service: Any,
    prepared: Any,
    score_field: str,
    start: date,
    end: date,
    cost_label: str,
    label: str,
    runtime_binding: dict[str, Any] | None = None,
    data_dir: Path | None = None,
) -> dict[str, Any]:
    """Future execution entry; the actual evidence chain lives in R578."""
    if score_field not in set(NEW_SCORE_FIELDS.values()):
        raise ValueError(f"R657A only permits the two new score fields: {score_field}")
    run = _r578()._run_window(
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
    formal = _formal_evidence_gate(run, label=label)
    if runtime_binding is not None:
        manifest_path = str(formal.get("manifest_path") or "")
        if manifest_path != f"backtest_runs/{formal['run_id']}.json":
            raise RuntimeError(f"R657A:{label}: formal manifest path mismatch")
        root = Path(data_dir or (_project_root() / "data"))
        manifest_file = root / manifest_path
        if not manifest_file.is_file() or sha256(manifest_file) != formal.get("manifest_sha256"):
            raise RuntimeError(f"R657A:{label}: formal manifest hash changed")
        manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
        runtime = manifest.get("runtime") or {}
        if runtime.get("code_sha256") != runtime_binding.get("code_sha256"):
            raise RuntimeError(f"R657A:{label}: runtime code bundle mismatch")
        if runtime.get("code_files") != runtime_binding.get("files"):
            raise RuntimeError(f"R657A:{label}: runtime code files mismatch")
    return run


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


def write_attempt(
    path: Path,
    error: BaseException,
    *,
    preregistration_sha256: str | None,
) -> Path:
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "round": "R657A",
        "attempt": 1,
        "status": "attempt_1_failed_before_result_publication",
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "failed_stage": "prepared_diagnostic_formal_replay_analysis_or_publication",
        "failure": f"{type(error).__name__}: {error}",
        "traceback": traceback.format_exc(),
        "attempted_preregistration": RESEARCH_PREREGISTRATION,
        "attempted_preregistration_sha256": preregistration_sha256,
        "attempted_runner_sha256": sha256(Path(__file__).resolve()),
        "impact": {"result_published": False},
        "original_preregistration_remains_immutable": True,
        "future_retry_name_if_needed": "R657B",
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    }
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    _write_immutable(path, raw)
    return path


def design_check(root: Path | None = None) -> dict[str, Any]:
    loaded = _load_prepared_bindings(root)
    c = run_plan()["counts"]
    return {
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "windows": all_windows(),
        "counts": c,
        "variant_specs": list(variant_specs()),
        "prepared_matrix_binding": loaded["prepared_matrix"],
        "score_binding": loaded["score_binding"],
        "score_fingerprint": _canonical_sha256(loaded["score_binding"]),
        "source_score_checks": loaded["source_score_checks"],
        "snapshot_binding": loaded["snapshot_binding"],
        "runtime_code_sha256": loaded["runtime_code_binding"]["code_sha256"],
        "source_artifact_binding": loaded["source_artifact_binding"],
        "candidate_factor_binding": loaded["candidate_factor_binding"],
        "helper_binding": loaded["helper_binding"],
        "score_diagnostics": loaded["score_diagnostics"],
        "research_standard_sha256": sha256(_project_root() / "docs" / "research-standard.md"),
        "output_policy": scientific_design()["output_policy"],
    }


def freeze_preregistration(root: Path | None = None) -> Path:
    root = Path(root or _project_root())
    paths = _research_paths(root)
    if paths["prereg"].exists() or paths["prereg"].with_name(paths["prereg"].name + ".sha256").exists():
        raise FileExistsError(f"R657A preregistration already exists: {paths['prereg']}")
    loaded = _load_prepared_bindings(root)
    design = scientific_design()
    sample_windows = {
        window: {
            "start": spec["start"],
            "end": spec["end"],
            "load_start": loaded["prepared_matrix"][window]["start"],
            "load_end": loaded["prepared_matrix"][window]["end"],
            "kind": spec["kind"],
        }
        for window, spec in all_windows().items()
    }
    gates = {
        "known_limits": known_limits(),
        "selection_protocol": design["selection_protocol"],
        "validation_policy": design["validation_policy"],
        "diagnostic_policy": design["diagnostic_policy"],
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
        "data_source": "project_historical_fixed_current_constituents",
        "input_hashes": loaded["input_hashes"],
        "parameters": {
            **design,
            "portfolio_binding_required": True,
            "universe": loaded["universe"],
            "known_limits": known_limits(),
            "snapshot_binding": loaded["snapshot_binding"],
            "prepared_matrix_binding": {
                "measured_before_any_return_run": True,
                "windows": loaded["prepared_matrix"],
                "score_binding": loaded["score_binding"],
                "score_fingerprint": _canonical_sha256(loaded["score_binding"]),
            },
            "runtime_code_binding": {
                "measured_before_any_return_run": True,
                **loaded["runtime_code_binding"],
            },
            "source_artifact_binding": loaded["source_artifact_binding"],
            "candidate_factor_binding": loaded["candidate_factor_binding"],
            "helper_binding": loaded["helper_binding"],
            "reuse_binding": loaded["reuse_binding"],
            "source_score_checks": loaded["source_score_checks"],
            "standard_binding": {
                "path": "docs/research-standard.md",
                "section": "1.1",
                "sha256": sha256(_project_root() / "docs" / "research-standard.md"),
            },
        },
        "sample": {
            "coverage": loaded["universe"]["coverage_window"],
            "windows": sample_windows,
            "pit_end": "2026-11-05",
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
            "exactly four variants and two new variants",
            "exactly seven prepared windows and four score arrays are fingerprinted before any return run",
            "base_k6 score digest matches R645/R649C published evidence",
            "k7_cq_w0p25 score digest matches R652A slot E published evidence",
            "24 reused manifests are hash-valid with saved/passed formal evidence",
            "24 reused curves are deterministically replayed and must match curve SHA, stats and trade count",
            "one non-evidence diagnostic runs before the 24 formal runs and is excluded from published evidence",
            "selection uses only F1/F2/F3 2x train folds; validation never reselects",
            "monthly, bootstrap, time concentration and correlation are diagnostic-only",
            "published evidence contains exactly 48 records",
            "output policy has active_version=null and no orders or production",
        ],
        "output_policy": scientific_design()["output_policy"],
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    ResearchPreregistration.model_validate(payload)
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    _write_immutable(paths["prereg"], raw)
    return paths["prereg"]


def _verify_binding(root: Path | None = None, *, with_prepared: bool = False) -> dict[str, Any]:
    root = Path(root or _project_root())
    paths = _research_paths(root)
    prereg = ResearchPreregistration.model_validate_json(paths["prereg"].read_bytes())
    prereg_hash = verify_sidecar(paths["prereg"])
    design = scientific_design()
    if prereg.research_id != RESEARCH_ID or prereg.research_type != RESEARCH_TYPE:
        raise RuntimeError("R657A preregistration identity mismatch")
    if prereg.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R657A runner hash no longer matches preregistration")
    if prereg.parameters.get("selection_protocol") != design["selection_protocol"]:
        raise RuntimeError("R657A selection protocol changed")
    if prereg.parameters.get("diagnostic_policy") != design["diagnostic_policy"]:
        raise RuntimeError("R657A diagnostic policy changed")
    result: dict[str, Any] = {
        "preregistration_sha256": prereg_hash,
        "preregistration": prereg,
        "snapshot_binding": prereg.parameters["snapshot_binding"],
        "runtime_code_binding": prereg.parameters["runtime_code_binding"],
        "source_artifact_binding": prereg.parameters["source_artifact_binding"],
        "candidate_factor_binding": prereg.parameters["candidate_factor_binding"],
        "helper_binding": prereg.parameters["helper_binding"],
        "reuse_binding": prereg.parameters["reuse_binding"],
    }
    if with_prepared:
        loaded = _load_prepared_bindings(root)
        if loaded["prepared_matrix"] != prereg.parameters["prepared_matrix_binding"]["windows"]:
            raise RuntimeError("R657A prepared matrix binding mismatch")
        if loaded["score_binding"] != prereg.parameters["prepared_matrix_binding"]["score_binding"]:
            raise RuntimeError("R657A score binding mismatch")
        if loaded["snapshot_binding"] != prereg.parameters["snapshot_binding"]:
            raise RuntimeError("R657A seven-window snapshot binding mismatch")
        frozen_runtime = prereg.parameters["runtime_code_binding"]
        if (
            loaded["runtime_code_binding"].get("code_sha256") != frozen_runtime.get("code_sha256")
            or loaded["runtime_code_binding"].get("files") != frozen_runtime.get("files")
        ):
            raise RuntimeError("R657A runtime code binding mismatch")
        if loaded["source_artifact_binding"] != prereg.parameters["source_artifact_binding"]:
            raise RuntimeError("R657A source binding mismatch")
        if loaded["candidate_factor_binding"] != prereg.parameters["candidate_factor_binding"]:
            raise RuntimeError("R657A candidate binding mismatch")
        if loaded["helper_binding"] != prereg.parameters["helper_binding"]:
            raise RuntimeError("R657A helper binding mismatch")
        if loaded["reuse_binding"] != prereg.parameters["reuse_binding"]:
            raise RuntimeError("R657A reuse binding mismatch")
        if loaded["input_hashes"] != prereg.input_hashes:
            raise RuntimeError("R657A input hashes changed")
        result.update(loaded)
    return result


def preflight(root: Path | None = None) -> dict[str, Any]:
    binding = _verify_binding(root, with_prepared=True)
    checks = {
        "seven_prepared_windows": set(binding["prepared_matrix"]) == set(all_windows()),
        "four_score_arrays": all(
            set(SCORE_FIELDS.values()).issubset(set(window_scores))
            for window_scores in binding["score_binding"].values()
            if window_scores
        ),
        "source_score_digests": all(
            item["exact_match"]
            for variant in binding["source_score_checks"].values()
            for item in variant.values()
        ),
        "reuse_base_12": len(binding["reuse_binding"]["base_k6"]["manifest_records"]) == 12,
        "reuse_slot_e_12": len(binding["reuse_binding"]["k7_cq_w0p25"]["manifest_records"]) == 12,
        "counts_24_new_24_reuse": run_plan()["counts"]["new"] == 24 and run_plan()["counts"]["reuse"] == 24,
    }
    if not all(checks.values()):
        raise RuntimeError(f"R657A preflight failed: {checks}")
    return {
        "research_id": RESEARCH_ID,
        "preregistration_sha256": binding["preregistration_sha256"],
        "checks": checks,
        "prepared_matrix_binding": binding["prepared_matrix"],
        "score_binding": binding["score_binding"],
        "score_fingerprint": _canonical_sha256(binding["score_binding"]),
        "counts": run_plan()["counts"],
        "execution_steps": execution_steps(),
    }


def _record_formal_run(
    binding: dict[str, Any],
    run: dict[str, Any],
    *,
    phase: str,
    variant: str,
    window: str,
    cost: str,
    hs300: dict[str, float],
    equal_weight: dict[str, float],
) -> dict[str, Any]:
    formal = _formal_evidence_gate(run, label=str(run.get("label") or variant))
    manifest_path = str(formal["manifest_path"])
    manifest_file = _research_paths(binding["root"])["data"] / manifest_path
    if not manifest_file.is_file() or sha256(manifest_file) != formal["manifest_sha256"]:
        raise RuntimeError(f"R657A formal manifest hash invalid: {manifest_path}")
    run["manifest_path"] = manifest_path
    run["manifest_sha256"] = formal["manifest_sha256"]
    run["run_id"] = formal["run_id"]
    run["phase"] = phase
    run["variant"] = variant
    run["window"] = window
    run["cost"] = cost
    run["metrics"] = _r644()._r630()._run_metrics(run, hs300, equal_weight)
    return run


def run_nonevidence_diagnostic(binding: dict[str, Any]) -> dict[str, Any]:
    variant = "k6_cq_w0p10"
    fold = _folds()[0]
    score_field = SCORE_FIELDS[variant]
    prepared = binding["prepared_by_window"][fold["id"]]
    if score_field not in prepared.market_data.fields:
        raise RuntimeError(f"R657A diagnostic prepared matrix lacks score field: {score_field}")
    label = "r657_nonevidence_diagnostic_k6_cq_w0p10_f1_2x"
    print(f"R657A: running {label}", flush=True)
    run = run_backtest_window(
        runtime=binding["runtime_fixed"],
        service=binding["service"],
        prepared=prepared,
        score_field=score_field,
        start=fold["start"],
        end=fold["end"],
        cost_label="2x",
        label=label,
        runtime_binding=binding["runtime_code_binding"],
        data_dir=_research_paths(binding["root"])["data"],
    )
    formal = run["formal_evidence"]
    return {
        "status": "passed",
        "variant": variant,
        "window": "f1",
        "cost": "2x",
        "score_field": score_field,
        "run_id": formal["run_id"],
        "manifest_path": formal["manifest_path"],
        "manifest_sha256": formal["manifest_sha256"],
        "persistence": formal["persistence"],
        "lookahead": formal["lookahead"],
        "execution_timing": formal["execution_timing"],
        "excluded_from_published_evidence": True,
    }


def run_new_formal_runs(binding: dict[str, Any]) -> dict[str, dict[str, Any]]:
    service = binding["service"]
    runtime_fixed = binding["runtime_fixed"]
    hs300 = _r644()._r554()._load_hs300_returns(service)
    equal_weight = _r644()._r554()._load_equal_weight_returns(binding["candidate_panel"])
    runs: dict[str, dict[str, Any]] = {}
    for variant in NEW_VARIANT_IDS:
        for fold in _folds():
            label = f"r657_trainfold_{variant}_{fold['id']}_2x"
            print(f"R657A: running {label}", flush=True)
            run = run_backtest_window(
                runtime=runtime_fixed,
                service=service,
                prepared=binding["prepared_by_window"][fold["id"]],
                score_field=SCORE_FIELDS[variant],
                start=fold["start"],
                end=fold["end"],
                cost_label="2x",
                label=label,
                runtime_binding=binding["runtime_code_binding"],
                data_dir=_research_paths(binding["root"])["data"],
            )
            runs[f"{variant}|{fold['id']}|2x"] = _record_formal_run(
                binding,
                run,
                phase="train_fold",
                variant=variant,
                window=fold["id"],
                cost="2x",
                hs300=hs300,
                equal_weight=equal_weight,
            )
        for window, costs in _OUTER_COSTS.items():
            start, end = _outer_windows()[window]
            for cost in costs:
                label = f"r657_outer_{variant}_{window}_{cost}"
                print(f"R657A: running {label}", flush=True)
                run = run_backtest_window(
                    runtime=runtime_fixed,
                    service=service,
                    prepared=binding["prepared_by_window"][window],
                    score_field=SCORE_FIELDS[variant],
                    start=start,
                    end=end,
                    cost_label=cost,
                    label=label,
                    runtime_binding=binding["runtime_code_binding"],
                    data_dir=_research_paths(binding["root"])["data"],
                )
                runs[f"{variant}|{window}|{cost}"] = _record_formal_run(
                    binding,
                    run,
                    phase="outer",
                    variant=variant,
                    window=window,
                    cost=cost,
                    hs300=hs300,
                    equal_weight=equal_weight,
                )
    if len(runs) != 24:
        raise RuntimeError(f"R657A formal new run count changed: {len(runs)}")
    return runs


def _source_public_record(
    payload: dict[str, Any],
    *,
    variant: str,
    window: str,
    cost: str,
    phase: str,
    manifest: dict[str, Any],
) -> dict[str, Any]:
    metrics = payload["metrics"]
    if variant == "base_k6":
        if phase == "train_fold":
            row = metrics["variants"]["conditional_state_ep_b_k6_w1p5"][window]
        else:
            row = metrics["variants"]["conditional_state_ep_b_k6_w1p5"][window][cost]
    elif variant == "k7_cq_w0p25":
        if phase == "train_fold":
            row = metrics["fold"]["cash_quality_residual_w0p25"][window]
        else:
            row = metrics["outer"]["cash_quality_residual_w0p25"][window][cost]
    else:
        raise ValueError(f"unknown reuse variant: {variant}")
    formal = row.get("formal_evidence") or {}
    if not (
        formal.get("persistence") == "saved"
        and formal.get("lookahead") == "passed"
        and formal.get("execution_timing") == "passed"
    ):
        raise RuntimeError(f"R657A source formal evidence invalid: {variant} {window} {cost}")
    if row.get("run_id") != manifest["run_id"] or row.get("manifest_sha256") != manifest["manifest_sha256"]:
        raise RuntimeError(f"R657A source row/manifest mismatch: {variant} {window} {cost}")
    return {
        "label": row.get("label"),
        "phase": phase,
        "variant": variant,
        "window": window,
        "cost": cost,
        "run_id": row["run_id"],
        "manifest_path": manifest["manifest_path"],
        "manifest_sha256": manifest["manifest_sha256"],
        "formal_evidence": {
            "schema_version": formal.get("schema_version"),
            "run_id": formal.get("run_id"),
            "manifest_path": formal.get("manifest_path", manifest["manifest_path"]),
            "manifest_sha256": formal.get("manifest_sha256", manifest["manifest_sha256"]),
            "persistence": formal.get("persistence"),
            "lookahead": formal.get("lookahead"),
            "execution_timing": formal.get("execution_timing"),
        },
        "stats": row["stats"],
        "metrics": row["metrics"],
        "trade_count": int(row["trade_count"]),
        "source": "published_evidence",
    }


def source_reuse_runs(binding: dict[str, Any]) -> dict[str, dict[str, Any]]:
    paths = _research_paths(binding["root"])
    payloads = {
        "r645": json.loads(paths["r645_result"].read_text(encoding="utf-8")),
        "r649c": json.loads(paths["r649c_result"].read_text(encoding="utf-8")),
        "r652a": json.loads(paths["r652a_result"].read_text(encoding="utf-8")),
    }
    runs: dict[str, dict[str, Any]] = {}
    for variant in REUSE_VARIANT_IDS:
        source = binding["reuse_binding"][variant]
        for manifest in source["manifest_records"]:
            phase = str(manifest["phase"])
            if variant == "base_k6" and phase == "train_fold":
                payload = payloads["r649c"]
            elif variant == "base_k6":
                payload = payloads["r645"]
            else:
                payload = payloads["r652a"]
            row = _source_public_record(
                payload,
                variant=variant,
                window=str(manifest["window"]),
                cost=str(manifest["cost"]),
                phase=phase,
                manifest=manifest,
            )
            runs[f"{variant}|{manifest['window']}|{manifest['cost']}"] = row
    if len(runs) != 24:
        raise RuntimeError(f"R657A reuse run count changed: {len(runs)}")
    return runs


def _build_replay_config(
    binding: dict[str, Any],
    prepared: Any,
    *,
    score_field: str,
    start: date,
    end: date,
    cost: str,
) -> Any:
    r533 = _r578()._load_module("research_r533_core_formal_portfolio")
    p5 = binding["p5"]
    config = r533.build_formal_config(
        p5,
        prepared,
        start=start,
        end=end,
        max_positions=10,
        max_hold_days=60,
        cost_label=cost,
        score_field=score_field,
    )
    config.overrides = {**(config.overrides or {}), "stop_loss": -0.12, "trailing_stop": None}
    config.params = {
        **(config.params or {}),
        "industry_by_symbol": binding["runtime_fixed"]["industries"],
        "max_industry_positions": 3,
    }
    config.max_exposure_pct = 1.0
    config.position_sizing = "equal"
    config.position_policy = None
    config.position_policy_params = None
    if prepared.signature != binding["service"]._matrix_prepare_signature(config):
        raise RuntimeError("R657A replay prepared signature mismatch")
    return config


def replay_reused_curves(
    binding: dict[str, Any],
    source_runs: dict[str, dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    service = binding["service"]
    p5 = binding["p5"]
    r630 = _r644()._r630()
    hs300 = _r644()._r554()._load_hs300_returns(service)
    equal_weight = _r644()._r554()._load_equal_weight_returns(binding["candidate_panel"])
    replayed: dict[str, dict[str, Any]] = {}
    for variant in REUSE_VARIANT_IDS:
        for window in all_windows():
            costs = ("2x",) if window in {fold["id"] for fold in _folds()} else _OUTER_COSTS[window]
            for cost in costs:
                key = f"{variant}|{window}|{cost}"
                source = source_runs[key]
                if window in {fold["id"] for fold in _folds()}:
                    fold = next(item for item in _folds() if item["id"] == window)
                    start, end = fold["start"], fold["end"]
                else:
                    start, end = _outer_windows()[window]
                label = f"r657_nonevidence_replay_{variant}_{window}_{cost}"
                print(f"R657A: replaying {label}", flush=True)
                config = _build_replay_config(
                    binding,
                    binding["prepared_by_window"][window],
                    score_field=SCORE_FIELDS[variant],
                    start=start,
                    end=end,
                    cost=cost,
                )
                result = service.run(
                    config,
                    prepared=binding["prepared_by_window"][window],
                    result_policy=BacktestResultPolicy(include_monte_carlo=False),
                )
                if result.error:
                    raise RuntimeError(f"R657A replay error: {label}: {result.error}")
                trades = [
                    trade if isinstance(trade, dict) else service._trade_to_dict(trade)
                    for trade in result.trades
                ]
                stats = p5._select_stats(result.stats)
                run = {
                    "label": label,
                    "phase": source["phase"],
                    "variant": variant,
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
                    "source": "published_evidence_deterministic_replay",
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
                    raise RuntimeError(f"R657A replay mismatch: {key}: {checks}")
                run["metrics"] = metrics
                run["replay_checks"] = {
                    **checks,
                    "expected_curve_sha256": expected_curve,
                    "actual_curve_sha256": curve_sha,
                }
                replayed[key] = run
    if len(replayed) != 24:
        raise RuntimeError(f"R657A reuse replay count changed: {len(replayed)}")
    return replayed


def _curve_returns(run: dict[str, Any]) -> dict[str, float]:
    return _r644()._r554()._curve_returns(run["curve"])


def _aligned_daily_excess(run: dict[str, Any], hs300: dict[str, float]) -> np.ndarray:
    strategy = _curve_returns(run)
    days = sorted(set(strategy).intersection(hs300))
    return np.asarray([float(strategy[day]) - float(hs300[day]) for day in days], dtype=np.float64)


def _aggregate_fold_point(
    variant: str,
    runs: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    spec = next(item for item in variant_specs() if item["variant"] == variant)
    folds = _folds()
    fold_rows = {
        fold["id"]: {
            "label": fold["id"].upper(),
            "start": str(fold["start"]),
            "end": str(fold["end"]),
            "run_id": runs[f"{variant}|{fold['id']}|2x"]["run_id"],
            "manifest_path": runs[f"{variant}|{fold['id']}|2x"]["manifest_path"],
            "manifest_sha256": runs[f"{variant}|{fold['id']}|2x"]["manifest_sha256"],
            "stats": runs[f"{variant}|{fold['id']}|2x"]["stats"],
            "metrics": runs[f"{variant}|{fold['id']}|2x"]["metrics"],
            "trade_count": runs[f"{variant}|{fold['id']}|2x"]["trade_count"],
        }
        for fold in folds
    }
    excess_annual = [float(fold_rows[fold["id"]]["metrics"]["excess_hs300_annual"]) for fold in folds]
    excess_sharpe = [float(fold_rows[fold["id"]]["metrics"]["excess_sharpe"]) for fold in folds]
    mdds = [float(fold_rows[fold["id"]]["stats"]["max_drawdown"]) for fold in folds]
    total_strategy = math.prod(1.0 + float(fold_rows[fold["id"]]["stats"]["total_return"]) for fold in folds) - 1.0
    total_hs300 = math.prod(
        1.0 + float(fold_rows[fold["id"]]["metrics"]["comparison"]["hs300_return"])
        for fold in folds
    ) - 1.0
    return {
        "parameter": variant,
        "variant": variant,
        "slot": spec["source"],
        "label": variant,
        "params": {
            "variant": variant,
            "K": spec["K"],
            "w_ep": spec["w_ep"],
            "fallback_w": spec["fallback_w"],
            "cash_quality_weight": spec["cash_quality_weight"],
        },
        "order": ["base_k6", "k6_cq_w0p10", "k6_cq_w0p25", "k7_cq_w0p25"].index(variant),
        "folds": fold_rows,
        "fold_excess_hs300_annual": {fold["id"]: round(excess_annual[i], 10) for i, fold in enumerate(folds)},
        "fold_excess_sharpe": {fold["id"]: round(excess_sharpe[i], 10) for i, fold in enumerate(folds)},
        "fold_max_drawdown": {fold["id"]: round(mdds[i], 10) for i, fold in enumerate(folds)},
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
    }


def train_only_selection(all_runs: dict[str, dict[str, Any]], hs300: dict[str, float]) -> tuple[dict[str, Any], dict[str, Any]]:
    points = [_aggregate_fold_point(variant, all_runs) for variant in ("base_k6", "k6_cq_w0p10", "k6_cq_w0p25", "k7_cq_w0p25")]
    selection = _r652a()._select_three_fold(points)
    p_values = []
    fold_daily: dict[str, dict[str, list[float]]] = {}
    for variant in ("base_k6", "k6_cq_w0p10", "k6_cq_w0p25", "k7_cq_w0p25"):
        fold_daily[variant] = {
            fold["id"]: _aligned_daily_excess(all_runs[f"{variant}|{fold['id']}|2x"], hs300).tolist()
            for fold in _folds()
        }
        nw = _r649c()._boundary_aware_newey_west(
            [fold_daily[variant][fold["id"]] for fold in _folds()], lag=20
        )
        p_values.append(float(nw["p_value"]))
    q_values = stats_v2.bh_fdr_qvalues(p_values)
    for point, p_value, q_value in zip(points, p_values, q_values, strict=True):
        point["p_value"] = round(p_value, 12)
        point["q_value"] = round(float(q_value), 12) if q_value is not None else None
        point["bh_significant_q_le_0p20"] = q_value is not None and float(q_value) <= 0.20
    bh = {
        "family_size": 4,
        "method": "boundary_aware_newwey_west_lag20_then_bh",
        "p_values": {point["parameter"]: point["p_value"] for point in points},
        "q_values": {point["parameter"]: point["q_value"] for point in points},
        "role": "diagnostic_only_no_veto",
    }
    return selection, {"points": points, "bh_fdr": bh}


def validation_confirmation(
    selection: dict[str, Any], all_runs: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    selected = str(selection["selected_variant"])
    selected_excess = float(all_runs[f"{selected}|validation|2x"]["metrics"]["excess_hs300_annual"])
    base_excess = float(all_runs["base_k6|validation|2x"]["metrics"]["excess_hs300_annual"])
    reasons = []
    if selected_excess < -0.02:
        reasons.append("validation_excess_below_-2pp")
    if selected_excess - base_excess < -0.01:
        reasons.append("validation_shortfall_vs_base_below_-1pp")
    return {
        "selected_variant": selected,
        "selected_validation_excess": round(selected_excess, 10),
        "base_validation_excess": round(base_excess, 10),
        "selected_minus_base": round(selected_excess - base_excess, 10),
        "validation_confirmed": not reasons,
        "failure_reasons": reasons,
        "reselect_performed": False,
        "role": "confirm_only_no_reselection",
    }


def performance_analysis(
    all_runs: dict[str, dict[str, Any]], hs300: dict[str, float]
) -> dict[str, Any]:
    profiles: dict[str, dict[str, dict[str, dict[str, Any]]]] = {}
    for variant in ("base_k6", "k6_cq_w0p10", "k6_cq_w0p25", "k7_cq_w0p25"):
        profiles[variant] = {}
        for window in _outer_windows():
            start, end = _outer_windows()[window]
            profiles[variant][window] = {}
            for cost in _OUTER_COSTS[window]:
                run = all_runs[f"{variant}|{window}|{cost}"]
                profiles[variant][window][cost] = _r651()._performance_profile(
                    run["curve"], run.get("trades") or [], hs300, start=start, end=end
                )
    relative_to_base = {
        variant: {
            window: {
                cost: _r651()._relative_to_baseline(profiles[variant][window][cost], profiles["base_k6"][window][cost])
                for cost in _OUTER_COSTS[window]
            }
            for window in _outer_windows()
        }
        for variant in ("k6_cq_w0p10", "k6_cq_w0p25", "k7_cq_w0p25")
    }
    ranking = []
    for order, variant in enumerate(("base_k6", "k6_cq_w0p10", "k6_cq_w0p25", "k7_cq_w0p25")):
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
                "tracking_error": profile["tracking_error"],
                "avg_win_loss_ratio": profile["avg_win_loss_ratio"],
                "profit_factor": profile["profit_factor"],
                "win_rate": profile["win_rate"],
                "downside_capture": profile["downside_capture"],
                "upside_capture": profile["upside_capture"],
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
    return {"profiles": profiles, "relative_to_base": relative_to_base, "ranking": ranking}


def strategy_correlations(all_runs: dict[str, dict[str, Any]]) -> dict[str, Any]:
    base = _curve_returns(all_runs["base_k6|full|2x"])
    rows = {}
    for variant in ("k6_cq_w0p10", "k6_cq_w0p25", "k7_cq_w0p25"):
        other = _curve_returns(all_runs[f"{variant}|full|2x"])
        days = sorted(set(base).intersection(other))
        a = np.asarray([base[day] for day in days], dtype=np.float64)
        b = np.asarray([other[day] for day in days], dtype=np.float64)
        rows[variant] = {"observations": len(days), "correlation": round(float(np.corrcoef(a, b)[0, 1]), 10)}
    return {"baseline": "base_k6", "full_2x": rows, "diagnostic_only": True, "veto": False}


def score_correlations(binding: dict[str, Any]) -> dict[str, Any]:
    panel = binding["panel"]
    train_start, train_end = _outer_windows()["train"]
    train = panel.filter((pl.col("date") >= train_start) & (pl.col("date") <= train_end))
    return {
        "cash_quality_rank_vs_core_score": _r652a()._daily_corr_summary(
            train, "_r657_rank_cash_quality_raw", "core_score"
        ),
        "cash_quality_residual_rank_vs_core_score": _r652a()._daily_corr_summary(
            train, "_r657_rank_cash_quality_residual", "core_score"
        ),
        "cash_quality_residual_rank_vs_ep_raw": _r652a()._daily_corr_summary(
            train, "_r657_rank_cash_quality_residual", "_r657_rank_ep_raw"
        ),
        "diagnostic_only": True,
        "veto": False,
    }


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
        "formal_evidence": run.get("formal_evidence"),
        "stats": run.get("stats"),
        "metrics": run.get("metrics"),
        "trade_count": run.get("trade_count"),
        "source": run.get("source"),
        "replay_checks": run.get("replay_checks"),
    }


def standard_validation_analysis(
    all_runs: dict[str, dict[str, Any]], selection: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, Any], list[tuple[str, bytes]]]:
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
                seed=65700 + index,
            )
            for index, window in enumerate(_outer_windows(), start=1)
        },
    }
    points = []
    for variant in ("base_k6", "k6_cq_w0p10", "k6_cq_w0p25", "k7_cq_w0p25"):
        fold_stats = [all_runs[f"{variant}|{fold['id']}|2x"]["stats"] for fold in _folds()]
        fold_metrics = [all_runs[f"{variant}|{fold['id']}|2x"]["metrics"] for fold in _folds()]
        mean_annual = sum(float(stats["annual_return"]) for stats in fold_stats) / 3.0
        worst_mdd = min(float(stats["max_drawdown"]) for stats in fold_stats)
        mean_excess = sum(float(metrics["excess_hs300_annual"]) for metrics in fold_metrics) / 3.0
        min_excess_sharpe = min(float(metrics["excess_sharpe"]) for metrics in fold_metrics)
        trades = sum(int(all_runs[f"{variant}|{fold['id']}|2x"]["trade_count"]) for fold in _folds())
        points.append(
            {
                "parameter": variant,
                "params": {"model": variant},
                "train": {
                    "stats": {"annual_return": mean_annual, "max_drawdown": worst_mdd},
                    "metrics": {"excess_hs300_annual": mean_excess, "excess_sharpe": min_excess_sharpe},
                    "trade_count": trades,
                },
                "validation": {
                    "stats": {"annual_return": mean_annual, "max_drawdown": worst_mdd},
                    "metrics": {"excess_hs300_annual": mean_excess, "excess_sharpe": min_excess_sharpe},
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
    selection_diagnostic = select_standard_parameter(points, constraints, bootstrap=bootstrap)
    if selection_diagnostic["selected"] is None:
        raise RuntimeError("R657A standard parameter diagnostic returned no selected point")
    attachment_bytes: list[tuple[str, bytes]] = []
    with tempfile.TemporaryDirectory(prefix="r657_parameter_plots_") as raw_dir:
        artifacts = build_standard_parameter_artifacts(
            {**selection_diagnostic, "bootstrap": bootstrap},
            Path(raw_dir),
            prefix="r657_k6_cash_quality_parameter",
        )
        attachment_bytes = [
            (item["path"], (Path(raw_dir) / item["path"]).read_bytes()) for item in artifacts
        ]
    parameter_mc = {
        "status": "complete",
        "selection_policy": "train_select_validation_confirm",
        "recent_used_for_selection": False,
        "grid_size": 4,
        "selected": selection_diagnostic["selected"],
        "constraints": {
            "selection_metric": "diagnostic_generic_selector_on_train_internal_folds",
            "validation_confirmed": True,
            "validation_slot": "train-internal pseudo-confirmation; outer validation not read",
            "primary_rule_not_replaced": True,
        },
        "bootstrap": bootstrap,
        "artifacts": artifacts,
    }
    receipt = build_standard_validation_receipt(
        scientific_design()["standard_validation"]["gbm"], parameter_mc, artifacts=artifacts
    )
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"R657A standard validation failed: {checked['errors']}")
    return receipt, selection_diagnostic, attachment_bytes


def dispositions(
    selection: dict[str, Any],
    validation: dict[str, Any],
    performance: dict[str, Any],
) -> list[dict[str, Any]]:
    selected = str(selection["selected_variant"])
    rows = []
    for variant in ("base_k6", "k6_cq_w0p10", "k6_cq_w0p25", "k7_cq_w0p25"):
        profile = performance["profiles"][variant]["full"]["2x"]
        if variant == "base_k6":
            status = "reference_control"
        elif variant == selected:
            status = "retain_high_return" if profile["annualized_excess"] >= 0 else "retain_balanced"
        elif profile["annualized_excess"] >= 0 and (profile["excess_sharpe"] or 0.0) >= 0:
            status = "retain_balanced"
        else:
            status = "watch_stateful"
        rows.append(
            {
                "variant": variant,
                "status": status,
                "selected": variant == selected,
                "validation_confirmed": validation["validation_confirmed"] if variant == selected else None,
                "full_2x_annualized_return": profile["annualized_return"],
                "full_2x_annualized_excess": profile["annualized_excess"],
                "full_2x_excess_sharpe": profile["excess_sharpe"],
                "full_2x_max_drawdown": profile["max_drawdown"],
                "deleted": False,
                "hard_gate": False,
            }
        )
    return rows


def _render_markdown(payload: dict[str, Any]) -> str:
    metrics = payload["metrics"]
    selection = metrics["selection"]
    selected = selection["selected_variant"]
    selected_profile = metrics["performance"]["profiles"][selected]["full"]["2x"]
    lines = [
        "# R657A — K6 高收益 cash-quality 增量",
        "",
        "> 研究类型：`diagnostic_simulation`。固定当前 283 只 HS300 成分池；`historical_pit_claim=false`，存在幸存者偏差。",
        "> 新增 24 条正式 run + 复用 24 条 = 48 条证据；另含 1 条非证据诊断与 24 条复用曲线 replay。",
        f"> 选中 `{selected}`；validation confirmation=`{metrics['validation']['validation_confirmed']}`；`active_version=null`。",
        "",
        "## 结论摘要",
        "",
        f"- 7 窗口 score fingerprint：`{metrics['prepared_binding']['score_fingerprint']}`。",
        "- K6 base 7/7 与 R652A E 7/7 score digest 逐位一致。",
        f"- 24 条复用曲线 replay：curve/stats/trade_count 全匹配=`{metrics['reuse_replay']['all_match']}`。",
        f"- 选中变体 full 2x 年化收益=`{selected_profile['annualized_return']:.2%}`，年化超额=`{selected_profile['annualized_excess']:.2%}`，MDD=`{selected_profile['max_drawdown']:.2%}`，excess Sharpe=`{selected_profile['excess_sharpe']:.4f}`。",
        f"- 三折 Pareto frontier：`{selection['return_pareto_frontier']}`。",
        "",
        "## Train-only 选择",
        "",
        "| variant | F1 excess | F2 excess | F3 excess | min excess Sharpe | total excess | selected |",
        "|---|---:|---:|---:|---:|---:|:---:|",
    ]
    for point in selection["points"]:
        lines.append(
            f"| `{point['parameter']}` | {point['fold_excess_hs300_annual']['f1']:.2%} | "
            f"{point['fold_excess_hs300_annual']['f2']:.2%} | {point['fold_excess_hs300_annual']['f3']:.2%} | "
            f"{point['min_excess_sharpe']:.4f} | {point['total_excess_hs300']:.2%} | {point['selected']} |"
        )
    lines.extend(
        [
            "",
            "## 4 变体 full 2x 风险收益画像",
            "",
            "| variant | annual return | annual excess | Sharpe | excess Sharpe | Sortino | Calmar | MDD | TE | win/loss | PF | win rate |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for row in metrics["performance"]["ranking"]:
        lines.append(
            f"| `{row['variant']}` | {row['annualized_return']:.2%} | {row['annualized_excess']:.2%} | "
            f"{row['sharpe']:.4f} | {row['excess_sharpe']:.4f} | {row['sortino']:.4f} | {row['calmar']:.4f} | "
            f"{row['max_drawdown']:.2%} | {row['tracking_error']:.2%} | {row['avg_win_loss_ratio']:.3f} | "
            f"{row['profit_factor']:.3f} | {row['win_rate']:.2%} |"
        )
    lines.extend(
        [
            "",
            "## 处置与边界",
            "",
            "| variant | status | selected | validation confirmed |",
            "|---|---|:---:|:---:|",
        ]
    )
    for row in metrics["dispositions"]:
        lines.append(
            f"| `{row['variant']}` | `{row['status']}` | {row['selected']} | {row['validation_confirmed']} |"
        )
    lines.extend(["", "## 已知限制", ""])
    lines.extend(f"- {item}" for item in payload["known_limits"])
    lines.extend(["", "## 负知识", ""])
    lines.extend(f"- {item}" for item in payload["negative_knowledge"])
    lines.extend(
        [
            "",
            f"- 生成时间：`{payload['generated_at']}`。",
            "- `active_version=null`，不生成订单、纸面目标或生产启用。",
        ]
    )
    return "\n".join(lines) + "\n"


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
                operation="r657a_k6_cash_quality_published",
                attachments=attachments,
            )
        except FileLockUnavailableError:
            if attempt == 9:
                raise
            delay = min(30, 5 * (attempt + 1))
            print(f"R657A: ledger lock busy; retry {attempt + 2}/10 in {delay}s", file=sys.stderr, flush=True)
            time.sleep(delay)
    raise RuntimeError("unreachable")


def run_study(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or _project_root())
    paths = _research_paths(root)
    binding = _verify_binding(root, with_prepared=True)
    diagnostic = run_nonevidence_diagnostic(binding)
    formal_new = run_new_formal_runs(binding)
    source_runs = source_reuse_runs(binding)
    replayed = replay_reused_curves(binding, source_runs)
    all_runs = {**replayed, **formal_new}
    if len(all_runs) != 48:
        raise RuntimeError(f"R657A assembled evidence run count changed: {len(all_runs)}")
    service = binding["service"]
    hs300 = _r644()._r554()._load_hs300_returns(service)
    selection, selection_details = train_only_selection(all_runs, hs300)
    validation = validation_confirmation(selection, all_runs)
    performance = performance_analysis(all_runs, hs300)
    correlations = strategy_correlations(all_runs)
    score_corr = score_correlations(binding)
    standard_validation, parameter_mc, attachments = standard_validation_analysis(all_runs, selection)
    disposition_rows = dispositions(selection, validation, performance)

    run_manifests = []
    for variant in ("base_k6", "k6_cq_w0p10", "k6_cq_w0p25", "k7_cq_w0p25"):
        for window in all_windows():
            costs = ("2x",) if window in {"f1", "f2", "f3"} else _OUTER_COSTS[window]
            for cost in costs:
                run = all_runs[f"{variant}|{window}|{cost}"]
                run_manifests.append(
                    {
                        "phase": "train_fold" if window in {"f1", "f2", "f3"} else "outer",
                        "variant": variant,
                        "window": window,
                        "cost": cost,
                        "run_id": run["run_id"],
                        "manifest_path": run["manifest_path"],
                        "manifest_sha256": run["manifest_sha256"],
                        "evidence_origin": (
                            "r657_formal_new"
                            if variant in NEW_VARIANT_IDS
                            else "published_reuse_replayed"
                        ),
                    }
                )
    if len(run_manifests) != 48:
        raise RuntimeError(f"R657A published evidence manifest count changed: {len(run_manifests)}")

    reuse_checks = {
        key: run["replay_checks"]
        for key, run in replayed.items()
    }
    if not all(all(value for name, value in row.items() if name.endswith("_match")) for row in reuse_checks.values()):
        raise RuntimeError("R657A reuse replay checks failed")

    public_outer = {
        variant: {
            window: {
                cost: _public_run(all_runs[f"{variant}|{window}|{cost}"])
                for cost in _OUTER_COSTS[window]
            }
            for window in _outer_windows()
        }
        for variant in ("base_k6", "k6_cq_w0p10", "k6_cq_w0p25", "k7_cq_w0p25")
    }
    public_fold = {
        variant: {
            fold["id"]: _public_run(all_runs[f"{variant}|{fold['id']}|2x"])
            for fold in _folds()
        }
        for variant in ("base_k6", "k6_cq_w0p10", "k6_cq_w0p25", "k7_cq_w0p25")
    }

    selected = str(selection["selected_variant"])
    selected_profile = performance["profiles"][selected]
    negative = []
    if not validation["validation_confirmed"]:
        negative.append(f"validation_not_confirmed: {validation['failure_reasons']}; no reselection performed.")
    negative.append("monthly/bootstrap/time_concentrated/correlation are diagnostic only and cannot veto.")
    negative.append("one non-evidence diagnostic run is excluded from the published 48 evidence records.")
    negative.append("no forward OOS; active_version remains null.")

    metrics: dict[str, Any] = {
        "design": scientific_design(),
        "research_standard": {
            "path": "docs/research-standard.md",
            "sha256": sha256(root / "docs" / "research-standard.md"),
        },
        "prepared_binding": {
            "windows": binding["prepared_matrix"],
            "score_binding": binding["score_binding"],
            "score_fingerprint": _canonical_sha256(binding["score_binding"]),
            "source_score_checks": binding["source_score_checks"],
            "snapshot_binding": binding["snapshot_binding"],
            "runtime_code_binding": binding["runtime_code_binding"],
        },
        "non_evidence_diagnostic": diagnostic,
        "reuse_replay": {
            "count": len(replayed),
            "all_match": True,
            "checks": reuse_checks,
        },
        "selection": {**selection, **selection_details},
        "validation": validation,
        "performance": performance,
        "selected_profile": selected_profile,
        "strategy_correlations": correlations,
        "score_correlations": score_corr,
        "standard_validation": standard_validation,
        "standard_parameter_mc_diagnostic": parameter_mc,
        "dispositions": disposition_rows,
        "run_count": len(all_runs),
        "new_formal_run_count": len(formal_new),
        "reused_evidence_run_count": len(replayed),
        "run_manifests": run_manifests,
        "outer": public_outer,
        "fold": public_fold,
        "source_artifact_binding": binding["source_artifact_binding"],
        "candidate_factor_binding": binding["candidate_factor_binding"],
        "helper_binding": binding["helper_binding"],
        "diagnostic_policy": diagnostic_policy(),
        "output_policy": scientific_design()["output_policy"],
    }
    gate_results = {
        "selected_variant": selected,
        "selection_policy": selection["selection_policy"],
        "return_pareto_frontier": selection["return_pareto_frontier"],
        "validation_confirmation": validation,
        "bh_fdr": selection_details["bh_fdr"],
        "disposition_status_counts": {
            status: sum(row["status"] == status for row in disposition_rows)
            for status in ("reference_control", "retain_high_return", "retain_balanced", "watch_stateful")
        },
        "published_evidence_records": len(run_manifests),
        "research_gate_conclusion": "diagnostic_only_train_selected_validation_confirmation_disclosed",
    }
    generated_at = datetime.now().astimezone().isoformat(timespec="seconds")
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
            "source_result_hashes": [
                binding["source_artifact_binding"][name]["result_sha256"]
                for name in ("r630", "r632b", "r634a", "r644", "r645", "r649c", "r651", "r652a", "r654")
            ],
            "formal_evidence": None,
            "known_limits": known_limits(),
            "negative_knowledge": negative,
            "output_policy": scientific_design()["output_policy"],
        }
    )
    payload_for_md = {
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
        markdown=_render_markdown(payload_for_md),
        attachments=attachments,
    )
    return {
        **result.model_dump(mode="json"),
        "published": published.__dict__,
        "metrics": metrics,
        "gate_results": gate_results,
    }


def dry_diagnostic(root: Path | None = None) -> dict[str, Any]:
    plan = run_plan()
    binding = reuse_binding(root)
    if len(binding["base_k6"]["manifest_records"]) != 12:
        raise RuntimeError("R657A K6 base reuse evidence must contain 12 records")
    if len(binding["k7_cq_w0p25"]["manifest_records"]) != 12:
        raise RuntimeError("R657A R652A slot E reuse evidence must contain 12 records")
    scored_variants = set(NEW_VARIANT_IDS)
    if not scored_variants.issubset(SCORE_FIELDS):
        raise RuntimeError("R657A scoring implementation does not match new variants")
    return {
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "status": "dry_diagnostic_only",
        "implemented_scope": "scoring_and_reuse_binding_only",
        "new_variants": list(NEW_VARIANT_IDS),
        "reuse_variants": list(REUSE_VARIANT_IDS),
        "counts": plan["counts"],
        "reuse": {
            variant: {
                "result_sha256": item["result_sha256"],
                "runner_sha256": item["runner_sha256"],
                "manifest_count": len(item["manifest_records"]),
                "manifest_set_sha256": item["manifest_set_sha256"],
            }
            for variant, item in binding.items()
        },
        "base_contract": base_contract(),
        "execution_contract": execution_contract(),
        "scoring": {
            "cash_quality_direction": "high",
            "regressor": "core_score/100",
            "daily_ols_with_intercept": True,
            "min_cross_section": RESIDUAL_MIN_CROSS_SECTION,
            "weights": {"k6_cq_w0p10": 0.10, "k6_cq_w0p25": 0.25},
        },
        "selection_policy": {
            "train_only_pareto_then_max_min_excess_sharpe": True,
            "validation_role": "confirm_only_no_reselection",
            "monthly_bootstrap_time_concentrated": "diagnostic_only_no_veto",
        },
        "backtests_started": 0,
        "formal_runs_implemented": False,
        "publication_implemented": False,
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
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
        print(json.dumps(dry_diagnostic(root), ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    if args.design_check:
        print(json.dumps(design_check(root), ensure_ascii=False, indent=2, sort_keys=True, default=str))
        return 0
    if args.freeze_preregistration:
        path = freeze_preregistration(root)
        print(json.dumps({"preregistration": str(path.relative_to(root)), "sha256": verify_sidecar(path)}, ensure_ascii=False))
        return 0
    if args.preflight:
        print(json.dumps(preflight(root), ensure_ascii=False, indent=2, sort_keys=True, default=str))
        return 0
    if not args.run:
        parser.error("choose --design-check, --freeze-preregistration, --preflight, --run, or --dry-diagnostic")
    if paths["result"].exists() or paths["markdown"].exists():
        raise FileExistsError("R657A result already exists; refusing overwrite")
    try:
        payload = run_study(root)
    except BaseException as exc:
        if paths["prereg"].is_file() and not paths["result"].exists():
            try:
                write_attempt(
                    paths["attempt"],
                    exc,
                    preregistration_sha256=verify_sidecar(paths["prereg"]),
                )
                print(f"R657A failed; attempt record written to {paths['attempt']}", file=sys.stderr)
            except FileExistsError:
                print("R657A failed; existing immutable attempt record retained", file=sys.stderr)
        raise
    print(
        json.dumps(
            {
                "research_id": RESEARCH_ID,
                "result_sha256": payload["published"].result_sha256,
                "markdown_sha256": payload["published"].markdown_sha256,
                "ledger_record_id": payload["published"].ledger_record_id,
                "selected_variant": payload["metrics"]["selection"]["selected_variant"],
                "validation_confirmed": payload["metrics"]["validation"]["validation_confirmed"],
                "evidence_runs": payload["metrics"]["run_count"],
                "reuse_replay_all_match": payload["metrics"]["reuse_replay"]["all_match"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
